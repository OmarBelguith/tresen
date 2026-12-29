import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowRightIcon, CalendarCheckIcon, SparklesIcon } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";
import { language, LANGUAGES, setLanguage, t } from "@/lib/i18n";
import { go } from "@/lib/route";

/** Which post led here, from a link such as /?from=linkedin. */
const SOURCE = new URLSearchParams(location.search).get("from") ?? "";

export function SignIn({ onDone }: { onDone: () => void }) {
  const start = useQuery({ queryKey: ["start"], queryFn: () => api<{ signup: boolean; demo: boolean }>(`/start?source=${encodeURIComponent(SOURCE)}`), staleTime: Infinity });
  const [wants, setWants] = useState<boolean | null>(null);
  const creating = !!start.data?.signup && (wants ?? true);
  const enter = useMutation({
    mutationFn: (f: Record<string, unknown>) => (creating ? api("/signup", "POST", { ...f, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone }) : api("/signin", "POST", f)),
    onSuccess: () => { go(creating ? "setup" : "inbox"); onDone(); },
  });
  const demo = useMutation({ mutationFn: () => api("/demo", "POST", { language: language(), source: SOURCE }), onSuccess: () => { go("inbox"); onDone(); } });
  const submit = (e: FormEvent<HTMLFormElement>) => { e.preventDefault(); enter.mutate(Object.fromEntries(new FormData(e.currentTarget))); };
  if (!start.data) return null;
  const field = (name: string, label: string, props: React.ComponentProps<"input">) => <div className="space-y-1.5"><Label htmlFor={name}>{label}</Label><Input id={name} name={name} required {...props} /></div>;

  return (
    <div className="grid min-h-dvh bg-background lg:grid-cols-2">
      <main className="flex flex-col p-6 sm:p-10">
        <p className="flex items-center gap-2.5 text-base font-semibold"><img src="/web/icon.svg" alt="" className="size-8" />Tresen
          <span className="ml-auto flex gap-1 text-sm font-normal">{LANGUAGES.map(([key, label]) => <button key={key} type="button" lang={key} aria-pressed={language() === key} onClick={() => setLanguage(key)} className="rounded-md px-2 py-1 text-muted-foreground hover:text-foreground aria-pressed:bg-secondary aria-pressed:text-foreground">{label}</button>)}</span></p>
        <div className="m-auto w-full max-w-sm space-y-6 py-10">
          <div><h1 className="text-2xl font-semibold tracking-tight text-balance">{start.data.demo ? t("An AI front desk you can let answer") : creating ? t("Open your front desk") : t("Welcome back")}</h1><p className="mt-1.5 text-muted-foreground">{start.data.demo ? t("It answers customers and books appointments. Code checks every price, time and booking before it goes out.") : t("It answers, books and knows when to call a person.")}</p></div>
          {start.data.demo && (
            <div className="space-y-3 rounded-xl border bg-agent/60 p-4">
              <p className="font-semibold">{t("Try it with a made-up plumbing and heating company")}</p>
              <p className="text-muted-foreground">{t("You get your own copy for 24 hours. Write as a customer, then see it here as the team. Please enter no real personal data.")}</p>
              <Button className="w-full" onClick={() => demo.mutate()} disabled={demo.isPending}>{demo.isPending ? t("Opening…") : t("Open the demo")}<ArrowRightIcon /></Button>
              {demo.error && <p role="alert" className="text-destructive">{demo.error.message}</p>}
            </div>
          )}
          {(!start.data.demo || wants === false) && <form onSubmit={submit} className="space-y-4">
            {creating && field("company", t("Company"), { maxLength: 120 })}
            {creating && field("name", t("Your name"), { maxLength: 120, autoComplete: "name" })}
            {field("email", t("Email"), { type: "email", autoComplete: "email" })}
            {field("password", t("Password"), { type: "password", autoComplete: creating ? "new-password" : "current-password", minLength: creating ? 10 : undefined, placeholder: creating ? t("At least 10 characters") : undefined })}
            {enter.error && <p role="alert" className="text-destructive">{enter.error.message}</p>}
            <Button className="w-full" variant={start.data.demo ? "outline" : "default"} disabled={enter.isPending}>{creating ? t("Create company") : t("Sign in")}</Button>
          </form>}
          {start.data.demo && (
            <div className="space-y-1 text-center text-muted-foreground">
              <p>{t("Free and open source")} · <a href="https://github.com/OmarBelguith/tresen" target="_blank" rel="noreferrer" className="font-medium text-foreground underline underline-offset-4">{t("See the code")}</a>{wants !== false && <> · <button type="button" className="hover:text-foreground" onClick={() => setWants(false)}>{t("Sign in")}</button></>}</p>
              <p className="text-xs">{t("Tresen is German for the counter at the front.")}</p>
            </div>
          )}
          {start.data.signup && <Button variant="link" className="h-auto w-full p-0 text-muted-foreground" onClick={() => setWants(!creating)}>{creating ? t("I already have an account") : t("Create a company")}</Button>}
        </div>
      </main>
      <aside aria-hidden className="relative m-3 hidden place-content-center gap-4 overflow-hidden rounded-2xl bg-[radial-gradient(120%_90%_at_80%_0%,oklch(0.66_0.17_255),oklch(0.45_0.2_264)_55%,oklch(0.3_0.13_268))] p-12 lg:grid">
        <p className="max-w-sm justify-self-start rounded-2xl rounded-tl-md bg-white px-4 py-3 text-slate-800 shadow-xl">{t("Hi, my furnace blows cold air. What would a visit cost, and can you come Thursday?")}</p>
        <p className="max-w-sm justify-self-end rounded-2xl rounded-tr-md bg-white/15 px-4 py-3 text-white ring-1 ring-white/25 backdrop-blur"><span className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-white/80"><SparklesIcon className="size-3.5" />{t("Agent")}</span>{t("A repair visit costs $89. On Thursday, 8:00 AM and 11:00 AM are free.")}</p>
        <p className="max-w-sm justify-self-start rounded-2xl rounded-tl-md bg-white px-4 py-3 text-slate-800 shadow-xl">{t("8 works. Emily Carter")}</p>
        <p className="flex max-w-sm items-center gap-3 justify-self-end rounded-2xl rounded-tr-md bg-white/15 px-4 py-3 text-white ring-1 ring-white/25 backdrop-blur"><CalendarCheckIcon className="size-5 text-[#ffcc57]" />{t("Booked: Repair visit, Thursday at 8:00 AM")}</p>
      </aside>
    </div>
  );
}
