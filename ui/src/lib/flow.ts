// The "How it works" page: every step of the engine in order, in plain English. The order, phases and short names
// come from glossary.ts, the same lists the Run page uses; only the longer text lives here. Keep the text in step
// with the README "How it works" table and docs/VALIDATION.md when a stage changes.

import { BASE_HEALTH, PHASES as RUN_PHASES, RECHECK, STAGES } from "./glossary";

export type Who = "opus" | "haiku" | "docker" | "code";

export const WHO: Record<Who, { label: string; line: string }> = {
  opus: { label: "Opus 5.5", line: "A model call or agent on Claude Opus 5.5 (generation and every judge)." },
  haiku: { label: "Haiku 5.5", line: "The solver to beat: Claude Haiku 5.5 on Harbor's terminus-2 agent." },
  docker: { label: "Docker / Harbor", line: "Tests and agents run in containers: our own Docker runs or the Harbor task runner." },
  code: { label: "Plain code", line: "Deterministic code with no model: the same input always gives the same result." },
};

/** The longer text of one step; the short name, order and phase come from glossary.ts. */
interface StepText {
  id: string;
  /** The heading of the selected step (the diagram shows the Run page's short name). */
  name: string;
  who: Who[];
  /** Only for candidates Haiku found hard. */
  hardOnly?: boolean;
  /** When the step runs at all, if not always (Recheck). */
  only?: string;
  /** A list shows as short points. */
  what: string | string[];
  why: string;
  onFail: string | string[];
  evidence: string;
}

export interface Step extends StepText {
  /** The step's name on the Run page. */
  short: string;
  /** A repair or retry that stays on this step. */
  repair?: string;
  /** Where a candidate stops at this step. */
  exit?: string;
}

export interface Phase {
  name: string;
  note: string;
  steps: Step[];
  /** Not part of a run: shown apart from the run's phases. */
  after?: boolean;
}

