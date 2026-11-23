"""Render sensor history as a PNG (for Telegram sendPhoto)."""

from __future__ import annotations

import io
from datetime import datetime
from zoneinfo import ZoneInfo

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

from .sensors import parse_utc  # noqa: E402

SERIES = {
    "temp": ("temp", "Temperature (°C)", "#e4572e"),
    "humidity": ("humidity", "Humidity (%)", "#2e86de"),
    "pressure": ("pressure", "Pressure (hPa)", "#7b4fd6"),
}


def plot_history(history: dict, metric: str = "all", tz: str = "Asia/Bangkok") -> bytes:
    points = history.get("points") or []
    if not points:
        raise ValueError("ไม่มีข้อมูลในช่วงเวลานี้")
    zone = ZoneInfo(tz)
    times: list[datetime] = []
    for p in points:
        dt = parse_utc(p.get("timestamp"))
        times.append(dt.astimezone(zone) if dt else None)

    metrics = list(SERIES) if metric == "all" else [metric]
    fig, axes = plt.subplots(len(metrics), 1, figsize=(8, 2.6 * len(metrics)), sharex=True, squeeze=False)
    for ax, key in zip(axes[:, 0], metrics):
        field, label, color = SERIES[key]
        xs = [t for t, p in zip(times, points) if t and isinstance(p.get(field), (int, float))]
        ys = [p[field] for t, p in zip(times, points) if t and isinstance(p.get(field), (int, float))]
        ax.plot(xs, ys, color=color, linewidth=1.8)
        if ys:
            ax.fill_between(xs, ys, min(ys), color=color, alpha=0.08)
        ax.set_ylabel(label)
        ax.grid(alpha=0.3)
    axes[-1, 0].xaxis.set_major_formatter(mdates.DateFormatter("%H:%M", tz=zone))
    node = history.get("item_id", "?")
    minutes = history.get("minutes", "?")
    fig.suptitle(f"Cucumber node {node} - last {minutes} min", fontsize=12)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110)
    plt.close(fig)
    return buf.getvalue()
