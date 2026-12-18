"""
Storyboard of the "modern" reel style: what is on screen when.

The classic reel types a whole file, saves it and runs it. This one is built to
hold a viewer: an opening that shows what is at stake, only the lines that
matter, a pause to spotlight each important line as soon as it is on screen, the
result, and a question to answer in the comments.

This module is plain logic; ``render_modern`` draws it.
"""

import random
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

TONES = ("good", "bad", "note")
HOOKS = ("result", "code")

TIME_UNITS = {"ns", "us", "µs", "ms", "s"}
SIZE_UNITS = {"B", "KB", "MB", "GB", "byte", "bytes"}
COUNT_UNITS = {"allocation", "allocations", "block", "blocks", "copy", "copies"}
_SINGULAR = {"allocation": "allocations", "block": "blocks", "copy": "copies"}
RUN_SECONDS = 1.15  # typing the command
OUTRO_SECONDS = 0.35  # fading back into the first frame
# With cues: a step stays long enough to be read, unless the gap forces less
MIN_HOLD = 1.0
RESULT_HOLD = 2.0
SHORTEST_RUN = 0.6
FASTEST_TYPING = 0.4  # fraction of the normal typing time
_MEASUREMENT_RE = re.compile(
    r"^\s*([^:=]{1,24}?)\s*[:=]\s*(\d[\d,]*(?:\.\d+)?)\s*([A-Za-zµ]*)\s*$"
)


@dataclass(frozen=True)
class Highlight:
    first: int  # 1-based line numbers in the script
    last: int
    tone: str
    label: str
    token: str = ""  # piece of code to mark inside those lines


@dataclass(frozen=True)
class CodeView:
    """The lines shown on screen (dedented), joined into the text being typed."""

    rows: Tuple[str, ...]
    lines: Tuple[int, ...]  # script line number of each row; 0 for a separator
    offsets: Tuple[int, ...]  # script offset of each row's first shown character
    first_block: int  # characters in the first range of lines

    @property
    def text(self) -> str:
        return "\n".join(self.rows)

    def rows_of(self, highlight: Highlight) -> List[int]:
        return [
            i
            for i, line in enumerate(self.lines)
            if line and highlight.first <= line <= highlight.last
        ]

    def end_of(self, row: int) -> int:
        """Characters that must be typed for `row` to be complete."""
        return sum(len(r) + 1 for r in self.rows[: row + 1]) - 1


@dataclass(frozen=True)
class Measurement:
    label: str
    value: float
    text: str  # the number exactly as printed
    unit: str


@dataclass(frozen=True)
class Phase:
    kind: str  # hook, type, focus, run, result, ask, outro
    start: float
    end: float
    highlight: int = -1  # focus: which highlight


@dataclass
class Story:
    phases: List[Phase] = field(default_factory=list)
    typing: List[Tuple[float, int]] = field(default_factory=list)  # (time, chars)
    sounds: List[Tuple[float, str]] = field(default_factory=list)
    duration: float = 0.0

    def phase_at(self, t: float) -> Phase:
        for phase in self.phases:
            if t < phase.end:
                return phase
        return self.phases[-1]

    def typed_at(self, t: float) -> int:
        typed = 0
        for when, chars in self.typing:
            if when > t:
                break
            typed = chars
        return typed


def parse_ranges(spec: str, total: int) -> List[Tuple[int, int]]:
    """'3-7,9' -> [(3, 7), (9, 9)], checked against a script of `total` lines."""
    ranges = []
    for part in spec.split(","):
        match = re.fullmatch(r"\s*(\d+)(?:\s*-\s*(\d+))?\s*", part)
        if not match:
            raise ValueError(f"Invalid line range '{part}', expected N or N-M")
        first, last = int(match[1]), int(match[2] or match[1])
        if not 1 <= first <= last <= total:
            raise ValueError(f"Lines '{part.strip()}' are outside 1-{total}")
        ranges.append((first, last))
    return ranges


def parse_highlight(spec: str, total: int) -> Highlight:
    """'LINES|tone|label' or 'LINES|tone|label|token'."""
    parts = spec.split("|", 3)
    if len(parts) < 3 or parts[1] not in TONES or not parts[2].strip():
        raise ValueError(
            f"Invalid highlight '{spec}', expected LINES|{'/'.join(TONES)}|label[|code]"
        )
    ranges = parse_ranges(parts[0], total)
    if len(ranges) != 1:
        raise ValueError(f"Highlight '{spec}' takes one line or one range")
    token = parts[3] if len(parts) == 4 else ""
    return Highlight(*ranges[0], parts[1], parts[2].strip(), token)


