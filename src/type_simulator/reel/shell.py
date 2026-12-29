"""
Plan of a shell-session reel (``--style terminal``).

A session file lists commands, one per line. They are really run (in a scratch copy
of the session's folder) and the plan says what is on screen when: the prompt, the
command being typed with fish-style live syntax colours and a grey history
suggestion, the output as it arrives, and the highlights and question on top.

This module is pure logic; ``render_shell`` draws it.
"""

import logging
import json
import os
import random
import re
import shlex
import shutil
import tempfile
from dataclasses import dataclass, field
from itertools import groupby
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple, Union

from type_simulator.reel.runner import run_script
from type_simulator.reel.syntax import colorize, is_source_file
from type_simulator.reel.terminal import TerminalBuffer
from type_simulator.reel.themes import RGB, Theme

logger = logging.getLogger(__name__)

TONES = ("good", "bad", "note")

# A run of text: (text, color, bold, underline); the color is always resolved
Run = Tuple[str, RGB, bool, bool]
# One logical screen line: the step it belongs to and its runs
Row = Tuple[int, Tuple[Run, ...]]

BUILTINS = frozenset(
    "cd echo time export exit set source alias type true false test pwd printf "
    "ulimit unset read wait kill history clear command builtin exec eval umask".split()
)
# Words that are followed by the command they run
PREFIX_COMMANDS = frozenset({"time", "sudo", "nohup", "exec", "command", "builtin"})
_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_]\w*=")
_TOKEN_RE = re.compile(
    r"""(?P<space>\s+)
       |(?P<comment>\#.*)
       |(?P<redirect>\d*(?:>>?|<)(?:&\d+)?)
       |(?P<op>&&|\|\||\|&|\||;|&)
       |(?P<quote>"(?:\\.|[^"\\])*(?:"|$)|'[^']*(?:'|$))
       |(?P<word>(?:\\.|[^\s;&|<>"'])+)
    """,
    re.X,
)

MIN_HOLD = 0.7  # reading pause between a finished command and the next one
FIRST_HOLD = 0.8  # how long the opening screen stays before typing starts
ENTER_PAUSE = 0.25  # a beat between the last key and Enter
LINE_DELAY = 0.03  # output arrives line by line, not all at once
SETTLE = 0.15
FASTEST_TYPING = 0.3  # typing is never sped up beyond this fraction
CUE_MARGIN = 0.15
END_HOLD = 2.2
WRITE = "@write "  # session line: the file is typed on screen, not run
WRITE_SPEED = 0.6  # code is typed faster than commands


@dataclass(frozen=True)
class ShellColors:
    fg: RGB
    prompt: RGB
    command: RGB
    error: RGB
    param: RGB
    quote: RGB
    operator: RGB
    end: RGB
    comment: RGB
    ghost: RGB


def shell_colors(theme: Theme) -> ShellColors:
    """fish's default colours, mapped onto the theme's palette."""
    a = theme.ansi
    return ShellColors(
        fg=theme.fg,
        prompt=theme.accent,
        command=a[12],
        error=a[9],
        param=a[6],
        quote=a[3],
        operator=a[14],
        end=a[2],
        comment=a[8],
        ghost=theme.dim,
    )


def fish_prompt(theme: Theme, cwd: str = "~") -> Tuple[Run, ...]:
    """fish's user@host, working directory and prompt marker."""
    user, sep, host = theme.prompt.partition("@")
    return (
        (user, theme.ansi[10], True, False),
        (f"{sep}{host} ", theme.fg, False, False),
        (cwd, theme.path, True, False),
        ("> ", theme.fg, False, False),
    )


# --------------------------------------------------------------------------- #
# Syntax colouring of the command line
# --------------------------------------------------------------------------- #
def is_command(word: str) -> bool:
    if word in BUILTINS or word.startswith("./"):
        # './prog' may be built earlier in the same line, as in 'g++ x.cpp && ./a.out'
        return True
    if "/" in word:
        path = os.path.expanduser(word)
        return os.path.isfile(path) and os.access(path, os.X_OK)
    return shutil.which(word) is not None


