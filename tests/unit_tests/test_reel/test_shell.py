import pytest
from PIL import Image, ImageChops

from type_simulator import reel
from type_simulator.reel import ReelConfig, render_reel
from type_simulator.reel.render_shell import (
    ShellRenderer,
    locate,
    shell_geometry,
    visible_rows,
    wrap_row,
)
from type_simulator.reel.runner import run_script
from type_simulator.reel.shell import (
    ShellFrame,
    StepRun,
    fish_prompt,
    ghost_for,
    load_session,
    parse_shell_highlight,
    plan_shell,
    run_session,
    run_session_cached,
    session_commands,
    shell_colors,
    tokenize,
)
from type_simulator.reel.themes import get_theme

THEME = get_theme("fish")
COLORS = shell_colors(THEME)


def kinds(command, **kw):
    pieces = tokenize(command, **kw)
    assert "".join(text for text, _ in pieces) == command
    return [(text, kind) for text, kind in pieces if kind != "space"]


def step(command, output="", at=0.0, files=()):
    chunks = [(at, output)] if output else []
    return StepRun(command, frozenset(files), chunks, 0)


# --------------------------------------------------------------------------- #
# syntax colours, suggestions, session file
# --------------------------------------------------------------------------- #
def test_command_line_is_colored_like_fish():
    got = kinds("g++ -O2 loop.cpp && ./a.out", exists=lambda w: w == "loop.cpp")
    assert got == [
        ("g++", "command"),
        ("-O2", "option"),
        ("loop.cpp", "path"),
        ("&&", "end"),
        ("./a.out", "command"),
    ]


def test_unknown_commands_are_errors_and_prefix_commands_pass_through():
    assert kinds("definitely-not-a-command x")[0] == (
        "definitely-not-a-command",
        "error",
    )
    assert kinds("time ./fast")[1] == ("./fast", "command")
    assert kinds("echo 'a b' > out.txt 2>&1") == [
        ("echo", "command"),
        ("'a b'", "quote"),
        (">", "operator"),
        ("out.txt", "param"),
        ("2>&1", "operator"),
    ]
    assert kinds("FOO=1 ls")[1] == ("ls", "command")


def test_half_typed_input_never_loses_characters():
    command = 'g++ "unfinished && echo $(x) | cat # note'
    for k in range(len(command) + 1):
        prefix = command[:k]
        assert "".join(t for t, _ in tokenize(prefix)) == prefix


def test_history_suggestion_is_the_rest_of_the_latest_match():
    history = ["g++ -O2 a.cpp", "ls", "g++ -O0 a.cpp"]
    assert ghost_for("g++ -O", history) == "0 a.cpp"
    assert ghost_for("g++ -O2", history) == " a.cpp"
    assert ghost_for("g++ -O0 a.cpp", history) == ""  # nothing left to suggest
    assert ghost_for("", history) == ""
    assert ghost_for("x", history) == ""


def test_session_file_skips_blank_lines_and_notes():
    assert session_commands("# note\n\nls\r\n  pwd  \n#x\n") == ["ls", "pwd"]


def test_highlight_spec():
    hl = parse_shell_highlight(r"2:real\s+(\S+)|good|-O2")
    assert (hl.step, hl.pattern, hl.tone, hl.label) == (
        1,
        r"real\s+(\S+)",
        "good",
        "-O2",
    )
    # no step: the last command; pipes inside the regex survive; label is optional
    hl = parse_shell_highlight("a|b|bad|")
    assert (hl.step, hl.pattern, hl.tone, hl.label) == (-1, "a|b", "bad", "")
    for bad in ("x", "1:x|red|l", "0:x|good|l", "1:(|good|l"):
        with pytest.raises(ValueError):
            parse_shell_highlight(bad)


# --------------------------------------------------------------------------- #
# running
# --------------------------------------------------------------------------- #
def test_session_cache_shows_the_same_output_on_a_rebuild(tmp_path):
    cache = tmp_path / "out" / "session.json"
    cache.parent.mkdir()
    commands = ["date +%s%N"]  # different on every run
    first = run_session_cached(commands, tmp_path, 40, 10, cache=cache)
    again = run_session_cached(commands, tmp_path, 40, 10, cache=cache)
    assert first[0].chunks == again[0].chunks and cache.exists()
    # other commands or another screen size are not served from the cache
    other = run_session_cached(["echo x"], tmp_path, 40, 10, cache=cache)
    assert "".join(t for _, t in other[0].chunks).strip() == "x"
    assert load_session(cache, ["echo x"], 80, 10) is None
    assert load_session(tmp_path / "missing.json", ["echo x"], 40, 10) is None


