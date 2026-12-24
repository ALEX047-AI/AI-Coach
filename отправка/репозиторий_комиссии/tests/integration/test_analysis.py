"""Сквозной анализ, экспорт, сравнение повторений, эксперименты и CLI."""

import csv
import io
import json
from pathlib import Path

import pytest

from ai_coach import cli
from ai_coach.application.analysis import analyze_source
from ai_coach.application.comparison import compare_reps
from ai_coach.application.export import export_session
from ai_coach.domain.enums import FilterKind
from ai_coach.domain.errors import AnalysisError, OperationCancelled
from ai_coach.domain.models import ExperimentKind, ExperimentParameters, ResearchExperiment
from ai_coach.exercises.library import get_exercise
from ai_coach.research.experiments import annotation_to_dict
from ai_coach.synthetic.scenarios import get_scenario, ground_truth
from ai_coach.vision.detectors import SyntheticPoseDetector
from ai_coach.vision.pose_io import save_poses
from ai_coach.vision.sources import SyntheticPoseSource
from tests.conftest import analyzed


def analyze(sc="squat.normal", **kw):
    return analyze_source(
        SyntheticPoseSource(get_scenario(sc), render=False), SyntheticPoseDetector(), get_exercise("squat"), **kw
    )


def test_analysis_reports_progress_and_marks_origin():
    seen = []
    r = analyze(progress=lambda n, total: seen.append(n))
    assert r.record.completed_reps == 5 and r.record.origin == "synthetic" and seen
    assert r.record.video_path is None and r.record.config_hash and r.record.frames_usable > 0


def test_analysis_range_limit_cancel():
    assert analyze(max_frames=60).record.frames_total == 60
    part = analyze(time_range=(0.0, 5.0)).record
    assert 1 <= part.completed_reps < 5
    with pytest.raises(OperationCancelled):
        analyze(cancelled=lambda: True)
    with pytest.raises(AnalysisError):
        analyze(time_range=(900, 901))


def test_pause_is_not_counted_as_duration():
    """Дефект: пауза в живой тренировке увеличивала длительность подхода."""
    from dataclasses import replace

    from ai_coach.application.session import AnalysisSession

    poses = analyzed("squat.single").raw_poses
    s = AnalysisSession(get_exercise("squat"))
    for p in poses:
        s.process(p)
    before = s.duration
    s.process(replace(poses[-1], media_time=poses[-1].media_time + 60))
    assert s.duration == pytest.approx(before)


def test_comparison_of_equal_and_different_reps():
    s = analyzed("squat.normal")
    reps = s.to_record(origin="synthetic", detector="s", model_id="s", source_label="").reps
    same = compare_reps(s.samples, reps[0], reps[0], "knee")
    assert same.mean_difference == 0 and len(same.grid) == 101 and same.grid[50] == 0.5
    assert compare_reps(s.samples, reps[0], reps[1], "knee").mean_difference < 5
    broken = reps[0].model_copy(update={"peak_time": None})
    with pytest.raises(AnalysisError):
        compare_reps(s.samples, broken, reps[1], "knee")


# --- Экспорт ---
def test_export_formats(tmp_path, make_record):
    s = analyzed("squat.normal")
    r = make_record(source_label="<script>alert(1)</script>", notes="=1+1")
    data = json.loads(export_session(r, tmp_path / "a.json", "json").read_text(encoding="utf-8"))
    assert len(data["reps"] if "reps" in data else data["session"]["reps"]) == 5
    raw = export_session(r, tmp_path / "a.csv", "csv").read_text(encoding="utf-8")
    assert raw.startswith("\ufeff")
    rows = list(csv.reader(io.StringIO(raw[1:]), delimiter=";" if ";" in raw.splitlines()[0] else ","))
    assert len(rows) == 6 and len({len(x) for x in rows}) == 1
    series = export_session(r, tmp_path / "s.csv", "series", s.samples).read_text(encoding="utf-8")
    assert len(series.splitlines()) == len(s.samples) + 1
    page = export_session(r, tmp_path / "a.html", "html", s.samples).read_text(encoding="utf-8")
    assert "<script>alert" not in page and "<svg" in page and "не является медицинским" in page
    with pytest.raises(ValueError):
        export_session(r, tmp_path / "a.x", "xml")


