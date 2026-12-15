// grill-board round page. The server sends one round's fragment inside #app; this script builds
// the page around it: top bar, the key, the deck (one question at a time), review, send, the
// "round done" card, comment mode, the chat box, earlier rounds, and live updates.
const D = JSON.parse(document.getElementById("grill-data").textContent);
const app = document.getElementById("app");
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
const draftKey = `grill:${D.id}:r${D.round}`; // per round: a note never follows you into the next one
const isCurrent = D.round === D.current;
const open = isCurrent && D.turn === "you";
// `grill shot`: every question, no key, no done card, no live link (or the page never settles).
const shot = new URLSearchParams(location.search).has("shot");
const viewAll = D.view === "all" || D.embed || shot || localStorage.getItem("grill:view") === "all";
if (shot) document.body.classList.add("shot"); // a full-page shot: the fixed bar would land mid-page

const el = (tag, attrs = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") n.className = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) n.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid != null) n.append(kid.nodeType ? kid : document.createTextNode(kid));
  return n;
};
const post = (path, body) =>
  fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then((r) => {
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.json();
  });

// ---- Frame the fragment ------------------------------------------------------------------------
const fragment = [...app.childNodes];
const main = el("main", { class: "round", id: "round" });
main.append(...fragment);
let stage = main; // after arrange(): the column the round lives in
// The library loads as the page loads, so the first diagram card does not wait for the download.
const mermaidReady = main.querySelector(".mermaid")
  ? Promise.all([import("https://cdn.jsdelivr.net/npm/mermaid@11.15.0/dist/mermaid.esm.min.mjs"), document.fonts.ready]).then(([{ default: m }]) => {
    // Drawn in the board's own ink and type: a plate with an ink outline, never Mermaid's grey boxes.
    const css = getComputedStyle(document.documentElement);
    const v = (n) => css.getPropertyValue(n).trim();
    m.initialize({ startOnLoad: false, theme: "base", themeVariables: {
      darkMode: matchMedia("(prefers-color-scheme: dark)").matches, fontFamily: v("--sans"), fontSize: "16px",
      background: v("--plate"), primaryColor: v("--plate"), primaryBorderColor: v("--ink"), primaryTextColor: v("--ink"),
      secondaryColor: v("--accent-soft"), tertiaryColor: v("--stage"), lineColor: v("--soft"), textColor: v("--ink"),
      noteBkgColor: v("--pad"), noteBorderColor: v("--pad-edge"), noteTextColor: v("--ink"),
      actorBkg: v("--plate"), actorBorder: v("--ink"), actorTextColor: v("--ink"), signalColor: v("--soft"), signalTextColor: v("--ink"),
      edgeLabelBackground: v("--plate"), clusterBkg: v("--stage"), clusterBorder: v("--line") } });
    return m;
  })
  : null;
let drawing = Promise.resolve(); // one drawing at a time: two at once can each see the other's half-made SVG
app.replaceChildren();
const forms = [...main.querySelectorAll("form.decision")];

if (!D.embed) {
  const commentBtn = el("button", { class: "tool", type: "button", "aria-pressed": "false", "aria-label": "Comment on a part", title: "Comment on any part" },
    "💬", el("span", { class: "label" }, "Comment"), el("span", { class: "n" }));
  const helpBtn = el("button", { class: "tool", type: "button", "aria-label": "How this page works", title: "How this page works" }, "?");
  const chatBtn = el("button", { class: "tool", type: "button", "aria-label": "Message Claude", title: "Message Claude about anything" },
    "✉", el("span", { class: "label" }, "Message"));
  const viewBtn = el("button", { class: "tool view", type: "button", "aria-label": viewAll ? "One question at a time" : "Show all questions", title: "One question at a time, or all of them" },
    el("span", { class: "label" }, viewAll ? "One at a time" : "Show all"), viewAll ? "▭" : "☰");
  viewBtn.onclick = () => { localStorage.setItem("grill:view", viewAll ? "deck" : "all"); location.reload(); };
  const bar = el("header", { class: "topbar" },
    el("a", { class: "back", href: "/" }, "← ", el("span", {}, "All sessions")),
    el("div", { class: "title" }, el("h1", {}, D.title),
      el("div", { class: "sub" }, el("span", { class: "rnd" }, D.round ? `Round ${D.round}${isCurrent ? "" : ` of ${D.current}`}` : "Waiting for round 1"),
        app.said = el("span", { class: "said" }))),
    forms.length && open ? viewBtn : null, chatBtn, commentBtn, helpBtn);
  app.append(bar);
  app.commentBtn = commentBtn;
  app.helpBtn = helpBtn;
  app.chatBtn = chatBtn;
  app.viewBtn = forms.length && open ? viewBtn : null;
}
app.append(main);

// Links to other pages (reports, other sessions) open beside this one.
for (const a of main.querySelectorAll("a[href]")) {
  if (/^https?:/.test(a.getAttribute("href"))) { a.target = "_blank"; a.rel = "noopener"; }
}

