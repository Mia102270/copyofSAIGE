"""Cross-platform clipboard handling for Python.

The public interface is intentionally small: ``copy``, ``paste``,
``set_clipboard``, ``determine_clipboard``, and ``is_available``.  Backend
initializers are also importable for tests and platform-specific callers.
"""

from __future__ import annotations

import contextlib
import ctypes
import os
import platform
import shutil
import subprocess
import sys
import warnings
from ctypes import c_size_t, c_wchar_p, get_errno

__version__ = "1.9.0"

_IS_RUNNING_PYTHON_2 = sys.version_info[0] == 2
PY2 = _IS_RUNNING_PYTHON_2
STR_OR_UNICODE = str if not PY2 else eval("unicode")  # type: ignore[name-defined]
ENCODING = "utf-8"


class PyperclipException(RuntimeError):
    """Base class for all pyperclip errors."""


class PyperclipWindowsException(PyperclipException):
    """A Windows clipboard operation failed."""

    def __init__(self, message: str) -> None:
        if hasattr(ctypes, "WinError"):
            message += " (%s)" % ctypes.WinError()
        self.message = message
        super().__init__(message)


class PyperclipTimeoutException(PyperclipException):
    """A clipboard operation timed out."""


class CheckedCall:
    """Wrap a ctypes function and translate errno-based failures."""

    def __init__(self, f):
        super().__init__()
        self.f = f

    def __call__(self, *args):
        ret = self.f(*args)
        if not ret and get_errno():
            raise PyperclipWindowsException("Error calling " + self.f.__name__)
        return ret


def _stringifyText(text):
    """Return *text* as ``str`` or reject unsupported types."""

    accepted_types = (str, int, float, bool)
    if PY2:
        accepted_types = (unicode, str, int, float, bool)  # noqa: F821
    if not isinstance(text, accepted_types):
        raise PyperclipException(
            "only str, int, float, and bool values can be copied to the "
            "clipboard, not %s" % type(text).__name__
        )
    return STR_OR_UNICODE(text)


def _py3_executable_exists(name):
    return shutil.which(name) is not None


def _py2_executable_exists(name):
    with open(os.devnull, "wb") as devnull:
        return subprocess.call(
            ["which", name], stdout=devnull, stderr=devnull
        ) == 0


_executable_exists = _py3_executable_exists if not PY2 else _py2_executable_exists


class _MethodSafeCallable:
    """Callable returned by clipboard initializers.

    It works as a normal callable when assigned to a module/global, but if it
    is stored as a class attribute and accessed through an instance it does not
    bind that instance as an implicit first argument.  This keeps backend
    functions callable in the same way whether they are used directly or from
    a ``unittest`` class attribute.
    """

    def __init__(self, func):
        self._func = func
        self.__name__ = getattr(func, "__name__", type(func).__name__)
        self.__qualname__ = getattr(func, "__qualname__", self.__name__)
        self.__doc__ = getattr(func, "__doc__", None)
        self.__module__ = getattr(func, "__module__", None)
        self.__wrapped__ = func

    def __call__(self, *args, **kwargs):
        return self._func(*args, **kwargs)

    def __get__(self, instance, owner=None):
        if instance is None:
            return self
        return _UnboundClipboardCallable(self._func)

    def __repr__(self):
        return repr(self._func)


class _UnboundClipboardCallable:
    def __init__(self, func):
        self._func = func
        self.__name__ = getattr(func, "__name__", type(func).__name__)
        self.__doc__ = getattr(func, "__doc__", None)
        self.__module__ = getattr(func, "__module__", None)
        self.__wrapped__ = func

    def __call__(self, *args, **kwargs):
        return self._func(*args, **kwargs)

    def __repr__(self):
        return repr(self._func)


def _make_method_safe(func):
    if isinstance(func, _MethodSafeCallable):
        return func
    return _MethodSafeCallable(func)


# ---------------------------------------------------------------------------
# Lazy public entry points


def lazy_load_stub_copy(*args, **kwargs):
    """Initialize the backend on first call, then copy."""

    global copy, paste
    copy, paste = determine_clipboard()
    if len(args) == 2 and not kwargs:
        text = args[1]
    elif args:
        text = args[0]
    else:
        text = kwargs.pop("text", "")
    return copy(text)


def lazy_load_stub_paste(*args, **kwargs):
    """Initialize the backend on first call, then paste."""

    global copy, paste
    copy, paste = determine_clipboard()
    return paste()


