# Design Document: Book Dashboard

## Overview

Book Dashboard is a Python-based Streamlit application that lets avid readers explore insights about the books they have read. Two end users are targeted at launch: one whose reading log lives in a Google Sheet, and another whose log lives in a local Excel file. Rather than force a single storage model, the app supports two interchangeable data sources — a Google Sheets connector authenticated with the end user's own Google account, and a direct Excel upload — and normalizes both into a Pandas DataFrame that the rest of the app consumes.

The initial scope is intentionally minimal. This design covers a simple, presentable front end plus the ingestion path that gets raw book data into a DataFrame. Data processing and analytics transforms are explicitly out of scope for this iteration; the developer will layer those on separately because the two users structure their data differently. Keeping ingestion cleanly separated from processing means those future transforms can be added without reworking the connectors.

The application is designed for zero-cost deployment on Streamlit Community Cloud, where each user brings their own data at runtime. The repository itself will be initialized as a git repository and connected to a GitHub remote, since Streamlit Community Cloud deploys directly from a GitHub repository.

## Architecture

The app follows a simple layered structure: a presentation layer (Streamlit UI), a data source layer (pluggable connectors), and a thin ingestion boundary that produces a normalized Pandas DataFrame. Processing/analytics is shown as a downstream boundary that is out of scope for this iteration.

```mermaid
graph TD
    subgraph "Streamlit App"
        UI[Presentation Layer<br/>Streamlit UI]
        SEL[Data Source Selector]
        subgraph "Data Source Layer"
            GS[Google Sheets Connector]
            XL[Excel Upload Connector]
        end
        ING[Ingestion Boundary<br/>-> Pandas DataFrame]
        PROC[Processing / Analytics<br/>OUT OF SCOPE]
    end

    User((End User)) --> UI
    UI --> SEL
    SEL -->|Google account| GS
    SEL -->|Upload .xlsx| XL
    GS --> ING
    XL --> ING
    ING -.raw DataFrame.-> PROC
    PROC -.future.-> UI

    GoogleAPI[(Google Sheets API)]
    GS <-->|OAuth + read| GoogleAPI
```

**Deployment view** — the app runs as a single Streamlit process on Streamlit Community Cloud, sourced from GitHub. End users authenticate to Google directly (their data never needs to be committed to the repo), or upload an Excel file that lives only in the session.

```mermaid
graph LR
    Dev[Developer] -->|git push| GH[(GitHub Repo)]
    GH -->|auto deploy| SCC[Streamlit Community Cloud]
    SCC -->|serves app| Browser[End User Browser]
    Browser -->|OAuth consent| Google[(Google account)]
    Browser -->|file upload| SCC
```

## Components and Interfaces

### Component 1: Streamlit App Entry (`app.py`)

**Purpose**: The single entry point Streamlit runs. Renders the front end, drives the data source selection, invokes the appropriate connector, and displays the resulting DataFrame (e.g., a preview table and basic record count).

**Responsibilities**:
- Configure page (title, layout, icon) and render a clean, minimal landing view.
- Let the user pick a data source (Google Sheets or Excel upload).
- Delegate loading to the selected connector and hold the resulting DataFrame in session state.
- Show ingestion status (loading, success with row count, or a friendly error).
- Provide a preview of the loaded data (raw, unprocessed).

**Interface** (Python, signatures only — no processing logic):
```python
def main() -> None:
    """Render the app and orchestrate data source selection and loading."""

def render_source_selector() -> str:
    """Render source choice UI; return the selected source key ('google_sheets' | 'excel')."""

def render_dataframe_preview(df: pandas.DataFrame) -> None:
    """Display a preview table and basic metadata (row/column counts) for the loaded data."""
```

### Component 2: Data Source Connector (shared contract)

**Purpose**: A common contract both connectors satisfy so the app can treat them interchangeably. Each connector is responsible for authenticating/accessing its source and returning a raw Pandas DataFrame.

**Interface**:
```python
class DataSourceConnector(Protocol):
    def is_ready(self) -> bool:
        """Return True when the connector has everything it needs to load (e.g., auth complete, file present)."""

    def load(self) -> pandas.DataFrame:
        """Fetch data from the source and return it as a raw Pandas DataFrame."""
```

