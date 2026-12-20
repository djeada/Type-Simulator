"""Theme-aware source highlighting shared by the reel renderers."""

import re
from typing import List, Optional

from type_simulator.reel.themes import RGB, Theme

# Short snippets rarely contain enough context for reliable language guessing.
# Match whole strings/comments first so their contents cannot be recolored.
_GENERAL = re.compile(
    r"""(?P<Comment>\#.*|//.*|/\*[\s\S]*?(?:\*/|\Z))
       |(?P<String>(?P<quote>["'`])(?:\\.|(?!(?P=quote))[^\\\r\n])*(?:(?P=quote)|$))
       |(?P<Number>\b(?:0x[\da-fA-F_]+|0b[01_]+|\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?)\b)
       |(?P<Keyword>\b(?:as|async|await|break|case|catch|class|const|continue|def|do|
            else|enum|export|false|finally|fn|for|from|function|if|import|in|let|
            new|null|return|static|struct|switch|throw|true|try|var|while|yield|
            False|None|True)\b)
       |(?P<Type>\b(?:bool|char|double|float|int|long|short|str|string|void)\b)
       |(?P<Name>\b[^\W\d]\w*(?=[ \t]*\())
       |(?P<Operator>[-+*/%<>=!&|^~?:])""",
    re.VERBOSE | re.MULTILINE,
)
_CALL = re.compile(r"[ \t]*\(")

# Token families that would otherwise be absent or too dim in many themes.
_FALLBACK = {
    "Type": "Keyword.Type",
    "Comment.Preproc": "Keyword",
    "Comment.PreprocFile": "String",
    "Name.Tag": "Keyword",
    "Name.Attribute": "Name.Builtin",
    "Name.Namespace": "Name.Builtin",
    "Name.Class": "Name.Builtin",
    "Name.Decorator": "Name.Function",
}


def _lexer_class(language: str, filename: str = "", script: str = ""):
    if language in ("general", "none"):
        return None
    try:
        from pygments.lexers import (
            find_lexer_class_by_name,
            find_lexer_class_for_filename,
        )
        from pygments.util import ClassNotFound, shebang_matches
    except ImportError:
        if language == "auto":
            return None
        raise ValueError(f"--language {language} requires Pygments") from None

    if language != "auto":
        try:
            return find_lexer_class_by_name(language)
        except ClassNotFound:
            raise ValueError(
                f"Unknown --language '{language}'. Use auto, general, none or a "
                "Pygments alias such as python, javascript or cpp."
            ) from None

    if filename:
        lexer = find_lexer_class_for_filename(filename, script)
        if lexer and "text" not in lexer.aliases:
            return lexer
    if script.startswith("#!"):
        for pattern, alias in (
            (r"python[\d.]*", "python"),
            (r"node(?:js)?", "javascript"),
            (r"(?:ba|da|z|k)?sh", "bash"),
        ):
            if shebang_matches(script, pattern):
                return find_lexer_class_by_name(alias)
    return None


def validate_language(language: str) -> None:
    """Reject invalid overrides before running a script or command."""
    _lexer_class(language.lower())


def is_source_file(filename: str) -> bool:
    """Whether a file listing has a specific lexer beyond plain text."""
    return _lexer_class("auto", filename) is not None


def _tokens(script: str, lexer):
    if lexer is None:
        for match in _GENERAL.finditer(script):
            yield match.start(), match.lastgroup, match.group()
        return
    # Keep offsets even with CRLF, tabs and a BOM. Some lexers need the final
    # newline to recognize line comments, particularly C and C++.
    for pos, token, value in lexer().get_tokens_unprocessed(script + "\n"):
        if token and token[0] == "Literal":
            token = token[1:]
        yield pos, ".".join(token), value


def colorize(
    script: str, filename: str, theme: Theme, language: str = "auto"
) -> List[Optional[RGB]]:
    """One color per source character, or None to use the normal foreground."""
    colors: List[Optional[RGB]] = [None] * len(script)
    language = language.lower()
    if language == "none":
        return colors
    lexer = _lexer_class(language, filename, script)
    for pos, kind, value in _tokens(script, lexer):
        end = min(pos + len(value), len(script))
        # Python, JavaScript and C++ commonly tag calls as plain identifiers.
        if kind in ("Name", "Name.Other") and _CALL.match(script, end):
            kind = "Name.Function"
        while kind and kind not in theme.syntax:
            kind = _FALLBACK.get(kind, kind.rpartition(".")[0])
        if kind:
            colors[pos:end] = [theme.syntax[kind]] * (end - pos)
    return colors
