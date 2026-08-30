"""Unit tests for the Google Sheets web OAuth flow.

These cover the two-step web flow added to :class:`GoogleSheetsConnector`:
``build_auth_url`` (produce the consent URL) and ``complete_auth`` (exchange the
authorization code for read-only credentials), plus ``set_credentials``
(rehydrate credentials across reruns). A stubbed flow object stands in for
google-auth-oauthlib's ``Flow`` so no live network or browser is needed.

Validates the auth-gated load flow for the real web scenario (Requirements
3.1, 3.3, 9.1) without changing the connector's read-only guarantee.
"""

from __future__ import annotations

from typing import List, Optional

import pytest

from src.connectors import ConnectorError
from src.google_sheets_connector import (
    READ_ONLY_SHEETS_SCOPE,
    GoogleSheetsConnector,
)


_SECRETS = {
    "google_oauth": {
        "client_id": "stub-client-id",
        "client_secret": "stub-client-secret",
        "redirect_uri": "http://localhost:8501",
    }
}


class _StubCredentials:
    def __init__(self, scopes: Optional[List[str]] = None) -> None:
        self.scopes = scopes or [READ_ONLY_SHEETS_SCOPE]


class _StubWebFlow:
    """Stands in for google_auth_oauthlib.flow.Flow.

    Records the scopes it was built with and simulates the auth-URL and
    token-exchange steps.
    """

    def __init__(
        self,
        *,
        scopes: List[str],
        granted_scopes: Optional[List[str]] = None,
        fail_fetch: bool = False,
    ) -> None:
        self.scopes = scopes
        self._granted_scopes = granted_scopes
        self._fail_fetch = fail_fetch
        self.credentials = None
        self.fetched_with: Optional[str] = None

    def authorization_url(self, **kwargs):
        return ("https://accounts.google.com/o/oauth2/auth?stub=1", "csrf-state-123")

    def fetch_token(self, *, authorization_response: str) -> None:
        if self._fail_fetch:
            raise RuntimeError("token exchange failed")
        self.fetched_with = authorization_response
        self.credentials = _StubCredentials(self._granted_scopes)

    @property
    def granted_scopes(self):
        return self._granted_scopes


def _flow_factory(**flow_kwargs):
    captured: List[List[str]] = []

    def factory(client_config: dict, scopes: List[str]):
        captured.append(list(scopes))
        return _StubWebFlow(scopes=scopes, **flow_kwargs)

    factory.captured = captured  # type: ignore[attr-defined]
    return factory


class TestBuildAuthUrl:
    def test_returns_url_and_state_requesting_only_readonly_scope(self) -> None:
        factory = _flow_factory(granted_scopes=[READ_ONLY_SHEETS_SCOPE])
        connector = GoogleSheetsConnector(flow_factory=factory, secrets=_SECRETS)

        url, state = connector.build_auth_url()

        assert url.startswith("https://accounts.google.com/")
        assert state == "csrf-state-123"
        # Only the read-only scope is ever requested (Req 9.1).
        assert factory.captured == [[READ_ONLY_SHEETS_SCOPE]]

    def test_missing_credentials_raises_connector_error(self) -> None:
        connector = GoogleSheetsConnector(secrets={})
        with pytest.raises(ConnectorError):
            connector.build_auth_url()


class TestCompleteAuth:
    def test_successful_exchange_marks_ready_with_reference(self) -> None:
        factory = _flow_factory(granted_scopes=[READ_ONLY_SHEETS_SCOPE])
        connector = GoogleSheetsConnector(flow_factory=factory, secrets=_SECRETS)

        connector.complete_auth("http://localhost:8501?code=abc&state=csrf-state-123")

        assert connector.credentials is not None
        connector.set_reference("sheet-id")
        assert connector.is_ready() is True

    def test_denied_scope_raises_and_leaves_unauthenticated(self) -> None:
        factory = _flow_factory(granted_scopes=["some.other.scope"])
        connector = GoogleSheetsConnector(flow_factory=factory, secrets=_SECRETS)

        with pytest.raises(ConnectorError):
            connector.complete_auth("http://localhost:8501?code=abc")
        assert connector.credentials is None

    def test_token_exchange_failure_raises_connector_error(self) -> None:
        factory = _flow_factory(
            granted_scopes=[READ_ONLY_SHEETS_SCOPE], fail_fetch=True
        )
        connector = GoogleSheetsConnector(flow_factory=factory, secrets=_SECRETS)

        with pytest.raises(ConnectorError):
            connector.complete_auth("http://localhost:8501?code=abc")


class TestSetCredentials:
    def test_rehydrated_credentials_make_connector_ready(self) -> None:
        connector = GoogleSheetsConnector(secrets=_SECRETS)
        connector.set_credentials(_StubCredentials([READ_ONLY_SHEETS_SCOPE]))
        connector.set_reference("sheet-id")
        assert connector.is_ready() is True

    def test_rehydrated_credentials_without_readonly_scope_raise(self) -> None:
        connector = GoogleSheetsConnector(secrets=_SECRETS)
        with pytest.raises(ConnectorError):
            connector.set_credentials(_StubCredentials(["some.other.scope"]))
