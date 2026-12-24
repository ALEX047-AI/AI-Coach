"""Оценка пригодности наблюдения по объяснимым эвристикам.

Ракурс оценивается по отношению видимой ширины плеч к длине корпуса: анфас плечи широкие, в профиль
почти совпадают. Это приближение, а не измерение: наклон к камере и телосложение его смещают.
"""

from __future__ import annotations

import statistics
from collections import deque

from ai_coach.biomechanics import geometry as g
from ai_coach.biomechanics.timeseries import SlidingWindow
from ai_coach.domain.enums import ObservationStatus, ViewAngle
from ai_coach.domain.landmarks import LANDMARK_LABELS, LM
from ai_coach.domain.motion import MotionSample, ObservationQuality, PoseFrame
from ai_coach.exercises.definition import ExerciseDefinition, Requirement

SIDE_MAX_RATIO = 0.36
FRONT_MIN_RATIO = 0.52
FRAME_MARGIN = 0.02
LOST_AFTER_S = 0.4
FORGET_AFTER_S = 4.0
JITTER_LIMIT = 0.045
"""Предельная медиана рывка точек корпуса между кадрами (в долях длины корпуса)."""

_JITTER_POINTS = (LM.LEFT_SHOULDER, LM.RIGHT_SHOULDER, LM.LEFT_HIP, LM.RIGHT_HIP)


def classify_view(ratio: float | None) -> ViewAngle:
    if ratio is None:
        return ViewAngle.UNKNOWN
    if ratio <= SIDE_MAX_RATIO:
        return ViewAngle.SIDE
    if ratio >= FRONT_MIN_RATIO:
        return ViewAngle.FRONT
    return ViewAngle.OBLIQUE


def view_matches(view: ViewAngle, accepted: tuple[ViewAngle, ...]) -> bool:
    return view is ViewAngle.UNKNOWN or view in accepted or ViewAngle.ANY in accepted


class ObservationAssessor:
    """Состояние наблюдения с короткой памятью о предыдущих кадрах."""

    def __init__(self, definition: ExerciseDefinition | None = None, *, min_confidence: float = 0.5) -> None:
        self.requirement = definition.requirement if definition else Requirement(("shoulder", "hip"))
        self.views = definition.views if definition else (ViewAngle.ANY,)
        self.min_confidence = min_confidence
        self._ratio = SlidingWindow(1.5)
        self._recent: deque[tuple[float, dict[LM, g.Point], float]] = deque(maxlen=12)
        self._last_seen: float | None = None

    def reset(self) -> None:
        self._ratio.clear()
        self._recent.clear()
        self._last_seen = None

    def assess(self, frame: PoseFrame, sample: MotionSample) -> ObservationQuality:
        t = frame.media_time
        if self._last_seen is not None and t < self._last_seen:
            self.reset()
        if not frame.has_person:
            since = None if self._last_seen is None else t - self._last_seen
            self._recent.clear()
            lost = since is not None and since < FORGET_AFTER_S
            status = ObservationStatus.TRACKING_LOST if lost else ObservationStatus.NO_PERSON
            return ObservationQuality(status, 0.0, ViewAngle.UNKNOWN)
        self._last_seen = t

        view = self._view(t, sample)
        missing, outside, score = self._check_points(frame)
        if outside:
            names = ", ".join(LANDMARK_LABELS.get(p, p.name) for p in outside[:3])
            return ObservationQuality(ObservationStatus.OUT_OF_FRAME, score, view, names, tuple(outside))
        if missing:
            names = ", ".join(LANDMARK_LABELS.get(p, p.name) for p in missing[:3])
            return ObservationQuality(ObservationStatus.LOW_VISIBILITY, score, view, names, tuple(missing))
        if self._jitter(frame) > JITTER_LIMIT:
            return ObservationQuality(ObservationStatus.UNSTABLE, score * 0.5, view)
        if not view_matches(view, self.views):
            return ObservationQuality(ObservationStatus.BAD_VIEW, score * 0.5, view, view.label)
        return ObservationQuality(ObservationStatus.OK, score, view)

    def _view(self, t: float, sample: MotionSample) -> ViewAngle:
        self._ratio.push(t, sample.get("view_ratio"))
        values = self._ratio.values
        return classify_view(statistics.median(values) if len(values) >= 3 else None)

    def _check_points(self, frame: PoseFrame) -> tuple[list[LM], list[LM], float]:
        """Недостаточно видимые точки, точки вне кадра и худшая видимость лучшей стороны."""
        sides: list[tuple[list[LM], list[LM], float]] = []
        for side in ("LEFT", "RIGHT"):
            low: list[LM] = []
            out: list[LM] = []
            score = 1.0
            for joint in self.requirement.joints:
                point = LM[f"{side}_{joint.upper()}"]
                lm = frame.landmarks.get(point)
                if lm is None or not g.is_finite_point((lm.x, lm.y)):
                    low.append(point)
                    score = 0.0
                    continue
                score = min(score, lm.confidence)
                if not (-FRAME_MARGIN <= lm.x <= 1 + FRAME_MARGIN and -FRAME_MARGIN <= lm.y <= 1 + FRAME_MARGIN):
                    out.append(point)
                elif lm.confidence < self.min_confidence:
                    low.append(point)
            sides.append((low, out, score))
        if self.requirement.both:
            return sides[0][0] + sides[1][0], sides[0][1] + sides[1][1], min(sides[0][2], sides[1][2])
        return min(sides, key=lambda s: (len(s[0]) + len(s[1]), -s[2]))

    def _jitter(self, frame: PoseFrame) -> float:
        """Медиана второй разности точек корпуса: плавное движение даёт почти ноль, дрожание — нет."""
        pts = {
            p: g.to_isotropic(frame.landmarks[p].x, frame.landmarks[p].y, frame.aspect)
            for p in _JITTER_POINTS
            if p in frame.landmarks
        }
        torso = g.distance(
            g.midpoint(pts.get(LM.LEFT_SHOULDER), pts.get(LM.RIGHT_SHOULDER)),
            g.midpoint(pts.get(LM.LEFT_HIP), pts.get(LM.RIGHT_HIP)),
        )
        if torso is None or torso < 1e-6:
            return 0.0
        if self._recent and frame.media_time - self._recent[-1][0] > LOST_AFTER_S:
            self._recent.clear()
        self._recent.append((frame.media_time, pts, torso))
        if len(self._recent) < 8:
            return 0.0
        rows = list(self._recent)
        jerks: list[float] = []
        for (_, a, _), (_, b, _), (_, c, size) in zip(rows, rows[1:], rows[2:], strict=False):
            for p in a.keys() & b.keys() & c.keys():
                ddx = c[p][0] - 2 * b[p][0] + a[p][0]
                ddy = c[p][1] - 2 * b[p][1] + a[p][1]
                jerks.append((ddx * ddx + ddy * ddy) ** 0.5 / size)
        return statistics.median(jerks) if jerks else 0.0
