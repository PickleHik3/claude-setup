---
name: grilling
description: Grill the user relentlessly about a plan, decision, or idea, on the grill board, a web page that shows one question at a time beside its visual. Use when the user wants to stress-test their thinking, or uses any 'grill' trigger phrases.
---

<!-- Forked from mattpocock-skills 1.3.1 (skills/productivity/grilling); the board, the visuals and
the writing rules are this fork's. -->

Interview the user relentlessly until you reach a shared understanding. Map this as a **design tree** in your own notes: every decision branches into the decisions that hang off it. The tree is your working map. It does not go on the page.

Work the tree in **rounds**. The **frontier** is every decision whose prerequisites are already settled: the questions you can ask _now_ without guessing at answers you haven't heard yet. Ask the whole frontier in one round, then wait for the user's answers before the next round.

Each round the user answers reshapes the tree: settled decisions push the frontier outward and unblock questions that depended on them. Recompute the frontier and ask the next round. A question whose answer depends on another question still open in this round belongs to a _later_ round, not this one.

Finding _facts_ is your job, never the user's. When a frontier question needs a fact from the environment (filesystem, tools, etc.), look it up before you ask; don't ask the user for anything you could look up yourself. The _decisions_ are the user's: put each to them and wait.

## The board

The interview lives on the **grill board**, one site on this machine that lists every grilling session. The user reads and answers there. The chat carries only the link.

A session is a folder, `.grill/<topic>/` in the project. Each round is one file in it: `round-1.html`, `round-2.html`, ... A round file is a fragment: only the round's decisions, no `<html>`, `<head>` or `<style>`. The board adds the page around it. That page has the title, one question at a time with progress dots, number keys, a review step and Send, a key to the controls, comment-on-a-part, a chat box, and every earlier round folded below.

Every round goes the same way: write it as `next.html`, look at it, then publish it. The user never sees a round you have not checked.

1. `mkdir -p .grill/<topic>` and `grill open .grill/<topic> --title "<the topic, in plain words>"`. The title is what the user sees in the tab and on the home page. Write it as a short noun phrase ("Where the reading list is stored"), never "Grilling: ..." or "GRILL-ME ...".
2. Write the round to `.grill/<topic>/next.html`. Copy the blocks you need from `round-sample.html` in this skill's folder; it holds one of each.
3. Look at it with `grill shot .grill/<topic>` (see Visuals), and fix `next.html` until it is right.
4. `grill wait .grill/<topic> --say "<one line: what this round is about>"`, run as a background Bash job so its result wakes you. It publishes `next.html` as the next `round-N.html`, then waits. Run nothing else to wait. After round 1 is published, give the user the page link `grill open` printed.
5. When it returns, start again at step 2. Never touch a published round: the user compares rounds, and the board keeps each one readable.

Images go in the session folder beside the rounds and are referenced by plain file name. Earlier rounds open in their own frame, so element ids need not differ between rounds.

What `grill wait` prints, one line each:

- An answer: the question number, the option picked, the user's note, and the value of every assumption control. A note without an option is the answer: take it over your options.
- A comment on a part of the page (a box in a diagram, a row in a mockup), with the part's name. Treat each as an answer or a new branch of the tree.
- A message the user typed in the chat box. It can arrive mid-round, on its own, while the user is still answering. Act on it (look something up, note it for the next round), then wait again with no `--say` and no `next.html`. Publish the next round only after the round is sent ("Round sent"), unless the message asks you to change the round now.
- "Not answered: Q7": the user skipped it. Ask it again next round, and say in one line what you still need.

## Writing a round

- One `<form class="decision" data-q="Q3" data-title="Storage">` per frontier question. Number the questions across the whole session (Q1, Q2, ...). A question asked again keeps its number.
- The recommended option comes first and carries `data-rec`. Word each question so accepting the recommendation is the natural yes.
- When the question builds on an earlier answer, say so in the question's own words, in one plain sentence: "You chose one reader, so a server is more than this needs." Do not add a "Rests on" line.
- Don't write a design tree, a trail of earlier rounds, a progress line or a title. The board shows those.
- Keep a round short: up to about six questions. The user answers one at a time, and a long deck loses them.
- Links to other pages this machine serves are welcome as further reading: a report, a Lavish page, another session. `tailscale serve status` lists what is served and where. They open in a new tab. A link never stands in for a picture: when what a question asks about is already drawn somewhere, the drawing goes in the card (see the table below).

## Visuals

A **visual** shows what words cannot: a layout, a flow, a structure, options side by side. The topic can be anything (code, a trip, a menu, a document): the visual follows the shape of the decision, not the domain. A question about wording, naming or a plain preference gets none (`decision plain`).

