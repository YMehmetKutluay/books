"""Unit tests for the GoogleSheetsConnector (Task 4.4).

These tests exercise the connector with injected stubs (an OAuth ``flow_factory``,
a Sheets ``client_factory``, and a ``secrets`` mapping) so no live network or
Streamlit runtime is required.

Coverage:
- ``is_ready()`` state logic: missing auth, missing reference, and the ready
  state once auth + a non-empty reference are present (Requirements 3.3).
- Only the read-only scope is requested: the injected ``flow_factory`` captures
  the scopes list and it must equal exactly ``[READ_ONLY_SHEETS_SCOPE]``
  (Requirements 3.1, 9.1).
- Error handling (Requirements 7.1, 7.2, 7.3):
    * consent-not-completed / denied -> ConnectorError
    * invalid / inaccessible reference -> ConnectorError with guidance
    * transient read failure (HTTP 429/5xx) -> ConnectorError prompting retry

The connector classifies transient errors by HTTP status via ``.response.status_code``:
429 and 5xx are transient (retry-able); everything else is treated as an
access/reference problem.
"""

from __future__ import annotations

from typing import List, Optional

import pytest

from src.connectors import ConnectorError
from src.google_sheets_connector import (
    READ_ONLY_SHEETS_SCOPE,
    GoogleSheetsConnector,
)


# --- Stubs (no live network) ------------------------------------------------


class _StubFlow:
    """Minimal OAuth flow stub exposing what ``start_auth`` inspects."""

    def __init__(
        self, credentials: object, granted_scopes: Optional[List[str]]
    ) -> None:
        self.credentials = credentials
        self.granted_scopes = granted_scopes


class _StubResponse:
    """Stub HTTP response carrying a status code for transient classification."""

    def __init__(self, status_code: int) -> None:
        self.status_code = status_code


class _StubApiError(Exception):
    """Simulates gspread's APIError: wraps a response with a status code."""

    def __init__(self, status_code: int) -> None:
        super().__init__(f"stub api error {status_code}")
        self.response = _StubResponse(status_code)


class _StubWorksheet:
    """Worksheet stub returning canned rows or raising on read."""

    def __init__(self, rows=None, error: Optional[Exception] = None) -> None:
        self._rows = rows or []
        self._error = error

    def get_all_values(self):
        if self._error is not None:
            raise self._error
        return self._rows


class _StubSpreadsheet:
    """Spreadsheet stub returning a worksheet or raising on worksheet access."""

    def __init__(
        self, worksheet: Optional[_StubWorksheet] = None, error: Optional[Exception] = None
    ) -> None:
        self._worksheet = worksheet or _StubWorksheet(rows=[["h1"], ["v1"]])
        self._error = error

    def get_worksheet(self, index):
        if self._error is not None:
            raise self._error
        return self._worksheet

    def worksheet(self, name):
        if self._error is not None:
            raise self._error
        return self._worksheet


class _StubSheetsClient:
    """Sheets client stub exposing open_by_url / open_by_key."""

    def __init__(
        self,
        spreadsheet: Optional[_StubSpreadsheet] = None,
        open_error: Optional[Exception] = None,
    ) -> None:
        self._spreadsheet = spreadsheet or _StubSpreadsheet()
        self._open_error = open_error

    def open_by_url(self, ref):
        if self._open_error is not None:
            raise self._open_error
        return self._spreadsheet

    def open_by_key(self, ref):
        if self._open_error is not None:
            raise self._open_error
        return self._spreadsheet


_SECRETS = {
    "google_oauth": {
        "client_id": "stub-client-id",
        "client_secret": "stub-client-secret",
        "redirect_uri": "https://example.test/callback",
    }
}


def _granting_flow_factory(scope_capture: List[List[str]]):
    """Return a flow_factory that records requested scopes and grants them."""

    def flow_factory(client_config: dict, scopes: List[str]) -> object:
        scope_capture.append(list(scopes))
        return _StubFlow(credentials=object(), granted_scopes=list(scopes))

    return flow_factory