// ---- The key -------------------------------------------------------------------------------------
const legend = el("section", { class: "legend", hidden: true },
  el("h2", {}, "How this page works"),
  el("ul", {},
    el("li", {}, el("div", { class: "eg pick" }), el("span", {}, "Tap a card to pick it. Number keys 1–9 pick too. Enter goes to the next question.")),
    el("li", {}, el("div", { class: "eg write" }), el("span", {}, "Ruled lines: write anything. A note alone counts as an answer.")),
    el("li", {}, el("div", { class: "eg slider" }), el("span", {}, "Amber control: a guess I made. Move it and the picture follows.")),
    el("li", {}, el("div", { class: "eg hot" }), el("span", {}, "Dashed outline in a mockup: a part you could tap in the real app. The mockup itself does nothing.")),
    el("li", {}, el("div", { class: "eg try" }), el("span", {}, "Try it frame: a working prototype. Tap around inside it.")),
    el("li", {}, el("div", { class: "eg comment" }), el("span", {}, "💬 Comment: tap any part of the page and leave a note on that part.")),
    el("li", {}, el("div", { class: "eg mail" }), el("span", {}, "✉ Message: write to Claude about anything, at any time."))),
  el("div", { class: "legend-actions" },
    el("button", { class: "btn close", type: "button", onclick: (e) => { legend.hidden = true; localStorage.setItem("grill:legend-seen", "1"); e.currentTarget.blur(); } }, "Got it"),
    el("button", { class: "btn view-toggle", type: "button", onclick: () => app.viewBtn?.click() },
      viewAll ? "One question at a time" : "Show all questions at once")));
if (!D.embed) {
  main.prepend(legend);
  if (!localStorage.getItem("grill:legend-seen") && forms.length && !shot) legend.hidden = false;
  app.helpBtn.onclick = () => { legend.hidden = !legend.hidden; if (!legend.hidden) legend.scrollIntoView({ block: "nearest" }); };
}

// ---- What Claude said about this round -----------------------------------------------------------
// `grill wait --say` posts the line after the round is published, so it can arrive after the page
// loads: it is drawn again on every live update, and only above the round it was said about.
const lead = el("div", { class: "agent-line", hidden: true });
legend.after(lead);
const showLead = (s) => {
  const mine = s && s.agent_line && s.agent_round === D.round;
  if (mine) lead.replaceChildren(el("b", {}, "Claude"), el("span", {}, s.agent_line));
  lead.hidden = !mine;
  if (app.said) { app.said.textContent = mine ? s.agent_line : ""; app.said.title = app.said.textContent; }
};
if (!D.embed && isCurrent) fetch(`/api/s/${D.id}/state`).then((r) => r.json()).then(showLead).catch(() => {});

// ---- Decorate each decision ----------------------------------------------------------------------
// A question's mark in the slip's margin, a dot or the side list: its number, or a word's first letter.
const short = (q, keepQ) => !q ? "" : /^Q?\d+$/.test(q) ? (keepQ ? q : q.replace(/^Q/, "")) : q[0];
const zoom = (visual, on) => {
  visual.classList.toggle("zoomed", on);
  document.body.classList.toggle("zooming", on);
  const b = visual.querySelector(":scope > .zoom");
  if (b) b.textContent = on ? "Close" : "Enlarge";
  if (on) drawDiagrams(visual);
};
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") main.querySelectorAll(".visual.zoomed").forEach((v) => zoom(v, false));
});
for (const form of forms) {
  form.addEventListener("submit", (e) => e.preventDefault());
  const q = form.dataset.q || form.dataset.lavishQuestion || "";
  form.dataset.q = q;
  const ask = form.querySelector(".ask") || form;
  if (!ask.querySelector(".tag")) ask.prepend(el("span", { class: "tag", title: [q, form.dataset.title].filter(Boolean).join(" "), }, short(q)));
  // The spec's confirm: its build option becomes one button that confirms the spec and starts the
  // work, so the user is not asked a second time. The option stays, hidden, and carries the answer.
  const buildLabel = q === "Confirm" && (open || shot) ? form.querySelector(".options input[data-build]")?.closest("label") : null;
  if (buildLabel) {
    buildLabel.hidden = true;
    buildLabel.parentElement.prepend(el("button", { class: "btn primary big build", type: "button", onclick: () => build(form) },
      buildLabel.querySelector("strong")?.textContent.trim() || "Confirm and start building"),
      el("p", { class: "or" }, "or"));
  }
  [...form.querySelectorAll(".options label:not([hidden])")].forEach((label, i) => {
    const input = label.querySelector("input");
    if (!input) return;
    if (i < 9) label.prepend(el("span", { class: "key", "aria-hidden": "true" }, String(i + 1)));
    if (input.hasAttribute("data-rec") && !label.querySelector(".rec")) {
      (label.querySelector("strong") || label).append(el("span", { class: "rec" }, "Recommended"));
    }
  });
  if (!form.querySelector(".note")) {
    ask.append(el("textarea", { class: "note", name: "note", rows: "2", placeholder: "Or say it in your own words" }));
  }
  const visual = form.querySelector(".visual");
  if (visual?.classList.contains("try")) visual.prepend(el("span", { class: "badge" }, "Try it: taps work"));
  else if (visual && !D.embed) visual.append(el("button", { class: "zoom", type: "button", onclick: () => zoom(visual, !visual.classList.contains("zoomed")) }, "Enlarge"));
}
{
  const leads = [...main.querySelectorAll(":scope > .lead")];
  const first = forms[0]?.querySelector(".ask");
  if (leads.length && first && !D.embed) first.querySelector(".tag").after(el("div", { class: "slip-lead" }, leads.map((n) => n.cloneNode(true))));
}
// Assumption sliders show their value; the fragment's own script redraws the picture.
for (const range of main.querySelectorAll(".assume input[type=range]")) {
  const out = range.parentElement.querySelector("output");
  if (out) range.addEventListener("input", () => { out.value = range.value; });
}

