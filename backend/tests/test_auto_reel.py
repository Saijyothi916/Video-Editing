"""Auto Reel: video + optional voice recording / script / instruction → captions and suitable animations."""
from __future__ import annotations

import io
import shutil

import numpy as np
import pytest
from PIL import Image

from app import jobs, storage
from app.assistant.auto_reel import plan_animations
from app.assistant.ops import run_ops
from app.render import export as ex
from app.render.fxbake import plan_for
from app.render.timeline import map_words, total_duration


def words(text: str, step: float = 0.35, hl: set[str] = frozenset()):
    return [{"text": w, "start": 0.5 + i * step, "end": 0.5 + i * step + 0.3, "hl": w.strip(",.").lower() in hl}
            for i, w in enumerate(text.split())]


SPEECH = ("Hello everyone, here are my growth secrets. First, post consistently every day. Second, use captions "
          "on every video. Third, reply to comments. That is the whole plan, it is really simple and it works. "
          "With it I grew to 10K followers in one year, it was slow at the start but it worked. "
          "Keep it honest and real with your people. Don't buy followers ever. That is all for today, my friends, see you soon. "
          "Follow me for more and comment YES below")


def test_plan_picks_effects_for_what_is_said():
    w = words(SPEECH, hl={"secrets", "captions"})
    total = w[-1]["end"] + 1.0
    fx = plan_animations(w, total, "lots")
    names = [f["fx"] for f in fx]
    assert "todo" in names and "liquid-glass-graph" in names and "reject-stamp" in names
    todo = next(f for f in fx if f["fx"] == "todo")
    assert todo["text"].split("|")[0].lower().startswith("post consistently")
    ticks = [float(t) for t in todo["opts"]["ticks"].split("|")]
    assert len(ticks) == 3 and ticks == sorted(ticks)
    graph = next(f for f in fx if f["fx"] == "liquid-glass-graph")
    assert graph["opts"]["to"] == "10K"
    # never overlapping, inside the video
    spans = sorted((f["start"], f["start"] + f["duration"]) for f in fx)
    assert all(b <= c for (_, b), (c, _) in zip(spans, spans[1:]))
    assert all(0 < a and b < total for a, b in spans)


def test_amount_controls_density():
    w = words(SPEECH, hl={"secrets", "captions", "followers", "reach"})
    total = w[-1]["end"] + 1.0
    n = {a: len(plan_animations(w, total, a)) for a in ("none", "few", "some", "lots")}
    assert n["none"] == 0 and 1 <= n["few"] <= n["some"] <= n["lots"]


def test_tick_times_follow_the_bake_window():
    plan = plan_for([{"fx": "todo", "start": 10.0, "duration": 5.0, "text": "a|b", "opts": {"ticks": "11.0|13.5"}},
                     {"fx": "tap", "start": 20.0, "duration": 2.0, "opts": {"at": 20.8}}], 9.0)
    assert plan[0]["ticks"] == "2.000|4.500" and plan[1]["at"] == pytest.approx(11.8)


@pytest.fixture(scope="module")
def auto_project(media):
    from app.media.ingest import ingest
    p = storage.create_project("auto", "16:9")
    pid = p["id"]
    for name in ("green", "speech"):
        aid = f"m_{name}"
        d = storage.media_dir(pid, aid)
        dst = d / f"source{media[name].suffix}"
        shutil.copy(media[name], dst)
        storage.update_asset(pid, aid, id=aid, name=media[name].name, path=str(dst))
        jobs.run_inline(ingest, pid, aid, str(dst))
    r = jobs.run_inline(run_ops, pid, storage.full_project(pid), [{"op": "auto_reel", "args": {
        "video": "m_green", "audio": "m_speech", "amount": "lots",
        "prompt": "make it energetic with neon captions"}}])
    storage.save_project(r["project"])
    return storage.full_project(pid), r["log"]


