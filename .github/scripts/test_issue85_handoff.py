from __future__ import annotations

import json
import tempfile
from pathlib import Path
import unittest

from issue85_handoff import PINS_SCHEMA, load_pins, pack, verify


PINS = {
    "source_sha256_before": "1" * 64,
    "source_sha256_after": "2" * 64,
    "patch_sha256": "3" * 64,
    "intake_f1_sha256": "4" * 64,
}


class HandoffTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.export = self.dir / "candidate.export"
        self.export.write_bytes(b"export payload\n")
        self.companion = self.dir / "summary.json"
        self.companion.write_text('{"ok": true}\n')
        self.pins_doc = {"schema": PINS_SCHEMA, "pins": dict(PINS)}
        self.manifest = pack(self.export, dict(PINS), [self.companion])

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_valid_handoff_passes(self) -> None:
        result = verify(self.manifest, self.pins_doc, self.dir)
        self.assertEqual(result["result"], "PASS", result["problems"])

    def test_expected_export_hash_match_passes(self) -> None:
        result = verify(
            self.manifest,
            self.pins_doc,
            self.dir,
            expect_export_sha256=self.manifest["export"]["sha256"],
            expect_export_bytes=len(b"export payload\n"),
        )
        self.assertEqual(result["result"], "PASS", result["problems"])

    def test_tampered_export_byte_fails_closed(self) -> None:
        data = bytearray(self.export.read_bytes())
        data[0] ^= 0x01
        self.export.write_bytes(bytes(data))
        self.assertEqual(verify(self.manifest, self.pins_doc, self.dir)["result"], "FAIL")

    def test_truncated_export_fails_closed(self) -> None:
        self.export.write_bytes(b"export payload")
        self.assertEqual(verify(self.manifest, self.pins_doc, self.dir)["result"], "FAIL")

    def test_missing_export_fails_closed(self) -> None:
        self.export.unlink()
        self.assertEqual(verify(self.manifest, self.pins_doc, self.dir)["result"], "FAIL")

    def test_export_path_escape_fails_closed(self) -> None:
        manifest = json.loads(json.dumps(self.manifest))
        manifest["export"]["path"] = "../candidate.export"
        self.assertEqual(verify(manifest, self.pins_doc, self.dir)["result"], "FAIL")

    def test_pin_mismatch_fails_closed(self) -> None:
        pins = json.loads(json.dumps(self.pins_doc))
        pins["pins"]["source_sha256_after"] = "f" * 64
        self.assertEqual(verify(self.manifest, pins, self.dir)["result"], "FAIL")

    def test_missing_pin_key_fails_closed(self) -> None:
        pins = json.loads(json.dumps(self.pins_doc))
        del pins["pins"]["patch_sha256"]
        self.assertEqual(verify(self.manifest, pins, self.dir)["result"], "FAIL")

    def test_wrong_expected_hash_fails_closed(self) -> None:
        result = verify(self.manifest, self.pins_doc, self.dir, expect_export_sha256="0" * 64)
        self.assertEqual(result["result"], "FAIL")

    def test_tampered_companion_fails_closed(self) -> None:
        self.companion.write_text('{"ok": false}\n')
        self.assertEqual(verify(self.manifest, self.pins_doc, self.dir)["result"], "FAIL")

    def test_unknown_schema_fails_closed(self) -> None:
        manifest = json.loads(json.dumps(self.manifest))
        manifest["schema"] = "something-else"
        self.assertEqual(verify(manifest, self.pins_doc, self.dir)["result"], "FAIL")

    def test_pins_file_schema_is_checked(self) -> None:
        path = self.dir / "pins.json"
        path.write_text(json.dumps({"schema": "wrong", "pins": PINS}))
        with self.assertRaises(ValueError):
            load_pins(path)


if __name__ == "__main__":
    unittest.main()
