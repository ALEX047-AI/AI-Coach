"""Настоящий инференс настоящих моделей. Без файлов моделей тесты пропускаются, а не подменяются."""

import pytest

from ai_coach.application.analysis import analyze_source
from ai_coach.domain.landmarks import LM
from ai_coach.domain.models import ExperimentKind, ExperimentParameters, ModelConfiguration, ResearchExperiment
from ai_coach.exercises.library import get_exercise
from ai_coach.research.benchmark import benchmark_pipeline
from ai_coach.research.experiments import ExperimentRunner
from ai_coach.vision.detectors import create_detector, movenet_available
from ai_coach.vision.models import MODELS, ModelManager, ModelState
from ai_coach.vision.sources import VideoFileSource
from tests.conftest import DATASETS, models_dir

pytestmark = pytest.mark.real_model
CLIP = DATASETS / "media" / "squat_548443.mp4"


def manager(model_id):
    m = ModelManager(models_dir())
    if m.state(model_id) is not ModelState.READY:
        pytest.skip(f"модель {model_id} не загружена: ai-coach models download {model_id}")
    if MODELS[model_id].detector == "movenet" and not movenet_available():
        pytest.skip("не установлено дополнение movenet")
    return m


@pytest.mark.parametrize("model_id", ["pose_landmarker_lite", "pose_landmarker_full"])
def test_mediapipe_counts_squats_on_video(model_id):
    m = manager(model_id)
    with create_detector(m, ModelConfiguration(variant=model_id)) as d:
        r = analyze_source(VideoFileSource(CLIP), d, get_exercise("squat"))
    seen = sum(p.has_person for p in r.session.poses) / r.record.frames_total
    assert seen > 0.95 and len(r.inference_ms) == r.record.frames_total
    assert r.record.completed_reps in (2, 3)  # на 8,5 с видно два полных приседания, третье у края
    assert r.record.model_id == model_id and r.record.origin == "video"


def test_movenet_finds_person_with_17_points():
    m = manager("movenet_lightning")
    with create_detector(m, ModelConfiguration(detector="movenet", variant="movenet_lightning")) as d:
        r = analyze_source(VideoFileSource(CLIP), d, get_exercise("squat"), max_frames=60)
    points = set().union(*(p.landmarks for p in r.session.poses))
    assert len(points) == 17 and LM.LEFT_HEEL not in points
    assert sum(p.has_person for p in r.session.poses) >= 55


def test_model_comparison_experiment():
    m = manager("movenet_lightning")
    manager("pose_landmarker_lite")
    e = ExperimentRunner(m).run(
        ResearchExperiment(
            title="модели",
            kind=ExperimentKind.MODELS,
            parameters=ExperimentParameters(
                exercise_id="squat",
                source=str(CLIP),
                model_variant="pose_landmarker_lite",
                second_model_variant="movenet_lightning",
                max_frames=40,
            ),
        )
    )
    assert e.status == "done", e.error
    assert e.results["agreement"]["median"] < 0.25


def test_pipeline_benchmark_measures_real_inference():
    b = benchmark_pipeline(manager("pose_landmarker_lite"), CLIP, "pose_landmarker_lite", frames=20, warmup=3)
    assert b.metrics["inference_ms"].n == 20 and b.metrics["inference_ms"].median > 1
