import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from src import win_launch


class WinLaunchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_gui_python_prefers_pythonw_sibling(self):
        exe = self.tmp / "python.exe"
        exe.write_text("", encoding="utf-8")
        with mock.patch.object(win_launch.sys, "platform", "win32"), mock.patch.object(
            win_launch.sys, "executable", str(exe)
        ):
            self.assertEqual(win_launch.gui_python(), str(exe))
            (self.tmp / "pythonw.exe").write_text("", encoding="utf-8")
            self.assertEqual(win_launch.gui_python(), str(self.tmp / "pythonw.exe"))

    def test_log_path_stays_under_logs_dir(self):
        p = win_launch.log_path("app.log", self.tmp)
        self.assertEqual(p, self.tmp / "logs" / "app.log")
        p2 = win_launch.log_path("../../evil.log", self.tmp)
        self.assertEqual(p2.parent, self.tmp / "logs")
        self.assertEqual(p2.name, "evil.log")

    def test_rotate_log(self):
        log = self.tmp / "app.log"
        log.write_text("x" * 100, encoding="utf-8")
        win_launch.rotate_log(log, max_bytes=50)
        self.assertFalse(log.exists())
        self.assertIn("x", (self.tmp / "app.log.old").read_text(encoding="utf-8"))
        log.write_text("small", encoding="utf-8")
        win_launch.rotate_log(log, max_bytes=50)
        self.assertTrue(log.exists())

    def test_spawn_python_uses_pythonw_log_and_hidden_flags(self):
        fake = mock.Mock()
        with mock.patch.object(win_launch, "gui_python", return_value=r"C:\venv\Scripts\pythonw.exe"), \
                mock.patch.object(win_launch, "hidden_flags", return_value=123), \
                mock.patch("src.win_launch.subprocess.Popen", return_value=fake) as popen:
            proc = win_launch.spawn_python(["-m", "src.app"], "app.log", cwd=self.tmp, runtime_dir=self.tmp)
        self.assertIs(proc, fake)
        args, kwargs = popen.call_args
        self.assertEqual(args[0], [r"C:\venv\Scripts\pythonw.exe", "-u", "-m", "src.app"])
        self.assertEqual(kwargs["cwd"], str(self.tmp))
        self.assertEqual(kwargs["stdin"], win_launch.subprocess.DEVNULL)
        self.assertEqual(kwargs["stderr"], win_launch.subprocess.STDOUT)
        self.assertEqual(kwargs["creationflags"], 123)
        self.assertEqual(kwargs["env"]["PYTHONIOENCODING"], "utf-8")
        self.assertTrue((self.tmp / "logs" / "app.log").exists())

    def test_hidden_flags_matches_platform(self):
        flags = win_launch.hidden_flags()
        self.assertIsInstance(flags, int)
        if sys.platform == "win32":
            self.assertEqual(flags, getattr(win_launch.subprocess, "CREATE_NO_WINDOW", 0))

    def test_notify_error_prints_with_console(self):
        with mock.patch("builtins.print") as p, mock.patch.object(win_launch, "has_console", return_value=True):
            win_launch.notify_error("配置", "缺少 key")
        p.assert_called_once()
        self.assertIn("缺少 key", p.call_args[0][0])

    def test_notify_error_pops_dialog_without_console(self):
        calls = []

        class FakeUser32:
            def MessageBoxW(self, hwnd, text, title, flags):
                calls.append((text, title, flags))
                return 1

        fake_ctypes = types.SimpleNamespace(windll=types.SimpleNamespace(user32=FakeUser32()))
        with mock.patch.object(win_launch.sys, "platform", "win32"), \
                mock.patch.object(win_launch, "has_console", return_value=False), \
                mock.patch.dict(sys.modules, {"ctypes": fake_ctypes}), \
                mock.patch("builtins.print"):
            win_launch.notify_error("配置", "缺少 key")
        self.assertEqual(len(calls), 1)
        self.assertIn("缺少 key", calls[0][0])
        self.assertEqual(calls[0][2], 0x10)


if __name__ == "__main__":
    unittest.main()
