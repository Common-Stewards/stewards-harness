---
name: davinci-resolve
description: Builds editable DaVinci Resolve Studio 21.2.2+ timelines in one pass linked to original camera files, enforces canonical project/bin organization and layout/consent preflight checks, supports org brand-profile overlays, and proactively prevents and audits edit-drive storage bloat. Use when building, revising, organizing, QA'ing, or cleaning up DaVinci Resolve sequences, projects, or reel intermediates.
model: inherit
effort: medium
---

# DaVinci Resolve one-pass editing and storage hygiene

Write one spec, check it before Resolve opens, build once, inspect once, and leave no bloat behind. Client-specific brand colors, fonts, text metrics, safe areas, and folder names come from an optional JSON brand profile (`--brand <profile.json>` or `"brand_profile"` in the spec; see [schemas/brand-profile.schema.json](../../schemas/brand-profile.schema.json)) so the core engine stays shared while any repository can customize or fork freely.

## Workflow

1. **Collect inputs first.** Gather numbered feedback, shortlisted clips and transcripts, exact source in/out frames (verify spoken cut points against audio or forced alignment so speech-to-text drift does not clip syllables), speaker quotes, subject pixel boxes from one contact sheet, and consent/silent-talker status (`who_is_in_frame`).
2. **Keep one clean folder on the edit drive (keep the OS drive clear).** Use `<edit_drive>:/<date> <topic>/` with `1 - <originals>/` and `2 - DaVinci project/`. Link directly to originals already on the edit drive; copy only files that live solely on a remote or shared drive and verify copies by size/hash. Never place `out_dir` or copied camera media on `C:`, and never render proxies, transcoded intermediates, or finished videos unless explicitly asked (Resolve Studio decodes 10-bit 4:2:2 HEVC natively). Keep `check_dir` separate from `out_dir` (prefer `<edit_drive>:/_scratch/<topic>-check`).
3. **Write one spec.** Keep one Resolve project per reel or campaign (under `project_folder` instead of root) and place each revision in a new `timeline` name with `"reuse_project": true` for v2+ so prior active timelines archive cleanly into `00_Timelines/Archive` rather than multiplying Resolve projects. Add timeline `markers` for LUT, audio loudness (`-14 LUFS` integrated / `-1 dBTP` true peak), or consent notes.
4. **Validate before Resolve opens:**
   ```bash
   python scripts/prepare.py SPEC.json --brand path/to/resolve-brand.json
   ```
   Fix every `FAIL`. `prepare.py` checks missing files, edit-drive roots, OS-drive output bloat, export filename collisions, font files, same-track clip overlaps, unconfirmed guest/minor consent, safe areas and platform UI exclusion rails, orthogonal arrows, mixed-`zero` `keep_clear` boxes, and close-up collisions, then writes `SPEC.ready.json` with the resolved brand settings embedded.
5. **Build and verify in one `davinci-resolve` MCP call.** Check `davinci-resolve` `get_resolve_status` (and call `launch_resolve` if closed), then run `build(resolve, SPEC)` and `verify(resolve, SPEC)` via `davinci-resolve` `run_script_unsafe` (timeout 290; split into two calls above ~20 labels). `verify` must return `same: true` and `missing: []`.
6. **Inspect once and prune check stills.** Run:
   ```bash
   python scripts/prepare.py --sheet <check_dir> <sheet.png> --clean-stills
   ```
   Check framing, arrows, arcs, safe areas, and silent talkers on the single contact sheet (or inspect graded hero frames with `davinci-resolve` `get_thumbnails` / `get_image` / `describe_grade`). To revise, edit `SPEC.json` and rebuild as the next versioned `timeline` (`v2`, `v3`...) inside the same project.
7. **Hand off and manage storage proactively.**
   - Share clickable links to the `.drp` and folder, fonts to install, LUT/audio mix notes, what could not be verified from stills (playback, sound, lip sync), and confirm nothing was rendered.
   - Remove only current-run scratch (`SPEC.ready.json` and loose `check_dir/*.jpg` via `cleanup_scratch(SPEC)`).
   - Run `python scripts/prepare.py --audit "<reel folder>"` (and include the broader edits folder if low disk space was flagged or the person asks). Report reclaimable `work/` partial renders, transcoded intermediates, and superseded versions with exact MB/GB sizes, and ask once before deleting anything outside current-run scratch.

## Resolve 21.2.2 gotchas handled by `build.py`

- **Loaded projects refuse `DeleteProject()`:** Every project loaded during the session stays in memory until `CloseProject()` frees it. Both `verify()` and failed-build rollback close projects before deleting so temporary or failed projects never leak.
- **Cross-bin `ImportMedia()` deduplication:** `ImportMedia()` duplicates clips that were moved into bins; `build.py` indexes existing file paths across every bin before importing.
- **Verify by timeline name, not index 1:** Multi-version projects carry archived timelines; `verify()` locates the exact timeline by name.
- **Editable Edit-page Title Inspector (`Template` `GroupOperator`):** Label comps wrap all nodes except `MediaOut` inside a `GroupOperator` named `Template` with published `Title`, `Text`, `Title size`, `Text size`, `Box width`, `Box height`, `Title position`, and `Text position` inputs (omitting `Title*` when there is no title), plus a top-left-anchored `Box_Shape` Center expression. After `ImportFusionComp`, `build.py` deletes the old comp and reconnects `MediaOut.Input = template.FindMainOutput(1)`, and `verify()` compares both title and body text and fails if any `MediaOut` is disconnected.
- **Fusion & Text+ quirks:** Reuse the clip's first Fusion comp for pans/close-ups; trimmed clip comps count from frame 0; insert titles past the timeline end before moving them; clear stale stills and export twice so the playhead frame flushes; calibrate `text_metrics.scale` and `drop` per font family in the brand profile.

## Limits

Never move, rename, or delete original camera media. Never modify or delete a Resolve project, timeline, or rendered file you did not create as current-run scratch without explicit approval after presenting the `--audit` summary. Never render video/proxies or publish/upload deliverables unless explicitly asked.
