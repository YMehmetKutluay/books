"""Unit tests for the DataSourceSelection model.

Covers the selection-model portions of:
- Requirement 2.1: the two supported data sources are exactly Google Sheets and Excel.
- Requirement 2.2: the selected source key is normalized to `google_sheets` or `excel`.
- Requirement 2.3 (selection-model aspect): exactly one source is active at a time.
"""

from __future__ import annotations

import dataclasses
from typing import Literal, get_args, get_type_hints

import pytest

from src.connectors import DataSourceSelection


# The two valid, normalized source keys the selector must produce.
VALID_SOURCE_KEYS = ("google_sheets", "excel")


class TestNormalizedSourceKeys:
    """Requirement 2.2: selection normalizes to keys `google_sheets` / `excel`."""

    def test_source_field_accepts_google_sheets_key(self) -> None:
        selection = DataSourceSelection(source="google_sheets", spreadsheet_ref="abc")
        assert selection.source == "google_sheets"

    def test_source_field_accepts_excel_key(self) -> None:
        selection = DataSourceSelection(source="excel", uploaded_file=object())
        assert selection.source == "excel"

    def test_source_literal_defines_exactly_two_keys(self) -> None:
        """Requirement 2.1 / 2.2: exactly two normalized keys, no more, no less."""
        hints = get_type_hints(DataSourceSelection, include_extras=False)
        literal_values = get_args(hints["source"])
        assert set(literal_values) == set(VALID_SOURCE_KEYS)
        assert len(literal_values) == 2

    @pytest.mark.parametrize("key", VALID_SOURCE_KEYS)
    def test_each_valid_key_round_trips(self, key: Literal["google_sheets", "excel"]) -> None:
        selection = DataSourceSelection(source=key)
        assert selection.source == key


class TestExactlyOneActiveSource:
    """Requirement 2.3: exactly one source is active at a time.

    The model captures a single `source` value, so "active source" is
    single-valued by construction. These tests pin that contract down.
    """

    def test_source_is_a_single_scalar_value(self) -> None:
        selection = DataSourceSelection(source="google_sheets")
        # A single active source, not a collection of sources.
        assert isinstance(selection.source, str)
        assert selection.source in VALID_SOURCE_KEYS

    def test_google_sheets_selection_holds_only_its_prerequisites(self) -> None:
        selection = DataSourceSelection(
            source="google_sheets",
            spreadsheet_ref="my-sheet",
            worksheet="Sheet1",
        )
        assert selection.source == "google_sheets"
        assert selection.spreadsheet_ref == "my-sheet"
        assert selection.worksheet == "Sheet1"
        # Excel prerequisite is absent for a Google Sheets selection.
        assert selection.uploaded_file is None

    def test_excel_selection_holds_only_its_prerequisites(self) -> None:
        sentinel_file = object()
        selection = DataSourceSelection(source="excel", uploaded_file=sentinel_file)
        assert selection.source == "excel"
        assert selection.uploaded_file is sentinel_file
        # Google Sheets prerequisites are absent for an Excel selection.
        assert selection.spreadsheet_ref is None
        assert selection.worksheet is None

    def test_switching_source_yields_a_new_single_active_source(self) -> None:
        """Replacing the selection keeps exactly one source active."""
        first = DataSourceSelection(source="google_sheets", spreadsheet_ref="ref")
        second = dataclasses.replace(first, source="excel", spreadsheet_ref=None)
        assert second.source == "excel"
        # Still a single scalar active source after the switch.
        assert second.source in VALID_SOURCE_KEYS


class TestSelectionDefaults:
    """The optional prerequisites default to absent (None)."""

    def test_prerequisites_default_to_none(self) -> None:
        selection = DataSourceSelection(source="google_sheets")
        assert selection.spreadsheet_ref is None
        assert selection.worksheet is None
        assert selection.uploaded_file is None
