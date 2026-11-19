"""Darwin application entry point with a one-time dependency bootstrap."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


DEPENDENCIES = ("rich>=13.7", "prompt_toolkit>=3.0.43")
WEB_DEPENDENCIES = ("fastapi>=0.115", "uvicorn>=0.30")
BROWSER_DEPENDENCIES = ("browser-use>=0.11.0",)


def _venv_python(venv: Path) -> Path:
    if os.name == "nt":
        return venv / "Scripts" / "python.exe"
    return venv / "bin" / "python"


def bootstrap_environment() -> None:
    """Create/use Darwin's local venv and install only missing dependencies."""
    project_root = Path(__file__).resolve().parent
    venv = project_root / ".venv"
    target_python = _venv_python(venv)

    # The re-executed process is already inside Darwin's environment.
    if os.environ.get("DARWIN_BOOTSTRAPPED") == "1":
        return
    if Path(sys.executable).resolve() != target_python.resolve():
        if not target_python.exists():
            print("Darwin ilk çalıştırma için yerel Python ortamını hazırlıyor...")
            subprocess.check_call([sys.executable, "-m", "venv", str(venv)])
        web_requested = "--web" in sys.argv
        browser_requested = os.environ.get("DARWIN_BROWSER_USE", "0").lower() in {"1", "true", "yes", "on"}
        imports = "import rich, prompt_toolkit"
        if web_requested:
            imports += ", fastapi, uvicorn, web"
        if browser_requested:
            imports += ", importlib.util; assert importlib.util.find_spec('browser_use')"
        dependency_check = subprocess.run(
            [str(target_python), "-c", imports],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        if dependency_check.returncode != 0:
            print("Darwin eksik Python gereksinimlerini kuruyor...")
            subprocess.check_call([
                str(target_python), "-m", "pip", "install", "--disable-pip-version-check",
                *DEPENDENCIES, *(WEB_DEPENDENCIES if web_requested else ()), *(BROWSER_DEPENDENCIES if browser_requested else ()),
            ])
        environment = os.environ.copy()
        environment["DARWIN_BOOTSTRAPPED"] = "1"
        os.execve(str(target_python), [str(target_python), str(Path(__file__).resolve()), *sys.argv[1:]], environment)


def main() -> int:
    """Stable console entry point used by both source and installed runs."""
    bootstrap_environment()
    from ui.cli import main as cli_main
    return int(cli_main())


if __name__ == "__main__":
    raise SystemExit(main())
