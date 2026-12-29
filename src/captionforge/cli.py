"""Command-line interface for CaptionForge.

Examples:
    captionforge input.srt -o fixed.srt
    captionforge input.vtt --format txt
    captionforge input.srt --shift-ms -500 -o shifted.srt
    cat input.srt | captionforge - --format vtt > output.vtt

The conversion report is printed to stderr so stdout stays pipeable.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .core import convert

_FORMAT_BY_SUFFIX = {".srt": "srt", ".vtt": "vtt", ".txt": "txt"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="captionforge",
        description=(
            "Fix, shift, and convert SRT/WebVTT subtitles locally. "
            "No network access, no API keys."
        ),
    )
    parser.add_argument(
        "input",
        help="Input subtitle file (SRT or WebVTT), or '-' to read from stdin.",
    )
    parser.add_argument(
        "-o",
        "--output",
        help="Output file. Defaults to stdout. The format is inferred from "
        "the file extension (.srt, .vtt, .txt) unless --format is given.",
    )
    parser.add_argument(
        "--format",
        choices=["srt", "vtt", "txt"],
        help="Output format. Defaults to the output file extension, else srt.",
    )
    parser.add_argument(
        "--shift-ms",
        type=int,
        default=0,
        metavar="MS",
        help="Shift all cue times by this many milliseconds "
        "(negative values move subtitles earlier; times clamp at 0).",
    )
    parser.add_argument(
        "--report-json",
        metavar="PATH",
        help="Also write the conversion report as JSON to this path.",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Do not print the conversion report to stderr.",
    )
    parser.add_argument(
        "--version", action="version", version=f"captionforge {__version__}"
    )
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)

    try:
        if args.input == "-":
            text = sys.stdin.read()
        else:
            text = Path(args.input).read_text(encoding="utf-8-sig")
    except OSError as exc:
        print(f"captionforge: cannot read input: {exc}", file=sys.stderr)
        return 2

    output_format = args.format
    if output_format is None and args.output:
        output_format = _FORMAT_BY_SUFFIX.get(Path(args.output).suffix.lower(), "srt")
    if output_format is None:
        output_format = "srt"

    try:
        result = convert(text, output_format=output_format, shift_ms=args.shift_ms)
    except ValueError as exc:
        print(f"captionforge: {exc}", file=sys.stderr)
        return 2

    try:
        if args.output:
            Path(args.output).write_text(result.output, encoding="utf-8")
        else:
            sys.stdout.write(result.output)
        if args.report_json:
            Path(args.report_json).write_text(
                json.dumps(result.report.to_dict(), indent=2) + "\n",
                encoding="utf-8",
            )
    except OSError as exc:
        print(f"captionforge: cannot write output: {exc}", file=sys.stderr)
        return 2

    if not args.quiet:
        for line in result.report.summary_lines():
            print(line, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
