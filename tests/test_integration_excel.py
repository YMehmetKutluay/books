"""End-to-end integration test for the Excel upload path.

Exercises the app's orchestration helpers together with the Excel connector,
without a live Streamlit runtime. An in-memory ``.xlsx`` fixture with a known
shape and column names is built, loaded through ``ExcelUploadConnector``, and
fed through the app flow: start from ``initial_session_state``, apply
``apply_successful_load``, then compute ``dataframe_preview`` on the resulting
Active_Dataset and assert its shape and columns match the fixture.

Covers the end-to-end preview shape (Requirements 4.3, 5.2, 6.1, 6.2, 6.3):
- 4.3 / 5.2: column names taken verbatim from the Header_Row, in order.
- 6.1: preview caps at the first 100 Data_Rows.
- 6.2: reported row count reflects the FULL dataset (not capped).
- 6.3: reported column count matches the source.
"""

from __future__ import annotations

from io import BytesIO

import pandas as pd

import app
from app import (
    PREVIEW_ROW_LIMIT,
    STATE_ACTIVE_DATASET,
    STATE_LOAD_STATUS,
    STATE_ROW_COUNT,
    apply_successful_load,
    dataframe_preview,
    initial_session_state,
)
from src.excel_connector import ExcelUploadConnector


def _build_xlsx_fixture(df: pd.DataFrame) -> BytesIO:
    """Write ``df`` to an in-memory .xlsx workbook and return the buffer."""
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False)
    buffer.seek(0)
    return buffer


def _run_app_excel_flow(fixture: BytesIO):
    """Simulate the app's Excel flow end-to-end without a Streamlit runtime.

    Loads the fixture through the connector, applies the successful load to a
    fresh session state, and returns ``(state, preview, row_count, col_count)``.
    """
    connector = ExcelUploadConnector()
    connector.set_file(fixture)
    assert connector.is_ready() is True

    df = connector.load()

    state = initial_session_state()
    apply_successful_load(state, df)

    active_dataset = state[STATE_ACTIVE_DATASET]
    preview, row_count, column_count = dataframe_preview(active_dataset)
    return state, preview, row_count, column_count


def test_excel_end_to_end_preview_reflects_fixture_shape() -> None:
    """A small fixture flows through to a preview matching its exact shape."""
    columns = ["Title", "Author", "Finished"]
    source = pd.DataFrame(
        {
            "Title": ["Dune", "1984", "Sapiens"],
            "Author": ["Herbert", "Orwell", "Harari"],
            "Finished": ["2021", "2019", "2022"],
        },
        columns=columns,
    )
    fixture = _build_xlsx_fixture(source)

    state, preview, row_count, column_count = _run_app_excel_flow(fixture)

    # Load succeeded and was recorded in session state (Requirement 5.1).
    assert state[STATE_LOAD_STATUS] == "success"
    assert state[STATE_ROW_COUNT] == 3

    # Shape reflects the fixture (Requirements 6.2, 6.3).
    assert row_count == 3
    assert column_count == 3

    # Column names preserved verbatim and in order (Requirements 4.3, 5.2, 6.4).
    assert list(preview.columns) == columns

    # Row content preserved in source order (Requirement 6.1/6.4).
    assert list(preview["Title"]) == ["Dune", "1984", "Sapiens"]


def test_excel_end_to_end_preview_caps_at_100_rows_but_reports_full_count() -> None:
    """A >100-row fixture caps the preview at 100 while row_count is full."""
    n_rows = 250
    columns = ["Book", "Rating"]
    source = pd.DataFrame(
        {
            "Book": [f"Book {i}" for i in range(n_rows)],
            "Rating": list(range(n_rows)),
        },
        columns=columns,
    )
    fixture = _build_xlsx_fixture(source)

    _, preview, row_count, column_count = _run_app_excel_flow(fixture)

    # Preview capped at the first 100 rows (Requirement 6.1).
    assert len(preview) == PREVIEW_ROW_LIMIT
    # But the reported row count reflects the full dataset (Requirement 6.2).
    assert row_count == n_rows
    assert column_count == 2

    # Columns preserved verbatim (Requirements 4.3, 5.2).
    assert list(preview.columns) == columns
    # Capped preview keeps the first rows in source order (Requirement 6.1).
    assert list(preview["Book"]) == [f"Book {i}" for i in range(PREVIEW_ROW_LIMIT)]