def test_sanitizer_reports_do_not_show_the_scratch_folder(tmp_path):
    steps = run_session(["echo $ASAN_OPTIONS $LC_ALL"], tmp_path, 60, 10)
    out = "".join(t for _, t in steps[0].chunks)
    assert "strip_path_prefix=/" in out and "reel-shell-" in out  # the scratch folder
    assert out.strip().endswith("C.UTF-8")


def test_session_runs_in_a_scratch_copy_through_a_terminal(tmp_path):
    (tmp_path / "data.txt").write_text("hello\n")
    steps = run_session(
        [
            "cat data.txt",
            "echo more > made.txt",
            "ls --color=always -d .",
            "[ -t 1 ] && echo tty",
        ],
        tmp_path,
        40,
        16,
    )
    out = ["".join(t for _, t in s.chunks) for s in steps]
    assert out[0].strip() == "hello"
    assert "\x1b[" in out[2]  # colors, because of the pty
    assert "tty" in out[3]
    assert "made.txt" in steps[2].files  # a later command sees an earlier one's file
    assert not (tmp_path / "made.txt").exists()  # the user's folder stays clean


def test_run_script_without_a_pty_is_unchanged(tmp_path):
    result = run_script("[ -t 1 ] || echo piped", tmp_path, 10, 40, 10)
    assert "piped" in "".join(t for _, t in result.chunks)


# --------------------------------------------------------------------------- #
# plan
# --------------------------------------------------------------------------- #
def plan_of(steps, **kw):
    return plan_shell(steps, COLORS, THEME.ansi, "$ ", seed=1, **kw)


def text_of(frame):
    return ["".join(r[0] for r in runs) for _, runs in frame.lines]


def test_fish_prompt_tracks_cursor_and_previous_exit_status():
    prompt = fish_prompt(THEME)
    user, host = THEME.prompt.split("@")
    assert prompt == (
        (user, THEME.ansi[10], True, False),
        (f"@{host} ", THEME.fg, False, False),
        ("~", THEME.path, True, False),
        ("> ", THEME.fg, False, False),
    )
    failed = StepRun("false", frozenset(), exit_code=1)
    story = plan_shell([failed, step("true")], COLORS, THEME.ansi, prompt, preroll=1)
    prefix = f"{THEME.prompt} ~> "
    first, last = story.keyframes[0][1], story.keyframes[-1][1]
    assert text_of(first) == [prefix + "false", prefix]
    assert first.cursor == last.cursor == len(prefix)
    assert first.lines[-1][1][-1] == ("> ", COLORS.error, False, False)
    assert last.lines[-1][1] == prompt
    assert any(frame.cursor == len(prefix + "true") for _, frame in story.keyframes)


def test_preroll_is_on_screen_at_the_start_and_the_rest_is_typed():
    steps = [step("echo one", "one\n"), step("echo two", "two\n")]
    story = plan_of(steps, preroll=1)
    t0, first = story.keyframes[0]
    assert t0 == 0.0
    assert text_of(first) == ["$ echo one", "one", "$ "]  # result first, then a prompt
    assert first.cursor == 2
    # typing starts later, one key per frame, with a click each
    typed = [f for t, f in story.keyframes if f.cursor and len(f.lines) == 3 and t > 0]
    assert text_of(typed[-1])[2] == "$ echo two"
    assert [k for _, k in story.sounds].count("key") + [
        k for _, k in story.sounds
    ].count("space") == len("echo two")
    assert story.step_start[1] > 0
    last = story.keyframes[-1][1]
    assert text_of(last) == ["$ echo one", "one", "$ echo two", "two", "$ "]


def test_output_arrives_at_its_real_pace_but_long_waits_are_capped():
    steps = [step("slow", "done\n", at=30.0)]
    story = plan_of(steps, max_wait=2.0)
    enter = next(t for t, k in story.sounds if k == "enter")
    done = story.step_end[0]
    assert 1.9 < done - enter < 2.6


