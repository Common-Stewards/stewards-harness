"""Build a whole timeline in DaVinci Resolve from SPEC.ready.json. Runs inside Resolve (see SKILL.md).

build(resolve, spec)          project + versioned timeline, pans, close-ups, labels, check stills, .drp and .drt
verify(resolve, spec)         re-imports the .drp under a test name, compares the timeline, closes & deletes test project
cleanup_scratch(spec)         removes current-run scratch (SPEC.ready.json + loose check_dir/*.jpg), never touches deliverables
Never renders video and never deletes an existing project or original file.
"""
import glob
import json
import os
import time

DEFAULT_TEXT_COLOR = (0.96, 0.96, 0.96)
DEFAULT_ACCENT = (0.16, 0.2, 0.24)
DEFAULT_METRICS = {
    "scale": 1.0,
    "line_spacing": 1.07,
    "drop": 0.62,
    "title_size": 54,
    "pad": 30,
}


def load(p):
    if isinstance(p, str):
        with open(p, encoding="utf8") as fh:
            return json.load(fh)
    return p


def _brand_cfg(s):
    b = s.get("_brand") or {}
    themes = b.get("themes") or {"default": list(DEFAULT_ACCENT)}
    theme_name = s.get("theme", b.get("default_theme", next(iter(themes))))
    accent = tuple(themes.get(theme_name, DEFAULT_ACCENT))
    text_color = tuple(b.get("text_color", DEFAULT_TEXT_COLOR))
    metrics = dict(DEFAULT_METRICS)
    metrics.update(b.get("text_metrics") or {})
    return {
        "font_family": b.get("font_family", "Arial"),
        "text_color": text_color,
        "accent": accent,
        "box_alpha": float(b.get("box_alpha", 0.92)),
        "metrics": metrics,
    }


class Comp:
    """A Fusion comp the size of the timeline, positioned in pixels from the top left."""

    def __init__(self, item, s, cfg):
        self.c = item.GetFusionCompByIndex(1) or item.AddFusionComp()
        self.W, self.H = s["width"], s["height"]
        self.cfg = cfg
        self.cur = None

    def tool(self, kind, name):
        t = self.c.AddTool(kind, -32768, -32768)
        t.SetAttrs({"TOOLS_Name": name})
        return t

    def pt(self, x, y):
        return [x / self.W, 1 - y / self.H]

    def fill(self, name, rgb, a=1):
        b = self.tool("Background", name)
        b.UseFrameFormatSettings = 0
        b.Width, b.Height = self.W, self.H
        b.TopLeftRed, b.TopLeftGreen, b.TopLeftBlue, b.TopLeftAlpha = rgb[0] * a, rgb[1] * a, rgb[2] * a, a
        return b

    def over(self, fg):
        m = self.tool("Merge", "Merge_" + fg.Name)
        m.Background, m.Foreground = self.cur.Output, fg.Output
        self.cur = m
        return m

    def rect(self, name, x1, y1, x2, y2, radius=0):
        r = self.tool("RectangleMask", name)
        r.Center = self.pt((x1 + x2) / 2, (y1 + y2) / 2)
        r.Width, r.Height, r.CornerRadius = (x2 - x1) / self.W, (y2 - y1) / self.H, radius
        return r

    def ring(self, name, x, y, r, line=None):
        e = self.tool("EllipseMask", name)
        e.Center = self.pt(x, y)
        e.Width = e.Height = 2 * r / self.W
        if line:
            e.Solid, e.BorderWidth = 0, line / self.W
        return e

    def text(self, name, body, size, style, x, y):
        tm = self.cfg["metrics"]
        t = self.tool("TextPlus", name)
        t.UseFrameFormatSettings = 0
        t.Width, t.Height = self.W, self.H
        t.StyledText, t.Font, t.Style = body, self.cfg["font_family"], style
        t.Size, t.LineSpacingClone = size / self.W * tm["scale"], tm["line_spacing"]
        t.Red1, t.Green1, t.Blue1 = self.cfg["text_color"]
        t.VerticalTopCenterBottom = t.HorizontalLeftCenterRight = -1
        t.Center = self.pt(x, y + tm["drop"] * size)
        return t


def at(keys, f):
    ks = sorted(keys)
    if f <= ks[0]:
        return keys[ks[0]]
    for a, b in zip(ks, ks[1:]):
        if f <= b:
            return keys[a] + (keys[b] - keys[a]) * (f - a) / (b - a)
    return keys[ks[-1]]


