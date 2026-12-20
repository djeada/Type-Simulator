import shutil

import pytest

from type_simulator.reel import ReelConfig, render_reel
from type_simulator.reel.story import (
    Highlight,
    Measurement,
    code_view,
    parse_highlight,
    parse_ranges,
    plan,
    ratio_badge,
    split_output,
)

SCRIPT = "def a():\n    x = 1\n    y = 2\n\nz = x + y"
requires_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None, reason="ffmpeg not installed"
)


def test_line_ranges_are_checked():
    assert parse_ranges("1-2,4", 5) == [(1, 2), (4, 4)]
    for bad in ("0", "3-2", "6", "a-b"):
        with pytest.raises(ValueError):
            parse_ranges(bad, 5)


def test_highlight_spec_keeps_pipes_in_the_code_token():
    assert parse_highlight("2-3|bad|Slow|a || b", 5) == Highlight(
        2, 3, "bad", "Slow", "a || b"
    )
    for bad in ("2|red|x", "2|bad|", "2|bad", "1,3|bad|x"):
        with pytest.raises(ValueError):
            parse_highlight(bad, 5)


def test_code_view_dedents_and_maps_colors_back_to_the_script():
    view = code_view(SCRIPT, "2-3,5")
    # common indent is 0 because of line 5, so nothing is cut
    assert view.rows == ("    x = 1", "    y = 2", "", "z = x + y")
    view = code_view(SCRIPT, "2-3")
    assert view.rows == ("x = 1", "y = 2")
    assert [SCRIPT[o : o + 5] for o in view.offsets] == ["x = 1", "y = 2"]


def test_each_highlight_plays_once_its_lines_are_typed():
    view = code_view(SCRIPT, "2-3,5")
    highlights = [Highlight(5, 5, "good", "sum"), Highlight(2, 3, "bad", "values")]
    story = plan(view, highlights, "run", "result", "why?", seed=1)

    kinds = [p.kind for p in story.phases]
    assert kinds == [
        "hook",
        "type",
        "focus",
        "type",
        "focus",
        "run",
        "result",
        "ask",
        "outro",
    ]
    first, second = (p for p in story.phases if p.kind == "focus")
    assert (first.highlight, second.highlight) == (1, 0)
    assert story.typed_at(first.start) == len("    x = 1\n    y = 2")
    assert story.typed_at(second.start) == len(view.text)
    assert story.typed_at(0) == 0


def test_code_hook_starts_with_the_first_range_on_screen():
    view = code_view(SCRIPT, "2-3,5")
    story = plan(view, [], None, "code", None)

    assert story.typed_at(0) == len("    x = 1\n    y = 2")
    assert [p.kind for p in story.phases] == ["hook", "type", "outro"]


def test_duration_scales_the_whole_reel():
    story = plan(code_view(SCRIPT), [], "run", "result", None, duration=12)

    assert story.duration == 12
    assert story.phases[-1].end == pytest.approx(12)


def test_highlighting_a_hidden_line_is_rejected():
    with pytest.raises(ValueError, match="not shown"):
        plan(
            code_view(SCRIPT, "2-3"),
            [Highlight(5, 5, "bad", "x")],
            None,
            "code",
            None,
        )


def test_output_with_one_unit_becomes_a_comparison():
    found, rest = split_output(["same sum", "vector: 108 ms", "list: 3,450 ms"])

    assert [(m.label, m.value) for m in found] == [("vector", 108), ("list", 3450)]
    assert rest == ["same sum"]
    assert ratio_badge(found) == "31× slower"
    assert split_output(["a: 1 ms", "b: 2 s"])[0] == []
    assert split_output(["answer: 42"])[0] == []


def test_ratio_badge_only_claims_what_the_unit_supports():
    def pair(a, b, unit):
        return [Measurement("a", a, str(a), unit), Measurement("b", b, str(b), unit)]

    assert ratio_badge(pair(12, 8, "bytes")) == "1.5× bigger"
    assert ratio_badge(pair(21, 1, "requests")) is None
    assert ratio_badge(pair(0, 5, "ms")) is None


