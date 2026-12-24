/** Полигон: готовые трассы, свои площадки и трёхмерный редактор. */
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "preact/hooks";
import { EXERCISES, getExercise } from "../../core/catalog";
import {
  check, clamp, type Course, emptyCourse, type Item, isHoldId, type KindId, kindOf, KINDS, LIGHTS, LIMITS, makeItem, PRESETS, route, type SizeKey, snap, stations, SURFACES, validCourse,
} from "../../app/course";
import { courses as loadCourses, type CourseRun, deleteCourse, runs as loadRuns, saveCourse } from "../../app/db";
import { giveFile } from "../../app/device";
import { clock, decimal, plural, t } from "../../app/i18n";
import { go, href } from "../../app/router";
import type { Yard } from "../../three/yard";
import { calm, ToolButton } from "../body-view";
import { Button, Card, Confirm, Icon, IconButton, Notice, Page, Select, Slider, Switch } from "../kit";
import { YardView } from "../yard-view";

const newId = (): string => crypto.randomUUID().replaceAll("-", "").slice(0, 12);
const metres = (v: number): string => `${decimal(Number(v.toFixed(2)))} ${t("м")}`;
export const bestRun = (rows: CourseRun[], id: string): CourseRun | null =>
  rows.filter((r) => r.course_id === id && !r.demo && r.stations === r.planned).sort((a, b) => a.seconds - b.seconds)[0] ?? null;

export function CourseFacts({ c }: { c: Course }) {
  const r = useMemo(() => route(c), [c]);
  return (
    <p class="facts muted small">
      <span>{metres(c.width)} × {metres(c.length)}</span><span>{plural(stations(c).length * c.laps, "станция", "станции", "станций")}</span>
      <span>{t("путь")} {Math.round(r.distance)} {t("м")}</span><span>{t("около")} {clock(r.seconds)}</span>
    </p>
  );
}

export function ArenaScreen() {
  const [mine, setMine] = useState<Course[]>([]);
  const [runs, setRuns] = useState<CourseRun[]>([]);
  const [asking, setAsking] = useState<Course | null>(null);
  const [problem, setProblem] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const load = (): void => void loadCourses().then(setMine, () => setMine([]));
  useEffect(() => {
    load();
    void loadRuns().then(setRuns, () => undefined);
  }, []);
  const open = async (file: File | undefined): Promise<void> => {
    if (input.current) input.current.value = "";
    if (!file) return;
    try {
      const data = JSON.parse(await file.text()) as { schema?: string; course?: Course };
      if (data.schema !== "ai-coach/course" || !validCourse(data.course!)) throw new Error("content");
      const copy = { ...data.course!, id: newId() };
      await saveCourse(copy);
      go("course", copy.id);
    } catch {
      setProblem(t("Это не файл полигона AI-Coach или он повреждён."));
    }
  };
  const best = (c: Course) => {
    const r = bestRun(runs, c.id);
    return r && <span class="row nowrap"><Icon name="trophy" size={18} />{clock(r.seconds)}</span>;
  };
  return (
    <Page title={t("Полигон")} subtitle={t("Соберите площадку со снарядами и пройдите её вместе с трёхмерным спортсменом: камера считает упражнения на каждой станции.")}
      actions={<div class="row"><input ref={input} id="course-file" type="file" accept="application/json,.json" hidden onChange={(e) => void open(e.currentTarget.files?.[0])} /><Button icon="folder" onClick={() => input.current?.click()}>{t("Открыть файл")}</Button><Button kind="primary" icon="add" href={href("course", "new")}>{t("Новый полигон")}</Button></div>}>
      {problem && <Notice kind="error">{problem}</Notice>}
      {mine.length > 0 && (
        <>
          <h2>{t("Мои полигоны")}</h2>
          <div class="grid wide">
            {mine.map((c) => (
              <Card key={c.id}>
                <div class="row nowrap"><h3 class="grow">{c.title}</h3>{best(c)}</div>
                <CourseFacts c={c} />
                <div class="row push">
                  <Button kind="primary" icon="play" href={href("run", c.id)}>{t("Пройти")}</Button><Button icon="edit" href={href("course", c.id)}>{t("Изменить")}</Button>
                  <IconButton icon="trash" label={t("Удалить полигон")} onClick={() => setAsking(c)} />
                </div>
              </Card>
            ))}
          </div>
        </>
      )}
      <h2>{t("Готовые трассы")}</h2>
      <div class="grid wide">
        {PRESETS.map(({ course: c, note }) => (
          <Card key={c.id}>
            <a class="photo" href={href("course", c.id)} aria-label={`${t("Открыть в редакторе")}: ${t(c.title)}`}><img src={`./courses/${c.id}.webp`} alt="" loading="lazy" /><div><h3>{t(c.title)}</h3></div></a>
            <p class="muted">{t(note)}</p>
            <CourseFacts c={c} />
            <div class="row push"><Button kind="primary" icon="play" href={href("run", c.id)}>{t("Пройти")}</Button><Button icon="cube" href={href("course", c.id)}>{t("Открыть в 3D")}</Button>{best(c)}</div>
          </Card>
        ))}
      </div>
      <p class="small muted">{t("Размеры и нагрузка в готовых трассах — общие примеры, а не нормативы. Настоящие снаряды проверяйте на устойчивость до занятия.")}</p>
      {asking && <Confirm title={t("Удалить полигон?")} text={t("Выполненные тренировки останутся в истории.")} action={t("Удалить")} onNo={() => setAsking(null)} onYes={() => void deleteCourse(asking.id).then(() => { setAsking(null); load(); })} />}
    </Page>
  );
}