def follow(item, clip, s, cfg):
    f, (a, b) = clip["follow"], clip["src"]
    k = Comp(item, s, cfg)
    src, out = k.c.FindToolByID("MediaIn"), k.c.FindToolByID("MediaOut")
    circle = f.get("circle")
    bg = k.fill("Canvas", (0, 0, 0), 0 if circle else 1)
    m = k.tool("Merge", "Close_up" if circle else "Follow_subject")
    m.Background, m.Foreground, m.Size = bg.Output, src.Output, f["scale"]
    m.Center = k.c.XYPath()
    path = m.Center.GetConnectedOutput().GetTool()
    with open(f["path"], encoding="utf8") as fh:
        keys = json.load(fh)
    if f.get("key"):
        keys = keys[f["key"]]
    for ax in "xy":
        v = {float(i): p for i, p in keys[ax].items()}
        frames = sorted({a, b - 1} | {i for i in v if a < i < b - 1})
        setattr(path, ax.upper(), k.c.BezierSpline())
        getattr(path, ax.upper()).GetConnectedOutput().GetTool().SetKeyFrames({float(i - a): {1: at(v, i)} for i in frames}, True)
    if circle:
        (x, y), r = circle["at"], circle["r"]
        m.EffectMask = k.ring("Circle", x, y, r).Mask
        edge = k.fill("Ring", cfg["text_color"])
        edge.EffectMask = k.ring("Ring_shape", x, y, r, 8).Mask
        k.cur = m
        out.Input = k.over(edge).Output
    else:
        if f.get("band"):
            m.EffectMask = k.rect("Frame_crop", 0, f["band"][0], s["width"], f["band"][1]).Mask
        out.Input = m.Output


def arrow(k, pts, cfg):
    for name, rgb, g in (("Arrow_edge", cfg["accent"], 3), ("Arrow", cfg["text_color"], 0)):
        ink, prev = k.fill(name, rgb), None
        for j, ((x1, y1), (x2, y2)) in enumerate(zip(pts, pts[1:])):
            dx, dy = (x2 > x1) - (x2 < x1), (y2 > y1) - (y2 < y1)
            if j == len(pts) - 2:
                tip = (x2, y2)
                x2, y2 = x2 - dx * 16, y2 - dy * 16
            h = 2.5 + g
            r = k.rect(f"{name}_line{j + 1}", min(x1, x2) - h, min(y1, y2) - h, max(x1, x2) + h, max(y1, y2) + h)
            if prev:
                r.EffectMask = prev.Mask
            prev = r
        tri, back, half = k.tool("TriangleMask", name + "_head"), 24 + g, 15 + 2 * g
        bx, by = tip[0] - dx * back, tip[1] - dy * back
        tri.Point1 = k.pt(tip[0] + dx * g * 2, tip[1] + dy * g * 2)
        tri.Point2, tri.Point3 = k.pt(bx - dy * half, by - dx * half), k.pt(bx + dy * half, by + dx * half)
        tri.EffectMask = prev.Mask
        ink.EffectMask = tri.Mask
        k.over(ink)


def spin(k, r, n, length, cfg):
    x, y = r["at"]
    for name, rgb, g in (("Spin_edge", cfg["accent"], 5), ("Spin", cfg["text_color"], 0)):
        for half in (0, 0.5):
            ink, q = k.fill(f"{name}{n}_{int(half * 10)}", rgb), k.ring(f"{name}{n}_{int(half * 10)}_shape", x, y, r["r"], 5 + g)
            q.WriteLength = 0.33
            q.WritePosition = k.c.BezierSpline()
            q.WritePosition[0] = 0.1 + half
            q.WritePosition[length] = 0.1 + half + r.get("turns", 0.65) * (-1 if r["clockwise"] else 1)
            ink.EffectMask = q.Mask
            k.over(ink)


