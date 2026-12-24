"""Трёхмерная фигура для веб-версии: сетка MakeHuman (CC0), мышечные области и веса костей.

python scripts/build_body.py ПАПКА_С_ФАЙЛАМИ_MAKEHUMAN

Нужны base.obj, default.mhskel, default_weights.mhw и цели
caucasian-male-young, universal-male-young-*muscle-averageweight
из каталога makehuman/data. Их авторы выпустили эти данные на условиях CC0 1.0. Код MakeHuman не используется.
Области мышц условные: они заданы простыми правилами по положению точки на теле и нужны для показа, а не для анатомии.
"""

from __future__ import annotations

import argparse
import json
import struct
from pathlib import Path

import numpy as np

WEB = Path(__file__).resolve().parents[1] / "web"
BONES = [
    "pelvis", "spine", "chest", "neck", "head",
    "upperarm_l", "forearm_l", "hand_l", "thigh_l", "shin_l", "foot_l",
    "upperarm_r", "forearm_r", "hand_r", "thigh_r", "shin_r", "foot_r",
]  # fmt: skip
# Начало и конец каждой кости по суставам MakeHuman.
ENDS = {
    "pelvis": ("spine05____head", "spine04____head"),
    "spine": ("spine04____head", "spine02____head"),
    "chest": ("spine02____head", "neck01____head"),
    "neck": ("neck01____head", "head____head"),
    "head": ("head____head", "head____tail"),
    "upperarm": ("upperarm01.{s}____head", "lowerarm01.{s}____head"),
    "forearm": ("lowerarm01.{s}____head", "wrist.{s}____head"),
    "hand": ("wrist.{s}____head", "finger3-1.{s}____tail"),
    "thigh": ("upperleg01.{s}____head", "lowerleg01.{s}____head"),
    "shin": ("lowerleg01.{s}____head", "foot.{s}____head"),
    "foot": ("foot.{s}____head", "toe1-1.{s}____head"),
}
REGIONS = [
    "skin", "chest", "delts", "biceps", "triceps", "forearms", "abs", "obliques", "traps", "lats", "lower_back",
    "glutes", "quads", "hamstrings", "adductors", "calves", "tibialis", "head", "hands", "feet",
]  # fmt: skip
SCALE = 16000  # точность сетки: 1/16 мм


def bones_of(name: str) -> dict[str, float]:
    side = "_l" if name.endswith(".L") else "_r"
    base = name.split(".")[0]
    if base in ("root", "pelvis", "spine05"):
        return {"pelvis": 1}
    if base in ("spine04", "spine03"):
        return {"spine": 1}
    if base in ("spine02", "spine01", "breast", "clavicle"):
        return {"chest": 1}
    if base == "shoulder01":
        return {"chest": 0.55, "upperarm" + side: 0.45}
    if base.startswith("neck"):
        return {"neck": 1}
    for key, bone in (("upperarm", "upperarm"), ("lowerarm", "forearm"), ("upperleg", "thigh"), ("lowerleg", "shin")):
        if base.startswith(key):
            return {bone + side: 1}
    if base.startswith(("wrist", "metacarpal", "finger")):
        return {"hand" + side: 1}
    if base.startswith(("foot", "toe")):
        return {"foot" + side: 1}
    return {"head": 1}


def load(folder: Path) -> tuple[np.ndarray, list[list[int]]]:
    points, faces, group = [], [], ""
    for line in (folder / "base.obj").read_text(encoding="utf-8").splitlines():
        kind, _, rest = line.partition(" ")
        if kind == "v":
            points.append([float(v) for v in rest.split()[:3]])
        elif kind == "g":
            group = rest.strip()
        elif kind == "f" and group in ("body", "helper-l-eye", "helper-r-eye"):
            faces.append([int(v.split("/")[0]) - 1 for v in rest.split()])
    return np.array(points), faces


def apply_target(points: np.ndarray, path: Path, amount: float) -> None:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line and line[0] != "#":
            i, x, y, z = line.split()
            points[int(i)] += amount * np.array([float(x), float(y), float(z)])


def neighbours(count: int, faces: list[list[int]]) -> tuple[np.ndarray, np.ndarray]:
    edges = {(f[i], f[(i + 1) % len(f)]) for f in faces for i in range(len(f))}
    pairs = np.array(sorted(edges | {(b, a) for a, b in edges}))
    return pairs[:, 0], pairs[:, 1]


def smooth(values: np.ndarray, a: np.ndarray, b: np.ndarray, times: int) -> np.ndarray:
    degree = np.bincount(a, minlength=len(values)).clip(1)[:, None]
    for _ in range(times):
        total = np.zeros_like(values)
        np.add.at(total, a, values[b])
        values = 0.4 * values + 0.6 * total / degree
    return values


def clip(polygon: np.ndarray, value: np.ndarray) -> np.ndarray:
    """Часть многоугольника, где value не меньше нуля."""
    out = []
    for i in range(len(polygon)):
        j = (i + 1) % len(polygon)
        if value[i] >= 0:
            out.append(polygon[i])
        if value[i] * value[j] < 0:
            k = value[i] / (value[i] - value[j])
            out.append(polygon[i] + k * (polygon[j] - polygon[i]))
    return np.array(out).reshape(-1, polygon.shape[1])


