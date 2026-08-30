"""Property-based test for read-only Excel loading.

Property 3: Loading is read-only.

Loading never modifies the source. For the Excel connector, the "source" is
the uploaded file object. This test generates a valid Excel workbook into an
in-memory buffer (``BytesIO``), captures its raw bytes before loading, invokes
:meth:`ExcelUploadConnector.load`, and asserts the buffer's bytes are
unchanged afterward. Varying tabular shapes (row/column counts, including zero
data rows) are exercised via Hypothesis.

Validates: Requirements 5.5
"""

from __future__ import annotations

import io
from typing import List

import pandas
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from src.excel_connector import ExcelUploadConnector


# Column header names: non-empty, printable, and unique per table (Pandas would
# otherwise disambiguate duplicate headers, which is orthogonal to read-only).
_header_text = st.text(
    alphabet=st.characters(min_codepoint=48, max_codepoint=122),
    min_size=1,
    max_size=12,
)

# Cell values kept simple (text) so workbook serialization is deterministic;
# read-only behavior does not depend on cell dtype.
_cell_text = st.text(
    alphabet=st.characters(min_codepoint=32, max_codepoint=126),
    min_size=0,
    max_size=16,
)


@st.composite
def tabular_frames(draw) -> pandas.DataFrame:
    """Generate DataFrames of varying shape, including zero data rows."""
    n_cols = draw(st.integers(min_value=1, max_value=5))
    headers: List[str] = draw(
        st.lists(_header_text, min_size=n_cols, max_size=n_cols, unique=True)
    )
    n_rows = draw(st.integers(min_value=0, max_value=8))
    rows = draw(
        st.lists(
            st.lists(_cell_text, min_size=n_cols, max_size=n_cols),
            min_size=n_rows,
            max_size=n_rows,
        )
    )
    return pandas.DataFrame(rows, columns=headers)


def _workbook_bytes(df: pandas.DataFrame) -> bytes:
    """Serialize a DataFrame to an .xlsx workbook and return its raw bytes."""
    buffer = io.BytesIO()
    with pandas.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False)
    return buffer.getvalue()


@settings(max_examples=100, suppress_health_check=[HealthCheck.too_slow])
@given(df=tabular_frames())
def test_load_leaves_source_bytes_unchanged(df: pandas.DataFrame) -> None:
    """load() must not modify the source workbook's bytes (read-only)."""
    original_bytes = _workbook_bytes(df)

    source = io.BytesIO(original_bytes)
    before = source.getvalue()

    connector = ExcelUploadConnector(uploaded_file=source)
    result = connector.load()

    # Sanity: the load actually produced a DataFrame from the source.
    assert isinstance(result, pandas.DataFrame)

    after = source.getvalue()
    assert after == before, "load() modified the source file bytes"
    assert after == original_bytes
