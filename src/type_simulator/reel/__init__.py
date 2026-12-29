"""
Reel mode: render a vertical video (Reels / Shorts / TikTok) of a script being
typed into vim in a terminal, saved, executed, with key clicks and music.
Web pages (.html) are opened in a browser window instead, showing the live page,
and LaTeX (.tex) is typed next to a live PDF preview that updates line by line.

Frames are drawn with Pillow and encoded with ffmpeg, so no display, terminal
emulator or screen recorder is needed.
"""

import dataclasses
import logging
import random
import shlex
import shutil
import subprocess
import tempfile
import time
from bisect import bisect_right
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from type_simulator.reel import audio
from type_simulator.reel.browser import BROWSER_EXTENSIONS, PageCapture, capture_page
from type_simulator.reel.latex import LATEX_EXTENSIONS, build_preview
from type_simulator.reel.render import (
    FrameRenderer,
    browser_viewport,
    compute_layout,
    find_font,
    preview_viewport,
)
from type_simulator.reel.render_modern import ModernRenderer
from type_simulator.reel.render_shell import ShellRenderer, shell_geometry
from type_simulator.reel.runner import (
    RunResult,
    default_run_command,
    exec_command,
    run_script,
    validate_filename,
)
from type_simulator.reel.shell import (
    StepRun,
    fish_prompt,
    parse_shell_highlight,
    plan_shell,
    run_session_cached,
    session_commands,
    shell_colors,
)
from type_simulator.reel.story import code_view, parse_highlight, plan
from type_simulator.reel.syntax import colorize, validate_language
from type_simulator.reel.terminal import TerminalBuffer
from type_simulator.reel.themes import DEFAULT_THEME, THEMES, get_theme
from type_simulator.reel.timeline import (
    EDITOR,
    Pacing,
    Timeline,
    TimelineBuilder,
    fit_scale,
)

__all__ = ["ReelConfig", "ReelResult", "render_reel", "THEMES", "DEFAULT_THEME"]

logger = logging.getLogger(__name__)

BUILTIN_MUSIC = "builtin"


@dataclass
class ReelConfig:
    output: Path
    script: str
    script_path: Optional[Path] = None  # where the script lives, if it is a file
    filename: Optional[str] = None  # name shown on screen (defaults to file name)
    theme: Optional[str] = None  # defaults to the style's palette
    prompt: Optional[str] = None  # e.g. "neo@matrix"; defaults to the theme's
    title: Optional[str] = None
    subtitle: Optional[str] = None
    footer: Optional[str] = None
    size: Tuple[int, int] = (1080, 1920)
    fps: int = 30
    font: Optional[str] = None
    font_size: Optional[int] = None
    pacing: Pacing = field(default_factory=Pacing)
    duration: Optional[float] = None  # fit typing so the reel lasts ~this long
    run: bool = True
    run_command: Optional[str] = None  # shown and executed; {file} = filename
    fake_output: Optional[str] = None  # shown instead of running the script
    run_timeout: float = 20.0
    music: Optional[str] = BUILTIN_MUSIC  # "builtin", a file path, or None
    music_volume: float = 0.35
    key_sounds: bool = True
    key_volume: float = 0.6
    seed: Optional[int] = None
    crf: int = 20
    preset: str = "medium"
    preview: bool = False  # write a single PNG frame instead of a video
    # Open the file in a browser instead of running it (default: for .html/.htm/.svg)
    browser: Optional[bool] = None
    browser_command: Optional[str] = None  # shown in the shell; {file} = filename
    browser_duration: float = 10.0  # seconds of live page before the closing hold
    browser_zoom: float = 1.0  # >1 renders the page larger (smaller CSS viewport)
    # Live PDF preview next to the editor for LaTeX files
    live_preview: bool = True
    latex_engine: str = "pdflatex"
    style: str = (
        "classic"  # "classic" (vim), "modern" (story.py), "terminal" (shell.py)
    )
    # Modern style only
    show_lines: Optional[str] = None  # "3-7,9": lines on screen (default: all)
    highlights: Tuple[str, ...] = ()  # "LINES|good/bad/note|label[|code]"
    hook: str = "result"  # open on the "result" or on the "code"
    choices: Tuple[str, ...] = ()  # guesses offered with the "code" hook
    ask: Optional[str] = None  # closing question for the comments
    # Start time in seconds of each step: focus1.., result, ask, end
    cues: Optional[Dict[str, float]] = None
    # Terminal style: commands already run and on screen when the reel opens
    preroll: int = 0
    # Terminal style: seconds before a highlight fades out (0: it stays)
    highlight_hold: float = 0.0
    # Terminal style: a cartoon character that hops to every highlight ("penguin")
    mascot: Optional[str] = None
    # Terminal style: file that keeps the commands' output for repeatable rebuilds
    session_cache: Optional[Path] = None
    workdir: Optional[Path] = None  # folder whose files the session's commands can use
    language: str = "auto"  # syntax only, independent of the command used to run it


