"""Run the typed script for real and record when each piece of output arrived."""

import codecs
import logging
import os
import shlex
import shutil
import signal
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

logger = logging.getLogger(__name__)

# Interpreter used for a file extension when the script has no shebang
INTERPRETERS = {
    ".py": "python3",
    ".sh": "bash",
    ".bash": "bash",
    ".zsh": "zsh",
    ".js": "node",
    ".mjs": "node",
    ".ts": "npx tsx",
    ".rb": "ruby",
    ".pl": "perl",
    ".php": "php",
    ".lua": "lua",
    ".r": "Rscript",
}


@dataclass
class RunResult:
    # (seconds since start, decoded output chunk)
    chunks: List[Tuple[float, str]] = field(default_factory=list)
    exit_code: Optional[int] = None
    timed_out: bool = False
    duration: float = 0.0


# Compiled languages: compile, then run the binary
COMPILERS = {
    ".c": "gcc {file} -o {stem} -lm && ./{stem}",
    ".cpp": "g++ {file} -o {stem} && ./{stem}",
    ".cc": "g++ {file} -o {stem} && ./{stem}",
    ".rs": "rustc {file} -o {stem} && ./{stem}",
    ".go": "go run {file}",
    ".tex": "pdflatex -interaction=nonstopmode {file}",
}


def validate_filename(filename: Optional[str]) -> None:
    """Keep scripts and web pages created for a reel in their temporary folder."""
    if filename and (Path(filename).name != filename or filename == ".."):
        raise ValueError("--filename must be a file name without a directory")


def default_run_command(filename: str, text: str) -> str:
    """
    Pick the command a user would type to run `filename`, e.g. 'python3 hack.py'.
    """
    ext = Path(filename).suffix.lower()
    name = shlex.quote("./" + filename if filename.startswith("-") else filename)
    if ext in COMPILERS:
        return COMPILERS[ext].format(file=name, stem=shlex.quote(Path(filename).stem))
    if ext in INTERPRETERS:
        return f"{INTERPRETERS[ext]} {name}"
    if _shebang(text):
        return f"./{shlex.quote(filename)}"
    return f"bash {name}"


def _shebang(text: str) -> Optional[str]:
    first = text.splitlines()[0] if text else ""
    return first[2:].strip() if first.startswith("#!") else None


def exec_command(display_command: str, script: Path, text: str) -> str:
    """
    The command actually executed. './script' is shown on screen, but if the
    file isn't executable it is run through its shebang interpreter instead.
    """
    if display_command.startswith("./") and not os.access(script, os.X_OK):
        interpreter = _shebang(text) or "bash"
        return f"{interpreter} {shlex.quote(str(script))}"
    return display_command


def run_script(
    command: str,
    cwd: Path,
    timeout: float,
    columns: int,
    rows: int,
    extra_env: Optional[dict] = None,
    use_pty: bool = False,
) -> RunResult:
    """
    Execute `command` in `cwd`, capturing stdout+stderr chunks with timestamps.
    The process is killed after `timeout` seconds. With `use_pty` the command runs
    on a pseudo-terminal of columns x rows, as in a real terminal window: tools
    print their colors and line-buffer their output (POSIX only).
    """
    env = dict(os.environ)
    env.update(
        {
            "TERM": "xterm-256color",
            "COLUMNS": str(columns),
            "LINES": str(rows),
            "PYTHONUNBUFFERED": "1",
            "FORCE_COLOR": "1",
            "CLICOLOR_FORCE": "1",
        }
    )
    env.update(extra_env or {})
    logger.info("Running script: %s (cwd=%s)", command, cwd)
    result = RunResult()
    start = time.monotonic()
    # Through a shell when possible, so commands like 'gcc x.c && ./x' work
    bash = shutil.which("bash")
    argv = [bash, "-c", command] if bash else shlex.split(command)
    master_fd = None
    sink = subprocess.PIPE
    if use_pty and os.name == "posix":
        import fcntl
        import pty
        import struct
        import termios

        master_fd, slave_fd = pty.openpty()
        fcntl.ioctl(
            slave_fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0)
        )
        sink = slave_fd
    proc = subprocess.Popen(
        argv,
        cwd=str(cwd),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=sink,
        stderr=subprocess.STDOUT if master_fd is None else sink,
        start_new_session=hasattr(os, "killpg"),
    )
    if master_fd is not None:
        os.close(sink)

    def reader() -> None:
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        fd = master_fd if master_fd is not None else proc.stdout.fileno()
        while True:
            try:
                data = os.read(fd, 4096)
            except OSError:  # the pseudo-terminal reports EIO once the program ends
                break
            if not data:
                break
            text = decoder.decode(data)
            if text:
                result.chunks.append((time.monotonic() - start, text))
        tail = decoder.decode(b"", final=True)
        if tail:
            result.chunks.append((time.monotonic() - start, tail))

    thread = threading.Thread(target=reader, daemon=True)
    thread.start()
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        logger.warning("Script still running after %ss; stopping it", timeout)
        if hasattr(os, "killpg"):
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
        proc.wait()
        result.timed_out = True
    thread.join(timeout=2)
    if master_fd is not None:
        os.close(master_fd)
    else:
        proc.stdout.close()
    result.exit_code = proc.returncode
    result.duration = time.monotonic() - start
    logger.info(
        "Script finished with code %s in %.2fs (%d output chunks)",
        result.exit_code,
        result.duration,
        len(result.chunks),
    )
    return result
