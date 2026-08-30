# Implementation Plan: Book Dashboard

## Overview

This plan implements the minimal Book Dashboard: a Streamlit front end plus two interchangeable data-ingestion connectors (Google Sheets via end-user read-only OAuth, and Excel upload) that load raw data into a Pandas DataFrame. Data processing/analytics is out of scope. The plan is incremental: it starts with repository/deployment scaffolding, then the shared connector contract, then each connector, then the app wiring (selector, preview, status, error/empty handling), and finally integration wiring and tests. Property-based tests use Hypothesis and validate the design's Correctness Properties; unit and integration tests follow the design's Testing Strategy.

Implementation language: **Python** (Streamlit), as specified in the design.

## Tasks

- [x] 1. Initialize repository scaffolding and deployment configuration
  - [x] 1.1 Create project scaffolding and dependency pinning
    - Initialize the directory as a git repository (`git init`) at the repo root
    - Create `requirements.txt` listing every runtime dependency (streamlit, pandas, openpyxl, google-auth, google-auth-oauthlib, gspread or Google API client, hypothesis for tests) each pinned to an exact version
    - Create `.gitignore` excluding `__pycache__/`, virtual environments, local Excel data files (`*.xlsx`, `*.xls`), and `.streamlit/secrets.toml`
    - Create a `.streamlit/secrets.toml.example` documenting the expected Google OAuth client credential keys (without real values)
    - Create the empty `app.py` entry point at the repo root so Streamlit Community Cloud can locate the main module
    - Create `src/` package directory with `__init__.py` for connectors
    - _Requirements: 8.1, 8.2, 8.5, 9.4_

  - [x] 1.2 Connect the repository to a GitHub remote
    - Add a GitHub remote and push the initial commit to a new branch (not directly to main unless the repo is empty and the user requests it)
    - Verify the remote is set so Streamlit Community Cloud can deploy from GitHub
    - _Requirements: 8.5_

- [ ] 2. Implement the shared data source contract
  - [x] 2.1 Define the DataSourceConnector Protocol and selection model
    - In `src/connectors.py`, define the `DataSourceConnector` Protocol with `is_ready() -> bool` and `load() -> pandas.DataFrame`
    - Define the `DataSourceSelection` dataclass (`source: Literal["google_sheets","excel"]`, optional `spreadsheet_ref`, `worksheet`, `uploaded_file`)
    - Define a typed connector error class for surfacing access/parse failures
    - _Requirements: 5.1, 2.1_

  - [-]* 2.2 Write unit tests for the selection model
    - Test that exactly one source is active and that selection normalizes to keys `google_sheets` / `excel`
    - _Requirements: 2.1, 2.2_

- [x] 3. Implement the Excel upload connector
  - [x] 3.1 Implement ExcelUploadConnector
    - In `src/excel_connector.py`, implement `set_file(uploaded_file)`, `is_ready()`, and `load(sheet_name=0)`
    - `is_ready()` returns True only while an accepted uploaded Excel file is present, False otherwise
    - `load()` reads the selected worksheet via Pandas/openpyxl, treating the first row as the Header_Row, preserving column names verbatim and left-to-right order, preserving cell values without transformation, and returning a non-null DataFrame (including zero data rows)
    - When the workbook has multiple worksheets and none is chosen, read the first worksheet
    - Raise the typed connector error with a friendly message (listing accepted `.xlsx` / `.xls`) when the file cannot be read as Excel
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 5.1, 5.2, 5.3, 5.4, 5.5, 7.4_

  - [-]* 3.2 Write property test for faithful ingestion (Excel)
    - **Property 4: Column names are preserved**
    - **Property 1: Successful load always yields a DataFrame**
    - Using Hypothesis, generate valid tabular fixtures (varying row/column counts including zero rows); assert `load()` yields a DataFrame whose column names equal the source Header_Row (verbatim, in order) and whose row count equals the number of Data_Rows
    - **Validates: Requirements 5.1, 5.2, 5.3, 4.3**

  - [-]* 3.3 Write property test for read-only loading (Excel)
    - **Property 3: Loading is read-only**
    - Using Hypothesis, assert that calling `load()` leaves the source file bytes unchanged
    - **Validates: Requirements 5.5**

  - [-]* 3.4 Write unit tests for ExcelUploadConnector
    - Test `is_ready()` state logic (no file vs file present)
    - Test error on invalid/corrupt/wrong-format file and first-worksheet fallback for multi-sheet workbooks
    - _Requirements: 4.2, 4.4, 7.4_

