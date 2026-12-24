"""Каждый синтетический сценарий каталога сверяется с эталоном, известным по построению.

Эти тесты проверяют алгоритм счёта и правил. Точности на людях они не показывают: для этого есть
``tests/integration/test_real_recordings.py`` и ``datasets/``.
"""

from collections import Counter
from dataclasses import replace

import pytest

from ai_coach.application.session import AnalysisSession
from ai_coach.domain.enums import FeedbackCategory, FilterKind, RepStatus
from ai_coach.domain.landmarks import LM
from ai_coach.exercises.library import EXERCISES, get_exercise
from ai_coach.synthetic.scenarios import SCENARIOS, generate, get_scenario, ground_truth, scenarios_for
from tests.conftest import analyzed


def outcome(session):
    n = Counter(r.status for r in session.engine.reps)
    codes = {e.code for e in session.engine.events if e.category is FeedbackCategory.DEVIATION}
    return n[RepStatus.COMPLETE], n[RepStatus.INCOMPLETE], n[RepStatus.INTERRUPTED], codes


def run(poses, exercise_id, **options):
    from ai_coach.application.session import AnalysisOptions

    s = AnalysisSession(get_exercise(exercise_id), options=AnalysisOptions(**options))
    for p in poses:
        s.process(p)
    s.finish()
    return s


@pytest.mark.parametrize("scenario_id", list(SCENARIOS))
def test_scenario_matches_reference(scenario_id):
    e = get_scenario(scenario_id).expected
    assert outcome(analyzed(scenario_id)) == (e.completed, e.incomplete, e.interrupted, set(e.events))


def test_catalog_covers_every_exercise():
    assert len(EXERCISES) == 12
    for ex in EXERCISES:
        own = scenarios_for(ex)
        assert len(own) >= 8, ex
        assert any(s.expected.completed for s in own)
        assert any(s.expected.events for s in own), f"{ex}: нет сценария с отклонением"
        assert any(s.noise > 0 for s in own), f"{ex}: нет сценария с шумом"
        assert any(s.lost or s.hidden or s.skip for s in own), f"{ex}: нет сценария с потерей наблюдения"


def test_generator_is_reproducible():
    sc = get_scenario("squat.noise")
    assert list(generate(sc)) == list(generate(sc))
    truth = ground_truth(sc)
    assert truth.repetition_count == sc.expected.completed


REPS = [f"{ex}.normal" for ex in EXERCISES if ex != "plank"]


@pytest.mark.parametrize("scenario_id", REPS)
def test_mirrored_person_gives_same_count(scenario_id):
    """Человек, повёрнутый в другую сторону, считается так же."""
    sc = get_scenario(scenario_id)
    swap = {p: LM[p.name.replace("LEFT", "#").replace("RIGHT", "LEFT").replace("#", "RIGHT")] for p in LM}

    def mirror(pose):
        return replace(pose, landmarks={swap[k]: replace(v, x=1 - v.x) for k, v in pose.landmarks.items()})

    s = run(map(mirror, generate(sc)), sc.exercise_id)
    assert outcome(s)[:3] == (sc.expected.completed, 0, 0)


@pytest.mark.parametrize("scenario_id", ["squat.normal", "lateral_raise.normal", "biceps_curl.normal"])
def test_distance_to_camera_does_not_change_result(scenario_id):
    sc = get_scenario(scenario_id)

    def smaller(pose):
        return replace(
            pose, landmarks={k: replace(v, x=0.3 + 0.5 * v.x, y=0.4 + 0.5 * v.y) for k, v in pose.landmarks.items()}
        )

    assert outcome(run(map(smaller, generate(sc)), sc.exercise_id)) == outcome(analyzed(scenario_id))


@pytest.mark.parametrize("scenario_id", REPS)
@pytest.mark.parametrize("kind", list(FilterKind))
def test_count_does_not_depend_on_filter(scenario_id, kind):
    sc = get_scenario(scenario_id)
    s = run(generate(sc), sc.exercise_id, filter_kind=kind, keep_samples=False, keep_poses=False)
    assert s.engine.completed == sc.expected.completed


@pytest.mark.parametrize("ex", list(EXERCISES))
def test_definition_is_complete(ex):
    d = get_exercise(ex)
    assert d.name and d.description and d.category and d.preparation and d.limitations and d.measurements
    cfg = d.resolve()
    assert cfg.hash == d.resolve().hash and len(cfg.values) == len(d.parameters)
    for p in d.parameters:
        assert p.minimum <= p.default <= p.maximum and p.label


@pytest.mark.parametrize("ex", list(EXERCISES))
def test_empty_and_broken_input_is_survived(ex):
    from ai_coach.domain.motion import Landmark, PoseFrame

    nan = Landmark(float("nan"), float("inf"), None, 1.0)
    frames = [
        PoseFrame(0.0, {}, 640, 480, "test"),
        PoseFrame(0.1, dict.fromkeys(LM, nan), 640, 480, "test"),
        PoseFrame(0.2, {p: Landmark(0.5, 0.5) for p in LM}, 640, 480, "test"),
        PoseFrame(0.2, {}, 640, 480, "test"),
        PoseFrame(0.1, {LM.NOSE: Landmark(0.5, 0.5)}, 640, 480, "test"),
    ]
    assert run(frames, ex).engine.completed == 0


def test_standing_person_is_not_counted_by_any_exercise():
    """Стоящий человек не даёт повторений ни в одном упражнении, кроме положений удержания."""
    poses = list(generate(get_scenario("squat.still")))
    for ex in EXERCISES:
        assert run(poses, ex, keep_samples=False, keep_poses=False).engine.completed == 0, ex


def test_wrong_exercise_movement_is_not_counted():
    curls = list(generate(get_scenario("biceps_curl.normal")))
    for ex in ("squat", "plank", "glute_bridge", "lunge", "calf_raise"):
        assert run(curls, ex, keep_samples=False, keep_poses=False).engine.completed == 0, ex
