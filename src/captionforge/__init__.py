"""CaptionForge: fix, shift, and convert subtitles locally."""

from .core import (
    ConversionResult,
    Cue,
    Report,
    clean_cues,
    convert,
    detect_format,
    format_srt,
    format_timestamp,
    format_txt,
    format_vtt,
    parse_subtitles,
)

__version__ = "0.1.0"

__all__ = [
    "ConversionResult",
    "Cue",
    "Report",
    "clean_cues",
    "convert",
    "detect_format",
    "format_srt",
    "format_timestamp",
    "format_txt",
    "format_vtt",
    "parse_subtitles",
    "__version__",
]
