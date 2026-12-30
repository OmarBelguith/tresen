import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronLeftIcon, ChevronRightIcon, ClockIcon, MailIcon, MessageSquareTextIcon, PhoneIcon, PlusIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { Face, hue, useChange } from "@/components/bits";
import { Sure } from "@/components/sure";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useDesk, useMine, type Week } from "@/lib/api";
import { addDays, clock, hueAt, isoDay, mondayOf, person } from "@/lib/format";
import { locale, t, told } from "@/lib/i18n";
import { cn } from "@/lib/utils";

const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], ROW = 64;
const minute = (t: string) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5));
type Booked = Week["bookings"][number];

/** The company's own clock, as YYYY-MM-DD and minutes since midnight. */
function useNow(zone: string) {
  const read = () => { const s = new Date().toLocaleString("sv-SE", { timeZone: zone }); return { date: s.slice(0, 10), minutes: minute(s.slice(11)) }; };
  const [now, setNow] = useState(read);
  useEffect(() => { const t = setInterval(() => setNow(read()), 30_000); return () => clearInterval(t); }, [zone]);
  return now;
}

let shown = mondayOf(new Date()); // the week stays when the person looks at another page

export function Calendar() {
  const { company } = useDesk(), mine = useMine(), now = useNow(company.timezone);
  const [monday, show] = useState(shown);
  const setMonday = (next: Date) => { shown = next; show(next); };
  const { data } = useQuery({
    queryKey: ["calendar", company.id, isoDay(monday)], queryFn: () => mine<Week>(`/calendar?start=${isoDay(monday)}`), refetchInterval: 3000, placeholderData: keepPreviousData,
  });
  if (!data) return null;

  const spans = Object.values(data.hours).flat();
  const from = Math.floor(Math.min(540, ...spans.map((s) => minute(s[0])), ...data.bookings.map((b) => minute(b.start.slice(11)))) / 60);
  const to = Math.ceil(Math.max(1020, ...spans.map((s) => minute(s[1])), ...data.bookings.map((b) => minute(b.end.slice(11)))) / 60);
  const y = (m: number) => ((m - from * 60) / 60) * ROW;
  const sunday = addDays(monday, 6), part = (d: Date, o: Intl.DateTimeFormatOptions) => d.toLocaleDateString(locale(), o);
  const title = monday.getMonth() === sunday.getMonth() ? part(monday, { month: "long", year: "numeric" })
    : t("{from} to {to}", { from: part(monday, { month: "short" }), to: part(sunday, { month: "short", year: "numeric" }) });
  const color = (b: Booked) => hue(hueAt(data.services.findIndex((s) => s.id === b.service_id)));

  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center gap-2 border-b px-4 py-2.5">
        <h1 className="text-base font-semibold tracking-tight">{title}</h1>
        <Button variant="outline" size="sm" onClick={() => setMonday(mondayOf(new Date()))}>{t("This week")}</Button>
        <div className="flex"><Button variant="ghost" size="icon-sm" aria-label={t("Week before")} onClick={() => setMonday(addDays(monday, -7))}><ChevronLeftIcon /></Button>
          <Button variant="ghost" size="icon-sm" aria-label={t("Week after")} onClick={() => setMonday(addDays(monday, 7))}><ChevronRightIcon /></Button></div>
        <span className="text-muted-foreground max-sm:hidden">{data.bookings.length === 1 ? t("1 appointment") : t("{n} appointments", { n: data.bookings.length })}</span>
        <div className="ml-auto"><Add services={data.services} /></div>
      </header>
      {data.calendar_problem && <p className="border-b bg-ask px-4 py-2 text-ask-foreground">{told(data.calendar_problem)} <a href="#/setup" className="underline underline-offset-4">{t("Front desk")}</a></p>}
      <div className="thin-scroll min-h-0 flex-1 overflow-auto">
        <div className="grid min-w-[690px] grid-cols-[3rem_repeat(7,minmax(0,1fr))]">
          <div className="sticky top-0 left-0 z-30 border-b bg-background" />
          {DAYS.map((key, i) => {
            const date = addDays(monday, i), today = isoDay(date) === now.date;
            return (
              <h2 key={key} aria-current={today ? "date" : undefined} className="sticky top-0 z-20 flex items-center justify-center gap-1.5 border-b border-l bg-background py-2 text-xs font-medium text-muted-foreground">
                {part(date, { weekday: "short" })}<span className={cn("grid size-6 place-items-center rounded-full text-sm font-semibold text-foreground tabular-nums", today && "bg-primary text-primary-foreground")}>{date.getDate()}</span>
              </h2>
            );
          })}
          <div className="sticky left-0 z-10 bg-background">
            {Array.from({ length: to - from }, (_, i) => <span key={i} style={{ height: ROW }} className="block pr-2 text-right text-[11px] text-muted-foreground tabular-nums"><span className={cn("relative whitespace-nowrap", i ? "-top-2" : "top-0.5")}>{clock(`${String(from + i).padStart(2, "0")}:00`).replace(":00 ", " ")}</span></span>)}
          </div>
          {DAYS.map((key, i) => {
            const date = isoDay(addDays(monday, i)), lanes: string[] = [];
            const placed = data.bookings.filter((b) => b.start.slice(0, 10) === date).map((b) => { let l = lanes.findIndex((end) => end <= b.start); if (l < 0) l = lanes.length; lanes[l] = b.end; return [b, l] as const; });
            return (
              <div key={key} style={{ height: (to - from) * ROW, backgroundSize: `100% ${ROW}px` }} className="relative border-l bg-muted/70 bg-[linear-gradient(var(--border)_1px,transparent_1px)]">
                {(data.closed.includes(date) ? [] : data.hours[key] || []).map(([a, b]) => <i key={a} style={{ top: y(minute(a)), height: y(minute(b)) - y(minute(a)), backgroundSize: `100% ${ROW}px` }} className="absolute inset-x-0 bg-background bg-[linear-gradient(var(--border)_1px,transparent_1px)]" />)}
                {data.elsewhere.filter(([a, b]) => a.slice(0, 10) <= date && b.slice(0, 16) > `${date}T00:00`).map(([a, b], j) => {
                  const start = Math.max(from * 60, a.slice(0, 10) < date ? 0 : minute(a.slice(11))), end = Math.min(to * 60, b.slice(0, 10) > date ? 1440 : minute(b.slice(11)));
                  return end > start && <span key={j} title={t("Busy in Google Calendar")} style={{ top: y(start) + 1, height: y(end) - y(start) - 3 }} className="absolute inset-x-0.5 z-[4] overflow-hidden rounded-md border border-dashed bg-secondary/90 px-1.5 py-1 text-[11px] leading-tight text-muted-foreground">{t("Busy in Google Calendar")}</span>;
                })}
                {date === now.date && now.minutes >= from * 60 && now.minutes <= to * 60 && <i style={{ top: y(now.minutes) }} className="absolute inset-x-0 z-10 border-t-2 border-destructive before:absolute before:-top-[5px] before:-left-1 before:size-2 before:rounded-full before:bg-destructive" />}
                {placed.map(([b, lane]) => {
                  const top = y(minute(b.start.slice(11))), height = y(minute(b.end.slice(11))) - top - 3;
                  return (
                    <Popover key={b.id}>
                      <PopoverTrigger title={`${clock(b.start.slice(11, 16))} ${person(b.contact)}, ${b.service}`}
                        style={{ ...color(b), top: top + 1, height, left: `calc(${(lane / lanes.length) * 100}% + 2px)`, width: `calc(${100 / lanes.length}% - 5px)` }}
                        className="tint tint-edge absolute z-[5] flex animate-in flex-col overflow-hidden rounded-md border-l-3 px-1.5 py-1 text-left text-xs leading-tight shadow-xs transition-[filter] fade-in zoom-in-95 hover:brightness-95 data-[state=open]:ring-2 data-[state=open]:ring-ring">
                        <b className="truncate font-semibold">{person(b.contact)}</b>
                        {height > 40 && <span className="truncate opacity-80">{b.service}</span>}
                        {height > 54 && <span className="mt-auto tabular-nums opacity-70">{clock(b.start.slice(11, 16))}</span>}
                      </PopoverTrigger>
                      <Details b={b} color={color(b)} />
                    </Popover>
                  );
                })}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

function Details({ b, color }: { b: Booked; color: React.CSSProperties }) {
  const mine = useMine();
  const cancel = useChange(() => mine(`/bookings/${b.id}/cancel`, "POST"));
  const line = "flex items-center gap-2 text-muted-foreground [&_svg]:size-4";
  return (
    <PopoverContent className="w-72 space-y-3" side="right">
      <div className="flex items-center gap-3"><Face of={b.contact} /><div className="min-w-0"><b className="block truncate font-semibold">{person(b.contact)}</b><span style={color} className="tint inline-block max-w-full truncate rounded px-1.5 text-xs font-medium">{b.service}</span></div></div>
      <div className="space-y-1.5">
        <p className={line}><ClockIcon />{new Date(`${b.start.slice(0, 10)}T12:00`).toLocaleDateString(locale(), { weekday: "long", day: "numeric", month: "long" })}, {t("{from} to {to}", { from: clock(b.start.slice(11, 16)), to: clock(b.end.slice(11, 16)) })}</p>
        {b.contact.phone && <p className={line}><PhoneIcon /><a href={`tel:${b.contact.phone}`} className="hover:text-foreground">{b.contact.phone}</a></p>}
        {b.contact.email && <p className={line}><MailIcon /><span className="truncate">{b.contact.email}</span></p>}
      </div>
      <p className="text-xs text-muted-foreground">{b.made_by === "agent" ? t("Booked by the agent") : t("Booked by {name}", { name: b.made_by })}</p>
      <div className="flex gap-2">
        {b.conversation_id && <Button asChild size="sm" className="flex-1"><a href={`#/inbox/${b.conversation_id}`}><MessageSquareTextIcon />{t("Open chat")}</a></Button>}
        <Sure title={t("Cancel this appointment?")} text={b.conversation_id ? t("{name} gets a message about it.", { name: person(b.contact) }) : t("{name} is not told automatically.", { name: person(b.contact) })} yes={t("Cancel appointment")} onYes={() => cancel.mutate()}><Button size="sm" variant="outline" className="flex-1">{t("Cancel")}</Button></Sure>
      </div>
    </PopoverContent>
  );
}

function Add({ services }: { services: Week["services"] }) {
  const mine = useMine(), [open, setOpen] = useState(false);
  const [f, set] = useState({ name: "", phone: "", service: "", date: isoDay(new Date()), time: "" });
  const service = f.service || String(services[0]?.id ?? "");
  const free = useQuery({ queryKey: ["free", service, f.date], queryFn: () => mine<string[]>(`/free?service_id=${service}&day=${f.date}`), enabled: open && !!service && !!f.date });
  const add = useChange(() => mine("/bookings", "POST", { name: f.name, phone: f.phone, service_id: Number(service), start: `${f.date}T${f.time}` }), () => { setOpen(false); set({ ...f, name: "", phone: "", time: "" }); });
  const time = free.data?.includes(f.time) ? f.time : "";
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button size="sm" disabled={!services.length} aria-label={t("Add appointment")}><PlusIcon /><span className="max-sm:hidden">{t("Add appointment")}</span></Button></DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); if (time) add.mutate(); }}>
          <DialogHeader><DialogTitle>{t("Add appointment")}</DialogTitle><DialogDescription>{t("For customers who call or walk in. The agent sees it at once.")}</DialogDescription></DialogHeader>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5"><Label htmlFor="add-name">{t("Name")}</Label><Input id="add-name" required maxLength={120} value={f.name} onChange={(e) => set({ ...f, name: e.target.value })} /></div>
            <div className="space-y-1.5"><Label htmlFor="add-phone">{t("Phone")}</Label><Input id="add-phone" type="tel" value={f.phone} onChange={(e) => set({ ...f, phone: e.target.value })} /></div>
          </div>
          <div className="space-y-1.5"><Label htmlFor="add-service">{t("Service")}</Label>
            <Select value={service} onValueChange={(v) => set({ ...f, service: v })}><SelectTrigger id="add-service" className="w-full"><SelectValue /></SelectTrigger>
              <SelectContent>{services.map((s) => <SelectItem key={s.id} value={String(s.id)}>{s.name}, {s.minutes} {t("min")}</SelectItem>)}</SelectContent></Select></div>
          <div className="space-y-1.5"><Label htmlFor="add-day">{t("Day")}</Label><Input id="add-day" type="date" required value={f.date} onChange={(e) => set({ ...f, date: e.target.value })} /></div>
          <div className="space-y-1.5"><Label>{t("Free times")}</Label>
            <div className="thin-scroll flex max-h-32 flex-wrap gap-1.5 overflow-y-auto" role="group" aria-label={t("Free times")}>
              {free.data?.map((t) => <Button key={t} type="button" size="sm" variant={time === t ? "default" : "outline"} aria-pressed={time === t} className="tabular-nums" onClick={() => set({ ...f, time: t })}>{clock(t)}</Button>)}
              {free.data?.length === 0 && <p className="text-muted-foreground">{t("Nothing free on this day.")}</p>}
            </div></div>
          <DialogFooter><Button type="button" variant="ghost" onClick={() => setOpen(false)}>{t("Back")}</Button><Button disabled={!time || add.isPending}>{t("Add")}</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
