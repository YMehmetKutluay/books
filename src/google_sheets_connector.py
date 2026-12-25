"""Google Sheets data source connector for Book Dashboard.

This connector authenticates with the *end user's own* Google account via
OAuth, requesting **only** the read-only Sheets scope, and reads a chosen
Google Sheet into a raw :class:`pandas.DataFrame`.

Design goals:

- Implements the shared :class:`~src.connectors.DataSourceConnector` contract
  (``is_ready`` / ``load``) plus the Sheets-specific ``start_auth``.
- Reads OAuth *client* credentials only from Streamlit secrets
  (``st.secrets["google_oauth"]``) — never from a file tracked in source
  control (Requirements 8.3, 9.4).
- Requests exactly one scope: ``spreadsheets.readonly`` — no additional or
  write-capable scopes (Requirement 9.1).
- Is unit-testable without any live network: the OAuth flow factory and the
  Sheets client factory are injectable, so tests can supply stubs.

Data processing/analytics is out of scope: ``load`` returns the raw sheet
values as a DataFrame with the first row treated as the header, preserving
column names verbatim/order and cell values.
"""

from __future__ import annotations

from typing import Callable, List, Optional, Sequence

import pandas

from .connectors import ConnectorError

# The ONLY scope this connector will ever request: read-only Sheets access.
# Keeping this as a module-level constant makes the security guarantee explicit
# and easy to assert in tests (Requirements 3.1, 9.1).
READ_ONLY_SHEETS_SCOPE = "https://www.googleapis.com/auth/spreadsheets.readonly"

# Field length limits accepted from the End_User (Requirement 3.2).
MAX_SPREADSHEET_REF_LEN = 2048
MAX_WORKSHEET_NAME_LEN = 100

_SOURCE = "google_sheets"


