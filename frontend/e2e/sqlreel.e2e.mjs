// End-to-end test of the SQL Interview Reel template in the real UI:
// import → SQL Reel tab → script, table, query → test query → build → exact frame → export with QC.
//
//   [STUDIO_PASSWORD=…] node e2e/sqlreel.e2e.mjs [baseUrl] [sqltalk.mp4] [screenshotDir]
import { createRequire } from "node:module";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const { chromium } = createRequire(import.meta.url)("playwright");
const base = process.argv[2] || "http://127.0.0.1:8000";
const media = path.resolve(process.argv[3] || "../backend/tests/media/sqltalk.mp4");
const shots = process.argv[4] || "e2e-shots";
fs.mkdirSync(shots, { recursive: true });

const SCRIPT = `[card] SQL interview లో ఈ question అడగకుండా ఉండరు!
ఈ రోజు మనం SQL లో GROUP BY నేర్చుకుందాం.
employees table లో department మరియు salary columns ఉన్నాయి.
ప్రతి department కి total salary కావాలి.
SELECT department, SUM salary FROM employees GROUP BY department.
GROUP BY ప్రతి department కి ఒక row ఇస్తుంది. SUM salary ని add చేస్తుంది.
ఇప్పుడు execute చేద్దాం.
[challenge] ఇప్పుడు మీ వంతు. highest salary ఎవరిది?
[outro] మీ answer ని comment చేయండి.`;
const TABLE = "id,name,department,salary\n1,Ravi,Sales,50000\n2,Anu,IT,70000\n3,Kiran,Sales,45000\n4,Divya,HR,40000\n5,Teja,IT,65000";
const QUERY = "SELECT department, SUM(salary) AS total_salary\nFROM employees\nGROUP BY department;";

const step = (m) => console.log(`• ${m}`);
const httpCredentials = process.env.STUDIO_PASSWORD
  ? { username: process.env.STUDIO_USER || "studio", password: process.env.STUDIO_PASSWORD } : undefined;
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, httpCredentials });
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));

try {
  step("create project and import the recording");
  await page.goto(base);
  await page.getByTestId("new-name").fill("SQL GROUP BY reel");
  await page.getByTestId("create").click();
  await page.waitForURL(/#\/p\//);
  await page.getByTestId("tab-media").click();
  await page.getByTestId("file-input").setInputFiles(media);
  await page.getByTestId("main-clip").first().waitFor({ timeout: 90_000 });

  step("fill the SQL Reel template");
  await page.getByTestId("tab-sql").click();
  await page.getByTestId("sql-script").fill(SCRIPT);
  await page.getByPlaceholder("Total salary per department?").fill("Total salary per department?");
  await page.getByTestId("sql-table-0").fill(TABLE);
  await page.getByTestId("sql-query").fill(QUERY);
  await page.getByRole("button", { name: "Test query on the tables" }).click();
  await page.locator(".mini-grid").waitFor();
  assert.match(await page.locator(".mini-grid").innerText(), /135000/);
  await page.getByPlaceholder("Find the highest salary in each department").fill("Who has the highest salary in each department?");
  await page.getByPlaceholder("@yourhandle").fill("@sqlreel");

  step("build the Reel (timing, captions, layout, Workbench)");
  await page.getByTestId("sql-build").click();
  await page.getByTestId("script-lines").waitFor({ timeout: 300_000 });
  await page.getByRole("button", { name: "Rebuild SQL Reel" }).waitFor({ timeout: 60_000 });
  const lines = await page.locator("[data-testid=script-lines] .sl").count();
  assert.ok(lines >= 8, `script lines ${lines}`);
  await page.getByTestId("save-state").filter({ hasText: "Saved" }).waitFor({ timeout: 10_000 });

  step("exact frame shows the Workbench");
  await page.keyboard.press("Home");
  await page.getByTestId("exact-frame").waitFor({ timeout: 60_000 });
  await page.waitForTimeout(400);
  await page.screenshot({ path: `${shots}/sql-1-card.png` });
  await page.locator(".ev-row").filter({ hasText: "Click Execute" }).locator("button.tc").click();
  await page.keyboard.press("Shift+ArrowRight");
  await page.getByTestId("exact-frame").waitFor({ timeout: 60_000 });
  await page.waitForTimeout(400);
  await page.screenshot({ path: `${shots}/sql-2-result.png` });

  step("export with cover + final checks");
  await page.getByTestId("export-open").click();
  await page.getByTestId("preset-reel").click();
  await page.getByTestId("export-start").click();
  await page.getByTestId("qc").waitFor({ timeout: 600_000 });
  const qc = await page.getByTestId("qc").innerText();
  assert.match(qc, /No black space/);
  assert.ok(!/✕/.test(qc), `QC failures:\n${qc}`);
  await page.screenshot({ path: `${shots}/sql-3-export.png` });
  assert.deepEqual(errors, [], errors.join("\n"));
  console.log("SQL REEL E2E PASSED");
} catch (e) {
  await page.screenshot({ path: `${shots}/sql-failure.png` }).catch(() => {});
  console.error("SQL REEL E2E FAILED:", e.message, errors.length ? `\n${errors.join("\n")}` : "");
  process.exitCode = 1;
} finally {
  await browser.close();
}
