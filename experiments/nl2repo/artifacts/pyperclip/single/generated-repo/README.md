# pyperclip

Pyperclip is a small cross-platform clipboard library for Python. It exposes
two primary operations:

```python
import pyperclip

pyperclip.copy("Hello, World!")
text = pyperclip.paste()
```

On Windows the native clipboard is accessed through the Windows API. On macOS
the library can use the native PyObjC pasteboard or the `pbcopy`/`pbpaste`
commands. On Linux, X11, Wayland, KDE Klipper, and Qt backends are supported.
WSL and Cygwin-specific backends are also included.

## Public API

- `pyperclip.copy(text)` copies `str`, `int`, `float`, or `bool` values.
- `pyperclip.paste()` returns clipboard text as `str`.
- `pyperclip.set_clipboard(name)` selects a backend manually.
- `pyperclip.determine_clipboard()` detects the best available backend.
- `pyperclip.is_available()` reports whether a backend has been selected.

Supported backend names include `windows`, `pbcopy`, `pyobjc`, `qt`, `xclip`,
`xsel`, `wl-clipboard`, `klipper`, `wsl`, `dev_clipboard`, and `no`.

## Command line

Copy an argument or standard input:

```text
python -m pyperclip -c "some text"
printf "some text" | python -m pyperclip -c
```

Paste to standard output:

```text
python -m pyperclip -p
```

## Installation

```text
python -m pip install .
```
