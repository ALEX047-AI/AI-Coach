"""Research Lab: воспроизводимые эксперименты на общем аналитическом ядре."""

from __future__ import annotations

import statistics
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ai_coach.application.analysis import AnalysisResult, analyze_source
from ai_coach.application.session import AnalysisOptions
from ai_coach.biomechanics import geometry as g
from ai_coach.biomechanics.filters import resolve_filter_params
from ai_coach.domain.enums import DataOrigin, FilterKind
from ai_coach.domain.errors import AICoachError, ConfigurationError, OperationCancelled
from ai_coach.domain.landmarks import LM
from ai_coach.domain.models import (
    ExerciseConfiguration,
    ExperimentKind,
    GroundTruthAnnotation,
    ModelConfiguration,
    ResearchExperiment,
    utc_now,
)
from ai_coach.domain.motion import PoseFrame
from ai_coach.exercises.library import get_exercise
from ai_coach.infrastructure.fileio import read_json, sha256_file
from ai_coach.research.environment import environment
from ai_coach.research.metrics import (
    estimate_lag,
    evaluate_counting,
    evaluate_events,
    evaluate_measurements,
    roughness,
    series,
    summarize,
)
from ai_coach.synthetic.scenarios import get_scenario, ground_truth
from ai_coach.vision.detectors import PoseDetector, SyntheticPoseDetector, create_detector
from ai_coach.vision.models import ModelManager
from ai_coach.vision.pose_io import load_poses
from ai_coach.vision.sources import (
    IMAGE_SUFFIXES,
    FrameSource,
    ImageSource,
    ReplaySource,
    SyntheticPoseSource,
    VideoFileSource,
)

Progress = Callable[[str, float | None], None]
Cancelled = Callable[[], bool]
SYNTHETIC_PREFIX = "synthetic:"

COMMON_POINTS = (
    LM.LEFT_SHOULDER,
    LM.RIGHT_SHOULDER,
    LM.LEFT_ELBOW,
    LM.RIGHT_ELBOW,
    LM.LEFT_WRIST,
    LM.RIGHT_WRIST,
    LM.LEFT_HIP,
    LM.RIGHT_HIP,
    LM.LEFT_KNEE,
    LM.RIGHT_KNEE,
    LM.LEFT_ANKLE,
    LM.RIGHT_ANKLE,
)
"""Точки, которые есть и в BlazePose, и в COCO. Лицо не сравнивается: определения точек различаются."""


def parse_annotation(data: Any) -> GroundTruthAnnotation:
    """Проверка импортируемой разметки."""
    if isinstance(data, dict) and data.get("schema") == "ai-coach/ground-truth":
        data = data.get("annotation")
    try:
        return GroundTruthAnnotation.model_validate(data)
    except ValueError as exc:
        raise ConfigurationError(
            f"разметка: {exc}",
            user_message="Файл разметки не прошёл проверку.",
            action="Формат описан в docs/RESEARCH_METHODOLOGY.md.",
        ) from exc


def annotation_to_dict(a: GroundTruthAnnotation) -> dict[str, Any]:
    return {"schema": "ai-coach/ground-truth", "annotation": a.model_dump(mode="json")}


@dataclass(frozen=True, slots=True)
class _Input:
    input_id: str
    label: str
    origin: DataOrigin
    make: Callable[[], FrameSource]
    embedded_pose: bool


