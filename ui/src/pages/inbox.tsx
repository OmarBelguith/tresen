import { useQuery } from "@tanstack/react-query";
import { ArrowLeftIcon, BookOpenCheckIcon, BookOpenIcon, BotIcon, CalendarCheckIcon, CheckIcon, HandIcon, InboxIcon, MailIcon, MessageSquareTextIcon, PanelRightIcon, SearchIcon, SendIcon, ShieldCheckIcon, SparklesIcon } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Empty, Face, isDraft, needsYou, StageLabel, STAGES, StatusPill, useChange } from "@/components/bits";
import { Sure } from "@/components/sure";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Textarea } from "@/components/ui/textarea";
import { type Contact, type FullConversation, type InboxItem, type Message, type Stage, useDesk, useMine } from "@/lib/api";
import { ago, day, person, time } from "@/lib/format";
import { money, type Text, t, told } from "@/lib/i18n";
import { go, useRoute } from "@/lib/route";
import { cn } from "@/lib/utils";
import { toast } from "sonner";
import { useInbox } from "@/shell";

const FILTERS = {
  open: ["Open", (c: InboxItem) => c.status !== "closed"], needs: ["For you", needsYou], closed: ["Closed", (c: InboxItem) => c.status === "closed"],
} as const;

export function Inbox() {
  const [, number] = useRoute();
  const { company } = useDesk(), mine = useMine();
  const inbox = useInbox();
  const chat = useQuery({
    queryKey: ["conversation", company.id, number], queryFn: () => mine<FullConversation>(`/conversations/${number}`), enabled: !!number, refetchInterval: 2500,
  });
  return (
    <div className="flex h-full">
      <List all={inbox.data} number={number} className={cn("w-full md:w-72 xl:w-80", number && "max-md:hidden")} />
      <section className={cn("min-w-0 flex-1", !number && "max-md:hidden")}>
        {chat.data ? <Thread key={chat.data.id} c={chat.data} />
          : chat.error ? <Empty icon={InboxIcon} title={t("This conversation is gone")}>{t("It may have been erased.")}</Empty>
            : !number && <Empty icon={MessageSquareTextIcon} title={inbox.data?.length === 0 ? t("No conversations yet") : t("Pick a conversation")}>{inbox.data?.length === 0 ? t("They appear here as soon as a customer writes on your website.") : t("Read what the agent wrote, or answer yourself.")}</Empty>}
      </section>
      {chat.data && <aside className="thin-scroll hidden w-72 shrink-0 overflow-y-auto border-l xl:block"><Side key={chat.data.id} c={chat.data} /></aside>}
    </div>
  );
}

