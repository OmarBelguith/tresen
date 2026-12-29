import { useSyncExternalStore } from "react";

const listen = (f: () => void) => { addEventListener("hashchange", f); return () => removeEventListener("hashchange", f); };
/** #/inbox/12 becomes ["inbox", 12]. */
export function useRoute(): [string, number | null] {
  const [page, number] = useSyncExternalStore(listen, () => location.hash).slice(2).split("/");
  return [page || "inbox", Number(number) || null];
}
export const go = (path: string) => { location.hash = `#/${path}`; };
