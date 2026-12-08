r"""
Generate studio_api/video/zh_t2s.json — the character table that writes
Chinese transcripts in Simplified characters (S4 review §4).

Whisper writes Mandarin in Traditional characters much of the time (on
FLEURS cmn_hans_cn, whisper_base: most of its output). Steering it with a
Simplified initial prompt was measured and rejected: it made the model skip
whole sentences (2–3 of 100 FLEURS clips mostly lost). Converting the text
afterwards loses nothing and keeps every word timestamp, because the table
maps one character to one character.

Source: Windows' own conversion (LCMapStringEx, LCMAP_SIMPLIFIED_CHINESE) for
every CJK Unified Ideograph (incl. Extension A and the compatibility block),
then OVERRIDES for common characters Windows leaves or maps wrongly, and
KEEP for characters that are also normal Simplified characters with their
own meaning (著名, 瞭望 …), so converting them would introduce errors. A
character-level table cannot resolve every phrase-dependent case; those are
rare in Whisper's output and listed in docs/PHASE3_REPORT.md.

Windows only (the generator); the JSON it writes is committed and used on
any platform. Run:  .venv\Scripts\python tools\gen_zh_t2s.py
"""
import ctypes
import json
import sys
from ctypes import wintypes
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "studio_api" / "video" / "zh_t2s.json"
RANGES = ((0x3400, 0x4DC0), (0x4E00, 0xA000), (0xF900, 0xFB00))
OVERRIDES = {"後": "后", "於": "于", "麽": "么", "麼": "么", "爲": "为", "衆": "众", "鍾": "钟"}
KEEP = set("著瞭乾藉徵夥")
LCMAP_SIMPLIFIED_CHINESE = 0x02000000


def windows_table() -> dict:
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    f = k.LCMapStringEx
    f.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.LPCWSTR, ctypes.c_int, wintypes.LPWSTR, ctypes.c_int,
                  ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    out = {}
    buf = ctypes.create_unicode_buffer(8)
    for a, b in RANGES:
        for cp in range(a, b):
            c = chr(cp)
            n = f("zh-CN", LCMAP_SIMPLIFIED_CHINESE, c, 1, buf, len(buf), None, None, None)
            s = buf.value[:n]
            if len(s) == 1 and s != c:
                out[c] = s
    return out


def main() -> int:
    if sys.platform != "win32":
        print("the generator needs Windows (LCMapStringEx)", file=sys.stderr)
        return 1
    table = windows_table()
    table.update(OVERRIDES)
    for c in KEEP:
        table.pop(c, None)
    OUT.write_text(json.dumps(dict(sorted(table.items())), ensure_ascii=False, separators=(",", ":")) + "\n",
                   encoding="utf-8")
    print(f"{len(table)} characters → {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
