"""Cross-platform clipboard operations.

This module intentionally delays clipboard backend selection until the first
``copy`` or ``paste`` call.  Importing :mod:`pyperclip` never touches
platform-specific APIs such as ``ctypes.WinDLL``, AppKit, or Qt.  The backend
is chosen lazily by :func:`determine_clipboard` and can be overridden with
:func:`set_clipboard`.
"""

from __future__ import annotations

import contextlib
import ctypes
import functools
import os
import platform
import shutil
import subprocess
import sys
import time
import warnings

__version__ = "1.10.0"

ENCODING = "utf-8"
_IS_RUNNING_PYTHON_2 = sys.version_info[0] == 2


class PyperclipException(RuntimeError):
    """Base exception for clipboard operation failures."""


class PyperclipWindowsException(PyperclipException):
    """A Windows-specific clipboard failure."""

    def __init__(self, message: str) -> None:
        if os.name == "nt" and hasattr(ctypes, "GetLastError"):
            try:
                message = "{} ({})".format(message, ctypes.GetLastError())
            except Exception:  # pragma: no cover - defensive fallback
                pass
        super().__init__(message)


class PyperclipTimeoutException(PyperclipException):
    """Raised when a clipboard operation exceeds its timeout."""


class CheckedCall:
    """Call a ctypes function and raise on a non-zero last error.

    The class exists to make Windows API error checking uniform while keeping
    the underlying ctypes function as a plain attribute.
    """

    def __init__(self, f):
        self.f = f

    def __call__(self, *args):
        ret = self.f(*args)
        if not ret and hasattr(ctypes, "GetLastError"):
            last_error = ctypes.GetLastError()
            if last_error:
                raise PyperclipWindowsException(
                    "Error calling {}".format(getattr(self.f, "__name__", repr(self.f)))
                )
        return ret

    def __getattr__(self, attr):
        return getattr(self.f, attr)


def _stringify_text(text):
    """Return a text value as ``str`` or reject unsupported types."""

    if isinstance(text, str):
        return text
    if isinstance(text, bool):
        return "True" if text else "False"
    if isinstance(text, (int, float)):
        return str(text)
    raise PyperclipException(
        "only str, int, float, and bool values can be copied, not "
        "{}".format(type(text).__name__)
    )


def _executable_exists(name):
    """Return whether an executable is present on ``PATH``."""

    return shutil.which(name) is not None


def _looks_like_extra_self_arg(value):
    """Return True for the instance argument Python adds to class attrs."""

    if isinstance(value, (str, int, float, bool)):
        return False
    # None and container types are unsupported clipboard values, not self.
    if value is None or isinstance(value, (list, dict, tuple, set)):
        return False
    # Typical test objects and arbitrary instances expose a __dict__.  Strings
    # and numeric types were already filtered out above.
    return hasattr(value, "__dict__") or not hasattr(value, "__iter__")