def test_voice_recording_becomes_the_reel_sound_and_captions(auto_project):
    p, log = auto_project
    clip = p["tracks"]["main"]["clips"][0]
    a = p["assets"][clip["assetId"]]
    assert a.get("voiceover") == {"video": "m_green", "audio": "m_speech"} and a["hasAudio"]
    assert p["settings"]["aspect"] == "9:16" and p["captions"]["enabled"]
    text = " ".join(w["text"].lower() for w in map_words(p))
    assert "instagram" in text and "captions" in text, log
    assert p["captions"]["style"]["preset"] == "neon", log  # from the instruction
    assert p["audio"]["normalize"]["target"] == -14


def test_animations_are_added_and_render(auto_project):
    p, log = auto_project
    fx = [x for x in p["tracks"]["fx"]["items"] if x.get("auto") == "auto_reel"]
    assert fx, log
    assert {x["fx"] for x in fx} & {"todo", "backdrop-word", "spotlight", "lean-in"}, fx
    assert any("Animations:" in m for m in log)
    x = fx[0]
    t = x["start"] + x["duration"] * 0.6
    on = np.asarray(Image.open(io.BytesIO(ex.render_frame(p["id"], p, t, 360))).convert("RGB")).astype(int)
    q = {**p, "tracks": {**p["tracks"], "fx": {**p["tracks"]["fx"], "items": []}}}
    off = np.asarray(Image.open(io.BytesIO(ex.render_frame(p["id"], q, t, 360))).convert("RGB")).astype(int)
    assert np.abs(on - off).mean() > 1.0
    assert total_duration(p) > 5


def test_needs_a_video():
    p = storage.create_project("empty", "9:16")
    with pytest.raises(ValueError, match="video"):
        jobs.run_inline(run_ops, p["id"], storage.full_project(p["id"]), [{"op": "auto_reel"}])


# ---------------------------------------------------------------- topics, styles, music (TEST 2–5)

from app.assistant.auto_reel import STYLES, topic_candidates  # noqa: E402
from app.audio.music import MOODS, make_bed  # noqa: E402
from app.captions.fonts import is_telugu  # noqa: E402
from app.fx import catalog as fxcat, engine as fxengine  # noqa: E402
from app.fx.edu import EDU, join_rows  # noqa: E402


def test_topics_become_explainer_cards():
    w = words("today an inner join of employees and departments then a left join . every campaign has an ad set "
              "and an ad . choose the objective leads . location hyderabad with a 15 km radius . "
              "check the ctr and your roas and cpc and the funnel", step=0.4)
    cands = topic_candidates(w, w[-1]["end"] + 1)
    c = {x[3]["fx"]: x[3] for x in cands}
    assert [x[3]["opts"]["type"] for x in cands if x[3]["fx"] == "sql-join"] == ["inner", "left"]
    assert {"ads-structure", "ads-objective", "ads-location", "ctr-funnel", "roas", "metric-card", "ads-funnel"} <= set(c)
    assert c["ads-objective"]["opts"]["selected"] == "Leads"
    assert c["ads-location"]["opts"] == {"level": "city", "radius": "15"}
    picked = plan_animations(w, w[-1]["end"] + 1, "lots")
    assert picked and all("alts" in f for f in picked)
    assert any(f["fx"] == "sql-join" for f in picked)


def test_join_logic_matches_sql():
    a = (["id", "name", "dept_id"], [["1", "Ravi", "10"], ["2", "Anu", "20"], ["3", "Kiran", "30"]])
    b = (["dept_id", "dept"], [["10", "Sales"], ["20", "IT"], ["40", "HR"]])
    _, inner, _ = join_rows(a, b, "dept_id", "inner")
    _, left, _ = join_rows(a, b, "dept_id", "left")
    _, full, _ = join_rows(a, b, "dept_id", "full")
    assert [r[1] for r in inner] == ["Ravi", "Anu"]
    assert left[-1] == ["3", "Kiran", "30", "NULL"]
    assert len(full) == 4 and full[-1][-1] == "HR"


