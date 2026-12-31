import { useQuery } from "@tanstack/react-query";
import { ArrowRightIcon, CalendarDaysIcon, CheckIcon, ChevronsUpDownIcon, ConciergeBellIcon, ExternalLinkIcon, InboxIcon, LanguagesIcon, LogOutIcon, type LucideIcon, MonitorIcon, MoonIcon, SearchIcon, SunIcon, SunriseIcon, UsersIcon } from "lucide-react";
import { type ReactNode, useState } from "react";
import { needsYou } from "./components/bits";
import { Palette } from "./components/palette";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "./components/ui/dropdown-menu";
import { Tooltip, TooltipContent, TooltipTrigger } from "./components/ui/tooltip";
import { type InboxItem, type Mode, useDesk, useMine } from "./lib/api";
import { hueOf } from "./lib/format";
import { language, LANGUAGES, setLanguage, type Text, t } from "./lib/i18n";
import { useRoute } from "./lib/route";
import { setTheme, theme, type Theme } from "./lib/theme";
import { cn } from "./lib/utils";
import { hue } from "./components/bits";

export const PAGES: [string, Text, LucideIcon][] = [
  ["today", "Today", SunriseIcon], ["inbox", "Inbox", InboxIcon], ["calendar", "Calendar", CalendarDaysIcon], ["contacts", "Contacts", UsersIcon], ["setup", "Front desk", ConciergeBellIcon],
];
const THEMES: [Theme, Text, LucideIcon][] = [["light", "Light", SunIcon], ["dark", "Dark", MoonIcon], ["system", "Like this device", MonitorIcon]];

export function useInbox() {
  const { company } = useDesk(), mine = useMine();
  return useQuery({ queryKey: ["inbox", company.id], queryFn: () => mine<InboxItem[]>("/inbox"), refetchInterval: 2500 });
}

export function Shell({ children }: { children: ReactNode }) {
  const { company } = useDesk();
  const [page, number] = useRoute();
  const waiting = (useInbox().data || []).filter(needsYou).length;
  const [searching, setSearching] = useState(false);
  const here = PAGES.some(([key]) => key === page) ? page : "inbox";

  return (
    <div className="flex h-dvh flex-col md:flex-row">
      <aside className="hidden w-16 shrink-0 flex-col items-center gap-1 px-3 py-3 md:flex lg:w-60 lg:items-stretch">
        <CompanyMenu />
        <button onClick={() => setSearching(true)} aria-label={t("Search")}
          className="my-2 flex h-9 items-center gap-2 rounded-lg border bg-background/70 px-2.5 text-muted-foreground shadow-xs transition-colors hover:bg-background lg:w-full">
          <SearchIcon className="size-4" /><span className="hidden lg:inline">{t("Search")}</span><kbd className="ml-auto hidden rounded border bg-canvas px-1.5 font-sans text-[11px] lg:inline">⌘K</kbd>
        </button>
        <nav className="flex flex-col gap-0.5 self-stretch">
          {PAGES.map(([key, label, Icon]) => (
            <Hint key={key} text={t(label)}>
              <a href={`#/${key}`} aria-current={here === key ? "page" : undefined} aria-label={t(label)}
                className="group relative flex h-9 items-center justify-center gap-2.5 rounded-lg px-2.5 font-medium text-muted-foreground transition-colors hover:bg-accent hover:text-foreground aria-[current]:bg-background aria-[current]:text-foreground aria-[current]:shadow-sm aria-[current]:ring-1 aria-[current]:ring-border lg:justify-start">
                <Icon className="size-4.5 group-aria-[current]:text-primary" /><span className="hidden lg:inline">{t(label)}</span>
                {key === "inbox" && waiting > 0 && <Count n={waiting} className="max-lg:absolute max-lg:-top-1 max-lg:right-0 lg:ml-auto" />}
              </a>
            </Hint>
          ))}
        </nav>
        <div className="mt-auto flex flex-col gap-2 self-stretch">
          <AgentCard />
          {company.demo_until && (
            <Hint text={t("Write as a customer")}>
              <a href={`/chat/${company.slug}`} target="_blank" rel="noreferrer" aria-label={t("Write as a customer")} className="flex h-9 items-center justify-center gap-2 rounded-lg bg-primary px-2.5 font-medium text-primary-foreground shadow-sm hover:bg-primary/90">
                <ExternalLinkIcon className="size-4" /><span className="hidden lg:inline">{t("Write as a customer")}</span>
              </a>
            </Hint>
          )}
          <PersonMenu />
        </div>
      </aside>

      {company.demo_until && !number && (
        <a href={`/chat/${company.slug}`} className="flex shrink-0 items-center justify-center gap-2 bg-primary px-4 py-3 font-medium text-primary-foreground md:hidden">{t("Write as a customer")}<ArrowRightIcon className="size-4" /></a>
      )}
      <main className="min-h-0 min-w-0 flex-1 overflow-hidden bg-background md:my-2 md:mr-2 md:rounded-xl md:border md:shadow-sm">{children}</main>

      {!number && (
        <nav className="flex shrink-0 items-center justify-around border-t bg-canvas pb-[env(safe-area-inset-bottom)] md:hidden">
          {PAGES.map(([key, label, Icon]) => (
            <a key={key} href={`#/${key}`} aria-current={here === key ? "page" : undefined} className="relative flex flex-1 flex-col items-center gap-0.5 py-2 text-[11px] font-medium text-muted-foreground aria-[current]:text-primary">
              <Icon className="size-5" />{t(label)}
              {key === "inbox" && waiting > 0 && <Count n={waiting} className="absolute top-1 left-1/2 ml-2" />}
            </a>
          ))}
          <div className="px-2"><PersonMenu compact /></div>
        </nav>
      )}
      <Palette open={searching} onOpenChange={setSearching} />
    </div>
  );
}

