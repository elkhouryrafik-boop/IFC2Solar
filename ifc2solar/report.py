"""HTML report generation: aggregate results, build Plotly charts, render Jinja2."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import numpy as np

from .solar import MONTH_NAMES, SurfaceSolar
from .utils import azimuth_to_cardinal, human_area, human_energy

log = logging.getLogger(__name__)

GROUP_ORDER = ["Roof", "South", "East", "West", "North", "Window", "Floor"]
GROUP_COLORS = {
    "Roof": "#f4a259",
    "South": "#e76f51",
    "East": "#f4d35e",
    "West": "#2a9d8f",
    "North": "#264653",
    "Window": "#8ecae6",
    "Floor": "#9b9b9b",
}
TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"


def _heat_color(value: float, vmin: float, vmax: float) -> str:
    """Map a value to a yellow->red heat color for table cells."""
    if vmax <= vmin:
        f = 0.5
    else:
        f = (value - vmin) / (vmax - vmin)
    f = max(0.0, min(1.0, f))
    # interpolate light-yellow (#fff7bc) -> deep-orange (#d7301f)
    c0 = np.array([255, 247, 188])
    c1 = np.array([215, 48, 31])
    c = (c0 + (c1 - c0) * f).astype(int)
    return f"rgb({c[0]},{c[1]},{c[2]})"


def _fig_json(fig) -> str:
    return json.dumps(fig, default=lambda o: o.tolist() if isinstance(o, np.ndarray) else o)


def _monthly_fig(results: list[SurfaceSolar]) -> dict:
    groups: dict[str, list[SurfaceSolar]] = {}
    for r in results:
        groups.setdefault(r.surface.group, []).append(r)
    traces = []
    for g in GROUP_ORDER:
        rs = groups.get(g)
        if not rs:
            continue
        total_area = sum(r.surface.area for r in rs) or 1.0
        monthly = np.zeros(12)
        for r in rs:
            monthly += r.monthly_kwh_m2 * r.surface.area
        monthly /= total_area  # area-weighted mean kWh/m2
        traces.append({
            "type": "bar",
            "name": g,
            "x": MONTH_NAMES,
            "y": [round(v, 1) for v in monthly],
            "marker": {"color": GROUP_COLORS.get(g, "#888")},
        })
    layout = {
        "barmode": "group",
        "title": "Monthly incident radiation by orientation",
        "xaxis": {"title": "Month"},
        "yaxis": {"title": "kWh/m²"},
        "legend": {"orientation": "h"},
        "margin": {"t": 50},
    }
    return {"data": traces, "layout": layout}


def _rose_fig(results: list[SurfaceSolar]) -> dict:
    dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    sums = {d: 0.0 for d in dirs}
    areas = {d: 0.0 for d in dirs}
    for r in results:
        if r.surface.group in ("Roof", "Floor"):
            continue
        d = azimuth_to_cardinal(r.surface.azimuth)
        sums[d] += r.annual_kwh_m2 * r.surface.area
        areas[d] += r.surface.area
    r_vals = [round(sums[d] / areas[d], 0) if areas[d] > 0 else 0.0 for d in dirs]
    trace = {
        "type": "barpolar",
        "r": r_vals,
        "theta": dirs,
        "marker": {"color": r_vals, "colorscale": "YlOrRd"},
        "name": "kWh/m²",
    }
    layout = {
        "title": "Solar rose — annual radiation by facade orientation",
        "polar": {"angularaxis": {"direction": "clockwise", "rotation": 90}},
        "margin": {"t": 50},
    }
    return {"data": [trace], "layout": layout}


def _pie_fig(results: list[SurfaceSolar]) -> dict:
    totals: dict[str, float] = {}
    for r in results:
        totals[r.surface.group] = totals.get(r.surface.group, 0.0) + r.annual_kwh
    labels = [g for g in GROUP_ORDER if g in totals and totals[g] > 0]
    values = [round(totals[g], 0) for g in labels]
    colors = [GROUP_COLORS.get(g, "#888") for g in labels]
    trace = {
        "type": "pie",
        "labels": labels,
        "values": values,
        "marker": {"colors": colors},
        "hole": 0.4,
    }
    layout = {"title": "Annual incident energy split (kWh)", "margin": {"t": 50}}
    return {"data": [trace], "layout": layout}


def _scatter3d_fig(results: list[SurfaceSolar]) -> dict:
    xs, ys, zs, cs, texts = [], [], [], [], []
    for r in results:
        c = r.surface.centroid
        xs.append(float(c[0]))
        ys.append(float(c[1]))
        zs.append(float(c[2]))
        cs.append(round(r.annual_kwh_m2, 0))
        texts.append(f"{r.surface.name}<br>{r.annual_kwh_m2:,.0f} kWh/m²")
    trace = {
        "type": "scatter3d",
        "mode": "markers",
        "x": xs, "y": ys, "z": zs,
        "text": texts,
        "hoverinfo": "text",
        "marker": {
            "size": 6,
            "color": cs,
            "colorscale": "YlOrRd",
            "colorbar": {"title": "kWh/m²"},
            "showscale": True,
        },
    }
    layout = {
        "title": "Surface positions colored by annual radiation",
        "scene": {
            "xaxis": {"title": "East (m)"},
            "yaxis": {"title": "North (m)"},
            "zaxis": {"title": "Up (m)"},
            "aspectmode": "data",
        },
        "margin": {"t": 50, "l": 0, "r": 0, "b": 0},
    }
    return {"data": [trace], "layout": layout}


def build_report(
    results: list[SurfaceSolar],
    *,
    meta: dict,
    output_path: str,
) -> str:
    """Render the full HTML report to ``output_path`` and return the path."""
    from jinja2 import Environment, FileSystemLoader, select_autoescape

    results = sorted(results, key=lambda r: r.annual_kwh_m2, reverse=True)

    # Summary table rows with heat coloring.
    vals = [r.annual_kwh_m2 for r in results] or [0.0]
    vmin, vmax = min(vals), max(vals)
    rows = []
    for r in results:
        s = r.surface
        rows.append({
            "name": s.name,
            "type": s.element_type,
            "group": s.group,
            "azimuth": f"{s.azimuth:.0f}° ({azimuth_to_cardinal(s.azimuth)})",
            "tilt": f"{s.tilt:.0f}°",
            "area": f"{s.area:,.1f}",
            "annual": f"{r.annual_kwh_m2:,.0f}",
            "annual_total": f"{r.annual_kwh:,.0f}",
            "shading": f"{r.shading_loss_frac * 100:,.1f}%",
            "color": _heat_color(r.annual_kwh_m2, vmin, vmax),
            "is_window": s.is_window,
            "transmitted": f"{r.transmitted_kwh:,.0f}" if s.is_window else "",
        })

    # Summary stats.
    total_area = sum(r.surface.area for r in results)
    total_kwh = sum(r.annual_kwh for r in results)
    window_results = [r for r in results if r.surface.is_window]
    window_gain = sum(r.transmitted_kwh for r in window_results)
    non_floor = [r for r in results if r.surface.group != "Floor"]
    best = non_floor[:10]
    shaders = sorted(results, key=lambda r: r.shading_loss_frac, reverse=True)[:10]

    summary = {
        "n_surfaces": len(results),
        "total_area": human_area(total_area),
        "total_kwh": human_energy(total_kwh),
        "total_kwh_raw": f"{total_kwh:,.0f}",
        "mean_kwh_m2": f"{(total_kwh / total_area) if total_area else 0:,.0f}",
        "n_windows": len(window_results),
        "window_gain": human_energy(window_gain),
        "best": [
            {"name": r.surface.name, "group": r.surface.group,
             "annual": f"{r.annual_kwh_m2:,.0f}"} for r in best
        ],
        "shaders": [
            {"name": r.surface.name, "group": r.surface.group,
             "loss": f"{r.shading_loss_frac * 100:,.1f}%"}
            for r in shaders if r.shading_loss_frac > 1e-6
        ],
    }

    figures = {
        "monthly": _fig_json(_monthly_fig(results)),
        "rose": _fig_json(_rose_fig(results)),
        "pie": _fig_json(_pie_fig(results)),
        "scatter3d": _fig_json(_scatter3d_fig(results)),
    }

    env = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        autoescape=select_autoescape(["html"]),
    )
    template = env.get_template("report.html")
    html = template.render(meta=meta, summary=summary, rows=rows, figures=figures)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    log.info("Report written to %s", out)
    return str(out)
