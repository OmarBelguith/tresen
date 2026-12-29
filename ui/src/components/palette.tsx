import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { type Contact, useDesk, useMine } from "@/lib/api";
import { person } from "@/lib/format";
import { t } from "@/lib/i18n";
import { go } from "@/lib/route";
import { PAGES } from "@/shell";
import { Face } from "./bits";
import { CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "./ui/command";

export function Palette({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const { company } = useDesk(), mine = useMine();
  const contacts = useQuery({ queryKey: ["contacts", company.id], queryFn: () => mine<Contact[]>("/contacts"), enabled: open });
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if (e.key === "k" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); onOpenChange(!open); } };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, [open, onOpenChange]);
  const pick = (path: string) => () => { onOpenChange(false); go(path); };
  return (
    <CommandDialog open={open} onOpenChange={onOpenChange} title={t("Search")} description={t("Find a customer or a page")}>
      <CommandInput placeholder={t("Find a customer or a page")} />
      <CommandList>
        <CommandEmpty>{t("Nothing found.")}</CommandEmpty>
        <CommandGroup heading={t("Pages")}>{PAGES.map(([key, label, Icon]) => <CommandItem key={key} onSelect={pick(key)}><Icon />{t(label)}</CommandItem>)}</CommandGroup>
        <CommandGroup heading={t("Customers")}>
          {contacts.data?.map((c) => (
            <CommandItem key={c.id} value={`${person(c)} ${c.email} ${c.phone} ${c.id}`} onSelect={pick(c.conversation ? `inbox/${c.conversation}` : "contacts")}>
              <Face of={c} className="size-6 text-[10px]" />{person(c)}<span className="ml-auto truncate text-xs text-muted-foreground">{c.name && (c.email || c.phone)}</span>
            </CommandItem>
          ))}
        </CommandGroup>
      </CommandList>
    </CommandDialog>
  );
}