// Phone frames: lay the screen out at its real size, then scale it to the frame.
const fit = (phone) => {
  const w = parseFloat(getComputedStyle(phone).getPropertyValue("--w")) || 360;
  phone.style.setProperty("--s", String(phone.clientWidth / w));
};
const ro = new ResizeObserver((items) => items.forEach((i) => fit(i.target)));
main.querySelectorAll(".phone").forEach((p) => { fit(p); ro.observe(p); });

// ---- Answers and the draft -----------------------------------------------------------------------
const read = (form) => ({
  q: form.dataset.q,
  title: form.dataset.title || "",
  picked: [...form.querySelectorAll(".options input:checked")].map((i) => i.value),
  build: !!form.querySelector(".options input[data-build]:checked"),
  note: (form.querySelector(".note")?.value || "").trim(),
  assumptions: Object.fromEntries([...form.querySelectorAll(".assume [name]")]
    .map((i) => [i.name, i.type === "checkbox" ? String(i.checked) : i.value])),
});
const answered = (a) => a.picked.length > 0 || a.note !== "";
let draft = { answers: {}, comments: [], index: 0, chat: "" };
try { draft = { ...draft, ...JSON.parse(localStorage.getItem(draftKey) || "{}") }; } catch {}
const save = () => {
  for (const f of forms) draft.answers[f.dataset.q] = read(f);
  localStorage.setItem(draftKey, JSON.stringify(draft));
};
// Restore this round's own draft only. Values are set directly: no events fire.
if (open) {
  for (const f of forms) {
    const a = draft.answers[f.dataset.q];
    if (!a) continue;
    for (const i of f.querySelectorAll(".options input")) i.checked = a.picked.includes(i.value);
    const note = f.querySelector(".note");
    if (note) note.value = a.note || "";
    for (const i of f.querySelectorAll(".assume [name]")) {
      if (!(i.name in (a.assumptions || {}))) continue;
      if (i.type === "checkbox") i.checked = a.assumptions[i.name] === "true";
      else { i.value = a.assumptions[i.name]; i.dispatchEvent(new Event("input", { bubbles: true })); }
    }
  }
}
const dirty = () => open && (forms.some((f) => answered(read(f))) || draft.comments.length > 0);

// ---- The deck ----------------------------------------------------------------------------------
const deck = open && forms.length && !viewAll;
const review = el("section", { class: "panel review", id: "review" });
const doneCard = el("section", { class: "panel done", hidden: true });
let index = Math.min(draft.index || 0, forms.length);
let dots = [];
let qitems = []; // the round's questions, in the side column on wide screens
let dockEl = null;
let nextBtn, backBtn, countEl;

const last = forms.at(-1);
if (last) last.after(review, doneCard); else main.append(review, doneCard);

function scrollToRound() {
  // The first card starts at the top of the page, with the round's intro; later ones at their own top.
  const target = index === 0 ? null : deck && index >= forms.length ? review : forms[index];
  const top = target ? target.getBoundingClientRect().top + scrollY - 80 : 0;
  scrollTo({ top: Math.max(0, top), behavior: reduced ? "auto" : "smooth" });
}

function show(i, { scroll = true } = {}) {
  main.querySelectorAll(".visual.zoomed").forEach((v) => zoom(v, false)); // a tap on Next or a dot while enlarged
  index = Math.max(0, Math.min(i, forms.length));
  draft.index = index;
  save();
  if (deck) {
    forms.forEach((f, k) => f.classList.toggle("showing", k === index));
    review.hidden = index !== forms.length;
    main.classList.toggle("on-card", index < forms.length);
    document.body.classList.toggle("on-review", index >= forms.length);
    main.classList.toggle("past-first", index > 0); // a phone shows the round's intro with the first card only
    if (index < forms.length) drawDiagrams(forms[index]);
  }
  refresh();
  // Focus left on a card that is now hidden would swallow the next key.
  if (deck && document.activeElement?.closest("form.decision:not(.showing)")) document.activeElement.blur();
  if (scroll && deck) scrollToRound();
}

// Keep the current dot in sight in the phone's row of dots, and fade the side that hides more.
function centreDot() {
  const row = dots[0]?.parentElement, cur = dots[Math.min(index, dots.length - 1)];
  if (!row || !cur) return;
  if (row.scrollWidth > row.clientWidth) row.scrollLeft = cur.offsetLeft - row.offsetLeft - (row.clientWidth - cur.offsetWidth) / 2;
  edges(row);
}
function edges(row) {
  row.classList.toggle("more-l", row.scrollLeft > 2);
  row.classList.toggle("more-r", row.scrollLeft + row.clientWidth < row.scrollWidth - 2);
}
document.addEventListener("scroll", (e) => { if (e.target.classList?.contains("dotrow")) edges(e.target); }, true);

