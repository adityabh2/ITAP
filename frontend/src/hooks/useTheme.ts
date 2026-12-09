import { useEffect, useState } from "react";

type Theme = "light" | "dark";
const KEY = "itap.theme";

function preferred(): Theme {
  const saved = localStorage.getItem(KEY);
  if (saved === "light" || saved === "dark") return saved;
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function apply(t: Theme) {
  document.documentElement.classList.toggle("dark", t === "dark");
  window.dispatchEvent(new CustomEvent("so-theme", { detail: t }));
}

export function initTheme() {
  apply(preferred());
}

export function useTheme() {
  const [theme, setTheme] = useState<Theme>(() => (document.documentElement.classList.contains("dark") ? "dark" : "light"));
  useEffect(() => {
    const on = (e: Event) => setTheme((e as CustomEvent<Theme>).detail);
    window.addEventListener("so-theme", on);
    return () => window.removeEventListener("so-theme", on);
  }, []);
  const toggle = () => {
    const next: Theme = theme === "dark" ? "light" : "dark";
    localStorage.setItem(KEY, next);
    apply(next);
  };
  return { theme, toggle };
}