@dataclass
class ReelResult:
    output: Path
    duration: float
    frames: int
    exit_code: Optional[int] = None


def _default_filename(script: str) -> str:
    first = script.splitlines()[0] if script else ""
    if "python" in first:
        return "hack.py"
    if "node" in first:
        return "hack.js"
    return "hack.sh"


def _default_command(cfg: ReelConfig, filename: str, script: str) -> str:
    if Path(filename).suffix.lower() in LATEX_EXTENSIONS:
        return f"{cfg.latex_engine} -interaction=nonstopmode {shlex.quote(filename)}"
    return default_run_command(filename, script)


def _collect_output(cfg: ReelConfig, script: str, filename: str, cols: int, rows: int):
    """Return (command shown, output chunks, timed_out, exit_code)."""
    if not cfg.run and cfg.fake_output is None:
        return None, [], False, None

    command = (
        cfg.run_command.format(file=filename)
        if cfg.run_command
        else _default_command(cfg, filename, script)
    )
    if cfg.fake_output is not None:
        return command, [(0.0, cfg.fake_output)], False, None
    path = cfg.script_path
    extra_env = None
    latex = Path(filename).suffix.lower() in LATEX_EXTENSIONS
    if latex and path and path.is_file():
        # Compile a copy, so the user's folder doesn't fill with .aux/.log files
        extra_env = {"TEXINPUTS": f"{path.parent.resolve()}:"}
    with tempfile.TemporaryDirectory(prefix="reel-run-") as tmp:
        if path and path.is_file() and path.name == filename and not latex:
            cwd = path.parent
        else:
            cwd = Path(tmp)
            path = cwd / filename
            path.write_text(script, encoding="utf-8")
            if script.startswith("#!"):
                path.chmod(0o755)
        result: RunResult = run_script(
            exec_command(command, path, script),
            cwd,
            cfg.run_timeout,
            cols,
            rows,
            extra_env=extra_env,
        )
    return command, result.chunks, result.timed_out, result.exit_code


def _page_url(theme, filename: str) -> str:
    user = theme.prompt.split("@")[0]
    home = "/root" if user == "root" else f"/home/{user}"
    return f"file://{home}/{filename}"


def _capture(
    cfg: ReelConfig, script: str, filename: str, layout, tmp: Path
) -> PageCapture:
    path = cfg.script_path
    if not (path and path.is_file() and path.name == filename):
        path = tmp / "site" / filename
        path.parent.mkdir()
        path.write_text(script, encoding="utf-8")
    x0, y0, x1, y1 = browser_viewport(layout)
    return capture_page(
        path,
        (x1 - x0, y1 - y0),
        cfg.fps,
        cfg.browser_duration + cfg.pacing.end_hold,
        tmp / "frames",
        zoom=cfg.browser_zoom,
    )