function refresh() {
  const all = forms.map(read);
  const n = all.filter(answered).length;
  for (const list of [dots, qitems]) list.forEach((d, k) => {
    if (k < forms.length) d.classList.toggle("answered", answered(all[k]));
    d.classList.toggle("current", deck && k === index);
  });
  if (countEl) countEl.textContent = `${n} of ${forms.length}`;
  centreDot();
  if (nextBtn) {
    const here = index < forms.length && answered(all[index]);
    nextBtn.textContent = index >= forms.length ? "Send" : index === forms.length - 1 ? "Review" : here ? "Next" : "Skip";
    nextBtn.classList.toggle("primary", index >= forms.length || here);
  }
  if (backBtn) backBtn.disabled = index === 0;
  renderReview(all);
  if (app.commentBtn) app.commentBtn.querySelector(".n").textContent = draft.comments.length ? String(draft.comments.length) : "";
}

// A question's mark in a dot or the side list: its number, or a word's first letter ("Confirm": C).
const mark = (q, k, keepQ) => short(q, keepQ) || String(k + 1);
if (open && forms.length) {
  dots = forms.map((f, k) => el("button", { class: "dot", type: "button", title: `${f.dataset.q} ${f.dataset.title || ""}`,
    onclick: () => (deck ? show(k) : forms[k].scrollIntoView({ behavior: reduced ? "auto" : "smooth" })) },
    mark(f.dataset.q, k, false)));
  dots.push(el("button", { class: "dot review", type: "button", onclick: () => (deck ? show(forms.length) : review.scrollIntoView()) }, "Send"));
  const jump = (k) => (deck ? show(k) : (forms[k] || review).scrollIntoView({ behavior: reduced ? "auto" : "smooth" }));
  qitems = forms.map((f, k) => el("button", { class: "qitem", type: "button", onclick: () => jump(k) },
    el("span", { class: "qn" }, mark(f.dataset.q, k, true)), el("span", { class: "qt" }, f.dataset.title || f.querySelector("h3")?.textContent || "")));
  qitems.push(el("button", { class: "qitem review", type: "button", onclick: () => jump(forms.length) },
    el("span", { class: "qn" }, "✓"), el("span", { class: "qt" }, "Review and send")));
  countEl = el("span", { class: "count" });
  if (deck) {
    backBtn = el("button", { class: "btn", type: "button", "aria-label": "Back" }, "←");
    backBtn.onclick = () => show(index - 1);
    nextBtn = el("button", { class: "btn next", type: "button", onclick: () => (index >= forms.length ? send() : show(index + 1)) }, "Next");
    dockEl = el("nav", { class: "dock" }, backBtn, el("div", { class: "dots" }, el("div", { class: "dotrow" }, dots), countEl), nextBtn);
    main.classList.add("deck-mode");
  } else {
    dockEl = el("nav", { class: "dock" }, el("div", { class: "dots" }, el("div", { class: "dotrow" }, dots), countEl));
  }
  doneCard.after(dockEl); // fixed to the screen's foot on a phone, right under the card on a desktop
  const row = dockEl.querySelector(".dotrow");
  if (row && "ResizeObserver" in window) new ResizeObserver(() => centreDot()).observe(row); // a turned phone
  main.addEventListener("input", (e) => {
    if (!e.target.closest("form.decision")) return;
    save();
    const k = forms.indexOf(e.target.closest("form.decision"));
    if (e.target.matches(".options input") && dots[k]) {
      dots[k].classList.remove("pop"); void dots[k].offsetWidth; dots[k].classList.add("pop");
    }
    refresh();
  });
  // Keys: 1-9 pick, Enter or → next, ← back. Never while typing.
  document.addEventListener("keydown", (e) => {
    if (e.target.closest("textarea, input[type=text], input[type=number], select, .c-pop") || e.metaKey || e.ctrlKey || e.altKey) return;
    if (document.body.classList.contains("commenting") || document.body.classList.contains("zooming")) return;
    if (!deck) return;
    const form = forms[index];
    if (/^[1-9]$/.test(e.key) && form) {
      const input = form.querySelectorAll(".options label:not([hidden]) input")[Number(e.key) - 1];
      if (!input) return;
      input.checked = input.type === "checkbox" ? !input.checked : true;
      input.dispatchEvent(new Event("input", { bubbles: true }));
      e.preventDefault();
    } else if (e.key === "Enter" || e.key === "ArrowRight") {
      if (e.key === "Enter" && e.target.closest("button, a")) return;
      if (index >= forms.length) return;
      show(index + 1); e.preventDefault();
    } else if (e.key === "ArrowLeft") { show(index - 1); e.preventDefault(); }
  });
}

