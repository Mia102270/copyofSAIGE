from __future__ import annotations

import base64
import os
import sys
import unittest
from unittest import mock


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

import pyperclip


class FakeProcess:
    instances = []
    stdout_data = b"clipboard text"
    returncode = 0

    def __init__(self, command, **kwargs):
        self.command = command
        self.kwargs = kwargs
        self.input = None
        FakeProcess.instances.append(self)

    def communicate(self, input=None):
        self.input = input
        return self.stdout_data, b""


class ClipboardTestBase(unittest.TestCase):
    def setUp(self):
        FakeProcess.instances = []
        FakeProcess.stdout_data = b"clipboard text"

    def install_backend(self, backend):
        copy_fn, paste_fn = backend()
        self.copy = copy_fn
        self.paste = paste_fn


class TestCoreAPI(unittest.TestCase):
    def setUp(self):
        pyperclip.set_clipboard("no")

    def test_no_clipboard_copy_raises(self):
        with self.assertRaises(pyperclip.PyperclipException):
            pyperclip.copy("foo")

    def test_no_clipboard_paste_raises(self):
        with self.assertRaises(pyperclip.PyperclipException):
            pyperclip.paste()

    def test_is_available_after_explicit_backend(self):
        self.assertTrue(pyperclip.is_available())

    def test_set_clipboard_rejects_unknown_name(self):
        with self.assertRaises(ValueError):
            pyperclip.set_clipboard("not-a-clipboard")

    def test_copy_rejects_unsupported_values(self):
        for value in (None, [2, 4, 6], {"a": 1}, (1, 2)):
            with self.subTest(value=value):
                with self.assertRaises(pyperclip.PyperclipException):
                    pyperclip.copy(value)

    def test_executable_exists_uses_which(self):
        with mock.patch.object(pyperclip.shutil, "which", return_value="/bin/xclip"):
            self.assertTrue(pyperclip._executable_exists("xclip"))
        with mock.patch.object(pyperclip.shutil, "which", return_value=None):
            self.assertFalse(pyperclip._executable_exists("xclip"))


class TestNoClipboardAsClassAttribute(unittest.TestCase):
    copy, paste = pyperclip.init_no_clipboard()

    def test_copy_with_extra_self(self):
        with self.assertRaises(RuntimeError):
            self.copy("foo")

    def test_paste_with_extra_self(self):
        with self.assertRaises(RuntimeError):
            self.paste()


class TestSubprocessBackends(ClipboardTestBase):
    @mock.patch("pyperclip.subprocess.Popen", side_effect=FakeProcess)
    def test_pbcopy_roundtrip(self, popen):
        self.install_backend(pyperclip.init_osx_pbcopy_clipboard)
        self.copy("hello")
        self.assertEqual(popen.call_args_list[0][0][0], ["pbcopy", "-w"])
        self.assertEqual(popen.call_args_list[0][1]["stdin"], pyperclip.subprocess.PIPE)
        self.assertEqual(FakeProcess.instances[0].input, b"hello")

        self.assertEqual(self.paste(), "clipboard text")
        self.assertEqual(popen.call_args_list[1][0][0], ["pbpaste"])

    @mock.patch("pyperclip.subprocess.Popen", side_effect=FakeProcess)
    def test_xclip_primary_selection(self, popen):
        self.install_backend(pyperclip.init_xclip_clipboard)
        self.copy("primary text", primary=True)
        self.assertEqual(
            popen.call_args_list[0][0][0],
            ["xclip", "-selection", "primary"],
        )
        self.assertEqual(self.paste(primary=True), "clipboard text")
        self.assertEqual(
            popen.call_args_list[1][0][0],
            ["xclip", "-selection", "primary", "-o"],
        )

    @mock.patch("pyperclip.subprocess.Popen", side_effect=FakeProcess)
    def test_xsel_roundtrip(self, popen):
        self.install_backend(pyperclip.init_xsel_clipboard)
        self.copy("text")
        self.assertEqual(
            popen.call_args_list[0][0][0],
            ["xsel", "--clipboard", "--input"],
        )
        self.assertEqual(self.paste(), "clipboard text")
        self.assertEqual(
            popen.call_args_list[1][0][0],
            ["xsel", "--clipboard", "--output"],
        )

    @mock.patch("pyperclip.subprocess.Popen", side_effect=FakeProcess)
    def test_wl_clipboard_clear_and_paste(self, popen):
        self.install_backend(pyperclip.init_wl_clipboard)
        self.copy("")
        self.assertEqual(
            popen.call_args_list[0][0][0],
            ["wl-copy", "--clear"],
        )
        self.assertEqual(self.paste(primary=True), "clipboard text")
        self.assertEqual(
            popen.call_args_list[1][0][0],
            ["wl-paste", "--no-newline", "--primary", "--type", "text/plain"],
        )

    @mock.patch("pyperclip.subprocess.Popen", side_effect=FakeProcess)
    def test_klipper_roundtrip(self, popen):
        self.install_backend(pyperclip.init_klipper_clipboard)
        self.copy("kde text")
        self.assertEqual(
            popen.call_args_list[0][0][0],
            ["qdbus", "org.kde.klipper", "/klipper", "setClipboardContents", "kde text"],
        )
        self.assertEqual(self.paste(), "clipboard text")
        self.assertEqual(
            popen.call_args_list[1][0][0],
            ["qdbus", "org.kde.klipper", "/klipper", "getClipboardContents"],
        )

    @mock.patch("pyperclip.subprocess.Popen", side_effect=FakeProcess)
    def test_wsl_roundtrip(self, popen):
        self.install_backend(pyperclip.init_wsl_clipboard)
        self.copy("wsl text")
        self.assertEqual(popen.call_args_list[0][0][0], ["clip.exe"])
        self.assertEqual(FakeProcess.instances[0].input, "wsl text".encode("utf-16le"))

        encoded = base64.b64encode("clipboard text".encode("utf-8"))
        FakeProcess.stdout_data = encoded
        self.assertEqual(self.paste(), "clipboard text")
        self.assertEqual(popen.call_args_list[1][0][0][0], "powershell.exe")


