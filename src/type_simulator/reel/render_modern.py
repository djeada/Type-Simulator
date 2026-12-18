"""Draws the "modern" reel style (``--style modern``) planned by ``story``."""

import logging
import math
import re
from typing import Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFilter

from type_simulator.reel.render import _load_font, _mix, _wrap_words, find_font
from type_simulator.reel.story import (
    COUNT_UNITS,
    SIZE_UNITS,
    TIME_UNITS,
    CodeView,
    Highlight,
    Story,
    ratio_badge,
    split_output,
)
from type_simulator.reel.themes import RGB, Theme

logger = logging.getLogger(__name__)

_NUMBER_RE = re.compile(r"(\d[\d.,]*)")
_EMPHASIS_RE = re.compile(r"\*([^*\s](?:[^*]*[^*\s])?)\*")


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def _ease(x: float) -> float:
    return 1 - (1 - _clamp(x)) ** 3


def _pop(x: float) -> float:
    """0 -> 1 with a small overshoot."""
    x = _clamp(x) - 1
    return 1 + 2.4 * x**3 + 1.4 * x**2


def _paste(img, sprite, cx: float, cy: float, scale=1.0, alpha=1.0) -> None:
    """Put an RGBA sprite on `img`, centred on (cx, cy)."""
    if scale <= 0.02 or alpha <= 0.01:
        return
    if abs(scale - 1) > 0.002:
        size = (max(1, int(sprite.width * scale)), max(1, int(sprite.height * scale)))
        sprite = sprite.resize(size, Image.Resampling.LANCZOS)
    mask = sprite.getchannel("A")
    if alpha < 1:
        mask = mask.point(lambda v: int(v * alpha))
    img.paste(sprite, (int(cx - sprite.width / 2), int(cy - sprite.height / 2)), mask)


