#!/usr/bin/env python3
"""Regression and negative-control tests for summarize_suite.py."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import summarize_suite as s

MAPPING = {"flat": "flat", "broadcast-bars": "broadcast-bars", "gradient": "gradient",
           "checkerboard": "checkerboard", "fine-grain": "fine-grain",
           "colored-shapes": "colored-shapes", "provided-1": "photo.jpg"}
INPUT_HASH = {name: "in-" + name for name in MAPPING}


def make_rows(frames=120, include_new_fields=True):
    rows = [{"event": "start", "frames": frames}]
    for name in MAPPING:
        for trial in (1, 2, 3):
            case = f"{name}-{trial}"
            outputs = {}
            for role, sec in (("upstream", 1.0 + trial / 10), ("candidate", 0.9 + trial / 10)):
                out = {"seconds": sec, "ivf_sha256": "same-ivf", "decoded_sha256": "same-dec"}
                if include_new_fields:
                    out["decode_seconds"] = 0.2
                    out["output_bytes"] = 1000
                outputs[role] = out
            rows.append({"event": "pass", "case": case, "image_sha256": "img-" + name,
                         "input_sha256": INPUT_HASH[name], "outputs": outputs})
            for role in ("upstream", "candidate"):
                rows.append({"event": "chaos_pass", "case": case, "variant": role,
                             "controls": {"missing-output": "missing", "truncated-output": "short",
                                          "valid-wrong-frame-count": "count", "valid-wrong-pixels": "pixels",
                                          "watchdog-timeout": "deadline"}})
    rows.append({"event": "complete", "passed": 3 * len(MAPPING)})
    return rows


def build_tree(root, rows, suite="image-suite-120", arch="x86"):
    target = root / arch / suite
    target.mkdir(parents=True, exist_ok=True)
    (root / arch / "images.txt").write_text("".join(f"{k}\t{v}\n" for k, v in MAPPING.items()))
    (target / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))


class ValidatorTests(unittest.TestCase):
    def validate(self, rows):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build_tree(root, rows)
            return s.validate_suite(root / "x86", "image-suite-120", MAPPING)

    def test_valid_with_new_measurements(self):
        result = self.validate(make_rows())
        self.assertEqual(result["status"], "pass", result["errors"])
        self.assertTrue(result["complete_measurements"])

    def test_old_evidence_flags_missing_measurements(self):
        result = self.validate(make_rows(include_new_fields=False))
        self.assertEqual(result["status"], "pass", result["errors"])
        self.assertFalse(result["complete_measurements"])
        self.assertNotIn("decode_seconds", result["workloads"]["flat"]["upstream"])

    def test_digest_mismatch_is_caught(self):
        rows = make_rows()
        rows[1]["outputs"]["candidate"]["ivf_sha256"] = "diff"
        result = self.validate(rows)
        self.assertEqual(result["status"], "fail")
        self.assertTrue(any("mismatch" in e for e in result["errors"]))

    def test_missing_trial_is_caught(self):
        rows = [r for r in make_rows() if r.get("case") != "flat-2"]
        result = self.validate(rows)
        self.assertEqual(result["status"], "fail")
        self.assertTrue(any("pass rows" in e for e in result["errors"]))

    def test_missing_chaos_is_caught(self):
        rows = make_rows()
        rows = [r for r in rows if not (r.get("event") == "chaos_pass" and r.get("case") == "flat-1")]
        result = self.validate(rows)
        self.assertEqual(result["status"], "fail")
        self.assertTrue(any("chaos rows" in e for e in result["errors"]))

    def test_fail_row_is_caught(self):
        rows = make_rows()
        rows.append({"event": "fail", "case": "flat-1", "error": "boom"})
        result = self.validate(rows)
        self.assertEqual(result["status"], "fail")
        self.assertTrue(any("fail rows" in e for e in result["errors"]))

    def test_incomplete_chaos_controls_is_caught(self):
        rows = make_rows()
        for row in rows:
            if row.get("event") == "chaos_pass":
                row["controls"].pop("watchdog-timeout")
                break
        result = self.validate(rows)
        self.assertEqual(result["status"], "fail")
        self.assertTrue(any("chaos controls" in e for e in result["errors"]))

    def test_real_local_evidence(self):
        real = Path("/Users/lordwilson/Downloads/SVT-AV1-Image-Suite-51711037245")
        if not real.is_dir():
            self.skipTest("local evidence not present")
        report = s.build_report(real)
        self.assertEqual(report["status"], "pass", report["errors"])
        x86 = report["architectures"]["x86"]["image-suite-120"]
        self.assertEqual(x86["pass_rows"], 105)
        self.assertEqual(x86["chaos_rows"], 210)
        self.assertFalse(x86["complete_measurements"])


if __name__ == "__main__":
    unittest.main()
