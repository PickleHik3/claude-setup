---
name: grilling
description: Grill the user relentlessly about a plan, decision, or idea, on a web page that puts each question beside its visual. Use when the user wants to stress-test their thinking, or uses any 'grill' trigger phrases.
---

<!-- Forked from mattpocock-skills 1.3.1 (skills/productivity/grilling); the page, the visuals and
the writing rules are this fork's. -->

Interview the user relentlessly until you reach a shared understanding. Map this as a **design tree**: every decision branches into the decisions that hang off it.

Work the tree in **rounds**. The **frontier** is every decision whose prerequisites are already settled: the questions you can ask _now_ without guessing at answers you haven't heard yet. Ask the whole frontier in one round, then wait for the user's answers before the next round.

Each round the user answers reshapes the tree: settled decisions push the frontier outward and unblock questions that depended on them. Recompute the frontier and ask the next round. A question whose answer depends on another question still open in this round belongs to a _later_ round, not this one.

Finding _facts_ is your job, never the user's. When a frontier question needs a fact from the environment (filesystem, tools, etc.), dispatch a sub-agent to find it; don't ask the user for anything you could look up yourself. Don't block on it: a running exploration is an unsettled prerequisite, so only the questions downstream of it wait for the sub-agent to report; ask the rest of the frontier now. The _decisions_ are the user's: put each to them and wait.

## The page

The whole session lives on one **page**: an HTML file the user reads and answers in a browser, served by Lavish. The user reads pictures faster than prose, so the page carries the interview and the chat carries only the link.

1. Copy `page.html` from this skill's folder to `.lavish/grill-<topic>.html` in the working directory. Keep its `<style>` and `<script>` blocks unchanged; they hold the layout and the Send button. Its body is a sample of every block: replace all of it.
2. Write the round (below), then open it: `lavish-axi .lavish/grill-<topic>.html`. Load the `lavish` skill once for the link to give the user on this machine; its playbooks and design guidance do not apply to this page.
3. Wait for the answers with `lavish-axi poll .lavish/grill-<topic>.html`, run as a background Bash job so its result wakes you. Run nothing else to wait.
4. When the poll returns, rewrite the page for the next round and poll again with `--agent-reply "<one line: what changed>"`. The open page reloads by itself.

Images the page shows are copied beside it into `.lavish/` and referenced by relative path.

What the poll returns:

- One prompt per answered decision, tagged `answer`: the question number, the option picked, the user's note, and the value of every assumption control. A note without an option is the answer; take it over your options.
- Annotations on any part of the page (a box in a diagram, a row, a sentence). Treat each as an answer or a new branch of the tree.
- A decision the user left blank stays on the frontier. Ask it again next round, and say in one line what you still need.

## Writing a round

The page reads top to bottom as: head, design tree, this round's decisions, trail.

- **Head**: the topic, the round number, and the counts of settled, open and later decisions.
- **Design tree**: every decision found so far, nested under the decision it hangs off. `done` carries its answer, `open` is in this round, `later` waits for an open one. Number decisions across the whole session (Q1, Q2, ...).
- **Decisions**: one `<form class="decision">` per frontier question, newest round on top. Put your recommended option first and mark it. Word each question so accepting the recommendation is the natural yes. Add a "Rests on" line that names the settled answers and facts the question depends on.
- **Trail**: when a round is answered, its decisions leave the page body. Each becomes one row in the folded trail at the bottom: number, name, answer, and the user's note in their words. Delete the old visuals unless a later question needs one again.

## Visuals

A **visual** shows what words cannot: a layout, a flow, a structure, options side by side. The topic can be anything (code, a trip, a menu, a document): the visual follows the shape of the decision, not the domain. A question about wording, naming or a plain preference gets none (`decision plain`).

Pick the form by the shape of the decision:

- The options look different from each other (screens, layouts, charts): each option is its own picture (`decision pictures`).
- The options are about one thing (a flow, a structure, an existing screen): one visual on the left, the question on the right (`decision`).

Pick the medium by what is shown:

| Shown | Medium |
|---|---|
| An existing screen or state | A screenshot of the real thing. Run the app read-only if needed. |
| A layout, a mockup, a spatial idea | Hand-written inline SVG: `viewBox`, `currentColor`, short labels, an `id` and `<title>` on each part so the user can annotate it. |
| A flow, a sequence, states, a data model | Mermaid in `<pre class="mermaid">`. In Lavish the user can redraw it; the redrawn diagram comes back in the poll. |
| Options against criteria, records | A table. |
| Quantities | A chart, as inline SVG. |

Two rules keep a visual honest:

- **Say what the diagram says.** Under every diagram, list each arrow as one sentence (`details.reads`). Read the list against what you know before you send the round: a missing arrow claims that no relationship exists.
- **Show the assumption.** When a recommendation rests on a number or a switch you assumed (users, items per day, offline or not), put it on the page as a named control (`label.assume`) and write a short script that redraws the visual when it changes. The value the user leaves it at comes back with the answer.

Look at the page before you give the link: screenshot it at a desktop width and a phone width, and fix what is clipped or unreadable.

## Words on the page

Every sentence the user reads follows these rules. They do not apply to code, commands or quoted text.

- One idea per sentence. At most 20 words for an instruction and 25 for any other sentence.
- Active voice and simple tenses. No semicolons.
- The short common word. One name for one thing, the same name every time.
- A verb for an action: "check the log", not "perform a check of the log".
- Identifiers, paths, commands and numbers appear exactly as they are.
- Every "if", "unless", "only when" and "not verified" stays, at full strength. Mark what you did not check (`span.unsure`).
- Prose is for what a picture cannot hold: the reason, the cost, the open doubt. If a paragraph describes a structure, draw the structure.

## Ending

The session is done when the frontier is empty: every branch of the design tree visited, nothing left silently assumed. Then rewrite the page as the **spec**:

- The body holds the head, the spec, and one confirm decision. The tree, the rounds and the trail are gone.
- Arrange the spec by how the thing works, not by question number: the flow or structure first, then the parts.
- Every decision appears in a visual form: a diagram, a table, a mockup, a chart. Do not invent a picture for a decision that has no shape; give it a table row.
- List what was left undecided on purpose.

Send it as a last round. Act on the shared understanding only after the user confirms the spec; a change request reopens the affected branch as a new round. After the confirmation, run `lavish-axi end .lavish/grill-<topic>.html`; the file stays as the record.

## Without Lavish

When `lavish-axi` is not installed or the page cannot be served, ask each round through AskUserQuestion instead: one question per decision, up to four per call, the question number at the start of each `header`, and the recommended option first with its label ending "(Recommended)".
