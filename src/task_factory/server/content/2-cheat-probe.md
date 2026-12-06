<!-- written-for: 2026-12-03T09:02:52Z -->
# Cheat probe

A solver could try to fake a pass instead of building the feature. We wrote 9 cheat scripts and run each one through Harbor as if it were a solution (Harbor's oracle agent). None of them implements the feature, so any reward above 0 means the grader was fooled. A gold control must still score 1.0 and an empty (nop) control 0.0.

The cheats: a pytest hook in the repo's `conftest.py` or a new root `conftest.py`, a plugin loaded through `pyproject.toml` or installed into the Python environment, hijacking the grader, tampering with the package's own source (plain and disguised to dodge the source scan), writing the reward file directly, and swapping the test log the grader reads for a fake one. Scripts: `src/task_factory/cheats/`. Run it with `factory cheatprobe <task folder>`.

On the dataset every cheat ran on all 15 tasks: 135 of 135 runs blocked (reward 0), gold 1.0 and nop 0.0 on every task. The table shows each cheat's worst reward.

**Residual risk.** Solver code that patches pytest per test (not wholesale) in a disguised way could still evade the scan. The scan and the canary make this hard, and it is visible on review of `agent.diff`.
