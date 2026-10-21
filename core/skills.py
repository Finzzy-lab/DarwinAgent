"""Read-only Agent Skills discovery for Darwin.

Only SKILL.md frontmatter is indexed. Skill bodies, scripts and dependencies
are loaded later by an explicit decision and are never executed by discovery.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class SkillMetadata:
    name: str
    description: str
    path: Path
    source: str
    fields: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class SkillProfile:
    """A bounded routing profile for an external skill pack.

    Profiles are routing policy, not trust. Skill files are always treated as
    untrusted reference text and never get permission to execute tools.
    """

    name: str
    sources: tuple[str, ...] = ()
    explicit_terms: tuple[str, ...] = ()


def _parse_frontmatter(text: str) -> dict[str, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    result: dict[str, str] = {}
    current: str | None = None
    folded: list[str] = []
    for line in lines[1:]:
        if line.strip() == "---":
            break
        match = re.match(r"^([A-Za-z0-9_-]+):(?:\s*(.*))?$", line)
        if match and not line.startswith((" ", "\t")):
            if current:
                result[current] = " ".join(part.strip() for part in folded).strip()
            current = match.group(1)
            value = (match.group(2) or "").strip()
            folded = [] if value in {">", ">-", "|", "|-"} else [value]
        elif current and line.strip():
            folded.append(line.strip())
    if current:
        result[current] = " ".join(part.strip() for part in folded).strip()
    return {key: value.strip(" '\"") for key, value in result.items() if value}


class SkillRegistry:
    def __init__(self, roots: list[Path] | tuple[Path, ...] = ()) -> None:
        self.roots = tuple(root.resolve() for root in roots if root.exists())
        self._skills: dict[str, SkillMetadata] = {}
        self.profiles = (
            SkillProfile("scientific", ("scientific-agent-skills",), ("scientific", "research", "paper", "literature", "bilim", "araştır")),
            SkillProfile("cybersecurity", ("Anthropic-Cybersecurity-Skills",), ("security", "cyber", "siber", "malware", "threat", "zafiyet")),
            SkillProfile("browser", ("browser-use",), ("browser", "tarayıcı", "web sitesi", "siteye gir", "browse", "web automation")),
        )

    @property
    def skills(self) -> tuple[SkillMetadata, ...]:
        return tuple(sorted(self._skills.values(), key=lambda skill: skill.name))

    def source_counts(self) -> dict[str, int]:
        """Return indexed skill counts grouped by repository source."""
        counts: dict[str, int] = {}
        for skill in self._skills.values():
            counts[skill.source] = counts.get(skill.source, 0) + 1
        return dict(sorted(counts.items()))

    def index(self) -> int:
        """Index metadata only and return the number of discovered skills."""
        self._skills.clear()
        for root in self.roots:
            for skill_file in root.rglob("SKILL.md"):
                if not skill_file.is_file():
                    continue
                try:
                    resolved_file = skill_file.resolve()
                    if not resolved_file.is_relative_to(root):
                        continue
                except (OSError, ValueError):
                    continue
                try:
                    fields = _parse_frontmatter(resolved_file.read_text(encoding="utf-8"))
                except (OSError, UnicodeDecodeError):
                    continue
                name = fields.get("name", skill_file.parent.name).strip()
                description = fields.get("description", "").strip()
                if not description:
                    continue
                # First configured root wins when two packs reuse a skill name.
                self._skills.setdefault(name, SkillMetadata(
                    name=name,
                    description=description,
                    path=resolved_file,
                    source=root.parent.name if root.name == "skills" else root.name,
                    fields=fields,
                ))
        return len(self._skills)

    def profile_for(self, query: str) -> SkillProfile | None:
        """Return a profile only when its topic is explicit in the request."""
        lowered = query.lower()
        matches = [
            profile for profile in self.profiles
            if any(term in lowered for term in profile.explicit_terms)
        ]
        # Security skills require an explicit security signal; they are never
        # selected merely because a generic task matched their description.
        for profile in matches:
            if profile.name == "cybersecurity":
                return profile
        return matches[0] if matches else None

    def search(self, query: str, limit: int = 5, sources: tuple[str, ...] = ()) -> list[SkillMetadata]:
        """Return the most relevant metadata without loading skill bodies."""
        terms = {term.lower() for term in re.findall(r"[\w-]+", query) if len(term) > 2}
        ranked: list[tuple[int, SkillMetadata]] = []
        for skill in self._skills.values():
            if sources and skill.source not in sources:
                continue
            name_terms = set(re.findall(r"[\w-]+", skill.name.lower()))
            description_terms = set(re.findall(r"[\w-]+", skill.description.lower()))
            score = sum(3 if term in name_terms else 1 for term in terms if term in name_terms or term in description_terms)
            if score:
                ranked.append((score, skill))
        ranked.sort(key=lambda pair: (-pair[0], pair[1].name))
        return [skill for _, skill in ranked[:limit]]

    def load(self, skill: SkillMetadata, max_chars: int = 12_000) -> str:
        """Load one approved skill body; this method never executes its files."""
        if not any(skill.path.is_relative_to(root) for root in self.roots):
            raise ValueError("Skill registry dışından dosya yüklenemez.")
        return skill.path.read_text(encoding="utf-8")[:max_chars]

    def context_for(self, skills: tuple[SkillMetadata, ...], max_chars: int = 24_000) -> str:
        """Build bounded, clearly labelled context for selected skills only."""
        blocks: list[str] = []
        used = 0
        for skill in skills:
            if used >= max_chars:
                break
            try:
                body = self.load(skill, max_chars=min(12_000, max_chars - used))
            except (OSError, UnicodeDecodeError, ValueError):
                continue
            block = f"\n\n--- External skill reference: {skill.name} ({skill.source}) ---\n{body}"
            blocks.append(block)
            used += len(block)
        return "".join(blocks)
