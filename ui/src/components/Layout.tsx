import { useEffect, useRef } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { api } from "../lib/api";
import { shortCommit, str } from "../lib/format";
import { useTheme, type ThemePref } from "../lib/theme";
import { useApi } from "../lib/useApi";
import { Icon, type IconName } from "./Icon";
import { StatusBadge } from "./Status";

const NAV: { to: string; label: string; icon: IconName; end?: boolean }[] = [
  { to: "/", label: "Overview", icon: "home", end: true },
  { to: "/how-it-works", label: "How it works", icon: "flow" },
  { to: "/runs", label: "Runs", icon: "run" },
  { to: "/tasks", label: "Tasks", icon: "tasks" },
  { to: "/variation", label: "Variation", icon: "grid" },
  { to: "/grader", label: "Grader & limits", icon: "shield" },
  { to: "/repo", label: "Repo", icon: "repo" },
  { to: "/environment", label: "Environment", icon: "gear" },
];

const THEMES: { value: ThemePref; label: string; icon: IconName }[] = [
  { value: "light", label: "Light", icon: "sun" },
  { value: "dark", label: "Dark", icon: "moon" },
  { value: "system", label: "System", icon: "monitor" },
];

function ThemeSwitch() {
  const [pref, choose] = useTheme();
  return (
    <div className="theme-switch">
      <span id="theme-label" className="theme-label">Theme</span>
      <div className="theme-icons" role="group" aria-labelledby="theme-label">
        {THEMES.map((t) => (
          <button key={t.value} type="button" aria-pressed={pref === t.value} aria-label={t.label} onClick={() => choose(t.value)}
            title={t.value === "system" ? "System (follow the OS setting)" : t.label}>
            <Icon name={t.icon} />
          </button>
        ))}
      </div>
    </div>
  );
}

export function Layout() {
  const overview = useApi(() => api.overview(), [], 15000);
  // The repo and base commit come from the dataset when there is one, else from the repo pack.
  const pack = useApi(() => api.defaultPack().catch(() => undefined), []);
  const loc = useLocation();
  const mainRef = useRef<HTMLElement>(null);
  const first = useRef(true);

  // On navigation, move focus to the new page's heading so screen readers announce it (the page itself if the
  // heading is not there yet, for example while it loads).
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    const id = window.requestAnimationFrame(() => {
      const h1 = mainRef.current?.querySelector("h1");
      if (h1) {
        h1.setAttribute("tabindex", "-1");
        h1.focus();
      } else {
        mainRef.current?.focus();
      }
    });
    return () => window.cancelAnimationFrame(id);
  }, [loc.pathname]);

  const ds = overview.data?.dataset;
  const active = overview.data?.runs.active ?? [];
  return (
    <div className="shell">
      <a className="skip-link" href="#main">Skip to content</a>
      <header className="sidebar">
        <NavLink to="/" className="brand">
          <svg className="brand-mark" viewBox="0 0 32 32" aria-hidden="true">
            <rect width="32" height="32" rx="7" fill="var(--accent)" />
            <path d="M8 10h16M8 16h11M8 22h7" stroke="var(--accent-ink)" strokeWidth="3" strokeLinecap="round" />
            <circle cx="23" cy="22" r="3" fill="var(--accent-ink)" />
          </svg>
          <span>
            <span className="brand-name">Task Factory</span>
            {/* blank (not "repo @ –") until the dataset or the pack says which repo; the repo name only, so it fits one line */}
            <span className="brand-sub" title={ds?.repo ?? str(pack.data?.repo.slug) ?? undefined}>
              {ds || pack.data ? `${(ds?.repo ?? str(pack.data?.repo.slug) ?? "repo").split("/").pop()} @ ${shortCommit(ds?.base_commit ?? str(pack.data?.repo.base_commit))}` : "\u00a0"}
            </span>
          </span>
        </NavLink>
        <nav aria-label="Main">
          <div className="nav-label">Pages</div>
          <ul className="nav">
            {NAV.map((n) => (
              <li key={n.to}>
                <NavLink to={n.to} end={n.end}>
                  <Icon name={n.icon} />
                  {n.label}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
        <ThemeSwitch />
        <div className="sidebar-foot">
          {active.length > 0 ? (
            <NavLink to={`/runs/${active[0]}`} className="sidebar-run" title={`Run ${active[0]} in progress`}>
              <StatusBadge status="running">Run in progress</StatusBadge>
              <span className="sidebar-run-id">{active[0]}</span>
            </NavLink>
          ) : (
            <span>No run in progress</span>
          )}
          <span>
            API key:{" "}
            {overview.data ? (
              <StatusBadge status={overview.data.keys.ANTHROPIC_API_KEY ?? "not set"}>
                {overview.data.keys.ANTHROPIC_API_KEY ?? "not set"}
              </StatusBadge>
            ) : <span className="muted">checking…</span>}
          </span>
          <span className="small">Local only · 127.0.0.1</span>
        </div>
      </header>
      <main id="main" className="main" ref={mainRef} tabIndex={-1} style={{ outline: "none" }}>
        <Outlet />
      </main>
    </div>
  );
}