class GoogleSheetsConnector:
    """Read-only Google Sheets connector (implements ``DataSourceConnector``).

    The connector is intentionally decoupled from the concrete Google client
    libraries via two injectable factories so it can be exercised with stubs in
    unit/property tests (no live network):

    - ``flow_factory(client_config, scopes) -> flow`` builds/refreshes an OAuth
      session. It must return an object exposing ``credentials`` once consent
      has completed, and a ``granted_scopes`` sequence describing the scopes the
      user actually granted.
    - ``client_factory(credentials) -> sheets_client`` returns an authorized,
      gspread-like Sheets client exposing ``open_by_url`` / ``open_by_key``.

    In production these default to real Google OAuth + gspread clients.
    """

    def __init__(
        self,
        *,
        flow_factory: Optional[Callable[[dict, List[str]], object]] = None,
        client_factory: Optional[Callable[[object], object]] = None,
        secrets: Optional[object] = None,
    ) -> None:
        self._flow_factory = flow_factory or _default_flow_factory
        self._client_factory = client_factory or _default_client_factory
        # Allow injecting a secrets mapping for tests; otherwise read Streamlit
        # secrets lazily inside start_auth so importing this module never
        # requires a Streamlit runtime.
        self._secrets = secrets

        self._spreadsheet_ref: Optional[str] = None
        self._worksheet: Optional[str] = None

        # OAuth state.
        self._credentials: object = None
        self._granted_scopes: List[str] = []
        self._client: object = None

    # ------------------------------------------------------------------
    # Web OAuth flow (two-step: redirect out, return with an auth code)
    # ------------------------------------------------------------------
    def build_auth_url(self) -> "tuple[str, str]":
        """Return ``(authorization_url, state)`` to send the user to Google.

        Builds a fresh OAuth flow requesting **only** the read-only Sheets
        scope and returns the Google consent URL plus the CSRF ``state`` token.
        The caller redirects the user to ``authorization_url`` and should keep
        ``state`` (e.g. in session) to validate the callback.

        Raises :class:`ConnectorError` when client credentials are missing or
        the flow cannot be constructed.
        """
        client_config = self._read_client_config()
        try:
            flow = self._flow_factory(client_config, [READ_ONLY_SHEETS_SCOPE])
            authorization_url, state = flow.authorization_url(
                access_type="offline",
                include_granted_scopes="false",
                prompt="consent",
            )
        except ConnectorError:
            raise
        except Exception as exc:
            raise ConnectorError(
                "Could not start the Google sign-in. Please try connecting "
                "your Google account again.",
                source=_SOURCE,
            ) from exc
        return authorization_url, state

    def complete_auth(self, authorization_response: str) -> None:
        """Complete OAuth using the full callback URL Google redirected to.

        ``authorization_response`` is the redirect URL including the ``?code=``
        (and ``state``) query parameters. Exchanges the authorization code for
        read-only credentials and stores them so :meth:`is_ready` reports ready.

        Raises :class:`ConnectorError` when the exchange fails or the read-only
        scope was not granted, leaving prior state untouched.
        """
        client_config = self._read_client_config()
        try:
            flow = self._flow_factory(client_config, [READ_ONLY_SHEETS_SCOPE])
            flow.fetch_token(authorization_response=authorization_response)
        except ConnectorError:
            raise
        except Exception as exc:
            # Log the underlying cause to stderr for diagnosis (never shown to
            # the end user, who sees only the friendly message below).
            import logging

            logging.getLogger(__name__).warning(
                "Google token exchange failed: %s: %s",
                type(exc).__name__,
                exc,
            )
            raise ConnectorError(
                "Google sign-in did not complete. Please try connecting your "
                "Google account again.",
                source=_SOURCE,
            ) from exc

        credentials = getattr(flow, "credentials", None)
        granted = list(getattr(flow, "granted_scopes", None) or [])
        # Some flow objects expose granted scopes on the credentials instead.
        if not granted and credentials is not None:
            granted = list(getattr(credentials, "scopes", None) or [])
        self._finalize_auth(credentials, granted)

    # ------------------------------------------------------------------
    # Selection prerequisites
    # ------------------------------------------------------------------
    def set_reference(
        self, spreadsheet_ref: Optional[str], worksheet: Optional[str] = None
    ) -> None:
        """Store the End_User's spreadsheet reference and optional worksheet.

        Validates the accepted lengths (Requirement 3.2). Storing the reference
        is what, together with completed OAuth, makes the connector ``ready``.
        """
        self._spreadsheet_ref = self._validate_ref(spreadsheet_ref)
        self._worksheet = self._validate_worksheet(worksheet)

    # ------------------------------------------------------------------
    # OAuth
    # ------------------------------------------------------------------
    def start_auth(self) -> None:
        """Begin/refresh the end user's Google OAuth session.

        Requests **only** the read-only Sheets scope, reading OAuth *client*
        credentials from Streamlit secrets. On success, stores the resulting
        credentials and the scopes the user actually granted so that
        :meth:`is_ready` can verify the read-only scope was granted.

        Raises :class:`ConnectorError` when client credentials are missing/
        unreadable or when consent is not completed/denied.
        """
        client_config = self._read_client_config()

        try:
            flow = self._flow_factory(client_config, [READ_ONLY_SHEETS_SCOPE])
        except ConnectorError:
            raise
        except Exception as exc:  # pragma: no cover - defensive
            raise ConnectorError(
                "Could not start the Google sign-in. Please try connecting "
                "your Google account again.",
                source=_SOURCE,
            ) from exc

        credentials = getattr(flow, "credentials", None)
        granted = list(getattr(flow, "granted_scopes", []) or [])
        self._finalize_auth(credentials, granted)

    def _finalize_auth(
        self, credentials: object, granted_scopes: List[str]
    ) -> None:
        """Validate and store completed OAuth credentials.

        Shared by :meth:`start_auth` (test/injection path where the flow
        already carries credentials) and :meth:`complete_auth` (real web flow
        after the authorization-code exchange).

        Raises :class:`ConnectorError` when consent did not complete or the
        read-only scope was not granted, leaving prior state untouched.
        """
        if credentials is None:
            # Consent has not completed (or was denied). Leave prior state
            # untouched and surface a friendly prompt (Requirement 7.1).
            raise ConnectorError(
                "Connect your Google account to continue. This app requests "
                "read-only access to your Google Sheets and nothing more.",
                source=_SOURCE,
            )

        granted = list(granted_scopes or [])
        if READ_ONLY_SHEETS_SCOPE not in granted:
            # User denied the read-only scope; do not treat as authenticated.
            raise ConnectorError(
                "Read-only access to Google Sheets was not granted. Please "
                "connect your Google account and allow read-only access.",
                source=_SOURCE,
            )

        self._credentials = credentials
        self._granted_scopes = granted
        # Reset any cached client; it will be (re)built lazily on load.
        self._client = None

    def set_credentials(
        self, credentials: object, granted_scopes: Optional[List[str]] = None
    ) -> None:
        """Restore previously obtained OAuth credentials into the connector.

        Lets the app rehydrate a connector across Streamlit reruns from
        credentials held in session memory, without repeating the consent flow.
        When ``granted_scopes`` is not supplied it is inferred from the
        credentials' own ``scopes`` (falling back to the read-only scope).

        Raises :class:`ConnectorError` when the read-only scope is not present,
        mirroring :meth:`_finalize_auth`.
        """
        if granted_scopes is None:
            granted_scopes = list(getattr(credentials, "scopes", None) or [])
            if not granted_scopes and credentials is not None:
                # Credentials without an explicit scope list are assumed to hold
                # exactly the read-only scope this connector ever requests.
                granted_scopes = [READ_ONLY_SHEETS_SCOPE]
        self._finalize_auth(credentials, granted_scopes)

    @property
    def credentials(self) -> object:
        """The stored OAuth credentials (or ``None`` before auth completes)."""
        return self._credentials

    # ------------------------------------------------------------------
    # Readiness
    # ------------------------------------------------------------------
    def is_ready(self) -> bool:
        """True only while OAuth completed with the read-only scope granted AND
        a non-empty spreadsheet reference is present (Requirement 3.3)."""
        oauth_ok = (
            self._credentials is not None
            and READ_ONLY_SHEETS_SCOPE in self._granted_scopes
        )
        has_ref = bool(self._spreadsheet_ref and self._spreadsheet_ref.strip())
        return oauth_ok and has_ref

    # ------------------------------------------------------------------
    # Load
    # ------------------------------------------------------------------
    def load(
        self, spreadsheet_ref: Optional[str] = None, worksheet: Optional[str] = None
    ) -> pandas.DataFrame:
        """Read the referenced sheet/tab into a raw DataFrame.

        When ``spreadsheet_ref``/``worksheet`` are provided they are validated
        and stored (so callers may pass them here directly). Reads the named
        worksheet, or the first worksheet when no name is given. The first row
        is treated as the Header_Row; column names are preserved verbatim and in
        order, and cell values are preserved without transformation. Returns a
        non-null DataFrame, including zero data rows.

        Raises :class:`ConnectorError` for auth-not-completed/denied, an
        invalid/inaccessible reference, or a transient read failure, without
        mutating prior connector state.
        """
        if spreadsheet_ref is not None:
            self._spreadsheet_ref = self._validate_ref(spreadsheet_ref)
        if worksheet is not None:
            self._worksheet = self._validate_worksheet(worksheet)

        # Auth must be complete with the read-only scope (Requirement 7.1).
        if (
            self._credentials is None
            or READ_ONLY_SHEETS_SCOPE not in self._granted_scopes
        ):
            raise ConnectorError(
                "Connect your Google account to continue. This app requests "
                "read-only access to your Google Sheets and nothing more.",
                source=_SOURCE,
            )

        ref = (self._spreadsheet_ref or "").strip()
        if not ref:
            raise ConnectorError(
                "Enter a Google Sheets link or ID to load.",
                source=_SOURCE,
            )

        client = self._get_client()

        spreadsheet = self._open_spreadsheet(client, ref)
        ws = self._select_worksheet(spreadsheet, self._worksheet)
        rows = self._read_values(ws)

        return _rows_to_dataframe(rows)

    def load_all_worksheets(
        self, spreadsheet_ref: Optional[str] = None
    ) -> "dict[str, pandas.DataFrame]":
        """Read every worksheet of the referenced spreadsheet, unmodified.

        Returns a mapping of worksheet title to raw DataFrame (first row as
        header), in the order the tabs appear in the sheet. Error behavior
        matches :meth:`load`.
        """
        if spreadsheet_ref is not None:
            self._spreadsheet_ref = self._validate_ref(spreadsheet_ref)
        if (
            self._credentials is None
            or READ_ONLY_SHEETS_SCOPE not in self._granted_scopes
        ):
            raise ConnectorError(
                "Connect your Google account to continue. This app requests "
                "read-only access to your Google Sheets and nothing more.",
                source=_SOURCE,
            )
        ref = (self._spreadsheet_ref or "").strip()
        if not ref:
            raise ConnectorError(
                "Enter a Google Sheets link or ID to load.", source=_SOURCE
            )
        client = self._get_client()
        spreadsheet = self._open_spreadsheet(client, ref)
        try:
            worksheets = list(spreadsheet.worksheets())
        except Exception as exc:
            if _is_transient_error(exc):
                raise ConnectorError(
                    "The sheet could not be read at this time. Please try "
                    "again.",
                    source=_SOURCE,
                ) from exc
            raise ConnectorError(
                "That Google Sheet could not be read. Check the link or ID and "
                "confirm the signed-in account has access to it.",
                source=_SOURCE,
            ) from exc
        result: "dict[str, pandas.DataFrame]" = {}
        for ws in worksheets:
            title = str(getattr(ws, "title", f"tab {len(result) + 1}"))
            result[title] = _rows_to_dataframe(self._read_values(ws))
        return result

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _get_client(self) -> object:
        if self._client is None:
            try:
                self._client = self._client_factory(self._credentials)
            except Exception as exc:  # pragma: no cover - defensive
                raise ConnectorError(
                    "Could not connect to Google Sheets right now. Please try "
                    "again.",
                    source=_SOURCE,
                ) from exc
        return self._client

    def _open_spreadsheet(self, client: object, ref: str) -> object:
        """Open the spreadsheet by URL or key, mapping failures to ConnectorError."""
        looks_like_url = "://" in ref or ref.strip().startswith("http")
        try:
            if looks_like_url:
                return client.open_by_url(ref)
            return client.open_by_key(ref)
        except ConnectorError:
            raise
        except Exception as exc:
            # Distinguish "not found / no access" (invalid reference) from a
            # transient read failure so the app can guide vs. prompt-retry.
            if _is_transient_error(exc):
                raise ConnectorError(
                    "The sheet could not be read at this time. Please try "
                    "again.",
                    source=_SOURCE,
                ) from exc
            raise ConnectorError(
                "That Google Sheet could not be read. Check the link or ID and "
                "confirm the signed-in account has access to it.",
                source=_SOURCE,
            ) from exc

    def _select_worksheet(self, spreadsheet: object, name: Optional[str]) -> object:
        try:
            if name:
                return spreadsheet.worksheet(name)
            # No worksheet chosen: read the first worksheet.
            get_first = getattr(spreadsheet, "get_worksheet", None)
            if callable(get_first):
                return spreadsheet.get_worksheet(0)
            return spreadsheet.worksheets()[0]
        except ConnectorError:
            raise
        except Exception as exc:
            if _is_transient_error(exc):
                raise ConnectorError(
                    "The sheet could not be read at this time. Please try "
                    "again.",
                    source=_SOURCE,
                ) from exc
            raise ConnectorError(
                "That worksheet could not be read. Check the worksheet name and "
                "confirm the signed-in account has access to the sheet.",
                source=_SOURCE,
            ) from exc

    def _read_values(self, worksheet: object) -> List[Sequence[object]]:
        try:
            values = worksheet.get_all_values()
        except ConnectorError:
            raise
        except Exception as exc:
            if _is_transient_error(exc):
                raise ConnectorError(
                    "The sheet could not be read at this time. Please try "
                    "again.",
                    source=_SOURCE,
                ) from exc
            raise ConnectorError(
                "That Google Sheet could not be read. Check the link or ID and "
                "confirm the signed-in account has access to it.",
                source=_SOURCE,
            ) from exc
        return list(values or [])

    def _read_client_config(self) -> dict:
        """Read OAuth client credentials from Streamlit secrets.

        Raises :class:`ConnectorError` when credentials are absent/unreadable
        (Requirement 8.4).
        """
        secrets = self._secrets
        if secrets is None:
            try:
                import streamlit as st  # imported lazily; optional at import time

                secrets = st.secrets
            except Exception as exc:
                raise ConnectorError(
                    "Google sign-in is not configured. The Google OAuth "
                    "credentials are missing.",
                    source=_SOURCE,
                ) from exc

        try:
            google_oauth = secrets["google_oauth"]
            client_id = google_oauth["client_id"]
            client_secret = google_oauth["client_secret"]
            redirect_uri = google_oauth["redirect_uri"]
        except Exception as exc:
            raise ConnectorError(
                "Google sign-in is not configured. The Google OAuth "
                "credentials are missing or incomplete.",
                source=_SOURCE,
            ) from exc

        if not client_id or not client_secret:
            raise ConnectorError(
                "Google sign-in is not configured. The Google OAuth "
                "credentials are missing or incomplete.",
                source=_SOURCE,
            )

        # Standard installed/web client config shape expected by Google OAuth.
        return {
            "web": {
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uris": [redirect_uri] if redirect_uri else [],
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
            }
        }

    @staticmethod
    def _validate_ref(spreadsheet_ref: Optional[str]) -> Optional[str]:
        if spreadsheet_ref is None:
            return None
        if not isinstance(spreadsheet_ref, str):
            raise ConnectorError(
                "The spreadsheet reference must be text.", source=_SOURCE
            )
        if len(spreadsheet_ref) > MAX_SPREADSHEET_REF_LEN:
            raise ConnectorError(
                "The spreadsheet reference is too long "
                f"(maximum {MAX_SPREADSHEET_REF_LEN} characters).",
                source=_SOURCE,
            )
        return spreadsheet_ref

    @staticmethod
    def _validate_worksheet(worksheet: Optional[str]) -> Optional[str]:
        if worksheet is None:
            return None
        if not isinstance(worksheet, str):
            raise ConnectorError(
                "The worksheet name must be text.", source=_SOURCE
            )
        if len(worksheet) > MAX_WORKSHEET_NAME_LEN:
            raise ConnectorError(
                "The worksheet name is too long "
                f"(maximum {MAX_WORKSHEET_NAME_LEN} characters).",
                source=_SOURCE,
            )
        return worksheet


