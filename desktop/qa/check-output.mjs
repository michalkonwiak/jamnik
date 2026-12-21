import assert from "node:assert/strict";
import { chromium } from "playwright";
import { build } from "vite";

const bundle = await build({
  logLevel: "error",
  build: { write: false, rolldownOptions: { input: "qa/output.html" } },
});
const files = new Map(bundle.output.map((file) => ["/" + file.fileName, file]));
const browser = await chromium.launch({ channel: "chrome" });

async function measure(region) {
  return region.evaluate(async (el) => {
    for (let i = 0; i < 5; i++) await new Promise(requestAnimationFrame);
    const rows = el.querySelectorAll("[data-index]");
    return {
      count: rows.length,
      top: el.scrollTop,
      bottom: el.scrollHeight - el.scrollTop - el.clientHeight,
      first: rows[0]?.innerText,
      last: rows[rows.length - 1]?.innerText,
      overflow: el.scrollWidth - el.clientWidth,
    };
  });
}

try {
  const page = await browser.newPage({ viewport: { width: 720, height: 520 } });
  await page.route("https://fixture.invalid/**", (route) => {
    const file = files.get(new URL(route.request().url()).pathname);
    if (!file) return route.abort();
    const contentType =
      file.type === "chunk"
        ? "text/javascript"
        : file.fileName.endsWith(".css")
          ? "text/css"
          : file.fileName.endsWith(".html")
            ? "text/html"
            : "application/octet-stream";
    return route.fulfill({ contentType, body: file.code ?? Buffer.from(file.source) });
  });
  await page.goto("https://fixture.invalid/qa/output.html");
  const stream = page.getByRole("region", { name: "Stream" });
  const start = await measure(stream);
  assert(start.count > 0 && start.count < 60);
  await stream.evaluate((el) => {
    el.scrollTop = 50000;
  });
  const middle = await measure(stream);
  assert.equal(middle.top, 50000);
  await page.evaluate(() => window.renderOutput("\nmore"));
  const next = await measure(stream);
  assert.equal(next.first, middle.first);
  assert.equal(next.top, middle.top);

  await stream.evaluate((el) => {
    el.scrollTop = el.scrollHeight;
  });
  assert.equal((await measure(stream)).last, "more");
  await page.evaluate(() => window.renderOutput("\nmore\nlast"));
  const end = await measure(stream);
  assert.equal(end.bottom, 0);
  assert.equal(end.last, "last");

  await page.setViewportSize({ width: 320, height: 480 });
  await page.getByRole("button", { name: /fixture/ }).click();
  const changes = page.getByRole("region", { name: /Changes/ });
  await changes.evaluate((el) => {
    el.scrollTop = el.scrollHeight;
  });
  const diff = await measure(changes);
  assert(diff.count > 0 && diff.count < 60);
  assert.equal(diff.bottom, 0);
  assert.equal(diff.overflow, 0);
  assert.match(diff.last, /9999 test/);

  await page
    .getByRole("button", { name: /Show all/ })
    .first()
    .click();
  assert((await stream.innerText()).includes("5000 test"));
  await page.getByRole("button", { name: /compact/ }).click();
  assert((await measure(stream)).count > 0);
  await page.locator("summary").click();
  const check = await measure(page.getByRole("region", { name: "Check output" }));
  assert(check.count > 0 && check.count < 60);
  console.log("10,000 rows: stable append, follow, wrapping, selection and disclosure passed.");
} finally {
  await browser.close();
}
