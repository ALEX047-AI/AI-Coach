import { useRef, useState } from "preact/hooks";
import { catalog } from "../../core/catalog";
import { backup, restore, wipe } from "../../app/db";
import { canSpeak, giveFile, say } from "../../app/device";
import { plural, t } from "../../app/i18n";
import { href } from "../../app/router";
import { settings, update } from "../../app/settings";
import { useStore } from "../../app/store-signal";
import { Button, Card, Confirm, Icon, Notice, Page, Select, Switch } from "../kit";

export function SettingsScreen() {
  const s = useStore(settings);
  const [asking, setAsking] = useState(false);
  const [note, setNote] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const file = useRef<HTMLInputElement>(null);
  const load = async (f: File | undefined): Promise<void> => {
    if (!f) return;
    try {
      const n = await restore(await f.text());
      setNote({ kind: "ok", text: `${t("Восстановлено")}: ${plural(n.sessions, "подход", "подхода", "подходов")}, ${plural(n.plans, "программа", "программы", "программ")}` });
    } catch {
      setNote({ kind: "error", text: t("Это не резервная копия AI-Coach или файл повреждён. Данные не изменены.") });
    }
    if (file.current) file.current.value = "";
  };
  return (
    <Page title={t("Настройки")} phoneBack={href("home")}>
      <Card title={t("Внешний вид и язык")}>
        <Select label={t("Язык")} value={s.language} options={[["ru", "Русский"], ["en", "English"]]} onChange={(language) => update({ language })} />
        <Select label={t("Тема")} value={s.theme} options={[["dark", t("Тёмная")], ["light", t("Светлая")], ["auto", t("Как в системе")]]} onChange={(theme) => update({ theme })} />
      </Card>
      <Card title={t("Тренировка")}>
        <Select label={t("Камера")} value={s.facing} options={[["user", t("Передняя или веб-камера")], ["environment", t("Задняя")]]} onChange={(facing) => update({ facing })} />
        <Select label={t("Модель распознавания")} note={t("Полная точнее, но требует более мощного устройства.")} value={s.model} options={[["pose_landmarker_lite", t("Быстрая")], ["pose_landmarker_full", t("Полная")]]} onChange={(model) => update({ model })} />
        <Select label={t("Отсчёт перед подходом")} value={String(s.countdown)} options={["0", "3", "5", "10"].map((v) => [v, `${v} ${t("с")}`])} onChange={(v) => update({ countdown: Number(v) })} />
        <Select label={t("Цель на неделю")} value={String(s.weekGoal)} options={[["0", t("Без цели")], ...[1, 2, 3, 4, 5, 6, 7].map((n): [string, string] => [String(n), plural(n, "день", "дня", "дней")])]} onChange={(v) => update({ weekGoal: Number(v) })} />
        <Switch label={t("Завершать подход, когда я вышел из кадра")} checked={s.autoFinish} onChange={(autoFinish) => update({ autoFinish })} />
        <Switch label={t("Голос")} note={canSpeak() ? t("Счёт и короткие подсказки вслух, голосом вашей системы.") : t("Этот браузер не умеет говорить.")} checked={s.voice && canSpeak()} onChange={(voice) => { update({ voice }); if (voice) say(t("Голосовые подсказки работают")); }} />
      </Card>
      <Card title={t("Приватность")}>
        <ul class="steps">
          <li>{t("Кадры камеры обрабатываются на устройстве, не записываются и не отправляются.")}</li>
          <li>{t("Учётной записи, рекламы и сбора статистики нет.")}</li>
          <li>{t("История хранится только на этом устройстве, поэтому делайте копию. Трёхмерные записи подходов (движение точек тела без изображения) в копию не входят.")}</li>
        </ul>
      </Card>
      <Card title={t("Данные")}>
        {note && <Notice kind={note.kind}>{note.text}</Notice>}
        <input ref={file} type="file" accept="application/json,.json" hidden onChange={(e) => void load(e.currentTarget.files?.[0])} />
        <div class="row">
          <Button icon="download" onClick={() => void backup().then((text) => giveFile(`ai-coach-${new Date().toISOString().slice(0, 10)}.json`, text, "application/json"))}>{t("Сохранить копию")}</Button>
          <Button icon="refresh" onClick={() => file.current?.click()}>{t("Восстановить из копии")}</Button>
          <Button icon="trash" kind="danger" onClick={() => setAsking(true)}>{t("Удалить всё")}</Button>
        </div>
      </Card>
      <Card><a class="line" href={href("help")}><Icon name="help" /><span class="grow">{t("Справка и ограничения")}<small>AI-Coach {catalog.version}</small></span><Icon name="forward" /></a></Card>
      {asking && <Confirm title={t("Удалить историю и программы?")} text={t("Все подходы и ваши программы будут удалены с этого устройства без возможности восстановления.")} action={t("Удалить всё")} onNo={() => setAsking(false)} onYes={() => void wipe().then(() => { setAsking(false); setNote({ kind: "ok", text: t("Данные удалены.") }); })} />}
    </Page>
  );
}
