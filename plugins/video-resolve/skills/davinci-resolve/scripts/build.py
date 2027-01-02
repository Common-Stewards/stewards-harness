"""Build a whole timeline in DaVinci Resolve from SPEC.ready.json. Runs inside Resolve (see SKILL.md).

build(resolve, spec)          project + versioned timeline, pans, close-ups, editable Template labels, check stills, .drp and .drt
verify(resolve, spec)         re-imports the .drp under a test name, compares title/body and MediaOut wiring, closes & deletes test project
cleanup_scratch(spec)         removes current-run scratch (SPEC.ready.json + loose check_dir/*.jpg), never touches deliverables
Never renders video and never deletes an existing project or original file.
"""
import glob
import json
import os
import re
import tempfile
import time

GENERATED_STILL_RE = re.compile(r"^\d{5}\s+.+\.jpg$", re.I)

DEFAULT_TEXT_COLOR = (0.96, 0.96, 0.96)
DEFAULT_ACCENT = (0.16, 0.2, 0.24)
DEFAULT_METRICS = {
    "scale": 1.0,
    "line_spacing": 1.07,
    "drop": 0.62,
    "title_size": 54,
    "body_size": 41,
    "solo_size": 46,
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


def _lua_str(val):
    return '"' + str(val).replace("\\", "\\\\").replace('"', '\\"').replace("\r\n", "\n").replace("\n", "\\n") + '"'


def _fmt(v):
    return f"{float(v):.6f}".rstrip("0").rstrip(".") or "0"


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


def _build_label_comp_lua(lbl, s, cfg):
    """Generate a Fusion .comp Lua table with all label tools inside a GroupOperator named 'Template'."""
    W, H = s["width"], s["height"]
    tm = cfg["metrics"]
    length = lbl["frames"][1] - lbl["frames"][0]
    tools = []
    cur = "Canvas"

    def pt(x, y):
        return f"{{ {_fmt(x / W)}, {_fmt(1 - y / H)} }}"

    def add_tool(name, kind, inputs):
        lines = [f"\t\t\t\t{name} = {kind} {{", "\t\t\t\t\tInputs = {"]
        for k, v in inputs:
            lines.append(f"\t\t\t\t\t\t{k} = {v},")
        lines.append("\t\t\t\t\t},")
        lines.append("\t\t\t\t},")
        tools.append("\n".join(lines))

    def add_bg(name, rgb, a=1.0, mask=None):
        inps = [
            ("Width", f"Input {{ Value = {W}, }}"),
            ("Height", f"Input {{ Value = {H}, }}"),
            ("UseFrameFormatSettings", "Input { Value = 0, }"),
            ("TopLeftRed", f"Input {{ Value = {_fmt(rgb[0] * a)}, }}"),
            ("TopLeftGreen", f"Input {{ Value = {_fmt(rgb[1] * a)}, }}"),
            ("TopLeftBlue", f"Input {{ Value = {_fmt(rgb[2] * a)}, }}"),
            ("TopLeftAlpha", f"Input {{ Value = {_fmt(a)}, }}"),
        ]
        if mask:
            inps.append(("EffectMask", f"Input {{ SourceOp = {_lua_str(mask)}, Source = \"Mask\", }}"))
        add_tool(name, "Background", inps)

    def add_merge(fg):
        nonlocal cur
        mname = "Merge_" + fg
        add_tool(mname, "Merge", [
            ("Background", f"Input {{ SourceOp = {_lua_str(cur)}, Source = \"Output\", }}"),
            ("Foreground", f"Input {{ SourceOp = {_lua_str(fg)}, Source = \"Output\", }}"),
        ])
        cur = mname

    def add_rect(name, x1, y1, x2, y2, radius=0, mask=None, center_expr=None):
        inps = [
            ("Width", f"Input {{ Value = {_fmt((x2 - x1) / W)}, }}"),
            ("Height", f"Input {{ Value = {_fmt((y2 - y1) / H)}, }}"),
        ]
        if radius:
            inps.append(("CornerRadius", f"Input {{ Value = {_fmt(radius)}, }}"))
        if center_expr:
            inps.append(("Center", f"Input {{ Expression = {_lua_str(center_expr)}, }}"))
        else:
            inps.append(("Center", f"Input {{ Value = {pt((x1 + x2) / 2, (y1 + y2) / 2)}, }}"))
        if mask:
            inps.append(("EffectMask", f"Input {{ SourceOp = {_lua_str(mask)}, Source = \"Mask\", }}"))
        add_tool(name, "RectangleMask", inps)

    def add_ring(name, x, y, r, line=None):
        inps = [
            ("Center", f"Input {{ Value = {pt(x, y)}, }}"),
            ("Width", f"Input {{ Value = {_fmt(2 * r / W)}, }}"),
            ("Height", f"Input {{ Value = {_fmt(2 * r / W)}, }}"),
        ]
        if line:
            inps.append(("Solid", "Input { Value = 0, }"))
            inps.append(("BorderWidth", f"Input {{ Value = {_fmt(line / W)}, }}"))
        add_tool(name, "EllipseMask", inps)

    def add_text(name, body, size, style, x, y):
        add_tool(name, "TextPlus", [
            ("Width", f"Input {{ Value = {W}, }}"),
            ("Height", f"Input {{ Value = {H}, }}"),
            ("UseFrameFormatSettings", "Input { Value = 0, }"),
            ("StyledText", f"Input {{ Value = {_lua_str(body)}, }}"),
            ("Font", f"Input {{ Value = {_lua_str(cfg['font_family'])}, }}"),
            ("Style", f"Input {{ Value = {_lua_str(style)}, }}"),
            ("Size", f"Input {{ Value = {_fmt(size / W * tm['scale'])}, }}"),
            ("LineSpacingClone", f"Input {{ Value = {_fmt(tm['line_spacing'])}, }}"),
            ("Red1", f"Input {{ Value = {_fmt(cfg['text_color'][0])}, }}"),
            ("Green1", f"Input {{ Value = {_fmt(cfg['text_color'][1])}, }}"),
            ("Blue1", f"Input {{ Value = {_fmt(cfg['text_color'][2])}, }}"),
            ("VerticalTopCenterBottom", "Input { Value = -1, }"),
            ("HorizontalLeftCenterRight", "Input { Value = -1, }"),
            ("Center", f"Input {{ Value = {pt(x, y + tm['drop'] * size)}, }}"),
        ])

    add_bg("Canvas", (0, 0, 0), 0.0)

    # Arrows (orthogonal segments + triangle head)
    pts = lbl.get("arrow") or []
    if pts:
        for name, rgb, g in (("Arrow_edge", cfg["accent"], 3), ("Arrow", cfg["text_color"], 0)):
            prev = None
            dx = dy = 0
            tip = pts[-1]
            for j, ((x1, y1), (x2, y2)) in enumerate(zip(pts, pts[1:])):
                dx, dy = (x2 > x1) - (x2 < x1), (y2 > y1) - (y2 < y1)
                if j == len(pts) - 2:
                    tip = (x2, y2)
                    x2, y2 = x2 - dx * 16, y2 - dy * 16
                h = 2.5 + g
                rname = f"{name}_line{j + 1}"
                add_rect(rname, min(x1, x2) - h, min(y1, y2) - h, max(x1, x2) + h, max(y1, y2) + h, mask=prev)
                prev = rname
            back, half = 24 + g, 15 + 2 * g
            bx, by = tip[0] - dx * back, tip[1] - dy * back
            head = name + "_head"
            add_tool(head, "TriangleMask", [
                ("Point1", f"Input {{ Value = {pt(tip[0] + dx * g * 2, tip[1] + dy * g * 2)}, }}"),
                ("Point2", f"Input {{ Value = {pt(bx - dy * half, by - dx * half)}, }}"),
                ("Point3", f"Input {{ Value = {pt(bx + dy * half, by + dx * half)}, }}"),
                ("EffectMask", f"Input {{ SourceOp = {_lua_str(prev)}, Source = \"Mask\", }}"),
            ])
            add_bg(name, rgb, 1.0, mask=head)
            add_merge(name)

    # Animated spin arcs (WritePosition splines attached via Python right after import)
    for n, r in enumerate(lbl.get("spin", []), start=1):
        rx, ry = r["at"]
        for name, rgb, g in (("Spin_edge", cfg["accent"], 5), ("Spin", cfg["text_color"], 0)):
            for half in (0, 0.5):
                stem = f"{name}{n}_{int(half * 10)}"
                sname = f"{stem}_shape"
                add_tool(sname, "EllipseMask", [
                    ("Center", f"Input {{ Value = {pt(rx, ry)}, }}"),
                    ("Width", f"Input {{ Value = {_fmt(2 * r['r'] / W)}, }}"),
                    ("Height", f"Input {{ Value = {_fmt(2 * r['r'] / W)}, }}"),
                    ("Solid", "Input { Value = 0, }"),
                    ("BorderWidth", f"Input {{ Value = {_fmt((5 + g) / W)}, }}"),
                    ("WriteLength", "Input { Value = 0.33, }"),
                ])
                add_bg(stem, rgb, 1.0, mask=sname)
                add_merge(stem)

    # Box anchored at top-left via expression so resizing Box width/height grows right and down
    x, y, x2, y2 = lbl["box"]
    pad = tm["pad"]
    expr = f"Point({_fmt(x / W)} + Width / 2, {_fmt(1 - y / H)} - Height / 2)"
    add_rect("Box_Shape", x, y, x2, y2, radius=min(1, 40 / (y2 - y)), center_expr=expr)
    add_bg("Box", cfg["accent"], cfg["box_alpha"], mask="Box_Shape")
    add_merge("Box")

    has_title = bool(lbl.get("title"))
    if has_title:
        add_text("TITLE_TEXT", lbl["title"], tm["title_size"], "Bold", x + pad, lbl["title_y"])
        add_merge("TITLE_TEXT")
    add_text("BODY_TEXT", lbl["body"], lbl["size"], "Medium" if has_title else "Bold", x + pad, lbl["body_y"])
    add_merge("BODY_TEXT")

    # Published Inspector inputs on Template GroupOperator (omit Title* when label has no title)
    pub_spec = []
    if has_title:
        pub_spec.append(("Title", "TITLE_TEXT", "StyledText", "Title"))
    pub_spec.append(("Text", "BODY_TEXT", "StyledText", "Text"))
    if has_title:
        pub_spec.append(("TitleSize", "TITLE_TEXT", "Size", "Title size"))
    pub_spec.extend([
        ("TextSize", "BODY_TEXT", "Size", "Text size"),
        ("BoxWidth", "Box_Shape", "Width", "Box width"),
        ("BoxHeight", "Box_Shape", "Height", "Box height"),
    ])
    if has_title:
        pub_spec.append(("TitlePosition", "TITLE_TEXT", "Center", "Title position"))
    pub_spec.append(("TextPosition", "BODY_TEXT", "Center", "Text position"))

    pub_lines = []
    for key, src_op, src_inp, disp in pub_spec:
        pub_lines.append(
            f"\t\t\t\t{key} = InstanceInput {{\n"
            f"\t\t\t\t\tSourceOp = {_lua_str(src_op)},\n"
            f"\t\t\t\t\tSource = {_lua_str(src_inp)},\n"
            f"\t\t\t\t\tName = {_lua_str(disp)},\n"
            f"\t\t\t\t}},"
        )

    end_f = max(0, length - 1)
    return (
        "Composition {\n"
        "\tCurrentTime = 0,\n"
        f"\tRenderRange = {{ 0, {end_f} }},\n"
        f"\tGlobalRange = {{ 0, {end_f} }},\n"
        "\tTools = ordered() {\n"
        "\t\tTemplate = GroupOperator {\n"
        "\t\t\tCtrlWZoom = false,\n"
        "\t\t\tInputs = ordered() {\n"
        + "\n".join(pub_lines) + "\n"
        "\t\t\t},\n"
        "\t\t\tOutputs = {\n"
        "\t\t\t\tMainOutput1 = InstanceOutput {\n"
        f"\t\t\t\t\tSourceOp = {_lua_str(cur)},\n"
        "\t\t\t\t\tSource = \"Output\",\n"
        "\t\t\t\t},\n"
        "\t\t\t},\n"
        "\t\t\tTools = ordered() {\n"
        + "\n".join(tools) + "\n"
        "\t\t\t},\n"
        "\t\t},\n"
        "\t\tMediaOut1 = MediaOut {\n"
        "\t\t\tInputs = {\n"
        "\t\t\t\tIndex = Input { Value = \"0\", },\n"
        "\t\t\t\tInput = Input { SourceOp = \"Template\", Source = \"MainOutput1\", },\n"
        "\t\t\t},\n"
        "\t\t},\n"
        "\t},\n"
        "}\n"
    )


def tc(f, base):
    return "%02d:%02d:%02d:%02d" % (f // (base * 3600), f // (base * 60) % 60, f // base % 60, f % base)


def label(tl, lbl, s, track, base, cfg):
    S, (a, b) = tl.GetStartFrame(), lbl["frames"]
    tl.SetCurrentTimecode(tc(int(tl.GetEndFrame()) + 48, base))
    it = tl.InsertFusionTitleIntoTimeline("Text+")
    assert it, "could not add label " + lbl["name"]

    comp_lua = _build_label_comp_lua(lbl, s, cfg)
    old_names = list(it.GetFusionCompNameList() or [])
    with tempfile.NamedTemporaryFile("w", suffix=".comp", encoding="utf8", delete=False) as tf:
        tf.write(comp_lua)
        comp_path = tf.name
    try:
        c = it.ImportFusionComp(comp_path)
        assert c, "ImportFusionComp failed for " + lbl["name"]
    finally:
        if os.path.exists(comp_path):
            os.remove(comp_path)
    for old_name in old_names:
        it.DeleteFusionCompByName(old_name)

    c.Lock()
    tpl = c.FindTool("Template")
    out = c.FindToolByID("MediaOut")
    assert tpl and out, f"missing Template or MediaOut for {lbl['name']}"
    # MediaOut arrives disconnected after ImportFusionComp, so reconnect explicitly
    out.Input = tpl.FindMainOutput(1)
    for n, r in enumerate(lbl.get("spin", []), start=1):
        for name in ("Spin_edge", "Spin"):
            for half in (0, 0.5):
                q = c.FindTool(f"{name}{n}_{int(half * 10)}_shape")
                if q:
                    q.WritePosition = c.BezierSpline()
                    q.WritePosition[0] = 0.1 + half
                    q.WritePosition[b - a] = 0.1 + half + r.get("turns", 0.65) * (-1 if r["clockwise"] else 1)
    c.Unlock()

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


def _is_generated_still(path):
    return bool(GENERATED_STILL_RE.match(os.path.basename(path)))


def _assert_safe_check_dir(s):
    assert not _is_same_or_subpath(s["check_dir"], s["out_dir"]), "check_dir must be separate from out_dir"
    for idx, c in enumerate(s.get("clips") or []):
        f = c.get("file")
        if f:
            clip_dir = os.path.dirname(os.path.abspath(f))
            assert not _is_same_or_subpath(s["check_dir"], clip_dir), (
                f"check_dir ({s['check_dir']}) must not overlap clip {idx + 1} source directory ({clip_dir})"
            )


def build(resolve, spec):
    s, pm = load(spec), resolve.GetProjectManager()
    cfg = _brand_cfg(s)
    drp, drt = files(s)
    for f in (drp, drt):
        assert not os.path.exists(f), "already exists, pick a new timeline name: " + f
    _assert_safe_check_dir(s)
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
        ]) or []
        assert len(items) == len(s["clips"]), f"AppendToTimeline returned {len(items)} items for {len(s['clips'])} clips"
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
            if _is_generated_still(stale):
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