def code_view(script: str, show_lines: Optional[str] = None) -> CodeView:
    source = script.split("\n")
    ranges = parse_ranges(show_lines or f"1-{len(source)}", len(source))
    starts = [0]
    for line in source:
        starts.append(starts[-1] + len(line) + 1)
    picked = [source[i - 1] for a, b in ranges for i in range(a, b + 1)]
    indent = min(
        (len(line) - len(line.lstrip(" ")) for line in picked if line.strip()),
        default=0,
    )
    rows: List[str] = []
    lines: List[int] = []
    offsets: List[int] = []
    first_block = 0
    for n, (a, b) in enumerate(ranges):
        if n and rows[-1]:
            rows.append(""), lines.append(0), offsets.append(0)
        for i in range(a, b + 1):
            rows.append(source[i - 1][indent:])
            lines.append(i)
            offsets.append(starts[i - 1] + indent)
        if n == 0:
            first_block = len("\n".join(rows))
    return CodeView(tuple(rows), tuple(lines), tuple(offsets), first_block)


def split_output(lines: Sequence[str]) -> Tuple[List[Measurement], List[str]]:
    """
    Separate comparable results ('vector: 108 ms') from the other output lines.

    They count as comparable when two to four lines share one unit.
    """
    found, rest = [], []
    for line in lines:
        match = _MEASUREMENT_RE.match(line)
        if match:
            value = float(match[2].replace(",", ""))
            found.append(Measurement(match[1], value, match[2], match[3]))
        elif line.strip():
            rest.append(line)
    if (
        2 <= len(found) <= 4
        and len({_SINGULAR.get(m.unit, m.unit) for m in found}) == 1
    ):
        return found, rest
    return [], [line for line in lines if line.strip()]


def ratio_badge(measurements: Sequence[Measurement]) -> Optional[str]:
    """'31× slower' (times), '1.5× bigger' (sizes), '21× more' (counts)."""
    if not measurements:
        return None
    unit = measurements[0].unit
    if unit in TIME_UNITS:
        word = "slower"
    elif unit in SIZE_UNITS:
        word = "bigger"
    else:
        word = "more" if unit in COUNT_UNITS else None
    low = min(m.value for m in measurements)
    if word is None or low <= 0:
        return None
    ratio = max(m.value for m in measurements) / low
    if ratio < 1.2:
        return None
    text = str(int(ratio)) if ratio >= 10 else f"{int(ratio * 10) / 10:g}"
    return f"{text}× {word}"


def _typing(text: str, typed: int, target: int, rng: random.Random):
    """
    Key presses that take the editor from `typed` to `target` characters.

    Returns (progress, sounds, seconds); the times count from the start.
    """
    progress: List[Tuple[float, int]] = []
    sounds: List[Tuple[float, str]] = []
    clock = 0.15
    while typed < target:
        ch = text[typed]
        typed += 1
        if ch == "\n":  # the editor indents by itself
            while typed < target and text[typed] == " ":
                typed += 1
            sounds.append((clock, "enter"))
            clock += 0.12
        else:
            sounds.append((clock, "space" if ch == " " else "key"))
            clock += 0.034 + rng.uniform(-0.012, 0.012)
        progress.append((clock, typed))
    return progress, sounds, clock + 0.25


def _command_sounds(command: str, start: float, seconds: float):
    for k, ch in enumerate(command):
        yield start + seconds * (0.17 + 0.61 * k / len(command)), (
            "space" if ch == " " else "key"
        )
    yield start + seconds * 0.87, "enter"


def _reading_time(label: str) -> float:
    return max(2.2, 1.2 + 0.055 * len(label))


