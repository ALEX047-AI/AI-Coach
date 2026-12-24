"""Метрики качества на примерах, посчитанных вручную."""

import math

import pytest

from ai_coach.domain.models import GroundTruthAnnotation, GroundTruthInterval
from ai_coach.research import metrics as m


def truth(**kw):
    base = {"source_id": "x", "exercise_id": "squat", "annotator": "тест"}
    return GroundTruthAnnotation(**{**base, **kw})


def test_iou():
    assert m.iou((0, 2), (1, 3)) == pytest.approx(1 / 3)
    assert m.iou((0, 1), (2, 3)) == 0
    assert m.iou((1, 1), (1, 1)) == 0


def test_detection_metrics_by_hand():
    # Предсказано 3, размечено 4: два совпали, одно лишнее, два пропущены.
    predicted = [(0, 1), (2, 3), (10, 11)]
    reference = [(0.1, 1.1), (2, 3), (5, 6), (7, 8)]
    r = m.detection_metrics(predicted, reference, 0.5)
    assert (r.true_positives, r.false_positives, r.false_negatives) == (2, 1, 2)
    assert r.precision == pytest.approx(2 / 3)
    assert r.recall == pytest.approx(0.5)
    assert r.f1 == pytest.approx(4 / 7)
    assert r.miss_rate == pytest.approx(0.5)
    assert r.false_rate == pytest.approx(1 / 3)
    assert r.start_error_s == pytest.approx(0.05)


def test_one_prediction_matches_one_reference_only():
    r = m.detection_metrics([(0, 10)], [(0, 5), (5, 10)], 0.3)
    assert (r.true_positives, r.false_negatives) == (1, 1)


def test_undefined_ratios_are_none_not_zero():
    r = m.detection_metrics([], [], 0.5)
    assert r.precision is None and r.recall is None and r.f1 is None and r.start_error_s is None


def test_counting_without_reference_reports_unavailable():
    r = m.evaluate_counting(5, [], None, 0.3)
    assert r["available"] is False and "precision" not in str(r.keys())


def test_counting_with_count_only():
    r = m.evaluate_counting(4, [(0, 1)], truth(repetition_count=5), 0.3)
    assert r["absolute_count_error"] == 1 and "intervals" not in r and r["intervals_reason"]


def test_counting_uses_intervals_when_count_is_absent():
    marks = [GroundTruthInterval(kind="repetition", start=0, end=1)]
    r = m.evaluate_counting(1, [(0, 1)], truth(intervals=marks), 0.3)
    assert r["reference_count"] == 1 and r["intervals"]["f1"] == 1


def test_events():
    marks = [GroundTruthInterval(kind="event", label="A", start=1, end=2)]
    r = m.evaluate_events([("A", 1.5), ("A", 9.0), ("B", 1.5)], truth(intervals=marks))
    assert r["precision"] == pytest.approx(1 / 3) and r["recall"] == 1
    assert m.evaluate_events([], truth())["available"] is False


def test_summary_uses_nearest_rank_percentile():
    s = m.summarize([float(i) for i in range(1, 101)], "ms")
    assert (s.median, s.mean, s.p95, s.minimum, s.maximum, s.n) == (50.5, 50.5, 95, 1, 100, 100)
    with pytest.raises(ValueError):
        m.summarize([], "ms")


def test_mean_absolute_error():
    assert m.mean_absolute_error([1, -3]) == 2
    assert m.mean_absolute_error([]) is None


def test_roughness_is_zero_for_line():
    t = [i / 30 for i in range(30)]
    assert m.roughness(t, [2 * x for x in t]) == pytest.approx(0, abs=1e-9)
    assert m.roughness(t, [None] * 30) is None
    assert m.roughness(t, [(-1) ** i for i in range(30)]) == pytest.approx(4)


@pytest.mark.parametrize("lag", [0.0, 0.05, 0.1])
def test_lag_estimate_recovers_known_shift(lag):
    t = [i / 60 for i in range(300)]
    ref = [math.sin(2 * x) for x in t]
    shifted = [math.sin(2 * (x - lag)) for x in t]
    assert m.estimate_lag(t, shifted, ref) == pytest.approx(lag, abs=0.011)


def test_events_and_measurements_against_reference():
    from ai_coach.domain.models import GroundTruthAnnotation, GroundTruthInterval, MeasurementAggregate
    from ai_coach.research.metrics import evaluate_events, evaluate_measurements

    truth = GroundTruthAnnotation(
        source_id="x",
        exercise_id="squat",
        annotator="Тест",
        intervals=[
            GroundTruthInterval(start=1, end=2, kind="event", label="A"),
            GroundTruthInterval(start=5, end=6, kind="event", label="A"),
        ],
        reference_measurements={"knee.minimum": 80, "нет.mean": 1},
    )
    e = evaluate_events([("A", 1.5), ("A", 1.7), ("B", 5.5)], truth)
    assert (e["precision"], e["recall"]) == (1 / 3, 0.5)
    assert not evaluate_events([], truth.model_copy(update={"intervals": []}))["available"]
    agg = MeasurementAggregate(
        name="knee", unit="deg", minimum=83, maximum=170, mean=120, valid_samples=9, total_samples=9
    )
    m = evaluate_measurements([agg], truth)
    assert m["knee.minimum"]["absolute_error"] == 3
    assert m["нет.mean"]["absolute_error"] is None
