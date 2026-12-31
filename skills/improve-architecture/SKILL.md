---
name: improve-architecture
description: Find what to improve in a codebase's architecture and carry out the whole list in one run, without stopping for the user to pick. Use when the user asks to improve, clean up, slim down or refactor the architecture of a codebase or one area of it. Not for a review they only want to read, and never on your own initiative in the middle of other work.
argument-hint: "[area to look at]"
---

# Improve the architecture, from review to merge

Area the user named, if any: $ARGUMENTS

This runs Matt Pocock's `improve-codebase-architecture` skill and then gives it the answer the user
always gives.

## 1. Review

That skill can't be called with the Skill tool, so read its file. This prints the path:

```bash
ls "${CLAUDE_CONFIG_DIR:-$HOME/.claude}"/plugins/cache/*/mattpocock-skills/*/skills/engineering/improve-codebase-architecture/SKILL.md | sort -V | tail -1
```

Follow its steps 1 and 2 with these changes:

- **The report's words.** Keep the cards and the before/after diagrams of `HTML-REPORT.md`, but not
  its rules for the text (six-word bullets, glossary terms only, no paragraphs). The user reads this
  page, so each card says in whole sentences what is wrong today, what will change and what that
  makes better, with any architecture term explained.
- **No question at the end.** Where it says to ask which candidate to explore, the answer is below.

Before the first edit, send the user a message with the link to the report and the list: one sentence
per candidate, in the order you will do them. Then go on in the same turn.

From its step 3, leave out the grilling and keep the records: new or sharper terms go into the
glossary, and a decision a later review would otherwise reopen goes into an ADR.

## 2. The user's answer

> Go through the entire list, in the order you decide is best. Take the decisions about the code
> yourself, as the long-time maintainer of this codebase. Stop only when something will change the
> app's UI or behaviour, and check that with me through AskUserQuestion. When something turns out
> small, with no real gain, drop it, or do it anyway if it makes the code slimmer or more efficient.

How to work with it:

- **Order.** A question stops the work until the user answers. Do the candidates that need none
  first.
- **What counts as a question.** Anything a user of the app would see, feel or lose: a screen, a
  gesture, a wait, a default, saved data. Also a candidate that goes against an ADR or something the
  user decided earlier. A bug fixed on the way is no question; name it in the report.
- **Not needed after all.** Once you are in the code, a candidate can turn out to be done already or
  not worth it. Drop it and note why.
- **Same behaviour.** Before you move code, make sure tests hold what it does today. Add them
  first where they are missing.
- **Landing.** Each candidate, or a group that touches the same files, is a branch of its own and
  lands by the usual rules before the next one starts from it.

## 3. Report

Tell the user what was built, what was dropped and why, what they might notice in the app, and what
was not tested.