copy = lazy_load_stub_copy
paste = lazy_load_stub_paste


def is_available():
    """Return True once a concrete clipboard backend has been selected."""

    return copy is not lazy_load_stub_copy and paste is not lazy_load_stub_paste


def set_clipboard(clipboard):
    """Manually select a clipboard backend by name."""

    global copy, paste
    clipboard_types = {
        "windows": init_windows_clipboard,
        "pbcopy": init_osx_pbcopy_clipboard,
        "pyobjc": init_osx_pyobjc_clipboard,
        "qt": init_qt_clipboard,
        "xclip": init_xclip_clipboard,
        "xsel": init_xsel_clipboard,
        "wl-clipboard": init_wl_clipboard,
        "klipper": init_klipper_clipboard,
        "wsl": init_wsl_clipboard,
        "dev_clipboard": init_dev_clipboard_clipboard,
        "no": init_no_clipboard,
    }
    if clipboard not in clipboard_types:
        raise ValueError(
            "Argument must be one of " + ", ".join(sorted(clipboard_types))
        )
    copy, paste = clipboard_types[clipboard]()


def _is_wsl():
    if platform.system() != "Linux":
        return False
    try:
        with open("/proc/version", "r", encoding="utf-8", errors="ignore") as f:
            version = f.read().lower()
    except OSError:
        return False
    return "microsoft" in version or "wsl" in version


def _has_display():
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def determine_clipboard():
    """Detect and return ``(copy_function, paste_function)``."""

    if os.name == "nt" or platform.system() == "Windows":
        return init_windows_clipboard()

    if "cygwin" in platform.system().lower():
        return init_dev_clipboard_clipboard()

    if _is_wsl():
        return init_wsl_clipboard()

    if platform.system() == "Darwin":
        try:
            return init_osx_pyobjc_clipboard()
        except ImportError:
            return init_osx_pbcopy_clipboard()

    if _executable_exists("xclip"):
        return init_xclip_clipboard()
    if _executable_exists("xsel"):
        return init_xsel_clipboard()
    if _executable_exists("wl-copy") and _executable_exists("wl-paste"):
        return init_wl_clipboard()
    if _executable_exists("klipper") and _executable_exists("qdbus"):
        return init_klipper_clipboard()
    if _has_display():
        try:
            return init_qt_clipboard()
        except ImportError:
            pass

    return init_no_clipboard()


# ---------------------------------------------------------------------------
# No clipboard


def init_no_clipboard():
    def copy_no(*args, **kwargs):
        raise PyperclipException(
            "Pyperclip could not find a copy/paste mechanism for your system. "
            "For more information, please visit "
            "https://pyperclip.readthedocs.io/en/latest/#not-implemented-error"
        )

    def paste_no(*args, **kwargs):
        raise PyperclipException(
            "Pyperclip could not find a copy/paste mechanism for your system. "
            "For more information, please visit "
            "https://pyperclip.readthedocs.io/en/latest/#not-implemented-error"
        )

    return _make_method_safe(copy_no), _make_method_safe(paste_no)


# ---------------------------------------------------------------------------
# macOS


def init_osx_pbcopy_clipboard():
    def copy_osx_pbcopy(text):
        text = _stringifyText(text)
        with subprocess.Popen(
            ["pbcopy"], stdin=subprocess.PIPE, close_fds=True
        ) as p:
            p.communicate(input=text.encode(ENCODING))

    def paste_osx_pbcopy():
        with subprocess.Popen(
            ["pbpaste"], stdout=subprocess.PIPE, close_fds=True
        ) as p:
            stdout, _ = p.communicate()
        return stdout.decode(ENCODING)

    return _make_method_safe(copy_osx_pbcopy), _make_method_safe(paste_osx_pbcopy)


def init_osx_pyobjc_clipboard():
    try:
        import AppKit
    except ImportError as exc:
        raise ImportError(
            "PyObjC is required to use the macOS native clipboard backend"
        ) from exc

    def copy_osx_pyobjc(text):
        text = _stringifyText(text)
        new_str = AppKit.NSString.stringWithString_(text).nsstring()
        new_data = new_str.dataUsingEncoding_(AppKit.NSUTF8StringEncoding)
        board = AppKit.NSPasteboard.generalPasteboard()
        board.declareTypes_owner_([AppKit.NSStringPboardType], None)
        board.setData_forType_(new_data, AppKit.NSStringPboardType)

    def paste_osx_pyobjc():
        board = AppKit.NSPasteboard.generalPasteboard()
        content = board.stringForType_(AppKit.NSStringPboardType)
        return str(content) if content is not None else ""

    return _make_method_safe(copy_osx_pyobjc), _make_method_safe(paste_osx_pyobjc)


