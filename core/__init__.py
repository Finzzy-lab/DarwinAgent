"""Darwin Core Engine paketi.

Dışa açık, kararlı arabirim burada toplanır; UI katmanları sadece
buradan import etmelidir (core'un iç modül yapısına doğrudan bağımlı
olmamak için).
"""

from .engine import CoreEngine, EngineEvent, Message, DEFAULT_SYSTEM_PROMPT
from .model_fetcher import ModelFetcher, ModelInfo, ModelFetchError
from .providers import ProviderConfig, ProviderType, KNOWN_PROVIDER_TEMPLATES
from .tools import ToolRegistry, Tool, build_default_registry
from . import config

__all__ = [
    "CoreEngine",
    "EngineEvent",
    "Message",
    "DEFAULT_SYSTEM_PROMPT",
    "ModelFetcher",
    "ModelInfo",
    "ModelFetchError",
    "ProviderConfig",
    "ProviderType",
    "KNOWN_PROVIDER_TEMPLATES",
    "ToolRegistry",
    "Tool",
    "build_default_registry",
    "config",
]