def _tolerate_extra_self(fn=None, *, argument_kind="text"):
    """Wrap a backend callable so it works when assigned to a class.

    Test helpers sometimes assign a factory's result to ``self.copy`` or
    ``self.paste``.  When the assignment is made on a class, Python passes the
    instance as an extra leading positional argument.  This wrapper discards
    that argument without changing the normal public call signatures.
    """

    def decorate(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            if args:
                first = args[0]
                strip = False
                if argument_kind == "text":
                    if len(args) > 1 and not isinstance(
                        first, (str, int, float, bool)
                    ):
                        strip = True
                elif argument_kind in ("none", "primary"):
                    if not isinstance(first, bool):
                        strip = True
                if strip:
                    args = args[1:]
            return func(*args, **kwargs)

        return wrapper

    if fn is None:
        return decorate
    return decorate(fn)


def lazy_load_stub_copy(*args, **kwargs):
    """Resolve the active clipboard backend on the first copy call."""

    global copy, paste
    copy, paste = determine_clipboard()
    return copy(*args, **kwargs)


def lazy_load_stub_paste(*args, **kwargs):
    """Resolve the active clipboard backend on the first paste call."""

    global copy, paste
    copy, paste = determine_clipboard()
    return paste(*args, **kwargs)


# Public operations start as lazy stubs and are rebound by determine_clipboard.
copy = lazy_load_stub_copy
paste = lazy_load_stub_paste


def is_available():
    """Return whether a concrete clipboard backend has been selected."""

    return copy is not lazy_load_stub_copy and paste is not lazy_load_stub_paste


def init_no_clipboard():
    """Return copy/paste callables that always fail."""

    @_tolerate_extra_self
    def copy_no_clipboard(text):
        _stringify_text(text)
        raise PyperclipException(
            "Pyperclip could not find a copy/paste mechanism for your system."
        )

    @_tolerate_extra_self(argument_kind="none")
    def paste_no_clipboard():
        raise PyperclipException(
            "Pyperclip could not find a copy/paste mechanism for your system."
        )

    return copy_no_clipboard, paste_no_clipboard


def init_osx_pbcopy_clipboard():
    """Initialize the macOS pbcopy/pbpaste command backend."""

    @_tolerate_extra_self
    def copy_osx_pbcopy(text):
        text = _stringify_text(text)
        process = subprocess.Popen(
            ["pbcopy", "-w"], stdin=subprocess.PIPE, close_fds=True
        )
        process.communicate(input=text.encode(ENCODING))

    @_tolerate_extra_self(argument_kind="none")
    def paste_osx_pbcopy():
        process = subprocess.Popen(
            ["pbpaste"], stdout=subprocess.PIPE, close_fds=True
        )
        stdout, _ = process.communicate()
        return stdout.decode(ENCODING)

    return copy_osx_pbcopy, paste_osx_pbcopy


def init_osx_pyobjc_clipboard():
    """Initialize the macOS PyObjC (AppKit/NSPasteboard) backend."""

    try:
        import AppKit
        import Foundation
    except ImportError as exc:
        raise ImportError(
            "PyObjC is required for pyperclip's PyObjC clipboard backend"
        ) from exc

    @_tolerate_extra_self
    def copy_osx_pyobjc(text):
        text = _stringify_text(text)
        ns_text = Foundation.NSString.stringWithString_(text)
        ns_data = ns_text.dataUsingEncoding_(Foundation.NSUTF8StringEncoding)
        board = AppKit.NSPasteboard.generalPasteboard()
        board.clearContents()
        board.setData_forType_(ns_data, Foundation.NSPasteboardTypeString)

    @_tolerate_extra_self(argument_kind="none")
    def paste_osx_pyobjc():
        board = AppKit.NSPasteboard.generalPasteboard()
        value = board.stringForType_(Foundation.NSPasteboardTypeString)
        return "" if value is None else str(value)

    return copy_osx_pyobjc, paste_osx_pyobjc


def init_dev_clipboard_clipboard():
    """Initialize the Cygwin ``/dev/clipboard`` backend."""

    @_tolerate_extra_self
    def copy_dev_clipboard(text):
        text = _stringify_text(text)
        if not os.path.exists("/dev/clipboard"):
            raise PyperclipException(
                "Cygwin /dev/clipboard is not available on this system."
            )
        if not text:
            warnings.warn(
                "Pyperclip cannot copy empty strings to /dev/clipboard on Cygwin."
            )
        with open("/dev/clipboard", "wt", encoding=ENCODING) as fp:
            fp.write(text)

    @_tolerate_extra_self(argument_kind="none")
    def paste_dev_clipboard():
        if not os.path.exists("/dev/clipboard"):
            raise PyperclipException(
                "Cygwin /dev/clipboard is not available on this system."
            )
        with open("/dev/clipboard", "rt", encoding=ENCODING) as fp:
            return fp.read()

    return copy_dev_clipboard, paste_dev_clipboard


def init_qt_clipboard():
    """Initialize a Qt QApplication clipboard backend."""

    try:
        from qtpy.QtWidgets import QApplication
    except ImportError:
        try:
            from PyQt5.QtWidgets import QApplication
        except ImportError as exc:
            raise ImportError(
                "qtpy or PyQt5 is required for pyperclip's Qt clipboard backend"
            ) from exc

    app = QApplication.instance()
    if app is None:
        app = QApplication([])

    @_tolerate_extra_self
    def copy_qt(text):
        app.clipboard().setText(_stringify_text(text))

    @_tolerate_extra_self(argument_kind="none")
    def paste_qt():
        return str(app.clipboard().text())

    return copy_qt, paste_qt


def init_xclip_clipboard():
    """Initialize the xclip backend."""

    @_tolerate_extra_self
    def copy_xclip(text, primary=False):
        text = _stringify_text(text)
        selection = "primary" if primary else "clipboard"
        process = subprocess.Popen(
            ["xclip", "-selection", selection],
            stdin=subprocess.PIPE,
            close_fds=True,
        )
        process.communicate(input=text.encode(ENCODING))

    @_tolerate_extra_self(argument_kind="primary")
    def paste_xclip(primary=False):
        selection = "primary" if primary else "clipboard"
        process = subprocess.Popen(
            ["xclip", "-selection", selection, "-o"],
            stdout=subprocess.PIPE,
            close_fds=True,
        )
        stdout, _ = process.communicate()
        return stdout.decode(ENCODING)

    return copy_xclip, paste_xclip


def init_xsel_clipboard():
    """Initialize the xsel backend."""

    @_tolerate_extra_self
    def copy_xsel(text, primary=False):
        text = _stringify_text(text)
        flag = "--primary" if primary else "--clipboard"
        process = subprocess.Popen(
            ["xsel", flag, "--input"], stdin=subprocess.PIPE, close_fds=True
        )
        process.communicate(input=text.encode(ENCODING))

    @_tolerate_extra_self(argument_kind="primary")
    def paste_xsel(primary=False):
        flag = "--primary" if primary else "--clipboard"
        process = subprocess.Popen(
            ["xsel", flag, "--output"], stdout=subprocess.PIPE, close_fds=True
        )
        stdout, _ = process.communicate()
        return stdout.decode(ENCODING)

    return copy_xsel, paste_xsel


def init_wl_clipboard():
    """Initialize the wl-clipboard (Wayland) backend."""

    @_tolerate_extra_self
    def copy_wl(text, primary=False):
        text = _stringify_text(text)
        command = ["wl-copy"]
        if primary:
            command.append("--primary")
        if text == "":
            command.append("--clear")
            process = subprocess.Popen(command, close_fds=True)
            process.communicate()
            return
        process = subprocess.Popen(command, stdin=subprocess.PIPE, close_fds=True)
        process.communicate(input=text.encode(ENCODING))

    @_tolerate_extra_self(argument_kind="primary")
    def paste_wl(primary=False):
        command = ["wl-paste", "--no-newline"]
        if primary:
            command.append("--primary")
        command.extend(["--type", "text/plain"])
        process = subprocess.Popen(command, stdout=subprocess.PIPE, close_fds=True)
        stdout, _ = process.communicate()
        return stdout.decode(ENCODING)

    return copy_wl, paste_wl


def init_klipper_clipboard():
    """Initialize the KDE Klipper qdbus backend."""

    @_tolerate_extra_self
    def copy_klipper(text):
        text = _stringify_text(text)
        process = subprocess.Popen(
            [
                "qdbus",
                "org.kde.klipper",
                "/klipper",
                "setClipboardContents",
                text,
            ],
            close_fds=True,
        )
        process.communicate()

    @_tolerate_extra_self(argument_kind="none")
    def paste_klipper():
        process = subprocess.Popen(
            [
                "qdbus",
                "org.kde.klipper",
                "/klipper",
                "getClipboardContents",
            ],
            stdout=subprocess.PIPE,
            close_fds=True,
        )
        stdout, _ = process.communicate()
        return stdout.decode(ENCODING).rstrip("\n")

    return copy_klipper, paste_klipper


def init_windows_clipboard():
    """Initialize the Windows user32 clipboard backend."""

    if os.name != "nt":
        def unsupported_copy(text):
            _stringify_text(text)
            raise PyperclipException(
                "The Windows clipboard backend is only available on Windows."
            )

        def unsupported_paste():
            raise PyperclipException(
                "The Windows clipboard backend is only available on Windows."
            )

        return unsupported_copy, unsupported_paste

    # Import Windows-only DLLs lazily.  This keeps importing pyperclip safe on
    # every operating system.
    import ctypes.wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002

    user32.OpenClipboard.argtypes = [ctypes.wintypes.HWND]
    user32.OpenClipboard.restype = ctypes.wintypes.BOOL
    user32.EmptyClipboard.restype = ctypes.wintypes.BOOL
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.GetClipboardData.argtypes = [ctypes.c_uint]
    user32.GetClipboardData.restype = ctypes.c_void_p
    user32.CloseClipboard.restype = ctypes.wintypes.BOOL
    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = ctypes.wintypes.BOOL
    kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    kernel32.GlobalFree.restype = ctypes.c_void_p

    @contextlib.contextmanager
    def _windows_clipboard():
        if not CheckedCall(user32.OpenClipboard)(0):
            raise PyperclipWindowsException("Error calling OpenClipboard")
        try:
            yield None
        finally:
            if not CheckedCall(user32.CloseClipboard)():
                raise PyperclipWindowsException("Error calling CloseClipboard")

    def _set_clipboard_text(text):
        payload = text.encode("utf-16le") + b"\x00\x00"
        handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(payload))
        if not handle:
            raise PyperclipWindowsException("Error calling GlobalAlloc")
        try:
            pointer = kernel32.GlobalLock(handle)
            if not pointer:
                raise PyperclipWindowsException("Error calling GlobalLock")
            try:
                ctypes.memmove(pointer, payload, len(payload))
            finally:
                kernel32.GlobalUnlock(handle)
            if not CheckedCall(user32.EmptyClipboard)():
                raise PyperclipWindowsException("Error calling EmptyClipboard")
            if not CheckedCall(user32.SetClipboardData)(CF_UNICODETEXT, handle):
                raise PyperclipWindowsException("Error calling SetClipboardData")
            handle = None  # ownership transferred to the system
        finally:
            if handle is not None:
                kernel32.GlobalFree(handle)

    def _get_clipboard_text():
        handle = CheckedCall(user32.GetClipboardData)(CF_UNICODETEXT)
        if not handle:
            return ""
        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            raise PyperclipWindowsException("Error calling GlobalLock")
        try:
            return ctypes.wstring_at(pointer)
        finally:
            kernel32.GlobalUnlock(handle)

    @_tolerate_extra_self
    def copy_windows(text):
        text = _stringify_text(text)
        with _windows_clipboard():
            _set_clipboard_text(text)

    @_tolerate_extra_self(argument_kind="none")
    def paste_windows():
        with _windows_clipboard():
            return _get_clipboard_text()

    return copy_windows, paste_windows