function List({ all, number, className }: { all?: InboxItem[]; number: number | null; className?: string }) {
  const [filter, setFilter] = useState<keyof typeof FILTERS>("open");
  const [words, setWords] = useState("");
  const shown = useMemo(() => (all || []).filter(FILTERS[filter][1])
    .filter((c) => `${person(c.contact)} ${c.contact.email} ${c.contact.phone} ${c.last?.text}`.toLowerCase().includes(words.toLowerCase())), [all, filter, words]);

  useEffect(() => { // j and k walk through the list
    const key = (e: KeyboardEvent) => {
      if (!["j", "k"].includes(e.key) || e.metaKey || e.ctrlKey || e.altKey || (e.target as HTMLElement).matches("input, textarea, [contenteditable], [role=combobox]")) return;
      const next = shown[shown.findIndex((c) => c.id === number) + (e.key === "j" ? 1 : -1)];
      if (next) go(`inbox/${next.id}`);
    };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, [shown, number]);

  return (
    <div className={cn("flex shrink-0 flex-col border-r", className)}>
      <div className="space-y-2.5 border-b p-3">
        <h1 className="px-1 text-base font-semibold tracking-tight">{t("Inbox")}</h1>
        <div className="relative">
          <SearchIcon className="absolute top-2.5 left-2.5 size-4 text-muted-foreground" />
          <Input aria-label={t("Search conversations")} placeholder={t("Search")} value={words} onChange={(e) => setWords(e.target.value)} className="bg-muted/60 pl-8 shadow-none" />
        </div>
        <div className="flex gap-1 rounded-lg bg-muted p-0.5">
          {Object.entries(FILTERS).map(([key, [label, test]]) => (
            <button key={key} aria-pressed={filter === key} onClick={() => setFilter(key as keyof typeof FILTERS)}
              className="flex h-7 flex-1 items-center justify-center gap-1.5 rounded-md text-xs font-medium whitespace-nowrap text-muted-foreground transition-colors hover:text-foreground aria-pressed:bg-background aria-pressed:text-foreground aria-pressed:shadow-sm dark:aria-pressed:bg-accent">
              {t(label)}<span className="tabular-nums">{(all || []).filter(test).length}</span>
            </button>
          ))}
        </div>
      </div>
      <ul className="thin-scroll min-h-0 flex-1 space-y-0.5 overflow-y-auto p-2">
        {shown.map((c) => (
          <li key={c.id}>
            <a href={`#/inbox/${c.id}`} aria-current={c.id === number ? "true" : undefined}
              className="relative flex gap-3 rounded-lg p-2.5 transition-colors hover:bg-muted aria-[current]:bg-agent">
              <Face of={c.contact} />
              <span className="min-w-0 flex-1">
                <span className="flex items-baseline gap-2"><b className="truncate font-medium">{person(c.contact)}</b><time className="ml-auto shrink-0 text-xs text-muted-foreground">{ago(c.updated_at)}</time></span>
                <span className="mt-0.5 mb-1.5 block truncate text-[13px] text-muted-foreground">{c.last?.text}</span>
                <span className="flex gap-1.5"><StatusPill of={c} className={cn(c.id === number && c.status === "agent" && !isDraft(c) && "bg-background/70")} />
                  {c.contact.stage === "booked" && <span className="inline-flex h-5 items-center gap-1 rounded-full bg-good px-2 text-[11px] font-medium text-good-foreground"><CalendarCheckIcon className="size-3" />{t("Booked")}</span>}</span>
              </span>
            </a>
          </li>
        ))}
        {all && !shown.length && <li className="p-8 text-center text-muted-foreground">{words ? t("Nobody found.") : filter === "needs" ? t("Nothing is waiting for you.") : t("Nothing here.")}</li>}
      </ul>
    </div>
  );
}

function Thread({ c }: { c: FullConversation }) {
  const mine = useMine(), { company } = useDesk();
  const base = `/conversations/${c.id}`;
  const status = useChange((next: string) => mine(`${base}/status`, "POST", { status: next }));
  const draft = c.messages.find((m) => m.author === "draft");
  const said = c.messages.filter((m) => m.author !== "draft");
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [c.messages.length]);
  const thinking = c.status === "agent" && !draft && c.messages.at(-1)?.author === "visitor";

  return (
    <div className="flex h-full flex-col">
      <header className="flex min-h-14 items-center gap-2.5 border-b px-3 py-2 md:px-4">
        <Button asChild variant="ghost" size="icon" className="-ml-1 md:hidden"><a href="#/inbox" aria-label={t("Back")}><ArrowLeftIcon /></a></Button>
        <Face of={c.contact} className="size-8" />
        <div className="min-w-0"><h2 className="truncate leading-tight font-semibold">{person(c.contact)}</h2>
          <p className="truncate text-xs text-muted-foreground">{c.channel === "form" ? t("Contact form") : c.channel === "call" ? t("Voice call") : t("Website chat")}{c.contact.name && (c.contact.email || c.contact.phone) ? ` · ${c.contact.email || c.contact.phone}` : ""}</p></div>
        <StatusPill of={{ ...c, last: c.messages.at(-1) || null }} className="max-lg:hidden" />
        <div className="ml-auto flex shrink-0 items-center gap-1.5">
          {c.status === "agent" && <Button variant="outline" size="sm" disabled={status.isPending} onClick={() => status.mutate("person")}><HandIcon />{t("Take over")}</Button>}
          {(c.status === "waiting" || c.status === "person") && <Button variant="outline" size="sm" disabled={status.isPending} onClick={() => status.mutate("agent")} aria-label={t("Give back to agent")}><BotIcon /><span className="max-lg:hidden">{t("Give back to agent")}</span><span className="max-sm:hidden lg:hidden">{t("Give back")}</span></Button>}
          {c.status !== "closed" && <Button variant="ghost" size="sm" disabled={status.isPending} onClick={() => status.mutate("closed")}><CheckIcon /><span className="max-sm:sr-only">{t("Close")}</span></Button>}
          <Sheet>
            <SheetTrigger asChild><Button variant="ghost" size="icon-sm" className="xl:hidden" aria-label={t("Contact")}><PanelRightIcon /></Button></SheetTrigger>
            <SheetContent className="w-80 gap-0 overflow-y-auto"><SheetHeader className="pb-0"><SheetTitle>{t("Contact")}</SheetTitle></SheetHeader><Side c={c} /></SheetContent>
          </Sheet>
        </div>
      </header>

      <div className="thin-scroll min-h-0 flex-1 overflow-y-auto bg-canvas/50">
        <div className="mx-auto flex max-w-3xl flex-col gap-4 px-4 py-6">
          {said.map((m, i) => <Words key={m.id} m={m} c={c} asked={said.slice(0, i).findLast((x) => x.author === "visitor")?.text} newDay={!i || day(said[i - 1].at, company.timezone) !== day(m.at, company.timezone)} />)}
          {thinking && <p className="flex items-center gap-2 self-end text-xs text-muted-foreground"><SparklesIcon className="size-3.5 animate-pulse text-primary" />{t("The agent is working on it…")}</p>}
          <div ref={end} />
        </div>
      </div>

      <footer className="border-t p-3 md:px-4">
        <div className="mx-auto max-w-3xl space-y-3">
          {c.reason && <p className="flex gap-2.5 rounded-lg bg-ask px-3 py-2.5 text-ask-foreground"><HandIcon className="mt-0.5 size-4 shrink-0" /><span><b className="font-semibold">{t("Why it is with you:")} </b>{told(c.reason)}</span></p>}
          {draft ? <Draft key={draft.id} draft={draft} c={c} /> : !thinking && c.status !== "closed" && <Compose c={c} />}
          {c.status === "closed" && <p className="text-center text-muted-foreground">{t("This conversation is closed. It opens again when the customer writes.")}</p>}
        </div>
      </footer>
    </div>
  );
}

