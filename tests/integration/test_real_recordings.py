"""Счёт на записях поз, полученных MediaPipe Lite из видео реальных людей (datasets/).

Разметка сделана языковой моделью по раскадровке и человеком не проверена, поэтому это регрессионная
проверка: зафиксированный результат не должен ухудшаться. Она не заменяет экспертную оценку.
"""

import json

import pytest

from ai_coach.domain.models import ExperimentKind, ExperimentParameters, ResearchExperiment
from tests.conftest import DATASETS

RECORDS = sorted((DATASETS / "annotations").glob("dvids_*.json"))


@pytest.mark.parametrize("annotation", RECORDS, ids=lambda p: p.stem)
def test_count_inside_exercise_window(services, annotation):
    exercise = json.loads(annotation.read_text(encoding="utf-8"))["annotation"]["exercise_id"]
    e = services.experiments.run(
        ResearchExperiment(
            title="регрессия",
            kind=ExperimentKind.COUNTING,
            parameters=ExperimentParameters(
                exercise_id=exercise,
                source=str(DATASETS / "real_poses" / f"{annotation.stem}.json.gz"),
                ground_truth_path=str(annotation),
                exercise_window=True,
            ),
        )
    )
    assert e.status == "done", e.error
    m = e.results["quality"]["intervals"]
    assert m["false_positives"] == 0
    assert m["false_negatives"] <= (1 if annotation.stem == "dvids_548433" else 0)


def test_dataset_is_present():
    assert len(RECORDS) == 7
