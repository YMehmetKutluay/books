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
    counts = data.groupby([MONTH_COLUMN, GROUP_COLUMN]).size()
    grid = pandas.MultiIndex.from_product(
        [months, order], names=[MONTH_COLUMN, GROUP_COLUMN]
    )
    table = counts.reindex(grid, fill_value=0).rename(COUNT_COLUMN).reset_index()
    return table, order


def books_per_month_by_origin_share(df: pandas.DataFrame) -> Tuple[pandas.DataFrame, List[str]]:
    """Books per month for every origin, each book divided over its origins.

    A book with two origins counts as 0.5 for each, and a book without an
    origin counts for 'Onbekend', so that the origins of a month add up to the
    number of books read that month. Every month from first to last book is
    included for every origin (0 where none). Returns the table (columns
    ``Maand``, ``Groep``, ``Boeken``) and the group order: most books first,
    'Onbekend' last.
    """
    data = df.loc[df[DATE_COLUMN].notna()].copy()
    empty = pandas.DataFrame(columns=[MONTH_COLUMN, GROUP_COLUMN, COUNT_COLUMN])
    if data.empty:
        return empty, []
    data[GROUP_COLUMN] = _origin_lists(data[ORIGIN_COLUMN])
    data[COUNT_COLUMN] = 1.0 / data[GROUP_COLUMN].map(len)
    data[MONTH_COLUMN] = _month_start(data[DATE_COLUMN])
    data = data.explode(GROUP_COLUMN)

    totals = data.groupby(GROUP_COLUMN)[COUNT_COLUMN].sum()
    order = sorted(
        totals.index,
        key=lambda g: (g == UNKNOWN, -totals[g], g.casefold()),
    )
    counts = data.groupby([MONTH_COLUMN, GROUP_COLUMN])[COUNT_COLUMN].sum()
    grid = pandas.MultiIndex.from_product(
        [_months(data), order], names=[MONTH_COLUMN, GROUP_COLUMN]
    )
    table = counts.reindex(grid, fill_value=0.0).rename(COUNT_COLUMN).reset_index()
    return table, order
