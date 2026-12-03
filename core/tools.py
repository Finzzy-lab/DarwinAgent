"""Darwin tools and the permission gate."""

from __future__ import annotations

import json
import os
import re
import signal
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .authorization import SectionAuthorizer
from .browser import BrowserUseRunner
from .checkpoints import CheckpointStore
from .code_index import CodeIndex
from .worktrees import WorktreeManager
from .git_workflow import GitWorkflow
from .tool_codec import argument_fingerprint, normalize_arguments


Approval = Callable[[str], bool]


class PermissionPolicy:
    """Hard safety blocks that remain outside the LLM decision layer."""

    _blocked_commands = (
        r"\brm\s+(-[rf]+\s+)?/", r"\bmkfs(?:\.|\s)", r"\bdd\s+if=",
        r"\bsudo\b", r"\bshutdown\b", r"\breboot\b", r"\bpoweroff\b",
        r"\b(?:curl|wget|nc|ncat|netcat|telnet|ssh|scp|sftp|ftp)\b",
        r"\bgit\s+(?:clone|fetch|pull|push|ls-remote|submodule\s+(?:update|sync))\b",
        r"\b(?:pip|pip3|npm|pnpm|yarn)\s+(?:install|download|add)\b",
        r"\bpython(?:3)?\s+-m\s+pip\s+(?:install|download)\b",
        r"\b(?:uv|poetry)\s+(?:pip\s+)?(?:install|add|export)\b",
        r"\bpython(?:3)?\s+-(?:c|m)\b[^\n]*(?:urllib|requests|http(?:s)?\.client|socket|ftplib|aiohttp)\b",
        r"\b(?:node|nodejs)\s+-e\b[^\n]*(?:https?|net|dgram|tls)\b",
        r"\b(?:ruby|perl)\s+-e\b[^\n]*(?:https?|socket|net|ftp)\b",
        r"curl[^\n|]*\|\s*(?:ba)?sh", r"wget[^\n|]*\|\s*(?:ba)?sh",
        r"chmod\s+777\s+/(?:\s|$)",
        r"(?:cat|less|more|head|tail|grep|sed|awk|strings|source|cp|mv|tar|zip)\b[^\n]*(?:^|[\s'\"])(?:\.env(?:\b|[._])|.*(?:credentials|secrets|id_rsa|id_ed25519|\.pem|\.key)\b)",
        r"\.env(?:[._/\s'\"]|$)|(?:credentials|secrets)\.json|id_(?:rsa|ed25519)(?:[\s'\"/]|$)|[^\s'\"]+\.(?:pem|key|p12|pfx)(?:[\s'\"/]|$)",
    )
    _sensitive_names = {
        ".env", ".env.local", ".env.production", "credentials.json",
        "secrets.json", "id_rsa", "id_ed25519", ".netrc",
    }

    def check_path(self, path: Path) -> tuple[bool, str | None]:
        name = path.name.lower()
        parts = {part.lower() for part in path.parts}
        if ".git" in parts:
            return False, "Depo iç kimlik bilgilerine erişim engellendi."
        if ".darwin" in parts:
            return False, "Darwin iç hafıza ve kontrol kayıtlarına doğrudan erişim engellendi."
        if name in self._sensitive_names or name.startswith(".env."):
            return False, "Hassas kimlik bilgisi dosyalarına erişim engellendi."
        if path.suffix.lower() in {".pem", ".key", ".p12", ".pfx"}:
            return False, "Özel anahtar dosyalarına erişim engellendi."
        return True, None

    def check_terminal(self, command: str) -> tuple[bool, str | None]:
        lowered = command.lower()
        host_paths = r"(?:^|[s'\"(=])/(?:etc|proc|sys|dev|home|root|tmp|var|run|mnt|media|opt)(?:[/\s'\")]|$)"
        if re.search(host_paths, lowered):
            return False, "Host sistem dizinine erişen terminal yolu engellendi."
        escape_patterns = (
            r"(?:^|[;&|]\s*)(?:cd|pushd)\s+(?:/|~|\.\.)",
            r"(?:^|[\s'\"])(?:\.\./|\.\.\\)",
            r"(?:^|[;&|\s])(?:cat|head|tail|less|more|grep|sed|awk|find|ls)\s+/(?!workspace(?:[/\s]|$))",
        )
        if any(re.search(pattern, lowered) for pattern in escape_patterns):
            return False, "Çalışma alanı dışına çıkan terminal yolu engellendi."
        for pattern in self._blocked_commands:
            if re.search(pattern, lowered):
                return False, "Bu terminal komutu Darwin güvenlik politikası tarafından engellendi (ağ veya riskli işlem)."
        return True, None


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., Any]
    requires_approval: bool = True


