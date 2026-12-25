"""Draw docs/media/longrun-setups*.png (tickets fixed, cost per session) from results.tsv, light and dark. Needs matplotlib."""
import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).parent
OUT = HERE.parents[1] / "docs" / "media"
SEEDS = ("s1", "s2", "s3", "s5")
ARMS = {"plain": "Claude Code, default", "native250": "Claude Code, 250K window", "native": "Claude Code, under 100K",
        "old": "Smarter Compact 0.13.0", "steps": "Smarter Compact, this version"}
THEMES = {
    "": {"bg": "white", "ink": "#1b1b2a", "muted": "#5f6275", "grid": "#e3e4ec", "accent": "#4450a8", "other": "#8a8ca0"},
    "-dark": {"bg": "#0d1117", "ink": "#e6e8f0", "muted": "#9ba0b5", "grid": "#2a2f3a", "accent": "#8f9cff", "other": "#6c7086"},
}


def totals():
    rows = list(csv.DictReader((HERE / "results.tsv").open(), delimiter="\t"))
    out = {}
    for arm in ARMS:
        mine = [r for r in rows if r["arm"] == arm and r["task"] in SEEDS]
        assert len(mine) == len(SEEDS), arm
        out[arm] = (sum(int(r["fixed"]) for r in mine), sum(int(r["tickets"]) for r in mine), sum(float(r["cost"]) for r in mine) / len(mine))
    return out


def plot(data, suffix, t):
    arms = list(ARMS)[::-1]
    colors = [t["accent"] if a in ("old", "steps") else t["other"] for a in arms]
    fig, (left, right) = plt.subplots(1, 2, figsize=(9.6, 4.7), facecolor=t["bg"], sharey=True)
    fig.subplots_adjust(left=0.27, right=0.96, top=0.74, bottom=0.13, wspace=0.12)
    fig.text(0.03, 0.91, "Long bug-fixing sessions", fontsize=17, weight="bold", color=t["ink"])
    tickets = data["plain"][1]
    panels = ((left, [data[a][0] for a in arms], f"Tickets fixed, of {tickets}", "{:.0f}", tickets * 1.12),
              (right, [data[a][2] for a in arms], "Cost per session, USD", "\\${:.2f}", max(d[2] for d in data.values()) * 1.2))
    for ax, values, title, fmt, top in panels:
        ax.set_facecolor(t["bg"])
        ax.barh([ARMS[a] for a in arms], values, color=colors, height=0.6)
        ax.set_title(title, loc="left", fontsize=12.5, weight="bold", color=t["ink"])
        ax.set_xlim(0, top)
        for y, v in enumerate(values):
            ax.text(v + top * 0.015, y, fmt.format(v), va="center", fontsize=10.5, color=t["ink"])
        ax.xaxis.grid(True, color=t["grid"])
        ax.set_axisbelow(True)
        ax.tick_params(colors=t["muted"], length=0, labelsize=10.5)
        for side in ax.spines.values():
            side.set_visible(False)
    fig.text(0.03, 0.03, "Claude Code, Haiku 5.5 · four sessions per setup · cost reported by Claude Code · bench/longrun", fontsize=8.5, color=t["muted"])
    fig.savefig(OUT / f"longrun-setups{suffix}.png", dpi=110, facecolor=t["bg"])
    plt.close(fig)


if __name__ == "__main__":
    data = totals()
    print(data)
    for suffix, theme in THEMES.items():
        plot(data, suffix, theme)
