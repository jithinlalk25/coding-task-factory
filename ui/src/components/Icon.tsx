// Inline stroke icons (no icon font, no network). Decorative by default: pair them with text.

const PATHS = {
  check: "M3.5 8.5l3 3 6-7",
  x: "M4 4l8 8M12 4l-8 8",
  warn: "M8 2.5l6 11H2l6-11zM8 6.5v3.2M8 11.6v.1",
  dash: "M4 8h8",
  dot: "M8 8h.01",
  clock: "M8 2.5a5.5 5.5 0 1 0 0 11 5.5 5.5 0 0 0 0-11zM8 5v3.2l2 1.3",
  retry: "M3 8a5 5 0 0 1 8.6-3.5M13 8a5 5 0 0 1-8.6 3.5M11.5 2v2.8H8.7M4.5 14v-2.8h2.8",
  spinner: "M8 2.5a5.5 5.5 0 1 1-5.5 5.5",
  play: "M5 3.5v9l7-4.5-7-4.5z",
  pause: "M5.5 3.5v9M10.5 3.5v9",
  stop: "M4.5 4.5h7v7h-7z",
  refresh: "M13 8a5 5 0 1 1-1.5-3.6M13 2.8v2.6h-2.6",
  chevron: "M6 4l4 4-4 4",
  external: "M9 3h4v4M13 3L7.5 8.5M11 9.5V13H3V5h3.5",
  home: "M2.5 7.5L8 3l5.5 4.5V13h-3.5V9.5h-4V13H2.5z",
  run: "M3 3.5h10M3 8h6M3 12.5h8M12.5 9.5l2 2-2 2",
  tasks: "M3 3.5h10v9H3zM3 6.5h10M6 9h4",
  grid: "M2.5 2.5h4.5v4.5H2.5zM9 2.5h4.5v4.5H9zM2.5 9h4.5v4.5H2.5zM9 9h4.5v4.5H9z",
  shield: "M8 2l5 2v4c0 3-2.2 5.2-5 6-2.8-.8-5-3-5-6V4l5-2zM5.8 8l1.6 1.6L10.4 6.5",
  gear: "M8 5.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5zM8 1.8v1.7M8 12.5v1.7M1.8 8h1.7M12.5 8h1.7M3.6 3.6l1.2 1.2M11.2 11.2l1.2 1.2M3.6 12.4l1.2-1.2M11.2 4.8l1.2-1.2",
  plus: "M8 3v10M3 8h10",
  flow: "M2 3.5h4v3H2zM10 9.5h4v3h-4zM6 5h2.5a1.5 1.5 0 0 1 1.5 1.5V9.5M8.5 8l1.5 1.5L11.5 8",
  sun: "M8 5.2a2.8 2.8 0 1 0 0 5.6 2.8 2.8 0 0 0 0-5.6zM8 1.5v1.4M8 13.1v1.4M1.5 8h1.4M13.1 8h1.4M3.4 3.4l1 1M11.6 11.6l1 1M3.4 12.6l1-1M11.6 4.4l1-1",
  moon: "M13 9.6A5.5 5.5 0 0 1 6.4 3a5.5 5.5 0 1 0 6.6 6.6z",
  monitor: "M2 3h12v8H2zM6 14h4M8 11v3",
  repo: "M4 2.5h8.5v11H4a1.5 1.5 0 0 1-1.5-1.5V4A1.5 1.5 0 0 1 4 2.5zM2.5 11.5A1.5 1.5 0 0 1 4 10h8.5M6 2.5v4l1.25-.9 1.25.9v-4",
} as const;

export type IconName = keyof typeof PATHS;

/** Decorative: always next to a visible word, so hidden from screen readers. */
export function Icon({ name, className }: { name: IconName; className?: string }) {
  return (
    <svg
      viewBox="0 0 16 16"
      width="16"
      height="16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
      focusable="false"
    >
      <path d={PATHS[name]} />
    </svg>
  );
}