def test_every_new_card_is_in_the_categorised_library():
    cat = {e["fx"]: e for e in fxcat.catalog()}
    for name in EDU:
        assert name in fxengine.EFFECTS and name in cat and cat[name]["category"] != "More effects"
    assert all("opacity" in e["options"] and "speed_x" in e["options"] for e in cat.values())
    assert len(STYLES) == 10


def test_music_bed_every_mood(tmp_path):
    for mood in MOODS:
        f = make_bed(str(tmp_path / f"{mood}.wav"), 6, mood)
        x = np.frombuffer(open(f, "rb").read()[44:], np.int16)
        assert len(x) > 44100 * 2 * 5 and 3000 < np.abs(x).max() <= 32767


def test_explainer_cards_render(media, tmp_path):  # TEST 5 for the new cards (test_fx covers the 51)
    src = tmp_path / "v.mp4"
    import subprocess
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(media["talk"]), "-t", "4", "-vf",
                    "crop=405:720:740:0,scale=540:960", str(src)], check=True)
    for name in [n for n in EDU if n != "ai-image"]:   # ai-image needs a picture: tests/test_ai_visuals.py
        out = tmp_path / f"{name}.png"
        fxengine.run(str(src), str(out), [{"fx": name, "start": 0.0, "end": 3.5}], 540, stills=["2.8"])
        im = np.asarray(Image.open(out).convert("RGB")).astype(int)
        fxengine.run(str(src), str(tmp_path / "none.png"), [{"fx": "moody", "start": 9, "end": 9.5}], 540, stills=["2.8"])
        base = np.asarray(Image.open(tmp_path / "none.png").convert("RGB")).astype(int)
        assert np.abs(im - base).mean() > 4, name


def _lesson(media, name, wav, **args):
    from app.media.ingest import ingest
    p = storage.create_project(name, "9:16")
    pid = p["id"]
    for key, src in (("v", media["talk"]), ("a", wav)):
        aid = f"m_{key}"
        d = storage.media_dir(pid, aid)
        dst = d / f"source{src.suffix}"
        shutil.copy(src, dst)
        storage.update_asset(pid, aid, id=aid, name=src.name, path=str(dst))
        jobs.run_inline(ingest, pid, aid, str(dst))
    r = jobs.run_inline(run_ops, pid, storage.full_project(pid), [{"op": "auto_reel", "args": {
        "video": "m_v", "audio": "m_a", **args}}])
    return r["project"], r["log"]


def test_sql_lesson_gets_the_join_animation(media):  # TEST 2
    p, log = _lesson(media, "sql lesson", media["joinspeech"], edit_style="sql")
    fx = [x for x in p["tracks"]["fx"]["items"] if x.get("auto") == "auto_reel"]
    assert any(x["fx"] == "sql-join" and x["opts"]["type"] == "inner" for x in fx), log
    assert p["captions"]["style"]["preset"] == "sqlreel"
    assert not [e for e in p["tracks"]["effects"]["items"] if e.get("type") == "zoomIn" and e.get("auto")], "no zooms"
    music = [c for c in p["tracks"]["audio"]["clips"] if c.get("role") == "music"]
    assert music and music[0]["duck"] and music[0]["volume"] <= 0.15