class ModernRenderer:
    def __init__(
        self,
        theme: Theme,
        size: Tuple[int, int],
        story: Story,
        view: CodeView,
        colors: Sequence[Optional[RGB]],
        filename: str,
        highlights: Sequence[Highlight] = (),
        command: Optional[str] = None,
        output: Sequence[str] = (),
        title: Optional[str] = None,
        footer: Optional[str] = None,
        choices: Sequence[str] = (),
        ask: Optional[str] = None,
        hook: str = "result",
        mono_path: Optional[str] = None,
        mono_bold_path: Optional[str] = None,
    ):
        self.theme, self.story, self.view = theme, story, view
        self.colors, self.filename = colors, filename
        self.highlights = list(highlights)
        self.command, self.ask, self.hook = command, ask, hook
        self.choices = list(choices)
        self.measurements, self.rest = split_output(output)
        self.badge = ratio_badge(self.measurements)
        self.W, self.H = size
        self.s = min(self.W / 1080, self.H / 1920)
        self.mono_path = mono_bold_path or mono_path
        self.head_path = find_font("Inter:black") or find_font("sans:bold")
        self.text_path = find_font("Inter:semibold") or find_font("sans:bold")
        self.tones = {"good": theme.ansi[2], "bad": theme.ansi[1], "note": theme.accent}

        self._layout_card()
        self._background = self._build_background()
        self._glow = self._build_glow()
        self._frame_layer = self._build_frame(title, footer)
        self._chips = [self._chip(h.label, self.tones[h.tone]) for h in self.highlights]
        self._first_frame: Optional[Image.Image] = None

    def _px(self, value: float) -> int:
        return int(value * self.s)

    # ------------------------------------------------------------ static parts
    def _layout_card(self) -> None:
        W, H = self.W, self.H
        self.card_x0, self.card_x1 = self._px(40), W - self._px(40)
        self.pad, self.bar_h = self._px(40), self._px(64)
        inner = self.card_x1 - self.card_x0 - 2 * self.pad
        unit = _load_font(self.mono_path, 100).getlength("M") / 100
        longest = max(22, max(len(row) for row in self.view.rows))
        rows = len(self.view.rows)
        by_width = inner / (longest * unit)
        by_height = H * 0.45 / (rows * 1.55)
        self.size = max(10, int(min(self._px(62), by_width, by_height)))
        if self.size < self._px(34):
            logger.warning(
                "Code will be small (%dpx). Use --show-lines to show fewer or "
                "shorter lines.",
                self.size,
            )
        self.font = _load_font(self.mono_path, self.size)
        self.char_w = self.font.getlength("M")
        self.line_h = int(self.size * 1.55)
        height = self.bar_h + 2 * self.pad + rows * self.line_h
        top = max(int(H * 0.225), int(H * 0.45) - height // 2)
        self.card_y0, self.card_y1 = top, top + height
        self.mid = (self.card_y0 + self.card_y1) // 2
        self.code_x = self.card_x0 + self.pad
        self.code_y = self.card_y0 + self.bar_h + self.pad

    def _build_background(self) -> Image.Image:
        th = self.theme
        column = Image.new("RGB", (1, self.H))
        for y in range(self.H):
            column.putpixel((0, y), _mix(th.bg_top, th.bg_bottom, y / self.H))
        return column.resize((self.W, self.H))

    def _build_glow(self) -> Image.Image:
        side = self._px(1500)
        mask = Image.new("L", (200, 200), 0)
        ImageDraw.Draw(mask).ellipse((50, 50, 150, 150), fill=42)
        mask = mask.filter(ImageFilter.GaussianBlur(26)).resize((side, side))
        glow = Image.new("RGBA", (side, side), self.theme.path + (0,))
        glow.putalpha(mask)
        return glow

    def _build_frame(self, title, footer) -> Image.Image:
        """Headline, empty code card and footer as one transparent layer."""
        th = self.theme
        layer = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        box = (self.card_x0, self.card_y0, self.card_x1, self.card_y1)
        radius = self._px(36)
        shadow = Image.new("L", layer.size, 0)
        ImageDraw.Draw(shadow).rounded_rectangle(box, radius=radius, fill=120)
        shadow = shadow.filter(ImageFilter.GaussianBlur(self._px(30)))
        layer.paste((0, 0, 0, 255), (0, self._px(16)), shadow)

        draw = ImageDraw.Draw(layer)
        draw.rounded_rectangle(box, radius=radius, fill=th.window_bg + (255,))
        cy = self.card_y0 + self.bar_h // 2 + self._px(4)
        for i in range(3):
            cx, r = self.card_x0 + self._px(44 + i * 32), self._px(8)
            fill = _mix(th.window_bg, th.fg, 0.22)
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill)
        small = _load_font(self.text_path, self._px(28))
        draw.text(
            (self.card_x1 - self.pad, cy),
            self.filename,
            font=small,
            fill=th.dim,
            anchor="rm",
        )
        if title:
            self._draw_title(draw, title)
        if footer:
            font = _load_font(self.text_path, self._px(36))
            draw.text(
                (self.W // 2, int(self.H * 0.775)),
                footer,
                font=font,
                fill=th.dim,
                anchor="mm",
            )
        return layer

    def _draw_title(self, draw, title: str) -> None:
        """Big headline; *starred* words and words with digits use the accent."""
        marked = _EMPHASIS_RE.sub(
            lambda m: " ".join(f"\x01{w}" for w in m[1].split()), title
        )
        size = self._px(108)
        while True:
            font = _load_font(self.head_path, size)
            plain = marked.replace("\x01", "")
            lines = _wrap_words(plain, font, self.W - self._px(100))
            if len(lines) <= 2 or size <= self._px(52):
                break
            size = int(size * 0.93)
        words = iter(marked.split())
        line_h = int(size * 1.14)
        y = int(self.H * 0.138) - (len(lines) - 1) * line_h // 2
        for line in lines:
            x = (self.W - font.getlength(line)) / 2
            for _ in line.split():
                word = next(words)
                accented = word.startswith("\x01") or any(c.isdigit() for c in word)
                word = word.lstrip("\x01")
                color = self.theme.accent if accented else self.theme.title_fg
                draw.text((x, y), word, font=font, fill=color, anchor="lm")
                x += font.getlength(word + " ")
            y += line_h

    def _chip(self, text: str, color: RGB, size: int = 54) -> Image.Image:
        """A solid rounded label with dark text."""
        font = _load_font(self.head_path, self._px(size))
        max_w = self.W - self._px(200)
        lines = _wrap_words(text, font, max_w)
        width = int(max(font.getlength(line) for line in lines)) + self._px(72)
        line_h = int(self._px(size) * 1.22)
        height = line_h * len(lines) + self._px(36)
        chip = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(chip)
        draw.rounded_rectangle(
            (0, 0, width - 1, height - 1), radius=self._px(28), fill=color + (255,)
        )
        for i, line in enumerate(lines):
            draw.text(
                (width // 2, self._px(18) + line_h * i + line_h // 2),
                line,
                font=font,
                fill=self.theme.bg_bottom,
                anchor="mm",
            )
        return chip

    # ------------------------------------------------------------------ frames
    def frame(self, t: float) -> Image.Image:
        story = self.story
        phase = story.phase_at(t)
        if phase.kind == "outro":
            if self._first_frame is None:
                self._first_frame = self.frame(0.0)
            before = self._compose(story.phases[-2].end - 0.01, story.phases[-2])
            k = _clamp((t - phase.start) / (phase.end - phase.start))
            img = Image.blend(before, self._first_frame, k)
        else:
            img = self._compose(t, phase)
        width = int(self.W * _clamp(t / story.duration))
        if width > 0:
            ImageDraw.Draw(img).rectangle(
                (0, 0, width, max(4, self._px(9))), fill=self.theme.accent
            )
        return img

    def _compose(self, t: float, phase) -> Image.Image:
        img = self._background.copy()
        gx = self.W * (0.5 + 0.3 * math.sin(t * 0.45))
        gy = self.H * (0.45 + 0.16 * math.cos(t * 0.31))
        _paste(img, self._glow, gx, gy)
        img.paste(self._frame_layer, (0, 0), self._frame_layer)

        kind, since = phase.kind, t - phase.start
        left = phase.end - t
        typed = self.story.typed_at(t)
        if kind == "hook":
            self._hook(img, t, since, left, typed)
        elif kind == "type":
            self._code(img, typed, t)
        elif kind == "focus":
            amount = min(_ease(since / 0.3), _ease(left / 0.22))
            self._code(img, typed, t, focus=phase.highlight, amount=amount)
            self._focus_label(img, typed, phase.highlight, since, left)
        elif kind == "run":
            self._code(img, typed, t, dim=0.82 * _ease(since / 0.25))
            length = phase.end - phase.start
            progress = _clamp((since - 0.17 * length) / (0.61 * length))
            chars = int(len(self.command) * progress)
            panel = self._command_panel(self.command[:chars])
            _paste(
                img, panel, self.W / 2, self.mid, scale=0.9 + 0.1 * _pop(since / 0.3)
            )
        elif self.command is None:  # nothing was run: just the question
            self._code(img, typed, t, dim=0.82)
            chip = self._ask_chip()
            _paste(img, chip, self.W / 2, self.mid, scale=_pop(since / 0.35))
        else:
            self._code(img, typed, t, dim=0.95)
            grown = since / 0.9 if kind == "result" else 1.0
            self._result(img, grown, since if kind == "result" else 9.0, kind, since)
        return img

    def _hook(self, img, t, since, left, typed) -> None:
        if self.hook == "result" and self.command is not None:
            # The whole code, faint, behind the answer it is about to produce
            self._code(img, len(self.view.text), t, dim=0.82, cursor=False)
            away = 1 - _ease(left / 0.25)
            panel = self._result_panel(1.0, True)
            _paste(
                img,
                panel,
                self.W / 2,
                self._panel_y(panel) - self._px(120) * away,
                alpha=1 - away,
            )
            return
        self._code(img, typed, t)
        if not self.choices:
            return
        gap, size = self._px(36), 72
        chips = [self._chip(c, self.theme.accent, size) for c in self.choices]
        while sum(c.width + gap for c in chips) > self.W - self._px(80) and size > 28:
            size -= 4
            chips = [self._chip(c, self.theme.accent, size) for c in self.choices]
        x = (self.W - sum(c.width for c in chips) - gap * (len(chips) - 1)) / 2
        y = self._choices_y(typed)
        out = _ease(left / 0.2)
        for i, chip in enumerate(chips):
            # already there on the first frame, then they take turns to pulse
            beat = _clamp(since * 1.6 - i)
            pulse = 1 + 0.09 * math.sin(math.pi * beat)
            _paste(img, chip, x + chip.width / 2, y, scale=pulse, alpha=out)
            x += chip.width + gap

    def _choices_y(self, typed: int) -> float:
        used = self.view.text[:typed].count("\n") + 1 if typed else 0
        free = len(self.view.rows) - used
        if free * self.line_h >= self._px(200):
            return self.code_y + (used + free / 2) * self.line_h
        return min(self.card_y1 + self._px(110), int(self.H * 0.72))

    def _code(self, img, typed, t, focus=-1, amount=0.0, dim=0.0, cursor=True) -> None:
        th, view = self.theme, self.view
        draw = ImageDraw.Draw(img, "RGBA")
        shown = view.text[:typed].split("\n")
        current = len(shown) - 1
        focused = view.rows_of(self.highlights[focus]) if focus >= 0 else []
        x0, x1 = self.card_x0 + self._px(14), self.card_x1 - self._px(14)

        if focused:
            h = self.highlights[focus]
            tone = self.tones[h.tone]
            top = self.code_y + focused[0] * self.line_h - self._px(8)
            bottom = self.code_y + (focused[-1] + 1) * self.line_h + self._px(8)
            grow = int(self._px(26) * (1 - amount))
            draw.rounded_rectangle(
                (x0 - grow, top - grow, x1 + grow, bottom + grow),
                radius=self._px(20),
                fill=tone + (int(48 * amount),),
                outline=tone + (int(255 * amount),),
                width=max(2, self._px(5)),
            )
            for row in focused:
                at = view.rows[row].find(h.token) if h.token else -1
                if at >= 0:
                    y = self.code_y + row * self.line_h
                    draw.rounded_rectangle(
                        (
                            self.code_x + at * self.char_w - self._px(6),
                            y + self._px(3),
                            self.code_x
                            + (at + len(h.token)) * self.char_w
                            + self._px(6),
                            y + self.line_h - self._px(3),
                        ),
                        radius=self._px(10),
                        fill=tone + (int(125 * amount),),
                    )

        # Lines already explained keep a small mark in their colour
        for p in self.story.phases:
            if p.kind == "focus" and p.end <= t and p.highlight != focus:
                rows = view.rows_of(self.highlights[p.highlight])
                top = self.code_y + rows[0] * self.line_h + self._px(6)
                bottom = self.code_y + (rows[-1] + 1) * self.line_h - self._px(6)
                draw.rounded_rectangle(
                    (x0, top, x0 + self._px(9), bottom),
                    radius=self._px(4),
                    fill=self.tones[self.highlights[p.highlight].tone]
                    + (int(255 * (1 - max(dim, amount))),),
                )

        typing = cursor and focus < 0 and not dim and typed < len(view.text)
        for row, text in enumerate(shown):
            y = self.code_y + row * self.line_h
            if typing and row == current:
                draw.rectangle(
                    (self.card_x0, y, self.card_x1, y + self.line_h),
                    fill=th.fg + (16,),
                )
            fade = dim if row in focused else max(dim, 0.76 * amount)
            col = 0
            while col < len(text):
                at = view.offsets[row] + col
                color = self.colors[at]
                end = col + 1
                while end < len(text) and self.colors[view.offsets[row] + end] == color:
                    end += 1
                draw.text(
                    (self.code_x + col * self.char_w, y + self.line_h / 2),
                    text[col:end],
                    font=self.font,
                    fill=_mix(th.window_bg, color or th.fg, 1 - fade),
                    anchor="lm",
                )
                col = end
        if typing:
            x = self.code_x + len(shown[current]) * self.char_w
            y = self.code_y + current * self.line_h
            gap = (self.line_h - self.size) // 2
            draw.rectangle(
                (x, y + gap, x + self.char_w * 0.55, y + self.line_h - gap),
                fill=th.accent,
            )

    def _focus_label(
        self, img, typed: int, focus: int, since: float, left: float
    ) -> None:
        rows = self.view.rows_of(self.highlights[focus])
        chip = self._chips[focus]
        # Under the lines; a line or two of code after them is cleared as well
        last = self.view.text[:typed].count("\n")
        under = last if last - rows[-1] <= 2 else rows[-1]
        below = self.code_y + (under + 1) * self.line_h + self._px(34)
        if below + chip.height > self.H * 0.75:
            below = self.code_y + rows[0] * self.line_h - self._px(34) - chip.height
        _paste(
            img,
            chip,
            self.W / 2,
            below + chip.height / 2,
            scale=_pop((since - 0.12) / 0.3),
            alpha=_ease(left / 0.2),
        )

    # ------------------------------------------------------------------ panels
    def _panel(self, height: int) -> Tuple[Image.Image, ImageDraw.ImageDraw]:
        width = self.card_x1 - self.card_x0 - self._px(16)
        panel = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(panel)
        draw.rounded_rectangle(
            (0, 0, width - 1, height - 1),
            radius=self._px(34),
            fill=_mix(self.theme.bg_bottom, (0, 0, 0), 0.3) + (252,),
            outline=_mix(self.theme.window_bg, self.theme.fg, 0.2) + (255,),
            width=max(1, self._px(3)),
        )
        return panel, draw

    def _fit(self, path, text: str, width: float, largest: int):
        size = largest
        font = _load_font(path, size)
        while size > 12 and font.getlength(text) > width:
            size = int(size * 0.93)
            font = _load_font(path, size)
        return font

    def _prompt_line(self, draw, command: str, width: int, y: int) -> None:
        pad = self._px(44)
        font = self._fit(
            self.mono_path, f"$ {self.command}_", width - 2 * pad, self._px(40)
        )
        draw.text((pad, y), "$ ", font=font, fill=self.theme.accent, anchor="lm")
        x = pad + font.getlength("$ ")
        draw.text((x, y), command, font=font, fill=self.theme.fg, anchor="lm")
        x += font.getlength(command)
        if command != self.command:
            draw.rectangle(
                (x, y - font.size / 2, x + font.size * 0.3, y + font.size / 2),
                fill=self.theme.accent,
            )

    def _command_panel(self, typed: str) -> Image.Image:
        panel, draw = self._panel(self._px(130))
        self._prompt_line(draw, typed, panel.width, panel.height // 2)
        return panel

    def _result_panel(self, grown: float, show_badge: bool) -> Image.Image:
        if self.measurements:
            return self._bars(grown, show_badge)
        th = self.theme
        lines = self.rest[-8:] or ["(no output)"]
        longest = max(lines, key=len)
        width = self.card_x1 - self.card_x0 - self._px(16) - self._px(88)
        font = self._fit(self.mono_path, longest, width, self._px(92))
        line_h = int(font.size * 1.45)
        panel, draw = self._panel(self._px(150) + line_h * len(lines))
        self._prompt_line(draw, self.command, panel.width, self._px(60))
        y = self._px(120) + line_h // 2
        for line in lines:
            x = self._px(44)
            for i, part in enumerate(_NUMBER_RE.split(line)):
                if part:
                    fill = th.accent if i % 2 else th.fg
                    draw.text((x, y), part, font=font, fill=fill, anchor="lm")
                    x += font.getlength(part)
            y += line_h
        return panel

    def _bars(self, grown: float, show_badge: bool) -> Image.Image:
        th, items = self.theme, self.measurements
        high = max(m.value for m in items) or 1.0
        low = min(m.value for m in items)
        unit = items[0].unit
        ranked = unit in TIME_UNITS | SIZE_UNITS | COUNT_UNITS and high > low
        row_h = self._px(196 if len(items) < 4 else 164)
        badge_h = self._px(180) if self.badge else 0
        panel, draw = self._panel(self._px(130) + row_h * len(items) + badge_h)
        pad = self._px(44)
        full = panel.width - 2 * pad
        self._prompt_line(draw, self.command, panel.width, self._px(60))
        label_font = _load_font(self.head_path, self._px(60))
        value_font = _load_font(self.head_path, self._px(96))
        y = self._px(120)
        for m in items:
            color = th.accent
            if ranked and m.value == high:
                color = self.tones["bad"]
            elif ranked and m.value == low:
                color = self.tones["good"]
            k = _ease(grown)
            # only timings count up: a half-counted size or total looks wrong
            if k >= 1 or unit not in TIME_UNITS:
                number = m.text
            else:
                decimals = len(m.text.partition(".")[2])
                number = f"{m.value * k:.{decimals}f}"
            base = y + self._px(104)
            draw.text((pad, base), m.label, font=label_font, fill=th.fg, anchor="ls")
            draw.text(
                (panel.width - pad, base),
                f"{number} {m.unit}".strip(),
                font=value_font,
                fill=color,
                anchor="rs",
            )
            top, thick = y + self._px(128), self._px(38)
            draw.rounded_rectangle(
                (pad, top, pad + full, top + thick),
                radius=thick // 2,
                fill=_mix(th.window_bg, th.fg, 0.08),
            )
            length = max(thick, int(full * m.value / high * k))
            draw.rounded_rectangle(
                (pad, top, pad + length, top + thick), radius=thick // 2, fill=color
            )
            y += row_h
        if self.badge and show_badge:
            font = self._fit(self.head_path, self.badge, full, self._px(130))
            draw.text(
                (panel.width // 2, y + badge_h // 2),
                self.badge,
                font=font,
                fill=self.tones["bad"],
                anchor="mm",
            )
        return panel

    def _ask_chip(self) -> Optional[Image.Image]:
        return self._chip(self.ask, self.theme.accent, 56) if self.ask else None

    def _panel_y(self, panel: Image.Image) -> float:
        """Centre over the code, moved up if the question wouldn't fit below."""
        chip = self._ask_chip()
        y = max(self.mid, self.card_y0 + panel.height / 2)
        if chip is not None:
            limit = self.H * 0.75 - chip.height - self._px(40) - panel.height / 2
            y = min(y, limit)
        return y

    def _result(self, img, grown: float, age: float, kind: str, since: float) -> None:
        panel = self._result_panel(grown, age >= 0.9)
        y = self._panel_y(panel)
        scale = 0.88 + 0.12 * _pop(since / 0.35) if kind == "result" else 1.0
        _paste(img, panel, self.W / 2, y, scale=scale)
        if kind == "ask":
            chip = self._ask_chip()
            top = y + panel.height / 2 + self._px(40)
            bob = 1 + 0.035 * math.sin(since * 6)
            _paste(
                img,
                chip,
                self.W / 2,
                top + chip.height / 2,
                scale=_pop(since / 0.35) * bob,
            )
