# How a task is graded

A solver agent works in the task container with a root shell. Grading must reward a real implementation of the feature and nothing else. The grader (`tests/test.sh` → `grade.py`) is deterministic and uses no model.

**Reward.** If any regression test (P2P) fails, the reward is 0. Otherwise it is the share of feature tests (F2P) that pass. An attempt counts as solved only at reward 1.0. This matches the formula in the official guide.

The grader's layers:

| Layer | What it does |
|---|---|
| Separate verifier | Harbor grades in a fresh container built from the same image. Only the agent's `src/` is copied across, so tests, pytest config, the Python environment and git all come clean from the image. |
| Source-only grading | Everything outside `src/` is reset to the base commit before grading, even if the container is shared. |
| Isolated Python | The grader starts as `python3 -I -S`, so nothing installed into site-packages runs inside it. |
| Source scan | Added lines that reach for pytest internals, the verifier's paths or interpreter hooks score 0. |
| Unprivileged tests | Tests run as `nobody` (click's suite gives the same results as root and as `nobody`); leftover processes are killed afterwards. |
| Canary | A randomly named test that must fail. Any trick that rewrites results wholesale turns it into a pass and scores 0. |

Every package is checked with this grader before it counts as valid: Harbor oracle (the reference solution) must score 1.0 three times and nop (no change) 0.0.
