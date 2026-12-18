#!/usr/bin/env python3
"""Stage, commit and push generated site files plus the plaintext blog posts."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE_PATHS = ["index.html", "index-ru.html", "index-sp.html", "posts", "assets/img", "src/posts"]


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, text=True, capture_output=True)


def publish_site(quiet: bool = False) -> bool:
    result = _git("add", "--", *SITE_PATHS)
    if result.returncode != 0:
        print("Error: git add failed.\n" + result.stderr.strip(), file=sys.stderr)
        return False

    if _git("diff", "--cached", "--quiet", "--", *SITE_PATHS).returncode == 0:
        if not quiet:
            print("git    nothing new to publish")
        return True

    names = _git("diff", "--cached", "--name-only", "--", *SITE_PATHS).stdout.splitlines()
    slugs = sorted(
        {Path(name).stem for name in names if name.startswith("posts/") and name.endswith(".html")}
    )
    message = "Publish site update" + (": " + ", ".join(slugs[:6]) if slugs else "")

    result = _git("commit", "-m", message, "--", *SITE_PATHS)
    if result.returncode != 0:
        print("Error: git commit failed.\n" + (result.stderr or result.stdout).strip(), file=sys.stderr)
        return False
    if not quiet:
        print(f"git    committed: {message}")

    result = _git("push", "-q", "origin", "main")
    if result.returncode != 0:
        print(
            "Error: git push failed. The commit is saved locally only.\n"
            + (result.stderr or result.stdout).strip(),
            file=sys.stderr,
        )
        return False
    if not quiet:
        print("git    pushed to origin/main")
    return True
