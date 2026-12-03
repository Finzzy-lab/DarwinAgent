"""Darwin core engine."""

from .agent import Agent
from .config import Settings
from .skills import SkillMetadata, SkillProfile, SkillRegistry
from .decision import Decision, DecisionEngine
from .memory import LocalMemoryStore
from .memory_repository import MemoryProposal, MemoryRecord, MemoryRepository
from .memory_curator import CuratorInput, MemoryCurator
from .memory_embeddings import LocalEmbeddingIndex
from .events import AgentEvent, EventSink
from .provider import Provider
from .openai_compatible import OpenAICompatibleProvider
from .provider_factory import create_provider
from .api_catalog import ApiEntry, PublicApiCatalog
from .authorization import AuthorizationError, SectionAuthorizer
from .browser import BrowserUseRunner
from .doctor import Diagnostic, run_doctor
from .model_router import ModelRoute, ModelRouter
from .task_plan import PlanStep, TaskPlan, TaskPlanStore
from .checkpoints import CheckpointInfo, CheckpointStore
from .code_index import CodeIndex, Symbol
from .sessions import SessionStore
from .runtime import DarwinRuntime
from .user_profile import Preference, UserProfile
from .learning import LearningEngine
from .experiments import StrategyExperiment, ExperimentStore
from .worktrees import WorktreeManager
from .sdk import DarwinSDK, RunResult
from .benchmark import BenchmarkCase, BenchmarkResult, BenchmarkRunner
from .mcp import MCPBridge
from .background import BackgroundTask, BackgroundTaskManager
from .git_workflow import GitWorkflow
from .supervisor import AgentSupervisor, SupervisedTask

__all__ = ["Agent", "Settings", "SkillMetadata", "SkillProfile", "SkillRegistry", "Decision", "DecisionEngine", "LocalMemoryStore", "MemoryRepository", "MemoryRecord", "MemoryProposal", "CuratorInput", "MemoryCurator", "LocalEmbeddingIndex", "AgentEvent", "EventSink", "Provider", "OpenAICompatibleProvider", "create_provider", "ApiEntry", "PublicApiCatalog", "AuthorizationError", "SectionAuthorizer", "BrowserUseRunner", "ModelRoute", "ModelRouter", "PlanStep", "TaskPlan", "TaskPlanStore", "CheckpointInfo", "CheckpointStore", "CodeIndex", "Symbol", "SessionStore", "DarwinRuntime", "Preference", "UserProfile", "LearningEngine", "StrategyExperiment", "ExperimentStore", "WorktreeManager", "DarwinSDK", "RunResult", "BenchmarkCase", "BenchmarkResult", "BenchmarkRunner", "MCPBridge", "BackgroundTask", "BackgroundTaskManager", "GitWorkflow", "AgentSupervisor", "SupervisedTask"]