function renderReview(all) {
  if (!open || !forms.length) { review.hidden = true; return; }
  const n = all.filter(answered).length;
  const list = el("ul", { class: "review-list" }, all.map((a, k) => el("li", {
    class: answered(a) ? "" : "skip", onclick: () => (deck ? show(k) : forms[k].scrollIntoView()) },
  el("span", { class: "q" }, a.q),
  el("span", {}, el("span", { class: "a" }, answered(a) ? (a.picked.join(" + ") || "Your note") : "Not answered yet: tap to answer"),
    a.note ? el("span", { class: "nb" }, `“${a.note.length > 140 ? a.note.slice(0, 140) + "…" : a.note}”`) : null))));
  const comments = draft.comments.length ? el("ul", { class: "review-list" }, draft.comments.map((c, k) => el("li", {},
    el("span", { class: "q" }, "💬"),
    el("span", {}, el("button", { class: "x", type: "button", title: "Remove", onclick: (e) => {
      e.stopPropagation(); draft.comments.splice(k, 1); save(); markComments(); refresh(); } }, "×"),
    el("span", { class: "a" }, c.label), el("span", { class: "nb" }, c.text))))) : null;
  const sendBtn = el("button", { class: "btn primary big", type: "button", onclick: send, disabled: n === 0 && !draft.comments.length && !(draft.chat || "").trim() },
    `Send round ${D.round}`);
  // replaceChildren writes a null as the text "null": only real nodes go in.
  review.replaceChildren(...[el("h2", {}, n === forms.length ? "All answered. Ready to send?" : `${n} of ${forms.length} answered`),
    list, comments, el("div", { class: "send-row" }, sendBtn),
    n < forms.length ? el("p", { class: "nb", style: "margin-top:10px;color:var(--soft)" },
      "Unanswered questions come back next round.") : null].filter(Boolean));
}

let sentHere = false; // this tab sent the round (another tab or device may also have)
async function send() {
  const all = forms.map(read);
  const body = {
    round: D.round, final: true,
    answers: all.filter(answered), skipped: all.filter((a) => !answered(a)).map((a) => a.q),
    comments: draft.comments, chat: draft.chat || "",
  };
  try {
    sentHere = true;
    await post(`/api/s/${D.id}/send`, body);
  } catch (err) {
    sentHere = false;
    alert(`Not sent: ${err.message}. Your answers are still here.`);
    return false;
  }
  localStorage.removeItem(draftKey);
  draft = { answers: {}, comments: [], index: 0, chat: "" };
  if (app.commentBtn) app.commentBtn.querySelector(".n").textContent = "";
  main.classList.remove("on-card");
  document.querySelector(".dock")?.remove();
  showDone(body.answers.length);
  return true;
}

// The build button: pick the build option, and send the round now, with no review step. A note
// or comments go with it only after the user saw them on the review step.
async function build(form) {
  if (document.body.classList.contains("commenting")) return; // comment mode: the tap is for a comment
  const btn = form.querySelector(".btn.build");
  if (btn.disabled) return;
  for (const i of form.querySelectorAll(".options input")) i.checked = i.hasAttribute("data-build");
  save();
  if (forms.some((f) => read(f).note) || draft.comments.length || (draft.chat || "").trim()) { show(forms.length); return; }
  btn.disabled = true;
  if (await send()) return;
  btn.disabled = false;
  for (const i of form.querySelectorAll(".options input[data-build]")) i.checked = false; // not sent: no hidden go-ahead left behind
  save(); refresh();
}

async function showDone(sentCount) {
  for (const b of qitems) b.disabled = true; // a sent round does not open its review again
  forms.forEach((f) => { f.classList.remove("showing"); f.style.display = "none"; });
  review.hidden = true;
  main.classList.remove("deck-mode");
  const s = await fetch(`/api/s/${D.id}/state`).then((r) => r.json()).catch(() => ({ decided: D.decided }));
  const sent = await fetch(`/api/s/${D.id}/answers?r=${D.round}`).then((r) => r.json()).catch(() => []);
  const built = sent.some((e) => e.kind === "answer" && e.build);
  const others = await fetch("/api/sessions").then((r) => r.json()).then((j) => j.sessions.filter((x) => x.turn === "you" && x.id !== D.id)).catch(() => []);
  doneCard.replaceChildren(
    el("div", { class: "check" }, "✓"),
    el("h2", {}, built ? "Spec confirmed" : sentCount != null ? `Round ${D.round} sent` : `Round ${D.round} is with Claude`),
    el("div", { class: "stat" }, el("b", {}, String(s.decided)), `${s.decided === 1 ? "decision" : "decisions"} ${built ? "in the spec" : "made so far"}`),
    el("p", { style: "margin:0 auto;color:var(--soft)" }, built
      ? "Claude is starting the work now. Follow it in the terminal."
      : "Claude is writing the next round. This page shows it by itself."),
    others.length ? el("div", { class: "next" }, el("a", { class: "btn primary", href: others[0].url, style: "display:inline-flex;align-items:center;text-decoration:none" },
      `Next: ${others[0].title}`)) : null,
    el("p", { style: "margin-top:14px" }, el("button", { class: "btn", type: "button", onclick: () => {
      forms.forEach((f) => (f.style.display = "")); doneCard.hidden = true; lockForms(); drawDiagrams(main); } }, "Look at this round again")));
  doneCard.hidden = false;
  scrollTo({ top: 0, behavior: reduced ? "auto" : "smooth" });
}

function lockForms() {
  for (const f of forms) for (const i of f.querySelectorAll("input, textarea, select, .btn.build")) if (!i.closest(".assume")) i.disabled = true;
}

if (open && forms.length) show(index, { scroll: false });
else if (!D.embed && isCurrent && D.turn === "claude" && forms.length && !shot) { showDone(null); }
else if (!D.embed && D.turn === "settled") {
  lockForms(); review.hidden = true;
  main.prepend(el("div", { class: "agent-line" }, el("b", {}, "Settled"), el("span", {}, "This spec is confirmed. Nothing to answer.")));
} else if (!isCurrent || D.embed) { lockForms(); review.hidden = true; }
else { review.hidden = true; }

