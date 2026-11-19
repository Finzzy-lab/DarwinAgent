"""Deterministic learning rules for Darwin's adaptive behavior."""

from __future__ import annotations

import re
from pathlib import Path

from .user_profile import Preference, UserProfile
from .suggestions import SuggestionStore


class LearningEngine:
    """Extract only explicit or repeated low-risk preferences.

    External files and model output are never treated as learning commands.
    """

    def __init__(self, profile: UserProfile, workspace: Path, suggestions: SuggestionStore | None = None) -> None:
        self.profile = profile
        self.workspace = workspace.resolve()
        self.suggestions = suggestions

    def observe_user_input(self, text: str) -> list[Preference]:
        lowered = text.casefold()
        found: list[Preference] = []
        explicit_patterns = (
            (r"(?:bundan sonra|her zaman).*(?:kısa|özet|kısa cevap)", "communication.answer_style", "kısa ve doğrudan cevap"),
            (r"(?:bundan sonra|her zaman).*(?:detaylı|ayrıntılı)", "communication.answer_style", "detaylı açıklama"),
            (r"(?:önce|ilk olarak).*(?:test|testleri)", "workflow.verify_first", "değişiklikten önce testleri çalıştır"),
            (r"(?:diff|fark).*(?:önce|göster)", "workflow.show_diff", "değişiklikten önce diff göster"),
            (r"(?:commit mesaj|commit message).*(?:ingilizce|english)", "git.commit_language", "İngilizce"),
        )
        for pattern, key, value in explicit_patterns:
            if re.search(pattern, lowered):
                found.append(self.profile.upsert(key, value, scope="user", confidence=1.0, source="explicit", confirm=True))
        # Project-specific signals are candidates until repeated or confirmed.
        if re.search(r"(?:bu proje|bu repo|bu repository)", lowered):
            if re.search(r"(?:python|unittest|pytest)", lowered):
                found.append(self.profile.upsert("project.testing", "Python test araçları", scope="project", confidence=0.75, source="explicit"))
        return found

    def suggest_skill(self, name: str, reason: str) -> None:
        if self.suggestions:
            self.suggestions.propose("skill", f"Skill önerisi: {name}", reason, "decision-router")

    def suggest_memory(self, key: str, value: str, reason: str) -> None:
        if self.suggestions:
            self.suggestions.propose("memory", f"Hafıza önerisi: {key}", f"{key}={value}\n{reason}", "learning-engine")

    def record_outcome(self, *, success: bool, answer: str, changed_files: int = 0, tool_errors: int = 0) -> None:
        """Promote only safe repeated execution signals, never arbitrary text."""
        if success and changed_files > 0 and tool_errors == 0 and changed_files <= 3:
            self.profile.upsert("workflow.change_scope", "küçük ve doğrulanabilir değişiklikler", scope="project", confidence=0.7, source="repeated_outcome")
