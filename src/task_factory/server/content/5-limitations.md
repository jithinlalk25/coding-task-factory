<!-- written-for: 2026-12-03T09:02:52Z -->
# Known limitations and manual steps

- **One repo.** The rules allow one of click, zod or jsoncpp; we built on pallets/click. All click specifics sit in one repo-pack file, and language-specific parts sit behind one interface, but only Python + pytest is built and only click has been run.
- **Difficulty labels are not re-measured.** Each label comes from its own run (see the noisy-labels note above); the dataset has not been re-benchmarked since.
- **Opus is a hint, not proof.** If Opus can't solve a task from the spec, that suggests it may be unfair; it does not prove it. Before the fairness repairs, Opus missed tests on 4 of the 6 tasks that went through the fairness stage; it then solved every repaired version that was still hard (k=1).
- **Fairness checks run on tasks that were hard when built.** Valid tasks that Haiku solved during their run skip the audit, probe referee and Opus solve, so those checks show "Skipped" (9 of the 15 tasks). A task that only becomes hard in a later benchmark has not had them either, so it is hard but not certified hard.
- **Referee noise.** Referees are models, so the same audit question can get different answers. The audit runs twice and any fix or drop counts as a flag.
- **One mutation warning.** On `group-default-command-dispatch` (run 2) one gold block went unnoticed by the tests after its fairness repair. The gate reports this as a warning after a repair, not a rejection.
- **Spread targets are logged, not enforced.** The plan is asked to name at least 3 files (one re-plan, then logged). The gold's file count and its rewrite ratio (at least 0.3 removed lines per added line) are logged targets, not failures: two golds change 2 files, and no gold meets the rewrite target (reference solutions mostly add new code).
- **Turn cap.** Our solver runs cap terminus-2 at 150 turns; the plain `harbor run` command doesn't (Haiku sometimes finishes but never marks the task complete, then idles until the timeout).

**Manual interventions in the dataset: none.** The 15 tasks come from two runs with the same settings (`factory run --n 8 --seed 1 --k 3 --workers 2`, started from the UI on 27 Nov and 3 Dec), each started once and finished without a resume or stop. No spec, test, gold or package was edited by hand and no stage was re-run. After the runs, only no-model steps ran: the cheat probe, the export, `factory validate` and the standard Harbor oracle/nop commands. Every repair is the pipeline's own and is listed in each task's `evidence.json`. Details: `docs/LIMITATIONS.md`.

The tables below list the candidates a gate rejected and the tasks not shipped, read from the dataset's `index.json`. Each rejected candidate's files (idea, spec, tests, reference solution, gate reports) are kept as a failure case in `evidence/_rejected/<run>/<slug>/`.