def test_meta_ads_lesson_gets_structure_objective_location(media):  # TEST 3
    p, log = _lesson(media, "ads lesson", media["adsspeech"], edit_style="meta-ads", amount="lots")
    fx = {x["fx"]: x for x in p["tracks"]["fx"]["items"] if x.get("auto") == "auto_reel"}
    assert {"ads-structure", "ads-objective", "ads-location"} <= set(fx), log
    assert fx["ads-objective"]["opts"]["selected"] == "Leads"
    assert fx["ads-location"]["opts"]["level"] == "city"
    sfx = [c for c in p["tracks"]["audio"]["clips"] if c.get("role") == "sfx"]
    assert len(sfx) >= 3 and all(not c["duck"] for c in sfx), log            # earshot sounds on the cards
    starts = {round(c["start"], 2) for c in sfx}
    assert all(any(abs(s - (x["start"] + 0.05)) < 0.02 for s in starts) for x in fx.values() if x["fx"].startswith("ads-"))
    x = fx["ads-location"]
    p["assets"] = storage.load_assets(p["id"])
    t = x["start"] + x["duration"] * 0.8
    on = np.asarray(Image.open(io.BytesIO(ex.render_frame(p["id"], p, t, 360))).convert("RGB")).astype(int)
    q = {**p, "tracks": {**p["tracks"], "fx": {**p["tracks"]["fx"], "items": []}}}
    off = np.asarray(Image.open(io.BytesIO(ex.render_frame(p["id"], q, t, 360))).convert("RGB")).astype(int)
    assert np.abs(on - off).mean() > 3


def test_telugu_subtitles_stay_in_telugu_script(media):  # TEST 4
    from app.media.ingest import ingest
    p = storage.create_project("telugu", "9:16")
    pid = p["id"]
    d = storage.media_dir(pid, "m_te")
    shutil.copy(media["sql"], d / "source.mp4")
    storage.update_asset(pid, "m_te", id="m_te", name="sqltalk.mp4", path=str(d / "source.mp4"))
    jobs.run_inline(ingest, pid, "m_te", str(d / "source.mp4"))
    # the small test model cannot read espeak Telugu, so the exact-wording path is tested: your script in Telugu
    # script, timed to the speech (with STUDIO_WHISPER_MODEL=medium the speech itself is transcribed in Telugu)
    from tests.fixtures import SQL_SCRIPT
    r = jobs.run_inline(run_ops, pid, storage.full_project(pid), [{"op": "auto_reel", "args": {
        "video": "m_te", "language": "te", "edit_style": "sql", "cut_pauses": False, "script": "\n".join(SQL_SCRIPT)}}])
    p = r["project"]
    ws = map_words(p)
    te = [w for w in ws if is_telugu(w["text"])]
    assert len(te) >= len(ws) * 0.4, [w["text"] for w in ws][:20]   # Telugu script, not Roman Telugu
    assert all(w["end"] > w["start"] for w in ws) and ws == sorted(ws, key=lambda w: w["start"])
    assert ws[-1]["end"] <= total_duration(p) + 0.05
    assert "".join(w["text"] for w in ws).replace(" ", "") in "".join(SQL_SCRIPT).replace(" ", "").replace(",", "").replace(".", "") or \
        all(any(w["text"].strip(",.?") in ln for ln in SQL_SCRIPT) for w in ws)   # your exact words, nothing invented


def test_sound_effect_library():
    from app.audio import sfx_library as sl
    cat = sl.catalog()
    assert len(cat) >= 20 and all((sl.DIR / f"{x['name']}.ogg").is_file() for x in cat)
    assert set(sl.FX_SOUND.values()) <= {x["name"] for x in cat}
    p = storage.create_project("sfx", "9:16")
    a = sl.ensure_asset(p["id"], "pop")
    assert a["status"] == "ready" and a["hasAudio"] and 0.05 < a["duration"] < 2
    assert sl.ensure_asset(p["id"], "pop")["id"] == a["id"]   # imported once
    c = sl.clip(a, 1.5)
    assert c["role"] == "sfx" and c["start"] == 1.5 and not c["duck"]
    with pytest.raises(ValueError):
        sl.ensure_asset(p["id"], "nope")


# ---------------------------------------------------------------- the one START box

from app.assistant.auto_reel import infer_settings  # noqa: E402


