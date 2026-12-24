"""Оценка подсчёта на записях поз реальных людей с разметкой из datasets/annotations.

Каждая запись оценивается дважды: целиком, вместе с подготовкой и посторонними движениями, и только на
участке упражнения. Запуск: python scripts/evaluate_real.py [--poses ПАПКА] [--confidence 0.5] [--output ФАЙЛ.json]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from ai_coach.domain.models import ExperimentKind, ExperimentParameters, ResearchExperiment
from ai_coach.infrastructure.paths import default_paths
from ai_coach.research.experiments import ExperimentRunner
from ai_coach.vision.models import ModelManager

ROOT = Path(__file__).parents[1]
WINDOW_ONLY = {"dvids_283728"}
"""Смонтированный ролик со сменой ракурсов: размечен один непрерывный участок, вне его эталона нет."""


def evaluate(
    runner: ExperimentRunner, poses: Path, annotation: Path, *, window: bool, confidence: float
) -> dict[str, Any]:
    exercise = json.loads(annotation.read_text(encoding="utf-8"))["annotation"]["exercise_id"]
    done = runner.run(
        ResearchExperiment(
            title=f"Подсчёт на реальной записи: {poses.name}",
            kind=ExperimentKind.COUNTING,
            parameters=ExperimentParameters(
                exercise_id=exercise,
                source=str(poses),
                ground_truth_path=str(annotation),
                exercise_window=window,
                min_landmark_confidence=confidence,
            ),
        )
    )
    if done.status != "done":
        raise RuntimeError(f"{poses.name}: {done.error}")
    q = done.results["quality"]
    return {
        "record": poses.name.removesuffix(".json.gz"),
        "exercise": exercise,
        "scope": "exercise" if window else "whole",
        "reference": q["reference_count"],
        "completed": done.results["completed"],
        "incomplete": done.results["incomplete"],
        "interrupted": done.results["interrupted"],
        "events": done.results["events"],
        "usable_share": round(done.results["usable_share"], 3),
        **{k: q["intervals"][k] for k in ("true_positives", "false_positives", "false_negatives")},
        "config_hash": done.results["config_hash"],
    }


def totals(rows: list[dict[str, Any]]) -> dict[str, Any]:
    tp, fp, fn = (sum(r[k] for r in rows) for k in ("true_positives", "false_positives", "false_negatives"))
    return {
        "records": len(rows),
        "reference": sum(r["reference"] for r in rows),
        "completed": sum(r["completed"] for r in rows),
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "f1": 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None,
        "count_mae": sum(abs(r["completed"] - r["reference"]) for r in rows) / len(rows) if rows else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--poses", type=Path, default=ROOT / "datasets" / "real_poses")
    parser.add_argument("--confidence", type=float, default=0.5, help="наименьшая оценка точки")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    runner = ExperimentRunner(ModelManager(default_paths().models))
    rows = []
    for annotation in sorted((ROOT / "datasets" / "annotations").glob("*.json")):
        poses = args.poses / f"{annotation.stem}.json.gz"
        if poses.exists():
            scopes = (True,) if annotation.stem in WINDOW_ONLY else (False, True)
            rows += [evaluate(runner, poses, annotation, window=w, confidence=args.confidence) for w in scopes]
    report = {
        "min_landmark_confidence": args.confidence,
        "rows": rows,
        "whole": totals([r for r in rows if r["scope"] == "whole"]),
        "exercise": totals([r for r in rows if r["scope"] == "exercise"]),
    }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(text + "\n", encoding="utf-8")
    for r in rows:
        print(
            f"{r['record']:14} {r['exercise']:11} {r['scope']:8} эталон {r['reference']} найдено {r['completed']} "
            f"(TP {r['true_positives']} FP {r['false_positives']} FN {r['false_negatives']}) "
            f"незавершённых {r['incomplete']} событий {r['events']}"
        )
    for scope in ("whole", "exercise"):
        print(scope, json.dumps(report[scope], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