class ToolRegistry:
    MAX_WRITE_BYTES = 1_000_000
    _output_secret_patterns = (
        (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+"), "Bearer [REDACTED]"),
        (re.compile(r"(?i)(?P<quote>['\"]?)(?P<name>api[_ -]?key|token|password|secret|authorization)(?P=quote)\s*[:=]\s*(?P<value_quote>['\"]?)(?P<value>[^\s,;}\"']+)(?P=value_quote)"), r"\g<name>= [REDACTED]"),
        (re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"), "[REDACTED_GOOGLE_KEY]"),
        (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"), "[REDACTED_PROVIDER_KEY]"),
    )
    def __init__(self, workspace: Path, approve: Approval, authorizer: SectionAuthorizer | None = None, terminal_sandbox: bool = True, browser_runner: BrowserUseRunner | None = None, permission_mode: str = "ask") -> None:
        self.workspace = workspace.resolve()
        self.approve = approve
        self.authorizer = authorizer
        self.terminal_sandbox = terminal_sandbox
        self.browser_runner = browser_runner
        self.permission_mode = permission_mode if permission_mode in {"ask", "read-only"} else "ask"
        self.policy = PermissionPolicy()
        self.checkpoints = CheckpointStore(self.workspace)
        self.code_index = CodeIndex(self.workspace)
        self.worktrees = WorktreeManager(self.workspace)
        self.git_workflow = GitWorkflow(self.workspace)
        self._last_checkpoint: str | None = None
        self._tools: dict[str, Tool] = {}
        self._session_approvals: dict[tuple[str, str], bool] = {}
        self._section_tickets: dict[str, str] = {}
        self.register_defaults()

    def start_session(self, session_id: str) -> None:
        """Forget approvals from an older CLI section."""
        self._session_approvals = {
            key: value for key, value in self._session_approvals.items() if key[0] == session_id
        }
        self._section_tickets = {
            key: value for key, value in self._section_tickets.items() if key == session_id
        }

    def clear_session_approvals(self, session_id: str) -> None:
        for key in tuple(self._session_approvals):
            if key[0] == session_id:
                del self._session_approvals[key]

    def set_section_ticket(self, session_id: str, ticket: str) -> None:
        if not self.authorizer:
            raise ValueError("Section authorizer etkin değil.")
        self._section_tickets[session_id] = ticket

    def clear_section_ticket(self, session_id: str) -> None:
        self._section_tickets.pop(session_id, None)

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def approval_tool_names(self) -> tuple[str, ...]:
        """Return side-effecting tools that a section ticket may authorize."""
        return tuple(name for name, tool in self._tools.items() if tool.requires_approval)

    def declarations(self, names: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
        selected = self._tools.values() if names is None else (self._tools[name] for name in names if name in self._tools)
        return [{"name": t.name, "description": t.description, "parameters": t.parameters} for t in selected]

    def _path(self, relative_path: str) -> Path:
        raw = self.workspace / relative_path
        try:
            relative = raw.relative_to(self.workspace)
        except ValueError as exc:
            raise ValueError("Dosya yolu aktif proje klasörünün dışına çıkamaz.") from exc
        current = self.workspace
        for part in relative.parts:
            current /= part
            if current.is_symlink():
                raise ValueError("Symlink üzerinden dosya erişimi güvenlik amacıyla engellendi.")
        candidate = raw.resolve()
        try:
            candidate.relative_to(self.workspace)
        except ValueError as exc:
            raise ValueError("Dosya yolu aktif proje klasörünün dışına çıkamaz.") from exc
        return candidate

    def execute(self, name: str, arguments: dict[str, Any], allowed: tuple[str, ...] | None = None, session_id: str | None = None) -> Any:
        if allowed is not None and name not in allowed:
            return {"error": f"Araç karar mekanizması tarafından bu görev için seçilmedi: {name}"}
        tool = self._tools.get(name)
        if tool is None:
            return {"error": f"Bilinmeyen araç: {name}"}
        arguments, normalization_error = normalize_arguments(arguments)
        if normalization_error:
            return {"error": normalization_error}
        validation_error = self._validate_arguments(tool.parameters, arguments or {})
        if validation_error:
            return {"error": validation_error}
        if tool.requires_approval:
            if self.permission_mode == "read-only":
                return {"denied": True, "message": "Darwin salt-okuma modunda kalıcı veya dış etkili işlemleri reddetti."}
            approval_key = (session_id, argument_fingerprint(name, arguments or {})) if session_id else None
            approved = approval_key is not None and self._session_approvals.get(approval_key, False)
            if self.authorizer and session_id:
                ticket = self._section_tickets.get(session_id, "")
                if not ticket or not self.authorizer.verify(ticket, session_id, name):
                    return {"authorization_required": True, "message": "Geçerli section yetkilendirme bileti gerekli."}
                approved = True
            if not approved:
                summary = f"{name}({json.dumps(arguments, ensure_ascii=False)})"
                if not self.approve(summary):
                    return {"denied": True, "message": "Kullanıcı işlemi reddetti."}
                if approval_key is not None:
                    self._session_approvals[approval_key] = True
        try:
            return {"result": tool.handler(**arguments)}
        except Exception as exc:  # Tool errors become model observations.
            return {"error": str(exc)}

    @staticmethod
    def _validate_arguments(schema: dict[str, Any], arguments: dict[str, Any]) -> str | None:
        if not isinstance(arguments, dict):
            return "Araç argümanları JSON object olmalıdır."
        properties = schema.get("properties", {}) if isinstance(schema, dict) else {}
        for required in schema.get("required", ()) if isinstance(schema, dict) else ():
            if required not in arguments:
                return f"Zorunlu araç argümanı eksik: {required}"
        unknown = sorted(set(arguments) - set(properties))
        if unknown:
            return f"Bilinmeyen araç argümanı: {', '.join(unknown)}"
        type_names = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}
        for name, value in arguments.items():
            expected = type_names.get(properties.get(name, {}).get("type"))
            if expected and (not isinstance(value, expected) or (expected is int and isinstance(value, bool))):
                return f"Araç argümanı türü geçersiz: {name}"
        return None

    def register_defaults(self) -> None:
        self.register(Tool(
            "list_files", "Aktif proje klasörü içindeki dosya ve klasörleri listeler; içerik okumaz.",
            {"type": "object", "properties": {"path": {"type": "string", "description": "Başlangıç yolu, varsayılan ."}}, "required": []},
            self.list_files, requires_approval=False,
        ))
        self.register(Tool(
            "read_file", "Aktif proje klasörü içindeki bir dosyanın metnini okur.",
            {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
            self.read_file, requires_approval=False,
        ))
        self.register(Tool(
            "search_files", "Aktif proje klasörü içinde metin arar; dosya değiştirmez.",
            {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Aranacak metin"},
                    "path": {"type": "string", "description": "Başlangıç yolu, varsayılan ."},
                    "max_results": {"type": "integer", "description": "En fazla sonuç, 1-100"},
                },
                "required": ["query"],
            },
            self.search_files, requires_approval=False,
        ))
        self.register(Tool(
            "inspect_codebase", "Kod dosyalarındaki sınıf ve fonksiyon sembollerini yerel AST/pattern taramasıyla listeler.",
            {"type": "object", "properties": {"path": {"type": "string"}, "query": {"type": "string"}, "max_results": {"type": "integer"}}, "required": []},
            self.inspect_codebase, requires_approval=False,
        ))
        self.register(Tool(
            "git_status", "Yerel Git çalışma ağacının değişiklik durumunu gösterir; ağ erişimi kullanmaz.",
            {"type": "object", "properties": {}, "required": []},
            self.git_status, requires_approval=False,
        ))
        self.register(Tool(
            "git_diff", "Yerel Git diff çıktısını gösterir; ağ erişimi veya değişiklik yapmaz.",
            {"type": "object", "properties": {"path": {"type": "string", "description": "İsteğe bağlı dosya yolu"}, "staged": {"type": "boolean"}}, "required": []},
            self.git_diff, requires_approval=False,
        ))
        self.register(Tool(
            "write_file", "Aktif proje klasörü içinde dosya oluşturur veya tamamen yeniden yazar.",
            {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]},
            self.write_file,
        ))
        self.register(Tool(
            "edit_file", "Dosyada belirtilen eski metni exact-match ile yeni metinle değiştirir.",
            {"type": "object", "properties": {"path": {"type": "string"}, "old": {"type": "string"}, "new": {"type": "string"}}, "required": ["path", "old", "new"]},
            self.edit_file,
        ))
        self.register(Tool(
            "run_terminal", "Aktif proje klasöründe bir terminal komutu çalıştırır.",
            {"type": "object", "properties": {"command": {"type": "string"}, "timeout": {"type": "integer", "description": "Saniye, 1-600"}}, "required": ["command"]},
            self.run_terminal,
        ))
        self.register(Tool(
            "run_tests", "Projeyi algılayıp uygun test veya doğrulama komutunu çalıştırır; verilen komut varsa onu kullanır.",
            {"type": "object", "properties": {"command": {"type": "string", "description": "İsteğe bağlı doğrulama komutu"}}, "required": []},
            self.run_tests,
        ))
        self.register(Tool(
            "create_checkpoint", "Çalışma alanındaki dosyaların geri alınabilir bir checkpoint kopyasını oluşturur.",
            {"type": "object", "properties": {"label": {"type": "string"}, "paths": {"type": "array", "items": {"type": "string"}}}, "required": []},
            self.create_checkpoint, requires_approval=False,
        ))
        self.register(Tool(
            "checkpoint_diff", "Bir checkpoint ile mevcut çalışma alanı arasındaki diff'i gösterir.",
            {"type": "object", "properties": {"checkpoint_id": {"type": "string"}}, "required": ["checkpoint_id"]},
            self.checkpoint_diff, requires_approval=False,
        ))
        self.register(Tool(
            "rollback_checkpoint", "Bir checkpoint'i geri yükleyerek dosya değişikliklerini geri alır.",
            {"type": "object", "properties": {"checkpoint_id": {"type": "string"}}, "required": ["checkpoint_id"]},
            self.rollback_checkpoint,
        ))
        self.register(Tool(
            "create_worktree", "Paralel veya uzun süren görev için izole Git worktree oluşturur.",
            {"type": "object", "properties": {"name": {"type": "string"}, "base": {"type": "string"}}, "required": ["name"]},
            self.create_worktree,
        ))
        self.register(Tool(
            "remove_worktree", "İzole Git worktree'sini kaldırır; yalnızca açık kullanıcı onayıyla çalışır.",
            {"type": "object", "properties": {"name": {"type": "string"}, "delete_branch": {"type": "boolean"}}, "required": ["name"]},
            self.remove_worktree,
        ))
        self.register(Tool(
            "create_branch", "Yerel Git branch'i oluşturur; ağ erişimi kullanmaz.",
            {"type": "object", "properties": {"name": {"type": "string"}, "start_point": {"type": "string"}}, "required": ["name"]},
            self.create_branch,
        ))
        self.register(Tool(
            "commit_changes", "Seçilen yerel değişiklikleri Git commit'i olarak kaydeder; push yapmaz.",
            {"type": "object", "properties": {"message": {"type": "string"}, "paths": {"type": "array", "items": {"type": "string"}}}, "required": ["message"]},
            self.commit_changes,
        ))
        self.register(Tool(
            "create_pull_request", "Authenticated gh CLI ile PR oluşturur; ağ ve uzak depo etkisi için onay gerekir.",
            {"type": "object", "properties": {"title": {"type": "string"}, "body": {"type": "string"}, "base": {"type": "string"}, "head": {"type": "string"}}, "required": ["title"]},
            self.create_pull_request,
        ))
        if self.browser_runner:
            self.register(Tool(
                "browser_task",
                "İzin verilen domainlerde browser-use ile web sayfasını açar ve görevi yürütür.",
                {
                    "type": "object",
                    "properties": {
                        "task": {"type": "string", "description": "Tarayıcıda yapılacak görev"},
                        "allowed_domains": {"type": "array", "items": {"type": "string"}, "description": "Önceden izin verilen domainler"},
                    },
                    "required": ["task"],
                },
                self.browser_task,
            ))
        self.register(Tool(
            "create_graph",
            "Web UI içinde gösterilecek Graphy grafiği oluşturur; düğüm ve bağlantıları yapılandırılmış artifact olarak döndürür.",
            {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "nodes": {"type": "array", "items": {"type": "object"}},
                    "edges": {"type": "array", "items": {"type": "object"}},
                },
                "required": ["nodes", "edges"],
            },
            self.create_graph, requires_approval=False,
        ))

    def browser_task(self, task: str, allowed_domains: list[str] | None = None) -> str:
        if not self.browser_runner:
            raise RuntimeError("Browser-use entegrasyonu etkin değil.")
        return self.browser_runner.run(task, allowed_domains)

    def create_graph(self, nodes: list[dict[str, Any]], edges: list[dict[str, Any]], title: str = "Darwin Graphy") -> dict[str, Any]:
        if len(nodes) > 500 or len(edges) > 1000:
            raise ValueError("Graphy grafiği en fazla 500 düğüm ve 1000 bağlantı içerebilir.")
        clean_nodes = [{"id": str(item.get("id", index)), "label": str(item.get("label", item.get("id", index))), **{
            key: value for key, value in item.items() if key in {"group", "description", "color"}
        }} for index, item in enumerate(nodes)]
        known = {item["id"] for item in clean_nodes}
        clean_edges = [{"source": str(item.get("source", "")), "target": str(item.get("target", "")), **{
            key: value for key, value in item.items() if key in {"label", "weight", "directed"}
        }} for item in edges]
        if any(edge["source"] not in known or edge["target"] not in known for edge in clean_edges):
            raise ValueError("Graphy bağlantıları mevcut düğümlerin id değerlerini kullanmalıdır.")
        return {"artifact": {"type": "graph", "title": str(title)[:200], "data": {"nodes": clean_nodes, "edges": clean_edges}}}

    def create_checkpoint(self, label: str = "agent değişikliği öncesi", paths: list[str] | None = None) -> str:
        selected = [self._path(item) for item in (paths or [])]
        info = self.checkpoints.create(label, selected)
        self._last_checkpoint = info.id
        return json.dumps({"checkpoint_id": info.id, "files": list(info.files), "label": info.label}, ensure_ascii=False)

    def checkpoint_diff(self, checkpoint_id: str) -> str:
        return self._redact_output(self.checkpoints.diff(checkpoint_id))[-50_000:]

    def rollback_checkpoint(self, checkpoint_id: str) -> str:
        info = self.checkpoints.restore(checkpoint_id)
        self._last_checkpoint = info.id
        return f"Checkpoint geri yüklendi: {info.id} ({len(info.files)} dosya)"

    def create_worktree(self, name: str, base: str = "HEAD") -> str:
        return self.worktrees.create(name, base)

    def remove_worktree(self, name: str, delete_branch: bool = False) -> str:
        return self.worktrees.remove(name, delete_branch)

    def create_branch(self, name: str, start_point: str = "HEAD") -> str:
        return self.git_workflow.create_branch(name, start_point)

    def commit_changes(self, message: str, paths: list[str] | None = None) -> str:
        return self.git_workflow.commit(message, paths)

    def create_pull_request(self, title: str, body: str = "", base: str = "main", head: str = "") -> str:
        return self.git_workflow.create_pull_request(title, body, base, head)

    def read_file(self, path: str) -> str:
        target = self._path(path)
        allowed, reason = self.policy.check_path(target)
        if not allowed:
            raise PermissionError(reason)
        if not target.is_file():
            raise FileNotFoundError(f"Dosya bulunamadı: {path}")
        return self._redact_output(target.read_text(encoding="utf-8")[:120_000])

    def search_files(self, query: str, path: str = ".", max_results: int = 50) -> str:
        """Search bounded UTF-8 text files without invoking a shell command."""
        query = str(query)
        if not query or len(query) > 500:
            raise ValueError("Arama metni 1-500 karakter arasında olmalıdır.")
        max_results = max(1, min(int(max_results), 100))
        target = self._path(path)
        if not target.is_dir():
            raise NotADirectoryError(f"Klasör bulunamadı: {path}")
        results: list[str] = []
        for directory, dirnames, filenames in os.walk(target, topdown=True, followlinks=False):
            base = Path(directory)
            dirnames[:] = [
                name for name in sorted(dirnames)
                if not (base / name).is_symlink() and self.policy.check_path(base / name)[0]
            ]
            for name in sorted(filenames):
                if len(results) >= max_results:
                    break
                candidate = base / name
                if candidate.is_symlink() or not self.policy.check_path(candidate)[0]:
                    continue
                try:
                    with candidate.open("r", encoding="utf-8", errors="strict") as stream:
                        for line_number, line in enumerate(stream, 1):
                            if query.casefold() in line.casefold():
                                relative = candidate.relative_to(self.workspace)
                                text = self._redact_output(line.rstrip())[:500]
                                results.append(f"{relative}:{line_number}: {text}")
                                if len(results) >= max_results:
                                    break
                except (OSError, UnicodeDecodeError):
                    # Binary/unreadable files are not useful search results.
                    continue
            if len(results) >= max_results:
                break
        return "\n".join(results) if results else "Eşleşme bulunamadı."

    def inspect_codebase(self, path: str = ".", query: str = "", max_results: int = 100) -> str:
        target = self._path(path)
        allowed, reason = self.policy.check_path(target)
        if not allowed:
            raise PermissionError(reason)
        return self._redact_output(self.code_index.render(target, query, max_results))

    def git_status(self) -> str:
        return self._run_git(("status", "--short")) or "Git çalışma ağacı temiz."

    def git_diff(self, path: str = "", staged: bool = False) -> str:
        args = ["diff"]
        if staged:
            args.append("--cached")
        args.extend(("--no-ext-diff", "--"))
        if path:
            target = self._path(path)
            args.append(str(target.relative_to(self.workspace)))
        return self._run_git(tuple(args)) or "Git diff boş."

    def _run_git(self, args: tuple[str, ...]) -> str:
        if not (self.workspace / ".git").exists():
            return "Aktif klasör bir Git deposu değil."
        completed = subprocess.run(
            ["git", *args], cwd=self.workspace, text=True, capture_output=True,
            timeout=30, env={"PATH": os.environ.get("PATH", "")}, check=False,
        )
        output = self._redact_output((completed.stdout + completed.stderr).strip())
        if completed.returncode != 0:
            raise RuntimeError(f"Git komutu başarısız (exit_code={completed.returncode}): {output[-4_000:]}")
        return output[-50_000:]

    @classmethod
    def _redact_output(cls, text: str) -> str:
        """Mask credential-like values before tool output reaches the model."""
        redacted = text
        for pattern, replacement in cls._output_secret_patterns:
            redacted = pattern.sub(replacement, redacted)
        return redacted

    def list_files(self, path: str = ".") -> str:
        target = self._path(path)
        if not target.is_dir():
            raise NotADirectoryError(f"Klasör bulunamadı: {path}")
        entries: list[str] = []
        # Prune forbidden directories before descending into them. This keeps
        # large repositories and private control trees out of the traversal.
        for directory, dirnames, filenames in os.walk(target, topdown=True, followlinks=False):
            dir_path = Path(directory)
            dirnames[:] = [
                name for name in sorted(dirnames)
                if not (dir_path / name).is_symlink()
                and self.policy.check_path(dir_path / name)[0]
            ]
            for name in sorted(filenames):
                if len(entries) >= 200:
                    break
                item = dir_path / name
                if item.is_symlink() or not self.policy.check_path(item)[0]:
                    continue
                entries.append(str(item.relative_to(self.workspace)))
            if len(entries) >= 200:
                break
            for name in sorted(dirnames):
                if len(entries) >= 200:
                    break
                entries.append(str((dir_path / name).relative_to(self.workspace)))
        return "\n".join(entries) or "(klasör boş)"

    def write_file(self, path: str, content: str) -> str:
        if len(content.encode("utf-8")) > self.MAX_WRITE_BYTES:
            raise ValueError("Dosya yazma boyutu 1 MB sınırını aşıyor.")
        target = self._path(path)
        allowed, reason = self.policy.check_path(target)
        if not allowed:
            raise PermissionError(reason)
        checkpoint = self.checkpoints.create("write_file öncesi", [target])
        self._last_checkpoint = checkpoint.id
        target.parent.mkdir(parents=True, exist_ok=True)
        self._atomic_write(target, content)
        return f"Yazıldı: {target.relative_to(self.workspace)} (checkpoint={checkpoint.id})"

    def edit_file(self, path: str, old: str, new: str) -> str:
        if len(new.encode("utf-8")) > self.MAX_WRITE_BYTES:
            raise ValueError("Düzenlenmiş dosya boyutu 1 MB sınırını aşıyor.")
        target = self._path(path)
        allowed, reason = self.policy.check_path(target)
        if not allowed:
            raise PermissionError(reason)
        if not target.is_file():
            raise FileNotFoundError(f"Dosya bulunamadı: {path}")
        content = target.read_text(encoding="utf-8")
        matches = content.count(old)
        if matches == 0:
            raise ValueError("Değiştirilecek exact-match metin bulunamadı; dosya değiştirilmedi.")
        if matches > 1:
            raise ValueError(f"Exact-match metin {matches} kez bulundu; belirsiz değişiklik reddedildi.")
        updated = content.replace(old, new, 1)
        if len(updated.encode("utf-8")) > self.MAX_WRITE_BYTES:
            raise ValueError("Düzenlenmiş dosya boyutu 1 MB sınırını aşıyor.")
        checkpoint = self.checkpoints.create("edit_file öncesi", [target])
        self._last_checkpoint = checkpoint.id
        self._atomic_write(target, updated)
        return f"Düzenlendi: {target.relative_to(self.workspace)} (checkpoint={checkpoint.id})"

    @staticmethod
    def _atomic_write(target: Path, content: str) -> None:
        """Write beside the target, then replace it so interruption cannot truncate it."""
        temporary: str | None = None
        existing_mode: int | None = None
        try:
            existing_mode = target.stat().st_mode & 0o777
        except OSError:
            pass
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=target.parent, prefix=f".{target.name}.", delete=False
            ) as stream:
                temporary = stream.name
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            if existing_mode is not None:
                os.chmod(temporary, existing_mode)
            os.replace(temporary, target)
            temporary = None
        finally:
            if temporary:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass

    def run_terminal(self, command: str, timeout: int = 120) -> str:
        allowed, reason = self.policy.check_terminal(command)
        if not allowed:
            raise PermissionError(reason)
        # Do not pass the host environment through a deny-list: credential
        # names vary widely (AWS, cloud CLIs, custom provider variables). Keep
        # only execution metadata and provide an isolated home/temp location.
        environment = {
            "PATH": os.environ.get("PATH", ""),
            "LANG": os.environ.get("LANG", "C.UTF-8"),
            "LC_ALL": os.environ.get("LC_ALL", ""),
            "LC_CTYPE": os.environ.get("LC_CTYPE", ""),
            "TERM": os.environ.get("TERM", "dumb"),
            "HOME": "/tmp",
            "TMPDIR": "/tmp",
        }
        timeout = max(1, min(int(timeout), 600))
        if self.terminal_sandbox:
            if not shutil.which("bwrap"):
                raise RuntimeError("Terminal sandboxı için bwrap bulunamadı; komut çalıştırılmadı.")
            sandbox_command = [
                "bwrap", "--die-with-parent", "--new-session", "--unshare-net",
                "--ro-bind", "/usr", "/usr",
                "--ro-bind", "/bin", "/bin",
                "--ro-bind", "/sbin", "/sbin",
                "--ro-bind", "/lib", "/lib",
                "--ro-bind", "/lib64", "/lib64",
                "--ro-bind", "/etc", "/etc",
                "--proc", "/proc", "--dev", "/dev",
                "--tmpfs", "/tmp", "--tmpfs", "/home", "--tmpfs", "/root",
                "--bind", str(self.workspace), "/workspace", "--chdir", "/workspace",
                "/bin/sh", "-c", command,
            ]
            process_args = sandbox_command
            process_kwargs = {"env": environment, "cwd": self.workspace}
        else:
            process_args = command
            process_kwargs = {"shell": True, "cwd": self.workspace, "env": environment}
        try:
            completed = subprocess.Popen(
                process_args, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                start_new_session=True, **process_kwargs,
            )
            stdout, stderr = completed.communicate(timeout=timeout)
            returncode = completed.returncode
        except subprocess.TimeoutExpired:
            try:
                os.killpg(completed.pid, signal.SIGTERM)
                completed.communicate(timeout=3)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                try:
                    os.killpg(completed.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                completed.communicate()
            return f"timeout={timeout}\nKomut zaman aşımına uğradı ve alt süreçleriyle sonlandırıldı."
        output = self._redact_output((stdout + stderr).strip())
        return f"exit_code={returncode}\n{output[-20_000:]}"

    def run_tests(self, command: str = "") -> str:
        """Run a bounded project verification command with an explicit audit label."""
        selected = str(command).strip() or self._detect_test_command()
        if not selected:
            return "Projeye uygun otomatik test komutu bulunamadı."
        result = self.run_terminal(selected)
        return f"verification_command={selected}\n{result}"

    def _detect_test_command(self) -> str:
        if (self.workspace / "pyproject.toml").exists() or (self.workspace / "setup.cfg").exists() or (self.workspace / "tests").is_dir():
            if (self.workspace / "tests").is_dir():
                return "python -m unittest discover -s tests -q"
            return "python -m compileall -q ."
        if (self.workspace / "package.json").exists():
            return "npm test"
        if (self.workspace / "Cargo.toml").exists():
            return "cargo test"
        if (self.workspace / "go.mod").exists():
            return "go test ./..."
        return ""
