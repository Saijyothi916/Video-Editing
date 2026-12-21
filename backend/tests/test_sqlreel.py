"""SQL Interview Reel workflow: script captions, retake check, Workbench, split layout,
voice chain, cover, QC — on a generated Telugu-English SQL explainer (tests/fixtures.py)."""
from __future__ import annotations

import copy
import io
import shutil

import numpy as np
import pytest
from PIL import Image

from app import ffutil, jobs, storage
from app.assistant.ops import run_ops
from app.assistant.sql_reel import keyword_spans, parse_table, run_query
from app.audio.enhance import PRESETS, voice_filters
from app.audio.retakes import find_issues
from app.captions import script as sc
from app.captions.fonts import is_telugu
from app.render import export as ex
from app.render.geometry import clip_geometry
from app.render.timeline import map_words, total_duration
from app.render.workbench import Workbench, resolve_events
from app.schema import make_clip
from tests.fixtures import SQL_QUERY, SQL_SCRIPT, SQL_TABLE

SCRIPT = "[card] SQL interview లో ఈ question అడగకుండా ఉండరు!\n" + "\n".join(
    ("[challenge] " if "వంతు" in ln else "[outro] " if "comment" in ln else "") + ln for ln in SQL_SCRIPT)


# ---------------------------------------------------------------- pure logic

def test_parse_script_tags_and_highlights():
    lines = sc.parse_script("[card] Hook line\nUse GROUP BY on *department* here.\n\n[outro] Comment your answer")
    assert [ln["tag"] for ln in lines] == ["card", None, "outro"]
    hl = {t["text"]: t["hl"] for t in lines[1]["tokens"]}
    assert hl["GROUP"] and hl["BY"] and hl["department"] and not hl["Use"]


def test_align_handles_unspoken_lines():
    W = lambda t, s: {"text": t, "start": s, "end": s + 0.3}  # noqa: E731
    words = [W(t, i * 0.35) for i, t in enumerate("hello everyone".split())] + \
            [W(t, 3 + i * 0.35) for i, t in enumerate("today we learn group by in sql".split())]
    lines = sc.parse_script("[card] Not said on camera\nHello everyone.\nToday we learn GROUP BY in SQL.\nNever said either")
    out = sc.align(lines, words)
    assert [ln["spoken"] for ln in out] == [False, True, True, False]
    assert out[2]["start"] == pytest.approx(3.0)


def test_retake_detection():
    W = lambda t, s, e: {"text": t, "start": s, "end": e}  # noqa: E731
    issues = find_issues([W("the", 0, .2), W("table", .2, .6), W("the", .8, 1), W("table", 1, 1.4),
                          W("has", 1.5, 1.7), W("rows", 3.4, 3.7), W("sooo", 4, 6)])
    assert {i["type"] for i in issues} == {"repeat", "pause", "stretched"}
    rep = next(i for i in issues if i["type"] == "repeat")
    assert rep["cut"] == [0.0, 0.8]  # keep the second take


def test_query_runs_on_example_tables():
    t = parse_table("employees", SQL_TABLE)
    assert t["columns"] == ["id", "name", "department", "salary"] and t["rows"][0][3] == 50000
    r = run_query([t], SQL_QUERY)
    assert r["error"] is None and r["columns"] == ["department", "total_salary"]
    assert dict(map(tuple, r["rows"]))["IT"] == 70000 + 65000
    assert run_query([t], "SELECT nope FROM employees")["error"]
    kws = [k for k, _, _ in keyword_spans(SQL_QUERY)]
    assert kws == ["SUM", "GROUP BY"]


def test_reel_voice_chain_is_exact():
    chain = ",".join(voice_filters(PRESETS["reel"]))
    for part in ("highpass=f=80", "afftdn", "agate", "f=200:t=q:w=1.0:g=1.5", "f=380:t=q:w=1.2:g=-1.5",
                 "f=3200:t=q:w=1.0:g=2", "f=7200:t=q:w=1.4:g=-1.2", "ratio=2.5"):
        assert part in chain, part


def test_panel_geometry_centres_face_in_band():
    asset = {"id": "a", "width": 624, "height": 1112, "duration": 10, "path": "x"}
    c = make_clip(asset)
    c["transform"].update(fit="panel", panel={"y": 0, "h": 0.4})
    c["enhance"]["reframe"] = {"cx": 0.5, "cy": 0.3, "zoom": 1.0}
    g = clip_geometry(c, asset, 1080, 1920)
    assert g.panel_h == 768 and g.scaled_w >= 1080 and g.scaled_h >= 768
    x, y = g.src_to_canvas(0.5, 0.3)
    assert abs(x - 540) < 2 and abs(y - 384) < 3


# ---------------------------------------------------------------- the whole workflow