def _rows_to_dataframe(rows: List[Sequence[object]]) -> pandas.DataFrame:
    """Build a DataFrame from raw sheet rows, first row as the Header_Row.

    - Column names are taken verbatim/in order from the first row.
    - Remaining rows become Data_Rows, values preserved without transformation.
    - An empty sheet (no rows at all) yields a valid empty DataFrame.
    - A header-only sheet yields the columns with zero data rows.
    """
    if not rows:
        return pandas.DataFrame()

    header = list(rows[0])
    data_rows = [list(r) for r in rows[1:]]

    # Guard against ragged rows: pad/truncate data rows to the header width so
    # DataFrame construction never fails while still preserving cell values.
    width = len(header)
    normalized: List[List[object]] = []
    for row in data_rows:
        if len(row) < width:
            row = row + [""] * (width - len(row))
        elif len(row) > width:
            row = row[:width]
        normalized.append(row)

    return pandas.DataFrame(normalized, columns=header)


def _is_transient_error(exc: Exception) -> bool:
    """Best-effort classification of transient/retry-able read failures.

    gspread raises ``APIError`` wrapping an HTTP response; 5xx and 429 are
    treated as transient. Falls back to False (treated as an access/reference
    problem) when the status cannot be determined.
    """
    status = _extract_status_code(exc)
    if status is None:
        return False
    return status == 429 or 500 <= status <= 599


