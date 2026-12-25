"""The 'Grafieken' page of the dashboard."""
from __future__ import annotations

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
    OTHER,
    UNKNOWN,
    books_per_month,
)

GENDER_COLORS = {"Vrouw": "#d6604d", "Man": "#4393c3"}
GREY = "#bdbdbd"
PALETTE = ["#1b9e77", "#d95f02", "#7570b3", "#e7298a", "#66a61e", "#e6ab02", "#a6761d", "#1f78b4"]

GROUPINGS = {"Geslacht auteur": GENDER_COLUMN, "Herkomst auteur": ORIGIN_COLUMN}


def group_colors(order: List[str], by: str) -> List[str]:
    """One color per group, in ``order``. 'Overig' and 'Onbekend' are grey."""
    colors = []
    palette = iter(PALETTE * 3)
    for name in order:
        if name in (OTHER, UNKNOWN):
            colors.append(GREY)
        elif by == GENDER_COLUMN:
            colors.append(GENDER_COLORS.get(name, GREY))
        else:
            colors.append(next(palette))
    return colors


def month_chart(data: pandas.DataFrame, order: List[str], by: str, legend_title: str) -> alt.LayerChart:
    """Solid line per group plus a dashed grey line for the total."""
    color = alt.Color(
        f"{GROUP_COLUMN}:N",
        title=legend_title,
        scale=alt.Scale(domain=order, range=group_colors(order, by)),
        sort=order,
    )
    x = alt.X(f"{MONTH_COLUMN}:T", title="Maand")
    y = alt.Y(f"{COUNT_COLUMN}:Q", title="Aantal boeken", axis=alt.Axis(tickMinStep=1))
    tooltip = [
        alt.Tooltip(f"{MONTH_COLUMN}:T", format="%Y-%m", title="Maand"),
        GROUP_COLUMN,
        COUNT_COLUMN,
    ]
    total = data.groupby(MONTH_COLUMN, as_index=False)[COUNT_COLUMN].sum()
    total[GROUP_COLUMN] = "Totaal"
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
    dashed = (
        alt.Chart(total)
        .mark_line(strokeDash=[6, 4], color="#444444")
        .encode(x=x, y=y, tooltip=tooltip)
    )
    return lines + dashed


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
    top_n = 5
    if by == ORIGIN_COLUMN:
        top_n = right.slider(
            "Aantal herkomsten apart tonen",
            min_value=2,
            max_value=10,
            value=5,
            help="De overige herkomsten worden samengevoegd onder 'Overig'.",
        )

    data, order = books_per_month(df, by=by, top_n=top_n)
    total = int(data[COUNT_COLUMN].sum())
    st.subheader(f"Boeken per maand, alle jaren ({total} boeken)")
    st.caption(
        "Doorgetrokken lijnen: per groep. Gestreepte lijn: totaal. "
        "Klik op een naam in de legenda om die groep te isoleren "
        "(klik nog eens om alles te tonen, shift-klik om meer groepen te kiezen)."
    )
    st.altair_chart(month_chart(data, order, by, legend_title), width="stretch")
