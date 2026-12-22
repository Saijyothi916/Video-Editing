"""The 51 effects (plus named looks) with their options, for the editor UI and the assistant.

Generated from the effects table in claude-video-effects/SKILL.md. Every option is optional;
"text" options take several lines/items joined with "|".
"""

EFFECTS = [
 {
  "fx": "noise",
  "label": "Noise",
  "desc": "Reels pile up behind your head, one every quarter second",
  "options": {
   "images": "folder of screenshots or clips",
   "size": ""
  }
 },
 {
  "fx": "lineup",
  "label": "Lineup",
  "desc": "Numbered tiles fan out in an arc above your head",
  "options": {
   "text": "tile names joined with |"
  }
 },
 {
  "fx": "locked-on",
  "label": "Locked On",
  "desc": "Corner brackets snap onto your face, the camera follows you",
  "options": {
   "zoom": "default 1.35",
   "text": "tag"
  }
 },
 {
  "fx": "orbit",
  "label": "Orbit",
  "desc": "Your reels circle your head: in front at the bottom, behind at the top",
  "options": {
   "images": "",
   "count": "",
   "speed": "",
   "size": ""
  }
 },
 {
  "fx": "lean-in",
  "label": "Lean In",
  "desc": "A fast punch-in on one word",
  "options": {
   "zoom": "default 1.45, max 2",
   "speed": ""
  }
 },
 {
  "fx": "backdrop-word",
  "label": "Backdrop Word",
  "desc": "A giant word drops in behind you",
  "options": {
   "text": "",
   "color": "hex",
   "font": "bold or serif"
  }
 },
 {
  "fx": "spotlight",
  "label": "Spotlight",
  "desc": "Kills the lights, keeps you lit",
  "options": {
   "text": "glowing word behind you",
   "color": "",
   "push": ""
  }
 },
 {
  "fx": "the-bill",
  "label": "The Bill",
  "desc": "Prints your instructions like a receipt into the wall above your head",
  "options": {
   "text": "lines joined with |"
  }
 },
 {
  "fx": "moody",
  "label": "Moody",
  "desc": "A moody colour grade",
  "options": {
   "grade": "moody, bw, warm, cool, pop"
  }
 },
 {
  "fx": "swipe",
  "label": "Swipe",
  "desc": "A before and after slider sweeps across you",
  "options": {
   "grade": "the \"after\" look"
  }
 },
 {
  "fx": "todo",
  "label": "Todo",
  "desc": "A checklist card beside your head ticks off as you talk",
  "options": {
   "text": "items with |",
   "ticks": "video seconds with |",
   "title": ""
  }
 },
 {
  "fx": "comment-box",
  "label": "Comment Box",
  "desc": "An Instagram comment bar types a word and posts it",
  "options": {
   "text": "default EFFECTS"
  }
 },
 {
  "fx": "tap",
  "label": "Tap",
  "desc": "A Follow button pops up and flips to Following",
  "options": {
   "at": "video second of the flip",
   "x": "",
   "y": "0 to 1",
   "color": ""
  }
 },
 {
  "fx": "pause-point",
  "label": "Pause Point",
  "desc": "Freezes the frame and points at you with a hand-drawn arrow",
  "options": {
   "text": "label",
   "color": "",
   "label_x": ""
  }
 },
 {
  "fx": "uninstall",
  "label": "Uninstall",
  "desc": "A glitchy uninstall bar breaks the frame apart",
  "options": {
   "text": ""
  }
 },
 {
  "fx": "reel-frame",
  "label": "Reel Frame",
  "desc": "Your video shrinks into an Instagram reel card",
  "options": {
   "text": "handle"
  }
 },
 {
  "fx": "shortcut-rain",
  "label": "Shortcut Rain",
  "desc": "Keyboard keys rain down behind you",
  "options": {
   "text": "keys with |",
   "count": ""
  }
 },
 {
  "fx": "reject-stamp",
  "label": "Reject Stamp",
  "desc": "A big red stamp slams onto the screen",
  "options": {
   "text": "",
   "color": "",
   "angle": "",
   "y": ""
  }
 },
 {
  "fx": "countdown-flip",
  "label": "Countdown Flip",
  "desc": "A 3, 2, 1 flip clock above your head",
  "options": {
   "from": ""
  }
 },
 {
  "fx": "rabbit-hole",
  "label": "Rabbit Hole",
  "desc": "The frame tunnels into itself, spinning",
  "options": {
   "ratio": "",
   "speed": "",
   "spin": ""
  }
 },
 {
  "fx": "cover-star",
  "label": "Cover Star",
  "desc": "You become a magazine cover, title behind your head",
  "options": {
   "text": "title",
   "lines": "with |",
   "issue": "",
   "color": ""
  }
 },
 {
  "fx": "scribble",
  "label": "Scribble",
  "desc": "Marker doodles draw themselves around you",
  "options": {
   "text": "label",
   "color": ""
  }
 },
 {
  "fx": "glass-widgets",
  "label": "Glass Widgets",
  "desc": "Frosted glass widgets and mini artifacts float around your head, plus an Edited by Claude pill",
  "options": {
   "text": "big number",
   "name": "",
   "handle": "",
   "look": "simple for the 3-widget version"
  }
 },
 {
  "fx": "red-collage",
  "label": "Red Collage",
  "desc": "Black and white you, a giant red word behind, three lines slam in",
  "options": {
   "text": "red word",
   "lines": "with |",
   "tag": ""
  }
 },
 {
  "fx": "split-headline",
  "label": "Split Headline",
  "desc": "A headline card slides down and pushes you to the bottom half",
  "options": {
   "text": "lines with |",
   "hl": "highlighted word",
   "pill": ""
  }
 },
 {
  "fx": "pastel-word",
  "label": "Pastel Word",
  "desc": "Lavender room, giant word behind you, a profile card gets followed",
  "options": {
   "text": "",
   "name": "",
   "handle": ""
  }
 },
 {
  "fx": "check-pills",
  "label": "Check Pills",
  "desc": "Grid-paper room, reel boards behind you, a cursor clicks blue pills",
  "options": {
   "text": "pills with |",
   "images": ""
  }
 },
 {
  "fx": "timeline",
  "label": "Timeline",
  "desc": "A dark red film grade with an editing timeline, a REC timecode and a glowing playhead",
  "options": {
   "text": "title",
   "sub": "",
   "tc": ""
  }
 },
 {
  "fx": "headline-box",
  "label": "Headline Box",
  "desc": "A punch-in with a two-line headline, the second line in a white box",
  "options": {
   "text": "lines with |",
   "zoom": ""
  }
 },
 {
  "fx": "profile-wall",
  "label": "Profile Wall",
  "desc": "Your reels grid fills the wall behind you while a counter ticks up",
  "options": {
   "images": "",
   "count": "",
   "label": ""
  }
 },
 {
  "fx": "tier-list",
  "label": "Tier List",
  "desc": "A tier list drops in and Claude flies into S tier",
  "options": {
   "title": "",
   "item": "",
   "others": ""
  }
 },
 {
  "fx": "broll-split",
  "label": "Broll Split",
  "desc": "B-roll on top with a price-tag sticker, you below",
  "options": {
   "images": "",
   "text": "tag"
  }
 },
 {
  "fx": "phone-fan",
  "label": "Phone Fan",
  "desc": "Your reels fan out like a hand of phones under a headline",
  "options": {
   "images": "",
   "text": "lines with |"
  }
 },
 {
  "fx": "dot-reveal",
  "label": "Dot Reveal",
  "desc": "Your shot builds out of glowing dots, then snaps to the full picture",
  "options": {
   "color": "",
   "cell": ""
  }
 },
 {
  "fx": "headline-wall",
  "label": "Headline Wall",
  "desc": "Your own headlines pile up behind your head, then a total pops in front",
  "options": {
   "text": "headline::meta|...",
   "total": "",
   "label": ""
  }
 },
 {
  "fx": "checklist",
  "label": "Checklist",
  "desc": "A Claude task list under your chin: each step spins, then ticks green",
  "options": {
   "text": "step::meta|...",
   "title": ""
  }
 },
 {
  "fx": "liquid-glass-graph",
  "label": "Liquid Glass Graph",
  "desc": "A liquid glass card under your chin: a green graph climbs while the number counts up",
  "options": {
   "text": "label",
   "from": "",
   "to": "e.g. 197K, 59%",
   "color": ""
  }
 },
 {
  "fx": "carousel-spin",
  "label": "Carousel Spin",
  "desc": "Your reels spin around you in a 3D carousel, then slow to a stop",
  "options": {
   "images": "",
   "count": "",
   "size": "",
   "turns": ""
  }
 },
 {
  "fx": "match-cut",
  "label": "Match Cut",
  "desc": "News pages cut on one word, locked in a red box behind your head",
  "options": {
   "text": "the word, default Claude",
   "color": ""
  }
 },
 {
  "fx": "apple-toggles",
  "label": "Apple Toggles",
  "desc": "An iPhone settings card under your chin flips its switches on, one line at a time",
  "options": {
   "text": "rows with |",
   "ticks": "seconds with |",
   "color": ""
  }
 },
 {
  "fx": "led-sign",
  "label": "Led Sign",
  "desc": "The lights drop and a glowing LED sign types itself out behind you",
  "options": {
   "text": "lines with |",
   "color": "",
   "push": ""
  }
 },
 {
  "fx": "slow-push",
  "label": "Slow Push",
  "desc": "A slow cinematic push-in to your face while the room melts out of focus",
  "options": {
   "zoom": "default 1.6",
   "blur": ""
  }
 },
 {
  "fx": "over-the-shoulder-zoom",
  "label": "Over The Shoulder Zoom",
  "desc": "The camera pushes into one top corner and a see-through liquid glass graph pops beside your head (line climbs, number counts up), pulls back, then the other corner with a second, related bar graph. Your head stays in front",
  "options": {
   "text": "two labels with |",
   "to": "two numbers with |, e.g. 197K|672K",
   "zoom": "default 2.0"
  }
 },
 {
  "fx": "messages",
  "label": "Messages",
  "desc": "iMessage notifications pop in one after another, creamy glass with a soft glow, stacking up above the bottom of the frame",
  "options": {
   "text": "messages with |",
   "title": "default Messages",
   "y": ""
  }
 },
 {
  "fx": "place-in-grid",
  "label": "Place In Grid",
  "desc": "You shrink into the centre tile of your 3x3 profile grid on frosted glass, then 8 reels pop in around you, one per frame, with Instagram view counts on every tile",
  "options": {
   "images": "folder of your reels or covers",
   "views": "9 counts with |, the 9th is yours"
  }
 },
 {
  "fx": "tape-label",
  "label": "Tape Label",
  "desc": "A level strip of yellow tape with your line lands on your chest, kept off your face",
  "options": {
   "text": ""
  }
 },
 {
  "fx": "select-resize",
  "label": "Select Resize",
  "desc": "A blue selection box with handles grabs your number above your head and a cursor drags it bigger",
  "options": {
   "text": "default 2X"
  }
 },
 {
  "fx": "wave-trim",
  "label": "Wave Trim",
  "desc": "A dark panel above your head shows your voice; the red dotted silence on both ends collapses until only your words are left",
  "options": {}
 },
 {
  "fx": "huge-strike",
  "label": "Huge Strike",
  "desc": "One huge serif word wipes in behind your head, then a red line crosses it out",
  "options": {
   "text": "",
   "at": "seconds into the effect when the strike lands, default 0.6"
  }
 },
 {
  "fx": "crayon-write",
  "label": "Crayon Write",
  "desc": "A red crayon writes your word behind your head, then underlines it and flies off",
  "options": {
   "text": ""
  }
 },
 {
  "fx": "fan-build",
  "label": "Fan Build",
  "desc": "Your reel covers deal into a fan behind your head, one card at a time",
  "options": {
   "images": "folder of your covers",
   "count": "default 13"
  }
 }
]