def _build_timeline(
    cfg,
    theme,
    rows,
    script,
    filename,
    command,
    chunks,
    timed_out,
    seed,
    page=None,
    latex=None,
):
    browser_command = None
    if page is not None:
        browser_command = (cfg.browser_command or "firefox {file}").format(
            file=filename
        )

    def build(pacing: Pacing) -> Timeline:
        builder = TimelineBuilder(
            theme,
            pacing,
            rows,
            seed=seed,
            preview_checkpoints=latex.checkpoints if latex else (),
        )
        return builder.build(
            script,
            filename,
            command,
            chunks,
            timed_out,
            browser_command=browser_command,
            browser_frames=page.count if page else 0,
            browser_fps=page.fps if page else cfg.fps,
        )

    timeline = build(cfg.pacing)
    if cfg.duration:
        scale = fit_scale(timeline, cfg.duration, cfg.pacing.scale)
        timeline = build(dataclasses.replace(cfg.pacing, scale=scale))
        logger.info("Typing scaled by %.2f to fit ~%ss", scale, cfg.duration)
    return timeline


def _audio_args(cfg: ReelConfig, timeline: Timeline, tmp: Path, seed: int) -> List[str]:
    """ffmpeg input and filter arguments for the soundtrack."""
    inputs: List[str] = []
    filters: List[str] = []
    labels: List[str] = []
    dur = timeline.duration
    index = 1  # input 0 is the video pipe

    if cfg.key_sounds and timeline.sounds:
        clicks = tmp / "clicks.wav"
        audio.write_wav(clicks, audio.render_clicks(timeline.sounds, dur, seed))
        inputs += ["-i", str(clicks)]
        filters.append(f"[{index}:a]volume={cfg.key_volume}[keys]")
        labels.append("[keys]")
        index += 1

    if cfg.music:
        if cfg.music == BUILTIN_MUSIC:
            music = tmp / "music.wav"
            logger.info("Synthesizing music track")
            audio.write_wav(music, audio.render_music(dur, seed))
        else:
            music = Path(cfg.music).expanduser()
        inputs += ["-stream_loop", "-1", "-i", str(music)]
        fade_out = max(0.0, dur - 2.5)
        filters.append(
            f"[{index}:a]atrim=0:{dur:.3f},volume={cfg.music_volume},"
            f"afade=t=in:d=1.5,afade=t=out:st={fade_out:.3f}:d=2.5[music]"
        )
        labels.append("[music]")
        index += 1

    if not labels:
        return ["-an"]
    if len(labels) == 1:
        mix = f"{labels[0]}alimiter=limit=0.95[aout]"
    else:
        mix = f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0,alimiter=limit=0.95[aout]"
    filters.append(mix)
    return inputs + [
        "-filter_complex",
        ";".join(filters),
        "-map",
        "0:v",
        "-map",
        "[aout]",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
    ]


def render_reel(cfg: ReelConfig) -> ReelResult:
    """Render the reel described by `cfg` to `cfg.output`."""
    with tempfile.TemporaryDirectory(prefix="reel-") as tmp:
        return _render(cfg, Path(tmp))


