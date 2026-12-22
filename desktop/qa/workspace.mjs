import { chromium } from "playwright";
import { execFileSync, spawn } from "node:child_process";
import { readFileSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createInterface } from "node:readline";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import assert from "node:assert/strict";

// Four parts that share nothing, each with its own Core and browser: the shell around the work,
// a conversation, planning a task, and running one and publishing it. Without an argument all run at once.
const part = process.argv[2];
if (!part) {
  const codes = await Promise.all(
    ["shell", "talk", "plan", "run"].map(
      (name) =>
        new Promise((done) => spawn(process.execPath, [import.meta.filename, name], { stdio: "inherit" }).on("exit", done)),
    ),
  );
  process.exit(codes.some((code) => code !== 0) ? 1 : 0);
}

const home = mkdtempSync(join(tmpdir(), "jamnik-ui-"));
const repo = join(home, "shop");
const browser = await chromium.launch({ channel: "chrome" });
const page = await browser.newPage({ deviceScaleFactor: Number(process.env.SCALE ?? 1) });
page.setDefaultTimeout(12000);
const errors = [];
page.on("pageerror", (e) => {
  errors.push(e);
  console.error(e);
});
const button = (name) => page.getByRole("button", { name }).first();
const project = async (name) => {
  await button(/^Project: /).click();
  await page.locator(".popover:popover-open button").filter({ hasText: name }).click();
};
const radio = (name) => page.getByRole("radio", { name }).first();
const shot = async (name) => {
  await page.evaluate(() =>
    Promise.all(
      document
        .getAnimations()
        .filter((a) => a.effect.getTiming().iterations !== Infinity)
        .map((a) => a.finished.catch(() => {})),
    ),
  );
  const wider = () =>
    page.evaluate(() =>
      [...document.querySelectorAll("body,main,.document,.pane,.spine,aside,dialog[open],button,article")]
        .filter((el) => el.scrollWidth > el.clientWidth + 2 && el.clientWidth)
        .map((el) => el.tagName + " " + el.className),
    );
  let overflow = await wider();
  // A resize reaches the layout a few frames later.
  for (let i = 0; overflow.length && i < 10; i++) {
    await page.waitForTimeout(50);
    overflow = await wider();
  }
  assert.deepEqual(overflow, [], name);
  const saturated = await page.evaluate(() =>
    [
      ...document.querySelectorAll(
        "body, main, .wordmark, .pane, .spine, .modal, .popover, [data-row][aria-current]",
      ),
    ]
      .map((el) => getComputedStyle(el).backgroundColor)
      .filter((color) => {
        const pixel = document.createElement("canvas").getContext("2d");
        pixel.fillStyle = color;
        pixel.fillRect(0, 0, 1, 1);
        const channels = pixel.getImageData(0, 0, 1, 1).data.slice(0, 3);
        return Math.max(...channels) - Math.min(...channels) > 5;
      }),
  );
  assert.deepEqual(saturated, [], "Keep surfaces neutral: the signal color is for what is next");
  if (process.env.SHOTS) {
    // Springs run in script, so the page does not list them as animations.
    await page.waitForTimeout(280);
    await page.screenshot({ path: join(process.env.SHOTS, name + ".png") });
  }
  console.log(name);
};
const core = spawn(resolve("../.venv/bin/python"), ["desktop/qa/workspace.py", home, part], {
  cwd: resolve(".."),
  stdio: ["pipe", "pipe", "inherit"],
  env: {
    PATH: home + ":/usr/bin:/bin",
    HOME: home,
    JAMNIK_HOME: join(home, "state"),
    PYTHONPATH: ".",
    GIT_AUTHOR_NAME: "Fixture",
    GIT_COMMITTER_NAME: "Fixture",
    GIT_AUTHOR_EMAIL: "fixture@example.invalid",
    GIT_COMMITTER_EMAIL: "fixture@example.invalid",
  },
});
let sequence = 0;
const pending = new Map();
createInterface({ input: core.stdout }).on("line", (line) => {
  const message = JSON.parse(line);
  if (message.method === "run.event") {
    void page.evaluate((event) => window.notifyRun(event), message);
    return;
  }
  const task = pending.get(message.id);
  pending.delete(message.id);
  if (message.error) task.reject(new Error(message.error.message));
  else task.resolve(message.result);
});
try {
  await page.exposeFunction(
    "rpc",
    (method, params) =>
      new Promise((resolve, reject) => {
        const id = ++sequence;
        pending.set(id, { resolve, reject });
        core.stdin.write(JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n");
      }),
  );
  // The Tauri side of a terminal, played by a small script.
  const shells = new Map();
  await page.exposeFunction("shellOpen", (id, cwd) => {
    const shell = spawn(resolve("../.venv/bin/python"), ["qa/shell.py", cwd], { stdio: ["pipe", "pipe", "inherit"] });
    const waiting = [];
    shells.set(id, { shell, waiting });
    createInterface({ input: shell.stdout }).on("line", (line) => {
      if (line === "busy" || line === "idle") waiting.shift()(line === "busy");
      else void page.evaluate(([n, data]) => window.shells[n].output(data), [id, line]).catch(() => {});
    });
    shell.on("exit", () => void page.evaluate((n) => window.shells[n].ended(), id).catch(() => {}));
  });
  await page.exposeFunction("shellSend", (id, message) => {
    const { shell, waiting } = shells.get(id);
    const answer = message.busy ? new Promise((done) => waiting.push(done)) : null;
    if (shell.exitCode === null) shell.stdin.write(JSON.stringify(message) + "\n");
    return answer;
  });
  // The parts about plans start where every change has one.
  if (part !== "talk" && part !== "shell")
    await page.addInitScript(() => localStorage.setItem("jamnik.preferences.v1", JSON.stringify({ level: "spec" })));
  await page.addInitScript((root) => {
    window.__TAURI_EVENT_PLUGIN_INTERNALS__ = { unregisterListener() {} };
    window.__TAURI_INTERNALS__ = {
      metadata: { currentWindow: { label: "main" } },
      transformCallback: (handler) => handler,
      invoke: async (cmd, p) => {
        if (cmd === "plugin:event|listen" && p.event === "core://notification")
          window.notifyRun = (payload) => p.handler({ payload });
        if (cmd === "core_status")
          return {
            state: location.hash.slice(1) || "ready",
            command: "jamnik",
            tried: ["/usr/bin/jamnik"],
            reason: "Stopped",
          };
        if (cmd === "plugin:dialog|open") return root;
        if (cmd === "plugin:dialog|save") return root + "-usage.csv";
        if (cmd === "terminal_open") {
          const id = Object.keys((window.shells ??= {})).length + 1;
          let index = 0;
          window.shells[id] = {
            output: (data) =>
              p.output.id({ index: index++, message: Uint8Array.from(atob(data), (c) => c.charCodeAt(0)).buffer }),
            ended: () => p.ended.id({ index: 0, message: 0 }),
          };
          await window.shellOpen(id, p.cwd);
          return id;
        }
        if (cmd === "terminal_write") return window.shellSend(p.id, { data: p.data });
        if (cmd === "terminal_resize") return window.shellSend(p.id, { cols: p.cols, rows: p.rows });
        if (cmd === "terminal_busy") return window.shellSend(p.id, { busy: true });
        if (cmd === "terminal_close") return window.shellSend(p.id, { close: true });
        if (cmd === "core_call") return window.rpc(p.method, p.params);
      },
    };
  }, repo);
  await page.route("https://workspace.invalid/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    return route.fulfill({ path: join("dist", path === "/" ? "index.html" : path) });
  });
  await page.goto("https://workspace.invalid");
  await button("Open repository").waitFor();
  const settings = page.getByRole("dialog", { name: "Settings" });
  const field = page.getByLabel("Task request");
  if (part === "talk") {
    const asked = page.getByLabel("Follow-up");
    const offer = (name) => page.getByRole("option").filter({ hasText: name });
    const sent = () =>
      readFileSync(join(home, "calls.jsonl"), "utf8").trim().split("\n").map((l) => JSON.parse(l));
    await button("Open repository").click();
    await button("How much JAMNIK does: Enhance").click();
    await shot("levels");
    await page.locator(".popover:popover-open").getByRole("radio", { name: /^Direct/ }).click();
    await button("How much JAMNIK does: Direct").waitFor();
    // A file and a skill by a few letters, from the keyboard alone.
    await field.click();
    await field.pressSequentially("cap the discount in @cart");
    await offer("cart.py").first().waitFor();
    await shot("files");
    await field.press("Enter");
    assert.equal(await field.inputValue(), "cap the discount in src/shop/cart.py ");
    await field.pressSequentially("with $rel");
    await offer("release-notes").waitFor();
    await field.press("Tab");
    assert.match(await field.inputValue(), /with \$release-notes $/);
    await page.locator("input[type=file]").first().setInputFiles({
      name: "shot.png",
      mimeType: "image/png",
      buffer: readFileSync("src-tauri/icons/32x32.png"),
    });
    await page.getByRole("img", { name: "Picture 1" }).waitFor();
    await shot("message");
    await field.press("Meta+Enter");
    // It started without a plan, and says that nothing checked it.
    await page.getByText("Changed, not checked").first().waitFor();
    assert.equal(sent()[0].stdin, "cap the discount in src/shop/cart.py with $release-notes");
    assert.ok(sent()[0].argv.some((a) => a.startsWith("--image=")));
    await page.getByLabel("Changes to src/shop/cart.py").waitFor();
    await page.getByRole("button", { name: "Open src/shop/cart.py in your editor" }).waitFor();
    await shot("direct");
    // The user's own shell, in the copy the run works on and in the checkout.
    await button("Open a terminal here").click();
    const terminal = page.getByRole("region", { name: "Terminal" });
    const screen = terminal.locator(".xterm-rows:visible");
    const ready = () => page.waitForFunction(() => document.activeElement?.closest(".xterm"));
    await ready();
    await page.keyboard.type("basename $PWD; git show --stat --format= | cat\n");
    await screen.getByText("shop-1").first().waitFor();
    await screen.getByText("1 file changed").waitFor();
    await shot("terminal");
    await button("New terminal").click();
    await terminal.getByRole("tab", { name: "shop" }).waitFor();
    await screen.getByText("$").first().waitFor();
    await ready();
    await page.keyboard.type("basename $PWD; sleep 600\n");
    await screen.getByText(/^shop/).first().waitFor();
    await page.keyboard.press("Meta+j");
    await terminal.waitFor({ state: "hidden" });
    await page.keyboard.press("Meta+j");
    await page.waitForTimeout(300);
    await button("Close terminal shop").click();
    await page.getByText("A program is still running in it.").waitFor();
    await button("End it and close").click();
    await terminal.getByRole("tab", { name: "shop" }).waitFor({ state: "detached" });
    await ready();
    await page.keyboard.type("exit\n");
    await terminal.waitFor({ state: "detached" });
    await button("Run checks").click();
    await page.getByText("Inconclusive", { exact: true }).first().waitFor();
    assert.equal(sent().length, 1, "checks call no model");
    await shot("direct-refuted");
    // A question keeps the verdict; a fix gets a new one.
    await asked.fill("why?");
    await asked.press("Meta+Enter");
    await page.getByText("The percent was never checked.").waitFor();
    await button("Have it fixed").click();
    await page.getByText("Now the limit holds.").waitFor();
    await button("Run checks").click();
    await page.getByText("Verified", { exact: true }).first().waitFor();
    await page.getByText("Earlier in this conversation").click();
    await shot("conversation");
    await button("Take changes").click();
    await button("Apply to checkout").click();
    await page.getByText("Applied 1 file").waitFor();
    // Taken, and the talk goes on: a question first, then another change.
    await asked.fill("where is it now?");
    await button("Send").click(); // waits until taking the change is over
    await page.getByText("It is in").getByRole("button", { name: "src/shop/cart.py" }).waitFor();
    assert.match(sent().at(-1).stdin, /took your change/);
    await shot("goes-on");
    await page.setViewportSize({ width: 540, height: 420 });
    await shot("goes-on-compact");
    await page.setViewportSize({ width: 1280, height: 820 });
    await page.emulateMedia({ colorScheme: "dark" });
    await shot("goes-on-dark");
    // Discard and put back.
    await page.keyboard.press("Meta+2");
    await page.getByRole("button", { name: "src/shop/cart.py", exact: true }).click();
    await button("Discard…").click();
    await shot("discard");
    await page.getByRole("dialog").getByRole("button", { name: "Discard", exact: true }).click();
    await page.getByText("Discarded, kept").click();
    await button("Put back").click();
    await page.getByRole("button", { name: "src/shop/cart.py", exact: true }).waitFor();
  } else if (part === "shell") {
    await shot("welcome");
    await page.locator(".dog .tail-mid").first().click();
    await page.locator(".dog[data-hop]").waitFor();
    await page.locator(".dog[data-hop]").waitFor({ state: "detached" });
    await button("How it works").click();
    await page.getByRole("dialog", { name: "How JAMNIK works" }).waitFor();
    await shot("guide");
    await page.keyboard.press("Escape");
    await button("Settings").click();
    await settings.waitFor();
    await shot("settings");
    await settings.getByRole("button", { name: "Dark", exact: true }).click();
    await page.waitForSelector('html[data-theme="dark"]');
    await radio("Large").click();
    await page.getByRole("switch", { name: "Reduce motion" }).click();
    await settings.getByRole("button", { name: "Runs", exact: true }).click();
    await radio(/^3$/).click();
    await shot("settings-runs");
    await page.reload();
    await button("Open repository").waitFor();
    await page.keyboard.press("Meta+,");
    await settings.waitFor();
    assert.equal(await radio("Large").getAttribute("aria-checked"), "true");
    assert.equal(await page.locator("html").getAttribute("data-theme"), "dark");
    await page.setViewportSize({ width: 540, height: 420 });
    await shot("settings-compact");
    await page.getByRole("switch", { name: "Wrap long lines in output" }).click();
    await shot("settings-nowrap");
    await settings.getByRole("button", { name: "Light", exact: true }).click();
    await page.waitForSelector('html[data-theme="light"]');
    await button("Reset appearance").click();
    await settings.getByRole("button", { name: "Shortcuts" }).click();
    await shot("settings-keys");
    await settings.getByRole("button", { name: "Runs", exact: true }).click();
    assert.equal(await radio(/^3$/).getAttribute("aria-checked"), "true");
    await button("Reset run defaults").click();
    await page.keyboard.press("Escape");
    await page.setViewportSize({ width: 1280, height: 720 });
    await button("Commands").click();
    await page.getByRole("option", { name: "Dark" }).click();
    await page.waitForSelector('html[data-theme="dark"]');
    await button("Commands").click();
    await page.getByText("Match the system").click();
    await page.emulateMedia({ colorScheme: "dark" });
    await page.waitForSelector('html[data-theme="dark"]');
    await shot("welcome-dark");
    await page.emulateMedia({ colorScheme: "light" });
    for (const state of ["starting", "missing", "outdated", "stopped"]) {
      await page.evaluate((value) => (location.hash = value), state);
      await page.reload();
      await page.getByRole("heading", { level: 1 }).waitFor();
      if (state !== "starting") await button("Retry").waitFor();
      await shot("core-" + state);
    }
    await page.addInitScript(() =>
      Object.defineProperty(window, "localStorage", {
        get() {
          throw new Error("storage disabled");
        },
      }),
    );
    await page.reload();
    await button("Settings").click();
    await settings.getByRole("button", { name: "Dark", exact: true }).click();
    await page.waitForSelector('html[data-theme="dark"]');
    await page.getByText(/Could not save preferences/).waitFor();
    await shot("storage-unavailable");
  } else if (part === "plan") {
    await page.setViewportSize({ width: 1280, height: 720 });
    await button("Open repository").click();
    await field.fill("Reject discounts above 100% in cart.py. Keep existing APIs unchanged.");
    await page.getByText("Readiness", { exact: true }).waitFor();
    await page.getByText("Passed checks", { exact: false }).first().waitFor();
    await shot("compose");
    await button("Review repository permissions").click();
    await button("Trust repository").waitFor();
    await shot("permissions");
    await button("Commands").click();
    await page.getByRole("option", { name: /Settings/ }).click();
    const section = (name) => settings.getByRole("navigation").getByRole("button", { name });
    await section("System").click();
    await settings.getByText("Your data").waitFor();
    await shot("settings-system");
    await section("Models").click();
    await settings.getByText("Signed in with Fixture").waitFor();
    await shot("settings-models");
    const role = (name) => settings.getByRole("button", { name: new RegExp("^" + name + ":") });
    const picker = page.locator(".popover:popover-open");
    await role("Implementation").click();
    await picker.getByRole("radio", { name: "Claude Code" }).click();
    await picker.getByText(/Claude Code is not installed/).waitFor();
    await page.keyboard.press("Escape");
    await settings.getByText("Review", { exact: true }).waitFor();
    await button("Close Settings").click();
    await page.getByText(/Claude Code is not installed/).first().waitFor();
    assert.ok(await button("Start run").isDisabled());
    await button("Settings").click();
    await section("Models").click();
    await settings.getByRole("button", { name: "Reset" }).first().click();
    await role("Implementation").filter({ hasText: "Codex" }).waitFor();
    await button("Close Settings").click();
    const agentPicker = page.getByRole("button", { name: /^Agent for this task:/ });
    await agentPicker.click();
    await picker.getByRole("radio", { name: /Fixture Small/ }).click();
    await picker.getByRole("radio", { name: "high" }).click();
    await shot("model-picker");
    await picker.getByRole("button", { name: "shop" }).click();
    await agentPicker.filter({ hasText: "GPT Fixture Small · high" }).waitFor();
    await field.press("Meta+Enter");
    await radio("Agent prompt").waitFor();
    await shot("spec");
    await page.getByText("Plan ready", { exact: true }).first().scrollIntoViewIfNeeded();
    await shot("spec-detail");
    await radio("Agent prompt").click();
    await shot("prompt");
    await page.evaluate(() =>
      Object.defineProperty(navigator, "clipboard", {
        value: {
          writeText: async (text) => {
            window.copied = text;
          },
        },
      }),
    );
    await button("Copy prompt").click();
    await page.getByText("Copied", { exact: true }).waitFor();
    assert.match(await page.evaluate(() => window.copied), /Reject discounts/);
    await field.fill("Reject discounts above 100% in cart.py. Preserve the public API.");
    await page.getByText(/The request or the code/).waitFor();
    await button("Recompile").click();
    await page.getByText(/The request or the code/).waitFor({ state: "hidden" });
    await radio("Agent prompt").click();
    await button("Commands").click();
    await page.getByRole("dialog").getByRole("combobox").waitFor();
    await shot("palette");
    await page.getByRole("option", { name: "Dark" }).click();
    await page.waitForSelector('html[data-theme="dark"]');
    await page.locator(".document").evaluate((el) => (el.scrollTop = 0));
    await shot("new-task-dark");
    for (const [width, height] of [
      [540, 420],
      [849, 560],
      [850, 600],
      [1119, 650],
      [1120, 680],
      [1920, 1080],
    ]) {
      await page.setViewportSize({ width, height });
      await page.waitForFunction(
        (w) =>
          !!document.querySelector(".dock.navigation") === w >= 850 &&
          !!document.querySelector(".dock.inspector") === w >= 1120,
        width,
      );
      await shot("spec-" + width);
      if (width < 1120) {
        await button("Toggle the inspector").click();
        await page.locator("dialog[open]").waitFor();
        await shot("drawer-" + width);
        await page.keyboard.press("Escape");
      }
    }
    // Work stays as it was left: the plan, its open tab, and the request.
    await page.keyboard.press("Meta+4");
    await page.getByRole("heading", { name: "Usage", level: 1 }).waitFor();
    await page.keyboard.press("Meta+1");
    assert.equal(await radio("Agent prompt").getAttribute("aria-checked"), "true");
    assert.match(await field.inputValue(), /Preserve the public API/);
    const handle = page.getByRole("separator", { name: "Resize navigation" });
    const before = Number(await handle.getAttribute("aria-valuenow"));
    await handle.press("ArrowRight");
    assert.equal(Number(await handle.getAttribute("aria-valuenow")), before + 12);
    await button("Toggle navigation").click();
    await page.locator(".dock.navigation").waitFor({ state: "detached" });
    await button("Toggle navigation").click();
  } else {
    await page.setViewportSize({ width: 1280, height: 820 });
    await button("Open repository").click();
    await field.fill("Reject discounts above 100% in cart.py. Preserve the public API.");
    await field.press("Meta+Enter");
    await button("Trust repository").click();
    await page.getByRole("switch").click();
    await button("Start run").click();
    await page.getByLabel("Run phases").waitFor();
    await button("Retry with the same spec").waitFor();
    await shot("limit");
    await button("Retry with the same spec").click();
    await button("Cancel run").waitFor();
    // Wait in Node, not in the page: an exposed function returns a Promise there, which is always
    // truthy, so a page-side wait passed at once and on a slow machine the cancel landed before
    // the agent started.
    const calls = () => readFileSync(join(home, "calls.jsonl"), "utf8").trim().split("\n").length;
    for (const deadline = Date.now() + 12000; calls() < 2; ) {
      assert.ok(Date.now() < deadline, "the retried run's agent never started");
      await new Promise((done) => setTimeout(done, 50));
    }
    await page.locator('main .dog[data-mood="digging"]').waitFor();
    await shot("working");
    await button("Cancel run").click();
    await button(/Resume from/).waitFor();
    await shot("interrupted");
    await button(/Resume from/).click();
    // A run that ends out of sight says so, and leads back to itself.
    await page.keyboard.press("Meta+2");
    await button("Open run").waitFor();
    await shot("notice");
    await button("Open run").click();
    await button("Open run").waitFor({ state: "detached" });
    await button("Take changes").waitFor();
    await page.locator(".dog .bone").waitFor();
    await shot("run");
    await page.setViewportSize({ width: 540, height: 420 });
    await page.locator(".dock").first().waitFor({ state: "detached" });
    await shot("run-compact");
    await radio("Changes").click();
    await page.getByText("src/shop/cart.py", { exact: true }).first().waitFor();
    await shot("diff");
    await page.setViewportSize({ width: 1280, height: 820 });
    await page.getByText("Updated cart.py.").waitFor();
    await button("Take changes").click();
    await shot("confirm-take");
    await button("Apply to checkout").click();
    await page.getByText("Applied 1 file", { exact: true }).waitFor();
    await shot("taken");
    await button("Review and commit").click();
    await page.getByRole("heading", { name: "Changes", level: 1 }).waitFor();
    await page.getByRole("region", { name: "Changes to src/shop/cart.py" }).waitFor();
    await page.getByRole("button", { name: /^Branch: main/ }).click();
    await page.getByLabel("Find or create a branch").fill("discount-limit");
    await shot("branches");
    await button("Create").click();
    await page.getByRole("button", { name: /^Branch: discount-limit/ }).waitFor();
    await page.getByRole("button", { name: "src/shop/cart.py", exact: true }).click({ button: "right" });
    await page.getByRole("menuitem", { name: "Copy path" }).waitFor();
    await shot("context-menu");
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "src/shop/cart.py", exact: true }).click();
    await page.getByRole("region", { name: "Changes to src/shop/cart.py" }).waitFor();
    await shot("changes");
    await button("Stage src/shop/cart.py").click();
    await button("Suggest a message").click();
    await page.getByText("From run #2.").waitFor();
    await shot("commit");
    await button("Commit 1 file").click();
    await page.getByText(/^Committed /).waitFor();
    await button("Push 1 commit").click();
    await page.getByText("a new branch", { exact: false }).waitFor();
    await shot("push");
    await page.locator(".confirmation").getByRole("button", { name: "Push 1 commit" }).click();
    await page.getByText("up to date with origin/discount-limit").waitFor();
    await radio("History").click();
    await page.locator(".pane [data-row]:visible").filter({ hasText: "Reject discounts" }).first().click();
    await page.getByRole("region", { name: "Changes to src/shop/cart.py" }).waitFor();
    await shot("history");
    await page.setViewportSize({ width: 540, height: 420 });
    await shot("history-compact");
    await button("History").click();
    await shot("history-list-compact");
    await page.setViewportSize({ width: 1280, height: 820 });
    // From here the remote has a GitHub address and a scripted gh answers for it. Nothing pushes.
    const git = (...args) => execFileSync("git", args, { cwd: repo, encoding: "utf8" }).trim();
    git("remote", "set-url", "origin", "https://github.com/acme/shop.git");
    const gh = (change) => {
      const path = join(home, "gh.json");
      writeFileSync(path, JSON.stringify({ ...JSON.parse(readFileSync(path, "utf8")), ...change }));
    };
    await page.keyboard.press("Meta+3");
    await page.getByText("gh auth login --hostname github.com").waitFor();
    await shot("pulls-signed-out");
    gh({ signed_in: true, head: git("rev-parse", "HEAD") });
    await button("Check again").click();
    await page.getByRole("button", { name: /Cap discounts/ }).waitFor();
    await shot("pulls");
    await page.getByRole("button", { name: /Cap discounts/ }).click();
    await page.getByText("CI failed: ci / lint.").waitFor();
    await shot("pull");
    await page.getByLabel("Reply").fill("Negative values are rejected now.");
    await button("Post reply to GitHub").click();
    await button("Post reply to GitHub").waitFor({ state: "detached" });
    await radio("Changes").click();
    await page.getByText("percent = min(percent, 100)").waitFor();
    await radio("Evidence").click();
    await button("Review this pull request").click();
    await page.getByText("A negative percent raises the total.").waitFor();
    await shot("pull-review");
    await button("Add to comment").click();
    assert.match(await page.getByLabel("Comment", { exact: true }).inputValue(), /A negative percent/);
    await page.setViewportSize({ width: 540, height: 420 });
    await shot("pull-compact");
    await page.setViewportSize({ width: 1280, height: 820 });
    await button("Prepare a fix").click();
    await field.waitFor();
    assert.match(await field.inputValue(), /What about a negative percent/);
    await field.fill("");
    await page.keyboard.press("Meta+3");
    await button("New pull request").click();
    await page.getByText(/verification part comes from run #2/).waitFor();
    await page.getByLabel("Title").fill("Reject discounts above 100%");
    await shot("pull-new");
    await button("Create on GitHub").click();
    await page.getByRole("heading", { name: "Reject discounts above 100%" }).waitFor();
    await radio("Evidence").click();
    await page.getByText("run #2", { exact: true }).waitFor();
    await shot("pull-evidence");
    const published = readFileSync(join(home, "gh.jsonl"), "utf8")
      .trim()
      .split("\n")
      .map((line) => JSON.parse(line).argv)
      .filter((argv) => ["create", "comment"].includes(argv[1]) || argv.includes("POST"));
    assert.equal(published.length, 2, "only the reply and the pull request were published");
    await page.keyboard.press("Meta+4");
    await page.getByRole("heading", { name: "Usage", level: 1 }).waitFor();
    await page.getByText("1 of 2 runs taken").waitFor();
    await page.getByText("5-hour limit").waitFor();
    await page.getByRole("img", { name: /: \d/ }).last().focus();
    await shot("usage");
    await radio("All projects").click();
    await button("Export").click();
    await page.getByText(/^Saved /).waitFor();
    assert.match(readFileSync(repo + "-usage.csv", "utf8"), /implement,codex/);
    await page.setViewportSize({ width: 540, height: 420 });
    await shot("usage-compact");
    await page.setViewportSize({ width: 1280, height: 820 });

    // A question: no plan, no copy, no evidence; the answer is the page and the talk goes on.
    await page.keyboard.press("Meta+1");
    await page.keyboard.press("Meta+n");
    await field.fill("is the cart total right? if not what can i do");
    await button("Mode: Ask, picked from the text").waitFor();
    await page.getByText(/^Your files as they are now/).waitFor();
    await shot("ask");
    // Another version of the code: said before anything starts, and undone the same way.
    await button("Code: Your files").click();
    await page.getByRole("radio", { name: /^Last commit/ }).waitFor();
    await shot("code");
    await page.getByRole("radio", { name: /^Last commit/ }).click();
    await page.getByText(/^A copy of HEAD, at/).waitFor();
    await button("Code: Last commit").click();
    await page.getByRole("radio", { name: /^Your files/ }).click();
    await button("Mode: Ask, picked from the text").click();
    await shot("modes");
    await page.getByRole("radio", { name: /^Review/ }).click();
    await button("Mode: Review").click();
    await page.getByRole("radio", { name: /^Auto/ }).first().click();
    await field.press("Meta+Enter");
    await page.getByRole("heading", { name: "What goes wrong" }).waitFor();
    await page.getByRole("cell", { name: "rejected" }).waitFor();
    assert.equal(await button("Take changes").count(), 0);
    assert.equal(await page.getByLabel("Run phases").count(), 0);
    assert.equal(git("branch", "--list", "jamnik/*").includes("run-3"), false);
    await page.getByText("It is not your plan's limit", { exact: false }).waitFor();
    await page.getByText("What the agent did").click();
    await page.getByText("failed, about", { exact: false }).waitFor();
    await shot("answer");
    await page.getByLabel("Follow-up").fill("Can it go negative?");
    await page.getByLabel("Kind of reply").selectOption("investigate");
    await page.getByLabel("Follow-up").press("Meta+Enter");
    await page.locator('main .dog[data-mood="sniffing"]').waitFor();
    await page.getByText("Looking at how the subtotal is built.").waitFor();
    await shot("answering");
    await page.getByText("never checks the sign", { exact: false }).waitFor();
    await shot("follow-up");
    await page.setViewportSize({ width: 540, height: 420 });
    await shot("answer-compact");
    await page.setViewportSize({ width: 1280, height: 820 });
    await button("Make these changes").click();
    await button("Mode: Implement").waitFor();
    assert.match(await field.inputValue(), /Make the changes this answer recommends/);
    await page.getByText(/^Goes on from run #/).waitFor();
    await shot("builds-on");
    // A change that turns out to need none: the reply, and nothing to take.
    await field.fill("Reject a negative percent.");
    await field.press("Meta+Enter");
    await page.getByText("Why this figure").click();
    await page.getByLabel("Run budget, in tokens processed").fill("80");
    await page.getByLabel("Largest conversation, in tokens").fill("150k");
    await page.keyboard.press("Enter");
    await page.getByText("Codex summarizes its own conversation", { exact: false }).waitFor();
    await page.getByLabel("Run budget, in tokens processed").fill("");
    await shot("limits");
    await button("Start run").click();
    await page.getByText("so I changed nothing", { exact: false }).waitFor();
    assert.equal(await button("Take changes").count(), 0);
    await page.getByText("Went on from its conversation.").waitFor();
    await shot("no-change");
    // The checks alone: no agent.
    await page.keyboard.press("Meta+n");
    await field.fill("run the tests");
    await button("Run checks").click();
    await page.getByText(/^Checks (pass|fail)$/).first().waitFor();
    await page.getByText("No model was called", { exact: false }).waitFor();
    await shot("checks");
    // A run stopped by its own budget says so, and goes on from the same session.
    await page.keyboard.press("Meta+n");
    await field.fill("Cap the discount in cart.py.");
    await field.press("Meta+Enter");
    await button("Start run").click();
    await page.getByText("Stopped at this run's budget").waitFor();
    assert.equal(await button("Take changes").count(), 0);
    await shot("over-budget");
    await page.getByLabel("Tokens it may add").fill("lots");
    await page.getByText("A number of tokens, such as 800k", { exact: false }).waitFor();
    await page.getByLabel("Tokens it may add").fill("900k");
    await button("Continue").click();
    await page.getByText("Capped the discount.").waitFor();
    await button("Take changes").waitFor();
    await button("Drop run").click();
    await button("Delete worktree").click();
    await page.getByText("Dropped", { exact: true }).first().waitFor();

    // Project: memory, permissions, setup.
    await page.keyboard.press("Meta+5");
    await page.getByText("No facts yet.", { exact: false }).waitFor();
    await button("Add a fact").click();
    await page.getByLabel("Fact", { exact: true }).fill("Prices are stored in cents.");
    await page.getByLabel("File it rests on, optional").fill("nope.py");
    await button("Save fact").click();
    await page.getByText(/nope.py is not a readable file/).waitFor();
    await page.getByLabel("File it rests on, optional").fill("src/shop/cart.py");
    await shot("memory-add");
    await button("Save fact").click();
    await button(/^Forget: Prices/).waitFor();
    const cart = join(repo, "src/shop/cart.py");
    const source = readFileSync(cart, "utf8");
    writeFileSync(cart, source + "\n# later\n");
    await page.keyboard.press("Meta+2");
    await page.keyboard.press("Meta+5");
    await button(/^Still true/).waitFor();
    await page.getByText(/Recent changes/).click();
    await shot("memory");
    await button(/^Still true/).click();
    await button(/^Still true/).waitFor({ state: "detached" });
    writeFileSync(cart, source);
    await button(/^Forget: Prices/).click();
    await button("Undo: Forgotten").click();
    await button("Undo: Undone").waitFor();
    await radio("Tools").click();
    const own = page.getByRole("switch", { name: /my MCP servers/ });
    await own.click();
    await page.getByText("New runs here use your own tools").waitFor();
    await shot("project-tools");
    await page.keyboard.press("Meta+n");
    await page.getByText("This run gets your MCP servers").waitFor();
    await shot("own-tools");
    await page.keyboard.press("Meta+5");
    await own.click();
    await radio("Permissions").click();
    await button("Revoke trust").waitFor();
    await shot("project-permissions");
    await radio("Setup").click();
    await button("Check again").waitFor();
    await page.locator("main .arrive:visible").getByText(/Passed checks/).waitFor();
    await shot("project-setup");

    // A second project: its list is empty, and search still finds the first one's runs.
    await page.evaluate((path) => window.rpc("projects.add", { repo: path }), join(home, "notes"));
    await page.reload();
    await project("notes");
    await page.getByText("No runs yet.", { exact: false }).waitFor();
    await page.keyboard.press("Meta+k");
    await page.getByRole("dialog").getByRole("combobox").fill("discounts above");
    await page.getByRole("option").filter({ hasText: "shop" }).first().waitFor();
    await shot("search");
    await page.getByRole("option").filter({ hasText: "#2" }).click();
    await page.getByLabel("Run phases").waitFor();
    await button("Project: shop").waitFor();
    await project("notes");
    await page.keyboard.press("Meta+5");
    await button("Remove from list").click();
    await shot("project-remove");
    await page.getByRole("dialog").getByRole("button", { name: "Remove", exact: true }).click();
    await button("Project: shop").waitFor();
    await page.keyboard.press("Meta+4");
    await page.locator("main table").getByRole("button", { name: /Reject discounts/ }).first().click();
    await page.getByLabel("Run phases").waitFor();
    await page.locator("nav[aria-label=Runs] button").filter({ hasText: "#1" }).click();
    await button("Drop run").click();
    await shot("confirm-drop");
    await page.keyboard.press("Escape");
    await button("Drop run").click();
    await button("Delete worktree").click();
    await page.getByText("Dropped", { exact: true }).first().waitFor();
    await shot("dropped");
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.setViewportSize({ width: 540, height: 420 });
    await page.locator(".dock").first().waitFor({ state: "detached" });
    await button("Toggle navigation").click();
    await page.locator("dialog[open]").waitFor();
    await shot("navigation");
    await button("New task").click();
    await field.waitFor();
    await shot("compact");
    await button("Use an example").click();
    assert.match(await field.inputValue(), /100%/);
    await field.press("Meta+Enter");
    await page.getByText("Plan ready", { exact: true }).first().waitFor();
    await button("Run settings").click();
    await page.getByRole("dialog").getByText("Start run").waitFor();
    await shot("compact-start");
    await page.keyboard.press("Escape");
    const savedText = await field.inputValue();
    await button("Toggle navigation").click();
    await page.locator("nav[aria-label=Runs] button").filter({ hasText: "#2" }).click();
    await page.getByLabel("Run phases").waitFor();
    await page.keyboard.press("Meta+n");
    assert.equal(await field.inputValue(), savedText);
  }
  assert.deepEqual(errors, []);
} catch (e) {
  if (process.env.SHOTS) await page.screenshot({ path: join(process.env.SHOTS, `failure-${part}.png`) });
  throw e;
} finally {
  core.stdin.end();
  await browser.close();
  rmSync(home, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 }); // Core may still be writing
}