def tokenize(
    command: str,
    command_ok: Callable[[str], bool] = is_command,
    exists: Callable[[str], bool] = lambda word: False,
) -> List[Tuple[str, str]]:
    """
    Split a command line into (text, kind) pieces that add up to the original.
    Kinds: space, command, error, option, param, path, quote, operator, end, comment.
    """
    out: List[Tuple[str, str]] = []
    expect_command = True
    pos = 0
    while pos < len(command):
        m = _TOKEN_RE.match(command, pos)
        if not m:
            out.append((command[pos], "param"))
            pos += 1
            continue
        text, group = m.group(), m.lastgroup
        pos = m.end()
        if group in ("space", "comment", "operator", "quote"):
            out.append((text, "space" if group == "space" else group))
            if group == "quote":
                expect_command = False
        elif group == "redirect":
            out.append((text, "operator"))
        elif group == "op":
            out.append((text, "end" if text in ("&&", "||", ";", "&") else "operator"))
            expect_command = True
        elif expect_command and _ENV_ASSIGN_RE.match(text):
            out.append((text, "param"))
        elif expect_command:
            out.append((text, "command" if command_ok(text) else "error"))
            expect_command = text in PREFIX_COMMANDS
        elif text.startswith("-") and len(text) > 1:
            out.append((text, "option"))
        else:
            out.append((text, "path" if exists(text) else "param"))
    return out


def command_runs(
    command: str,
    colors: ShellColors,
    exists: Callable[[str], bool] = lambda word: False,
) -> Tuple[Run, ...]:
    palette = {
        "command": colors.command,
        "error": colors.error,
        "option": colors.param,
        "param": colors.param,
        "path": colors.param,
        "quote": colors.quote,
        "operator": colors.operator,
        "end": colors.end,
        "comment": colors.comment,
        "space": colors.fg,
    }
    return tuple(
        (text, palette[kind], False, kind == "path")
        for text, kind in tokenize(command, exists=exists)
    )


def ghost_for(typed: str, history: Sequence[str]) -> str:
    """What fish would suggest after `typed`: the rest of the latest matching command."""
    if typed:
        for old in reversed(history):
            if old.startswith(typed) and len(old) > len(typed):
                return old[len(typed) :]
    return ""


# --------------------------------------------------------------------------- #
# Session, highlights
# --------------------------------------------------------------------------- #
def session_commands(text: str) -> List[str]:
    """Commands of a session file: one per line, blank lines and '#' lines skipped."""
    lines = (line.strip() for line in text.replace("\r\n", "\n").split("\n"))
    return [line for line in lines if line and not line.startswith("#")]


@dataclass(frozen=True)
class ShellHighlight:
    step: int  # 0-based command index; -1 = the last command
    pattern: str  # regex; group 1, if any, is the part to highlight
    tone: str
    label: str = ""


def parse_shell_highlight(spec: str) -> ShellHighlight:
    """'STEP:REGEX|good/bad/note|label' (STEP is 1-based, default: the last command)."""
    parts = spec.rsplit("|", 2)
    if len(parts) < 2:
        raise ValueError(f"Highlight '{spec}': expected 'STEP:REGEX|tone|label'")
    head, tone = parts[0], parts[1].strip()
    label = parts[2].strip() if len(parts) == 3 else ""
    if tone not in TONES:
        raise ValueError(f"Highlight '{spec}': tone must be one of {', '.join(TONES)}")
    m = re.match(r"^(\d+):(.+)$", head, re.S)
    step, pattern = -1, head
    if m:
        if int(m.group(1)) < 1:
            raise ValueError(f"Highlight '{spec}': steps are numbered from 1")
        step, pattern = int(m.group(1)) - 1, m.group(2)
    try:
        re.compile(pattern)
    except re.error as exc:
        raise ValueError(f"Highlight '{spec}': bad pattern ({exc})") from None
    return ShellHighlight(step, pattern, tone, label)


# --------------------------------------------------------------------------- #
# Running the session
# --------------------------------------------------------------------------- #
@dataclass
class StepRun:
    command: str
    files: frozenset  # file names present when the command was typed
    chunks: List[Tuple[float, str]] = field(default_factory=list)
    exit_code: Optional[int] = None

    def exists(self, word: str) -> bool:
        return word in self.files