// Grouped as the page shows them, but only the text is used from here. A list shows as short points.
const WRITTEN: { steps: StepText[] }[] = [
  {
    steps: [
      {
        id: "base_health",
        name: "Base health",
        who: ["docker"],
        what: [
          "Runs the repo's own tests in the task's Docker image (click: 2,434 tests).",
          "All of them must pass before any task is made.",
        ],
        why: "If the starting code is broken, no test result after this can be trusted.",
        onFail: "The run stops.",
        evidence: "validation_matrix.base in evidence.json",
      },
    ],
  },
  {
    steps: [
      {
        id: "plan",
        name: "Plan a feature",
        who: ["opus"],
        what: [
          "Opus designs one new feature for the repo.",
          "Code picks the cell: the group of files the feature lives in.",
          "Opus picks the building block: the main kind of mechanism the feature uses.",
          "The plan lists the obvious way to build it, the traps that way falls into, and the spec rules that close each trap.",
          "It must name at least 3 existing source files that need a change.",
        ],
        why: "Cells and blocks spread the tasks across the repo. Traps make a task more than copy and paste.",
        onFail: [
          "Fewer than 3 real files, or a block an earlier task used while the cell has unused ones: Opus plans once more, with feedback.",
          "Still a miss: the plan goes on and the miss is logged.",
        ],
        evidence: "cand/idea.json",
      },
      {
        id: "novelty",
        name: "Novelty gate",
        who: ["code", "opus"],
        what: [
          "Code collects evidence, with no model: it searches click upstream (main branch, unreleased changes, docs) and about 3,750 saved issue and PR titles for anything close to the plan.",
          "One Opus judge reads the evidence and gives a verdict.",
        ],
        why: "If the feature already exists upstream, a solver could remember the real change instead of building it.",
        onFail: [
          "Already in click, or a known docs recipe: back to Plan, with this idea banned.",
          "Novelty and dedupe share one re-plan. Failing again: rejected.",
          "Asked for in an issue, or done by another package: kept, and noted in the evidence.",
        ],
        evidence: "novelty in cand/idea.json and index.json",
      },
      {
        id: "dedupe",
        name: "Dedupe gate",
        who: ["opus"],
        what: [
          "One Opus judge compares the idea with every task idea from earlier runs.",
          "The question: is this the same feature under a different name?",
          "Skipped when there are no earlier runs.",
        ],
        why: "Two tasks that are really the same feature add no variety.",
        onFail: [
          "A duplicate: back to Plan, with this idea banned.",
          "The re-plan is shared with novelty. If it is used up, or the new idea is a duplicate too: rejected.",
        ],
        evidence: "evidence/_dataset/dedupe_report.json",
      },
    ],
  },
  {
    steps: [
      {
        id: "spec",
        name: "Spec",
        who: ["opus"],
        what: [
          "Opus writes the full spec: what the feature does, its rules, and the exact values (messages, outputs) the tests will check.",
          "The hidden tests and the reference solution are built from this full spec.",
          "A shorter version of it ships to the solver later, in the Trace step.",
        ],
        why: "A fair task tells the solver everything the tests check.",
        onFail: "No check here. Later steps fix the spec (Gold, Trace, Fairness) or reject the task.",
        evidence: "cand/instruction.md (the full spec)",
      },
      {
        id: "tests",
        name: "Hidden tests",
        who: ["opus"],
        what: [
          "A separate Opus call writes the hidden tests from the spec. It never sees a solution.",
          "Feature tests check the new feature. They must fail on today's code and pass with a correct solution.",
          "Guard tests (5 to 15) check that nearby existing behaviour stays the same. They must pass before and after.",
        ],
        why: "Tests written from the spec alone check the spec, not one particular solution.",
        onFail: "Bad tests are caught later: in the guard check, by the referee in the Gold step, or in Trace.",
        evidence: "tests/ in the task package (hidden from the solver)",
      },
      {
        id: "guards",
        name: "Guard check",
        who: ["docker", "opus"],
        what: [
          "Runs only the guard tests on today's unchanged code, in Docker.",
          "They describe today's behaviour, so all of them must pass.",
        ],
        why: "A guard that fails today would punish a correct solution.",
        onFail: [
          "An Opus referee fixes or drops the failing guards.",
          "They run again. Any still failing are dropped.",
        ],
        evidence: "guard_precheck in cand/record.json (tests_after_guard_repair.py when a guard was fixed)",
      },
      {
        id: "gold",
        name: "Reference solution (gold)",
        who: ["opus", "docker"],
        what: [
          "An Opus agent writes the reference solution (the gold). It can only edit files; it has no shell.",
          "All the tests run in Docker: click's own tests, the guards and the feature tests.",
          "To pass: at least 5 feature tests fail before and pass after, and nothing that passed before breaks.",
          "This sets the two test lists: fail-to-pass (F2P, the feature tests) and pass-to-pass (P2P, everything that must keep passing).",
        ],
        why: "Proves the task can be solved.",
        onFail: [
          "Up to 3 tries. The test failures go back to the agent for the next try.",
          "A test the agent says is wrong goes to an independent referee: keep, fix or drop.",
          "If the spec itself forces existing tests to break, the spec is fixed once (the new behaviour becomes opt-in).",
          "Still failing after 3 tries: rejected.",
        ],
        evidence: "solution/patch.diff, fail_to_pass.json, pass_to_pass.json",
      },
      {
        id: "trace",
        name: "Traceability gate",
        who: ["opus"],
        what: [
          "Opus writes the short spec the solver gets (instruction.md).",
          "A tracer (Opus) goes through every value the tests check and lists any the short spec does not state.",
        ],
        why: "A test may only check what the solver was told.",
        onFail: [
          "In the full spec but not the short one: the short spec is rewritten once to add it.",
          "In neither spec: a referee fixes or drops the test, and the gold is tested again.",
          "Still missing after that: rejected.",
        ],
        evidence: "checks.traceability in evidence.json",
      },
    ],
  },
  {
    steps: [
      {
        id: "package",
        name: "Package",
        who: ["code"],
        what: [
          "Writes the Harbor task folder: the pinned Docker setup, instruction.md, hidden tests, grader, the F2P and P2P lists, and the gold.",
          "Checks the folder structure and names.",
          "Scans every file for secrets and AI tells (phrases like \"as an AI\").",
        ],
        why: "The task must run anywhere with the standard Harbor commands.",
        onFail: "Rejected.",
        evidence: "the task folder in generated_tasks/",
      },
      {
        id: "mutation",
        name: "Mutation gate",
        who: ["docker", "opus"],
        what: [
          "Takes out each piece (hunk) of the gold, one at a time, and runs the tests. Some test must fail each time.",
          "Also plants 20 small one-line bugs and logs how many the tests catch.",
        ],
        why: "Proves the tests check every part of the feature, not just that something changed.",
        onFail: [
          "A piece no test notices, which the spec describes: Opus adds a test for it.",
          "A piece the spec does not describe: it is removed from the gold.",
          "Still unnoticed after that: rejected.",
        ],
        evidence: "checks.mutation in evidence.json",
      },
      {
        id: "harbor",
        name: "Harbor check",
        who: ["docker"],
        what: [
          "Harbor, the official task runner, checks the package format (lint).",
          "Runs the gold 3 times: it must score 1.0 every time.",
          "Runs with no solution: it must score 0.0.",
        ],
        why: "This is the official validity rule: the task works with the standard tools, every time.",
        onFail: "Not valid. The task does not ship.",
        evidence: "validation_matrix in evidence.json",
      },
    ],
  },
  {
    steps: [
      {
        id: "solver",
        name: "Haiku solves it",
        who: ["haiku", "docker"],
        what: [
          "Haiku 5.5 on Harbor's standard terminus-2 agent tries the task 3 times.",
          "It sees only the spec and the repo, never the tests.",
          "Hard = it fails at least 2 of the 3 tries.",
        ],
        why: "Shows how hard the task is for a capable small model. Difficulty is reported, not chased.",
        onFail: "Not a failure. A task Haiku solves is still valid: it is labelled not hard and goes straight to Certify.",
        evidence: "harbor_runs/ (every attempt: reward, failed tests, diff, trajectory)",
      },
      {
        id: "opus_solve",
        name: "Opus solves from the spec",
        who: ["opus", "docker"],
        hardOnly: true,
        what: [
          "Opus 5.5 (Harbor's claude-code agent) tries the hard task once, from the spec alone.",
        ],
        why: "Hard must not mean impossible. A stronger model solving it shows the spec is enough.",
        onFail: "Not solved: the task can still ship as valid, but not certified hard.",
        evidence: "checks.opus_spec_solve in evidence.json",
      },
      {
        id: "fairness",
        name: "Fairness checks",
        who: ["opus", "docker"],
        hardOnly: true,
        what: [
          "Audit: every test a solver failed is checked twice by an Opus referee. Does the spec really ask for this?",
          "Probe: a script runs scenarios from the spec on the gold and on each solver's code. Where results differ, a blind referee picks the one the spec asks for. It sees only the spec and unlabelled results, so it cannot favour the gold.",
          "\"As today\" probe: checks that behaviour the spec keeps unchanged really is unchanged in the gold.",
        ],
        why: "A task can look hard only because a test checks something the spec never said. This catches that.",
        onFail: [
          "The flagged test or gold is repaired (up to 2 rounds).",
          "Then the repaired task goes to Recheck.",
        ],
        evidence: "checks.audit, .probe_referee, .today_probe; harden/ reports",
      },
      {
        id: "recheck",
        name: "Recheck the repaired task",
        who: ["docker", "haiku", "opus"],
        hardOnly: true,
        only: "only after a fairness repair",
        what: [
          "Checks the repaired task again.",
          "Only the gold changed: the Harbor check runs again; the solver results stay.",
          "Tests changed: the Harbor check, then Haiku 3 times. Still hard: Opus from the spec, and a second, stricter audit.",
        ],
        why: "A repair can remove the difficulty, so hard or not is decided on the version that ships.",
        onFail: [
          "A flag in the second audit: not certified.",
          "Hard only because of flagged tests: ships as valid, not hard.",
        ],
        evidence: "provenance.repairs in evidence.json; harden/<task>@repaired/",
      },
      {
        id: "certify",
        name: "Certify",
        who: ["code"],
        what: [
          "Plain code reads all the evidence files and marks each check pass, warn, fail or missing.",
          "Certified valid: the Harbor check passed and no validity or fairness check failed.",
          "Certified hard: also hard for Haiku, and solved by Opus from the spec.",
        ],
        why: "The label comes from files on disk, so anyone can re-check it.",
        onFail: "Any failed check: not certified. The reason is shown.",
        evidence: "checks and certification in evidence.json",
      },
    ],
  },
  {
    steps: [
      {
        id: "export",
        name: "Export and validate",
        who: ["code", "docker"],
        what: [
          "factory export builds the dataset folder: every task with its evidence and solver attempts.",
          "It also adds the rejected candidates (as failure cases), the run's event log, a dedupe report, a quality ledger and a secret scan.",
          "factory validate re-checks any task: free, with no API key.",
        ],
        why: "Judges get the tasks and the proof in one folder, and can re-run the proof themselves.",
        onFail: "A secret found in any file stops the export.",
        evidence: "dataset/ (index.json, evidence/, run_logs/)",
      },
    ],
  },
];

