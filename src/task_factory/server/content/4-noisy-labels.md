# Noisy labels near the line

"Hard" uses the difficulty rule: Haiku fails at least 2 of 3 attempts. Labels close to that line can flip between runs: when Haiku misses only one or two tests, one lucky attempt is enough.

So the Tasks page shows each label with its mean reward, and a 1/3 result with a mean above 0.95 should be read as borderline. A label is a sample of k=3, not a property of the task.

Every re-run of `factory benchmark --into <dataset>` keeps the earlier labels: each task's `evidence.json` has `difficulty_label.history`, and a changed label is listed in `index.json` `notes` and in the table below.
