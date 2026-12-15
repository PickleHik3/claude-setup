// End-to-end check of the grill board in a real browser (Playwright, installed globally).
//   node grill-board/e2e.mjs <board url> <scratch project folder> <shots dir>
// Each run makes a fresh session folder, <project>/.grill/e2e-<time>/, and goes the way the skill
// does: next.html, published by `grill wait --say`. Round 1 is skills/grilling/round-sample.html,
// answered by keyboard with a comment on a mockup part, then sent. Round 2 asks Q7 again: it must
// arrive by itself, under its own line from Claude, with nothing carried over, and round 1 must
// still open below it. A chat message mid-round must wake `grill wait` without closing the round.
// Last, the board must refuse what it should: a folder outside .grill, a dot-path, a foreign Host.
import { execFileSync, spawn } from "node:child_process";
import { createRequire } from "node:module";
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";

const globalRoot = execFileSync("npm", ["root", "-g"]).toString().trim();
const { chromium } = createRequire(import.meta.url)(path.join(globalRoot, "playwright"));
const [board, project, shots] = process.argv.slice(2);
const folder = path.join(project, ".grill", `e2e-${Date.now()}`);
mkdirSync(folder, { recursive: true });
const here = path.dirname(new URL(import.meta.url).pathname);
const grill = path.join(here, "..", "bin", "grill");
const env = { ...process.env, GRILL_URL: board };
const ok = (cond, what) => { if (!cond) { console.error(`FAIL: ${what}`); process.exitCode = 1; } else console.log(`ok: ${what}`); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// `grill wait` in the background, the way the agent runs it: resolves to what it printed.
const waits = []; // ended at the close: a wait still listening for answers would keep this script alive
const wait = (...args) => {
  const p = spawn(grill, ["wait", folder, ...args], { env });
  waits.push(p);
  let out = "";
  p.stdout.on("data", (d) => (out += d));
  p.stderr.on("data", (d) => (out += d));
  return new Promise((r) => p.on("exit", () => r(out)));
};

const opened = execFileSync(grill, ["open", folder, "--title", "Reading list app"], { env }).toString();
const sid = /\/s\/([0-9a-f]+)\//.exec(opened)[1];
copyFileSync(path.join(here, "..", "skills", "grilling", "round-sample.html"), path.join(folder, "next.html"));
const round1 = wait("--say", "Round 1: where the list lives");
await sleep(1500);
ok(readFileSync(path.join(folder, "round-1.html"), "utf8").includes('data-q="Q3"'), "wait published next.html as round 1");

const browser = await chromium.launch();
for (const [name, viewport] of [["phone", { width: 412, height: 900 }], ["desktop", { width: 1280, height: 1000 }]]) {
  const page = await browser.newPage({ viewport });
  await page.goto(`${board}/s/${sid}/`);
  await page.getByRole("button", { name: "Got it" }).click();
  ok(await page.locator("form.decision:visible").count() === 1, `${name}: one question at a time`);
  ok((await page.locator(".agent-line:visible, .topbar .said:visible").first().textContent()).includes("Round 1: where the list lives"), `${name}: round 1's line from Claude shows`);

  if (name === "phone") { // Enlarge, then Next in the dock: the enlarged picture closes and the page scrolls again.
    await page.locator("form.decision.showing .zoom").click();
    await page.locator(".dock .btn.next").click();
    ok(!(await page.evaluate(() => document.body.classList.contains("zooming") || !!document.querySelector(".visual.zoomed"))),
      "phone: Next while a picture is enlarged closes it");
    await page.locator(".dock").getByRole("button", { name: "Back" }).click();
  }
  // Q3: key 1, and a note.
  await page.keyboard.press("1");
  await page.locator("form.decision:visible .note").fill("keep it boring");
  await page.locator("form.decision:visible .note").blur();
  await page.keyboard.press("Enter");
  // Q4: comment on the search field in the phone mockup, then pick 2.
  await page.getByRole("button", { name: /Comment/ }).click();
  await page.locator("#r1-search").click();
  await page.locator(".c-pop textarea").fill("search should sit at the bottom");
  await page.locator(".c-pop").getByRole("button", { name: "Add" }).click();
  await page.locator(".c-hint").getByRole("button", { name: "Done" }).click();
  await page.keyboard.press("2");
  if (name === "desktop") await page.screenshot({ path: path.join(shots, `e2e-${name}-q4.png`) });
  await page.keyboard.press("Enter");
  // Q5: 1. Q6: tap the prototype (picks nothing), then 1. Q7: leave open.
  await page.keyboard.press("1");
  await page.keyboard.press("Enter");
  await page.locator("#r1-row").click();
  ok((await page.locator("#r1-row").textContent()).startsWith("✓"), `${name}: the Try it prototype answers taps`);
  await page.keyboard.press("1");
  await page.keyboard.press("ArrowRight"); // Enter would press the prototype's focused button
  await page.keyboard.press("Enter");
  ok(await page.locator("#review").isVisible(), `${name}: review after the last question`);
  ok((await page.locator("#review h2").textContent()).includes("4 of 5"), `${name}: review counts 4 of 5`);
  await page.screenshot({ path: path.join(shots, `e2e-${name}-review.png`), fullPage: name === "phone" });

  if (name === "phone") { await page.close(); continue; } // the send is checked once, on desktop

  await page.getByRole("button", { name: "Send round 1" }).click();
  await page.locator(".done .check").waitFor();
  await page.screenshot({ path: path.join(shots, `e2e-${name}-done.png`) });
  const out = await round1;
  console.log(out);
  ok(out.includes("Q3 Storage: One SQLite file, synced. Note: keep it boring. Assumptions as set: items_per_day=20"), "wait prints Q3 with note and assumption");
  ok(out.includes("Q4 List screen: Cards with covers"), "wait prints Q4");
  ok(/Comment on 'Search field'.*search should sit at the bottom/.test(out), "wait prints the comment with its part");
  ok(out.includes("Not answered: Q7"), "wait names the skipped question");

  // Round 2 asks Q7 again. It arrives by itself, at its start, under its own line, empty.
  const q7 = readFileSync(path.join(folder, "round-1.html"), "utf8").split("<!-- A DECISION with no visual")[1].split("<!-- THE SPEC")[0];
  writeFileSync(path.join(folder, "next.html"), "<!-- A DECISION with no visual" + q7);
  const round2 = wait("--say", "Round 2: the name");
  await page.waitForFunction(() => JSON.parse(document.getElementById("grill-data").textContent).round === 2, null, { timeout: 8000 });
  await page.locator(".agent-line:visible, .topbar .said:visible").first().waitFor({ timeout: 5000 });
  ok((await page.locator(".agent-line:visible, .topbar .said:visible").first().textContent()).includes("Round 2: the name"), "round 2: its own line from Claude");
  ok(await page.locator("form.decision[data-q=Q7] .note").inputValue() === "", "round 2: Q7's note starts empty");
  ok(await page.locator("form.decision[data-q=Q7] input:checked").count() === 0, "round 2: no Q7 option starts picked");
  ok(await page.evaluate(() => scrollY) < 50, "round 2: the page starts at the top");

  // A chat message mid-round wakes the agent, and the round stays the user's.
  await page.keyboard.press("1"); // half-answer the round first
  await page.getByRole("button", { name: "Message Claude" }).click(); // the conversation: a drawer below 1400px
  await page.locator(".talk .composer textarea").fill("one more thing: dark mode");
  await page.locator(".talk .composer").getByRole("button", { name: "Send" }).click();
  const chatOut = await round2;
  ok(chatOut.includes("Message: one more thing: dark mode"), "a chat message wakes grill wait");
  await page.waitForTimeout(600);
  ok((await page.locator(".talk .t-msg.me").last().innerText()).includes("dark mode"), "the message shows in the conversation");
  await page.keyboard.press("Escape"); // close the drawer before using the page behind it
  const state = await (await fetch(`${board}/api/s/${sid}/state`)).json();
  ok(state.turn === "you", "after a chat message the round is still the user's");

  await page.locator(".earlier summary").first().click();
  await page.waitForTimeout(800);
  const frame = page.frameLocator(".earlier iframe");
  ok((await frame.locator(".answers-was").textContent()).includes("keep it boring"), "round 1 still opens, with what was sent");
  await page.screenshot({ path: path.join(shots, `e2e-${name}-round2.png`), fullPage: true });
  await page.close();
}

// The spec round: one button confirms the spec and starts the work, with no review step.
{
  const specFolder = path.join(project, ".grill", `e2e-spec-${Date.now()}`);
  mkdirSync(specFolder, { recursive: true });
  const specSid = /\/s\/([0-9a-f]+)\//.exec(execFileSync(grill, ["open", specFolder, "--title", "Spec check"], { env }).toString())[1];
  const sample = readFileSync(path.join(here, "..", "skills", "grilling", "round-sample.html"), "utf8");
  writeFileSync(path.join(specFolder, "next.html"), sample.slice(sample.lastIndexOf("<template>") + "<template>".length, sample.lastIndexOf("</template>")));
  const specWait = spawn(grill, ["wait", specFolder, "--say", "The spec"], { env });
  waits.push(specWait);
  let specOut = "";
  specWait.stdout.on("data", (d) => (specOut += d));
  const specDone = new Promise((r) => specWait.on("exit", r));
  await sleep(1500);
  const page = await browser.newPage({ viewport: { width: 1280, height: 1000 } });
  await page.goto(`${board}/s/${specSid}/`);
  await page.getByRole("button", { name: "Got it" }).click().catch(() => {});
  const btn = page.locator("form.decision[data-q=Confirm] .btn.build");
  ok(await btn.isVisible() && (await btn.textContent()) === "Confirm and start building", "spec: the confirm card shows the build button");
  ok(await page.locator("form.decision[data-q=Confirm] .options label:visible").count() === 2, "spec: the build option itself is hidden");
  await page.getByRole("button", { name: /Comment/ }).click();
  await btn.click();
  await page.waitForTimeout(800);
  ok((await (await fetch(`${board}/api/s/${specSid}/state`)).json()).turn === "you", "spec: in comment mode the build button does not send");
  await page.keyboard.press("Escape");
  await page.locator(".c-hint").getByRole("button", { name: "Done" }).click().catch(() => {});
  await page.keyboard.press("1");
  ok(await page.locator("form.decision[data-q=Confirm] input:checked").getAttribute("value") === "Yes, but don't build yet", "spec: key 1 picks the first visible option");
  await page.screenshot({ path: path.join(shots, "e2e-spec-confirm.png") });
  await btn.click();
  await page.locator(".done .check").waitFor();
  ok((await page.locator(".done h2").textContent()) === "Spec confirmed", "spec: the done card says the spec is confirmed");
  await page.screenshot({ path: path.join(shots, "e2e-spec-done.png") });
  await specDone;
  console.log(specOut);
  ok(specOut.includes("Confirm Spec: Yes, build it") && specOut.includes("go-ahead to build"), "spec: wait prints the build go-ahead");
  ok(!specOut.includes("don't build yet"), "spec: the build button sends only the build option");
  await page.close();
}
// An earlier round, in its frame at phone width: the picture stacks above the slip, never squeezed out.
{
  const page = await browser.newPage({ viewport: { width: 392, height: 800 } });
  await page.goto(`${board}/s/${sid}/?r=1&embed=1`);
  await page.waitForTimeout(800);
  const w = await page.locator("form.decision[data-q=Q3] .visual").evaluate((n) => n.getBoundingClientRect().width);
  ok(w > 392 / 2, `an earlier round at phone width keeps its picture (${Math.round(w)}px wide)`);
  await page.close();
}
await browser.close();

// What the board must refuse.
const post = (p, body, headers = {}) => fetch(board + p, { method: "POST", headers: { "Content-Type": "application/json", ...headers }, body: JSON.stringify(body) });
ok((await post("/api/open", { dir: os.homedir() })).status === 400, "refuses a folder that is not .grill/<topic>");
ok((await fetch(`${board}/s/${sid}/.cursor`)).status === 404, "never serves a dot-path");
ok((await post(`/api/s/${sid}/send`, { chat: "x" }, { Origin: "https://evil.example" })).status === 403, "refuses a post from a foreign origin");
const { request } = await import("node:http");
const u = new URL(board);
const rebound = await new Promise((resolve) => {
  request({ host: u.hostname, port: u.port, path: "/api/sessions", headers: { Host: "evil.example" } }, (res) => resolve(res.statusCode)).end();
});
ok(rebound === 421, "refuses a request for another host name");
ok((await fetch(`${board}/s/${sid}/?r=abc`)).status === 400, "a bad number is a 400");
ok((await post(`/api/s/${sid}/send`, { round: 1, final: true, answers: [], skipped: [] })).status === 409, "refuses a round sent a second time");
ok((await post(`/api/s/${sid}/send`, { round: 99, final: true, answers: [], skipped: [] })).status === 409, "refuses answers to a round not published");

// grill snap: a picture of part of another page, served beside the rounds.
const page = path.join(project, "snap-source.html");
writeFileSync(page, '<!DOCTYPE html><body style="margin:0"><p>not this</p><div id="part" style="width:120px;height:60px;background:#1f6f5c"></div></body>');
const snapped = execFileSync(grill, ["snap", folder, page, "--part", "#part", "--as", "Widget sizes"], { env }).toString();
ok(snapped.includes('<img src="widget-sizes.png" width="120"'), "snap prints the <img> to paste, at the part's own width");
const served = await fetch(`${board}/s/${sid}/widget-sizes.png`);
const png = Buffer.from(await served.arrayBuffer());
ok(served.headers.get("content-type") === "image/png" && png.readUInt32BE(16) === 240 && png.readUInt32BE(20) === 120,
  "the board serves the snap, only the part, at twice its size");
const refused = (...args) => { try { execFileSync(grill, ["snap", folder, ...args], { env, stdio: "pipe" }); return null; } catch (e) { return { code: e.status, err: String(e.stderr) }; } };
const missed = refused(page, "--part", "#nothing", "--as", "x");
ok(missed?.code === 3 && missed.err.includes("#nothing"), "snap fails, naming the part, when nothing matches");
ok(refused(page, "--part", "#part", "--as", "!!!")?.err.includes("--as needs a name"), "snap refuses a name with nothing usable");
ok(refused(path.join(project, "no-such.html"), "--part", "#part", "--as", "y")?.err.includes("no such page or file"), "snap refuses a missing file");
const left = waits.filter((p) => p.exitCode === null && p.signalCode === null).length;
if (left) console.log(`(ended ${left} grill wait still listening)`);
for (const p of waits) if (p.exitCode === null) p.kill();
process.exit();
