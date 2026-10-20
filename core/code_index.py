"""Bounded, local code symbol index used for repository-aware context selection."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Symbol:
    path: str
    kind: str
    name: str
    line: int


class CodeIndex:
    MAX_FILES = 500
    MAX_SYMBOLS = 2_000
    SUPPORTED = {".py", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".java", ".c", ".h", ".cpp", ".hpp"}
    _patterns = (
        ("function", re.compile(r"^\s*(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(|^\s*(?:export\s+)?(?:async\s+)?([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?\(")),
        ("class", re.compile(r"^\s*(?:export\s+)?class\s+([A-Za-z_$][\w$]*)\b")),
        ("function", re.compile(r"^\s*(?:pub\s+)?fn\s+([A-Za-z_][\w]*)\s*\(")),
        ("function", re.compile(r"^\s*(?:func|function)\s+(?:\([^)]*\)\s*)?([A-Za-z_][\w]*)\s*\(")),
    )

    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace.resolve()

    def search(self, path: Path, query: str = "", max_results: int = 100) -> list[Symbol]:
        root = path.resolve()
        try:
            root.relative_to(self.workspace)
        except ValueError as exc:
            raise ValueError("Kod indeksi yolu çalışma alanı dışına çıkamaz.") from exc
        if not root.exists():
            raise FileNotFoundError(f"Kod yolu bulunamadı: {path}")
        files = [root] if root.is_file() else self._files(root)
        query = str(query).strip().casefold()
        results: list[Symbol] = []
        for file_path in files:
            relative = file_path.relative_to(self.workspace).as_posix()
            try:
                text = file_path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            symbols = self._python_symbols(relative, text) if file_path.suffix == ".py" else self._pattern_symbols(relative, text)
            for symbol in symbols:
                if query and query not in f"{symbol.name} {symbol.path} {symbol.kind}".casefold():
                    continue
                results.append(symbol)
                if len(results) >= min(max(1, int(max_results)), self.MAX_SYMBOLS):
                    return results
        return results

    def render(self, path: Path, query: str = "", max_results: int = 100) -> str:
        symbols = self.search(path, query, max_results)
        if not symbols:
            return "Sembol bulunamadı."
        return "\n".join(f"{item.path}:{item.line} [{item.kind}] {item.name}" for item in symbols)

    def _files(self, root: Path) -> list[Path]:
        files: list[Path] = []
        for file_path in sorted(root.rglob("*")):
            if not file_path.is_file() or file_path.is_symlink() or file_path.suffix.lower() not in self.SUPPORTED:
                continue
            if any(part.startswith(".") or part in {"node_modules", "vendor", "target", "dist", "build", "__pycache__"} for part in file_path.relative_to(self.workspace).parts):
                continue
            files.append(file_path)
            if len(files) >= self.MAX_FILES:
                break
        return files

    @staticmethod
    def _python_symbols(path: str, text: str) -> list[Symbol]:
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return []
        return [
            Symbol(path, "class" if isinstance(node, ast.ClassDef) else "function", node.name, node.lineno)
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        ]

    @classmethod
    def _pattern_symbols(cls, path: str, text: str) -> list[Symbol]:
        symbols: list[Symbol] = []
        for line_number, line in enumerate(text.splitlines(), 1):
            for kind, pattern in cls._patterns:
                match = pattern.search(line)
                if match:
                    name = next((group for group in match.groups() if group), "")
                    if name:
                        symbols.append(Symbol(path, kind, name, line_number))
                    break
        return symbols