function Words({ m, c, asked, newDay }: { m: Message; c: FullConversation; asked?: string; newDay: boolean }) {
  const { company } = useDesk(), theirs = m.author === "visitor", agent = m.author === "agent";
  const who = theirs ? person(c.contact) : agent ? t("Agent") : m.detail.name || t("Team");
  const act = ({ book: "Booked", change_booking: "Moved", cancel_booking: "Cancelled" } as Record<string, Text>)[m.detail.move || ""];
  return (
    <>
      {newDay && <p className="self-center rounded-full border bg-background px-2.5 py-0.5 text-[11px] font-medium text-muted-foreground">{day(m.at, company.timezone)}</p>}
      <div className={cn("flex max-w-[85%] gap-2.5", theirs ? "self-start" : "flex-row-reverse self-end")}>
        {theirs ? <Face of={c.contact} className="mt-0.5 size-7 text-[10px]" /> : agent
          ? <span className="mt-0.5 grid size-7 shrink-0 place-items-center rounded-full bg-primary text-primary-foreground"><SparklesIcon className="size-3.5" /></span>
          : <Face of={{ name: m.detail.name || t("Team"), email: "", phone: "" }} className="mt-0.5 size-7 text-[10px]" />}
        <div className={cn("flex min-w-0 flex-col gap-1.5", !theirs && "items-end")}>
          <div className={cn("rounded-2xl px-3.5 py-2.5 leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]",
            theirs ? "rounded-tl-md border bg-card shadow-xs" : agent ? "rounded-tr-md bg-agent" : "rounded-tr-md bg-foreground text-background")}>
            {act && <span className={cn("mb-1 flex items-center gap-1.5 text-xs font-semibold", act === "Cancelled" ? "text-muted-foreground" : "text-good-foreground")}><CalendarCheckIcon className="size-3.5" />{t(act)}</span>}
            {m.text}
          </div>
          <div className={cn("flex flex-wrap items-center gap-x-2 gap-y-1 px-1 text-[11px] text-muted-foreground", !theirs && "justify-end")}>
            <span>{m.detail.approved_by ? t("{name}, approved by {person}", { name: who, person: m.detail.approved_by }) : who} · {time(m.at, company.timezone)}</span>
            {agent && <Notes m={m} c={c} />}
            {m.author === "person" && company.role === "owner" && <Teach m={m} c={c} asked={asked} />}
          </div>
        </div>
      </div>
    </>
  );
}

