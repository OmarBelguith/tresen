import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpenIcon, BotIcon, BuildingIcon, CalendarDaysIcon, CheckIcon, ClockIcon, CodeIcon, CopyIcon, ExternalLinkIcon, GaugeIcon, type LucideIcon, KeyRoundIcon, MailWarningIcon, MoreHorizontalIcon, PenLineIcon, PlusIcon, PowerOffIcon, ShieldCheckIcon, Trash2Icon, UsersIcon, WrenchIcon, ZapIcon } from "lucide-react";
import { type ComponentProps, type ReactNode, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Face, useChange } from "@/components/bits";
import { Sure } from "@/components/sure";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { api, type Settings, type Teammate, useDesk, useMine } from "@/lib/api";
import { clock, readClock } from "@/lib/format";
import { locale, money, told, type Text, t } from "@/lib/i18n";
import { cn } from "@/lib/utils";

const DAYS: Record<string, Text> = { mon: "Monday", tue: "Tuesday", wed: "Wednesday", thu: "Thursday", fri: "Friday", sat: "Saturday", sun: "Sunday" };
const SECTIONS: [string, Text, LucideIcon][] = [
  ["agent", "Agent", BotIcon], ["company", "Company", BuildingIcon], ["services", "Services", WrenchIcon], ["answers", "Answers", BookOpenIcon],
  ["hours", "Opening hours", ClockIcon], ["limits", "Limits", GaugeIcon], ["privacy", "Privacy", ShieldCheckIcon], ["calendar", "Calendar", CalendarDaysIcon], ["website", "Your website", CodeIcon], ["team", "Team", UsersIcon],
];
const MORNING = ["05:00", "05:30", "06:00", "06:30", "07:00", "07:30", "08:00", "08:30", "09:00"];
const SAVED = ["name", "about", "timezone", "hours", "closed", "parallel", "notice_hours", "mode", "followup_hours", "summary_at", "cap_usd", "services", "facts", "language", "privacy_url", "keep_days"] as const;
/** The part a person can change, and with it the test for unsaved changes. */
const picked = (s: Settings) => Object.fromEntries(SAVED.map((k) => [k, s[k]]));

/** Closed days are stored as 2027-01-31. A German reads and writes 31.01.2027, an American 01/31/2027, and all three are understood. */
const shownDay = (d: string) => d.replace(/^(\d{4})-(\d\d)-(\d\d)$/, ({ "de-DE": "$3.$2.$1", "en-US": "$2/$3/$1" } as Record<string, string>)[locale()] ?? "$&");
const isoOf = (year: string, month: string, day: string) => `${year}-${month.padStart(2, "0")}-${day.padStart(2, "0")}`;
const readDay = (d: string) => d.trim().replace(/^(\d{1,2})\.(\d{1,2})\.(\d{4})$/, (_, day, month, year) => isoOf(year, month, day)).replace(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/, (_, month, day, year) => isoOf(year, month, day));

