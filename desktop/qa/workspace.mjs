import { chromium } from "playwright";
import { spawn } from "node:child_process";
import { readFileSync, mkdtempSync, rmSync } from "node:fs";
import { createInterface } from "node:readline";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import assert from "node:assert/strict";

const home = mkdtempSync(join(tmpdir(), "jamnik-ui-"));
const repo = join(home, "shop");
const browser = await chromium.launch({ channel: "chrome" });
const page = await browser.newPage();
page.setDefaultTimeout(12000);
const errors = [];
page.on("pageerror", (e) => {
  errors.push(e);
  console.error(e);
});
const button = (name) => page.getByRole("button", { name }).first();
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
  const overflow = await page.evaluate(() =>
    [...document.querySelectorAll("body,main,.document,aside,dialog[open],.toolbar,button,article")]
      .filter((el) => el.scrollWidth > el.clientWidth + 2 && el.clientWidth)
      .map((el) => el.tagName + " " + el.className),
  );
  assert.deepEqual(overflow, [], name);
  const saturated = await page.evaluate(() =>
    [
      ...document.querySelectorAll(
        "main, .sygnet, .wordmark, .primary, .toolbar, aside, .editor, [aria-current=page]",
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
  assert.deepEqual(saturated, [], "Keep brand and workspace surfaces neutral");
  if (process.env.SHOTS) await page.screenshot({ path: join(process.env.SHOTS, name + ".png") });
  console.log(name);
};
const core = spawn(resolve("../.venv/bin/python"), ["desktop/qa/workspace.py", home], {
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
  await shot("welcome");
  await page.emulateMedia({ colorScheme: "dark" });
  await page.waitForSelector('html[data-theme="dark"]');
  await shot("welcome-dark");
  await page.emulateMedia({ colorScheme: "light" });
  await button("Open repository").click();
  const field = page.getByLabel("Task request");
  await field.fill("Reject discounts above 100% in cart.py. Keep existing APIs unchanged.");
  await page.getByText("Readiness", { exact: true }).waitFor();
  await shot("compose");
  await field.press("Meta+Enter");
  await radio("Agent prompt").waitFor();
  await shot("spec");
  await page.getByText("ready to run", { exact: true }).first().scrollIntoViewIfNeeded();
  await shot("spec-detail");
  await radio("Agent prompt").click();
  await shot("prompt");
  await field.fill("Reject discounts above 100% in cart.py. Preserve the public API.");
  await page.getByText(/The request changed since/).waitFor();
  await button("Recompile").click();
  await page.getByText(/The request changed since/).waitFor({ state: "hidden" });
  await radio("Agent prompt").click();
  await button("Commands").click();
  await page.getByRole("combobox").waitFor();
  await shot("palette");
  await page.getByText(/^Dark/).click();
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
  const handle = page.getByRole("separator", { name: "Resize navigation" });
  const before = Number(await handle.getAttribute("aria-valuenow"));
  await handle.press("ArrowRight");
  assert.equal(Number(await handle.getAttribute("aria-valuenow")), before + 12);
  await button("Toggle navigation").click();
  await page.locator(".dock.navigation").waitFor({ state: "detached" });
  await button("Toggle navigation").click();
  await button("Trust repository").click();
  await page.getByRole("switch").click();
  await button("Start run").click();
  await page.getByLabel("Run phases").waitFor();
  await button("Retry with the same spec").waitFor();
  await shot("limit");
  await button("Retry with the same spec").click();
  await button("Cancel run").waitFor();
  await page.exposeFunction(
    "agentStarted",
    () => readFileSync(join(home, "calls.jsonl"), "utf8").trim().split("\n").length >= 2,
  );
  await page.waitForFunction(() => window.agentStarted());
  await button("Cancel run").click();
  await button(/Resume from/).waitFor();
  await shot("interrupted");
  await button(/Resume from/).click();
  await page.getByText("Verified", { exact: true }).first().waitFor();
  await shot("run");
  await page.setViewportSize({ width: 540, height: 420 });
  await page.locator(".dock").first().waitFor({ state: "detached" });
  await shot("run-compact");
  await radio("Changes").click();
  await page.getByText("src/shop/cart.py", { exact: true }).first().waitFor();
  await shot("diff");
  await radio("Changes").press("ArrowRight");
  await page.setViewportSize({ width: 1280, height: 820 });
  await page.getByText("Updated cart.py.").waitFor();
  await shot("agent");
  await button("Take changes").click();
  await page.getByText("Applied 1 file", { exact: true }).waitFor();
  await shot("taken");
  await page.locator("nav[aria-label=Workspace] button").filter({ hasText: "#1" }).click();
  await button("Drop run").click();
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
  await page.getByText("Example task", { exact: true }).click();
  await button("Use example").click();
  assert.match(await field.inputValue(), /100%/);
  for (const state of ["starting", "missing", "outdated", "stopped"]) {
    await page.evaluate((value) => (location.hash = value), state);
    await page.reload();
    await page.getByRole("heading", { level: 1 }).waitFor();
    if (state !== "starting") await button("Retry").waitFor();
    await shot("core-" + state);
  }
  assert.deepEqual(errors, []);
} finally {
  core.stdin.end();
  await browser.close();
  rmSync(home, { recursive: true, force: true });
}