@pytest.fixture(scope="module")
def sql_project(media):
    from app.media.ingest import ingest
    p = storage.create_project("sql", "9:16")
    pid = p["id"]
    d = storage.media_dir(pid, "m_sql")
    shutil.copy(media["sql"], d / "source.mp4")
    storage.update_asset(pid, "m_sql", id="m_sql", name="sql.mp4", path=str(d / "source.mp4"))
    a = jobs.run_inline(ingest, pid, "m_sql", str(d / "source.mp4"))
    p["tracks"]["main"]["clips"] = [make_clip(a)]
    storage.save_project(p)
    r = jobs.run_inline(run_ops, pid, storage.full_project(pid), [{"op": "sql_reel", "args": {
        "question": "Total salary per department?", "tables": [{"name": "employees", "csv": SQL_TABLE}],
        "query": SQL_QUERY, "challenge": "Who has the highest salary in each department?",
        "handle": "@sqlreel", "script": SCRIPT}}])
    storage.save_project(r["project"])
    q = storage.full_project(pid)
    # shown by pytest when a timing test fails (speech recognition differs a little between CPUs)
    print("log:", r["log"])
    print("words:", [(w["text"], round(w["start"], 2)) for w in map_words(q)])
    print("events:", resolve_events(q), "total:", total_duration(q))
    return q, r["log"]


def test_script_captions_on_telugu_speech(sql_project):
    p, log = sql_project
    lines = p["script"]["lines"]
    assert not lines[0]["spoken"]  # the [card] hook
    spoken = [ln for ln in lines if ln["spoken"]]
    assert len(spoken) >= 7, log
    starts = [ln["start"] for ln in spoken]
    assert starts == sorted(starts)
    assert p["workbench"]["hook"].startswith("SQL interview")  # unspoken opening line → on the question card
    words = map_words(p)
    assert any(w["hl"] and w["text"].upper() == "GROUP" for w in words)
    assert any(is_telugu(w["text"]) for w in words) and all(w["text"].strip() for w in words)


def test_workbench_events_follow_speech(sql_project):
    p, _ = sql_project
    e = resolve_events(p)
    total = total_duration(p)
    assert 2.5 <= e["card_end"] < e["type_start"] < e["type_end"] < e["execute"] < e["outro"] < total
    assert e["tables"][0] >= e["card_end"] - 0.01
    kinds = {(h["kind"], h.get("text") or h.get("column")) for h in e["highlights"]}
    assert ("column", "department") in kinds and ("keyword", "GROUP BY") in kinds
    assert e["grow"] and e["challenge"] and e["challenge"] < e["outro"]
    assert p["workbench"]["result"]["rows"]


def test_layout_natural_look_and_outro(sql_project):
    p, _ = sql_project
    clips = p["tracks"]["main"]["clips"]
    assert clips[0]["transform"]["fit"] == "panel" and clips[-1]["transform"]["fit"] == "fill"
    assert all(c["color"]["look"] == "none" and not c["color"]["auto"] and c["color"]["sharpen"] == 0 for c in clips)
    assert all(c["background"]["mode"] == "none" for c in clips)
    assert any(e["type"] == "zoomIn" for e in p["tracks"]["effects"]["items"])
    assert p["audio"]["voice"]["preset"] == "reel" and p["audio"]["normalize"]["target"] == -14


def test_workbench_draws_every_state(sql_project):
    p, _ = sql_project
    wb = Workbench(p)
    e = wb.ev
    for t in (0.0, e["card_end"] + 0.5, (e["type_start"] + e["type_end"]) / 2, e["grow"][0][0] + 0.6,
              e["execute"] - 0.3, e["execute"] + 1.0, e["challenge"] + 0.6, e["outro"] + 0.25, e["outro"] + 1.5):
        img = wb.frame(t)
        assert img.size == (1080, 1920) and img.mode == "RGBA"
        a = np.asarray(img)[..., 3]
        if t < e["outro"]:
            # face panel clear (the Workbench grows up to 35% while explaining), Workbench opaque
            assert a[:660].max() == 0 and a[800:].min() == 255
    assert wb.typed((e["type_start"] + e["type_end"]) / 2) < len(wb.query) == wb.typed(e["type_end"] + 0.1)


def test_exact_frames_show_card_and_result(sql_project):
    p, _ = sql_project
    e = resolve_events(p)
    f0 = np.asarray(Image.open(io.BytesIO(ex.render_frame(p["id"], p, 0.0, 360))))
    fr = np.asarray(Image.open(io.BytesIO(ex.render_frame(p["id"], p, e["execute"] + 1.2, 360))))
    h = f0.shape[0]
    # bottom 60% is the dark Workbench, top 40% the video
    assert f0[int(h * 0.5):int(h * 0.8)].mean() < 90 and f0[: int(h * 0.38)].mean() > 60
    assert np.abs(f0.astype(int) - fr.astype(int))[int(h * 0.45):].mean() > 3  # card vs result grid


