# Type-Simulator

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python Version](https://img.shields.io/badge/python-3.7%2B-blue)](https://www.python.org/downloads/)
[![Version](https://img.shields.io/badge/version-2.2.0-green)](https://github.com/djeada/Type-Simulator)

**Type-Simulator** is a versatile Python tool for automating human-like typing in any text editor or input field. Whether you're creating demos, running automated tutorials, or stress-testing text-based applications, Type-Simulator lets you control keyboard inputs with precision and randomness for a natural effect.

## 🆕 What's New in v2.2.0

- **🎬 Reel Mode**: Render vertical videos for Reels/Shorts/TikTok: your script is typed into vim, saved, executed for real, with keyboard sounds and a generated royalty-free soundtrack (see [Reel Mode](#5-reel-mode---mode-reel))
- **📄 LaTeX reels**: `.tex` files are typed above a live PDF preview that recompiles after every line
- **🌐 Web page reels**: HTML/JS files are typed in vim and then shown live in a browser window, recorded frame-perfectly with headless Chromium
- **Macros in Direct Mode**: `{REPEAT}`, `{LOOP}`, `{COUNTER}`, `{DATE}`, `{NL}`, `{TAB}`, variables etc. are now expanded when writing to a file (keys, mouse actions and waits are ignored)
- **Profile Pauses**: Profiles now add their micro-pauses between words, not just speed and variance
- **Counter Actions Fixed**: `{COUNTER_name_init_5}`, `{COUNTER_name_get}` etc. are parsed correctly
- **Fixes**: `{MOUSE_CLICK_*}` no longer crashes, `--pre-launch-cmd` is honored, `--dry-run` actually validates files/editors and reports macro problems without needing a display, an explicit `--input` takes priority over piped stdin

## What's New in v2.1.0

- **5 New Typing Profiles**: `programmer`, `storyteller`, `casual`, `expert`, `nervous`
- **Enhanced Macro System**: New commands including `{DATE}`, `{TIME}`, `{DATETIME}`, `{COUNTER}`, `{LOOP}`, `{NL}`, `{TAB}`
- **Improved Statistics**: Detailed character breakdown with emoji indicators
- **Headless Direct Mode**: Now works without DISPLAY environment variable
- **Better CLI Experience**: Enhanced help output with examples and profile details

## 📑 Table of Contents

- [What's New](#-whats-new-in-v220)
- [Features](#-features)
- [System Requirements](#-system-requirements)
- [Installation](#-installation)
- [Quick Start](#-quick-start)
- [Usage](#-usage)
  - [Basic Examples](#basic-examples)
  - [Command Line Options](#command-line-options)
- [Typing Modes](#-typing-modes)
- [Typing Profiles](#-typing-profiles)
- [Macro Commands](#-macro-commands)
  - [Text Control Macros](#text-control-macros)
  - [Timing Macros](#timing-macros)
  - [Mouse Control Macros](#mouse-control-macros)
  - [Keyboard Macros](#keyboard-macros)
  - [Variable Macros](#variable-macros)
  - [Date/Time Macros](#datetime-macros)
  - [Loop Macros](#loop-macros)
  - [Counter Macros](#counter-macros)
  - [Formatting Macros](#formatting-macros)
- [Build & Distribution](#-build--distribution)
- [Advanced Usage](#-advanced-usage)
- [Troubleshooting](#-troubleshooting)
- [Contributing](#-contributing)
- [License](#-license)

## 🚀 Features

- **Human-Like Typing**: Configurable speed and variance simulate real typing habits
- **10 Typing Profiles**: Pre-built profiles for different scenarios including human, fast, slow, robotic, programmer, expert, and more
- **Editor Agnostic**: Works with any text editor or input field
- **Flexible Input**: Accept text from command line, files, or STDIN
- **Multiple Modes**: 
  - **GUI Mode**: Drive a full editor (e.g., vim, gedit) under Xvfb for headless CI
  - **Terminal Mode**: Open a terminal emulator for shell-driven typing
  - **Direct Mode**: Write text straight to a file without a GUI (no DISPLAY required)
  - **Focus Mode**: Type directly into the currently focused window
  - **Reel Mode**: Render a 1080×1920 video of code being typed and run, ready for Reels/Shorts
- **Powerful Macro System**: Support for repeat blocks, loops, random text, speed changes, variables, waits, mouse actions, key combinations, date/time, counters, and formatting
- **Statistics**: Get detailed typing statistics including WPM, character breakdown, and duration
- **Dry Run**: Validate input without executing actions
- **Verbose Logging**: Adjustable log levels (DEBUG, INFO, WARNING, ERROR) for troubleshooting

## 🖥️ System Requirements

- **Python**: 3.7 or higher
- **Operating System**: Linux, macOS, or Windows
- **For GUI/Terminal modes on Linux**: 
  - `xvfb` - Virtual framebuffer for headless operation
  - `xterm` - Terminal emulator (default)
  - `xdotool` - X11 automation tool
  - `xfonts-base` - Basic X11 fonts
- **For reel mode**: `ffmpeg` (no display needed); for HTML/JS reels also [Playwright](https://playwright.dev/python/) with Chromium; for LaTeX reels a TeX distribution and poppler-utils

## 📦 Installation

### 1. Clone the Repository

```bash
git clone https://github.com/djeada/Type-Simulator.git
cd Type-Simulator
```

### 2. Install Python Dependencies

```bash
pip install -r requirements.txt
```

**Key dependencies include:**
- PyAutoGUI - Cross-platform GUI automation
- python3-xlib - Python X11 library (Linux)
- Pillow - Python Imaging Library
- Pygments - language-specific syntax highlighting for reels
- pyperclip - Clipboard access
- PyGetWindow, PyMsgBox, PyRect, PyScreeze - GUI automation components
- pytweening - Tweening/easing functions
- MouseInfo - Mouse position information

See `requirements.txt` for the complete list of dependencies.

### 3. Install System Packages (Linux)

For GUI and terminal modes on Linux, install these system packages:

```bash
# Ubuntu/Debian
sudo apt-get update && sudo apt-get install -y xvfb xterm xdotool xfonts-base

# Fedora/RHEL
sudo dnf install -y xorg-x11-server-Xvfb xterm xdotool xorg-x11-fonts-misc

# Arch Linux
sudo pacman -S xorg-server-xvfb xterm xdotool xorg-fonts-misc
```

## ⚡ Quick Start

Here's the simplest way to get started:

```bash
# Write "Hello, World!" to a file
python -m src.main --mode direct --output hello.txt --input "Hello, World!"

# Type into the currently focused window
python -m src.main --mode focus --input "This text will be typed!"

# Use a typing profile for natural typing
python -m src.main --mode focus --input "Natural typing" --profile human

# Type content from a file
python -m src.main --mode direct --output result.txt --input demo/demo_type_text.txt
```

## 💻 Usage

### Basic Examples

```bash
# Direct mode - Write to file with custom speed
python -m src.main --mode direct --output demo.txt --input "Hello, World!" --speed 0.1

# Focus mode - Type into active window with a profile
python -m src.main --mode focus --input "Fast typing demo" --profile fast

# Terminal mode - Execute shell commands
python -m src.main --mode terminal --input "ls -la"

# GUI mode - Open an editor and type
python -m src.main --mode gui --editor-script "gedit" --input "Text in gedit"

# Read from STDIN (pipe mode)
echo "Piped text" | python -m src.main --mode direct --output output.txt

# Show statistics after typing
python -m src.main --mode direct --output demo.txt --input "Test text" --stats

# Dry run - Validate without executing
python -m src.main --mode direct --output demo.txt --input "{REPEAT_3}Test{/REPEAT}" --dry-run

# List available profiles
python -m src.main --list-profiles
```

### Command Line Options

```
usage: type_simulator [-h] [-e EDITOR_SCRIPT] [--mode {gui,terminal,direct,focus}]
                      [-s SPEED] [-v VARIANCE] [-p PROFILE] [-i INPUT] [-o OUTPUT]
                      [--log-level {DEBUG,INFO,WARNING,ERROR}] [-w WAIT]
                      [--pre-launch-cmd CMD] [-V] [--dry-run] [--stats]
                      [--list-profiles]

Options:
  -h, --help            Show help message and exit
  -e, --editor-script   Command to open the editor (default: 'xterm -e vi')
  --mode                Typing mode: gui, terminal, direct, or focus
  -s, --speed           Typing speed in seconds per character
  -v, --variance        Random variation in typing speed
  -p, --profile         Use a preset typing profile
  -i, --input           Input text or file path to type
  -o, --output          Output file path (required for direct mode)
  --log-level           Logging verbosity (default: INFO)
  -w, --wait            Seconds to wait after typing before closing
  --pre-launch-cmd      Command to run before typing starts
  -V, --version         Show version and exit
  --dry-run             Validate input without executing
  --stats               Show typing statistics after completion
  --list-profiles       List available typing profiles
```

## 🎯 Typing Modes

Type-Simulator supports five different modes:

### 1. Direct Mode (`--mode direct`)

Writes text directly to a file without any GUI interaction. Fastest mode, ideal for generating text files.

**Required:** `--output` flag to specify destination file

Macros that produce text are expanded before writing; keyboard shortcuts, mouse actions and `{WAIT_N}` are skipped.

```bash
python -m src.main --mode direct --output result.txt --input "Direct write"
python -m src.main --mode direct --output list.txt --input "{LOOP_3}Item {COUNTER}{NL}{/LOOP}"
```

### 2. Focus Mode (`--mode focus`)

Types into the currently focused window using platform-specific automation tools. Works across different applications and platforms.

**Best for:** Live demos, presentations, automated data entry

```bash
python -m src.main --mode focus --input "Types into active window"
```

### 3. Terminal Mode (`--mode terminal`)

Opens a terminal emulator and types the input as shell commands. Useful for automating command-line operations.

**Best for:** Shell command demonstrations, CLI tutorials

```bash
python -m src.main --mode terminal --input "echo 'Hello from terminal!'"
```

### 4. GUI Mode (`--mode gui`)

Launches a full text editor and types into it. Can run headlessly using Xvfb for CI/CD pipelines.

**Best for:** Editor-specific demonstrations, vim tutorials, headless CI testing

```bash
python -m src.main --mode gui --editor-script "gedit" --input "Text in editor"
python -m src.main --mode gui --editor-script "xterm -e vim" --input "Vim commands"
```

### 5. Reel Mode (`--mode reel`)

Renders a vertical video (1080×1920, H.264 + AAC) for Instagram Reels, YouTube Shorts or TikTok. A terminal window types `vim <file>`, your script is typed in with syntax highlighting, saved with `:wq`, then **actually executed**, and its output (ANSI colors, `\r` progress bars) scrolls by. Keyboard clicks and a generated synthwave track play underneath.

Pillow draws the frames without a display or screen recorder. Videos need `ffmpeg`. PNG previews work without it. **A preview can still run the input.** Use `--no-run` to show code without executing it.

<p align="center">
  <img src="demo/reel/preview.png" width="240" alt="Classic reel in vim">
  <img src="demo/reel/modern.png" width="240" alt="Modern reel showing a Python question with three choices">
  <img src="demo/reel/terminal.png" width="240" alt="Terminal reel listing and running the same Python source">
</p>

```bash
# Python "hacker" reel that lasts ~30 seconds
python -m src.main --mode reel --input demo/reel/hack.py --output reel.mp4 \
    --title "Hacking the mainframe in 30 seconds" --footer "@yourhandle" --duration 30

# Another theme, your own prompt and music track
python -m src.main --mode reel --input scan.sh --output scan.mp4 \
    --theme dracula --prompt "neo@matrix" --music ~/music/track.mp3 --music-volume 0.25

# Quick look at the layout without rendering the whole video
python -m src.main --mode reel --input hack.py --output frame.png --title "Test" --preview
```

| Option | Description |
|--------|-------------|
| `--title`, `--subtitle`, `--footer` | Text above and below the terminal |
| `--theme` | `hacker` (classic default, green with scanlines), `dracula`, `monokai`, `nord`, `aurora` (modern default), `fish` (terminal default) |
| `--language` | Syntax highlighting with `auto` (default), `general`, `none` or a Pygments alias such as `python`, `javascript` or `cpp` |
| `--style` | `classic` (default), `modern` or `terminal` (see below) |
| `--show-lines`, `--hook`, `--choices` | Modern style only |
| `--highlight`, `--ask`, `--cues` | Modern and terminal styles |
| `--preroll`, `--workdir`, `--highlight-hold`, `--session-cache`, `--mascot` | Terminal style only |
| `--prompt` | Shell prompt shown, e.g. `neo@matrix` |
| `--duration` | Scale typing speed so the video lasts about N seconds |
| `--profile`, `--speed`, `--variance` | Typing rhythm (defaults are tuned for reels) |
| `--music` | `builtin` (default, generated and royalty-free), a file path, or `none` |
| `--music-volume`, `--key-volume`, `--no-key-sounds` | Audio mix |
| `--run-cmd` | Command typed to run the script, `{file}` = file name (default from extension/shebang, e.g. `python3 {file}`) |
| `--no-run` / `--fake-output FILE` | Skip execution, browser capture and LaTeX compilation. Show only the input or supply output from a file. |
| `--run-timeout` | Stop the script after N seconds (default 20) |
| `--filename` | File name shown on screen. Use a name without a directory when running the script. |
| `--size`, `--fps`, `--font`, `--font-size` | Video format and typography (e.g. `--size 1080x1080` for square) |
| `--seed` | Reproducible typing rhythm and music |
| `--preview` | Write one PNG frame instead of the video |
| `--browser` / `--no-browser` | Open the saved file in a browser window instead of running it (default for `.html`, `.htm`, `.svg`) |
| `--browser-cmd` | Command typed to open the page, `{file}` = file name (default `firefox {file}`) |
| `--browser-duration` | Seconds of live page shown at the end (default 10) |
| `--browser-zoom` | Page zoom; above 1 the page renders larger, like on a phone |
| `--no-live-preview` | For `.tex` files, don't show the live PDF preview |
| `--latex-engine` | `pdflatex` (default), `xelatex` or `lualatex` for the preview and the final compile |

#### Syntax highlighting

Classic and modern reels select colors from the theme and a Pygments lexer from the filename. For unnamed or unrecognized input, the renderer checks for a Python, Node.js or shell shebang, then uses general rules for keywords, calls, operators, numbers, strings and comments. Selected lines keep the colors and line numbers of the original source.

Use `--language general` for pseudocode, an explicit language for a snippet, or `--language none` for plain source. This option only controls colors. The filename, shebang and `--run-cmd` still determine what runs.

```bash
python -m src.main --mode reel --style modern --language javascript \
    --input 'const double = n => n * 2;' --filename demo.js \
    --no-run --preview --output snippet.png
```

Terminal reels color simple single-file listings such as `cat demo.py`, `head -n 8 app.js` and `tail main.cpp` automatically. An explicit language colors plain output from any command. Native ANSI colors and shell prompt and command styling are preserved, even with `--language none`.

#### Modern style

`--style modern` is built for short videos that have to hold a viewer. Instead of typing a whole file into vim, it:

1. opens on the program's result (`--hook result`, default) or on the code with guesses to pick from (`--hook code --choices 6,9,12`),
2. types only the lines you choose with `--show-lines`, large (the whole file is still compiled and run),
3. stops on each `--highlight` as soon as its lines are on screen, dims the rest and labels them,
4. runs the program and shows results such as `vector: 108 ms` / `list: 3450 ms` as bars with a "31× slower" badge,
5. closes with the `--ask` question and fades back into the first frame, so it loops.

To follow a narration, `--cues` gives the second at which each step starts: `focus1`, `focus2`... (highlights in the order given), `result`, `ask` and `end`. Typing is fitted in before the step that needs it.

Use `LINES|tone|label` for each highlight, where the tone is `good`, `bad` or `note`. Append `|code` to underline a token within those source lines. In `--title`, `*starred words*` use the accent color. With `--hook code`, the first range of `--show-lines` is already on screen. The theme is `aurora` unless `--theme` says otherwise.

```bash
# Preview the example above using the included Python file
python -m src.main --mode reel --style modern --input demo/reel/unique.py \
    --title 'How many *unique* values?' --hook code --choices 1,2,3 \
    --highlight '4|good|Sets skip duplicates|add' \
    --preview --size 540x960 --seed 7 --output modern.png

python -m src.main --mode reel --style modern --input vec.cpp --output vec.mp4 \
    --title "Why is the list *this slow?*" --ask "So when does a list win?" \
    --show-lines 25-27,30-32 \
    --highlight "25-27|good|Neighbors in memory" \
    --highlight "30-32|bad|Jumps all over memory|walk_to(l, x)" \
    --run-cmd "g++ -O2 -std=c++20 {file} && ./a.out"
```

Browser and LaTeX reels keep the classic style.

#### Terminal style

`--style terminal` records a shell session instead of a file being edited. `--input` lists commands, one per line (blank lines and `#` notes are skipped). Each command runs in a separate process in the same temporary folder. The renderer copies top-level files under 20 MB from the session file’s directory or `--workdir`. Files created by one command are available to the next. Shell variables and directory changes do not persist.

With `--no-run`, the commands are typed without execution. With `--fake-output FILE`, the prepared text appears after the final command. Both options bypass the session cache.

The default `fish` theme draws a full-screen terminal with a block cursor. The prompt shows `dev@linux ~>` or the name of the working directory, such as `dev@linux ~/reel>`. Set `--prompt neo@matrix` to change the user and host. A red `>` means the previous command failed. The styling is inspired by fish. Commands still run through Bash when available.

- Commands turn blue as you type. Arguments appear in cyan, existing paths are underlined, and unknown commands turn red. Gray suggestions come from earlier commands in the session.
- Programs run in a pseudo-terminal on POSIX, so tools like `ls` and compilers can print their own colors. Tabs advance to the next eight-column stop.
- A line `@write main.cpp` types that file on screen (shown as `cat > main.cpp`), syntax coloured, before the commands that build it. The file must sit next to the session; nothing overwrites it. Typing speeds up to finish before the next `cmd` cue.
- `--preroll N` opens with the first N commands already finished on screen.
- `--highlight 'STEP:REGEX|tone|label'` selects the first match in a command or its output. STEP defaults to the last command. Use `good`, `bad` or `note` for the tone. If the regex has a group, only the first group is selected. For example, `2:real\s+(\S+)|good|-O2` marks the elapsed time and adds `# -O2` where space permits.
- `--highlight-hold 6` fades a selection after six seconds. By default it stays while the matching text is visible.
- `--mascot penguin` adds a cartoon penguin that dances near the bottom when the video opens, then hops to each highlight and points at it (happy at `good`, shocked at `bad`) and finally looks at the closing question. It stands where it hides the least text and keeps clear of the title, labels and the question. It needs no image files.
- `--session-cache session.json` reuses recorded output for the same commands and terminal dimensions. Delete the file to run the commands again.
- `--title` and `--subtitle` appear as shell comments above the session. Use `*starred words*` for emphasis. The closing question from `--ask` appears below the last prompt.
- `--cues 'cmd2=3.1,hl1=7.5,hl2=9,ask=11,end=14'` times the second command, two highlights, the question and the end of the video in seconds. Typing speeds up to fit before the next cue. Output keeps its original timing with waits capped at four seconds.

```bash
# Preview a syntax-colored listing and its result
printf '%s\n' 'cat unique.py' 'python3 unique.py' | \
    python -m src.main --mode reel --style terminal --workdir demo/reel \
    --title 'Why does it print *2*?' --ask 'What if we used a list?' \
    --highlight '2:^(2)$|good|unique values' \
    --preview --size 540x960 --seed 7 --output terminal.png

printf '%s\n' 'g++ -O2 loop.cpp -o fast' 'time ./fast' \
              'g++ -O0 loop.cpp -o slow' 'time ./slow' > session.sh
python -m src.main --mode reel --style terminal --input session.sh --output loop.mp4 \
    --preroll 2 --prompt neo@matrix --title "Same code. *Thousands* of times faster" \
    --highlight '2:real\s+(\S+)|good|-O2' --highlight '4:real\s+(\S+)|bad|-O0' \
    --ask "O2 or O3?"
```

#### LaTeX with a live PDF preview

For `.tex` files the screen splits: vim on top, a PDF viewer below that recompiles after every line, like Overleaf or vimtex. Each partial document is made compilable by closing whatever is still open (environments, braces, `$`/`\[` math), all line states are compiled in parallel up front, and the preview scrolls to follow what was just added. Lines that don't compile yet keep the previous preview, just like a real live preview. After `:wq` the shell runs the real `pdflatex`.

```bash
python -m src.main --mode reel --input demo/reel/equations.tex --output equations.mp4 \
    --title "Five equations that changed the world" --theme nord --duration 60
```

Tip: a phone-sized page (e.g. `\usepackage[paperwidth=12cm, paperheight=18cm, margin=1cm]{geometry}`) makes the text in the preview much larger. Needs `pdflatex` (or `--latex-engine xelatex/lualatex`) and poppler's `pdftoppm`/`pdfinfo`; `--no-live-preview` turns the preview off.

#### Web pages: HTML + JS reels

For `.html` files the reel types the page in vim, saves it, types `firefox page.html` and cuts to a browser window (tab, address bar, live page) showing the page running. The page is recorded in headless Chromium with a paused clock that advances exactly one video frame at a time, so `requestAnimationFrame`/timer animations come out perfectly smooth no matter how heavy they are.

```bash
pip install playwright && python -m playwright install chromium-headless-shell  # once
python -m src.main --mode reel --input plasma.html --output plasma.mp4 \
    --title "Plasma in vanilla JS" --footer "@yourhandle" --duration 40 --browser-duration 12
```

> ⚠️ The script really runs on your machine (in its own directory, with a timeout). Use `--fake-output` or `--no-run` for anything you don't want executed.

## 🎹 Typing Profiles

Type-Simulator includes pre-configured typing profiles that simulate different typing styles. Besides speed and variance, each profile adds occasional pauses between words (none for `robotic`):

| Profile | Speed | Variance | Description |
|---------|-------|----------|-------------|
| `human` | 0.08s | ±0.04 | Natural human typing with realistic variations |
| `fast` | 0.03s | ±0.01 | Quick professional typing |
| `slow` | 0.2s | ±0.08 | Careful, deliberate typing |
| `robotic` | 0.05s | 0.0 | Mechanical, consistent typing with no variance |
| `hunt_and_peck` | 0.4s | ±0.2 | Slow, searching for keys typing style |
| `programmer` | 0.05s | ±0.03 | Fast typing with thinking pauses for coding |
| `storyteller` | 0.1s | ±0.05 | Dramatic typing with pauses for effect |
| `casual` | 0.12s | ±0.08 | Relaxed, informal typing rhythm |
| `expert` | 0.02s | ±0.005 | Ultra-fast professional touch typist |
| `nervous` | 0.06s | ±0.04 | Quick bursts with frequent hesitations |

**Usage:**

```bash
# Use a profile
python -m src.main --mode focus --input "Natural typing" --profile human

# Override profile settings with custom speed/variance
python -m src.main --mode focus --input "Custom" --profile human --speed 0.05 --variance 0.02

# List all available profiles
python -m src.main --list-profiles
```

## 🔧 Macro Commands

Type-Simulator supports a powerful macro system for advanced automation. Macros are enclosed in curly braces `{}`.

### Text Control Macros

#### Repeat Blocks
Repeat a block of text multiple times.

**Syntax:** `{REPEAT_N}...text...{/REPEAT}`

```bash
# Output: "Hello Hello Hello "
python -m src.main --mode focus --input "{REPEAT_3}Hello {/REPEAT}"

# Nested example
python -m src.main --mode focus --input "{REPEAT_2}Line {REPEAT_3}* {/REPEAT}{/REPEAT}"
# Output: "Line * * * Line * * * "
```

#### Random Text Generation
Generate random text of specified length.

**Syntax:** `{RANDOM_length}` or `{RANDOM_length_charset}`

**Charsets:** `alphanumeric`, `alpha`, `numeric`, `custom:ABC123`

```bash
# Generate 12 random alphanumeric characters
python -m src.main --mode focus --input "Password: {RANDOM_12}"

# Generate 8 random letters
python -m src.main --mode focus --input "Code: {RANDOM_8_alpha}"

# Generate 6 random numbers
python -m src.main --mode focus --input "PIN: {RANDOM_6_numeric}"

# Custom character set
python -m src.main --mode focus --input "Hex: {RANDOM_16_custom:0123456789ABCDEF}"
```

### Timing Macros

#### Wait/Pause
Pause typing for a specified number of seconds.

**Syntax:** `{WAIT_seconds}`

```bash
# Wait 2 seconds between actions
python -m src.main --mode focus --input "Step 1{WAIT_2}Step 2{WAIT_1.5}Step 3"

# Wait before typing starts
python -m src.main --mode focus --input "{WAIT_1}Started after 1 second"
```

#### Speed Changes
Change typing speed dynamically during execution.

**Syntax:** `{SPEED_speed}` or `{SPEED_speed_variance}`

```bash
# Change speed mid-text
python -m src.main --mode focus --input "{SPEED_0.2}Slow start{SPEED_0.02}Fast finish"

# Speed with variance
python -m src.main --mode focus --input "{SPEED_0.1_0.05}Variable speed typing"
```

### Mouse Control Macros

#### Mouse Movement
Move mouse cursor to specific coordinates.

**Syntax:** `{MOUSE_MOVE_x_y}`

```bash
# Move mouse to position (500, 300)
python -m src.main --mode focus --input "{MOUSE_MOVE_500_300}"

# Move and click
python -m src.main --mode focus --input "{MOUSE_MOVE_100_200}{WAIT_0.2}{MOUSE_CLICK_left}"
```

#### Mouse Clicks
Click mouse buttons at current position.

**Syntax:** `{MOUSE_CLICK_button}`

**Buttons:** `left`, `right`, `middle`

```bash
# Left click
python -m src.main --mode focus --input "{MOUSE_CLICK_left}"

# Right click for context menu
python -m src.main --mode focus --input "{MOUSE_CLICK_right}"

# Double-click
python -m src.main --mode focus --input "{MOUSE_CLICK_left}{MOUSE_CLICK_left}"

# Complete mouse workflow
python -m src.main --mode focus --input "{MOUSE_MOVE_500_300}{WAIT_0.5}{MOUSE_CLICK_right}{WAIT_0.3}{MOUSE_CLICK_left}"
```

### Keyboard Macros

#### Special Keys and Combinations
Simulate keyboard shortcuts and special keys.

**Syntax:** `{<key>}` or `{<modifier>+<key>}`

**Common Keys:** `enter`, `esc`, `tab`, `backspace`, `delete`, `up`, `down`, `left`, `right`, `home`, `end`, `pageup`, `pagedown`

**Modifiers:** `ctrl`, `alt`, `shift`, `win`/`cmd`

```bash
# Press Enter
python -m src.main --mode focus --input "Hello{<enter>}World"

# Keyboard shortcuts
python -m src.main --mode focus --input "{<ctrl>+a}"  # Select all
python -m src.main --mode focus --input "{<ctrl>+c}"  # Copy
python -m src.main --mode focus --input "{<ctrl>+v}"  # Paste
python -m src.main --mode focus --input "{<ctrl>+s}"  # Save

# Multiple modifiers
python -m src.main --mode focus --input "{<ctrl>+<shift>+n}"  # Ctrl+Shift+N

# Navigation
python -m src.main --mode focus --input "{<home>}Start of line{<end>}"
python -m src.main --mode focus --input "{<up>}{<up>}{<down>}"

# Windows/Mac key
python -m src.main --mode focus --input "{<win>+r}"  # Open Run dialog (Windows)
python -m src.main --mode focus --input "{<cmd>+space}"  # Spotlight (Mac)
```

#### Complex Shortcuts Example

```bash
# Complete workflow: Open Run, launch cmd, execute command
python -m src.main --mode focus --input "{<win>+r}{WAIT_0.3}cmd{<enter>}{WAIT_1}echo Demo{<enter>}"
```

### Variable Macros

Store and retrieve values during execution.

**Syntax:** 
- Set: `{SET_name=value}`
- Get: `{GET_name}`

```bash
# Set and use a variable
python -m src.main --mode focus --input "{SET_name=World}Hello, {GET_name}!"
# Output: "Hello, World!"

# Multiple variables
python -m src.main --mode focus --input "{SET_user=Alice}{SET_action=logged in}{GET_user} has {GET_action}"
# Output: "Alice has logged in"

# Variables with repeats
python -m src.main --mode focus --input "{SET_msg=Hello }{REPEAT_3}{GET_msg}{/REPEAT}"
# Output: "Hello Hello Hello "
```

### Date/Time Macros

Insert current date and time with optional formatting.

**Syntax:**
- Full datetime: `{DATETIME}` or `{DATETIME_format}`
- Date only: `{DATE}`
- Time only: `{TIME}`

```bash
# Insert current datetime (YYYY-MM-DD HH:MM:SS)
python -m src.main --mode focus --input "Log entry at {DATETIME}"

# Custom format
python -m src.main --mode focus --input "Today is {DATETIME_%Y/%m/%d}"

# Date only (YYYY-MM-DD)
python -m src.main --mode focus --input "Date: {DATE}"

# Time only (HH:MM:SS)
python -m src.main --mode focus --input "Time: {TIME}"
```

### Loop Macros

Loop through iterations with an accessible loop variable.

**Syntax:** `{LOOP_N}...text...{/LOOP}` or `{LOOP_N_varname}...{/LOOP}`

```bash
# Simple loop (uses default variable 'i')
python -m src.main --mode focus --input "{LOOP_5}Item {GET_i} {/LOOP}"
# Output: "Item 1 Item 2 Item 3 Item 4 Item 5 "

# Loop with custom variable name
python -m src.main --mode focus --input "{LOOP_3_num}Line {GET_num}{NL}{/LOOP}"
# Output: "Line 1\nLine 2\nLine 3\n"
```

### Counter Macros

Manage sequential counters for auto-numbering.

**Syntax:** `{COUNTER}`, `{COUNTER_name}`, `{COUNTER_name_action}` or `{COUNTER_name_action_start}`, where action is `next` (default, increment and type), `get` (type current value) or `init` (reset so the next value typed is `start`)

```bash
# Simple counter (auto-increments)
python -m src.main --mode focus --input "{COUNTER}. Item A{NL}{COUNTER}. Item B{NL}{COUNTER}. Item C"
# Output: "1. Item A\n2. Item B\n3. Item C"

# Named counter
python -m src.main --mode focus --input "{COUNTER_items}. First{NL}{COUNTER_items}. Second"

# Start numbering at 10
python -m src.main --mode focus --input "{COUNTER_step_init_10}{COUNTER_step}. Ten{NL}{COUNTER_step}. Eleven"
```

### Formatting Macros

Insert newlines and tabs for formatting.

**Syntax:**
- Newline: `{NEWLINE}` or `{NL}` (with optional count: `{NL_3}`)
- Tab: `{TAB}` (with optional count: `{TAB_2}`)

```bash
# Insert newlines
python -m src.main --mode focus --input "Line 1{NL}Line 2{NL_2}Line 3"

# Insert tabs for indentation
python -m src.main --mode focus --input "Name:{TAB}Value{NL}Age:{TAB}25"
```

### Literal Braces

To type literal curly braces, escape them with backslash:

```bash
# Output: "{literal braces}"
python -m src.main --mode focus --input "\{literal braces\}"

# Output: "Function: void func() {}"
python -m src.main --mode focus --input "Function: void func() \{\}"
```

### Complete Macro Example

Combining multiple macro types:

```bash
python -m src.main --mode focus --input "
{SET_username=admin}
{WAIT_0.5}
{SPEED_0.1}
Username: {GET_username}{<enter>}
{WAIT_0.3}
{SPEED_0.15}
Password: {RANDOM_12}{<enter>}
{WAIT_1}
{MOUSE_MOVE_500_300}
{MOUSE_CLICK_left}
{WAIT_0.5}
{REPEAT_3}Processing{WAIT_0.5}{<backspace>+{WAIT_0.3}{/REPEAT}
Done!"
```

### Advanced Macro Example

Using loops, counters, and datetime:

```bash
python -m src.main --mode focus --input "
Log started at {DATETIME}
{NL_2}
{LOOP_5}
{TAB}{COUNTER}. Entry at {TIME}{NL}
{/LOOP}
{NL}
Log completed at {DATETIME}
"
```

## 🏗️ Build & Distribution

Type-Simulator can be compiled into standalone executables using [Nuitka](https://nuitka.net/). This allows distribution without requiring Python or dependencies to be installed.

### Building with Nuitka

#### Linux Build

```bash
# Install Nuitka and development dependencies (if not already installed)
pip install -r requirements-dev.txt

# Or install just Nuitka for building
pip install nuitka

# Build using the provided script
cd build
./build_linux_x86.sh

# Result: dist/type_simulator (standalone executable)
```

The build script will:
1. Auto-detect the project structure
2. Compile `src/main.py` using Nuitka
3. Create a standalone, single-file executable in `dist/`

#### Manual Build

You can also build manually with custom Nuitka options:

```bash
# Standalone build
nuitka --standalone --onefile \
  --output-dir=dist \
  --output-filename=type_simulator \
  src/main.py

# With optimizations
nuitka --standalone --onefile \
  --follow-imports \
  --enable-plugin=pylint-warnings \
  --output-dir=dist \
  --output-filename=type_simulator \
  src/main.py
```

### Build Scripts

The `build/` directory contains build automation:

- `build_linux_x86.sh` - Build for Linux x86/x64
- `build_all.py` - Cross-platform build automation (experimental)

### Distribution

After building, the `dist/type_simulator` executable can be:
- Run directly without Python installation
- Distributed as a single file
- Used in CI/CD pipelines without dependency installation

```bash
# Run the built executable
./dist/type_simulator --mode focus --input "Hello from executable!" --profile human
```

**Note:** GitHub Releases may include pre-built executables for major versions. Check the [Releases page](https://github.com/djeada/Type-Simulator/releases) for available downloads.

## 🔬 Advanced Usage

### CI/CD Integration

Type-Simulator works great in headless CI environments:

```yaml
# GitHub Actions example
name: Demo Test
on: [push]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v2
      
      - name: Install dependencies
        run: |
          sudo apt-get update
          sudo apt-get install -y xvfb xterm xdotool xfonts-base
          pip install -r requirements.txt
      
      - name: Run typing demo
        run: |
          xvfb-run python -m src.main --mode gui --input "CI Demo" --stats
```

### Pre-Launch Commands

Execute commands before typing starts:

```bash
# Start a screen recorder before typing
python -m src.main --mode focus --input "Recording this" \
  --pre-launch-cmd "recordmydesktop --on-the-fly-encoding -o demo.ogv"

# Set up environment
python -m src.main --mode terminal --input "echo 'Test'" \
  --pre-launch-cmd "export TEST_VAR=value"
```

### Custom Editor Scripts

Use any editor or application:

```bash
# Use VS Code
python -m src.main --mode gui --editor-script "code" --input "VS Code text"

# Use nano
python -m src.main --mode gui --editor-script "xterm -e nano" --input "Nano text"

# Use emacs
python -m src.main --mode gui --editor-script "emacs" --input "Emacs text"

# Custom terminal
python -m src.main --mode terminal --editor-script "gnome-terminal --" --input "ls -la"
```

### Reading from Files

The `--input` flag accepts both literal text and file paths:

```bash
# Type contents of a file
python -m src.main --mode focus --input demo/demo_macro.txt

# If the file doesn't exist, treats as literal text
python -m src.main --mode focus --input "This is literal text, not a file"
```

### Long-Running Demos

Keep the editor open after typing:

```bash
# Wait 10 seconds before closing
python -m src.main --mode gui --input "Demo text" --wait 10

# Keep open indefinitely (use Ctrl+C to close)
python -m src.main --mode gui --input "Demo text" --wait 9999
```

## 🐛 Troubleshooting

### Common Issues

#### "ModuleNotFoundError: No module named 'pyautogui'"

**Solution:** Install Python dependencies:
```bash
pip install -r requirements.txt
```

Note: The package name is case-sensitive - it's `PyAutoGUI` in requirements.txt but imports as `pyautogui`.

#### "Command 'xdotool' not found" or "xterm: command not found"

**Solution:** Install system packages (Linux):
```bash
sudo apt-get install xvfb xterm xdotool xfonts-base
```

#### Direct mode requires --output flag

**Error:** `In direct mode, --output must be specified.`

**Solution:** Always provide `--output` when using `--mode direct`:
```bash
python -m src.main --mode direct --output result.txt --input "Text"
```

#### Permission denied on compiled executable

**Solution:** Make the executable file executable:
```bash
chmod +x dist/type_simulator
```

#### Macro not working as expected

**Solutions:**
1. Use `--dry-run` to validate macro syntax without executing
2. Enable debug logging: `--log-level DEBUG`
3. Check for proper escaping of literal braces with backslash
4. Ensure macro syntax matches documentation (e.g., `{REPEAT_3}` not `{REPEAT 3}`)

```bash
# Validate macro syntax
python -m src.main --mode direct --output test.txt \
  --input "{REPEAT_3}Test{/REPEAT}" --dry-run --log-level DEBUG
```

#### Focus mode not typing in the right window

**Solution:**
1. Ensure the target window is focused before running the command
2. Add a wait at the start: `{WAIT_2}Your text here`
3. Use `--pre-launch-cmd` to focus the window programmatically

#### Typing too fast or slow

**Solution:** Adjust speed and variance:
```bash
# Slower typing
python -m src.main --mode focus --input "Slow" --speed 0.2 --variance 0.08

# Faster typing
python -m src.main --mode focus --input "Fast" --speed 0.03 --variance 0.01

# Or use profiles
python -m src.main --mode focus --input "Text" --profile slow
```

### Debug Mode

Enable detailed logging for troubleshooting:

```bash
python -m src.main --mode focus --input "Debug test" --log-level DEBUG
```

### Getting Help

```bash
# Show help message
python -m src.main --help

# Show version
python -m src.main --version

# List available profiles
python -m src.main --list-profiles
```

## 🔧 Customization

### Adding Custom Special Keys

Extend the TextTyper implementation in `src/type_simulator/text_typer/__main__.py` to handle additional key sequences or commands. The macro parsing logic is in `src/type_simulator/text_typer/parser.py`.

### Custom Typing Profiles

Edit `src/type_simulator/profiles.py` to add your own typing profiles:

```python
"custom": TypingProfile(
    name="custom",
    speed=0.06,
    variance=0.03,
    pause_probability=0.08,
    pause_duration=0.25,
    description="My custom typing style",
),
```

### Platform-Specific Behavior

The tool uses PyAutoGUI which adapts to different platforms automatically. Key names may vary:
- Windows: `win` key
- Mac: `cmd` key  
- Linux: `super` key (or `win`)

## 📝 Contributing

Contributions are welcome! Please follow these steps:

### Development Setup

```bash
# Clone the repository
git clone https://github.com/djeada/Type-Simulator.git
cd Type-Simulator

# Install development dependencies
pip install -r requirements-dev.txt

# Install project in editable mode
pip install -e .
```

### Running Tests

```bash
# Run unit tests
pytest tests/unit_tests/

# Run end-to-end tests
pytest tests/e2e/

# Run all tests with coverage
pytest --cov=src tests/

# Run specific test file
pytest tests/unit_tests/test_type_simulator/test_text_typer/test_parser.py
```

### Code Style

- Follow PEP 8 guidelines
- Use type hints where appropriate
- Add docstrings to functions and classes
- Keep functions focused and small

### Submitting Changes

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Make your changes
4. Add tests for new functionality
5. Ensure all tests pass
6. Commit your changes (`git commit -m 'Add amazing feature'`)
7. Push to the branch (`git push origin feature/amazing-feature`)
8. Open a Pull Request

### What to Contribute

- Bug fixes
- New typing profiles
- Additional macro commands
- Platform-specific improvements
- Documentation improvements
- Test coverage improvements
- Performance optimizations

## 📜 License

This project is licensed under the [MIT License](https://opensource.org/licenses/MIT).

```
MIT License

Copyright (c) 2024 Type-Simulator Contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

---

## 🙏 Acknowledgments

- Built with [PyAutoGUI](https://pyautogui.readthedocs.io/) for cross-platform automation
- Compiled with [Nuitka](https://nuitka.net/) for standalone executables
- Inspired by the need for realistic typing demonstrations and automation

## 📞 Support

- **Issues**: [GitHub Issues](https://github.com/djeada/Type-Simulator/issues)
- **Discussions**: [GitHub Discussions](https://github.com/djeada/Type-Simulator/discussions)
- **Documentation**: This README and inline code documentation

---

**Happy Typing! 🚀**