const Count = ({ n, className }: { n: number; className?: string }) => (
  <span className={cn("grid h-4.5 min-w-4.5 place-items-center rounded-full bg-ask-solid px-1 text-[11px] leading-none font-semibold text-black/80 tabular-nums", className)} aria-label={t("{n} need you", { n })}>{n}</span>
);

const Hint = ({ text, children }: { text: string; children: ReactNode }) => (
  <Tooltip><TooltipTrigger asChild>{children}</TooltipTrigger><TooltipContent side="right" className="lg:hidden">{text}</TooltipContent></Tooltip>
);

function CompanyMenu() {
  const { me, company, choose } = useDesk();
  const label = <><img src="/web/icon.svg" alt="" className="size-8 rounded-[9px] shadow-sm" /><span className="hidden min-w-0 flex-1 text-left lg:block"><b className="block truncate font-semibold">{company.name}</b><span className="block text-xs text-muted-foreground">Tresen</span></span></>;
  if (me.companies.length < 2) return <a href="#/inbox" aria-label="Tresen" className="flex items-center gap-2.5 rounded-lg p-1 lg:w-full">{label}</a>;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger className="flex items-center gap-2.5 rounded-lg p-1 hover:bg-accent lg:w-full" aria-label={t("Company")}>{label}<ChevronsUpDownIcon className="hidden size-4 text-muted-foreground lg:block" /></DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-56">
        {me.companies.map((c) => <DropdownMenuItem key={c.id} onSelect={() => choose(c.id)}>{c.name}{c.id === company.id && <CheckIcon className="ml-auto" />}</DropdownMenuItem>)}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

const AGENT: Record<Mode, [Text, Text]> = {
  live: ["Agent is live", "It answers and books by itself."], draft: ["Agent writes drafts", "Your team approves every answer."], off: ["Agent is off", "Messages go straight to your team."],
};

function AgentCard() {
  const { company } = useDesk(), live = company.mode === "live";
  const [title, text] = AGENT[company.mode];
  return (
    <a href="#/setup" className="hidden rounded-lg border bg-background/70 p-3 shadow-xs transition-colors hover:bg-background lg:block">
      <span className="flex items-center gap-2 font-medium">
        <span className="relative flex size-2"><i className={cn("absolute size-full rounded-full opacity-60", live && "animate-ping bg-good-solid")} /><i className={cn("relative size-2 rounded-full", live ? "bg-good-solid" : company.mode === "off" ? "bg-muted-foreground/50" : "bg-ask-solid")} /></span>
        {t(title)}
      </span>
      <span className="mt-1 block text-xs text-muted-foreground">{t(text)}</span>
    </a>
  );
}

function PersonMenu({ compact = false }) {
  const { me, company, signOut } = useDesk();
  const [now, setNow] = useState(theme);
  return (
    <DropdownMenu>
      <DropdownMenuTrigger aria-label={t("Your account")} className="flex items-center justify-center gap-2.5 rounded-lg p-1 text-left hover:bg-accent lg:justify-start">
        <span style={hue(hueOf(me.name))} className="tint grid size-8 shrink-0 place-items-center rounded-full text-xs font-semibold">{me.name.slice(0, 1).toUpperCase()}</span>
        {!compact && <span className="hidden min-w-0 flex-1 lg:block"><b className="block truncate font-medium">{me.name}</b><span className="block truncate text-xs text-muted-foreground">{company.demo_until ? t("Demo account") : me.email}</span></span>}
        {!compact && <ChevronsUpDownIcon className="hidden size-4 text-muted-foreground lg:block" />}
      </DropdownMenuTrigger>
      <DropdownMenuContent side="top" align="start" className="w-52">
        <DropdownMenuLabel className="text-xs font-normal text-muted-foreground">{t("Look")}</DropdownMenuLabel>
        {THEMES.map(([key, label, Icon]) => <DropdownMenuItem key={key} onSelect={() => { setTheme(key); setNow(key); }}><Icon />{t(label)}{now === key && <CheckIcon className="ml-auto" />}</DropdownMenuItem>)}
        <DropdownMenuSeparator />
        <DropdownMenuLabel className="text-xs font-normal text-muted-foreground">{t("Language")}</DropdownMenuLabel>
        {LANGUAGES.map(([key, label]) => <DropdownMenuItem key={key} lang={key} onSelect={() => setLanguage(key)}><LanguagesIcon />{label}{language() === key && <CheckIcon className="ml-auto" />}</DropdownMenuItem>)}
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={signOut}><LogOutIcon />{t("Sign out")}</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