const COLORS = ["#C8FF4D", "#FFC53D", "#FF7A45", "#FF5C8A", "#A78BFF", "#5B8CFF", "#36CFC9", "#D9A066", "#F2F3F8", "#3A3D4A"];
const COLOR_NAMES = ["Лайм", "Жёлтый", "Оранжевый", "Розовый", "Фиолетовый", "Синий", "Бирюзовый", "Дерево", "Белый", "Чёрный"];
const GRID = 0.25;
const SIZE_NAME: Record<SizeKey, string> = { w: "Ширина", h: "Высота", d: "Длина" };

export function CourseScreen({ id }: { id: string }) {
  const [past, setPast] = useState<Course[]>([]);
  const [future, setFuture] = useState<Course[]>([]);
  const [course, setCourse] = useState<Course | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [saved, setSaved] = useState(true);
  const [message, setMessage] = useState<["ok" | "error", string] | null>(null);
  const [top, setTop] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(0);
  const yard = useRef<Yard | null>(null);
  /** Состояние до начала перетаскивания или движения ползунка. */
  const before = useRef<Course | null>(null);
  /** Последнее состояние: ползунок сообщает об отпускании раньше, чем экран перерисован. */
  const latest = useRef<Course | null>(null);
  latest.current = course;

  useEffect(() => {
    if (id === "new") return setCourse(emptyCourse(t("Мой полигон")));
    const ready = PRESETS.find((p) => p.course.id === id)?.course;
    if (ready) return setCourse({ ...ready, title: t(ready.title) });
    void loadCourses().then((rows) => {
      const found = rows.find((c) => c.id === id);
      if (found) setCourse(found);
      else go("arena");
    }, () => go("arena"));
  }, [id]);

  const problems = useMemo(() => (course ? check(course) : []), [course]);
  const broken = useMemo(() => new Set(problems.filter((p) => p.level === "error").flatMap((p) => p.items)), [problems]);
  const total = useMemo(() => (course ? route(course).seconds : 0), [course]);

  /** Предварительное изменение: в список отмены попадёт только итог. */
  const draft = (next: Course): void => {
    before.current ??= course;
    latest.current = next;
    setCourse(next);
    setSaved(false);
    setMessage(null);
  };
  const commit = (next?: Course): void => {
    const old = before.current ?? course;
    before.current = null;
    if (next) setCourse(next);
    if (old && (next ?? latest.current) !== old) {
      setPast((p) => [...p.slice(-59), old]);
      setFuture([]);
      setSaved(false);
      setMessage(null);
    }
  };
  const undo = (): void => {
    const last = past.at(-1);
    if (!last || !course) return;
    setPast(past.slice(0, -1));
    setFuture([course, ...future]);
    setCourse(last);
    setSaved(false);
  };
  const redo = (): void => {
    const [next, ...rest] = future;
    if (!next || !course) return;
    setFuture(rest);
    setPast([...past, course]);
    setCourse(next);
    setSaved(false);
  };
  const item = course?.items.find((i) => i.id === selected) ?? null;
  const change = (part: Partial<Item>, done = true, target = selected): void => {
    if (!course) return;
    const next = { ...course, items: course.items.map((i) => (i.id === target ? { ...i, ...part } : i)) };
    if (done) commit(next);
    else draft(next);
  };
  const within = (x: number, z: number): { x: number; z: number } => ({ x: clamp(snap(x, GRID), -course!.width / 2, course!.width / 2), z: clamp(snap(z, GRID), -course!.length / 2, course!.length / 2) });
  const remove = (): void => {
    if (!course || !item) return;
    commit({ ...course, items: course.items.filter((i) => i.id !== item.id) });
    setSelected(null);
  };
  const add = (kind: KindId): void => {
    if (!course || course.items.length >= LIMITS.items) return;
    const fresh = makeItem(kind, 0, 0);
    // Свободное место: по рядам от середины, иначе снаряд встанет в центр и подсветится красным.
    const spots: [number, number][] = [];
    for (let z = 0; z <= course.length / 2 - 1; z += 1) for (let x = 0; x <= course.width / 2 - 1; x += 1) for (const [a, b] of [[x, z], [-x, z], [x, -z], [-x, -z]] as const) spots.push([a, b]);
    const free = spots.find(([x, z]) => !check({ ...course, items: [...course.items, { ...fresh, x, z }] }).some((p) => p.level === "error" && p.items.includes(fresh.id)));
    if (free) [fresh.x, fresh.z] = free;
    // Новый снаряд проходится последним, перед финишем.
    const at = kind === "finish" ? course.items.length : course.items.findIndex((i) => i.kind === "finish");
    const items = [...course.items];
    items.splice(at < 0 ? items.length : at, 0, fresh);
    commit({ ...course, items });
    setSelected(fresh.id);
  };
  const duplicate = (): void => {
    if (!course || !item || course.items.length >= LIMITS.items) return;
    const copy = { ...item, id: newId(), ...within(item.x + item.w + 0.5, item.z) };
    const items = [...course.items];
    items.splice(items.indexOf(item) + 1, 0, copy);
    commit({ ...course, items });
    setSelected(copy.id);
  };
  const order = (step: number): void => {
    if (!course || !item) return;
    const items = [...course.items];
    const from = items.indexOf(item);
    items.splice(from, 1);
    items.splice(clamp(from + step, 0, items.length), 0, item);
    commit({ ...course, items });
  };
  const save = async (): Promise<Course | null> => {
    if (!course) return null;
    const ready = { ...course, id: course.id.startsWith("ready-") ? newId() : course.id, title: course.title.trim() || t("Мой полигон"), updated: new Date().toISOString() };
    try {
      await saveCourse(ready);
      setCourse(ready);
      setSaved(true);
      setMessage(["ok", t("Полигон сохранён на этом устройстве.")]);
      return ready;
    } catch {
      setMessage(["error", t("Браузер не дал сохранить полигон. Освободите место или выйдите из приватного режима.")]);
      return null;
    }
  };
  const start = async (): Promise<void> => {
    if (!course) return;
    const ready = saved ? course : await save();
    if (ready) go("run", ready.id);
  };
  const keys = (e: KeyboardEvent): void => {
    const at = e.target as HTMLElement;
    const key = e.key.toLowerCase();
    // После ползунка фокус остаётся на нём: стрелки принадлежат ему, остальные клавиши — полигону.
    const slider = at instanceof HTMLInputElement && at.type === "range";
    if (playing || (slider ? key.startsWith("arrow") : ["INPUT", "SELECT", "TEXTAREA"].includes(at.tagName))) return;
    const act = (fn: () => void): void => {
      e.preventDefault();
      fn();
    };
    if ((e.ctrlKey || e.metaKey) && e.code === "KeyZ") return act(e.shiftKey ? redo : undo);
    if ((e.ctrlKey || e.metaKey) && e.code === "KeyY") return act(redo);
    if (!item) return;
    if ((e.ctrlKey || e.metaKey) && e.code === "KeyD") return act(duplicate);
    const step = { arrowup: [0, -GRID], arrowdown: [0, GRID], arrowleft: [-GRID, 0], arrowright: [GRID, 0] }[key];
    if (step) act(() => change(within(item.x + step[0]!, item.z + step[1]!)));
    else if (key === "delete" || key === "backspace") act(remove);
    else if (e.code === "KeyR") act(() => change({ turn: (item.turn + 15) % 360 }));
    else if (key === "escape") setSelected(null);
  };
  useLayoutEffect(() => {
    addEventListener("keydown", keys);
    return () => removeEventListener("keydown", keys);
  });

  if (!course) return <Page title={t("Полигон")} back={href("arena")}><p class="muted">{t("Загрузка…")}</p></Page>;
  const play = (on: boolean): void => {
    setPlaying(on);
    setSelected(null);
    yard.current?.play(on, !calm());
  };
  const errors = problems.some((p) => p.level === "error");
  return (
    <Page title={course.title || t("Полигон")} back={href("arena")} wide actions={
      <div class="row">
        <Button icon="download" onClick={() => void giveFile("ai-coach-polygon.json", new Blob([JSON.stringify({ schema: "ai-coach/course", course })], { type: "application/json" }), "application/json")}>{t("Файл")}</Button>
        <Button icon="check" disabled={saved && !course.id.startsWith("ready-")} onClick={() => void save()}>{t("Сохранить")}</Button>
        <Button kind="primary" icon="play" disabled={errors} onClick={() => void start()}>{t("Пройти")}</Button>
      </div>
    }>
      {message && <Notice kind={message[0]}>{message[1]}</Notice>}
      <div class="yard">
        <section class="palette" aria-label={t("Снаряды")}>
          {(Object.keys(KINDS) as KindId[]).map((k) => (
            <button type="button" key={k} title={t(kindOf(k).note)} onClick={() => add(k)}><img src={`./gear/${k}.webp`} alt="" width={72} height={46} />{t(kindOf(k).title)}</button>
          ))}
        </section>
        <div class="panel">
          <YardView label={t("Трёхмерная площадка полигона")} course={course} selected={playing ? null : selected} broken={broken}
            onReady={(y) => (yard.current = y)}
            events={{
              onSelect: setSelected, onTime: setTime,
              onMove: (target, x, z, done) => (done ? commit() : change(within(x, z), false, target)),
            }}>
            <div class="scene-bar">
              <ToolButton icon="undo" label={t("Отменить действие")} disabled={!past.length} onClick={undo} />
              <ToolButton icon="redo" label={t("Вернуть действие")} disabled={!future.length} onClick={redo} />
              <ToolButton icon="top" label={t("Вид сверху")} pressed={top} onClick={() => { setTop(!top); yard.current?.setTop(!top); }} />
              <div class="glass row grow">
                <ToolButton icon={playing ? "stop" : "play"} label={playing ? t("Остановить просмотр") : t("Показать прохождение")} onClick={() => play(!playing)} />
                <Slider label={t("Прохождение")} value={Math.min(time, total)} min={0} max={Math.max(1, total)} step={0.1} text={clock(Math.min(time, total))} onChange={(v) => { setTime(v); yard.current?.seek(v); }} />
              </div>
            </div>
          </YardView>
          <CourseFacts c={course} />
          {problems.map((p) => (
            <Notice key={p.text + p.items.join()} kind={p.level} action={p.items[0] ? <Button onClick={() => { setSelected(p.items[0]!); yard.current?.focus(p.items[0]!); }}>{t("Показать")}</Button> : undefined}>{t(p.text)}</Notice>
          ))}
        </div>
        <div class="panel">
          {item ? <Inspector item={item} course={course} change={change} commit={commit} order={order} duplicate={duplicate} remove={remove} close={() => setSelected(null)} />
            : <Settings course={course} draft={draft} commit={commit} />}
          <Card title={t("Порядок прохождения")}>
            <ol class="list">
              {course.items.map((i, n) => (
                <li key={i.id}><button type="button" aria-pressed={i.id === selected} onClick={() => { setSelected(i.id); yard.current?.focus(i.id); }}>
                  <span class="muted">{n + 1}</span><i class="dot" style={{ "--c": i.color }} /><span class="grow">{t(kindOf(i.kind).title)}{i.exercise && <small>{t(getExercise(i.exercise).name)}, {i.goal}{isHoldId(i.exercise) ? ` ${t("с")}` : ""}</small>}</span>
                  {broken.has(i.id) && <Icon name="warning" size={18} />}
                </button></li>
              ))}
            </ol>
          </Card>
        </div>
      </div>
    </Page>
  );
}

