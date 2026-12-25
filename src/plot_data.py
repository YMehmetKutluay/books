"""Aggregations behind the dashboard plots (pure pandas, no Streamlit)."""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

import pandas

DATE_COLUMN = "Datum"
GENDER_COLUMN = "Gender"
ORIGIN_COLUMN = "Herkomst"

GROUP_COLUMN = "Groep"
COUNT_COLUMN = "Boeken"
MONTH_COLUMN = "Maand"

UNKNOWN = "Onbekend"
OTHER = "Overig"
GENDER_ORDER = ["Vrouw", "Man", UNKNOWN]
# A book with several origins is written like "Grieks & Nederlands".
ORIGIN_SEPARATOR = "&"


def _clean(value: object) -> str:
    if value is None or value is pandas.NA:
        return ""
    return " ".join(str(value).split())


def gender_label(value: object) -> str:
    """Map the sheet's ``v``/``m`` codes to a Dutch label."""
    text = _clean(value).casefold()
    if text == "v":
        return "Vrouw"
    if text == "m":
        return "Man"
    return UNKNOWN


def split_origins(value: object) -> List[str]:
    """Origins of one book. 'Grieks & Nederlands' gives two; blank gives none."""
    parts = [_clean(p) for p in str(_clean(value)).split(ORIGIN_SEPARATOR)]
    return [p for p in parts if p]


def _origin_lists(values: pandas.Series) -> pandas.Series:
    """Per book, its distinct origins using one spelling per origin.

    Matching ignores case and extra spaces; the most common spelling is used as
    the label. A book without an origin gets ``['Onbekend']``.
    """
    split = values.map(split_origins)
    spellings: Dict[str, Dict[str, int]] = {}
    for parts in split:
        for part in parts:
            counts = spellings.setdefault(part.casefold(), {})
            counts[part] = counts.get(part, 0) + 1
    # Most common spelling; on a tie prefer one that is not all lower case.
    label = {
        key: max(c, key=lambda s: (c[s], s != s.lower(), s)) for key, c in spellings.items()
    }

    def normalize(parts: List[str]) -> List[str]:
        if not parts:
            return [UNKNOWN]
        return list(dict.fromkeys(label[p.casefold()] for p in parts))

    return split.map(normalize)


def origin_options(df: pandas.DataFrame) -> List[Tuple[str, int]]:
    """All origins with their number of books, most frequent first.

    Books without an origin are not listed. A book with two origins counts for
    both.
    """
    dated = df.loc[df[DATE_COLUMN].notna()]
    counts: Dict[str, int] = {}
    for parts in _origin_lists(dated[ORIGIN_COLUMN]):
        for part in parts:
            if part != UNKNOWN:
                counts[part] = counts.get(part, 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], item[0].casefold()))


def _months(data: pandas.DataFrame) -> pandas.DatetimeIndex:
    first = data[DATE_COLUMN].min().to_period("M").to_timestamp()
    last = data[DATE_COLUMN].max().to_period("M").to_timestamp()
    return pandas.date_range(first, last, freq="MS")


def _month_start(dates: pandas.Series) -> pandas.Series:
    return dates.dt.to_period("M").dt.to_timestamp()


def books_per_month_total(df: pandas.DataFrame) -> pandas.DataFrame:
    """All books per month, every month from first to last (0 where none).

    Columns: ``Maand``, ``Boeken``.
    """
    data = df.loc[df[DATE_COLUMN].notna()]
    if data.empty:
        return pandas.DataFrame(columns=[MONTH_COLUMN, COUNT_COLUMN])
    counts = _month_start(data[DATE_COLUMN]).value_counts()
    counts = counts.reindex(_months(data), fill_value=0)
    out = counts.rename(COUNT_COLUMN).rename_axis(MONTH_COLUMN).reset_index()
    return out.sort_values(MONTH_COLUMN, ignore_index=True)


