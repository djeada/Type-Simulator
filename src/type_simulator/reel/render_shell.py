"""Draws the terminal reel style (``--style terminal``) planned by ``shell``."""

import logging
import re
from bisect import bisect_right
from typing import Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from type_simulator.reel.render import (
    _backdrop,
    _draw_window,
    _fit_font,
    _load_font,
    _mix,
    _wrap_words,
    find_font,
)
from type_simulator.reel.render_modern import (
    _title_words,
    _clamp,
    _ease,
    _paste,
    _pop,
)
from type_simulator.reel.shell import Row, Run, ShellFrame, ShellHighlight, ShellStory
from type_simulator.reel.themes import RGB, Theme

logger = logging.getLogger(__name__)

# (step, runs, continues the row above: this is the wrapped rest of a longer line)
WrappedRow = Tuple[int, Tuple[Run, ...], bool]


def wrap_row(row: Row, cols: int) -> List[WrappedRow]:
    """Break one logical line into screen rows of `cols` characters, keeping styles."""
    step, runs = row
    out: List[WrappedRow] = []
    current: List[Run] = []
    used = 0
    for text, color, bold, underline in runs:
        while text:
            if used == cols:
                out.append((step, tuple(current), bool(out)))
                current, used = [], 0
            piece, text = text[: cols - used], text[cols - used :]
            current.append((piece, color, bold, underline))
            used += len(piece)
    out.append((step, tuple(current), bool(out)))
    return out


def visible_rows(
    frame: ShellFrame, cols: int, rows: int
) -> Tuple[List[WrappedRow], Optional[Tuple[int, int]]]:
    """
    The screen rows to show (the newest `rows`, as a terminal scrolls) and the cursor
    position (row, column) among them, if it is visible.
    """
    wrapped: List[WrappedRow] = []
    last_start = 0
    for k, row in enumerate(frame.lines):
        if k == len(frame.lines) - 1:
            last_start = len(wrapped)
        wrapped += wrap_row(row, cols)
    cursor = None
    if frame.cursor is not None:
        r, c = last_start + frame.cursor // cols, frame.cursor % cols
        while r >= len(wrapped):
            wrapped.append((frame.lines[-1][0] if frame.lines else -1, (), True))
        cursor = (r, c)
    skip = max(0, len(wrapped) - rows)
    if cursor:
        cursor = (cursor[0] - skip, cursor[1]) if cursor[0] >= skip else None
    return wrapped[skip:], cursor


def row_text(row: WrappedRow) -> str:
    return "".join(run[0] for run in row[1])


def locate(
    highlight: ShellHighlight, visible: Sequence[WrappedRow], steps: int
) -> List[Tuple[int, int, int]]:
    """
    Where the highlight's text is on screen: (row, first column, end column) pieces,
    one per screen row, since a long line wraps. Empty if the text isn't there (yet).
    """
    target = highlight.step if highlight.step >= 0 else steps - 1
    # Join wrapped rows back into the lines the program printed
    lines: List[List[int]] = []
    for r, row in enumerate(visible):
        if row[0] != target:
            continue
        if row[2] and lines and lines[-1][-1] == r - 1:
            lines[-1].append(r)
        else:
            lines.append([r])
    for rows in lines:
        texts = [row_text(visible[r]) for r in rows]
        m = re.search(highlight.pattern, "".join(texts))
        if not m:
            continue
        if m.re.groups:
            if m.group(1) is None:
                continue
            a, b = m.span(1)
        else:
            a, b = m.span()
        pieces, offset = [], 0
        for r, text in zip(rows, texts):
            lo, hi = max(a, offset), min(b, offset + len(text))
            if hi > lo:
                pieces.append((r, lo - offset, hi - offset))
            offset += len(text)
        if pieces:
            return pieces
    return []


