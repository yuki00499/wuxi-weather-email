# -*- coding: utf-8 -*-
"""气温图表生成模块 - matplotlib 折线图"""

from __future__ import annotations

import base64
import io
import logging
from datetime import datetime
from typing import Any

import matplotlib
matplotlib.use("Agg")

import matplotlib.pyplot as plt
import matplotlib.font_manager as fm

log = logging.getLogger(__name__)

_FONT_CANDIDATES = [
    "Noto Sans CJK SC", "Noto Sans SC", "WenQuanYi Micro Hei",
    "SimHei", "Microsoft YaHei",
]

def _setup_chinese_font() -> str | None:
    available = {f.name for f in fm.fontManager.ttflist}
    for font_name in _FONT_CANDIDATES:
        if font_name in available:
            matplotlib.rcParams["font.sans-serif"] = [font_name, "DejaVu Sans"]
            matplotlib.rcParams["axes.unicode_minus"] = False
            log.info("Using font: %s", font_name)
            return font_name
    matplotlib.rcParams["font.sans-serif"] = ["DejaVu Sans"]
    matplotlib.rcParams["axes.unicode_minus"] = False
    log.warning("No Chinese font found, charts may show tofu boxes")
    return None

_FONT_NAME = _setup_chinese_font()

# 配色
COLOR_LINE = "#36454f"
COLOR_FILL = "#36454f22"
COLOR_MAX_DOT = "#c96f5d"
COLOR_MIN_DOT = "#708090"
COLOR_NOW_DOT = "#36454f"
COLOR_BG = "#fafafa"
COLOR_AXIS = "#d3d3d3"
COLOR_LABEL = "#9aa3ad"


