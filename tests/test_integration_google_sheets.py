"""Integration test: Google Sheets load flow with a stubbed client (Task 7.2).

This exercises the *end-to-end app flow* for the Google Sheets source using
only in-process stubs — no live OAuth round-trip and no network access. It
wires the real ``GoogleSheetsConnector`` (with injected ``flow_factory`` /
``client_factory`` / ``secrets``) together with the real ``app.py`` session
helpers to confirm that:

- The auth gate holds: calling ``load()`` before ``start_auth()`` raises a
  ``ConnectorError`` (Requirements 3.3, 3.4).
- After authenticating and setting a reference, ``load()`` reads the stubbed
  worksheet and faithfully ingests the header row + data rows into a DataFrame
  (Requirements 3.4, 3.5, 5.2).
- The app preview computed via ``apply_successful_load`` + ``dataframe_preview``
  reflects the stubbed sheet's shape verbatim: row count, column count, and
  column names/order (Requirements 6.1, and the preview surface of 3.5).

No mocking of the code under test — the stubs stand in only for the external
Google OAuth flow and Sheets client, exactly as the connector's injectable
factories intend.
"""

from __future__ import annotations

from typing import List, Optional

import pytest

from src.connectors import ConnectorError
from src.google_sheets_connector import (
    READ_ONLY_SHEETS_SCOPE,
    GoogleSheetsConnector,
)

import app


# --- Stubs standing in for the external Google OAuth flow + Sheets client ----


class _StubFlow:
    """Minimal OAuth flow stub exposing what ``start_auth`` inspects."""

    def __init__(self, credentials: object, granted_scopes: List[str]) -> None:
        self.credentials = credentials
        self.granted_scopes = granted_scopes


class _StubWorksheet:
    """Worksheet stub returning a canned header + data row shape."""

    def __init__(self, rows: List[List[object]]) -> None:
        self._rows = rows

    def get_all_values(self) -> List[List[object]]:
        return self._rows


class _StubSpreadsheet:
    def __init__(self, worksheet: _StubWorksheet) -> None:
        self._worksheet = worksheet

    def get_worksheet(self, index: int) -> _StubWorksheet:
        return self._worksheet

    def worksheet(self, name: str) -> _StubWorksheet:
        return self._worksheet


class _StubSheetsClient:
    """Sheets client stub exposing open_by_url / open_by_key."""

    def __init__(self, spreadsheet: _StubSpreadsheet) -> None:
        self._spreadsheet = spreadsheet

    def open_by_url(self, ref: str) -> _StubSpreadsheet:
        return self._spreadsheet

    def open_by_key(self, ref: str) -> _StubSpreadsheet:
        return self._spreadsheet


_SECRETS = {
    "google_oauth": {
        "client_id": "stub-client-id",
        "client_secret": "stub-client-secret",
        "redirect_uri": "https://example.test/callback",
    }
}


# The known sheet shape the stub returns: first row is the Header_Row.
_HEADER = ["Title", "Author", "Rating", "Finished On"]
_DATA_ROWS = [
    ["Dune", "Frank Herbert", "5", "2023-01-10"],
    ["Neuromancer", "William Gibson", "4", "2023-02-02"],
    ["The Left Hand of Darkness", "Ursula K. Le Guin", "5", "2023-03-15"],
]


def _granting_flow_factory(scope_capture: Optional[List[List[str]]] = None):
    """Return a flow_factory that records requested scopes and grants them."""

    def flow_factory(client_config: dict, scopes: List[str]) -> object:
        if scope_capture is not None:
            scope_capture.append(list(scopes))
        return _StubFlow(credentials=object(), granted_scopes=list(scopes))

    return flow_factory


def _build_connector(
    scope_capture: Optional[List[List[str]]] = None,
) -> GoogleSheetsConnector:
    worksheet = _StubWorksheet(rows=[list(_HEADER)] + [list(r) for r in _DATA_ROWS])
    client = _StubSheetsClient(_StubSpreadsheet(worksheet))
    return GoogleSheetsConnector(
        flow_factory=_granting_flow_factory(scope_capture),
        client_factory=lambda creds: client,
        secrets=_SECRETS,
    )


# --- Auth gate (Requirements 3.3, 3.4) --------------------------------------


def test_load_before_start_auth_raises_connector_error() -> None:
    """The auth gate: loading before authenticating is refused."""
    connector = _build_connector()
    connector.set_reference("some-sheet-id")

    with pytest.raises(ConnectorError) as excinfo:
        connector.load()

    assert excinfo.value.source == "google_sheets"


# --- Full app flow with a stubbed client (Requirements 3.4, 3.5, 5.2, 6.1) --


def test_authenticated_load_preview_reflects_stubbed_sheet_shape() -> None:
    """Authenticate, load, and confirm the app preview matches the sheet."""
    captured: List[List[str]] = []
    connector = _build_connector(scope_capture=captured)

    # Fresh app session state, then simulate the app flow via app.py helpers.
    state = app.initial_session_state()

    # 1) Authenticate (only the read-only scope is requested/granted).
    connector.start_auth()
    state[app.STATE_GS_AUTHENTICATED] = True
    assert captured == [[READ_ONLY_SHEETS_SCOPE]]

    # 2) Provide the spreadsheet reference (mirrors the app's text inputs).
    state[app.STATE_GS_SPREADSHEET_REF] = "https://docs.google.com/spreadsheets/d/abc123"
    connector.set_reference(state[app.STATE_GS_SPREADSHEET_REF], None)
    assert connector.is_ready() is True

    # 3) Load, then record the result into session state as the app does.
    df = connector.load()
    app.apply_successful_load(state, df)

    assert state[app.STATE_LOAD_STATUS] == "success"
    assert state[app.STATE_ROW_COUNT] == len(_DATA_ROWS)

    # 4) Compute the preview from the Active_Dataset.
    active_dataset = state[app.STATE_ACTIVE_DATASET]
    preview, row_count, column_count = app.dataframe_preview(active_dataset)

    # Preview reflects the stubbed sheet's shape verbatim.
    assert row_count == len(_DATA_ROWS)
    assert column_count == len(_HEADER)
    assert list(preview.columns) == _HEADER
    # Column order and cell values are preserved from the source.
    assert list(active_dataset.columns) == _HEADER
    assert preview.iloc[0]["Title"] == "Dune"
    assert preview.iloc[-1]["Author"] == "Ursula K. Le Guin"


def test_authenticated_load_named_worksheet_matches_shape() -> None:
    """Loading a named worksheet yields the same faithful shape."""
    connector = _build_connector()
    connector.start_auth()
    connector.set_reference("abc123", "Reading Log")

    state = app.initial_session_state()
    df = connector.load()
    app.apply_successful_load(state, df)

    _, row_count, column_count = app.dataframe_preview(state[app.STATE_ACTIVE_DATASET])
    assert row_count == len(_DATA_ROWS)
    assert column_count == len(_HEADER)
    assert list(state[app.STATE_ACTIVE_DATASET].columns) == _HEADER