@pytest.mark.parametrize("hook", ["result", "code"])
@pytest.mark.parametrize("preview", [True, pytest.param(False, marks=requires_ffmpeg)])
def test_modern_reel_renders_every_part(tmp_path, hook, preview):
    from PIL import Image

    out = tmp_path / ("frame.png" if preview else "reel.mp4")
    config = ReelConfig(
        output=out,
        script="print('a: 30 ms')\nprint('b: 1 ms')",
        filename="t.py",
        style="modern",
        theme="aurora",
        title="Why is *this* 30x slower?",
        footer="@me",
        highlights=("1|bad|slow one|print", "2|good|fast one"),
        hook=hook,
        choices=("1", "2"),
        ask="Why?",
        size=(270, 480),
        fps=5,
        music=None,
        preview=preview,
    )
    result = render_reel(config)
    assert result.exit_code == 0
    if preview:
        assert result.frames == 1 and Image.open(out).size == (270, 480)
    else:
        assert result.frames > 5 * 10 and out.stat().st_size > 0


@pytest.mark.parametrize(
    "extra, message",
    [
        ({"style": "fancy"}, "Unknown style"),
        ({"highlights": ("1|bad|x",)}, "need --style modern"),
        ({"style": "modern", "filename": "a.html"}, "browser or LaTeX"),
    ],
)
def test_unusable_options_are_rejected(tmp_path, extra, message):
    config = ReelConfig(output=tmp_path / "f.png", script="x = 1", preview=True)
    for name, value in {"filename": "a.py", **extra}.items():
        setattr(config, name, value)
    with pytest.raises(ValueError, match=message):
        render_reel(config)


def test_cues_start_each_step_on_time_and_fit_the_typing_before_it():
    view = code_view(SCRIPT, "2-3,5")
    highlights = [Highlight(2, 3, "bad", "values"), Highlight(5, 5, "good", "sum")]
    cues = {"focus1": 3, "result": 6, "focus2": 11, "ask": 13, "end": 15}
    story = plan(view, highlights, "run", "result", "why?", cues=cues)

    starts = {(p.kind, p.highlight): p.start for p in story.phases}
    assert starts[("focus", 0)] == 3 and starts[("focus", 1)] == 11
    assert starts[("result", -1)] == 6 and starts[("ask", -1)] == 13
    assert story.duration == 15
    assert story.typed_at(3) == len("    x = 1\n    y = 2")
    assert story.typed_at(11) == len(view.text)
    # the result must not reveal code that a later highlight still has to type
    assert story.typed_at(6) < len(view.text)
    assert all(a.end == b.start for a, b in zip(story.phases, story.phases[1:]))


@pytest.mark.parametrize(
    "cues",
    [
        {"focus1": 3, "end": 9},
        {"focus1": 3, "result": 3.1, "end": 9},
        {"focus1": 0.4, "result": 5, "end": 9},
    ],
)
def test_impossible_or_incomplete_cues_are_rejected(cues):
    view = code_view(SCRIPT, "2-3")
    with pytest.raises(ValueError):
        plan(view, [Highlight(2, 3, "bad", "x")], "run", "result", None, cues=cues)


def test_counts_compare_across_singular_and_plural():
    found, _ = split_output(["no reserve: 21 blocks", "reserve: 1 block"])

    assert len(found) == 2 and ratio_badge(found) == "21× more"


@requires_ffmpeg
def test_question_without_a_run_still_renders(tmp_path):
    config = ReelConfig(
        output=tmp_path / "q.mp4",
        script="x = 1",
        filename="t.py",
        style="modern",
        ask="Why?",
        run=False,
        size=(270, 480),
        fps=5,
        music=None,
    )
    assert render_reel(config).frames > 10


def test_cued_typing_speeds_up_so_that_a_label_can_be_read():
    script = "a = 1\n" + "b = 2  # a fairly long second line to type\n" * 2
    view = code_view(script.rstrip())
    highlights = [Highlight(1, 1, "bad", "read me"), Highlight(3, 3, "good", "x")]
    story = plan(
        view, highlights, None, "code", None, cues={"focus1": 2, "focus2": 6, "end": 8}
    )
    held = next(p for p in story.phases if p.kind == "focus")

    assert held.end - held.start >= 2.2 - 1e-9
