"""Manual helper to preview or push docs/wiki/*.md to the GitHub Wiki repository.

By default this script performs a dry-run diff against the remote wiki repository
and never commits or pushes unless ``--push`` is explicitly supplied.
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULT_WIKI_URL = "https://github.com/ncepuee/LightWorker.wiki.git"
DEFAULT_WIKI_DIR = Path(__file__).resolve().parent.parent / "docs" / "wiki"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run_git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def collect_markdown_files(directory: Path) -> dict[str, Path]:
    if not directory.is_dir():
        raise FileNotFoundError(f"Wiki directory does not exist: {directory}")
    return {
        path.name: path
        for path in sorted(directory.iterdir())
        if path.is_file() and path.suffix.lower() == ".md"
    }


def diff_wiki_directories(local_dir: Path, remote_dir: Path) -> dict[str, list[str]]:
    local_files = collect_markdown_files(local_dir)
    remote_files = collect_markdown_files(remote_dir)
    added = sorted(name for name in local_files if name not in remote_files)
    removed = sorted(name for name in remote_files if name not in local_files)
    modified = sorted(
        name
        for name in local_files
        if name in remote_files and _sha256(local_files[name]) != _sha256(remote_files[name])
    )
    unchanged = sorted(
        name
        for name in local_files
        if name in remote_files and _sha256(local_files[name]) == _sha256(remote_files[name])
    )
    return {
        "added": added,
        "modified": modified,
        "removed": removed,
        "unchanged": unchanged,
    }


def apply_sync(local_dir: Path, remote_dir: Path, *, delete_missing: bool = False) -> dict[str, list[str]]:
    changes = diff_wiki_directories(local_dir, remote_dir)
    for name in (*changes["added"], *changes["modified"]):
        shutil.copy2(local_dir / name, remote_dir / name)
    if delete_missing:
        for name in changes["removed"]:
            (remote_dir / name).unlink(missing_ok=True)
    return changes


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Preview or push docs/wiki/*.md to the GitHub Wiki repository."
    )
    parser.add_argument("--wiki-dir", type=Path, default=DEFAULT_WIKI_DIR)
    parser.add_argument("--remote-url", default=DEFAULT_WIKI_URL)
    parser.add_argument("--message", default="docs(wiki): sync documentation from main repository")
    parser.add_argument("--delete-missing", action="store_true", help="Remove remote .md files absent locally")
    parser.add_argument("--check-local", action="store_true", help="Validate local docs/wiki without network")
    parser.add_argument("--push", action="store_true", help="Commit and push synced changes to the Wiki remote")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    local_files = collect_markdown_files(args.wiki_dir)
    if not local_files:
        print(f"No Markdown files found in {args.wiki_dir}", file=sys.stderr)
        return 1
    if args.check_local:
        for name, path in local_files.items():
            path.read_text(encoding="utf-8")
            print(f"OK {name} ({_sha256(path)[:12]})")
        return 0

    with tempfile.TemporaryDirectory(prefix="lightworker-wiki-sync-") as tmp:
        clone_dir = Path(tmp) / "wiki"
        clone = subprocess.run(
            ["git", "clone", "--depth", "1", args.remote_url, str(clone_dir)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if clone.returncode != 0:
            print(f"git clone failed:\n{(clone.stderr or clone.stdout).strip()}", file=sys.stderr)
            return 1

        changes = apply_sync(args.wiki_dir, clone_dir, delete_missing=args.delete_missing)
        print(f"added:     {changes['added']}")
        print(f"modified:  {changes['modified']}")
        print(f"removed:   {changes['removed']} (delete_missing={args.delete_missing})")
        print(f"unchanged: {len(changes['unchanged'])} file(s)")

        status = _run_git(clone_dir, "status", "--porcelain")
        if not status.stdout.strip():
            print("Wiki is already up to date.")
            return 0
        if not args.push:
            print("Dry run only. Re-run with --push to commit and push these changes.")
            return 0

        add = _run_git(clone_dir, "add", "-A")
        if add.returncode != 0:
            print(add.stderr or add.stdout, file=sys.stderr)
            return 1
        commit = _run_git(clone_dir, "commit", "-m", args.message)
        if commit.returncode != 0:
            print(commit.stderr or commit.stdout, file=sys.stderr)
            return 1
        push = _run_git(clone_dir, "push", "origin", "HEAD")
        if push.returncode != 0:
            print(push.stderr or push.stdout, file=sys.stderr)
            return 1
        print("Synced and pushed to Wiki remote.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
