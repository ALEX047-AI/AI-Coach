"""Командная строка. Использует те же сервисы и то же аналитическое ядро, что и интерфейс.

Коды завершения: 0 — успех, 1 — ошибка выполнения, 2 — неверные аргументы, 3 — диагностика нашла
проблему, 130 — прервано пользователем.
"""

from __future__ import annotations

import argparse
import errno
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from ai_coach import __version__
from ai_coach.app.container import Services
from ai_coach.application.analysis import AnalysisResult, analyze_source
from ai_coach.application.export import export_session
from ai_coach.application.session import AnalysisOptions
from ai_coach.domain.enums import DataOrigin, FilterKind
from ai_coach.domain.errors import AICoachError, OperationCancelled
from ai_coach.domain.models import ExperimentKind, ExperimentParameters, ModelConfiguration, ResearchExperiment
from ai_coach.exercises.library import EXERCISES, get_exercise
from ai_coach.infrastructure.fileio import atomic_write, read_json
from ai_coach.infrastructure.logging import get_logger
from ai_coach.infrastructure.paths import AppPaths
from ai_coach.storage.repository import SessionFilter

log = get_logger("cli")
EXIT_OK, EXIT_ERROR, EXIT_USAGE, EXIT_DIAGNOSTIC, EXIT_INTERRUPTED = 0, 1, 2, 3, 130


def _emit(args: argparse.Namespace, data: Any, text: str) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str) if args.json else text)


def _progress(args: argparse.Namespace) -> Any:
    if args.json or not sys.stderr.isatty():
        return None

    def show(n: int, total: int | None) -> None:
        end = f"/{total}" if total else ""
        print(f"\rКадр {n}{end}", end="", file=sys.stderr, flush=True)

    return show


# --- Команды ---
def cmd_doctor(args: argparse.Namespace, services: Services) -> int:
    from ai_coach.app.doctor import CheckState, report

    data = report(services, camera=not args.no_camera, ai=args.ai)
    env = data["environment"]
    marks = {"ok": "[ OK ]", "warning": "[ !  ]", "error": "[ERR ]", "skipped": "[ -- ]"}
    lines = [
        f"AI-Coach {env['ai_coach']} · Python {env['python']} · {env['os']} {env['machine']}",
        f"Каталог данных: {data['data_directory']}",
        *(f"  {k}: {v or 'не установлен'}" for k, v in env["packages"].items()),
        "",
    ]
    for c in data["checks"]:
        lines.append(f"{marks[c['state']]} {c['name']}: {c['detail']}" + (f" {c['action']}" if c["action"] else ""))
    _emit(args, data, "\n".join(lines))
    failed = any(c["state"] == CheckState.ERROR for c in data["checks"])
    return EXIT_DIAGNOSTIC if failed else EXIT_OK


def cmd_models_list(args: argparse.Namespace, services: Services) -> int:
    from ai_coach.vision.models import MODELS

    rows = [
        {
            "id": m.id,
            "title": m.title,
            "version": m.version,
            "state": services.models.state(m.id).value,
            "size": m.size,
            "license": m.license,
            "sha256": m.sha256,
            "url": m.url,
        }
        for m in MODELS.values()
    ]
    text = "\n".join(
        f"{r['id']:<24}{r['state']:<11}{MODELS[str(r['id'])].size / 1e6:6.1f} МБ  {r['license']}" for r in rows
    )
    _emit(args, rows, text)
    return EXIT_OK


def cmd_models_download(args: argparse.Namespace, services: Services) -> int:
    path = services.models.download(args.model, progress=None)
    _emit(args, {"model": args.model, "path": str(path), "verified": True}, f"Загружено и проверено: {path}")
    return EXIT_OK


def cmd_exercises_list(args: argparse.Namespace, _services: Services) -> int:
    rows = [
        {
            "id": e.id,
            "name": e.name,
            "category": e.category,
            "kind": e.kind.value,
            "view": e.recommended_view.value,
            "parameters": {
                p.name: {"default": p.default, "min": p.minimum, "max": p.maximum, "unit": p.unit.value}
                for p in e.parameters
            },
        }
        for e in EXERCISES.values()
    ]
    text = "\n".join(f"{r['id']:<16}{r['name']:<28}{r['category']}" for r in rows)
    _emit(args, rows, text)
    return EXIT_OK


