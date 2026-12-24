"""Пересборка записей поз по видео DVIDS: видео → детектор → datasets/real_poses.

Видео в репозитории не хранятся, их нужно скачать со страниц, указанных в datasets/README.md.
Запуск: python scripts/build_real_dataset.py ПАПКА_С_ВИДЕО [--model pose_landmarker_lite] [--output ПАПКА]
"""

from __future__ import annotations

import argparse
from pathlib import Path

from ai_coach.app.container import Services
from ai_coach.domain.models import ModelConfiguration
from ai_coach.vision.detectors import create_detector
from ai_coach.vision.pose_io import save_poses
from ai_coach.vision.sources import VideoFileSource

CLIPS = {
    "548443": ("squat", "Body Weight Squat"),
    "548426": ("squat", "Barbell Back Squat"),
    "548433": ("squat", "Barbell Front Squat"),
    "548437": ("torso_bend", "Barbell Romanian Deadlift"),
    "548441": ("lunge", "Barbell Split Squat"),
    "548450": ("lunge", "Dumbbell Split Squat"),
    "283728": ("push_up", "Push Up Demonstration"),
    "558574": ("knee_raise", "High Knees"),
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("videos", type=Path)
    parser.add_argument("--model", default="pose_landmarker_lite")
    parser.add_argument("--output", type=Path, default=Path(__file__).parents[1] / "datasets" / "real_poses")
    parser.add_argument("--only", choices=sorted(CLIPS), action="append")
    args = parser.parse_args()
    services = Services.create()
    kind = "movenet" if services.models.spec(args.model).detector == "movenet" else "mediapipe"
    for clip in args.only or CLIPS:
        exercise, title = CLIPS[clip]
        config = ModelConfiguration.model_validate({"detector": kind, "variant": args.model})
        detector = create_detector(services.models, config)
        source = VideoFileSource(args.videos / f"{clip}.mp4")
        source.open()
        try:
            poses = [detector.detect(frame) for frame in source]
        finally:
            source.close()
            detector.close()
        label = f"DVIDS {clip} {title} ({args.model})"
        path = save_poses(args.output / f"dvids_{clip}.json.gz", poses, label=label, exercise_id=exercise)
        print(f"{path}: {len(poses)} кадров", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
