"""Scatter of quality Q in English (x) vs Portuguese (y); marker = prompt set, color = model type."""
import matplotlib as mpl
import matplotlib.pyplot as plt
import seaborn as sns
from matplotlib.lines import Line2D

import style
from label_placement import place_labels
from table_parser import load_models

SET_MARKERS = {"Synth": "o", "Eco": "s"}

# Manual fix for a label the automatic placement gets wrong:
# model -> (set to anchor on, dx_pt, dy_pt, ha, va), e.g. "Gervasio 8B": ("Synth", -6, -18, "left", "top")
LABEL_OVERRIDES = {}

# Legend anchors (fractions of the side panel, from the top). Edit to taste.
LEGEND_Y = {"groups": 0.99, "sets": 0.68, "guides": 0.43}

LABEL_FONT = 17
MARKER_AREA = 260  # pt^2
LINE_WIDTH = 1.8


def main() -> None:
    args = style.make_parser(__doc__).parse_args()
    style.apply_style()
    # Fallbacks are metric-compatible with Times New Roman, used when it is not installed (e.g. on Linux servers).
    mpl.rcParams.update({"font.family": "serif",
                         "font.serif": ["Times New Roman", "Liberation Serif", "Nimbus Roman", "TeX Gyre Termes",
                                        "DejaVu Serif"]})
    df = load_models()

    fig, (ax, side) = plt.subplots(1, 2, figsize=args.size, constrained_layout=True,
                                   gridspec_kw={"width_ratios": [2, 1]})
    side.axis("off")
    ax.set_anchor("E")
    lo, hi = style.Q_LIM

    ax.plot([lo, hi], [lo, hi], ls=(0, (5, 4)), color=style.MUTED, lw=LINE_WIDTH, zorder=1)

    # Thin connector from the Synth to the Eco point of each model.
    wide = df.pivot(index="model", columns="set", values=["q_en", "q_pt"])
    for _, r in wide.iterrows():
        ax.plot([r["q_en", "Synth"], r["q_en", "Eco"]], [r["q_pt", "Synth"], r["q_pt", "Eco"]],
                color=style.AXIS, lw=LINE_WIDTH, zorder=2)

    if args.errorbars:
        for r in df.itertuples():
            ax.errorbar(r.q_en, r.q_pt, xerr=r.q_en_sub, yerr=r.q_pt_sub, fmt="none", elinewidth=LINE_WIDTH,
                        ecolor=style.GROUP_COLORS[r.group], alpha=style.ERRORBAR_ALPHA, zorder=1.5)

    sns.scatterplot(
        data=df, x="q_en", y="q_pt", hue="group", style="set",
        hue_order=list(style.GROUP_COLORS), palette=style.GROUP_COLORS,
        style_order=list(SET_MARKERS), markers=SET_MARKERS,
        s=MARKER_AREA, edgecolor=style.SURFACE, linewidth=2, legend=False, ax=ax, zorder=3,
    )

    ax.set(xlim=style.Q_LIM, ylim=style.Q_LIM, xticks=style.Q_TICKS, yticks=style.Q_TICKS,
           xlabel="Q (quality), English", ylabel="Q (quality), Portuguese")
    ax.set_aspect("equal", adjustable="box")
    corner_texts = [
        ax.text(0.02, 0.98, "Better in Portuguese", transform=ax.transAxes, ha="left", va="top",
                fontsize=LABEL_FONT, color=style.MUTED),
        ax.text(0.98, 0.02, "Better in English", transform=ax.transAxes, ha="right", va="bottom",
                fontsize=LABEL_FONT, color=style.MUTED),
    ]

    marker_kw = dict(ls="", markeredgecolor=style.SURFACE, markersize=15)
    group_handles = [Line2D([], [], marker="o", color=c, label=g, **marker_kw)
                     for g, c in style.GROUP_COLORS.items()]
    set_handles = [Line2D([], [], marker=m, color=style.INK_SECONDARY, label=s, **marker_kw)
                   for s, m in SET_MARKERS.items()]
    guide_handles = [
        Line2D([], [], color=style.MUTED, lw=LINE_WIDTH, ls=(0, (5, 4)), label="Q(En) = Q(Pt)"),
        Line2D([], [], color=style.AXIS, lw=LINE_WIDTH, label="Same model, Synth to Eco"),
    ]
    if args.errorbars:
        guide_handles.append(Line2D([], [], color=style.INK_SECONDARY, lw=LINE_WIDTH, alpha=style.ERRORBAR_ALPHA * 2,
                                    label="±1 standard deviation"))

    specs = [("groups", group_handles, "Model type"), ("sets", set_handles, "Prompt set"),
             ("guides", guide_handles, "Guides")]
    for i, (key, handles, title) in enumerate(specs):
        legend = side.legend(handles=handles, title=title, loc="upper left",
                             bbox_to_anchor=(0.0, LEGEND_Y[key]), borderaxespad=0)
        legend._legend_box.align = "left"
        if i < len(specs) - 1:
            side.add_artist(legend)

    # Placed last: it needs the final layout (aspect ratio, legends) to measure pixel positions.
    items = []
    for model, r in wide.iterrows():
        override = LABEL_OVERRIDES.get(model)
        items.append(dict(
            text=model,
            anchors=[(r["q_en", s], r["q_pt", s]) for s in SET_MARKERS],
            override=(list(SET_MARKERS).index(override[0]), *override[1:]) if override else None,
        ))
    segments = [((r["q_en", "Synth"], r["q_pt", "Synth"]), (r["q_en", "Eco"], r["q_pt", "Eco"]))
                for _, r in wide.iterrows()]
    place_labels(ax, items, df[["q_en", "q_pt"]].to_numpy(), segments, fixed_artists=corner_texts,
                 fontsize=LABEL_FONT, color=style.INK_SECONDARY, leader_color=style.MUTED,
                 marker_pt=MARKER_AREA ** 0.5 / 2 + 1.5)

    style.save(fig, "q_scatter" + ("_errorbars" if args.errorbars else ""), args.formats)


if __name__ == "__main__":
    main()
