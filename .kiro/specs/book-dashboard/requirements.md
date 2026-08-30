# Requirements Document

## Introduction

Book Dashboard is a Python-based Streamlit application that lets avid readers load and preview their reading log. The initial scope is intentionally minimal: a clean, presentable front end plus the ingestion path that gets raw book data into a Pandas DataFrame. Two interchangeable data sources are supported at launch — a Google Sheets connector authenticated with the end user's own Google account (read-only), and a direct Excel file upload. Both sources are normalized into a raw Pandas DataFrame that the rest of the app consumes. Data processing and analytics transforms are explicitly out of scope for this iteration. The app is designed for zero-cost deployment on Streamlit Community Cloud, sourced from a GitHub repository.

## Glossary

- **App**: The Book Dashboard Streamlit application as a whole, including its presentation and ingestion behavior.
- **Source_Selector**: The UI component that lets the end user choose the active data source.
- **Google_Sheets_Connector**: The connector that authenticates with the end user's Google account and reads a Google Sheet into a DataFrame.
- **Excel_Connector**: The connector that reads a user-uploaded Excel workbook into a DataFrame.
- **Connector**: Either the Google_Sheets_Connector or the Excel_Connector; both satisfy a shared load contract.
- **DataFrame**: A Pandas DataFrame produced by a connector, holding the raw loaded book data.
- **Active_Dataset**: The DataFrame currently held in session state and shown in the preview, corresponding to the currently selected data source.
- **End_User**: A person using the deployed App to load and preview their own reading log.
- **Data_Row**: A single non-header row of source data corresponding to one book entry.
- **Header_Row**: The first row of the source, treated as column names.
- **Read_Only_Scope**: The Google OAuth scope granting read-only access to spreadsheets.
- **Spreadsheet_Ref**: A Google Sheets URL or identifier supplied by the End_User.

## Requirements

### Requirement 1: Application front end

**User Story:** As a reader, I want a clean, minimal front end, so that I can load and preview my reading log without a complicated interface.

#### Acceptance Criteria

1. WHEN the App starts, THE App SHALL render a landing view that displays the configured page title, applies the configured page layout, and shows the Source_Selector.
2. THE App SHALL present the Source_Selector offering the two supported data sources for choosing a data source.
3. WHILE a load is in progress, THE App SHALL display a visible in-progress loading status that remains shown until the load either completes successfully or fails.
4. WHEN a load completes successfully, THE App SHALL display a success status that includes a row count equal to the number of Data_Rows in the Active_Dataset.
5. WHILE no load has started and none is in progress, THE App SHALL display an idle status indicating that no data has been loaded yet.

### Requirement 2: Data source selection

**User Story:** As a reader, I want to choose whether my data comes from Google Sheets or an Excel upload, so that I can use whichever storage matches my reading log.

#### Acceptance Criteria

1. THE Source_Selector SHALL offer exactly two data source choices: Google Sheets and Excel upload.
2. WHEN the End_User selects a data source, THE Source_Selector SHALL return the selected source key as either `google_sheets` or `excel`.
3. WHEN the App starts, THE App SHALL set exactly one of the two data sources as the active data source by default, and THE App SHALL treat exactly one data source as active at any subsequent time.
4. WHEN the End_User switches from the active data source to the other data source, THE App SHALL replace the Active_Dataset entirely with data from the newly selected source, retaining zero Data_Rows from the previously active source.
5. WHEN the End_User switches from the active data source to the other data source, THE App SHALL clear the previously active source's load prerequisites and its Active_Dataset so that only the newly selected source's prerequisites are required to attempt the next load.

### Requirement 3: Google Sheets connector

**User Story:** As a reader whose log lives in a Google Sheet, I want to connect my own Google account and load a chosen sheet, so that I can preview my reading data.

#### Acceptance Criteria

1. WHEN the End_User initiates the Google connection, THE Google_Sheets_Connector SHALL start a Google OAuth consent flow requesting the Read_Only_Scope.
2. THE Google_Sheets_Connector SHALL accept from the End_User a Spreadsheet_Ref of up to 2,048 characters and an optional worksheet name of up to 100 characters.
3. WHILE the OAuth flow has completed with the Read_Only_Scope granted AND a non-empty Spreadsheet_Ref is provided, THE Google_Sheets_Connector SHALL report that it is ready to load.
4. WHEN the End_User requests a load and the End_User has provided a worksheet name, THE Google_Sheets_Connector SHALL read the worksheet matching that name and return a DataFrame whose column names are taken from the Header_Row.
5. WHEN the End_User requests a load and the End_User has provided no worksheet name, THE Google_Sheets_Connector SHALL read the first worksheet of the referenced spreadsheet and return a DataFrame whose column names are taken from the Header_Row.

### Requirement 4: Excel upload connector

**User Story:** As a reader whose log lives in an Excel file, I want to upload my workbook, so that I can preview my reading data.

#### Acceptance Criteria

