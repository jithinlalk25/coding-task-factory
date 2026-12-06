import type { ReactNode } from "react";
import { STATUS_WORD } from "../lib/glossary";
import { Icon, type IconName } from "./Icon";

type Tone = "pass" | "hard" | "warn" | "fail" | "idle" | "info";

const TONE: Record<string, [Tone, IconName]> = {
  pass: ["pass", "check"],
  ok: ["pass", "check"],
  valid: ["pass", "check"],
  hard: ["hard", "check"],
  set: ["pass", "check"],
  warn: ["warn", "warn"],
  note: ["idle", "dot"],
  retry: ["warn", "retry"],
  fail: ["fail", "x"],
  failed: ["fail", "x"],
  rejected: ["fail", "x"],
  error: ["fail", "x"],
  aborted: ["idle", "stop"],
  "not set": ["fail", "x"],
  missing: ["idle", "dash"],
  skipped: ["idle", "dash"],
  not_hard: ["idle", "dash"],
  pending: ["idle", "clock"],
  queued: ["idle", "clock"],
  stopped: ["idle", "stop"],
  ended: ["warn", "warn"],
  unknown: ["idle", "dash"],
  running: ["info", "spinner"],
  starting: ["info", "spinner"],
  started: ["info", "spinner"],
};

/** A status pill: always icon + word, never colour alone. */
export function StatusBadge({ status, children, title }: { status: string; children?: ReactNode; title?: string }) {
  const [tone, icon] = TONE[status] ?? ["idle", "dash"];
  return (
    <span className={`badge ${tone}`} title={title}>
      <Icon name={icon} className={icon === "spinner" ? "spin" : undefined} />
      {children ?? STATUS_WORD[status] ?? status}
    </span>
  );
}

export function Pill({ tone = "outline", children, title }: { tone?: Tone | "outline"; children: ReactNode; title?: string }) {
  return (
    <span className={`badge ${tone}`} title={title}>
      {children}
    </span>
  );
}