class TestDevClipboard(unittest.TestCase):
    @mock.patch("pyperclip.os.path.exists", return_value=True)
    @mock.patch("builtins.open", new_callable=mock.mock_open)
    def test_roundtrip(self, mock_file, exists):
        copy_fn, paste_fn = pyperclip.init_dev_clipboard_clipboard()
        copy_fn("cygwin text")
        mock_file.assert_called_with("/dev/clipboard", "wt", encoding="utf-8")
        mock_file().write.assert_called_once_with("cygwin text")

        mock_file().read.return_value = "pasted"
        self.assertEqual(paste_fn(), "pasted")


class TestDetermineClipboard(unittest.TestCase):
    @mock.patch.object(pyperclip.platform, "system", return_value="Windows")
    @mock.patch.object(pyperclip, "init_windows_clipboard")
    def test_windows(self, init_windows, system):
        result = pyperclip.determine_clipboard()
        self.assertEqual(result, init_windows.return_value)

    @mock.patch.object(pyperclip.os, "name", "posix")
    @mock.patch.object(pyperclip.platform, "system", return_value="Darwin")
    @mock.patch.object(pyperclip, "init_osx_pyobjc_clipboard")
    def test_macos_pyobjc(self, init_pyobjc, system):
        result = pyperclip.determine_clipboard()
        self.assertEqual(result, init_pyobjc.return_value)

    @mock.patch.object(pyperclip.os, "name", "posix")
    @mock.patch.object(pyperclip.platform, "system", return_value="Darwin")
    @mock.patch.object(
        pyperclip, "init_osx_pyobjc_clipboard", side_effect=ImportError
    )
    @mock.patch.object(pyperclip, "init_osx_pbcopy_clipboard")
    def test_macos_fallback(self, init_pbcopy, init_pyobjc, system):
        result = pyperclip.determine_clipboard()
        self.assertEqual(result, init_pbcopy.return_value)

    @mock.patch.object(pyperclip.os, "name", "posix")
    @mock.patch.object(pyperclip.platform, "system", return_value="Linux")
    @mock.patch.object(pyperclip, "_is_wsl", return_value=False)
    @mock.patch.object(pyperclip.os.environ, "get", side_effect=lambda k, v=None: {"DISPLAY": ":0"}.get(k))
    @mock.patch.object(pyperclip, "_executable_exists", return_value=True)
    @mock.patch.object(pyperclip, "init_xclip_clipboard")
    def test_linux_xclip(self, init_xclip, exists, environ_get, is_wsl, system):
        result = pyperclip.determine_clipboard()
        self.assertEqual(result, init_xclip.return_value)

    @mock.patch.object(pyperclip.os, "name", "posix")
    @mock.patch.object(pyperclip.platform, "system", return_value="Linux")
    @mock.patch.object(pyperclip, "_is_wsl", return_value=False)
    @mock.patch.object(pyperclip.os.environ, "get", side_effect=lambda k, v=None: {"WAYLAND_DISPLAY": "wayland-0"}.get(k))
    @mock.patch.object(pyperclip, "_executable_exists", return_value=True)
    @mock.patch.object(pyperclip, "init_wl_clipboard")
    def test_linux_wayland(self, init_wl, exists, environ_get, is_wsl, system):
        result = pyperclip.determine_clipboard()
        self.assertEqual(result, init_wl.return_value)

    @mock.patch.object(pyperclip.os, "name", "posix")
    @mock.patch.object(pyperclip.platform, "system", return_value="Linux")
    @mock.patch.object(pyperclip, "_is_wsl", return_value=False)
    @mock.patch.object(pyperclip.os.environ, "get", return_value=None)
    @mock.patch.object(pyperclip, "init_no_clipboard")
    def test_linux_no_display(self, init_no, environ_get, is_wsl, system):
        result = pyperclip.determine_clipboard()
        self.assertEqual(result, init_no.return_value)


@unittest.skipUnless(os.name == "nt", "Windows backend can only run on Windows")
class TestWindowsClipboard(unittest.TestCase):
    def test_copy_and_paste_unicode(self):
        copy_fn, paste_fn = pyperclip.init_windows_clipboard()
        message = "Hello Windows: \u4f60\u597d \U0001f30d"
        copy_fn(message)
        self.assertEqual(paste_fn(), message)

    def test_class_attribute_tolerance(self):
        self.copy, self.paste = pyperclip.init_windows_clipboard()
        self.copy("pyper\r\nclip")
        self.assertEqual(self.paste(), "pyper\r\nclip")


if __name__ == "__main__":
    unittest.main()
