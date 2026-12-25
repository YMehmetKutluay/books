"""Excel upload data source connector for Book Dashboard.

This connector reads a user-uploaded Excel workbook (``.xlsx`` / ``.xls``)
into a raw :class:`pandas.DataFrame`, satisfying the shared
:class:`~src.connectors.DataSourceConnector` contract.

The connector holds only a reference to the uploaded file object provided by
the Streamlit file uploader; it never persists the file to durable storage.
Data processing/analytics is out of scope: ``load`` returns the worksheet
contents as-is, with column names taken verbatim from the first row
(the Header_Row) and cell values preserved without transformation.
"""

from __future__ import annotations

from typing import Optional, Union

import pandas

from .connectors import ConnectorError

# Accepted Excel file extensions, surfaced in friendly error messages.
ACCEPTED_EXTENSIONS = (".xlsx", ".xls")

_ACCEPTED_FORMATS_TEXT = " of ".join(ACCEPTED_EXTENSIONS)


class ExcelUploadConnector:
    """Reads a user-uploaded Excel workbook into a DataFrame.

    Implements the :class:`~src.connectors.DataSourceConnector` contract.

    The connector is "ready" only while an accepted uploaded Excel file is
    present in the current session. ``load`` reads the selected worksheet
    (defaulting to the first worksheet) treating the first row as the
    Header_Row.
    """

    def __init__(self, uploaded_file: Optional[object] = None) -> None:
        self._uploaded_file: Optional[object] = uploaded_file

    def set_file(self, uploaded_file: Optional[object]) -> None:
        """Store the uploaded file object provided by the file uploader.

        Passing ``None`` clears any previously stored file, returning the
        connector to a not-ready state.
        """
        self._uploaded_file = uploaded_file

    def is_ready(self) -> bool:
        """Return True only while an accepted uploaded Excel file is present.

        Returns False when no file has been provided (or it was cleared).
        """
        return self._uploaded_file is not None

    def load(self, sheet_name: Union[str, int] = 0) -> pandas.DataFrame:
        """Read the selected worksheet into a raw DataFrame.

        The first row of the worksheet is treated as the Header_Row: its
        values become the DataFrame column names, preserved verbatim and in
        left-to-right order. Cell values are preserved without ingestion-time
        transformation. When the workbook has multiple worksheets and none is
        chosen, the first worksheet (``sheet_name=0``) is read.

        Returns a non-null DataFrame on success, including the case where the
        worksheet has zero Data_Rows.

        Raises:
            ConnectorError: If no file is present, or the file cannot be read
                as a valid Excel workbook. The message lists the accepted
                formats (``.xlsx`` / ``.xls``).
        """
        if self._uploaded_file is None:
            raise ConnectorError(
                "Geen bestand geüpload. Upload een Excel-bestand "
                f"({_ACCEPTED_FORMATS_TEXT}) om je gegevens te laden.",
                source="excel",
            )

        # Reading resets to the start of stream-like objects so repeated loads
        # behave consistently and never depend on prior read position. This
        # does not mutate the underlying source content (read-only).
        try:
            self._uploaded_file.seek(0)
        except (AttributeError, OSError, ValueError):
            # Not all file-like objects support seek; ignore and let Pandas
            # attempt the read.
            pass

        try:
            df = pandas.read_excel(self._uploaded_file, sheet_name=sheet_name)
        except Exception as exc:  # noqa: BLE001 - normalize to typed error
            raise ConnectorError(
                "Het geüploade bestand kon niet als Excel worden gelezen. "
                f"Toegestane formaten zijn {_ACCEPTED_FORMATS_TEXT}. "
                "Upload een geldig Excel-bestand.",
                source="excel",
            ) from exc

        # Guard against callers passing a sheet selector that yields a dict of
        # multiple worksheets (e.g., sheet_name=None); the contract returns a
        # single worksheet's DataFrame.
        if isinstance(df, dict):
            raise ConnectorError(
                "Het geüploade bestand kon niet als Excel worden gelezen. "
                f"Toegestane formaten zijn {_ACCEPTED_FORMATS_TEXT}. "
                "Upload een geldig Excel-bestand.",
                source="excel",
            )

        return df
