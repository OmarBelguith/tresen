import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, ApiError, DeskContext, type Me } from "./lib/api";
import { setZone, useLanguage } from "./lib/i18n";
import { go, useRoute } from "./lib/route";
import { Calendar } from "./pages/calendar";
import { Contacts } from "./pages/contacts";
import { Inbox } from "./pages/inbox";
import { Setup } from "./pages/setup";
import { Today } from "./pages/today";
import { SignIn } from "./pages/signin";
import { Shell } from "./shell";

const PAGES = { today: Today, inbox: Inbox, calendar: Calendar, contacts: Contacts, setup: Setup };

export function App() {
  const client = useQueryClient();
  const [page] = useRoute();
  useLanguage();
  const [chosen, setChosen] = useState(() => Number(localStorage.getItem("tresen:company")));
  const me = useQuery({
    queryKey: ["me"], refetchInterval: 60_000,
    queryFn: () => api<Me>("/me").catch((e) => { if (e instanceof ApiError && e.status === 401) return null; throw e; }),
  });

  // Any call can find out that the session has ended.
  useEffect(() => client.getQueryCache().subscribe((event) => {
    const error = event.query.state.error;
    if (event.type === "updated" && error instanceof ApiError && error.status === 401) client.setQueryData(["me"], null);
  }), [client]);

  if (me.isPending) return null;
  if (me.error) return <p className="grid min-h-dvh place-items-center text-muted-foreground">{me.error.message}</p>;
  if (!me.data) return <SignIn onDone={() => client.invalidateQueries({ queryKey: ["me"] })} />;

  const company = me.data.companies.find((c) => c.id === chosen) || me.data.companies[0];
  setZone(company.timezone);
  const Page = PAGES[page as keyof typeof PAGES] || Inbox;
  return (
    <DeskContext value={{
      me: me.data, company,
      choose: (id) => { localStorage.setItem("tresen:company", String(id)); setChosen(id); go("inbox"); },
      signOut: async () => { await api("/signout", "POST").catch(() => {}); client.setQueryData(["me"], null); client.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" }); },
    }}>
      <Shell><Page key={company.id} /></Shell>
    </DeskContext>
  );
}
