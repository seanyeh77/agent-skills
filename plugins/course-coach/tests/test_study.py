#!/usr/bin/env python3
"""python3 test_study.py: the records of a course as study.py keeps them."""
import csv, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

STUDY = Path(__file__).parents[1] / "skills/course-coach/scripts/study.py"


class Study(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run_it("new", "os")
        (self.root / "os/units.csv").write_text("id,chapter,name,objective,level,priority,modes,pages\n"
                                                "u1,1,fork,Say what fork returns,Explain,High,Oral QA,3\nu2,1,exec,o,Apply,Low,Report,4\nu3,2,wait,o,Explain,Medium,Report,9\n")

    def run_it(self, *args, given=None, today="2027-01-10", code=0):
        r = subprocess.run([sys.executable, str(STUDY), "--today", today, *args], env={**os.environ, "STUDY_DIR": str(self.root)},
                           input=None if given is None else json.dumps(given), capture_output=True, text=True)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def log(self, unit, score, day, kind="practice", **more):
        return self.run_it("log", "os", given=[{"unit": unit, "score": score, "date": day, "kind": kind, **more}])

    def test_intervals(self):
        """1 after 0, 2 after 1, at least 3 and double after 2, at least 4 and three times after 3; Review from 7 days on"""
        for score, day, want in ((0, "2027-01-01", "Learning  High  Explain  fork  due 2027-01-02"), (1, "2027-01-02", "Learning  High  Explain  fork  due 2027-01-04"),
                                 (2, "2027-01-04", "due 2027-01-08"), (3, "2027-01-08", "Review  High  Explain  fork  due 2027-01-20"), (1, "2027-01-20", "Learning  High  Explain  fork  due 2027-01-22")):
            self.assertIn(want, self.log("u1", score, day))

    def test_diagnosis(self):
        self.assertIn("Learning  High  Explain  fork  due 2027-01-04", self.log("u1", 3, "2027-01-01", "diagnosis"))
        self.assertIn("due 2027-01-02", self.log("u2", 3, "2027-01-01", "diagnosis", level="Recall"))       # below the target level
        self.assertIn("u3  Gap", self.log("u3", 1, "2027-01-01", "diagnosis"))
        self.assertIn("never counted", self.run_it("log", "os", given=[{"unit": "u1", "score": 3, "kind": "diagnosis", "counted": "yes"}], code=1))

    def test_an_opening_question_that_is_not_counted(self):
        self.run_it("gap", "os", "u1", today="2027-01-01")
        self.assertIn("u1  Gap", self.log("u1", 0, "2027-01-02", "gap", counted="no"))
        self.assertIn("u1  Learning", self.log("u1", 2, "2027-01-02", "gap"))

    def test_due_before_the_exam(self):
        (self.root / "os/assessments.csv").write_text("name,date,mode,weight,scope\nmidterm,2027-01-12,Handwritten Recall,30,1\npast,2027-01-05,Report,5,*\n")
        self.assertIn("due 2027-01-11", self.log("u1", 3, "2027-01-10"))
        self.assertIn("due 2027-01-14", self.log("u3", 3, "2027-01-10"))      # not in its scope

    def test_weak(self):
        self.log("u1", 1, "2027-01-01")
        self.assertIn("WEAK", self.log("u1", 0, "2027-01-03"))
        self.assertNotIn("WEAK", self.log("u1", 2, "2027-01-04"))

    def test_next(self):
        self.log("u2", 3, "2027-01-01"); self.log("u1", 3, "2027-01-09", question="What does fork return?", feedback="Too Easy")
        out = self.run_it("next", "os")
        self.assertLess(out.index("u2"), out.index("u1"))       # due comes first, although u1 matters more
        self.assertIn("What does fork return?  feedback: Too Easy", out)
        self.assertNotIn("u3", out)                             # untested units are never practised

    def test_a_wrong_row_adds_nothing(self):
        before = (self.root / "os/attempts.csv").read_bytes()
        said = self.run_it("log", "os", given=[{"unit": "u1", "score": 3, "kind": "practice"}, {"unit": "u9", "score": 5, "kind": "practice"}], code=1)
        self.assertIn("no unit 'u9'", said); self.assertIn("score '5'", said)
        self.assertEqual((self.root / "os/attempts.csv").read_bytes(), before)
        self.assertIn("no column scroe", self.run_it("log", "os", given=[{"unit": "u1", "scroe": 3}], code=1))
        self.assertIn("not a course name", self.run_it("new", "../x", code=1))

    def test_text_survives(self):
        text = 'line 1, "quoted"\nline 2；中文'
        self.log("u1", 2, "2027-01-01", question=text)
        with (self.root / "os/attempts.csv").open(newline="", encoding="utf-8") as f:
            self.assertEqual(next(csv.DictReader(f))["question"], text)

    def test_new_keeps_what_is_there(self):
        self.log("u1", 2, "2027-01-01")
        before = {p.name: p.read_bytes() for p in (self.root / "os").iterdir()}
        self.run_it("new", "os")
        self.assertEqual({p.name: p.read_bytes() for p in (self.root / "os").iterdir()}, before)
        self.assertIn("os: 3 units  Untested 2  Gap 0  Learning 1  Review 0  due 1  weak 0", self.run_it("status"))
        self.assertIn("no mistakes", self.run_it("check", "os"))


if __name__ == "__main__":
    unittest.main()
