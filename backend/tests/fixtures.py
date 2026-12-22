"""Generate deterministic test media with ffmpeg + espeak-ng.

talk.mp4   1280x720 30fps: a real face (tests/assets/face.jpg) placed off-centre and
           tilted 4°, with synthetic speech containing long pauses and background hiss.
music.wav  20 s two-tone bed.
green.mp4  green-screen clip with a moving box (for chroma key).
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

FACE = Path(__file__).resolve().parent / "assets" / "face.jpg"  # 180x320 face tile
OUT = Path(__file__).resolve().parent / "media"

SCRIPT = [
    "Hello everyone. Today I will show you three simple tips to grow your Instagram.",
    "First, post consistently every single day.",
    "Second, use captions on every video. Captions keep people watching.",
]


# Telugu-English SQL explainer (espeak-ng Telugu voice), for the SQL Reel template.
SQL_SCRIPT = [
    "ఈ రోజు మనం SQL లో GROUP BY నేర్చుకుందాం.",
    "employees table లో department మరియు salary columns ఉన్నాయి.",
    "ప్రతి department కి total salary కావాలి.",
    "SELECT department, SUM salary FROM employees GROUP BY department.",
    "GROUP BY ప్రతి department కి ఒక row ఇస్తుంది. SUM salary ని add చేస్తుంది.",
    "ఇప్పుడు execute చేద్దాం.",
    "ఇప్పుడు మీ వంతు. highest salary ఎవరిది?",
    "మీ answer ని comment చేయండి.",
]
SQL_TABLE = "id,name,department,salary\n1,Ravi,Sales,50000\n2,Anu,IT,70000\n3,Kiran,Sales,45000\n4,Divya,HR,40000\n5,Teja,IT,65000"
SQL_QUERY = "SELECT department, SUM(salary) AS total_salary\nFROM employees\nGROUP BY department;"


# English lessons for the Auto Reel topic tests: a SQL JOIN lesson and a Meta Ads lesson.
JOIN_SCRIPT = [
    "Today we learn SQL joins in a very simple way.",
    "We have an employees table and a departments table.",
    "An inner join keeps only the rows that match on the department id.",
    "So Ravi and Anu get their department names, and Kiran has no match.",
    "Comment JOIN if you want the left join next.",
]
ADS_SCRIPT = [
    "Let me show you how a Meta ad is built.",
    "Every ad has three levels: the campaign, the ad set, and the ad.",
    "In the campaign you choose the objective, for example leads.",
    "In the ad set you choose the location. Hyderabad with a ten km radius is much smaller than all of India.",
    "Then watch your CTR, the click through rate, and your ROAS, the return on ad spend.",
]


def _speech(lines, out, voice="en", rate="150", gap=0.5):
    parts = []
    for i, line in enumerate(lines):
        p = out.with_name(f"{out.stem}_{i}.wav")
        _run(["espeak-ng", "-v", voice, "-s", rate, "-w", str(p), line])
        parts.append(p)
    ins = sum((["-i", str(p)] for p in parts), [])
    pads = "".join(f"[{i}:a]aresample=48000,apad=pad_dur={gap}[p{i}];" for i in range(len(parts)))
    joined = "".join(f"[p{i}]" for i in range(len(parts)))
    _run(["ffmpeg", "-y", "-v", "error", *ins, "-filter_complex",
          f"{pads}{joined}concat=n={len(parts)}:v=0:a=1[a]", "-map", "[a]", str(out)])
    for p in parts:
        p.unlink(missing_ok=True)
    return out


def _run(args):
    subprocess.run(args, check=True, capture_output=True)


def build(force: bool = False) -> dict:
    OUT.mkdir(exist_ok=True)
    talk = OUT / "talk.mp4"
    if force or not talk.is_file():
        parts = []
        for i, line in enumerate(SCRIPT):
            p = OUT / f"line{i}.wav"
            _run(["espeak-ng", "-s", "150", "-w", str(p), line])
            parts.append(p)
        # speech with 1.6 s pauses between sentences + hiss
        inputs, filt = [], []
        for i, p in enumerate(parts):
            inputs += ["-i", str(p)]
            filt.append(f"[{i}:a]aresample=48000,apad=pad_dur=1.6[s{i}]")
        n = len(parts)
        filt.append("".join(f"[s{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1,volume=1.6[sp]")
        filt.append("anoisesrc=color=pink:amplitude=0.012:r=48000[nz]")
        filt.append("[sp][nz]amix=inputs=2:duration=first:normalize=0,aformat=channel_layouts=stereo[a]")
        _run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filt), "-map", "[a]",
              str(OUT / "speech.wav")])
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                    str(OUT / "speech.wav")], capture_output=True, text=True).stdout)
        # face tile (column 4, row 1 of the preview grid), off-centre, tilted, gentle handheld drift
        vf = ("[0:v]scale=405:720,setsar=1[face];"
              "color=c=0x6b5a48:s=1280x720:r=30[bg];"
              "[bg][face]overlay=x=760:y=0,rotate=4*PI/180:c=0x6b5a48,"
              "crop=1240:700:20+8*sin(t*3):10+5*cos(t*2.3),scale=1280:720,format=yuv420p[v]")
        _run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", "30", "-i", str(FACE),
              "-i", str(OUT / "speech.wav"), "-filter_complex", vf, "-map", "[v]", "-map", "1:a",
              "-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac",
              "-b:a", "192k", str(talk)])
        for p in parts:
            p.unlink(missing_ok=True)
    music = OUT / "music.wav"
    if force or not music.is_file():
        _run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
              "aevalsrc='0.3*sin(2*PI*220*t)*(0.6+0.4*sin(2*PI*0.5*t))|0.3*sin(2*PI*330*t)':s=48000:d=20",
              str(music)])
    green = OUT / "green.mp4"
    if force or not green.is_file():
        _run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x00d000:s=640x360:r=30:d=4",
              "-vf", "drawbox=x='100+40*t':y=100:w=160:h=160:color=red:t=fill,format=yuv420p",
              "-c:v", "libx264", "-preset", "veryfast", str(green)])
    sql = OUT / "sqltalk.mp4"
    if force or not sql.is_file():
        parts = []
        for i, line in enumerate(SQL_SCRIPT):
            p = OUT / f"sql{i}.wav"
            _run(["espeak-ng", "-v", "te", "-s", "140", "-w", str(p), line])
            parts.append(p)
        ins = sum((["-i", str(p)] for p in parts), [])
        pads = "".join(f"[{i}:a]apad=pad_dur=0.9[p{i}];" for i in range(len(parts)))
        joined = "".join(f"[p{i}]" for i in range(len(parts)))
        _run(["ffmpeg", "-y", "-v", "error", *ins, "-filter_complex",
              f"{pads}{joined}concat=n={len(parts)}:v=0:a=1,aresample=48000[a]", "-map", "[a]", str(OUT / "sqlspeech.wav")])
        for p in parts:
            p.unlink(missing_ok=True)
        # the face footage from talk.mp4, looped to the length of the speech
        _run(["ffmpeg", "-y", "-v", "error", "-stream_loop", "-1", "-i", str(talk), "-i", str(OUT / "sqlspeech.wav"),
              "-map", "0:v", "-map", "1:a", "-shortest", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
              "-c:a", "aac", "-b:a", "160k", str(sql)])
    lessons = {}
    for key, lines in (("joinspeech", JOIN_SCRIPT), ("adsspeech", ADS_SCRIPT)):
        f = OUT / f"{key}.wav"
        if force or not f.is_file():
            _speech(lines, f)
        lessons[key] = f
    return {"talk": talk, "music": music, "green": green, "speech": OUT / "speech.wav", "sql": sql, **lessons}


if __name__ == "__main__":
    print(build(force=True))
    assert shutil.which("espeak-ng")
