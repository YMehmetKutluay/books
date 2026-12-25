"""Combine the per-year tabs of the reading log into one table.

The sheet has several tabs whose headers differ slightly (for example the
untitled tab uses ``Datum gelezen`` where the year tabs use ``Datum``). This
module maps known header variants to one canonical name, keeps only the
columns present in *every* tab, concatenates the tabs, and parses the dates.

It works on the raw DataFrames the connector returns and never touches the
source.
"""
from __future__ import annotations

from typing import List, Mapping, Tuple

import pandas

# Header variants (lower case) -> canonical column name.
COLUMN_ALIASES = {
    "titel": "Titel",
    "auteur": "Auteur",
    "datum": "Datum",
    "datum gelezen": "Datum",
    "gender": "Gender",
    "gender auteur": "Gender",
    "herkomst": "Herkomst",
    "herkomst auteur": "Herkomst",
}

DATE_COLUMN = "Datum"
DATE_FORMAT = "%d-%m-%Y"
MIN_YEAR = 1900
MAX_LISTED = 10  # problem rows named per kind of date problem


def _canonical(name: object) -> str:
    text = str(name).strip()
    return COLUMN_ALIASES.get(text.casefold(), text)


def parse_dates(values: pandas.Series) -> pandas.Series:
    """Parse day-first dates such as ``26-6-2011``; unparseable values -> NaT."""
    text = values.astype(str).str.strip().replace("", pandas.NA)
    parsed = pandas.to_datetime(text, format=DATE_FORMAT, errors="coerce")
    leftover = parsed.isna() & text.notna()
    if leftover.any():
        parsed[leftover] = pandas.to_datetime(
            text[leftover], format="mixed", dayfirst=True, errors="coerce"
        )
    return parsed


def _date_problems(
    combined: pandas.DataFrame, raw_dates: pandas.Series, out_of_range: pandas.Series
) -> List[str]:
    """Dutch warnings naming the tab and sheet row of every unusable date."""

    def describe(mask: pandas.Series) -> str:
        rows = combined.loc[mask]
        items = []
        for idx, row in rows.head(MAX_LISTED).iterrows():
            book = str(row.get("Titel", "")).strip() or "(geen titel)"
            items.append(
                f"tabblad '{row['__tab']}', rij {row['__row']}: "
                f"'{book}' (datum: '{raw_dates[idx]}')"
            )
        more = len(rows) - len(items)
        text = "; ".join(items)
        return text + (f"; en nog {more}" if more > 0 else "")

    messages: List[str] = []
    if out_of_range.any():
        messages.append(
            f"{int(out_of_range.sum())} rij(en) hebben een datum vóór {MIN_YEAR} of in "
            f"de toekomst en staan niet in de grafieken: {describe(out_of_range)}."
        )
    unreadable = combined[DATE_COLUMN].isna() & ~out_of_range
    if unreadable.any():
        messages.append(
            f"{int(unreadable.sum())} rij(en) hebben een lege of onleesbare datum: "
            f"{describe(unreadable)}."
        )
    return messages


def combine_tabs(
    tabs: Mapping[str, pandas.DataFrame],
) -> Tuple[pandas.DataFrame, List[str]]:
    """Concatenate all tabs on their common columns.

    Returns ``(dataframe, warnings)``. Warnings are Dutch, user-facing notes
    about tabs that were skipped, columns that were dropped, dates that could
    not be read and possible duplicate rows.
    """
    warnings: List[str] = []
    frames: List[pandas.DataFrame] = []
    titles: List[str] = []

    for title, raw in tabs.items():
        if raw is None or raw.shape[1] == 0:
            warnings.append(f"Tabblad '{title}' is leeg en wordt overgeslagen.")
            continue
        frame = raw.copy()
        frame.columns = [_canonical(c) for c in frame.columns]
        # Drop unnamed spacer columns and duplicate header names (keep first).
        frame = frame.loc[:, [c != "" for c in frame.columns]]
        frame = frame.loc[:, ~frame.columns.duplicated()]
        # __tab/__row remember where a row came from (sheet row = index + 2,
        # because row 1 is the header); they are removed again at the end.
        frames.append(frame.assign(__tab=title, __row=range(2, len(frame) + 2)))
        titles.append(title)

    if not frames:
        return pandas.DataFrame(), warnings

    common = [
        c
        for c in frames[0].columns
        if c not in ("__tab", "__row") and all(c in f.columns for f in frames[1:])
    ]
    for title, frame in zip(titles, frames):
        dropped = [c for c in frame.columns if c not in common and c not in ("__tab", "__row")]
        # Only mention dropped columns that actually hold data.
        filled = [c for c in dropped if frame[c].astype(str).str.strip().ne("").any()]
        if filled:
            warnings.append(
                f"Tabblad '{title}': kolommen niet meegenomen omdat ze niet in "
                f"alle tabbladen staan: {', '.join(filled)}."
            )

    combined = pandas.concat(
        [f[common + ["__tab", "__row"]] for f in frames], ignore_index=True
    )

    # Remove rows that have no title and no author (blank/formatting rows).
    key_cols = [c for c in ("Titel", "Auteur") if c in combined.columns]
    if key_cols:
        blank = combined[key_cols].apply(lambda s: s.astype(str).str.strip().eq("")).all(axis=1)
        combined = combined.loc[~blank].reset_index(drop=True)

    if DATE_COLUMN in combined.columns:
        raw_dates = combined[DATE_COLUMN].astype(str).str.strip()
        parsed = parse_dates(combined[DATE_COLUMN])
        # A date before 1900 or in the future is a typo, not a reading date.
        out_of_range = parsed.notna() & (
            (parsed.dt.year < MIN_YEAR) | (parsed > pandas.Timestamp.today())
        )
        parsed[out_of_range] = pandas.NaT
        combined[DATE_COLUMN] = parsed
        warnings.extend(_date_problems(combined, raw_dates, out_of_range))

    # The same book on the same day in two tabs is the same entry (for example
    # the general tab overlapping a year tab): keep the first occurrence.
    dup_cols = [c for c in ("Titel", "Auteur", DATE_COLUMN) if c in combined.columns]
    if len(dup_cols) == 3:
        before = len(combined)
        combined = combined.drop_duplicates(subset=dup_cols).reset_index(drop=True)
        removed = before - len(combined)
        if removed:
            warnings.append(
                f"{removed} dubbele rij(en) verwijderd (zelfde titel, auteur en datum)."
            )

    combined = combined.drop(columns=["__tab", "__row"])
    return combined, warnings