def test_cues_place_typing_highlights_question_and_end():
    steps = [step("a", "x\n"), step("b", "y\n")]
    hls = [parse_shell_highlight("2:y|good|ok")]
    story = plan_of(
        steps,
        highlights=hls,
        ask="Q?",
        cues={"cmd2": 4.0, "hl1": 6.0, "ask": 8.0, "end": 11.0},
    )
    assert story.step_start[1] == pytest.approx(4.0)
    assert story.highlight_at == [6.0]
    assert story.ask_at == 8.0
    assert story.duration == 11.0
    assert ("pop" in dict((k, 1) for _, k in story.sounds)) and (
        "ding" in [k for _, k in story.sounds]
    )


def test_typing_is_sped_up_to_meet_the_next_cue():
    steps = [step("echo " + "x" * 40, "ok\n")]
    relaxed = plan_of(steps, cues={"cmd1": 1.0})
    tight = plan_of(
        steps,
        cues={"cmd1": 1.0, "hl1": 2.2},
        highlights=[parse_shell_highlight("1:ok|good|")],
    )
    slow_enter = next(t for t, k in relaxed.sounds if k == "enter")
    fast_enter = next(t for t, k in tight.sounds if k == "enter")
    assert fast_enter < slow_enter
    assert tight.step_end[0] < 2.2


def test_highlights_default_to_after_their_command_finished():
    steps = [step("a", "x\n"), step("b", "y\n", at=1.0)]
    hls = [parse_shell_highlight("1:x|good|"), parse_shell_highlight("2:y|bad|")]
    story = plan_of(steps, highlights=hls, ask="?")
    assert story.highlight_at[0] > story.step_end[0]
    assert story.highlight_at[1] > story.step_end[1]
    assert story.ask_at > story.highlight_at[1]
    assert story.duration > story.ask_at


# --------------------------------------------------------------------------- #
# drawing
# --------------------------------------------------------------------------- #
def run(text, step=0, color=(1, 2, 3)):
    return (text, color, False, False)


def test_long_lines_wrap_and_keep_their_styles():
    rows = wrap_row(
        (0, (run("abcd", color=(1, 1, 1)), run("efghij", color=(2, 2, 2)))), 4
    )
    assert [("".join(r[0] for r in runs)) for _, runs, _ in rows] == [
        "abcd",
        "efgh",
        "ij",
    ]
    assert [cont for *_, cont in rows] == [False, True, True]  # the rest of one line
    assert rows[1][1][0][1] == (2, 2, 2)
    assert wrap_row((0, ()), 5) == [(0, (), False)]
    assert len(wrap_row((0, (run("abcd"),)), 4)) == 1  # exactly full: no empty row


def test_terminal_scrolls_and_the_cursor_follows_the_last_line():
    lines = tuple((0, (run(f"line{i}"),)) for i in range(10)) + (
        (1, (run("$ abcdefg"),)),
    )
    visible, cursor = visible_rows(ShellFrame(lines, cursor=9), cols=4, rows=5)
    assert len(visible) == 5
    assert "".join(r[0] for r in visible[-1][1]) == "g"  # the newest rows stay
    assert cursor == (4, 1)  # offset 9 in a 4-wide line: third row, column 1


def screen(*lines, cols=40):
    rows = []
    for step, text in lines:
        rows += wrap_row((step, (run(text),)), cols)
    return rows


def test_highlight_finds_group_one_on_the_right_step():
    visible = screen((0, "$ ls"), (0, "real 1s"), (1, "real 3s"))
    hl = parse_shell_highlight(r"2:real (\d)s|bad|x")
    assert locate(hl, visible, steps=2) == [(2, 5, 6)]
    assert locate(parse_shell_highlight(r"1:real (\d)s|bad|x"), visible, 2) == [
        (1, 5, 6)
    ]
    assert locate(parse_shell_highlight(r"nothing|bad|x"), visible, 2) == []
    # no step given: the last command
    assert locate(parse_shell_highlight(r"real (\d)s|bad|x"), visible, 2) == [(2, 5, 6)]


def test_highlight_follows_a_line_that_wrapped():
    # the match starts at column 7 of a 12-column screen and spans three rows
    visible = screen((0, "ERROR: heap-buffer-overflow now"), (0, "next"), cols=12)
    hl = parse_shell_highlight(r"(heap-buffer-overflow)|bad|x")
    assert locate(hl, visible, 1) == [(0, 7, 12), (1, 0, 12), (2, 0, 3)]
    # a match must not leak into the next printed line
    assert locate(parse_shell_highlight(r"(overflow now next)|bad|x"), visible, 1) == []


