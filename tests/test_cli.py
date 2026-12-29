"""End-to-end tests for the CaptionForge command-line interface."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from captionforge.cli import main

SAMPLE = """\
2
00:00:04,000 --> 00:00:06,000
Second cue.

1
00:00:01,000 --> 00:00:03,000
First cue.
"""


class CliTests(unittest.TestCase):
    def run_cli(self, argv, stdin_text=""):
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(sys, "stdin", io.StringIO(stdin_text)):
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_stdin_to_stdout_keeps_report_on_stderr(self):
        code, out, err = self.run_cli(["-", "--format", "vtt"], SAMPLE)
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("WEBVTT\n\n"))
        self.assertIn("00:00:01.000 --> 00:00:03.000", out)
        self.assertIn("Cues: 2 in, 2 out", err)

    def test_file_in_file_out_infers_format_and_shift(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "in.srt"
            dst = Path(tmp) / "out.txt"
            src.write_text(SAMPLE, encoding="utf-8")
            code, _, err = self.run_cli(
                [str(src), "-o", str(dst), "--shift-ms", "-500"]
            )
            self.assertEqual(code, 0)
            self.assertEqual(dst.read_text(encoding="utf-8"), "First cue.\nSecond cue.\n")
            self.assertIn("Shift applied: -500 ms", err)

    def test_report_json_and_quiet(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.json"
            code, out, err = self.run_cli(
                ["-", "--quiet", "--report-json", str(report)], SAMPLE
            )
            self.assertEqual(code, 0)
            self.assertEqual(err, "")
            data = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(data["input_format"], "srt")
            self.assertEqual(data["output_cues"], 2)
            self.assertIn("First cue.", out)

    def test_missing_input_file_returns_2(self):
        code, _, err = self.run_cli(["/nonexistent/definitely-missing.srt"])
        self.assertEqual(code, 2)
        self.assertIn("cannot read input", err)

    def test_invalid_input_returns_2(self):
        code, _, err = self.run_cli(["-"], "no timings here\n")
        self.assertEqual(code, 2)
        self.assertIn("No subtitle cues found", err)


if __name__ == "__main__":
    unittest.main()
