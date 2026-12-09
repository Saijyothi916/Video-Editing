import { useState } from "react";
import type { ReactNode } from "react";

export function Section({ title, children, open = true, right }: { title: string; children: ReactNode; open?: boolean; right?: ReactNode }) {
  const [o, setO] = useState(open);
  return (
    <section className={`section ${o ? "open" : ""}`}>
      <header onClick={() => setO(!o)}>
        <span className="chev">{o ? "▾" : "▸"}</span>
        <span>{title}</span>
        <span className="grow" />
        {right && <span onClick={(e) => e.stopPropagation()}>{right}</span>}
      </header>
      {o && <div className="section-body">{children}</div>}
    </section>
  );
}

export function Slider({ label, value, min, max, step = 1, onChange, fmt, hint }: {
  label: string; value: number; min: number; max: number; step?: number; onChange: (v: number) => void;
  fmt?: (v: number) => string; hint?: string;
}) {
  const v = Number.isFinite(value) ? value : 0;
  return (
    <label className="slider" title={hint}>
      <span className="lbl">{label}</span>
      <input type="range" min={min} max={max} step={step} value={v}
        onChange={(e) => onChange(parseFloat(e.target.value))}
        onDoubleClick={() => onChange(min < 0 ? 0 : min)} />
      <span className="val">{fmt ? fmt(v) : Number.isInteger(step) ? v.toFixed(0) : v.toFixed(2)}</span>
    </label>
  );
}

export function Select<T extends string>({ label, value, options, onChange }: {
  label?: string; value: T; options: [T, string][] | T[]; onChange: (v: T) => void;
}) {
  const opts = (options as any[]).map((o) => (Array.isArray(o) ? o : [o, o])) as [T, string][];
  return (
    <label className="field">
      {label && <span className="lbl">{label}</span>}
      <select value={value} onChange={(e) => onChange(e.target.value as T)}>
        {opts.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
      </select>
    </label>
  );
}

export function Segmented<T extends string>({ value, options, onChange, label }: {
  value: T; options: [T, string][]; onChange: (v: T) => void; label?: string;
}) {
  return (
    <div className="field">
      {label && <span className="lbl">{label}</span>}
      <div className="segmented">
        {options.map(([k, l]) => (
          <button key={k} className={k === value ? "on" : ""} onClick={() => onChange(k)} type="button">{l}</button>
        ))}
      </div>
    </div>
  );
}

export function Color({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return (
    <label className="field color">
      <span className="lbl">{label}</span>
      <input type="color" value={value} onChange={(e) => onChange(e.target.value)} />
      <span className="val mono">{value}</span>
    </label>
  );
}

export function Toggle({ label, value, onChange, hint }: { label: string; value: boolean; onChange: (v: boolean) => void; hint?: string }) {
  return (
    <label className="toggle" title={hint}>
      <span className="lbl">{label}</span>
      <button type="button" role="switch" aria-checked={value} className={`switch ${value ? "on" : ""}`}
        onClick={() => onChange(!value)}><span /></button>
    </label>
  );
}

export function Text({ label, value, onChange, multiline, placeholder }: {
  label: string; value: string; onChange: (v: string) => void; multiline?: boolean; placeholder?: string;
}) {
  return (
    <label className="field">
      <span className="lbl">{label}</span>
      {multiline
        ? <textarea value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} rows={2} />
        : <input type="text" value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />}
    </label>
  );
}

export function Num({ label, value, onChange, step = 0.1, min, max, suffix }: {
  label: string; value: number; onChange: (v: number) => void; step?: number; min?: number; max?: number; suffix?: string;
}) {
  return (
    <label className="field num">
      <span className="lbl">{label}</span>
      <input type="number" value={Number.isFinite(value) ? +value.toFixed(3) : 0} step={step} min={min} max={max}
        onChange={(e) => {
          const v = parseFloat(e.target.value);
          if (Number.isFinite(v)) onChange(Math.min(max ?? Infinity, Math.max(min ?? -Infinity, v)));
        }} />
      {suffix && <span className="suffix">{suffix}</span>}
    </label>
  );
}

export function Hint({ children }: { children: ReactNode }) {
  return <p className="hint">{children}</p>;
}

export function Progress({ value }: { value: number }) {
  return <div className="progress"><div style={{ width: `${Math.round(value * 100)}%` }} /></div>;
}
