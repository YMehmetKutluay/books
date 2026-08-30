"""Property-based tests for faithful Excel ingestion.

These tests exercise :class:`src.excel_connector.ExcelUploadConnector` against
generated tabular fixtures written to an in-memory Excel workbook, validating
the design's Correctness Properties for the Excel path:

- **Property 4: Column names are preserved** — the loaded DataFrame's column
  names equal the source Header_Row verbatim and in left-to-right order.
- **Property 1: Successful load always yields a DataFrame** — a successful
  ``load()`` returns a non-null :class:`pandas.DataFrame`, and its row count
  equals the number of source Data_Rows (including zero rows).

Validates: Requirements 5.1, 5.2, 5.3, 4.3
"""

from __future__ import annotations

from io import BytesIO
from typing import List

import pandas
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from src.excel_connector import ExcelUploadConnector

# --- Generators -------------------------------------------------------------

# Header cell values: unique, non-empty column names. Excel/openpyxl treats
# the first row as headers; pandas requires column labels to be distinct to
# preserve them verbatim, so we generate a set of distinct string headers.
#
# We constrain the header alphabet to letters/digits (plus space/underscore in
# interior positions) so the generated names round-trip verbatim through the
# Excel file format. This keeps generation inside the valid input space: values
# that Excel would reinterpret (e.g. a leading "=" makes a cell a formula) are
# an artifact of the file format, not something the ingestion contract governs.
_header_alphabet = st.characters(
    whitelist_categories=("Lu", "Ll", "Nd"),
    max_codepoint=0x7E,
)
_header_text = st.text(alphabet=_header_alphabet, min_size=1, max_size=12)


@st.composite
def _tabular_fixture(draw) -> "tuple[List[str], List[List[object]]]":
    """Generate (header_row, data_rows) with varying column/row counts.

    - Column count varies from 1..6.
    - Row count varies from 0..8 (0 covers the zero-Data_Rows case).
    - Headers are distinct strings so they round-trip verbatim through Excel.
    - Cell values are simple scalars (ints, floats, short strings) whose
      identity as a "row" is what we assert on (count), not exact typing.
    """
    n_cols = draw(st.integers(min_value=1, max_value=6))
    headers = draw(
        st.lists(_header_text, min_size=n_cols, max_size=n_cols, unique=True)
    )

    # Cell values are non-blank scalars. A fully blank row (all empty/NaN) is
    # not persisted as a Data_Row by the Excel writer/reader round-trip, so we
    # keep cells non-empty to ensure each generated row is a real source
    # Data_Row. Text cells avoid leading "=" for the same formula reason as
    # headers. This constrains generation to the valid input space rather than
    # relaxing the property.
    text_cell = st.text(
        alphabet=st.characters(
            whitelist_categories=("Lu", "Ll", "Nd", "Zs", "P", "S"),
            blacklist_characters="=",
            max_codepoint=0x7E,
        ),
        min_size=1,
        max_size=10,
    ).filter(lambda s: s.strip() != "" and not s.startswith("="))
    cell = st.one_of(
        st.integers(min_value=-1000, max_value=1000),
        st.floats(allow_nan=False, allow_infinity=False, width=32),
        text_cell,
    )
    n_rows = draw(st.integers(min_value=0, max_value=8))
    rows = draw(
        st.lists(
            st.lists(cell, min_size=n_cols, max_size=n_cols),
            min_size=n_rows,
            max_size=n_rows,
        )
    )
    return headers, rows


def _to_excel_bytesio(headers: List[str], rows: List[List[object]]) -> BytesIO:
    """Write a fixture to an in-memory .xlsx workbook, first row = headers."""
    # Build a DataFrame whose columns are the header row; write it out with the
    # header so the produced workbook's first row is the Header_Row and the
    # remaining rows are the Data_Rows.
    frame = pandas.DataFrame(rows, columns=headers)
    buffer = BytesIO()
    with pandas.ExcelWriter(buffer, engine="openpyxl") as writer:
        frame.to_excel(writer, index=False)
    buffer.seek(0)
    return buffer


# --- Properties -------------------------------------------------------------


@settings(max_examples=200, suppress_health_check=[HealthCheck.too_slow])
@given(_tabular_fixture())
def test_ingestion_preserves_columns_and_row_count(fixture) -> None:
    """Property 4 + Property 1 + row-count faithfulness.

    Validates: Requirements 5.1, 5.2, 5.3, 4.3
    """
    headers, rows = fixture
    workbook = _to_excel_bytesio(headers, rows)

    connector = ExcelUploadConnector()
    connector.set_file(workbook)
    assert connector.is_ready()

    result = connector.load()

    # Property 1: successful load yields a non-null DataFrame (Req 5.1, 4.3).
    assert result is not None
    assert isinstance(result, pandas.DataFrame)

    # Property 4: column names preserved verbatim and in order (Req 5.2, 4.3).
    assert list(result.columns) == list(headers)

    # Row count equals number of source Data_Rows, including zero (Req 5.3).
    assert len(result) == len(rows)
