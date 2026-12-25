"""Aggregations behind the dashboard plots (pure pandas, no Streamlit)."""
from __future__ import annotations

from typing import List, Tuple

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


def origin_labels(values: pandas.Series, top_n: int) -> Tuple[pandas.Series, List[str]]:
    """Group origins: the ``top_n`` most frequent stay, the rest become 'Overig'.

    Matching ignores case and extra spaces (the first spelling seen is used as
    the label). Blank values become 'Onbekend'. Returns the labels and the
    group order: most frequent first, then 'Overig', then 'Onbekend'.
    """
    cleaned = values.map(_clean)
    keys = cleaned.str.casefold()
    display = cleaned.groupby(keys).first()
    counts = keys[keys != ""].value_counts()
    top_keys = list(counts.index[:top_n])
    top_labels = [display[k] for k in top_keys]

    def label(key: str) -> str:
        if key == "":
            return UNKNOWN
        return display[key] if key in top_keys else OTHER

    labels = keys.map(label)
    order = top_labels[:]
    if (labels == OTHER).any():
        order.append(OTHER)
    if (labels == UNKNOWN).any():
        order.append(UNKNOWN)
    return labels, order


def books_per_month(
    df: pandas.DataFrame, by: str = GENDER_COLUMN, top_n: int = 5
) -> Tuple[pandas.DataFrame, List[str]]:
    """Books per month and group, across all years.

    ``by`` is ``'Gender'`` or ``'Herkomst'``. Every month between the first and
    last book is included, with 0 where nothing was read. Returns the table
    (columns ``Maand``, ``Groep``, ``Boeken``) and the group order.
    """
    data = df.loc[df[DATE_COLUMN].notna()].copy()
    if by == GENDER_COLUMN:
        data[GROUP_COLUMN] = data[GENDER_COLUMN].map(gender_label)
        order = list(GENDER_ORDER)
    elif by == ORIGIN_COLUMN:
        data[GROUP_COLUMN], order = origin_labels(data[ORIGIN_COLUMN], top_n)
    else:
        raise ValueError(f"Unknown grouping: {by!r}")
    if data.empty:
        return pandas.DataFrame(columns=[MONTH_COLUMN, GROUP_COLUMN, COUNT_COLUMN]), order

    data[MONTH_COLUMN] = data[DATE_COLUMN].dt.to_period("M").dt.to_timestamp()
    counts = data.groupby([MONTH_COLUMN, GROUP_COLUMN]).size()
    months = pandas.date_range(data[MONTH_COLUMN].min(), data[MONTH_COLUMN].max(), freq="MS")
    grid = pandas.MultiIndex.from_product(
        [months, order], names=[MONTH_COLUMN, GROUP_COLUMN]
    )
    table = counts.reindex(grid, fill_value=0).rename(COUNT_COLUMN).reset_index()
    return table, order