/** An answer to one customer becomes an answer for all. The owner reads and changes it before it counts. */
function Teach({ m, c, asked = "" }: { m: Message; c: FullConversation; asked?: string }) {
  const mine = useMine(), [open, setOpen] = useState(false);
  const question = asked.match(/[^.!?\n]+\?/)?.[0] ?? asked.split(/(?<=[.!])\s|\n/)[0]; // the first question, or else the first sentence
  const topic = question.replace(/^\s*(?:hi|hello|hey|good (?:morning|afternoon|evening)|hallo|moin|guten (?:tag|morgen|abend)|bonjour)(?: there| zusammen)?[\s,.!–-]+/i, "").trim();
  const [title, setTitle] = useState((topic.charAt(0).toUpperCase() + topic.slice(1)).slice(0, 120)), [text, setText] = useState(m.text.slice(0, 2000));
  const save = useChange(() => mine(`/conversations/${c.id}/learn`, "POST", { message: m.id, title, text }), () => { setOpen(false); toast.success(t("The agent can use this answer now.")); });
  if (m.detail.fact && c.facts[`F${m.detail.fact}`]) return <span className="inline-flex items-center gap-1"><BookOpenCheckIcon className="size-3" />{t("The agent knows this")}</span>;
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><button type="button" className="inline-flex items-center gap-1 rounded-md border bg-background px-1.5 py-0.5 font-medium text-foreground hover:bg-muted"><BookOpenIcon className="size-3" />{t("Teach the agent")}</button></DialogTrigger>
      <DialogContent>
        <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
          <DialogHeader><DialogTitle>{t("Teach the agent this answer?")}</DialogTitle><DialogDescription>{t("It will tell this to everyone who asks. Leave out what only concerns this customer, and what only a person can do, such as sending an email.")}</DialogDescription></DialogHeader>
          <Label text={t("Topic")}><Input required maxLength={120} value={title} onChange={(e) => setTitle(e.target.value)} /></Label>
          <Label text={t("Answer")}><Textarea required maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} className="min-h-28" /></Label>
          <DialogFooter><Button type="button" variant="outline" onClick={() => setOpen(false)}>{t("Not now")}</Button><Button disabled={save.isPending}><CheckIcon />{t("Teach the agent")}</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function Notes({ m, c }: { m: Message; c: FullConversation }) {
  const names = { HOURS: t("Opening hours"), ABOUT: t("Company"), ...c.facts } as Record<string, string>;
  const sources = [...new Set((m.detail.sources || []).map((s) => names[s]).filter(Boolean))];
  return (
    <>
      {sources.map((s) => <span key={s} title={t("The agent took this from your company information")} className="inline-flex items-center gap-1 rounded-md border bg-background px-1.5 py-0.5"><BookOpenIcon className="size-3" />{s}</span>)}
      {(m.detail.stopped || m.detail.objections || []).map((s) => <span key={s} className="inline-flex items-center gap-1 text-ask-foreground"><ShieldCheckIcon className="size-3 shrink-0" />{t("Check stopped an earlier try: {why}", { why: told(s) })}</span>)}
    </>
  );
}

function Draft({ draft, c }: { draft: Message; c: FullConversation }) {
  const mine = useMine(), reply = draft.detail.move === "reply";
  const [text, setText] = useState(draft.text);
  const approve = useChange(() => mine(`/conversations/${c.id}/approve`, "POST", { text: reply ? text : null }));
  const take = useChange(() => mine(`/conversations/${c.id}/status`, "POST", { status: "person" }));
  return (
    <div className="space-y-3 rounded-xl border border-primary/30 bg-agent/50 p-3 shadow-sm">
      <p className="flex items-center gap-2 font-medium"><SparklesIcon className="size-4 text-primary" />{reply ? t("The agent wants to answer") : t("The agent wants to do this")}</p>
      {reply ? <Textarea aria-label={t("Draft")} value={text} onChange={(e) => setText(e.target.value)} className="bg-background" /> : <p className="rounded-lg border bg-background p-3">{draft.text}</p>}
      <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground"><Notes m={draft} c={c} />
        <span className="ml-auto flex gap-2"><Button variant="ghost" size="sm" onClick={() => take.mutate()} disabled={take.isPending}>{t("Answer myself")}</Button>
          <Button size="sm" onClick={() => approve.mutate()} disabled={approve.isPending || !text.trim()}>{reply ? <><SendIcon />{t("Send")}</> : <><CheckIcon />{t("Approve")}</>}</Button></span></div>
    </div>
  );
}

function Compose({ c }: { c: FullConversation }) {
  const mine = useMine(), [text, setText] = useState("");
  const send = useChange(() => mine(`/conversations/${c.id}/messages`, "POST", { text }), () => setText(""));
  const submit = () => { if (text.trim() && !send.isPending) send.mutate(); };
  return (
    <form onSubmit={(e) => { e.preventDefault(); submit(); }} className="rounded-xl border border-input bg-card shadow-xs transition-shadow focus-within:border-ring focus-within:ring-3 focus-within:ring-ring/20">
      <Textarea value={text} onChange={(e) => setText(e.target.value)} aria-label={t("Your answer")} placeholder={t("Write to {name}", { name: person(c.contact) })} maxLength={2000}
        onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); submit(); } }}
        className="max-h-48 min-h-12 resize-none border-0 bg-transparent shadow-none focus-visible:ring-0 dark:bg-transparent" />
      <div className="flex items-center gap-2 px-3 pb-2.5 text-xs text-muted-foreground">
        {c.contact.email && <span className="inline-flex items-center gap-1.5"><MailIcon className="size-3.5" />{t("Also goes to {email}", { email: c.contact.email })}</span>}
        <Button size="sm" className="ml-auto" disabled={!text.trim() || send.isPending}><SendIcon />{t("Send")}</Button>
      </div>
    </form>
  );
}

