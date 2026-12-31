import { useQuery } from "@tanstack/react-query";
import { BookOpenIcon, CalendarDaysIcon, ChevronRightIcon, HandIcon, type LucideIcon, MailIcon, PenLineIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Face } from "@/components/bits";
import { Button } from "@/components/ui/button";
import { type Settings, type Today as Summary, useDesk, useMine } from "@/lib/api";
import { ago, at, day, person, time } from "@/lib/format";
import { t, told } from "@/lib/i18n";

export function Today() {
  const { company } = useDesk(), mine = useMine(), zone = company.timezone, owner = company.role === "owner";
  const { data } = useQuery({ queryKey: ["today", company.id], queryFn: () => mine<Summary>("/today"), refetchInterval: 5000 });
  const settings = useQuery({ queryKey: ["settings", company.id], queryFn: () => mine<Settings>("/settings"), enabled: owner && !company.demo_until, refetchOnWindowFocus: false });
  if (!data) return null;
  const now = new Date().toISOString(), next = data.appointments[0]?.start;
  const title = !next || day(next, zone) === day(now, zone) ? t("Today's appointments") : t("Next appointments: {day}", { day: day(next, zone) });
  return (
    <div className="flex h-full flex-col">
      <header className="flex min-h-13 items-center gap-2 border-b px-4 py-2.5">
        <h1 className="text-base font-semibold tracking-tight">{t("Today")}</h1><span className="truncate text-muted-foreground">{at(now, zone, { weekday: "long", day: "numeric", month: "long" })}</span>
        {settings.data?.mail_ready && !settings.data.summary_at && <Button asChild variant="outline" size="sm" className="ml-auto"><a href="#/setup"><MailIcon /><span className="max-sm:sr-only">{t("Get this by email every morning")}</span></a></Button>}
      </header>
      <div className="thin-scroll min-h-0 flex-1 overflow-y-auto bg-canvas/50">
        <div className="mx-auto max-w-3xl space-y-4 p-4 md:p-6">
          <Card icon={HandIcon} title={t("Waiting for your answer")} n={data.waiting.length} empty={t("Nobody is waiting.")}>
            {data.waiting.map((x) => (
              <Row key={x.conversation} href={`#/inbox/${x.conversation}`}>
                <Face of={x.contact} />
                <span className="min-w-0 flex-1">
                  <span className="flex items-baseline gap-2"><b className="truncate font-medium">{person(x.contact)}</b><time className="ml-auto shrink-0 text-xs text-muted-foreground">{ago(x.since)}</time></span>
                  <span className="mt-0.5 block">{x.asked}</span>
                  {x.draft ? <span className="mt-1 flex items-center gap-1.5 text-xs text-ask-foreground"><PenLineIcon className="size-3.5" />{t("Draft to approve")}</span>
                    : x.why && <span className="mt-1 block text-xs text-ask-foreground">{told(x.why)}</span>}
                </span>
              </Row>
            ))}
          </Card>
          <Card icon={CalendarDaysIcon} title={title} n={data.appointments.length} empty={t("No appointments ahead.")}>
            {data.appointments.map((x) => (
              <Row key={x.id} href={x.conversation ? `#/inbox/${x.conversation}` : "#/calendar"}>
                <span className="w-18 shrink-0 font-medium tabular-nums">{time(x.start, zone)}</span>
                <span className="min-w-0 flex-1"><b className="block font-medium">{x.service}</b><span className="block text-muted-foreground">{person(x.contact)}{x.contact.name && x.contact.phone ? `, ${x.contact.phone}` : ""}</span></span>
              </Row>
            ))}
          </Card>
          {owner && <Card icon={BookOpenIcon} title={t("The agent could learn this")} text={data.to_learn.length ? t("Your team answered these. Open one and choose “Teach the agent”.") : ""} n={data.to_learn.length} empty={t("Nothing new to learn.")}>
            {data.to_learn.map((x) => <Row key={x.conversation} href={`#/inbox/${x.conversation}`}><span className="min-w-0 flex-1"><b className="block font-medium">{x.asked}</b><span className="mt-0.5 block text-muted-foreground">{t("Your team: {answer}", { answer: x.answer })}</span></span></Row>)}
          </Card>}
        </div>
      </div>
    </div>
  );
}

function Card({ icon: Icon, title, text, n, empty, children }: { icon: LucideIcon; title: string; text?: string; n: number; empty: string; children: ReactNode }) {
  return (
    <section className="rounded-xl border bg-card shadow-xs">
      <div className="px-4 pt-4 pb-2"><h2 className="flex items-center gap-2 font-semibold"><Icon className="size-4 text-primary" />{title}{n > 0 && <span className="ml-auto rounded-full bg-secondary px-2 text-xs leading-5 font-medium tabular-nums">{n}</span>}</h2>
        {text && <p className="mt-0.5 text-muted-foreground">{text}</p>}</div>
      {n ? <ul className="divide-y">{children}</ul> : <p className="px-4 pb-4 text-muted-foreground">{empty}</p>}
    </section>
  );
}
const Row = ({ href, children }: { href: string; children: ReactNode }) => (
  <li><a href={href} className="flex items-start gap-3 px-4 py-3 transition-colors [overflow-wrap:anywhere] hover:bg-muted">{children}<ChevronRightIcon className="mt-0.5 size-4 shrink-0 text-muted-foreground" /></a></li>
);