def _build_hourly_chart(hourly: list[dict[str, Any]]) -> str | None:
    """生成逐时折线图（极简风格）"""
    hours = []
    temps = []
    for h in hourly:
        try:
            hv = int(h["time"].split(":")[0])
            tv = float(h["temp_c"])
            hours.append(hv)
            temps.append(tv)
        except (ValueError, TypeError, KeyError):
            continue
    if len(hours) < 2:
        return None

    now_hour = datetime.now().hour
    max_idx = temps.index(max(temps))
    min_idx = temps.index(min(temps))

    fig, ax = plt.subplots(figsize=(7, 2.4), dpi=120, facecolor=COLOR_BG)

    # 渐变填充
    ax.fill_between(hours, temps, alpha=0.12, color=COLOR_FILL)

    # 主线
    ax.plot(hours, temps, color=COLOR_LINE, linewidth=1.8, zorder=3,
            solid_joinstyle="round", solid_capstyle="round")

    # 小空心圆
    ax.plot(hours, temps, "o", markersize=4.5, markerfacecolor="white",
            markeredgecolor=COLOR_LINE, markeredgewidth=1.2, zorder=4)

    # 最高温标注
    ax.plot(hours[max_idx], temps[max_idx], "o", markersize=6,
            markerfacecolor=COLOR_MAX_DOT, markeredgecolor=COLOR_MAX_DOT,
            markeredgewidth=0, zorder=5)
    ax.annotate(f"{temps[max_idx]:.0f}°", (hours[max_idx], temps[max_idx]),
                textcoords="offset points", xytext=(0, 12),
                fontsize=8, ha="center", color=COLOR_MAX_DOT, fontweight="bold")

    # 最低温标注
    ax.plot(hours[min_idx], temps[min_idx], "o", markersize=6,
            markerfacecolor=COLOR_MIN_DOT, markeredgecolor=COLOR_MIN_DOT,
            markeredgewidth=0, zorder=5)
    ax.annotate(f"{temps[min_idx]:.0f}°", (hours[min_idx], temps[min_idx]),
                textcoords="offset points", xytext=(0, 12),
                fontsize=8, ha="center", color=COLOR_MIN_DOT, fontweight="bold")

    # 当前时间高亮
    closest = min(range(len(hours)), key=lambda i: abs(hours[i] - now_hour))
    ax.plot(hours[closest], temps[closest], "o", markersize=8,
            markerfacecolor=COLOR_NOW_DOT, markeredgecolor="white",
            markeredgewidth=2, zorder=6)
    ax.annotate("现在", (hours[closest], temps[closest]),
                textcoords="offset points", xytext=(0, -18),
                fontsize=7.5, ha="center", color=COLOR_NOW_DOT, fontweight="bold")

    # 时间标签精简
    tick_labels = {0, 4, 8, 12, 16, 20}
    visible_ticks = [h for h in hours if h in tick_labels]
    if not visible_ticks:
        step = max(1, len(hours) // 6)
        visible_ticks = hours[::step]
    ax.set_xticks(visible_ticks)
    ax.set_xticklabels([f"{h:02d}:00" for h in visible_ticks],
                       fontsize=7.5, color=COLOR_LABEL)
    ax.tick_params(axis="x", length=0)

    # 隐藏 Y 轴
    ax.yaxis.set_visible(False)

    # 极淡水平参考线
    y_vals = [min(temps), max(temps)]
    y_pad = 3
    ax.set_ylim(min(temps) - y_pad, max(temps) + y_pad)
    for y in y_vals:
        ax.axhline(y=y, color=COLOR_AXIS, linewidth=0.4, alpha=0.5)

    # 骨架
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color(COLOR_AXIS)
    ax.spines["bottom"].set_linewidth(0.5)
    ax.set_xlim(hours[0] - 0.5, hours[-1] + 0.5)
    ax.set_facecolor("white")

    plt.tight_layout(pad=1.5)
    return _fig_to_b64(fig)


def _build_forecast_chart(daily_list: list[dict[str, Any]]) -> str | None:
    """生成多日气温趋势图（极简风格）"""
    if len(daily_list) < 2:
        return None

    labels = []
    highs = []
    lows = []
    for d in daily_list:
        try:
            labels.append(d["date_label"])
            highs.append(float(d["max_c"]))
            lows.append(float(d["min_c"]))
        except (ValueError, TypeError, KeyError):
            continue
    if len(labels) < 2:
        return None

    x = range(len(labels))
    all_temps = highs + lows
    y_pad = (max(all_temps) - min(all_temps)) * 0.15 + 2

    fig, ax = plt.subplots(figsize=(7, 2.4), dpi=120, facecolor=COLOR_BG)

    # 中间填充：最高温到最低温之间
    ax.fill_between(x, highs, lows, alpha=0.08, color=COLOR_LINE)

    # 最高温线
    ax.plot(x, highs, color=COLOR_MAX_DOT, linewidth=1.8, zorder=4,
            solid_joinstyle="round", solid_capstyle="round")
    ax.plot(x, highs, "o", markersize=4.5, markerfacecolor="white",
            markeredgecolor=COLOR_MAX_DOT, markeredgewidth=1.2, zorder=5)

    # 最低温线
    ax.plot(x, lows, color=COLOR_MIN_DOT, linewidth=1.8, zorder=3,
            solid_joinstyle="round", solid_capstyle="round")
    ax.plot(x, lows, "o", markersize=4.5, markerfacecolor="white",
            markeredgecolor=COLOR_MIN_DOT, markeredgewidth=1.2, zorder=4)

    # 首尾标注
    for xi, val, color, label_text in [
        (0, highs[0], COLOR_MAX_DOT, f"{highs[0]:.0f}°"),
        (len(labels)-1, highs[-1], COLOR_MAX_DOT, f"{highs[-1]:.0f}°"),
        (0, lows[0], COLOR_MIN_DOT, f"{lows[0]:.0f}°"),
        (len(labels)-1, lows[-1], COLOR_MIN_DOT, f"{lows[-1]:.0f}°"),
    ]:
        offset = 12 if val >= (max(highs)+min(lows))/2 else -16
        ax.annotate(label_text, (xi, val),
                    textcoords="offset points", xytext=(0, offset),
                    fontsize=7.5, ha="center", color=color, fontweight="bold")

    # 日期标签
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels, fontsize=7.5, color=COLOR_LABEL)
    ax.tick_params(axis="x", length=0)

    # 隐藏 Y 轴
    ax.yaxis.set_visible(False)

    # 骨架
    ax.set_ylim(min(lows) - y_pad, max(highs) + y_pad)
    ax.set_xlim(-0.3, len(labels) - 0.7)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color(COLOR_AXIS)
    ax.spines["bottom"].set_linewidth(0.5)
    ax.set_facecolor("white")

    plt.tight_layout(pad=1.5)
    return _fig_to_b64(fig)


def _fig_to_b64(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=120, bbox_inches="tight",
                facecolor=fig.get_facecolor(), edgecolor="none",
                transparent=False)
    plt.close(fig)
    buf.seek(0)
    return base64.b64encode(buf.read()).decode("utf-8")


def build_temperature_chart(data: dict[str, Any]) -> str | None:
    """生成今日逐时气温折线图"""
    hourly = data.get("hourly", [])
    return _build_hourly_chart(hourly)


def build_forecast_chart(data: dict[str, Any]) -> str | None:
    """生成多日气温趋势折线图"""
    daily_list = data.get("daily", [])
    return _build_forecast_chart(daily_list)
