import os
import subprocess
import sys
import types

import pytest

import pyperclip


def test_version_and_public_exports():
    assert isinstance(pyperclip.__version__, str)
    assert callable(pyperclip.copy)
    assert callable(pyperclip.paste)
    assert callable(pyperclip.set_clipboard)
    assert callable(pyperclip.determine_clipboard)
    assert callable(pyperclip.is_available)
    for name in ("copy", "paste", "set_clipboard", "determine_clipboard"):
        assert name in pyperclip.__all__


def test_stringify_supported_values():
    assert pyperclip._stringifyText("text") == "text"
    assert pyperclip._stringifyText(42) == "42"
    assert pyperclip._stringifyText(-1) == "-1"
    assert pyperclip._stringifyText(3.141592) == "3.141592"
    assert pyperclip._stringifyText(True) == "True"
    assert pyperclip._stringifyText(False) == "False"


def test_stringify_rejects_unsupported_values():
    with pytest.raises(pyperclip.PyperclipException):
        pyperclip._stringifyText(None)
    with pytest.raises(pyperclip.PyperclipException):
        pyperclip._stringifyText([2, 4, 6, 8])
    with pytest.raises(pyperclip.PyperclipException):
        pyperclip._stringifyText({"a": 1})


def test_executable_exists():
    assert pyperclip._executable_exists(sys.executable)
    assert not pyperclip._executable_exists("definitely-not-a-real-command-987654")


def test_no_clipboard_backend_raises():
    copy_func, paste_func = pyperclip.init_no_clipboard()
    with pytest.raises(pyperclip.PyperclipException):
        copy_func("foo")
    with pytest.raises(pyperclip.PyperclipException):
        paste_func()


def test_initializer_callables_tolerate_class_attribute_binding():
    copy_func, paste_func = pyperclip.init_no_clipboard()

    class Holder:
        copy = copy_func
        paste = paste_func

    holder = Holder()
    with pytest.raises(pyperclip.PyperclipException):
        holder.copy("foo")
    with pytest.raises(pyperclip.PyperclipException):
        holder.paste()


def test_set_clipboard_rejects_unknown_name():
    with pytest.raises(ValueError):
        pyperclip.set_clipboard("not-a-real-backend")


def test_set_clipboard_no_and_is_available():
    old_copy, old_paste = pyperclip.copy, pyperclip.paste
    try:
        pyperclip.set_clipboard("no")
        assert pyperclip.is_available()
        with pytest.raises(pyperclip.PyperclipException):
            pyperclip.copy("foo")
        with pytest.raises(pyperclip.PyperclipException):
            pyperclip.paste()
    finally:
        pyperclip.copy = old_copy
        pyperclip.paste = old_paste


def test_lazy_copy_initializes_backend_once(monkeypatch):
    calls = []

    def fake_copy(text):
        calls.append(("copy", text))

    def fake_paste():
        calls.append(("paste",))
        return "pasted"

    monkeypatch.setattr(pyperclip, "copy", pyperclip.lazy_load_stub_copy)
    monkeypatch.setattr(pyperclip, "paste", pyperclip.lazy_load_stub_paste)
    monkeypatch.setattr(
        pyperclip, "determine_clipboard", lambda: (fake_copy, fake_paste)
    )

    assert pyperclip.copy("hello") is None
    assert calls == [("copy", "hello")]
    assert pyperclip.paste() == "pasted"
    assert calls == [("copy", "hello"), ("paste",)]
    assert pyperclip.copy is fake_copy
    assert pyperclip.paste is fake_paste


class FakeProcess:
    def __init__(self, command, stdin=None, stdout=None, close_fds=None):
        self.command = command
        self.stdin = stdin
        self.stdout = stdout
        self.close_fds = close_fds
        self.returncode = 0
        self._input = b""
        self._output = b""

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def communicate(self, input=None):
        self._input = input
        if self.command[:1] == ["wl-paste"]:
            self._output = "from-wayland".encode(pyperclip.ENCODING)
        elif self.command[:1] == ["xclip"] and "-o" in self.command:
            self._output = "from-xclip".encode(pyperclip.ENCODING)
        elif self.command[:1] == ["xsel"] and "--output" in self.command:
            self._output = "from-xsel".encode(pyperclip.ENCODING)
        elif self.command[:1] == ["powershell.exe"]:
            self._output = "from-wsl\r\n".encode("utf-8")
        return self._output, b""


def _fake_popen(processes, command, *args, **kwargs):
    process = FakeProcess(command, *args, **kwargs)
    processes.append(process)
    return process


def test_xclip_primary_selection(monkeypatch):
    processes = []
    monkeypatch.setattr(
        pyperclip.subprocess,
        "Popen",
        lambda command, *args, **kwargs: _fake_popen(
            processes, command, *args, **kwargs
        ),
    )
    copy_func, paste_func = pyperclip.init_xclip_clipboard()
    copy_func("text", primary=True)
    assert processes[-1].command == ["xclip", "-selection", "primary"]
    assert processes[-1]._input == b"text"
    assert paste_func(primary=True) == "from-xclip"
    assert processes[-1].command == [
        "xclip",
        "-selection",
        "primary",
        "-o",
    ]


def test_xsel_primary_selection(monkeypatch):
    processes = []
    monkeypatch.setattr(
        pyperclip.subprocess,
        "Popen",
        lambda command, *args, **kwargs: _fake_popen(
            processes, command, *args, **kwargs
        ),
    )
    copy_func, paste_func = pyperclip.init_xsel_clipboard()
    copy_func("text", primary=True)
    assert processes[-1].command == ["xsel", "--primary"]
    assert paste_func(primary=False) == "from-xsel"
    assert processes[-1].command == ["xsel", "--clipboard", "--output"]


def test_wl_clipboard_clears_empty_text(monkeypatch):
    processes = []
    monkeypatch.setattr(
        pyperclip.subprocess,
        "Popen",
        lambda command, *args, **kwargs: _fake_popen(
            processes, command, *args, **kwargs
        ),
    )
    copy_func, paste_func = pyperclip.init_wl_clipboard()
    copy_func("", primary=True)
    assert processes[-1].command == ["wl-copy", "--primary", "--clear"]
    assert paste_func() == "from-wayland"
    assert processes[-1].command == [
        "wl-paste",
        "--no-newline",
        "--type",
        "text/plain",
    ]


def test_wsl_copy_encoding(monkeypatch):
    processes = []
    monkeypatch.setattr(
        pyperclip.subprocess,
        "Popen",
        lambda command, *args, **kwargs: _fake_popen(
            processes, command, *args, **kwargs
        ),
    )
    copy_func, paste_func = pyperclip.init_wsl_clipboard()
    copy_func("text")
    assert processes[-1].command == ["clip.exe"]
    assert processes[-1]._input == "text".encode("utf-16le")
    assert paste_func() == "from-wsl"
    assert processes[-1].command == [
        "powershell.exe",
        "-command",
        "Get-Clipboard",
    ]


@pytest.mark.skipif(os.name != "nt", reason="Windows clipboard only")
def test_windows_backend_round_trip():
    copy_func, paste_func = pyperclip.init_windows_clipboard()
    text = "pyper\r\nclip \u4f60\u597d \U0001f642"
    copy_func(text)
    assert paste_func() == text
    copy_func("")
    assert paste_func() == ""


@pytest.mark.skipif(os.name != "nt", reason="Windows clipboard only")
def test_windows_backend_type_conversion():
    copy_func, paste_func = pyperclip.init_windows_clipboard()
    copy_func(42)
    assert paste_func() == "42"
    copy_func(True)
    assert paste_func() == "True"
