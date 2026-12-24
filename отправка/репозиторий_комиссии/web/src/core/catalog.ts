/** Данные, выгруженные из кода Python (scripts/export_web.py). Порогов и текстов в веб-версии нет. */
import raw from "../generated/catalog.json";

export type Unit = "deg" | "deg/s" | "s" | "ratio" | "percent";
export type Side = "left" | "right" | "both" | "none";
export type View = "side" | "front" | "oblique" | "any" | "unknown";
export type Params = Record<string, number>;

export interface ParamSpec {
  label: string;
  default: number;
  min: number;
  max: number;
  unit: Unit;
}

export interface ChannelSpec {
  name: string;
  side: Side;
  kind: "measure" | "plank" | "jack";
  measure?: string;
}

export interface RuleSpec {
  type:
    | "AmplitudeRule"
    | "SymmetryRule"
    | "TempoRule"
    | "SustainedRangeRule"
    | "AlternationRule"
    | "CoordinationRule";
  code: string;
  summary: string;
  unit: Unit;
  param?: string;
  measure?: string;
  min_param?: string | null;
  max_param?: string | null;
  sustain_s?: number;
  first?: string;
  second?: string;
}

export interface Exercise {
  id: string;
  name: string;
  category: string;
  description: string;
  kind: "repetition" | "hold";
  views: View[];
  requirement: { joints: string[]; both: boolean };
  params: Record<string, ParamSpec>;
  config_hash: string;
  channels: ChannelSpec[];
  machine: { type: "cycle" | "hold"; unit: Unit };
  rules: RuleSpec[];
  measurements: string[];
  primary: string;
  preparation: string[];
  limitations: string[];
  merge_sides: boolean;
  lead_leg: boolean;
  phases: Record<string, string>;
}

export interface Template {
  category: string;
  title: string;
  text: string;
  priority: number;
}

export interface PlanItem {
  exercise_id: string;
  sets: number;
  reps: number | null;
  hold_seconds: number | null;
  rest_seconds: number;
}

export interface Plan {
  id: string;
  title: string;
  description: string;
  origin: string;
  exercises: PlanItem[];
}

export interface ModelSpec {
  id: string;
  title: string;
  version: string;
  url: string;
  sha256: string;
  size: number;
}

export interface Catalog {
  version: string;
  config_version: number;
  exercises: Exercise[];
  templates: Record<string, Template>;
  status_codes: Record<string, string>;
  labels: Record<string, Record<string, string>>;
  plans: Plan[];
  models: Record<string, ModelSpec>;
  en: Record<string, string>;
  icons: Record<string, string>;
  logo: string;
}

export const catalog = raw as unknown as Catalog;
export const EXERCISES = new Map(catalog.exercises.map((e) => [e.id, e]));

export function getExercise(id: string): Exercise {
  const found = EXERCISES.get(id);
  if (!found) throw new Error(`неизвестное упражнение: ${id}`);
  return found;
}

export function defaults(ex: Exercise): Params {
  return Object.fromEntries(Object.entries(ex.params).map(([k, p]) => [k, p.default]));
}

export function eventTitle(code: string): string {
  return catalog.templates[code]?.title ?? code;
}
