"""Deterministic label placement for crowded scatter plots (no extra dependencies)."""
import numpy as np

# Candidate directions in degrees, axis-aligned first so they win ties.
ANGLES_DEG = [0, 180, 90, 270, 45, 135, 225, 315, 22.5, 157.5, 202.5, 337.5, 67.5, 112.5, 247.5, 292.5]
DISTANCE_MULTIPLIERS = (1.0, 2.0, 3.2, 4.8)  # rings beyond the first get a leader line
RING_PENALTY = (0, 300, 500, 800)

MARKER_OVERLAP = 5000
LABEL_OVERLAP = 8000
LEADER_CROSSES_LABEL = 6000
LEADER_CROSSES_MARKER = 3000
CONNECTOR_HIT = 15


def _box(px, py, dx, dy, w, h, ha, va):
    x, y = px + dx, py + dy
    left = x if ha == "left" else x - w if ha == "right" else x - w / 2
    bottom = y if va == "bottom" else y - h if va == "top" else y - h / 2
    return (left, bottom, left + w, bottom + h)


def _overlap(a, b):
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def _inside(box, bounds):
    return box[0] >= bounds[0] and box[1] >= bounds[1] and box[2] <= bounds[2] and box[3] <= bounds[3]


def _points_in(pts, box, margin=0.0):
    return ((pts[:, 0] > box[0] - margin) & (pts[:, 0] < box[2] + margin)
            & (pts[:, 1] > box[1] - margin) & (pts[:, 1] < box[3] + margin))


def place_labels(ax, items, marker_xy, segments, fixed_artists=(), fontsize=13, color="black",
                 marker_pt=7.5, gap_pt=4.0, leader_color="gray", rounds=4):
    """Label each item once, next to one of its candidate anchor points, avoiding markers and other labels.

    items: list of dicts with ``text``, ``anchors`` (data coords) and optional ``override``
    = (anchor_index, dx_pt, dy_pt, ha, va).
    marker_xy: data coords of every marker (obstacles). segments: ((x0, y0), (x1, y1)) data-coord lines.
    """
    fig = ax.figure
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    pt = fig.dpi / 72
    transform = ax.transData.transform

    axbox = ax.get_window_extent(renderer)
    bounds = (axbox.x0 + 2, axbox.y0 + 2, axbox.x1 - 2, axbox.y1 - 2)
    r = marker_pt * pt
    markers = transform(np.asarray(marker_xy, dtype=float))
    marker_boxes = [(x - r, y - r, x + r, y + r) for x, y in markers]
    seg_points = [transform(np.linspace(a, b, 25)) for a, b in segments]
    fixed = []
    for artist in fixed_artists:
        bb = artist.get_window_extent(renderer)
        fixed.append((bb.x0, bb.y0, bb.x1, bb.y1))

    def text_size(text):
        t = ax.text(0, 0, text, fontsize=fontsize)
        bb = t.get_window_extent(renderer)
        t.remove()
        return bb.width + 3 * pt, bb.height + 2 * pt

    sizes = [text_size(it["text"]) for it in items]
    ts = np.linspace(0, 1, 14)[:, None]

    def candidates(i):
        w, h = sizes[i]
        for anchor in items[i]["anchors"]:
            px, py = transform(anchor)
            for ring, mult in enumerate(DISTANCE_MULTIPLIERS):
                gap = (r + gap_pt * pt) * mult
                for deg in ANGLES_DEG:
                    ux, uy = np.cos(np.deg2rad(deg)), np.sin(np.deg2rad(deg))
                    ha = "left" if ux > 0.5 else "right" if ux < -0.5 else "center"
                    va = "bottom" if uy > 0.5 else "top" if uy < -0.5 else "center"
                    box = _box(px, py, ux * gap, uy * gap, w, h, ha, va)
                    yield dict(box=box, anchor=anchor, p=np.array([px, py]), d=np.array([ux * gap, uy * gap]),
                               ha=ha, va=va, ring=ring)

    def score(c, others):
        if not _inside(c["box"], bounds):
            return 1e9
        total = RING_PENALTY[c["ring"]]
        for other in marker_boxes:
            area = _overlap(c["box"], other)
            if area:
                total += MARKER_OVERLAP + 20 * area
        for other in fixed + others:
            area = _overlap(c["box"], other)
            if area:
                total += LABEL_OVERLAP + 20 * area
        for pts in seg_points:
            total += CONNECTOR_HIT * int(_points_in(pts, c["box"], 2).sum())
        if c["ring"] > 0:
            line = c["p"] + c["d"] * (1 - ts)  # from the label's alignment point down to the anchor
            for other in fixed + others:
                if _points_in(line, other).any():
                    total += LEADER_CROSSES_LABEL
            for m, mb in zip(markers, marker_boxes):
                if np.hypot(*(m - c["p"])) < 0.5 * r:
                    continue  # the marker the leader points at
                if _points_in(line, mb).any():
                    total += LEADER_CROSSES_MARKER
        return total

    def best_for(i, others):
        best = None
        for c in candidates(i):
            s = score(c, others)
            if best is None or s < best[0]:
                best = (s, c)
        return best[1]

    def crowding(i):
        return -sum(int((np.hypot(*(markers - transform(a)).T) < 60 * pt).sum()) for a in items[i]["anchors"])

    chosen = {}
    for i, item in enumerate(items):
        if item.get("override"):
            idx, dx_pt, dy_pt, ha, va = item["override"]
            anchor = item["anchors"][idx]
            p = np.array(transform(anchor))
            d = np.array([dx_pt * pt, dy_pt * pt])
            w, h = sizes[i]
            chosen[i] = dict(box=_box(p[0], p[1], d[0], d[1], w, h, ha, va), anchor=anchor, p=p, d=d,
                             ha=ha, va=va, ring=0)
    movable = sorted((i for i in range(len(items)) if i not in chosen), key=crowding)

    for i in movable:
        chosen[i] = best_for(i, [c["box"] for j, c in chosen.items()])
    for _ in range(rounds):  # re-place each label given all the others until nothing moves
        moved = False
        for i in movable:
            new = best_for(i, [c["box"] for j, c in chosen.items() if j != i])
            if new["box"] != chosen[i]["box"]:
                chosen[i], moved = new, True
        if not moved:
            break

    for i, item in enumerate(items):
        c = chosen[i]
        relpos = (0 if c["ha"] == "left" else 1 if c["ha"] == "right" else 0.5,
                  0 if c["va"] == "bottom" else 1 if c["va"] == "top" else 0.5)
        arrow = (dict(arrowstyle="-", color=leader_color, lw=1.2, shrinkA=1, shrinkB=marker_pt, relpos=relpos)
                 if c["ring"] > 0 else None)
        ax.annotate(item["text"], c["anchor"], xytext=tuple(c["d"] / pt), textcoords="offset points",
                    ha=c["ha"], va=c["va"], fontsize=fontsize, color=color, arrowprops=arrow, zorder=4)
