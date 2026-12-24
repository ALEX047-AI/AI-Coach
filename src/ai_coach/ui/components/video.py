"""Область видео с наложением скелета и схематичные иллюстрации упражнений."""

from __future__ import annotations

import math
from collections.abc import Collection

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QHideEvent, QImage, QPainter, QPaintEvent, QPen, QShowEvent
from PySide6.QtWidgets import QSizePolicy, QWidget

from ai_coach.biomechanics.measurements import measurement_unit
from ai_coach.domain.landmarks import LM, SKELETON_EDGES, is_left, is_right
from ai_coach.domain.motion import Image, MotionSample, PoseFrame
from ai_coach.feedback.engine import format_value
from ai_coach.synthetic.scenarios import FRAME_H, FRAME_W, SCENARIOS, frame_times, pose_at
from ai_coach.ui.i18n import tr
from ai_coach.ui.theme import font, px, tokens

_HIDDEN = {
    LM.LEFT_EYE_INNER,
    LM.LEFT_EYE,
    LM.LEFT_EYE_OUTER,
    LM.RIGHT_EYE_INNER,
    LM.RIGHT_EYE,
    LM.RIGHT_EYE_OUTER,
    LM.MOUTH_LEFT,
    LM.MOUTH_RIGHT,
}

_HEAD = (LM.NOSE, LM.LEFT_EAR, LM.RIGHT_EAR)
_FINGERS = (
    LM.LEFT_PINKY,
    LM.RIGHT_PINKY,
    LM.LEFT_INDEX,
    LM.RIGHT_INDEX,
    LM.LEFT_THUMB,
    LM.RIGHT_THUMB,
)
_UNDRAWN = {*_HIDDEN, *_HEAD, *_FINGERS}
"""Голова рисуется одним кольцом, пальцы не рисуются: в измерениях эти точки не участвуют."""

_ANCHORS = {
    "knee": (LM.LEFT_KNEE, LM.RIGHT_KNEE),
    "hip": (LM.LEFT_HIP, LM.RIGHT_HIP),
    "elbow": (LM.LEFT_ELBOW, LM.RIGHT_ELBOW),
    "upper_arm": (LM.LEFT_SHOULDER, LM.RIGHT_SHOULDER),
    "arm": (LM.LEFT_WRIST, LM.RIGHT_WRIST),
    "body_line": (LM.LEFT_HIP, LM.RIGHT_HIP),
    "hip_offset": (LM.LEFT_HIP, LM.RIGHT_HIP),
    "foot_pitch": (LM.LEFT_ANKLE, LM.RIGHT_ANKLE),
    "heel_lift": (LM.LEFT_ANKLE, LM.RIGHT_ANKLE),
    "knee_lift": (LM.LEFT_KNEE, LM.RIGHT_KNEE),
    "torso_inclination": (LM.LEFT_SHOULDER, LM.RIGHT_SHOULDER),
}


def to_qimage(image: Image) -> QImage:
    h, w = image.shape[:2]
    return QImage(image.data, w, h, int(image.strides[0]), QImage.Format.Format_BGR888).copy()


