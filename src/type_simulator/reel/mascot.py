"""
A cartoon penguin for the terminal reel style (``--mascot penguin``).

It jumps in and dances at the bottom when the video opens, then hops to every
highlight and points at it with a flipper: delighted by ``good``, startled by ``bad``,
curious about ``note``, and it shrugs at the closing question. Everything here is
drawn with Pillow, so it needs no image files and the figure is original artwork.

The module knows nothing about the renderer: ``choose_spot`` picks where to stand from
rectangles it is given, ``Mascot`` turns a list of stops into the pose at any time, and
``draw_penguin`` paints one pose.
"""

import math
from dataclasses import dataclass, replace
from typing import List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw

Rect = Tuple[float, float, float, float]  # left, top, right, bottom
Color = Tuple[int, int, int]
Points = List[Tuple[float, float]]

BEAT = 0.5  # seconds per dance beat (120 bpm)
HEIGHT_RATIO = 0.09  # penguin height, as a share of the video height
SPEED = 8.5  # penguin heights per second while hopping from one place to the next
EARLY = 0.1  # it lands this long before its cue, so it points as the highlight appears
SETTLE = 0.25  # least time spent at a stop before the next hop
CROUCH = 0.16  # it gathers itself for this long before a hop
REACT = 0.08  # after the cue the highlight is there to see, and the face answers
BOX_TOP = 1.17  # keep clear this far above the feet: the head plus the ! and ? marks
REACH = 2.4  # points at things within this many penguin heights

SIZE = 0.96  # the body's share of the penguin height: the tuft has the rest
CANVAS = 2.0  # sprite canvas side, in penguin heights
PIVOT_Y = 0.86  # where the ground under the feet is on the canvas, from the top

# The figure is measured in body heights: x to the viewer's right, y up from the
# ground between the feet. A round head sits on a rounder tummy.
HEAD = (0.70, 0.335, 0.295)  # centre height, half width, half height
TUMMY = (0.31, 0.355, 0.30)
NECK = 0.515
FILLET = 0.05  # how softly the head runs into the tummy
SHOULDER = (0.275, 0.455)
FLIPPER = 0.36  # its length
FOOT_X = 0.155
EYE_X, EYE_Y = 0.125, 0.675

BODY = (58, 76, 130)
BODY_SHADE = (40, 53, 98)
BODY_LIGHT = (126, 156, 226)
FLIPPER_FILL = (44, 58, 106)
FLIPPER_LIGHT = (64, 84, 142)
RIM = (142, 170, 232)
WHITE = (250, 248, 242)
WHITE_SHADE = (214, 221, 240)
ORANGE = (255, 172, 48)
ORANGE_DARK = (214, 116, 26)
ORANGE_LIGHT = (255, 210, 116)
EYE = (24, 26, 40)
MOUTH = (128, 42, 58)
TONGUE = (255, 138, 150)
BLUSH = (255, 120, 150)
DROP = (126, 200, 255)
SPARK = (255, 226, 110)
ALERT = (255, 115, 115)
HALO = (23, 24, 27)
SCARF = (145, 217, 95)  # the terminal's green, unless the renderer passes its own

LIGHT = (-0.6, -0.8)  # where the light comes from, in pixels: up and to the left
SHADE = (0.6, 0.8)
HALF_PI = math.pi / 2

MOODS = {"good": "happy", "bad": "shock", "note": "note", "ask": "ask"}


def _clamp(x: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, x))


def _smooth(x: float) -> float:
    x = _clamp(x)
    return x * x * (3 - 2 * x)


def _lerp(a: float, b: float, w: float) -> float:
    return a + (b - a) * w


def _blend(a: Color, b: Color, w: float) -> Color:
    return tuple(round(_lerp(p, q, w)) for p, q in zip(a, b))  # type: ignore


@dataclass(frozen=True)
class Pose:
    lean: float = 0.0  # degrees about the feet; positive leans to the viewer's right
    squash: float = 1.0  # height scale (the width grows as it shrinks)
    right: float = -72.0  # flipper directions on screen: 0 = right, 90 = up, -90 = down
    left: float = -108.0
    right_foot: float = 0.0  # 0..1 how far each foot is lifted
    left_foot: float = 0.0
    mood: str = "note"  # "note", "happy", "shock" or "ask"
    look: Tuple[float, float] = (0.0, 0.0)  # where the eyes look (x right, y up)
    blink: float = 0.0  # 0 = eyes open .. 1 = shut
    wink: float = 0.0  # the same, for the eye on the viewer's right alone
    lift: float = 0.0  # how high the feet are off the ground, in penguin heights
    tilt: float = 0.0  # degrees the head tips over; positive to the viewer's right
    turn: float = 0.0  # degrees it has turned about itself; 90 faces right, 180 away
    beak: float = 0.0  # 0 = shut .. 1 = wide open
    brow: float = 0.0  # -1 = lowered .. 1 = raised
    sway: float = 0.0  # degrees the scarf's ends and the tuft trail to the right
    mark: float = 1.0  # size of the mood's mark: sparkles, "!" or "?" (0 = none)
    side: int = 1  # the side of the head the "!" or "?" is on: 1 = the viewer's right


# -------------------------------------------------------------------- geometry #
def _ellipse(cx, cy, rx, ry, rot=0.0, n=28) -> Points:
    c, s = math.cos(rot), math.sin(rot)
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        x, y = rx * math.cos(a), ry * math.sin(a)
        pts.append((cx + x * c - y * s, cy + x * s + y * c))
    return pts


def _egg(cx, cy, rx, ry, k=0.16, n=40) -> Points:
    """An egg, narrower at the top."""
    return [
        (
            cx + rx * math.sin(a) * (1 - k * math.cos(a)),
            cy + ry * math.cos(a),
        )
        for a in (2 * math.pi * i / n for i in range(n))
    ]


def _star(cx, cy, r) -> Points:
    return [
        (cx, cy + r),
        (cx + r * 0.26, cy + r * 0.26),
        (cx + r, cy),
        (cx + r * 0.26, cy - r * 0.26),
        (cx, cy - r),
        (cx - r * 0.26, cy - r * 0.26),
        (cx - r, cy),
        (cx - r * 0.26, cy + r * 0.26),
    ]


def _rounded(points: Points, rounds: int = 2) -> Points:
    """Cut the corners of a closed polygon until it is smooth."""
    for _ in range(rounds):
        out = []
        for i, (ax, ay) in enumerate(points):
            bx, by = points[(i + 1) % len(points)]
            out.append((0.75 * ax + 0.25 * bx, 0.75 * ay + 0.25 * by))
            out.append((0.25 * ax + 0.75 * bx, 0.25 * ay + 0.75 * by))
        points = out
    return points


def _grown(points: Points, width: float, toward=None, least: float = 0.0) -> Points:
    """
    A closed polygon grown by `width` (shrunk if negative). With `toward`, a unit
    vector, only the side facing that way moves the full width, and the far side
    moves `least` of it: a rim that catches the light, or a shadow along one edge.
    """
    n = len(points)
    area = 0.0
    for i in range(n):
        ax, ay = points[i - 1]
        bx, by = points[i]
        area += ax * by - bx * ay
    way = 1.0 if area > 0 else -1.0
    out = []
    for i in range(n):
        ax, ay = points[i - 1]
        bx, by = points[(i + 1) % n]
        tx, ty = bx - ax, by - ay
        size = math.hypot(tx, ty) or 1.0
        nx, ny = way * ty / size, -way * tx / size
        w = width
        if toward:
            facing = 0.5 + 0.5 * (nx * toward[0] + ny * toward[1])
            w *= least + (1.0 - least) * facing
        out.append((points[i][0] + nx * w, points[i][1] + ny * w))
    return out


