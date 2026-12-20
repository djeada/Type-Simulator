"""
A cartoon penguin for the terminal reel style (``--mascot penguin``).

It dances at the bottom when the video opens, then hops to every highlight and points
at it with a flipper (happy for ``good``, shocked for ``bad``). Everything here is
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

BEAT = 0.5  # seconds per dance beat (120 bpm)
HEIGHT_RATIO = 0.09  # penguin height, as a share of the video height
TRAVEL_SPEED = 1500.0  # px per second while hopping from one place to the next
POINT_BLEND = 0.18  # seconds to raise the flipper after arriving
SETTLE = 0.25  # least time spent at a stop before the next hop
REACH = 2.4  # points at things within this many penguin heights

CANVAS = 1.7  # sprite canvas side, in penguin heights
PIVOT_Y = 0.88  # where the feet are on the canvas, from the top

BODY = (52, 68, 104)
FLIPPER = (40, 54, 86)
RIM = (126, 152, 204)
WHITE = (247, 243, 235)
ORANGE = (250, 166, 38)
ORANGE_DARK = (206, 112, 18)
EYE = (24, 26, 36)
BLUSH = (255, 128, 146, 150)
DROP = (126, 196, 255)
SPARK = (255, 224, 102)

MOODS = {"good": "happy", "bad": "shock", "note": "note"}


def _clamp(x: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, x))


def _smooth(x: float) -> float:
    x = _clamp(x)
    return x * x * (3 - 2 * x)


def _lerp(a: float, b: float, w: float) -> float:
    return a + (b - a) * w


def _lerp_angle(a: float, b: float, w: float) -> float:
    """Turn from angle `a` to `b` (degrees) the short way round."""
    return a + ((b - a + 180.0) % 360.0 - 180.0) * w


@dataclass(frozen=True)
class Pose:
    lean: float = 0.0  # degrees about the feet; positive leans to the viewer's right
    squash: float = 1.0  # height scale (the width grows as it shrinks)
    right: float = -72.0  # flipper directions: 0 = right, 90 = up, -90 = down
    left: float = -108.0
    right_foot: float = 0.0  # 0..1 how far each foot is lifted
    left_foot: float = 0.0
    mood: str = "note"  # "note", "happy" or "shock"
    look: Tuple[float, float] = (0.0, 0.0)  # where the eyes look (x right, y up)
    blink: bool = False


# ---------------------------------------------------------------------- drawing #
def _ellipse(cx, cy, rx, ry, rot=0.0, n=40):
    c, s = math.cos(rot), math.sin(rot)
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        x, y = rx * math.cos(a), ry * math.sin(a)
        pts.append((cx + x * c - y * s, cy + x * s + y * c))
    return pts


def _egg(cx, cy, rx, ry, k=0.16, n=72):
    """An egg, narrower at the top."""
    return [
        (
            cx + rx * math.sin(a) * (1 - k * math.cos(a)),
            cy + ry * math.cos(a),
        )
        for a in (2 * math.pi * i / n for i in range(n))
    ]


def _star(cx, cy, r):
    return [
        (cx, cy + r),
        (cx + r * 0.28, cy + r * 0.28),
        (cx + r, cy),
        (cx + r * 0.28, cy - r * 0.28),
        (cx, cy - r),
        (cx - r * 0.28, cy - r * 0.28),
        (cx - r, cy),
        (cx - r * 0.28, cy + r * 0.28),
    ]


def draw_penguin(height: int, pose: Pose = Pose(), scale: int = 3) -> Image.Image:
    """
    One pose as an RGBA sprite on a square canvas `CANVAS` times the penguin's height.
    The feet touch the point (width / 2, height * PIVOT_Y * CANVAS). Drawn `scale`
    times larger and shrunk again, for smooth edges.
    """
    side = round(height * CANVAS)
    big = side * scale
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    unit = height * scale
    px0, py0 = big / 2, big * PIVOT_Y
    sx, sy = 1 + (1 - pose.squash) * 0.8, pose.squash
    a = math.radians(pose.lean)
    ca, sa = math.cos(a), math.sin(a)

    def T(points):
        return [
            (
                px0 + (x * sx * ca + y * sy * sa) * unit,
                py0 - (-x * sx * sa + y * sy * ca) * unit,
            )
            for x, y in points
        ]

    rim_w = max(2, round(0.016 * unit))

    def shape(points, fill, rim=None):
        pts = T(points)
        d.polygon(pts, fill=fill)
        if rim:
            d.line(pts + [pts[0]], fill=rim, width=rim_w, joint="curve")

    # feet sit behind the body
    for sign, lift in ((1, pose.right_foot), (-1, pose.left_foot)):
        shape(
            _ellipse(sign * 0.17, 0.035 + 0.09 * lift, 0.125, 0.05),
            ORANGE,
            ORANGE_DARK,
        )
    shape(_egg(0, 0.50, 0.38, 0.44), BODY, RIM)

    # white front: belly plus the two lobes of the face
    shape(_egg(0, 0.34, 0.27, 0.28, k=0.05), WHITE)
    for sign in (1, -1):
        shape(_ellipse(sign * 0.125, 0.665, 0.15, 0.145), WHITE)
    shape(_ellipse(0, 0.55, 0.20, 0.12), WHITE)

    lx, ly = pose.look
    eye_y = 0.675
    for sign in (1, -1):
        ex = sign * 0.125
        if pose.mood == "happy":
            arc = [
                (
                    ex + 0.05 * math.cos(math.radians(th)),
                    eye_y - 0.012 + 0.05 * math.sin(math.radians(th)),
                )
                for th in range(20, 161, 10)
            ]
            d.line(T(arc), fill=EYE, width=max(2, round(0.022 * unit)), joint="curve")
        elif pose.blink:
            shape(_ellipse(ex, eye_y, 0.052, 0.009), EYE)
        elif pose.mood == "shock":
            shape(_ellipse(ex, eye_y, 0.078, 0.082), WHITE, EYE)
            shape(
                _ellipse(ex + lx * 0.03, eye_y + ly * 0.03, 0.026, 0.028),
                EYE,
            )
        else:
            cx, cy = ex + lx * 0.03, eye_y + ly * 0.028
            shape(_ellipse(cx, cy, 0.054, 0.058), EYE)
            shape(_ellipse(cx + 0.017, cy + 0.02, 0.017, 0.017), WHITE)
        cheek = BLUSH if pose.mood != "shock" else (255, 128, 146, 70)
        shape(_ellipse(sign * 0.205, 0.595, 0.045, 0.026), cheek)

    # beak, sliding a little toward whatever the penguin is looking at
    bx = lx * 0.02
    if pose.mood == "shock":
        shape(
            [(bx - 0.075, 0.625), (bx + 0.075, 0.625), (bx, 0.577)], ORANGE, ORANGE_DARK
        )
        shape(_ellipse(bx, 0.55, 0.04, 0.05), EYE)
        shape([(bx - 0.06, 0.52), (bx + 0.06, 0.52), (bx, 0.495)], ORANGE, ORANGE_DARK)
    else:
        shape(
            [(bx - 0.085, 0.627), (bx + 0.085, 0.627), (bx, 0.545)],
            ORANGE,
            ORANGE_DARK,
        )

    # flippers, drawn last so they read against the body
    for sign, angle in ((1, pose.right), (-1, pose.left)):
        a2 = math.radians(angle)
        sx0, sy0 = sign * 0.33, 0.56
        length = 0.34
        shape(
            _ellipse(
                sx0 + math.cos(a2) * (length / 2 - 0.02),
                sy0 + math.sin(a2) * (length / 2 - 0.02),
                length / 2 + 0.02,
                0.06,
                a2,
            ),
            FLIPPER,
            RIM,
        )

    if pose.mood == "shock":
        shape([(0.30, 0.95), (0.272, 0.875), (0.328, 0.875)], DROP)
        shape(_ellipse(0.30, 0.858, 0.029, 0.034), DROP)
    elif pose.mood == "happy":
        shape(_star(0.40, 0.96, 0.055), SPARK)
        shape(_star(-0.41, 0.80, 0.036), SPARK)

    return img.resize((side, side), Image.LANCZOS)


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
    return (x - 0.5 * height, y - 0.97 * height, x + 0.5 * height, y)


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
    y = area[1] + 0.97 * height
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
@dataclass
class Stop:
    """Somewhere to be: arrive near `cue`, then point at `target` until `until`."""

    cue: float
    x: float
    y: float
    target: Optional[Rect] = None
    until: float = math.inf
    mood: str = "note"


class Mascot:
    def __init__(self, height: int, stops: Sequence[Stop]):
        if not stops:
            raise ValueError("A mascot needs at least its first stop")
        self.height = height
        self.stops = list(stops)
        self.depart: List[float] = [-1.0]
        self.arrive: List[float] = [0.0]
        for prev, stop in zip(self.stops, self.stops[1:]):
            dist = math.hypot(stop.x - prev.x, stop.y - prev.y)
            travel = _clamp(dist / TRAVEL_SPEED, 0.35, 1.0)
            arrive = stop.cue + 0.05
            depart = max(arrive - travel, self.arrive[-1] + SETTLE)
            self.depart.append(depart)
            self.arrive.append(max(arrive, depart + travel))

    # ---------------------------------------------------------------- state #
    def _segment(self, t: float) -> int:
        k = 0
        for i, depart in enumerate(self.depart):
            if depart <= t:
                k = i
        return k

    def state(self, t: float) -> Tuple[float, float, Pose]:
        """Where the feet are at time `t`, and how the penguin stands there."""
        k = self._segment(t)
        stop = self.stops[k]
        h = self.height
        phase = t / BEAT
        beat = math.sin(math.pi * phase)
        blink = (t % 3.1) < 0.12
        if k > 0 and t < self.arrive[k]:
            return self._hopping(k, t, blink)
        since = t - self.arrive[k] if k > 0 else t
        bounce = abs(beat)
        x = stop.x
        y = stop.y - 0.07 * h * bounce
        s_right = 0.5 + 0.5 * beat
        right = -72.0 + 100.0 * s_right
        left = -108.0 - 100.0 * (1.0 - s_right)
        pose = Pose(
            lean=7.0 * beat,
            squash=1.0 - 0.05 * (1.0 - bounce),
            right=right,
            left=left,
            right_foot=max(0.0, beat),
            left_foot=max(0.0, -beat),
            blink=blink,
        )
        if k > 0:
            landing = 0.06 * math.exp(-since * 9.0) * math.cos(since * 28.0)
            pose = replace(pose, squash=pose.squash - landing)
        if stop.target is not None and t < stop.until and k > 0:
            pose = self._pointing(pose, stop, x, y, since, t)
        return x, y, pose

    def _hopping(self, k: int, t: float, blink: bool) -> Tuple[float, float, Pose]:
        a, b = self.stops[k - 1], self.stops[k]
        u = _clamp((t - self.depart[k]) / (self.arrive[k] - self.depart[k]))
        e = _smooth(u)
        x, y = _lerp(a.x, b.x, e), _lerp(a.y, b.y, e)
        dist = math.hypot(b.x - a.x, b.y - a.y)
        hops = max(1, min(4, round(dist / (1.1 * self.height))))
        wave = abs(math.sin(math.pi * hops * u))
        y -= wave * (0.12 + 0.05 * min(1.0, dist / (3 * self.height))) * self.height
        side = (b.x - a.x) / (dist or 1.0)
        flap = math.sin(2 * math.pi * hops * u)
        return (
            x,
            y,
            Pose(
                lean=_clamp(side, -1, 1) * 12.0 * math.sin(math.pi * u),
                squash=0.95 + 0.1 * wave,
                right=-35.0 + 25.0 * flap,
                left=-145.0 - 25.0 * flap,
                right_foot=0.5 * (1 - wave),
                left_foot=0.5 * (1 - wave),
                mood="note",
                look=(_clamp(side, -1, 1), 0.0),
                blink=blink,
            ),
        )

    def _pointing(self, pose: Pose, stop: Stop, x: float, y: float, since, t) -> Pose:
        left_, top, right_, bottom = stop.target
        h = self.height
        use_right = (left_ + right_) / 2 >= x
        sign = 1 if use_right else -1
        sx, sy = x + sign * 0.33 * h, y - 0.56 * h
        tx, ty = _clamp(sx, left_, right_), _clamp(sy, top, bottom)
        if abs(tx - sx) < 2 and abs(ty - sy) < 2:
            tx, ty = (left_ + right_) / 2, (top + bottom) / 2
        aim = math.degrees(math.atan2(-(ty - sy), tx - sx))
        w = _smooth(since / POINT_BLEND)
        if math.hypot(tx - sx, ty - sy) > REACH * h:
            w = 0.0  # too far to point at: just look at it
        wiggle = 5.0 * math.sin(2 * math.pi * t / BEAT) * w
        dist = math.hypot(tx - x, ty - (y - 0.6 * h)) or 1.0
        look = (
            _clamp((tx - x) / dist * 1.6, -1, 1),
            _clamp(-(ty - y + 0.6 * h) / dist * 1.6, -1, 1),
        )
        mood = MOODS.get(stop.mood, "note")
        if use_right:
            return replace(
                pose,
                right=_lerp_angle(pose.right, aim, w) + wiggle,
                mood=mood if since > 0.15 else "note",
                look=look,
            )
        return replace(
            pose,
            left=_lerp_angle(pose.left, aim, w) + wiggle,
            mood=mood if since > 0.15 else "note",
            look=look,
        )

    # ---------------------------------------------------------------- paint #
    def paste(self, img: Image.Image, t: float) -> None:
        x, y, pose = self.state(t)
        sprite = draw_penguin(self.height, pose)
        side = sprite.width
        img.paste(sprite, (round(x - side / 2), round(y - side * PIVOT_Y)), sprite)
