---
name: agent-browser
description: The browser for agents. Use whenever a task needs a web page, not just fetched text - open a site, click, fill a form, sign in, take a screenshot, read a page that needs JavaScript or a login, check a web app - and when the user should watch the page or sign in to it themselves. Prefer it over Playwright scripts, Claude in Chrome, the built-in browser and terminal-browser.
allowed-tools: Bash(agent-browser:*), Bash(ab-dashboard:*)
---

# agent-browser

`agent-browser` drives a headless Chrome from the shell. Before the first command of a task, load
its guide, which always matches the installed version:

```bash
agent-browser skills get core    # the loop, waits, refs, common tasks; ends with a table of references
```

## Sessions

- One task, one session: pass `--session <name>` on every command, so you never act on a page
  another agent is using. `agent-browser session list` shows the running ones.
- A site the user signs in to keeps its sign-in in a restore key: add `--restore <site>` (for
  example `--restore ku-library`) to every command. Every session that names the same key starts
  signed in, and the sign-in is saved as the session runs and when it closes.
- Run `agent-browser --session <name> close` when you are done. A session left idle closes itself
  after an hour.

## When the user watches or signs in

The dashboard shows every session live and lets the user click and type into the page. `ab-dashboard`
prints its link (starting it if needed). Give the user that link and the session name, and say
what to do there: "Sign in to the library in session `scholar-x`". You never type a password.
Then wait for the page to move on, e.g. poll `get url` for up to ten minutes with a
600000 ms timeout.

The link is private (it carries an access token) and opens only on the user's own devices.