LOOKS = [
 {
  "fx": "glitter-spotlight",
  "base": "spotlight",
  "look": "sparkle",
  "label": "Glitter Spotlight",
  "desc": "Spotlight with a sparkle look: the room goes dark, golden rays burst from behind your head, a big gold word with a shine sweep, twinkling sparkles and a glow around you.",
  "options": {
   "text": "the word",
   "color": "",
   "push": ""
  }
 },
 {
  "fx": "cover-star",
  "base": "cover-star",
  "look": "editorial",
  "label": "Cover Star (editorial)",
  "desc": "A soft warm film look, a classic serif masthead behind your head, an issue line and elegant cover lines.",
  "options": {
   "text": "masthead",
   "issue": "",
   "lines": "3 lines with |",
   "right": "lines with |",
   "color": "",
   "accent": ""
  }
 },
 {
  "fx": "liquid-glass-graph",
  "base": "liquid-glass-graph",
  "look": "bento",
  "label": "Liquid Glass Graph (bento)",
  "desc": "The climbing graph moves to a smoked glass screen behind your head, with glass bento tiles in front of you (a donut, a KPI, bars).",
  "options": {
   "text": "label",
   "from": "",
   "to": "",
   "donut": "29%::label",
   "kpi": "672K::label",
   "bars": "197|140|124::label"
  }
 }
]

