import pandas as pd
import pytest

from app import format_dates_for_display
from src.plot_data import books_per_month, gender_label, origin_labels


def _df():
    return pd.DataFrame(
        {
            "Datum": pd.to_datetime(["2021-01-01", "2021-01-07", "2021-03-08", "2021-03-31", "2020-11-05", None]),
            "Gender": ["v", "m", "V", "x", "m", "m"],
            "Herkomst": ["Frans", "frans ", "Nederlands", "", "Grieks & Nederlands", "Frans"],
        }
    )


def test_gender_label():
    assert [gender_label(x) for x in ["v", " M ", "", None, "x"]] == [
        "Vrouw", "Man", "Onbekend", "Onbekend", "Onbekend",
    ]


def test_books_per_month_by_gender_fills_gaps_and_ignores_undated():
    out, order = books_per_month(_df())
    assert order == ["Vrouw", "Man", "Onbekend"]
    months = out["Maand"].drop_duplicates()
    assert months.iloc[0] == pd.Timestamp("2020-11-01")
    assert months.iloc[-1] == pd.Timestamp("2021-03-01")
    assert len(months) == 5
    assert out["Boeken"].sum() == 5
    jan = out[out.Maand == "2021-01-01"].set_index("Groep")["Boeken"]
    assert jan["Vrouw"] == 1 and jan["Man"] == 1


def test_origin_groups_top_n_other_and_unknown():
    labels, order = origin_labels(_df()["Herkomst"], top_n=1)
    assert order == ["Frans", "Overig", "Onbekend"]
    assert labels.tolist() == ["Frans", "Frans", "Overig", "Onbekend", "Overig", "Frans"]


def test_books_per_month_by_origin_keeps_total():
    out, order = books_per_month(_df(), by="Herkomst", top_n=2)
    assert out["Boeken"].sum() == 5
    assert set(out["Groep"]) == set(order)
    assert order[0] == "Frans"


def test_empty_and_unknown_grouping():
    empty = pd.DataFrame({"Datum": pd.to_datetime([None]), "Gender": ["m"], "Herkomst": ["x"]})
    assert books_per_month(empty)[0].empty
    with pytest.raises(ValueError):
        books_per_month(_df(), by="Taal")


def test_dates_displayed_as_iso():
    out = format_dates_for_display(pd.DataFrame({"Datum": pd.to_datetime(["2011-06-26"]), "T": ["a"]}))
    assert out["Datum"].iloc[0] == "2011-06-26"
