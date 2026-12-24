import { useEffect, useState } from "preact/hooks";
import { catalog, EXERCISES, getExercise, type Plan, type PlanItem } from "../../core/catalog";
import type { SessionRecord } from "../../core/session";
import { deletePlan, plans as loadPlans, savePlan, sessions, validPlan } from "../../app/db";
import { GOALS, harder, LEVELS, makeWeek, planMinutes, WISH, type Wish } from "../../app/generator";
import { plural, t } from "../../app/i18n";
import { go, href } from "../../app/router";
import { Button, Card, Confirm, IconButton, Notice, Page, Select, Slider } from "../kit";

const goal = (e: PlanItem): string => `${e.sets} × ${e.hold_seconds !== null ? `${e.hold_seconds} ${t("с")}` : e.reps}`;

/** Дни личного плана хранятся с русским названием и показываются на языке приложения. */
export const dayTitle = (p: Plan): string => (p.origin === "week" ? `${t("День")} ${p.id.slice(5)}` : p.title);

function Week({ days, rows, onChange }: { days: Plan[]; rows: SessionRecord[]; onChange: () => void }) {
  const [wish, setWish] = useState<Wish>(WISH);
  const [open, setOpen] = useState(!days.length);
  const [failed, setFailed] = useState(false);
  const store = async (plans: Plan[], clean: boolean): Promise<void> => {
    try {
      if (clean) for (const p of days) await deletePlan(p.id);
      for (const p of plans) await savePlan(p);
      setOpen(false);
      onChange();
    } catch {
      setFailed(true);
    }
  };
  const options = <T extends string>(all: Record<T, string>): [T, string][] => (Object.entries(all) as [T, string][]).map(([k, v]) => [k, t(v)]);
  const next = days.map((p) => harder(p, rows));
  return (
    <>
      <div class="row"><h2 class="grow">{t("Личный план")}</h2>{days.length > 0 && !open && <Button icon="refresh" onClick={() => setOpen(true)}>{t("Составить заново")}</Button>}</div>
      {failed && <Notice kind="error">{t("Браузер не дал сохранить программу.")}</Notice>}
      {open && (
        <Card>
          <div class="split">
            <Select label={t("Цель")} value={wish.goal} options={options(GOALS)} onChange={(goal) => setWish({ ...wish, goal })} />
            <Select label={t("Опыт")} value={wish.level} options={options(LEVELS)} onChange={(level) => setWish({ ...wish, level })} />
            <Slider label={t("Дней в неделю")} value={wish.days} min={2} max={6} step={1} onChange={(d) => setWish({ ...wish, days: d })} />
            <Slider label={t("Минут за раз")} value={wish.minutes} min={10} max={45} step={5} onChange={(m) => setWish({ ...wish, minutes: m })} />
          </div>
          <div class="row"><Button kind="primary" icon="spark" onClick={() => void store(makeWeek(wish), true)}>{t("Составить план")}</Button>{days.length > 0 && <Button onClick={() => setOpen(false)}>{t("Отменить")}</Button>}</div>
          <p class="small muted">{t("План составляется по простым правилам и не учитывает здоровье. Если есть ограничения, посоветуйтесь с врачом или тренером.")}</p>
        </Card>
      )}
      {next.some(Boolean) && <Notice kind="ok" action={<Button icon="up" onClick={() => void store(next.filter((p) => p !== null), false)}>{t("Увеличить")}</Button>}>{t("Последние подходы выполнены полностью. Можно немного увеличить цель.")}</Notice>}
      {days.length > 0 && (
        <div class="grid wide">
          {days.map((p) => (
            <Card key={p.id}>
              <div class="row nowrap"><h3 class="grow">{dayTitle(p)}</h3><span class="muted small">≈ {planMinutes(p)} {t("мин")}</span></div>
              <ul class="plain">{p.exercises.map((e, i) => <li key={i}>{t(getExercise(e.exercise_id).name)}<b>{goal(e)}</b></li>)}</ul>
              <div class="row push"><Button kind="primary" icon="play" href={href("train", `plan-${p.id}`)}>{t("Запустить")}</Button><Button icon="edit" href={href("plan", p.id)}>{t("Изменить")}</Button></div>
            </Card>
          ))}
        </div>
      )}
    </>
  );
}

export function PlansScreen() {
  const [mine, setMine] = useState<Plan[]>([]);
  const [asking, setAsking] = useState<Plan | null>(null);
  const [week, setWeek] = useState<Plan[] | null>(null);
  const [rows, setRows] = useState<SessionRecord[]>([]);
  const load = (): void => void loadPlans().then((all) => {
    setMine(all.filter((p) => p.origin !== "week"));
    setWeek(all.filter((p) => p.origin === "week"));
  }, () => setWeek([]));
  useEffect(() => {
    load();
    void sessions().then(setRows, () => undefined);
  }, []);
  const card = (p: Plan, own: boolean) => {
    const sets = p.exercises.reduce((n, e) => n + e.sets, 0);
    return (
      <Card key={p.id}>
        <h2>{own ? p.title : t(p.title)}</h2>
        <p class="small muted">{plural(sets, "подход", "подхода", "подходов")}</p>
        {p.description && <p class="muted">{own ? p.description : t(p.description)}</p>}
        <ul class="plain">{p.exercises.map((e, i) => <li key={i}>{t(getExercise(e.exercise_id).name)}<b>{goal(e)}</b></li>)}</ul>
        <div class="row push">
          <Button kind="primary" icon="play" href={href("train", `plan-${p.id}`)}>{t("Запустить")}</Button>
          <Button icon={own ? "edit" : "copy"} href={href("plan", p.id)}>{own ? t("Изменить") : t("Копировать")}</Button>
          {own && <IconButton icon="trash" label={t("Удалить программу")} onClick={() => setAsking(p)} />}
        </div>
      </Card>
    );
  };
  return (
    <Page title={t("План")} actions={<Button icon="add" href={href("plan", "new")}>{t("Своя программа")}</Button>}>
      {week && <Week key={week.length} days={week} rows={rows} onChange={load} />}
      {mine.length > 0 && <><h2>{t("Мои программы")}</h2><div class="grid wide">{mine.map((p) => card(p, true))}</div></>}
      <h2>{t("Готовые примеры")}</h2>
      <div class="grid wide">{catalog.plans.map((p) => card(p, false))}</div>
      {asking && <Confirm title={t("Удалить программу?")} text={t("Выполненные тренировки останутся в истории.")} action={t("Удалить")} onNo={() => setAsking(null)} onYes={() => void deletePlan(asking.id).then(() => { setAsking(null); load(); })} />}
    </Page>
  );
}

