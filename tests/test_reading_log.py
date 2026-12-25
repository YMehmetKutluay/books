"""Tests for combining the per-year tabs (src/reading_log.py)."""
import pandas as pd

from src.reading_log import combine_tabs, parse_dates


def _master():
    return pd.DataFrame(
        [
            ["", "Het onderzoek", "Philippe Claudel", "26-6-2011", "m", "Frans", "", "", "", ""],
            ["", "Vaslav", "Arthur Japin", "8-7-2011", "m", "Nederlands", "", "", "", ""],
        ],
        columns=["Notitie", "Titel", "Auteur", "Datum gelezen", "Gender auteur",
                 "Herkomst auteur", "Publicatie datum", "Taal", "Vertaald", "Categorie"],
    )


def _year():
    return pd.DataFrame(
        [["Home elegies", "Ayad Akhtar", "3-2-2021", "m", "Amerikaans"]],
        columns=["Titel", "Auteur", "Datum", "Gender", "Herkomst"],
    )


def test_common_columns_and_row_count():
    df, _ = combine_tabs({"Blad1": _master(), "2021": _year()})
    assert list(df.columns) == ["Titel", "Auteur", "Datum", "Gender", "Herkomst"]
    assert len(df) == 3


def test_dates_are_day_first():
    df, _ = combine_tabs({"2021": _year()})
    assert df["Datum"].iloc[0] == pd.Timestamp(2021, 2, 3)
    s = parse_dates(pd.Series(["26-6-2011", "8-7-2011"]))
    assert s.tolist() == [pd.Timestamp(2011, 6, 26), pd.Timestamp(2011, 7, 8)]


def test_bad_date_is_nat_and_warned():
    y = _year()
    y.loc[1] = ["X", "Y", "geen datum", "v", "Frans"]
    df, warnings = combine_tabs({"2021": y})
    assert df["Datum"].isna().sum() == 1
    assert any("datum" in w for w in warnings)


def test_blank_rows_dropped_and_empty_tab_skipped():
    y = _year()
    y.loc[1] = ["", "", "", "", ""]
    df, warnings = combine_tabs({"2021": y, "Leeg": pd.DataFrame()})
    assert len(df) == 1
    assert any("Leeg" in w for w in warnings)


def test_duplicates_are_reported_not_removed():
    y = _year()
    y.loc[1] = y.loc[0]
    df, warnings = combine_tabs({"Blad2": y})
    assert len(df) == 2
    assert any("dubbel" in w for w in warnings)


def test_dropped_columns_with_data_are_reported():
    m = _master()
    m.loc[0, "Taal"] = "Frans"
    _, warnings = combine_tabs({"Blad1": m, "2021": _year()})
    assert any("Taal" in w for w in warnings)


def test_out_of_range_dates_are_flagged_with_tab_and_row_and_excluded():
    y = _year()
    y.loc[1] = ["Oud boek", "Iemand", "5-5-1050", "v", "Frans"]
    y.loc[2] = ["Toekomst", "Iemand", "5-5-2999", "v", "Frans"]
    df, warnings = combine_tabs({"2021": y})
    assert df["Datum"].isna().sum() == 2
    text = " ".join(warnings)
    assert "tabblad '2021', rij 3" in text and "Oud boek" in text and "5-5-1050" in text
    assert "rij 4" in text and "Toekomst" in text


def test_unreadable_date_names_its_row_and_helper_columns_are_removed():
    y = _year()
    y.loc[1] = ["Raar", "Iemand", "geen datum", "v", "Frans"]
    df, warnings = combine_tabs({"2021": y})
    assert list(df.columns) == ["Titel", "Auteur", "Datum", "Gender", "Herkomst"]
    assert any("rij 3" in w and "Raar" in w and "geen datum" in w for w in warnings)
