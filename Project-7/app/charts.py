"""Chart helpers that need no Streamlit, so they can be tested on their own."""
import calendar
from datetime import date

import numpy as np
import pandas as pd
import plotly.graph_objects as go

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def calendar_position(day):
    """Return (week column, weekday row) of a date in a calendar year grid.

    Weeks start on Monday and column 0 is the week that holds 1 January. Row 0 is Monday.
    """
    first_weekday = date(day.year, 1, 1).weekday()
    week = (day.timetuple().tm_yday - 1 + first_weekday) // 7
    return week, day.weekday()


def calendar_figure(daily, year, wave_days=(), zmin=-10, zmax=40):
    """Calendar heatmap of the daily maximum temperature for one year.

    daily      DataFrame with columns date_key and temp_max_c
    wave_days  dates that belong to a heatwave; they get a black outline
    """
    weeks = calendar_position(date(year, 12, 31))[0] + 1
    z = np.full((7, weeks), np.nan)
    text_grid = np.full((7, weeks), "", dtype=object)
    for day, value in zip(daily["date_key"], daily["temp_max_c"]):
        week, row = calendar_position(day)
        if pd.notna(value):
            z[row, week] = float(value)
        text_grid[row, week] = f"{day:%a %d %b %Y}: " + ("no data" if pd.isna(value)
                                                         else f"{float(value):.1f} °C")
    figure = go.Figure(go.Heatmap(
        z=z, text=text_grid, hoverinfo="text", colorscale="YlOrRd", zmin=zmin, zmax=zmax,
        xgap=2, ygap=2, colorbar={"title": "Max °C"}))
    if len(wave_days):
        positions = [calendar_position(d) for d in wave_days if d.year == year]
        figure.add_trace(go.Scatter(
            x=[p[0] for p in positions], y=[p[1] for p in positions], mode="markers",
            marker={"symbol": "square-open", "size": 11, "color": "black",
                    "line": {"width": 2}},
            hoverinfo="skip", name="Heatwave day", showlegend=True))
    month_weeks = [calendar_position(date(year, m, 1))[0] for m in range(1, 13)]
    figure.update_xaxes(tickmode="array", tickvals=month_weeks,
                        ticktext=[calendar.month_abbr[m] for m in range(1, 13)],
                        showgrid=False, zeroline=False)
    figure.update_yaxes(tickmode="array", tickvals=list(range(7)), ticktext=WEEKDAYS,
                        autorange="reversed", showgrid=False, zeroline=False)
    figure.update_layout(height=320, margin={"l": 10, "r": 10, "t": 10, "b": 10},
                         legend={"orientation": "h", "y": -0.15})
    return figure


def heatwave_days(waves):
    """All dates inside the given heatwaves (DataFrame with start_date and end_date)."""
    days = []
    for start, end in zip(waves["start_date"], waves["end_date"]):
        days.extend(d.date() for d in pd.date_range(start, end))
    return days