def test_renderer_draws_the_highlight_only_after_it_starts():
    steps = [step("echo hi", "hi there\n")]
    hls = [parse_shell_highlight("1:(hi) there|good|yes")]
    story = plan_of(steps, highlights=hls, ask="Why?", cues={"hl1": 3.0, "ask": 5.0})
    renderer = ShellRenderer(
        THEME,
        (540, 960),
        story,
        hls,
        1,
        title="A *big* claim",
        ask="Why?",
        window_title="x",
        mono_path=None,
    )
    before = renderer.frame(2.9)
    after = renderer.frame(3.6)
    assert before.size == (540, 960)
    assert ImageChops.difference(before, after).getbbox() is not None

    asked = renderer.frame(5.6)
    assert ImageChops.difference(after, asked).getbbox() is not None


def test_fish_selection_is_confined_to_its_cells_on_a_flat_background():
    steps = [step("echo hi", "hi\n")]
    hls = [parse_shell_highlight("1:^(hi)$|good|")]
    story = plan_of(steps, highlights=hls, cues={"hl1": 3.0})
    renderer = ShellRenderer(THEME, (540, 960), story, hls, 1)
    before = renderer.frame(2.9, preview=True)
    after = renderer.frame(3.6, preview=True)
    top = renderer.top + renderer.line_h
    left = renderer.margin
    right = round(left + 2 * renderer.char_w)
    bottom = top + renderer.line_h
    assert ImageChops.difference(before, after).getbbox() == (left, top, right, bottom)
    assert after.getpixel((left, top)) == THEME.ansi[10]
    assert after.getpixel((right - 1, bottom - 1)) == THEME.ansi[10]
    assert after.crop((0, 0, left, 960)).getcolors() == [(left * 960, THEME.window_bg)]


def test_long_session_and_captions_keep_separate_rows():
    question = "Which rows are still visible?"
    story = plan_of(
        [step("seq 100", "".join(f"{n}\n" for n in range(100)))], ask=question
    )
    renderer = ShellRenderer(
        THEME,
        (360, 640),
        story,
        [],
        1,
        title="Watch the *last* line",
        window_title="Scrolling output",
        ask=question,
        footer="demo",
    )
    shown, cursor = renderer._layout(len(story.keyframes) - 1)
    assert len(shown) == renderer.rows
    assert cursor[0] == len(shown) - 1
    assert renderer.top + len(shown) * renderer.line_h == renderer.caption_bottom
    assert (
        renderer.caption_bottom + int(640 * 0.03) + renderer._ask_sprite.height
        < 640 * 0.84
    )


def two_label_setup(hold=0.0):
    steps = [step("echo hi", "hi there\n1\n2\n3\n4\n5\n")]
    hls = [
        parse_shell_highlight("1:^(hi)|good|first"),
        parse_shell_highlight("1:(there)$|bad|second"),
    ]
    story = plan_of(steps, highlights=hls, cues={"hl1": 3.0, "hl2": 3.0})
    shown = ShellRenderer(THEME, (540, 960), story, hls, 1, hold=hold, mono_path=None)
    bare = ShellRenderer(THEME, (540, 960), story, [], 1, mono_path=None)
    return shown, bare


def test_labels_of_highlights_on_one_row_do_not_overlap():
    shown, _ = two_label_setup()
    shown.frame(4.0)
    first, second = shown._placed
    apart = (
        first[0] >= second[2]
        or second[0] >= first[2]
        or first[1] >= second[3]
        or second[1] >= first[3]
    )
    assert apart


def test_a_highlight_fades_out_after_its_hold():
    shown, bare = two_label_setup(hold=1.0)
    assert ImageChops.difference(shown.frame(3.6), bare.frame(3.6)).getbbox()
    assert ImageChops.difference(shown.frame(5.0), bare.frame(5.0)).getbbox() is None
    keeps, bare = two_label_setup(hold=0.0)  # by default it stays
    assert ImageChops.difference(keeps.frame(5.0), bare.frame(5.0)).getbbox()


