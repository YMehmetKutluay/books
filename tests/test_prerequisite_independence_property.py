"""Property-based tests for source-prerequisite independence.

Exercises the design's **Property 2: Source prerequisites are independent**.

Selecting a data source and completing *its own* prerequisites is sufficient
to reach a ready-to-load state; no other source's prerequisites are required.
Concretely:

- :class:`src.google_sheets_connector.GoogleSheetsConnector` becomes ready once
  OAuth completes with the read-only scope granted AND a non-empty
  ``spreadsheet_ref`` is set (Requirement 3.3). We satisfy auth with an
  injected ``flow_factory`` / ``secrets`` stub so no live network is used.
- :class:`src.excel_connector.ExcelUploadConnector` becomes ready once an
  uploaded file is present (Requirement 4.2).

These tests assert that each connector's ``is_ready()`` verdict depends only on
its own prerequisites and is unaffected by whatever state the *other*
connector happens to be in (Requirement 2.5).

Validates: Requirements 2.5, 3.3, 4.2
"""

from __future__ import annotations

from io import BytesIO
from typing import List, Optional

from hypothesis import given, settings
from hypothesis import strategies as st

from src.excel_connector import ExcelUploadConnector
from src.google_sheets_connector import (
    READ_ONLY_SHEETS_SCOPE,
    GoogleSheetsConnector,
)


# --- Stubs (no live network) ------------------------------------------------


class _StubFlow:
    """Minimal OAuth flow stub exposing what ``start_auth`` inspects."""

    def __init__(self, credentials: object, granted_scopes: List[str]) -> None:
        self.credentials = credentials
        self.granted_scopes = granted_scopes


def _make_authenticated_google_connector() -> GoogleSheetsConnector:
    """Build a GoogleSheetsConnector whose OAuth prerequisite is satisfied.

    Uses an injected flow factory that reports completed consent with the
    read-only scope granted, and injected secrets so no Streamlit runtime or
    network is needed.
    """

    def flow_factory(client_config: dict, scopes: List[str]) -> object:
        # Grant exactly the read-only scope the connector requested.
        return _StubFlow(credentials=object(), granted_scopes=[READ_ONLY_SHEETS_SCOPE])

    secrets = {
        "google_oauth": {
            "client_id": "stub-client-id",
            "client_secret": "stub-client-secret",
            "redirect_uri": "https://example.test/callback",
        }
    }
    connector = GoogleSheetsConnector(flow_factory=flow_factory, secrets=secrets)
    connector.start_auth()
    return connector


# --- Generators -------------------------------------------------------------

# Non-empty spreadsheet references (with surrounding whitespace variants) that
# satisfy the Google reference prerequisite.
_nonempty_ref = st.text(
    alphabet=st.characters(min_codepoint=0x21, max_codepoint=0x7E),
    min_size=1,
    max_size=64,
).map(lambda s: s)

# Arbitrary "other source" file states for the Excel connector: either absent
# (None) or a present file-like object.
_excel_file_state = st.one_of(
    st.none(),
    st.builds(lambda b: BytesIO(b), st.binary(min_size=0, max_size=32)),
)


# --- Property: Google readiness is independent of Excel state ---------------


@settings(max_examples=200)
@given(spreadsheet_ref=_nonempty_ref, excel_state=_excel_file_state)
def test_google_readiness_independent_of_excel_state(
    spreadsheet_ref: str, excel_state: Optional[BytesIO]
) -> None:
    """Property 2 (Google side).

    Once Google's own prerequisites (auth + non-empty ref) are satisfied,
    ``is_ready()`` is True regardless of whether the Excel connector has a file.

    Validates: Requirements 2.5, 3.3
    """
    google = _make_authenticated_google_connector()
    google.set_reference(spreadsheet_ref)

    # The "other" source may be in any state; it must not influence Google.
    excel = ExcelUploadConnector()
    excel.set_file(excel_state)

    assert google.is_ready() is True


# --- Property: Excel readiness is independent of Google state ---------------


@st.composite
def _google_state(draw) -> "tuple[bool, Optional[str]]":
    """Generate a varied Google connector state: (do_auth, ref).

    do_auth: whether OAuth consent has completed.
    ref: an optional spreadsheet reference (may be None or empty-ish).
    """
    do_auth = draw(st.booleans())
    ref = draw(
        st.one_of(
            st.none(),
            st.just(""),
            st.just("   "),
            st.text(
                alphabet=st.characters(min_codepoint=0x21, max_codepoint=0x7E),
                min_size=1,
                max_size=64,
            ),
        )
    )
    return do_auth, ref


@settings(max_examples=200)
@given(google_state=_google_state(), file_bytes=st.binary(min_size=0, max_size=32))
def test_excel_readiness_independent_of_google_state(
    google_state, file_bytes: bytes
) -> None:
    """Property 2 (Excel side).

    Once Excel's own prerequisite (uploaded file present) is satisfied,
    ``is_ready()`` is True regardless of the Google connector's auth/ref state.

    Validates: Requirements 2.5, 4.2
    """
    do_auth, ref = google_state

    # Put the "other" source (Google) into an arbitrary state.
    if do_auth:
        google = _make_authenticated_google_connector()
    else:
        google = GoogleSheetsConnector(secrets={})
    if ref is not None:
        google.set_reference(ref)

    excel = ExcelUploadConnector()
    excel.set_file(BytesIO(file_bytes))

    assert excel.is_ready() is True


# --- Property: absent own-prerequisite keeps a source not-ready -------------


@settings(max_examples=100)
@given(excel_state=_excel_file_state)
def test_google_not_ready_without_reference_regardless_of_excel(
    excel_state: Optional[BytesIO],
) -> None:
    """Complementary check: authenticated but ref-less Google stays not-ready,
    and the Excel connector's state cannot flip that verdict.

    Validates: Requirements 2.5, 3.3
    """
    google = _make_authenticated_google_connector()  # auth done, no reference set

    excel = ExcelUploadConnector()
    excel.set_file(excel_state)

    assert google.is_ready() is False


@settings(max_examples=100)
@given(google_state=_google_state())
def test_excel_not_ready_without_file_regardless_of_google(google_state) -> None:
    """Complementary check: a file-less Excel connector stays not-ready, and the
    Google connector's state cannot flip that verdict.

    Validates: Requirements 2.5, 4.2
    """
    do_auth, ref = google_state

    if do_auth:
        google = _make_authenticated_google_connector()
    else:
        google = GoogleSheetsConnector(secrets={})
    if ref is not None:
        google.set_reference(ref)

    excel = ExcelUploadConnector()  # no file set

    assert excel.is_ready() is False
