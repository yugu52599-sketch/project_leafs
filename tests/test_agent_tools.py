import shutil
import tempfile
import unittest
from pathlib import Path

from src.agent.tools import (
    PathEscapeError,
    TOOL_SPECS,
    ToolResult,
    execute_tool,
    resolve_in_workspace,
    run_command,
)


class ToolSpecTests(unittest.TestCase):
    def test_tool_names(self):
        names = [spec["name"] for spec in TOOL_SPECS]
        self.assertEqual(
            set(names),
            {
                "read_file",
                "write_file",
                "edit_file",
                "list_dir",
                "grep",
                "run_command",
                "web_fetch",
            },
        )
        self.assertEqual(len(names), 7)

    def test_each_spec_is_openai_function_schema(self):
        for spec in TOOL_SPECS:
            self.assertIsInstance(spec["name"], str)
            self.assertIsInstance(spec["description"], str)
            self.assertTrue(spec["description"])
            params = spec["parameters"]
            self.assertEqual(params.get("type"), "object")
            self.assertIsInstance(params.get("properties"), dict)

    def test_parameters_match_plan(self):
        specs = {s["name"]: s["parameters"] for s in TOOL_SPECS}
        self.assertEqual(
            set(specs["read_file"]["properties"]), {"path", "offset", "limit"}
        )
        self.assertEqual(specs["read_file"]["required"], ["path"])
        self.assertEqual(
            set(specs["write_file"]["properties"]), {"path", "content"}
        )
        self.assertEqual(set(specs["write_file"]["required"]), {"path", "content"})
        self.assertEqual(
            set(specs["edit_file"]["properties"]), {"path", "old", "new"}
        )
        self.assertEqual(set(specs["edit_file"]["required"]), {"path", "old", "new"})
        self.assertIn("path", specs["list_dir"]["properties"])
        self.assertEqual(
            set(specs["grep"]["properties"]), {"pattern", "path", "glob"}
        )
        self.assertEqual(specs["grep"]["required"], ["pattern"])
        self.assertEqual(
            set(specs["run_command"]["properties"]), {"command", "cwd", "timeout"}
        )
        self.assertEqual(specs["run_command"]["required"], ["command"])
        self.assertEqual(set(specs["web_fetch"]["properties"]), {"url", "timeout"})
        self.assertEqual(specs["web_fetch"]["required"], ["url"])

    def test_tool_result_defaults(self):
        result = ToolResult(ok=True, output="hi")
        self.assertEqual(result.error, "")
        self.assertTrue(result.ok)


class ResolveTests(unittest.TestCase):
    def setUp(self):
        self.ws = Path(tempfile.mkdtemp()).resolve()

    def tearDown(self):
        shutil.rmtree(self.ws, ignore_errors=True)

    def test_relative_inside_workspace(self):
        self.assertEqual(
            resolve_in_workspace(self.ws, "a/b.txt"),
            (self.ws / "a" / "b.txt").resolve(),
        )

    def test_dotdot_escape_raises(self):
        with self.assertRaises(PathEscapeError):
            resolve_in_workspace(self.ws, "../evil")

    def test_nested_dotdot_escape_raises(self):
        with self.assertRaises(PathEscapeError):
            resolve_in_workspace(self.ws, "a/../../evil")

    def test_absolute_inside_allowed(self):
        target = (self.ws / "ok.txt").resolve()
        self.assertEqual(resolve_in_workspace(self.ws, str(target)), target)

    def test_absolute_outside_raises(self):
        with self.assertRaises(PathEscapeError):
            resolve_in_workspace(self.ws, "C:/Windows/win.ini")