- [x] 4. Implement the Google Sheets connector
  - [x] 4.1 Implement GoogleSheetsConnector
    - In `src/google_sheets_connector.py`, implement `start_auth()`, `is_ready()`, and `load(spreadsheet_ref, worksheet=None)`
    - `start_auth()` begins/refreshes the end user's Google OAuth session requesting only the read-only Sheets scope, reading client credentials from Streamlit secrets
    - Accept a `spreadsheet_ref` up to 2,048 chars and an optional `worksheet` name up to 100 chars
    - `is_ready()` returns True only while OAuth completed with read-only scope AND a non-empty `spreadsheet_ref` is present
    - `load()` reads the named worksheet (or the first worksheet when none provided), treats the first row as the Header_Row, preserves column names verbatim/order and cell values, and returns a non-null DataFrame (including zero data rows)
    - Raise the typed connector error for auth-not-completed/denied, invalid/inaccessible reference, and transient read failure (retry-able), leaving prior state untouched
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 5.1, 5.2, 5.3, 5.4, 5.5, 9.1_

  - [-]* 4.2 Write property test for source-prerequisite independence
    - **Property 2: Source prerequisites are independent**
    - Using Hypothesis, assert that once a connector's own prerequisites are satisfied (auth + ref, or uploaded file) `is_ready()` is True regardless of the other source's state
    - **Validates: Requirements 2.5, 3.3, 4.2**

  - [ ]* 4.3 Write property test for read-only Google load
    - **Property 3: Loading is read-only**
    - Using Hypothesis with a stubbed Sheets client, assert `load()` issues only read operations and never mutates the source
    - **Validates: Requirements 5.5, 9.1**

  - [ ]* 4.4 Write unit tests for GoogleSheetsConnector
    - Test `is_ready()` state logic (missing auth, missing ref) and that only the read-only scope is requested
    - Test error handling for consent-not-completed/denied, invalid/inaccessible reference, and transient read failure, using a mocked/stubbed Sheets client
    - _Requirements: 3.1, 3.3, 7.1, 7.2, 7.3, 9.1_

- [~] 5. Checkpoint - Ensure connector tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 6. Implement the Streamlit front end and wire in connectors
  - [~] 6.1 Implement page config, source selector, and status states in app.py
    - Implement `main()` and `render_source_selector() -> str` in `app.py`
    - Configure page (title, layout, icon) and render the landing view showing the title, layout, and Source_Selector
    - Offer exactly two choices (Google Sheets, Excel upload) returning `google_sheets` / `excel`; set exactly one source active by default and keep exactly one active at any time
    - Hold the Active_Dataset and per-source load prerequisites in `st.session_state`
    - Display idle status when no load has started, in-progress status while loading, and success status (with row count) on completion
    - Block the Google connection with a clear error if OAuth client credentials are absent/unreadable from Streamlit secrets at startup
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 2.1, 2.2, 2.3, 8.3, 8.4_

  - [~] 6.2 Implement data preview rendering
    - Implement `render_dataframe_preview(df)` in `app.py`
    - Display a preview table showing up to the first 100 Data_Rows with column names/order and row order matching the Active_Dataset verbatim, without processing/analytics transforms
    - Display row count and column count for the Active_Dataset
    - _Requirements: 6.1, 6.2, 6.3, 6.4_

  - [~] 6.3 Wire source switching, error surfacing, and empty-data handling
    - Connect the selector to instantiate/select the matching connector and drive its load
    - On switching sources, replace the Active_Dataset entirely and clear the previous source's prerequisites and dataset so only the new source's prerequisites are required
    - Surface connector errors as friendly messages (Google consent prompt with scope explanation; sheet-not-readable guidance; retry prompt; Excel format error) while leaving any previously loaded Active_Dataset unchanged
    - On successful load with zero Data_Rows, report "no records found", show row count 0, and keep the preview area visible
    - Ensure uploaded files and the Active_Dataset live only in session memory (no persistence to disk or repo)
    - _Requirements: 2.4, 2.5, 7.1, 7.2, 7.3, 7.4, 7.5, 9.2, 9.3_

  - [ ]* 6.4 Write property test for source switching
    - **Property 5: Switching sources replaces the active dataset**
    - Using Hypothesis, assert that after switching sources the Active_Dataset retains zero rows from the previously active source
    - **Validates: Requirements 2.4**

  - [ ]* 6.5 Write unit tests for selector and status rendering
    - Test that the selector returns the expected source key and that switching clears prior state
    - Test idle/in-progress/success status transitions and the empty-data "no records found" path
    - _Requirements: 1.3, 1.4, 1.5, 2.2, 2.5, 7.5_

- [ ] 7. Integration tests and final wiring
  - [ ]* 7.1 Write Excel end-to-end integration test
    - Drive the app path with a fixture workbook and assert the preview reflects its shape (row/column counts, preserved column names)
    - _Requirements: 4.3, 5.2, 6.1, 6.2, 6.3_

  - [ ]* 7.2 Write Google Sheets integration test with a stubbed client
    - Exercise the auth-gated load flow against a mocked/stubbed Sheets client (no live network) and assert the preview reflects the returned shape
    - _Requirements: 3.3, 3.4, 3.5, 5.2, 6.1_

- [~] 8. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP.
- Each task references specific requirements (granular sub-requirement clauses) for traceability.
- Checkpoints ensure incremental validation.
- Property-based tests (Hypothesis) validate the design's universal Correctness Properties; unit and integration tests validate specific examples, edge cases, and end-to-end flows.
- Data processing/analytics is out of scope for this iteration; connectors return raw DataFrames only.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2", "2.1"] },
    { "id": 2, "tasks": ["2.2", "3.1", "4.1"] },
    { "id": 3, "tasks": ["3.2", "3.3", "3.4", "4.2", "4.3", "4.4"] },
    { "id": 4, "tasks": ["6.1"] },
    { "id": 5, "tasks": ["6.2", "6.3"] },
    { "id": 6, "tasks": ["6.4", "6.5", "7.1", "7.2"] }
  ]
}
```
