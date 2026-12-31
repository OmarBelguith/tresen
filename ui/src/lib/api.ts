import { told } from "./i18n";
import { createContext, use } from "react";

export type Mode = "off" | "draft" | "live";
export type Status = "agent" | "waiting" | "person" | "closed";
export type Stage = "new" | "talking" | "booked" | "won" | "lost";
export type Company = { id: number; name: string; slug: string; mode: Mode; timezone: string; demo_until: string; role: "owner" | "staff" };
export type Me = { id: number; name: string; email: string; companies: Company[] };
export type Contact = { id: number; name: string; email: string; phone: string; stage: Stage; notes: string; source: string; created_at: string; conversation?: number | null };
export type Detail = { move?: string; sources?: string[]; stopped?: string[]; objections?: string[]; approved_by?: string; name?: string; fact?: number };
export type Message = { id: number; author: "visitor" | "agent" | "person" | "draft"; text: string; detail: Detail; at: string };
export type Booking = { id: number; service: string; service_id: number; start: string; end: string; status: string; made_by: string; conversation_id: number | null };
export type Conversation = { id: number; status: Status; reason: string; channel: "chat" | "form" | "call"; language: string; updated_at: string; cost_usd: number; contact: Contact };
export type InboxItem = Conversation & { last: Message | null };
export type FullConversation = Conversation & { messages: Message[]; bookings: Booking[]; facts: Record<string, string> };
export type Service = { id?: number; name: string; minutes: number; price: string; details: string };
export type Fact = { id?: number; title: string; text: string };
export type Week = { elsewhere: [string, string][]; calendar_problem: string; hours: Record<string, [string, string][]>; closed: string[]; services: (Service & { id: number })[]; bookings: (Booking & { contact: Contact })[] };
export type Today = {
  waiting: { conversation: number; contact: Contact; asked: string; since: string; why: string; draft: boolean }[];
  appointments: { id: number; conversation: number | null; service: string; start: string; end: string; contact: Contact }[];
  to_learn: { conversation: number; asked: string; answer: string }[];
};
export type Settings = {
  name: string; slug: string; url: string; about: string; timezone: string; hours: Record<string, string[][]>; closed: string[]; parallel: number; notice_hours: number;
  mode: Mode; language: "en" | "de" | "fr"; privacy_url: string; keep_days: number; followup_hours: number; summary_at: string; cap_usd: number; services: Service[]; facts: Fact[]; spent_usd: number; mail_ready: boolean; unsent_mails: number;
  outside_ready: ("google" | "outlook")[]; outside: { kind: "google" | "outlook"; name: string; problem: string } | null;
};
export type Teammate = { id: number; name: string; email: string; role: string };

export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

export async function api<T = unknown>(path: string, method = "GET", body?: unknown): Promise<T> {
  const r = await fetch(`/api${path}`, {
    method, headers: { "x-tresen": "1", ...(body !== undefined && { "content-type": "application/json" }) }, body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const first = Array.isArray(data.detail) ? data.detail[0] : null;
    throw new ApiError(first ? `${first.loc.filter((x: unknown) => x !== "body").join(" ")}: ${first.msg}` : told(data.detail || "The server did not answer."), r.status);
  }
  return data;
}

type Desk = { me: Me; company: Company; choose: (id: number) => void; signOut: () => void };
export const DeskContext = createContext<Desk>(null!);
export const useDesk = () => use(DeskContext);
/** Calls for the company on screen. */
export function useMine() {
  const { company } = useDesk();
  return <T = unknown>(path: string, method?: string, body?: unknown) => api<T>(`/c/${company.id}${path}`, method, body);
}
