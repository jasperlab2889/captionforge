"""Core subtitle parsing, cleaning, and conversion for CaptionForge.

Everything here is dependency-free and local: no network access, no API
keys, and no tracking. The same rules are implemented in the static demo's
JavaScript so both versions produce identical output for the same input.

Cleaning rules (deterministic, applied in this order):
1. Parse SRT or WebVTT cues. Cue identifiers and WebVTT cue settings are
   tolerated and discarded; both comma and dot millisecond separators and
   optional hours (MM:SS.mmm) are accepted.
2. Normalize whitespace in cue text and drop cues with no text.
3. Apply the requested timing shift in milliseconds, clamping times at 0.
4. Fix invalid durations: a cue whose end is not after its start is given
   a minimum duration of MIN_DURATION_MS.
5. Sort cues by start time (then end time, then original order) and
   renumber them on output.
6. Fix overlaps: a cue that starts before the previous cue ends is moved
   to start exactly when the previous cue ends; if that leaves it with no
   positive duration, its end is extended to start + MIN_DURATION_MS.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MIN_DURATION_MS = 1000
MAX_LINE_LENGTH = 42
MAX_CHARS_PER_SECOND = 20.0

_TIMESTAMP = r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})"
_TIMING_RE = re.compile(rf"^\s*{_TIMESTAMP}\s*-->\s*{_TIMESTAMP}(?:\s+.*)?$")
_TAG_RE = re.compile(r"<[^>]+>")


@dataclass
class Cue:
    """One subtitle cue. Times are integer milliseconds."""

    start_ms: int
    end_ms: int
    text: str
    _position: int = field(default=0, repr=False, compare=False)


@dataclass
class Report:
    """Summary of one conversion."""

    input_format: str
    output_format: str
    input_cues: int
    output_cues: int
    dropped_empty: int
    skipped_blocks: int
    invalid_timings_fixed: int
    overlaps_fixed: int
    shift_ms: int
    warnings: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "input_format": self.input_format,
            "output_format": self.output_format,
            "input_cues": self.input_cues,
            "output_cues": self.output_cues,
            "dropped_empty": self.dropped_empty,
            "skipped_blocks": self.skipped_blocks,
            "invalid_timings_fixed": self.invalid_timings_fixed,
            "overlaps_fixed": self.overlaps_fixed,
            "shift_ms": self.shift_ms,
            "warnings": list(self.warnings),
        }

    def summary_lines(self) -> list:
        lines = [
            f"Format: {self.input_format} -> {self.output_format}",
            f"Cues: {self.input_cues} in, {self.output_cues} out",
            f"Dropped empty cues: {self.dropped_empty}",
            f"Skipped unparseable blocks: {self.skipped_blocks}",
            f"Invalid timings fixed: {self.invalid_timings_fixed}",
            f"Overlaps fixed: {self.overlaps_fixed}",
            f"Shift applied: {self.shift_ms} ms",
        ]
        if self.warnings:
            lines.append("Warnings:")
            lines.extend(f"  - {warning}" for warning in self.warnings)
        else:
            lines.append("Warnings: none")
        return lines


@dataclass
class ConversionResult:
    output: str
    report: Report


def _timestamp_to_ms(hours, minutes, seconds, millis) -> int:
    return (
        int(hours or 0) * 3_600_000
        + int(minutes) * 60_000
        + int(seconds) * 1000
        + int(millis.ljust(3, "0"))
    )


def format_timestamp(ms: int, separator: str = ",") -> str:
    """Format milliseconds as HH:MM:SS<separator>mmm (hours may exceed 99)."""
    ms = max(0, int(ms))
    hours, rem = divmod(ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}{separator}{millis:03d}"


def detect_format(text: str) -> str:
    """Return 'vtt' if the text starts with a WEBVTT header, else 'srt'."""
    stripped = text.lstrip("\ufeff \t\r\n")
    return "vtt" if stripped.startswith("WEBVTT") else "srt"


def _normalize_text(raw_lines) -> str:
    lines = []
    for line in raw_lines:
        cleaned = re.sub(r"[ \t]+", " ", line).strip()
        if cleaned:
            lines.append(cleaned)
    return "\n".join(lines)


def parse_subtitles(text: str):
    """Parse SRT or WebVTT text.

    Returns (cues, input_format, skipped_blocks). Cue text is whitespace
    normalized; empty cues are kept here and dropped during cleaning so the
    report can count them. Blocks without a timing line are counted as
    skipped (WebVTT NOTE/STYLE/REGION blocks and the header are not).
    """
    if not isinstance(text, str):
        raise TypeError("subtitle input must be a string")
    input_format = detect_format(text)
    normalized = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n[ \t]*\n", normalized)

    cues = []
    skipped = 0
    for block in blocks:
        lines = [line for line in block.split("\n")]
        while lines and not lines[0].strip():
            lines.pop(0)
        while lines and not lines[-1].strip():
            lines.pop()
        if not lines:
            continue
        first = lines[0].strip()
        if input_format == "vtt" and (
            first.startswith("WEBVTT")
            or first == "NOTE"
            or first.startswith("NOTE ")
            or first.startswith("NOTE\t")
            or first in ("STYLE", "REGION")
        ):
            continue

        timing_index = None
        match = None
        for index, line in enumerate(lines):
            match = _TIMING_RE.match(line)
            if match:
                timing_index = index
                break
        if timing_index is None:
            skipped += 1
            continue

        groups = match.groups()
        start_ms = _timestamp_to_ms(*groups[0:4])
        end_ms = _timestamp_to_ms(*groups[4:8])
        cue_text = _normalize_text(lines[timing_index + 1 :])
        cues.append(Cue(start_ms=start_ms, end_ms=end_ms, text=cue_text))

    return cues, input_format, skipped


def clean_cues(cues, shift_ms: int = 0):
    """Apply shift, drop empty cues, fix timings, sort, and fix overlaps.

    Returns (cleaned_cues, stats) where stats counts dropped_empty,
    invalid_timings_fixed, and overlaps_fixed. Input cues are not mutated.
    """
    shift_ms = int(shift_ms)
    kept = []
    dropped_empty = 0
    for position, cue in enumerate(cues):
        if not cue.text.strip():
            dropped_empty += 1
            continue
        kept.append(
            Cue(
                start_ms=max(0, cue.start_ms + shift_ms),
                end_ms=max(0, cue.end_ms + shift_ms),
                text=cue.text,
            )
        )
        kept[-1]._position = position  # stable sort tiebreaker

    invalid_fixed = 0
    for cue in kept:
        if cue.end_ms <= cue.start_ms:
            cue.end_ms = cue.start_ms + MIN_DURATION_MS
            invalid_fixed += 1

    kept.sort(key=lambda c: (c.start_ms, c.end_ms, c._position))

    overlaps_fixed = 0
    previous = None
    for cue in kept:
        if previous is not None and cue.start_ms < previous.end_ms:
            cue.start_ms = previous.end_ms
            if cue.end_ms <= cue.start_ms:
                cue.end_ms = cue.start_ms + MIN_DURATION_MS
            overlaps_fixed += 1
        previous = cue

    for cue in kept:
        del cue._position

    stats = {
        "dropped_empty": dropped_empty,
        "invalid_timings_fixed": invalid_fixed,
        "overlaps_fixed": overlaps_fixed,
    }
    return kept, stats


def _warnings_for(cues) -> list:
    warnings = []
    for number, cue in enumerate(cues, start=1):
        for line in cue.text.split("\n"):
            if len(line) > MAX_LINE_LENGTH:
                warnings.append(
                    f"Cue {number}: line is {len(line)} characters "
                    f"(over {MAX_LINE_LENGTH}): {line!r}"
                )
        duration_s = (cue.end_ms - cue.start_ms) / 1000.0
        chars = len(cue.text.replace("\n", " "))
        if duration_s > 0 and chars / duration_s > MAX_CHARS_PER_SECOND:
            warnings.append(
                f"Cue {number}: {chars / duration_s:.1f} characters per second "
                f"(over {MAX_CHARS_PER_SECOND:.0f}); viewers may not keep up."
            )
        if cue.text.count("\n") + 1 > 2:
            warnings.append(f"Cue {number}: more than 2 lines of text.")
    return warnings


def format_srt(cues) -> str:
    blocks = []
    for number, cue in enumerate(cues, start=1):
        blocks.append(
            f"{number}\n"
            f"{format_timestamp(cue.start_ms, ',')} --> "
            f"{format_timestamp(cue.end_ms, ',')}\n"
            f"{cue.text}"
        )
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def format_vtt(cues) -> str:
    blocks = []
    for cue in cues:
        blocks.append(
            f"{format_timestamp(cue.start_ms, '.')} --> "
            f"{format_timestamp(cue.end_ms, '.')}\n"
            f"{cue.text}"
        )
    return "WEBVTT\n\n" + ("\n\n".join(blocks) + "\n" if blocks else "")


def format_txt(cues) -> str:
    lines = []
    for cue in cues:
        plain = _TAG_RE.sub("", cue.text.replace("\n", " "))
        plain = re.sub(r"[ \t]+", " ", plain).strip()
        if plain:
            lines.append(plain)
    return "\n".join(lines) + ("\n" if lines else "")


_FORMATTERS = {"srt": format_srt, "vtt": format_vtt, "txt": format_txt}


def convert(text: str, output_format: str = "srt", shift_ms: int = 0) -> ConversionResult:
    """Convert subtitle text to 'srt', 'vtt', or 'txt' with cleaning.

    Raises ValueError for an unknown output format or when no usable cues
    are found in the input.
    """
    output_format = str(output_format).lower().lstrip(".")
    if output_format not in _FORMATTERS:
        raise ValueError(
            f"Unsupported output format {output_format!r}; use 'srt', 'vtt', or 'txt'."
        )
    cues, input_format, skipped = parse_subtitles(text)
    if not cues:
        raise ValueError(
            "No subtitle cues found. Paste or provide SRT or WebVTT text "
            "with timing lines such as 00:00:01,000 --> 00:00:03,000."
        )
    cleaned, stats = clean_cues(cues, shift_ms=shift_ms)
    if not cleaned:
        raise ValueError("No subtitle cues with text were found; nothing to convert.")

    report = Report(
        input_format=input_format,
        output_format=output_format,
        input_cues=len(cues),
        output_cues=len(cleaned),
        dropped_empty=stats["dropped_empty"],
        skipped_blocks=skipped,
        invalid_timings_fixed=stats["invalid_timings_fixed"],
        overlaps_fixed=stats["overlaps_fixed"],
        shift_ms=int(shift_ms),
        warnings=_warnings_for(cleaned),
    )
    return ConversionResult(output=_FORMATTERS[output_format](cleaned), report=report)