export function Setup() {
  const { company } = useDesk(), mine = useMine(), client = useQueryClient();
  const settings = useQuery({ queryKey: ["settings", company.id], queryFn: () => mine<Settings>("/settings"), refetchOnWindowFocus: false });
  const [s, setS] = useState<Settings | null>(null);
  useEffect(() => { if (settings.data && !s) setS(settings.data); }, [settings.data, s]);
  const save = useChange(() => mine("/settings", "PUT", picked(s!)).then(async () => { // new entries have an id now
    const fresh = await mine<Settings>("/settings");
    client.setQueryData(["settings", company.id], fresh); setS(fresh); toast.success(t("Saved"));
  }));
  const [asking, setAsking] = useState(false);
  const changed = !!s && !!settings.data && JSON.stringify(picked(s)) !== JSON.stringify(picked(settings.data));
  useEffect(() => {
    if (!changed) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    addEventListener("beforeunload", warn);
    return () => removeEventListener("beforeunload", warn);
  }, [changed]);
  if (!s) return null;

  const set = (part: Partial<Settings>) => setS({ ...s, ...part });
  const jump = (key: string) => document.getElementById(`s-${key}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
  const before = settings.data?.keep_days || Infinity, erasesMore = s.keep_days > 0 && s.keep_days < before;
  const used = s.cap_usd ? Math.min(100, (s.spent_usd / s.cap_usd) * 100) : 100;

  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center gap-2 border-b px-4 py-2.5">
        <h1 className="text-base font-semibold tracking-tight">{t("Front desk")}</h1>
        {changed && <span className="rounded-full bg-ask px-2 py-0.5 text-xs font-medium text-ask-foreground max-sm:hidden">{t("Not saved yet")}</span>}
        <div className="ml-auto flex gap-2">
          <Button asChild variant="outline" size="sm"><a href={`/chat/${s.slug}`} target="_blank" rel="noreferrer"><ExternalLinkIcon />{t("Try the chat")}</a></Button>
          {company.role === "owner" && <Button form="setup" size="sm" disabled={!changed || save.isPending}>{t("Save")}</Button>}
        </div>
      </header>
      <div className="flex min-h-0 flex-1">
        <nav aria-label={t("Sections")} className="hidden w-48 shrink-0 space-y-0.5 border-r p-3 lg:block">
          {SECTIONS.filter(([key]) => key !== "calendar" || !company.demo_until).map(([key, label, Icon]) => <button key={key} type="button" onClick={() => jump(key)} className="flex h-8 w-full items-center gap-2.5 rounded-lg px-2.5 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"><Icon className="size-4" />{t(label)}</button>)}
        </nav>
        <div className="thin-scroll min-w-0 flex-1 overflow-y-auto bg-canvas/50">
          <div className="mx-auto max-w-3xl space-y-4 p-4 md:p-6">
          <form id="setup" onSubmit={(e) => { e.preventDefault(); if (erasesMore) setAsking(true); else save.mutate(); }}><fieldset disabled={company.role !== "owner"} className="space-y-4">
            {!s.mail_ready && <p className="flex gap-2.5 rounded-xl bg-ask px-4 py-3 text-ask-foreground"><MailWarningIcon className="mt-0.5 size-4 shrink-0" />{t("No mail server is connected, so confirmations and follow-ups are not emailed.")}{s.unsent_mails ? ` ${t("{n} were not sent.", { n: s.unsent_mails })}` : ""}</p>}

            <Section id="agent" title={t("What may the agent do?")}>
              <div className="grid gap-3 sm:grid-cols-3" role="radiogroup" aria-label={t("What may the agent do?")}>
                <Choice icon={PowerOffIcon} title={t("Off")} on={s.mode === "off"} pick={() => set({ mode: "off" })}>{t("The agent does nothing. Every message goes straight to your team.")}</Choice>
                <Choice icon={PenLineIcon} title={t("Draft")} on={s.mode === "draft"} pick={() => set({ mode: "draft" })}>{t("The agent prepares every answer and booking. Your team approves each one.")}</Choice>
                <Choice icon={ZapIcon} title={t("Live")} on={s.mode === "live"} pick={() => set({ mode: "live" })}>{t("The agent answers and books by itself. It hands over when it is unsure.")}</Choice>
              </div>
            </Section>

            <Section id="company" title={t("Company")}>
              <Field label={t("Name")}><Input required maxLength={120} value={s.name} onChange={(e) => set({ name: e.target.value })} /></Field>
              <Field label={t("About")} hint={t("What you do, where you are, how to reach you.")}><Textarea rows={3} maxLength={1000} value={s.about} onChange={(e) => set({ about: e.target.value })} /></Field>
              <Field label={t("Language of the chat window")} hint={t("The agent answers in the language a customer writes in.")}>
                <Select value={s.language} onValueChange={(language: Settings["language"]) => set({ language })}><SelectTrigger className="w-full sm:w-56"><SelectValue /></SelectTrigger>
                  <SelectContent><SelectItem value="en">English</SelectItem><SelectItem value="de">Deutsch</SelectItem><SelectItem value="fr">Français</SelectItem></SelectContent></Select>
              </Field>
            </Section>

            <Section id="services" title={t("Services")} text={t("What people can book.")}>
              <Rows items={s.services} onChange={(services) => set({ services })} blank={{ name: "", minutes: 30, price: "", details: "" }} add={t("Add service")} name={(x) => x.name}
                draw={(x, change) => (
                  <div className="grid gap-2 sm:grid-cols-[1fr_6.5rem_9rem]">
                    <Input aria-label={t("Service")} placeholder={t("Service")} required value={x.name} onChange={(e) => change({ name: e.target.value })} className="font-medium" />
                    <Unit unit={t("min")}><Input aria-label={t("Minutes")} type="number" min={5} max={600} required value={x.minutes} onChange={(e) => change({ minutes: Number(e.target.value) })} /></Unit>
                    <Input aria-label={t("Price")} placeholder={t("Price")} value={x.price} onChange={(e) => change({ price: e.target.value })} />
                    <Input aria-label={t("Details")} placeholder={t("Details, for example what is included")} value={x.details} onChange={(e) => change({ details: e.target.value })} className="sm:col-span-3" />
                  </div>
                )} />
            </Section>

            <Section id="answers" title={t("What the agent knows")} text={t("It answers only from here. Anything else goes to your team.")}>
              <Rows items={s.facts} onChange={(facts) => set({ facts })} blank={{ title: "", text: "" }} add={t("Add answer")} name={(x) => x.title}
                draw={(x, change) => (
                  <div className="grid gap-2">
                    <Input aria-label={t("Topic")} placeholder={t("Topic")} required value={x.title} onChange={(e) => change({ title: e.target.value })} className="font-medium" />
                    <Textarea aria-label={t("Answer")} placeholder={t("Answer")} required value={x.text} onChange={(e) => change({ text: e.target.value })} className="min-h-10" />
                  </div>
                )} />
            </Section>

            <Section id="hours" title={t("Opening hours")} text={t("Leave a day empty when you are closed.")}>
              <div className="divide-y rounded-lg border">
                {Object.entries(DAYS).map(([key, label]) => <Hours key={key} label={t(label)} spans={s.hours[key] || []} onChange={(spans) => set({ hours: { ...s.hours, [key]: spans } })} />)}
              </div>
              <Field label={t("Closed days")} hint={t("Holidays and time off, for example {a}, {b}.", { a: shownDay("2027-01-01"), b: shownDay("2027-03-26") })}><Typed value={s.closed} show={(x) => x.map(shownDay).join(", ")} read={(x) => x.split(",").map(readDay).filter(Boolean)} onChange={(closed) => set({ closed })} /></Field>
              <div className="grid gap-4 sm:grid-cols-3">
                <Field label={t("Time zone")}><Input required value={s.timezone} onChange={(e) => set({ timezone: e.target.value })} /></Field>
                <Field label={t("Appointments at once")}><Input type="number" min={1} max={50} required value={s.parallel} onChange={(e) => set({ parallel: Number(e.target.value) })} /></Field>
                <Field label={t("Shortest notice")}><Unit unit={t("hours")}><Input type="number" min={0} max={720} required value={s.notice_hours} onChange={(e) => set({ notice_hours: Number(e.target.value) })} /></Unit></Field>
              </div>
            </Section>

            <Section id="limits" title={t("Limits")}>
              <div className="space-y-2 rounded-lg border p-3">
                <p className="flex justify-between"><span className="font-medium">{t("AI cost this month")}</span><span className="tabular-nums">{money(s.spent_usd, 3)} <span className="text-muted-foreground">{t("of {amount}", { amount: money(s.cap_usd) })}</span></span></p>
                <div className="h-1.5 overflow-hidden rounded-full bg-muted"><i style={{ width: `${used}%` }} className={cn("block h-full rounded-full", used > 80 ? "bg-ask-solid" : "bg-primary")} /></div>
                <p className="text-xs text-muted-foreground">{t("When it runs out, your team gets the messages.")}</p>
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label={t("Monthly AI budget")}><Unit unit="USD"><Input type="number" min={0} step="any" required value={s.cap_usd} onChange={(e) => set({ cap_usd: Number(e.target.value) })} /></Unit></Field>
                <Field label={t("Follow up after silence")} hint={t("One email to people who asked but did not book. 0 turns it off.")}><Unit unit={t("hours")}><Input type="number" min={0} max={720} required value={s.followup_hours} onChange={(e) => set({ followup_hours: Number(e.target.value) })} /></Unit></Field>
                <Field label={t("Morning email")} hint={t("Who waits, who comes today and what the agent could learn, on days you are open. Goes to the owner.")}>
                  <Select value={s.summary_at || "off"} onValueChange={(at) => set({ summary_at: at === "off" ? "" : at })}><SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                    <SelectContent><SelectItem value="off">{t("Off")}</SelectItem>{[...new Set([...MORNING, ...(s.summary_at ? [s.summary_at] : [])])].sort().map((at) => <SelectItem key={at} value={at}>{clock(at)}</SelectItem>)}</SelectContent></Select>
                </Field>
              </div>
            </Section>

            <Section id="privacy" title={t("Privacy")} text={t("Visitors always see that an AI answers first.")}>
              <Field label={t("Link to your privacy policy")} hint={s.privacy_url ? t("Shown at the top of the chat.") : t("Add it before you put the chat on your website.")}><Input type="url" pattern="https?://\S+" placeholder="https://" maxLength={500} value={s.privacy_url} onChange={(e) => set({ privacy_url: e.target.value.trim() })} /></Field>
              <Field label={t("Erase people after")} hint={t("Counted from their last message or appointment. Everything about them is erased for good. 0 keeps them until you erase them.")}><Unit unit={t("days")}><Input type="number" min={0} max={3650} required value={s.keep_days} onChange={(e) => set({ keep_days: Number(e.target.value) })} /></Unit></Field>
            </Section>
          </fieldset></form>
          {!company.demo_until && <OutsideCalendar s={settings.data ?? s} />}<Website s={s} /><Team /><Password />
          <AlertDialog open={asking} onOpenChange={setAsking}><AlertDialogContent>
            <AlertDialogHeader><AlertDialogTitle>{t("Erase people after {n} days?", { n: s.keep_days })}</AlertDialogTitle><AlertDialogDescription>{t("Everyone without a message or appointment in the last {n} days is erased within the hour, and later ones as they reach that age. This cannot be undone.", { n: s.keep_days })}</AlertDialogDescription></AlertDialogHeader>
            <AlertDialogFooter><AlertDialogCancel>{t("Back")}</AlertDialogCancel><AlertDialogAction variant="destructive" onClick={() => save.mutate()}>{t("Save and erase")}</AlertDialogAction></AlertDialogFooter>
          </AlertDialogContent></AlertDialog>
          </div>
        </div>
      </div>
    </div>
  );
}

function Section({ id, title, text, children }: { id: string; title: string; text?: string; children: ReactNode }) {
  return (
    <section id={`s-${id}`} className="scroll-mt-4 space-y-4 rounded-xl border bg-card p-4 shadow-xs md:p-5">
      <div><h2 className="font-semibold">{title}</h2>{text && <p className="mt-0.5 text-muted-foreground">{text}</p>}</div>
      {children}
    </section>
  );
}
const Field = ({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) => (
  <label className="block space-y-1.5"><span className="block font-medium">{label}</span>{children}{hint && <span className="block text-xs text-muted-foreground">{hint}</span>}</label>
);
const Unit = ({ unit, children }: { unit: string; children: ReactNode }) => <span className="relative block [&_input]:pr-13">{children}<span className="pointer-events-none absolute top-2 right-3 text-muted-foreground">{unit}</span></span>;

function Choice({ icon: Icon, title, on, pick, children }: { icon: LucideIcon; title: string; on: boolean; pick: () => void; children: ReactNode }) {
  return (
    <button type="button" role="radio" aria-checked={on} onClick={pick} className="relative rounded-xl border p-4 text-left transition-all hover:border-input aria-checked:border-primary aria-checked:bg-agent/60 aria-checked:ring-1 aria-checked:ring-primary">
      <Icon className={cn("mb-2 size-5", on ? "text-primary" : "text-muted-foreground")} /><b className="block font-semibold">{title}</b><span className="mt-0.5 block text-muted-foreground">{children}</span>
      {on && <CheckIcon className="absolute top-4 right-4 size-4 text-primary" />}
    </button>
  );
}

function Rows<T extends { id?: number }>({ items, onChange, blank, add, draw, name }: { items: T[]; onChange: (items: T[]) => void; blank: T; add: string; draw: (x: T, change: (part: Partial<T>) => void) => ReactNode; name: (x: T) => string }) {
  const box = useRef<HTMLDivElement>(null), count = useRef(items.length);
  useEffect(() => { if (items.length > count.current) box.current?.querySelector<HTMLInputElement>(":scope > div:last-of-type input")?.focus(); count.current = items.length; }, [items.length]);
  return (
    <div ref={box} className="space-y-2.5">
      {items.map((x, i) => (
        <div key={x.id ?? `new-${i}`} className="flex items-start gap-1.5 rounded-lg border bg-muted/50 p-2.5">
          <div className="min-w-0 flex-1 [&_input]:bg-background [&_textarea]:bg-background">{draw(x, (part) => onChange(items.map((y, j) => (j === i ? { ...y, ...part } : y))))}</div>
          <Button type="button" variant="ghost" size="icon" className="text-muted-foreground hover:text-destructive" aria-label={t("Remove {name}", { name: name(x) || t("entry") })} onClick={() => onChange(items.filter((_, j) => j !== i))}><Trash2Icon /></Button>
        </div>
      ))}
      <Button type="button" variant="outline" size="sm" onClick={() => onChange([...items, { ...blank }])}><PlusIcon />{add}</Button>
    </div>
  );
}

function Hours({ label, spans, onChange }: { label: string; spans: string[][]; onChange: (spans: string[][]) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-2 px-3 py-2">
      <span className="w-24 font-medium">{label}</span>
      {!spans.length && <span className="text-muted-foreground">{t("Closed|hours")}</span>}
      {spans.map(([from, to], i) => {
        const change = (span: string[]) => onChange(spans.map((x, j) => (j === i ? span : x)));
        return (
          <span key={i} className="flex items-center gap-1 rounded-lg border bg-background pr-1 pl-1.5 [&_input]:h-7 [&_input]:w-14 [&_input]:border-0 [&_input]:bg-transparent [&_input]:px-1 [&_input]:text-center [&_input]:tabular-nums [&_input]:shadow-none">
            <Clock label={t("{day} from", { day: label })} value={from} onChange={(t) => change([t, to])} /><span className="text-muted-foreground">–</span><Clock label={t("{day} until", { day: label })} value={to} onChange={(t) => change([from, t])} />
            <button type="button" aria-label={t("Remove {from} to {to} on {day}", { from: clock(from), to: clock(to), day: label })} onClick={() => onChange(spans.filter((_, j) => j !== i))} className="p-1 text-muted-foreground hover:text-destructive"><Trash2Icon className="size-3.5" /></button>
          </span>
        );
      })}
      <Button type="button" variant="ghost" size="icon-sm" className="ml-auto text-muted-foreground" aria-label={t("Add hours on {day}", { day: label })} onClick={() => onChange([...spans, spans.length ? ["14:00", "18:00"] : ["09:00", "17:00"]])}><PlusIcon /></Button>
    </div>
  );
}
/** A plain text time, because the browser's own field follows the computer and not the company. */
const Clock = ({ label, value, onChange }: { label: string; value: string; onChange: (t: string) => void }) => (
  <Typed aria-label={label} value={value} show={clock} read={readClock} pattern="([01]?\d|2[0-4]):[0-5]\d|(0?[1-9]|1[0-2])(:[0-5]\d)? ?[aApP]\.?[mM]\.?" title={t("For example {time}", { time: clock("09:00") })} required onChange={onChange} className={locale() === "en-US" ? "w-19!" : undefined} />
);

/** A list written as text. It keeps what was typed until the person leaves the field. */
function Typed<T>({ value, show, read, onChange, ...props }: { value: T; show: (v: T) => string; read: (t: string) => T; onChange: (v: T) => void } & Omit<ComponentProps<"input">, "value" | "onChange">) {
  const [text, setText] = useState<string | null>(null);
  return <Input {...props} value={text ?? show(value)} onChange={(e) => { setText(e.target.value); onChange(read(e.target.value)); }} onBlur={() => setText(null)} />;
}

const OUTSIDE: Record<"google" | "outlook", { name: Text; connect: Text; disconnect: Text; connected: Text; not_allowed: Text; guide: string }> = {
  google: { name: "Google Calendar", connect: "Connect Google Calendar", disconnect: "Disconnect Google Calendar?", connected: "Google Calendar is connected.", guide: "google-calendar.md",
    not_allowed: "Google did not get your permission. Please try again and tick the box for the calendar." },
  outlook: { name: "Outlook", connect: "Connect Outlook", disconnect: "Disconnect Outlook?", connected: "Outlook is connected.", guide: "outlook-calendar.md",
    not_allowed: "Microsoft did not get your permission. In some companies an administrator has to allow it first." },
};
type Kind = keyof typeof OUTSIDE;
const KINDS = Object.keys(OUTSIDE) as Kind[];
function OutsideCalendar({ s }: { s: Settings }) {
  const { company } = useDesk(), mine = useMine(), owner = company.role === "owner", on = s.outside && { ...s.outside, ...OUTSIDE[s.outside.kind], title: s.outside.name };
  const connect = useChange((kind: Kind) => mine<{ url: string }>(`/outside/${kind}`, "POST").then(({ url }) => { location.href = url; }));
  const disconnect = useChange(() => mine("/outside", "DELETE"));
  useEffect(() => { // Google and Microsoft send the owner back to /?google=connected#/setup
    const asked = new URLSearchParams(location.search), kind = KINDS.find((k) => asked.has(k));
    if (!kind) return;
    const back = asked.get(kind);
    history.replaceState(null, "", "/#/setup");
    if (back === "connected") toast.success(t(OUTSIDE[kind].connected)); else toast.error(t(back === "not_allowed" ? OUTSIDE[kind].not_allowed : "That did not work. Please try again."));
    document.getElementById("s-calendar")?.scrollIntoView({ block: "start" });
  }, []);
  return (
    <Section id="calendar" title={t("Your calendar")} text={t("When you are busy there, nobody can book here. Appointments from here appear there.")}>
      {on ? (
        <div className="flex flex-wrap items-center gap-3 rounded-lg border p-3">
          <span className={cn("size-2.5 shrink-0 rounded-full", on.problem ? "bg-ask-solid" : "bg-good-solid")} />
          <span className="min-w-0 flex-1"><b className="block truncate font-medium">{on.title || t(on.name)}</b><span className="block text-muted-foreground">{on.problem ? told(on.problem) : `${t(on.name)}: ${t("Connected")}`}</span></span>
          {owner && on.problem && s.outside_ready.includes(on.kind) && <Button type="button" size="sm" disabled={connect.isPending} onClick={() => connect.mutate(on.kind)}>{t("Connect again")}</Button>}
          {owner && <Sure title={t(on.disconnect)} text={t("Its busy times no longer block bookings. Appointments that are already there stay.")} yes={t("Disconnect")} onYes={() => disconnect.mutate()}><Button type="button" size="sm" variant="outline">{t("Disconnect")}</Button></Sure>}
        </div>
      ) : s.outside_ready.length ? owner && <div className="flex flex-wrap gap-2">{s.outside_ready.map((k) => <Button key={k} type="button" variant="outline" disabled={connect.isPending} onClick={() => connect.mutate(k)}><CalendarDaysIcon />{t(OUTSIDE[k].connect)}</Button>)}</div>
        : <p className="text-muted-foreground">{t("Not set up on this server yet.")} {t("How to set it up")}: {KINDS.map((k, i) => <span key={k}>{i > 0 && ", "}<a className="underline underline-offset-4" href={`https://github.com/OmarBelguith/tresen/blob/main/docs/${OUTSIDE[k].guide}`} target="_blank" rel="noreferrer">{t(OUTSIDE[k].name)}</a></span>)}</p>}
      <p className="text-xs text-muted-foreground">{t("Only times are read, never titles. An entry takes one place, a whole day closes the day. Move or cancel appointments here, not there.")}</p>
    </Section>
  );
}

