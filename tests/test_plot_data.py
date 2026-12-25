import pandas as pd
import pytest

from app import format_dates_for_display
from src.plot_data import (
    books_per_month,
    books_per_month_total,
    gender_label,
    origin_options,
    split_origins,
)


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


def test_split_origins():
    assert split_origins("Grieks & Nederlands") == ["Grieks", "Nederlands"]
    assert split_origins("  ") == []
    assert split_origins(None) == []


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


def test_total_covers_all_dated_books_and_months():
    total = books_per_month_total(_df())
    assert total["Boeken"].sum() == 5
    assert len(total) == 5
    assert total["Maand"].is_monotonic_increasing
    assert total.set_index("Maand")["Boeken"][pd.Timestamp("2021-02-01")] == 0


def test_origin_options_merge_spellings_split_and_sort_by_count():
    # Frans x2 (dated), Nederlands x2 (one via "Grieks & Nederlands"), Grieks x1
    assert origin_options(_df()) == [("Frans", 2), ("Nederlands", 2), ("Grieks", 1)]


def test_books_per_month_by_selected_origins_counts_multi_origin_books_in_each():
    out, order = books_per_month(_df(), by="Herkomst", selected=["Nederlands", "Grieks"])
    assert order == ["Nederlands", "Grieks"]
    nov = out[out.Maand == "2020-11-01"].set_index("Groep")["Boeken"]
    assert nov["Nederlands"] == 1 and nov["Grieks"] == 1
    assert out["Boeken"].sum() == 3
    # months span the whole log, not just the selected origins
    assert out["Maand"].min() == pd.Timestamp("2020-11-01")
    assert out["Maand"].max() == pd.Timestamp("2021-03-01")


def test_no_selected_origins_gives_empty_table():
    out, order = books_per_month(_df(), by="Herkomst", selected=[])
    assert out.empty and order == []


def test_empty_and_unknown_grouping():
    empty = pd.DataFrame({"Datum": pd.to_datetime([None]), "Gender": ["m"], "Herkomst": ["x"]})
    assert books_per_month(empty)[0].empty
    assert books_per_month_total(empty).empty
    with pytest.raises(ValueError):
        books_per_month(_df(), by="Taal")


def test_dates_displayed_as_iso():
    out = format_dates_for_display(pd.DataFrame({"Datum": pd.to_datetime(["2011-06-26"]), "T": ["a"]}))
    assert out["Datum"].iloc[0] == "2011-06-26"


def test_group_colors_handles_more_groups_than_palette_colors():
    from src.plots_page import PALETTE, group_colors

    names = [f"Herkomst {i}" for i in range(len(PALETTE) * 3 + 5)]
    colors = group_colors(names, "Herkomst")
    assert len(colors) == len(names)
    assert colors[0] == colors[len(PALETTE)]  # cycles instead of failing


def test_top_origins_group_the_rest_as_overig_and_unknown_last():
    from src.plot_data import books_per_month_top_origins

    df = _df()  # Frans 2, Nederlands 2, Grieks 1 (shared with Nederlands), 1 unknown
    table, order = books_per_month_top_origins(df, top_n=1)
    assert order == ["Frans", "Overig", "Onbekend"]
    assert table.groupby("Groep")["Boeken"].sum().to_dict() == {"Frans": 2, "Overig": 2, "Onbekend": 1}
    # the book "Grieks & Nederlands" has no top origin: it counts once in Overig
    nov = table[table.Maand == "2020-11-01"].set_index("Groep")["Boeken"]
    assert nov["Overig"] == 1


def test_top_origins_book_with_top_and_other_origin_counts_in_both():
    from src.plot_data import books_per_month_top_origins

    df = pd.DataFrame(
        {"Datum": pd.to_datetime(["2021-01-01", "2021-01-02"]), "Gender": ["m", "m"],
         "Herkomst": ["Frans", "Frans & Grieks"]}
    )
    table, order = books_per_month_top_origins(df, top_n=1)
    assert order == ["Frans", "Overig"]
    assert table.groupby("Groep")["Boeken"].sum().to_dict() == {"Frans": 2, "Overig": 1}


def test_top_origins_empty():
    from src.plot_data import books_per_month_top_origins

    empty = pd.DataFrame({"Datum": pd.to_datetime([None]), "Gender": ["m"], "Herkomst": ["x"]})
    assert books_per_month_top_origins(empty)[0].empty


def test_books_per_period_week_month_year_fill_gaps():
    from src.plot_data import books_per_period

    df = _df()  # 5 dated books: 2020-11-05, 2021-01-01, 2021-01-07, 2021-03-08, 2021-03-31
    year = books_per_period(df, "jaar")
    assert year["Boeken"].tolist() == [1, 4]
    assert year["Periode"].dt.year.tolist() == [2020, 2021]

    month = books_per_period(df, "maand")
    assert month["Boeken"].sum() == 5 and len(month) == 5
    assert month["Periode"].iloc[0] == pd.Timestamp("2020-11-01")

    week = books_per_period(df, "week")
    assert week["Boeken"].sum() == 5
    assert (week["Periode"].dt.day_of_week == 0).all()  # Mondays
    assert week["Periode"].diff().dropna().eq(pd.Timedelta(days=7)).all()  # no gaps
    # 2021-01-01 (Friday) and 2021-01-07 (Thursday) fall in different weeks
    assert week.set_index("Periode")["Boeken"][pd.Timestamp("2020-12-28")] == 1
    assert week.set_index("Periode")["Boeken"][pd.Timestamp("2021-01-04")] == 1


def test_books_per_period_empty_and_unknown():
    from src.plot_data import books_per_period

    empty = pd.DataFrame({"Datum": pd.to_datetime([None]), "Gender": ["m"], "Herkomst": ["x"]})
    assert books_per_period(empty, "maand").empty
    with pytest.raises(ValueError):
        books_per_period(_df(), "dag")
