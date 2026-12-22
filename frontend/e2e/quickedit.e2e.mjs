// End-to-end test of the one-click home screen: upload video + separate voice-over, pick the
// Meta Ads tutorial style, EDIT MY VIDEO → editor with captions, explainer animations, music →
// "try another animation" → export a 1080×1920 Instagram Reel and check the file.
//
//   [STUDIO_PASSWORD=…] node e2e/quickedit.e2e.mjs [baseUrl] [video.mp4] [voice.wav] [screenshotDir]
import { createRequire } from "node:module";
import { execFileSync } from "node:child_process";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const { chromium } = createRequire(import.meta.url)("playwright");
const base = process.argv[2] || "http://127.0.0.1:8000";
const video = path.resolve(process.argv[3] || "../backend/tests/media/talk.mp4");
const voice = path.resolve(process.argv[4] || "../backend/tests/media/adsspeech.wav");
const shots = process.argv[5] || "e2e-shots";
fs.mkdirSync(shots, { recursive: true });

const step = (m) => console.log(`• ${m}`);
const httpCredentials = process.env.STUDIO_PASSWORD
  ? { username: process.env.STUDIO_USER || "studio", password: process.env.STUDIO_PASSWORD } : undefined;
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, httpCredentials });
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));

try {
  step("home screen: one box — type, attach video + voice, see what it will do");
  await page.goto(base);
  await page.getByTestId("quick-edit").waitFor();
  await page.getByTestId("sb-text").fill("Meta Ads tutorial reel in English, clean captions");
  await page.getByTestId("sb-files").setInputFiles([video, voice]);
  await page.locator(".sb-chips", { hasText: "Meta Ads tutorial" }).waitFor({ timeout: 10_000 });
  assert.match(await page.locator(".sb-chips").innerText(), /English/);
  await page.screenshot({ path: `${shots}/qe-1-home.png` });

  step("START");
  await page.getByTestId("sb-start").click();
  await page.getByTestId("qe-progress").waitFor();
  await page.waitForURL(/#\/p\//, { timeout: 1_200_000 });
  await page.getByTestId("applied").waitFor({ timeout: 60_000 });
  const pid = page.url().split("#/p/")[1];
  const proj = (await (await page.request.get(new URL(`/api/projects/${pid}`, base).toString())).json()).project;
  const fx = proj.tracks.fx.items.map((x) => x.fx);
  console.log(`  ${proj.captions.words.length} caption words · animations: ${fx.join(", ")} · music: ${proj.tracks.audio.clips.length}`);
  assert.ok(proj.captions.words.length > 20, "captions");
  assert.ok(fx.includes("ads-structure") || fx.includes("ads-objective") || fx.includes("ads-location"), "Meta Ads cards");
  assert.ok(proj.tracks.audio.clips.some((c) => c.role === "music"), "music");
  await page.screenshot({ path: `${shots}/qe-2-editor.png` });

  step("try another animation on the first one");
  const before = proj.tracks.fx.items[0].fx;
  await page.locator(".applied .ar").first().locator("button[title='Try another animation here']").click();
  await page.waitForTimeout(1500);
  let after = before;
  for (let i = 0; i < 20 && after === before; i++) {
    await page.waitForTimeout(500);
    after = (await (await page.request.get(new URL(`/api/projects/${pid}`, base).toString())).json()).project.tracks.fx.items
      .sort((a, b) => a.start - b.start)[0].fx;
  }
  console.log(`  ${before} → ${after}`);
  assert.notEqual(after, before);
  await page.locator(".applied .ar").first().locator("button[title='Try another animation here']").click();  // and back on
  await page.waitForTimeout(1500);

  step("exact frame of an explainer card");
  const card = proj.tracks.fx.items.find((x) => x.fx.startsWith("ads-")) || proj.tracks.fx.items[0];
  await page.locator(".applied .ar", { hasText: `${card.start.toFixed(1)}s` }).locator("button.tc").click();
  for (let i = 0; i < Math.round(card.duration * 0.6); i++) await page.keyboard.press("Shift+ArrowRight");
  await page.getByTestId("exact-frame").waitFor({ timeout: 240_000 });
  await page.waitForTimeout(800);
  await page.screenshot({ path: `${shots}/qe-3-card.png` });

  step("export Instagram Reel 1080×1920");
  await page.getByTestId("export-open").click();
  await page.getByTestId("preset-reel").click();
  await page.getByTestId("export-start").click();
  await page.getByTestId("export-done").waitFor({ timeout: 1_200_000 });
  const href = await page.getByTestId("download").getAttribute("href");
  const r = await page.request.get(new URL(href, base).toString());
  assert.equal(r.status(), 200);
  const file = path.join(shots, "qe-export.mp4");
  fs.writeFileSync(file, await r.body());
  const info = JSON.parse(execFileSync("ffprobe", ["-v", "error", "-show_entries", "stream=codec_type,codec_name,width,height,r_frame_rate",
    "-of", "json", file]).toString()).streams;
  const v = info.find((s) => s.codec_type === "video");
  const a = info.find((s) => s.codec_type === "audio");
  console.log(`  export: ${v.codec_name} ${v.width}×${v.height} @ ${v.r_frame_rate}, audio ${a?.codec_name}`);
  assert.equal(v.codec_name, "h264");
  assert.equal(`${v.width}x${v.height}`, "1080x1920");
  assert.ok(a, "audio stream");
  await page.screenshot({ path: `${shots}/qe-4-exported.png` });

  step("text only: paste a script, START → a text video");
  await page.goto(base);
  await page.getByTestId("sb-text").fill("SQL joins in one minute.\nAn inner join keeps the rows that match.\nA left join keeps every row from the left table.\nComment JOIN for part two.");
  await page.locator(".sb-chips", { hasText: "SQL tutorial" }).waitFor({ timeout: 10_000 });
  assert.match(await page.locator(".sb-hint").innerText(), /text video/);
  await page.getByTestId("sb-start").click();
  await page.waitForURL(/#\/p\//, { timeout: 600_000 });
  await page.getByTestId("applied").waitFor({ timeout: 60_000 });
  const pid2 = page.url().split("#/p/")[1];
  const t = (await (await page.request.get(new URL(`/api/projects/${pid2}`, base).toString())).json()).project;
  console.log(`  text video: ${t.captions.words.length} words · ${t.tracks.fx.items.map((x) => x.fx).join(", ")}`);
  assert.ok(t.captions.words.length >= 20 && t.tracks.fx.items.some((x) => x.fx === "sql-join"));
  await page.keyboard.press("Home");
  for (let i = 0; i < 6; i++) await page.keyboard.press("Shift+ArrowRight");
  await page.getByTestId("exact-frame").waitFor({ timeout: 240_000 });
  await page.waitForTimeout(800);
  await page.screenshot({ path: `${shots}/qe-5-textvideo.png` });

  assert.deepEqual(errors, [], `browser errors: ${errors.join("\n")}`);
  console.log("E2E PASSED");
} catch (e) {
  await page.screenshot({ path: `${shots}/qe-failure.png` }).catch(() => {});
  console.error("E2E FAILED:", e.message, errors.length ? `\nbrowser errors:\n${errors.join("\n")}` : "");
  process.exitCode = 1;
} finally {
  await browser.close();
}
