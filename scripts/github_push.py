#!/usr/bin/env python3
"""Safely push an already committed Darwin release to GitHub.

This script never creates commits and never creates repositories.  It requires
an explicit --confirm for a real push; use --dry-run to inspect the command.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def git(*args: str, check: bool = True) -> str:
    result = subprocess.run(
        ["git", *args], cwd=ROOT, text=True, capture_output=True, check=check,
    )
    if result.returncode and not check:
        return result.stdout.strip()
    return result.stdout.strip()


def is_github_url(url: str) -> bool:
    value = str(url).strip().lower()
    return "github.com" in value


def current_branch() -> str:
    branch = git("branch", "--show-current")
    if not branch:
        raise RuntimeError("Detached HEAD üzerinde push yapılamaz; önce bir branch seçin.")
    return branch


def preflight(remote: str, branch: str) -> str:
    url = git("remote", "get-url", remote)
    if not is_github_url(url):
        raise RuntimeError(f"'{remote}' GitHub remote'u değil: {url}")
    active = current_branch()
    if active != branch:
        raise RuntimeError(f"Aktif branch '{active}', istenen branch '{branch}'.")
    dirty = git("status", "--porcelain=v1", "--untracked-files=all")
    if dirty:
        raise RuntimeError("Push öncesi çalışma ağacı temiz olmalı; önce commit edin.\n" + dirty)
    subprocess.run(["git", "diff", "--check"], cwd=ROOT, check=True)
    subprocess.run([sys.executable, "scripts/release_version.py", "--check"], cwd=ROOT, check=True)
    return url


def push(remote: str, branch: str, *, confirm: bool, dry_run: bool, set_upstream: bool) -> None:
    url = preflight(remote, branch)
    if not dry_run and not confirm:
        raise RuntimeError("Gerçek push için --confirm zorunludur; önce --dry-run kullanabilirsiniz.")
    command = ["git", "push"]
    if set_upstream:
        command.extend(["--set-upstream"])
    command.extend(["--dry-run"] if dry_run else [])
    command.extend([remote, branch])
    print(f"Remote: {url}")
    print("Komut:", " ".join(command))
    subprocess.run(command, cwd=ROOT, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Darwin commit'ini GitHub'a güvenli biçimde gönder.")
    parser.add_argument("--remote", default="origin", help="Git remote adı (varsayılan: origin).")
    parser.add_argument("--branch", help="Push edilecek branch; varsayılan aktif branch.")
    parser.add_argument("--confirm", action="store_true", help="Gerçek push için açık onay.")
    parser.add_argument("--dry-run", action="store_true", help="Push komutunu dry-run olarak çalıştır.")
    parser.add_argument("--set-upstream", action="store_true", help="Push sırasında upstream branch ayarla.")
    args = parser.parse_args()
    branch = args.branch or current_branch()
    push(args.remote, branch, confirm=args.confirm, dry_run=args.dry_run, set_upstream=args.set_upstream)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"Hata: {exc}", file=sys.stderr)
        raise SystemExit(1)
