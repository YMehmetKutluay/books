"""Unit tests for the source selector and load-status rendering helpers.

These exercise the pure, Streamlit-free helpers in ``app.py`` directly:

- Selector normalization (Requirement 2.2) and default/active source (2.3).
- Switching sources clears the previous source's prerequisites + Active_Dataset
  and is a no-op when unchanged (Requirements 2.4, 2.5).
- Load status messaging for idle / in-progress / success incl. row count
  (Requirements 1.3, 1.4, 1.5).
- The empty-data "no records found" path (Requirement 7.5).
"""

from __future__ import annotations

import pandas as pd
import pytest

import app
from app import (
    EMPTY_DATASET_MESSAGE,
    STATE_ACTIVE_DATASET,
    STATE_ACTIVE_SOURCE,
    STATE_EXCEL_UPLOADED_FILE,
    STATE_GS_AUTHENTICATED,
    STATE_GS_SPREADSHEET_REF,
    STATE_GS_WORKSHEET,
    STATE_LOAD_STATUS,
    STATE_ROW_COUNT,
    apply_successful_load,
    clear_source_prerequisites,
    default_source,
    initial_session_state,
    is_empty_dataset,
    label_for_source,
    load_status_message,
    normalize_source_key,
    source_labels,
    switch_active_source,
)


class TestSelectorNormalization:
    """Requirement 2.2: labels normalize to `google_sheets` / `excel`."""

    def test_google_sheets_label_maps_to_google_sheets_key(self) -> None:
        assert normalize_source_key("Google Sheets") == "google_sheets"

    def test_excel_label_maps_to_excel_key(self) -> None:
        assert normalize_source_key("Excel-upload") == "excel"

    def test_labels_and_keys_round_trip(self) -> None:
        for label in source_labels():
            key = normalize_source_key(label)
            assert label_for_source(key) == label

    def test_exactly_two_labels_offered(self) -> None:
        labels = source_labels()
        assert labels == ["Google Sheets", "Excel-upload"]
        assert len(labels) == 2

    def test_unknown_label_raises_value_error(self) -> None:
        with pytest.raises(ValueError):
            normalize_source_key("Dropbox")

    def test_default_source_is_google_sheets(self) -> None:
        """Requirement 2.3: exactly one source is active by default."""
        assert default_source() == "google_sheets"


class TestSwitchActiveSource:
    """Requirements 2.4, 2.5: switching clears prior state; no-op when unchanged."""

    def _loaded_google_state(self) -> dict:
        """A state with a loaded dataset and populated Google prerequisites."""
        state = initial_session_state()
        state[STATE_ACTIVE_SOURCE] = "google_sheets"
        state[STATE_GS_SPREADSHEET_REF] = "https://sheet/abc"
        state[STATE_GS_WORKSHEET] = "Sheet1"
        state[STATE_GS_AUTHENTICATED] = True
        apply_successful_load(state, pd.DataFrame({"Title": ["Dune"]}))
        return state

    def test_switch_returns_selected_source_key(self) -> None:
        state = self._loaded_google_state()
        switched = switch_active_source(state, "excel")
        assert switched is True
        assert state[STATE_ACTIVE_SOURCE] == "excel"

    def test_switch_clears_previous_source_prerequisites(self) -> None:
        """Requirement 2.5: the previous source's prerequisites are cleared."""
        state = self._loaded_google_state()
        switch_active_source(state, "excel")
        defaults = initial_session_state()
        assert state[STATE_GS_SPREADSHEET_REF] == defaults[STATE_GS_SPREADSHEET_REF]
        assert state[STATE_GS_WORKSHEET] == defaults[STATE_GS_WORKSHEET]
        assert state[STATE_GS_AUTHENTICATED] == defaults[STATE_GS_AUTHENTICATED]

    def test_switch_clears_active_dataset_and_status(self) -> None:
        """Requirements 2.4/2.5: Active_Dataset replaced; status back to idle."""
        state = self._loaded_google_state()
        switch_active_source(state, "excel")
        assert state[STATE_ACTIVE_DATASET] is None
        assert state[STATE_LOAD_STATUS] == "idle"
        assert state[STATE_ROW_COUNT] is None

    def test_switch_does_not_touch_new_source_prerequisites(self) -> None:
        """Only the previously active source's prerequisites are cleared."""
        state = self._loaded_google_state()
        sentinel = object()
        state[STATE_EXCEL_UPLOADED_FILE] = sentinel
        switch_active_source(state, "excel")
        # The newly selected (Excel) prerequisite is untouched by the switch.
        assert state[STATE_EXCEL_UPLOADED_FILE] is sentinel

    def test_switch_is_no_op_when_source_unchanged(self) -> None:
        """Requirement 2.5: reruns without a change must not clear state."""
        state = self._loaded_google_state()
        switched = switch_active_source(state, "google_sheets")
        assert switched is False
        # Prerequisites and loaded dataset are preserved on a no-op.
        assert state[STATE_GS_SPREADSHEET_REF] == "https://sheet/abc"
        assert state[STATE_GS_WORKSHEET] == "Sheet1"
        assert state[STATE_GS_AUTHENTICATED] is True
        assert state[STATE_ACTIVE_DATASET] is not None
        assert state[STATE_LOAD_STATUS] == "success"
        assert state[STATE_ROW_COUNT] == 1

    def test_clear_source_prerequisites_only_targets_named_source(self) -> None:
        state = self._loaded_google_state()
        excel_file = object()
        state[STATE_EXCEL_UPLOADED_FILE] = excel_file
        clear_source_prerequisites(state, "google_sheets")
        assert state[STATE_GS_SPREADSHEET_REF] is None
        assert state[STATE_GS_WORKSHEET] is None
        assert state[STATE_GS_AUTHENTICATED] is False
        # Excel prerequisites are left alone.
        assert state[STATE_EXCEL_UPLOADED_FILE] is excel_file


