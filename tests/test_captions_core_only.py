"""M6 S2: captions work without the optional speech-to-text install
(PHASE3_M6_PLAN.md §9.4, §10.2 "Captions without ASR").

A child interpreter starts with -I (no user site, no current folder on the
path) and an import hook that makes every ASR package raise ImportError, with
an empty data folder (so an empty models folder). A negative control first
proves the hook blocks imports. Then, in that interpreter:
  * graphemes.count gives the shared corpus counts;
  * SRT/VTT import and export round-trip;
  * the ASS writer produces its golden file;
  * the capability report says transcription is Unavailable and captions are
    available.
(Cue generation from a stored transcript joins this test in S4, with the
generator.)

tools/check_core_install.py runs this same test in a fresh venv with only
requirements.txt and the hash-checked regex installed.
"""
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BLOCKED = ["faster_whisper", "ctranslate2", "av", "tokenizers", "huggingface_hub", "whisper", "torch"]

CHILD = textwrap.dedent(r"""
    import importlib.abc, json, sys
    ROOT, BLOCKED = sys.argv[1], json.loads(sys.argv[2])
    CANARY = "colorsys"                          # installed everywhere: proves the hook is effective

    class Block(importlib.abc.MetaPathFinder):
        def find_spec(self, name, path=None, target=None):
            if name.split(".")[0] in BLOCKED + [CANARY]:
                raise ImportError(f"{name} is blocked by the core-only caption test")
            return None

    sys.meta_path.insert(0, Block())
    out = {"blocked": {}}
    try:
        import colorsys  # noqa: F401
        out["canary_blocked"] = False
    except ImportError:
        out["canary_blocked"] = True
    for name in BLOCKED:
        try:
            __import__(name)
            out["blocked"][name] = False
        except ImportError:
            out["blocked"][name] = True
    sys.path.insert(0, ROOT)

    from pathlib import Path
    from studio_api.video import captions, graphemes, subtitles
    fix = Path(ROOT) / "tests" / "fixtures" / "captions"
    corpus = json.loads((fix / "grapheme_corpus.json").read_text(encoding="utf-8"))["cases"]
    out["grapheme_mismatches"] = [c["name"] for c in corpus if graphemes.count(c["text"]) != c["count"]]

    srt = "1\n00:00:01,010 --> 00:00:02,000\n<i>Hello</i>\n\n2\n00:00:03,000 --> 00:00:04,500\n中文\nline\n"
    parsed = subtitles.parse(srt.encode(), (30, 1))["cues"]
    back_vtt = subtitles.parse(subtitles.export_vtt(parsed).encode(), (30, 1))["cues"]
    back_srt = subtitles.parse(subtitles.export_srt(parsed)[0].encode(), (30, 1))["cues"]
    out["round_trip"] = parsed == back_vtt == back_srt and len(parsed) == 2

    style = {"font": "Inter", "size": 54, "color": "#FFCC00", "outline": "#102030", "outline_px": 3, "bold": True,
             "box": False, "box_color": "#000000", "box_opacity": 0.6, "position": "bottom", "margin_v": 60,
             "max_chars_per_line": 42}
    BS = chr(92)
    hostile = "{" + BS + "fs200}Hi " + BS + "N there {" + BS + "pos(0,0)} {" + BS + "fnArial}"
    texts = ["Hello", "Two\nlines", "Mixed 中文 text", hostile, "a" + BS + "b {c}"]
    track = {"style": style, "cues": [{"id": f"q_{i}", "start_us": i * 2_000_000,
                                       "end_us": i * 2_000_000 + 1_500_000, "text": t} for i, t in enumerate(texts)]}
    out["ass_golden"] = captions.write_ass(track, 1920, 1080) == (fix / "golden.ass").read_text(encoding="utf-8")

    from studio_api import capabilities
    caps = {c["id"]: c["status"] for c in capabilities.report(force=True)["capabilities"]}
    out["captions_cap"], out["transcription_cap"] = caps.get("captions"), caps.get("transcription")
    import studio_api.models as models
    out["models_empty"] = not any(models.models_dir().iterdir())
    out["asr_modules_loaded"] = sorted(m for m in sys.modules if m.split(".")[0] in BLOCKED)
    print("RESULT " + json.dumps(out))
""")


def run_core_only(python: str = sys.executable, tmp: Path = None) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    if tmp is not None:
        env["AIKINZ_DATA_DIR"] = str(tmp / "data")
    r = subprocess.run([python, "-I", "-c", CHILD, str(ROOT), json.dumps(BLOCKED)], capture_output=True,
                       text=True, encoding="utf-8", env=env, timeout=300)
    line = next((ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")), None)
    assert r.returncode == 0 and line, r.stdout[-2000:] + r.stderr[-3000:]
    return json.loads(line[7:])


def check(out: dict) -> None:
    assert out["canary_blocked"] is True, "the import hook does not block imports"
    assert all(out["blocked"].values()), out["blocked"]
    assert out["grapheme_mismatches"] == []
    assert out["round_trip"] is True
    assert out["ass_golden"] is True
    assert out["captions_cap"] == "available"
    assert out["transcription_cap"] == "missing"     # no verified model in this data folder
    assert out["models_empty"] is True
    assert out["asr_modules_loaded"] == []


def test_captions_work_in_a_core_only_interpreter(tmp_path):
    check(run_core_only(tmp=tmp_path))