def _overrides(pairs: Sequence[str]) -> dict[str, float]:
    out = {}
    for item in pairs:
        name, sep, value = item.partition("=")
        try:
            if not sep or not name:
                raise ValueError
            out[name] = float(value)
        except ValueError:
            raise SystemExit(_usage(f"ожидается ИМЯ=ЧИСЛО, получено «{item}»")) from None
    return out


def _usage(message: str) -> int:
    print(f"Ошибка: {message}", file=sys.stderr)
    return EXIT_USAGE


def _finish_analysis(args: argparse.Namespace, services: Services, result: AnalysisResult) -> int:
    record = result.record
    if args.save:
        services.save_result(record, result.session.poses)
    if args.output:
        fmt = {".json": "json", ".html": "html", ".csv": "csv"}.get(args.output.suffix.lower())
        if fmt is None:
            return _usage("расширение файла вывода должно быть .json, .csv или .html")
        export_session(record, args.output, fmt, result.session.samples)
    if getattr(args, "poses", None):
        from ai_coach.vision.pose_io import save_poses

        save_poses(args.poses, result.session.raw_poses, label=record.source_label, exercise_id=record.exercise_id)
    share = record.usable_share
    lines = [
        f"{get_exercise(record.exercise_id).name} · {record.origin.label} · {record.source_label}",
        f"Завершено: {record.completed_reps}, не завершено: {record.incomplete_reps}",
        f"Кадров: {record.frames_total}, пригодных: {share:.0%}" if share is not None else "",
    ]
    if record.origin is DataOrigin.SYNTHETIC:
        lines.append("Данные не являются записью реальной тренировки.")
    elif record.origin is DataOrigin.REPLAY:
        lines.append("Это повторный анализ записи поз. В статистику он не входит.")
    codes: dict[str, int] = {}
    for e in record.events:
        codes[e.code] = codes.get(e.code, 0) + 1
    lines += [f"  {code}: {n}" for code, n in sorted(codes.items(), key=lambda kv: -kv[1])]
    _emit(args, record.model_dump(mode="json"), "\n".join(x for x in lines if x))
    return EXIT_OK


def _options(args: argparse.Namespace, services: Services) -> AnalysisOptions:
    base = services.analysis_options()
    kind = FilterKind(args.filter) if args.filter else base.filter_kind
    return AnalysisOptions(kind, {}, base.min_landmark_confidence, keep_raw=getattr(args, "poses", None) is not None)


def _config(args: argparse.Namespace, services: Services) -> Any:
    from ai_coach.domain.models import ExerciseConfiguration

    definition = get_exercise(args.exercise)
    overrides = _overrides(args.set or [])
    if not overrides:
        return definition, services.exercise_config(definition)
    return definition, definition.resolve(
        ExerciseConfiguration(exercise_id=definition.id, profile="cli", overrides=overrides)
    )


def cmd_analyze_video(args: argparse.Namespace, services: Services) -> int:
    from ai_coach.vision.detectors import create_detector
    from ai_coach.vision.sources import IMAGE_SUFFIXES, FrameSource, ImageSource, VideoFileSource

    definition, config = _config(args, services)
    is_image = args.file.suffix.lower() in IMAGE_SUFFIXES
    source: FrameSource = ImageSource(args.file) if is_image else VideoFileSource(args.file)
    model = services.settings.current.model
    if args.model:
        detector_kind = "movenet" if services.models.spec(args.model).detector == "movenet" else "mediapipe"
        model = ModelConfiguration.model_validate(
            {**model.model_dump(), "variant": args.model, "detector": detector_kind}
        )
    detector = create_detector(services.models, model, video_mode=not is_image)
    try:
        result = analyze_source(
            source,
            detector,
            definition,
            config=config,
            options=_options(args, services),
            progress=_progress(args),
            max_frames=args.max_frames,
            profile_id=services.settings.current.active_profile_id,
            video_path=str(args.file.resolve()),
        )
    finally:
        detector.close()
    return _finish_analysis(args, services, result)


