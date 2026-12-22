// End-to-end test of the real app in Chromium: create a project, import a clip, check the
// exact-frame preview, run the AI assistant, edit on the timeline, undo, and export an MP4.
//
//   [STUDIO_PASSWORD=…] node e2e/editor.e2e.mjs [baseUrl] [mediaFile] [screenshotDir]
//
// Needs the backend running with the built frontend (./run.sh) and Playwright installed.
import { createRequire } from "node:module";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

// CommonJS require so a globally installed Playwright (NODE_PATH) is found too
const { chromium } = createRequire(import.meta.url)("playwright");

const base = process.argv[2] || "http://127.0.0.1:8000";
const media = path.resolve(process.argv[3] || "../backend/tests/media/talk.mp4");
const shots = process.argv[4] || "e2e-shots";
fs.mkdirSync(shots, { recursive: true });

const step = (m) => console.log(`• ${m}`);
const browser = await chromium.launch();
// Set STUDIO_USER / STUDIO_PASSWORD when testing a password-protected deployment.
const httpCredentials = process.env.STUDIO_PASSWORD
  ? { username: process.env.STUDIO_USER || "studio", password: process.env.STUDIO_PASSWORD } : undefined;
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, httpCredentials });
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
page.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errors.push(m.text()));

try {
  step("dashboard → create project");
  await page.goto(base);
  await page.getByTestId("new-name").fill("E2E reel");
  await page.getByTestId("create").click();
  await page.waitForURL(/#\/p\//);

  step("import media (first video goes onto the timeline automatically)");
  await page.getByTestId("tab-media").click();
  await page.getByTestId("file-input").setInputFiles(media);
  await page.getByTestId("main-clip").first().waitFor({ timeout: 90_000 });
  await page.getByTestId("exact-frame").waitFor({ timeout: 60_000 });
  await page.screenshot({ path: `${shots}/1-imported.png` });

  step("playback advances the clock");
  await page.getByTestId("play").click();
  await page.waitForTimeout(1200);
  await page.getByTestId("play").click();
  const tc = await page.getByTestId("timecode").textContent();
  assert.ok(!tc.startsWith("0:00.00"), `timecode did not advance: ${tc}`);

  step("split with keyboard, then undo");
  await page.getByTestId("stage").click({ position: { x: 5, y: 5 } }).catch(() => {});
  const before = await page.getByTestId("main-clip").count();
  await page.keyboard.press("s");
  await page.waitForTimeout(200);
  assert.equal(await page.getByTestId("main-clip").count(), before + 1, "split should add a clip");
  await page.keyboard.press("Control+z");
  await page.waitForTimeout(200);
  assert.equal(await page.getByTestId("main-clip").count(), before, "undo should restore");

  step("AI assistant: professional Instagram Reel");
  await page.getByTestId("tab-ai").click();
  await page.getByTestId("ai-input").fill("Create a professional Instagram Reel with animated captions");
  await page.keyboard.press("Enter");
  await page.locator(".done").first().waitFor({ timeout: 240_000 });
  const clips = await page.getByTestId("main-clip").count();
  assert.ok(clips > 1, `pauses should be cut into several clips, got ${clips}`);
  await page.getByTestId("tab-captions").click();
  const words = await page.locator("[data-testid=transcript] .tw").count();
  assert.ok(words > 5, `captions expected, got ${words} words`);
  await page.getByTestId("save-state").filter({ hasText: "Saved" }).waitFor({ timeout: 10_000 });
  await page.keyboard.press("Home");
  await page.keyboard.press("Shift+ArrowRight");
  await page.keyboard.press("Shift+ArrowRight");
  await page.getByTestId("exact-frame").waitFor({ timeout: 60_000 });
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${shots}/2-ai-reel.png` });

  step("add a title from the Text tab");
  await page.getByTestId("tab-text").click();
  await page.getByTestId("add-text-title").click();
  await page.locator(".tl-clip.text").first().waitFor();

  step("FX library: add the backdrop-word effect and render it");
  await page.keyboard.press("Home");
  await page.keyboard.press("Shift+ArrowRight");
  await page.getByTestId("tab-fx").click();
  await page.getByTestId("fx-search").fill("backdrop");
  await page.getByTestId("fx-backdrop-word").click();
  await page.locator(".tl-clip.fx").first().waitFor();
  await page.locator(".inspector textarea").first().fill("SQL");
  await page.keyboard.press("Shift+ArrowRight");
  await page.getByTestId("exact-frame").waitFor({ timeout: 120_000 });
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${shots}/2b-fx.png` });

  step("export Instagram Reel 1080×1920");
  await page.getByTestId("export-open").click();
  await page.getByTestId("preset-reel").click();
  await page.getByTestId("export-start").click();
  await page.getByTestId("export-done").waitFor({ timeout: 600_000 });
  const href = await page.getByTestId("download").getAttribute("href");
  const r = await page.request.get(new URL(href, base).toString());
  assert.equal(r.status(), 200);
  const size = (await r.body()).length;
  assert.ok(size > 200_000, `export too small: ${size}`);
  await page.screenshot({ path: `${shots}/3-exported.png` });
  console.log(`  exported ${(size / 1e6).toFixed(1)} MB`);

  assert.deepEqual(errors, [], `browser errors: ${errors.join("\n")}`);
  console.log("E2E PASSED");
} catch (e) {
  await page.screenshot({ path: `${shots}/failure.png` }).catch(() => {});
  console.error("E2E FAILED:", e.message, errors.length ? `\nbrowser errors:\n${errors.join("\n")}` : "");
  process.exitCode = 1;
} finally {
  await browser.close();
}
