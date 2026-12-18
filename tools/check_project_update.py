"""Check the tracked release and optionally fast-forward a clean checkout."""
import argparse
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    result = subprocess.run(["git", "-c", "credential.interactive=false", *args],
                            cwd=ROOT, capture_output=True, text=True, timeout=30,
                            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if result.returncode:
        raise RuntimeError("Git operation failed: " + args[0])
    return result.stdout.strip()


def check_update(apply=False):
    branch = git("symbolic-ref", "--short", "HEAD")
    remote = git("config", "--get", f"branch.{branch}.remote")
    ref = git("config", "--get", f"branch.{branch}.merge")
    advertised = git("ls-remote", "--exit-code", remote, ref).split()[0]
    if advertised == git("rev-parse", "HEAD"):
        return "UP_TO_DATE"
    if not apply:
        return "REMOTE_REVISION_DIFFERS"
    if git("status", "--porcelain"):
        return "LOCAL_CHANGES_PRESERVED"
    git("fetch", "--no-tags", remote, ref)
    if git("rev-parse", "FETCH_HEAD") != advertised or git("status", "--porcelain"):
        return "UPDATE_DEFERRED"
    git("merge", "--ff-only", advertised)
    return "UPDATED" if git("rev-parse", "HEAD") == advertised else "LOCAL_HISTORY_PRESERVED"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    try:
        print(check_update(parser.parse_args().apply))
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as error:
        raise SystemExit(f"Update unavailable ({type(error).__name__})")