def cmd_analyze_pose(args: argparse.Namespace, services: Services) -> int:
    from ai_coach.vision.detectors import SyntheticPoseDetector
    from ai_coach.vision.pose_io import load_poses
    from ai_coach.vision.sources import ReplaySource

    poses, meta = load_poses(args.file)
    if not args.exercise:
        args.exercise = meta["exercise_id"]
        if not args.exercise:
            return _usage("в файле не указано упражнение, задайте --exercise")
    definition, config = _config(args, services)
    result = analyze_source(
        ReplaySource(poses, meta["label"] or args.file.name, render=False),
        SyntheticPoseDetector(),
        definition,
        config=config,
        options=_options(args, services),
    )
    return _finish_analysis(args, services, result)


def cmd_demo(args: argparse.Namespace, services: Services) -> int:
    from ai_coach.synthetic.scenarios import SCENARIOS, get_scenario
    from ai_coach.vision.detectors import SyntheticPoseDetector
    from ai_coach.vision.sources import SyntheticPoseSource

    if args.list:
        rows = [{"id": s.id, "title": s.title, "description": s.description} for s in SCENARIOS.values()]
        _emit(args, rows, "\n".join(f"{r['id']:<30}{r['title']}" for r in rows))
        return EXIT_OK
    sc = get_scenario(args.scenario)
    result = analyze_source(
        SyntheticPoseSource(sc, render=False), SyntheticPoseDetector(), get_exercise(sc.exercise_id)
    )
    return _finish_analysis(args, services, result)


def cmd_benchmark(args: argparse.Namespace, services: Services) -> int:
    from ai_coach.research.benchmark import benchmark_core, benchmark_pipeline, benchmark_startup

    results = []
    if "core" in args.scenario:
        results.append(benchmark_core(args.repeats))
    if "startup" in args.scenario:
        results.append(benchmark_startup(args.repeats))
    if "pipeline" in args.scenario:
        if args.media is None:
            return _usage("для pipeline укажите --media с видео или фотографией человека")
        variants = args.model or [services.settings.current.model.variant]
        for variant in variants:
            results.append(benchmark_pipeline(services.models, args.media, variant, frames=args.frames))
    for r in results:
        services.repo.save_benchmark(r)
    data = [r.model_dump(mode="json") for r in results]
    if args.output:
        atomic_write(args.output, json.dumps(data, ensure_ascii=False, indent=2))
    lines = []
    for r in results:
        lines.append(f"{r.scenario} ({r.conditions})")
        for name, m in r.metrics.items():
            lines.append(
                f"  {name}: медиана {m.median:.2f}, среднее {m.mean:.2f}, p95 {m.p95:.2f}, "
                f"мин {m.minimum:.2f}, макс {m.maximum:.2f} {m.unit} (n={m.n})"
            )
        lines += [f"  {k}: {v:.1f}" for k, v in r.scalars.items()]
    _emit(args, data, "\n".join(lines))
    return EXIT_OK


def cmd_research_run(args: argparse.Namespace, services: Services) -> int:
    if args.config:
        data = read_json(args.config, max_bytes=1_000_000)
        try:
            experiment = ResearchExperiment.model_validate(data)
        except ValueError as exc:
            return _usage(f"файл эксперимента не прошёл проверку: {exc}")
    else:
        if not args.source or not args.exercise:
            return _usage("укажите --config или пару --source и --exercise")
        models = args.model or []
        experiment = ResearchExperiment(
            title=args.title or f"{args.kind}: {args.source}",
            hypothesis=args.hypothesis,
            kind=ExperimentKind(args.kind),
            parameters=ExperimentParameters(
                exercise_id=args.exercise,
                source=args.source,
                model_variant=models[0] if models else "",
                second_model_variant=models[1] if len(models) > 1 else None,
                filter_kind=FilterKind(args.filter) if args.filter else FilterKind.ONE_EURO,
                config_overrides=_overrides(args.set or []),
                ground_truth_path=str(args.ground_truth) if args.ground_truth else None,
                exercise_window=args.exercise_window,
                max_frames=args.max_frames,
            ),
        )
    done = services.experiments.run(experiment)
    services.repo.save_experiment(done)
    data = done.model_dump(mode="json")
    if args.output:
        atomic_write(args.output, json.dumps(data, ensure_ascii=False, indent=2))
    text = f"{done.title}: {done.status}\n" + (
        done.error or json.dumps(done.results, ensure_ascii=False, indent=2, default=str)
    )
    _emit(args, data, text)
    return EXIT_OK if done.status == "done" else EXIT_ERROR


