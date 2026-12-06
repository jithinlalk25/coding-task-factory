// Theme choice: light, dark or follow the system. /theme.js applies the saved choice before first paint;
// this module changes it at runtime and keeps "system" in step with the OS setting.
import { useEffect, useState } from "react";

export type ThemePref = "light" | "dark" | "system";
const KEY = "tf-theme";
const media = () => window.matchMedia?.("(prefers-color-scheme: dark)");

function readPref(): ThemePref {
  try {
    const v = localStorage.getItem(KEY);
    if (v === "light" || v === "dark") return v;
  } catch {
    /* storage blocked: fall back to the system setting */
  }
  return "system";
}

function apply(pref: ThemePref): void {
  const dark = pref === "dark" || (pref === "system" && !!media()?.matches);
  const root = document.documentElement;
  root.setAttribute("data-theme", dark ? "dark" : "light");
  root.setAttribute("data-theme-pref", pref);
}

export function useTheme(): [ThemePref, (p: ThemePref) => void] {
  const [pref, setPref] = useState<ThemePref>(readPref);

  // Another tab changed the theme: follow it.
  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key === KEY || e.key === null) setPref(readPref());
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  useEffect(() => {
    apply(pref);
    if (pref !== "system") return;
    const m = media();
    if (!m) return;
    const onChange = () => apply("system");
    m.addEventListener("change", onChange);
    return () => m.removeEventListener("change", onChange);
  }, [pref]);

  const choose = (p: ThemePref) => {
    try {
      if (p === "system") localStorage.removeItem(KEY);
      else localStorage.setItem(KEY, p);
    } catch {
      /* not saved, still applied for this page */
    }
    setPref(p);
  };
  return [pref, choose];
}
