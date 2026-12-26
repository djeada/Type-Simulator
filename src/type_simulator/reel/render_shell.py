"""Draws the terminal reel style (``--style terminal``) planned by ``shell``."""

import re
from bisect import bisect_right
from typing import Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw

from type_simulator.reel.mascot import HEIGHT_RATIO, Mascot, Stop, choose_spot
from type_simulator.reel.render import _fit_font, _load_font, _mix, _wrap_words
from type_simulator.reel.render_modern import _clamp, _title_words
from type_simulator.reel.shell import Row, Run, ShellFrame, ShellHighlight, ShellStory
from type_simulator.reel.themes import Theme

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
    captioned: bool = False,
) -> Tuple[int, int, int]:
    """(font size in px, columns, rows) of the terminal area for a video of `size`."""
    width, height = size
    margin = width // 24
    ratio = _load_font(mono_path, 100).getlength("M") / 100
    avail = width - 2 * margin
    px = font_size or max(4, int(min(avail / (cols * ratio), height * 0.06)))
    char_w = _load_font(mono_path, px).getlength("M")
    pane_height = height * (0.53 if captioned else 0.76)
    return px, max(1, int(avail // char_w)), max(1, int(pane_height // _row_height(px)))


def _row_height(px: int) -> int:
    return max(1, round(px * 1.28))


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
        mascot: Optional[str] = None,
    ):
        self.theme, self.story = theme, story
        self.highlights, self.steps = list(highlights), steps
        self.hold = hold
        self._placed: List[Tuple[float, float, float, float]] = []
        self.width, self.height = size
        self.margin = self.width // 24
        self.times = [t for t, _ in story.keyframes]
        self.font_px, self.cols, self.rows = shell_geometry(
            size,
            mono_path,
            font_size,
            cols,
            captioned=bool(title or window_title or ask),
        )
        self.mono_path = mono_path
        self.bold_path = mono_bold_path or mono_path
        self.font = _load_font(mono_path, self.font_px)
        self.bold = _load_font(self.bold_path, self.font_px)
        self.char_w = self.font.getlength("M")
        self.line_h = _row_height(self.font_px)
        self.ascent, descent = self.font.getmetrics()
        self.text_dy = max(0, (self.line_h - self.ascent - descent) // 2)
        self.bg = theme.window_bg
        self.tones = {
            "good": theme.ansi[10],
            "bad": theme.ansi[9],
            "note": theme.ansi[11],
        }
        self._layouts: Dict[int, Tuple[List[WrappedRow], Optional[Tuple[int, int]]]] = (
            {}
        )
        self._cached_key: Optional[Tuple[int, bool]] = None
        self._cached: Optional[Image.Image] = None
        self.mascot_name = mascot
        self._mascot: Optional[Mascot] = None
        self._captions: List[Tuple[float, float, float, float]] = []

        # A single terminal surface. Keep the prompt fixed as the session grows,
        # with room for comments outside the scrollback and a mobile footer.
        self._background = Image.new("RGB", size, self.bg)
        heading = self._comment(title, 1.5, 0.09, bold=True)
        subtitle = self._comment(window_title, 1.0, 0.03)
        self._ask_sprite = self._comment(ask, 1.12, 0.055)
        above = sum(item.height for item in (heading, subtitle) if item)
        above += int(0.035 * self.height) if above else 0
        below = self._ask_sprite.height + int(0.03 * self.height) if ask else 0
        content = self._content_rows() * self.line_h
        y = max(0, int(self.height * 0.43 - (above + content + below) / 2))
        self.top = y + above
        self.caption_bottom = self.top + content
        for item in (heading, subtitle):
            if item:
                self._background.paste(item, (self.margin, y))
                self._captions.append(
                    (self.margin, y, self.margin + item.width, y + item.height)
                )
                y += item.height
        if footer:
            font = _fit_font(
                mono_path, footer, self.width - 2 * self.margin, self.font_px
            )
            ImageDraw.Draw(self._background).text(
                (self.margin, int(self.height * 0.86)),
                footer,
                font=font,
                fill=theme.dim,
                anchor="lm",
            )

    def _content_rows(self) -> int:
        """Reserve the largest visible transcript, including wrapped suggestions."""
        used = 0
        for idx in reversed(range(len(self.story.keyframes))):
            if len(self.story.keyframes[idx][1].lines) >= self.rows:
                return self.rows
            used = max(used, len(self._layout(idx)[0]))
            if used >= self.rows:
                break
        return used

    def _comment(self, text, scale, height, bold=False):
        """Typeset a caption as one or more left-aligned shell comments."""
        if not text:
            return None
        width = self.width - self.margin * 2
        plain, parts = _title_words(text)
        size = max(1, int(self.font_px * scale))
        while True:
            font = _load_font(self.bold_path if bold else self.mono_path, size)
            room = width - font.getlength("# ")
            lines = _wrap_words(plain, font, max(1, int(room)))
            line_h = _row_height(size)
            if size <= 1 or (
                line_h * len(lines) <= self.height * height
                and all(font.getlength(line) <= room for line in lines)
            ):
                break
            size = int(size * 0.95)
        img = Image.new("RGB", (width, line_h * len(lines)), self.bg)
        draw = ImageDraw.Draw(img)
        for i, line in enumerate(lines):
            y = int((i + 0.5) * line_h)
            draw.text((0, y), "#", fill=self.theme.dim, font=font, anchor="lm")
            x = font.getlength("# ")
            for _ in line.split():
                word, emph = next(parts)
                color = self.theme.title_fg if bold else self.theme.subtitle_fg
                draw.text(
                    (x, y),
                    word,
                    fill=self.theme.accent if emph else color,
                    font=font,
                    anchor="lm",
                )
                x += font.getlength(word + " ")
        return img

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
                    uy = min(y + self.line_h - 1, y + self.text_dy + self.ascent + 1)
                    draw.line(
                        [(x, uy), (x + len(text) * self.char_w, uy)],
                        fill=color,
                        width=max(1, self.font_px // 18),
                    )
                col += len(text)
        if cursor and cursor_on:
            r, c = cursor
            x, y = self._cell(r, c)
            draw.rectangle(
                [x, y, x + self.char_w - 1, y + self.line_h - 1],
                fill=self.theme.fg,
            )
            under = row_text(visible[r])[c : c + 1] if r < len(visible) else ""
            if under.strip():
                draw.text((x, y + self.text_dy), under, font=self.font, fill=self.bg)
        self._cached_key, self._cached = key, img
        return img

    # ------------------------------------------------------------------ #
    def _highlight(self, img, hl, start, t, visible, cursor) -> None:
        age = t - start
        opacity = _clamp(age / 0.12)
        if self.hold > 0:
            opacity *= 1.0 - _clamp((age - self.hold) / 0.3)
        if opacity <= 0:
            return
        pieces = locate(hl, visible, self.steps)
        if not pieces:
            return
        color = self.tones[hl.tone]
        # Reverse video in the exact character cells, like a terminal selection.
        for row, first, end in pieces:
            x, y = self._cell(row, first)
            right, _ = self._cell(row, end)
            box = (round(x), y, round(right), y + self.line_h)
            region = img.crop(box)
            selection = Image.new("RGB", region.size, color)
            text = row_text(visible[row])[first:end]
            ImageDraw.Draw(selection).text(
                (0, self.text_dy), text, font=self.bold, fill=self.bg
            )
            img.paste(Image.blend(region, selection, opacity), box)
        if hl.label:
            self._label(
                img,
                "# " + hl.label,
                pieces[-1][0],
                _mix(self.bg, color, opacity),
                visible,
                cursor,
            )

    def _label(self, img, label, row, color, visible, cursor):
        """Place a comment on a free stretch of the grid, never over output."""
        # A long label can use a smaller font on a short line of the same step.
        width = self.font.getlength(label)
        best = None
        for r in sorted(range(len(visible)), key=lambda n: (abs(n - row), n < row)):
            if visible[r][0] != visible[row][0] or (cursor and r == cursor[0]):
                continue
            text = row_text(visible[r]).rstrip()
            col = len(text) + 2
            if not text or col >= self.cols:
                continue
            x, y = self._cell(r, col)
            if any(top == y for _, top, _, _ in self._placed):
                continue
            room = self.width - self.margin - x
            if best is None or room > best[0]:
                best = (room, x, y)
            if room >= width:
                break
        if not best:
            return
        room, x, y = best
        font = (
            self.font
            if room >= width
            else _fit_font(self.mono_path, label, room, self.font_px)
        )
        self._placed.append((x, y, x + font.getlength(label), y + self.line_h))
        ImageDraw.Draw(img).text(
            (x, y + self.text_dy + self.ascent),
            label,
            font=font,
            fill=color,
            anchor="ls",
        )

    def frame(self, t: float, *, preview: bool = False) -> Image.Image:
        img = self._scene(t, preview)
        if self.mascot_name:
            if self._mascot is None:
                self._mascot = self._plan_mascot()
            self._mascot.paste(img, max(0.0, t))
        return img

    def _scene(self, t: float, preview: bool = False) -> Image.Image:
        t = max(0.0, t)
        idx = max(0, bisect_right(self.times, t) - 1)
        frame: ShellFrame = self.story.keyframes[idx][1]
        since = t - self.times[idx]
        cursor_on = frame.cursor is not None and (
            preview or since < 0.5 or (t % 1.0) < 0.55
        )
        img = self._base(idx, cursor_on).copy()
        visible, cursor = self._layout(idx)
        self._placed = []
        for hl, start in zip(self.highlights, self.story.highlight_at):
            self._highlight(img, hl, start, t, visible, cursor)
        if (
            self._ask_sprite
            and self.story.ask_at is not None
            and t >= self.story.ask_at
        ):
            sprite = self._ask_sprite
            pos = (self.margin, self.caption_bottom + int(0.03 * self.height))
            opacity = _clamp((t - self.story.ask_at) / 0.15)
            img.paste(sprite, pos, Image.new("L", sprite.size, round(opacity * 255)))
        return img

    # ------------------------------------------------------------------ #
    # The mascot: where to stand while each highlight is on screen.
    def _ask_rect(self) -> Optional[Tuple[float, float, float, float]]:
        if not self._ask_sprite or self.story.ask_at is None:
            return None
        x, y = self.margin, self.caption_bottom + int(0.03 * self.height)
        return (x, y, x + self._ask_sprite.width, y + self._ask_sprite.height)

    def _target_rect(self, hl, t: float):
        """The on-screen box of a highlight at time `t`, or None if it isn't there."""
        idx = max(0, bisect_right(self.times, t) - 1)
        visible, _ = self._layout(idx)
        pieces = locate(hl, visible, self.steps)
        if not pieces:
            return None
        boxes = []
        for row, first, end in pieces:
            x, y = self._cell(row, first)
            right, _ = self._cell(row, end)
            boxes.append((x, y, right, y + self.line_h))
        return (
            min(b[0] for b in boxes),
            min(b[1] for b in boxes),
            max(b[2] for b in boxes),
            max(b[3] for b in boxes),
        )

    def _ink(self, t: float, target=None):
        """Everything the mascot should not stand on at time `t`, with weights."""
        idx = max(0, bisect_right(self.times, t) - 1)
        visible, _ = self._layout(idx)
        ink = [(box, 4.0) for box in self._captions]
        for r, row in enumerate(visible):
            text = row_text(row).rstrip()
            if text:
                x, y = self._cell(r, 0)
                ink.append(((x, y, x + len(text) * self.char_w, y + self.line_h), 2.0))
        for hl, start in zip(self.highlights, self.story.highlight_at):
            if t >= start and (self.hold <= 0 or t - start <= self.hold + 0.3):
                box = self._target_rect(hl, t)
                if box:
                    ink.append((box, 8.0))
        ink += [(box, 6.0) for box in self._placed]
        ask = self._ask_rect()
        if ask and self.story.ask_at is not None and t >= self.story.ask_at:
            ink.append((ask, 4.0))
        if target is not None:
            ink = [(box, w) for box, w in ink if box != target]
            ink.append((target, 12.0))
        return ink

    def _plan_mascot(self) -> Mascot:
        height = round(self.height * HEIGHT_RATIO)
        area = (
            0.03 * self.width,
            0.07 * self.height,
            0.87 * self.width,
            0.80 * self.height,
        )
        cell = (self.char_w, float(self.line_h))
        events = []  # (cue, target box, tone, until, time to look at the screen)
        for hl, start in zip(self.highlights, self.story.highlight_at):
            at = start + 0.2
            box = self._target_rect(hl, at)
            if box:
                until = start + self.hold + 0.1 if self.hold > 0 else float("inf")
                events.append((start, box, hl.tone, until, at))
        ask = self._ask_rect()
        if ask and self.story.ask_at is not None:
            events.append(
                (self.story.ask_at, ask, "ask", float("inf"), self.story.ask_at + 0.2)
            )
        events.sort(key=lambda e: e[0])

        def stay(begin: float, leave: float, target=None):
            """What shows up anywhere on screen between `begin` and `leave`."""
            span = max(0.0, leave - begin)
            samples = 1 + min(5, int(span))
            ink = set()
            for k in range(samples):
                at = begin + span * k / max(1, samples - 1) if span else begin
                self._scene(at)  # draws the labels, so they count as ink too
                ink.update(self._ink(at, target=target))
            return list(ink)

        first = events[0][4] if events else self.story.duration
        home = choose_spot(
            height,
            area,
            stay(0.0, first),
            cell,
            prefer=(self.width / 2, area[3]),
        )
        stops = [Stop(cue=0.0, x=home[0], y=home[1])]
        for j, (cue, box, tone, until, at) in enumerate(events):
            # it hops away about half a second before the next highlight appears
            leave = (
                events[j + 1][0] - 0.5 if j + 1 < len(events) else self.story.duration
            )
            x, y = choose_spot(
                height,
                area,
                stay(at, max(at, leave), target=box),
                cell,
                target=box,
                previous=(stops[-1].x, stops[-1].y),
            )
            stops.append(Stop(cue, x, y, box, until, tone))
        return Mascot(height, stops, accent=self.theme.accent)