def test_synthetic_report_is_marked(tmp_path, make_record):
    r = make_record(origin="synthetic")
    assert "Синтетические данные" in export_session(r, tmp_path / "a.html", "html").read_text(encoding="utf-8")


# --- Эксперименты ---
def experiment(kind, **p):
    base = {"exercise_id": "squat", "source": "synthetic:squat.noise"}
    return ResearchExperiment(title="t", kind=kind, parameters=ExperimentParameters(**{**base, **p}))


def test_counting_experiment(services):
    e = services.experiments.run(experiment(ExperimentKind.COUNTING))
    assert e.status == "done" and e.results["quality"]["intervals"]["f1"] == 1
    assert any("синтетич" in x.lower() for x in e.limitations) and e.environment["python"] and e.input_id
    services.repo.save_experiment(e)
    assert services.repo.experiments()[0].results == e.results


def test_experiment_is_reproducible(services):
    a, b = (services.experiments.run(experiment(ExperimentKind.FILTERS)) for _ in range(2))
    drop = {"elapsed_s", "analysis_ms"}

    def clean(x):
        if isinstance(x, dict):
            return {k: clean(v) for k, v in x.items() if k not in drop}
        return [clean(v) for v in x] if isinstance(x, list) else x

    assert clean(a.results) == clean(b.results)


def test_filter_experiment_measures_smoothing(services):
    rows = services.experiments.run(experiment(ExperimentKind.FILTERS)).results["filters"]
    by = {r["filter"]: r for r in rows}
    assert set(by) == {k.value for k in FilterKind}
    assert all(r["roughness"] < by["none"]["roughness"] for k, r in by.items() if k != "none")


@pytest.mark.parametrize(
    "p",
    [
        {"source": "synthetic:нет"},
        {"source": "нет.mp4"},
        {"exercise_id": "unknown"},
        {"config_overrides": {"count": 9999}},
        {"ground_truth_path": "нет.json"},
    ],
)
def test_failed_experiment_is_recorded(services, p):
    e = services.experiments.run(experiment(ExperimentKind.COUNTING, **p))
    assert e.status == "failed" and e.error and e.results == {}


def test_model_comparison_needs_images(services):
    e = services.experiments.run(
        experiment(
            ExperimentKind.MODELS, model_variant="pose_landmarker_lite", second_model_variant="movenet_lightning"
        )
    )
    assert e.status == "failed"


def test_experiment_cancel(services):
    assert services.experiments.run(experiment(ExperimentKind.COUNTING), cancelled=lambda: True).status == "cancelled"


def test_annotation_for_other_exercise_is_rejected(services, tmp_path):
    path = tmp_path / "gt.json"
    path.write_text(json.dumps(annotation_to_dict(ground_truth(get_scenario("lunge.normal")))), encoding="utf-8")
    e = services.experiments.run(experiment(ExperimentKind.COUNTING, ground_truth_path=str(path)))
    assert e.status == "failed" and "другого" in e.error


# --- CLI ---
@pytest.fixture
def run_cli(tmp_path, capsys):
    def run(*args):
        code = cli.main(["--data-dir", str(tmp_path / "cli"), *map(str, args)])
        out = capsys.readouterr()
        return code, out.out, out.err

    return run


def test_cli_demo_save_export(run_cli, tmp_path):
    code, out, _ = run_cli("demo", "squat.normal", "--json", "--save")
    assert code == 0 and json.loads(out)
    for fmt, name in (("json", "a.json"), ("csv", "a.csv"), ("series", "s.csv"), ("html", "a.html")):
        assert run_cli("export", "last", "--format", fmt, "-o", tmp_path / name)[0] == 0
        assert (tmp_path / name).stat().st_size > 100
    assert run_cli("export", "--all", "-o", tmp_path / "all.json")[0] == 0


