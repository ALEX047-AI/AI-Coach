"""Пороги, правила, сообщения и автоопределение."""

import itertools

import pytest

from ai_coach.application.session import AnalysisSession
from ai_coach.domain.enums import FeedbackCategory, ObservationStatus, ViewAngle
from ai_coach.domain.errors import ConfigurationError
from ai_coach.domain.models import ExerciseConfiguration
from ai_coach.domain.motion import ObservationQuality, TechniqueEvent
from ai_coach.exercises.autodetect import ExerciseClassifier
from ai_coach.exercises.library import EXERCISES, get_exercise
from ai_coach.feedback.catalog import STATUS_CODES, TEMPLATES
from ai_coach.feedback.engine import FeedbackEngine
from ai_coach.synthetic.scenarios import generate, get_scenario
from tests.conftest import analyzed


def config(ex, **overrides):
    return get_exercise(ex).resolve(ExerciseConfiguration(exercise_id=ex, overrides=overrides))


def test_changed_threshold_changes_result():
    squat = get_exercise("squat")
    names = {p.name for p in squat.parameters}
    assert "count" in names
    strict = AnalysisSession(squat, config("squat", count=75, peak_exit=82))
    for p in generate(get_scenario("squat.normal")):
        strict.process(p)
    strict.finish()
    assert strict.engine.completed == 0 and strict.engine.incomplete == 5
    assert strict.engine.config.hash != analyzed("squat.normal").engine.config.hash


@pytest.mark.parametrize("bad", [{"count": 9999}, {"unknown": 1}, {"count": float("nan")}, {"count": 155}])
def test_bad_threshold_is_rejected(bad):
    with pytest.raises(ConfigurationError):
        AnalysisSession(get_exercise("squat"), config("squat", **bad))


def test_config_of_another_exercise_is_rejected():
    with pytest.raises(ConfigurationError):
        get_exercise("squat").resolve(ExerciseConfiguration(exercise_id="plank"))


def test_every_event_has_text_and_every_rule_has_template():
    for ex in EXERCISES.values():
        for rule in ex.rules:
            assert rule.code in TEMPLATES
    for status in ObservationStatus:
        if status is not ObservationStatus.OK:
            assert STATUS_CODES[status] in TEMPLATES
    forbidden = ("травм", "опасн", "вредн", "диагноз", "лечен")
    for t in TEMPLATES.values():
        assert t.title and t.text
        assert not any(w in t.text.lower() for w in forbidden), t.code


def event(code="SQUAT_DEPTH_LOW", t=0.0):
    code = (
        code
        if code in TEMPLATES
        else next(c for c, x in TEMPLATES.items() if x.category is FeedbackCategory.DEVIATION)
    )
    return TechniqueEvent(code, FeedbackCategory.DEVIATION, t, "squat")


def test_messages_do_not_flood():
    f = FeedbackEngine("squat", min_interval_s=4, repeat_s=12)
    shown = [m for i in range(600) for m in f.process(i / 10, [event(t=i / 10)])]
    assert 4 <= len(shown) <= 6
    assert all(b.media_time - a.media_time >= 11.9 for a, b in itertools.pairwise(shown))


def test_stale_message_is_dropped():
    f = FeedbackEngine("squat", min_interval_s=1)
    codes = [c for c, x in TEMPLATES.items() if x.category is FeedbackCategory.DEVIATION][:2]
    assert len(f.process(0, [event(codes[0]), event(codes[1])])) == 1
    assert f.process(20, []) == []


def test_observation_message_waits_and_is_said_once():
    f = FeedbackEngine("squat")
    bad = ObservationQuality(ObservationStatus.LOW_VISIBILITY, 0.1, ViewAngle.UNKNOWN, "левое колено")
    out = [(i / 10, m) for i in range(50) for m in f.process(i / 10, [], bad)]
    assert len(out) == 1
    assert out[0][0] >= 1.0 and "левое колено" in out[0][1].text


@pytest.mark.parametrize("ex", list(EXERCISES))
def test_autodetect_suggests_right_exercise(ex):
    c = ExerciseClassifier()
    for f in analyzed("plank.hold" if ex == "plank" else f"{ex}.normal").samples:
        c.push(f)
    r = c.result()
    assert r.candidates[0].exercise_id == ex
    assert r.best in (ex, None)


def test_autodetect_admits_uncertainty():
    c = ExerciseClassifier()
    assert c.result().best is None and c.result().reason
    for s in analyzed("squat.still").samples:
        c.push(s)
    assert c.result().best is None


def test_long_session_does_not_grow_without_limit():
    """Минута живого подхода занимала около 38 МБ. Сверх предела ряд отбрасывается, счёт продолжается."""
    from ai_coach.application.session import AnalysisOptions, AnalysisSession
    from ai_coach.synthetic.scenarios import generate

    poses = list(generate(get_scenario("squat.normal")))
    s = AnalysisSession(get_exercise("squat"), options=AnalysisOptions(keep_samples=False, max_series_frames=100))
    for i, p in enumerate(poses):
        s.process(p)
        assert len(s.poses) == (i + 1 if i < 100 else 0)
    assert s.engine.completed == 5 and s.samples == [] and s.raw_poses == []