def books_per_month(
    df: pandas.DataFrame,
    by: str = GENDER_COLUMN,
    selected: Optional[Sequence[str]] = None,
) -> Tuple[pandas.DataFrame, List[str]]:
    """Books per month and group, across all years.

    ``by`` is ``'Gender'`` or ``'Herkomst'``. For ``'Herkomst'`` only the
    origins in ``selected`` are included (a book with several origins counts in
    each selected one). Every month between the first and last book of the
    whole log is included, with 0 where nothing was read. Returns the table
    (columns ``Maand``, ``Groep``, ``Boeken``) and the group order.
    """
    data = df.loc[df[DATE_COLUMN].notna()].copy()
    empty = pandas.DataFrame(columns=[MONTH_COLUMN, GROUP_COLUMN, COUNT_COLUMN])
    if by == GENDER_COLUMN:
        order = list(GENDER_ORDER)
        data[GROUP_COLUMN] = data[GENDER_COLUMN].map(gender_label)
    elif by == ORIGIN_COLUMN:
        order = list(selected or [])
        if data.empty or not order:
            return empty, order
        data[GROUP_COLUMN] = _origin_lists(data[ORIGIN_COLUMN])
    else:
        raise ValueError(f"Unknown grouping: {by!r}")
    if data.empty:
        return empty, order

    months = _months(data)
    data[MONTH_COLUMN] = _month_start(data[DATE_COLUMN])
    if by == ORIGIN_COLUMN:
        data = data.explode(GROUP_COLUMN)
        data = data.loc[data[GROUP_COLUMN].isin(order)]
    return _monthly_table(data, months, order), order


def _monthly_table(
    data: pandas.DataFrame, months: pandas.DatetimeIndex, order: List[str]
) -> pandas.DataFrame:
    """Count rows per month and group, with 0 for every missing combination."""
    counts = data.groupby([MONTH_COLUMN, GROUP_COLUMN]).size()
    grid = pandas.MultiIndex.from_product(
        [months, order], names=[MONTH_COLUMN, GROUP_COLUMN]
    )
    return counts.reindex(grid, fill_value=0).rename(COUNT_COLUMN).reset_index()


def books_per_month_top_origins(
    df: pandas.DataFrame, top_n: int = 3
) -> Tuple[pandas.DataFrame, List[str]]:
    """Books per month for the ``top_n`` most read origins, the rest as 'Overig'.

    A book counts once per group: a book whose origins are all outside the top
    counts once in 'Overig'. Books without an origin form 'Onbekend'. Groups
    are ordered: top origins (most books first), 'Overig', 'Onbekend'; only
    groups that occur are returned. Columns: ``Maand``, ``Groep``, ``Boeken``.
    """
    data = df.loc[df[DATE_COLUMN].notna()].copy()
    empty = pandas.DataFrame(columns=[MONTH_COLUMN, GROUP_COLUMN, COUNT_COLUMN])
    if data.empty:
        return empty, []
    top = [name for name, _ in origin_options(df)[:top_n]]

    def regroup(parts: List[str]) -> List[str]:
        return list(
            dict.fromkeys(p if p in top or p == UNKNOWN else OTHER for p in parts)
        )

    data[GROUP_COLUMN] = _origin_lists(data[ORIGIN_COLUMN]).map(regroup)
    data = data.explode(GROUP_COLUMN)
    present = set(data[GROUP_COLUMN])
    order = [g for g in top + [OTHER, UNKNOWN] if g in present]
    data[MONTH_COLUMN] = _month_start(data[DATE_COLUMN])
    return _monthly_table(data, _months(data), order), order



# Period name -> (pandas period code, pandas range frequency for gap filling).
# Weeks run Monday to Sunday and are labeled by their Monday.
PERIODS = {"week": ("W", "W-MON"), "maand": ("M", "MS"), "jaar": ("Y", "YS")}
PERIOD_COLUMN = "Periode"


def books_per_period(df: pandas.DataFrame, period: str) -> pandas.DataFrame:
    """All books per ``'week'``, ``'maand'`` or ``'jaar'`` over the whole log.

    Every period from the first to the last book is included, with 0 where
    nothing was read. ``Periode`` is the first day of the period. Columns:
    ``Periode``, ``Boeken``.
    """
    if period not in PERIODS:
        raise ValueError(f"Unknown period: {period!r}")
    code, range_freq = PERIODS[period]
    dates = df.loc[df[DATE_COLUMN].notna(), DATE_COLUMN]
    if dates.empty:
        return pandas.DataFrame(columns=[PERIOD_COLUMN, COUNT_COLUMN])
    starts = dates.dt.to_period(code).dt.start_time.dt.normalize()
    counts = starts.value_counts()
    full = pandas.date_range(starts.min(), starts.max(), freq=range_freq)
    counts = counts.reindex(full, fill_value=0)
    out = counts.rename(COUNT_COLUMN).rename_axis(PERIOD_COLUMN).reset_index()
    return out.sort_values(PERIOD_COLUMN, ignore_index=True)