export function StageSelect({ contact, className }: { contact: Contact; className?: string }) {
  const mine = useMine();
  const change = useChange((stage: string) => mine(`/contacts/${contact.id}`, "PATCH", { stage }));
  return (
    <Select value={contact.stage} onValueChange={change.mutate}>
      <SelectTrigger size="sm" className={cn("w-full", className)} aria-label={t("Stage of {name}", { name: person(contact) })}><SelectValue /></SelectTrigger>
      <SelectContent>{(Object.keys(STAGES) as Stage[]).map((s) => <SelectItem key={s} value={s}><StageLabel stage={s} /></SelectItem>)}</SelectContent>
    </Select>
  );
}

function Side({ c }: { c: FullConversation }) {
  const mine = useMine(), { company } = useDesk();
  const cancel = useChange((id: number) => mine(`/bookings/${id}/cancel`, "POST"));
  const coming = c.bookings.filter((b) => b.status === "booked");
  return (
    <div className="divide-y">
      <div className="space-y-3.5 p-4">
        <div className="flex flex-col items-center gap-2 pt-2 pb-1 text-center"><Face of={c.contact} className="size-14 text-lg" /><b className="max-w-full truncate text-base font-semibold">{person(c.contact)}</b></div>
        <Label text={t("Stage")}><StageSelect contact={c.contact} /></Label>
        {([["name", "Name"], ["email", "Email"], ["phone", "Phone"]] as const).map(([key, label]) => <Label key={key} text={t(label)}><Saved c={c} name={key} /></Label>)}
        <Label text={t("Notes")}><Saved c={c} name="notes" /></Label>
      </div>
      <div className="space-y-2.5 p-4">
        <h3 className="text-xs font-medium text-muted-foreground">{t("Appointments")}</h3>
        {coming.map((b) => (
          <div key={b.id} className="rounded-lg border bg-card p-3 shadow-xs">
            <p className="flex items-center gap-2 font-medium"><CalendarCheckIcon className="size-4 text-good-solid" />{b.service}</p>
            <p className="mt-0.5 text-muted-foreground">{day(b.start, company.timezone)}, {t("{from} to {to}", { from: time(b.start, company.timezone), to: time(b.end, company.timezone) })}</p>
            <Sure title={t("Cancel {service}?", { service: b.service })} text={t("{name} gets a message that the appointment on {day} is cancelled.", { name: person(c.contact), day: day(b.start, company.timezone) })} yes={t("Cancel appointment")} onYes={() => cancel.mutate(b.id)}>
              <Button variant="link" size="sm" className="h-auto p-0 pt-1 text-xs text-muted-foreground hover:text-destructive">{t("Cancel")}</Button>
            </Sure>
          </div>
        ))}
        {!coming.length && <p className="text-muted-foreground">{t("None")}</p>}
      </div>
      <p className="p-4 text-xs text-muted-foreground">{t("AI cost of this conversation: {amount}", { amount: money(c.cost_usd, 4) })}</p>
    </div>
  );
}

const Label = ({ text, children }: { text: string; children: React.ReactNode }) => <label className="block space-y-1"><span className="text-xs font-medium text-muted-foreground">{text}</span>{children}</label>;

/** Saves itself when the person leaves the field. */
function Saved({ c, name }: { c: FullConversation; name: "name" | "email" | "phone" | "notes" }) {
  const mine = useMine(), stored = c.contact[name];
  const [value, setValue] = useState(stored), before = useRef(stored);
  if (before.current !== stored) { if (value === before.current) setValue(stored); before.current = stored; } // the agent may learn it meanwhile
  const save = useChange(() => mine(`/contacts/${c.contact.id}`, "PATCH", { [name]: value }));
  const props = { value, onChange: (e: { target: { value: string } }) => setValue(e.target.value), onBlur: () => { if (value !== stored) save.mutate(); } };
  return name === "notes" ? <Textarea {...props} rows={3} placeholder={t("Only your team sees this")} /> : <Input {...props} type={name === "email" ? "email" : name === "phone" ? "tel" : "text"} className="h-8" />;
}