# Effects that change the whole frame (camera moves, grades) rather than adding graphics
CAMERA = {"locked-on", "lean-in", "spotlight", "moody", "swipe", "rabbit-hole", "slow-push", "over-the-shoulder-zoom",
          "dot-reveal", "pause-point", "uninstall", "reel-frame", "split-headline", "red-collage", "timeline"}


COMMON = {"x": "0–1, card centre across (default: below your chin)", "y": "0–1, card centre down", "size": "scale, default 1",
          "accent": "hex colour"}
EDU = [
 {"fx": "sql-join", "label": "SQL JOIN", "desc": "Two tables slide in, the matching keys light up and join, the result builds under the query",
  "options": {"a": "table A: header;row;row (comma-separated cells)", "b": "table B, same format", "on": "join column",
              "type": "inner, left, right or full", "a_name": "", "b_name": "", "query": "your SQL (default: written for you)", **COMMON}},
 {"fx": "ads-structure", "label": "Campaign → Ad set → Ad", "desc": "The three levels of an ad light up in turn with what you set at each one",
  "options": {"focus": "campaign, adset or ad", "title": "", **COMMON}},
 {"fx": "ads-objective", "label": "Campaign objective", "desc": "Awareness, Traffic, Engagement, Leads, Sales: the pointer picks the one you name",
  "options": {"selected": "Awareness, Traffic, Engagement, Leads or Sales", "title": "", **COMMON}},
 {"fx": "ads-location", "label": "Location targeting", "desc": "Country, then state, then city with a radius; the audience bar shrinks as you narrow",
  "options": {"level": "country, state or city", "country": "default India", "state": "default Telangana", "city": "default Hyderabad",
              "radius": "km around the city", "note": "", **COMMON}},
 {"fx": "ctr-funnel", "label": "CTR: impressions to clicks", "desc": "100 dots for the people who saw the ad, the clicked ones light up, then the CTR",
  "options": {"impressions": "default 1000", "clicks": "default 25", **COMMON}},
 {"fx": "roas", "label": "ROAS: spend vs revenue", "desc": "Spend and revenue bars grow, then ROAS = revenue ÷ spend",
  "options": {"spend": "default 5000", "revenue": "default 20000", "currency": "default ₹", **COMMON}},
 {"fx": "metric-card", "label": "Metric formula (CPM, CPC, CTR, CVR, CPL, ROAS)", "desc": "A formula card with your numbers counting in",
  "options": {"metric": "cpm, cpc, ctr, cvr, cpl or roas", "spend": "", "impressions": "", "clicks": "", "conversions": "or leads",
              "revenue": "", "currency": "default ₹", **COMMON}},
 {"fx": "ai-image", "label": "AI picture (online)", "desc": "A picture generated online from your words (or your own image) in a glass card with a slow camera move",
  "options": {"image": "path of the picture (filled in by the auto-editor)", "motion": "zoom-in, zoom-out, pan-left, pan-right or spin",
              "full": "1 = full screen behind the text", "text": "small label", "dim": "full screen: darken 0–1", **COMMON}},
 {"fx": "donut", "label": "Donut fill", "desc": "A ring fills to a percentage while the number counts up",
  "options": {"value": "percent, e.g. 68", "title": "", "label": "", **COMMON}},
 {"fx": "bar-chart", "label": "Growing bar chart", "desc": "Bars rise from zero one after another",
  "options": {"text": "label,value|label,value", "title": "", "multi": "1 = one colour per bar", **COMMON}},
 {"fx": "line-chart", "label": "Line chart draw", "desc": "The line travels from left to right",
  "options": {"text": "label,value|label,value", "title": "", **COMMON}},
 {"fx": "count-up", "label": "Count up", "desc": "A big number climbs to its final value",
  "options": {"to": "e.g. 10K, ₹2,500, 98%", "label": "", **COMMON}},
 {"fx": "table-highlight", "label": "Table row highlight", "desc": "Rows light up one by one (WHERE filters, JOIN matches)",
  "options": {"table": "header;row;row", "rows": "row numbers to light, e.g. 1,3", "title": "", **COMMON}},
 {"fx": "code-reveal", "label": "Code line reveal", "desc": "Code appears one line at a time (SQL, Python)",
  "options": {"text": "your code (new lines kept)", **COMMON}},
 {"fx": "flowchart", "label": "Flowchart build", "desc": "Boxes and arrows appear step by step",
  "options": {"text": "step|step|step", **COMMON}},
 {"fx": "cursor-click", "label": "Cursor click", "desc": "A pointer moves and presses a button",
  "options": {"text": "button label", **COMMON}},
 {"fx": "shape-morph", "label": "Shape morph", "desc": "One shape changes smoothly into another",
  "options": {"text": "first idea|second idea", **COMMON}},
 {"fx": "logo-reveal", "label": "Logo reveal", "desc": "Your logo (or initials) builds itself, then the name slides in",
  "options": {"text": "brand name", "image": "logo file path (optional)", **COMMON}},
 {"fx": "ads-funnel", "label": "Ad funnel", "desc": "Awareness → Consideration → Conversion builds stage by stage",
  "options": {"text": "stage::detail|stage::detail", "title": "", **COMMON}},
]
EFFECTS += EDU