# ---------------------------------------------------------------------------
# Qt


def _load_qt_application():
    try:
        from qtpy.QtWidgets import QApplication
    except ImportError:
        try:
            from PyQt5.QtWidgets import QApplication
        except ImportError as exc:
            raise ImportError(
                "The Qt clipboard backend requires PyQt5 or qtpy"
            ) from exc
    return QApplication


def init_qt_clipboard():
    # Validate that a Qt binding is importable now.  The selected binding is
    # then imported lazily again inside copy/paste so importing pyperclip
    # itself never has a Qt dependency.
    _load_qt_application()

    def copy_qt(text):
        text = _stringifyText(text)
        QApplication = _load_qt_application()
        QApplication.clipboard().setText(text)

    def paste_qt():
        QApplication = _load_qt_application()
        return str(QApplication.clipboard().text())

    return _make_method_safe(copy_qt), _make_method_safe(paste_qt)


# ---------------------------------------------------------------------------
# X11 helpers


def _run_copy(command, text):
    text = _stringifyText(text)
    with subprocess.Popen(command, stdin=subprocess.PIPE, close_fds=True) as p:
        p.communicate(input=text.encode(ENCODING))
        if p.returncode not in (None, 0):
            raise PyperclipException("%s failed" % command[0])


def _run_paste(command):
    with subprocess.Popen(command, stdout=subprocess.PIPE, close_fds=True) as p:
        stdout, _ = p.communicate()
    if p.returncode not in (None, 0):
        raise PyperclipException("%s failed" % command[0])
    return stdout.decode(ENCODING)


def init_xclip_clipboard():
    def copy_xclip(text, primary=False):
        selection = "primary" if primary else "clipboard"
        _run_copy(["xclip", "-selection", selection], text)

    def paste_xclip(primary=False):
        selection = "primary" if primary else "clipboard"
        return _run_paste(["xclip", "-selection", selection, "-o"])

    return _make_method_safe(copy_xclip), _make_method_safe(paste_xclip)


def init_xsel_clipboard():
    def copy_xsel(text, primary=False):
        option = "--primary" if primary else "--clipboard"
        _run_copy(["xsel", option], text)

    def paste_xsel(primary=False):
        option = "--primary" if primary else "--clipboard"
        return _run_paste(["xsel", option, "--output"])

    return _make_method_safe(copy_xsel), _make_method_safe(paste_xsel)


# ---------------------------------------------------------------------------
# Wayland


def init_wl_clipboard():
    def copy_wl(text, primary=False):
        text = _stringifyText(text)
        command = ["wl-copy"]
        if primary:
            command.append("--primary")
        if text == "":
            command.append("--clear")
            with subprocess.Popen(command, stdin=subprocess.PIPE, close_fds=True) as p:
                p.communicate()
            return
        with subprocess.Popen(command, stdin=subprocess.PIPE, close_fds=True) as p:
            p.communicate(input=text.encode(ENCODING))

    def paste_wl(primary=False):
        command = ["wl-paste", "--no-newline", "--type", "text/plain"]
        if primary:
            command.append("--primary")
        return _run_paste(command)

    return _make_method_safe(copy_wl), _make_method_safe(paste_wl)


# ---------------------------------------------------------------------------
# KDE Klipper


def init_klipper_clipboard():
    def copy_klipper(text):
        text = _stringifyText(text)
        with subprocess.Popen(
            [
                "qdbus",
                "org.kde.klipper",
                "/klipper",
                "setClipboardContents",
                text,
            ],
            stdin=subprocess.PIPE,
            close_fds=True,
        ) as p:
            p.communicate(input=text.encode(ENCODING))

    def paste_klipper():
        with subprocess.Popen(
            [
                "qdbus",
                "org.kde.klipper",
                "/klipper",
                "getClipboardContents",
            ],
            stdout=subprocess.PIPE,
            close_fds=True,
        ) as p:
            stdout, _ = p.communicate()
        clipboard = stdout.decode(ENCODING)
        assert len(clipboard) > 0
        return clipboard.rstrip("\n")

    return _make_method_safe(copy_klipper), _make_method_safe(paste_klipper)


# ---------------------------------------------------------------------------
# Cygwin


