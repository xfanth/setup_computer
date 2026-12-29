"""Clone or update the private agent tools and run their installer. Called by setup.sh and setup.ps1.

Exit codes: 0 done, 3 the repository cannot be read (no access or no network), 1 failed.
"""

import os
import subprocess
import sys
from pathlib import Path

REPO = os.environ.get("AGENT_TOOLS_REPO", "https://github.com/xfanth/agent-tools.git")
FOLDER = Path(os.environ.get("AGENT_TOOLS_DIR") or Path.home() / "source/personal/agent-tools")

# use the login that git already has; never stop at a password prompt or window
ENV = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GIT_ASKPASS": ""}


def git(*args: str, quiet: bool = False) -> bool:
    output = subprocess.DEVNULL if quiet else None
    return subprocess.run(["git", *args], env=ENV, stdin=subprocess.DEVNULL, stdout=output, stderr=output).returncode == 0


def main() -> int:
    if not git("ls-remote", REPO, "HEAD", quiet=True):
        return 3
    if (FOLDER / ".git").exists():
        done = git("-C", str(FOLDER), "pull", "--ff-only", "--quiet")
    else:
        done = git("clone", "--quiet", REPO, str(FOLDER))
    if not done:
        return 1
    return 1 if subprocess.run([sys.executable, FOLDER / "install.py"]).returncode else 0


if __name__ == "__main__":
    sys.exit(main())