# the library, organised for the editor (an effect can sit in one category)
CATEGORIES = {
    "Animated text": ["backdrop-word", "spotlight", "pastel-word", "led-sign", "huge-strike", "crayon-write", "tape-label", "match-cut"],
    "3D and floating": ["orbit", "carousel-spin", "lineup", "fan-build", "noise", "phone-fan"],
    "Paper-cut and doodles": ["scribble", "the-bill", "cover-star", "red-collage"],
    "Glassmorphism": ["glass-widgets", "liquid-glass-graph", "messages", "apple-toggles"],
    "UI and dashboards": ["checklist", "todo", "check-pills", "timeline", "wave-trim", "select-resize", "uninstall"],
    "Profile and social": ["comment-box", "tap", "reel-frame", "place-in-grid", "profile-wall", "headline-wall", "tier-list"],
    "Camera moves": ["lean-in", "slow-push", "locked-on", "over-the-shoulder-zoom", "rabbit-hole", "pause-point"],
    "Headlines and overlays": ["split-headline", "headline-box", "broll-split", "reject-stamp", "countdown-flip", "shortcut-rain"],
    "Looks and transitions": ["moody", "swipe", "dot-reveal"],
    "SQL explainers": ["sql-join", "table-highlight", "code-reveal"],
    "Marketing and ads": ["ads-structure", "ads-objective", "ads-location", "ads-funnel"],
    "Data visualisation": ["ctr-funnel", "roas", "metric-card", "donut", "bar-chart", "line-chart", "count-up"],
    "Diagrams and demos": ["flowchart", "cursor-click", "shape-morph", "logo-reveal"],
    "AI pictures (online)": ["ai-image"],
}
GENERIC = {"opacity": "0–1, default 1", "speed_x": "animation speed, default 1",
           "stop_motion": "1 = moves in small jumps (stop motion), or jumps per second"}


def category(fx: str) -> str:
    return next((k for k, v in CATEGORIES.items() if fx in v), "More effects")


def catalog() -> list[dict]:
    out = [dict(e, kind="camera" if e["fx"] in CAMERA else "graphic", category=category(e["fx"]),
                options={**e["options"], **GENERIC}) for e in EFFECTS]
    out += [dict(lk, fx=f"{lk['base']}:{lk['look']}" if lk["fx"] == lk["base"] else lk["fx"], kind="look",
                 category="Looks and transitions", options={**lk["options"], **GENERIC}) for lk in LOOKS]
    return out
