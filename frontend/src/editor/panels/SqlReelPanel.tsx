// SQL Interview Reel template: script, question, tables, query → split-screen Workbench Reel.
import { useMemo, useState } from "react";
import { api } from "../../api";
import { fmtTime, srcToTl, tlToSrc } from "../../state/layout";
import { useEditor } from "../../state/store";
import type { Project, Workbench } from "../../types";
import { Hint, Section, Segmented, Select, Slider, Text, Toggle } from "../../ui/controls";
import { rippleDeleteRange } from "../actions";
import { ANIMS } from "./CaptionsPanel";

const EXAMPLE = {
  question: "Total salary per department?",
  table: "id,name,department,salary\n1,Ravi,Sales,50000\n2,Anu,IT,70000\n3,Kiran,Sales,45000\n4,Divya,HR,40000",
  query: "SELECT department, SUM(salary) AS total_salary\nFROM employees\nGROUP BY department;",
};

// mirror of assistant/sql_reel.py DEFAULT_EXTRAS
export const DEFAULT_EXTRAS = {
  voiceDenoise: "ai", echo: 0, captionStyle: "sqlreel", captionAnimation: "pop", floatingKeywords: true,
  punchIns: true, stickers: true, transitions: true, sfx: true, videoDenoise: 0, look: "none", backgroundBlur: false,
};
type Extras = typeof DEFAULT_EXTRAS;

type ScreenKind = "sql" | "chat" | "chat-mobile" | "dashboard" | "ads";
const SCREENS: [ScreenKind, string][] = [["sql", "SQL Workbench"], ["chat", "AI chat (desktop window)"], ["chat-mobile", "AI chat (phone app)"], ["dashboard", "Marketing dashboard"], ["ads", "Ads manager"]];
const SCREEN_HINT: Record<ScreenKind, string> = {
  sql: "A MySQL-Workbench-style screen: your query is typed in sync with your speech, then the real result appears.",
  "chat-mobile": "A phone chat-app look (dark charcoal or black): greeting and suggestions, your prompt typed into the rounded input bar, then the answer. Generic: no product logo; type a greeting or placeholder of your own.",
  chat: "A generic AI-assistant chat: your prompt is typed while you say it, then the answer streams in and the phrases you mention get highlighted.",
  dashboard: "A generic marketing dashboard: KPI tiles count up, the line and bar charts draw in as you mention them, then an insight strip.",
  ads: "A generic ads-manager screen (no real product's logo or name): campaign rows switch on as you mention them, then Publish.",
};
const SCREEN_EXAMPLE = {
  question: { sql: EXAMPLE.question, chat: "How do I grow on Instagram?", "chat-mobile": "How do I grow on Instagram?", dashboard: "Is my Instagram growing?", ads: "Run your first Instagram ad" } as Record<ScreenKind, string>,
  prompt: "Give me three simple tips to grow my Instagram",
  answer: "Here are three tips:\n1. Post consistently every single day.\n2. Use captions on every video.\n3. Reply to every comment in the first hour.",
  kpis: "Followers | 12.4K | +18%\nReach | 86,300 | +42%\nVideos posted | 30 | +9\nWatch time | 71% | -2%",
  chart: "Jan 2, Feb 2.6, Mar 3.4, Apr 5.1, May 7.9, Jun 12.4",
  bars: "Captions, 71\nNo captions, 38",
  campaigns: "Instagram tips reel | $20/day | 1,240 | $0.42 | on\nCaptions promo | $10/day | 530 | $0.61 | off",
};

