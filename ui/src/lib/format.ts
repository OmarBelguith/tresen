import { locale, t } from "./i18n";
import type { Contact } from "./api";

export const person = (c: Pick<Contact, "name" | "email" | "phone">) => c.name || c.email || c.phone || t("Visitor");

export function ago(iso: string) {
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return t("now");
  if (s < 3600) return t("{n}m", { n: Math.floor(s / 60) });
  if (s < 86400) return t("{n}h", { n: Math.floor(s / 3600) });
  return new Date(iso).toLocaleDateString(locale(), { day: "numeric", month: "short" });
}
export const at = (iso: string, timeZone: string, options: Intl.DateTimeFormatOptions) => new Date(iso).toLocaleString(locale(), { timeZone, ...options });
export const time = (iso: string, zone: string) => at(iso, zone, { hour: "2-digit", minute: "2-digit" });
export const day = (iso: string, zone: string) => at(iso, zone, { weekday: "short", day: "numeric", month: "short" });
export const dayTime = (iso: string, zone: string) => `${day(iso, zone)}, ${time(iso, zone)}`;

/** A calendar day as YYYY-MM-DD, in the browser's own time. */
export const isoDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
export function addDays(d: Date, days: number) { const next = new Date(d); next.setDate(next.getDate() + days); return next; }
export function mondayOf(d: Date) { const m = new Date(d); m.setHours(12, 0, 0, 0); return addDays(m, -((m.getDay() + 6) % 7)); }

const HUES = [262, 160, 40, 330, 205, 295, 85, 15];
export const hueAt = (i: number) => HUES[((i % HUES.length) + HUES.length) % HUES.length];
export const hueOf = (text: string) => hueAt([...text].reduce((sum, c) => Math.imul(sum ^ c.charCodeAt(0), 16777619) >>> 0, 2166136261) >>> 13);