class ExperimentRunner:
    def __init__(self, models: ModelManager) -> None:
        self.models = models

    def run(
        self,
        experiment: ResearchExperiment,
        *,
        progress: Progress | None = None,
        cancelled: Cancelled | None = None,
    ) -> ResearchExperiment:
        """Возвращает эксперимент с результатом. Ошибка записывается в него же и не теряется."""
        e = experiment.model_copy(deep=True)
        report = progress or (lambda _text, _part: None)
        stop = cancelled or (lambda: False)
        e.status, e.error, e.results = "running", "", {}
        e.environment = environment()
        try:
            source = self._input(e.parameters.source)
            e.input_id = source.input_id
            handler = {
                ExperimentKind.COUNTING: self._counting,
                ExperimentKind.FILTERS: self._filters,
                ExperimentKind.MODELS: self._models,
            }[e.kind]
            e.results = handler(e, source, report, stop)
            e.limitations = self._limitations(e, source)
            e.status = "done"
        except OperationCancelled:
            e.status = "cancelled"
        except AICoachError as exc:
            e.status, e.error = "failed", f"{exc.code}: {exc.user_message}"
        e.finished_at = utc_now()
        return e

    # --- Вход ---
    def _input(self, spec: str) -> _Input:
        if spec.startswith(SYNTHETIC_PREFIX):
            sc = get_scenario(spec.removeprefix(SYNTHETIC_PREFIX))
            return _Input(
                f"synthetic:{sc.id}@{sc.generator_version}#{sc.seed}",
                sc.title,
                DataOrigin.SYNTHETIC,
                lambda: SyntheticPoseSource(sc, render=False),
                True,
            )
        path = Path(spec)
        if path.name.lower().endswith((".json", ".json.gz")):
            poses, meta = load_poses(path)
            return _Input(
                f"sha256:{sha256_file(path)}",
                meta["label"] or path.name,
                DataOrigin.REPLAY,
                lambda: ReplaySource(poses, path.name, render=False),
                True,
            )
        if path.suffix.lower() in IMAGE_SUFFIXES:
            image = ImageSource(path)
            return _Input(f"sha256:{sha256_file(path)}", path.name, DataOrigin.VIDEO, lambda: image, False)
        video = VideoFileSource(path)
        return _Input(f"sha256:{sha256_file(path)}", path.name, DataOrigin.VIDEO, lambda: video, False)

    def _detector(self, source: _Input, variant: str) -> PoseDetector:
        if source.embedded_pose:
            return SyntheticPoseDetector()
        if not variant:
            raise ConfigurationError("не выбрана модель", user_message="Для видео выберите модель распознавания.")
        spec = self.models.spec(variant)
        kind = "movenet" if spec.detector == "movenet" else "mediapipe"
        return create_detector(self.models, ModelConfiguration(detector=kind, variant=variant))  # type: ignore[arg-type]

    def _truth(self, e: ResearchExperiment) -> GroundTruthAnnotation | None:
        p = e.parameters
        if p.ground_truth_path:
            truth = parse_annotation(read_json(Path(p.ground_truth_path), max_bytes=10_000_000))
            if truth.exercise_id != p.exercise_id:
                raise ConfigurationError(
                    "разметка для другого упражнения", user_message="Разметка сделана для другого упражнения."
                )
            return truth
        if p.source.startswith(SYNTHETIC_PREFIX):
            return ground_truth(get_scenario(p.source.removeprefix(SYNTHETIC_PREFIX)))
        return None

    def _window(self, e: ResearchExperiment) -> tuple[float, float] | None:
        if not e.parameters.exercise_window:
            return None
        truth = self._truth(e)
        marked = [i for i in truth.intervals if i.kind == "exercise"] if truth else []
        if not marked:
            raise ConfigurationError(
                "нет участка exercise", user_message="В разметке не указаны начало и конец упражнения."
            )
        return min(i.start for i in marked), max(i.end for i in marked)

    def _analyze(
        self,
        e: ResearchExperiment,
        source: _Input,
        kind: FilterKind,
        params: dict[str, float],
        report: Progress,
        stop: Cancelled,
        title: str,
    ) -> AnalysisResult:
        p = e.parameters
        definition = get_exercise(p.exercise_id)
        config = definition.resolve(
            ExerciseConfiguration(exercise_id=p.exercise_id, profile="research", overrides=p.config_overrides)
        )
        detector = self._detector(source, p.model_variant)
        try:
            return analyze_source(
                source.make(),
                detector,
                definition,
                config=config,
                options=AnalysisOptions(
                    filter_kind=kind, filter_params=params, min_landmark_confidence=p.min_landmark_confidence
                ),
                progress=lambda n, total: report(title, n / total if total else None),
                cancelled=stop,
                max_frames=p.max_frames,
                time_range=self._window(e),
            )
        finally:
            detector.close()

    # --- Виды экспериментов ---
    @staticmethod
    def _summary(result: AnalysisResult) -> dict[str, Any]:
        r = result.record
        return {
            "completed": r.completed_reps,
            "incomplete": r.incomplete_reps,
            "interrupted": sum(x.status == "interrupted" for x in r.reps),
            "events": dict(Counter(x.code for x in r.events if x.category == "deviation")),
            "usable_share": r.usable_share,
            "frames": r.frames_total,
            "config_hash": r.config_hash,
        }

    def _counting(self, e: ResearchExperiment, source: _Input, report: Progress, stop: Cancelled) -> dict[str, Any]:
        p = e.parameters
        params = resolve_filter_params(p.filter_kind, p.filter_params)
        result = self._analyze(e, source, p.filter_kind, params, report, stop, "Анализ")
        done = [r for r in result.record.reps if r.status == "complete"]
        out = self._summary(result)
        out["filter"] = {"kind": p.filter_kind.value, "params": params}
        truth = self._truth(e)
        out["quality"] = evaluate_counting(
            len(done), [(r.started_at, r.ended_at) for r in done], truth, p.iou_threshold
        )
        if truth is not None:
            seen = [(x.code, x.media_time) for x in result.record.events if x.category == "deviation"]
            out["quality"]["events"] = evaluate_events(seen, truth)
            out["quality"]["measurements"] = evaluate_measurements(result.record.aggregates, truth)
        if result.inference_ms:
            out["inference_ms"] = summarize(result.inference_ms, "ms").model_dump()
        return out

    def _filters(self, e: ResearchExperiment, source: _Input, report: Progress, stop: Cancelled) -> dict[str, Any]:
        """Все фильтры на одних и тех же позах: детектор запускается один раз."""
        p = e.parameters
        raw = self._analyze(e, source, FilterKind.NONE, {}, report, stop, "Распознавание поз")
        poses = raw.session.poses
        replay = _Input(
            source.input_id, source.label, DataOrigin.REPLAY, lambda: ReplaySource(poses, render=False), True
        )
        primary = get_exercise(p.exercise_id).primary
        times, reference = series(raw.session.samples, primary)
        ref_note = "ряд без фильтра"
        if source.origin is DataOrigin.SYNTHETIC:
            clean = self._clean_reference(e)
            if clean is not None and len(clean) == len(reference):
                reference, ref_note = clean, "тот же сценарий без шума"
        base_amp = self._amplitude(raw)
        truth = self._truth(e)
        rows = []
        for kind in FilterKind:
            params = resolve_filter_params(kind, p.filter_params if kind is p.filter_kind else None)
            result = self._analyze(e, replay, kind, params, report, stop, f"Фильтр: {kind.label}")
            _, values = series(result.session.samples, primary)
            amp = self._amplitude(result)
            row = self._summary(result)
            row |= {
                "filter": kind.value,
                "params": params,
                "roughness": roughness(times, values),
                "lag_s": estimate_lag(times, values, reference),
                "mean_amplitude": amp,
                "amplitude_change": None if amp is None or base_amp is None else amp - base_amp,
            }
            if truth is not None and truth.repetition_count is not None:
                row["absolute_count_error"] = abs(row["completed"] - truth.repetition_count)
            rows.append(row)
        return {"measure": primary, "lag_reference": ref_note, "filters": rows}

    @staticmethod
    def _clean_reference(e: ResearchExperiment) -> list[float | None] | None:
        from dataclasses import replace

        sc = get_scenario(e.parameters.source.removeprefix(SYNTHETIC_PREFIX))
        definition = get_exercise(e.parameters.exercise_id)
        result = analyze_source(
            SyntheticPoseSource(replace(sc, noise=0.0), render=False),
            SyntheticPoseDetector(),
            definition,
            options=AnalysisOptions(filter_kind=FilterKind.NONE),
            max_frames=e.parameters.max_frames,
        )
        return series(result.session.samples, definition.primary)[1]

    @staticmethod
    def _amplitude(result: AnalysisResult) -> float | None:
        amps = [r.amplitude for r in result.record.reps if r.status == "complete" and r.amplitude is not None]
        return statistics.fmean(amps) if amps else None

    def _models(self, e: ResearchExperiment, source: _Input, report: Progress, stop: Cancelled) -> dict[str, Any]:
        p = e.parameters
        if source.embedded_pose:
            raise ConfigurationError(
                "сравнение моделей на готовых позах",
                user_message="Для сравнения моделей нужны изображения: выберите видеофайл или фотографию.",
                action="Синтетические позы не содержат изображения человека.",
            )
        variants = [p.model_variant, p.second_model_variant or ""]
        if not all(variants) or variants[0] == variants[1]:
            raise ConfigurationError("нужны две разные модели", user_message="Выберите две разные модели.")
        rows: dict[str, Any] = {}
        tracks: list[list[PoseFrame]] = []
        for variant in variants:
            detector = self._detector(source, variant)
            poses: list[PoseFrame] = []
            media = source.make()
            info = media.open()
            try:
                for n, frame in enumerate(media, 1):
                    if stop():
                        raise OperationCancelled("сравнение отменено")
                    if p.max_frames is not None and n > p.max_frames:
                        break
                    poses.append(detector.detect(frame))
                    if n % 5 == 0:
                        report(variant, n / info.frame_count if info.frame_count else None)
            finally:
                media.close()
                detector.close()
            tracks.append(poses)
            rows[variant] = self._model_row(poses)
        return {"models": rows, "agreement": self._agreement(tracks[0], tracks[1])}

    @staticmethod
    def _torso(pose: PoseFrame) -> float | None:
        def pt(p: LM) -> g.Point | None:
            lm = pose.landmarks.get(p)
            return None if lm is None else g.to_isotropic(lm.x, lm.y, pose.aspect)

        return g.distance(
            g.midpoint(pt(LM.LEFT_SHOULDER), pt(LM.RIGHT_SHOULDER)), g.midpoint(pt(LM.LEFT_HIP), pt(LM.RIGHT_HIP))
        )

    def _model_row(self, poses: list[PoseFrame]) -> dict[str, Any]:
        found = [p for p in poses if p.has_person]
        # Первые кадры включают прогрев модели и не входят в статистику времени.
        warm = poses[5:] if len(poses) > 20 else poses
        times = [p.inference_ms for p in warm if p.inference_ms is not None]
        visible = [
            sum(1 for k in COMMON_POINTS if k in p.landmarks and p.landmarks[k].confidence >= 0.5)
            / len(COMMON_POINTS)
            for p in found
        ]
        jerks: list[float] = []
        for a, b, c in zip(poses, poses[1:], poses[2:], strict=False):
            size = self._torso(b)
            if not size:
                continue
            for k in COMMON_POINTS:
                la, lb, lc = a.landmarks.get(k), b.landmarks.get(k), c.landmarks.get(k)
                if la is None or lb is None or lc is None:
                    continue
                dx = (lc.x - 2 * lb.x + la.x) * b.aspect
                dy = lc.y - 2 * lb.y + la.y
                jerks.append((dx * dx + dy * dy) ** 0.5 / size)
        return {
            "frames": len(poses),
            "detected_share": len(found) / len(poses) if poses else None,
            "visible_points_share": statistics.fmean(visible) if visible else None,
            "inference_ms": summarize(times, "ms").model_dump() if times else None,
            "inference_fps": 1000.0 / statistics.fmean(times) if times else None,
            "jitter_torso": statistics.median(jerks) if jerks else None,
        }

    def _agreement(self, first: list[PoseFrame], second: list[PoseFrame]) -> dict[str, Any]:
        per_point: dict[str, list[float]] = {}
        both = 0
        for a, b in zip(first, second, strict=False):
            size = self._torso(a)
            if not (a.has_person and b.has_person and size):
                continue
            both += 1
            for k in COMMON_POINTS:
                pa, pb = a.landmarks.get(k), b.landmarks.get(k)
                if pa is None or pb is None:
                    continue
                d = g.distance(g.to_isotropic(pa.x, pa.y, a.aspect), g.to_isotropic(pb.x, pb.y, b.aspect))
                if d is not None:
                    per_point.setdefault(k.name.lower(), []).append(d / size)
        flat = [v for vs in per_point.values() for v in vs]
        return {
            "frames_compared": both,
            "unit": "доля длины корпуса",
            "median": statistics.median(flat) if flat else None,
            "by_point": {k: statistics.median(v) for k, v in per_point.items()},
            "note": "Расхождение не показывает, какая модель ошибается: для этого нужна ручная разметка точек.",
        }

    @staticmethod
    def _limitations(e: ResearchExperiment, source: _Input) -> list[str]:
        out = []
        if source.origin is DataOrigin.SYNTHETIC:
            out.append("Вход синтетический: результат проверяет алгоритм, а не анализ реальных движений.")
        if e.kind is ExperimentKind.COUNTING and not e.results.get("quality", {}).get("available"):
            out.append("Эталонной разметки нет: точность подсчёта не оценена.")
        if e.kind is ExperimentKind.MODELS:
            out.append("Время инференса относится только к этому компьютеру.")
        if e.parameters.max_frames is not None:
            out.append(f"Обработано не более {e.parameters.max_frames} кадров.")
        return out
