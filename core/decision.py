"""Deterministic first decision layer for Darwin.

The LLM may later enrich this decision, but it cannot grant itself tools or
permissions. This layer remains the final source for the initial tool scope.
"""

from __future__ import annotations

from dataclasses import dataclass
import re

from .skills import SkillMetadata, SkillRegistry
from .api_catalog import ApiEntry, PublicApiCatalog
from .memory import LocalMemoryStore


@dataclass(frozen=True)
class Decision:
    task_type: str
    complexity: int
    risk_level: str
    mode: str
    selected_tools: tuple[str, ...]
    requires_approval: bool
    confidence: float
    reasons: tuple[str, ...]
    skills: tuple[SkillMetadata, ...] = ()
    apis: tuple[ApiEntry, ...] = ()
    skill_profile: str = "general"
    network_access: bool = False
    sandbox_required: bool = False
    memory_categories: tuple[str, ...] = ("conversations",)
    feedback_signals: tuple[dict, ...] = ()
    recommendations: tuple[str, ...] = ()
    risk_signals: tuple[str, ...] = ()


class DecisionEngine:
    def __init__(self, skills: SkillRegistry | None = None, api_catalog: PublicApiCatalog | None = None, memory: LocalMemoryStore | None = None) -> None:
        self.skills = skills
        self.api_catalog = api_catalog
        self.memory = memory

    def analyze(self, request: str) -> Decision:
        text = request.lower()
        tools: list[str] = []
        reasons: list[str] = []
        has_file = bool(re.search(r"dosya|klasör|dosyaları|oku|kod|proje|file|folder|code|repo", text))
        has_write = bool(re.search(r"oluştur|yaz|düzenle|değiştir|düzelt|ekle|sil|create|write|edit|fix|modify|delete", text))
        has_terminal = bool(re.search(r"çalıştır|test|komut|terminal|run|pytest|npm|git", text))
        has_url = bool(re.search(r"(?:https?://|www\.)[^\s]+|\b[a-z0-9-]+\.(?:com|net|org|io|tv|co\.uk)\b", text))
        has_live_lookup = bool(re.search(r"anlık|şu an|şimdi|güncel|kaç (?:kişi|tane|abone|izlenme)|abone(?:si| sayısı)?|takipçi(?:si| sayısı)?|izlenme(?:si| sayısı)?|fiyatı|current|live", text))
        has_web_platform = bool(re.search(r"youtube|youtu\.be|tiktok|instagram|twitter|x\.com|facebook|linkedin", text))
        has_research = bool(re.search(r"araştır|web|internet|search|research", text)) or has_live_lookup
        has_file_search = bool(re.search(r"ara|bul|grep|find|search|içinde.*bak|eşleş", text))
        has_browser = bool(re.search(r"tarayıcı|browser|web sitesi|web search|web'de ara|webde ara|internette ara|internet'te ara|siteye gir|sayfayı aç|browse", text))
        has_browser = has_browser or (has_url and bool(re.search(r"adresinde|sitesinde|sayfasında|kanal|profil|sayfayı|aç|bak|bul|ara", text)))
        has_browser = has_browser or (has_web_platform and has_live_lookup)
        has_graph = bool(re.search(r"graphy|grafik|graph|diyagram|ilişki ağı|network graph|visualize|görselleştir", text))
        has_parallel = bool(re.search(r"worktree|paralel|izole görev|ayrı branch|ayrı dal", text))
        has_git_workflow = bool(re.search(r"branch|commit|pull request|pr |github|git kaydet", text))
        has_pull_request = bool(re.search(r"pull request|pr aç|github.*pr|merge request", text))
        multi_step = bool(re.search(r"ve sonra|ardından|sonra|hem .* hem|and then|after that", text))

        if has_file or has_write or has_terminal:
            if has_file and not has_write and not has_terminal:
                tools.append("list_files")
                reasons.append("proje yapısının listelenmesi gerekli")
            tools.append("read_file")
            reasons.append("proje/dosya bağlamı tespit edildi")
            if has_file_search:
                tools.append("search_files")
                reasons.append("dosya içinde metin araması gerekli")
        if has_write:
            tools.append("edit_file")
            tools.append("write_file")
            reasons.append("kalıcı dosya değişikliği istendi")
        if has_terminal:
            tools.append("run_terminal")
            reasons.append("komut veya test çalıştırma istendi")
        if has_research:
            reasons.append("araştırma/web ihtiyacı tespit edildi")
        if has_browser:
            tools.append("browser_task")
            reasons.append("etkileşimli tarayıcı görevi tespit edildi")
        if has_graph:
            tools.append("create_graph")
            reasons.append("Graphy görselleştirmesi istendi")
        if has_parallel:
            tools.extend(("create_worktree", "remove_worktree"))
            reasons.append("izole/paralel Git çalışma alanı istendi")
        if has_git_workflow:
            tools.extend(("create_branch", "commit_changes"))
            reasons.append("yerel Git teslim akışı tespit edildi")
        if has_pull_request:
            tools.append("create_pull_request")
            reasons.append("uzak PR oluşturma isteği tespit edildi")

        complexity = 15
        complexity += 25 if has_file else 0
        complexity += 20 if has_write else 0
        complexity += 20 if has_terminal else 0
        complexity += 15 if multi_step else 0
        complexity += 20 if has_browser else 0
        complexity += 15 if has_graph else 0
        complexity = min(complexity, 100)

        if has_write and has_terminal:
            risk, approval = "high", True
        elif has_write or has_terminal or has_browser:
            risk, approval = "medium", True
        else:
            risk, approval = "low", False

        if complexity >= 60 or multi_step:
            mode = "plan"
        elif tools:
            mode = "react"
        else:
            mode = "answer"

        matched_skills: tuple[SkillMetadata, ...] = ()
        skill_profile = "general"
        if self.skills:
            skill_query = request
            # The installed packs use English metadata while Darwin accepts
            # Turkish requests; add stable routing terms without translating
            # the user's original text.
            if has_terminal or has_write:
                skill_query += " coding testing debugging software"
            if has_research:
                skill_query += " research literature scientific analysis"
            if re.search(r"güvenlik|siber|malware|security|cyber", text):
                skill_query += " cybersecurity security threat"
            profile = self.skills.profile_for(request)
            if profile:
                skill_profile = profile.name
                matched_skills = tuple(self.skills.search(skill_query, limit=3, sources=profile.sources))
            else:
                # Cybersecurity references are never a generic fallback. They
                # can only enter context after an explicit security profile
                # match, preventing unrelated tasks from loading irrelevant
                # security instructions.
                safe_sources = tuple(
                    source for source in self.skills.source_counts()
                    if source != "Anthropic-Cybersecurity-Skills"
                )
                matched_skills = tuple(self.skills.search(skill_query, limit=3, sources=safe_sources))

        matched_apis: tuple[ApiEntry, ...] = ()
        if self.api_catalog and has_research:
            matched_apis = tuple(self.api_catalog.search(request, limit=3))

        task_type = (
            "kodlama" if has_write or has_terminal
            else "dosya_analizi" if has_file
            else "araştırma" if has_research or has_browser
            else "genel_soru"
        )
        if task_type == "kodlama":
            memory_categories = ("projects", "decisions", "strategies", "conversations")
        elif task_type == "araştırma":
            memory_categories = ("user", "projects", "conversations")
        else:
            memory_categories = ("user", "conversations")
        feedback_signals: tuple[dict, ...] = ()
        feedback_confidence_delta = 0.0
        if self.memory:
            feedback_signals = tuple(self.memory.search(request, categories=("strategies",), limit=3))
            if feedback_signals:
                reasons.append(f"önceki kullanıcı geri bildirimlerinden {len(feedback_signals)} strateji sinyali bulundu")
                positive = sum(item.get("outcome") == "positive" for item in feedback_signals)
                negative = sum(item.get("outcome") == "negative" for item in feedback_signals)
                if negative:
                    # Feedback can make planning more cautious, but it never
                    # grants or removes a tool and never bypasses approval.
                    complexity = min(100, complexity + 10)
                    mode = "plan"
                    reasons.append("önceki olumsuz strateji sinyali nedeniyle planlama sıkılaştırıldı")
                if positive and not negative:
                    feedback_confidence_delta = min(0.1, positive * 0.03)
                    reasons.append("önceki olumlu strateji sinyali confidence değerine sınırlı katkı verdi")
        recommendations = tuple(dict.fromkeys(tools))
        risk_signals = tuple(
            signal for signal, active in (
                ("kalıcı dosya değişikliği", has_write),
                ("terminal/process çalıştırma", has_terminal),
                ("harici ağ veya tarayıcı", has_research or has_browser),
                ("çok adımlı görev", multi_step),
            ) if active
        )
        return Decision(
            task_type=task_type,
            complexity=complexity,
            risk_level=risk,
            mode=mode,
            selected_tools=tuple(dict.fromkeys(tools)),
            requires_approval=approval,
            confidence=min(0.95, (0.8 if tools or has_research else 0.6) + feedback_confidence_delta),
            reasons=tuple(reasons) or ("doğrudan bilgi isteği",),
            skills=matched_skills,
            apis=matched_apis,
            skill_profile=skill_profile,
            network_access=has_research or has_browser,
            sandbox_required=has_terminal or has_browser,
            memory_categories=memory_categories,
            feedback_signals=feedback_signals,
            recommendations=recommendations,
            risk_signals=risk_signals,
        )
