"""Property-based test for read-only Google Sheets loading.

Property 3: Loading is read-only.

Loading never modifies the source. For the Google Sheets connector, the
"source" is the remote spreadsheet reached through an authorized gspread-like
client. This test injects a *recording* stub client (via ``client_factory``)
whose spreadsheet/worksheet objects expose only read methods
(``open_by_url`` / ``open_by_key`` / ``worksheet`` / ``get_worksheet`` /
``worksheets`` / ``get_all_values``) and record every method call. After
:meth:`GoogleSheetsConnector.load`, we assert that:

- ONLY read operations were ever invoked, and
- NO write/mutating operation (``update``, ``append_row``, ``delete``,
  ``batch_update``, ``add_worksheet``, ``clear``, ``update_cell``, ...) was
  ever called on the client, spreadsheet, or worksheet.

Varied sheet data and references (URL vs. key, optional worksheet name,
row/column counts including zero data rows) are exercised via Hypothesis.

Validates: Requirements 5.5, 9.1
"""

from __future__ import annotations

from typing import List, Optional, Sequence

import pandas
from hypothesis import given, settings
from hypothesis import strategies as st

from src.google_sheets_connector import (
    READ_ONLY_SHEETS_SCOPE,
    GoogleSheetsConnector,
)


# --- Recording stubs (no live network) -------------------------------------

# Read-only surface the connector is allowed to touch.
_READ_METHODS = frozenset(
    {
        "open_by_url",
        "open_by_key",
        "worksheet",
        "get_worksheet",
        "worksheets",
        "get_all_values",
    }
)

# A representative set of mutating/write operations that must NEVER be called
# during a read-only load. If the connector (or a regression) ever calls one of
# these, the stub records it and the property fails.
_WRITE_METHODS = frozenset(
    {
        "update",
        "update_cell",
        "update_cells",
        "update_acell",
        "append_row",
        "append_rows",
        "insert_row",
        "insert_rows",
        "delete_row",
        "delete_rows",
        "delete",
        "clear",
        "batch_update",
        "batch_clear",
        "add_worksheet",
        "del_worksheet",
        "duplicate_sheet",
        "resize",
        "share",
        "format",
    }
)


class _CallLog:
    """Shared record of every method call made across the stub graph."""

    def __init__(self) -> None:
        self.calls: List[str] = []

    def record(self, name: str) -> None:
        self.calls.append(name)

    def write_calls(self) -> List[str]:
        return [c for c in self.calls if c in _WRITE_METHODS]

    def read_calls(self) -> List[str]:
        return [c for c in self.calls if c in _READ_METHODS]

    def unknown_calls(self) -> List[str]:
        return [c for c in self.calls if c not in _READ_METHODS]


class _StubWorksheet:
    """A worksheet exposing only read access to its stored values.

    Any attribute access other than the whitelisted read methods returns a
    callable that records the (forbidden) call rather than raising, so the
    property test can report exactly which mutating method was invoked.
    """

    def __init__(self, values: List[Sequence[object]], log: _CallLog) -> None:
        self._values = values
        self._log = log

    def get_all_values(self) -> List[Sequence[object]]:
        self._log.record("get_all_values")
        return self._values

    def __getattr__(self, name: str):
        # Reached only for attributes not defined above (e.g. write methods).
        def _recorder(*args, **kwargs):
            self._log.record(name)
            return None

        return _recorder


class _StubSpreadsheet:
    def __init__(self, worksheets: List[_StubWorksheet], log: _CallLog) -> None:
        self._worksheets = worksheets
        self._log = log

    def worksheet(self, name: str) -> _StubWorksheet:
        self._log.record("worksheet")
        # Name lookup is irrelevant to read-only behavior; return the first.
        return self._worksheets[0]

    def get_worksheet(self, index: int) -> _StubWorksheet:
        self._log.record("get_worksheet")
        return self._worksheets[index]

    def worksheets(self) -> List[_StubWorksheet]:
        self._log.record("worksheets")
        return self._worksheets

    def __getattr__(self, name: str):
        def _recorder(*args, **kwargs):
            self._log.record(name)
            return None

        return _recorder


class _StubClient:
    def __init__(self, spreadsheet: _StubSpreadsheet, log: _CallLog) -> None:
        self._spreadsheet = spreadsheet
        self._log = log

    def open_by_url(self, url: str) -> _StubSpreadsheet:
        self._log.record("open_by_url")
        return self._spreadsheet

    def open_by_key(self, key: str) -> _StubSpreadsheet:
        self._log.record("open_by_key")
        return self._spreadsheet

    def __getattr__(self, name: str):
        def _recorder(*args, **kwargs):
            self._log.record(name)
            return None

        return _recorder


