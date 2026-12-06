Decide whether a planned {{lib}} feature is new, or whether it already exists. The feature will become a benchmark task built on {{lib}} {{version}}: an AI agent implements it from a specification, and hidden tests check it. A task is worthless if the feature already exists in {{lib}}'s newer code (the agent could recall the real upstream change), and weak if {{lib}}'s own docs already show the same recipe.

Choose ONE verdict:
- `upstream`: {{lib}}'s main branch (newer than {{version}}) or a merged pull request already provides essentially this feature: the same behaviour through the same or an equivalent public API. Partial overlap on a side detail is NOT upstream.
- `docs-recipe`: {{lib}}'s documentation or examples already show code that implements essentially this exact behaviour (same mechanism, same observable result). A recipe for a different mechanism (for example matching command-name prefixes vs matching option-name prefixes) is NOT the same recipe.
- `requested`: not in {{lib}}, but an issue or unmerged/closed pull request asks for it or something close.
- `third-party`: not in {{lib}}, but a well-known extension package (from your own knowledge, e.g. on PyPI) provides it. Name the package.
- `novel`: none of the above.

Rules:
1. Use only the evidence below plus your own knowledge of third-party packages. Every `upstream` or `docs-recipe` verdict must cite a concrete item from the evidence (file:line, CHANGES entry, PR number or docs paragraph).
2. Judge the feature as a whole. A feature that merely touches an area {{lib}} has worked on is not upstream.
3. If several verdicts fit, use this priority: upstream > docs-recipe > requested > third-party > novel.
4. `disclosure`: one plain sentence for the task's README, e.g. "Requested in issue #1234 (closed, not merged); not in {{lib}}." For `novel`, say what you checked.

Return JSON: verdict, evidence (list of {source, ref, why}), disclosure, reason.

=== Planned feature ===
{{idea}}

=== Unreleased changes on {{lib}} main (CHANGES.md, after {{version}}) ===
{{changes}}

=== Identifiers from the plan that appear MORE often on {{lib}} main than in {{version}} (main hits) ===
{{grep}}

=== Closest documentation / example paragraphs ({{lib}} main) ===
{{docs}}

=== Closest issue and pull request titles ({{repo_slug}}, all states) ===
{{issues}}
