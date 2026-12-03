"""Small, dependency-free configuration layer for Darwin."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path


def bounded_int(name: str, default: int, minimum: int, maximum: int) -> int:
    """Read a bounded integer without allowing malformed config to crash startup."""
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def load_dotenv(path: Path) -> None:
    """Load simple KEY=VALUE entries without overwriting the environment."""
    if not path.exists():
        return
    if os.name == "posix":
        try:
            # API keys and section secrets must never remain world-readable.
            path.chmod(0o600)
        except OSError:
            pass
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def validate_model_id(model: str) -> str:
    """Validate a provider-returned model id before writing configuration."""
    value = str(model).strip()
    if not value or len(value) > 256 or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError("Geçersiz model kimliği.")
    if not re.fullmatch(r"[A-Za-z0-9._:/-]+", value):
        raise ValueError("Model kimliği yalnızca harf, sayı ve . _ : / - karakterlerini içerebilir.")
    if value.startswith("/") or any(part == ".." for part in value.split("/")):
        raise ValueError("Model kimliği yol kaçışı içeremez.")
    return value


def save_model_to_dotenv(path: Path, model: str, provider: str = "gemini") -> None:
    """Persist the user's model choice without exposing the API key."""
    model = validate_model_id(model)
    path.parent.mkdir(parents=True, exist_ok=True)
    provider_key = f"DARWIN_MODEL_{provider.upper().replace('-', '_')}"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    updated = False
    output: list[str] = []
    for line in lines:
        if line.strip().startswith(f"{provider_key}=") or (provider == "gemini" and line.strip().startswith("DARWIN_MODEL=")):
            output.append(f"{provider_key}={model}" if provider != "gemini" else f"DARWIN_MODEL={model}")
            updated = True
        else:
            output.append(line)
    if not updated:
        if output and output[-1].strip():
            output.append("")
        output.append(f"{provider_key}={model}" if provider != "gemini" else f"DARWIN_MODEL={model}")
    path.write_text("\n".join(output) + "\n", encoding="utf-8")
    if os.name == "posix":
        try:
            path.chmod(0o600)
        except OSError:
            pass


