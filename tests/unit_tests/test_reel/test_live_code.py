"""`@write FILE` in a session types the file on screen before later commands use it."""

import pytest

from type_simulator.reel.shell import plan_shell, run_session, shell_colors
from type_simulator.reel.themes import get_theme

CODE = "int main() {\n  return 0;\n}\n"


def _story(tmp_path, cues=None, code=CODE):
    (tmp_path / "a.cpp").write_text(code, encoding="utf-8")
    steps = run_session(["@write a.cpp", "cat a.cpp"], tmp_path, 40, 19)
    theme = get_theme("fish")
    story = plan_shell(
        steps, shell_colors(theme), theme.ansi, "$ ", theme=theme, cues=cues
    )
    return steps, story


def _text(frame):
    return "\n".join("".join(run[0] for run in runs) for _, runs in frame.lines)


def test_file_is_typed_progressively_and_not_overwritten(tmp_path):
    steps, story = _story(tmp_path)
    screens = [_text(f) for t, f in story.keyframes if t <= story.step_end[0]]
    assert "$ cat > a.cpp\ni" in screens
    assert "$ cat > a.cpp\nint main() {\n  return 0" in screens
    assert screens[-1].startswith("$ cat > a.cpp\n" + CODE)
    # the later command still sees the whole file
    assert "return 0" in "".join(text for _, text in steps[1].chunks)


def test_typing_is_squeezed_to_the_next_command(tmp_path):
    code = CODE * 6
    _, slow = _story(tmp_path, code=code)
    _, fast = _story(tmp_path, cues={"cmd2": 5.0}, code=code)
    assert fast.step_end[0] < slow.step_end[0]
    assert fast.step_start[1] == pytest.approx(5.0)


def test_missing_file_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        run_session(["@write nope.cpp"], tmp_path, 40, 19)