class ExecuteToolTests(unittest.TestCase):
    def setUp(self):
        self.ws = Path(tempfile.mkdtemp()).resolve()

    def tearDown(self):
        shutil.rmtree(self.ws, ignore_errors=True)

    def test_write_file_creates_parent_and_read_file_returns_content(self):
        res = execute_tool(
            "write_file", {"path": "sub/a.py", "content": "x = 1\ny = 2\n"}, self.ws
        )
        self.assertTrue(res.ok, res.error)
        self.assertTrue((self.ws / "sub" / "a.py").is_file())

        res = execute_tool("read_file", {"path": "sub/a.py"}, self.ws)
        self.assertTrue(res.ok, res.error)
        self.assertIn("x = 1", res.output)
        self.assertIn("y = 2", res.output)

    def test_edit_file_replaces_unique_old(self):
        execute_tool("write_file", {"path": "a.py", "content": "x = 1\n"}, self.ws)
        res = execute_tool(
            "edit_file", {"path": "a.py", "old": "x", "new": "y"}, self.ws
        )
        self.assertTrue(res.ok, res.error)
        content = (self.ws / "a.py").read_text(encoding="utf-8")
        self.assertEqual(content, "y = 1\n")

    def test_edit_file_missing_old_fails(self):
        execute_tool("write_file", {"path": "a.py", "content": "x = 1\n"}, self.ws)
        res = execute_tool(
            "edit_file", {"path": "a.py", "old": "zzz", "new": "y"}, self.ws
        )
        self.assertFalse(res.ok)
        self.assertTrue(res.error)
        self.assertEqual(
            (self.ws / "a.py").read_text(encoding="utf-8"), "x = 1\n"
        )

    def test_edit_file_ambiguous_old_fails(self):
        execute_tool("write_file", {"path": "a.py", "content": "a\na\n"}, self.ws)
        res = execute_tool(
            "edit_file", {"path": "a.py", "old": "a", "new": "b"}, self.ws
        )
        self.assertFalse(res.ok)
        self.assertEqual((self.ws / "a.py").read_text(encoding="utf-8"), "a\na\n")

    def test_edit_file_missing_file_fails(self):
        res = execute_tool(
            "edit_file", {"path": "nope.py", "old": "x", "new": "y"}, self.ws
        )
        self.assertFalse(res.ok)

    def test_write_file_path_escape_rejected(self):
        res = execute_tool(
            "write_file", {"path": "../evil.txt", "content": "bad"}, self.ws
        )
        self.assertFalse(res.ok)
        self.assertFalse((self.ws.parent / "evil.txt").exists())

    def test_read_file_absolute_outside_rejected(self):
        res = execute_tool("read_file", {"path": "C:/Windows/win.ini"}, self.ws)
        self.assertFalse(res.ok)

    def test_read_file_missing_fails(self):
        res = execute_tool("read_file", {"path": "missing.txt"}, self.ws)
        self.assertFalse(res.ok)
        self.assertTrue(res.error)

    def test_list_dir_returns_names(self):
        (self.ws / "a.txt").write_text("hi", encoding="utf-8")
        (self.ws / "sub").mkdir()
        res = execute_tool("list_dir", {}, self.ws)
        self.assertTrue(res.ok, res.error)
        self.assertIn("a.txt", res.output)
        self.assertIn("sub", res.output)

    def test_list_dir_escape_rejected(self):
        res = execute_tool("list_dir", {"path": ".."}, self.ws)
        self.assertFalse(res.ok)

    def test_grep_finds_matches_and_skips_vendor_dirs(self):
        (self.ws / "a.py").write_text("def foo():\n    pass\n", encoding="utf-8")
        (self.ws / "b.txt").write_text("foo bar\n", encoding="utf-8")
        venv = self.ws / ".venv" / "lib"
        venv.mkdir(parents=True)
        (venv / "dep.py").write_text("foo in venv\n", encoding="utf-8")
        gitdir = self.ws / ".git"
        gitdir.mkdir()
        (gitdir / "config").write_text("foo in git\n", encoding="utf-8")

        res = execute_tool("grep", {"pattern": "foo"}, self.ws)
        self.assertTrue(res.ok, res.error)
        self.assertIn("a.py", res.output)
        self.assertIn("b.txt", res.output)
        self.assertNotIn(".venv", res.output)
        self.assertNotIn(".git", res.output)

        res = execute_tool("grep", {"pattern": "foo", "glob": "*.py"}, self.ws)
        self.assertTrue(res.ok, res.error)
        self.assertIn("a.py", res.output)
        self.assertNotIn("b.txt", res.output)

    def test_grep_invalid_regex_fails(self):
        res = execute_tool("grep", {"pattern": "["}, self.ws)
        self.assertFalse(res.ok)
        self.assertTrue(res.error)

    def test_grep_caps_at_200_lines(self):
        (self.ws / "many.txt").write_text(
            "".join(f"match {i}\n" for i in range(300)), encoding="utf-8"
        )
        res = execute_tool("grep", {"pattern": "match"}, self.ws)
        self.assertTrue(res.ok, res.error)
        matching = [ln for ln in res.output.splitlines() if "match" in ln]
        self.assertEqual(len(matching), 200)

    def test_read_file_limit_and_offset(self):
        (self.ws / "rows.txt").write_text(
            "".join(f"row-{i}\n" for i in range(10)), encoding="utf-8"
        )
        res = execute_tool("read_file", {"path": "rows.txt", "limit": 3}, self.ws)
        self.assertTrue(res.ok, res.error)
        self.assertIn("row-0", res.output)
        self.assertIn("row-2", res.output)
        self.assertNotIn("row-3", res.output)

        res = execute_tool(
            "read_file", {"path": "rows.txt", "offset": 5, "limit": 2}, self.ws
        )
        self.assertTrue(res.ok, res.error)
        self.assertIn("row-5", res.output)
        self.assertIn("row-6", res.output)
        self.assertNotIn("row-4", res.output)
        self.assertNotIn("row-7", res.output)

    def test_read_file_truncates_very_long_content(self):
        (self.ws / "big.txt").write_text("a" * 20000, encoding="utf-8")
        res = execute_tool("read_file", {"path": "big.txt"}, self.ws)
        self.assertTrue(res.ok, res.error)
        self.assertLessEqual(len(res.output), 16 * 1024 + 200)
        self.assertIn("truncat", res.output.lower())

    def test_unknown_tool_fails(self):
        res = execute_tool("no_such_tool", {}, self.ws)
        self.assertFalse(res.ok)
        self.assertTrue(res.error)

    def test_missing_required_args_fail_gracefully(self):
        for name in ("read_file", "write_file", "edit_file", "grep", "run_command"):
            res = execute_tool(name, {}, self.ws)
            self.assertFalse(res.ok, f"{name} should fail without args")

    def test_web_fetch_requires_url(self):
        res = execute_tool("web_fetch", {}, self.ws)
        self.assertFalse(res.ok)
        self.assertTrue(res.error)

    def test_run_command_via_execute_tool(self):
        res = execute_tool("run_command", {"command": "Write-Output hello"}, self.ws)
        self.assertTrue(res.ok, res.error)
        self.assertIn("hello", res.output)