// "Label | 12.4K | +18%" lines ↔ KPI objects (and the same for campaigns, chart and bars)
const cells = (line: string, sep: string | RegExp = "|") => line.split(sep).map((x) => x.trim());
const lines = (s: string) => s.split("\n").map((x) => x.trim()).filter(Boolean);
export const parseKpis = (s: string) => lines(s).map((l) => { const [label, value = "", delta = ""] = cells(l); return { label, value, delta }; });
export const parseChart = (s: string) => {
  const pts = s.split(/[,\n]/).map((x) => x.trim()).filter(Boolean).map((x) => {
    const m = x.match(/^(.*?)\s*(-?[\d.]+)\s*$/);
    return m ? { l: m[1].trim(), v: parseFloat(m[2]) } : null;
  }).filter((x): x is { l: string; v: number } => !!x && !Number.isNaN(x.v));
  return { labels: pts.map((x) => x.l), values: pts.map((x) => x.v) };
};
export const parseBars = (s: string) => lines(s).map((l) => {
  const i = l.lastIndexOf(",");
  return [l.slice(0, i).trim(), parseFloat(l.slice(i + 1))] as [string, number];
}).filter(([n, v]) => n && !Number.isNaN(v));
export const parseCampaigns = (s: string) => lines(s).map((l) => {
  const [name, budget = "", results = "", cpr = "", on = "on"] = cells(l);
  return { name, budget, results, cpr, on: !/^(off|no|0|false|paused)$/i.test(on) };
});
const kpisText = (k: any[] | undefined) => (k || []).map((x) => [x.label, x.value, x.delta].filter((v) => v != null && v !== "").join(" | ")).join("\n");
const chartText = (c: any) => (c?.values || []).map((v: number, i: number) => `${c.labels?.[i] ?? ""} ${v}`.trim()).join(", ");
const barsText = (b: any) => (b?.items || []).map(([n, v]: [string, number]) => `${n}, ${v}`).join("\n");
const campaignsText = (c: any[] | undefined) => (c || []).map((x) => [x.name, x.budget, x.results, x.cpr, x.on === false ? "off" : "on"].join(" | ")).join("\n");

const toCsv = (t: Workbench["tables"][number]) =>
  [t.columns.join(","), ...t.rows.map((r) => r.map((v) => String(v)).join(","))].join("\n");

const EVENTS: [keyof Workbench["events"], string][] = [
  ["card_end", "Question card ends"], ["type_start", "Start typing the query"], ["type_end", "Query fully typed"],
  ["execute", "Click Execute"], ["challenge", "Challenge card"], ["outro", "Outro: face full screen"],
];

