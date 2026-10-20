"""Read-only catalog for the public-apis repository."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ApiEntry:
    name: str
    url: str
    description: str
    category: str


class PublicApiCatalog:
    def __init__(self, readme: Path) -> None:
        self.readme = readme
        self.entries: list[ApiEntry] = []

    def load(self) -> int:
        category = "uncategorized"
        entries: list[ApiEntry] = []
        if not self.readme.exists():
            self.entries = []
            return 0
        for line in self.readme.read_text(encoding="utf-8", errors="replace").splitlines():
            heading = re.match(r"^###\s+(.+?)\s*$", line)
            if heading:
                category = heading.group(1).strip()
                continue
            match = re.match(r"^[-*]\s+\[([^]]+)\]\(([^)]+)\)\s*-\s*(.+)$", line)
            if not match:
                table = re.match(r"^\|\s*\[([^]]+)\]\(([^)]+)\)\s*\|\s*([^|]+)", line)
                if table:
                    entries.append(ApiEntry(table.group(1).strip(), table.group(2).strip(), table.group(3).strip(), category))
                continue
            if match:
                entries.append(ApiEntry(match.group(1).strip(), match.group(2).strip(), match.group(3).strip(), category))
        self.entries = entries
        return len(entries)

    def search(self, query: str, limit: int = 5) -> list[ApiEntry]:
        terms = {part.lower() for part in re.findall(r"[\w-]+", query) if len(part) > 2}
        ranked: list[tuple[int, ApiEntry]] = []
        for entry in self.entries:
            text = f"{entry.name} {entry.description} {entry.category}".lower()
            score = sum(2 if term in entry.name.lower() else 1 for term in terms if term in text)
            if score:
                ranked.append((score, entry))
        ranked.sort(key=lambda item: (-item[0], item[1].name))
        return [entry for _, entry in ranked[:limit]]
