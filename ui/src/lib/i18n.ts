import { useSyncExternalStore } from "react";
import { de, fromServer } from "./de";

export type Text = keyof typeof de;
export type Language = "en" | "de";
export const LANGUAGES: [Language, string][] = [["en", "English"], ["de", "Deutsch"]];

let now: Language = (localStorage.getItem("tresen:language") as Language) || (navigator.language.toLowerCase().startsWith("de") ? "de" : "en");
const waiting = new Set<() => void>();
document.documentElement.lang = now;
export const language = () => now;
export function setLanguage(next: Language) { localStorage.setItem("tresen:language", next); document.documentElement.lang = now = next; waiting.forEach((f) => f()); }
/** Whoever calls this is drawn again, with everything inside, when the person changes the language. */
export const useLanguage = () => useSyncExternalStore((f) => { waiting.add(f); return () => waiting.delete(f); }, language);

/** A text of the dashboard in the person's language. The English text is its name. */
export const t = (text: Text, values: Record<string, string | number> = {}) =>
  (now === "de" ? de[text] : text.replace(/\|.*/, "")).replace(/\{(\w+)\}/g, (_, key) => String(values[key]));

/** A text the server wrote. */
export function told(text: string): string {
  const found = now === "de" && fromServer.find(([pattern]) => pattern.test(text));
  return found ? found[1].replace(/\$(\d)/g, (_, i) => told(found[0].exec(text)![Number(i)])) : text;
}

let american = false;
/** English in an American time zone means 2:00 PM and Jan 6. */
export function setZone(zone: string) { american = /^(America|US)\/|^Pacific\/Honolulu$/.test(zone); }
export const locale = () => (now === "de" ? "de-DE" : american ? "en-US" : "en-GB");
export const money = (usd: number, digits = 2) => usd.toLocaleString(now === "de" ? "de-DE" : "en-US", { style: "currency", currency: "USD", minimumFractionDigits: 0, maximumFractionDigits: digits });