def _render(cfg: ReelConfig, tmp: Path) -> ReelResult:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg and not cfg.preview:
        raise RuntimeError("ffmpeg is required for reel mode; please install it.")

    seed = cfg.seed if cfg.seed is not None else random.randrange(1 << 30)
    # Typed without a dangling empty last line; saved/run with a final newline
    script = cfg.script.replace("\r\n", "\n").expandtabs(4).rstrip()
    filename = cfg.filename or (cfg.script_path.name if cfg.script_path else None)
    # A generated display name (usually hack.sh) tells us nothing about a snippet.
    source_name = filename or ""
    filename = filename or _default_filename(script)
    run_tools = cfg.run and cfg.fake_output is None
    if run_tools and cfg.style != "terminal":
        validate_filename(cfg.filename)
    use_browser = run_tools and (
        cfg.browser
        if cfg.browser is not None
        else Path(filename).suffix.lower() in BROWSER_EXTENSIONS
    )
    use_latex = (
        run_tools
        and cfg.live_preview
        and not use_browser
        and Path(filename).suffix.lower() in LATEX_EXTENSIONS
    )

    default_theme = {"modern": "aurora", "terminal": "fish"}.get(
        cfg.style, DEFAULT_THEME
    )
    theme = get_theme(cfg.theme or default_theme)
    if cfg.prompt:
        theme = dataclasses.replace(theme, prompt=cfg.prompt)

    if cfg.style not in ("classic", "modern", "terminal"):
        raise ValueError(
            f"Unknown style '{cfg.style}'. Available: classic, modern, terminal"
        )
    if cfg.mascot and cfg.style != "terminal":
        raise ValueError("--mascot needs --style terminal")
    if cfg.style == "terminal":
        if use_browser or use_latex:
            raise ValueError("--style terminal does not support browser or LaTeX reels")
        validate_language(cfg.language)
        return _render_terminal(cfg, tmp, script, theme, seed, ffmpeg)
    colors = colorize(script, source_name, theme, cfg.language)
    if cfg.style == "modern":
        if use_browser or use_latex:
            raise ValueError(
                "--style modern does not support browser or LaTeX reels yet"
            )
        return _render_modern(cfg, tmp, script, filename, theme, colors, seed, ffmpeg)
    if cfg.highlights or cfg.show_lines or cfg.choices or cfg.ask or cfg.cues:
        raise ValueError(
            "Highlights, line selection and questions need --style modern or terminal"
        )

    mono = cfg.font or find_font("monospace")
    layout = compute_layout(cfg.size[0], cfg.size[1], cfg.font_size, mono, use_latex)
    logger.info("Terminal is %d columns x %d rows", layout.cols, layout.rows)

    latex = None
    if use_latex:
        x0, y0, x1, y1 = preview_viewport(layout)
        texinputs = cfg.script_path.parent.resolve() if cfg.script_path else None
        latex = build_preview(
            script,
            (x1 - x0, y1 - y0),
            tmp / "preview",
            cfg.latex_engine,
            texinputs,
            colors=(theme.window_bg, theme.fg, theme.accent),
        )
    page = None
    if use_browser:
        page = _capture(cfg, script + "\n", filename, layout, tmp)
        command, chunks, timed_out, exit_code = None, [], False, None
    else:
        command, chunks, timed_out, exit_code = _collect_output(
            cfg, script + "\n", filename, layout.cols, layout.rows
        )
    timeline = _build_timeline(
        cfg,
        theme,
        layout.rows,
        script,
        filename,
        command,
        chunks,
        timed_out,
        seed,
        page,
        latex,
    )
    renderer = FrameRenderer(
        theme,
        layout,
        script,
        colors,
        filename,
        title=cfg.title,
        subtitle=cfg.subtitle,
        footer=cfg.footer,
        mono_path=mono,
        mono_bold_path=None if cfg.font else find_font("monospace:bold"),
        title_font_path=find_font("sans:bold"),
        ui_font_path=find_font("sans"),
        capture=page,
        url=_page_url(theme, filename),
        latex=latex,
        preview_title=f"{Path(filename).stem}.pdf",
    )

    times = [t for t, _ in timeline.keyframes]
    total_frames = int(timeline.duration * cfg.fps) + 1
    logger.info(
        "Reel: %.1fs, %d frames at %dfps, %d keyframes",
        timeline.duration,
        total_frames,
        cfg.fps,
        len(times),
    )

    def frame_at(t: float):
        idx = max(0, bisect_right(times, t) - 1)
        since = t - times[idx]
        cursor_on = since < 0.5 or (t % 1.0) < 0.55
        return idx, cursor_on

    cached_key, cached = None, None

    def draw(t: float):
        nonlocal cached_key, cached
        key = frame_at(t)
        if key != cached_key:
            cached = renderer.render(timeline.keyframes[key[0]][1], key[1])
            cached_key = key
        img = cached.copy()
        renderer.draw_progress(img, t / timeline.duration)
        return img

    # Show the live page or the finished code, even when typing a short snippet.
    if page is not None:
        preview_at = timeline.duration - cfg.browser_duration * 0.5
    else:
        preview_at = next(
            t
            for t, scene in reversed(timeline.keyframes)
            if scene.mode == EDITOR
            and scene.typed == len(script)
            and not scene.status_cursor
        )
    frames = _write(
        cfg,
        tmp,
        (layout.width, layout.height),
        timeline,
        seed,
        ffmpeg,
        draw,
        preview_at,
    )
    return ReelResult(
        Path(cfg.output).expanduser(), timeline.duration, frames, exit_code
    )


