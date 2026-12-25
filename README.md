# 📚 Boekendashboard

A small dashboard that turns a personal reading log, kept in a Google Sheet, into
charts and insights. You sign in with your own Google account, the app reads the
sheet, and nothing is stored on a server.

The interface is in Dutch, because the reading log is.

## What it does

- **Reads the sheet directly from Google.** Sign in with Google (read-only
  access) and paste the sheet's link. No exports or uploads needed. An Excel
  upload is available as an alternative.
- **Reads one tab.** The spreadsheet has several tabs, but the reading log lives
  in the tab `Blad2`. The app reads only that tab and ignores the others.
- **Checks the data and tells you what it found.** Rows with an unreadable date,
  or a date before 1900 or in the future, are listed with their sheet row, so
  they are easy to fix in the sheet. Rows that appear twice (same title, author
  and date) are reported but kept.
- **Plots reading over time.** The *Grafieken* page has two tabs. *Alle boeken*
  shows the number of books per week, month or year across all time. *Per groep*
  shows books per month across all years as lines. Group them by author gender, or pick any author origins
  (`Herkomst`) from a dropdown. A dashed line always shows all books read, to
  compare the chosen groups with the whole log. Clicking a legend entry isolates
  that group. Selecting every origin (the "Alles selecteren" button) shows
  the three most read origins and groups the rest as "Overig", which stays
  readable.

## How it works

```
Google Sheet ──► GoogleSheetsConnector ──► combine_tabs ──► plot_data ──► Streamlit pages
 (tab Blad2)     (OAuth, read-only,        (column names,    (monthly      Gegevens, Grafieken
                  raw tab)                  dates, checks)    counts)
```

| Path | Role |
|---|---|
| `app.py` | Streamlit entry point: source selection, sign-in callback, data page, navigation |
| `src/google_sheets_connector.py` | Google OAuth (read-only) and reading a worksheet |
| `src/excel_connector.py` | Excel upload connector |
| `src/reading_log.py` | Cleans the tab: column names, date parsing, data checks |
| `src/plot_data.py` | Aggregations behind the charts (pure pandas) |
| `src/plots_page.py` | The *Grafieken* page (Altair charts) |
| `tests/` | Unit, integration and property-based tests |
| `.kiro/specs/` | The original requirements and design notes |

## Privacy

- The app asks for **read-only** access to Google Sheets (`spreadsheets.readonly`).
  It cannot change the sheet.
- The loaded data and the sign-in token live only in the browser session's
  memory. Nothing is written to disk or to this repository.
- The OAuth client secret is kept in Streamlit secrets, never in the repository.

## Run it locally

The pinned versions are tested on Python 3.14, which is also what Streamlit
Community Cloud uses.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
```

Create `.streamlit/secrets.toml` from the example and fill in your OAuth client
(see below):

```bash
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
```

Then start the app. The redirect URI must match the one registered with Google,
so use port 8501 if you registered `http://localhost:8501`:

```bash
streamlit run app.py --server.port 8501
```

Run the tests with `pytest`.

## Google setup

1. In the [Google Cloud Console](https://console.cloud.google.com/), create a
   project and enable the **Google Sheets API**.
2. Configure the **OAuth consent screen** and add the Google accounts that will
   use the app as **test users**. While the app is in Testing mode, only those
   accounts can sign in, and sign-in expires after about 7 days.
3. Under **APIs & Services → Credentials**, create an **OAuth client ID** of type
   *Web application*. Add the app's address as an **authorized redirect URI**
   (`http://localhost:8501` locally, the public URL when deployed).
4. Put the client ID, client secret and redirect URI in `.streamlit/secrets.toml`
   (locally) or in the app's secrets settings (when deployed):

```toml
[google_oauth]
client_id = "..."
client_secret = "..."
redirect_uri = "https://your-app.streamlit.app"
```

## Deploy for free on Streamlit Community Cloud

1. Push the repository to GitHub.
2. On [share.streamlit.io](https://share.streamlit.io), create an app from the
   repository with `app.py` as the main file.
3. Add the `[google_oauth]` block above under **Settings → Secrets**.
4. Add the deployed URL as an authorized redirect URI in Google Cloud.

All dependencies are pinned to exact versions in `requirements.txt`.

## Expected sheet layout

The tab `Blad2` needs a header row. Dates use day-month-year (`26-6-2011`). The
app renames these columns (case does not matter) and keeps all other columns
as they are:

| Used as | Accepted headers |
|---|---|
| `Titel` | Titel |
| `Auteur` | Auteur |
| `Datum` | Datum, Datum gelezen |
| `Gender` | Gender, Gender auteur (`m` or `v`) |
| `Herkomst` | Herkomst, Herkomst auteur |

The tab name is set by `SHEET_TAB` in `app.py`.

## Possible next steps

- More charts: top authors, books per year, reading streaks, a calendar heatmap.
- A rolling average to smooth the monthly lines.
- Keeping the sign-in across page refreshes.
