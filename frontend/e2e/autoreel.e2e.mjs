// End-to-end test of Auto Reel in the real UI: a video + a separate voice recording, an instruction
// spoken into the (fake) microphone, one click → captions + animations → export.
//
//   [STUDIO_PASSWORD=…] node e2e/autoreel.e2e.mjs [baseUrl] [video.mp4] [voice.wav] [screenshotDir]
import { createRequire } from "node:module";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const { chromium } = createRequire(import.meta.url)("playwright");
const base = process.argv[2] || "http://127.0.0.1:8000";
const video = path.resolve(process.argv[3] || "../backend/tests/media/green.mp4");
const voice = path.resolve(process.argv[4] || "../backend/tests/media/speech.wav");
const shots = process.argv[5] || "e2e-shots";
fs.mkdirSync(shots, { recursive: true });

const step = (m) => console.log(`• ${m}`);
const httpCredentials = process.env.STUDIO_PASSWORD
  ? { username: process.env.STUDIO_USER || "studio", password: process.env.STUDIO_PASSWORD } : undefined;
// the fake microphone plays the voice file, so "Speak instruction" is tested for real
const browser = await chromium.launch({ args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
  `--use-file-for-fake-audio-capture=${voice}`] });
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, httpCredentials, permissions: ["microphone"] });
const page = await ctx.newPage();
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));

try {
  step("create a project: Auto Reel is the first tab");
  await page.goto(base);
  await page.getByTestId("new-name").fill("Auto reel");
  await page.getByTestId("create").click();
  await page.waitForURL(/#\/p\//);
  await page.getByTestId("auto-make").waitFor();

  step("choose the video and the separate voice recording");
  await page.getByTestId("auto-video").setInputFiles(video);
  await page.getByTestId("auto-audio").setInputFiles(voice);

  step("speak the instruction into the microphone");
  await page.getByTestId("auto-speak").click();
  await page.waitForTimeout(4000);
  await page.getByTestId("auto-speak").click();
  await page.waitForFunction(() => (document.querySelector("[data-testid=auto-prompt]")?.value || "").length > 5, null, { timeout: 180_000 });
  const heard = await page.getByTestId("auto-prompt").inputValue();
  console.log(`  heard: ${heard}`);
  await page.getByTestId("auto-prompt").fill(`${heard} Make it energetic with neon captions.`);
  await page.locator(".autoreel .segmented button", { hasText: "Lots" }).click();

  step("one click: Make my Reel");
  await page.getByTestId("auto-make").click();
  await page.getByTestId("auto-log").waitFor({ timeout: 900_000 });
  const log = await page.getByTestId("auto-log").innerText();
  console.log(log.split("\n").map((l) => `  ${l}`).join("\n"));
  assert.match(log, /Reel is ready/);
  assert.ok(await page.getByTestId("main-clip").count() >= 1, "clip on the timeline");

  step("the result is saved with captions and animations");
  const pid = page.url().split("#/p/")[1];
  let proj;
  for (let i = 0; i < 40; i++) {  // autosave runs ~0.7 s after the edit
    proj = (await (await page.request.get(new URL(`/api/projects/${pid}`, base).toString())).json()).project;
    if (proj.captions.words.length) break;
    await page.waitForTimeout(500);
  }
  assert.ok(proj.captions.enabled && proj.captions.words.length > 10, "captions");
  assert.equal(proj.captions.style.preset, "neon");
  const fx = proj.tracks.fx.items;
  assert.ok(fx.length >= 1, "animations");
  console.log(`  ${proj.captions.words.length} caption words, animations: ${fx.map((x) => x.fx).join(", ")}`);
  await page.keyboard.press("Home");
  const t = fx[0].start + fx[0].duration * 0.6;
  for (let i = 0; i < Math.round(t); i++) await page.keyboard.press("Shift+ArrowRight");
  await page.getByTestId("exact-frame").waitFor({ timeout: 180_000 });
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${shots}/auto-1-animation.png` });

  step("export Instagram Reel");
  await page.getByTestId("export-open").click();
  await page.getByTestId("preset-reel").click();
  await page.getByTestId("export-start").click();
  await page.getByTestId("export-done").waitFor({ timeout: 900_000 });
  const href = await page.getByTestId("download").getAttribute("href");
  const r = await page.request.get(new URL(href, base).toString());
  assert.equal(r.status(), 200);
  const size = (await r.body()).length;
  assert.ok(size > 200_000, `export too small: ${size}`);
  await page.screenshot({ path: `${shots}/auto-2-exported.png` });
  console.log(`  exported ${(size / 1e6).toFixed(1)} MB`);

  assert.deepEqual(errors, [], `browser errors: ${errors.join("\n")}`);
  console.log("E2E PASSED");
} catch (e) {
  await page.screenshot({ path: `${shots}/auto-failure.png` }).catch(() => {});
  console.error("E2E FAILED:", e.message, errors.length ? `\nbrowser errors:\n${errors.join("\n")}` : "");
  process.exitCode = 1;
} finally {
  await browser.close();
}