def _render_modern(
    cfg, tmp, script, filename, theme, colors, seed, ffmpeg
) -> ReelResult:
    total = script.count("\n") + 1
    view = code_view(script, cfg.show_lines)
    highlights = [parse_highlight(spec, total) for spec in cfg.highlights]
    command, chunks, _, exit_code = _collect_output(
        cfg, script + "\n", filename, 60, 30
    )
    if exit_code:
        logger.warning("The script exited with %s; its errors are shown", exit_code)
    terminal = TerminalBuffer(theme.ansi)
    for _, data in chunks:
        terminal.feed(data)
    output = ["".join(run[0] for run in line) for line in terminal.snapshot(40)]
    while output and not output[-1].strip():
        output.pop()

    story = plan(
        view, highlights, command, cfg.hook, cfg.ask, seed, cfg.duration, cfg.cues
    )
    renderer = ModernRenderer(
        theme,
        cfg.size,
        story,
        view,
        colors,
        filename,
        highlights=highlights,
        command=command,
        output=output,
        title=cfg.title,
        subtitle=cfg.subtitle,
        footer=cfg.footer,
        choices=cfg.choices,
        ask=cfg.ask,
        hook=cfg.hook,
        mono_path=cfg.font or find_font("monospace"),
        mono_bold_path=None if cfg.font else find_font("monospace:bold"),
    )
    logger.info("Reel: %.1fs at %dfps", story.duration, cfg.fps)
    # With no result to show, the default first frame is an empty editor.
    preview_at = 0.0
    if command is None and cfg.hook == "result":
        preview_at = story.typing[-1][0]
    frames = _write(cfg, tmp, cfg.size, story, seed, ffmpeg, renderer.frame, preview_at)
    return ReelResult(Path(cfg.output).expanduser(), story.duration, frames, exit_code)


