"""Shared data source contract for Book Dashboard connectors.

This module defines the common contract that both data source connectors
(Google Sheets and Excel upload) satisfy, so the app can treat them
interchangeably. It also defines the selection model that captures which
source is active along with the per-source load prerequisites, and a typed
error used to surface access/parse failures.

Data processing/analytics is out of scope for this iteration; connectors
return raw ``pandas.DataFrame`` objects only.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional, Protocol, runtime_checkable

import pandas


@runtime_checkable
class DataSourceConnector(Protocol):
    """Common contract both connectors satisfy.

    A connector encapsulates source-specific access details behind a uniform
    interface. It reports whether it has everything it needs to load, and
    returns the source data as a raw ``pandas.DataFrame``.
    """

    def is_ready(self) -> bool:
        """Return True when the connector has everything it needs to load.

        For example, authentication is complete and a reference is provided,
        or an uploaded file is present.
        """
        ...

    def load(self) -> pandas.DataFrame:
        """Fetch data from the source and return it as a raw DataFrame.

        Implementations must return a non-null ``pandas.DataFrame`` on success
        and raise :class:`ConnectorError` when access or parsing fails.
        """
        ...


@dataclass
class DataSourceSelection:
    """The currently selected data source and its load prerequisites.

    Exactly one source is active at a time. Only the fields relevant to the
    active source are populated:

    - ``google_sheets``: ``spreadsheet_ref`` (and optionally ``worksheet``)
    - ``excel``: ``uploaded_file``
    """

    source: Literal["google_sheets", "excel"]
    # Google Sheets specifics (present only when source == "google_sheets").
    spreadsheet_ref: Optional[str] = None
    worksheet: Optional[str] = None
    # Excel specifics (present only when source == "excel").
    uploaded_file: Optional[object] = None


class ConnectorError(Exception):
    """Typed error raised when a connector cannot access or parse its source.

    Carries a user-facing ``message`` suitable for display in the app, and an
    optional ``source`` indicating which connector raised it. This lets the
    presentation layer surface a clear, friendly message while leaving any
    previously loaded dataset unchanged.
    """

    def __init__(
        self,
        message: str,
        *,
        source: Optional[Literal["google_sheets", "excel"]] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.source = source
