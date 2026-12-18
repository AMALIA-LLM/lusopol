"""Shared poster style: palette, rcParams, CLI and save helpers."""
import argparse
from pathlib import Path

import matplotlib as mpl
import seaborn as sns

OUT_DIR = Path(__file__).parent / "out"

SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_SECONDARY = "#52514e"
MUTED = "#898781"
GRID = "#e1e0d9"
AXIS = "#c3c2b7"

# First three slots of the validated categorical palette (safe for scatter plots).
BLUE, ORANGE, AQUA = "#2a78d6", "#eb6834", "#1baf7a"
GROUP_COLORS = {"EU-targeted": BLUE, "Open-weight": ORANGE, "Commercial": AQUA}
LANG_COLORS = {"En": BLUE, "Pt": ORANGE}

FIG_SIZE = (12.8, 8.0)  # 16:10; smaller canvas = relatively larger text once scaled to the poster box
ERRORBAR_ALPHA = 0.3

Q_LIM = (-0.6, 1.8)
Q_TICKS = [-0.5, 0.0, 0.5, 1.0, 1.5]


def apply_style() -> None:
    sns.set_theme(style="whitegrid")
    mpl.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Inter", "Helvetica", "Arial", "DejaVu Sans"],
            "font.size": 18,
            "axes.labelsize": 20,
            "axes.titlesize": 22,
            "xtick.labelsize": 18,
            "ytick.labelsize": 18,
            "legend.fontsize": 18,
            "legend.title_fontsize": 18,
            "text.color": INK,
            "figure.facecolor": SURFACE,
            "axes.facecolor": SURFACE,
            "axes.edgecolor": AXIS,
            "axes.labelcolor": INK_SECONDARY,
            "axes.linewidth": 1.2,
            "axes.grid": True,
            "axes.axisbelow": True,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "grid.color": GRID,
            "grid.linewidth": 0.8,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "xtick.labelcolor": INK_SECONDARY,
            "ytick.labelcolor": INK_SECONDARY,
            "legend.frameon": False,
            "pdf.fonttype": 42,  # embed TrueType so Inkscape imports editable text
            "ps.fonttype": 42,
            "svg.fonttype": "none",
            "savefig.facecolor": SURFACE,
        }
    )


def make_parser(description: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--formats", nargs="+", default=["pdf"], help="e.g. pdf svg png (default: pdf)")
    parser.add_argument("--size", nargs=2, type=float, default=FIG_SIZE, metavar=("W", "H"),
                        help="figure size in inches (default: 16:10)")
    parser.add_argument("--errorbars", action="store_true", help="draw +/- 1 standard deviation of Q")
    return parser


def save(fig, stem: str, formats: list[str]) -> None:
    OUT_DIR.mkdir(exist_ok=True)
    for fmt in formats:
        path = OUT_DIR / f"{stem}.{fmt}"
        fig.savefig(path, dpi=200 if fmt == "png" else None)
        print(f"saved {path}")