def test_cli_lists(run_cli):
    assert len(json.loads(run_cli("exercises", "list", "--json")[1])) == 12
    assert run_cli("models", "list")[0] == 0
    assert "squat.normal" in run_cli("demo", "--list")[1]
    code, out, _ = run_cli("doctor", "--no-camera", "--json")
    assert code in (0, 3) and json.loads(out)["checks"]


def test_cli_analyze_pose(run_cli, tmp_path):
    path = save_poses(tmp_path / "p.json", analyzed("squat.normal").raw_poses, exercise_id="squat")
    code, out, _ = run_cli("analyze-pose", path, "--json", "--set", "count=110", "-o", tmp_path / "r.html")
    assert code == 0 and '"complete' in out and (tmp_path / "r.html").exists()


def test_cli_research_and_benchmark(run_cli, tmp_path):
    out = tmp_path / "e.json"
    assert run_cli("research", "run", "--source", "synthetic:squat.normal", "-e", "squat", "-o", out)[0] == 0
    assert json.loads(out.read_text(encoding="utf-8"))["status"] == "done"
    assert run_cli("benchmark", "--repeats", "1", "-o", tmp_path / "b.json")[0] == 0


@pytest.mark.parametrize(
    "args",
    [
        ("analyze-video", "нет.mp4", "-e", "squat"),
        ("analyze-pose", "нет.json", "-e", "squat"),
        ("demo", "нет"),
        ("export", "last", "-o", "x.json"),
        ("models", "download", "нет"),
    ],
)
def test_cli_errors_are_readable(run_cli, args):
    code, _, err = run_cli(*args)
    assert code != 0 and "Traceback" not in err and err.strip()


def test_cli_bad_usage(run_cli):
    assert run_cli()[0] == 2
    assert run_cli("demo", "squat.normal", "--output", "x.zip")[0] != 0
    with pytest.raises(SystemExit) as e:
        run_cli("analyze-video", "a.mp4", "-e", "нет")
    assert e.value.code == 2


def test_paths_agree(tmp_path, run_cli):
    """Ядро, анализ источника и командная строка дают один результат для одной записи."""
    from ai_coach.application.analysis import analyze_source
    from ai_coach.vision.detectors import SyntheticPoseDetector
    from ai_coach.vision.sources import ReplaySource

    direct = analyzed("lunge.normal")
    poses = direct.raw_poses
    replay = analyze_source(
        ReplaySource(poses, "x", render=False), SyntheticPoseDetector(), get_exercise("lunge")
    ).record
    path = save_poses(tmp_path / "p.json", poses, exercise_id="lunge")
    code, out, _err = run_cli("analyze-pose", path, "--json")
    assert code == 0

    def key(reps):
        return [(r["status"], round(r["started_at"], 3), round(r["ended_at"], 3)) for r in reps]

    expected = key(
        [{"status": r.status, "started_at": r.started_at, "ended_at": r.ended_at} for r in direct.engine.reps]
    )
    assert key([r.model_dump(mode="json") for r in replay.reps]) == expected
    assert key(json.loads(out)["reps"]) == expected


def test_cli_survives_closed_pipe(tmp_path):
    """Команда `ai-coach demo --list | head -1` завершается без трассировки."""
    import subprocess
    import sys

    p = subprocess.Popen(
        [sys.executable, "-u", "-m", "ai_coach", "--data-dir", str(tmp_path), "demo", "--list"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert p.stdout is not None and p.stderr is not None
    p.stdout.close()
    error = p.stderr.read()
    p.stderr.close()
    assert p.wait(timeout=60) == 0
    assert b"Traceback" not in error


def test_replay_of_real_poses_is_not_called_synthetic(tmp_path, capsys):
    from ai_coach.cli import main

    poses = Path(__file__).resolve().parents[2] / "datasets" / "real_poses" / "dvids_548443.json.gz"
    assert main(["--data-dir", str(tmp_path), "analyze-pose", str(poses), "-e", "squat"]) == 0
    out = capsys.readouterr().out
    assert "повторный анализ" in out and "не являются" not in out
