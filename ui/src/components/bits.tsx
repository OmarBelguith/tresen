import { useMutation, useQueryClient } from "@tanstack/react-query";
import { BotIcon, CheckIcon, HandIcon, type LucideIcon, PenLineIcon, UserRoundIcon } from "lucide-react";
import type { CSSProperties, ReactNode } from "react";
import { toast } from "sonner";
import type { Contact, InboxItem, Stage } from "@/lib/api";
import { hueOf, person } from "@/lib/format";
import { type Text, t } from "@/lib/i18n";
import { cn } from "@/lib/utils";

export const hue = (value: number) => ({ "--hue": value }) as CSSProperties;

export function Face({ of, className }: { of: Pick<Contact, "name" | "email" | "phone">; className?: string }) {
  const letters = (of.name || of.email).split(/[\s@.]+/).filter(Boolean).slice(0, of.name ? 2 : 1).map((x) => x[0].toUpperCase()).join("");
  return (
    <span aria-hidden style={hue(hueOf(person(of)))}
      className={cn("grid size-9 shrink-0 select-none place-items-center rounded-full text-xs font-semibold", letters ? "tint" : "bg-secondary text-muted-foreground", className)}>
      {letters || <UserRoundIcon className="size-4" />}
    </span>
  );
}

const STATES: Record<string, [Text, string, LucideIcon]> = {
  agent: ["Agent", "bg-agent text-agent-foreground", BotIcon],
  draft: ["Draft to approve", "bg-ask text-ask-foreground", PenLineIcon],
  waiting: ["Needs you", "bg-ask text-ask-foreground", HandIcon],
  person: ["With the team", "bg-secondary text-secondary-foreground", UserRoundIcon],
  closed: ["Closed", "bg-secondary text-muted-foreground", CheckIcon],
};
type Item = Pick<InboxItem, "status" | "last">;
export const isDraft = (c: Item) => c.status === "agent" && c.last?.author === "draft";
export const needsYou = (c: Item) => c.status === "waiting" || isDraft(c);

export function StatusPill({ of, className }: { of: Item; className?: string }) {
  const [label, look, Icon] = STATES[isDraft(of) ? "draft" : of.status];
  return <span className={cn("inline-flex h-5 shrink-0 items-center gap-1 rounded-full px-2 text-[11px] font-medium whitespace-nowrap", look, className)}><Icon className="size-3" />{t(label)}</span>;
}

export const STAGES: Record<Stage, [Text, string]> = {
  new: ["New", "bg-primary"], talking: ["Talking", "bg-ask-solid"], booked: ["Booked", "bg-good-solid"], won: ["Won", "bg-[oklch(0.6_0.17_300)]"], lost: ["Lost", "bg-muted-foreground/50"],
};
export const StageLabel = ({ stage }: { stage: Stage }) => (
  <span className="inline-flex items-center gap-2"><i className={cn("size-2 rounded-full", STAGES[stage][1])} />{t(STAGES[stage][0])}</span>
);

export function Empty({ icon: Icon, title, children }: { icon: LucideIcon; title: string; children?: ReactNode }) {
  return (
    <div className="grid h-full place-content-center justify-items-center gap-1 p-8 text-center text-balance">
      <span className="mb-2 grid size-11 place-items-center rounded-xl border bg-card text-muted-foreground shadow-xs"><Icon className="size-5" /></span>
      <p className="font-medium">{title}</p>
      {children && <p className="max-w-xs text-muted-foreground">{children}</p>}
    </div>
  );
}

/** A change on the server: tells the person when it fails, and refreshes what is on screen when it worked. */
export function useChange<T = void>(work: (value: T) => Promise<unknown>, done?: () => void) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: work,
    onSuccess: async () => { done?.(); await client.invalidateQueries(); },
    onError: (e) => toast.error(e.message),
  });
}
