"""Draw the head-to-head charts in docs/media from the results.tsv files, light and dark. Needs matplotlib."""
import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).parent
OUT = HERE.parents[1] / "docs" / "media"
NAMES = {"native250": "Claude Code, 250K window", "native": "Claude Code, under 100K", "keep50": "Smarter Compact, old trim",
         "release": "Smarter Compact, this version", "steps2+restart": "Smarter Compact, this version"}
# file name: rows, title, what is counted, columns for right and total, arms, footer
CHARTS = {
    "contextbench-head-to-head": (HERE.parent / "recall" / "results.tsv", "Finding exact details again (ContextBench tasks)", "Right answers",
                                  ("right", "questions"), ("native250", "native", "steps2+restart"),
                                  "Claude Code, Haiku 5.5 · 12 sessions per setup, no file or shell tools · list price · bench/recall"),
    "longrun-setups": (HERE / "results.tsv", "Long bug-fixing sessions", "Bugs fixed", ("fixed", "tickets"),
                       ("native250", "native", "keep50", "release"),
                       "Claude Code, Haiku 5.5 · eight sessions per setup · cost reported by Claude Code · bench/longrun"),
}
THEMES = {
    "": {"bg": "white", "ink": "#1b1b2a", "muted": "#5f6275", "grid": "#e3e4ec", "accent": "#4450a8", "other": "#8a8ca0"},
    "-dark": {"bg": "#0d1117", "ink": "#e6e8f0", "muted": "#9ba0b5", "grid": "#2a2f3a", "accent": "#8f9cff", "other": "#6c7086"},
}


def totals(path, columns, arms):
    rows = list(csv.DictReader(path.open(), delimiter="\t"))
    out = {}
    for arm in arms:
        mine = [r for r in rows if r["arm"] == arm]
        right, total = (sum(int(r[c]) for r in mine) for c in columns)
        out[arm] = (right, total, sum(float(r["cost"]) for r in mine) / len(mine), len(mine))
    assert len({(d[1], d[3]) for d in out.values()}) == 1, out  # same tasks for every setup
    return out


def plot(name, data, suffix, t):
    _, heading, counted, _, _, footer = CHARTS[name]
    arms = list(data)[::-1]
    labels = [NAMES[a] for a in arms]
    colors = [t["accent"] if "Smarter" in label else t["other"] for label in labels]
    height = 2.35 + 0.47 * len(arms)
    fig, (left, right) = plt.subplots(1, 2, figsize=(9.6, height), facecolor=t["bg"], sharey=True)
    fig.subplots_adjust(left=0.27, right=0.96, top=1 - 1.05 / height, bottom=0.62 / height, wspace=0.12)
    fig.text(0.03, 1 - 0.45 / height, heading, fontsize=17, weight="bold", color=t["ink"])
    total = data[arms[0]][1]
    panels = ((left, [data[a][0] for a in arms], f"{counted}, of {total}", "{:.0f}", total * 1.15),
              (right, [data[a][2] for a in arms], "Cost per session, USD", "\\${:.2f}", max(d[2] for d in data.values()) * 1.2))
    for ax, values, title, fmt, top in panels:
        ax.set_facecolor(t["bg"])
        ax.barh(labels, values, color=colors, height=0.6)
        ax.set_title(title, loc="left", fontsize=12.5, weight="bold", color=t["ink"])
        ax.set_xlim(0, top)
        for y, v in enumerate(values):
            ax.text(v + top * 0.015, y, fmt.format(v), va="center", fontsize=10.5, color=t["ink"])
        ax.xaxis.grid(True, color=t["grid"])
        ax.set_axisbelow(True)
        ax.tick_params(colors=t["muted"], length=0, labelsize=10.5)
        for side in ax.spines.values():
            side.set_visible(False)
    fig.text(0.03, 0.14 / height, footer, fontsize=8.5, color=t["muted"])
    fig.savefig(OUT / f"{name}{suffix}.png", dpi=110, facecolor=t["bg"])
    plt.close(fig)


if __name__ == "__main__":
    for name, (path, _, _, columns, arms, _) in CHARTS.items():
        data = totals(path, columns, arms)
        print(name, data)
        for suffix, theme in THEMES.items():
            plot(name, data, suffix, theme)
