import { useState } from "react";
import AssistantPanel from "./panels/AssistantPanel";
import AudioPanel from "./panels/AudioPanel";
import AutoReelPanel from "./panels/AutoReelPanel";
import CaptionsPanel from "./panels/CaptionsPanel";
import EnhancePanel from "./panels/EnhancePanel";
import AnimationsPanel from "./panels/AnimationsPanel";
import FxPanel from "./panels/FxPanel";
import { EffectsPanel, StickersPanel, TextPanel } from "./panels/GraphicsPanels";
import MediaPanel from "./panels/MediaPanel";
import SqlReelPanel from "./panels/SqlReelPanel";

const TABS = [
  ["auto", "✨", "Auto Reel"],
  ["ai", "✦", "AI"],
  ["sql", "⌗", "Explainer"],
  ["media", "▣", "Media"],
  ["captions", "CC", "Captions"],
  ["text", "T", "Text"],
  ["stickers", "★", "Stickers"],
  ["fx", "✺", "FX library"],
  ["anim", "▶", "Animations"],
  ["effects", "◎", "Effects"],
  ["enhance", "☀", "Enhance"],
  ["audio", "♫", "Audio"],
] as const;
type Tab = (typeof TABS)[number][0];

export default function LeftPanel({ onImport, uploads }: { onImport: (f: FileList | File[]) => void; uploads: { name: string; f: number }[] }) {
  const [tab, setTab] = useState<Tab>("auto");
  return (
    <div className="leftpanel">
      <nav className="rail">
        {TABS.map(([k, icon, label]) => (
          <button key={k} className={tab === k ? "on" : ""} onClick={() => setTab(k)} data-testid={`tab-${k}`} title={label}>
            <span className="ri">{icon}</span><span className="rl">{label}</span>
          </button>
        ))}
      </nav>
      <div className="panel">
        {tab === "auto" && <AutoReelPanel />}
        {tab === "ai" && <AssistantPanel />}
        {tab === "sql" && <SqlReelPanel />}
        {tab === "media" && <MediaPanel onImport={onImport} uploads={uploads} />}
        {tab === "captions" && <CaptionsPanel />}
        {tab === "text" && <TextPanel />}
        {tab === "stickers" && <StickersPanel />}
        {tab === "fx" && <FxPanel />}
        {tab === "anim" && <AnimationsPanel />}
        {tab === "effects" && <EffectsPanel />}
        {tab === "enhance" && <EnhancePanel />}
        {tab === "audio" && <AudioPanel />}
      </div>
    </div>
  );
}