function Settings({ course, draft, commit }: { course: Course; draft: (c: Course) => void; commit: (c?: Course) => void }) {
  const number = (label: string, key: "width" | "length" | "laps" | "speed", step: number, text: string) => (
    <Slider label={label} value={course[key]} min={LIMITS[key][0]} max={LIMITS[key][1]} step={step} text={text} onChange={(v) => draft({ ...course, [key]: v })} onDone={() => commit()} />
  );
  const options = <T extends string>(all: Record<T, string>): [T, string][] => (Object.entries(all) as [T, string][]).map(([k, v]) => [k, t(v)]);
  return (
    <Card title={t("Площадка")}>
      <input type="text" maxLength={80} aria-label={t("Название полигона")} value={course.title} onInput={(e) => draft({ ...course, title: e.currentTarget.value })} onChange={() => commit()} />
      {number(t("Ширина"), "width", 0.5, metres(course.width))}
      {number(t("Длина"), "length", 0.5, metres(course.length))}
      <Select label={t("Покрытие")} value={course.surface} options={options(SURFACES)} onChange={(surface) => commit({ ...course, surface })} />
      <Select label={t("Освещение")} value={course.light} options={options(LIGHTS)} onChange={(light) => commit({ ...course, light })} />
      {course.light !== "hall" && <Switch label={t("Ограждение")} checked={course.fence} onChange={(fence) => commit({ ...course, fence })} />}
      {number(t("Круги"), "laps", 1, String(course.laps))}
      {number(t("Скорость бега"), "speed", 0.1, `${decimal(course.speed)} ${t("м/с")}`)}
      <p class="small muted">{t("Нажмите на снаряд, чтобы изменить его размеры, цвет и упражнение. Перетаскивайте снаряды прямо по площадке.")}</p>
    </Card>
  );
}

