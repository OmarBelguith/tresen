export type Theme = "light" | "dark" | "system";
const dark = matchMedia("(prefers-color-scheme: dark)");
export const theme = () => (localStorage.getItem("tresen:theme") as Theme) || "system";
const apply = () => document.documentElement.classList.toggle("dark", theme() === "dark" || (theme() === "system" && dark.matches));
export function setTheme(next: Theme) { localStorage.setItem("tresen:theme", next); apply(); }
dark.addEventListener("change", apply);
apply();
