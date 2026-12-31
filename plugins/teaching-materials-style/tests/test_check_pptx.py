#!/usr/bin/env python3
# reads: skills/pptx-decks/scripts skills/pptx-decks/references/animation-xml.md
"""python3 test_check_pptx.py: check_pptx.py on small made-up files."""
import contextlib, importlib.util, io, json, shutil, sys, tempfile, unittest, zipfile
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
F = Path(__file__).resolve().parent.parent / "skills" / "pptx-decks" / "scripts" / "check_pptx.py"
spec = importlib.util.spec_from_file_location("check_pptx", F)
cp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cp)

NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
      'xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main" xmlns:p159="http://schemas.microsoft.com/office/powerpoint/2015/09/main" '
      'xmlns:psez="http://schemas.microsoft.com/office/powerpoint/2016/sectionzoom" xmlns:psuz="http://schemas.microsoft.com/office/powerpoint/2016/summaryzoom"')
T = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"


def solid(c):
    return f'<a:solidFill><a:srgbClr val="{c}"/></a:solidFill>' if c else ""


def shape(i=2, text="Text", color="171512", fill="", name="Box", box=(0, 0, 100, 100), geom='<a:prstGeom prst="rect"/>', extra="", ph=""):
    body = f'<p:txBody><a:bodyPr/><a:p><a:r><a:rPr>{solid(color)}</a:rPr><a:t>{text}</a:t></a:r></a:p></p:txBody>' if text is not None else ""
    x, y, w, h = box
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="{name}"/><p:cNvSpPr/><p:nvPr>{ph}</p:nvPr></p:nvSpPr><p:spPr><a:xfrm><a:off x="{x}" y="{y}"/>'
            f'<a:ext cx="{w}" cy="{h}"/></a:xfrm>{geom}{solid(fill)}{extra}</p:spPr>{body}</p:sp>')


def picture(i=9, name="Shot", box=(0, 0, 1000, 600)):
    x, y, w, h = box
    return (f'<p:pic><p:nvPicPr><p:cNvPr id="{i}" name="{name}"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr><p:blipFill/><p:spPr><a:xfrm><a:off x="{x}" y="{y}"/>'
            f'<a:ext cx="{w}" cy="{h}"/></a:xfrm></p:spPr></p:pic>')


def effect(i=2, node="clickEffect", cls="entr", dur=150, delay=0, grp="0", inner=""):
    g = f'grpId="{grp}"' if grp is not None else ""
    return (f'<p:par><p:cTn presetID="10" presetClass="{cls}" {g} nodeType="{node}"><p:stCondLst><p:cond delay="{delay}"/></p:stCondLst><p:childTnLst>'
            f'<p:animEffect><p:cBhvr><p:cTn dur="{dur}"/><p:tgtEl><p:spTgt spid="{i}"/></p:tgtEl></p:cBhvr></p:animEffect>{inner}</p:childTnLst></p:cTn></p:par>')


def timing(*steps, builds=(("2", "0"),)):
    """Each step is a string of effects played on one click."""
    out = "".join('<p:par><p:cTn fill="hold"><p:stCondLst><p:cond delay="indefinite"/></p:stCondLst><p:childTnLst><p:par><p:cTn fill="hold"><p:stCondLst>'
                  f'<p:cond delay="0"/></p:stCondLst><p:childTnLst>{s}</p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par>' for s in steps)
    return ('<p:timing><p:tnLst><p:par><p:cTn dur="indefinite" nodeType="tmRoot"><p:childTnLst><p:seq><p:cTn dur="indefinite" nodeType="mainSeq"><p:childTnLst>'
            f'{out}</p:childTnLst></p:cTn></p:seq></p:childTnLst></p:cTn></p:par></p:tnLst><p:bldLst>'
            + "".join(f'<p:bldP spid="{s}" grpId="{g}"/>' for s, g in builds) + '</p:bldLst></p:timing>')