def _make_authenticated_connector(
    *, client_factory=None, scope_capture: Optional[List[List[str]]] = None
) -> GoogleSheetsConnector:
    """Build a connector with completed OAuth (read-only scope granted)."""
    capture = scope_capture if scope_capture is not None else []
    connector = GoogleSheetsConnector(
        flow_factory=_granting_flow_factory(capture),
        client_factory=client_factory,
        secrets=_SECRETS,
    )
    connector.start_auth()
    return connector


# --- is_ready() state logic (Requirement 3.3) -------------------------------


class TestIsReady:
    def test_not_ready_without_auth_or_reference(self) -> None:
        connector = GoogleSheetsConnector(secrets=_SECRETS)
        assert connector.is_ready() is False

    def test_not_ready_when_authenticated_but_no_reference(self) -> None:
        connector = _make_authenticated_connector()
        assert connector.is_ready() is False

    def test_not_ready_when_reference_is_blank(self) -> None:
        connector = _make_authenticated_connector()
        connector.set_reference("   ")
        assert connector.is_ready() is False

    def test_not_ready_with_reference_but_no_auth(self) -> None:
        connector = GoogleSheetsConnector(secrets=_SECRETS)
        connector.set_reference("some-sheet-id")
        assert connector.is_ready() is False

    def test_ready_when_authenticated_and_reference_present(self) -> None:
        connector = _make_authenticated_connector()
        connector.set_reference("some-sheet-id")
        assert connector.is_ready() is True


# --- Scope minimization (Requirements 3.1, 9.1) -----------------------------


class TestScopeMinimization:
    def test_requests_exactly_the_read_only_scope(self) -> None:
        captured: List[List[str]] = []
        connector = GoogleSheetsConnector(
            flow_factory=_granting_flow_factory(captured),
            secrets=_SECRETS,
        )
        connector.start_auth()

        # The connector must call the flow factory exactly once with exactly
        # the single read-only scope -- no additional or write scopes.
        assert captured == [[READ_ONLY_SHEETS_SCOPE]]

    def test_ready_reflects_only_read_only_scope_granted(self) -> None:
        captured: List[List[str]] = []
        connector = _make_authenticated_connector(scope_capture=captured)
        connector.set_reference("sheet-id")

        assert captured == [[READ_ONLY_SHEETS_SCOPE]]
        assert connector.is_ready() is True


# --- Error: consent not completed / denied (Requirement 7.1) ----------------


class TestConsentErrors:
    def test_consent_not_completed_raises_connector_error(self) -> None:
        """Flow returns no credentials -> consent not completed."""

        def flow_factory(client_config: dict, scopes: List[str]) -> object:
            return _StubFlow(credentials=None, granted_scopes=[])

        connector = GoogleSheetsConnector(
            flow_factory=flow_factory, secrets=_SECRETS
        )
        with pytest.raises(ConnectorError) as excinfo:
            connector.start_auth()

        assert excinfo.value.source == "google_sheets"
        assert connector.is_ready() is False

    def test_read_only_scope_denied_raises_connector_error(self) -> None:
        """Credentials present but the read-only scope was not granted."""

        def flow_factory(client_config: dict, scopes: List[str]) -> object:
            return _StubFlow(credentials=object(), granted_scopes=["some.other.scope"])

        connector = GoogleSheetsConnector(
            flow_factory=flow_factory, secrets=_SECRETS
        )
        with pytest.raises(ConnectorError) as excinfo:
            connector.start_auth()

        assert excinfo.value.source == "google_sheets"
        assert connector.is_ready() is False

    def test_load_before_auth_raises_connector_error(self) -> None:
        connector = GoogleSheetsConnector(secrets=_SECRETS)
        with pytest.raises(ConnectorError) as excinfo:
            connector.load("sheet-id")

        assert excinfo.value.source == "google_sheets"


# --- Error: invalid / inaccessible reference (Requirement 7.2) --------------