SANITIZER_VARS = (
    "ASAN_OPTIONS",
    "UBSAN_OPTIONS",
    "LSAN_OPTIONS",
    "TSAN_OPTIONS",
    "MSAN_OPTIONS",
)


def session_env(cwd: Path) -> Dict[str, str]:
    """
    Environment of the session's commands: English messages and decimal points whatever
    the user's locale, and sanitizer reports that name files like the compiler does
    (`main.cpp:7`) and not by the path of the scratch folder.
    """
    env = {"LC_ALL": "C.UTF-8", "LANG": "C.UTF-8"}
    strip = f"strip_path_prefix={cwd}/"
    for name in SANITIZER_VARS:
        old = os.environ.get(name)
        env[name] = f"{strip}:{old}" if old else strip
    return env


def run_session(
    commands: Sequence[str],
    source_dir: Optional[Path],
    cols: int,
    rows: int,
    timeout: float = 30.0,
) -> List[StepRun]:
    """
    Really run the commands one after another, as in one shell session. They run in a
    scratch copy of the top-level files of `source_dir`, so the user's folder stays
    clean; output is captured through a pseudo-terminal, so tools print their colors.
    """
    steps: List[StepRun] = []
    with tempfile.TemporaryDirectory(prefix="reel-shell-") as tmp:
        cwd = Path(tmp)
        if source_dir is not None:
            for item in Path(source_dir).iterdir():
                if item.is_file() and item.stat().st_size < 20_000_000:
                    shutil.copy2(item, cwd / item.name)
        for command in commands:
            step = StepRun(command, frozenset(os.listdir(cwd)))
            if command.startswith(WRITE):
                # the file was copied with the folder; only its text is needed
                source = cwd / command[len(WRITE) :].strip()
                if not source.is_file():
                    raise FileNotFoundError(
                        f"{command}: no such file next to the session"
                    )
                text = source.read_text(encoding="utf-8").expandtabs(4).rstrip("\n")
                step.chunks, step.exit_code = [(0.0, text)], 0
                steps.append(step)
                continue
            result = run_script(
                command,
                cwd,
                timeout,
                cols,
                rows,
                extra_env=session_env(cwd),
                use_pty=True,
            )
            step.chunks, step.exit_code = result.chunks, result.exit_code
            if result.timed_out:
                logger.warning("'%s' was stopped after %ss", command, timeout)
            steps.append(step)
    return steps


def save_session(path: Path, steps: Sequence[StepRun], cols: int, rows: int) -> None:
    data = {
        "cols": cols,
        "rows": rows,
        "steps": [
            {
                "command": s.command,
                "files": sorted(s.files),
                "chunks": [[t, text] for t, text in s.chunks],
                "exit_code": s.exit_code,
            }
            for s in steps
        ],
    }
    Path(path).write_text(json.dumps(data, indent=1), encoding="utf-8")


