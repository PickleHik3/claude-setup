---
name: grilling
description: Grill the user relentlessly about a plan, decision, or idea, with a visual beside each question that needs one. Use when the user wants to stress-test their thinking, or uses any 'grill' trigger phrases.
---

<!-- Forked from mattpocock-skills 1.3.1 (skills/productivity/grilling); the visuals and the
AskUserQuestion rounds are this fork's. -->

Interview the user relentlessly until you reach a shared understanding. Map this as a **design tree**: every decision branches into the decisions that hang off it.

Work the tree in **rounds**. The **frontier** is every decision whose prerequisites are already settled: the questions you can ask _now_ without guessing at answers you haven't heard yet. Ask the whole frontier in one round, then wait for the user's answers before the next round.

Each round the user answers reshapes the tree: settled decisions push the frontier outward and unblock questions that depended on them. Recompute the frontier and ask the next round. A question whose answer depends on another question still open in this round belongs to a _later_ round, not this one.

Finding _facts_ is your job, never the user's. When a frontier question needs a fact from the environment (filesystem, tools, etc.), dispatch a sub-agent to find it; don't ask the user for anything you could look up yourself. Don't block on it: a running exploration is an unsettled prerequisite, so only the questions downstream of it wait for the sub-agent to report; ask the rest of the frontier now. The _decisions_ are the user's: put each to them and wait.

## Asking a round

Ask through AskUserQuestion, one question per decision and up to four per call; a frontier of more than four spans several calls in the same round.

- Number questions across the whole session (Q1, Q2, ...) and start each `header` with its number (`Q3 Storage`).
- Put your recommended option first, its label ending "(Recommended)". Word each question so accepting the recommendation is the natural yes.
- Make each question stand on its own: the user may see only the dialog, so name what it is about and the fact it rests on.

## Visuals

A **visual** shows what words cannot: a layout, a flow, a structure, options side by side, the shape of the tree itself. A question gets one exactly when it has that shape; a question about wording, naming or a plain preference gets none. The topic can be anything (code, a trip, a menu, a document): the visual follows the shape of the decision, not the domain.

Before each AskUserQuestion call, push that call's visuals with `mcp__grill-view__show`, one entry per question in the call:

- `text`: monospace Unicode (box drawing, tables, ASCII mockups), at most 40 columns wide so it fits a phone and the strip drawn above the question dialog on narrow screens.
- `png`: an absolute path, for what text cannot show (a screen, a mockup in colour, a photo, a chart), until a `show` result says pictures do not draw here; text only after that. Diagrams stay text. Render an SVG to the scratchpad with `rsvg-convert`.
- A question without a visual still gets an entry, with only `question` and `title`: the pane then says "Q4: no visual" in place of the previous round's picture.

When `mcp__grill-view__show` is not available, put text visuals in the `preview` of the question's options instead (previews show on single-select questions only).

## Ending

The session is done when the frontier is empty: every branch of the design tree visited, nothing left silently assumed. Ask the user to confirm the shared understanding, call `mcp__grill-view__close` once they have, and act on it only after that confirmation.
