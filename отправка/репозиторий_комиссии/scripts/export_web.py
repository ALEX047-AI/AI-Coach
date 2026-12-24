"""Данные ядра для веб-версии: упражнения, пороги, правила, тексты, программы и демонстрационные движения.

Веб-версия не хранит собственных порогов и формулировок: они берутся отсюда, источник один — код Python.

    python scripts/export_web.py             записать web/src/generated/catalog.json и demo.json
    python scripts/export_web.py --check     проверить, что файлы соответствуют коду
    python scripts/export_web.py --golden D  записать эталоны расчётов для проверки ядра на TypeScript
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import fields
from pathlib import Path
from typing import Any

from ai_coach import __version__
from ai_coach.application.session import AnalysisSession, event_to_record, rep_to_record
from ai_coach.biomechanics.measurements import _GLOBAL_LABELS, _SUFFIX_LABELS, SIDE_SPECS
from ai_coach.domain.enums import DataOrigin, ObservationStatus, PhaseName, RepStatus, Side, ViewAngle
from ai_coach.domain.landmarks import LANDMARK_LABELS, LM
from ai_coach.domain.motion import PoseFrame
from ai_coach.exercises.definition import CONFIG_VERSION, ExerciseDefinition
from ai_coach.exercises.engine import phase_label
from ai_coach.exercises.fsm import CycleStateMachine
from ai_coach.exercises.library import EXERCISES, MeasureSignal
from ai_coach.feedback.catalog import STATUS_CODES, TEMPLATES
from ai_coach.synthetic.scenarios import FRAME_H, FRAME_W, KINDS, SCENARIOS, generate, pose_at
from ai_coach.ui.i18n import set_language, tr
from ai_coach.ui.icons import LOGO, PATHS
from ai_coach.vision.models import MODELS
from ai_coach.vision.pose_io import load_poses, poses_from_dict, poses_to_dict
from ai_coach.workouts.plans import BUILTIN_PLANS

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "web" / "src" / "generated"
REAL = ROOT / "datasets" / "real_poses"
DEMO_FPS = 15
DEMO_POINTS = [
    p for p in LM if p.name in ("NOSE", "LEFT_EAR", "RIGHT_EAR") or LM.LEFT_SHOULDER <= p <= LM.RIGHT_WRIST
] + [p for p in LM if p >= LM.LEFT_HIP]
WEB_MODELS = ("pose_landmarker_lite", "pose_landmarker_full")


def _signal(ex: ExerciseDefinition, index: int) -> dict[str, Any]:
    c = ex.channels[index]
    name = {"plank": "plank", "jumping_jack": "jack"}.get(ex.id)
    if isinstance(c.signal, MeasureSignal):
        return {"name": c.name, "side": c.side.value, "kind": "measure", "measure": c.signal.name}
    if name is None:
        raise SystemExit(f"{ex.id}: сигнал не описан для веб-версии")
    return {"name": c.name, "side": c.side.value, "kind": name}


def _exercise(ex: ExerciseDefinition) -> dict[str, Any]:
    config = ex.resolve()
    machine = ex.machine(config.values, "main")
    return {
        "id": ex.id,
        "name": ex.name,
        "category": ex.category,
        "description": ex.description,
        "kind": ex.kind.value,
        "views": [v.value for v in ex.views],
        "requirement": {"joints": list(ex.requirement.joints), "both": ex.requirement.both},
        "params": {
            p.name: {
                "label": p.label,
                "default": p.default,
                "min": p.minimum,
                "max": p.maximum,
                "unit": p.unit.value,
            }
            for p in ex.parameters
        },
        "config_hash": config.hash,
        "channels": [_signal(ex, i) for i in range(len(ex.channels))],
        "machine": {
            "type": "cycle" if isinstance(machine, CycleStateMachine) else "hold",
            "unit": machine.unit.value,
        },
        "rules": [
            {"type": type(r).__name__, **{f.name: getattr(r, f.name) for f in fields(r)}}  # type: ignore[arg-type]
            for r in ex.rules
        ],
        "measurements": list(ex.measurements),
        "primary": ex.primary,
        "preparation": list(ex.preparation),
        "limitations": list(ex.limitations),
        "merge_sides": ex.merge_sides,
        "lead_leg": ex.side_filter is not None,
        "phases": {p.value: phase_label(p, ex.id) for p in PhaseName},
    }


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)
    elif isinstance(value, str) and any("а" <= c.lower() <= "я" or c in "ёЁ" for c in value):
        yield value


def catalog() -> dict[str, Any]:
    data: dict[str, Any] = {
        "version": __version__,
        "config_version": CONFIG_VERSION,
        "exercises": [_exercise(e) for e in EXERCISES.values()],
        "templates": {
            c: {"category": m.category.value, "title": m.title, "text": m.text, "priority": m.priority}
            for c, m in TEMPLATES.items()
        },
        "status_codes": {k.value: v for k, v in STATUS_CODES.items()},
        "labels": {
            "status": {s.value: s.label for s in ObservationStatus},
            "view": {v.value: v.label for v in ViewAngle},
            "side": {s.value: s.label for s in Side},
            "rep": {s.value: s.label for s in RepStatus},
            "origin": {o.value: o.label for o in DataOrigin},
            "landmark": {str(int(k)): v for k, v in LANDMARK_LABELS.items()},
            "measure": {s.name: s.label for s in SIDE_SPECS} | _GLOBAL_LABELS,
            "suffix": _SUFFIX_LABELS,
        },
        "plans": [
            {
                "id": p.id,
                "title": p.title,
                "description": p.description,
                "origin": p.origin.value,
                "exercises": [e.model_dump(mode="json") for e in p.exercises],
            }
            for p in BUILTIN_PLANS
        ],
        "models": {
            m: {k: getattr(MODELS[m], k) for k in ("id", "title", "version", "url", "sha256", "size")}
            for m in WEB_MODELS
        },
    }
    set_language("en")
    english = {s: tr(s) for s in sorted(set(_strings(data)))}
    set_language("ru")
    lost = [s for s, translated in english.items() if s == translated]
    if lost:
        raise SystemExit("нет перевода: " + "; ".join(lost))
    return data | {"en": english, "icons": PATHS, "logo": LOGO}


def demo() -> dict[str, Any]:
    """Идеальные движения без шума, 15 кадров в секунду; промежуточные кадры веб-версия достраивает."""
    moves = {}
    for ex in EXERCISES:
        sc = SCENARIOS["plank.hold" if ex == "plank" else f"{ex}.normal"]
        frames = []
        for i in range(int(sc.duration * DEMO_FPS) + 1):
            pose = pose_at(sc, i / DEMO_FPS)
            frames.append([round(v * 10000) for p in DEMO_POINTS for v in pose[p]])
        moves[ex] = {"far": KINDS[ex].far_visibility, "expected": sc.expected.completed, "frames": frames}
    points = [int(p) for p in DEMO_POINTS]
    return {"fps": DEMO_FPS, "width": FRAME_W, "height": FRAME_H, "points": points, "moves": moves}


def _golden(poses: list[PoseFrame], exercise_id: str) -> dict[str, Any]:
    session = AnalysisSession(EXERCISES[exercise_id])
    status: Counter[str] = Counter()
    messages, trace = [], []
    for pose in poses:
        f = session.process(pose)
        status[f.quality.status.value] += 1
        messages += [[m.code, m.media_time, m.text, m.expected] for m in f.messages]
        trace.append(f.sample.get(session.definition.primary))
    session.finish()
    return {
        "exercise_id": exercise_id,
        "frames_usable": session.frames_usable,
        "duration": session.duration,
        "hold_seconds": session.engine.hold_seconds,
        "status": dict(status),
        "reps": [rep_to_record(r).model_dump(mode="json") for r in session.engine.reps],
        "events": [event_to_record(e).model_dump(mode="json") for e in session.engine.events],
        "messages": messages,
        "trace": trace,
    }


def _write_one(job: tuple[str, Path]) -> None:
    name, folder = job
    if name in SCENARIOS:
        exercise_id, poses = SCENARIOS[name].exercise_id, list(generate(SCENARIOS[name]))
    else:
        poses, meta = load_poses(REAL / f"{name}.json.gz")
        exercise_id = meta["exercise_id"] or "squat"
    data = json.loads(json.dumps(poses_to_dict(poses, exercise_id=exercise_id)))
    rounded = poses_from_dict(data)[0]  # те же округлённые координаты, что прочитает веб-версия
    payload = {"input": data, "expected": _golden(rounded, exercise_id)}
    (folder / f"{name}.json").write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")


def write_golden(folder: Path) -> int:
    folder.mkdir(parents=True, exist_ok=True)
    names = [*SCENARIOS, *(p.name.split(".")[0] for p in sorted(REAL.glob("*.json.gz")))]
    with ProcessPoolExecutor() as pool:
        list(pool.map(_write_one, [(n, folder) for n in names], chunksize=4))
    return len(names)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--golden", type=Path)
    args = parser.parse_args()
    if args.golden:
        print(f"Эталонов: {write_golden(args.golden)}")
        return 0
    files = {
        "catalog.json": json.dumps(catalog(), ensure_ascii=False, indent=1) + "\n",
        "demo.json": json.dumps(demo(), separators=(",", ":")) + "\n",
    }
    stale = [
        n for n, text in files.items() if not (OUT / n).exists() or (OUT / n).read_text(encoding="utf-8") != text
    ]
    if args.check:
        if stale:
            print("Устарели: " + ", ".join(stale) + ". Запустите python scripts/export_web.py", file=sys.stderr)
        return 1 if stale else 0
    OUT.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (OUT / name).write_text(text, encoding="utf-8")
    print(f"Записано в {OUT.relative_to(ROOT)}: {', '.join(files)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