def cmd_export(args: argparse.Namespace, services: Services) -> int:
    if args.all:
        path = atomic_write(args.output, json.dumps(services.repo.export_all(), ensure_ascii=False, indent=2))
    else:
        session_id = args.session
        if session_id == "last":
            rows = services.repo.summaries(SessionFilter(origins=tuple(DataOrigin), limit=1))
            if not rows:
                print("История пуста.", file=sys.stderr)
                return EXIT_ERROR
            session_id = rows[0].id
        session = services.repo.session(session_id)
        loaded = services.load_samples(session)
        path = export_session(session, args.output, args.format, loaded[1] if loaded else None)
    _emit(args, {"path": str(path)}, f"Сохранено: {path}")
    return EXIT_OK


# --- Разбор аргументов ---
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ai-coach", description="AI-Coach: анализ упражнений по видео.")
    parser.add_argument("--version", action="version", version=f"AI-Coach {__version__}")
    parser.add_argument("--data-dir", type=Path, help="каталог данных вместо стандартного")
    sub = parser.add_subparsers(dest="command", metavar="КОМАНДА")

    def add(parent: Any, name: str, handler: Any, text: str) -> argparse.ArgumentParser:
        p: argparse.ArgumentParser = parent.add_parser(name, help=text, description=text)
        p.add_argument("--json", action="store_true", help="машиночитаемый вывод")
        p.set_defaults(handler=handler)
        return p

    def analysis_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("--filter", choices=[k.value for k in FilterKind], help="фильтр координат")
        p.add_argument("--set", action="append", metavar="ИМЯ=ЧИСЛО", help="изменить порог упражнения")
        output_args(p)
        p.add_argument("--poses", type=Path, help="сохранить последовательность поз (JSON)")

    def output_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("--output", "-o", type=Path, help="файл результата: .json, .csv или .html")
        p.add_argument("--save", action="store_true", help="сохранить сеанс в историю")

    add(sub, "gui", None, "запустить графический интерфейс")
    p = add(sub, "doctor", cmd_doctor, "проверить окружение, модель, камеру и базу")
    p.add_argument("--no-camera", action="store_true", help="не открывать камеру")
    p.add_argument("--ai", action="store_true", help="проверить связь с AI-провайдером (сетевой запрос)")

    models = sub.add_parser("models", help="модели распознавания").add_subparsers(dest="sub", required=True)
    add(models, "list", cmd_models_list, "список моделей и их состояние")
    p = add(models, "download", cmd_models_download, "загрузить модель из официального источника")
    p.add_argument("model", nargs="?", default="pose_landmarker_lite")

    exercises = sub.add_parser("exercises", help="упражнения").add_subparsers(dest="sub", required=True)
    add(exercises, "list", cmd_exercises_list, "список упражнений и порогов")

    p = add(sub, "analyze-video", cmd_analyze_video, "проанализировать видео или фотографию")
    p.add_argument("file", type=Path)
    p.add_argument("--exercise", "-e", required=True, choices=list(EXERCISES))
    p.add_argument("--model", help="идентификатор модели")
    p.add_argument("--max-frames", type=int)
    analysis_args(p)

    p = add(sub, "analyze-pose", cmd_analyze_pose, "проанализировать сохранённую последовательность поз")
    p.add_argument("file", type=Path)
    p.add_argument("--exercise", "-e", choices=list(EXERCISES))
    analysis_args(p)

    p = add(sub, "demo", cmd_demo, "анализ синтетического сценария без камеры и модели")
    p.add_argument("scenario", nargs="?", default="squat.normal")
    p.add_argument("--list", action="store_true", help="список сценариев")
    output_args(p)

    p = add(sub, "benchmark", cmd_benchmark, "измерить производительность")
    p.add_argument("--scenario", nargs="+", choices=["core", "pipeline", "startup"], default=["core"])
    p.add_argument("--media", type=Path, help="видео или фотография для pipeline")
    p.add_argument("--model", action="append")
    p.add_argument("--frames", type=int, default=150)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--output", "-o", type=Path)

    research = sub.add_parser("research", help="исследования").add_subparsers(dest="sub", required=True)
    p = add(research, "run", cmd_research_run, "выполнить эксперимент без интерфейса")
    p.add_argument("--config", type=Path, help="JSON-файл эксперимента")
    p.add_argument("--kind", choices=[k.value for k in ExperimentKind], default="counting")
    p.add_argument("--title", default="")
    p.add_argument("--hypothesis", default="")
    p.add_argument("--source", help="synthetic:<сценарий>, видео, фотография или запись поз")
    p.add_argument("--exercise", "-e", choices=list(EXERCISES))
    p.add_argument("--model", action="append", help="модель; для сравнения укажите дважды")
    p.add_argument("--filter", choices=[k.value for k in FilterKind])
    p.add_argument("--set", action="append", metavar="ИМЯ=ЧИСЛО")
    p.add_argument("--ground-truth", type=Path, help="файл разметки (JSON)")
    p.add_argument("--exercise-window", action="store_true", help="только участок, размеченный как упражнение")
    p.add_argument("--max-frames", type=int)
    p.add_argument("--output", "-o", type=Path)

    p = add(sub, "export", cmd_export, "экспортировать сеанс или все данные")
    p.add_argument("session", nargs="?", default="last", help="идентификатор сеанса или last")
    p.add_argument("--format", choices=["json", "csv", "series", "html"], default="json")
    p.add_argument("--all", action="store_true", help="все данные пользователя (JSON)")
    p.add_argument("--output", "-o", type=Path, required=True)
    return parser