// ---- Comment mode --------------------------------------------------------------------------------
const labelOf = (n) => {
  const own = n.querySelector?.(":scope > title")?.textContent || n.getAttribute?.("aria-label") || n.getAttribute?.("data-name") || n.getAttribute?.("alt");
  const text = (n.textContent || "").replace(/\s+/g, " ").trim();
  return (own || text.slice(0, 70) || n.id || n.tagName.toLowerCase()).trim();
};
const pathOf = (n) => {
  const parts = [];
  for (let x = n; x && x !== main && parts.length < 4; x = x.parentElement) {
    if (x.id) { parts.unshift("#" + x.id); break; }
    const sib = x.parentElement ? [...x.parentElement.children].filter((c) => c.tagName === x.tagName) : [];
    parts.unshift(x.tagName.toLowerCase() + (sib.length > 1 ? `:nth-of-type(${sib.indexOf(x) + 1})` : ""));
  }
  const q = n.closest("form.decision")?.dataset.q;
  return (q ? q + " " : "") + parts.join(" > ");
};
// A shape inside an SVG says little alone: climb to the nearest part with a name.
const pick = (n) => {
  let x = n;
  for (let k = 0; k < 4 && x && x !== main; k++, x = x.parentElement) {
    if (x.id || x.querySelector?.(":scope > title") || x.getAttribute?.("aria-label") || !(x instanceof SVGElement)) return x;
  }
  return n;
};
function markComments() {
  main.querySelectorAll(".c-done").forEach((n) => n.classList.remove("c-done"));
  for (const c of draft.comments) {
    const sel = c.target.replace(/^Q\S*\s/, "");
    try { main.querySelector(sel)?.classList.add("c-done"); } catch {}
  }
}
if (!D.embed) {
  let hover = null;
  let pop = null;
  const hint = el("div", { class: "c-hint", hidden: true }, el("span", {}, "Tap any part to comment on it."),
    el("button", { class: "btn", type: "button", onclick: () => setMode(false) }, "Done"));
  main.prepend(hint);
  const setMode = (on) => {
    document.body.classList.toggle("commenting", on);
    app.commentBtn.setAttribute("aria-pressed", String(on));
    hint.hidden = !on;
    hover?.classList.remove("c-hover");
    pop?.remove(); pop = null;
    if (!on && document.activeElement?.closest(".c-hint, .topbar")) document.activeElement.blur(); // keys go back to the deck
  };
  app.commentBtn.onclick = () => setMode(!document.body.classList.contains("commenting"));
  main.addEventListener("pointerover", (e) => {
    if (!document.body.classList.contains("commenting") || e.target.closest(".c-hint, .legend, .dock, .qlist, .talk, .zoom")) return;
    hover?.classList.remove("c-hover");
    hover = pick(e.target);
    hover.classList.add("c-hover");
  });
  main.addEventListener("click", (e) => {
    // The page's own controls keep working in comment mode: only the round's content takes comments.
    if (!document.body.classList.contains("commenting") || e.target.closest(".c-hint, .legend, .c-pop, .dock, .qlist, .talk, .zoom")) return;
    e.preventDefault(); e.stopPropagation();
    const target = pick(e.target);
    pop?.remove();
    const label = labelOf(target);
    const box = el("textarea", { class: "note", rows: "3", placeholder: "What about this part?" });
    const add = async () => {
      const text = box.value.trim();
      if (!text) return;
      const c = { label, target: pathOf(target), text };
      if (open) { draft.comments.push(c); save(); markComments(); refresh(); }
      else {
        try { await post(`/api/s/${D.id}/send`, { round: D.round, comments: [c] }); toast("Comment sent"); }
        catch (err) { alert(`Not sent: ${err.message}`); return; }
      }
      pop.remove(); pop = null;
    };
    box.addEventListener("keydown", (k) => { if (k.key === "Enter" && (k.metaKey || k.ctrlKey)) add(); if (k.key === "Escape") { pop.remove(); pop = null; } });
    pop = el("div", { class: "c-pop" }, el("div", { class: "on" }, "On: ", el("b", {}, label)), box,
      el("div", { class: "row" }, el("button", { class: "btn", type: "button", onclick: () => { pop.remove(); pop = null; } }, "Cancel"),
        el("button", { class: "btn primary", type: "button", onclick: add }, open ? "Add" : "Send")));
    document.body.append(pop);
    const x = Math.min(e.clientX, innerWidth - pop.offsetWidth - 12);
    const y = Math.min(e.clientY + 12, innerHeight - pop.offsetHeight - 12);
    pop.style.left = `${Math.max(12, x)}px`; pop.style.top = `${Math.max(12, y)}px`;
    box.focus();
  }, true);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") setMode(false); });
  markComments();
}