def _stroke(points: Points, half: float) -> Points:
    """The outline of a line of width 2 * `half` along `points`, with round ends."""
    left, right = [], []
    last = len(points) - 1
    for i, (x, y) in enumerate(points):
        ax, ay = points[max(0, i - 1)]
        bx, by = points[min(last, i + 1)]
        tx, ty = bx - ax, by - ay
        size = math.hypot(tx, ty) or 1.0
        tx, ty = tx / size, ty / size
        left.append((x - ty * half, y + tx * half))
        right.append((x + ty * half, y - tx * half))

    def cap(centre, start):
        cx, cy = centre
        a0 = math.atan2(start[1] - cy, start[0] - cx)
        return [
            (
                cx + half * math.cos(a0 - math.pi * k / 5),
                cy + half * math.sin(a0 - math.pi * k / 5),
            )
            for k in range(1, 5)
        ]

    return left + cap(points[-1], left[-1]) + right[::-1] + cap(points[0], right[0])


def _dome(y: float, part) -> float:
    cy, rx, ry = part
    c = (y - cy) / ry
    return rx * math.sqrt(1.0 - c * c) if abs(c) < 1.0 else 0.0


def _half_width(y: float) -> float:
    """Half the body's width at height `y`."""
    head, tummy = _dome(y, HEAD), _dome(y, TUMMY)
    if not head or not tummy:
        return head or tummy
    w = _clamp(0.5 + (head - tummy) / (2 * FILLET))
    return _lerp(tummy, head, w) + FILLET * w * (1.0 - w)


def _silhouette(n: int = 56) -> Points:
    low, high = TUMMY[0] - TUMMY[2], HEAD[0] + HEAD[2]
    heights = [
        low + (high - low) * (1 - math.cos(math.pi * i / n)) / 2 for i in range(n + 1)
    ]
    right = [(_half_width(y), y) for y in heights]
    return right + [(-x, y) for x, y in reversed(right[1:-1])]


_BODY = _silhouette()


def _shoulder(sign: float, angle: float) -> Tuple[float, float]:
    """Where a flipper hangs from: raising it (radians) lifts the shoulder up and out."""
    up = max(0.0, math.sin(angle))
    return sign * (SHOULDER[0] + 0.03 * up), SHOULDER[1] + 0.03 * up


class _Paint:
    """Colour and coverage side by side, so that soft tints can blend into the fur."""

    def __init__(self, side: int):
        self.color = Image.new("RGB", (side, side))
        self.cover = Image.new("L", (side, side), 0)
        self._color = ImageDraw.Draw(self.color, "RGBA")
        self._cover = ImageDraw.Draw(self.cover)

    def fill(self, points: Points, color: Color, alpha: int = 255) -> None:
        """An opaque shape; with `alpha`, a sheer one over nothing (the shadow)."""
        self._color.polygon(points, fill=color)
        self._cover.polygon(points, fill=alpha)

    def tint(self, points: Points, color: Color, alpha: int) -> None:
        """Blend a colour over what is painted already, and nowhere else."""
        self._color.polygon(points, fill=color + (alpha,))

    def image(self, scale: int) -> Image.Image:
        self.color.putalpha(self.cover)
        return self.color.reduce(scale) if scale > 1 else self.color


class _Rig:
    """Turns the figure's own coordinates into sprite pixels for one pose."""

    def __init__(self, pose: Pose, unit: float, x0: float, y0: float):
        self.unit, self.x0, self.y0 = unit, x0, y0
        self.sy = pose.squash
        self.sx = 1.0 + (1.0 - pose.squash) * 0.75
        self.lift = pose.lift
        lean = math.radians(pose.lean)
        self.ca, self.sa = math.cos(lean), math.sin(lean)
        self.tilt = math.radians(pose.tilt)
        self.turn = math.radians((pose.turn + 180.0) % 360.0 - 180.0)
        self.facing = math.cos(self.turn)  # 1 = toward the viewer, -1 = away
        self.rim = max(1.0, 0.013 * unit)

    def place(self, points: Points) -> Points:
        """Squash, tip the head, lean and lift: the body's own motion."""
        out = []
        neck = NECK * self.sy
        for x, y in points:
            head = _smooth((y - NECK + 0.07) / 0.14) if self.tilt else 0.0
            x, y = x * self.sx, y * self.sy
            if head:
                b = self.tilt * head
                cb, sb = math.cos(b), math.sin(b)
                x, y = x * cb + (y - neck) * sb, neck - x * sb + (y - neck) * cb
            x, y = x * self.ca + y * self.sa, -x * self.sa + y * self.ca
            out.append((self.x0 + x * self.unit, self.y0 - (y + self.lift) * self.unit))
        return out

    def stand(self, points: Points) -> Points:
        """The feet: flat on the ground while it stands, carried along in the air."""
        air = _clamp(self.lift / 0.05)
        ca, sa = _lerp(1.0, self.ca, air), self.sa * air
        return [
            (
                self.x0 + (x * ca + y * sa) * self.unit,
                self.y0 - (-x * sa + y * ca + self.lift) * self.unit,
            )
            for x, y in points
        ]

    def surface(self, points: Points, proud: float = 0.0) -> Optional[Points]:
        """
        Something painted on the front of the body: it slides round as the body turns
        and is gone (None) once it faces away. `proud` is how far it sticks out.
        """
        if self.turn:
            out = []
            for x, y in points:
                r = _half_width(y) or 1e-6
                phi = math.asin(_clamp(x / r, -1.0, 1.0)) + self.turn
                out.append(((r + proud) * math.sin(_clamp(phi, -HALF_PI, HALF_PI)), y))
            xs = [x for x, _ in out]
            if max(xs) - min(xs) < 0.006:
                return None
            points = out
        return self.place(points)

    def pixel(self, x: float, y: float) -> Tuple[float, float]:
        return self.place([(x, y)])[0]


# ---------------------------------------------------------------------- drawing #
def _shadow(paint: _Paint, rig: _Rig) -> None:
    """A soft shadow that stays on the ground, smaller and fainter under a jump."""
    air = _clamp(rig.lift / 0.45)
    rx = (0.37 - 0.13 * air) * rig.sx * rig.unit
    ry = (0.040 - 0.012 * air) * rig.unit
    strength = 150.0 - 80.0 * air
    rings = 6
    for i in range(rings):  # from wide and faint to narrow and dark
        size = 1.0 - 0.09 * i
        paint.fill(
            _ellipse(rig.x0, rig.y0, rx * size, ry * size, n=36),
            (0, 0, 0),
            round(strength * (i + 1) / rings),
        )


def _feet(paint: _Paint, rig: _Rig, pose: Pose) -> None:
    turn_x, wide = 0.045 * math.sin(rig.turn), 0.6 + 0.4 * abs(rig.facing)
    for sign, lift in ((1, pose.right_foot), (-1, pose.left_foot)):
        cx = sign * FOOT_X * rig.facing * (0.5 + 0.5 * rig.sx) + turn_x
        cy = 0.10 * lift
        tip = -sign * 0.45 * lift  # a lifted foot hangs with its toes outward
        c, s = math.cos(tip), math.sin(tip)
        parts = [_ellipse(0.0, 0.052, 0.086 * wide, 0.040, n=20)]
        for toe in (-1, 0, 1):
            big = 1.0 if toe else 1.1
            parts.append(
                _ellipse(
                    toe * 0.060 * wide,
                    0.036 * big,
                    0.045 * wide * big,
                    0.036 * big,
                    n=18,
                )
            )
        parts = [
            rig.stand([(cx + x * c - y * s, cy + x * s + y * c) for x, y in part])
            for part in parts
        ]
        for part in parts:
            paint.fill(_grown(part, rig.rim * 0.9), ORANGE_DARK)
        for part in parts:
            paint.fill(part, ORANGE)
        for part in parts[1:]:
            paint.tint(_grown(part, -0.012 * rig.unit, LIGHT), ORANGE_LIGHT, 110)