def shell_geometry(
    size: Tuple[int, int],
    mono_path: Optional[str],
    font_size: Optional[int] = None,
    cols: int = 40,
) -> Tuple[int, int, int]:
    """(font size in px, columns, rows) of the terminal area for a video of `size`."""
    width, height = size
    margin = int(66 * width / 1080)
    ratio = _load_font(mono_path, 100).getlength("M") / 100
    avail = width - 2 * margin
    px = font_size or max(4, int(min(avail / (cols * ratio), height * 0.06)))
    char_w = _load_font(mono_path, px).getlength("M")
    line_h = int(px * 1.36)
    top, bottom = int(height * 0.115), int(height * 0.59)
    return px, max(1, int(avail // char_w)), max(1, (bottom - top) // line_h)


class ShellRenderer:
    def __init__(
        self,
        theme: Theme,
        size: Tuple[int, int],
        story: ShellStory,
        highlights: Sequence[ShellHighlight],
        steps: int,
        title: Optional[str] = None,
        window_title: Optional[str] = None,
        ask: Optional[str] = None,
        footer: Optional[str] = None,
        hold: float = 0.0,
        mono_path: Optional[str] = None,
        mono_bold_path: Optional[str] = None,
        cols: int = 40,
        font_size: Optional[int] = None,
    ):
        self.theme, self.story = theme, story
        self.highlights, self.steps = list(highlights), steps
        self.title, self.window_title, self.ask = title, window_title, ask
        self.footer = footer
        self.hold = hold
        self._placed: List[Tuple[float, float, float, float]] = []  # chips of a frame
        self.width, self.height = size
        self.scale = min(self.width / 1080, self.height / 1920)
        self.margin = int(66 * self.width / 1080)
        self.times = [t for t, _ in story.keyframes]

        self.font_px, self.cols, self.rows = shell_geometry(
            size, mono_path, font_size, cols
        )
        self.font = _load_font(mono_path, self.font_px)
        self.bold = _load_font(mono_bold_path or mono_path, self.font_px)
        self.char_w = self.font.getlength("M")
        self.line_h = int(self.font_px * 1.36)
        self.inset = min(2, (self.line_h - 1) // 2)
        self.top = int(self.height * 0.115)
        ascent, descent = self.font.getmetrics()
        self.ascent = ascent
        self.text_dy = max(0, (self.line_h - (ascent + descent)) // 2)

        self.mono_path = mono_path
        self.sans_bold = find_font("Inter:bold") or find_font("sans:bold")
        self.bg = theme.window_bg
        a = theme.ansi
        self.tones = {"good": a[10], "bad": a[9], "note": a[11]}
        self.cursor_color = _mix(theme.fg, (255, 255, 255), 0.55)
        self._background = _backdrop(size, theme)
        self._ask_sprite = self._ask_chip()
        self._draw_static(self._background)
        self._layouts: Dict[int, Tuple[List[WrappedRow], Optional[Tuple[int, int]]]] = (
            {}
        )
        self._cached_key: Optional[Tuple[int, bool]] = None
        self._cached: Optional[Image.Image] = None
        self._lights: Dict[tuple, Image.Image] = {}
        self._chips: Dict[tuple, Image.Image] = {}

    # ------------------------------------------------------------------ #
    def _draw_static(self, img: Image.Image) -> None:
        s = self.scale
        side = int(32 * self.width / 1080)
        box = (
            side,
            int(self.height * 0.045),
            self.width - side,
            int(self.height * 0.61),
        )
        _draw_window(
            img, box, int(88 * s), self.window_title, self.mono_path, self.theme
        )
        draw = ImageDraw.Draw(img)
        self.caption_bottom = int(self.height * 0.64)
        if self.title:
            self._draw_caption(draw)
        if self.footer:
            font = _fit_font(
                self.sans_bold, self.footer, self.width * 0.88, int(36 * s)
            )
            draw.text(
                (self.width // 2, int(self.height * 0.835)),
                self.footer,
                font=font,
                fill=self.theme.titlebar_fg,
                anchor="mm",
            )

    def _draw_caption(self, draw) -> None:
        plain, parts = _title_words(self.title)
        size = max(1, int(70 * self.scale))
        limit = self.width - 2 * self.margin
        room = int(self.height * 0.80) - self.caption_bottom
        if self._ask_sprite:
            room -= self._ask_sprite.height + int(32 * self.scale)
        while True:
            font = _load_font(self.sans_bold, size)
            lines = _wrap_words(plain, font, limit)
            line_h = int(size * 1.22)
            if size <= 1 or (
                line_h * len(lines) <= room
                and all(font.getlength(line) <= limit for line in lines)
            ):
                break
            size = int(size * 0.94)
        for line in lines:
            x = (self.width - font.getlength(line)) / 2
            for _ in line.split():
                word, emph = next(parts)
                draw.text(
                    (x, self.caption_bottom + line_h // 2),
                    word,
                    font=font,
                    anchor="lm",
                    fill=self.theme.accent if emph else self.theme.title_fg,
                )
                x += font.getlength(word + " ")
            self.caption_bottom += line_h

    # ------------------------------------------------------------------ #
    def _layout(self, idx: int):
        if idx not in self._layouts:
            frame = self.story.keyframes[idx][1]
            self._layouts[idx] = visible_rows(frame, self.cols, self.rows)
        return self._layouts[idx]

    def _cell(self, row: int, col: float) -> Tuple[float, float]:
        return self.margin + col * self.char_w, self.top + row * self.line_h

    def _base(self, idx: int, cursor_on: bool) -> Image.Image:
        key = (idx, cursor_on)
        if key == self._cached_key:
            return self._cached
        img = self._background.copy()
        draw = ImageDraw.Draw(img)
        visible, cursor = self._layout(idx)
        for r, row in enumerate(visible):
            col = 0
            for text, color, bold, underline in row[1]:
                x, y = self._cell(r, col)
                font = self.bold if bold else self.font
                draw.text((x, y + self.text_dy), text, font=font, fill=color)
                if underline:
                    uy = y + self.text_dy + self.ascent + max(2, int(3 * self.scale))
                    draw.line(
                        [(x, uy), (x + len(text) * self.char_w, uy)],
                        fill=color,
                        width=max(2, int(3 * self.scale)),
                    )
                col += len(text)
        if cursor and cursor_on:
            r, c = cursor
            x, y = self._cell(r, c)
            draw.rectangle(
                [x, y + self.inset, x + self.char_w, y + self.line_h - self.inset],
                fill=self.cursor_color,
            )
            under = row_text(visible[r])[c : c + 1] if r < len(visible) else ""
            if under.strip():
                draw.text((x, y + self.text_dy), under, font=self.font, fill=self.bg)
        self._cached_key, self._cached = key, img
        return img

    # ------------------------------------------------------------------ #
    def _light(self, w: int, h: int, color: RGB) -> Image.Image:
        """Additive glow around a box: tints the dark background, never dims text."""
        key = (w, h, color)
        if key not in self._lights:
            s, m = self.scale, int(48 * self.scale)
            layer = Image.new("RGB", (w + 2 * m, h + 2 * m), (0, 0, 0))
            box = (m, m, m + w, m + h)
            ImageDraw.Draw(layer).rounded_rectangle(
                box,
                radius=int(14 * s),
                outline=tuple(int(c * 0.9) for c in color),
                width=int(16 * s),
            )
            layer = layer.filter(ImageFilter.GaussianBlur(int(16 * s)))
            tint = Image.new("RGB", layer.size, (0, 0, 0))
            ImageDraw.Draw(tint).rounded_rectangle(
                box, radius=int(14 * s), fill=tuple(int(c * 0.1) for c in color)
            )
            self._lights[key] = ImageChops.add(layer, tint)
        return self._lights[key]

    def _chip(self, text: str, color: RGB, size: int = 40) -> Image.Image:
        key = (text, color, size)
        if key not in self._chips:
            font = _fit_font(
                self.sans_bold, text, self.width * 0.72, int(size * self.scale)
            )
            w = int(font.getlength(text) + font.size * 1.1)
            h = int(font.size * 1.7)
            img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.rounded_rectangle(
                (0, 0, w - 1, h - 1), radius=h // 2, fill=color + (255,)
            )
            d.text(
                (w // 2, h // 2), text, font=font, fill=(16, 10, 20, 255), anchor="mm"
            )
            self._chips[key] = img
        return self._chips[key]

    def _highlight(self, img, hl, start, t, visible) -> None:
        age = t - start
        if age < 0:
            return
        fade = 1.0
        if self.hold > 0:
            fade = 1.0 - _clamp((age - self.hold) / 0.3)
            if fade <= 0:
                return
        pieces = locate(hl, visible, self.steps)
        if not pieces:
            return
        color = self.tones[hl.tone]
        pad = int(7 * self.scale)
        amount = _ease(age / 0.25) * fade
        m = int(48 * self.scale)
        boxes = []
        for row, c0, c1 in pieces:
            x0, y0 = self._cell(row, c0)
            x1 = x0 + (c1 - c0) * self.char_w
            box = (
                int(x0) - pad,
                int(y0) + self.inset,
                int(x1) + pad,
                int(y0 + self.line_h) - self.inset,
            )
            boxes.append((row, box))
            light = self._light(box[2] - box[0], box[3] - box[1], color)
            if amount < 1:
                light = light.point(lambda v: int(v * amount))
            region = (box[0] - m, box[1] - m)
            crop = img.crop(
                (*region, region[0] + light.width, region[1] + light.height)
            )
            img.paste(ImageChops.add(crop, light), region)
        draw = ImageDraw.Draw(img)
        for _, box in boxes:
            draw.rounded_rectangle(
                box,
                radius=int(14 * self.scale),
                outline=_mix(self.bg, color, amount),
                width=max(1, int(4 * self.scale)),
            )
        if hl.label:
            row, box = boxes[0]
            # a wrapped match: keep the chip off the rows the box covers
            taken = {r for r, _ in boxes}
            self._place_chip(img, hl, row, box, color, age, visible, taken, fade)

    def _place_chip(
        self, img, hl, row, box, color, age, visible, taken, fade=1.0
    ) -> None:
        chip = self._chip(hl.label, color)
        right = self.width - int(110 * self.scale)
        x0 = right - chip.width

        def center(r: int) -> float:
            return self.top + r * self.line_h + self.line_h / 2

        def rect(r: int) -> Tuple[float, float, float, float]:
            cy = center(r)
            return x0, cy - chip.height / 2, x0 + chip.width, cy + chip.height / 2

        def clear(r: int) -> bool:  # not on top of a chip that is already there
            a = rect(r)
            return all(
                a[0] >= b[2] or b[0] >= a[2] or a[1] >= b[3] or b[1] >= a[3]
                for b in self._placed
            )

        def free(r: int) -> bool:  # not on top of the text either
            if r >= len(visible):
                return True
            text_end = self.margin + len(row_text(visible[r]).rstrip()) * self.char_w
            if r in taken:
                text_end = max(text_end, box[2])
            return text_end + 18 * self.scale < x0

        # the closest row first, preferring the ones below
        near = sorted(range(self.rows), key=lambda r: (abs(r - row), r < row))
        target = next((r for r in near if free(r) and clear(r)), None)
        if target is None:  # crowded: at least don't cover another chip
            target = next((r for r in near if r not in taken and clear(r)), None)
        if target is None:
            return  # Keep the outline instead of covering the match or another label.
        self._placed.append(rect(target))
        _paste(
            img,
            chip,
            x0 + chip.width / 2,
            center(target),
            scale=_pop((age - 0.1) / 0.3),
            alpha=_clamp((age - 0.1) / 0.12) * fade,
        )

    def _ask_chip(self) -> Optional[Image.Image]:
        if not self.ask:
            return None
        # Fit to the rendered dimensions, including thumbnail-sized previews.
        pad = int(36 * self.scale)
        limit = self.width - 2 * (self.margin + pad)
        font = _fit_font(self.sans_bold, self.ask, limit, int(54 * self.scale))
        w = int(font.getlength(self.ask)) + 2 * pad
        h = int(font.size * 1.9)
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle(
            (0, 0, w - 1, h - 1), radius=h // 2, fill=self.theme.accent + (255,)
        )
        d.text(
            (w // 2, h // 2), self.ask, font=font, fill=(16, 10, 20, 255), anchor="mm"
        )
        return img

    # ------------------------------------------------------------------ #
    def frame(self, t: float) -> Image.Image:
        t = max(0.0, t)
        idx = max(0, bisect_right(self.times, t) - 1)
        frame: ShellFrame = self.story.keyframes[idx][1]
        since = t - self.times[idx]
        cursor_on = frame.cursor is not None and (since < 0.5 or (t % 1.0) < 0.55)
        img = self._base(idx, cursor_on).copy()
        visible, _ = self._layout(idx)
        self._placed = []
        for hl, start in zip(self.highlights, self.story.highlight_at):
            self._highlight(img, hl, start, t, visible)
        if (
            self._ask_sprite
            and self.story.ask_at is not None
            and t >= self.story.ask_at
        ):
            age = t - self.story.ask_at
            sprite = self._ask_sprite
            cy = self.caption_bottom + int(32 * self.scale) + sprite.height / 2
            _paste(
                img,
                sprite,
                self.width / 2,
                cy,
                scale=_pop(age / 0.35),
                alpha=_clamp(age / 0.15),
            )
        progress = _clamp(t / max(self.story.duration, 0.1))
        ImageDraw.Draw(img).rectangle(
            [0, 0, int(self.width * progress), max(3, int(6 * self.scale))],
            fill=self.theme.accent,
        )
        return img
