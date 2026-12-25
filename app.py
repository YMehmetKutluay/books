"""Book Dashboard — Streamlit entry point.

This is the fixed main module that Streamlit Community Cloud runs (Requirement
8.5). It renders a clean, minimal landing view: the page title/layout, a data
source selector (Google Sheets or Excel upload), and the current ingestion
status (idle, in-progress, or success with a row count).

The selection/status logic is factored into small pure helpers (no Streamlit
runtime required) so it can be unit-tested directly; ``main`` and
``render_source_selector`` wire those helpers to the Streamlit UI.

Data processing/analytics is out of scope for this iteration; this module only
orchestrates source selection, load status, and (in later tasks) preview.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Mapping, Optional

from src.connectors import ConnectorError
from src.plots_page import render_plots_page

if TYPE_CHECKING:
    import pandas

# ---------------------------------------------------------------------------
# Constants and types
# ---------------------------------------------------------------------------

SourceKey = Literal["google_sheets", "excel"]

PAGE_TITLE = "Book Dashboard"
PAGE_ICON = "📚"
PAGE_LAYOUT = "wide"

# Exactly two data source choices (Requirement 2.1). Ordered so the first entry
# is the default active source (Requirement 2.3).
SOURCE_OPTIONS: "tuple[tuple[str, SourceKey], ...]" = (
    ("Google Sheets", "google_sheets"),
    ("Excel upload", "excel"),
)

# Human-readable label -> source key, and the reverse, derived from the single
# ordered source of truth above.
LABEL_TO_KEY: "dict[str, SourceKey]" = {label: key for label, key in SOURCE_OPTIONS}
KEY_TO_LABEL: "dict[SourceKey, str]" = {key: label for label, key in SOURCE_OPTIONS}

# Ingestion load status states (Requirements 1.3, 1.4, 1.5).
LoadStatus = Literal["idle", "in_progress", "success"]


# ---------------------------------------------------------------------------
# Pure helpers (unit-testable without a Streamlit runtime)
# ---------------------------------------------------------------------------


def source_labels() -> "list[str]":
    """Return the selector labels in display order (exactly two)."""
    return [label for label, _ in SOURCE_OPTIONS]


def default_source() -> SourceKey:
    """Return the source key active by default at startup (Requirement 2.3).

    Exactly one source is active by default; the first configured option.
    """
    return SOURCE_OPTIONS[0][1]


def normalize_source_key(label: str) -> SourceKey:
    """Map a selector label to its canonical source key (Requirement 2.2).

    Returns ``"google_sheets"`` or ``"excel"``.

    Raises:
        ValueError: If ``label`` is not one of the two offered choices.
    """
    try:
        return LABEL_TO_KEY[label]
    except KeyError as exc:
        raise ValueError(f"Unknown data source label: {label!r}") from exc


def label_for_source(source: SourceKey) -> str:
    """Return the display label for a canonical source key."""
    try:
        return KEY_TO_LABEL[source]
    except KeyError as exc:
        raise ValueError(f"Unknown data source key: {source!r}") from exc


def load_status_message(
    status: LoadStatus, row_count: Optional[int] = None
) -> str:
    """Return the user-facing status message for a load state.

    - ``idle``: no load has started and none is in progress (Requirement 1.5).
    - ``in_progress``: a load is running (Requirement 1.3).
    - ``success``: a load completed; the message includes the row count equal
      to the number of Data_Rows in the Active_Dataset (Requirement 1.4).

    Raises:
        ValueError: For an unknown status, or a ``success`` status without a
            non-negative ``row_count``.
    """
    if status == "idle":
        return "No data loaded yet. Choose a source and load your reading log."
    if status == "in_progress":
        return "Loading your data…"
    if status == "success":
        if row_count is None or row_count < 0:
            raise ValueError("success status requires a non-negative row_count")
        noun = "row" if row_count == 1 else "rows"
        return f"Loaded successfully — {row_count} {noun}."
    raise ValueError(f"Unknown load status: {status!r}")


# Fallback guidance appended to error messages by source when the connector's
# own message does not already provide actionable next steps.
_GOOGLE_GUIDANCE = (
    "Connect your Google account and grant read-only access to your Sheets, "
    "then check that the sheet link/ID is correct and shared with that account."
)
_EXCEL_GUIDANCE = (
    "Upload a valid Excel workbook (.xlsx or .xls) and try again."
)


def friendly_connector_message(error: "ConnectorError") -> str:
    """Map a :class:`ConnectorError` to a friendly, user-facing message.

    The connector already crafts source-specific, human-readable messages for
    each failure mode (Google consent prompt with the read-only scope
    explanation, sheet-not-readable guidance, transient retry prompt, and the
    Excel format error listing accepted extensions). This pure helper surfaces
    that message verbatim and appends short source-appropriate guidance when the
    message is empty, so the presentation layer always has actionable text.

    Pure and Streamlit-free so it can be unit-tested directly (Requirements
    7.1, 7.2, 7.3, 7.4).
    """
    message = (getattr(error, "message", None) or str(error) or "").strip()
    if message:
        return message
    source = getattr(error, "source", None)
    if source == "excel":
        return f"The data could not be loaded. {_EXCEL_GUIDANCE}"
    if source == "google_sheets":
        return f"The data could not be loaded. {_GOOGLE_GUIDANCE}"
    return "The data could not be loaded. Please check your source and try again."


# User-facing message shown when a load succeeds but the source has zero
# Data_Rows (Requirement 7.5).
EMPTY_DATASET_MESSAGE = "No records found — the source loaded successfully but has 0 rows."


def is_empty_dataset(df: "pandas.DataFrame") -> bool:
    """Return True when a successfully loaded Active_Dataset has zero Data_Rows.

    A load with zero rows is a success, not an error: the App reports "no
    records found", shows a row count of 0, and keeps the preview visible
    (Requirement 7.5). Pure/Streamlit-free for direct unit testing.
    """
    if df is None:
        return True
    return int(df.shape[0]) == 0


def oauth_credentials_available(secrets: Optional[Mapping]) -> bool:
    """Return True when Google OAuth client credentials are readable.

    Credentials are read ONLY from Streamlit secrets (Requirement 8.3). Returns
    False when the ``google_oauth`` block is absent, unreadable, or missing a
    non-empty ``client_id`` / ``client_secret`` (Requirement 8.4).
    """
    if secrets is None:
        return False
    try:
        google_oauth = secrets["google_oauth"]
        client_id = google_oauth["client_id"]
        client_secret = google_oauth["client_secret"]
    except Exception:
        return False
    return bool(client_id) and bool(client_secret)


# Maximum number of Data_Rows shown in the preview table (Requirement 6.1).
PREVIEW_ROW_LIMIT = 100


def dataframe_preview(df: "pandas.DataFrame") -> "tuple[pandas.DataFrame, int, int]":
    """Compute the preview table and the Active_Dataset's shape.

    Returns a ``(preview, row_count, column_count)`` tuple where:

    - ``preview`` is the first ``PREVIEW_ROW_LIMIT`` Data_Rows of ``df``, with
      column names/order and row order preserved verbatim from the
      Active_Dataset and no processing/analytics transforms applied
      (Requirements 6.1, 6.4).
    - ``row_count`` is the FULL number of Data_Rows in the Active_Dataset — not
      capped at the preview limit (Requirement 6.2).
    - ``column_count`` is the number of columns in the Active_Dataset
      (Requirement 6.3).

    This pure helper carries no Streamlit dependency so it can be unit-tested
    directly. It does not mutate ``df``; the preview is a non-destructive
    ``head`` view.

    Raises:
        TypeError: If ``df`` is None (no Active_Dataset available).
    """
    if df is None:
        raise TypeError("dataframe_preview requires a non-null DataFrame")

    row_count = int(df.shape[0])
    column_count = int(df.shape[1])
    # ``head`` preserves column names/order and source row order verbatim and
    # applies no transforms; it caps only the number of rows shown.
    preview = df.head(PREVIEW_ROW_LIMIT)
    return preview, row_count, column_count


# ---------------------------------------------------------------------------
# Session state
# ---------------------------------------------------------------------------

# Session state keys, centralized so tests and helpers agree on the shape.
STATE_ACTIVE_SOURCE = "active_source"
STATE_ACTIVE_DATASET = "active_dataset"
STATE_LOAD_STATUS = "load_status"
STATE_ROW_COUNT = "row_count"
# Per-source load prerequisites (Requirement 2.3/2.5): each source tracks only
# what it needs to attempt a load.
STATE_GS_SPREADSHEET_REF = "gs_spreadsheet_ref"
STATE_GS_WORKSHEET = "gs_worksheet"
STATE_GS_AUTHENTICATED = "gs_authenticated"
# The end user's OAuth credentials, held only in session memory so they survive
# Streamlit reruns and the redirect round-trip (never persisted to disk/repo).
STATE_GS_CREDENTIALS = "gs_credentials"
# The CSRF state token issued when building the Google auth URL, validated when
# the OAuth callback returns.
STATE_GS_OAUTH_STATE = "gs_oauth_state"
STATE_EXCEL_UPLOADED_FILE = "excel_uploaded_file"

# Per-source load prerequisite keys, grouped so switching sources can clear the
# previously active source's prerequisites without touching the other source's.
# The Active_Dataset (STATE_ACTIVE_DATASET) is shared and always cleared on a
# switch (Requirements 2.4, 2.5).
SOURCE_PREREQUISITE_KEYS: "dict[SourceKey, tuple[str, ...]]" = {
    "google_sheets": (
        STATE_GS_SPREADSHEET_REF,
        STATE_GS_WORKSHEET,
        STATE_GS_AUTHENTICATED,
        STATE_GS_CREDENTIALS,
        STATE_GS_OAUTH_STATE,
    ),
    "excel": (STATE_EXCEL_UPLOADED_FILE,),
}


def initial_session_state() -> dict:
    """Return the default session state for a fresh session.

    Exactly one source is active by default with no dataset loaded and an idle
    status (Requirements 1.5, 2.3). Per-source prerequisites start empty.
    """
    return {
        STATE_ACTIVE_SOURCE: default_source(),
        STATE_ACTIVE_DATASET: None,
        STATE_LOAD_STATUS: "idle",
        STATE_ROW_COUNT: None,
        STATE_GS_SPREADSHEET_REF: None,
        STATE_GS_WORKSHEET: None,
        STATE_GS_AUTHENTICATED: False,
        STATE_GS_CREDENTIALS: None,
        STATE_GS_OAUTH_STATE: None,
        STATE_EXCEL_UPLOADED_FILE: None,
    }


def ensure_session_state(state) -> None:
    """Populate any missing default keys in a mutable session-state mapping.

    Idempotent: existing values are preserved so reruns don't reset progress.
    Accepts Streamlit's ``st.session_state`` or any mutable mapping (tests).
    """
    for key, value in initial_session_state().items():
        if key not in state:
            state[key] = value


def clear_source_prerequisites(state, source: SourceKey) -> None:
    """Reset a single source's load prerequisites to their defaults in ``state``.

    Only touches the prerequisite keys belonging to ``source`` (Requirement
    2.5); the other source's prerequisites and any shared state are left alone.
    Pure aside from the in-place mutation of the passed mapping, so it can be
    exercised with a plain dict in tests.
    """
    defaults = initial_session_state()
    for key in SOURCE_PREREQUISITE_KEYS[source]:
        state[key] = defaults[key]


def switch_active_source(state, new_source: SourceKey) -> bool:
    """Switch the active source in ``state`` to ``new_source``.

    When ``new_source`` differs from the currently active source, this replaces
    the Active_Dataset entirely and clears the previously active source's load
    prerequisites, so only the newly selected source's prerequisites are
    required to attempt the next load (Requirements 2.4, 2.5). The Active_Dataset
    is reset to its empty default, retaining zero Data_Rows from the previously
    active source, and the load status returns to idle with no row count.

    When ``new_source`` equals the current active source, the state is left
    unchanged (no spurious clearing on reruns).

    Returns True when a switch occurred, False otherwise. Pure aside from the
    in-place mutation of the passed mapping, so it can be tested with a dict.
    """
    ensure_session_state(state)
    previous_source: SourceKey = state[STATE_ACTIVE_SOURCE]
    if previous_source == new_source:
        return False

    defaults = initial_session_state()
    # Replace the shared Active_Dataset entirely (Requirement 2.4).
    state[STATE_ACTIVE_DATASET] = defaults[STATE_ACTIVE_DATASET]
    state[STATE_LOAD_STATUS] = defaults[STATE_LOAD_STATUS]
    state[STATE_ROW_COUNT] = defaults[STATE_ROW_COUNT]
    # Clear the previously active source's prerequisites (Requirement 2.5).
    clear_source_prerequisites(state, previous_source)
    # Make the new source active.
    state[STATE_ACTIVE_SOURCE] = new_source
    return True


def apply_successful_load(state, df: "pandas.DataFrame") -> None:
    """Record a successful load's result into ``state``.

    Sets the Active_Dataset to ``df``, marks the status ``success``, and stores
    the row count equal to the number of Data_Rows — including zero rows, which
    is still a success (Requirements 1.4, 7.5). Pure aside from the in-place
    mutation of the passed mapping.
    """
    if df is None:
        raise TypeError("apply_successful_load requires a non-null DataFrame")
    state[STATE_ACTIVE_DATASET] = df
    state[STATE_ROW_COUNT] = int(df.shape[0])
    state[STATE_LOAD_STATUS] = "success"


# ---------------------------------------------------------------------------
# Streamlit UI
# ---------------------------------------------------------------------------


def render_source_selector() -> str:
    """Render the source choice UI and return the selected source key.

    Presents exactly two choices (Google Sheets, Excel upload) and returns the
    canonical key ``"google_sheets"`` or ``"excel"`` (Requirements 1.2, 2.1,
    2.2). Exactly one source is active at any time; the current active source
    from session state is used as the default selection (Requirement 2.3).
    """
    import streamlit as st

    ensure_session_state(st.session_state)

    current_key: SourceKey = st.session_state[STATE_ACTIVE_SOURCE]
    labels = source_labels()
    default_index = labels.index(label_for_source(current_key))

    selected_label = st.radio(
        "Data source",
        options=labels,
        index=default_index,
        horizontal=True,
        help="Choose where your reading log comes from.",
    )
    selected_key = normalize_source_key(selected_label)

    # Keep exactly one source active at any time (Requirement 2.3). When the
    # selection changes, replace the Active_Dataset and clear the previously
    # active source's prerequisites so only the new source's prerequisites are
    # required for the next load (Requirements 2.4, 2.5).
    switch_active_source(st.session_state, selected_key)
    return selected_key


def format_dates_for_display(df: "pandas.DataFrame") -> "pandas.DataFrame":
    """Return a copy with datetime columns shown as ``yyyy-mm-dd`` text."""
    out = df.copy()
    for column in out.columns:
        if str(out[column].dtype).startswith("datetime64"):
            out[column] = out[column].dt.strftime("%Y-%m-%d")
    return out


def render_dataframe_preview(df: "pandas.DataFrame") -> None:
    """Display a preview table and basic metadata for the Active_Dataset.

    Shows the row count and column count for the full Active_Dataset and a
    preview table of up to the first ``PREVIEW_ROW_LIMIT`` Data_Rows, with
    column names/order and row order matching the Active_Dataset verbatim and
    no processing/analytics transforms applied (Requirements 6.1, 6.2, 6.3,
    6.4). When the Active_Dataset has more Data_Rows than the preview limit, a
    caption notes that only the first rows are shown while the reported row
    count still reflects the full dataset.
    """
    import streamlit as st

    preview, row_count, column_count = dataframe_preview(df)

    row_noun = "row" if row_count == 1 else "rows"
    col_noun = "column" if column_count == 1 else "columns"
    col1, col2 = st.columns(2)
    col1.metric("Rows", f"{row_count:,}", help=f"Data rows in the loaded dataset ({row_count} {row_noun}).")
    col2.metric("Columns", f"{column_count:,}", help=f"Columns in the loaded dataset ({column_count} {col_noun}).")

    st.dataframe(
        format_dates_for_display(preview),
        use_container_width=True,
        hide_index=True,
    )

    if row_count > PREVIEW_ROW_LIMIT:
        st.caption(
            f"Showing the first {PREVIEW_ROW_LIMIT} of {row_count:,} rows."
        )


def _render_status(state) -> None:
    """Render the current ingestion status from session state."""
    import streamlit as st

    status: LoadStatus = state.get(STATE_LOAD_STATUS, "idle")
    row_count = state.get(STATE_ROW_COUNT)
    message = load_status_message(status, row_count)

    if status == "success":
        st.success(message)
    elif status == "in_progress":
        st.info(message)
    else:
        st.info(message)


def _handle_load(state, connector) -> None:
    """Drive a connector load and update session state accordingly.

    On success the Active_Dataset is replaced with the loaded DataFrame and the
    status/row count are updated (including the zero-row "no records found"
    case, Requirement 7.5). On a :class:`ConnectorError` the previously loaded
    Active_Dataset is left unchanged and a friendly message is surfaced
    (Requirements 7.1–7.4). Any uploaded file and the Active_Dataset live only
    in ``st.session_state`` (in session memory); nothing is written to disk or
    the repo (Requirements 9.2, 9.3).
    """
    import streamlit as st

    try:
        df = connector.load()
    except ConnectorError as error:
        # Leave any previously loaded Active_Dataset unchanged (Req 7.1–7.4).
        st.error(friendly_connector_message(error))
        return

    apply_successful_load(state, df)

    if is_empty_dataset(df):
        # Zero Data_Rows is a success, not an error: report "no records found",
        # show a row count of 0, and keep the preview visible (Requirement 7.5).
        st.warning(EMPTY_DATASET_MESSAGE)


def _render_excel_source(state) -> None:
    """Render the Excel upload prerequisites UI and drive its load.

    The uploaded file lives only in session memory (Requirements 9.2, 9.3).
    """
    import streamlit as st

    from src.excel_connector import ACCEPTED_EXTENSIONS, ExcelUploadConnector

    uploaded = st.file_uploader(
        "Upload your Excel workbook",
        type=[ext.lstrip(".") for ext in ACCEPTED_EXTENSIONS],
        accept_multiple_files=False,
        help="Accepted formats: .xlsx or .xls (kept only in this session).",
    )
    # Keep the prerequisite in session memory only (Requirement 9.2).
    state[STATE_EXCEL_UPLOADED_FILE] = uploaded

    connector = ExcelUploadConnector(uploaded_file=uploaded)
    if st.button("Load Excel data", disabled=not connector.is_ready()):
        state[STATE_LOAD_STATUS] = "in_progress"
        _handle_load(state, connector)


def _build_google_connector(state):
    """Build a GoogleSheetsConnector, rehydrating stored credentials if present.

    Credentials obtained earlier in the session are held in ``state`` (session
    memory only) and restored here so the connector stays authenticated across
    Streamlit reruns without repeating the consent flow.
    """
    from src.google_sheets_connector import GoogleSheetsConnector

    connector = GoogleSheetsConnector()
    credentials = state.get(STATE_GS_CREDENTIALS)
    if credentials is not None:
        try:
            connector.set_credentials(credentials)
            state[STATE_GS_AUTHENTICATED] = True
        except ConnectorError:
            # Stored credentials are no longer valid; drop them and require a
            # fresh sign-in.
            state[STATE_GS_CREDENTIALS] = None
            state[STATE_GS_AUTHENTICATED] = False
    return connector


def handle_google_oauth_callback(state, query_params) -> bool:
    """Complete Google OAuth if the current request is the redirect callback.

    Returns True when a callback was processed (regardless of success). Reads
    the ``code`` and ``state`` query parameters, validates the CSRF state token,
    exchanges the code for read-only credentials, and stores them in session
    memory. On any failure a friendly message is surfaced and prior state is
    left unchanged.
    """
    import streamlit as st

    code = query_params.get("code")
    if not code:
        return False

    from src.google_sheets_connector import GoogleSheetsConnector

    returned_state = query_params.get("state")
    expected_state = state.get(STATE_GS_OAUTH_STATE)
    if expected_state and returned_state and returned_state != expected_state:
        st.error(
            "Google sign-in could not be verified (state mismatch). Please try "
            "connecting your Google account again."
        )
        # Clear the query params so a rerun doesn't reprocess a stale callback.
        st.query_params.clear()
        return True

    # Reconstruct the full authorization response URL for the token exchange.
    redirect_uri = _google_redirect_uri()
    authorization_response = _authorization_response_url(redirect_uri, query_params)

    connector = GoogleSheetsConnector()
    try:
        connector.complete_auth(authorization_response)
    except ConnectorError as error:
        st.error(friendly_connector_message(error))
        st.query_params.clear()
        return True

    # Persist credentials in session memory only (Requirements 9.2, 9.3).
    state[STATE_GS_CREDENTIALS] = connector.credentials
    state[STATE_GS_AUTHENTICATED] = True
    state[STATE_GS_OAUTH_STATE] = None
    # Clean the URL so refreshes don't attempt to reuse the one-time code.
    st.query_params.clear()
    st.success("Connected to your Google account (read-only Sheets access).")
    return True


def _render_google_source(state, credentials_available: bool) -> None:
    """Render the Google Sheets prerequisites UI and drive its load."""
    import streamlit as st

    spreadsheet_ref = st.text_input(
        "Google Sheets link or ID",
        value=state.get(STATE_GS_SPREADSHEET_REF) or "",
        help="Paste the sheet URL or its ID.",
    )
    worksheet = st.text_input(
        "Worksheet name (optional)",
        value=state.get(STATE_GS_WORKSHEET) or "",
        help="Leave blank to read ALL tabs and combine them on their common columns.",
    )
    state[STATE_GS_SPREADSHEET_REF] = spreadsheet_ref or None
    state[STATE_GS_WORKSHEET] = worksheet or None

    connector = _build_google_connector(state)
    authenticated = bool(state.get(STATE_GS_AUTHENTICATED))

    if not authenticated:
        # Step 1: send the user to Google for consent (read-only scope only).
        st.caption(
            "Sign in with your Google account to grant read-only access to your "
            "Google Sheets. The app never requests write access."
        )
        if credentials_available and st.button("Connect Google account"):
            try:
                auth_url, oauth_state = connector.build_auth_url()
                state[STATE_GS_OAUTH_STATE] = oauth_state
            except ConnectorError as error:
                st.error(friendly_connector_message(error))
            else:
                # Present the consent link. A direct anchor keeps the flow
                # working even where programmatic redirects are restricted.
                st.link_button("Continue to Google sign-in", auth_url)
                st.caption(
                    "You'll return here automatically after granting access."
                )
        return

    # Step 2: authenticated — allow loading the chosen sheet.
    st.success("Google account connected (read-only). Choose a sheet to load.")
    if st.button("Load Google Sheet"):
        state[STATE_LOAD_STATUS] = "in_progress"
        try:
            connector.set_reference(
                state.get(STATE_GS_SPREADSHEET_REF),
                state.get(STATE_GS_WORKSHEET),
            )
        except ConnectorError as error:
            st.error(friendly_connector_message(error))
            return
        if state.get(STATE_GS_WORKSHEET):
            _handle_load(state, connector)
        else:
            _handle_load_all_tabs(state, connector)


def _handle_load_all_tabs(state, connector) -> None:
    """Load every tab of the sheet and combine them on their common columns."""
    import streamlit as st
    from src.reading_log import combine_tabs

    try:
        tabs = connector.load_all_worksheets()
    except ConnectorError as error:
        st.error(friendly_connector_message(error))
        return
    df, warnings = combine_tabs(tabs)
    apply_successful_load(state, df)
    st.caption(f"{len(tabs)} tabbladen gelezen.")
    for warning in warnings:
        st.warning(warning)
    if is_empty_dataset(df):
        st.warning(EMPTY_DATASET_MESSAGE)


def _google_redirect_uri() -> "Optional[str]":
    """Return the configured OAuth redirect URI from Streamlit secrets."""
    secrets = _read_secrets()
    if secrets is None:
        return None
    try:
        return secrets["google_oauth"]["redirect_uri"]
    except Exception:
        return None


def _authorization_response_url(redirect_uri, query_params) -> str:
    """Rebuild the full callback URL (redirect URI + query string).

    google-auth-oauthlib's ``fetch_token`` accepts the full authorization
    response URL and extracts the code/state from it.
    """
    from urllib.parse import urlencode

    pairs = {k: v for k, v in dict(query_params).items()}
    base = redirect_uri or ""
    query = urlencode(pairs)
    if not query:
        return base
    sep = "&" if "?" in base else "?"
    return f"{base}{sep}{query}"


def main() -> None:
    """Render the app and orchestrate data source selection and loading.

    Configures the page (title, layout, icon), renders the landing view with
    the title and the Source_Selector, initializes session state, and shows the
    current ingestion status. If Google OAuth client credentials are absent or
    unreadable from Streamlit secrets, the Google connection is blocked with a
    clear error (Requirements 1.1, 1.2, 1.3, 1.4, 1.5, 2.1, 2.2, 2.3, 8.3, 8.4).
    """
    import streamlit as st

    st.set_page_config(
        page_title=PAGE_TITLE,
        page_icon=PAGE_ICON,
        layout=PAGE_LAYOUT,
    )

    ensure_session_state(st.session_state)

    # If Google redirected back with an authorization code, complete sign-in
    # before rendering so the connected state is reflected immediately.
    handle_google_oauth_callback(st.session_state, st.query_params)

    navigation = st.navigation(
        [
            st.Page(lambda: _data_page(), title="Gegevens", icon="🗂️", default=True),
            st.Page(
                lambda: render_plots_page(st.session_state),
                title="Grafieken",
                icon="📊",
                url_path="grafieken",
            ),
        ]
    )
    navigation.run()


def _data_page() -> None:
    """Page 1: choose a source, load the data and preview it."""
    import streamlit as st

    st.title(f"{PAGE_ICON} {PAGE_TITLE}")
    st.caption("Load and preview your reading log.")

    selected_source = render_source_selector()

    # Render the active source's prerequisites and drive its load. Switching
    # sources (handled in the selector) already replaced the Active_Dataset and
    # cleared the previous source's prerequisites (Requirements 2.4, 2.5).
    if selected_source == "google_sheets":
        # Startup credential check: block the Google connection with a clear
        # error when OAuth client credentials are not configured (Req 8.3, 8.4).
        secrets = _read_secrets()
        credentials_available = oauth_credentials_available(secrets)
        if not credentials_available:
            st.error(
                "Google sign-in is not configured. The Google OAuth client "
                "credentials are missing or unreadable from Streamlit secrets, "
                "so the Google connection is unavailable. Configure them in "
                "Streamlit secrets to use Google Sheets, or choose Excel upload."
            )
        _render_google_source(st.session_state, credentials_available)
    else:
        _render_excel_source(st.session_state)

    _render_status(st.session_state)

    # Keep the preview area visible whenever an Active_Dataset is present,
    # including the zero-row "no records found" case (Requirements 6.x, 7.5).
    active_dataset = st.session_state.get(STATE_ACTIVE_DATASET)
    if active_dataset is not None:
        render_dataframe_preview(active_dataset)


def _read_secrets() -> Optional[Mapping]:
    """Return Streamlit secrets if available, else None.

    Reading secrets never raises here; a missing/unreadable secrets store is
    treated as "credentials not configured" by ``oauth_credentials_available``.
    """
    try:
        import streamlit as st

        return st.secrets
    except Exception:
        return None


if __name__ == "__main__":
    main()