class VideoViewport(QWidget):
    """Кадр с сохранением пропорций. Стороны тела различаются цветом и штрихом линии."""

    def __init__(self) -> None:
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(px(240), px(180))
        self._image: QImage | None = None
        self._pose: PoseFrame | None = None
        self._sample: MotionSample | None = None
        self.show_skeleton = True
        self.show_points = True
        self.show_angles: Collection[str] = ()
        self.min_confidence = 0.5
        self.message = ""
        self.big_text = ""
        self.badge = ""
        self.setAccessibleName(tr("Видео"))

    def sizeHint(self) -> QSize:
        return QSize(px(800), px(450))

    def set_frame(
        self, image: Image | None, pose: PoseFrame | None = None, sample: MotionSample | None = None
    ) -> None:
        self._image = None if image is None else to_qimage(image)
        self._pose, self._sample = pose, sample
        self.update()

    def set_text(self, *, message: str | None = None, big: str | None = None, badge: str | None = None) -> None:
        if message is not None:
            self.message = message
        if big is not None:
            self.big_text = big
        if badge is not None:
            self.badge = badge
        self.update()

    def _target(self) -> QRectF:
        assert self._image is not None
        size = self._image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        return QRectF(
            (self.width() - size.width()) / 2, (self.height() - size.height()) / 2, size.width(), size.height()
        )

    def paintEvent(self, _e: QPaintEvent) -> None:
        t = tokens()
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.canvas))
        p.drawRoundedRect(self.rect(), px(12), px(12))
        if self._image is not None:
            target = self._target()
            p.drawImage(target, self._image)
            if self._pose is not None and self._pose.has_person:
                draw_pose(p, target, self._pose, self.min_confidence, self.show_skeleton, self.show_points)
                self._draw_angles(p, target)
        self._draw_texts(p)
        p.end()

    def _draw_angles(self, p: QPainter, target: QRectF) -> None:
        if self._sample is None or self._pose is None:
            return
        p.setFont(font(13))
        used: dict[LM, int] = {}
        for name in self.show_angles:
            m = self._sample.values.get(name)
            if m is None or m.value is None:
                continue
            base = next((b for b in _ANCHORS if name == b or name.startswith(b + "_")), None)
            if base is None:
                continue
            anchor = _ANCHORS[base][1 if name.endswith("_right") or m.side.value == "right" else 0]
            point = self._pose.landmarks.get(anchor)
            if point is None:
                continue
            text = format_value(m.value, measurement_unit(name)) if m.usable else "?"
            row = used.get(anchor, 0)
            used[anchor] = row + 1
            at = QPointF(target.x() + point.x * target.width() + px(12), target.y() + point.y * target.height())
            rect = QRectF(
                at.x(), at.y() - px(11) + row * px(24), p.fontMetrics().horizontalAdvance(text) + px(14), px(22)
            )
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(5, 8, 13, 215))
            p.drawRoundedRect(rect, px(6), px(6))
            p.setPen(QColor("#F1F5F9"))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_texts(self, p: QPainter) -> None:
        if self.big_text:
            p.setFont(font(96, QFont.Weight.Bold))
            r = QRectF(self.width() / 2 - px(90), self.height() / 2 - px(80), px(180), px(160))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(5, 8, 13, 205))
            p.drawRoundedRect(r, px(24), px(24))
            p.setPen(QColor("#F1F5F9"))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.big_text)
        for text, top in ((self.badge, True), (self.message, False)):
            if not text:
                continue
            p.setFont(font(13 if top else 16))
            width = min(p.fontMetrics().horizontalAdvance(text) + px(36), self.width() - px(24))
            flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
            text_h = p.fontMetrics().boundingRect(0, 0, width - px(28), 1000, flags, text).height()
            h = text_h + px(14)
            r = QRectF(px(12), px(12), width, h)
            if not top:
                r = QRectF((self.width() - width) / 2, self.height() - h - px(16), width, h)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(5, 8, 13, 225))
            p.drawRoundedRect(r, px(8), px(8))
            p.setPen(QColor("#F1F5F9"))
            p.drawText(r.adjusted(px(14), 0, -px(14), 0), flags, text)


