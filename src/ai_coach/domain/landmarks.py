"""Единый словарь ключевых точек.

За основу взят набор BlazePose (33 точки). Детекторы с другим набором (MoveNet, 17 точек COCO)
заполняют только общие точки; остальные отсутствуют и не заменяются нулями.
"""

from __future__ import annotations

from enum import IntEnum


class LM(IntEnum):
    NOSE = 0
    LEFT_EYE_INNER = 1
    LEFT_EYE = 2
    LEFT_EYE_OUTER = 3
    RIGHT_EYE_INNER = 4
    RIGHT_EYE = 5
    RIGHT_EYE_OUTER = 6
    LEFT_EAR = 7
    RIGHT_EAR = 8
    MOUTH_LEFT = 9
    MOUTH_RIGHT = 10
    LEFT_SHOULDER = 11
    RIGHT_SHOULDER = 12
    LEFT_ELBOW = 13
    RIGHT_ELBOW = 14
    LEFT_WRIST = 15
    RIGHT_WRIST = 16
    LEFT_PINKY = 17
    RIGHT_PINKY = 18
    LEFT_INDEX = 19
    RIGHT_INDEX = 20
    LEFT_THUMB = 21
    RIGHT_THUMB = 22
    LEFT_HIP = 23
    RIGHT_HIP = 24
    LEFT_KNEE = 25
    RIGHT_KNEE = 26
    LEFT_ANKLE = 27
    RIGHT_ANKLE = 28
    LEFT_HEEL = 29
    RIGHT_HEEL = 30
    LEFT_FOOT_INDEX = 31
    RIGHT_FOOT_INDEX = 32


# Порядок точек COCO, который возвращает MoveNet.
COCO17: tuple[LM, ...] = (
    LM.NOSE,
    LM.LEFT_EYE,
    LM.RIGHT_EYE,
    LM.LEFT_EAR,
    LM.RIGHT_EAR,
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

SKELETON_EDGES: tuple[tuple[LM, LM], ...] = (
    (LM.LEFT_SHOULDER, LM.RIGHT_SHOULDER),
    (LM.LEFT_HIP, LM.RIGHT_HIP),
    (LM.LEFT_SHOULDER, LM.LEFT_HIP),
    (LM.RIGHT_SHOULDER, LM.RIGHT_HIP),
    (LM.LEFT_SHOULDER, LM.LEFT_ELBOW),
    (LM.LEFT_ELBOW, LM.LEFT_WRIST),
    (LM.RIGHT_SHOULDER, LM.RIGHT_ELBOW),
    (LM.RIGHT_ELBOW, LM.RIGHT_WRIST),
    (LM.LEFT_HIP, LM.LEFT_KNEE),
    (LM.LEFT_KNEE, LM.LEFT_ANKLE),
    (LM.RIGHT_HIP, LM.RIGHT_KNEE),
    (LM.RIGHT_KNEE, LM.RIGHT_ANKLE),
    (LM.LEFT_ANKLE, LM.LEFT_HEEL),
    (LM.LEFT_HEEL, LM.LEFT_FOOT_INDEX),
    (LM.LEFT_ANKLE, LM.LEFT_FOOT_INDEX),
    (LM.RIGHT_ANKLE, LM.RIGHT_HEEL),
    (LM.RIGHT_HEEL, LM.RIGHT_FOOT_INDEX),
    (LM.RIGHT_ANKLE, LM.RIGHT_FOOT_INDEX),
    (LM.NOSE, LM.LEFT_EAR),
    (LM.NOSE, LM.RIGHT_EAR),
)

LANDMARK_LABELS: dict[LM, str] = {
    LM.NOSE: "нос",
    LM.LEFT_SHOULDER: "левое плечо",
    LM.RIGHT_SHOULDER: "правое плечо",
    LM.LEFT_ELBOW: "левый локоть",
    LM.RIGHT_ELBOW: "правый локоть",
    LM.LEFT_WRIST: "левое запястье",
    LM.RIGHT_WRIST: "правое запястье",
    LM.LEFT_HIP: "левое бедро",
    LM.RIGHT_HIP: "правое бедро",
    LM.LEFT_KNEE: "левое колено",
    LM.RIGHT_KNEE: "правое колено",
    LM.LEFT_ANKLE: "левый голеностоп",
    LM.RIGHT_ANKLE: "правый голеностоп",
    LM.LEFT_HEEL: "левая пятка",
    LM.RIGHT_HEEL: "правая пятка",
    LM.LEFT_FOOT_INDEX: "левый носок",
    LM.RIGHT_FOOT_INDEX: "правый носок",
}


def is_left(point: LM) -> bool:
    return point.name.startswith("LEFT") or point is LM.MOUTH_LEFT


def is_right(point: LM) -> bool:
    return point.name.startswith("RIGHT") or point is LM.MOUTH_RIGHT