def test_footer_is_drawn_below_the_caption():
    steps = [step("echo hi", "hi there\n")]
    story = plan_of(steps)

    def render(footer):
        return ShellRenderer(
            THEME, (540, 960), story, [], 1, footer=footer, mono_path=None
        ).frame(1.0)

    box = ImageChops.difference(render(None), render("@djeada")).getbbox()
    assert box is not None
    assert box[1] > 960 * 0.75  # in the lower part, clear of the terminal


def test_geometry_gives_about_forty_columns():
    px, cols, rows = shell_geometry((1080, 1920), None)
    assert 38 <= cols <= 42 and rows >= 12 and px > 20


# --------------------------------------------------------------------------- #
# whole reel
# --------------------------------------------------------------------------- #
def test_terminal_reel_renders_a_preview(tmp_path):
    (tmp_path / "hello.txt").write_text("hello\n")
    session = tmp_path / "session.sh"
    session.write_text("cat hello.txt\necho done\n")
    out = tmp_path / "frame.png"
    result = render_reel(
        ReelConfig(
            output=out,
            script=session.read_text(),
            script_path=session,
            style="terminal",
            theme="fish",
            size=(540, 960),
            preview=True,
            preroll=1,
            title="Two *commands*",
            highlights=("1:(hello)|good|here",),
            ask="Seen it?",
            seed=1,
        )
    )
    assert out.exists() and Image.open(out).size == (540, 960)
    assert result.frames == 1


@pytest.mark.parametrize(
    "run, fake_output, expected",
    [
        (False, None, []),
        (True, "", []),
        (True, "\x1b[32mready\x1b[0m\ndone\n", ["ready", "done"]),
        (False, "done", ["done"]),
    ],
)
def test_terminal_dry_run_types_commands_without_execution(
    tmp_path, monkeypatch, run, fake_output, expected
):
    lines = []

    def unexpected_run(*args, **kwargs):
        pytest.fail("A dry run must not execute commands or access the session cache")

    def capture_story(*args, **kwargs):
        story = plan_shell(*args, **kwargs)
        lines.extend(text_of(story.keyframes[-1][1]))
        return story

    monkeypatch.setattr(reel, "run_session_cached", unexpected_run)
    monkeypatch.setattr(reel, "plan_shell", capture_story)
    render_reel(
        ReelConfig(
            output=tmp_path / "frame.png",
            script="echo one\necho two",
            style="terminal",
            prompt="me@box",
            workdir=tmp_path / "demo",
            run=run,
            fake_output=fake_output,
            session_cache=tmp_path / "session.json",
            size=(270, 480),
            preview=True,
        )
    )
    prompt = "me@box ~/demo> "
    assert lines == [prompt + "echo one", prompt + "echo two", *expected, prompt]


def test_terminal_reel_rejects_bad_input(tmp_path):
    base = dict(output=tmp_path / "f.png", style="terminal", preview=True)
    with pytest.raises(ValueError, match="no commands"):
        render_reel(ReelConfig(script="# only a note", **base))
    with pytest.raises(ValueError, match="preroll"):
        render_reel(ReelConfig(script="ls", preroll=2, **base))
    with pytest.raises(ValueError, match="modern"):
        render_reel(ReelConfig(script="ls", show_lines="1", **base))
    with pytest.raises(ValueError, match="pattern"):
        render_reel(ReelConfig(script="ls", highlights=("(|good|x",), **base))


def test_small_preview_fits_caption_and_question_above_footer():
    question = "What would you change about this code?"
    story = plan_of([step("echo hi", "hi\n")], ask=question)
    renderer = ShellRenderer(
        THEME,
        (270, 480),
        story,
        [],
        1,
        title="Can you spot the *difference* between these two?",
        ask=question,
        footer="@example",
    )
    sprite = renderer._ask_sprite
    assert sprite.width <= renderer.width - 2 * renderer.margin
    assert renderer.caption_bottom + 8 + sprite.height <= 480 * 0.81
    assert renderer.frame(story.duration - 1).size == (270, 480)


def test_out_of_range_highlight_fails_before_running(tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("The highlight should be checked first")

    monkeypatch.setattr(reel, "run_session_cached", unexpected)
    with pytest.raises(ValueError, match="number of commands"):
        render_reel(
            ReelConfig(
                output=tmp_path / "frame.png",
                script="echo hi",
                style="terminal",
                highlights=("2:hi|good|yes",),
                preview=True,
            )
        )