def _tuft(rig: _Rig, pose: Pose) -> List[Points]:
    """Three feathers standing up on the head; they trail behind when it moves."""
    blown = math.radians(pose.sway) * 0.35
    feathers = []
    for x0, angle, length, width, curl in (
        (-0.040, -0.55, 0.080, 0.030, -0.35),
        (0.000, 0.10, 0.110, 0.034, 0.30),
        (0.042, 0.66, 0.074, 0.028, 0.40),
    ):
        left, right = [], []
        for i in range(6):
            s = i / 5
            a = angle + blown * (0.4 + 0.6 * s) + curl * s
            x = x0 + length * s * math.sin(angle + blown * s + curl * s * 0.5)
            y = 0.965 + length * s * math.cos(angle + blown * s + curl * s * 0.5)
            w = width * (1.0 - s) ** 0.75
            left.append((x - w * math.cos(a), y + w * math.sin(a)))
            right.append((x + w * math.cos(a), y - w * math.sin(a)))
        feathers.append(rig.place(left + right[-2::-1]))
    return feathers


def _body(paint: _Paint, rig: _Rig, pose: Pose) -> None:
    outline = rig.place(_BODY)
    tuft = _tuft(rig, pose)
    for feather in tuft:
        paint.fill(_grown(feather, rig.rim), RIM)
    paint.fill(_grown(outline, rig.rim * 1.25, LIGHT, least=0.55), RIM)
    for feather in tuft:
        paint.fill(feather, BODY)
    paint.fill(outline, BODY_SHADE)
    paint.fill(_grown(outline, -0.055 * rig.unit, SHADE), BODY)
    # a soft sheen where the light falls on the head and the shoulder
    paint.tint(rig.place(_ellipse(-0.105, 0.86, 0.17, 0.085, 0.50)), BODY_LIGHT, 40)
    paint.tint(rig.place(_ellipse(-0.125, 0.875, 0.11, 0.050, 0.52)), BODY_LIGHT, 60)
    paint.tint(rig.place(_ellipse(-0.150, 0.893, 0.05, 0.020, 0.58)), WHITE, 120)
    paint.tint(rig.place(_ellipse(-0.250, 0.36, 0.05, 0.14, 0.12)), BODY_LIGHT, 46)


def _tail(paint: _Paint, rig: _Rig) -> None:
    """A stubby tail, seen from behind."""
    x = -0.30 * math.sin(rig.turn)
    wide = 0.4 + 0.6 * abs(rig.facing)
    tail = _rounded(
        [(x - 0.075 * wide, 0.20), (x + 0.075 * wide, 0.20), (x, 0.035)], rounds=3
    )
    points = rig.place(tail)
    paint.fill(_grown(points, rig.rim * 0.8), RIM)
    paint.fill(points, FLIPPER_FILL)


def _belly(paint: _Paint, rig: _Rig) -> None:
    points = rig.surface(_egg(0.0, 0.287, 0.262, 0.240, k=0.07))
    if points:
        paint.fill(points, WHITE_SHADE)
        paint.fill(_grown(points, -0.04 * rig.unit, SHADE), WHITE)


def _ribbon(start, angle, sway, length, width, s0=0.0, s1=1.0, steps=6):
    """A strip of cloth hanging from `start` (pixels), swinging more toward its end."""
    left, right = [], []
    x, y = start
    step = length / steps
    for i in range(steps + 1):
        s = i / steps
        a = angle + sway * (0.3 + 0.7 * s)
        if i:
            x, y = x + step * math.sin(a), y + step * math.cos(a)
        if s0 - 1e-9 <= s <= s1 + 1e-9:
            w = width * (0.8 + 0.4 * s)
            left.append((x - w * math.cos(a), y + w * math.sin(a)))
            right.append((x + w * math.cos(a), y - w * math.sin(a)))
    return left + right[::-1]


def _scarf(paint: _Paint, rig: _Rig, pose: Pose, color: Color) -> None:
    shade = _blend(color, (12, 60, 70), 0.36)
    dark = _blend(color, (12, 60, 70), 0.6)
    half = 0.305
    xs = [half * math.sin(math.pi * (i / 12 - 0.5)) for i in range(13)]

    def edge(height, sag):
        return [(x, height - sag * (1 - (x / half) ** 2)) for x in xs]

    top, middle, bottom = edge(0.572, 0.030), edge(0.512, 0.037), edge(0.462, 0.044)
    # the shadow it casts on the chest
    paint.tint(rig.place(top + edge(0.436, 0.046)[::-1]), (10, 16, 40), 60)
    band = rig.place(_rounded(top + bottom[::-1], rounds=1))
    paint.fill(band, shade)
    paint.fill(rig.place(_rounded(top + middle[::-1], rounds=1)), color)

    # the knot sits on the viewer's right of the chest and goes round with the body
    phi = math.radians(34.0) + rig.turn
    phi = (phi + math.pi) % (2 * math.pi) - math.pi
    if abs(phi) > math.radians(100.0):
        return
    kx, ky = rig.pixel(0.30 * math.sin(phi), 0.488)
    sway = math.radians(pose.sway)
    unit = rig.unit
    paint.fill(_ribbon((kx, ky), -0.30, sway * 0.8, 0.150 * unit, 0.030 * unit), shade)
    long_end = (kx, ky), 0.10, sway, 0.215 * unit, 0.034 * unit
    paint.fill(_ribbon(*long_end), color)
    paint.fill(_ribbon(*long_end, s0=0.66, s1=0.84), dark)
    knot = _ellipse(kx, ky, 0.050 * unit, 0.043 * unit, 0.3, n=20)
    paint.fill(knot, shade)
    paint.fill(_grown(knot, -0.014 * unit, SHADE), color)


def _eye(paint: _Paint, rig: _Rig, pose: Pose, sign: int) -> None:
    unit = rig.unit
    lx, ly = pose.look
    shut = max(pose.blink, pose.wink if sign > 0 else 0.0)
    winking = sign > 0 and pose.wink >= pose.blink and pose.wink > 0.7
    ex = sign * EYE_X
    if pose.mood == "happy" or winking:  # a merry arc
        arc = [
            (
                ex + 0.058 * math.cos(math.radians(a)),
                EYE_Y - 0.026 + 0.058 * math.sin(math.radians(a)),
            )
            for a in range(18, 163, 18)
        ]
        points = rig.surface(arc)
        if points:
            paint.fill(_stroke(points, 0.0125 * unit), EYE)
        return
    small = pose.mood == "shock"
    rx, ry = (0.036, 0.040) if small else (0.058, 0.068)
    cx = ex + lx * (0.030 if small else 0.020)
    cy = EYE_Y + ly * (0.026 if small else 0.018)
    is_open = 1.0 - shut
    if is_open < 0.3:  # shut: the lashes' line
        lid = [(cx - rx, cy - 0.012), (cx, cy - 0.024), (cx + rx, cy - 0.012)]
        points = rig.surface(lid)
        if points:
            paint.fill(_stroke(points, 0.0105 * unit), EYE)
        return
    points = rig.surface(_ellipse(cx, cy - (1 - is_open) * ry * 0.6, rx, ry * is_open))
    if not points:
        return
    paint.fill(points, EYE)
    if is_open > 0.6:
        k = 0.55 if small else 1.0
        glint = rig.surface(
            _ellipse(cx + 0.018 * k, cy + 0.024 * k, 0.021 * k, 0.021 * k, n=14)
        )
        if glint:
            paint.fill(glint, WHITE)
        if not small:
            glint = rig.surface(_ellipse(cx - 0.022, cy - 0.027, 0.010, 0.010, n=10))
            if glint:
                paint.fill(glint, (190, 200, 235))