const newItem = (id = "squat"): PlanItem => {
  const hold = getExercise(id).kind === "hold";
  return { exercise_id: id, sets: 3, reps: hold ? null : 10, hold_seconds: hold ? 30 : null, rest_seconds: 45 };
};

export function PlanScreen({ id }: { id: string }) {
  const [plan, setPlan] = useState<Plan | null>(null);
  const [problem, setProblem] = useState("");
  useEffect(() => {
    const fresh = (): string => crypto.randomUUID().replaceAll("-", "");
    if (id === "new") return setPlan({ id: fresh(), title: "", description: "", origin: "user", exercises: [newItem()] });
    const builtin = catalog.plans.find((p) => p.id === id);
    if (builtin) {
      return setPlan({ ...builtin, id: fresh(), title: `${t(builtin.title)} (${t("копия")})`, description: t(builtin.description), origin: "user" });
    }
    void loadPlans().then((rows) => {
      const found = rows.find((p) => p.id === id);
      if (found) setPlan(found);
      else go("plans");
    });
  }, [id]);
  if (!plan) return <Page title={t("Программа")} back={href("plans")}><p class="muted">{t("Загрузка…")}</p></Page>;
  const items = plan.exercises;
  const setItems = (exercises: PlanItem[]): void => setPlan({ ...plan, exercises });
  const change = (i: number, part: Partial<PlanItem>): void => setItems(items.map((e, n) => (n === i ? { ...e, ...part } : e)));
  const swap = (i: number, j: number): void => {
    const next = [...items];
    [next[i], next[j]] = [next[j]!, next[i]!];
    setItems(next);
  };
  const save = async (): Promise<void> => {
    const ready = { ...plan, title: plan.title.trim() };
    if (!ready.title) return setProblem(t("Введите название программы."));
    if (!validPlan(ready)) return setProblem(t("Проверьте числа: подходы, цель и отдых."));
    try {
      await savePlan(ready);
      go("plans");
    } catch {
      setProblem(t("Браузер не дал сохранить программу."));
    }
  };
  const number = (label: string, v: number, min: number, max: number, set: (v: number) => void) => (
    <label class="num">{label}<input type="number" inputMode="numeric" min={min} max={max} value={v} onInput={(e) => set(Math.min(max, Number(e.currentTarget.value)))} /></label>
  );
  return (
    <Page title={id === "new" ? t("Новая программа") : t("Программа")} back={href("plans")}>
      <input type="text" maxLength={80} placeholder={t("Название программы")} aria-label={t("Название программы")} value={plan.title} onInput={(e) => setPlan({ ...plan, title: e.currentTarget.value })} />
      {items.map((e, i) => {
        const hold = e.hold_seconds !== null;
        return (
          <Card key={i}>
            <div class="row nowrap">
              <select class="grow" aria-label={t("Упражнение")} value={e.exercise_id} onChange={(ev) => {
                const next = newItem(ev.currentTarget.value);
                change(i, next.hold_seconds !== null === hold ? { exercise_id: next.exercise_id } : { ...next, sets: e.sets, rest_seconds: e.rest_seconds });
              }}>
                {[...EXERCISES.values()].map((x) => <option key={x.id} value={x.id}>{t(x.name)}</option>)}
              </select>
              <IconButton icon="up" label={t("Выше")} disabled={i === 0} onClick={() => swap(i, i - 1)} />
              <IconButton icon="down" label={t("Ниже")} disabled={i === items.length - 1} onClick={() => swap(i, i + 1)} />
              <IconButton icon="trash" label={t("Убрать упражнение")} disabled={items.length === 1} onClick={() => setItems(items.filter((_, n) => n !== i))} />
            </div>
            <div class="nums">
              {number(t("Подходы"), e.sets, 1, 20, (v) => change(i, { sets: v }))}
              {hold ? number(t("Секунды"), e.hold_seconds!, 1, 1800, (v) => change(i, { hold_seconds: v })) : number(t("Повторения"), e.reps ?? 10, 1, 200, (v) => change(i, { reps: v }))}
              {number(t("Отдых, с"), e.rest_seconds, 0, 900, (v) => change(i, { rest_seconds: v }))}
            </div>
          </Card>
        );
      })}
      <div class="row"><Button icon="add" disabled={items.length >= 30} onClick={() => setItems([...items, newItem()])}>{t("Добавить упражнение")}</Button></div>
      {problem && <Notice kind="error">{problem}</Notice>}
      <div class="row"><Button kind="primary" icon="check" onClick={() => void save()}>{t("Сохранить")}</Button><Button href={href("plans")}>{t("Отменить")}</Button></div>
    </Page>
  );
}
