#!/usr/bin/env python3
"""Install the pre-commit privacy hook into this clone (Windows, macOS, Linux).

The hook runs ``tools/privacy_scan.py --staged --require-terms`` with the
Python that ran this installer, so it works the same in any shell git uses.
Run once per clone:  python tools/install_git_hooks.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HOOK = """#!/bin/sh
# Installed by tools/install_git_hooks.py: blocks commits that fail the privacy scan.
exec "{python}" tools/privacy_scan.py --staged --require-terms
"""


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    hooks_dir = subprocess.run(
        ["git", "rev-parse", "--git-path", "hooks"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    hooks = (root / hooks_dir).resolve()
    hooks.mkdir(parents=True, exist_ok=True)
    hook = hooks / "pre-commit"
    hook.write_text(
        HOOK.format(python=Path(sys.executable).as_posix()), encoding="utf-8", newline="\n"
    )
    hook.chmod(0o755)
    print(f"installed {hook.name} hook")
    return 0


if __name__ == "__main__":
    sys.exit(main())