class TestReferenceErrors:
    def test_inaccessible_reference_raises_with_guidance(self) -> None:
        # A non-transient error (e.g. HTTP 404) => access/reference problem.
        client = _StubSheetsClient(open_error=_StubApiError(404))
        connector = _make_authenticated_connector(
            client_factory=lambda creds: client
        )
        connector.set_reference("bad-sheet-id")

        with pytest.raises(ConnectorError) as excinfo:
            connector.load()

        err = excinfo.value
        assert err.source == "google_sheets"
        # Guidance points at checking the link/ID and access.
        assert "toegang" in err.message.lower()

    def test_permission_denied_403_treated_as_reference_error(self) -> None:
        client = _StubSheetsClient(open_error=_StubApiError(403))
        connector = _make_authenticated_connector(
            client_factory=lambda creds: client
        )
        connector.set_reference("no-access-sheet")

        with pytest.raises(ConnectorError) as excinfo:
            connector.load()

        assert excinfo.value.source == "google_sheets"

    def test_bad_worksheet_name_raises_connector_error(self) -> None:
        spreadsheet = _StubSpreadsheet(error=_StubApiError(404))
        client = _StubSheetsClient(spreadsheet=spreadsheet)
        connector = _make_authenticated_connector(
            client_factory=lambda creds: client
        )
        connector.set_reference("sheet-id", "NoSuchTab")

        with pytest.raises(ConnectorError) as excinfo:
            connector.load()

        assert excinfo.value.source == "google_sheets"


# --- Error: transient read failure (Requirement 7.3) ------------------------


class TestTransientErrors:
    @pytest.mark.parametrize("status_code", [429, 500, 502, 503])
    def test_transient_open_failure_prompts_retry(self, status_code: int) -> None:
        client = _StubSheetsClient(open_error=_StubApiError(status_code))
        connector = _make_authenticated_connector(
            client_factory=lambda creds: client
        )
        connector.set_reference("sheet-id")

        with pytest.raises(ConnectorError) as excinfo:
            connector.load()

        err = excinfo.value
        assert err.source == "google_sheets"
        # Retry prompt language distinguishes transient from access errors.
        assert "probeer" in err.message.lower()

    def test_transient_read_values_failure_prompts_retry(self) -> None:
        worksheet = _StubWorksheet(error=_StubApiError(503))
        spreadsheet = _StubSpreadsheet(worksheet=worksheet)
        client = _StubSheetsClient(spreadsheet=spreadsheet)
        connector = _make_authenticated_connector(
            client_factory=lambda creds: client
        )
        connector.set_reference("sheet-id")

        with pytest.raises(ConnectorError) as excinfo:
            connector.load()

        err = excinfo.value
        assert err.source == "google_sheets"
        assert "probeer" in err.message.lower()

    def test_transient_and_reference_errors_have_distinct_messages(self) -> None:
        transient_client = _StubSheetsClient(open_error=_StubApiError(500))
        transient_conn = _make_authenticated_connector(
            client_factory=lambda creds: transient_client
        )
        transient_conn.set_reference("sheet-id")
        with pytest.raises(ConnectorError) as transient_info:
            transient_conn.load()

        reference_client = _StubSheetsClient(open_error=_StubApiError(404))
        reference_conn = _make_authenticated_connector(
            client_factory=lambda creds: reference_client
        )
        reference_conn.set_reference("sheet-id")
        with pytest.raises(ConnectorError) as reference_info:
            reference_conn.load()

        # The two failure classes surface different guidance to the user.
        assert transient_info.value.message != reference_info.value.message


# --- Successful load sanity (auth-gated read path) --------------------------


class TestSuccessfulLoad:
    def test_load_reads_first_worksheet_and_builds_dataframe(self) -> None:
        worksheet = _StubWorksheet(rows=[["title", "author"], ["Dune", "Herbert"]])
        spreadsheet = _StubSpreadsheet(worksheet=worksheet)
        client = _StubSheetsClient(spreadsheet=spreadsheet)
        connector = _make_authenticated_connector(
            client_factory=lambda creds: client
        )
        connector.set_reference("sheet-id")

        result = connector.load()

        assert list(result.columns) == ["title", "author"]
        assert len(result) == 1
        assert result.iloc[0]["title"] == "Dune"
