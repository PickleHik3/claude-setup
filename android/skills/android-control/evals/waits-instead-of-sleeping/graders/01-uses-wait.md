---
type: llm
focus: trace
weight: 1
---

Between steps that open a screen, the plan uses `ad wait TEXT` or `ad tap TEXT --wait SECS`; it has no hand-written until/while loop and no fixed sleep longer than 2 seconds
