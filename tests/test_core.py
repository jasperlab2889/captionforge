"""Tests for CaptionForge core parsing, cleaning, and conversion."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from captionforge import convert, detect_format, format_timestamp, parse_subtitles
from captionforge.core import MIN_DURATION_MS

MESSY_SRT = """\
3
00:00:05,000 --> 00:00:07,000
Third   cue
with  two lines.

1
00:00:01,000 --> 00:00:03,500
First cue.

2
00:00:03,000 --> 00:00:04,000
Overlapping cue.

4
00:00:08,000 --> 00:00:08,000

5
00:00:09,000 --> 00:00:08,500
Backwards cue.
"""

SAMPLE_VTT = """\
WEBVTT - sample

NOTE
This note block must be ignored.

intro
00:01.000 --> 00:03.500 align:start position:0%
Hello from WebVTT.

00:04.000 --> 00:06.000
Second cue here.
"""


class ParseTests(unittest.TestCase):
    def test_detect_format(self):
        self.assertEqual(detect_format(SAMPLE_VTT), "vtt")
        self.assertEqual(detect_format(MESSY_SRT), "srt")
        self.assertEqual(detect_format("\ufeffWEBVTT\n"), "vtt")

    def test_parse_srt(self):
        cues, fmt, skipped = parse_subtitles(MESSY_SRT)
        self.assertEqual(fmt, "srt")
        self.assertEqual(skipped, 0)
        self.assertEqual(len(cues), 5)
        self.assertEqual(cues[1].start_ms, 1000)
        self.assertEqual(cues[1].end_ms, 3500)

    def test_parse_vtt_identifiers_settings_and_short_timestamps(self):
        cues, fmt, skipped = parse_subtitles(SAMPLE_VTT)
        self.assertEqual(fmt, "vtt")
        self.assertEqual(skipped, 0)
        self.assertEqual(len(cues), 2)
        self.assertEqual((cues[0].start_ms, cues[0].end_ms), (1000, 3500))
        self.assertEqual(cues[0].text, "Hello from WebVTT.")

    def test_parse_tolerates_bom_crlf_and_missing_numbers(self):
        text = "\ufeff00:00:01,000 --> 00:00:02,000\r\nNo number cue.\r\n"
        cues, fmt, _ = parse_subtitles(text)
        self.assertEqual(fmt, "srt")
        self.assertEqual(len(cues), 1)
        self.assertEqual(cues[0].text, "No number cue.")

    def test_parse_counts_skipped_blocks(self):
        text = "not a cue at all\n\n1\n00:00:01,000 --> 00:00:02,000\nReal cue.\n"
        cues, _, skipped = parse_subtitles(text)
        self.assertEqual(len(cues), 1)
        self.assertEqual(skipped, 1)

    def test_millisecond_padding(self):
        cues, _, _ = parse_subtitles("1\n00:00:01,5 --> 00:00:02,25\nShort millis.\n")
        self.assertEqual(cues[0].start_ms, 1500)
        self.assertEqual(cues[0].end_ms, 2250)


class CleanAndConvertTests(unittest.TestCase):
    def test_sort_renumber_drop_empty_and_normalize_whitespace(self):
        result = convert(MESSY_SRT, "srt")
        self.assertEqual(result.report.input_cues, 5)
        self.assertEqual(result.report.output_cues, 4)
        self.assertEqual(result.report.dropped_empty, 1)
        lines = result.output.splitlines()
        self.assertEqual(lines[0], "1")
        self.assertIn("First cue.", result.output)
        self.assertIn("Third cue\nwith two lines.", result.output)
        self.assertNotIn("   ", result.output)

    def test_overlap_moves_cue_to_previous_end(self):
        result = convert(MESSY_SRT, "srt")
        self.assertEqual(result.report.overlaps_fixed, 1)
        # Overlapping cue originally 3000-4000; previous ends at 3500.
        self.assertIn("00:00:03,500 --> 00:00:04,000", result.output)

    def test_invalid_duration_gets_minimum_duration(self):
        result = convert(MESSY_SRT, "srt")
        self.assertEqual(result.report.invalid_timings_fixed, 1)
        # Backwards cue 9000 -> 8500 becomes 9000 -> 9000 + MIN_DURATION_MS.
        end = format_timestamp(9000 + MIN_DURATION_MS, ",")
        self.assertIn(f"00:00:09,000 --> {end}", result.output)

    def test_overlap_cascade_extends_end_when_needed(self):
        text = (
            "1\n00:00:01,000 --> 00:00:05,000\nLong cue.\n\n"
            "2\n00:00:02,000 --> 00:00:03,000\nInside the first.\n\n"
            "3\n00:00:04,000 --> 00:00:06,000\nAlso overlapping.\n"
        )
        result = convert(text, "srt")
        self.assertEqual(result.report.overlaps_fixed, 2)
        self.assertIn("00:00:05,000 --> 00:00:06,000", result.output)
        self.assertIn("00:00:06,000 --> 00:00:07,000", result.output)

    def test_positive_shift(self):
        result = convert(SAMPLE_VTT, "srt", shift_ms=1500)
        self.assertIn("00:00:02,500 --> 00:00:05,000", result.output)
        self.assertEqual(result.report.shift_ms, 1500)

    def test_negative_shift_clamps_at_zero(self):
        text = "1\n00:00:00,500 --> 00:00:02,000\nEarly cue.\n"
        result = convert(text, "srt", shift_ms=-2000)
        # Start clamps to 0, end clamps to 0, then minimum duration applies.
        self.assertIn("00:00:00,000 --> 00:00:01,000", result.output)
        self.assertEqual(result.report.invalid_timings_fixed, 1)

    def test_convert_vtt_to_srt_and_back(self):
        srt = convert(SAMPLE_VTT, "srt").output
        self.assertIn("00:00:01,000 --> 00:00:03,500", srt)
        vtt = convert(srt, "vtt").output
        self.assertTrue(vtt.startswith("WEBVTT\n\n"))
        self.assertIn("00:00:01.000 --> 00:00:03.500", vtt)

    def test_txt_transcript_strips_tags_and_joins_lines(self):
        text = (
            "WEBVTT\n\n"
            "00:00:01.000 --> 00:00:03.000\n"
            "<v Speaker>Hello</v> there,\n<i>general</i> kenobi.\n"
        )
        result = convert(text, "txt")
        self.assertEqual(result.output, "Hello there, general kenobi.\n")

    def test_output_format_is_case_and_dot_insensitive(self):
        self.assertTrue(convert(SAMPLE_VTT, ".VTT").output.startswith("WEBVTT"))

    def test_unknown_format_raises(self):
        with self.assertRaises(ValueError):
            convert(SAMPLE_VTT, "ass")

    def test_no_cues_raises(self):
        with self.assertRaises(ValueError):
            convert("just some prose\nwith no timings\n", "srt")

    def test_only_empty_cues_raises(self):
        with self.assertRaises(ValueError):
            convert("1\n00:00:01,000 --> 00:00:02,000\n\n", "srt")


class WarningTests(unittest.TestCase):
    def test_long_line_and_fast_cue_warnings(self):
        long_line = "This line is definitely longer than forty-two characters."
        text = f"1\n00:00:01,000 --> 00:00:02,000\n{long_line}\n"
        result = convert(text, "srt")
        joined = "\n".join(result.report.warnings)
        self.assertIn("Cue 1: line is", joined)
        self.assertIn("characters per second", joined)

    def test_more_than_two_lines_warning(self):
        text = "1\n00:00:01,000 --> 00:00:09,000\nOne\nTwo\nThree\n"
        result = convert(text, "srt")
        self.assertTrue(any("more than 2 lines" in w for w in result.report.warnings))

    def test_clean_cue_has_no_warnings(self):
        result = convert(SAMPLE_VTT, "srt")
        self.assertEqual(result.report.warnings, [])


class TimestampTests(unittest.TestCase):
    def test_format_timestamp(self):
        self.assertEqual(format_timestamp(0, ","), "00:00:00,000")
        self.assertEqual(format_timestamp(3_723_004, "."), "01:02:03.004")
        self.assertEqual(format_timestamp(-5, ","), "00:00:00,000")

    def test_hours_over_99(self):
        self.assertEqual(format_timestamp(100 * 3_600_000, ","), "100:00:00,000")


if __name__ == "__main__":
    unittest.main()