def morph(fallback="<p:fade/>", dur=500):
    return (f'<mc:AlternateContent><mc:Choice Requires="p159"><p:transition p14:dur="{dur}"><p159:morph option="byObject"/></p:transition></mc:Choice>'
            f'<mc:Fallback><p:transition>{fallback}</p:transition></mc:Fallback></mc:AlternateContent>')


def rels(*items):
    return ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(f'<Relationship Id="{i}" Type="{T}{k}" Target="{t}"/>' for i, k, t in items) + '</Relationships>')


class Check(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)

    def deck(self, *slides, pres="", parts=None, master="", bg="FCFBFB"):
        """slides: (shapes, what follows p:cSld), or only the shapes."""
        slides = [s if isinstance(s, tuple) else (s, "") for s in slides]
        files = {
            "ppt/presentation.xml": f'<p:presentation {NS}><p:sldIdLst>' + "".join(f'<p:sldId id="{256 + i}" r:id="s{i}"/>' for i in range(len(slides)))
            + f'</p:sldIdLst><p:sldSz cx="1000" cy="600"/>{pres}</p:presentation>',
            "ppt/_rels/presentation.xml.rels": rels(*((f"s{i}", "slide", f"slides/slide{i + 1}.xml") for i in range(len(slides)))),
            "ppt/slideLayouts/slideLayout1.xml": f'<p:sldLayout {NS}><p:cSld><p:spTree/></p:cSld></p:sldLayout>',
            "ppt/slideLayouts/_rels/slideLayout1.xml.rels": rels(("m", "slideMaster", "../slideMasters/slideMaster1.xml")),
            "ppt/slideMasters/slideMaster1.xml": f'<p:sldMaster {NS}><p:cSld><p:bg><p:bgPr>{solid(bg)}</p:bgPr></p:bg><p:spTree>{master}</p:spTree></p:cSld>'
                                                 '<p:clrMap tx1="dk1" bg1="lt1" accent1="accent1"/></p:sldMaster>',
            "ppt/slideMasters/_rels/slideMaster1.xml.rels": rels(("t", "theme", "../theme/theme1.xml")),
            "ppt/theme/theme1.xml": f'<a:theme {NS}><a:themeElements><a:clrScheme name="x"><a:dk1><a:sysClr val="windowText" lastClr="000000"/></a:dk1>'
                                    '<a:lt1><a:srgbClr val="FFFFFF"/></a:lt1><a:accent1><a:srgbClr val="027874"/></a:accent1></a:clrScheme></a:themeElements></a:theme>'}
        for i, (body, after) in enumerate(slides, 1):
            files[f"ppt/slides/slide{i}.xml"] = f'<p:sld {NS}><p:cSld><p:spTree>{body}</p:spTree></p:cSld>{after}</p:sld>'
            files[f"ppt/slides/_rels/slide{i}.xml.rels"] = rels(("l", "slideLayout", "../slideLayouts/slideLayout1.xml"))
        files.update(parts or {})
        path = self.dir / "deck.pptx"
        with zipfile.ZipFile(path, "w") as z:
            for k, v in files.items():
                if v is not None:
                    z.writestr(k, v)
        return path

    def kinds(self, *slides, **kw):
        return [f[1] for f in cp.check(self.deck(*slides, **kw))[1]]

    def test_a_good_deck(self):
        s = shape() + shape(3, text=None, name="Token")
        two = effect() + effect(3, "withEffect", dur=850, delay=150)
        self.assertEqual(self.kinds((s, timing(two, effect())), shape()), [])

    def test_trigger(self):
        self.assertEqual(self.kinds((shape(), timing(effect() + effect(node="afterEffect")))), ["trigger"])
        for node in ("afterEffect", "withEffect"):
            self.assertEqual(self.kinds((shape(), timing(effect(node=node)))), ["trigger"])

    def test_effect(self):
        for cls in ("exit", "emph", "mediacall"):
            self.assertEqual(self.kinds((shape(), timing(effect(cls=cls)))), ["effect"])

    def test_time(self):
        for dur, delay, want in ((1000, 0, []), (1001, 0, ["time"]), (850, 150, []), (850, 151, ["time"])):
            with self.subTest(dur=dur, delay=delay):
                self.assertEqual(self.kinds((shape(), timing(effect(dur=dur, delay=delay)))), want)
        self.assertEqual(self.kinds((shape(), '<p:transition p14:dur="500"/>')), [])
        self.assertEqual(self.kinds((shape(), '<p:transition p14:dur="700"/>')), ["time"])

    def test_a_repeated_effect_never_ends(self):
        for repeat, want in (("indefinite", ["time"]), ("3000", []), ("9000", ["time"])):
            self.assertEqual(self.kinds((shape(), timing(effect().replace('dur="150"', f'dur="150" repeatCount="{repeat}"')))), want)

    def path(self, entr="0", path="1", builds=(("2", "0"), ("2", "1")), x="5550", body=None):
        move = f'<p:animMotion path="M 0 0 L 0.1 0 E"><p:cBhvr><p:cTn dur="850"/><p:tgtEl><p:spTgt spid="2"/></p:tgtEl></p:cBhvr><p:rCtr x="{x}" y="0"/></p:animMotion>'
        steps = effect(grp=entr) + effect(node="withEffect", cls="path", grp=path, delay=150, dur=850, inner=move)
        return self.kinds((body or shape(), timing(steps, builds=builds)))

    def test_path(self):
        self.assertEqual(self.path(), [])
        self.assertEqual(self.path(x="0.0555"), ["path"])
        self.assertEqual(self.path(path="0"), ["path"])
        self.assertEqual(self.path(builds=(("2", "0"),)), ["path"])
        self.assertEqual(self.path(builds=(), body=shape(text=None)), [])
        # PowerPoint itself writes no grpId for pictures and groups
        self.assertEqual(self.path(entr=None, path=None, builds=(), body=picture(2, box=(0, 0, 9, 9))), [])

    def test_target(self):
        self.assertEqual(self.kinds((shape(), timing(effect(7)))), ["target"])

    def test_morph(self):
        a, b = shape(name="!!screen"), shape(name="!!other")
        self.assertEqual(self.kinds(a, (a, morph())), [])
        self.assertEqual(self.kinds(a, (b, morph())), ["morph"])
        self.assertEqual(self.kinds(a, (a, morph(fallback=""))), ["morph"])
        self.assertEqual(self.kinds(a, (a, morph(dur=2000))), ["time"])

    def test_sections_and_zooms(self):
        def sections(*groups):
            return ('<p:extLst><p:ext><p14:sectionLst>' + "".join(f'<p14:section id="{{{i}}}"><p14:sldIdLst>' + "".join(f'<p14:sldId id="{x}"/>' for x in g)
                    + '</p14:sldIdLst></p14:section>' for i, g in enumerate(groups)) + '</p14:sectionLst></p:ext></p:extLst>')
        s = shape()
        self.assertEqual(self.kinds(s, s, pres=sections([256], [257])), [])
        self.assertEqual(self.kinds(s, s, pres=sections([256])), ["section"])
        self.assertEqual(self.kinds(s, s, pres=sections([256, 257], [257])), ["section"])
        self.assertEqual(self.kinds(s, s, pres=sections([257], [256])), ["section"])
        zoom = '<p:graphicFrame><psez:sectionZm><psez:sectionZmObj sectionId="{%d}"/></psez:sectionZm></p:graphicFrame>'
        self.assertEqual(self.kinds(s + zoom % 0, pres=sections([256])), [])
        self.assertEqual(self.kinds(s + zoom % 5, pres=sections([256])), ["section"])
        self.assertEqual(self.kinds(s + '<p:graphicFrame><psuz:summaryZm/></p:graphicFrame>'), ["zoom"])

    def test_contrast(self):
        for color, fill, want in (("6D645A", "", []), ("ACA49A", "", ["contrast"]), ("FFFFFF", "027874", []), ("171512", "027874", ["contrast"]),
                                  ("027874", "E1EFEE", []), ("0E827D", "E1EFEE", ["contrast"]), (None, "", []), ("777777", "FFFFFF", ["contrast"])):
            with self.subTest(color=color, fill=fill):
                self.assertEqual(self.kinds(shape(color=color, fill=fill)), want)

    def test_contrast_uses_what_lies_beneath(self):
        dark = shape(2, text=None, fill="171512", box=(0, 0, 500, 500))
        label = shape(3, color="FFFFFF", box=(10, 10, 50, 50))
        self.assertEqual(self.kinds(dark + label), [])
        self.assertEqual(self.kinds(label + dark), ["contrast"])
        self.assertEqual(self.kinds(dark + shape(3, color="FFFFFF", box=(600, 10, 50, 50))), ["contrast"])
        self.assertEqual(self.kinds(label, master=dark), [])
        self.assertEqual(self.kinds(picture() + label), ["contrast-bg"])
        group = ('<p:grpSp><p:nvGrpSpPr/><p:grpSpPr><a:xfrm><a:off x="600" y="0"/><a:ext cx="100" cy="100"/><a:chOff x="0" y="0"/><a:chExt cx="50" cy="50"/></a:xfrm></p:grpSpPr>%s</p:grpSp>')
        far = shape(2, text=None, fill="171512", box=(600, 0, 100, 100))
        self.assertEqual(self.kinds(far + group % shape(3, color="FFFFFF", box=(20, 20, 10, 10))), [])

    def test_theme_colors_and_transparency(self):
        def scheme(inner):
            return shape(color=None).replace("<a:rPr></a:rPr>", f'<a:rPr><a:solidFill><a:schemeClr val="{inner}</a:schemeClr></a:solidFill></a:rPr>')
        self.assertEqual(self.kinds(scheme('accent1">')), [])
        self.assertEqual(self.kinds(scheme('accent1"><a:lumMod val="40000"/><a:lumOff val="60000"/>')), ["contrast"])
        self.assertEqual(self.kinds(scheme('tx1"><a:lumMod val="50000"/><a:lumOff val="50000"/>')), ["contrast"])  # gray
        self.assertEqual(self.kinds(scheme('tx1"><a:alpha val="30000"/>')), ["contrast"])
        self.assertEqual(self.kinds(scheme('tx1"><a:hueMod val="30000"/>')), ["contrast-bg"])
        self.assertEqual(self.kinds((scheme('tx1">'), '<p:clrMapOvr><a:overrideClrMapping tx1="lt1" bg1="dk1"/></p:clrMapOvr>')), ["contrast"])

    def test_only_the_slide_itself_is_reported(self):
        self.assertEqual(self.kinds(shape(box=(500, 300, 9, 9)), master=shape(5, text="Pale", color="EEEEEE", extra="<a:effectLst><a:outerShdw/></a:effectLst>")), [])

    def test_table_cells(self):
        def table(color, fill):
            return ('<p:graphicFrame><p:xfrm><a:off x="0" y="0"/><a:ext cx="100" cy="100"/></p:xfrm><a:graphic><a:graphicData><a:tbl><a:tr><a:tc><a:txBody><a:p><a:r>'
                    f'<a:rPr>{solid(color)}</a:rPr><a:t>Cell</a:t></a:r></a:p></a:txBody><a:tcPr>{solid(fill)}</a:tcPr></a:tc></a:tr></a:tbl></a:graphicData></a:graphic></p:graphicFrame>')
        self.assertEqual(self.kinds(table("171512", "EEECEA")), [])
        self.assertEqual(self.kinds(table("ACA49A", "EEECEA")), ["contrast"])

    def test_decor(self):
        self.assertEqual(self.kinds(shape(extra='<a:effectLst><a:outerShdw/></a:effectLst>')), ["decor"])
        self.assertEqual(self.kinds(shape(geom='<a:prstGeom prst="roundRect"><a:avLst/></a:prstGeom>')), ["decor"])
        self.assertEqual(self.kinds(shape(geom='<a:prstGeom prst="roundRect"><a:avLst><a:gd name="adj" fmla="val 0"/></a:avLst></a:prstGeom>')), [])
        self.assertEqual(self.kinds(shape(geom='<a:prstGeom prst="ellipse"/>')), [])

    def test_wording(self):
        for text, want in (("① 第一步", ["symbol"]), ("完成 ✅", ["symbol"]), ("A → B ▲ 3 %", []), ("同上", ["wording"]), ("（同左）", ["wording"]), ("同上，但不限時", ["wording"]), ("同上下文切換", []), ("不同左右", [])):
            self.assertEqual(self.kinds(shape(text=text)), want)
        title = '<p:ph type="title"/>'
        self.assertEqual(self.kinds(shape(text="怎麼選？", ph=title)), ["title"])
        self.assertEqual(self.kinds(shape(text="怎麼選？")), [])

    def test_notes(self):
        def notes(text):
            return {"ppt/slides/_rels/slide1.xml.rels": rels(("l", "slideLayout", "../slideLayouts/slideLayout1.xml"), ("n", "notesSlide", "../notesSlides/notesSlide1.xml")),
                    "ppt/notesSlides/notesSlide1.xml": f'<p:notes {NS}><p:cSld><p:spTree>{shape(text=text, ph=chr(60) + "p:ph type=" + chr(34) + "body" + chr(34) + "/>")}</p:spTree></p:cSld></p:notes>'}
        self.assertEqual(self.kinds(shape(), parts=notes("Say\nhello")), ["notes"])
        self.assertEqual(self.kinds(shape(), parts=notes("")), [])

    def test_files(self):
        self.assertEqual(self.kinds(shape(), parts={"ppt/theme/theme1.xml": None, "ppt/slides/slide1.xml": f"<p:sld {NS}><p:cSld/></p:sld>"}), ["file"])
        self.assertEqual(self.kinds(shape(), parts={"docProps/app.xml": "<a><b></a>"}), ["file"])
        self.assertEqual(self.kinds(shape(), parts={"docProps/app.xml": '<!DOCTYPE a [<!ENTITY b "c">]><a>&b;</a>'}), ["file"])

    def test_flat_picture(self):
        self.assertEqual(self.kinds(picture()), ["picture"])
        self.assertEqual(self.kinds(picture() + shape(box=(0, 0, 9, 9), fill="FFFFFF")), [])

    def run_main(self, *args):
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["x", *map(str, args)]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            with self.assertRaises(SystemExit) as e:
                cp.main()
        return e.exception.code, out.getvalue()

    def test_output(self):
        code, out = self.run_main(self.deck(shape()))
        self.assertEqual((code, out.splitlines()[-1]), (0, "1 slide(s), 0 problem(s), 0 warning(s)"))
        self.assertIn("by hand: play", out)
        code, out = self.run_main(self.deck((shape(), timing(effect(dur=3000)))))
        self.assertEqual((code, out.splitlines()[-1]), (1, "1 slide(s), 1 problem(s), 0 warning(s)"))
        self.assertIn("animation-xml.md", out)
        self.assertNotIn("by hand", out)
        two = picture() + shape(2, text="One") + shape(3, text="Two")
        code, out = self.run_main(self.deck(two))
        self.assertEqual((code, out.splitlines()[-1]), (0, "1 slide(s), 0 problem(s), 1 warning(s)"))
        self.assertEqual(len(json.loads(self.run_main(self.deck(two), "--json")[1])), 1)
        bad = self.dir / "bad.pptx"
        bad.write_text("no")
        self.assertEqual(self.run_main(bad)[0], 2)
        self.assertEqual(self.run_main(self.deck())[0], 2)

    def test_reference_exists(self):
        self.assertTrue((F.parent.parent / "references" / "animation-xml.md").exists())


if __name__ == "__main__":
    unittest.main()
