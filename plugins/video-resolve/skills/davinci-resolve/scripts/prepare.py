"""Check a DaVinci Resolve spec before Resolve opens, size label boxes, and audit storage bloat.

  python prepare.py SPEC.json [--brand PROFILE.json]        validate and write SPEC.ready.json
  python prepare.py --sheet DIR OUT.png [--clean-stills]    build one contact sheet from exported stills
  python prepare.py --audit PATH [PATH ...]                 read-only report of intermediates & superseded cuts

Exits 1 and lists every problem at once so the Resolve build runs in one pass.
"""
import copy
import glob
import json
import os
import re
import shutil
import sys

DEFAULT_BRAND = {
    "name": "Default",
    "project_folder": "",
    "font_family": "Arial",
    "font_files": {"bold": "arialbd.ttf", "medium": "arial.ttf"},
    "text_metrics": {
        "scale": 1.0,
        "line_spacing": 1.07,
        "drop": 0.62,
        "title_size": 54,
        "body_size": 41,
        "solo_size": 46,
        "pad": 30,
        "lead": 1.18,
        "title_gap": 68,
    },
    "text_color": [0.96, 0.96, 0.96],
    "box_alpha": 0.92,
    "default_theme": "default",
    "themes": {"default": [0.16, 0.2, 0.24]},
    "safe_areas": {
        "1080x1920": {
            "box": [40, 220, 1040, 1500],
            "exclusions": [[940, 1050, 1080, 1500]],
        }
    },
    "consent_keywords": [
        "guest", "guests", "child", "children", "kid", "kids", "minor", "minors", "workshop", "check consent",
    ],
}

MARKER_COLORS = {
    "Blue", "Cyan", "Green", "Yellow", "Red", "Pink", "Purple", "Fuchsia",
    "Rose", "Lavender", "Sky", "Mint", "Lemon", "Sand", "Cocoa", "Cream",
}
PROXY_RE = re.compile(r"(?:_ResolveFree|_PreGraded|_SYNCED_|[/\\]work[/\\]pictures)", re.I)
VER_RE = re.compile(r"^(?:(.*?)[\s_-]+)?v(\d+(?:\.\d+)?)(?:\s*\(([^)]*)\))?$", re.I)
GENERATED_STILL_RE = re.compile(r"^\d{5}\s+.+\.jpg$", re.I)
LOW_SPACE_GB = 50.0