def test_start_box_reads_the_text():
    s = infer_settings("make an sql joins video for youtube with neon captions")
    assert (s["edit_style"], s["format"], s["is_script"]) == ("sql", "16:9", False)
    s = infer_settings("ఈ రోజు మనం SQL లో GROUP BY నేర్చుకుందాం.")
    assert (s["language"], s["is_script"]) == ("te", True)
    s = infer_settings("Meta ads basics.\nEvery ad has a campaign.\nThen an ad set and an ad.")
    assert (s["edit_style"], s["is_script"]) == ("meta-ads", True)
    assert infer_settings("")["edit_style"] == "educational"


def test_text_alone_makes_a_text_video():
    p = storage.create_project("text only", "9:16")
    text = ("Every Meta ad has three levels.\nThe campaign holds the objective, like leads.\n"
            "The ad set picks the location, Hyderabad with a radius.\nWatch your CTR and your ROAS.")
    r = jobs.run_inline(run_ops, p["id"], storage.full_project(p["id"]), [{"op": "auto_reel", "args": {"prompt": text}}])
    q, log = r["project"], r["log"]
    q["assets"] = storage.load_assets(p["id"])
    assert q["settings"]["aspect"] == "9:16" and q["autoReel"]["textVideo"] and q["autoReel"]["style"] == "meta-ads"
    ws = map_words(q)
    assert " ".join(w["text"] for w in ws) == " ".join(text.split())          # your exact words, in order
    assert all(b["start"] >= a["end"] - 1e-6 for a, b in zip(ws, ws[1:]))
    fx = [x["fx"] for x in q["tracks"]["fx"]["items"]]
    assert {"ads-objective", "ads-location"} & set(fx), log
    assert any(c.get("role") == "music" for c in q["tracks"]["audio"]["clips"])
    t = ws[len(ws) // 2]["start"] + 0.1
    a = np.asarray(Image.open(io.BytesIO(ex.render_frame(q["id"], q, t, 360))).convert("RGB")).astype(int)
    q2 = {**q, "captions": {**q["captions"], "enabled": False}}
    b = np.asarray(Image.open(io.BytesIO(ex.render_frame(q["id"], q2, t, 360))).convert("RGB")).astype(int)
    assert np.abs(a - b).mean() > 0.5                                         # the text is on screen


def test_short_instruction_without_footage_asks_for_it():
    p = storage.create_project("nothing", "9:16")
    with pytest.raises(ValueError, match="Attach"):
        jobs.run_inline(run_ops, p["id"], storage.full_project(p["id"]), [{"op": "auto_reel", "args": {"prompt": "make it nice"}}])


def test_one_box_splits_instructions_from_script():
    from app.assistant.auto_reel import split_text
    t = "Energetic SQL reel, neon captions\nScript:\n[card] Hook line\nFirst spoken line.\nSecond spoken line."
    assert split_text(t) == ("Energetic SQL reel, neon captions", "[card] Hook line\nFirst spoken line.\nSecond spoken line.")
    assert split_text("Instructions: neon captions\nLine one.\nLine two.") == ("neon captions", "Line one.\nLine two.")
    assert split_text("make it energetic\nOne.\nTwo.\nThree.") == ("make it energetic", "One.\nTwo.\nThree.")
    assert split_text("make it nice")[0] == ""
    s = infer_settings(t)
    assert s["instructions"].startswith("Energetic") and s["script_lines"] == 3 and s["edit_style"] == "sql"


def test_instruction_line_never_reaches_the_screen():
    p = storage.create_project("split", "9:16")
    text = ("Use neon captions please\nScript:\nSQL joins in one minute.\nAn inner join keeps the rows that match.\n"
            "A left join keeps every row from the left table.")
    r = jobs.run_inline(run_ops, p["id"], storage.full_project(p["id"]), [{"op": "auto_reel", "args": {"prompt": text}}])
    q = r["project"]
    shown = " ".join(w["text"] for w in map_words(q)).lower()
    assert "neon" not in shown and "please" not in shown and "inner join keeps" in shown
    assert q["captions"]["style"]["preset"] == "neon" or "neon" in " ".join(r["log"]).lower()
