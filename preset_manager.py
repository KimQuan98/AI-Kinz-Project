"""
Preset management: built-in templates + user-defined presets stored in ~/.aikinz/presets.json
"""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional


_DEFAULT_PRESETS: Dict[str, Dict[str, Any]] = {
    "YouTube Ready": {
        "description":       "Optimised for YouTube upload (16:9, loud-normalised, silence cut)",
        "media_type":        "video",
        "remove_silence":    True,
        "normalize_audio":   True,
        "reduce_noise":      False,
        "auto_white_balance": True,
        "stabilize":         False,
        "face_blur":         False,
        "add_subtitles":     False,
        "auto_crop":         True,
        "aspect_ratio":      "16:9",
        "output_format":     "MP4",
        "remove_background": False,
        "auto_retouch":      False,
        "upscale":           False,
    },
    "Instagram Reels": {
        "description":       "Vertical 9:16 for Instagram / TikTok",
        "media_type":        "video",
        "remove_silence":    True,
        "normalize_audio":   True,
        "reduce_noise":      False,
        "auto_white_balance": True,
        "stabilize":         True,
        "face_blur":         False,
        "add_subtitles":     False,
        "auto_crop":         True,
        "aspect_ratio":      "9:16",
        "output_format":     "MP4",
        "remove_background": False,
        "auto_retouch":      False,
        "upscale":           False,
    },
    "Product Photo": {
        "description":       "Clean product shot with background removed (square)",
        "media_type":        "image",
        "auto_white_balance": True,
        "remove_background": True,
        "auto_retouch":      False,
        "auto_crop":         True,
        "aspect_ratio":      "1:1",
        "output_format":     "PNG",
        "upscale":           False,
        "face_blur":         False,
    },
    "Portrait Retouch": {
        "description":       "Auto-retouch portrait photo (4:5 ratio, JPEG)",
        "media_type":        "image",
        "auto_white_balance": True,
        "auto_retouch":      True,
        "auto_crop":         True,
        "aspect_ratio":      "4:5",
        "output_format":     "JPEG",
        "upscale":           False,
        "remove_background": False,
        "face_blur":         False,
    },
    "Privacy Mode": {
        "description":       "Blur all detected faces in video or image",
        "media_type":        "both",
        "face_blur":         True,
        "auto_white_balance": False,
        "remove_silence":    False,
        "normalize_audio":   False,
        "auto_crop":         False,
        "output_format":     "MP4",
        "remove_background": False,
        "auto_retouch":      False,
        "upscale":           False,
    },
    "Audio Cleanup": {
        "description":       "Denoise + loudness-normalise audio only",
        "media_type":        "video",
        "normalize_audio":   True,
        "reduce_noise":      True,
        "output_format":     "MP3",
    },
    "Custom": {
        "description":       "Start from scratch — all features off",
        "media_type":        "both",
        "remove_silence":    False,
        "normalize_audio":   False,
        "reduce_noise":      False,
        "auto_white_balance": False,
        "stabilize":         False,
        "face_blur":         False,
        "add_subtitles":     False,
        "auto_crop":         False,
        "aspect_ratio":      "16:9",
        "output_format":     "MP4",
        "remove_background": False,
        "auto_retouch":      False,
        "upscale":           False,
    },
}


class PresetManager:

    def __init__(self):
        self._user_path = Path.home() / ".aikinz" / "presets.json"
        self._user_path.parent.mkdir(parents=True, exist_ok=True)
        self._user: Dict[str, Dict] = self._load()

    # ── public ────────────────────────────────────────────────

    def names(self) -> List[str]:
        return list(_DEFAULT_PRESETS) + [k for k in self._user if k not in _DEFAULT_PRESETS]

    def get(self, name: str) -> Optional[Dict[str, Any]]:
        return dict(self._user.get(name) or _DEFAULT_PRESETS.get(name) or {})

    def save(self, name: str, settings: Dict[str, Any]):
        self._user[name] = dict(settings)
        self._persist()

    def delete(self, name: str) -> bool:
        if name in self._user:
            del self._user[name]
            self._persist()
            return True
        return False

    def is_builtin(self, name: str) -> bool:
        return name in _DEFAULT_PRESETS

    # ── internals ─────────────────────────────────────────────

    def _load(self) -> Dict:
        if self._user_path.exists():
            try:
                return json.loads(self._user_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {}

    def _persist(self):
        self._user_path.write_text(
            json.dumps(self._user, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