function Website({ s }: { s: Settings }) {
  const snippet = `<script src="${s.url}/widget.js" data-company="${s.slug}"${{ en: "", de: ' data-label="Fragen? Chat"', fr: ' data-label="Une question ?"' }[s.language]} async></script>`;
  return (
    <Section id="website" title={t("On your website")} text={t("Paste this before the closing body tag.")}>
      <div className="flex items-center gap-2 rounded-lg bg-[oklch(0.24_0.03_264)] p-2 pl-4 text-white"><code className="thin-scroll min-w-0 flex-1 overflow-x-auto py-1.5 text-xs whitespace-nowrap">{snippet}</code>
        <Button type="button" size="sm" variant="secondary" onClick={() => navigator.clipboard.writeText(snippet).then(() => toast.success(t("Copied")), () => toast.error(t("Please copy it by hand.")))}><CopyIcon />{t("Copy")}</Button></div>
    </Section>
  );
}

function Team() {
  const { company } = useDesk(), mine = useMine();
  const team = useQuery({ queryKey: ["team", company.id], queryFn: () => mine<Teammate[]>("/team") });
  const [f, setF] = useState({ name: "", email: "" }), [secret, setSecret] = useState<{ name: string; password: string } | null>(null);
  const add = useChange(() => mine<{ password: string }>("/team", "POST", f).then(({ password }) => { setSecret({ name: f.name, password }); setF({ name: "", email: "" }); }));
  const reset = useChange((m: Teammate) => mine<{ password: string }>(`/team/${m.id}/password`, "POST").then(({ password }) => setSecret({ name: m.name, password })));
  const remove = useChange((m: Teammate) => mine(`/team/${m.id}`, "DELETE"));
  return (
    <Section id="team" title={t("Team")}>
      <ul className="divide-y rounded-lg border">
        {team.data?.map((m) => <li key={m.id} className="flex items-center gap-3 px-3 py-2.5"><Face of={{ ...m, phone: "" }} className="size-8 text-[11px]" /><span className="min-w-0 flex-1"><b className="block truncate font-medium">{m.name}</b>{!company.demo_until && <span className="block truncate text-xs text-muted-foreground">{m.email}</span>}</span>
          <span className="rounded-full bg-secondary px-2 py-0.5 text-xs">{m.role === "owner" ? t("Owner") : t("Staff")}</span>
          {company.role === "owner" && m.role !== "owner" && (
            <DropdownMenu><DropdownMenuTrigger asChild><Button type="button" variant="ghost" size="icon-sm" aria-label={t("More for {name}", { name: m.name })}><MoreHorizontalIcon /></Button></DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <Sure title={t("New password for {name}?", { name: m.name })} text={t("The old one stops working and they are signed out everywhere.")} yes={t("Make a new password")} onYes={() => reset.mutate(m)}><DropdownMenuItem onSelect={(e) => e.preventDefault()}><KeyRoundIcon />{t("New password")}</DropdownMenuItem></Sure>
                <Sure title={t("Remove {name}?", { name: m.name })} text={t("They are signed out at once and cannot come back in.")} yes={t("Remove")} onYes={() => remove.mutate(m)}><DropdownMenuItem variant="destructive" onSelect={(e) => e.preventDefault()}><Trash2Icon />{t("Remove")}</DropdownMenuItem></Sure>
              </DropdownMenuContent></DropdownMenu>
          )}</li>)}
      </ul>
      {secret && <p role="status" className="rounded-lg bg-good px-3 py-2.5 text-good-foreground">{t("Give {name} this password. It is shown only once:", { name: secret.name })} <code className="font-semibold select-all">{secret.password}</code></p>}
      {company.role === "owner" && !company.demo_until && (
        <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
          <Input required maxLength={120} aria-label={t("Name")} placeholder={t("Name")} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} className="min-w-32 flex-1" />
          <Input required aria-label={t("Email")} placeholder={t("Email")} type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} className="min-w-40 flex-1" />
          <Button variant="outline" disabled={add.isPending}><PlusIcon />{t("Add teammate")}</Button>
        </form>
      )}
    </Section>
  );
}

function Password() {
  const { me, company } = useDesk(), blank = { old: "", new: "" }, [f, setF] = useState(blank);
  const change = useChange(() => api("/password", "POST", f), () => { setF(blank); toast.success(t("Your password is changed. Other devices are signed out.")); });
  if (company.demo_until) return null;
  return (
    <Section id="password" title={t("Your password")}>
      <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); change.mutate(); }}>
        <input type="email" autoComplete="username" value={me.email} readOnly hidden />
        <Input required aria-label={t("Current password")} placeholder={t("Current password")} type="password" autoComplete="current-password" value={f.old} onChange={(e) => setF({ ...f, old: e.target.value })} className="min-w-40 flex-1" />
        <Input required minLength={10} aria-label={t("New password")} placeholder={t("New, at least 10 characters")} type="password" autoComplete="new-password" value={f.new} onChange={(e) => setF({ ...f, new: e.target.value })} className="min-w-40 flex-1" />
        <Button variant="outline" disabled={change.isPending}>{t("Change")}</Button>
      </form>
    </Section>
  );
}
