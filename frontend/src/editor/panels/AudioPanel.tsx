import { useEditor } from "../../state/store";
import { Hint, Section, Segmented, Slider, Toggle } from "../../ui/controls";

const BANDS = ["80 Hz", "250 Hz", "1 kHz", "4 kHz", "10 kHz"];

export default function AudioPanel() {
  const ed = useEditor();
  const { project: p, update, catalog } = ed;
  const v = p.audio.voice;
  const setV = (patch: Partial<typeof v>, key?: string) => update((pp) => { Object.assign(pp.audio.voice, patch); }, key);
  const has = p.tracks.main.clips.length > 0;
  return (
    <div>
      <h3>Audio</h3>
      <Section title="Voice presets">
        <div className="btn-row">
          {Object.keys(catalog.audioPresets).map((k) => (
            <button key={k} onClick={() => update((pp) => { Object.assign(pp.audio.voice, structuredClone(catalog.audioPresets[k])); })}>{k}</button>
          ))}
        </div>
        <Hint>Studio = noise reduction + room-tail reduction + clarity EQ + de-esser + gentle compression. Your voice's character is kept: no pitch or timbre changes.</Hint>
      </Section>
      <Section title="Clean up voice">
        <Segmented label="Noise removal" value={v.denoise} onChange={(x) => setV({ denoise: x })}
          options={[["off", "Off"], ["light", "Light"], ["strong", "Strong"], ["ai", ed.health?.rnnoise ? "AI (RNNoise)" : "AI*"]]} />
        {v.denoise === "ai" && !ed.health?.rnnoise && <Hint>*RNNoise model not installed (run setup.sh with --rnnoise); “Strong” spectral denoise is used instead.</Hint>}
        <Slider label="Echo / reverb reduction" value={v.dereverb} min={0} max={1} step={0.05} onChange={(x) => setV({ dereverb: x }, "dr")} fmt={(x) => `${Math.round(x * 100)}%`}
          hint="Downward expander on room tails + low-mid cut. Not a neural de-reverb: helps mild echo only." />
        <Slider label="Voice clarity" value={v.clarity} min={0} max={1} step={0.05} onChange={(x) => setV({ clarity: x }, "cl")} fmt={(x) => `${Math.round(x * 100)}%`} />
        <Toggle label="De-esser" value={v.deess} onChange={(x) => setV({ deess: x })} />
        <Toggle label="Compressor (even level)" value={v.compress} onChange={(x) => setV({ compress: x })} />
        <Slider label="Voice volume" value={v.volume} min={0} max={2} step={0.05} onChange={(x) => setV({ volume: x }, "vv")} fmt={(x) => `${Math.round(x * 100)}%`} />
      </Section>
      <Section title="Equaliser" open={false}>
        {BANDS.map((b, i) => (
          <Slider key={b} label={b} value={v.eq[i]} min={-12} max={12} step={0.5} fmt={(x) => `${x > 0 ? "+" : ""}${x} dB`}
            onChange={(x) => update((pp) => { pp.audio.voice.eq[i] = x; }, `eq${i}`)} />
        ))}
      </Section>
      <Section title="Loudness">
        <Toggle label="Normalise loudness" value={p.audio.normalize.enabled} onChange={(x) => update((pp) => { pp.audio.normalize.enabled = x; })} />
        <Slider label="Target" value={p.audio.normalize.target} min={-24} max={-9} step={0.5} fmt={(x) => `${x} LUFS`}
          onChange={(x) => update((pp) => { pp.audio.normalize.target = x; }, "lufs")} />
        <Hint>Two-pass EBU R128 loudnorm at export. −14 LUFS suits Instagram, YouTube and TikTok.</Hint>
      </Section>
      <Section title="Music">
        <Slider label="Duck under voice" value={p.audio.duckAmount} min={0} max={1} step={0.05} fmt={(x) => `${Math.round(x * 100)}%`}
          onChange={(x) => update((pp) => { pp.audio.duckAmount = x; }, "duck")} />
        <Hint>Add music from Media (＋ Music). Each music clip's level and fades are in the right panel; music dips automatically while you speak (sidechain compression).</Hint>
      </Section>
      <Section title="Pauses">
        <button className="primary wide" disabled={!has} onClick={async () => {
          try {
            const log = await ed.runOps([{ op: "remove_silences" }], "Remove pauses");
            ed.toast(log.join(" ") || "Done", "ok");
          } catch (e) { ed.toast((e as Error).message, "error"); }
        }} data-testid="remove-silences">Remove silences & pauses</button>
        <Hint>Finds quiet stretches longer than 0.45 s (threshold adapts to your recording) and cuts them, keeping a little breathing room. Captions stay in sync.</Hint>
      </Section>
    </div>
  );
}