def _render_terminal(cfg, tmp, script, theme, seed, ffmpeg) -> ReelResult:
    """Render a shell session with live syntax colors and optional execution."""
    if cfg.show_lines or cfg.choices:
        raise ValueError("--show-lines and --choices are for --style modern")
    commands = session_commands(script)
    if not commands:
        raise ValueError("The session has no commands (one per line, '#' for notes)")
    if not 0 <= cfg.preroll <= len(commands):
        raise ValueError(
            f"--preroll must be between 0 and {len(commands)} (the number of commands)"
        )
    highlights = [parse_shell_highlight(spec) for spec in cfg.highlights]
    if any(h.step >= len(commands) for h in highlights):
        raise ValueError("Highlight step exceeds the number of commands")
    mono = cfg.font or find_font("monospace")
    font_px, cols, rows = shell_geometry(
        cfg.size,
        mono,
        cfg.font_size,
        captioned=bool(cfg.title or cfg.subtitle or cfg.ask),
    )
    logger.info("Terminal is %d columns x %d rows", cols, rows)
    source = cfg.workdir or (cfg.script_path.parent if cfg.script_path else None)
    if not cfg.run or cfg.fake_output is not None:
        # A prepared transcript belongs to the last command. Bypass the run cache
        # entirely, even when the supplied output file is empty.
        steps = [StepRun(command, frozenset()) for command in commands]
        if cfg.fake_output:
            steps[-1].chunks.append((0.0, cfg.fake_output))
    else:
        steps = run_session_cached(
            commands, source, cols, rows, cfg.run_timeout, cfg.session_cache
        )
    for number, step in enumerate(steps, 1):
        if step.exit_code:
            logger.warning(
                "Command %d exited with %s; its output is shown", number, step.exit_code
            )
    directory = source.resolve().name if source else ""
    cwd = f"~/{directory}" if directory else "~"
    story = plan_shell(
        steps,
        shell_colors(theme),
        theme.ansi,
        fish_prompt(theme, cwd),
        highlights,
        cfg.ask,
        seed,
        cfg.cues,
        cfg.preroll,
        speed=cfg.pacing.speed,
        theme=theme,
        language=cfg.language.lower(),
    )
    renderer = ShellRenderer(
        theme,
        cfg.size,
        story,
        highlights,
        len(steps),
        title=cfg.title,
        window_title=cfg.subtitle,
        ask=cfg.ask,
        footer=cfg.footer,
        hold=cfg.highlight_hold,
        mascot=cfg.mascot,
        mono_path=mono,
        mono_bold_path=None if cfg.font else find_font("monospace:bold"),
        font_size=font_px,
    )
    logger.info("Reel: %.1fs at %dfps", story.duration, cfg.fps)
    preview_at = max(0.0, story.duration - 1.0)
    frames = _write(
        cfg,
        tmp,
        cfg.size,
        story,
        seed,
        ffmpeg,
        lambda t: renderer.frame(t, preview=cfg.preview),
        preview_at,
    )
    return ReelResult(Path(cfg.output).expanduser(), story.duration, frames)


def _write(cfg, tmp, size, timeline, seed, ffmpeg, draw, preview_at) -> int:
    """
    Encode `draw(t)` for the whole timeline with its sound, or save the single
    frame at `preview_at` for --preview. Returns the number of frames written.
    """
    total_frames = int(timeline.duration * cfg.fps) + 1
    output = Path(cfg.output).expanduser()
    output.parent.mkdir(parents=True, exist_ok=True)

    if cfg.preview:
        draw(preview_at).save(output)
        return 1

    cmd = [
        ffmpeg, "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{size[0]}x{size[1]}", "-r", str(cfg.fps),
        "-i", "-",
    ]  # fmt: skip
    cmd += _audio_args(cfg, timeline, tmp, seed)
    cmd += [
        "-c:v", "libx264", "-preset", cfg.preset, "-crf", str(cfg.crf),
        # HD players decode with BT.709: convert with it and say so, or colours shift
        "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        "-colorspace", "bt709", "-color_primaries", "bt709",
        "-color_trc", "bt709", "-color_range", "tv",
        "-pix_fmt", "yuv420p", "-r", str(cfg.fps),
        "-t", f"{timeline.duration:.3f}",
        "-movflags", "+faststart",
        str(output),
    ]  # fmt: skip
    logger.debug("ffmpeg command: %s", " ".join(cmd))
    stderr_path = tmp / "ffmpeg.log"
    with open(stderr_path, "wb") as stderr:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=stderr)
        started = time.monotonic()
        try:
            for f in range(total_frames):
                proc.stdin.write(draw(f / cfg.fps).tobytes())
                if f and f % (cfg.fps * 10) == 0:
                    logger.info(
                        "Rendered %d/%d frames (%.0f%%, %.1fs elapsed)",
                        f,
                        total_frames,
                        100 * f / total_frames,
                        time.monotonic() - started,
                    )
            proc.stdin.close()
        except BrokenPipeError:
            pass
        code = proc.wait()
    if code != 0:
        raise RuntimeError(
            f"ffmpeg failed ({code}): {stderr_path.read_text(errors='replace')[-2000:]}"
        )

    logger.info("Wrote %s (%.1fs)", output, timeline.duration)
    return total_frames
