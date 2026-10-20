"""Deterministic model routing with a single-model-safe default."""

from __future__ import annotations

from dataclasses import dataclass

from .config import validate_model_id
from .decision import Decision


@dataclass(frozen=True)
class ModelRoute:
    model: str
    reason: str


class ModelRouter:
    """Choose a model from explicit routes without asking an LLM."""

    def __init__(self, default_model: str, routes: dict[str, str] | None = None) -> None:
        self.default_model = validate_model_id(default_model)
        self.routes = {
            str(task): validate_model_id(model)
            for task, model in (routes or {}).items()
            if str(task).strip() and str(model).strip()
        }

    def select(self, decision: Decision) -> ModelRoute:
        model = self.routes.get(decision.task_type) or self.routes.get("default")
        if model:
            return ModelRoute(model, f"{decision.task_type} görevi için açık route")
        return ModelRoute(self.default_model, "varsayılan seçili model")

    def set_default(self, model: str) -> None:
        self.default_model = validate_model_id(model)
