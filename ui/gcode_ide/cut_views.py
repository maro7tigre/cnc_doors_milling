"""Orthographic estimates of material swept by a flat cylindrical cutter."""

import math
from PySide6.QtCore import QPointF, Qt, QRectF
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QPolygonF
from .snapshots import SIZE

AXES = {"Z": (0, 1, 2), "Y": (0, 2, 1), "X": (1, 2, 0)}


def defaults(program, kind):
    # The door templates start 20 mm outside both edge faces.
    plane = next((m.plane for m in program.moves if m.mode), 17)
    if plane == 18 and kind in ("hinge", "lock"):
        return ("+Y", 20.0) if kind == "hinge" else ("-Y", -20.0)
    return {17: ("-Z", 0.0), 18: ("-Y", 0.0), 19: ("-X", 0.0)}[plane]


def segments(program, direction, surface):
    """Project feed moves into face coordinates and clip to the stock half-space."""
    u, v, w = AXES[direction[1]]
    sign = 1 if direction[0] == "+" else -1

    def local(p):
        return (p[u], p[v], sign * (p[w] - surface))

    for move in program.moves:
        if not move.mode:
            continue
        a = local(move.points[0])
        for point in move.points[1:]:
            b = local(point)
            if max(a[2], b[2]) > 1e-8:
                if min(a[2], b[2]) < 0:
                    t = a[2] / (a[2] - b[2])
                    crossing = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), 0.0)
                    yield (crossing, b) if a[2] < 0 else (a, crossing)
                else:
                    yield a, b
            a = b


def draw_side(p, cuts, axis, left, top, low, scale, width, radius):
    """Deepest tip visible in each screen column including the cutter radius."""
    heights = [0.0] * (math.ceil(width) + 1)
    for a, b in cuts:
        if a[2] > b[2]:
            a, b = b, a
        x, y = (a[axis] - low) * scale, (b[axis] - low) * scale
        r = radius * scale
        first = max(0, round(min(x, y) - r))
        last = min(len(heights), round(max(x, y) + r) + 1)
        for n in range(first, last):
            if heights[n] >= b[2]:
                continue
            t = 1.0 if x == y else min(1.0, max(0.0, (n + math.copysign(r, y - x) - x) / (y - x)))
            heights[n] = max(heights[n], a[2] + t * (b[2] - a[2]))
    profile = QPolygonF([QPointF(left, top)])
    for i, h in enumerate(heights):
        profile.append(QPointF(left + i, top + h * scale))
    profile.append(QPointF(left + width, top))
    p.setBrush(QColor("#224e5c"))
    p.setPen(QPen(QColor("#9ee8e2"), 2))
    p.drawPolygon(profile)
    p.setPen(QPen(QColor("#9aaec2"), 1.5, Qt.DashLine))
    p.drawLine(QPointF(left - 18, top), QPointF(left + width + 18, top))


def cut_sheet(program, diameter, direction, surface):
    """Use depth bands for the plan and equal-scale envelopes for both sides."""
    if not program.complete:
        return QPixmap()
    cuts = list(segments(program, direction, surface))
    if not cuts:
        return QPixmap()
    radius = diameter / 2
    low = [min(pt[i] for pair in cuts for pt in pair) - radius for i in (0, 1)]
    spans = [max(pt[i] for pair in cuts for pt in pair) + radius - low[i] for i in (0, 1)]
    depth = max(pt[2] for pair in cuts for pt in pair)
    u, v, w = ("XYZ"[i] for i in AXES[direction[1]])
    sheet = QPixmap(SIZE, SIZE)
    sheet.fill(QColor("#141b26"))
    with QPainter(sheet) as p:
        p.setRenderHint(QPainter.Antialiasing)
        font = p.font()
        font.setPixelSize(18)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor("#b4c6db"))
        p.drawText(26, 37, f"TOP   /   {u}{v}")
        p.drawText(26, 461, f"FRONT   /   {u}{w}")
        p.drawText(520, 461, f"SIDE   /   {v}{w}")
        font.setPixelSize(16)
        font.setBold(False)
        p.setFont(font)
        p.drawText(
            QRectF(185, 10, 590, 40),
            Qt.AlignVCenter | Qt.AlignRight,
            f"Ø {diameter:g} mm    ·    {direction} into stock    ·    Max depth {depth:.2f} mm",
        )
        p.drawText(
            26,
            777,
            "Estimated cut   /   Flat end mill   ·   Deeper areas are lighter   ·   Views not to scale",
        )
        p.setPen(QPen(QColor("#374359"), 1))
        p.drawLine(24, 420, 776, 420)
        p.drawLine(492, 440, 492, 729)
        p.drawLine(24, 749, 776, 749)
        scale = min(650 / spans[0], 256 / spans[1])

        def plan(pt):
            return QPointF(
                400 + (pt[0] - low[0] - spans[0] / 2) * scale,
                225 - (pt[1] - low[1] - spans[1] / 2) * scale,
            )

        # Paint overlapping feed footprints shallow to deep, never drawing links
        # between separate cuts. Subdivide ramps to represent changing depth.
        layers = []
        for a, b in cuts:
            length = math.hypot(a[0] - b[0], a[1] - b[1])
            count = max(1, min(math.ceil(length * scale), math.ceil(32 * abs(a[2] - b[2]) / depth)))
            if len(layers) + count > 180000:
                return QPixmap()
            start, end = plan(a), plan(b)
            for i in range(count):
                t0, t1 = i / count, (i + 1) / count
                d = a[2] + (b[2] - a[2]) * (t1 if b[2] > a[2] else t0)
                layers.append((d, start + (end - start) * t0, start + (end - start) * t1))
        for d, a, b in sorted(layers, key=lambda row: row[0]):
            t = d / depth
            color = QColor.fromRgbF(0.12 + 0.22 * t, 0.32 + 0.47 * t, 0.41 + 0.36 * t)
            p.setPen(QPen(color, max(1.0, diameter * scale), Qt.SolidLine, Qt.RoundCap))
            if a == b:
                p.drawPoint(a)
            else:
                p.drawLine(a, b)
        side_scale = min(366 / spans[0], 184 / spans[1], 168 / depth)
        for axis, center in enumerate((250, 646)):
            width = spans[axis] * side_scale
            draw_side(
                p,
                cuts,
                axis,
                center - width / 2,
                600 - depth * side_scale / 2,
                low[axis],
                side_scale,
                width,
                radius,
            )
    return sheet
