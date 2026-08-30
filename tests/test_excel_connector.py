"""Unit tests for the ExcelUploadConnector.

Covers the example-based behavior specified by Task 3.4:
- Requirement 4.2: `is_ready()` reports ready only while an accepted uploaded
  Excel file is present, and not-ready when no file is present.
- Requirement 7.4: an unreadable/invalid/wrong-format file raises a typed
  ConnectorError whose message lists the accepted formats (`.xlsx` / `.xls`).
- Requirement 4.4: when a workbook has multiple worksheets and none is chosen,
  the first worksheet is read.

These tests use real in-memory Excel bytes (via pandas/openpyxl) rather than
mocks so the connector's actual read path is exercised.
"""

from __future__ import annotations

import io

import pandas
import pytest

from src.connectors import ConnectorError
from src.excel_connector import ACCEPTED_EXTENSIONS, ExcelUploadConnector


def _make_workbook(sheets: dict[str, pandas.DataFrame]) -> io.BytesIO:
    """Build an in-memory .xlsx workbook from {sheet_name: DataFrame}.

    Sheets are written in insertion order, so the first key becomes the first
    worksheet in the workbook.
    """
    buffer = io.BytesIO()
    with pandas.ExcelWriter(buffer, engine="openpyxl") as writer:
        for name, frame in sheets.items():
            frame.to_excel(writer, sheet_name=name, index=False)
    buffer.seek(0)
    return buffer


class TestIsReady:
    """Requirement 4.2: ready only while an uploaded file is present."""

    def test_not_ready_when_no_file_provided(self) -> None:
        connector = ExcelUploadConnector()
        assert connector.is_ready() is False

    def test_ready_when_file_present(self) -> None:
        workbook = _make_workbook({"Sheet1": pandas.DataFrame({"a": [1, 2]})})
        connector = ExcelUploadConnector()
        connector.set_file(workbook)
        assert connector.is_ready() is True

    def test_ready_when_file_supplied_via_constructor(self) -> None:
        workbook = _make_workbook({"Sheet1": pandas.DataFrame({"a": [1]})})
        connector = ExcelUploadConnector(uploaded_file=workbook)
        assert connector.is_ready() is True

    def test_not_ready_after_clearing_file(self) -> None:
        workbook = _make_workbook({"Sheet1": pandas.DataFrame({"a": [1]})})
        connector = ExcelUploadConnector(uploaded_file=workbook)
        assert connector.is_ready() is True

        connector.set_file(None)
        assert connector.is_ready() is False


class TestLoadErrors:
    """Requirement 7.4: unreadable/invalid files raise a typed ConnectorError."""

    def test_load_without_file_raises_connector_error(self) -> None:
        connector = ExcelUploadConnector()
        with pytest.raises(ConnectorError) as excinfo:
            connector.load()

        err = excinfo.value
        assert err.source == "excel"
        for ext in ACCEPTED_EXTENSIONS:
            assert ext in err.message

    def test_load_corrupt_bytes_raises_connector_error_with_formats(self) -> None:
        corrupt = io.BytesIO(b"this is not a valid excel workbook")
        connector = ExcelUploadConnector(uploaded_file=corrupt)

        with pytest.raises(ConnectorError) as excinfo:
            connector.load()

        err = excinfo.value
        assert err.source == "excel"
        # Message lists the accepted formats.
        for ext in ACCEPTED_EXTENSIONS:
            assert ext in err.message
        assert "Excel" in err.message

    def test_load_wrong_format_csv_raises_connector_error(self) -> None:
        # CSV content is a valid file but the wrong format for an Excel reader.
        csv_bytes = io.BytesIO(b"title,author\nDune,Herbert\n")
        connector = ExcelUploadConnector(uploaded_file=csv_bytes)

        with pytest.raises(ConnectorError) as excinfo:
            connector.load()

        assert excinfo.value.source == "excel"
        for ext in ACCEPTED_EXTENSIONS:
            assert ext in excinfo.value.message

    def test_load_empty_bytes_raises_connector_error(self) -> None:
        empty = io.BytesIO(b"")
        connector = ExcelUploadConnector(uploaded_file=empty)

        with pytest.raises(ConnectorError) as excinfo:
            connector.load()

        assert excinfo.value.source == "excel"


class TestMultiSheetFirstWorksheetFallback:
    """Requirement 4.4: default reads the first worksheet of a multi-sheet book."""

    def test_reads_first_worksheet_when_none_chosen(self) -> None:
        first = pandas.DataFrame({"title": ["Dune"], "author": ["Herbert"]})
        second = pandas.DataFrame({"other": [10, 20, 30]})
        workbook = _make_workbook({"First": first, "Second": second})

        connector = ExcelUploadConnector(uploaded_file=workbook)
        result = connector.load()  # sheet_name defaults to 0 -> first worksheet

        assert list(result.columns) == ["title", "author"]
        assert len(result) == 1
        assert result.iloc[0]["title"] == "Dune"

    def test_explicit_sheet_name_reads_that_worksheet(self) -> None:
        first = pandas.DataFrame({"title": ["Dune"]})
        second = pandas.DataFrame({"other": [10, 20, 30]})
        workbook = _make_workbook({"First": first, "Second": second})

        connector = ExcelUploadConnector(uploaded_file=workbook)
        result = connector.load(sheet_name="Second")

        assert list(result.columns) == ["other"]
        assert len(result) == 3

    def test_multiple_sheets_requested_as_dict_raises_connector_error(self) -> None:
        """sheet_name=None yields a dict of sheets; contract returns a single frame."""
        first = pandas.DataFrame({"a": [1]})
        second = pandas.DataFrame({"b": [2]})
        workbook = _make_workbook({"First": first, "Second": second})

        connector = ExcelUploadConnector(uploaded_file=workbook)
        with pytest.raises(ConnectorError) as excinfo:
            connector.load(sheet_name=None)

        assert excinfo.value.source == "excel"
