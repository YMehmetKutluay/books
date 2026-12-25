"""The 'Grafieken' page of the dashboard."""
from __future__ import annotations

import itertools
from typing import List

import altair as alt
import pandas
import streamlit as st

from src.plot_data import (
    COUNT_COLUMN,
    DATE_COLUMN,
    GENDER_COLUMN,
    GROUP_COLUMN,
    MONTH_COLUMN,
    ORIGIN_COLUMN,
    UNKNOWN,
    books_per_month,
    books_per_month_by_origin_share,
    books_per_month_total,
    origin_options,
)

GENDER_COLORS = {"Vrouw": "#d6604d", "Man": "#4393c3"}
GREY = "#bdbdbd"
PALETTE = [
    "#1b9e77", "#d95f02", "#7570b3", "#e7298a", "#66a61e", "#e6ab02", "#a6761d", "#1f78b4",
    "#4e79a7", "#f28e2b", "#e15759", "#76b7b2", "#59a14f", "#edc948", "#b07aa1", "#ff9da7",
    "#9c755f", "#bab0ac", "#8cd17d", "#b6992d", "#499894", "#d37295", "#86bcb6", "#fabfd2",
]

GROUPINGS = {"Geslacht auteur": GENDER_COLUMN, "Herkomst auteur": ORIGIN_COLUMN}
DEFAULT_ORIGINS = 3  # most frequent origins preselected
ORIGIN_CHOICE_KEY = "herkomst_keuze"  # session key of the origin multiselect


def group_colors(order: List[str], by: str) -> List[str]:
    """One color per group, in ``order``. 'Onbekend' is grey."""
    colors = []
    palette = itertools.cycle(PALETTE)  # repeats if there are more groups than colors
    for name in order:
        if name == UNKNOWN:
            colors.append(GREY)
        elif by == GENDER_COLUMN:
            colors.append(GENDER_COLORS.get(name, GREY))
        else:
            colors.append(next(palette))
    return colors


def month_chart(
    data: pandas.DataFrame,
    total: pandas.DataFrame,
    order: List[str],
    by: str,
    legend_title: str,
) -> alt.LayerChart:
    """Solid line per group plus a dashed line for all books read.

    ``total`` always holds every book, whatever groups are shown in ``data``.
    """
    x = alt.X(f"{MONTH_COLUMN}:T", title="Maand")
    y = alt.Y(f"{COUNT_COLUMN}:Q", title="Aantal boeken", axis=alt.Axis(tickMinStep=1))
    total_tooltip = [
        alt.Tooltip(f"{MONTH_COLUMN}:T", format="%Y-%m", title="Maand"),
        alt.Tooltip(f"{COUNT_COLUMN}:Q", title="Alle boeken"),
    ]
    dashed = (
        alt.Chart(total)
        .mark_line(strokeDash=[6, 4], color="#444444")
        .encode(x=x, y=y, tooltip=total_tooltip)
    )
    if data.empty:
        return dashed

    color = alt.Color(
        f"{GROUP_COLUMN}:N",
        title=legend_title,
        scale=alt.Scale(domain=order, range=group_colors(order, by)),
        sort=order,
    )
    tooltip = [
        alt.Tooltip(f"{MONTH_COLUMN}:T", format="%Y-%m", title="Maand"),
        GROUP_COLUMN,
        COUNT_COLUMN,
    ]
    # Clicking a legend entry isolates that group (click again to show all);
    # shift-click adds more groups. The dashed total stays visible.
    pick = alt.selection_point(fields=[GROUP_COLUMN], bind="legend")
    lines = (
        alt.Chart(data)
        .mark_line(point=True)
        .encode(
            x=x,
            y=y,
            color=color,
            tooltip=tooltip,
            opacity=alt.condition(pick, alt.value(1), alt.value(0.1)),
        )
        .add_params(pick)
    )
    return lines + dashed