export default function SqlReelPanel() {
  const ed = useEditor();
  const { project: p, update } = ed;
  const wb = p.workbench;
  const [script, setScript] = useState(p.script?.text || "");
  const w = wb as any;
  const [screen, setScreen] = useState<ScreenKind>(w.screen || "sql");
  const [question, setQuestion] = useState(wb.question || "");
  const [title, setTitle] = useState<string>(w.title && !["Screen", "MySQL Workbench"].includes(w.title) ? w.title : "");
  const [prompt, setPrompt] = useState<string>(w.prompt || "");
  const [theme, setTheme] = useState<string>(w.theme || "charcoal");
  const [greeting, setGreeting] = useState<string>(w.greeting || "");
  const [placeholder, setPlaceholder] = useState<string>(w.placeholder || "");
  const [suggestions, setSuggestions] = useState<string>((w.suggestions || []).join("\n"));
  const [answer, setAnswer] = useState<string>(w.answer || "");
  const [kpis, setKpis] = useState<string>(kpisText(w.kpis));
  const [chartLabel, setChartLabel] = useState<string>(w.chart?.label || "Instagram followers");
  const [chart, setChart] = useState<string>(chartText(w.chart));
  const [barsLabel, setBarsLabel] = useState<string>(w.bars?.label || "");
  const [bars, setBars] = useState<string>(barsText(w.bars));
  const [insight, setInsight] = useState<string>(w.insight || "");
  const [campaigns, setCampaigns] = useState<string>(campaignsText(w.campaigns));
  const [ad, setAd] = useState<{ page: string; headline: string; text: string; cta: string }>(
    { page: "", headline: "", text: "", cta: "Learn more", ...(w.ad || {}) });
  const [tables, setTables] = useState<{ name: string; csv: string }[]>(
    wb.tables.length ? wb.tables.map((t) => ({ name: t.name, csv: toCsv(t) })) : [{ name: "employees", csv: "" }]);
  const [query, setQuery] = useState(wb.query || "");
  const [challenge, setChallenge] = useState(wb.challenge || "");
  const [follow, setFollow] = useState(wb.follow || "Follow for more SQL interview questions");
  const [handle, setHandle] = useState(wb.handle || "");
  const [split, setSplit] = useState(wb.split || 0.4);
  const [extras, setExtras] = useState<Extras>({ ...DEFAULT_EXTRAS, ...((wb as any).extras || {}) });
  const setX = <K extends keyof Extras>(k: K, v: Extras[K]) => setExtras((x) => ({ ...x, [k]: v }));
  const [test, setTest] = useState<{ columns: string[]; rows: (string | number)[][]; error: string | null } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [review, setReview] = useState<string | null>(null);
  const has = p.tracks.main.clips.length > 0;

  const run = async (key: string, fn: () => Promise<unknown>) => {
    setBusy(key);
    try { await fn(); } catch (e) { ed.toast((e as Error).message, "error"); } finally { setBusy(null); }
  };

  const testQuery = () => run("test", async () => {
    const r = await api.sqlRun(p.id, tables, query);
    setTest(r.result);
  });

  const screenArgs = (): Record<string, unknown> => {
    const common = { screen, title: title.trim() || undefined };
    if (screen === "chat") return { ...common, prompt, answer };
    if (screen === "chat-mobile") return { ...common, prompt, answer, theme, greeting: greeting.trim() || undefined,
      placeholder: placeholder.trim() || undefined, suggestions: suggestions.split("\n").map((x) => x.trim()).filter(Boolean) };
    if (screen === "dashboard") {
      const c = parseChart(chart);
      return { ...common, kpis: parseKpis(kpis), insight,
        chart: c.values.length ? { label: chartLabel, ...c } : {},
        bars: parseBars(bars).length ? { label: barsLabel, items: parseBars(bars) } : {} };
    }
    if (screen === "ads") return { ...common, campaigns: parseCampaigns(campaigns), ad: ad.headline.trim() ? ad : {} };
    return { ...common, tables, query };
  };
  const ready = screen === "sql" ? !!query.trim() : (screen === "chat" || screen === "chat-mobile") ? !!(prompt.trim() && answer.trim())
    : screen === "dashboard" ? !!(parseKpis(kpis).length || parseChart(chart).values.length) : !!parseCampaigns(campaigns).length;

  const build = () => run("build", async () => {
    const log = await ed.runOps([{ op: "sql_reel", args: {
      question, challenge, follow, handle, split, script: script.trim() ? script : undefined, extras, ...screenArgs(),
    } }], "Explainer Reel");
    ed.toast(log.slice(-2).join(" "), "ok");
  });

  return (
    <div className="sqlreel">
      <h3>Explainer Reel</h3>
      <Hint>
        Face on top (40%), an animated screen below that follows your speech, a challenge and a follow card. Natural
        look (resize only), Reel voice chain, −14 LUFS. Record one continuous take and add it to the timeline first.
      </Hint>
      <Select label="Screen below your face" value={screen} onChange={(v) => setScreen(v as ScreenKind)} options={SCREENS} />
      <Hint>{SCREEN_HINT[screen]}</Hint>
      {!has && <div className="bake">Add your recording to the timeline first (Media tab).</div>}

      <Section title="1. Script (captions)">
        <textarea className="mono-area" rows={8} value={script} onChange={(e) => setScript(e.target.value)} data-testid="sql-script"
          placeholder={"One caption line per line, Telugu and English mixed.\n[card] Hook line you did not say on camera\nTotal salary kavali ante GROUP BY vadali.\n[challenge] Now your turn…\n[outro] Comment your answer!"} />
        <Hint>Your words become the captions; speech is only used for timing. Lines you did not say become on-screen text. Tags: [card] [challenge] [outro]; *word* = highlight.</Hint>
        <div className="btn-row">
          <button disabled={!has || !!busy || !script.trim()} onClick={() => run("cap", async () => {
            const log = await ed.runOps([{ op: "script_captions", args: { script } }], "Script captions");
            ed.toast(log.slice(-1).join(" "), "ok");
          })}>{busy === "cap" ? "Timing…" : "Captions only"}</button>
          <button disabled={!has || !!busy} onClick={() => run("retake", () => ed.runOps([{ op: "check_retakes" }], "Retake check"))}>
            {busy === "retake" ? "Checking…" : "Check retakes & pauses"}</button>
        </div>
        <Retakes />
        <ScriptLines />
      </Section>

      <Section title={screen === "sql" ? "2. Question, tables and query" : "2. Hook and screen content"}>
        <Text label={screen === "sql" ? "Interview question (shown from frame 0, the thumbnail)" : "Hook question (shown from frame 0, the thumbnail)"}
          value={question} onChange={setQuestion} multiline placeholder={SCREEN_EXAMPLE.question[screen]} />
        {screen !== "sql" && <Text label="Window title (optional)" value={title} onChange={setTitle}
          placeholder={({ chat: "AI Assistant", "chat-mobile": "(empty: no title)", dashboard: "Campaign Dashboard", ads: "Ad Campaigns" } as Record<string, string>)[screen]} />}
        {screen === "chat-mobile" && <>
          <Select label="Phone theme" value={theme} onChange={setTheme} options={[["charcoal", "Dark charcoal, white button"], ["black", "Black, blue button"]]} />
          <Text label="Greeting before you type" value={greeting} onChange={setGreeting} placeholder="What can I help with?" />
          <Text label="Input placeholder" value={placeholder} onChange={setPlaceholder} placeholder="Ask anything" />
          <label className="field"><span className="lbl">Suggestion rows (one per line, optional)</span>
            <textarea rows={2} value={suggestions} onChange={(e) => setSuggestions(e.target.value)} placeholder={"Create an image\nWrite or edit"} />
          </label>
        </>}
        {(screen === "chat" || screen === "chat-mobile") && <>
          <Text label="Prompt you type" value={prompt} onChange={setPrompt} multiline placeholder={SCREEN_EXAMPLE.prompt} />
          <label className="field"><span className="lbl">Answer the assistant gives</span>
            <textarea className="mono-area" rows={6} value={answer} placeholder={SCREEN_EXAMPLE.answer} onChange={(e) => setAnswer(e.target.value)} data-testid="chat-answer" />
          </label>
          <Hint>Write the answer yourself (or paste a real one). Phrases you say on camera are highlighted in it as you say them.</Hint>
        </>}
        {screen === "dashboard" && <>
          <label className="field"><span className="lbl">KPI tiles (up to 4): label | value | change</span>
            <textarea className="mono-area" rows={4} value={kpis} placeholder={SCREEN_EXAMPLE.kpis} onChange={(e) => setKpis(e.target.value)} data-testid="dash-kpis" />
          </label>
          <Text label="Line chart title" value={chartLabel} onChange={setChartLabel} />
          <Text label="Line chart points: label value, …" value={chart} onChange={setChart} placeholder={SCREEN_EXAMPLE.chart} />
          <Text label="Bar chart title (optional)" value={barsLabel} onChange={setBarsLabel} placeholder="Captions vs none" />
          <label className="field"><span className="lbl">Bars: label, value (one per line)</span>
            <textarea className="mono-area" rows={3} value={bars} placeholder={SCREEN_EXAMPLE.bars} onChange={(e) => setBars(e.target.value)} />
          </label>
          <Text label="Insight (shown at the end)" value={insight} onChange={setInsight} placeholder="Captions keep people watching" />
          <Hint>Each tile and chart appears when you mention its label; use example numbers or your own real ones.</Hint>
        </>}
        {screen === "ads" && <>
          <label className="field"><span className="lbl">Campaigns (up to 4): name | budget | results | cost per result | on/off</span>
            <textarea className="mono-area" rows={4} value={campaigns} placeholder={SCREEN_EXAMPLE.campaigns} onChange={(e) => setCampaigns(e.target.value)} data-testid="ads-campaigns" />
          </label>
          <Text label="Ad preview: page name" value={ad.page} onChange={(v) => setAd({ ...ad, page: v })} placeholder="Your brand" />
          <Text label="Ad headline (empty = no preview)" value={ad.headline} onChange={(v) => setAd({ ...ad, headline: v })} placeholder="Grow your Instagram in 30 days" />
          <Text label="Ad text" value={ad.text} onChange={(v) => setAd({ ...ad, text: v })} placeholder="Three simple tips, every single day." />
          <Text label="Button" value={ad.cta} onChange={(v) => setAd({ ...ad, cta: v })} />
          <Hint>A generic ads-manager look, not a copy of any real product. Rows switch on when you mention them; “publish” in your speech presses Publish.</Hint>
        </>}
        {screen === "sql" && <>
        {tables.map((t, i) => (
          <div key={i} className="table-edit">
            <div className="row">
              <input value={t.name} placeholder="table name" onChange={(e) => setTables(tables.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} />
              {tables.length > 1 && <button className="icon" title="Remove table" onClick={() => setTables(tables.filter((_, j) => j !== i))}>✕</button>}
            </div>
            <textarea className="mono-area" rows={5} value={t.csv} placeholder={EXAMPLE.table} data-testid={`sql-table-${i}`}
              onChange={(e) => setTables(tables.map((x, j) => (j === i ? { ...x, csv: e.target.value } : x)))} />
          </div>
        ))}
        <button onClick={() => setTables([...tables, { name: `table${tables.length + 1}`, csv: "" }])}>＋ Add table (for JOINs)</button>
        <Hint>Example data as CSV (header row first). It is shown on screen as your table; use made-up names and values.</Hint>
        <label className="field"><span className="lbl">SQL query</span>
          <textarea className="mono-area" rows={4} value={query} placeholder={EXAMPLE.query} onChange={(e) => setQuery(e.target.value)} data-testid="sql-query" />
        </label>
        <button disabled={!query.trim() || !!busy} onClick={testQuery}>{busy === "test" ? "Running…" : "Test query on the tables"}</button>
        {test && (test.error ? <div className="error">{test.error}</div> : (
          <table className="mini-grid"><thead><tr>{test.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
            <tbody>{test.rows.slice(0, 8).map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j}>{String(v)}</td>)}</tr>)}</tbody></table>
        ))}
        <Hint>The result grid in the Reel is the real output of this query (SQLite), not typed in by hand.</Hint>
        </>}
      </Section>

      <Section title="3. Ending">
        <Text label="Challenge question (optional)" value={challenge} onChange={setChallenge} multiline placeholder="Find the highest salary in each department" />
        <Text label="Follow card" value={follow} onChange={setFollow} />
        {screen !== "sql" && follow === "Follow for more SQL interview questions" && <Hint>Tip: change the follow text for this topic (left as is, a topic default is used).</Hint>}
        <Text label="Handle" value={handle} onChange={setHandle} placeholder="@yourhandle" />
        <Slider label="Face panel" value={split} min={0.3} max={0.5} step={0.01} onChange={setSplit} fmt={(v) => `${Math.round(v * 100)}%`} />
      </Section>

      <Section title="4. Extras: noise removal, animations, effects, captions">
        <Segmented label="Voice noise removal" value={extras.voiceDenoise} onChange={(v) => setX("voiceDenoise", v)}
          options={[["off", "Off"], ["light", "Light"], ["strong", "Strong"], ["ai", ed.health?.rnnoise ? "AI" : "AI*"]]} />
        {extras.voiceDenoise === "ai" && !ed.health?.rnnoise && <Hint>*RNNoise model not installed here: “Strong” is used instead.</Hint>}
        <Slider label="Echo reduction" value={extras.echo} min={0} max={1} step={0.05} onChange={(v) => setX("echo", v)} fmt={(v) => `${Math.round(v * 100)}%`} />
        <Select label="Caption style" value={extras.captionStyle} onChange={(v) => setX("captionStyle", v)}
          options={Object.keys(ed.catalog.captionPresets).map((k) => [k, k === "sqlreel" ? "sqlreel (workflow: Inter 900, amber keywords)" : k] as [string, string])} />
        <Select label="Caption animation" value={extras.captionAnimation} onChange={(v) => setX("captionAnimation", v)}
          options={ANIMS.filter(([k]) => k !== "none").map(([k, l]) => [k, k === "phrase" ? "Phrase fade (workflow)" : l] as [string, string])} />
        <Toggle label="Keywords float above my head" value={extras.floatingKeywords} onChange={(v) => setX("floatingKeywords", v)} />
        <Toggle label="Punch-in zooms on emphasis" value={extras.punchIns} onChange={(v) => setX("punchIns", v)} />
        <Toggle label="Arrow pointing at the result" value={extras.stickers} onChange={(v) => setX("stickers", v)} />
        <Toggle label="Smooth transitions on cuts" value={extras.transitions} onChange={(v) => setX("transitions", v)} />
        <Toggle label="Sound effects (typing, click, rows)" value={extras.sfx} onChange={(v) => setX("sfx", v)} />
        <Hint>Face-changing extras are off by default: the workflow found grading, denoise and smoothing made the face look unnatural.</Hint>
        <Slider label="Video denoise" value={extras.videoDenoise} min={0} max={100} onChange={(v) => setX("videoDenoise", v)} />
        <Select label="Colour look" value={extras.look} onChange={(v) => setX("look", v)} options={Object.entries(ed.catalog.looks) as [string, string][]} />
        <Toggle label="Blur background behind me" value={extras.backgroundBlur} onChange={(v) => setX("backgroundBlur", v)} />
        <button onClick={() => setExtras({ ...DEFAULT_EXTRAS })}>Reset extras</button>
      </Section>

      <button className="primary wide" disabled={!has || !!busy || !ready} onClick={build} data-testid="sql-build">
        {busy === "build" ? "Building…" : `${wb.enabled ? "Rebuild" : "Build"} ${screen === "sql" ? "SQL Reel" : "Explainer Reel"}`}
      </button>

      {wb.enabled && (
        <Section title="Timing (fine-tune)">
          <EventEditor />
          <div className="btn-row">
            <button onClick={() => update((pp) => { pp.workbench.enabled = false; })}>Turn Workbench off</button>
            <button disabled={!!busy} onClick={() => run("review", async () => {
              const j = await ed.track(api.review(ed.project));
              setReview(`${j.result.url}?v=${Date.now()}`);
            })}>{busy === "review" ? "Rendering…" : "Review stills"}</button>
          </div>
          <Hint>Review stills renders the exact frame at every scene change and caption, to check text is readable on a phone and nothing covers the face.</Hint>
          {review && <a href={review} target="_blank" rel="noreferrer"><img className="review-img" src={review} alt="Review stills" /></a>}
        </Section>
      )}
    </div>
  );
}