**Responsibilities**:
- Encapsulate source-specific access details behind a uniform `load()` call.
- Return data as-is (no cleaning/normalization of column meaning beyond DataFrame construction).
- Surface a clear, typed error when access or parsing fails.

### Component 3: Google Sheets Connector

**Purpose**: Authenticate with the end user's own Google account via OAuth and read a chosen Google Sheet into a DataFrame.

**Responsibilities**:
- Initiate Google OAuth consent flow scoped to read-only spreadsheet access.
- Accept a spreadsheet identifier (URL or ID) and optional worksheet/tab name from the user.
- Read the sheet's values and construct a Pandas DataFrame (first row treated as headers).
- Handle auth-not-completed and sheet-not-accessible states gracefully.

**Interface**:
```python
class GoogleSheetsConnector:  # implements DataSourceConnector
    def start_auth(self) -> None:
        """Begin/refresh the end user's Google OAuth session (read-only Sheets scope)."""

    def is_ready(self) -> bool: ...

    def load(self, spreadsheet_ref: str, worksheet: str | None = None) -> pandas.DataFrame:
        """Read the referenced sheet/tab into a DataFrame."""
```

### Component 4: Excel Upload Connector

**Purpose**: Accept a user-uploaded `.xlsx`/`.xls` file and read it into a DataFrame.

**Responsibilities**:
- Present a file uploader restricted to Excel file types.
- Read the uploaded file into a Pandas DataFrame (first row treated as headers, selectable sheet if multiple).
- Handle empty, unreadable, or wrong-format files with a clear error.

**Interface**:
```python
class ExcelUploadConnector:  # implements DataSourceConnector
    def set_file(self, uploaded_file) -> None:
        """Store the uploaded file object provided by the Streamlit file uploader."""

    def is_ready(self) -> bool: ...

    def load(self, sheet_name: str | int = 0) -> pandas.DataFrame:
        """Read the uploaded Excel file into a DataFrame."""
```

## Data Models

At this scope the app treats book data as a generic tabular structure rather than a strict schema, because the two users store their data differently and processing is out of scope. The connectors produce a raw Pandas DataFrame; the app only relies on it being a well-formed table.

### Model 1: RawBookData (conceptual)

Represented as a `pandas.DataFrame`. Rows are individual book entries; columns come directly from the source (Google Sheet header row or Excel header row). No column is required by this iteration, but the reading-insights use case expects columns broadly resembling:

| Concept | Typical column | Notes |
|---------|----------------|-------|
| Title | `title` / `Book` | Not enforced this iteration |
| Author | `author` / `Author` | Enables author insights later |
| Date read | `date_read` / `Finished` | Enables "books per year" later |

**Validation Rules** (ingestion-level only):
- The loaded object MUST be a non-null `pandas.DataFrame`.
- An empty sheet/file (zero data rows) is loaded successfully but flagged to the user as "no records found".
- Column names are preserved verbatim from the source header row; no renaming at ingestion.

### Model 2: DataSourceSelection

```python
@dataclass
class DataSourceSelection:
    source: Literal["google_sheets", "excel"]
    # Google Sheets specifics (present only when source == "google_sheets")
    spreadsheet_ref: str | None = None
    worksheet: str | None = None
    # Excel specifics (present only when source == "excel")
    uploaded_file: object | None = None
```

**Validation Rules**:
- Exactly one source is active at a time.
- For `google_sheets`: OAuth must be complete and `spreadsheet_ref` provided before loading.
- For `excel`: an uploaded file must be present before loading.

## Correctness Properties

### Property 1: Successful load always yields a DataFrame

For any successful load from either connector, the result is a `pandas.DataFrame` (never `None`).

**Validates: Requirements 5.1, 3.4, 4.3**

### Property 2: Source prerequisites are independent

Selecting a data source and completing its prerequisites (auth + reference, or uploaded file) is sufficient to attempt a load; no other source's prerequisites are required.

**Validates: Requirements 2.5, 3.3, 4.2**

### Property 3: Loading is read-only

Loading never modifies the source: the Google Sheet and the uploaded Excel file are unchanged by the app.