def tc(f, base):
    return "%02d:%02d:%02d:%02d" % (f // (base * 3600), f // (base * 60) % 60, f // base % 60, f % base)


def label(tl, lbl, s, track, base, cfg):
    S, (a, b) = tl.GetStartFrame(), lbl["frames"]
    tl.SetCurrentTimecode(tc(int(tl.GetEndFrame()) + 48, base))
    it = tl.InsertFusionTitleIntoTimeline("Text+")
    assert it, "could not add label " + lbl["name"]
    k = Comp(it, s, cfg)
    k.c.Lock()
    out = k.c.FindToolByID("MediaOut")
    for t in list(k.c.GetToolList(False, "TextPlus").values()):
        t.Delete()
    k.cur = k.fill("Canvas", (0, 0, 0), 0)
    if lbl["arrow"]:
        arrow(k, lbl["arrow"], cfg)
    for n, r in enumerate(lbl.get("spin", [])):
        spin(k, r, n + 1, b - a, cfg)
    x, y, x2, y2 = lbl["box"]
    pad = cfg["metrics"]["pad"]
    box = k.fill("Box", cfg["accent"], cfg["box_alpha"])
    box.EffectMask = k.rect("Box_shape", x, y, x2, y2, min(1, 40 / (y2 - y))).Mask
    k.over(box)
    if lbl.get("title"):
        k.over(k.text("TITLE_TEXT", lbl["title"], cfg["metrics"]["title_size"], "Bold", x + pad, lbl["title_y"]))
    k.over(k.text("BODY_TEXT", lbl["body"], lbl["size"], "Medium" if lbl.get("title") else "Bold", x + pad, lbl["body_y"]))
    out.Input = k.cur.Output
    k.c.Unlock()
    it.SetEnd(it.GetStart() + b - a)
    it.SetPosition({"trackIndex": track, "startFrame": S + a})
    it.SetName(lbl["name"])
    it.SetFades({"FadeIn": 8, "FadeOut": 6})
    assert (it.GetStart() - S, it.GetEnd() - S) == (a, b), f"{lbl['name']} landed at {it.GetStart() - S}-{it.GetEnd() - S}, wanted {a}-{b}"


def files(s):
    stem = os.path.join(s["out_dir"], s["timeline"])
    return stem + " - project.drp", stem + " - timeline only.drt"


def _open_project_folder(pm, folder_path):
    if not folder_path:
        return
    assert pm.GotoRootFolder(), "could not go to Project Manager root folder"
    for part in [x for x in folder_path.replace("\\", "/").split("/") if x]:
        existing = pm.GetFolderListInCurrentFolder() or []
        if part not in existing:
            assert pm.CreateFolder(part), f"could not create Project Manager folder: {part}"
        assert pm.OpenFolder(part), f"could not open Project Manager folder: {part}"


def _discard_project(pm, proj, name):
    """Close an in-memory project before deleting it (Resolve refuses DeleteProject on loaded projects)."""
    if proj is not None:
        assert pm.CloseProject(proj), f"could not close project: {name}"
    if name in (pm.GetProjectListInCurrentFolder() or []):
        assert pm.DeleteProject(name), f"could not delete project: {name}"


def _ensure_bin(mp, parent, name):
    for sub in parent.GetSubFolderList() or []:
        if sub.GetName() == name:
            return sub
    created = mp.AddSubFolder(parent, name)
    assert created, f"could not create bin: {name}"
    return created


def _all_media_by_path(folder):
    found = {}
    for clip in folder.GetClipList() or []:
        fp = clip.GetClipProperty("File Path")
        if fp:
            found[os.path.normcase(os.path.normpath(fp))] = clip
    for sub in folder.GetSubFolderList() or []:
        found.update(_all_media_by_path(sub))
    return found


def _find_timeline(proj, name):
    for i in range(1, (proj.GetTimelineCount() or 0) + 1):
        tl = proj.GetTimelineByIndex(i)
        if tl and tl.GetName() == name:
            return tl
    return None


def _is_same_or_subpath(a, b):
    aa, bb = os.path.normcase(os.path.abspath(a)), os.path.normcase(os.path.abspath(b))
    return aa == bb or aa.startswith(bb + os.sep) or bb.startswith(aa + os.sep)


def build(resolve, spec):
    s, pm = load(spec), resolve.GetProjectManager()
    cfg = _brand_cfg(s)
    drp, drt = files(s)
    for f in (drp, drt):
        assert not os.path.exists(f), "already exists, pick a new timeline name: " + f
    assert not _is_same_or_subpath(s["check_dir"], s["out_dir"]), "check_dir must be separate from out_dir"
    os.makedirs(s["out_dir"], exist_ok=True)
    _open_project_folder(pm, s.get("project_folder"))

    prev_proj = pm.GetCurrentProject()
    prev_name = prev_proj.GetName() if prev_proj else None
    saved_projects = pm.GetProjectListInCurrentFolder() or []
    exists = s["project"] in saved_projects or prev_name == s["project"]
    reuse = bool(s.get("reuse_project"))
    created_project = False

    if exists:
        assert reuse, "project name taken (set reuse_project: true to add a new versioned timeline inside it): " + s["project"]
        pm.SaveProject()
        p = prev_proj if prev_name == s["project"] else pm.LoadProject(s["project"])
        assert p, "could not load existing project: " + s["project"]
        assert abs(float(p.GetSetting("timelineFrameRate")) - float(s["fps"])) < 0.05, "existing project fps does not match spec"
        assert str(p.GetSetting("timelineResolutionWidth")) == str(s["width"]), "existing project width does not match spec"
        assert str(p.GetSetting("timelineResolutionHeight")) == str(s["height"]), "existing project height does not match spec"
        assert _find_timeline(p, s["timeline"]) is None, "timeline already exists in project: " + s["timeline"]
    else:
        pm.SaveProject()
        p = pm.CreateProject(s["project"])
        assert p, "could not create the project"
        created_project = True

    try:
        if created_project:
            assert p.SetSettings({
                "timelineResolutionWidth": str(s["width"]),
                "timelineResolutionHeight": str(s["height"]),
                "timelineFrameRate": str(s["fps"]),
                "timelinePlaybackFrameRate": str(s["fps"]),
            }), "could not set project resolution/framerate"
            assert abs(float(p.GetSetting("timelineFrameRate")) - float(s["fps"])) < 0.05, "project framerate did not apply"

        fm = resolve.Fusion().FontManager
        for f in os.listdir(s["fonts"]):
            if f.lower().endswith((".ttf", ".otf")):
                fm.AddFont(os.path.join(s["fonts"], f))

        mp = p.GetMediaPool()
        root = mp.GetRootFolder()
        tl_root = _ensure_bin(mp, root, "00_Timelines")
        active_bin = _ensure_bin(mp, tl_root, "Active")
        archive_bin = _ensure_bin(mp, tl_root, "Archive")
        media_bin = _ensure_bin(mp, root, "01_Media")

        if reuse:
            prior = [c for c in (active_bin.GetClipList() or []) if c.GetClipProperty("Type") == "Timeline"]
            if prior:
                mp.MoveClips(prior, archive_bin)

        media = _all_media_by_path(root)
        paths = list(dict.fromkeys(os.path.normpath(c["file"]) for c in s["clips"]))
        missing = [fp for fp in paths if os.path.normcase(fp) not in media]
        if missing:
            mp.SetCurrentFolder(media_bin)
            imported = mp.ImportMedia(missing) or []
            for m in imported:
                media[os.path.normcase(os.path.normpath(m.GetClipProperty("File Path")))] = m

        mp.SetCurrentFolder(active_bin)
        tl = mp.CreateEmptyTimeline(s["timeline"])
        assert tl, "could not create timeline: " + s["timeline"]
        p.SetCurrentTimeline(tl)
        S, base = tl.GetStartFrame(), round(float(s["fps"]))
        top = max(c.get("track", 1) for c in s["clips"] if c.get("type", "video") == "video") + 1
        while tl.GetTrackCount("video") < top:
            tl.AddTrack("video")
        items = mp.AppendToTimeline([
            dict(
                mediaPoolItem=media[os.path.normcase(os.path.normpath(c["file"]))],
                startFrame=c["src"][0],
                endFrame=c["src"][1],
                mediaType=2 if c.get("type") == "audio" else 1,
                trackIndex=c.get("track", 1),
                recordFrame=S + c["at"],
            )
            for c in s["clips"]
        ])
        for c, it in zip(s["clips"], items):
            assert it and it.GetStart() - S == c["at"], f"{c['file']} did not land at {c['at']}"
            if c.get("follow"):
                follow(it, c, s, cfg)
            if c.get("name"):
                it.SetName(c["name"])
            if c.get("fade"):
                it.SetFades({"FadeIn": c["fade"][0], "FadeOut": c["fade"][1]})
        for lbl in s["labels"]:
            label(tl, lbl, s, top, base, cfg)
        tl.SetTrackName("video", 1, "A-Roll / Main")
        if top > 2:
            tl.SetTrackName("video", 2, "B-Roll / Close-Ups")
        tl.SetTrackName("video", top, "Labels (editable text)")
        if any(c.get("type") == "audio" for c in s["clips"]):
            tl.SetTrackName("audio", 1, "Dialogue")
        for m in s.get("markers", []):
            tl.AddMarker(m["frame"], m.get("color", "Blue"), m.get("name", ""), m.get("note", ""), m.get("duration", 1))

        os.makedirs(s["check_dir"], exist_ok=True)
        for stale in glob.glob(os.path.join(s["check_dir"], "*.jpg")):
            os.remove(stale)
        for lbl in s["labels"]:
            f = sum(lbl["frames"]) // 2
            tl.SetCurrentTimecode(tc(S + f, base))
            time.sleep(0.4)
            for _ in range(2):
                p.ExportCurrentFrameAsStill(os.path.join(s["check_dir"], f"{f:05d} {lbl['name']}.jpg"))
        tl.SetCurrentTimecode(tc(S, base))
        pm.SaveProject()
        ok = (bool(pm.ExportProject(s["project"], drp)), bool(tl.Export(drt, resolve.EXPORT_DRT, resolve.EXPORT_NONE)))
        assert all(ok), f"export failed: drp={ok[0]}, drt={ok[1]}"
        return dict(project=s["project"], timeline=s["timeline"], reused_project=reuse and exists, frames=tl.GetEndFrame() - S, clips=len(items), labels=len(s["labels"]), exported=ok)
    except Exception:
        if created_project:
            live_saved = pm.GetProjectListInCurrentFolder() or []
            if prev_name and prev_name != s["project"] and prev_name in live_saved:
                pm.LoadProject(prev_name)
                _discard_project(pm, p, s["project"])
            else:
                ph_name = s["project"] + " Placeholder"
                if ph_name not in live_saved:
                    ph = pm.CreateProject(ph_name)
                    if ph:
                        _discard_project(pm, p, s["project"])
                        pm.CloseProject(ph)
        raise


def describe(tl):
    S, rows = tl.GetStartFrame(), []
    for kind in ("video", "audio"):
        for n in range(1, tl.GetTrackCount(kind) + 1):
            for i in tl.GetItemListInTrack(kind, n) or []:
                c = i.GetFusionCompByIndex(1) if kind == "video" else None
                t, m = c and c.FindTool("BODY_TEXT"), i.GetMediaPoolItem()
                rows.append((kind, n, i.GetName(), i.GetStart() - S, i.GetEnd() - S, m.GetClipProperty("File Path") if m else "", str(t.StyledText[0]) if t else ""))
    return rows


def verify(resolve, spec):
    s, pm = load(spec), resolve.GetProjectManager()
    _open_project_folder(pm, s.get("project_folder"))
    test = "zz import test - " + s["project"]
    assert test not in (pm.GetProjectListInCurrentFolder() or []), "leftover test project: " + test
    cur = pm.GetCurrentProject()
    assert cur and cur.GetName() == s["project"], "open the built project first"
    want_tl = _find_timeline(cur, s["timeline"])
    assert want_tl, "timeline not found in built project: " + s["timeline"]
    want = describe(want_tl)
    assert pm.ImportProject(files(s)[0], test), "import failed"
    tp = None
    try:
        tp = pm.LoadProject(test)
        assert tp, "could not load imported test project"
        got_tl = _find_timeline(tp, s["timeline"])
        assert got_tl, "timeline not found in re-imported project: " + s["timeline"]
        got = describe(got_tl)
    finally:
        pm.LoadProject(s["project"])
        _discard_project(pm, tp, test)
    return dict(same=want == got, items=len(want), missing=[r[5] for r in got if r[5] and not os.path.exists(r[5])])


def cleanup_scratch(spec):
    """Remove only current-run scratch (SPEC.ready.json + loose check_dir/*.jpg); never deletes deliverables or originals."""
    spec_path = spec if isinstance(spec, str) else None
    s = load(spec)
    assert not _is_same_or_subpath(s["check_dir"], s["out_dir"]), "refusing to clean check_dir overlapping out_dir"
    removed, freed = [], 0
    if os.path.isdir(s["check_dir"]):
        for jpg in glob.glob(os.path.join(s["check_dir"], "*.jpg")):
            freed += os.path.getsize(jpg)
            os.remove(jpg)
            removed.append(jpg)
    if spec_path and spec_path.endswith(".ready.json") and os.path.isfile(spec_path):
        freed += os.path.getsize(spec_path)
        os.remove(spec_path)
        removed.append(spec_path)
    return dict(removed=len(removed), freed_mb=round(freed / (1024 ** 2), 2))
