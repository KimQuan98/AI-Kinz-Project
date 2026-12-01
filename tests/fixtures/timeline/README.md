# Shared timeline fixtures

One JSON file per case, used by **both** test suites so the browser editor and the server agree:

- `tests/test_video_timeline.py` (pytest) runs every file through `studio_api/video/timeline.py`.
- The frontend timeline tests (vitest, Phase 3 M3) load the same files.

Each file has:
- `description`: what the case shows.
- `media`: facts for the media ids it uses.
- `timeline`: the document.
- `expect`: one of two shapes.
  - Valid case: `{valid: true, duration_us, frames?, transition?, warnings}`. `frames` gives `[S, E)` per clip, on the sequence frame grid.
  - Invalid case: `{valid: false, path_contains?, message_contains}`.

Frame maths: PHASE3_PLAN.md §4.2.1.