**Validates: Requirements 5.5, 9.1**

### Property 4: Column names are preserved

Column names in the resulting DataFrame match the source header row exactly (no ingestion-time renaming).

**Validates: Requirements 5.2, 3.4, 4.3**

### Property 5: Switching sources replaces the active dataset

Switching data sources replaces the active dataset rather than merging it, so the previewed data always corresponds to the currently selected source.

**Validates: Requirements 2.4**

## Error Handling

### Error Scenario 1: Google OAuth not completed / denied

**Condition**: The user has not completed Google consent, or denied the read-only scope.
**Response**: Loading is blocked; the app shows a prompt to connect the Google account and an explanation of the read-only scope requested.
**Recovery**: User re-initiates the consent flow; on success the connector becomes ready.

### Error Scenario 2: Google Sheet not accessible

**Condition**: The provided spreadsheet reference is invalid, or the authenticated account lacks access.
**Response**: A clear message indicating the sheet could not be read, with guidance to check the URL/ID and that the sheet is accessible by the signed-in account.
**Recovery**: User corrects the reference or shares the sheet with their account, then retries.

### Error Scenario 3: Invalid or unreadable Excel file

**Condition**: Uploaded file is not a valid Excel workbook, is corrupt, or cannot be parsed.
**Response**: A friendly error stating the file could not be read as Excel, listing accepted formats.
**Recovery**: User uploads a valid `.xlsx`/`.xls` file.

### Error Scenario 4: Empty dataset

**Condition**: The source loads successfully but contains no data rows.
**Response**: The app reports "no records found" rather than an error, keeping the preview area visible.
**Recovery**: User points to a populated sheet/file.

## Testing Strategy

### Unit Testing Approach
- Test each connector's `is_ready()` state logic (missing auth, missing file, missing reference).
- Test that `load()` returns a DataFrame for well-formed inputs and raises a clear, typed error for malformed inputs, using fixture sheets/files.
- Test the source selector returns the expected source key and that switching sources clears prior state.

### Property-Based Testing Approach
- Property: for any valid tabular fixture (varying row/column counts, including zero rows), a successful `load()` yields a DataFrame whose column names equal the source header row and whose row count equals the number of source data rows.
- **Property Test Library**: Hypothesis.

### Integration Testing Approach
- End-to-end Excel path: upload a fixture workbook through the app and assert the preview reflects its shape.
- Google Sheets path: exercise against a mocked/stubbed Sheets client to validate the auth-gated load flow without live network calls.

## Security Considerations

- Google access uses the **end user's own** Google account via OAuth with a **read-only** Sheets scope; the app requests the minimum access needed.
- No end-user spreadsheet data or credentials are committed to the repository; uploaded Excel files live only in the app session.
- OAuth client secrets / any API credentials required for the Sheets integration are stored via Streamlit Community Cloud's secrets management, not in source control.
- `.gitignore` excludes local data files, virtual environments, and secrets so nothing sensitive is pushed to GitHub.

## Dependencies

- **Python 3.x**
- **Streamlit** — UI framework and deployment target (Streamlit Community Cloud, free tier).
- **Pandas** — DataFrame construction and preview.
- **openpyxl** (and/or `xlrd`) — Excel file reading backend for Pandas.
- **Google auth + Sheets access** — Google OAuth libraries and a Sheets client (e.g., `google-auth`, `google-auth-oauthlib`, and a Sheets access library such as `gspread` or the Google API client).
- **Git + GitHub** — repository hosting and the deploy source for Streamlit Community Cloud.

## Deployment & Repository Setup Considerations

- Initialize the project directory as a git repository and connect it to a GitHub remote; Streamlit Community Cloud deploys directly from GitHub.
- Include a `requirements.txt` pinning the dependencies above so the cloud build is reproducible.
- Provide a `.gitignore` covering `__pycache__/`, virtual environments, local `*.xlsx` data, and `.streamlit/secrets.toml`.
- Configure Google OAuth client credentials through Streamlit secrets management in the deployed environment rather than committing them.
- Keep `app.py` at the repository root (or a clearly configured main module) so Streamlit Community Cloud can locate the entry point.
