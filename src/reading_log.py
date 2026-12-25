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
        frames.append(frame.assign(__tab=title))
        titles.append(title)

    if not frames:
        return pandas.DataFrame(), warnings

    common = [
        c
        for c in frames[0].columns
        if c != "__tab" and all(c in f.columns for f in frames[1:])
    ]
    for title, frame in zip(titles, frames):
        dropped = [c for c in frame.columns if c not in common and c != "__tab"]
        # Only mention dropped columns that actually hold data.
        filled = [c for c in dropped if frame[c].astype(str).str.strip().ne("").any()]
        if filled:
            warnings.append(
                f"Tabblad '{title}': kolommen niet meegenomen omdat ze niet in "
                f"alle tabbladen staan: {', '.join(filled)}."
            )

    combined = pandas.concat([f[common] for f in frames], ignore_index=True)

    # Remove rows that have no title and no author (blank/formatting rows).
    key_cols = [c for c in ("Titel", "Auteur") if c in combined.columns]
    if key_cols:
        blank = combined[key_cols].apply(lambda s: s.astype(str).str.strip().eq("")).all(axis=1)
        combined = combined.loc[~blank].reset_index(drop=True)

    if DATE_COLUMN in combined.columns:
        combined[DATE_COLUMN] = parse_dates(combined[DATE_COLUMN])
        bad = int(combined[DATE_COLUMN].isna().sum())
        if bad:
            warnings.append(f"{bad} rij(en) hebben een lege of onleesbare datum.")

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

    return combined, warnings
