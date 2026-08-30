"""Property-based tests for source switching.

Exercises the design's **Property 5: Switching sources replaces the active
dataset**.

Switching from the active data source to the other source replaces the shared
Active_Dataset entirely rather than merging it, so the previewed data always
corresponds to the currently selected source. Concretely, after a switch the
Active_Dataset retains *zero* Data_Rows from the previously active source
(Requirement 2.4), and the previously active source's load prerequisites are
cleared so only the newly selected source's prerequisites remain (Requirement
2.5).

These tests drive the pure, Streamlit-free helpers in :mod:`app`
(``initial_session_state``, ``apply_successful_load``, ``switch_active_source``)
against a plain ``dict`` session state, using Hypothesis to generate varied
dataset shapes and source orderings.

Validates: Requirements 2.4
"""

from __future__ import annotations

from typing import List

import pandas
from hypothesis import given, settings
from hypothesis import strategies as st

from app import (
    SOURCE_PREREQUISITE_KEYS,
    STATE_ACTIVE_DATASET,
    STATE_ACTIVE_SOURCE,
    STATE_LOAD_STATUS,
    STATE_ROW_COUNT,
    apply_successful_load,
    initial_session_state,
    switch_active_source,
)

# The two source keys, and a helper to pick "the other" one.
_SOURCE_KEYS = ("google_sheets", "excel")


def _other_source(source: str) -> str:
    return "excel" if source == "google_sheets" else "google_sheets"


# --- Generators -------------------------------------------------------------


@st.composite
def _nonempty_dataframe(draw) -> "pandas.DataFrame":
    """Generate a non-empty DataFrame with varied row/column shapes.

    At least one column and one Data_Row so the pre-switch Active_Dataset
    genuinely holds rows from the previously active source; the switch must
    drop all of them.
    """
    n_cols = draw(st.integers(min_value=1, max_value=5))
    n_rows = draw(st.integers(min_value=1, max_value=20))
    columns: List[str] = [f"col_{i}" for i in range(n_cols)]
    rows = draw(
        st.lists(
            st.lists(
                st.integers(min_value=-1000, max_value=1000),
                min_size=n_cols,
                max_size=n_cols,
            ),
            min_size=n_rows,
            max_size=n_rows,
        )
    )
    return pandas.DataFrame(rows, columns=columns)


def _active_row_count(state) -> int:
    """Number of Data_Rows currently in the Active_Dataset (0 when absent)."""
    df = state.get(STATE_ACTIVE_DATASET)
    if df is None:
        return 0
    return int(df.shape[0])


# --- Property 5 -------------------------------------------------------------


@settings(max_examples=200)
@given(active_source=st.sampled_from(_SOURCE_KEYS), df=_nonempty_dataframe())
def test_switching_sources_drops_all_prior_rows(active_source: str, df) -> None:
    """Switching to the other source retains zero rows from the prior source.

    Starting from a session state whose active source holds a non-empty
    Active_Dataset, switching to the OTHER source replaces that dataset so it
    retains zero Data_Rows from the previously active source, and clears the
    previously active source's load prerequisites.

    Validates: Requirements 2.4
    """
    # Fresh session state with a chosen active source.
    state = initial_session_state()
    state[STATE_ACTIVE_SOURCE] = active_source

    # Populate the previously active source's prerequisites with non-default
    # (sentinel) values so we can assert they get cleared on the switch.
    defaults = initial_session_state()
    for key in SOURCE_PREREQUISITE_KEYS[active_source]:
        # A truthy sentinel distinct from every default (None / False).
        state[key] = "sentinel"

    # Load a non-empty Active_Dataset for the active source.
    apply_successful_load(state, df)
    assert _active_row_count(state) == df.shape[0] >= 1

    new_source = _other_source(active_source)
    switched = switch_active_source(state, new_source)

    # A genuine switch occurred (the sources differ).
    assert switched is True

    # Property 5: the Active_Dataset retains zero rows from the prior source.
    assert _active_row_count(state) == 0

    # The new source is now active, and status/row-count reset to their empty
    # defaults (no stale success/row count carried over from the prior load).
    assert state[STATE_ACTIVE_SOURCE] == new_source
    assert state[STATE_LOAD_STATUS] == defaults[STATE_LOAD_STATUS]
    assert state[STATE_ROW_COUNT] == defaults[STATE_ROW_COUNT]

    # The previously active source's prerequisites were cleared back to default.
    for key in SOURCE_PREREQUISITE_KEYS[active_source]:
        assert state[key] == defaults[key]


@settings(max_examples=100)
@given(active_source=st.sampled_from(_SOURCE_KEYS), df=_nonempty_dataframe())
def test_switching_back_and_forth_keeps_active_dataset_empty(
    active_source: str, df
) -> None:
    """Repeated switching never carries prior rows into the new source.

    Loading data, switching away, loading again, and switching back must each
    time leave the Active_Dataset with zero rows from whichever source was
    previously active.

    Validates: Requirements 2.4
    """
    state = initial_session_state()
    state[STATE_ACTIVE_SOURCE] = active_source

    other = _other_source(active_source)

    # Load into the first source, then switch away.
    apply_successful_load(state, df)
    assert switch_active_source(state, other) is True
    assert _active_row_count(state) == 0

    # Load into the second source, then switch back.
    apply_successful_load(state, df)
    assert _active_row_count(state) == df.shape[0] >= 1
    assert switch_active_source(state, active_source) is True
    assert _active_row_count(state) == 0