// ---- Chat: a message to Claude at any time -----------------------------------------------------
function toast(text) {
  const t = el("div", { class: "banner", style: "position:fixed;left:50%;transform:translateX(-50%);top:70px;color:var(--accent);background:var(--card)" }, text);
  document.body.append(t);
  setTimeout(() => t.remove(), 2200);
}
// The conversation sidebar: Claude's lines, the round's intro, your messages, each send; the
// message box sits at its foot. Beside the round on a wide screen, a drawer from the right otherwise.
const talk = D.embed ? null : el("aside", { class: "talk", "aria-label": "Conversation with Claude" });
let refreshThread = async () => {};
if (talk) {
  const canWrite = isCurrent && D.turn !== "settled";
  const list = el("div", { class: "thread", "aria-live": "polite" });
  const closeBtn = el("button", { class: "tool talk-close", type: "button", "aria-label": "Close" }, "×");
  talk.append(el("header", {}, el("h2", {}, "Conversation"), closeBtn), list);
  const box = el("textarea", { class: "note", rows: "2", placeholder: "Message Claude, about anything" });
  const sendMsg = async () => {
    const text = box.value.trim();
    if (!text) return;
    btn.disabled = true;
    try { await post(`/api/s/${D.id}/send`, { round: D.round, chat: text }); box.value = ""; await refreshThread(); }
    catch (err) { alert(`Not sent: ${err.message}. Your message is still in the box.`); }
    finally { btn.disabled = false; }
  };
  const btn = el("button", { class: "btn primary", type: "button", onclick: sendMsg }, "Send");
  box.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); sendMsg(); } });
  if (canWrite) talk.append(el("div", { class: "composer" }, box, el("div", { class: "composer-row" },
    el("span", { class: "hint" }, "Enter sends it now. Your answers wait for Send."), btn)));
  const intro = [...main.querySelectorAll(":scope > .lead")].map((n) => n.cloneNode(true));
  let seen = -1;
  refreshThread = async () => {
    const entries = await fetch(`/api/s/${D.id}/thread`).then((r) => r.json()).catch(() => null);
    if (!entries) return;
    const last = entries.at(-1)?.seq ?? 0;
    if (last === seen) return;
    const fresh = seen >= 0 && entries.some((e) => e.seq > seen && e.kind === "agent");
    seen = last;
    const said = entries.filter((e) => e.kind === "agent" && e.round === D.round).at(-1);
    const items = [];
    for (const e of entries) {
      if (e.kind === "send") { items.push(el("div", { class: "t-mark" }, `Round ${e.round} sent`)); continue; }
      const mine = e.kind === "chat";
      const bubble = el("div", { class: `t-msg ${mine ? "me" : "claude"}` },
        el("b", {}, mine ? "You" : "Claude", e.round ? el("small", {}, `Round ${e.round}`) : null),
        el("p", {}, e.text || ""));
      if (e === said) bubble.append(...intro.map((n) => n.cloneNode(true)));
      items.push(bubble);
    }
    if (!said && intro.length && isCurrent) items.push(el("div", { class: "t-msg claude" }, el("b", {}, "Claude"), ...intro.map((n) => n.cloneNode(true))));
    if (!items.length) items.push(el("p", { class: "t-empty" }, "Nothing said yet. Write to Claude below at any time."));
    list.replaceChildren(...items);
    list.scrollTop = list.scrollHeight;
    if (fresh && !document.body.classList.contains("talk-open") && app.chatBtn) app.chatBtn.classList.add("unread");
  };
  const openTalk = () => {
    document.body.classList.add("talk-open");
    app.chatBtn?.classList.remove("unread");
    list.scrollTop = list.scrollHeight;
    if (canWrite) box.focus({ preventScroll: true });
  };
  closeBtn.onclick = () => document.body.classList.remove("talk-open");
  document.body.append(el("div", { class: "talk-scrim", onclick: closeBtn.onclick }));
  if (app.chatBtn) app.chatBtn.onclick = () => (document.body.classList.contains("talk-open") ? closeBtn.onclick() : openTalk());
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") document.body.classList.remove("talk-open"); });
  refreshThread();
}

// ---- Earlier rounds, readable for comparing ----------------------------------------------------
if (!D.embed && D.rounds.length > 1) {
  const others = D.rounds.filter((r) => r !== D.round).sort((a, b) => b - a);
  main.append(el("section", { class: "earlier" }, el("h2", {}, isCurrent ? "Earlier rounds" : "Other rounds"),
    others.map((r) => {
      const d = el("details", {}, el("summary", {}, el("b", {}, `R${r}`), `Round ${r}`));
      d.addEventListener("toggle", () => {
        if (!d.open || d.querySelector("iframe")) return;
        const frame = el("iframe", { src: `?r=${r}&embed=1`, title: `Round ${r}`, loading: "lazy" });
        frame.addEventListener("load", () => {
          const doc = frame.contentDocument;
          const size = () => { frame.style.height = doc.documentElement.scrollHeight + "px"; };
          size(); new ResizeObserver(size).observe(doc.body);
        });
        d.append(frame);
      });
      return d;
    })));
}

// In a frame, or for a round that is done: show what the user sent for it.
if ((D.embed || !isCurrent || D.turn !== "you") && D.round) {
  fetch(`/api/s/${D.id}/answers?r=${D.round}`).then((r) => r.json()).then((entries) => {
    if (!entries.length) return;
    for (const e of entries) {
      if (e.kind !== "answer") continue;
      const f = forms.find((x) => x.dataset.q === e.q);
      if (!f) continue;
      for (const i of f.querySelectorAll(".options input")) i.checked = e.picked.includes(i.value);
      const note = f.querySelector(".note");
      if (note) note.value = e.note || "";
    }
    const lines = entries.map((e) => e.kind === "answer" ? `${e.q} ${e.title}: ${e.picked.join(" + ") || "(no pick)"}${e.note ? ` · “${e.note}”` : ""}`
      : e.kind === "comment" ? `💬 ${e.label}: ${e.text}` : `✉ ${e.text}`);
    const box = el("div", { class: "answers-was" }, el("h3", {}, "What you sent"), el("ul", {}, lines.map((l) => el("li", {}, l))));
    stage.prepend(box);
  });
}