def _utf8_console() -> None:
    """Консоль Windows по умолчанию не в UTF-8, и вывод кириллицы в канал завершился бы ошибкой."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def main(argv: Sequence[str] | None = None) -> int:
    _utf8_console()
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return EXIT_USAGE
    if args.command == "gui":  # окно само создаёт сервисы и показывает ошибки запуска
        from ai_coach.ui.app import run_gui

        return run_gui(sys.argv[:1], paths=AppPaths(args.data_dir.resolve()) if args.data_dir else None)
    services: Services | None = None
    try:
        services = Services.create(AppPaths(args.data_dir.resolve()) if args.data_dir else None)
        code = int(args.handler(args, services))
        sys.stdout.flush()
        return code
    except OSError as exc:
        # Читающая программа закрыла канал: ai-coach … | head. Windows сообщает об этом кодом EINVAL без имени файла.
        if not isinstance(exc, BrokenPipeError) and not (exc.errno == errno.EINVAL and exc.filename is None):
            raise
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return EXIT_OK
    except (KeyboardInterrupt, OperationCancelled):
        print("Прервано.", file=sys.stderr)
        return EXIT_INTERRUPTED
    except AICoachError as exc:
        log.error(exc.technical, extra={"context": exc.to_dict()})
        if getattr(args, "json", False):
            print(json.dumps({"error": exc.to_dict()}, ensure_ascii=False, default=str))
        print(f"Ошибка {exc.code}: {exc.user_message} {exc.action}".strip(), file=sys.stderr)
        return EXIT_ERROR
    finally:
        if services is not None:
            services.close()


def gui_main() -> int:
    from ai_coach.ui.app import run_gui

    return run_gui(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