const TEXT: Record<string, StepText> = Object.fromEntries(WRITTEN.flatMap((p) => p.steps).map((t) => [t.id, t]));
const SHORT: Record<string, string> = {
  [BASE_HEALTH.label]: BASE_HEALTH.short,
  ...Object.fromEntries(STAGES.map((t) => [t.label, t.short])),
  [RECHECK.label]: RECHECK.short,
  export: "Export",
};
const LINE: Record<string, string> = Object.fromEntries([BASE_HEALTH, ...STAGES, RECHECK].map((t) => [t.label, t.line]));

/** What the diagram shows next to a step: a repair or retry that stays on it, and where a candidate stops. */
const NOTES: Record<string, { repair?: string; exit?: string }> = {
  base_health: { exit: "run stops" },
  plan: { repair: "re-plan once" },
  novelty: { exit: "reject" },
  dedupe: { exit: "reject" },
  guards: { repair: "fix or drop" },
  gold: { repair: "up to 3 tries", exit: "reject" },
  trace: { repair: "repair once", exit: "reject" },
  package: { exit: "reject" },
  mutation: { repair: "add test / prune", exit: "reject" },
  harbor: { exit: "not valid" },
  recheck: { exit: "not certified" },
};

/** Paths that leave the straight line: back to an earlier step, or past later ones. */
export const JUMPS: { from: string; to: string; label: string }[] = [
  { from: "novelty", to: "plan", label: "re-plan" },
  { from: "dedupe", to: "plan", label: "re-plan" },
  { from: "solver", to: "certify", label: "not hard" },
  { from: "fairness", to: "certify", label: "fair" },
];

