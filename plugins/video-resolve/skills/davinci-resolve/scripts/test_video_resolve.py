#!/usr/bin/env python3
"""Stdlib-only offline unit tests for video-resolve prepare.py and build.py."""
import importlib.util
import io
import json
import os
import pathlib
import re
import tempfile
from contextlib import redirect_stdout

HERE = pathlib.Path(__file__).resolve().parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


prep = _load("prepare")
bld = _load("build")


def _fake_measure(text, size, _weight):
    return len(text) * size * 0.55


def _write_brand(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf8") as fh:
        json.dump({
            "name": "Example Org",
            "project_folder": "01_Example",
            "font_family": "Example Sans",
            "font_files": {"bold": "Brand-Bold.ttf", "medium": "Brand-Medium.ttf"},
            "text_metrics": {"scale": 1.15, "line_spacing": 1.07, "drop": 0.62},
            "text_color": [0.95, 0.96, 0.88],
            "box_alpha": 0.9,
            "default_theme": "forest",
            "themes": {"forest": [0.2, 0.3, 0.15], "river": [0.16, 0.19, 0.26]},
        }, fh)


def test_prepare_with_brand_profile():
    with tempfile.TemporaryDirectory() as td:
        fonts_dir = os.path.join(td, "fonts")
        out_dir = os.path.join(td, "out")
        chk_dir = os.path.join(td, "check")
        media_dir = os.path.join(td, "media")
        spec_dir = os.path.join(td, "nested", "examples")
        for d in (fonts_dir, out_dir, chk_dir, media_dir, spec_dir):
            os.makedirs(d)
        for fn in ("Brand-Bold.ttf", "Brand-Medium.ttf"):
            with open(os.path.join(fonts_dir, fn), "wb") as fh:
                fh.write(b"TTF")
        clip_a = os.path.join(media_dir, "clipA.mp4")
        with open(clip_a, "wb") as fh:
            fh.write(b"dummy")
        brand_path = os.path.join(td, "video", "brand.json")
        _write_brand(brand_path)

        base_spec = {
            "project": "2026-12 Demo Reel",
            "timeline": "Demo reel v1",
            "theme": "river",
            "width": 1080,
            "height": 1920,
            "fps": "23.976",
            "media_root": media_dir,
            "out_dir": out_dir,
            "check_dir": chk_dir,
            "fonts": fonts_dir,
            "zero": 100,
            "clips": [
                {"file": clip_a, "src": [0, 100], "src_fps": 23.976, "at": 0, "who_is_in_frame": "staff hands"},
                {"file": clip_a, "src": [100, 200], "src_fps": 23.976, "at": 100},
            ],
            "keep_clear": [
                {"name": "subject", "t": [0.0, 5.0], "box": [400, 700, 650, 1100]},
            ],
            "labels": [
                {"name": "Intro", "t": [0.5, 3.0], "zero": 0, "at": [60, 1280], "body": "Short intro", "caption": True},
                {"name": "Main 1", "t": [0.5, 4.0], "at": [60, 300], "title": "Title", "body": "Clear of subject", "arrow": [[200, None], [200, 680]]},
            ],
            "markers": [{"t": 0.0, "color": "Blue", "name": "LUT", "note": "Apply input LUT"}],
        }

        prev_cwd = os.getcwd()
        try:
            os.chdir(td)  # Run from repo root, different from spec_dir!

            # 1. Relative --brand resolved from CWD
            sp_cli = os.path.join(spec_dir, "spec_cli.json")
            with open(sp_cli, "w", encoding="utf8") as fh:
                json.dump(base_spec, fh)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = prep.prepare(sp_cli, brand_override="video/brand.json", measure_fn=_fake_measure)
            assert rc == 0, buf.getvalue()
            with open(os.path.join(spec_dir, "spec_cli.ready.json"), encoding="utf8") as fh:
                rd = json.load(fh)
            assert rd["project_folder"] == "01_Example"
            assert rd["_brand"]["font_family"] == "Example Sans"
            assert rd["markers"][0]["frame"] == 100

            # 2. Relative brand_profile in spec resolved from spec_dir (while CWD is td!)
            spec_rel = dict(base_spec, brand_profile="../../video/brand.json")
            sp_rel = os.path.join(spec_dir, "spec_rel.json")
            with open(sp_rel, "w", encoding="utf8") as fh:
                json.dump(spec_rel, fh)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = prep.prepare(sp_rel, measure_fn=_fake_measure)
            assert rc == 0, buf.getvalue()

            # 3. Missing brand profile fails immediately with ONLY that error (no cascade theme/font FAILs)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = prep.prepare(sp_cli, brand_override="video/does-not-exist.json", measure_fn=_fake_measure)
            out_missing = buf.getvalue().strip().splitlines()
            assert rc == 1
            assert len(out_missing) == 1 and out_missing[0].startswith("FAIL missing brand profile:"), out_missing
        finally:
            os.chdir(prev_cwd)

        # 4. Invalid spec catches theme, check_dir overlap, consent, track overlap, mixed-zero keep_clear, right rail, diagonal arrow
        bad = json.loads(json.dumps(dict(base_spec, brand_profile="../../video/brand.json")))
        bad["theme"] = "neon"
        bad["check_dir"] = os.path.join(out_dir, "nested")
        bad["clips"][0]["who_is_in_frame"] = "workshop guest child"
        bad["clips"][1]["at"] = 50
        bad["labels"][0]["t"] = [4.5, 6.0]
        bad["labels"][0]["at"] = [420, 750]
        bad["labels"][1]["at"] = [700, 1200]
        bad["labels"][1]["body"] = "Wide label hitting right rail"
        bad["labels"][1]["arrow"] = [[720, None], [800, 1100]]
        bad_sp = os.path.join(spec_dir, "bad.json")
        with open(bad_sp, "w", encoding="utf8") as fh:
            json.dump(bad, fh)
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = prep.prepare(bad_sp, measure_fn=_fake_measure)
        out_txt = buf.getvalue()
        assert rc == 1
        for expected in (
            "unknown theme 'neon'",
            "must be separate from out_dir",
            "needs human consent confirmation",
            "overlaps 'clipA.mp4'",
            "covers 'subject'",
            "enters UI exclusion zone",
            "must be strictly horizontal or vertical",
        ):
            assert expected in out_txt, f"missing {expected!r} in:\n{out_txt}"


def test_audit_classification():
    with tempfile.TemporaryDirectory() as td:
        for rel, size in (
            ("1 - Originals/raw.mp4", 1024),
            ("v1/reel.mp4", 2048),
            ("v2/reel.mp4", 2048),
            ("v2/work/pictures.mp4", 4096),
            ("2 - DaVinci project/Demo v1 - project.drp", 512),
            ("2 - DaVinci project/Demo v2 - project.drp", 512),
            ("2 - DaVinci project/spec.ready.json", 256),
        ):
            p = os.path.join(td, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as fh:
                fh.write(b"0" * size)
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = prep.audit([td])
        txt = buf.getvalue()
        assert rc == 0
        assert "Read-only audit: nothing deleted." in txt
        assert os.path.isfile(os.path.join(td, "v2/work/pictures.mp4"))
        assert os.path.isfile(os.path.join(td, "1 - Originals/raw.mp4"))


def test_template_group_lua_generation():
    cfg = bld._brand_cfg({"_brand": prep.DEFAULT_BRAND, "theme": "default"})
    s = {"width": 1080, "height": 1920}
    lbl_with_title = {
        "name": "L1", "frames": [0, 100], "box": [60, 320, 660, 520],
        "title": "Hello Title", "body": "Line 1\nLine 2",
        "title_y": 350, "body_y": 418, "size": 41, "arrow": [[200, 520], [200, 640]],
    }
    lua1 = bld._build_label_comp_lua(lbl_with_title, s, cfg)
    assert "Template = GroupOperator {" in lua1
    for disp in ("Title", "Text", "Title size", "Text size", "Box width", "Box height", "Title position", "Text position"):
        assert f'Name = "{disp}"' in lua1, f"missing published input {disp}"
    assert "Box_Shape = RectangleMask" in lua1
    assert 'Expression = "Point(' in lua1 and "+ Width / 2" in lua1 and "- Height / 2)" in lua1

    lbl_no_title = {
        "name": "L2", "frames": [100, 200], "box": [60, 1280, 600, 1400],
        "body": "Body only", "title_y": 1310, "body_y": 1310, "size": 46, "arrow": [],
    }
    lua2 = bld._build_label_comp_lua(lbl_no_title, s, cfg)
    assert "TITLE_TEXT" not in lua2
    for omitted in ('Name = "Title"', 'Name = "Title size"', 'Name = "Title position"'):
        assert omitted not in lua2, f"unexpected title input {omitted}"
    for disp in ("Text", "Text size", "Box width", "Box height", "Text position"):
        assert f'Name = "{disp}"' in lua2


class _MockInputPort:
    def __init__(self, connected=None):
        self._connected = connected

    def GetConnectedOutput(self):
        return self._connected


class _MockTool:
    def __init__(self, kind, name="", styled_text=""):
        self.kind = kind
        self.Name = name or kind
        self.Output = f"{self.Name}.Out"
        self.Mask = f"{self.Name}.Mask"
        self.StyledText = {0: styled_text} if styled_text else {}
        self._input_port = _MockInputPort(None)

    @property
    def Input(self):
        return self._input_port

    @Input.setter
    def Input(self, val):
        self._input_port = _MockInputPort(val)

    def SetAttrs(self, d):
        if "TOOLS_Name" in d:
            self.Name = d["TOOLS_Name"]

    def FindMainOutput(self, _idx):
        return f"{self.Name}.MainOutput1"

    def Delete(self):
        pass

    def GetConnectedOutput(self):
        return self

    def GetTool(self):
        return self

    def SetKeyFrames(self, kf, _):
        self._kf = kf

    def __setitem__(self, k, v):
        self.StyledText[k] = v


class _MockComp:
    def __init__(self, lua_text=None):
        self.tools = [_MockTool("MediaIn"), _MockTool("MediaOut")]
        if lua_text is not None:
            self.tools = [_MockTool("GroupOperator", "Template"), _MockTool("MediaOut", "MediaOut1")]
            for op in ("TITLE_TEXT", "BODY_TEXT"):
                m = re.search(rf"{op}\s*=\s*TextPlus\s*\{{.*?StyledText\s*=\s*Input\s*\{{\s*Value\s*=\s*\"((?:[^\"\\]|\\.)*)\"", lua_text, re.S)
                if m:
                    val = m.group(1).replace("\\n", "\n").replace('\\"', '"').replace("\\\\", "\\")
                    self.tools.append(_MockTool("TextPlus", op, val))

    def Lock(self): pass
    def Unlock(self): pass

    def AddTool(self, kind, *_):
        t = _MockTool(kind)
        self.tools.append(t)
        return t

    def FindToolByID(self, kind):
        return next((t for t in self.tools if t.kind == kind), None)

    def FindTool(self, name):
        return next((t for t in self.tools if t.Name == name), None)

    def GetToolList(self, _, kind):
        return {i: t for i, t in enumerate(self.tools) if t.kind == kind}

    def XYPath(self): return _MockTool("XYPath")
    def BezierSpline(self): return _MockTool("BezierSpline")


class _MockItem:
    def __init__(self, name, start, end, mpi=None, with_comp=False):
        self._name, self._start, self._end, self._mpi = name, start, end, mpi
        self._comps = [("Composition 1", _MockComp())] if with_comp else []

    def GetName(self): return self._name
    def SetName(self, n): self._name = n
    def GetStart(self): return self._start
    def GetEnd(self): return self._end
    def SetEnd(self, e): self._end = e
    def SetFades(self, _): return True
    def GetMediaPoolItem(self): return self._mpi
    def GetFusionCompNameList(self): return [n for n, _ in self._comps]

    def GetFusionCompByIndex(self, idx):
        return self._comps[idx - 1][1] if 1 <= idx <= len(self._comps) else None

    def AddFusionComp(self):
        c = _MockComp()
        self._comps.append((f"Composition {len(self._comps) + 1}", c))
        return c

    def ImportFusionComp(self, path):
        with open(path, encoding="utf8") as fh:
            lua = fh.read()
        c = _MockComp(lua_text=lua)
        self._comps.append((f"Composition {len(self._comps) + 1}", c))
        return c

    def DeleteFusionCompByName(self, name):
        self._comps = [(n, c) for n, c in self._comps if n != name]
        return True

    def SetPosition(self, d):
        dur = self._end - self._start
        self._start = d["startFrame"]
        self._end = self._start + dur
        return True


class _MockClip:
    def __init__(self, path="", kind="Video", name=""):
        self._path, self._kind = path, kind
        self._name = name or os.path.basename(path)

    def GetClipProperty(self, k):
        return self._path if k == "File Path" else (self._kind if k == "Type" else "")

    def GetName(self): return self._name


class _MockFolder:
    def __init__(self, name):
        self._name, self.subs, self.clips = name, [], []

    def GetName(self): return self._name
    def GetSubFolderList(self): return list(self.subs)
    def GetClipList(self): return list(self.clips)


class _MockTimeline:
    def __init__(self, name):
        self._name, self._start = name, 86400
        self.tracks = {"video": {1: []}, "audio": {1: []}}
        self.markers = []

    def GetName(self): return self._name
    def GetStartFrame(self): return self._start
    def GetTrackCount(self, kind): return len(self.tracks[kind])
    def SetTrackName(self, *_): return True
    def GetItemListInTrack(self, kind, idx): return list(self.tracks[kind].get(idx, []))
    def SetCurrentTimecode(self, _): return True

    def GetEndFrame(self):
        end = self._start
        for trs in self.tracks.values():
            for items in trs.values():
                for it in items:
                    end = max(end, it.GetEnd())
        return end

    def AddTrack(self, kind):
        self.tracks[kind][len(self.tracks[kind]) + 1] = []
        return True

    def InsertFusionTitleIntoTimeline(self, _):
        it = _MockItem("Text+", self.GetEndFrame() + 48, self.GetEndFrame() + 168, with_comp=True)
        self.tracks["video"][max(self.tracks["video"])].append(it)
        return it

    def AddMarker(self, *args):
        self.markers.append(args)
        return True

    def Export(self, path, *_):
        with open(path, "w", encoding="utf8") as fh:
            fh.write("DRT")
        return True


class _MockMP:
    def __init__(self, proj):
        self.proj, self.root = proj, _MockFolder("Master")
        self.cur, self.import_calls = self.root, []

    def GetRootFolder(self): return self.root
    def SetCurrentFolder(self, f): self.cur = f; return True

    def AddSubFolder(self, parent, name):
        nf = _MockFolder(name)
        parent.subs.append(nf)
        return nf

    def ImportMedia(self, paths):
        self.import_calls.append(list(paths))
        out = []
        for p in paths:
            c = _MockClip(p, "Video")
            self.cur.clips.append(c)
            out.append(c)
        return out

    def MoveClips(self, clips, dst):
        def walk(f):
            yield f
            for s in f.subs:
                yield from walk(s)
        for f in walk(self.root):
            f.clips = [c for c in f.clips if c not in clips]
        dst.clips.extend(clips)
        return True

    def CreateEmptyTimeline(self, name):
        tl = _MockTimeline(name)
        self.proj.timelines.append(tl)
        self.cur.clips.append(_MockClip("", "Timeline", name))
        return tl

    def AppendToTimeline(self, entries):
        tl, out = self.proj.cur_tl, []
        for e in entries:
            kind = "audio" if e["mediaType"] == 2 else "video"
            tr = e["trackIndex"]
            while tl.GetTrackCount(kind) < tr:
                tl.AddTrack(kind)
            it = _MockItem(e["mediaPoolItem"].GetName(), e["recordFrame"], e["recordFrame"] + (e["endFrame"] - e["startFrame"]), e["mediaPoolItem"])
            tl.tracks[kind][tr].append(it)
            out.append(it)
        return out


class _MockProject:
    def __init__(self, name):
        self._name = name
        self.settings = {"timelineResolutionWidth": "1920", "timelineResolutionHeight": "1080", "timelineFrameRate": "24"}
        self.mp = _MockMP(self)
        self.timelines, self.cur_tl = [], None

    def GetName(self): return self._name
    def SetSettings(self, d): self.settings.update(d); return True
    def GetSetting(self, k): return self.settings.get(k)
    def GetMediaPool(self): return self.mp
    def SetCurrentTimeline(self, tl): self.cur_tl = tl; return True
    def GetCurrentTimeline(self): return self.cur_tl
    def GetTimelineCount(self): return len(self.timelines)
    def GetTimelineByIndex(self, i): return self.timelines[i - 1]

    def ExportCurrentFrameAsStill(self, path):
        with open(path, "wb") as fh:
            fh.write(b"\xff\xd8\xff\xd9")
        return True


class _MockPM:
    def __init__(self):
        self.folders, self.cur_folder = {"": []}, ""
        self.projects, self.loaded, self.saved = {}, set(), set()
        self.cur, self.closed, self.deleted = None, [], []

    def GotoRootFolder(self): self.cur_folder = ""; return True
    def GetFolderListInCurrentFolder(self): return list(self.folders.get(self.cur_folder, []))
    def GetProjectListInCurrentFolder(self): return [n for (f, n) in self.saved if f == self.cur_folder]
    def GetCurrentProject(self): return self.cur

    def CreateFolder(self, name):
        self.folders.setdefault(self.cur_folder, []).append(name)
        sub = f"{self.cur_folder}/{name}" if self.cur_folder else name
        self.folders.setdefault(sub, [])
        return True

    def OpenFolder(self, name):
        sub = f"{self.cur_folder}/{name}" if self.cur_folder else name
        if sub in self.folders:
            self.cur_folder = sub
            return True
        return False

    def SaveProject(self):
        if self.cur:
            self.saved.add((self.cur_folder, self.cur.GetName()))
        return True

    def CreateProject(self, name):
        if (self.cur_folder, name) in self.projects:
            return None
        p = _MockProject(name)
        self.projects[(self.cur_folder, name)] = p
        self.loaded.add((self.cur_folder, name))
        self.cur = p
        return p

    def LoadProject(self, name):
        p = self.projects.get((self.cur_folder, name))
        if p:
            self.loaded.add((self.cur_folder, name))
            self.cur = p
        return p

    def CloseProject(self, proj):
        key = (self.cur_folder, proj.GetName())
        self.loaded.discard(key)
        if key not in self.saved:
            self.projects.pop(key, None)
        self.closed.append(proj.GetName())
        return True

    def DeleteProject(self, name):
        key = (self.cur_folder, name)
        if key in self.loaded:
            return False
        self.projects.pop(key, None)
        self.saved.discard(key)
        self.deleted.append(name)
        return True

    def ExportProject(self, name, path):
        with open(path, "w", encoding="utf8") as fh:
            fh.write(name)
        return True

    def ImportProject(self, drp_path, test_name):
        with open(drp_path, encoding="utf8") as fh:
            src_name = fh.read()
        src = self.projects[(self.cur_folder, src_name)]
        clone = _MockProject(test_name)
        clone.timelines = list(src.timelines)
        self.projects[(self.cur_folder, test_name)] = clone
        self.saved.add((self.cur_folder, test_name))
        return True


class _MockResolve:
    EXPORT_DRT = 1
    EXPORT_NONE = 0

    def __init__(self):
        self.pm = _MockPM()

    def GetProjectManager(self): return self.pm

    def Fusion(self):
        class F:
            class FM:
                def AddFont(self, _): pass
            FontManager = FM()
        return F()


def test_build_verify_rollback_and_cleanup():
    with tempfile.TemporaryDirectory() as td:
        fonts_dir = os.path.join(td, "fonts")
        out_dir = os.path.join(td, "out")
        chk_dir = os.path.join(td, "check")
        media_parent = os.path.join(td, "media_parent")
        media_dir = os.path.join(media_parent, "clips")
        for d in (fonts_dir, out_dir, chk_dir, media_dir):
            os.makedirs(d)
        for fn in ("arialbd.ttf", "arial.ttf"):
            with open(os.path.join(fonts_dir, fn), "wb") as fh:
                fh.write(b"TTF")
        clip_a = os.path.join(media_dir, "clipA.mp4")
        with open(clip_a, "wb") as fh:
            fh.write(b"dummy")
        stale = os.path.join(chk_dir, "99999 stale.jpg")
        with open(stale, "wb") as fh:
            fh.write(b"OLD")

        spec_v1 = {
            "project": "2026-12 Demo",
            "project_folder": "01_Client",
            "timeline": "Demo v1",
            "width": 1080,
            "height": 1920,
            "fps": "23.976",
            "media_root": media_dir,
            "out_dir": out_dir,
            "check_dir": chk_dir,
            "fonts": fonts_dir,
            "zero": 0,
            "clips": [{"file": clip_a, "src": [0, 120], "src_fps": 23.976, "at": 0}],
            "labels": [{"name": "L1", "t": [0.5, 3.0], "at": [60, 300], "title": "My Title", "body": "Hello"}],
        }
        sp1 = os.path.join(td, "v1.json")
        with open(sp1, "w", encoding="utf8") as fh:
            json.dump(spec_v1, fh)
        with redirect_stdout(io.StringIO()):
            assert prep.prepare(sp1, measure_fn=_fake_measure) == 0
        ready1 = os.path.join(td, "v1.ready.json")

        r = _MockResolve()
        res1 = bld.build(r, ready1)
        assert res1["reused_project"] is False
        assert not os.path.exists(stale)
        assert r.pm.cur_folder == "01_Client"

        # Old default comp deleted; only imported comp remains with MediaOut connected & title captured
        lbl_item = r.pm.cur.cur_tl.tracks["video"][2][0]
        assert len(lbl_item.GetFusionCompNameList()) == 1
        rows = bld.describe(r.pm.cur.cur_tl)
        lbl_row = [row for row in rows if row[2] == "L1"][0]
        assert lbl_row[6] == "My Title" and lbl_row[7] == "Hello" and lbl_row[8] is True

        v1 = bld.verify(r, ready1)
        assert v1["same"] is True and v1["missing"] == [] and v1["disconnected"] == []
        assert "zz import test - 2026-12 Demo" in r.pm.closed
        assert "zz import test - 2026-12 Demo" in r.pm.deleted

        # Disconnecting MediaOut must make verify() fail
        comp = lbl_item.GetFusionCompByIndex(1)
        mo = comp.FindToolByID("MediaOut")
        saved_out = mo.Input.GetConnectedOutput()
        mo.Input = None
        try:
            bld.verify(r, ready1)
            assert False, "expected verify() to fail when MediaOut is disconnected"
        except AssertionError as exc:
            assert "disconnected MediaOut" in str(exc)
        mo.Input = saved_out

        # Reuse project for v2
        spec_v2 = dict(spec_v1, timeline="Demo v2", reuse_project=True)
        sp2 = os.path.join(td, "v2.json")
        with open(sp2, "w", encoding="utf8") as fh:
            json.dump(spec_v2, fh)
        with redirect_stdout(io.StringIO()):
            assert prep.prepare(sp2, measure_fn=_fake_measure) == 0
        ready2 = os.path.join(td, "v2.ready.json")

        res2 = bld.build(r, ready2)
        assert res2["reused_project"] is True
        assert len(r.pm.cur.mp.import_calls) == 1
        tl_root = next(f for f in r.pm.cur.mp.root.subs if f.GetName() == "00_Timelines")
        arch = next(f for f in tl_root.subs if f.GetName() == "Archive")
        assert any(c.GetName() == "Demo v1" for c in arch.clips)
        assert bld.verify(r, ready2)["same"] is True

        cl = bld.cleanup_scratch(ready2)
        assert cl["removed"] >= 2
        assert not os.path.exists(ready2)
        assert os.path.isfile(bld.files(spec_v2)[0])

        # Failure rollback on newly created project
        bad_spec = dict(spec_v1, project="Broken Demo", timeline="Broken v1", fonts=os.path.join(td, "missing_fonts"))
        try:
            bld.build(r, bad_spec)
            assert False, "expected missing fonts to raise"
        except FileNotFoundError:
            pass
        assert ("01_Client", "Broken Demo") not in r.pm.projects
        assert "Broken Demo" in r.pm.closed


def test_consent_and_still_deletion_guards():
    with tempfile.TemporaryDirectory() as td:
        fonts_dir = os.path.join(td, "fonts")
        out_dir = os.path.join(td, "out")
        chk_dir = os.path.join(td, "check")
        media_parent = os.path.join(td, "media_parent")
        media_dir = os.path.join(media_parent, "clips")
        for d in (fonts_dir, out_dir, chk_dir, media_dir):
            os.makedirs(d)
        for fn in ("arialbd.ttf", "arial.ttf"):
            with open(os.path.join(fonts_dir, fn), "wb") as fh:
                fh.write(b"TTF")
        clip_a = os.path.join(media_dir, "clipA.mp4")
        with open(clip_a, "wb") as fh:
            fh.write(b"dummy")

        def _make_spec(clips, check_dir=chk_dir):
            return {
                "project": "Guard Demo",
                "timeline": "Guard v1",
                "width": 1080,
                "height": 1920,
                "fps": "23.976",
                "media_root": media_dir,
                "out_dir": out_dir,
                "check_dir": check_dir,
                "fonts": fonts_dir,
                "zero": 0,
                "clips": clips,
                "labels": [{"name": "L1", "t": [0.5, 3.0], "at": [60, 300], "body": "Hello"}],
            }

        # 1. Any consent keyword without explicit consent_confirmed: true MUST FAIL (including negated, revoked, expired, declined, free-text)
        for label_case, clip_extra in (
            ("negated", {"who_is_in_frame": "guest child, no consent on file"}),
            ("pending", {"who_is_in_frame": "guest child (consent on file: pending)"}),
            ("revoked", {"who_is_in_frame": "guest child, consent on file revoked"}),
            ("expired", {"who_is_in_frame": "guest child, consent on file (expired)"}),
            ("declined", {"who_is_in_frame": "consent on file for parent; child declined"}),
            ("freetext_only", {"who_is_in_frame": "guest child, consent on file"}),
            ("minor", {"who_is_in_frame": "minor at event"}),
            ("explicit_false", {"who_is_in_frame": "guest child, consent on file", "consent_confirmed": False}),
        ):
            sp = os.path.join(td, f"consent_{label_case}.json")
            c = dict({"file": clip_a, "src": [0, 100], "src_fps": 23.976, "at": 0}, **clip_extra)
            with open(sp, "w", encoding="utf8") as fh:
                json.dump(_make_spec([c]), fh)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = prep.prepare(sp, measure_fn=_fake_measure)
            assert rc == 1 and "needs human consent confirmation" in buf.getvalue(), (label_case, buf.getvalue())

        # 1b. Custom brand profile with narrow consent_keywords MUST union with built-in defaults (still catches "minor" and custom term)
        custom_brand = os.path.join(td, "custom_brand.json")
        with open(custom_brand, "w", encoding="utf8") as fh:
            json.dump({"consent_keywords": ["visitor"]}, fh)
        for label_case, who_val in (("default_minor", "minor at event"), ("custom_visitor", "visitor on tour")):
            sp = os.path.join(td, f"brand_consent_{label_case}.json")
            c = {"file": clip_a, "src": [0, 100], "src_fps": 23.976, "at": 0, "who_is_in_frame": who_val}
            with open(sp, "w", encoding="utf8") as fh:
                json.dump(_make_spec([c]), fh)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = prep.prepare(sp, brand_override=custom_brand, measure_fn=_fake_measure)
            assert rc == 1 and "needs human consent confirmation" in buf.getvalue(), (label_case, buf.getvalue())

        # 2. Explicit consent_confirmed: true PASSES; unannotated clips still reported individually
        sp_ok = os.path.join(td, "consent_ok.json")
        clips_ok = [
            {"file": clip_a, "src": [0, 50], "src_fps": 23.976, "at": 0, "who_is_in_frame": "minor at event", "consent_confirmed": True},
            {"file": clip_a, "src": [50, 100], "src_fps": 23.976, "at": 50, "who_is_in_frame": "guest child", "consent_confirmed": True},
            {"file": clip_a, "src": [100, 150], "src_fps": 23.976, "at": 100},
        ]
        with open(sp_ok, "w", encoding="utf8") as fh:
            json.dump(_make_spec(clips_ok), fh)
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = prep.prepare(sp_ok, measure_fn=_fake_measure)
        assert rc == 0, buf.getvalue()
        assert "clips missing who_is_in_frame (clip 3 (clipA.mp4))" in buf.getvalue(), buf.getvalue()

        # 3. check_dir overlapping clip source media folder MUST FAIL in prepare(), build(), and cleanup_scratch()
        for bad_chk in (media_dir, media_parent, os.path.join(media_dir, "nested_check")):
            bad_s = _make_spec([{"file": clip_a, "src": [0, 100], "src_fps": 23.976, "at": 0}], check_dir=bad_chk)
            sp_chk = os.path.join(td, "bad_chk.json")
            with open(sp_chk, "w", encoding="utf8") as fh:
                json.dump(bad_s, fh)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = prep.prepare(sp_chk, measure_fn=_fake_measure)
            assert rc == 1 and "must not overlap clip 1 source directory" in buf.getvalue(), (bad_chk, buf.getvalue())
            try:
                bld.build(_MockResolve(), bad_s)
                assert False, f"build() should reject check_dir={bad_chk}"
            except AssertionError as exc:
                assert "must not overlap clip 1 source directory" in str(exc)
            try:
                bld.cleanup_scratch(bad_s)
                assert False, f"cleanup_scratch() should reject check_dir={bad_chk}"
            except AssertionError as exc:
                assert "must not overlap clip 1 source directory" in str(exc)

        # 4. Non-generated camera JPGs in check_dir MUST SURVIVE build(), cleanup_scratch(), and sheet --clean-stills
        camera_jpg = os.path.join(chk_dir, "IMG_0001.jpg")
        gen_stale = os.path.join(chk_dir, "99999 stale.jpg")
        with open(camera_jpg, "wb") as fh:
            fh.write(b"CAMERA")
        with open(gen_stale, "wb") as fh:
            fh.write(b"STALE")

        ready_ok = os.path.join(td, "consent_ok.ready.json")
        r = _MockResolve()
        bld.build(r, ready_ok)
        assert os.path.isfile(camera_jpg), "camera photo was deleted by build()!"
        assert not os.path.exists(gen_stale), "stale generated still was not cleaned by build()"
        assert any(fn.endswith(" L1.jpg") for fn in os.listdir(chk_dir))

        cl = bld.cleanup_scratch(ready_ok)
        assert os.path.isfile(camera_jpg), "camera photo was deleted by cleanup_scratch()!"
        assert not any(fn.endswith(" L1.jpg") for fn in os.listdir(chk_dir))

        # Direct generated-still pattern checks (runs even without Pillow in stdlib-only CI)
        for mod in (prep, bld):
            assert mod._is_generated_still("00042 L1.jpg")
            assert mod._is_generated_still(os.path.join(chk_dir, "99999 stale.jpg"))
            assert not mod._is_generated_still("IMG_0001.jpg")
            assert not mod._is_generated_still("DSC01234.JPG")
            assert not mod._is_generated_still("1234 short.jpg")

        # Test sheet --clean-stills preserves non-generated JPGs if PIL is installed
        try:
            from PIL import Image
        except ImportError:
            Image = None
        if Image is not None:
            Image.new("RGB", (20, 20), "red").save(camera_jpg)
            gen_frame = os.path.join(chk_dir, "00042 L1.jpg")
            Image.new("RGB", (20, 20), "blue").save(gen_frame)
            out_sheet = os.path.join(out_dir, "sheet.png")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = prep.sheet(chk_dir, out_sheet, clean_stills=True)
            assert rc == 0, buf.getvalue()
            assert os.path.isfile(camera_jpg), "camera photo was deleted by sheet --clean-stills!"
            assert not os.path.exists(gen_frame), "generated still was not cleaned by sheet --clean-stills"
            assert "preserved 1 non-generated .jpg file(s)" in buf.getvalue(), buf.getvalue()


if __name__ == "__main__":
    test_prepare_with_brand_profile()
    test_audit_classification()
    test_template_group_lua_generation()
    test_build_verify_rollback_and_cleanup()
    test_consent_and_still_deletion_guards()
    print("OK    test_video_resolve passed")