@dataclass(frozen=True)
class Settings:
    api_key: str
    workspace: Path
    provider: str = "gemini"
    provider_base_url: str | None = None
    api_catalog_path: Path | None = None
    max_steps: int = 8
    max_history_messages: int = 40
    request_timeout: int = 90
    retry_attempts: int = 2
    min_request_interval: float = 0.0
    auth_secret: str = ""
    permission_mode: str = "ask"
    terminal_sandbox: bool = True
    gemini_grounding: bool = False
    browser_use: bool = False
    browser_allowed_domains: tuple[str, ...] = ()
    browser_max_steps: int = 20
    model: str | None = None
    model_routes: dict[str, str] | None = None
    model_fallbacks: tuple[str, ...] = ()
    skill_paths: tuple[Path, ...] = ()
    config_path: Path | None = None
    memory_mode: str = "full"
    memory_curator: bool = False

    @classmethod
    def from_environment(cls, workspace: Path | None = None, require_api_key: bool = True) -> "Settings":
        workspace = (workspace or Path.cwd()).resolve()
        if not workspace.is_dir():
            raise RuntimeError(f"Workspace klasörü bulunamadı: {workspace}")
        # Process variables always win. ``load_dotenv`` keeps the first value,
        # so load the most specific file first: workspace, global, package.
        # This lets `darwin` run from any directory while allowing project
        # settings to override global defaults.
        package_root = Path(__file__).resolve().parents[1]
        global_config_dir = Path(
            os.getenv("DARWIN_CONFIG_DIR", str(Path.home() / ".config" / "darwin"))
        ).expanduser().resolve()
        load_dotenv(workspace / ".env")
        load_dotenv(global_config_dir / ".env")
        load_dotenv(package_root / ".env")
        config_path = workspace / ".env" if (workspace / ".env").exists() else global_config_dir / ".env"
        provider = os.getenv("DARWIN_PROVIDER", "gemini").strip().lower()
        if provider not in {"gemini", "openai-compatible"}:
            raise RuntimeError(f"Desteklenmeyen sağlayıcı: {provider}")
        api_key = os.getenv("GEMINI_API_KEY", "").strip() if provider == "gemini" else os.getenv("DARWIN_PROVIDER_API_KEY", os.getenv("OPENAI_API_KEY", "")).strip()
        if require_api_key and provider != "openai-compatible" and not api_key:
            raise RuntimeError(
                "GEMINI_API_KEY bulunamadı. ~/.config/darwin/.env veya çalışma "
                "klasöründeki .env dosyasına GEMINI_API_KEY=... ekleyin."
            )
        configured_skills = os.getenv("DARWIN_SKILL_PATHS", "")
        if configured_skills:
            skill_paths = tuple(Path(item).expanduser().resolve() for item in configured_skills.split(os.pathsep) if item.strip())
        else:
            project_root = Path(__file__).resolve().parents[2]
            skill_paths = tuple(
                path for path in (
                    project_root / "Github" / "scientific-agent-skills" / "skills",
                    project_root / "Github" / "Anthropic-Cybersecurity-Skills" / "skills",
                    project_root / "Github" / "browser-use" / "skills",
                ) if path.exists()
            )
        provider_model_key = f"DARWIN_MODEL_{provider.upper().replace('-', '_')}"
        configured_model = os.getenv(provider_model_key, "").strip()
        if provider == "gemini" and not configured_model:
            configured_model = os.getenv("DARWIN_MODEL", "").strip()
        if configured_model:
            try:
                configured_model = validate_model_id(configured_model)
            except ValueError:
                # Ignore malformed persisted values and let the CLI ask again.
                configured_model = ""
        model_routes: dict[str, str] = {}
        model_fallbacks: tuple[str, ...] = ()
        configured_fallbacks = os.getenv("DARWIN_MODEL_FALLBACKS", "")
        if configured_fallbacks:
            values: list[str] = []
            for value in configured_fallbacks.split(","):
                try:
                    values.append(validate_model_id(value.strip()))
                except ValueError:
                    continue
            model_fallbacks = tuple(dict.fromkeys(values))
        route_names = {
            "kodlama": "CODING",
            "dosya_analizi": "FILE_ANALYSIS",
            "araştırma": "RESEARCH",
            "genel_soru": "GENERAL",
            "default": "DEFAULT",
        }
        for task, env_name in route_names.items():
            route = os.getenv(f"DARWIN_MODEL_ROUTE_{env_name}", "").strip()
            if route:
                try:
                    model_routes[task] = validate_model_id(route)
                except ValueError:
                    continue
        memory_mode = os.getenv("DARWIN_MEMORY_MODE", "full").strip().lower()
        if memory_mode not in {"full", "reference-only", "temporary", "disabled"}:
            memory_mode = "full"
        return cls(
            api_key=api_key,
            workspace=workspace,
            provider=provider,
            provider_base_url=os.getenv("DARWIN_PROVIDER_BASE_URL", "").strip() or None,
            api_catalog_path=(Path(os.getenv("DARWIN_PUBLIC_API_CATALOG", "")).expanduser().resolve() if os.getenv("DARWIN_PUBLIC_API_CATALOG") else None),
            max_steps=bounded_int("DARWIN_MAX_STEPS", 8, 1, 100),
            max_history_messages=bounded_int("DARWIN_MAX_HISTORY_MESSAGES", 40, 4, 1000),
            request_timeout=bounded_int("DARWIN_REQUEST_TIMEOUT", 90, 1, 600),
            retry_attempts=bounded_int("DARWIN_RETRY_ATTEMPTS", 2, 0, 10),
            min_request_interval=max(0.0, min(float(os.getenv("DARWIN_MIN_REQUEST_INTERVAL", "0")), 60.0)),
            auth_secret=os.getenv("DARWIN_AUTH_SECRET", "").strip(),
            permission_mode=(os.getenv("DARWIN_PERMISSION_MODE", "ask").strip().lower() if os.getenv("DARWIN_PERMISSION_MODE", "ask").strip().lower() in {"ask", "read-only"} else "ask"),
            terminal_sandbox=os.getenv("DARWIN_TERMINAL_SANDBOX", "1").lower() in {"1", "true", "yes", "on"},
            gemini_grounding=os.getenv("DARWIN_GEMINI_GROUNDING", "0").lower() in {"1", "true", "yes", "on"},
            browser_use=os.getenv("DARWIN_BROWSER_USE", "0").lower() in {"1", "true", "yes", "on"},
            browser_allowed_domains=tuple(
                item.strip().lower() for item in os.getenv("DARWIN_BROWSER_ALLOWED_DOMAINS", "").split(",") if item.strip()
            ),
            browser_max_steps=bounded_int("DARWIN_BROWSER_MAX_STEPS", 20, 1, 100),
            model=configured_model or None,
            model_routes=model_routes,
            model_fallbacks=model_fallbacks,
            skill_paths=skill_paths,
            config_path=config_path,
            memory_mode=memory_mode,
            memory_curator=os.getenv("DARWIN_MEMORY_CURATOR", "0").lower() in {"1", "true", "yes", "on"},
        )
