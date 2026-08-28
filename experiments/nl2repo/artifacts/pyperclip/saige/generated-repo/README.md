# pyperclip

Pyperclip is a cross-platform clipboard module for Python. It provides the
same small API on Windows, macOS, Linux, WSL, and Cygwin:

```python
import pyperclip

pyperclip.copy("Hello, World!")
text = pyperclip.paste()
```

Clipboard backend selection is lazy. The library checks the current platform
and available command-line tools only when `copy` or `paste` is first used, or
when `determine_clipboard()` is called explicitly.

## Supported backends

- Windows API through `ctypes`
- macOS `pbcopy` / `pbpaste`
- macOS PyObjC AppKit
- Cygwin `/dev/clipboard`
- Qt through `qtpy` or `PyQt5`
- X11 `xclip` and `xsel`
- Wayland `wl-copy` / `wl-paste`
- KDE Klipper through `qdbus`
- WSL through `clip.exe` and `powershell.exe`

## API

```python
pyperclip.copy(text)       # accepts str, int, float, or bool
pyperclip.paste()          # returns clipboard text
pyperclip.is_available()   # True after a backend has been resolved
pyperclip.determine_clipboard()
pyperclip.set_clipboard("xclip")
```

`set_clipboard()` accepts `"windows"`, `"pbcopy"`, `"pyobjc"`, `"qt"`,
`"xclip"`, `"xsel"`, `"wl-clipboard"`, `"klipper"`, `"dev_clipboard"`,
`"wsl"`, and `"no"`.

## Command line

```text
python -m pyperclip -c "text to copy"
python -m pyperclip -p
printf "from stdin" | python -m pyperclip -c
```

## Development

```text
python -m pip install -e ".[dev]"
python -m pytest
```