def draw_pose(
    p: QPainter, target: QRectF, pose: PoseFrame, min_confidence: float, skeleton: bool, points: bool
) -> None:
    """Левая сторона — сплошная голубая линия, правая — штриховая жёлтая, середина — светлая."""
    scale = max(1.5, target.height() / 200)

    def at(k: LM) -> QPointF:
        lm = pose.landmarks[k]
        return QPointF(target.x() + lm.x * target.width(), target.y() + lm.y * target.height())

    def color(*keys: LM) -> QColor:
        if all(is_left(k) for k in keys):
            return QColor("#38BDF8")
        if all(is_right(k) for k in keys):
            return QColor("#FBBF24")
        return QColor("#F1F5F9")

    if skeleton:
        for a, b in SKELETON_EDGES:
            la, lb = pose.landmarks.get(a), pose.landmarks.get(b)
            if la is None or lb is None or a in _UNDRAWN or b in _UNDRAWN:
                continue
            c = color(a, b)
            if min(la.confidence, lb.confidence) < min_confidence:
                c.setAlpha(70)
            pen = QPen(c, scale, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            if is_right(a) and is_right(b):
                pen.setDashPattern([3.0, 2.0])
            p.setPen(pen)
            p.drawLine(at(a), at(b))
    head = [k for k in _HEAD if k in pose.landmarks and pose.landmarks[k].confidence >= min_confidence]
    shoulders = [k for k in (LM.LEFT_SHOULDER, LM.RIGHT_SHOULDER) if k in pose.landmarks]
    if head and len(shoulders) == 2:
        dots = [at(k) for k in head]
        cx, cy = sum(d.x() for d in dots) / len(dots), sum(d.y() for d in dots) / len(dots)
        neck = (at(shoulders[0]) + at(shoulders[1])) / 2
        radius = max(scale * 2, 0.45 * math.hypot(neck.x() - cx, neck.y() - cy))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#F1F5F9"), scale))
        p.drawEllipse(QPointF(cx, cy), radius, radius)
    if points:
        p.setPen(QPen(QColor("#05080D"), 1))
        for k, lm in pose.landmarks.items():
            if k in _UNDRAWN:
                continue
            c = color(k)
            if lm.confidence < min_confidence:
                c.setAlpha(90)
            p.setBrush(c)
            p.drawEllipse(at(k), scale * 1.25, scale * 1.25)


_LIMBS = (
    ("shoulder", "elbow"),
    ("elbow", "wrist"),
    ("shoulder", "hip"),
    ("hip", "knee"),
    ("knee", "ankle"),
    ("heel", "foot_index"),
    ("ankle", "heel"),
)


class ExerciseIllustration(QWidget):
    """Схематичная анимация упражнения из собственной кинематической модели приложения."""

    REACH = (0.62, 0.82)
    """Наименьший охват схемы в долях высоты кадра. Лежачие и стоячие фигуры получаются одного роста."""

    def __init__(self, exercise_id: str, *, animated: bool = False, height: int | None = 130) -> None:
        super().__init__()
        self.scenario = SCENARIOS["plank.hold" if exercise_id == "plank" else f"{exercise_id}.normal"]
        if height is None:
            self.setMinimumHeight(px(180))
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        else:
            self.setFixedHeight(px(height))
        self.setMinimumWidth(px(140))
        self.setAccessibleName(tr("Схема упражнения"))
        times = frame_times(self.scenario)
        poses = [self._figure(t) for t in times[:: max(1, len(times) // 60)]]
        self._bounds = self._box(poses)
        self._t = self._extreme(times)
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)
        self.animated = animated

    def _figure(self, t: float) -> dict[LM, tuple[float, float]]:
        """Поза в квадратных координатах: нормализованный x растянут по пропорциям кадра."""
        return {k: (x * FRAME_W / FRAME_H, y) for k, (x, y) in pose_at(self.scenario, t).items()}

    def _extreme(self, times: list[float]) -> float:
        """Момент первой крайней точки: по нему видно, что это за движение."""
        start = self._figure(times[0])
        half = times[: max(2, len(times) // 3)]

        def shift(t: float) -> float:
            pose = self._figure(t)
            return sum(math.dist(pose[k], start[k]) for k in start)

        return max(half, key=shift)

    @staticmethod
    def _box(poses: list[dict[LM, tuple[float, float]]]) -> QRectF:
        xs = [x for pose in poses for x, _ in pose.values()]
        ys = [y for pose in poses for _, y in pose.values()]
        return QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))

    def showEvent(self, e: QShowEvent) -> None:
        super().showEvent(e)
        if self.animated:
            self._timer.start()

    def hideEvent(self, e: QHideEvent) -> None:
        self._timer.stop()
        super().hideEvent(e)

    def _tick(self) -> None:
        self._t = (self._t + 0.04) % self.scenario.duration
        self.update()

    def paintEvent(self, _e: QPaintEvent) -> None:
        t = tokens()
        pose = self._figure(self._t)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pad = px(12)
        b = self._bounds
        k = min(
            (self.width() - 2 * pad) / max(b.width(), self.REACH[0]),
            (self.height() - 2 * pad) / max(b.height(), self.REACH[1]),
        )
        ox = (self.width() - b.width() * k) / 2 - b.x() * k
        oy = self.height() - pad - (b.y() + b.height()) * k

        def at(key: LM) -> QPointF:
            x, y = pose[key]
            return QPointF(ox + x * k, oy + y * k)

        ground = self.height() - pad + px(3)
        p.setPen(QPen(QColor(t.line), px(2)))
        p.drawLine(QPointF(pad, ground), QPointF(self.width() - pad, ground))
        width = max(px(4), 0.04 * k)
        for side, color in (("RIGHT", t.muted), ("LEFT", t.accent)):
            pen = QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            for a, c in _LIMBS:
                ka, kc = LM[f"{side}_{a.upper()}"], LM[f"{side}_{c.upper()}"]
                if ka in pose and kc in pose:
                    p.drawLine(at(ka), at(kc))
        p.setPen(QPen(QColor(t.accent), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(at(LM.LEFT_SHOULDER), at(LM.RIGHT_SHOULDER))
        p.drawLine(at(LM.LEFT_HIP), at(LM.RIGHT_HIP))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.text))
        radius = 0.055 * k
        ears = [at(k2) for k2 in (LM.LEFT_EAR, LM.RIGHT_EAR, LM.NOSE) if k2 in pose]
        if ears:
            center = QPointF(sum(e.x() for e in ears) / len(ears), sum(e.y() for e in ears) / len(ears))
            p.drawEllipse(center, radius, radius)
        p.end()
