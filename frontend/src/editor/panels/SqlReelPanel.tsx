// SQL Interview Reel template: script, question, tables, query → split-screen Workbench Reel.
import { useMemo, useState } from "react";
import { api } from "../../api";
import { fmtTime, srcToTl, tlToSrc } from "../../state/layout";
import { useEditor } from "../../state/store";
import type { Project, Workbench } from "../../types";
import { Hint, Section, Segmented, Select, Slider, Text, Toggle } from "../../ui/controls";
import { rippleDeleteRange } from "../actions";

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
  const [question, setQuestion] = useState(wb.question || "");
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

  const build = () => run("build", async () => {
    const log = await ed.runOps([{ op: "sql_reel", args: {
      question, tables, query, challenge, follow, handle, split, script: script.trim() ? script : undefined, extras,
    } }], "SQL Reel");
    ed.toast(log.slice(-2).join(" "), "ok");
  });

  return (
    <div className="sqlreel">
      <h3>SQL Interview Reel</h3>
      <Hint>
        Face on top (40%), a MySQL-Workbench-style screen below with your query typed in sync with your speech, the
        real result, keyword explanations, a challenge and a follow card. Natural look (resize only), Reel voice chain,
        −14 LUFS. Record one continuous take and add it to the timeline first.
      </Hint>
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

      <Section title="2. Question, tables and query">
        <Text label="Interview question (shown from frame 0, the thumbnail)" value={question} onChange={setQuestion} multiline placeholder={EXAMPLE.question} />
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
      </Section>

      <Section title="3. Ending">
        <Text label="Challenge question (optional)" value={challenge} onChange={setChallenge} multiline placeholder="Find the highest salary in each department" />
        <Text label="Follow card" value={follow} onChange={setFollow} />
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
          options={[["phrase", "Phrase fade (workflow)"], ["pop", "Pop word by word"], ["bounce", "Bounce"], ["slide", "Slide up"], ["fade", "Fade word by word"],
            ["word", "Word by word"], ["karaoke", "Karaoke"], ["typewriter", "Typewriter"]]} />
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

      <button className="primary wide" disabled={!has || !!busy || !query.trim()} onClick={build} data-testid="sql-build">
        {busy === "build" ? "Building…" : wb.enabled ? "Rebuild SQL Reel" : "Build SQL Reel"}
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
  const rows = EVENTS.filter(([k]) => k !== "challenge" || p.workbench.challenge);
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
            <span className="lbl">{h.kind === "keyword" ? `Explain ${h.text}` : `Highlight ${h.column}`}</span>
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
