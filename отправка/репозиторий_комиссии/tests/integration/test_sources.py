"""Источники кадров, модели, записи поз."""

import gzip
import itertools
import json
import os

import cv2
import httpx
import numpy as np
import pytest

from ai_coach.domain.errors import CameraError, ModelError, OperationCancelled, StorageError, VideoSourceError
from ai_coach.synthetic.scenarios import get_scenario
from ai_coach.vision import models as registry
from ai_coach.vision.models import ModelManager, ModelSpec, ModelState
from ai_coach.vision.pose_io import load_poses, pack_poses, poses_from_dict, poses_to_dict, save_poses, unpack_poses
from ai_coach.vision.sources import CameraSource, ImageSource, ReplaySource, SyntheticPoseSource, VideoFileSource
from tests.conftest import analyzed


@pytest.fixture
def video(tmp_path):
    path = tmp_path / "видео с пробелом.avi"
    w = cv2.VideoWriter(str(path), cv2.VideoWriter.fourcc(*"MJPG"), 25, (160, 120))
    for i in range(40):
        w.write(np.full((120, 160, 3), i * 6, np.uint8))
    w.release()
    return path


def test_video_is_read_completely_in_order(video):
    with VideoFileSource(video) as s:
        frames = list(s)
    assert len(frames) == 40 and [f.index for f in frames] == list(range(40))
    times = [f.media_time for f in frames]
    assert all(b > a for a, b in itertools.pairwise(times))
    assert times[-1] == pytest.approx(39 / 25, abs=0.05)


def test_video_seek(video):
    s = VideoFileSource(video)
    s.open()
    s.seek(20)
    f = s.read()
    assert f.index == 20 and f.image.mean() == pytest.approx(120, abs=6)
    s.close()
    with pytest.raises(VideoSourceError):
        s.read()


@pytest.mark.parametrize("name", ["нет.mp4", "файл.txt", "пустой.mp4", "мусор.mp4", "картинка.png"])
def test_bad_media(tmp_path, name):
    if name != "нет.mp4":
        (tmp_path / name).write_bytes(b"" if "пустой" in name else b"garbage" * 100)
    with pytest.raises(VideoSourceError) as e:
        (ImageSource if name.endswith("png") else VideoFileSource)(tmp_path / name).open()
    assert e.value.user_message


def test_image_with_cyrillic_path(tmp_path):
    path = tmp_path / "снимок.png"
    path.write_bytes(cv2.imencode(".png", np.zeros((30, 40, 3), np.uint8))[1].tobytes())
    with ImageSource(path) as s:
        assert len(list(s)) == 1


class FakeCapture:
    """Камера, которая отдаёт заданное число кадров и затем отключается."""

    frames = 5
    opened = True

    def __init__(self, *_a):
        self.left = type(self).frames

    def isOpened(self):
        return type(self).opened

    def set(self, *_a):
        return True

    def get(self, _p):
        return 30.0

    def read(self):
        self.left -= 1
        return (True, np.zeros((48, 64, 3), np.uint8)) if self.left >= 0 else (False, None)

    def release(self):
        pass


def test_camera_disconnect_and_reconnect(monkeypatch):
    monkeypatch.setattr("cv2.VideoCapture", FakeCapture)
    monkeypatch.setattr("time.sleep", lambda _s: None)
    cam = CameraSource(0, mirror=True)
    cam.open()
    got = [cam.read() for _ in range(4)]
    with pytest.raises(CameraError) as e:
        cam.read()
    assert "Переподключить" in e.value.action
    cam.open()  # повторное открытие
    assert cam.read().media_time > got[-1].media_time  # шкала времени продолжается
    cam.close()


def test_missing_camera(monkeypatch):
    monkeypatch.setattr("cv2.VideoCapture", type("Closed", (FakeCapture,), {"opened": False}))
    with pytest.raises(CameraError):
        CameraSource(3).open()
    assert CameraSource.discover() == []


def test_synthetic_loop_time_grows():
    s = SyntheticPoseSource(get_scenario("squat.single"), render=False, loops=2)
    with s:
        t = [f.media_time for f in s]
    assert all(b > a for a, b in itertools.pairwise(t))


