"""Unit and property tests for the data preview helper (``app.dataframe_preview``).

Covers the preview-computation portions of Requirement 6:
- 6.1: preview shows up to the first 100 Data_Rows.
- 6.2: reported row count equals the FULL number of Data_Rows (not capped).
- 6.3: reported column count equals the number of columns.
- 6.4: column names/order and row order match the Active_Dataset verbatim,
  with no processing/analytics transforms applied.

These test the pure helper directly (no Streamlit runtime required).
"""

from __future__ import annotations

import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import app
from app import PREVIEW_ROW_LIMIT, dataframe_preview


class TestPreviewRowCap:
    """Requirement 6.1: preview shows up to the first 100 Data_Rows."""

    def test_preview_capped_at_limit_for_large_dataset(self) -> None:
        df = pd.DataFrame({"a": range(250)})
        preview, _, _ = dataframe_preview(df)
        assert len(preview) == PREVIEW_ROW_LIMIT

    def test_preview_returns_all_rows_when_below_limit(self) -> None:
        df = pd.DataFrame({"a": range(10)})
        preview, _, _ = dataframe_preview(df)
        assert len(preview) == 10

    def test_preview_returns_first_rows_in_source_order(self) -> None:
        df = pd.DataFrame({"a": list(range(200))})
        preview, _, _ = dataframe_preview(df)
        # Verbatim first-N rows in source order (Requirement 6.1, 6.4).
        assert list(preview["a"]) == list(range(PREVIEW_ROW_LIMIT))


class TestRowAndColumnCounts:
    """Requirements 6.2 and 6.3: full row count and column count."""

    def test_row_count_reports_full_dataset_not_capped(self) -> None:
        df = pd.DataFrame({"a": range(150), "b": range(150)})
        _, row_count, _ = dataframe_preview(df)
        assert row_count == 150  # not capped at PREVIEW_ROW_LIMIT

    def test_column_count_matches_dataframe(self) -> None:
        df = pd.DataFrame({"a": [1], "b": [2], "c": [3]})
        _, _, column_count = dataframe_preview(df)
        assert column_count == 3

    def test_zero_rows_reports_row_count_zero(self) -> None:
        df = pd.DataFrame({"a": [], "b": []})
        preview, row_count, column_count = dataframe_preview(df)
        assert row_count == 0
        assert column_count == 2
        assert len(preview) == 0


class TestVerbatimColumnsAndNoMutation:
    """Requirement 6.4: verbatim columns/order, no transforms, no mutation."""

    def test_column_names_and_order_preserved_verbatim(self) -> None:
        df = pd.DataFrame({"Title": ["x"], "Author": ["y"], "Finished": ["z"]})
        preview, _, _ = dataframe_preview(df)
        assert list(preview.columns) == ["Title", "Author", "Finished"]

    def test_source_dataframe_not_mutated(self) -> None:
        df = pd.DataFrame({"a": range(120), "b": range(120)})
        before = df.copy(deep=True)
        dataframe_preview(df)
        pd.testing.assert_frame_equal(df, before)

    def test_none_raises_type_error(self) -> None:
        with pytest.raises(TypeError):
            dataframe_preview(None)


class TestPreviewProperties:
    """Property checks across varied dataset shapes (no requirement changes)."""

    @settings(max_examples=50)
    @given(
        n_rows=st.integers(min_value=0, max_value=300),
        n_cols=st.integers(min_value=1, max_value=6),
    )
    def test_counts_and_cap_hold_across_shapes(self, n_rows: int, n_cols: int) -> None:
        columns = [f"col_{i}" for i in range(n_cols)]
        data = {c: list(range(n_rows)) for c in columns}
        df = pd.DataFrame(data, columns=columns)

        preview, row_count, column_count = dataframe_preview(df)

        # Reported counts reflect the full dataset (Requirements 6.2, 6.3).
        assert row_count == n_rows
        assert column_count == n_cols
        # Preview capped at the limit but never exceeds the source (Requirement 6.1).
        assert len(preview) == min(n_rows, PREVIEW_ROW_LIMIT)
        # Columns preserved verbatim and in order (Requirement 6.4).
        assert list(preview.columns) == columns