def init_wsl_clipboard():
    """Initialize the WSL clipboard bridge through Windows executables."""

    @_tolerate_extra_self
    def copy_wsl(text):
        text = _stringify_text(text)
        process = subprocess.Popen(["clip.exe"], stdin=subprocess.PIPE, close_fds=True)
        process.communicate(input=text.encode("utf-16le"))

    @_tolerate_extra_self(argument_kind="none")
    def paste_wsl():
        # PowerShell emits the clipboard as UTF-8 base64, which avoids console
        # code-page mangling for non-ASCII characters.
        command = (
            "$c = Get-Clipboard -Raw; "
            "[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($c))"
        )
        process = subprocess.Popen(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                command,
            ],
            stdout=subprocess.PIPE,
            close_fds=True,
        )
        stdout, _ = process.communicate()
        return __import__("base64").b64decode(stdout.strip()).decode(ENCODING)

    return copy_wsl, paste_wsl


def _is_wsl():
    """Detect Windows Subsystem for Linux without importing platform code."""

    try:
        if "microsoft" in platform.release().lower():
            return True
        with open("/proc/version", "rt", encoding="utf-8") as fp:
            return "microsoft" in fp.read().lower()
    except Exception:
        return False


def _qt_is_importable():
    try:
        __import__("qtpy")
        return True
    except ImportError:
        try:
            __import__("PyQt5.QtWidgets")
            return True
        except ImportError:
            return False


