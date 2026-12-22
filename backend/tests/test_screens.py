"""Explainer screens (AI chat, marketing dashboard, ads manager): speech-driven timing and every draw state."""
from __future__ import annotations

import copy

import numpy as np
import pytest

from app import jobs
from app.assistant.ops import run_ops
from app.assistant.sql_reel import plan_ads, plan_chat, plan_dashboard
from app.render import workbench as wbm
from app.render.screens import AdsScreen, ChatScreen, DashboardScreen, MobileChatScreen, split_value, wrap_chars
from app.schema import DEFAULT_WORKBENCH, new_project
from tests.test_sqlreel import sql_project  # noqa: F401  (module fixture)

SPEECH = ("hello everyone today I will ask the assistant for three simple tips to grow my instagram "
          "let me send it and here is the answer it gives me first post consistently every day second use captions on every video "
          "my followers went up and reach doubled the watch time chart shows it "
          "the tips reel campaign and the captions promo campaign check the budget and results then publish and wait for the review "
          "comment your answer")


def words(text=SPEECH, start=0.5, step=0.32):
    return [{"text": w, "start": start + i * step, "end": start + i * step + 0.25} for i, w in enumerate(text.split())]


def spec(**kw):
    return {**copy.deepcopy(DEFAULT_WORKBENCH), "enabled": True, "question": "How do I grow?", **kw}


CHAT = dict(screen="chat", prompt="Give me three simple tips to grow my Instagram",
            answer="Here are three tips:\n1. Post consistently every day.\n2. Use captions on every video.")
DASH = dict(screen="dashboard", insight="Captions keep people watching",
            kpis=[{"label": "Followers", "value": "12.4K", "delta": "+18%"}, {"label": "Reach", "value": "86,300", "delta": "+42%"}],
            chart={"label": "Watch time", "values": [1, 2, 4, 7], "labels": ["W1", "W2", "W3", "W4"]},
            bars={"label": "Captions vs none", "items": [["Captions", 71], ["None", 38]]})
ADS = dict(screen="ads", campaigns=[{"name": "Tips reel", "budget": "$20/day", "results": "1,240", "cpr": "$0.42"},
                                    {"name": "Captions promo", "budget": "$10/day", "results": "530", "cpr": "$0.61", "on": False}],
           ad={"headline": "Grow your Instagram in 30 days", "text": "Three tips.", "cta": "Learn more"})


# ---------------------------------------------------------------- helpers

def test_value_parsing_and_wrapping():
    assert split_value("12.4K") == ("", 12.4, 1, "K")
    assert split_value("$0.42")[:3] == ("$", 0.42, 2)
    assert split_value("86,300")[1] == 86300
    lines = wrap_chars("Here are three tips:\n1. Post", "Inter", 36, 900)
    assert len(lines) == 2  # an explicit newline always breaks the line


# ---------------------------------------------------------------- timing follows speech

def test_chat_timing_follows_speech():
    w = words()
    total = w[-1]["end"] + 1
    e = plan_chat(w, spec(**CHAT), [], total)
    assert 2.5 <= e["card_end"] < e["type_start"] < e["type_end"] < e["execute"] < e["answer_end"] < e["outro"]
    send = next(x["start"] for x in w if x["text"] == "send")
    assert abs(e["execute"] - send) < 0.01
    hl = {h["text"].lower() for h in e["highlights"]}
    assert {"consistently", "captions"} <= hl
    assert all(h["start"] >= e["execute"] for h in e["highlights"])


def test_dashboard_elements_appear_when_mentioned():
    w = words()
    e = plan_dashboard(w, spec(**DASH), [], w[-1]["end"] + 1)
    at = e["elements"]
    said = {x["text"]: x["start"] for x in w}
    assert abs(at["kpi0"] - (said["followers"] - 0.1)) < 0.01 and abs(at["kpi1"] - (said["reach"] - 0.1)) < 0.01
    assert at["chart"] > at["kpi1"] and e["insight"] < e["outro"]


def test_ads_rows_then_publish():
    w = words()
    e = plan_ads(w, spec(**ADS), [], w[-1]["end"] + 1)
    at = e["elements"]
    assert at["row0"] < at["row1"] <= e["execute"] < e["outro"]
    pub = next(x["start"] for x in w if x["text"] == "publish")
    assert abs(e["execute"] - pub) < 0.01
    assert {"budget", "results"} <= {h["target"] for h in e["highlights"]}


# ---------------------------------------------------------------- drawing

@pytest.mark.parametrize("kind,args,planner,cls", [
    ("chat", CHAT, plan_chat, ChatScreen), ("dashboard", DASH, plan_dashboard, DashboardScreen),
    ("ads", ADS, plan_ads, AdsScreen),
    ("chat-mobile", {**CHAT, "screen": "chat-mobile", "theme": "black", "greeting": "Good afternoon",
                     "suggestions": ["Create an image", "Write or edit"]}, plan_chat, MobileChatScreen)])
def test_screen_draws_every_state(kind, args, planner, cls):
    w = words()
    total = w[-1]["end"] + 1
    project = {**new_project("screen"), "workbench": spec(**args)}
    ev = planner(w, project["workbench"], [], total)
    scr = wbm.make(project, {**ev, "grow": ev.get("grow") or []})
    assert isinstance(scr, cls)
    scr.total = total
    assert scr.spec["kicker"] and "SQL" not in scr.spec["kicker"] and "SQL" not in scr.spec["follow"]
    frames = []
    for t in np.linspace(0, total, 14):
        img = scr.frame(float(t))
        assert img.size == (1080, 1920) and img.mode == "RGBA"
        a = np.asarray(img)[..., 3]
        if t < (ev["outro"] or 1e9) - 0.1:
            assert a[:600].max() == 0 and a[1000:].min() == 255  # face panel clear, screen opaque
        frames.append(np.asarray(img)[1000:, :, :3].astype(int))
    # the screen actually animates (cards, typing/elements, highlights)
    diffs = [np.abs(x - y).mean() for x, y in zip(frames, frames[1:])]
    assert sum(d > 0.5 for d in diffs) >= 4


def test_explainer_reel_op_builds_ads_screen(sql_project):  # noqa: F811
    p, _ = sql_project
    q = copy.deepcopy(p)
    r = jobs.run_inline(run_ops, q["id"], q, [{"op": "sql_reel", "args": {
        **ADS, "question": "Run your first ad", "follow": "Follow for more ads tips"}}])
    wb = r["project"]["workbench"]
    assert wb["screen"] == "ads" and wb["campaigns"] and wb["follow"] == "Follow for more ads tips"
    e = wbm.resolve_events(r["project"])
    assert e["outro"] and e.get("elements") and e["execute"]
    with pytest.raises(Exception):
        jobs.run_inline(run_ops, q["id"], copy.deepcopy(p), [{"op": "sql_reel", "args": {"screen": "chat", "prompt": ""}}])