function Inspector({ item, course, change, commit, order, duplicate, remove, close }: {
  item: Item; course: Course; change: (p: Partial<Item>, done?: boolean) => void; commit: () => void; order: (n: number) => void; duplicate: () => void; remove: () => void; close: () => void;
}) {
  const kind = kindOf(item.kind);
  const gate = kind.pass === "start" || kind.pass === "finish";
  const slider = (label: string, key: "x" | "z" | "turn" | SizeKey | "count" | "goal", min: number, max: number, step: number, text: string) => (
    <Slider key={key} label={label} value={item[key]} min={min} max={max} step={step} text={text} onChange={(v) => change({ [key]: v }, false)} onDone={() => commit()} />
  );
  const hold = item.exercise !== null && isHoldId(item.exercise);
  return (
    <Card>
      <div class="row nowrap"><h2 class="grow">{t(kind.title)}</h2><IconButton icon="close" label={t("Закрыть")} onClick={close} /></div>
      <p class="muted small">{t(kind.note)}</p>
      {(["w", "h", "d"] as const).filter((k) => kind.size[k][0] < kind.size[k][1]).map((k) => slider(t(SIZE_NAME[k]), k, kind.size[k][0], kind.size[k][1], kind.size[k][3], metres(item[k])))}
      {kind.count && slider(t(kind.countTitle!), "count", kind.count[0], kind.count[1], 1, String(item.count))}
      {slider(t("Поворот"), "turn", 0, 345, 15, `${item.turn}°`)}
      {slider(t("Место поперёк"), "x", -course.width / 2, course.width / 2, GRID, metres(item.x))}
      {slider(t("Место вдоль"), "z", -course.length / 2, course.length / 2, GRID, metres(item.z))}
      <div class="swatches" role="group" aria-label={t("Цвет")}>
        {COLORS.map((c, n) => <button type="button" key={c} aria-label={t(COLOR_NAMES[n]!)} title={t(COLOR_NAMES[n]!)} aria-pressed={item.color.toLowerCase() === c.toLowerCase()} style={{ "--c": c }} onClick={() => change({ color: c })} />)}
      </div>
      {!gate && (
        <Select label={t("Упражнение")} value={item.exercise ?? ""} options={[["", t("Без упражнения")], ...[...EXERCISES.values()].map((e): [string, string] => [e.id, t(e.name)])]}
          onChange={(v) => change({ exercise: v || null, goal: v ? (isHoldId(v) === hold && item.goal ? item.goal : isHoldId(v) ? 20 : 10) : 0 })} />
      )}
      {item.exercise && slider(hold ? t("Секунды") : t("Повторения"), "goal", hold ? 5 : 1, hold ? 180 : 50, hold ? 5 : 1, String(item.goal))}
      <div class="row">
        <IconButton icon="up" label={t("Проходить раньше")} onClick={() => order(-1)} /><IconButton icon="down" label={t("Проходить позже")} onClick={() => order(1)} />
        <IconButton icon="copy" label={t("Дублировать")} onClick={duplicate} /><IconButton icon="trash" label={t("Удалить снаряд")} onClick={remove} />
        <Button onClick={() => change({ w: kind.size.w[2], h: kind.size.h[2], d: kind.size.d[2], count: kind.count?.[2] ?? 1, color: kind.color })}>{t("Обычный размер")}</Button>
      </div>
    </Card>
  );
}