class _StubFlow:
    """Minimal OAuth flow stub exposing what ``start_auth`` inspects."""

    def __init__(self, credentials: object, granted_scopes: List[str]) -> None:
        self.credentials = credentials
        self.granted_scopes = granted_scopes


def _make_connector(values: List[Sequence[object]], log: _CallLog) -> GoogleSheetsConnector:
    """Build an authenticated connector backed by recording stubs."""

    def flow_factory(client_config: dict, scopes: List[str]) -> object:
        return _StubFlow(credentials=object(), granted_scopes=[READ_ONLY_SHEETS_SCOPE])

    def client_factory(credentials: object) -> object:
        worksheet = _StubWorksheet(values, log)
        spreadsheet = _StubSpreadsheet([worksheet], log)
        return _StubClient(spreadsheet, log)

    secrets = {
        "google_oauth": {
            "client_id": "stub-client-id",
            "client_secret": "stub-client-secret",
            "redirect_uri": "https://example.test/callback",
        }
    }
    connector = GoogleSheetsConnector(
        flow_factory=flow_factory, client_factory=client_factory, secrets=secrets
    )
    connector.start_auth()
    return connector


# --- Generators -------------------------------------------------------------

_cell = st.text(
    alphabet=st.characters(min_codepoint=32, max_codepoint=126),
    min_size=0,
    max_size=12,
)


@st.composite
def sheet_values(draw) -> List[List[str]]:
    """Generate raw sheet rows: a header row plus zero-or-more data rows.

    Includes the zero-data-row case (header only) and an occasional fully
    empty sheet.
    """
    include_header = draw(st.booleans())
    if not include_header:
        return []

    n_cols = draw(st.integers(min_value=1, max_value=5))
    header = draw(
        st.lists(_cell, min_size=n_cols, max_size=n_cols, unique=True).filter(
            lambda hs: all(h != "" for h in hs)
        )
    )
    n_rows = draw(st.integers(min_value=0, max_value=8))
    data = draw(
        st.lists(
            st.lists(_cell, min_size=n_cols, max_size=n_cols),
            min_size=n_rows,
            max_size=n_rows,
        )
    )
    return [header] + data


# A spreadsheet reference: either a URL (routes to open_by_url) or a bare key
# (routes to open_by_key). Both are read-only entry points.
_ref = st.one_of(
    st.text(
        alphabet=st.characters(min_codepoint=0x30, max_codepoint=0x7A),
        min_size=1,
        max_size=44,
    ),
    st.builds(
        lambda k: f"https://docs.google.com/spreadsheets/d/{k}/edit",
        st.text(
            alphabet=st.characters(min_codepoint=0x30, max_codepoint=0x7A),
            min_size=1,
            max_size=44,
        ),
    ),
)

_worksheet_name = st.one_of(
    st.none(),
    st.text(
        alphabet=st.characters(min_codepoint=0x30, max_codepoint=0x7A),
        min_size=1,
        max_size=32,
    ),
)


@settings(max_examples=200)
@given(values=sheet_values(), ref=_ref, worksheet=_worksheet_name)
def test_load_issues_only_read_operations(
    values: List[Sequence[object]], ref: str, worksheet: Optional[str]
) -> None:
    """load() must invoke only read operations and never mutate the source.

    Validates: Requirements 5.5, 9.1
    """
    log = _CallLog()
    connector = _make_connector(values, log)
    connector.set_reference(ref, worksheet)

    result = connector.load()

    # Sanity: the load actually produced a DataFrame from the source.
    assert isinstance(result, pandas.DataFrame)

    # No write/mutating method was ever called anywhere in the stub graph.
    assert log.write_calls() == [], (
        f"load() invoked write/mutating operations: {log.write_calls()}"
    )

    # Only whitelisted read operations were invoked (guards against any
    # non-read method being called, even if not in the known write set).
    assert log.unknown_calls() == [], (
        f"load() invoked non-read operations: {log.unknown_calls()}"
    )

    # And the load genuinely exercised the read path (opened + read values).
    assert "get_all_values" in log.read_calls()
    assert any(c in ("open_by_url", "open_by_key") for c in log.read_calls())