class TestLoadStatusMessage:
    """Requirements 1.3, 1.4, 1.5: idle / in-progress / success messaging."""

    def test_idle_message(self) -> None:
        """Requirement 1.5: idle indicates no data has been loaded yet."""
        message = load_status_message("idle")
        assert "Nog geen gegevens" in message

    def test_in_progress_message(self) -> None:
        """Requirement 1.3: an in-progress load has a visible loading status."""
        message = load_status_message("in_progress")
        assert "laden" in message

    def test_success_message_includes_row_count(self) -> None:
        """Requirement 1.4: success includes the Data_Row count."""
        message = load_status_message("success", 42)
        assert "42" in message
        assert "rijen" in message

    def test_success_message_uses_singular_for_one_row(self) -> None:
        message = load_status_message("success", 1)
        assert "1 rij" in message
        assert "rijen" not in message

    def test_success_message_for_zero_rows(self) -> None:
        """Requirement 7.5: zero rows is a success reporting a count of 0."""
        message = load_status_message("success", 0)
        assert "0" in message

    def test_success_without_row_count_raises(self) -> None:
        with pytest.raises(ValueError):
            load_status_message("success")

    def test_success_with_negative_row_count_raises(self) -> None:
        with pytest.raises(ValueError):
            load_status_message("success", -1)

    def test_unknown_status_raises(self) -> None:
        with pytest.raises(ValueError):
            load_status_message("bogus")  # type: ignore[arg-type]


class TestEmptyDatasetPath:
    """Requirement 7.5: the empty-data 'no records found' success path."""

    def test_apply_successful_load_with_zero_rows_is_success(self) -> None:
        state = initial_session_state()
        empty_df = pd.DataFrame({"Title": [], "Author": []})
        apply_successful_load(state, empty_df)
        assert state[STATE_LOAD_STATUS] == "success"
        assert state[STATE_ROW_COUNT] == 0
        assert state[STATE_ACTIVE_DATASET] is empty_df

    def test_is_empty_dataset_true_for_zero_rows(self) -> None:
        assert is_empty_dataset(pd.DataFrame({"Title": []})) is True

    def test_is_empty_dataset_true_for_none(self) -> None:
        assert is_empty_dataset(None) is True

    def test_is_empty_dataset_false_when_rows_present(self) -> None:
        assert is_empty_dataset(pd.DataFrame({"Title": ["Dune"]})) is False

    def test_empty_dataset_message_is_no_records_found(self) -> None:
        assert "Geen boeken gevonden" in EMPTY_DATASET_MESSAGE
        assert "0 rijen" in EMPTY_DATASET_MESSAGE