def _media_out_connected(comp):
    mo = comp.FindToolByID("MediaOut")
    if not mo:
        return False
    inp = getattr(mo, "Input", None)
    if inp is None:
        return False
    if hasattr(inp, "GetConnectedOutput"):
        return inp.GetConnectedOutput() is not None
    return True


def describe(tl):
    S, rows = tl.GetStartFrame(), []
    for kind in ("video", "audio"):
        for n in range(1, tl.GetTrackCount(kind) + 1):
            for i in tl.GetItemListInTrack(kind, n) or []:
                c = i.GetFusionCompByIndex(1) if kind == "video" else None
                tt = c and c.FindTool("TITLE_TEXT")
                bt = c and c.FindTool("BODY_TEXT")
                m = i.GetMediaPoolItem()
                mo_ok = _media_out_connected(c) if c else True
                rows.append((
                    kind,
                    n,
                    i.GetName(),
                    i.GetStart() - S,
                    i.GetEnd() - S,
                    m.GetClipProperty("File Path") if m else "",
                    str(tt.StyledText[0]) if tt else "",
                    str(bt.StyledText[0]) if bt else "",
                    mo_ok,
                ))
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
    want_disconnected = [r[2] for r in want if not r[8]]
    assert not want_disconnected, f"disconnected MediaOut in built timeline: {want_disconnected}"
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
    got_disconnected = [r[2] for r in got if not r[8]]
    assert not got_disconnected, f"disconnected MediaOut in re-imported timeline: {got_disconnected}"
    return dict(
        same=want == got,
        items=len(want),
        missing=[r[5] for r in got if r[5] and not os.path.exists(r[5])],
        disconnected=got_disconnected,
    )


def cleanup_scratch(spec):
    """Remove only current-run scratch (SPEC.ready.json + generated check_dir/NNNNN *.jpg); never deletes deliverables or originals."""
    spec_path = spec if isinstance(spec, str) else None
    s = load(spec)
    _assert_safe_check_dir(s)
    removed, freed = [], 0
    if os.path.isdir(s["check_dir"]):
        for jpg in glob.glob(os.path.join(s["check_dir"], "*.jpg")):
            if _is_generated_still(jpg):
                freed += os.path.getsize(jpg)
                os.remove(jpg)
                removed.append(jpg)
    if spec_path and spec_path.endswith(".ready.json") and os.path.isfile(spec_path):
        freed += os.path.getsize(spec_path)
        os.remove(spec_path)
        removed.append(spec_path)
    return dict(removed=len(removed), freed_mb=round(freed / (1024 ** 2), 2))
