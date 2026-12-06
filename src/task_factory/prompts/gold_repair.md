Your implementation was run against the tests. Some still fail. Fix the implementation in {{src}}/ (it is still in the working tree). Do not touch tests.

If you are certain a test contradicts the spec (asserts something the spec does not state or states differently), do not hack around it: fix everything else, then end your reply with a line `TEST_ISSUE: <test name>: <why>` for each such test.

Failing tests and pytest output (truncated):
{{failures}}