def _extract_status_code(exc: Exception) -> Optional[int]:
    # gspread.exceptions.APIError carries a `response` with a status code.
    response = getattr(exc, "response", None)
    if response is not None:
        code = getattr(response, "status_code", None)
        if isinstance(code, int):
            return code
    code = getattr(exc, "status_code", None)
    if isinstance(code, int):
        return code
    return None


def _default_flow_factory(client_config: dict, scopes: List[str]) -> object:  # pragma: no cover - requires live OAuth
    """Build a real Google OAuth flow requesting only the given scopes.

    Not exercised in unit/property tests (which inject a stub factory); running
    it requires a live browser/consent round-trip.

    Two real-world OAuth quirks are handled here:

    - **Scope drift**: Google frequently returns extra granted scopes (e.g.
      ``openid`` and the userinfo scope) alongside the requested read-only
      Sheets scope. ``oauthlib`` treats this as a scope-change error by default,
      so we relax the environment check for the exchange. The connector still
      verifies the read-only scope is present before treating the user as
      authenticated (see :meth:`_finalize_auth`), so this does not widen access.
    - **Insecure transport for local dev**: ``oauthlib`` refuses a non-HTTPS
      ``redirect_uri``. For local development the redirect is
      ``http://localhost:...``; we enable insecure transport ONLY in that case,
      never for a deployed ``https`` URL.
    """
    import os

    from google_auth_oauthlib.flow import Flow

    redirect_uris = client_config.get("web", {}).get("redirect_uris") or []
    redirect_uri = redirect_uris[0] if redirect_uris else None

    # Allow http ONLY for a localhost redirect (local development). Production
    # uses https and this stays disabled.
    if _is_localhost_redirect(redirect_uri):
        os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"
    # Tolerate Google adding scopes (openid/userinfo) to the granted set; the
    # connector independently enforces that the read-only Sheets scope is present.
    os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")

    # Newer google-auth-oauthlib versions add a PKCE code verifier to the
    # sign-in URL by default. Google redirects back with a new request (and
    # possibly a new Streamlit session), so that verifier is gone when the code
    # is exchanged and Google answers "Missing code verifier". This is a
    # confidential web client (it authenticates with its client secret), for
    # which PKCE is optional, so it is switched off.
    return Flow.from_client_config(
        client_config,
        scopes=scopes,
        redirect_uri=redirect_uri,
        autogenerate_code_verifier=False,
    )


def _is_localhost_redirect(redirect_uri: Optional[str]) -> bool:
    """Return True when ``redirect_uri`` targets http://localhost or 127.0.0.1."""
    if not redirect_uri:
        return False
    lowered = redirect_uri.lower()
    return lowered.startswith("http://localhost") or lowered.startswith(
        "http://127.0.0.1"
    )


def _default_client_factory(credentials: object) -> object:  # pragma: no cover - requires live creds
    """Build a real gspread client authorized with the given credentials."""
    import gspread

    return gspread.authorize(credentials)