1. THE Excel_Connector SHALL present a file uploader that accepts a single file restricted to `.xlsx` and `.xls` file types and enforces a maximum upload size of 200 MB.
2. WHILE an uploaded Excel file of an accepted type is present in the current session, THE Excel_Connector SHALL report a ready-to-load status and SHALL report a not-ready status when no such file is present.
3. WHEN the End_User requests a load with a present uploaded Excel file, THE Excel_Connector SHALL read the selected worksheet and return a DataFrame whose column names are taken verbatim from the Header_Row, treated as the first row of that worksheet.
4. WHEN the uploaded Excel workbook contains more than one worksheet and the End_User has not chosen one, THE Excel_Connector SHALL read the first worksheet.

### Requirement 5: Ingestion into a DataFrame

**User Story:** As a reader, I want my raw data loaded faithfully into a table, so that later analytics can build on accurate source data.

#### Acceptance Criteria

1. WHEN a load completes successfully, THE Connector SHALL return a non-null DataFrame.
2. THE Connector SHALL preserve in the returned DataFrame the same number of columns as the source Header_Row, with column names matching the Header_Row verbatim and in the same left-to-right order.
3. WHEN a load completes successfully, THE returned DataFrame SHALL contain a row count equal to the number of source Data_Rows, including zero rows when the source has no Data_Rows.
4. WHEN a load completes successfully, THE Connector SHALL preserve each source cell value in the returned DataFrame without ingestion-time transformation of its content.
5. WHILE loading data from a source, THE Connector SHALL leave the source unchanged.

### Requirement 6: Data preview

**User Story:** As a reader, I want to preview the loaded data with its size, so that I can confirm the correct data was loaded.

#### Acceptance Criteria

1. WHEN the Active_Dataset is available, THE App SHALL display a preview table of the loaded data showing up to the first 100 Data_Rows.
2. WHEN the Active_Dataset is available, THE App SHALL display a row count equal to the number of Data_Rows in the Active_Dataset.
3. WHEN the Active_Dataset is available, THE App SHALL display a column count equal to the number of columns in the Active_Dataset.
4. THE App SHALL display the Active_Dataset preview with column names and column order matching the Active_Dataset verbatim and rows in their source order, without applying processing or analytics transforms.

### Requirement 7: Error and empty-data handling

**User Story:** As a reader, I want clear messages when something goes wrong or my data is empty, so that I know how to fix the problem.

#### Acceptance Criteria

1. IF the End_User has not completed Google consent or has denied the Read_Only_Scope, THEN THE App SHALL block loading, retain any previously loaded Active_Dataset unchanged, and display a prompt to connect the Google account with an explanation of the requested Read_Only_Scope.
2. IF the Spreadsheet_Ref is invalid or the signed-in account lacks access to the referenced sheet, THEN THE Google_Sheets_Connector SHALL report an error indicating the sheet could not be read, provide guidance to check the reference and access, and leave any previously loaded Active_Dataset unchanged.
3. IF a load of a valid, accessible Spreadsheet_Ref cannot be completed because the Google Sheets read does not succeed, THEN THE Google_Sheets_Connector SHALL report an error indicating the sheet could not be read at this time, prompt the End_User to retry, and leave any previously loaded Active_Dataset unchanged.
4. IF an uploaded file cannot be read as a valid Excel workbook, THEN THE Excel_Connector SHALL report an error stating the file could not be read as Excel, list the accepted formats `.xlsx` and `.xls`, and leave any previously loaded Active_Dataset unchanged.
5. WHEN a source loads successfully but contains zero Data_Rows, THE App SHALL report "no records found", display a row count of 0, and keep the preview area visible.

### Requirement 8: Deployment and repository setup

**User Story:** As the developer, I want the project deployable at zero cost from GitHub, so that end users can access the App without infrastructure work.

#### Acceptance Criteria

1. THE App SHALL provide a `requirements.txt` in which every listed runtime dependency is declared with an exact version so that a cloud build installs identical dependency versions on each build.
2. THE App SHALL provide a `.gitignore` that excludes `__pycache__/`, virtual environments, local Excel data files, and `.streamlit/secrets.toml`.
3. THE App SHALL read Google OAuth client credentials only from Streamlit secrets management and SHALL NOT read them from any file tracked in source control.
4. IF the Google OAuth client credentials are absent or unreadable from Streamlit secrets management when the App starts, THEN THE App SHALL block the Google connection and display an error indicating the credentials are not configured.
5. THE App SHALL keep its Streamlit entry point as a Python module committed to the repository at a fixed path that Streamlit Community Cloud is configured to run as the main module.

### Requirement 9: Security of data access

**User Story:** As a reader, I want my data and credentials kept private, so that using the App does not expose my information.

#### Acceptance Criteria

1. WHEN the End_User initiates the Google connection, THE Google_Sheets_Connector SHALL request access using the End_User's own Google account and SHALL request only the Read_Only_Scope, requesting no additional or write-capable scopes.
2. WHILE the current session is active, THE App SHALL retain an uploaded Excel file only in session memory and SHALL NOT persist the uploaded file to durable storage or to the repository.
3. WHEN the current session ends, THE App SHALL discard the uploaded Excel file and the Active_Dataset such that they are no longer retrievable in a subsequent session.
4. THE App SHALL exclude End_User spreadsheet data, uploaded Excel files, and Google OAuth credentials from the repository.
