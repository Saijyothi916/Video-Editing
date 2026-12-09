import { useEffect, useRef, useState } from "react";
import { api } from "../../api";
import { useEditor } from "../../state/store";
import { Hint } from "../../ui/controls";

const QUICK = [
  "Make my video look professional",
  "Create a professional Instagram Reel",
  "Add animated captions",
  "Highlight important words above my head",
  "Improve my audio",
  "Remove unnecessary pauses",
  "Make my posture and framing look straight",
  "Apply DSLR-style enhancement",
  "Add smooth transitions",
];

interface Msg { id: number; role: "user" | "assistant"; text: string; ops?: { op: string; args: object }[]; log?: string[]; planner?: string; applied?: boolean; error?: boolean }

export default function AssistantPanel() {
  const ed = useEditor();
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [autoApply, setAutoApply] = useState(true);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs]);
  const describe = (op: string) => ed.catalog.ops.find((o) => o.op === op)?.description.split(".")[0] || op;

  const apply = async (id: number, ops: { op: string; args: object }[]) => {
    setBusy(true);
    try {
      const log = await ed.runOps(ops, "AI assistant");
      setMsgs((m) => m.map((x) => (x.id === id ? { ...x, applied: true, log } : x)));
    } catch (e) {
      setMsgs((m) => [...m, { id: Math.random(), role: "assistant", text: `That failed: ${(e as Error).message}`, error: true }]);
    } finally {
      setBusy(false);
    }
  };

  const send = async (text: string) => {
    if (!text.trim() || busy) return;
    if (!ed.project.tracks.main.clips.length) {
      setMsgs((m) => [...m, { id: Math.random(), role: "user", text }, { id: Math.random(), role: "assistant", text: "Add a video to the timeline first (Media tab), then ask again.", error: true }]);
      return;
    }
    setInput("");
    setMsgs((m) => [...m, { id: Math.random(), role: "user", text }]);
    setBusy(true);
    try {
      const plan = await api.plan(ed.project, text);
      const msg: Msg = { id: Math.random(), role: "assistant", text: plan.reply + (plan.warning ? `\n(${plan.warning})` : ""), ops: plan.ops, planner: plan.planner };
      setMsgs((m) => [...m, msg]);
      setBusy(false);
      if (plan.ops.length && autoApply) await apply(msg.id, plan.ops);
    } catch (e) {
      setMsgs((m) => [...m, { id: Math.random(), role: "assistant", text: (e as Error).message, error: true }]);
      setBusy(false);
    }
  };

  return (
    <div className="assistant">
      <h3>AI assistant</h3>
      <Hint>
        Describe the edit. It is turned into the same operations as the buttons in the other tabs and runs on
        your machine ({ed.health?.claude ? "planned by Claude, applied locally" : "offline keyword planner"}).
        Every change can be undone with Ctrl+Z.
      </Hint>
      <div className="chat">
        {msgs.length === 0 && (
          <div className="quick">
            {QUICK.map((q) => <button key={q} onClick={() => send(q)} disabled={busy}>{q}</button>)}
          </div>
        )}
        {msgs.map((m) => (
          <div key={m.id} className={`msg ${m.role} ${m.error ? "err" : ""}`}>
            <div className="bubble">{m.text}</div>
            {m.ops && m.ops.length > 0 && (
              <div className="plan">
                <ol>{m.ops.map((o, j) => <li key={j}><b>{o.op}</b> <span className="muted">{describe(o.op)}</span>
                  {Object.keys(o.args || {}).length > 0 && <code>{JSON.stringify(o.args)}</code>}</li>)}</ol>
                {!m.applied && <button className="primary" disabled={busy} onClick={() => apply(m.id, m.ops!)}>Apply these edits</button>}
                {m.applied && <div className="done">✓ Applied{m.log?.length ? ":" : ""}
                  {m.log && <ul>{m.log.map((l, k) => <li key={k}>{l}</li>)}</ul>}</div>}
              </div>
            )}
          </div>
        ))}
        {busy && <div className="msg assistant"><div className="bubble typing">Working…</div></div>}
        <div ref={end} />
      </div>
      <form className="ask" onSubmit={(e) => { e.preventDefault(); send(input); }}>
        <textarea value={input} onChange={(e) => setInput(e.target.value)} placeholder='e.g. "Add Telugu captions and make it cinematic"'
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input); } }} rows={2} data-testid="ai-input" />
        <div className="row">
          <label className="small"><input type="checkbox" checked={autoApply} onChange={(e) => setAutoApply(e.target.checked)} /> Apply automatically</label>
          <button className="primary" type="submit" disabled={busy || !input.trim()}>Send</button>
        </div>
      </form>
    </div>
  );
}
