#!/usr/bin/env python3
"""Bump Darwin's version and keep release metadata synchronized.

Examples:
    python3 scripts/release_version.py --summary "Memory güvenlik düzeltmeleri"
    python3 scripts/release_version.py --minor --summary "Yeni agent API" --commit

The default operation increments the patch component.  Only version-managed
files are staged when --commit is used; unrelated worktree changes are left
untouched.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
VERSION_RE = re.compile(r"^(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)$")


def read_version() -> str:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"\s*$', text, re.MULTILINE)
    if not match:
        raise RuntimeError("pyproject.toml içinde sürüm bulunamadı.")
    version = match.group(1)
    if not VERSION_RE.fullmatch(version):
        raise RuntimeError(f"Desteklenmeyen sürüm biçimi: {version}")
    return version


def next_version(current: str, *, minor: bool) -> str:
    match = VERSION_RE.fullmatch(current)
    assert match is not None
    major, minor_value, patch = (int(match.group(name)) for name in ("major", "minor", "patch"))
    if minor:
        return f"{major}.{minor_value + 1}.0"
    return f"{major}.{minor_value}.{patch + 1}"


def replace_once(path: Path, pattern: str, replacement: str) -> None:
    text = path.read_text(encoding="utf-8")
    updated, count = re.subn(pattern, replacement, text, count=1, flags=re.MULTILINE)
    if count != 1:
        raise RuntimeError(f"{path.relative_to(ROOT)} içinde beklenen sürüm alanı bulunamadı.")
    path.write_text(updated, encoding="utf-8")


def check_metadata(version: str) -> None:
    """Fail if any active package or interface metadata has drifted."""
    checks = {
        ROOT / "README.md": f"# Darwin-Agent v{version}",
        ROOT / "DARWIN_CONTEXT.md": f"Mevcut sürüm: **{version}**.",
        ROOT / ".env.example": f"# Darwin v{version} - never commit the real .env file",
        ROOT / "integrations" / "vscode" / "package.json": f'"version": "{version}"',
        ROOT / "ui" / "cli.py": f'DARWIN_VERSION = "{version}"',
        ROOT / "core" / "mcp.py": f'"version": "{version}"',
        ROOT / "web" / "server.py": f'version="{version}"',
        ROOT / "VersionController.md": f"### v{version} —",
    }
    for path, expected in checks.items():
        if expected not in path.read_text(encoding="utf-8"):
            raise RuntimeError(f"{path.relative_to(ROOT)} sürüm metadata'sı {version} ile eşleşmiyor.")


def update_files(version: str, summary: str) -> list[Path]:
    managed: list[Path] = [Path(__file__).resolve()]

    # Validate every replace target before writing any file. This prevents a
    # malformed or manually edited metadata file from producing a half-release.
    preflight = [
        (ROOT / "pyproject.toml", r'^version\s*=\s*"[^"]+"\s*$'),
        (ROOT / "README.md", r"^# Darwin-Agent v\d+\.\d+\.\d+\s*$"),
        (ROOT / "DARWIN_CONTEXT.md", r"^Mevcut sürüm: \*\*[^*]+\*\*\..*$"),
        (ROOT / ".env.example", r"^# Darwin v\d+\.\d+\.\d+ - never commit the real \.env file$"),
        (ROOT / "integrations" / "vscode" / "package.json", r'^(\s*)"version": "\d+\.\d+\.\d+",$'),
        (ROOT / "ui" / "cli.py", r'^DARWIN_VERSION\s*=\s*"\d+\.\d+\.\d+"\s*$'),
        (ROOT / "core" / "mcp.py", r'("serverInfo": \{"name": "darwin", "version": ")\d+\.\d+\.\d+(")'),
        (ROOT / "web" / "server.py", r'(FastAPI\(title="Darwin-Agent Web UI", version=")\d+\.\d+\.\d+(")'),
    ]
    for path, pattern in preflight:
        text = path.read_text(encoding="utf-8")
        if len(re.findall(pattern, text, flags=re.MULTILINE)) != 1:
            raise RuntimeError(f"{path.relative_to(ROOT)} içinde tekil sürüm alanı bulunamadı; release iptal edildi.")
    if "## Sürüm geçmişi\n" not in (ROOT / "VersionController.md").read_text(encoding="utf-8"):
        raise RuntimeError("VersionController.md içinde sürüm geçmişi başlığı bulunamadı; release iptal edildi.")

    pyproject = ROOT / "pyproject.toml"
    replace_once(pyproject, r'^version\s*=\s*"[^"]+"\s*$', f'version = "{version}"')
    managed.append(pyproject)

    readme = ROOT / "README.md"
    replace_once(readme, r"^# Darwin-Agent v\d+\.\d+\.\d+\s*$", f"# Darwin-Agent v{version}")
    managed.append(readme)

    context = ROOT / "DARWIN_CONTEXT.md"
    replace_once(context, r"^Mevcut sürüm: \*\*[^*]+\*\*\..*$", f"Mevcut sürüm: **{version}**.")
    managed.append(context)

    env_example = ROOT / ".env.example"
    replace_once(env_example, r"^# Darwin v\d+\.\d+\.\d+ - never commit the real \.env file$", f"# Darwin v{version} - never commit the real .env file")
    managed.append(env_example)

    vscode = ROOT / "integrations" / "vscode" / "package.json"
    replace_once(vscode, r'^(\s*)"version": "\d+\.\d+\.\d+",$', rf'\1"version": "{version}",')
    managed.append(vscode)

    cli = ROOT / "ui" / "cli.py"
    replace_once(cli, r'^DARWIN_VERSION\s*=\s*"\d+\.\d+\.\d+"\s*$', f'DARWIN_VERSION = "{version}"')
    managed.append(cli)

    mcp = ROOT / "core" / "mcp.py"
    replace_once(mcp, r'("serverInfo": \{"name": "darwin", "version": ")\d+\.\d+\.\d+(")', rf'\g<1>{version}\g<2>')
    managed.append(mcp)

    web_server = ROOT / "web" / "server.py"
    replace_once(web_server, r'(FastAPI\(title="Darwin-Agent Web UI", version=")\d+\.\d+\.\d+(")', rf'\g<1>{version}\g<2>')
    managed.append(web_server)

    controller = ROOT / "VersionController.md"
    text = controller.read_text(encoding="utf-8")
    marker = "## Sürüm geçmişi\n"
    if marker not in text:
        raise RuntimeError("VersionController.md içinde sürüm geçmişi başlığı bulunamadı.")
    entry = f"### v{version} — {summary}\n\n- Sürüm metadata'sı release scripti ile senkronlandı.\n\n"
    controller.write_text(text.replace(marker, marker + "\n" + entry, 1), encoding="utf-8")
    managed.append(controller)

    version_test = ROOT / "tests" / "test_versioning.py"
    if version_test.is_file():
        managed.append(version_test)
    return managed


def git_commit(files: list[Path], version: str, message: str | None, *, include_all: bool = False) -> None:
    if include_all:
        subprocess.run(["git", "add", "-A"], cwd=ROOT, check=True)
    else:
        relative = [str(path.relative_to(ROOT)) for path in files]
        subprocess.run(["git", "add", "--", *relative], cwd=ROOT, check=True)
    commit_message = message or f"release: bump Darwin to v{version}"
    subprocess.run(["git", "commit", "-m", commit_message], cwd=ROOT, check=True)


def verify_release() -> None:
    """Run local release gates before a release commit is created."""
    subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"], cwd=ROOT, check=True)
    subprocess.run([sys.executable, "-m", "compileall", "-q", "."], cwd=ROOT, check=True)
    subprocess.run(["git", "diff", "--check"], cwd=ROOT, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Darwin sürüm metadata'sını güncelle.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--minor", action="store_true", help="Minor sürümü artır, patch'i sıfırla.")
    group.add_argument("--version", help="Açıkça verilecek x.y.z sürümü.")
    parser.add_argument("--summary", default="Release metadata update", help="VersionController açıklaması.")
    parser.add_argument("--check", action="store_true", help="Mevcut sürüm metadata'sını doğrula, dosya değiştirme.")
    parser.add_argument("--verify", action="store_true", help="Commit öncesi test, derleme ve diff kapılarını çalıştır.")
    parser.add_argument("--commit", action="store_true", help="Yalnızca yönetilen dosyaları commit et.")
    parser.add_argument("--commit-all", action="store_true", help="Çalışma ağacındaki tüm değişiklikleri release commit'ine dahil et.")
    parser.add_argument("--commit-message", help="Commit mesajını özelleştir.")
    args = parser.parse_args()

    current = read_version()
    if args.check:
        if args.minor or args.version or args.commit or args.commit_all or args.commit_message or args.verify:
            parser.error("--check başka bir sürüm veya commit seçeneğiyle birlikte kullanılamaz.")
        check_metadata(current)
        print(f"Darwin v{current} metadata kontrolü başarılı.")
        return 0
    if args.commit and args.commit_all:
        parser.error("--commit ve --commit-all birlikte kullanılamaz.")

    version = args.version or next_version(current, minor=args.minor)
    if not VERSION_RE.fullmatch(version):
        parser.error("--version x.y.z biçiminde olmalı.")
    if args.version and version == current:
        parser.error(f"Yeni sürüm mevcut sürümle aynı: {current}")

    files = update_files(version, args.summary.strip() or "Release metadata update")
    # Never create a release commit before every active metadata surface has
    # been verified against the version that was just written.
    check_metadata(version)
    if args.verify:
        verify_release()
    if args.commit or args.commit_all:
        git_commit(files, version, args.commit_message, include_all=args.commit_all)
    action = "commit edildi" if (args.commit or args.commit_all) else "güncellendi"
    print(f"Darwin v{current} -> v{version}: {action}.")
    if not args.commit and not args.commit_all:
        print("Commit için aynı komuta --commit ekleyin.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"Hata: {exc}", file=sys.stderr)
        raise SystemExit(1)