def _brow(paint: _Paint, rig: _Rig, pose: Pose, sign: int) -> None:
    ex = sign * EYE_X
    y = EYE_Y + 0.093 + 0.028 * pose.brow
    worry = 0.020 if pose.mood == "shock" else -0.012 * min(0.0, pose.brow)
    inner, outer = ex - sign * 0.046, ex + sign * 0.050
    brow = [
        (inner, y + worry - 0.004 * pose.brow),
        (ex, y + 0.011 + 0.4 * worry),
        (outer, y - 0.4 * worry - 0.003),
    ]
    points = rig.surface(brow)
    if points:
        paint.fill(_stroke(points, 0.0085 * rig.unit), _blend(EYE, BODY, 0.25))


def _beak(paint: _Paint, rig: _Rig, pose: Pose) -> None:
    gap = 0.058 * _clamp(pose.beak)
    top = _rounded([(-0.074, 0.640), (0.074, 0.640), (0.0, 0.572)], rounds=3)
    chin = _rounded(
        [(-0.050, 0.618 - gap), (0.050, 0.618 - gap), (0.0, 0.560 - gap)], rounds=3
    )
    points = rig.surface(chin, proud=0.02)
    if not points:
        return
    paint.fill(_grown(points, rig.rim * 0.6), ORANGE_DARK)
    paint.fill(points, _blend(ORANGE, ORANGE_DARK, 0.45))
    if gap > 0.006:
        inside = rig.surface(
            _rounded(
                [
                    (-0.052, 0.622),
                    (0.052, 0.622),
                    (0.036, 0.592 - gap),
                    (-0.036, 0.592 - gap),
                ],
                rounds=2,
            ),
            proud=0.02,
        )
        if inside:
            paint.fill(inside, MOUTH)
        if gap > 0.03:
            tongue = rig.surface(
                _ellipse(0.0, 0.592 - gap, 0.026, 0.014, n=14), proud=0.02
            )
            if tongue:
                paint.fill(tongue, TONGUE)
    points = rig.surface(top, proud=0.03)
    if points:
        paint.fill(_grown(points, rig.rim * 0.6), ORANGE_DARK)
        paint.fill(points, ORANGE)
        paint.tint(_grown(points, -0.016 * rig.unit, LIGHT), ORANGE_LIGHT, 150)


