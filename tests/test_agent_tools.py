"""Tests for the agent tools step: claude/agent_tools.py and its block in setup.sh and setup.ps1."""

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
INSTALLER = "import pathlib, sys\nprint('installer ran')\nsys.exit(pathlib.Path(__file__).with_name('fail').exists())\n"


def block(script: str) -> str:
    text = (REPO / script).read_text(encoding="utf-8-sig")
    return re.search(r"# >>> agent tools >>>\n(.*?)# <<< agent tools <<<", text, re.S).group(1)


class AgentToolsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        self.remote = self.temp / "remote"
        self.folder = self.temp / "source/personal/agent-tools"
        self.remote.mkdir()
        self.git("init", "-q", "-b", "main")
        self.commit("install.py", INSTALLER)
        self.env = {**os.environ, "AGENT_TOOLS_REPO": str(self.remote), "AGENT_TOOLS_DIR": str(self.folder)}

    def git(self, *args: str, cwd: Path | None = None):
        identity = ("-c", "user.name=test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false")
        subprocess.run(["git", *identity, *args], cwd=cwd or self.remote, check=True, capture_output=True)

    def commit(self, name: str, text: str, cwd: Path | None = None):
        ((cwd or self.remote) / name).write_text(text, encoding="utf-8")
        self.git("add", "-A", cwd=cwd)
        self.git("commit", "-qm", name, cwd=cwd)

    def call(self, *command, **env) -> subprocess.CompletedProcess:
        return subprocess.run(
            command, env={**self.env, **env}, capture_output=True, text=True, encoding="utf-8", errors="replace"
        )

    def run_step(self, **env) -> subprocess.CompletedProcess:
        return self.call(sys.executable, REPO / "claude/agent_tools.py", **env)

    def test_clones_then_updates(self):
        first = self.run_step()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("installer ran", first.stdout)
        self.commit("new.txt", "new")
        self.assertEqual(self.run_step().returncode, 0)
        self.assertTrue((self.folder / "new.txt").exists())

    def test_no_access_is_a_skip_without_a_trace(self):
        result = self.run_step(AGENT_TOOLS_REPO=str(self.temp / "missing"))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (3, "", ""))
        self.assertFalse(self.folder.exists())

    def test_own_commits_are_kept(self):
        self.run_step()
        self.commit("mine.txt", "mine", cwd=self.folder)
        self.commit("theirs.txt", "theirs")
        self.assertEqual(self.run_step().returncode, 1)
        self.assertTrue((self.folder / "mine.txt").exists())

    def test_failed_installer_is_a_failure(self):
        self.commit("fail", "")
        self.assertEqual(self.run_step().returncode, 1)

    def check_block(self, *command):
        """The three results reach the right line, and a skip reaches the list at the end of the run."""
        done = self.call(*command)
        self.assertIn("agent tools up to date", done.stdout, done.stderr)
        no_access = self.call(*command, AGENT_TOOLS_REPO=str(self.temp / "missing"))
        self.assertIn("skipped: agent tools", no_access.stdout, no_access.stderr)
        self.commit("fail", "")
        failed = self.call(*command)
        self.assertRegex(failed.stdout, "warn: agent tools failed", failed.stderr)
        self.assertNotIn("skipped:", failed.stdout)

    @unittest.skipIf(os.name == "nt", "setup.sh does not run on Windows")
    def test_block_in_setup_sh(self):
        script = self.temp / "block.sh"
        functions = re.search(r"SKIPPED=\(\)\n.*?FAILED=\(\)\n.*?\n}\n", (REPO / "setup.sh").read_text(), re.S).group(0)
        script.write_text(
            f"set -Eeuo pipefail\nPLATFORM=test\nCLAUDE_SRC='{REPO}/claude'\n{functions}\n{block('setup.sh')}\n"
            "printf 'skipped: %s\\n' ${SKIPPED[@]+\"${SKIPPED[@]}\"} | grep -v ': $' || true\n"
        )
        self.check_block("bash", script)

    @unittest.skipUnless(os.name == "nt", "setup.ps1 runs on Windows only")
    def test_block_in_setup_ps1(self):
        text = (REPO / "setup.ps1").read_text(encoding="utf-8-sig")
        function = re.search(r"function Skip-Tool.*?\n}\n", text, re.S).group(0)
        code = block("setup.ps1").replace("$PSScriptRoot", str(REPO))
        script = self.temp / "block.ps1"
        # the same encoding as setup.ps1: Windows PowerShell 5.1 needs the byte order mark
        encoding = "utf-8-sig" if (REPO / "setup.ps1").read_bytes().startswith(b"\xef\xbb\xbf") else "utf-8"
        no_uv = self.temp / "no_uv.ps1"
        no_uv.write_text(
            f"$ErrorActionPreference = 'Continue'\n$env:Path = ''\n$global:LASTEXITCODE = 0\n{function}\n{code}\n",
            encoding=encoding,
        )
        script.write_text(
            f"$script:Skipped = @()\n{function}\n{code}\n$script:Skipped | ForEach-Object {{ \"skipped: $_\" }}\n",
            encoding=encoding,
        )
        for shell in ("powershell", "pwsh"):
            with self.subTest(shell):
                (self.remote / "fail").unlink(missing_ok=True)
                self.env["AGENT_TOOLS_DIR"] = str(self.temp / shell / "agent-tools")
                self.git("add", "-A")
                self.git("commit", "-qm", "reset", "--allow-empty")
                command = (shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File")
                self.check_block(*command, script)
                self.assertIn("warn: agent tools failed", self.call(*command, no_uv).stdout)


if __name__ == "__main__":
    unittest.main()
