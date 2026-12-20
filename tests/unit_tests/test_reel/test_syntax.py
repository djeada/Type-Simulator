import sys

import pytest

from type_simulator.reel.syntax import colorize, is_source_file, validate_language
from type_simulator.reel.themes import get_theme

THEME = get_theme("aurora")


def assert_tokens(source, colors, expected):
    assert len(colors) == len(source)
    for token, key in expected.items():
        start = source.index(token)
        assert colors[start : start + len(token)] == [THEME.syntax[key]] * len(token)


@pytest.mark.parametrize("filename", ["", "memo.txt", "snippet.unrecognized"])
def test_auto_falls_back_to_general_highlighting(filename):
    source = 'if sum(0x10) >= 1.5: return "a // b" /* x */ # 123'
    assert not is_source_file(filename)
    colors = colorize(source, filename, THEME)
    assert colors == colorize(source, "test.py", THEME, "general")
    assert_tokens(
        source,
        colors,
        {
            "if": "Keyword",
            "sum": "Name.Function",
            "0x10": "Number",
            ">=": "Operator",
            "1.5": "Number",
            '"a // b"': "String",
            "/* x */": "Comment",
            "# 123": "Comment",
        },
    )


@pytest.mark.parametrize(
    "filename,alias,source,expected",
    [
        (
            "f.py",
            "python",
            "@cache\ndef f(x):\n    return len(items(x))",
            {
                "@cache": "Name.Decorator",
                "len": "Name.Builtin",
                "items": "Name.Function",
            },
        ),
        (
            "a.js",
            "js",
            "const result = fetchData(`hello`);",
            {"const": "Keyword", "fetchData": "Name.Function", "`hello`": "String"},
        ),
        (
            "main.cpp",
            "C++",
            "#include <cmath>\nint main() { round(0.5); } // last",
            {
                "#include": "Keyword",
                "<cmath>": "String",
                "int": "Keyword.Type",
                "round": "Name.Function",
                "// last": "Comment",
            },
        ),
    ],
)
def test_filename_and_explicit_alias_agree(filename, alias, source, expected):
    assert is_source_file(filename)
    validate_language(alias)
    colors = colorize(source, filename, THEME)
    assert colors == colorize(source, "wrong.sh", THEME, alias)
    assert_tokens(source, colors, expected)


def test_shebang_for_extensionless_input_preserves_character_offsets():
    source = '#!/usr/bin/env python3\r\n\tprint("π", 42)\r\n'
    colors = colorize(source, "demo", THEME)
    assert_tokens(
        source, colors, {"print": "Name.Builtin", '"π"': "String", "42": "Number"}
    )


def test_off_and_invalid_language():
    assert colorize("x = 2", "demo.py", THEME, "none") == [None] * 5
    with pytest.raises(ValueError, match="--language"):
        validate_language("not-a-language")


def test_auto_still_colors_snippets_without_pygments(monkeypatch):
    monkeypatch.setitem(sys.modules, "pygments.lexers", None)
    colors = colorize("return 3", "demo.py", THEME)
    assert_tokens("return 3", colors, {"return": "Keyword", "3": "Number"})
    with pytest.raises(ValueError, match="requires Pygments"):
        validate_language("python")