function EventEditor() {
  const ed = useEditor();
  const { project: p, update, setTime } = ed;
  const ev = p.workbench.events;
  const tl = (s: number | null | undefined) => srcToTl(p, ev.asset, s);
  const setEv = (k: string, s: number | null) => update((pp: Project) => { (pp.workbench.events as any)[k] = s; }, `ev-${k}`);
  const kind = (p.workbench as any).screen || "sql";
  const rows = EVENTS.filter(([k]) => (k !== "challenge" || p.workbench.challenge) && ev[k] != null || k === "outro")
    .map(([k, label]) => [k, k === "execute" ? ({ sql: label, chat: "Send the prompt", "chat-mobile": "Send the prompt", dashboard: label, ads: "Press Publish" } as any)[kind]
      : (kind === "chat" || kind === "chat-mobile") && k.startsWith("type_") ? label.replace("the query", "the prompt").replace("Query", "Prompt") : label] as [typeof k, string]);
  return (
    <div className="events">
      {rows.map(([k, label]) => {
        const s = ev[k] as number | null | undefined;
        const t = tl(s);
        return (
          <div className="ev-row" key={k}>
            <span className="lbl">{label}</span>
            <button className="tc mono" disabled={t == null} onClick={() => t != null && setTime(t)}>{t == null ? "—" : fmtTime(t, true)}</button>
            <button className="icon" title="Earlier 0.1s" disabled={s == null} onClick={() => s != null && setEv(k, +(s - 0.1).toFixed(3))}>−</button>
            <button className="icon" title="Later 0.1s" disabled={s == null} onClick={() => s != null && setEv(k, +(s + 0.1).toFixed(3))}>+</button>
            <button title="Set to the playhead" onClick={() => setEv(k, tlToSrc(p, ed.time))}>◎ here</button>
          </div>
        );
      })}
      {(ev.highlights || []).map((h, i) => {
        const t = tl(h.start);
        return (
          <div className="ev-row" key={`h${i}`}>
            <span className="lbl">{h.kind === "keyword" ? `Explain ${h.text}` : h.column ? `Highlight ${h.column}` : `Highlight ${h.label || (h as any).target || "phrase"}`}</span>
            <button className="tc mono" disabled={t == null} onClick={() => t != null && setTime(t)}>{t == null ? "—" : fmtTime(t, true)}</button>
            <button title="Set to the playhead" onClick={() => update((pp) => {
              const s = tlToSrc(pp, ed.time);
              const hh = pp.workbench.events.highlights![i];
              if (s != null) { const d = hh.end - hh.start; hh.start = s; hh.end = s + d; }
            })}>◎ here</button>
            <button className="icon" title="Remove" onClick={() => update((pp) => { pp.workbench.events.highlights!.splice(i, 1); })}>✕</button>
          </div>
        );
      })}
      <Hint>Times follow your speech; “◎ here” moves an event to the playhead. Pause the preview to see the exact frame.</Hint>
    </div>
  );
}

