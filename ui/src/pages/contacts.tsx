import { useQuery } from "@tanstack/react-query";
import { MailIcon, MessageSquareTextIcon, MoreHorizontalIcon, PhoneIcon, SearchIcon, Trash2Icon, UsersIcon } from "lucide-react";
import { useState } from "react";
import { Empty, Face, StageLabel, STAGES, useChange } from "@/components/bits";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { type Contact, type Stage, useDesk, useMine } from "@/lib/api";
import { person } from "@/lib/format";
import { t } from "@/lib/i18n";
import { cn } from "@/lib/utils";

export function Contacts() {
  const { company } = useDesk(), mine = useMine();
  const { data } = useQuery({ queryKey: ["contacts", company.id], queryFn: () => mine<Contact[]>("/contacts"), refetchInterval: 5000 });
  const [words, setWords] = useState(""), [over, setOver] = useState<Stage | null>(null), [erasing, setErasing] = useState<Contact | null>(null);
  const move = useChange(({ id, stage }: { id: number; stage: Stage }) => mine(`/contacts/${id}`, "PATCH", { stage }));
  const erase = useChange((id: number) => mine(`/contacts/${id}`, "DELETE"));
  if (!data) return null;
  const found = data.filter((p) => `${p.name} ${p.email} ${p.phone} ${p.notes}`.toLowerCase().includes(words.toLowerCase()));

  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center gap-3 border-b px-4 py-2.5">
        <h1 className="text-base font-semibold tracking-tight">{t("Contacts")}</h1><span className="text-muted-foreground tabular-nums">{data.length}</span>
        <div className="relative ml-auto w-full max-w-56"><SearchIcon className="absolute top-2 left-2.5 size-4 text-muted-foreground" />
          <Input aria-label={t("Search contacts")} placeholder={t("Search")} value={words} onChange={(e) => setWords(e.target.value)} className="h-8 bg-muted/60 pl-8 shadow-none" /></div>
      </header>
      {!data.length ? <Empty icon={UsersIcon} title={t("No contacts yet")}>{t("Everyone who writes or books appears here.")}</Empty> : (
        <div className="thin-scroll flex min-h-0 flex-1 snap-x gap-3 overflow-x-auto bg-canvas/50 p-3">
          {(Object.keys(STAGES) as Stage[]).map((stage) => {
            const here = found.filter((p) => p.stage === stage);
            return (
              <section key={stage} aria-label={t(STAGES[stage][0])} onDragOver={(e) => { e.preventDefault(); setOver(stage); }} onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(null); }}
                onDrop={(e) => { e.preventDefault(); setOver(null); const id = Number(e.dataTransfer.getData("text/plain")); if (data.find((p) => p.id === id)?.stage !== stage) move.mutate({ id, stage }); }}
                className={cn("flex w-64 min-w-56 shrink-0 snap-start flex-col rounded-xl border border-transparent bg-muted transition-colors lg:flex-1", over === stage && "border-primary/50 bg-agent")}>
                <h2 className="flex items-center justify-between px-3 pt-3 pb-2 font-medium"><StageLabel stage={stage} /><span className="text-xs text-muted-foreground tabular-nums">{here.length}</span></h2>
                <div className="thin-scroll flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto px-2 pb-2">
                  {here.map((p) => <Card key={p.id} p={p} onMove={(to) => move.mutate({ id: p.id, stage: to })} onErase={() => setErasing(p)} />)}
                </div>
              </section>
            );
          })}
        </div>
      )}
      <AlertDialog open={!!erasing} onOpenChange={(open) => { if (!open) setErasing(null); }}>
        <AlertDialogContent>
          <AlertDialogHeader><AlertDialogTitle>{t("Erase {name}?", { name: erasing ? person(erasing) : "" })}</AlertDialogTitle><AlertDialogDescription>{t("This also erases all messages and appointments. It cannot be undone.")}</AlertDialogDescription></AlertDialogHeader>
          <AlertDialogFooter><AlertDialogCancel>{t("Keep")}</AlertDialogCancel><AlertDialogAction variant="destructive" onClick={() => erasing && erase.mutate(erasing.id)}>{t("Erase")}</AlertDialogAction></AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

function Card({ p, onMove, onErase }: { p: Contact; onMove: (stage: Stage) => void; onErase: () => void }) {
  const { company } = useDesk(), line = "flex items-center gap-1.5 truncate text-xs text-muted-foreground [&_svg]:size-3.5 [&_svg]:shrink-0";
  return (
    <article draggable onDragStart={(e) => { e.dataTransfer.setData("text/plain", String(p.id)); e.dataTransfer.effectAllowed = "move"; }}
      className="group cursor-grab rounded-lg border bg-card p-3 shadow-xs transition-shadow hover:shadow-md active:cursor-grabbing">
      <div className="flex items-center gap-2.5">
        <Face of={p} className="size-8 text-[11px]" />
        {p.conversation ? <a draggable={false} href={`#/inbox/${p.conversation}`} className="min-w-0 flex-1 truncate font-medium hover:underline">{person(p)}</a> : <b className="min-w-0 flex-1 truncate font-medium">{person(p)}</b>}
        <DropdownMenu>
          <DropdownMenuTrigger asChild><Button variant="ghost" size="icon-sm" className="-mr-1.5 size-7 text-muted-foreground" aria-label={t("More for {name}", { name: person(p) })}><MoreHorizontalIcon /></Button></DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-44">
            {p.conversation && <><DropdownMenuItem asChild><a href={`#/inbox/${p.conversation}`}><MessageSquareTextIcon />{t("Open chat")}</a></DropdownMenuItem><DropdownMenuSeparator /></>}
            <DropdownMenuLabel className="text-xs font-normal text-muted-foreground">{t("Move to")}</DropdownMenuLabel>
            {(Object.keys(STAGES) as Stage[]).filter((s) => s !== p.stage).map((s) => <DropdownMenuItem key={s} onSelect={() => onMove(s)}><StageLabel stage={s} /></DropdownMenuItem>)}
            {company.role === "owner" && <><DropdownMenuSeparator /><DropdownMenuItem variant="destructive" onSelect={onErase}><Trash2Icon />{t("Erase")}</DropdownMenuItem></>}
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
      <div className="mt-2 space-y-1">
        {p.name && p.email && <p className={line}><MailIcon />{p.email}</p>}
        {p.phone && (p.name || p.email) && <p className={line}><PhoneIcon />{p.phone}</p>}
        {p.notes && <p className="line-clamp-3 rounded-md bg-muted px-2 py-1.5 text-xs">{p.notes}</p>}
      </div>
    </article>
  );
}
