"""Dumbbell chart: Q in English vs Portuguese for every model, one panel per prompt set (left Synth, right Eco)."""
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

import style
from table_parser import load_models

LANG_MARKERS = {"En": ("o", 230), "Pt": ("D", 160)}  # marker, area in pt^2
X_LIM = (-0.5, 1.7)
X_TICKS = [-0.5, 0.0, 0.5, 1.0, 1.5]
TICK_FONT, LABEL_FONT = 18, 20


def row_layout(df):
    """Map model -> y, with a header row (and a small gap) before each model group."""
    y, positions, tick_y, tick_labels, is_header = 0.0, {}, [], [], []
    for i, (group, g) in enumerate(df[df["set"] == "Synth"].groupby("group", observed=True)):
        y += 0.35 if i else 0.0
        tick_y.append(y), tick_labels.append(group), is_header.append(True)
        for model in g["model"]:
            y += 1
            positions[model] = y
            tick_y.append(y), tick_labels.append(model), is_header.append(False)
    return positions, tick_y, tick_labels, is_header


def main() -> None:
    args = style.make_parser(__doc__).parse_args()
    style.apply_style()
    df = load_models()
    positions, tick_y, tick_labels, is_header = row_layout(df)

    fig, axes = plt.subplots(1, 2, figsize=args.size, sharex=True, sharey=True, constrained_layout=True,
                             gridspec_kw={"wspace": 0.02})
    for ax, set_name in zip(axes, ["Synth", "Eco"]):
        sub = df[df["set"] == set_name]
        y = sub["model"].map(positions)
        ax.hlines(y, sub[["q_en", "q_pt"]].min(axis=1), sub[["q_en", "q_pt"]].max(axis=1),
                  color=style.AXIS, lw=5, zorder=2)
        for lang, (marker, area) in LANG_MARKERS.items():
            col = lang.lower()
            if args.errorbars:
                ax.errorbar(sub[f"q_{col}"], y, xerr=sub[f"q_{col}_sub"], fmt="none", elinewidth=1.6,
                            ecolor=style.LANG_COLORS[lang], alpha=style.ERRORBAR_ALPHA, zorder=1.5)
            ax.scatter(sub[f"q_{col}"], y, marker=marker, s=area, color=style.LANG_COLORS[lang],
                       edgecolor=style.SURFACE, linewidth=2, zorder=3)
        ax.set_xlabel("Q (quality)", fontsize=LABEL_FONT)
        ax.set_xlim(X_LIM)
        ax.set_xticks(X_TICKS)
        ax.grid(axis="y", visible=False)
        ax.tick_params(axis="x", labelsize=TICK_FONT)
        ax.tick_params(axis="y", length=0, labelsize=TICK_FONT)
        ax.margins(y=0.01)

    axes[0].set_yticks(tick_y, tick_labels)
    axes[0].invert_yaxis()
    for label, header in zip(axes[0].get_yticklabels(), is_header):
        if header:
            label.set_fontweight("bold")
            label.set_color(style.INK)

    handles = [Line2D([], [], marker=m, color=style.LANG_COLORS[lang], ls="", markeredgecolor=style.SURFACE,
                      markersize=14, label=lang) for lang, (m, _) in LANG_MARKERS.items()]
    axes[1].legend(handles=handles, title="Prompt language", loc="upper right", fontsize=TICK_FONT,
                   title_fontsize=TICK_FONT)

    style.save(fig, "q_dumbbell" + ("_errorbars" if args.errorbars else ""), args.formats)


if __name__ == "__main__":
    main()