def load_session(
    path: Path, commands: Sequence[str], cols: int, rows: int
) -> Optional[List[StepRun]]:
    """The saved run of exactly these commands at this screen size, or None."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        steps = [
            StepRun(
                s["command"],
                frozenset(s["files"]),
                [(float(t), text) for t, text in s["chunks"]],
                s["exit_code"],
            )
            for s in data["steps"]
        ]
        same = (data["cols"], data["rows"]) == (cols, rows)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return steps if same and [s.command for s in steps] == list(commands) else None


def run_session_cached(
    commands: Sequence[str],
    source_dir: Optional[Path],
    cols: int,
    rows: int,
    timeout: float = 30.0,
    cache: Optional[Path] = None,
) -> List[StepRun]:
    """
    `run_session`, but with `cache` the output of the first run is kept in that file
    and shown again on later renders (while the commands and screen size stay the
    same), so a rebuilt video shows the same timings and numbers. Delete the file to
    run the commands again.
    """
    if cache is not None:
        steps = load_session(cache, commands, cols, rows)
        if steps is not None:
            logger.info("Using the output saved in %s", cache)
            return steps
    steps = run_session(commands, source_dir, cols, rows, timeout)
    if cache is not None:
        save_session(cache, steps, cols, rows)
        logger.info("Saved the output of the commands in %s", cache)
    return steps


# --------------------------------------------------------------------------- #
# The plan
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class ShellFrame:
    lines: Tuple[Row, ...]
    cursor: Optional[int] = None  # character offset on the last line; None = hidden


@dataclass
class ShellStory:
    keyframes: List[Tuple[float, ShellFrame]] = field(default_factory=list)
    sounds: List[Tuple[float, str]] = field(default_factory=list)
    duration: float = 0.0
    step_start: List[float] = field(default_factory=list)  # when typing began
    step_end: List[float] = field(default_factory=list)  # when the output was done
    highlight_at: List[float] = field(default_factory=list)
    ask_at: Optional[float] = None


def _listing_filename(command: str) -> Optional[str]:
    """Recognize simple, single-file listings without evaluating any shell code."""
    if any(c in command for c in "|&;<>$`*?"):
        return None
    try:
        words = shlex.split(command, comments=True)
    except ValueError:
        return None
    if len(words) < 2 or Path(words[0]).name not in ("cat", "head", "tail"):
        return None
    # Allow flags and counts such as `head -n 10`, but not a second file.
    counts = ("-n", "-c", "--lines", "--bytes")
    for previous, word in zip(words, words[1:-1]):
        if word.startswith("-") or (previous in counts and word.lstrip("+").isdigit()):
            continue
        return None
    return words[-1] if is_source_file(words[-1]) else None


def _output_writer(
    buf: TerminalBuffer, step: StepRun, theme: Optional[Theme], language: str
) -> Callable[[str], None]:
    """Lex a listing once, then reveal those colors at the original chunk times."""
    if not theme or not step.chunks or language == "none":
        return buf.feed
    filename = _listing_filename(step.command) if language == "auto" else ""
    if filename is None or (language == "auto" and step.exit_code):
        return buf.feed

    source = "".join(text for _, text in step.chunks).replace("\r\n", "\n")
    # Leave ANSI colors, redraws and other terminal controls to the emulator.
    if re.search(r"[\x00-\x08\x0b-\x1f]", source):
        return buf.feed
    colors = iter(colorize(source, filename, theme, language))

    def write(data: str) -> None:
        # Preserve tab stops, even for tabs inside a highlighted string.
        chars = zip(data.replace("\r", ""), colors)
        for color, group in groupby(chars, lambda p: None if p[0] == "\t" else p[1]):
            text = "".join(ch for ch, _ in group)
            if color is None:
                buf.feed(text)
            else:
                buf.write(text, color)

    return write


def _output_rows(buf: TerminalBuffer, step: int, colors: ShellColors) -> List[Row]:
    """The output so far; trailing blank lines are the cursor's, not the program's."""
    lines = [list(line) for line in buf.lines]
    while lines and not "".join(r[0] for r in lines[-1]).strip():
        lines.pop()
    return [
        (
            step,
            tuple(
                (text, color or colors.fg, bold, False) for text, color, bold in line
            ),
        )
        for line in lines
    ]


def _simulated_wait(chunks: Sequence[Tuple[float, str]], max_wait: float) -> float:
    prev, total = 0.0, 0.0
    for real_t, text in chunks:
        total += min(max(0.0, real_t - prev), max_wait) + LINE_DELAY * text.count("\n")
        prev = real_t
    return total + SETTLE


def plan_shell(
    steps: Sequence[StepRun],
    colors: ShellColors,
    ansi: List[RGB],
    prompt: Union[str, Tuple[Run, ...]],
    highlights: Sequence[ShellHighlight] = (),
    ask: Optional[str] = None,
    seed: int = 0,
    cues: Optional[Dict[str, float]] = None,
    preroll: int = 0,
    speed: float = 0.055,
    max_wait: float = 4.0,
    theme: Optional[Theme] = None,
    language: str = "auto",
) -> ShellStory:
    """
    Timeline of the session. The first `preroll` commands are already on screen at the
    start (open on the result); the rest are typed and run. Cue names: cmd1.. (typing
    of that command starts), hl1.. (highlight appears), ask, end.
    With a theme, auto-color source listings or use `language` for all plain output.
    """
    cues = dict(cues or {})
    language = language.lower()
    rng = random.Random(seed)
    story = ShellStory()
    if isinstance(prompt, str):
        prefix = failed = ((prompt, colors.prompt, False, False),)
    elif prompt:
        # A nonzero exit changes only the next prompt's marker.
        prefix = prompt
        marker, _, bold, underline = prefix[-1]
        failed = prefix[:-1] + ((marker, colors.error, bold, underline),)
    else:
        prefix = failed = ()
    prompt_width = sum(len(run[0]) for run in prefix)
    t = 0.0
    done: List[Row] = []
    history: List[str] = []
    cue_times = sorted(cues.values())

    def emit(rows: Sequence[Row], cursor: Optional[int]) -> None:
        story.keyframes.append((t, ShellFrame(tuple(rows), cursor)))

    def prompt_row(step: int, runs: Tuple[Run, ...] = ()) -> Row:
        head = failed if step and steps[step - 1].exit_code else prefix
        return (step, head + runs)

    def shown(step: StepRun) -> str:
        """The command line as the viewer sees it."""
        if step.command.startswith(WRITE):
            return "cat > " + step.command[len(WRITE) :].strip()
        return step.command

    def finished_rows(i: int, buf: TerminalBuffer) -> List[Row]:
        runs = command_runs(shown(steps[i]), colors, steps[i].exists)
        return [prompt_row(i, runs)] + _output_rows(buf, i, colors)

    def code_rows(i: int, source: str, palette: Sequence[RGB], end: int) -> List[Row]:
        """The first `end` characters of a file being typed, one row per line."""
        rows: List[Row] = []
        pos = 0
        for line in source[:end].split("\n"):
            chars = zip(line, palette[pos : pos + len(line)])
            runs = tuple(
                ("".join(c for c, _ in group), color, False, False)
                for color, group in groupby(chars, lambda p: p[1])
            )
            rows.append((i, runs))
            pos += len(line) + 1
        return rows

    for i, step in enumerate(steps):
        buf = TerminalBuffer(ansi, tab_width=8)  # tab stops of a real terminal
        write_output = _output_writer(buf, step, theme, language)
        command = shown(step)
        writing = step.command.startswith(WRITE)
        source, palette = "", []
        if writing:
            source = step.chunks[0][1]
            name = step.command[len(WRITE) :].strip()
            if theme and language != "none":
                palette = colorize(source, name, theme, language)
            else:
                palette = [colors.fg] * len(source)
        if i < preroll:
            if writing:
                done += [prompt_row(i, command_runs(command, colors, step.exists))]
                done += code_rows(i, source, palette, len(source))
                history.append(command)
                story.step_start.append(0.0)
                story.step_end.append(0.0)
                continue
            for _, text in step.chunks:
                write_output(text)
            done += finished_rows(i, buf)
            history.append(command)
            story.step_start.append(0.0)
            story.step_end.append(0.0)
            continue
        if i == preroll:
            emit(done + [prompt_row(i)], prompt_width)
            t = FIRST_HOLD

        # --- when typing starts ---
        prev_end = story.step_end[-1] if story.step_end else 0.0
        floor = prev_end + (MIN_HOLD if i > preroll else FIRST_HOLD)
        start = max(cues.get(f"cmd{i + 1}", floor), prev_end + 0.2)
        if i == preroll and f"cmd{i + 1}" not in cues:
            start = FIRST_HOLD
        t = max(t, start)
        story.step_start.append(t)
        emit(done + [prompt_row(i)], prompt_width)

        # --- typing, sped up when the next cue is close ---
        gaps = []
        for ch in command:
            gap = max(0.015, speed + 0.03 * (2 * rng.random() - 1))
            if ch == " " and rng.random() < 0.06:
                gap += 0.2 * rng.uniform(0.5, 1.5)
            gaps.append(gap)
        natural = sum(gaps)
        upcoming = next((c for c in cue_times if c > t + 1e-6), None)
        scale = 1.0
        if upcoming is not None:
            # finish a beat before the cue, so what it points at is already there
            wait = 0.0 if writing else _simulated_wait(step.chunks, max_wait)
            room = upcoming - t - ENTER_PAUSE - wait
            room -= CUE_MARGIN
            if natural > room:
                scale = max(FASTEST_TYPING, room / natural if room > 0 else 0.0)
        for k, (ch, gap) in enumerate(zip(command, gaps)):
            t += gap * scale
            typed = command[: k + 1]
            runs = command_runs(typed, colors, step.exists)
            ghost = ghost_for(typed, history)
            if ghost:
                runs += ((ghost, colors.ghost, False, False),)
            emit(done + [prompt_row(i, runs)], prompt_width + len(typed))
            story.sounds.append((t, "space" if ch == " " else "key"))

        # --- Enter, then the output as it really arrived ---
        t += ENTER_PAUSE
        story.sounds.append((t, "enter"))
        cmd_runs = command_runs(command, colors, step.exists)
        emit(done + [prompt_row(i, cmd_runs)], None)
        if writing:
            # the file has to be there by the next command's cue
            keys = [
                (k, ch)
                for k, ch in enumerate(source)
                # an editor indents by itself
                if not (
                    ch == " "
                    and not source[source.rfind("\n", 0, k) + 1 : k + 1].strip()
                )
            ]
            pace = [
                max(0.012, speed * WRITE_SPEED * (0.6 + 0.8 * rng.random()))
                for _ in keys
            ]
            deadline = min(
                (v for k, v in cues.items() if k.startswith("cmd") and v > t),
                default=None,
            )
            if deadline is not None and sum(pace) > deadline - t - MIN_HOLD:
                squeeze = max(0.0, deadline - t - MIN_HOLD) / sum(pace)
                pace = [gap * max(FASTEST_TYPING, squeeze) for gap in pace]
            for (k, ch), gap in zip(keys, pace):
                t += gap
                rows = code_rows(i, source, palette, k + 1)
                column = sum(len(run[0]) for run in rows[-1][1])
                emit(done + [prompt_row(i, cmd_runs)] + rows, column)
                story.sounds.append(
                    (t, "enter" if ch == "\n" else "space" if ch == " " else "key")
                )
            t += SETTLE
            done += [prompt_row(i, cmd_runs)] + code_rows(
                i, source, palette, len(source)
            )
            history.append(command)
            story.step_end.append(t)
            emit(done + [prompt_row(i + 1)], prompt_width)
            continue
        prev = 0.0
        for real_t, text in step.chunks:
            t += min(max(0.0, real_t - prev), max_wait)
            prev = real_t
            pieces = text.split("\n")
            for k, piece in enumerate(pieces):
                last = k == len(pieces) - 1
                write_output(piece if last else piece + "\n")
                if piece or not last:
                    emit(
                        done + [prompt_row(i, cmd_runs)] + _output_rows(buf, i, colors),
                        None,
                    )
                if not last:
                    t += LINE_DELAY
        t += SETTLE
        done += finished_rows(i, buf)
        history.append(command)
        story.step_end.append(t)
        emit(done + [prompt_row(i + 1)], prompt_width)

    if not steps or preroll >= len(steps):
        emit(done + [prompt_row(len(steps))], prompt_width)
    last_step_end = story.step_end[-1] if story.step_end else 0.0

    # --- highlights, question, end ---
    at = last_step_end
    for k, hl in enumerate(highlights):
        target = hl.step if hl.step >= 0 else len(steps) - 1
        ready = story.step_end[target] if 0 <= target < len(story.step_end) else 0.0
        default = max(ready, at) + (
            0.4 if k == 0 or hl.step != highlights[k - 1].step else 0.6
        )
        at = max(cues.get(f"hl{k + 1}", default), 0.0)
        story.highlight_at.append(at)
    if ask:
        story.ask_at = cues.get("ask", max(at, last_step_end) + 1.4)
    shown = max([last_step_end] + story.highlight_at + ([story.ask_at] if ask else []))
    story.duration = cues.get("end", shown + END_HOLD)
    if ask:
        story.sounds.append((story.ask_at, "ding"))
    story.sounds += [(a, "pop") for a in story.highlight_at]
    story.sounds.sort()
    return story