def area_chart(
    data: pandas.DataFrame,
    total: pandas.DataFrame,
    order: List[str],
    legend_title: str,
) -> alt.LayerChart:
    """Stacked area per origin, with the dashed total line on top."""
    x = alt.X(f"{MONTH_COLUMN}:T", title="Maand")
    y = alt.Y(f"{COUNT_COLUMN}:Q", title="Aantal boeken", axis=alt.Axis(tickMinStep=1))
    color = alt.Color(
        f"{GROUP_COLUMN}:N",
        title=legend_title,
        scale=alt.Scale(domain=order, range=group_colors(order, ORIGIN_COLUMN)),
        sort=order,
        legend=alt.Legend(symbolLimit=0),
    )
    pick = alt.selection_point(fields=[GROUP_COLUMN], bind="legend")
    areas = (
        alt.Chart(data)
        .mark_area()
        .encode(
            x=x,
            y=alt.Y(f"{COUNT_COLUMN}:Q", title="Aantal boeken", stack="zero"),
            color=color,
            opacity=alt.condition(pick, alt.value(0.9), alt.value(0.15)),
            tooltip=[
                alt.Tooltip(f"{MONTH_COLUMN}:T", format="%Y-%m", title="Maand"),
                GROUP_COLUMN,
                alt.Tooltip(f"{COUNT_COLUMN}:Q", format=".2~f", title="Boeken"),
            ],
        )
        .add_params(pick)
    )
    dashed = (
        alt.Chart(total)
        .mark_line(strokeDash=[6, 4], color="#222222")
        .encode(
            x=x,
            y=y,
            tooltip=[
                alt.Tooltip(f"{MONTH_COLUMN}:T", format="%Y-%m", title="Maand"),
                alt.Tooltip(f"{COUNT_COLUMN}:Q", title="Alle boeken"),
            ],
        )
    )
    return areas + dashed


def render_plots_page(state) -> None:
    st.title("📊 Grafieken")
    df = state.get("active_dataset")
    if df is None:
        st.info("Laad eerst je gegevens op de pagina 'Gegevens'.")
        return
    missing = [c for c in (DATE_COLUMN, GENDER_COLUMN, ORIGIN_COLUMN) if c not in df.columns]
    if missing:
        st.warning(f"Er ontbreken kolommen voor de grafieken: {', '.join(missing)}.")
        return
    if df[DATE_COLUMN].notna().sum() == 0:
        st.warning("Geen boeken met een geldige datum gevonden.")
        return

    left, right = st.columns(2)
    legend_title = left.radio("Groepeer op", list(GROUPINGS), horizontal=True)
    by = GROUPINGS[legend_title]

    selected: List[str] = []
    all_selected = False
    if by == ORIGIN_COLUMN:
        options = origin_options(df)
        counts = dict(options)
        names = [name for name, _ in options]
        # The multiselect keeps its value in session state under a key, so the
        # "Alles selecteren" button can set it. Drop choices that no longer exist.
        if ORIGIN_CHOICE_KEY not in state:
            state[ORIGIN_CHOICE_KEY] = names[:DEFAULT_ORIGINS]
        else:
            state[ORIGIN_CHOICE_KEY] = [n for n in state[ORIGIN_CHOICE_KEY] if n in names]

        def select_all() -> None:
            state[ORIGIN_CHOICE_KEY] = list(names)

        selected = right.multiselect(
            "Herkomst (kies er één of meer)",
            options=names,
            key=ORIGIN_CHOICE_KEY,
            format_func=lambda name: f"{name} ({counts[name]})",
            help="Typ om te zoeken. Tussen haakjes staat het aantal boeken. "
            "Een boek met twee herkomsten, zoals 'Grieks & Nederlands', telt voor beide.",
            placeholder="Kies een herkomst",
        )
        right.button("Alles selecteren", on_click=select_all)
        all_selected = bool(names) and set(selected) == set(names)

    total = books_per_month_total(df)
    st.subheader(f"Boeken per maand, alle jaren ({int(total[COUNT_COLUMN].sum())} boeken in totaal)")

    if all_selected:
        data, order = books_per_month_by_origin_share(df)
        st.caption(
            "Alle herkomsten zijn gekozen, daarom een gestapeld vlakdiagram: elke laag is een herkomst. "
            "Een boek met twee herkomsten wordt over beide verdeeld, zodat de lagen samen precies het "
            "totaal vormen (de gestreepte lijn). Klik op een naam in de legenda om een herkomst te isoleren."
        )
        st.altair_chart(area_chart(data, total, order, legend_title), width="stretch")
        return

    data, order = books_per_month(df, by=by, selected=selected)
    st.caption(
        "Gestreepte lijn: alle gelezen boeken, ook als ze niet bij de gekozen groepen horen. "
        "Doorgetrokken lijnen: de gekozen groepen. Klik op een naam in de legenda om die "
        "groep te isoleren (klik nog eens om alles te tonen, shift-klik om meer groepen te kiezen)."
    )
    if by == ORIGIN_COLUMN and not selected:
        st.info("Kies hierboven een of meer herkomsten om ze met het totaal te vergelijken.")
    st.altair_chart(month_chart(data, total, order, by, legend_title), width="stretch")