Pick the form by the shape of the decision:

- The options look different from each other (screens, layouts, charts): each option is its own picture (`decision pictures`).
- The options are about one thing (a flow, a structure, an existing screen): one visual beside the question (`decision`, with a `figure.visual`).

Pick the medium by what is shown:

| Shown | Medium |
|---|---|
| Something already drawn: a report, a Lavish page or an earlier round shows it | That drawing, in the card. `grill snap .grill/<topic> <page address or file> --part "<selector>" --as <name>` saves that part of the page as `<name>.png` in the session folder and prints the `<img>` to paste, at the part's real width. `--width 1280` snaps a page laid out for a desktop. A picture from an earlier round is already in the session folder when it was a snap: reuse its `<img>`; for anything else on a round, snap `<board page>?r=N&view=all&shot=1`, which shows every question. Snap each part the question needs and caption it in your words; draw by hand only what the page does not show. A list of values is not a reason to drop the pictures for a table. |
| An existing screen or state | A screenshot of the real thing. Run the app read-only if needed (for Android, the `android-control` skill). |
| A phone or app screen that does not exist yet | HTML in a `.phone` frame, laid out at the screen's real size in dp (`style="--w:360;--h:780"`). Never a hand-drawn SVG of a phone screen: it breaks once the screen has more than a few parts. |
| A layout or spatial idea that is not an app screen | Hand-written inline SVG: `viewBox`, `currentColor`, short labels, and a `<title>` on each part so a comment on it comes back with a name. |
| A flow, a sequence, states, a data model | Mermaid in `<pre class="mermaid">`. |
| Something the user should feel by trying | A small working prototype in `figure.visual.try`. The board badges it "Try it". |
| Options against criteria, records that have no look of their own | A table. Things that have a look (screens, widgets, sizes, states) are pictured, one picture per row, even when the question is only "are these right?" |
| Quantities | A chart, as inline SVG. |

Tell the user what they can touch. The board's key explains each marker, so use the markers and nothing else:

- In a mockup, put `class="hot"` on each part the user could tap in the real app. It gets a dashed outline. Everything else in the mockup is plain picture.
- A prototype the user can really tap goes in `.visual.try`, never in a plain `.visual`.
- Under a mockup, say in one `figcaption` what tapping means here ("Dashed: you can tap it in the app. Here it is only a picture.").

Three rules keep a visual honest:

- **Say what the diagram says.** Under every diagram, list each arrow as one sentence (`details.reads`). Read the list against what you know before you send the round: a missing arrow claims that no relationship exists.
- **Show the assumption.** When a recommendation rests on a number or a switch you assumed (users, items per day, offline or not), put it on the page as a named control (`label.assume`) and write a short script that redraws the visual when it changes. The value the user leaves it at comes back with the answer.
- **Look at it.** Every card shows what it asks about: a question about how things look has their pictures, not a list of them. Run `grill shot .grill/<topic>` and read both PNGs it prints: `next.html` at desktop and phone width, every question shown. Fix anything clipped, overlapping or unreadable before you publish. A phone mockup gets a second look at phone width: it is where they break.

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

The session is done when the frontier is empty: every branch of the design tree visited, nothing left silently assumed. Then write the **spec** as the last round:

- Write it to `next.html` like any round.
- Arrange it by how the thing works, not by question number: the flow or structure first, then the parts. Put it in `<div class="spec">`, one `section` per part, before one confirm decision (`data-q="Confirm"`). `round-sample.html` ends with the shape.
- Copy the confirm decision from `round-sample.html` as it is. Its first option carries `data-build`: the board shows it as one button, "Confirm and start building", that sends the round at once.
- Every decision appears in a visual form: a diagram, a table, a mockup, a chart. Do not invent a picture for a decision that has no shape; give it a table row.
- List what was left undecided on purpose.

Act on the shared understanding only after the user confirms the spec. A change request reopens the affected branch as a new round. After the confirmation, run `grill settle .grill/<topic>`: the session folds into the board's Settled list, and the folder stays as the record.

"Confirm and start building" is the go-ahead to build. `grill wait` says so under the answer. Settle the session and start the work in the same turn. Do not ask for a second confirmation, on the board or in the chat. A note or comment can come with it: a small fix goes into the work, and a change to the spec reopens that branch as a new round instead. "Confirm, but don't build yet": settle, then stop and wait for the user.

## Without the board

When `grill` is not on the PATH, or `grill open` says the board is not running and `systemctl --user start grill-board` does not bring it up, ask each round through AskUserQuestion instead: one question per decision, up to four per call, the question number at the start of each `header`, and the recommended option first with its label ending "(Recommended)".