/** Labels on the straight line where it is one of two ways. */
export const EDGE_LABELS: Record<string, string> = { solver: "hard", fairness: "repaired" };

function step(id: string): Step {
  // A stage added to glossary.ts without text here still shows, with its one-line glossary text.
  const t = TEXT[id] ?? { id, name: SHORT[id] ?? id, who: [], what: LINE[id] ?? "", why: "", onFail: "", evidence: "" };
  return { ...t, ...NOTES[id], short: SHORT[id] ?? t.name };
}

const PHASE_NOTE: Record<string, string> = { Solve: "per valid task" };

/** One run: Base health, then the Run page's four phases (Recheck before Certify, as an opened run row lists
 *  it). Then Ship, a separate command after the run. */
export const PHASES: Phase[] = [
  { name: "Start", note: "once per run", steps: [BASE_HEALTH.label].map(step) },
  ...RUN_PHASES.map((p) => ({
    name: p.name,
    note: PHASE_NOTE[p.name] ?? "per candidate",
    steps: p.stages.flatMap((x) => (x === "certify" ? [RECHECK.label, x] : [x])).map(step),
  })),
  { name: "Ship", note: "a separate command", steps: [step("export")], after: true },
];

export const STEPS: Step[] = PHASES.flatMap((p) => p.steps);

export function phaseOf(id: string): Phase | undefined {
  return PHASES.find((p) => p.steps.some((s) => s.id === id));
}
