import { useEffect, useState } from "preact/hooks";
import { catalog, EXERCISES, getExercise, type Plan, type PlanItem } from "../../core/catalog";
import { deletePlan, plans as loadPlans, savePlan, validPlan } from "../../app/db";
import { plural, t } from "../../app/i18n";
import { go, href } from "../../app/router";
import { Button, Card, Confirm, IconButton, Notice, Page } from "../kit";

const goal = (e: PlanItem): string => `${e.sets} × ${e.hold_seconds !== null ? `${e.hold_seconds} ${t("с")}` : e.reps}`;

export function PlansScreen() {
  const [mine, setMine] = useState<Plan[]>([]);
  const [asking, setAsking] = useState<Plan | null>(null);
  const load = (): void => void loadPlans().then(setMine, () => setMine([]));
  useEffect(load, []);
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
    <Page title={t("Программы")} actions={<Button icon="add" href={href("plan", "new")}>{t("Создать")}</Button>}>
      {mine.length > 0 && <><h2>{t("Мои программы")}</h2><div class="grid wide">{mine.map((p) => card(p, true))}</div><h2>{t("Готовые примеры")}</h2></>}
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
