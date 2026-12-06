// One-line plain-English explanations, taken from the engine guide. Shown on hover and in expandable rows.

export interface Term { label: string; short: string; line: string }

/** Per-candidate stages in pipeline order (base_health runs once per run, before the first candidate). */
export const STAGES: Term[] = [
  { label: "plan", short: "Plan", line: "Opus designs a feature. The plan is asked to name at least 3 source files that each need a change (one re-plan, then logged)." },
  { label: "novelty", short: "Novelty", line: "Is the feature already in the repo's newer code, docs or pull requests?" },
  { label: "dedupe", short: "Dedupe", line: "Did an earlier run already build the same capability under another name?" },
  { label: "spec", short: "Spec", line: "Opus writes the full spec. A shorter version ships to the solver as instruction.md, from the Trace step." },
  { label: "tests", short: "Tests", line: "A separate call writes the hidden tests from the spec alone, without seeing a solution." },
  { label: "guards", short: "Guards", line: "Tests of unchanged behaviour run on the base repo first; wrong ones are fixed or dropped." },
  { label: "gold", short: "Gold", line: "An Opus agent writes the reference solution until the hidden tests pass (up to 3 tries)." },
  { label: "trace", short: "Trace", line: "Every value a test checks must be written in the spec." },
  { label: "package", short: "Package", line: "Write the Harbor task folder and check files, AI tells and secrets." },
  { label: "mutation", short: "Mutation", line: "Undo each piece of the gold: some test must notice every piece." },
  { label: "harbor", short: "Harbor", line: "Harbor, the task runner: the gold scores 1.0 three times, an empty solution scores 0." },
  { label: "solver", short: "Haiku", line: "The standard Harbor solver setup: terminus-2 with Haiku, k attempts." },
  { label: "opus_solve", short: "Opus", line: "Tasks Haiku found hard: Opus (claude-code) solves it from the spec alone, to show it is solvable." },
  { label: "fairness", short: "Fairness", line: "Tasks Haiku found hard: referees check tests and gold against the spec, then repair." },
  { label: "certify", short: "Certify", line: "Read all evidence and give each check pass, warn, fail or missing." },
];

/** Shown between Fairness and Certify only when fairness repaired the task: Harbor and Haiku (and Opus) run again on the repaired version. */
export const RECHECK: Term = {
  label: "recheck", short: "Recheck",
  line: "After a fairness repair: Harbor checks the repaired version again. If the tests changed, Haiku solves it again and, if it is still hard, Opus solves it and a second, strict audit runs. Hard or not is decided on this version.",
};

/** The stages in four phases, for the step list of an opened candidate. */
export const PHASES: { name: string; stages: string[] }[] = [
  { name: "Plan", stages: ["plan", "novelty", "dedupe"] },
  { name: "Build", stages: ["spec", "tests", "guards", "gold", "trace"] },
  { name: "Check", stages: ["package", "mutation", "harbor"] },
  { name: "Solve", stages: ["solver", "opus_solve", "fairness", "certify"] },
];

export const BASE_HEALTH: Term = {
  label: "base_health",
  short: "Base health",
  line: "The repo's own test suite must be green in the task image before any candidate starts.",
};

export const GATES: Record<string, string> = {
  structure: "All package files present; no AI tells or anything that looks like a key.",
  name_integrity: "The task folder name, metadata.instance_id and metadata.name are the same.",
  novelty: "The feature must not exist upstream (newer code, unreleased changes, docs, issues).",
  grounding: "The plan is asked to name at least 3 real source files that each need a change (one re-plan, then logged).",
  building_block: "The plan names its one main mechanism from the pack's building blocks. While its cell still has an unused block, a block an earlier task uses triggers one re-plan (a warning if it still repeats); after that, repeats are allowed.",
  backend: "Before the run: the API key works and the generation model answers.",
  gold: "Feature tests pass with the reference solution.",
  nop: "Feature tests fail on the unchanged repo.",
  base_health: "The repo's own suite passes in the image before the run starts.",
  regression: "Existing tests keep passing with the reference solution.",
  mutation: "Each changed piece of the reference solution is caught by a test; a piece still missed after a repair is a warning.",
  traceability: "Every value a test checks is stated in the spec.",
  dedupe: "Not the same capability as an idea built in an earlier run.",
  spread: "Logged targets, not failures: the reference solution touches at least 3 source files and removes at least 0.3 lines per added line (golds mostly add new code).",
  fairness: "Audit, blind probe referee and \"as today\" probe agree the task is fair.",
};

export const CHECKS: { key: string; label: string; line: string }[] = [
  { key: "valid", label: "Valid", line: "Harbor lint passes, oracle scores 1.0 three times, empty solution scores 0." },
  { key: "novelty", label: "Novelty", line: "Not in the repo's newer code or docs; any related request is disclosed." },
  { key: "traceability", label: "Traceability", line: "Every value a test checks is written in the spec." },
  { key: "mutation", label: "Mutation", line: "Undoing a piece of the gold makes a test fail (cosmetic pieces excluded; a piece missed after a repair is a warning); seeded bugs mostly caught." },
  { key: "audit", label: "Audit", line: "Two independent referee passes over every test a solver failed: keep, fix or drop." },
  { key: "probe_referee", label: "Blind probe referee", line: "Gold and solver outputs on probe scenarios, unlabelled: which one does the spec require?" },
  { key: "today_probe", label: "\"As today\" probe", line: "Behaviour the spec keeps unchanged really is unchanged in the gold." },
  { key: "difficulty", label: "Hard for Haiku", line: "The difficulty rule: Haiku fails at least 2 of 3 attempts. Not part of \"certified valid\"." },
  { key: "opus_spec_solve", label: "Opus solves from spec", line: "A stronger model solves it from the spec alone, so the task is solvable. Not part of \"certified valid\"." },
];

export const CERTIFIED_VALID_LINE = "The Harbor oracle/nop check passed and no validity or fairness check failed (the Haiku difficulty and the Opus solve don't count).";
export const CERTIFIED_HARD_LINE = "Certified valid, hard for Haiku, solved by Opus from the spec, and no check missing.";

/** One plain-English line per term, for the legends above tables. */
export const TERMS = {
  f2p: "Feature tests (F2P): hidden tests that fail on the original repo and pass with the reference solution.",
  p2p: "Regression tests (P2P): existing tests that must pass before and after.",
  haiku: "Haiku: the latest benchmark, k attempts (3 by default); an attempt counts as solved only at reward 1.0. Hard = fails at least 2 of 3.",
  mutation: "Mutation: how many changed pieces of the reference solution a test catches when undone (\"+2 cosm.\" = cosmetic pieces such as docstrings or type hints, not expected to be caught), and the share of seeded one-line bugs caught.",
  genCost: "Generation cost: the API cost of the model calls that built it, repairs included.",
  solverCost: "Solver cost: the API cost of the Haiku and Opus attempts.",
};

export const STATUS_WORD: Record<string, string> = {
  pass: "Pass",
  warn: "Warn",
  fail: "Fail",
  missing: "Not run",
  ok: "Done",
  started: "Running",
  failed: "Failed",
  retry: "Retry",
  skipped: "Skipped",
  not_hard: "Not hard",
  pending: "Waiting",
  queued: "Queued",
  running: "Running",
  starting: "Starting",
  valid: "Valid",
  rejected: "Rejected",
  error: "Error",
  aborted: "Stopped",
  stopped: "Stopped",
  ended: "Ended",
  unknown: "Unknown",
};