def test_export_with_cover_and_qc(sql_project):
    p, _ = sql_project
    res = jobs.run_inline(ex.export, p["id"], p, {"preset": "reel", "resolution": "720p", "quality": "draft"})
    out = storage.exports_dir(p["id"]) / res["file"]
    info = ffutil.probe(out)
    assert (info["width"], info["height"]) == (720, 1280)
    assert res["cover"] and (storage.exports_dir(p["id"]) / res["cover"].rsplit("/", 1)[1]).is_file()
    checks = {c["name"]: c for c in res["qc"]["checks"]}
    for name in ("Format", "Duration", "No black space", "Loudness", "Captions in sync", "Caption layout"):
        assert checks[name]["status"] == "ok", checks[name]
    assert "#sql" in res["caption"]


def test_retake_op_and_review_sheet(sql_project):
    p, _ = sql_project
    r = jobs.run_inline(run_ops, p["id"], copy.deepcopy(p), [{"op": "check_retakes"}])
    assert isinstance(r["project"]["review"]["retakes"], list)
    from app.render.sheets import review_sheet, review_times
    pts = review_times(p)
    assert len(pts) >= 8 and pts[0][1] == "cover"
    res = jobs.run_inline(review_sheet, p["id"], p, storage.cache_dir(p["id"]))
    assert (storage.cache_dir(p["id"]) / "review.jpg").is_file() and res["count"] == len(pts)


# ---------------------------------------------------------------- extras

def test_extras_on_by_default(sql_project):
    p, log = sql_project
    x = p["workbench"]["extras"]
    assert x["voiceDenoise"] == "ai" and p["audio"]["voice"]["denoise"] == "ai"
    floats = [t for t in p["tracks"]["text"]["items"] if t.get("auto") == "sql_reel"]
    assert {t["text"] for t in floats} >= {"GROUP BY"}  # the explained keywords float above the head
    e = resolve_events(p)
    assert all(t["start"] < e["outro"] for t in floats)
    assert any(ef["type"] == "punchIn" for ef in p["tracks"]["effects"]["items"])
    assert any(s["shape"] == "arrow" for s in p["tracks"]["stickers"]["items"])
    assert p["captions"]["style"]["animation"] == "pop" and p["captions"]["style"]["position"] == 0.87
    # face-changing extras stay off
    assert all(c["color"]["denoise"] == 0 and c["background"]["mode"] == "none" for c in p["tracks"]["main"]["clips"])


def test_sound_effects_follow_the_workbench(sql_project):
    from app.render.workbench import sfx, sfx_events
    p, _ = sql_project
    wb = Workbench(p)
    ev = sfx_events(wb, 0, 1e9)
    kinds = [k for _, k in ev]
    assert kinds.count("click") == 1 and kinds.count("row") == len(p["workbench"]["result"]["rows"])
    keys = [t for t, k in ev if k == "key"]
    assert keys and wb.ev["type_start"] <= keys[0] and keys[-1] <= wb.ev["type_end"] + 0.1
    wav = sfx(p, storage.cache_dir(p["id"]), 0, total_duration(p))
    a = ffutil.decode_audio(str(wav), sr=16000)
    t_click = wb.ev["execute"]
    assert np.abs(a[int(t_click * 16000): int((t_click + 0.05) * 16000)]).max() > 0.1
    assert np.abs(a[: int(1.0 * 16000)]).max() == 0  # silent during the question card


def test_extras_can_be_turned_off(sql_project):
    p, _ = sql_project
    off = {"voiceDenoise": "light", "floatingKeywords": False, "punchIns": False, "stickers": False,
           "transitions": False, "sfx": False, "captionAnimation": "phrase", "captionStyle": "subtitle"}
    r = jobs.run_inline(run_ops, p["id"], copy.deepcopy(p), [{"op": "sql_reel", "args": {"extras": off}}])
    q = r["project"]
    assert not [t for t in q["tracks"]["text"]["items"] if t.get("auto") == "sql_reel"]
    assert not [e for e in q["tracks"]["effects"]["items"] if e["type"] == "punchIn"]
    assert not [s for s in q["tracks"]["stickers"]["items"] if s.get("auto") == "sql_reel"]
    assert all(not c.get("transition") for c in q["tracks"]["main"]["clips"])
    assert q["workbench"]["sfx"] is False and q["audio"]["voice"]["denoise"] == "light"
    assert q["captions"]["style"]["preset"] == "subtitle" and q["captions"]["style"]["animation"] == "phrase"
    assert q["workbench"]["query"] == p["workbench"]["query"]  # rebuild keeps the template content