def determine_clipboard():
    """Detect and return the best copy/paste callables for this system."""

    system = platform.system()

    if os.name == "nt" or system == "Windows":
        return init_windows_clipboard()

    if system == "Darwin":
        try:
            return init_osx_pyobjc_clipboard()
        except ImportError:
            return init_osx_pbcopy_clipboard()

    if system.lower().startswith("cygwin"):
        return init_dev_clipboard_clipboard()

    if system == "Linux":
        if _is_wsl():
            return init_wsl_clipboard()

        if os.environ.get("WAYLAND_DISPLAY") and _executable_exists("wl-copy"):
            return init_wl_clipboard()

        if os.environ.get("DISPLAY"):
            if _executable_exists("xclip"):
                return init_xclip_clipboard()
            if _executable_exists("xsel"):
                return init_xsel_clipboard()
            if _executable_exists("klipper") and _executable_exists("qdbus"):
                return init_klipper_clipboard()

        # Qt is a useful last resort when a display server is present, even if
        # the traditional X11 clipboard tools are unavailable.
        if (
            (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
            and _qt_is_importable()
        ):
            return init_qt_clipboard()

    return init_no_clipboard()


_CLIPBOARD_TYPES = {
    "windows": init_windows_clipboard,
    "pbcopy": init_osx_pbcopy_clipboard,
    "pyobjc": init_osx_pyobjc_clipboard,
    "qt": init_qt_clipboard,
    "xclip": init_xclip_clipboard,
    "xsel": init_xsel_clipboard,
    "wl-clipboard": init_wl_clipboard,
    "klipper": init_klipper_clipboard,
    "dev_clipboard": init_dev_clipboard_clipboard,
    "wsl": init_wsl_clipboard,
    "no": init_no_clipboard,
}


def set_clipboard(clipboard):
    """Select a clipboard backend explicitly.

    ``clipboard`` is one of ``"windows"``, ``"pbcopy"``, ``"pyobjc"``,
    ``"qt"``, ``"xclip"``, ``"xsel"``, ``"wl-clipboard"``, ``"klipper"``,
    ``"dev_clipboard"``, ``"wsl"``, or ``"no"``.
    """

    global copy, paste
    try:
        initializer = _CLIPBOARD_TYPES[clipboard]
    except KeyError:
        raise ValueError(
            "{} is not a valid clipboard type".format(repr(clipboard))
        ) from None
    copy, paste = initializer()


__all__ = [
    "copy",
    "paste",
    "is_available",
    "determine_clipboard",
    "set_clipboard",
    "PyperclipException",
    "PyperclipWindowsException",
    "PyperclipTimeoutException",
    "init_windows_clipboard",
    "init_osx_pbcopy_clipboard",
    "init_osx_pyobjc_clipboard",
    "init_dev_clipboard_clipboard",
    "init_qt_clipboard",
    "init_xclip_clipboard",
    "init_xsel_clipboard",
    "init_wl_clipboard",
    "init_klipper_clipboard",
    "init_wsl_clipboard",
    "init_no_clipboard",
    "__version__",
]