def _follow_cues(
    story: Story,
    text: str,
    ends: Sequence[int],
    holds: Sequence[float],
    command: Optional[str],
    ask: Optional[str],
    cues: Dict[str, float],
    typed: int,
    rng: random.Random,
) -> Story:
    """
    Start every step at its given time (say, when a narration reaches it).

    Typing is fitted in just before the step that needs it, sped up if the gap
    is short.
    """
    needed = [f"focus{i + 1}" for i in range(len(ends))]
    needed += ["result"] if command is not None else []
    needed += ["ask"] if ask else []
    needed += ["end"]
    if sorted(cues) != sorted(needed):
        raise ValueError(f"This reel needs exactly these cues: {', '.join(needed)}")
    outro = cues["end"] - OUTRO_SECONDS
    marks: List[Tuple[float, str, int]] = [(0.0, "hook", -1)]
    beats = sorted((cues[n], n) for n in needed if n != "end")
    previous, hold = 0.0, MIN_HOLD

    for number, (when, name) in enumerate(beats):
        if not previous + 0.3 <= when < outro:
            raise ValueError(
                f"Cue '{name}' at {when:g}s is too close to its neighbours"
            )
        earliest = previous + MIN_HOLD
        wanted = previous + hold  # the step before has been on long enough
        if name.startswith("focus"):
            i = int(name[5:]) - 1
            if ends[i] > typed:
                progress, sounds, seconds = _typing(text, typed, ends[i], rng)
                if when - earliest < 0.2:
                    raise ValueError(f"No time to type the code before '{name}'")
                # type faster rather than cut short what is on screen
                k = max(FASTEST_TYPING, min(1.0, (when - wanted) / seconds))
                start = max(earliest, when - seconds * k)
                k = (when - start) / seconds
                marks.append((start, "type", -1))
                story.typing += [(start + t * k, n) for t, n in progress]
                story.sounds += [(start + t * k, kind) for t, kind in sounds]
                typed = ends[i]
            marks.append((when, "focus", i))
            story.sounds.append((when, "pop"))
            hold = holds[i]
        elif name == "result":
            start = max(earliest, when - RUN_SECONDS, min(wanted, when - SHORTEST_RUN))
            if when - start < 0.3:
                raise ValueError("Cue 'result' leaves no time to type the command")
            marks.append((start, "run", -1))
            if not any(n.startswith("focus") for _, n in beats[number + 1 :]):
                story.typing.append((start, len(text)))  # anything left over appears
                typed = len(text)
            story.sounds += list(_command_sounds(command, start, when - start))
            marks.append((when, "result", -1))
            story.sounds.append((when, "ding"))
            hold = RESULT_HOLD
        else:
            marks.append((when, "ask", -1))
            story.sounds.append((when, "pop"))
            hold = MIN_HOLD
        previous = when

    marks.append((outro, "outro", -1))
    stops = [start for start, _, _ in marks[1:]] + [cues["end"]]
    story.phases = [Phase(k, a, b, h) for (a, k, h), b in zip(marks, stops)]
    story.duration = cues["end"]
    return story


def plan(
    view: CodeView,
    highlights: Sequence[Highlight],
    command: Optional[str],
    hook: str,
    ask: Optional[str],
    seed: int = 0,
    duration: Optional[float] = None,
    cues: Optional[Dict[str, float]] = None,
) -> Story:
    """
    Order the reel. A highlight plays as soon as its last line is on screen.

    With the "code" hook the first range of lines is already there on the first
    frame; with the "result" hook everything is typed after the result flash.
    `command` is None when nothing is run, which drops the run and result parts.

    `cues` fixes when each step starts: 'focus1', 'focus2'... (highlights in the
    order given), 'result', 'ask' and 'end', in seconds.
    """
    if hook not in HOOKS:
        raise ValueError(f"Unknown hook '{hook}'. Available: {', '.join(HOOKS)}")
    ends = []
    for h in highlights:
        rows = view.rows_of(h)
        if not rows:
            raise ValueError(f"Highlighted lines {h.first}-{h.last} are not shown")
        ends.append(view.end_of(rows[-1]))

    rng = random.Random(seed)
    story = Story()
    text = view.text
    t = 0.0

    def add(kind: str, seconds: float, highlight: int = -1) -> None:
        nonlocal t
        story.phases.append(Phase(kind, t, t + seconds, highlight))
        t += seconds

    if hook == "code" or command is None:
        typed = view.first_block if hook == "code" else 0
        story.typing.append((0.0, typed))
        add("hook", 3.0 if hook == "code" else 1.0)
    else:
        typed = 0
        story.typing.append((0.0, 0))
        add("hook", 1.8)

    if cues is not None:
        if duration:
            raise ValueError("Use either a duration or cues, not both")
        holds = [_reading_time(h.label) for h in highlights]
        return _follow_cues(story, text, ends, holds, command, ask, cues, typed, rng)

    pending = sorted(range(len(highlights)), key=lambda i: ends[i])
    while True:
        while pending and ends[pending[0]] <= typed:
            i = pending.pop(0)
            story.sounds.append((t, "pop"))
            add("focus", _reading_time(highlights[i].label), i)
        target = ends[pending[0]] if pending else len(text)
        if typed >= target:
            break
        progress, sounds, seconds = _typing(text, typed, target, rng)
        story.typing += [(t + when, n) for when, n in progress]
        story.sounds += [(t + when, kind) for when, kind in sounds]
        typed = target
        add("type", seconds)

    if command is not None:
        story.sounds += list(_command_sounds(command, t, RUN_SECONDS))
        add("run", RUN_SECONDS)
        story.sounds.append((t, "ding"))
        add("result", 3.2)
    if ask:
        story.sounds.append((t, "pop"))
        add("ask", 2.8)
    add("outro", OUTRO_SECONDS)
    story.duration = t

    if duration:
        k = duration / t
        story.phases = [
            Phase(p.kind, p.start * k, p.end * k, p.highlight) for p in story.phases
        ]
        story.typing = [(when * k, chars) for when, chars in story.typing]
        story.sounds = [(when * k, kind) for when, kind in story.sounds]
        story.duration = duration
    return story
