# CaptionForge

![CaptionForge logo](assets/avatar.png)

**Fix, shift, and convert subtitles locally.** CaptionForge takes messy SRT or
WebVTT text and returns a clean SRT, WebVTT, or plain transcript TXT file, plus
a short report of what it changed. It runs entirely on your machine or in your
browser: no uploads, no accounts, no API keys, no tracking, and no third-party
dependencies.

- Live demo (static, runs in your browser):
  https://huggingface.co/spaces/jasperlab2889/captionforge
- Source code: https://github.com/jasperlab2889/captionforge

## The problem it solves

Subtitle files from recorders, editors, and auto-caption tools often arrive
with cues out of order, wrong numbering, empty cues, overlapping timings,
backwards end times, or a constant offset from the video. Players and upload
forms reject or misrender those files, and fixing them by hand is tedious.
CaptionForge applies a small set of deterministic, documented fixes so the
result is predictable and easy to verify.

## Quickstart

Requires Python 3.9 or newer. There is nothing else to install.

```bash
git clone https://github.com/jasperlab2889/captionforge.git
cd captionforge
pip install .
captionforge examples/sample.srt -o fixed.srt
```

Or run it without installing, straight from a checkout:

```bash
PYTHONPATH=src python3 -m captionforge examples/sample.srt -o fixed.srt
```

## CLI examples

```bash
# Fix an SRT file (report is printed to stderr)
captionforge input.srt -o fixed.srt

# Convert WebVTT to a plain transcript (format inferred from the extension)
captionforge input.vtt -o transcript.txt

# Move every cue 500 ms earlier (use a positive value to move later)
captionforge input.srt --shift-ms -500 -o shifted.srt

# Pipe through stdin/stdout; stdout stays clean for redirection
cat input.srt | captionforge - --format vtt > output.vtt

# Also save the report as JSON, and silence the stderr report
captionforge input.srt -o fixed.srt --report-json report.json --quiet
```

Exit code is `0` on success and `2` for unreadable input, unparseable
subtitles, or unwritable output.

## Library example

```python
from captionforge import convert

result = convert(open("input.srt", encoding="utf-8").read(),
                 output_format="vtt", shift_ms=-500)
print(result.output)                    # cleaned WebVTT text
print(result.report.output_cues)        # number of cues written
print(result.report.overlaps_fixed)     # overlaps that were repaired
print(result.report.warnings)           # readability warnings, if any
```

## What it fixes

Applied in this order, identically in the Python package and the browser demo:

1. **Parse** SRT or WebVTT. Cue identifiers and WebVTT cue settings are
   tolerated and discarded; comma or dot millisecond separators and optional
   hours (`MM:SS.mmm`) are accepted. `NOTE`, `STYLE`, and `REGION` blocks are
   ignored; other blocks without a timing line are counted as skipped.
2. **Normalize** whitespace and line breaks in cue text; drop empty cues.
3. **Shift** all times by `--shift-ms` if requested, clamping at 0.
4. **Repair invalid durations**: a cue whose end is not after its start gets
   a 1-second duration.
5. **Sort** cues by start time and renumber them on output.
6. **Repair overlaps**: a cue that starts before the previous cue ends is
   moved to start exactly when the previous cue ends; if that leaves it with
   no positive duration, its end is extended by 1 second.

The report includes input/output cue counts, dropped empty cues, skipped
blocks, invalid timings fixed, overlaps fixed, the shift applied, and
readability warnings: lines longer than 42 characters, cues faster than
20 characters per second, and cues with more than 2 lines.

## Examples

- `examples/sample.srt` - a messy input with out-of-order, overlapping, empty,
  and backwards cues.
- `examples/sample-fixed.srt` - the expected output of
  `captionforge examples/sample.srt`.
- `examples/sample.vtt` - a WebVTT input with a `NOTE` block, a cue
  identifier, and cue settings.
- `examples/sample-transcript.txt` - the expected output of
  `captionforge examples/sample.vtt --format txt`.

## Limitations (honest positioning)

- CaptionForge fixes **timing and format only**. It does not transcribe audio,
  translate text, correct spelling, or re-time subtitles to match speech.
- It supports SRT and WebVTT input and SRT, WebVTT, and TXT output. It does
  not read or write ASS/SSA, TTML, or image-based subtitle formats, and styling
  (fonts, colors, positioning, speaker tags) is not preserved in the output.
- Overlap repair moves the later cue later; it never deletes or merges text.
  If many cues overlap heavily, later cues can drift, so check the report.
- The 42-character and 20-characters-per-second warnings are common
  readability guidelines, not guarantees for every platform or audience.

## Development

```bash
python3 -m unittest discover -s tests -v
```

The test suite uses only the Python standard library. The browser demo in the
companion Hugging Face Space is a single self-contained HTML file with the
same conversion rules and no external requests.

## License

MIT. See [LICENSE](LICENSE).