class AgentSafetyTests(unittest.TestCase):
    def setUp(self):
        self.ws = Path(tempfile.mkdtemp()).resolve()
        (self.ws / ".env").write_text("OPENAI_API_KEY=sk-secret\n", encoding="utf-8")
        (self.ws / "runtime").mkdir()
        (self.ws / "runtime" / "providers.json").write_text('{"api_key":"sk"}', encoding="utf-8")
        (self.ws / "notes.txt").write_text("hello world\n", encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.ws, ignore_errors=True)

    def test_sensitive_files_blocked_for_all_file_tools(self):
        for args in ({"path": ".env"}, {"path": "runtime/providers.json"}):
            self.assertFalse(execute_tool("read_file", args, self.ws).ok)
            self.assertFalse(execute_tool("write_file", {**args, "content": "x"}, self.ws).ok)
            self.assertFalse(execute_tool("edit_file", {**args, "old": "a", "new": "b"}, self.ws).ok)
        self.assertFalse(execute_tool("grep", {"pattern": "secret", "path": "runtime"}, self.ws).ok)
        res = execute_tool("grep", {"pattern": "secret"}, self.ws)
        self.assertTrue(res.ok)
        self.assertNotIn("OPENAI_API_KEY", res.output)

    def test_web_fetch_blocks_local_addresses(self):
        for url in (
            "http://127.0.0.1:8080/x",
            "http://localhost/x",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.1/",
        ):
            res = execute_tool("web_fetch", {"url": url}, self.ws)
            self.assertFalse(res.ok, url)


class RunCommandTests(unittest.TestCase):
    def setUp(self):
        self.ws = Path(tempfile.mkdtemp()).resolve()

    def tearDown(self):
        shutil.rmtree(self.ws, ignore_errors=True)

    def test_output_is_captured(self):
        res = run_command(self.ws, "Write-Output hello")
        self.assertTrue(res.ok, res.error)
        self.assertIn("hello", res.output)

    def test_cwd_is_workspace(self):
        (self.ws / "marker.txt").write_text("x", encoding="utf-8")
        res = run_command(self.ws, "Get-ChildItem -Name")
        self.assertTrue(res.ok, res.error)
        self.assertIn("marker.txt", res.output)

    def test_timeout_returns_error_with_timeout(self):
        res = run_command(self.ws, "Start-Sleep 3", timeout=1)
        self.assertFalse(res.ok)
        self.assertIn("timeout", res.error.lower())

    def test_nonzero_exit_is_failure(self):
        res = run_command(self.ws, "exit 3")
        self.assertFalse(res.ok)
        self.assertTrue(res.error)

    def test_output_truncated_to_16kb(self):
        res = run_command(
            self.ws, "Write-Output ('a' * 30000)", timeout=30
        )
        self.assertTrue(res.ok, res.error)
        self.assertLessEqual(len(res.output), 16 * 1024 + 200)


if __name__ == "__main__":
    unittest.main()