class Part:
    """Одна часть фигуры: совпадающие точки соседних треугольников хранятся один раз."""

    def __init__(self) -> None:
        self.vertices: list[np.ndarray] = []
        self.faces: list[tuple[int, int, int]] = []
        self.known: dict[tuple[int, ...], int] = {}

    def add(self, polygon: np.ndarray) -> None:
        ids = []
        for vertex in polygon:
            key = tuple(int(v) for v in np.round(vertex[:3] * SCALE))
            if key not in self.known:
                self.known[key] = len(self.vertices)
                self.vertices.append(vertex)
            if self.known[key] not in ids:
                ids.append(self.known[key])
        self.faces += [(ids[0], ids[i], ids[i + 1]) for i in range(1, len(ids) - 1)]


def region_of(p, n, bone: str, ends: dict, y: dict[str, float]) -> str:
    kind = bone.split("_")[0]
    x = abs(p[0])
    front = n[2]
    if kind in ("head", "hand", "foot"):
        return {"head": "head", "hand": "hands", "foot": "feet"}[kind]
    if kind == "neck":
        return "traps" if front < -0.1 else "skin"
    head, tail = ends[bone]
    axis = tail - head
    u = float((p - head) @ axis / (axis @ axis))
    around = p - head - u * axis
    around = around / (np.linalg.norm(around) + 1e-9)
    if kind == "upperarm":
        # В позе привязки рука отведена вниз и в сторону: бицепс смотрит вперёд и вверх, трицепс назад.
        return "delts" if u < 0.34 else "biceps" if around[2] > -0.05 else "triceps"
    if kind == "forearm":
        return "forearms" if u < 0.86 else "hands"
    if kind == "thigh":
        inner = -np.sign(p[0]) * around[0]
        if p[1] > y["crotch"] - 0.02 and around[2] < 0.15:
            return "glutes"
        if inner > 0.72 and u < 0.72:
            return "adductors"
        return "skin" if u > 0.93 else "quads" if around[2] > -0.12 else "hamstrings"
    if kind == "shin":
        if u > 0.9 or u < 0.07:
            return "skin"
        return "calves" if around[2] < 0.1 and u < 0.72 else "tibialis"
    if front > 0.0:
        if p[1] > y["chest_low"]:
            return "traps" if p[1] > y["clavicle"] else "chest"
        if p[1] < y["crotch"] + 0.05:
            return "skin"
        return "abs" if x < 0.075 else "obliques"
    if kind == "pelvis" and p[1] < y["waist"]:
        return "glutes"
    if p[1] > y["traps_low"] + 0.9 * x:
        return "traps"
    return "lower_back" if p[1] < y["back_low"] and x < 0.08 else "obliques" if p[1] < y["back_low"] else "lats"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    points, faces = load(folder)
    muscle = "universal-male-young-{}muscle-averageweight.target"
    apply_target(points, folder / "caucasian-male-young.target", 1)
    apply_target(points, folder / muscle.format("average"), 0.45)
    apply_target(points, folder / muscle.format("max"), 0.55)
    points /= 10

    rig = json.loads((folder / "default.mhskel").read_text(encoding="utf-8"))
    joint = {k: points[v].mean(axis=0) for k, v in rig["joints"].items()}
    ends = {}
    for bone in BONES:
        kind, _, side = bone.partition("_")
        a, b = (name.format(s=side.upper()) for name in ENDS[kind])
        ends[bone] = (joint[a], joint[b])

    weights = np.zeros((len(points), len(BONES)))
    for name, rows in json.loads((folder / "default_weights.mhw").read_text(encoding="utf-8"))["weights"].items():
        for bone, share in bones_of(name).items():
            index, value = np.array([r[0] for r in rows], int), np.array([r[1] for r in rows], float)
            np.add.at(weights[:, BONES.index(bone)], index, value * share)
    weights[weights.sum(axis=1) == 0, BONES.index("head")] = 1

    used = np.unique(np.concatenate([np.array(f) for f in faces]))
    remap = np.full(len(points), -1)
    remap[used] = np.arange(len(used))
    faces = [[int(remap[i]) for i in f] for f in faces]
    points, weights = points[used], weights[used]
    a, b = neighbours(len(points), faces)

    triangles = np.array([[f[0], f[i], f[i + 1]] for f in faces for i in range(1, len(f) - 1)])

    def normals() -> np.ndarray:
        p, q, r = (points[triangles[:, i]] for i in range(3))
        flat = np.cross(q - p, r - p)
        total = np.zeros_like(points)
        for i in range(3):
            np.add.at(total, triangles[:, i], flat)
        return total / (np.linalg.norm(total, axis=1, keepdims=True) + 1e-12)

    main_bone = weights.argmax(axis=1)
    # Манекен: мелкий рельеф корпуса сглажен, лицо, кисти и стопы оставлены.
    torso = np.isin(main_bone, [BONES.index(k) for k in ("pelvis", "spine", "chest")]) | np.isin(
        main_bone, [BONES.index(k) for k in ("thigh_l", "thigh_r")]
    )
    points[torso] = smooth(points, a, b, 3)[torso]
    weights = smooth(weights, a, b, 2)
    weights /= weights.sum(axis=1, keepdims=True)
    normal = normals()

    ground = points[:, 1].min()
    points[:, 1] -= ground
    ends = {k: (h - [0, ground, 0], t - [0, ground, 0]) for k, (h, t) in ends.items()}
    hip = ends["thigh_l"][0][1]
    shoulder = ends["upperarm_l"][0][1]
    span = shoulder - hip
    levels = {
        "crotch": hip - 0.06,
        "waist": hip + 0.22 * span, "chest_low": hip + 0.66 * span, "clavicle": shoulder + 0.045,
        "traps_low": hip + 0.62 * span, "back_low": hip + 0.42 * span,
    }  # fmt: skip

    marks = np.zeros((len(points), len(REGIONS)))
    for i, p in enumerate(points):
        marks[i, REGIONS.index(region_of(p, normal[i], BONES[main_bone[i]], ends, levels))] = 1
    shares = smooth(marks, a, b, 8)
    data = np.hstack([points, normal, weights])

    # Каждая область с каждой стороны — отдельная часть. Треугольник на границе разрезается по линии,
    # где доли областей равны, поэтому край части ровный и не повторяет зубцы сетки.
    parts: dict[tuple[int, int], Part] = {}
    middle_parts = [REGIONS.index(k) for k in ("head", "skin", "abs", "traps", "lower_back")]
    for corners in triangles:
        present = np.unique(shares[corners].argmax(axis=1))
        side = 1 if points[corners, 0].mean() > 0 else 2
        for r in present:
            polygon = np.hstack([data[corners], shares[corners][:, present]])
            own = data.shape[1] + int(np.searchsorted(present, r))
            for other in range(data.shape[1], polygon.shape[1]):
                if other != own:
                    polygon = clip(polygon, polygon[:, own] - polygon[:, other])
            if len(polygon) > 2:
                part = parts.setdefault((int(r), 0 if r in middle_parts else side), Part())
                part.add(polygon[:, : data.shape[1]])

    pieces, out_vertices, out_faces, out_piece = [], [], [], []
    for (r, where), part in sorted(parts.items()):
        if len(part.vertices) < 12:
            continue
        chosen = np.array(part.vertices)
        middle = chosen[:, :3].mean(axis=0)
        bone = BONES[int(chosen[:, 6:].sum(axis=0).argmax())]
        h, t = ends[bone]
        u = np.clip((middle - h) @ (t - h) / ((t - h) @ (t - h)), 0, 1)
        away = middle - (h + u * (t - h))
        away[1] *= 0.3
        away = away / (np.linalg.norm(away) + 1e-9)
        pieces.append({"region": REGIONS[r], "side": ("", "l", "r")[where], "bone": bone,
                       "away": [round(float(v), 3) for v in away],
                       "centre": [round(float(v), 4) for v in middle]})  # fmt: skip
        out_faces.append(np.array(part.faces) + sum(map(len, out_vertices)))
        out_vertices.append(chosen)
        out_piece.append(np.full(len(chosen), len(pieces) - 1))
    order = np.concatenate(out_vertices)
    points, normal, weights = order[:, :3], order[:, 3:6], order[:, 6:]
    normal = normal / (np.linalg.norm(normal, axis=1, keepdims=True) + 1e-12)
    top = np.argsort(-weights, axis=1)[:, :4]
    share = np.take_along_axis(weights, top, axis=1)
    share = np.round(share / share.sum(axis=1, keepdims=True) * 255).astype(int)
    share[:, 0] += 255 - share.sum(axis=1)
    index = np.concatenate(out_faces)

    blob = b"".join([
        struct.pack("<4sII", b"BODY", len(order), len(index)),
        np.round(points * SCALE).astype("<i2").tobytes(),
        np.round(normal * 127).astype("i1").tobytes(),
        top.astype("u1").tobytes(),
        share.astype("u1").tobytes(),
        np.concatenate(out_piece).astype("u1").tobytes(),
    ])  # fmt: skip
    blob += b"\0" * (len(blob) % 2) + index.astype("<u2").tobytes()
    (WEB / "public" / "body.bin").write_bytes(blob)
    table = {
        "scale": SCALE, "height": round(float(points[:, 1].max()), 4),
        "bones": {k: [[round(float(v), 4) for v in e] for e in ends[k]] for k in BONES}, "pieces": pieces,
    }  # fmt: skip
    (WEB / "src" / "generated" / "body.json").write_text(json.dumps(table, ensure_ascii=False), encoding="utf-8")
    print(f"точек {len(order)}, треугольников {len(index)}, частей {len(pieces)}, {len(blob) // 1024} КБ")


if __name__ == "__main__":
    main()
