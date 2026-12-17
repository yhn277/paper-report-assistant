import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import dispatch
import figure_diff as figs
import fill_template as fill
import package_skill as package


class Pipeline(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.path = Path(td.name)
        self.assets = {"skills": dict.fromkeys(
            ("academic-writing-skills", "nature-paper-xray", "paper-analyzer", "slide-maker"), True),
            "assets": {"editorial-magazine": True}}

    def status(self, packages=()):
        bins = [dict(name=n, path=n) for n in ("soffice", "pdftotext")]
        return [job["status"] for job in dispatch.jobs("both", packages, bins, {"tag":"OK"}, self.assets)]

    def test_no_slide_maker(self):
        self.assets["skills"]["slide-maker"] = None
        self.assertEqual(self.status(), [0,2])

    def test_no_report_tools(self):
        self.assets = {"skills": {"slide-maker": True}}
        self.assertEqual(self.status(), [2,0])

    def test_path_failure(self):
        self.assets = {"error":"unreadable"}
        self.assertEqual(self.status(), [2,2])

    def test_browser_is_sufficient(self):
        self.assertEqual(self.status([dict(name="cairosvg",tag="MISS")]), [0,0])

    def test_captions(self):
        pages = [(1,"See Figure 3. Text\nFigure 1. Test\nFigure S2."), (2,"图 2：标题")]
        self.assertEqual(figs.collect_captions(pages), {1:[1],2:[2]})

    def test_unnamed_regions(self):
        for name in ("p8_fig_7.png","p3_Figure1.png","fig4.txt","fig2.jpg"):
            (self.path/name).write_bytes(b"fixture")
        (self.path/"fig3.png").touch()
        self.assertEqual(figs.parse_detected([], self.path), [1,2])

    def test_no_caption_not_success(self):
        with patch.object(figs,"read_pages",return_value=([(1,"body only")],"test")), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(figs.main(["--pdf", __file__, "--json"]), 2)

    def test_split_caption(self):
        try:
            import pymupdf
        except ImportError:
            self.skipTest("requires PyMuPDF")
        pdf = self.path/"test.pdf"
        with pymupdf.open() as doc:
            p = doc.new_page()
            for i in range(60):
                p.draw_line((30,30+i),(150,30+i))
            doc.new_page().insert_text((40,50),"Figure 4. Example")
            doc.save(pdf)
        self.assertEqual(figs.candidate_pages(pdf,{4:[2]})[4], [1,2])

    def test_navigation_targets(self):
        t = fill.DEFAULT_TPL.read_text(encoding="utf8")
        html = fill.finalize(fill.VAR_RE.sub("sample",t))
        self.assertFalse(fill.validate_html(html)[0])
        self.assertTrue(fill.validate_html(html.replace('id="s4"','id="s5"'))[0])

    def test_package(self):
        dest = self.path/"test.zip"
        package.build(dest,False)
        with zipfile.ZipFile(dest) as z:
            names = z.namelist()
            skill = z.read("SKILL.md").decode()
            self.assertIn("SKILL.md", names)
            self.assertFalse(any(n.startswith("paper-report-assistant/") for n in names))
            self.assertIn("scripts/dispatch.py", names)
            self.assertFalse(any(n.startswith("tests/") for n in names))
            self.assertFalse(any(n.endswith((".pdf",".pptx",".pyc")) for n in names))
            head = skill.split("\n---", 1)[0]
            self.assertNotIn("metadata:", head)
            for key in ("name", "display_name", "display_name_en", "description",
                        "description_zh", "description_en", "version", "author",
                        "examples_zh", "examples_en"):
                self.assertIn("\n%s: " % key, head)
            src, _, _ = package.read_frontmatter(package.ROOT / "SKILL.md")
            self.assertIn("\nversion: %s\n" % src["version"], head)
            self.assertIn('examples_zh: ["', head)
            data, _, err = package.read_frontmatter_from_text(skill)
            self.assertIsNone(err)
            self.assertEqual(data["version"], src["version"])
            self.assertEqual(len(data["examples_zh"]), 3)
