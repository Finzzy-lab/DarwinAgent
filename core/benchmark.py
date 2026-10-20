"""Provider-independent benchmark harness for Darwin task quality."""

from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Callable


@dataclass(frozen=True)
class BenchmarkCase:
    id: str
    prompt: str
    expected: tuple[str, ...] = ()


@dataclass(frozen=True)
class BenchmarkResult:
    case_id: str
    passed: bool
    answer: str
    missing: tuple[str, ...] = ()


class BenchmarkRunner:
    def __init__(self, cases: list[BenchmarkCase]) -> None:
        self.cases = cases

    @classmethod
    def from_json(cls, path: Path) -> "BenchmarkRunner":
        data = json.loads(path.read_text(encoding="utf-8"))
        cases = [BenchmarkCase(str(item["id"]), str(item["prompt"]), tuple(map(str, item.get("expected", ())))) for item in data]
        return cls(cases)

    def run(self, execute: Callable[[str], str]) -> list[BenchmarkResult]:
        results: list[BenchmarkResult] = []
        for case in self.cases:
            answer = str(execute(case.prompt))
            lowered = answer.casefold()
            missing = tuple(item for item in case.expected if item.casefold() not in lowered)
            results.append(BenchmarkResult(case.id, not missing, answer, missing))
        return results

    @staticmethod
    def summary(results: list[BenchmarkResult]) -> dict[str, object]:
        passed = sum(item.passed for item in results)
        return {"total": len(results), "passed": passed, "failed": len(results) - passed, "pass_rate": passed / len(results) if results else 0.0, "results": [asdict(item) for item in results]}