def hit(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def arrow_points(lbl, box):
    pts = [list(p) for p in lbl.get("arrow", [])]
    if pts and pts[0][1] is None:
        pts[0][1] = box[3] if pts[-1][1] > box[3] else box[1]
    return pts


def _drive_of(p):
    return os.path.splitdrive(os.path.abspath(p))[0].upper()


def _is_same_or_subpath(a, b):
    aa, bb = os.path.normcase(os.path.abspath(a)), os.path.normcase(os.path.abspath(b))
    return aa == bb or aa.startswith(bb + os.sep) or bb.startswith(aa + os.sep)


def _free_gb(path):
    cur = os.path.abspath(path)
    while cur and not os.path.exists(cur):
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    if not cur or not os.path.exists(cur):
        return None
    try:
        return shutil.disk_usage(cur).free / (1024 ** 3)
    except OSError:
        return None


def _ver_key(v):
    return tuple(int(p) for p in v.split("."))


def load_brand(spec, spec_path, brand_override=None):
    """Merge optional brand profile JSON over neutral built-in defaults.

    CLI --brand paths resolve relative to the current working directory;
    a spec's "brand_profile" field resolves relative to the spec file's folder.
    """
    brand = copy.deepcopy(DEFAULT_BRAND)
    if brand_override:
        p = os.path.abspath(brand_override)
    elif spec.get("brand_profile"):
        raw = spec["brand_profile"]
        p = raw if os.path.isabs(raw) else os.path.join(os.path.dirname(os.path.abspath(spec_path)), raw)
    else:
        return brand, None
    if not os.path.isfile(p):
        return brand, f"missing brand profile: {p}"
    with open(p, encoding="utf8") as fh:
        data = json.load(fh)
    for k, v in data.items():
        if k == "consent_keywords" and isinstance(v, list):
            seen = {str(x).lower() for x in brand.get("consent_keywords") or []}
            merged = list(brand.get("consent_keywords") or [])
            for kw in v:
                s_kw = str(kw).strip()
                if s_kw and s_kw.lower() not in seen:
                    merged.append(s_kw)
                    seen.add(s_kw.lower())
            brand["consent_keywords"] = merged
        elif isinstance(v, dict) and isinstance(brand.get(k), dict) and k not in ("themes", "safe_areas"):
            brand[k].update(v)
        else:
            brand[k] = v
    return brand, None


def _consent_regex(brand):
    kws = brand.get("consent_keywords") or []
    if not kws:
        return None
    parts = [re.escape(k) for k in kws]
    return re.compile(r"\b(?:" + "|".join(parts) + r")\b", re.I)


def _has_confirmed_consent(clip, _who=None):
    return clip.get("consent_confirmed") is True


def _is_generated_still(path):
    return bool(GENERATED_STILL_RE.match(os.path.basename(path)))


def prepare(path, brand_override=None, measure_fn=None):
    with open(path, encoding="utf8") as fh:
        s = json.load(fh)
    bad, notes = [], []
    brand, brand_err = load_brand(s, path, brand_override=brand_override)
    if brand_err:
        print("FAIL " + brand_err)
        return 1
    s["_brand"] = brand
    if not s.get("project_folder") and brand.get("project_folder"):
        s["project_folder"] = brand["project_folder"]

    fps_exact = {"23.976": 24000 / 1001, "29.97": 30000 / 1001, "59.94": 60000 / 1001}.get(str(s["fps"])) or float(s["fps"])
    s["fps_exact"] = fps_exact
    W, H = s["width"], s["height"]
    tm = brand["text_metrics"]

    # Theme check against active brand palette
    themes = brand.get("themes") or {}
    theme = s.setdefault("theme", brand.get("default_theme", next(iter(themes), "default")))
    if theme not in themes:
        bad.append(f"unknown theme '{theme}' (choose from {sorted(themes)})")

    # Storage & path hygiene checks before Resolve opens
    if _is_same_or_subpath(s["check_dir"], s["out_dir"]):
        bad.append(f"check_dir ({s['check_dir']}) must be separate from out_dir ({s['out_dir']}) so scratch stills stay out of deliverables")
    media_drive = _drive_of(s["media_root"]) if s.get("media_root") else ""
    out_drive, check_drive = _drive_of(s["out_dir"]), _drive_of(s["check_dir"])
    if media_drive and media_drive != "C:":
        if out_drive == "C:":
            bad.append(f"out_dir is on C: while media_root is on {media_drive}; keep project exports on the edit drive to avoid OS-drive bloat")
        if check_drive == "C:":
            notes.append(f"check_dir is on C:; prefer a temporary folder on {media_drive} or run --sheet --clean-stills immediately after checking")
    for p in (s["out_dir"], "C:/" if os.name == "nt" else None):
        if p:
            gb = _free_gb(p)
            if gb is not None and gb < LOW_SPACE_GB:
                notes.append(f"low disk space on {_drive_of(p) or p}: {gb:.1f} GB free (< {LOW_SPACE_GB:.0f} GB); run prepare.py --audit to review cleanup candidates")

    stem = os.path.join(s["out_dir"], s["timeline"])
    for ext in (" - project.drp", " - timeline only.drt"):
        if os.path.exists(stem + ext):
            bad.append(f"export already exists, pick a new timeline name: {stem + ext}")

    # Fonts check before measurement
    fonts_dir = s.get("fonts", "")
    font_files = brand["font_files"]
    fonts_ok = os.path.isdir(fonts_dir)
    if not fonts_ok:
        bad.append(f"missing fonts directory: {fonts_dir}")
    else:
        for role in ("bold", "medium"):
            fp = os.path.join(fonts_dir, font_files[role])
            if not os.path.isfile(fp):
                bad.append(f"missing font file: {fp}")
                fonts_ok = False

    font_cache = {}

    def measure(text, size, weight):
        if measure_fn is not None:
            return measure_fn(text, size, weight)
        from PIL import ImageFont
        key = (size, weight)
        if key not in font_cache:
            font_cache[key] = ImageFont.truetype(os.path.join(fonts_dir, font_files[weight]), size)
        return font_cache[key].getlength(text)

    # Clips: existence, edit-drive root, timing, consent, overlaps
    consent_re = _consent_regex(brand)
    track_spans = {}
    unannotated_clips = []
    for idx, c in enumerate(s["clips"]):
        f = c["file"]
        if not os.path.isfile(f):
            bad.append(f"missing file: {f}")
        clip_dir = os.path.dirname(os.path.abspath(f))
        if _is_same_or_subpath(s["check_dir"], clip_dir):
            bad.append(f"check_dir ({s['check_dir']}) must not overlap clip {idx + 1} source directory ({clip_dir})")
        if s.get("media_root"):
            mr = os.path.normcase(os.path.abspath(s["media_root"])).rstrip(os.sep)
            fp = os.path.normcase(os.path.abspath(f))
            if fp != mr and not fp.startswith(mr + os.sep):
                bad.append(f"not on the edit drive {s['media_root']}: {f}")
        if PROXY_RE.search(f):
            notes.append(f"clip {idx + 1} looks like a transcoded/work copy ({os.path.basename(f)}); Resolve Studio reads 10-bit HEVC originals directly")
        if c["src"][1] <= c["src"][0]:
            bad.append(f"clip {idx + 1} ({os.path.basename(f)}): src end {c['src'][1]} must exceed start {c['src'][0]}")
        if c["at"] < 0 or c["src_fps"] <= 0:
            bad.append(f"clip {idx + 1} ({os.path.basename(f)}): invalid at={c['at']} or src_fps={c['src_fps']}")
        else:
            dur = round((c["src"][1] - c["src"][0]) / c["src_fps"] * fps_exact)
            tkey = (c.get("type", "video"), c.get("track", 1))
            track_spans.setdefault(tkey, []).append((c["at"], c["at"] + dur, c.get("name") or os.path.basename(f)))
        who = str(c.get("who_is_in_frame") or "").strip()
        if who:
            if consent_re and consent_re.search(who) and not _has_confirmed_consent(c, who):
                bad.append(f"clip {idx + 1} ({os.path.basename(f)}): who_is_in_frame='{who}' needs human consent confirmation (set consent_confirmed: true) before building")
        else:
            unannotated_clips.append(f"clip {idx + 1} ({os.path.basename(f)})")
        if c.get("follow"):
            p = c["follow"]["path"]
            if not os.path.isabs(p):
                c["follow"]["path"] = p = os.path.join(os.path.dirname(os.path.abspath(path)), p)
            if not os.path.isfile(p):
                bad.append(f"missing follow path: {p}")
            else:
                with open(p, encoding="utf8") as fh:
                    kf = json.load(fh)
                if c["follow"].get("key"):
                    if c["follow"]["key"] not in kf:
                        bad.append(f"follow key '{c['follow']['key']}' missing in {p}")
                    else:
                        kf = kf[c["follow"]["key"]]
                if isinstance(kf, dict) and ("x" not in kf or "y" not in kf):
                    bad.append(f"follow path {p} must contain 'x' and 'y' keyframes")

    for tkey, spans in track_spans.items():
        spans.sort()
        for (a1, b1, n1), (a2, b2, n2) in zip(spans, spans[1:]):
            if a2 < b1:
                bad.append(f"{tkey[0]} track {tkey[1]}: '{n2}' (at {a2}) overlaps '{n1}' (ends {b1})")

    # Convert keep_clear intervals into timeline frames so mixed zero offsets are checked accurately
    keep_clear = []
    for k in s.get("keep_clear", []):
        if k["t"][1] <= k["t"][0]:
            bad.append(f"keep_clear '{k['name']}': end time must exceed start time")
        kz = k.get("zero", s.get("zero", 0))
        ka, kb = (round(kz + t * fps_exact) for t in k["t"])
        keep_clear.append((ka, kb, k))

    # Optional timeline markers
    for m in s.get("markers", []):
        if m.get("color", "Blue") not in MARKER_COLORS:
            bad.append(f"marker '{m.get('name', '')}': unknown color '{m.get('color')}'")
        if "frame" not in m:
            mz = m.get("zero", s.get("zero", 0))
            m["frame"] = round(mz + m["t"] * fps_exact)

    # Labels
    safe_cfg = (brand.get("safe_areas") or {}).get(f"{W}x{H}")
    names, last = set(), {}
    for lbl in sorted(s["labels"], key=lambda x: (x.get("zero", s.get("zero", 0)) / fps_exact + x["t"][0])):
        n = lbl["name"]
        if n in names:
            bad.append(f"{n}: label name used twice")
        names.add(n)
        if lbl["t"][1] <= lbl["t"][0]:
            bad.append(f"{n}: end time {lbl['t'][1]} must exceed start time {lbl['t'][0]}")
        zero = lbl.setdefault("zero", s.get("zero", 0))
        a, b = (round(zero + t * fps_exact) for t in lbl["t"])
        lbl["frames"] = [a, b]
        if last and a < last["b"]:
            bad.append(f"{n}: overlaps '{last['n']}' in time on the label track")
        last = dict(n=n, b=b)
        title, body = lbl.get("title", ""), lbl["body"]
        size = tm["body_size"] if title or lbl.get("caption") else tm["solo_size"]
        rows = body.split("\n")
        if (b - a) / fps_exact < 0.25 * len((title + " " + body).split()):
            notes.append(f"{n} is up for {(b - a) / fps_exact:.1f}s; that is quick for {len((title + ' ' + body).split())} words")
        if not fonts_ok and measure_fn is None:
            continue
        w = max([measure(r, size, "medium" if title else "bold") for r in rows] + ([measure(title, tm["title_size"], "bold")] if title else []))
        x, y = lbl["at"]
        body_y = y + tm["pad"] + (tm["title_gap"] if title else 0)
        box = [x, y, round(x + w + 2 * tm["pad"] + 4), round(body_y + len(rows) * size * tm["lead"] + 18)]
        lbl.update(box=box, title_y=y + tm["pad"], body_y=body_y, size=size, arrow=arrow_points(lbl, box))
        if safe_cfg:
            sb = safe_cfg["box"]
            if box[0] < sb[0] or box[1] < sb[1] or box[2] > sb[2] or box[3] > sb[3]:
                bad.append(f"{n}: box {box} leaves the {W}x{H} safe area {sb}")
            for ex in safe_cfg.get("exclusions", []):
                if hit(box, ex):
                    bad.append(f"{n}: box {box} enters UI exclusion zone {ex}")
        else:
            if box[0] < 40 or box[1] < 40 or box[2] > W - 40 or box[3] > H - 40:
                bad.append(f"{n}: box {box} leaves the frame margin [40, 40, {W - 40}, {H - 40}]")
        if lbl["arrow"]:
            if len(lbl["arrow"]) < 2:
                bad.append(f"{n}: arrow needs at least 2 points")
            for p, q in zip(lbl["arrow"], lbl["arrow"][1:]):
                if p == q or (p[0] != q[0] and p[1] != q[1]):
                    bad.append(f"{n}: arrow segment {p}->{q} must be strictly horizontal or vertical")
        lines = [[min(p[0], q[0]) - 6, min(p[1], q[1]) - 6, max(p[0], q[0]) + 6, max(p[1], q[1]) + 6] for p, q in zip(lbl["arrow"], lbl["arrow"][1:])]
        rings = [[r["at"][0] - r["r"], r["at"][1] - r["r"], r["at"][0] + r["r"], r["at"][1] + r["r"]] for r in lbl.get("spin", [])]
        for ka, kb, k in keep_clear:
            if ka < b and a < kb:
                for what, r in [("box", box)] + [("arrow", r) for r in lines] + [("spin arc", r) for r in rings]:
                    if hit(r, k["box"]):
                        bad.append(f"{n}: {what} covers '{k['name']}' {k['box']}")
        for c in s["clips"]:
            i = c.get("follow", {}).get("circle")
            if i and c["at"] < b and a < c["at"] + round((c["src"][1] - c["src"][0]) / c["src_fps"] * fps_exact):
                cx, cy, r = i["at"][0], i["at"][1], i["r"]
                if hit(box, [cx - r, cy - r, cx + r, cy + r]):
                    bad.append(f"{n}: box covers the round close-up")

    if unannotated_clips:
        notes.append(f"clips missing who_is_in_frame ({', '.join(unannotated_clips)}): confirm no unconsented guests/minors and no silent talkers before handoff")
    for note in notes:
        print("note:", note)
    if bad:
        print("\n".join("FAIL " + b for b in bad))
        return 1
    out = os.path.splitext(path)[0] + ".ready.json"
    with open(out, "w", encoding="utf8", newline="\n") as fh:
        json.dump(s, fh, indent=1)
    print(f"OK {len(s['clips'])} clips, {len(s['labels'])} labels -> {out}")
    return 0


def sheet(folder, out, clean_stills=False):
    from PIL import Image, ImageDraw

    files = sorted(glob.glob(os.path.join(folder, "*.jpg")))
    if not files:
        print(f"FAIL no .jpg frames found in {folder}")
        return 1
    cols, w, h = min(7, len(files)), 270, 480
    im = Image.new("RGB", (cols * w, -(-len(files) // cols) * h))
    for i, f in enumerate(files):
        with Image.open(f) as src:
            im.paste(src.convert("RGB").resize((w, h)), (i % cols * w, i // cols * h))
        ImageDraw.Draw(im).text((i % cols * w + 6, i // cols * h + 6), os.path.basename(f)[:-4], fill="white")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    im.save(out)
    freed, cleaned, skipped = 0, 0, 0
    if clean_stills:
        for f in files:
            if _is_generated_still(f):
                freed += os.path.getsize(f)
                os.remove(f)
                cleaned += 1
            else:
                skipped += 1
    msg = f"{len(files)} frames -> {out}"
    if clean_stills:
        msg += f" (cleaned {cleaned} generated stills, {freed / (1024 ** 2):.1f} MB freed"
        if skipped:
            msg += f"; preserved {skipped} non-generated .jpg file(s)"
        msg += ")"
    print(msg)
    return 0


def _dir_size(path):
    total, count = 0, 0
    for root, _, names in os.walk(path):
        for n in names:
            try:
                total += os.path.getsize(os.path.join(root, n))
                count += 1
            except OSError:
                pass
    return total, count


def audit(paths):
    """Read-only report of intermediate renders, scratch stills, transcoded copies, and superseded versions."""
    buckets = {"intermediates": [], "superseded": [], "originals": [], "active": []}
    seen_drives = set()
    for raw in paths:
        root_dir = os.path.abspath(raw)
        if not os.path.isdir(root_dir):
            print(f"FAIL directory not found: {root_dir}")
            return 1
        d = _drive_of(root_dir)
        if d:
            seen_drives.add(d)

        superseded_dirs = set()
        for cur, dirs, _ in os.walk(root_dir):
            by_stem = {}
            for dn in dirs:
                low = dn.lower()
                full = os.path.join(cur, dn)
                if "superseded" in low:
                    superseded_dirs.add(full)
                    continue
                m = VER_RE.match(dn)
                if m:
                    stem, ver, note = (m.group(1) or "").strip().lower(), m.group(2), (m.group(3) or "").strip()
                    by_stem.setdefault(stem, []).append((_ver_key(ver), 0 if note else 1, dn, full))
            for entries in by_stem.values():
                if len(entries) > 1:
                    entries.sort()
                    for _, _, _, full in entries[:-1]:
                        superseded_dirs.add(full)

        for cur, dirs, files in os.walk(root_dir):
            keep_dirs = []
            for dn in dirs:
                full = os.path.join(cur, dn)
                low = dn.lower()
                if low.startswith("1 -") or "original" in low:
                    sz, cnt = _dir_size(full)
                    buckets["originals"].append((sz, cnt, full, "originals folder (never delete)"))
                elif low in {"work", "_work", "_build", "check", "_check", "cacheclip", "proxymedia", ".gallery"}:
                    sz, cnt = _dir_size(full)
                    buckets["intermediates"].append((sz, cnt, full, f"{dn}/ scratch or partial renders"))
                elif full in superseded_dirs:
                    sz, cnt = _dir_size(full)
                    buckets["superseded"].append((sz, cnt, full, "superseded version folder"))
                else:
                    keep_dirs.append(dn)
            dirs[:] = keep_dirs

            ver_exports = {}
            for fn in files:
                low = fn.lower()
                if low.endswith((".drp", ".drt")):
                    base = re.sub(r"\s*-\s*(?:project|timeline only)$", "", os.path.splitext(fn)[0], flags=re.I)
                    m = VER_RE.match(base)
                    if m:
                        ver_exports.setdefault(((m.group(1) or "").strip().lower(), os.path.splitext(low)[1]), []).append((_ver_key(m.group(2)), fn))
            old_exports = set()
            for entries in ver_exports.values():
                if len(entries) > 1:
                    entries.sort()
                    old_exports.update(fn for _, fn in entries[:-1])

            for fn in files:
                full = os.path.join(cur, fn)
                try:
                    sz = os.path.getsize(full)
                except OSError:
                    continue
                low = fn.lower()
                if low.endswith(".ready.json") or PROXY_RE.search(full) or re.match(r"^(?:pictures|reel_\d+).*\.mp4$", low):
                    buckets["intermediates"].append((sz, 1, full, "intermediate / transcoded render"))
                elif fn in old_exports:
                    buckets["superseded"].append((sz, 1, full, "older .drp/.drt export"))
                else:
                    buckets["active"].append((sz, 1, full, "active file"))

    if os.name == "nt":
        seen_drives.add("C:")
    print("=== Disk space ===")
    for d in sorted(seen_drives):
        gb = _free_gb(d + os.sep)
        if gb is not None:
            flag = "  <-- LOW" if gb < LOW_SPACE_GB else ""
            print(f"  {d}  {gb:6.1f} GB free{flag}")

    print("\n=== Storage audit summary ===")
    reclaimable = 0
    for key, title in (
        ("intermediates", "Scratch & partial renders (safe cleanup candidates)"),
        ("superseded", "Superseded versions & older exports (confirm before deleting)"),
        ("active", "Active deliverables & project files (keep)"),
        ("originals", "Original media (protected - never delete)"),
    ):
        rows = sorted(buckets[key], reverse=True)
        tot_sz = sum(r[0] for r in rows)
        tot_cnt = sum(r[1] for r in rows)
        if key in ("intermediates", "superseded"):
            reclaimable += tot_sz
        print(f"  {title}: {tot_sz / (1024 ** 2):8.1f} MB ({tot_cnt} files)")
        if key in ("intermediates", "superseded"):
            for sz, cnt, p, why in rows[:10]:
                if sz >= 1024 ** 2:
                    print(f"    {sz / (1024 ** 2):7.1f} MB  ({cnt:3d} files)  {p}  [{why}]")

    print(f"\nReclaimable total: {reclaimable / (1024 ** 3):.2f} GB ({reclaimable / (1024 ** 2):.1f} MB)")
    print("Read-only audit: nothing deleted. Confirm with the owner before removing anything outside current-run scratch.")
    return 0


def main(argv):
    if len(argv) < 2:
        print("usage: prepare.py SPEC.json [--brand PROFILE.json] | --sheet DIR OUT.png [--clean-stills] | --audit PATH [...]")
        return 2
    if argv[1] == "--sheet":
        if len(argv) < 4:
            print("usage: prepare.py --sheet DIR OUT.png [--clean-stills]")
            return 2
        return sheet(argv[2], argv[3], clean_stills="--clean-stills" in argv[4:])
    if argv[1] == "--audit":
        if len(argv) < 3:
            print("usage: prepare.py --audit PATH [PATH ...]")
            return 2
        return audit(argv[2:])
    brand_override = None
    if "--brand" in argv[2:]:
        idx = argv.index("--brand")
        if idx + 1 >= len(argv):
            print("usage: prepare.py SPEC.json --brand PROFILE.json")
            return 2
        brand_override = argv[idx + 1]
    return prepare(argv[1], brand_override=brand_override)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