function ScriptLines() {
  const ed = useEditor();
  const { project: p, setTime } = ed;
  const lines = p.script?.lines || [];
  if (!lines.length) return null;
  return (
    <div className="script-lines" data-testid="script-lines">
      {lines.map((ln, i) => (
        <div key={i} className={`sl ${ln.spoken ? "" : "card"}`}>
          <button className="tc mono" disabled={ln.start == null} onClick={() => ln.start != null && setTime(ln.start)}>
            {ln.start == null ? "card" : fmtTime(ln.start, true)}</button>
          <span>{ln.tag && <b>[{ln.tag}] </b>}{ln.text}</span>
          <button className="icon" title={ln.spoken ? "Show as on-screen text instead of a caption" : "Use as a caption again"}
            onClick={() => {
              ed.update((pp) => {
                const ov = (pp.script!.overrides ||= {});
                ov[i] = ln.spoken ? { text: ln.text, spoken: false } : { text: ln.text };
              });
              ed.runOps([{ op: "script_captions", args: {} }], "Script captions").catch((e) => ed.toast(e.message, "error"));
            }}>{ln.spoken ? "⊘" : "↺"}</button>
        </div>
      ))}
      <Hint>Click a time to jump there. Lines marked “card” were not found in the speech and appear as on-screen text.</Hint>
    </div>
  );
}

function Retakes() {
  const ed = useEditor();
  const { project: p, update, setTime } = ed;
  const issues = p.review?.retakes;
  const sorted = useMemo(() => issues || [], [issues]);
  if (!issues) return null;
  if (!sorted.length) return <div className="bake ok">✓ No retakes, stretched words or long pauses found.</div>;
  return (
    <div className="retakes" data-testid="retakes">
      {sorted.map((r, i) => (
        <div key={i} className="rt">
          <button className="tc mono" onClick={() => setTime(r.start)}>{fmtTime(r.start, true)}</button>
          <span><b>{r.type}</b> {r.note}</span>
          {r.cut && <button onClick={() => update((pp) => {
            rippleDeleteRange(pp, r.cut![0], r.cut![1]);
            pp.review!.retakes = (pp.review!.retakes || []).filter((_, j) => j !== i);
          })}>Cut</button>}
        </div>
      ))}
      <Hint>Nothing is cut automatically. “Cut” removes the suggested range (undo with Ctrl+Z); captions stay in sync.</Hint>
    </div>
  );
}