def _face(paint: _Paint, rig: _Rig, pose: Pose) -> None:
    for part in (
        _ellipse(0.118, 0.688, 0.152, 0.152, n=32),
        _ellipse(-0.118, 0.688, 0.152, 0.152, n=32),
        _ellipse(0.0, 0.615, 0.215, 0.110, n=32),
    ):
        points = rig.surface(part)
        if points:
            paint.fill(points, WHITE)
    pale = pose.mood == "shock"
    for sign in (1, -1):
        for size, alpha in ((1.0, 50), (0.68, 70)):
            cheek = rig.surface(
                _ellipse(sign * 0.196, 0.598, 0.050 * size, 0.030 * size, n=16)
            )
            if cheek:
                paint.tint(cheek, BLUSH, alpha // 2 if pale else alpha)
        _eye(paint, rig, pose, sign)
        _brow(paint, rig, pose, sign)
    _beak(paint, rig, pose)
    if pale:  # a bead of sweat on the temple, on the side the "!" leaves free
        x, y = rig.pixel(-0.335 if pose.side >= 0 else 0.335, 0.865)
        u = rig.unit
        drop = _rounded(
            [
                (x + 0.012 * u, y - 0.070 * u),
                (x + 0.034 * u, y + 0.012 * u),
                (x, y + 0.038 * u),
                (x - 0.034 * u, y + 0.012 * u),
            ],
            rounds=3,
        )
        paint.fill(drop, DROP)
        paint.fill(_ellipse(x - 0.010 * u, y + 0.006 * u, 0.008 * u, 0.012 * u), WHITE)


def _flipper(paint: _Paint, rig: _Rig, pose: Pose, sign: int) -> None:
    angle = math.radians(pose.right if sign > 0 else pose.left)
    # it swings in the plane of the chest, so a turned body shortens its reach
    dx, dy = math.cos(angle) * rig.facing, math.sin(angle)
    reach = math.hypot(dx, dy)
    if reach > 1e-3:
        angle = math.atan2(dy, dx)
    length = FLIPPER * max(0.4, reach) * (1.0 + 0.12 * max(0.0, math.sin(angle)))
    width = 0.074 * (0.7 + 0.3 * abs(rig.facing))
    bend = -0.11 * math.sin(angle) * sign * rig.facing  # the tip flicks outward
    top, bottom = [], []
    for i in range(15):
        s = i / 14
        w = width * math.sin(math.pi * s) ** 0.55 * (1.0 - 0.40 * s)
        c = bend * s * s * length
        top.append((s * length, c + w))
        bottom.append((s * length, c - w))
    px, py = _shoulder(sign, angle)
    ox, oy = rig.pixel(px * rig.facing, py)
    ca, sa = math.cos(angle), math.sin(angle)
    points = [
        (ox + (x * ca - y * sa) * rig.unit, oy - (x * sa + y * ca) * rig.unit)
        for x, y in top + bottom[-2:0:-1]
    ]
    paint.fill(_grown(points, rig.rim, LIGHT, least=0.6), RIM)
    paint.fill(points, FLIPPER_FILL)
    paint.fill(_grown(points, -0.034 * rig.unit, SHADE), FLIPPER_LIGHT)


def _glyph(paint: _Paint, parts: List[Points], color: Color, halo: float) -> None:
    for part in parts:
        paint.fill(_grown(part, halo), HALO, 230)
    for part in parts:
        paint.fill(part, color)


def _mark(paint: _Paint, rig: _Rig, pose: Pose) -> None:
    """What the mood adds around the head: sparkles, an "!" or a "?"."""
    size = pose.mark
    if size <= 0.02 or pose.mood not in ("happy", "shock", "ask"):
        return
    unit = rig.unit
    if pose.mood == "happy":
        for x, y, r in ((0.42, 0.93, 0.078), (-0.40, 0.97, 0.052), (0.21, 1.10, 0.040)):
            px, py = rig.pixel(x, y)
            paint.fill(_star(px, py, r * size * unit), SPARK)
            paint.fill(_star(px, py, r * size * unit * 0.45), (255, 250, 214))
        return
    side = 1 if pose.side >= 0 else -1
    # the "!" stands clear of a flipper thrown up to the cheek; the "?" sits lower
    ox, oy = rig.pixel(
        *((side * 0.33, 0.93) if pose.mood == "shock" else (side * 0.30, 0.87))
    )
    g = 0.25 * size * unit
    lean = math.radians(-14.0 * side)
    cl, sl = math.cos(lean), math.sin(lean)

    def put(points):
        return [
            (ox + (x * cl - y * sl) * g, oy - (x * sl + y * cl) * g) for x, y in points
        ]

    if pose.mood == "shock":
        bar = _rounded([(-0.13, 1.0), (0.13, 1.0), (0.065, 0.34), (-0.065, 0.34)], 3)
        parts = [put(bar), put(_ellipse(0.0, 0.09, 0.105, 0.105, n=18))]
        _glyph(paint, parts, ALERT, 0.016 * unit)
        return
    hook = [
        (0.27 * math.cos(math.radians(a)), 0.72 + 0.27 * math.sin(math.radians(a)))
        for a in range(165, -56, -17)
    ]
    hook += [(0.07, 0.44), (0.0, 0.36), (0.0, 0.29)]
    parts = [_stroke(put(hook), 0.088 * g), put(_ellipse(0.0, 0.07, 0.10, 0.10, n=18))]
    _glyph(paint, parts, SPARK, 0.016 * unit)


def draw_penguin(
    height: int, pose: Pose = Pose(), scale: int = 3, accent: Color = SCARF
) -> Image.Image:
    """
    One pose as an RGBA sprite on a square canvas `CANVAS` times the penguin's height.
    The ground under the feet is at (width / 2, height * PIVOT_Y * CANVAS); `pose.lift`
    raises the penguin above it and leaves its shadow there. Drawn `scale` times
    larger and shrunk again, for smooth edges. `accent` is the colour of the scarf.
    """
    side = round(height * CANVAS)
    big = side * scale
    paint = _Paint(big)
    rig = _Rig(pose, height * scale * SIZE, big / 2, big * PIVOT_Y)
    away = rig.facing < 0
    # the flipper on the far side of a turned body goes behind it
    behind = [sign for sign in (1, -1) if sign * math.sin(rig.turn) > 0.25]

    _shadow(paint, rig)
    for sign in behind:
        _flipper(paint, rig, pose, sign)
    if away:
        _feet(paint, rig, pose)
    _body(paint, rig, pose)
    if away:
        _tail(paint, rig)
    else:
        _belly(paint, rig)
    _scarf(paint, rig, pose, accent)
    if not away:
        _face(paint, rig, pose)
        _feet(paint, rig, pose)
    for sign in (1, -1):
        if sign not in behind:
            _flipper(paint, rig, pose, sign)
    _mark(paint, rig, pose)
    return paint.image(scale)


# -------------------------------------------------------------------- choosing #
def _overlap(a: Rect, b: Rect) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _gap(a: Rect, b: Rect) -> float:
    dx = max(a[0] - b[2], b[0] - a[2], 0.0)
    dy = max(a[1] - b[3], b[1] - a[3], 0.0)
    return math.hypot(dx, dy)


def body_box(x: float, y: float, height: float) -> Rect:
    """The space the penguin takes up when its feet are at (x, y)."""
    return (x - 0.5 * height, y - BOX_TOP * height, x + 0.5 * height, y)


def choose_spot(
    height: float,
    area: Rect,
    ink: Sequence[Tuple[Rect, float]],
    cell: Tuple[float, float],
    target: Optional[Rect] = None,
    prefer: Optional[Tuple[float, float]] = None,
    previous: Optional[Tuple[float, float]] = None,
) -> Tuple[float, float]:
    """
    Where to put the feet, as (x, y): the place inside `area` that hides the least of
    `ink` (rectangles with a weight: text, labels, highlights) and, with a `target`,
    stands close enough to point at it. `cell` is the (width, height) of one character,
    the unit of the cost; `prefer` is a spot to stay near, `previous` the last stop.
    """
    cell_area = cell[0] * cell[1]
    half = 0.5 * height
    xs, ys = [], []
    x = area[0] + half
    while x <= area[2] - half:
        xs.append(x)
        x += cell[0] * 2
    y = area[1] + BOX_TOP * height
    while y <= area[3]:
        ys.append(y)
        y += cell[1] / 2
    if not xs or not ys:
        return ((area[0] + area[2]) / 2, area[3])
    best = None
    for y in ys:
        for x in xs:
            box = body_box(x, y, height)
            cost = sum(w * _overlap(box, r) for r, w in ink) / cell_area
            if target is not None:
                gap = _gap(box, target)
                cost += 0.3 * max(0.0, gap - 0.8 * height) / cell[1]
                cost += 2.0 * max(0.0, 0.08 * height - gap) / cell[1]
            if prefer is not None:
                cost += 0.15 * math.hypot(x - prefer[0], y - prefer[1]) / cell[1]
            if previous is not None:
                cost += 0.05 * math.hypot(x - previous[0], y - previous[1]) / cell[1]
            if best is None or cost < best[0] - 1e-9:
                best = (cost, x, y)
    return best[1], best[2]


# ------------------------------------------------------------------- animation #
def _snap(x: float, power: float = 0.7) -> float:
    """A wave made to linger at its peaks and hurry through the middle."""
    return math.copysign(abs(x) ** power, x)


def _arc(p: float) -> float:
    """The height of a jump that takes off at p = 0 and lands at p = 1."""
    return 4.0 * p * (1.0 - p) if 0.0 < p < 1.0 else 0.0


def _pop(x: float) -> float:
    """Grow from nothing to 1, a little too far on the way."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    s = x - 1.0
    return 1.0 + 3.2 * s**3 + 2.2 * s**2


def _spring(s: float, period: float, damping: float) -> float:
    """1 at s = 0, then it swings through 0 and comes to rest there."""
    if s <= 0.0:
        return 1.0
    return math.exp(-damping * s) * math.cos(2 * math.pi * s / period)


def _thud(s: float) -> float:
    """How much a landing flattens the body `s` seconds after the feet touch down."""
    if s <= 0.0:
        return 0.0
    return -0.36 * math.exp(-9.0 * s) * math.sin(2 * math.pi * s / 0.28)


def _shut(d: float) -> float:
    """An eyelid `d` seconds from the middle of a blink: 0 = open .. 1 = shut."""
    if d < 0.0:
        return _smooth((d + 0.06) / 0.05)
    return 1.0 - _smooth((d - 0.01) / 0.09)


def _curve(u: float, keys: Sequence[Tuple[float, float]]) -> float:
    """A smooth curve through the (u, value) `keys`, flat beyond both ends."""
    if u <= keys[0][0]:
        return keys[0][1]
    if u >= keys[-1][0]:
        return keys[-1][1]
    i = 0
    while u > keys[i + 1][0]:
        i += 1
    last = len(keys) - 1

    def slope(j):
        (ua, va), (ub, vb) = keys[max(0, j - 1)], keys[min(last, j + 1)]
        return (vb - va) / (ub - ua)

    (u0, v0), (u1, v1) = keys[i], keys[i + 1]
    span = u1 - u0
    s = (u - u0) / span
    m0, m1 = slope(i) * span, slope(i + 1) * span
    s2, s3 = s * s, s * s * s
    return (
        (2 * s3 - 3 * s2 + 1) * v0
        + (s3 - 2 * s2 + s) * m0
        + (3 * s2 - 2 * s3) * v1
        + (s3 - s2) * m1
    )


_BODY_PARTS = ("lean", "squash", "lift", "tilt", "turn", "right_foot", "left_foot")
_FACE_PARTS = ("beak", "brow", "blink", "wink", "mark")


def _mix(a: Pose, b: Pose, w: float, limbs: Optional[float] = None) -> Pose:
    """
    Pose `a` moved toward `b` by `w` (past it if w > 1, away from it if w < 0). The
    flippers may follow their own weight, `limbs`. The face keeps the mood of `a`.
    """
    if limbs is None:
        limbs = w
    if not w and not limbs:
        return a
    values = {
        name: _lerp(getattr(a, name), getattr(b, name), w)
        for name in _BODY_PARTS + _FACE_PARTS
    }
    return replace(
        a,
        right=_lerp(a.right, b.right, limbs),
        left=_lerp(a.left, b.left, limbs),
        look=(_lerp(a.look[0], b.look[0], w), _lerp(a.look[1], b.look[1], w)),
        **values,
    )


@dataclass
class Stop:
    """Somewhere to be: arrive near `cue`, then point at `target` until `until`."""

    cue: float
    x: float
    y: float
    target: Optional[Rect] = None
    until: float = math.inf
    mood: str = "note"  # "note", "good", "bad" or "ask" (the closing question)


class Mascot:
    """
    The penguin's whole performance, as a function of time. `state(t)` depends on `t`
    alone, so frames can be drawn in any order, and every number in it moves without
    a jump (the face changes mood between two frames, as faces do).
    """

    def __init__(
        self,
        height: int,
        stops: Sequence[Stop],
        accent: Color = SCARF,
        beat: float = BEAT,
    ):
        if not stops:
            raise ValueError("A mascot needs at least its first stop")
        self.height = height
        self.stops = list(stops)
        self.accent = accent
        self.beat = beat
        self.landing = beat / 2  # it jumps in, and lands on the first beat
        self.depart: List[float] = [-1.0]
        self.arrive: List[float] = [0.0]
        self.react: List[float] = [math.inf]
        for prev, stop in zip(self.stops, self.stops[1:]):
            _, travel = self._trip(prev, stop)
            arrive = stop.cue - EARLY
            depart = max(arrive - travel, self.arrive[-1] + SETTLE, self.landing)
            self.depart.append(depart)
            self.arrive.append(depart + travel)
            self.react.append(max(stop.cue + REACT, depart + travel + 0.14))

    # ------------------------------------------------------------- travelling #
    def _trip(self, a: Stop, b: Stop) -> Tuple[int, float]:
        """How it gets from one stop to the next: (number of bounds, seconds)."""
        far = math.hypot(b.x - a.x, b.y - a.y) / self.height
        bounds = 1 if far < 2.4 else 2 if far < 5.5 else 3
        return bounds, min(0.9, max(far / SPEED, 0.3 * bounds, 0.32))

    def _heading(self, k: int) -> Tuple[float, float]:
        """The direction of the hop to stop `k`: (to the right, upward)."""
        a, b = self.stops[k - 1], self.stops[k]
        far = math.hypot(b.x - a.x, b.y - a.y)
        if far < 1e-6:
            return 0.0, 0.0
        return (b.x - a.x) / far, (a.y - b.y) / far

    def _launch(self, k: int) -> Pose:
        """Crouched and coiled, the instant before it leaves for stop `k`."""
        side, up = self._heading(k)
        lean = -5.0 * side
        return Pose(
            squash=0.80,
            lean=lean,
            turn=22.0 * side,
            right=-94.0 - lean,
            left=274.0 - lean,
            brow=-0.5,
            look=(side, up),
            mark=0.0,
        )

    def _touchdown(self, k: int) -> Pose:
        """Stretched out with its flippers thrown up, the instant it lands at `k`."""
        if k == 0:
            return self._entrance(self.landing)
        side, _ = self._heading(k)
        lean = 4.0 * side
        return Pose(
            squash=1.07,
            lean=lean,
            turn=16.0 * side,
            right=48.0 - lean,
            left=132.0 - lean,
            beak=0.4,
            brow=0.6,
            look=self._gaze(k),
            mark=0.0,
        )

    def _hopping(self, k: int, t: float) -> Tuple[float, float, Pose]:
        a, b = self.stops[k - 1], self.stops[k]
        bounds, _ = self._trip(a, b)
        u = _clamp((t - self.depart[k]) / (self.arrive[k] - self.depart[k]))
        i = min(bounds - 1, int(u * bounds))
        v = u * bounds - i  # how far through this bound
        first, last = i == 0, i == bounds - 1
        along = (i + _lerp(v, _smooth(v), 0.35)) / bounds
        far = math.hypot(b.x - a.x, b.y - a.y) / self.height
        high = _clamp(0.16 + 0.11 * far / bounds, 0.2, 0.42)
        side, _ = self._heading(k)
        launch, down = self._launch(k), self._touchdown(k)
        lean = side * _curve(
            v, [(0, -5 if first else 3), (0.3, 13), (0.75, 3), (1, 4 if last else 3)]
        )
        # the flippers beat down as it pushes off and float up as it falls
        flap = _curve(
            v,
            [
                (0, -94 if first else -8),
                (0.2, -62),
                (0.62, 12),
                (1, 48 if last else -8),
            ],
        )
        tuck = 0.75 * math.sin(math.pi * v) ** 0.7
        w = _smooth((u - 0.6) / 0.4)
        pose = Pose(
            lift=high * _arc(v),
            squash=_curve(
                v,
                [
                    (0, launch.squash if first else 0.88),
                    (0.16, 1.12),
                    (0.5, 1.02),
                    (0.84, 1.09),
                    (1, down.squash if last else 0.88),
                ],
            ),
            lean=lean,
            turn=side * _curve(u, [(0, 22), (0.5, 34), (1, 16)]),
            right=flap - lean,
            left=180.0 - flap - lean,
            right_foot=_clamp(tuck * (1 + 0.25 * side)),
            left_foot=_clamp(tuck * (1 - 0.25 * side)),
            beak=_curve(u, [(0, launch.beak), (0.3, 0.55), (1, down.beak)]),
            brow=_curve(u, [(0, launch.brow), (0.25, 0.7), (1, down.brow)]),
            look=(
                _lerp(launch.look[0], down.look[0], w),
                _lerp(launch.look[1], down.look[1], w),
            ),
            mark=0.0,
        )
        return _lerp(a.x, b.x, along), _lerp(a.y, b.y, along), pose

    # ---------------------------------------------------------------- dancing #
    def _entrance(self, t: float) -> Pose:
        """It is in the air when the video opens, and comes down on the first beat."""
        p = t / self.landing
        high = 1.0 - p * p if abs(p) < 1.0 else 0.0
        return Pose(
            lift=0.34 * high,
            squash=1.05 + 0.03 * (1.0 - high),
            right=62.0 - 14.0 * p,
            left=118.0 + 14.0 * p,
            right_foot=0.6 * high,
            left_foot=0.6 * high,
            beak=0.9,
            brow=0.8,
            mark=0.0,
        )

    def _groove(self, t: float, energy: float = 1.0) -> Pose:
        """The basic step: a waddle from foot to foot that stomps on the beat."""
        b = t / self.beat - 0.5
        sway = math.sin(math.pi * b)
        side = _snap(sway)  # -1 leaning left .. 1 leaning right
        late = _snap(math.sin(math.pi * (b - 0.14)))  # what trails: head, flippers
        hit = (1.0 - abs(sway)) ** 2  # 1 on the beat, when both feet are down
        up = 0.5 + 0.5 * late
        return Pose(
            lean=8.0 * side * energy,
            tilt=6.0 * late * energy,
            squash=1.0 + (0.035 - 0.105 * hit) * energy,
            right=-68.0 + 108.0 * up * energy,
            left=248.0 - 108.0 * (1.0 - up) * energy,
            right_foot=0.9 * max(0.0, -side) * energy,
            left_foot=0.9 * max(0.0, side) * energy,
            beak=(0.3 + 0.25 * hit) * energy,
            brow=0.35 * hit * energy,
            look=(0.3 * side * energy, 0.0),
            mark=0.0,
        )

    def _dance(self, t: float, free: Tuple[float, float]) -> Tuple[float, Pose]:
        """
        Dancing with nothing to point at, a different move every four beats: (how far
        it has stepped aside in penguin heights, the pose). A move that cannot be cut
        short, the twirl, is only begun if it ends within the `free` time.
        """
        beat = self.beat
        b = t / beat - 0.5
        q = b % 4.0  # beats into this bar
        bar = int(b // 4.0) % 4
        began = t - q * beat
        pose = self._groove(t)
        if bar == 0 and free[0] <= began + 1.8 * beat and began + 4 * beat <= free[1]:
            # two beats of the waddle, then a twirl in the air and a bow with a wink
            w = _smooth((q - 1.8) / 0.3) * _smooth((4.0 - q) / 0.35)
            if w > 0.0:
                p = (q - 2.1) / 0.85
                flap = _curve(
                    q,
                    [
                        (1.8, -60),
                        (2.1, -95),
                        (2.35, 14),
                        (2.9, 20),
                        (3.1, 50),
                        (3.3, 36),
                        (3.6, 38),
                    ],
                )
                tuck = 0.65 * math.sin(math.pi * p) ** 0.7 if 0.0 < p < 1.0 else 0.0
                twirl = Pose(
                    lift=0.22 * _arc(p),
                    squash=_curve(
                        q,
                        [
                            (1.8, 1.0),
                            (2.1, 0.84),
                            (2.3, 1.10),
                            (2.6, 1.03),
                            (2.95, 1.07),
                            (3.3, 1.0),
                        ],
                    )
                    + _thud((q - 2.95) * beat),
                    turn=360.0 * _smooth(p) if p < 1.0 else 0.0,
                    tilt=_curve(q, [(2.9, 0), (3.2, 7)]),
                    right=flap,
                    left=180.0 - flap,
                    right_foot=tuck,
                    left_foot=tuck,
                    beak=_curve(q, [(1.8, 0.2), (2.1, 0.0), (2.5, 0.5), (3.0, 0.9)]),
                    brow=_curve(q, [(1.8, 0.0), (2.1, -0.5), (2.4, 0.6), (3.0, 0.8)]),
                    wink=_smooth((q - 3.0) / 0.12) * (1 - _smooth((q - 3.5) / 0.15)),
                    mark=0.0,
                )
                pose = _mix(pose, twirl, w)
            return 0.0, pose
        w = _smooth(q / 0.3) * _smooth((4.0 - q) / 0.3)
        if bar == 1:
            # raise the roof: both flippers pump on the beat
            pump = _snap(math.cos(2 * math.pi * q))
            hit = (1.0 - abs(math.sin(math.pi * b))) ** 2
            roof = replace(
                pose,
                lean=0.5 * pose.lean,
                squash=pose.squash - 0.03 * hit,
                right=58.0 + 24.0 * pump,
                left=122.0 - 24.0 * pump,
                beak=0.55 + 0.35 * hit,
                brow=0.5,
            )
            return 0.0, _mix(pose, roof, w)
        if bar == 2:
            # hop from side to side, landing on the beat
            spots = (0.0, 0.13, -0.13, 0.13, 0.0)
            j = min(3, int(q))
            f = q - j
            p = _clamp((f - 0.38) / 0.62)
            way = 1.0 if spots[j + 1] > spots[j] else -1.0
            air = _arc(p)
            hop = replace(
                pose,
                lift=0.11 * air,
                squash=1.0 + 0.05 * air + (0.5 * _thud(f * beat) if j else 0.0),
                lean=9.0 * way * air,
                tilt=-5.0 * way * air,
                turn=14.0 * way * air,
                right=-50.0 + 70.0 * air,
                left=230.0 - 70.0 * air,
                right_foot=0.5 * air,
                left_foot=0.5 * air,
                beak=0.5,
            )
            aside = _lerp(spots[j], spots[j + 1], _smooth(p))
            return aside * w, _mix(pose, hop, w)
        return 0.0, pose

    # --------------------------------------------------------------- pointing #
    def _aim(self, k: int) -> Tuple[int, float, float, bool]:
        """
        Which flipper points at the target of stop `k` (1 = the right one), the point
        it points at, and whether that is near enough to point at.
        """
        stop = self.stops[k]
        h = self.height * SIZE
        left, top, right, bottom = stop.target
        sign = 1 if (left + right) / 2 >= stop.x else -1
        sx, sy = stop.x + sign * SHOULDER[0] * h, stop.y - SHOULDER[1] * h
        # the nearest part of it, but well inside its edge (the middle of a word)
        inset_x = min((right - left) / 2, 0.4 * h)
        inset_y = min((bottom - top) / 2, 0.4 * h)
        tx = _clamp(sx, left + inset_x, right - inset_x)
        ty = _clamp(sy, top + inset_y, bottom - inset_y)
        return sign, tx, ty, math.hypot(tx - sx, ty - sy) <= REACH * self.height

    def _gaze(self, k: int) -> Tuple[float, float]:
        """Where the eyes go to look at the target of stop `k`."""
        stop = self.stops[k]
        if stop.target is None:
            return (0.0, 0.0)
        _, tx, ty, _ = self._aim(k)
        dx, dy = tx - stop.x, stop.y - EYE_Y * SIZE * self.height - ty
        far = math.hypot(dx, dy) or 1.0
        return (_clamp(dx / far * 1.6, -1, 1), _clamp(dy / far * 1.6, -1, 1))

    def _leaves(self, k: int) -> float:
        return self.depart[k + 1] if k + 1 < len(self.stops) else math.inf

    def _pointing(self, k: int, t: float) -> Pose:
        """At a highlight: one flipper on it, and a reaction that fits its mood."""
        stop = self.stops[k]
        sign, tx, ty, near = self._aim(k)
        mood = stop.mood if stop.mood in MOODS else "note"
        leave = self._leaves(k)
        hold = 1.0 - _smooth((t - leave + 0.30) / 0.16)  # the flipper comes down
        r = t - self.react[k]  # since the highlight sank in
        b = t / self.beat - 0.5
        on = _smooth(r / 0.2)
        energy = {"good": 0.75, "bad": 0.3, "note": 0.4, "ask": 0.55}[mood]
        pose = self._groove(t, energy)
        gaze = self._gaze(k)
        values = dict(turn=9.0 * sign * hold, brow=_lerp(pose.brow, 0.3, hold))
        face, mark, wink, shrug, glance = "note", 0.0, 0.0, 0.0, 0.0
        free = pose.left if sign > 0 else pose.right  # the flipper that does not point
        out = 90.0 + sign * 90.0  # a flipper angle `a` degrees up is `out - sign * a`
        if mood == "good":
            # two little jumps for joy, one flipper in the air
            values["lift"] = 0.15 * _arc(r / 0.30) + 0.09 * _arc((r - 0.30) / 0.24)
            values["squash"] = (
                pose.squash
                + 0.3 * values["lift"]
                + 0.5 * _thud(r - 0.30)
                + 0.35 * _thud(r - 0.54)
            )
            values["beak"] = _lerp(pose.beak, 0.75, on)
            values["brow"] = _lerp(values["brow"], 0.5, on)
            cheer = (
                60.0
                + 16.0 * (1 - _smooth((r - 0.5) / 0.4))
                + 9.0 * math.sin(2 * math.pi * b)
            )
            free = _lerp(free, out - sign * cheer, on)
            face = "happy" if 0.0 <= r < 1.6 else "note"
            mark = (
                _pop(r / 0.25)
                * (0.88 + 0.12 * math.cos(2 * math.pi * b))
                * (1 - _smooth((r - 1.3) / 0.3))
            )
            every = (r - 2.6) % 4.0 if r > 2.0 else -1.0  # now and then, a wink
            glance = _smooth(every / 0.12) * (1 - _smooth((every - 0.75) / 0.15))
            wink = _smooth((every - 0.12) / 0.1) * (1 - _smooth((every - 0.6) / 0.12))
        elif mood == "bad":
            # a start: up in the air, leaning away, a flipper to its cheek
            quick = _smooth(r / 0.12)
            jolt = quick * math.exp(-max(0.0, r) / 0.3)
            values["lift"] = 0.13 * _arc(r / 0.26)
            values["squash"] = pose.squash + 0.09 * jolt + 0.6 * _thud(r - 0.26)
            values["lean"] = pose.lean - sign * (3.5 * on + 9.0 * jolt)
            values["tilt"] = pose.tilt - sign * 4.0 * on
            values["beak"] = _lerp(pose.beak, 0.45 + 0.55 * jolt, quick)
            values["brow"] = _lerp(values["brow"], 0.6 + 0.4 * jolt, quick)
            free = _lerp(free, out - sign * (80.0 + 12.0 * jolt), quick)
            face = "shock" if r >= 0.0 else "note"
            mark = _pop(r / 0.2) * (1 - _smooth((r - 1.5) / 0.3))
        elif mood == "ask":
            # a jump, a shrug with both flippers, then it waits for your answer
            values["lift"] = 0.16 * _arc(r / 0.32)
            values["squash"] = (
                pose.squash + 0.05 * _arc(r / 0.32) + 0.6 * _thud(r - 0.32)
            )
            shrug = _smooth(r / 0.22) * (1 - _smooth((r - 1.2) / 0.4))
            values["tilt"] = pose.tilt - sign * 10.0 * on
            values["beak"] = _lerp(pose.beak, 0.35, on)
            values["brow"] = _lerp(values["brow"], 0.8, on)
            half = _lerp(free, out + sign * 12.0, on)
            free = _lerp(half, out - sign * (16.0 + 14.0 * _arc(r / 0.5)), shrug)
            face = "ask" if r >= 0.0 else "note"
            mark = _pop(r / 0.25) * (1.0 + 0.06 * math.cos(2 * math.pi * b))
            every = (r - 2.2) % 4.0 if r > 2.0 else -1.0  # a look back at the question
            back = _smooth(every / 0.15) * (1 - _smooth((every - 1.0) / 0.2))
            glance = on * (0.8 - 0.65 * back)
        else:
            # a thoughtful tilt of the head
            slow = _smooth(r / 0.35)
            values["tilt"] = pose.tilt - sign * 10.0 * slow
            values["brow"] = _lerp(values["brow"], 0.7, slow)
            values["beak"] = _lerp(pose.beak, 0.1, slow)
        # the flipper that points, tapping at the target in time
        own = pose.right if sign > 0 else pose.left
        pose = replace(pose, **values)
        if near:
            rig = _Rig(pose, self.height * SIZE, stop.x, stop.y)
            aim = 0.0
            for _ in range(2):  # the shoulder rises with the flipper
                sx, sy = rig.pixel(*_shoulder(sign, math.radians(aim)))
                aim = math.degrees(math.atan2(sy - ty, tx - sx))
            aim = (aim + 180.0) % 360.0 - 180.0 if sign > 0 else aim % 360.0
            aim += 4.0 * math.cos(2 * math.pi * b)
            own = _lerp(own, aim, hold * (1 - shrug))
            if shrug:
                own = _lerp(own, 90.0 - sign * (74.0 - 14.0 * _arc(r / 0.5)), shrug)
        if t > leave - 0.24:
            face = "note"
        look_at = hold * (1.0 - 0.85 * glance)
        return replace(
            pose,
            right=own if sign > 0 else free,
            left=free if sign > 0 else own,
            mood=face,
            look=(gaze[0] * look_at, gaze[1] * look_at),
            mark=mark * hold,
            side=-sign,
            wink=wink,
        )

    # --------------------------------------------------------------- standing #
    def _blink(self, t: float) -> float:
        """It blinks now and then, never quite regularly, sometimes twice."""
        shut = 0.0
        slot = math.floor((t - 2.0) / 3.1)
        for j in (slot - 1, slot, slot + 1):
            at = 2.0 + 3.1 * j + 1.7 * (((j + 0.5) * 0.618034) % 1.0)
            shut = max(shut, _shut(t - at))
            if ((j + 0.5) * 0.381966) % 1.0 < 0.3:
                shut = max(shut, _shut(t - at - 0.3))
        return shut

    def _settled(self, k: int, t: float) -> Tuple[float, Pose]:
        """What it does at stop `k` once it is there, leaving aside how it came."""
        stop = self.stops[k]
        leave = self._leaves(k)
        landed = self.arrive[k] if k else self.landing
        focus = 0.0
        if k and stop.target is not None:
            focus = 1.0 - _smooth((t - stop.until + 0.15) / 0.3)
        blink = self._blink(t)
        if focus < 1.0:
            free = max(landed + 1.0, stop.until + 0.2 if k and stop.target else 0.0)
            aside, pose = self._dance(t, (free, leave - CROUCH - 0.05))
        if focus > 0.0:
            pointing = self._pointing(k, t)
            # the eyes open again where the face changes
            blink = max(blink, _shut(t - stop.until))
            if stop.mood == "good":
                blink = max(blink, _shut(t - self.react[k] - 1.6))
            if focus >= 1.0:
                aside, pose = 0.0, pointing
            else:
                aside *= 1.0 - focus
                pose = replace(
                    _mix(pose, pointing, focus),
                    mood=pointing.mood if focus > 0.5 else pose.mood,
                )
        if leave < math.inf:
            # before it goes: a blink, the eyes find the next place, the head follows
            blink = max(blink, _shut(t - leave + 0.24))
            ahead = self._launch(k + 1)
            eyes = _smooth((t - leave + 0.34) / 0.12)
            head = _smooth((t - leave + 0.24) / 0.12)
            pose = replace(
                pose,
                look=(
                    _lerp(pose.look[0], ahead.look[0], eyes),
                    _lerp(pose.look[1], ahead.look[1], eyes),
                ),
                turn=_lerp(pose.turn, 0.6 * ahead.turn, head),
            )
        return aside, replace(pose, blink=max(pose.blink, blink))

    def _standing(self, k: int, t: float) -> Tuple[float, Pose]:
        landed = self.arrive[k] if k else self.landing
        since = t - landed
        if since < 0.0:  # only at the very start: still in the air
            aside, pose = 0.0, self._entrance(t)
        else:
            aside, pose = self._settled(k, t)
            # the landing: it sinks, springs back and settles; the flippers lag
            pose = _mix(
                pose,
                self._touchdown(k),
                _spring(since, 0.40, 7.0),
                limbs=_spring(since, 0.50, 6.5),
            )
            pose = replace(pose, squash=pose.squash + _thud(since))
            aside *= _smooth(since / 0.3)
        leave = self._leaves(k)
        gather = _smooth((t - leave + CROUCH) / CROUCH)
        if gather > 0.0:  # it crouches before the next hop
            pose = _mix(pose, self._launch(k + 1), gather)
            aside *= 1.0 - gather
        return aside, pose

    # ---------------------------------------------------------------- state #
    def _segment(self, t: float) -> int:
        k = 0
        for i, depart in enumerate(self.depart):
            if depart <= t:
                k = i
        return k

    def _figure(self, t: float) -> Tuple[float, float, Pose]:
        k = self._segment(t)
        if k > 0 and t < self.arrive[k]:
            return self._hopping(k, t)
        stop = self.stops[k]
        aside, pose = self._standing(k, t)
        return stop.x + aside * self.height, stop.y, pose

    def _neck(self, t: float) -> Tuple[float, float]:
        """Where the scarf is tied, in penguin heights (x right, y up)."""
        x, y, pose = self._figure(t)
        lean = math.radians(pose.lean)
        reach = NECK * pose.squash
        return (
            x / self.height + reach * math.sin(lean),
            -y / self.height + pose.lift + reach * math.cos(lean),
        )

    def state(self, t: float) -> Tuple[float, float, Pose]:
        """
        Where the ground under the penguin is at time `t`, and how it stands there
        (`pose.lift` is how far it is above that ground).
        """
        x, y, pose = self._figure(t)
        # the scarf's ends and the tuft are dragged along a moment behind the neck
        spots = [self._neck(t - ago) for ago in (0.20, 0.14, 0.08, 0.02)]
        vx = vy = 0.0
        for weight, (x0, y0), (x1, y1) in zip((0.25, 0.5, 0.25), spots, spots[1:]):
            vx += weight * (x1 - x0) / 0.06
            vy += weight * (y1 - y0) / 0.06
        # they trail behind a move to the side, and float up when it drops
        sway = 65.0 * math.tanh(-0.28 * vx + 0.22 * max(0.0, -vy))
        pose = replace(
            pose,
            squash=_clamp(pose.squash, 0.7, 1.25),
            lift=max(0.0, pose.lift),
            right_foot=_clamp(pose.right_foot),
            left_foot=_clamp(pose.left_foot),
            look=(_clamp(pose.look[0], -1, 1), _clamp(pose.look[1], -1, 1)),
            blink=_clamp(pose.blink),
            wink=_clamp(pose.wink),
            beak=_clamp(pose.beak),
            brow=_clamp(pose.brow, -1, 1),
            mark=max(0.0, pose.mark),
            sway=sway,
        )
        return x, y, pose

    # ---------------------------------------------------------------- paint #
    def paste(self, img: Image.Image, t: float) -> None:
        x, y, pose = self.state(t)
        sprite = draw_penguin(self.height, pose, accent=self.accent)
        side = sprite.width
        img.paste(sprite, (round(x - side / 2), round(y - side * PIVOT_Y)), sprite)