# --- Записи поз ---
@pytest.mark.parametrize("name", ["a.json", "a.json.gz"])
def test_pose_file_round_trip(tmp_path, name):
    poses = analyzed("squat.single").raw_poses
    path = save_poses(tmp_path / name, poses, label="метка", exercise_id="squat")
    loaded, meta = load_poses(path)
    assert len(loaded) == len(poses) and meta["exercise_id"] == "squat"
    a, b = poses[10].landmarks, loaded[10].landmarks
    assert a.keys() == b.keys() and all(abs(a[k].x - b[k].x) < 1e-4 for k in a)
    assert len(list(ReplaySource(loaded, render=False).__enter__())) == len(poses)
    assert len(unpack_poses(pack_poses(poses))) == len(poses)


def damaged(change):
    data = poses_to_dict(analyzed("squat.single").raw_poses[:5])
    change(data)
    return data


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(schema="x"),
        lambda d: d.update(version=99),
        lambda d: d.update(frames=[]),
        lambda d: d.update(width=-1),
        lambda d: d["frames"][1].update(t=0),
        lambda d: d["frames"][1].update(t="nan"),
        lambda d: d["frames"][1]["p"].update({"99": [0, 0, 1]}),
        lambda d: d["frames"][1]["p"].update({"0": [0]}),
        lambda d: d["frames"][1]["p"].update({"0": [float("inf"), 0, 1]}),
    ],
)
def test_damaged_pose_file_is_rejected(change):
    with pytest.raises(VideoSourceError):
        poses_from_dict(damaged(change))


def test_compressed_bomb_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr("ai_coach.vision.pose_io.MAX_JSON_BYTES", 1000)
    path = tmp_path / "bomb.json.gz"
    path.write_bytes(gzip.compress(b" " * 1_000_000))
    with pytest.raises(StorageError):
        load_poses(path)
    path.write_bytes(b"not gzip")
    with pytest.raises(StorageError):
        load_poses(path)


# --- Менеджер моделей ---
BODY = b"model-bytes" * 1000


@pytest.fixture
def manager(tmp_path, monkeypatch):
    import hashlib

    spec = ModelSpec(
        "m",
        "Модель",
        "mediapipe",
        "1",
        "m.task",
        "https://x.test/m",
        hashlib.sha256(BODY).hexdigest(),
        len(BODY),
        "Apache-2.0",
        "https://x.test",
        33,
    )
    monkeypatch.setitem(registry.MODELS, "m", spec)

    def make(handler):
        return ModelManager(
            tmp_path / "models", client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler))
        )

    return make


def test_download_verifies_and_reports(manager):
    m = manager(lambda r: httpx.Response(200, content=BODY))
    seen = []
    assert m.state("m") is ModelState.MISSING
    m.download("m", progress=lambda a, b: seen.append((a, b)))
    assert m.state("m") is ModelState.READY and seen[-1] == (len(BODY), len(BODY))
    m.path("m").write_bytes(BODY[:-1] + b"!")
    later = m.path("m").stat().st_mtime + 1  # время файла в Windows меняется не чаще 64 раз в секунду
    os.utime(m.path("m"), (later, later))
    assert m.state("m") is ModelState.CORRUPTED
    with pytest.raises(ModelError) as e:
        m.require("m")
    assert e.value.code == "AIC-MDL-CORRUPT"
    m.remove("m")
    assert m.state("m") is ModelState.MISSING


@pytest.mark.parametrize(
    "handler",
    [
        lambda r: httpx.Response(200, content=b"x" * len(BODY)),
        lambda r: httpx.Response(200, content=BODY + b"extra"),
        lambda r: httpx.Response(404),
    ],
)
def test_wrong_download_leaves_no_files(manager, handler):
    m = manager(handler)
    with pytest.raises(ModelError):
        m.download("m")
    assert list(m.directory.iterdir()) == []


def test_cancelled_download_keeps_old_file(manager):
    m = manager(lambda r: httpx.Response(200, content=BODY))
    m.download("m")
    with pytest.raises(OperationCancelled):
        m.download("m", cancelled=lambda: True)
    assert m.state("m") is ModelState.READY and len(list(m.directory.iterdir())) == 1


def test_unknown_and_missing_model(manager):
    m = manager(lambda r: httpx.Response(200))
    for name in ("нет", "m"):
        with pytest.raises(ModelError):
            m.require(name)


def test_registry_uses_https_and_hashes():
    for s in registry.MODELS.values():
        assert s.url.startswith("https://") and len(s.sha256) == 64 and s.license
    assert json.dumps([s.id for s in registry.MODELS.values()])