// ---- Live: a new or rewritten round arrives by itself ------------------------------------------
if (!D.embed && isCurrent && !shot) {
  let banner = null;
  const check = async () => {
    const s = await fetch(`/api/s/${D.id}/state`).then((r) => r.json()).catch(() => null);
    if (!s) return;
    document.title = (s.turn === "you" && document.hidden ? "● " : "") + D.title;
    showLead(s);
    refreshThread();
    const changed = s.round !== D.current || s.sig !== D.sig || s.turn !== D.turn;
    if (!changed) return;
    if (s.turn === "claude" && D.turn === "you" && s.round === D.current && s.sig === D.sig) {
      // The round was sent. From another tab or device: this copy must not send it a second time.
      if (!sentHere) { sentHere = true; localStorage.removeItem(draftKey); document.querySelector(".dock")?.remove(); showDone(null); }
      return;
    }
    const unsent = dirty() && !sentHere;
    if (unsent && s.round === D.current) {
      if (banner) return;
      banner = el("div", { class: "banner" }, el("span", {}, "Claude changed this round. Your answers are kept."),
        el("button", { class: "btn", type: "button", onclick: () => location.reload() }, "Show it"));
      stage.prepend(banner);
      return;
    }
    if (unsent && s.round !== D.current) {
      // A new round came while this one holds answers not yet sent: never drop them silently.
      if (banner) return;
      banner = el("div", { class: "banner" }, el("span", {}, `Round ${s.round} is here. Your answers on this round are not sent yet.`),
        el("span", {}, el("button", { class: "btn primary", type: "button", onclick: async () => {
          if (!(await send())) return; // not sent: stay, with the answers
          sessionStorage.setItem("grill:arrived", String(s.round)); location.reload(); } }, "Send them, then go"),
        " ", el("button", { class: "btn", type: "button", onclick: () => {
          sessionStorage.setItem("grill:arrived", String(s.round)); location.reload(); } }, "Go without sending")));
      stage.prepend(banner);
      return;
    }
    if (s.round !== D.current) sessionStorage.setItem("grill:arrived", String(s.round));
    location.reload();
  };
  const es = new EventSource("/events");
  es.onmessage = check;
  document.addEventListener("visibilitychange", check);
}
const arrived = sessionStorage.getItem("grill:arrived");
if (arrived && Number(arrived) === D.round) {
  sessionStorage.removeItem("grill:arrived");
  scrollTo({ top: 0 });
  toast(`Round ${D.round} is here`);
}

// ---- Layout: on a wide screen, a side column with the round's questions, Claude's line, the
// lead and the key; the card fills the rest. On a phone the column stacks above the card.
if (!D.embed) {
  const rail = el("aside", { class: "rail" });
  const leads = [...main.querySelectorAll(":scope > .lead")];
  const box = el("div", { class: "stage" });
  box.append(...[...main.childNodes].filter((n) => n !== lead && !leads.includes(n))); // the key stays above the card
  if (qitems.length) rail.append(el("nav", { class: "qlist", "aria-label": "This round's questions" },
    el("h2", {}, `Round ${D.round}`), qitems));
  rail.append(lead, ...leads);
  main.append(rail, box, talk);
  main.classList.add("framed");
  stage = box;
  centreDot(); // moving the dock resets the row's scroll
  // The slip's controls are fixed to the screen on a wide one: they step aside once earlier rounds fill its top half.
  const earlierEl = document.querySelector(".earlier");
  if (earlierEl && "IntersectionObserver" in window) new IntersectionObserver(([e]) => document.body.classList.toggle("by-earlier", e.isIntersecting),
    { rootMargin: "0px 0px -50% 0px" }).observe(earlierEl);
}

// ---- Mermaid: drawn when its card shows (a hidden card has no size to lay out in) -------------
function drawDiagrams(scope) {
  drawing = drawing.then(() => drawNow(scope)).catch((err) => console.warn(err));
  return drawing;
}
async function drawNow(scope) {
  const todo = [...scope.querySelectorAll(".mermaid:not([data-processed]):not(.mermaid-failed)")]
    .filter((n) => n.offsetParent !== null || shot);
  if (!todo.length || !mermaidReady) return;
  const mermaidLib = await mermaidReady;
  for (const node of todo) {
    node.dataset.src ??= node.textContent;
    for (let attempt = 0; attempt < 2; attempt++) {
      try {
        node.removeAttribute("data-processed");
        node.textContent = node.dataset.src;
        await mermaidLib.run({ nodes: [node], suppressErrors: false });
        break;
      } catch (err) {
        if (attempt === 0) { await new Promise((r) => setTimeout(r, 400)); continue; }
        console.warn("diagram did not draw", err);
        node.classList.add("mermaid-failed");
        node.textContent = node.dataset.src;
        node.before(el("p", { class: "unsure" }, "This diagram did not draw. Its text is below; comment on it if it matters."));
      }
    }
  }
}
drawDiagrams(main);