def init_dev_clipboard_clipboard():
    def copy_dev_clipboard(text):
        text = _stringifyText(text)
        if text == "":
            warnings.warn(
                "Pyperclip cannot copy a blank string to the clipboard on "
                "Cygwin. This is effectively a no-op.",
                stacklevel=2,
            )
        if "\r" in text:
            warnings.warn(
                "Pyperclip cannot handle \\r on Cygwin.", stacklevel=2
            )
        with open("/dev/clipboard", "w", encoding=ENCODING) as fd:
            fd.write(text)

    def paste_dev_clipboard():
        with open("/dev/clipboard", "r", encoding=ENCODING) as fd:
            return fd.read()

    return _make_method_safe(copy_dev_clipboard), _make_method_safe(
        paste_dev_clipboard
    )


# ---------------------------------------------------------------------------
# WSL


def init_wsl_clipboard():
    def copy_wsl(text):
        text = _stringifyText(text)
        with subprocess.Popen(
            ["clip.exe"], stdin=subprocess.PIPE, close_fds=True
        ) as p:
            p.communicate(input=text.encode("utf-16le"))

    def paste_wsl():
        with subprocess.Popen(
            ["powershell.exe", "-command", "Get-Clipboard"],
            stdout=subprocess.PIPE,
            close_fds=True,
        ) as p:
            stdout, _ = p.communicate()
        return stdout.decode("utf-8").rstrip("\r\n")

    return _make_method_safe(copy_wsl), _make_method_safe(paste_wsl)


# ---------------------------------------------------------------------------
# Windows


def init_windows_clipboard():
    from ctypes.wintypes import BOOL, DWORD, HANDLE, HGLOBAL, HWND, LPVOID, UINT

    windll = ctypes.windll
    kernel32 = windll.kernel32
    user32 = windll.user32

    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002

    user32.OpenClipboard.argtypes = [HWND]
    user32.OpenClipboard.restype = BOOL
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = BOOL
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = BOOL
    user32.GetClipboardData.argtypes = [UINT]
    user32.GetClipboardData.restype = HANDLE
    user32.SetClipboardData.argtypes = [UINT, HANDLE]
    user32.SetClipboardData.restype = HANDLE

    kernel32.GlobalAlloc.argtypes = [UINT, c_size_t]
    kernel32.GlobalAlloc.restype = HGLOBAL
    kernel32.GlobalLock.argtypes = [HGLOBAL]
    kernel32.GlobalLock.restype = LPVOID
    kernel32.GlobalUnlock.argtypes = [HGLOBAL]
    kernel32.GlobalUnlock.restype = BOOL
    kernel32.GlobalFree.argtypes = [HGLOBAL]
    kernel32.GlobalFree.restype = HGLOBAL

    @contextlib.contextmanager
    def clipboard():
        if not user32.OpenClipboard(None):
            raise PyperclipWindowsException("OpenClipboard failed")
        try:
            yield
        finally:
            if not user32.CloseClipboard():
                raise PyperclipWindowsException("CloseClipboard failed")

    def copy_windows(text):
        text = _stringifyText(text)
        data = text.encode("utf-16le") + b"\x00\x00"
        with clipboard():
            if not user32.EmptyClipboard():
                raise PyperclipWindowsException("EmptyClipboard failed")
            h_global = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
            if not h_global:
                raise PyperclipWindowsException("GlobalAlloc failed")
            try:
                ptr = kernel32.GlobalLock(h_global)
                if not ptr:
                    raise PyperclipWindowsException("GlobalLock failed")
                try:
                    ctypes.memmove(ptr, data, len(data))
                finally:
                    kernel32.GlobalUnlock(h_global)
                if not user32.SetClipboardData(CF_UNICODETEXT, h_global):
                    raise PyperclipWindowsException("SetClipboardData failed")
                h_global = None
            finally:
                if h_global is not None:
                    kernel32.GlobalFree(h_global)

    def paste_windows():
        with clipboard():
            h_clipboard = user32.GetClipboardData(CF_UNICODETEXT)
            if not h_clipboard:
                return ""
            ptr = kernel32.GlobalLock(h_clipboard)
            if not ptr:
                return ""
            try:
                return ctypes.wstring_at(ptr)
            finally:
                kernel32.GlobalUnlock(h_clipboard)

    return _make_method_safe(copy_windows), _make_method_safe(paste_windows)


__all__ = [
    "copy",
    "paste",
    "set_clipboard",
    "determine_clipboard",
    "is_available",
]
