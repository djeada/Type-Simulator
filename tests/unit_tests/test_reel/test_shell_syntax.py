import pytest

from type_simulator.reel import shell
from type_simulator.reel.themes import get_theme

THEME = get_theme("fish")
COLORS = shell.shell_colors(THEME)


def plan(command, *chunks, **kwargs):
    step = shell.StepRun(command, frozenset(), list(enumerate(chunks)), 0)
    return shell.plan_shell([step], COLORS, THEME.ansi, "$ ", theme=THEME, **kwargs)


def output(story):
    return [runs for _, runs in story.keyframes[-1][1].lines[1:-1]]


@pytest.mark.parametrize(
    "command, source",
    [
        ("cat 'my file.py'", "def foo():"),
        ("head -n 2 app.js", "const count = 1;"),
        ("tail -10 main.cpp", "return 42;"),
    ],
)
def test_auto_colors_source_listings_only(command, source):
    lines = output(plan(command, source, preroll=1))
    assert "".join(run[0] for run in lines[0]) == source
    assert lines[0][0][1] == THEME.syntax["Keyword"]
    assert output(plan(command, source, language="none")) == [
        ((source, COLORS.fg, False, False),)
    ]


def test_chunked_listing_preserves_text_and_timing_and_lexes_once(monkeypatch):
    calls = []
    colorize = shell.colorize

    def record(text, *args):
        calls.append(text)
        return colorize(text, *args)

    monkeypatch.setattr(shell, "colorize", record)
    args = ("cat demo.py", "de", "f foo():\r", "\n\treturn 4", "2\r\n")
    story = plan(*args)
    plain = plan(*args, language="none")
    assert calls == ["def foo():\n\treturn 42\n"]
    assert [t for t, _ in story.keyframes] == [t for t, _ in plain.keyframes]
    lines = output(story)
    assert ["".join(r[0] for r in line) for line in lines] == [
        "def foo():",
        "        return 42",
    ]
    assert lines[1][-1][:2] == ("42", THEME.syntax["Number"])
    partial = next(f for _, f in story.keyframes if len(f.lines) > 1)
    assert partial.lines[1][1] == (("de", THEME.syntax["Keyword"], False, False),)


@pytest.mark.parametrize("language", ["general", "python"])
def test_explicit_language_colors_plain_output_but_keeps_ansi(language):
    for cmd in ("echo 42", "cat notes.txt", "cat a.py | grep 42", "cat a.js b.py"):
        assert output(plan(cmd, "42")) == [(("42", COLORS.fg, False, False),)]
        runs = output(plan(cmd, "42", language=language))[0]
        assert runs[0][:2] == ("42", THEME.syntax["Number"])
    colored = plan("cat a.py", "\x1b[31m42\x1b[0m", language=language)
    assert output(colored) == [(("42", THEME.ansi[1], False, False),)]
