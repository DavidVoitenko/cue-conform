"""Transfer SubRip cues from source time to final time."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import groupby
from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    from .mapping import Timeline


_TIMESTAMP = r"[0-9]{2,}:[0-5][0-9]:[0-5][0-9],[0-9]{3}"
_TIMING = re.compile(
    rf"(?P<start>{_TIMESTAMP})[ \t]*-->[ \t]*(?P<end>{_TIMESTAMP})"
    r"(?:[ \t]+(?P<position>X1:-?[0-9]+[ \t]+X2:-?[0-9]+"
    r"[ \t]+Y1:-?[0-9]+[ \t]+Y2:-?[0-9]+))?[ \t]*"
)


@dataclass(frozen=True)
class _Cue:
    number: int
    start: int
    end: int
    text: str
    position: str


class _AffectedCue(TypedDict):
    source_index: int
    source_number: int
    source_start_ms: int
    source_end_ms: int
    output: list[list[int]]
    flags: list[str]


class _SubtitleReport(TypedDict):
    input_cues: int
    output_cues: int
    moved: int
    split: int
    dropped: int
    collapsed_spans: int
    affected: list[_AffectedCue]


def _parse_timestamp(value: str) -> int:
    hours, minutes, remainder = value.split(":")
    seconds, milliseconds = remainder.split(",")
    return ((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(
        milliseconds
    )


def _parse_srt(text: str) -> list[_Cue]:
    text = text.removeprefix("\ufeff").replace("\r\n", "\n")
    if "\r" in text:
        raise ValueError("SRT line endings must use LF or CRLF")

    cues = []
    lines = enumerate(text.split("\n"), start=1)
    for blank, group in groupby(lines, key=lambda line: not line[1].strip(" \t")):
        if blank:
            continue
        line_number, index = next(group)
        if not re.fullmatch(r"[0-9]+", index.strip()):
            raise ValueError(f"SRT line {line_number}: expected a cue number")

        timing_number, timing_line = next(group, (line_number + 1, ""))
        match = _TIMING.fullmatch(timing_line.strip())
        if match is None:
            raise ValueError(f"SRT line {timing_number}: invalid cue timing")

        start = _parse_timestamp(match["start"])
        end = _parse_timestamp(match["end"])
        if end <= start:
            raise ValueError(
                f"SRT line {timing_number}: cue end must be after its start"
            )

        payload = "\n".join(line for _, line in group)
        if not payload:
            raise ValueError(f"SRT cue at line {line_number}: missing cue text")
        cues.append(_Cue(int(index), start, end, payload, match["position"] or ""))
    return cues


def _format_timestamp(value: int) -> str:
    seconds, milliseconds = divmod(value, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{milliseconds:03}"


def _round_milliseconds(frames: Fraction, milliseconds_per_frame: Fraction) -> int:
    return (frames * milliseconds_per_frame + Fraction(1, 2)) // 1


def remap_srt(text: str, timeline: Timeline) -> tuple[str, _SubtitleReport]:
    """Return renumbered SRT and a report of affected cues and fragments.

    Moved cues have changed serialized boundaries. Split cues have multiple
    output fragments. Trimmed cues have some content shortened by the timeline.
    Dropped cues have no output fragments. Collapsed spans count fragments lost
    when both boundaries round to the same ms.
    """
    cues = _parse_srt(text)
    frames_per_millisecond = timeline.fps / 1000
    milliseconds_per_frame = 1 / frames_per_millisecond
    output = []
    report: _SubtitleReport = {
        "input_cues": len(cues),
        "output_cues": 0,
        "moved": 0,
        "split": 0,
        "dropped": 0,
        "collapsed_spans": 0,
        "affected": [],
    }

    for source_index, cue in enumerate(cues, start=1):
        source_start = cue.start * frames_per_millisecond
        source_end = cue.end * frames_per_millisecond
        spans = timeline.span(source_start, source_end)
        fragments = []
        for start, end in spans:
            start_ms = _round_milliseconds(start, milliseconds_per_frame)
            end_ms = _round_milliseconds(end, milliseconds_per_frame)
            if start_ms < end_ms:
                fragments.append(replace(cue, start=start_ms, end=end_ms))

        moved = bool(fragments) and fragments != [cue]
        split = len(fragments) > 1
        retained = sum(end - start for start, end in spans)
        trimmed = 0 < retained < source_end - source_start
        dropped = not fragments
        collapsed = len(spans) - len(fragments)
        report["moved"] += moved
        report["split"] += split
        report["dropped"] += dropped
        report["collapsed_spans"] += collapsed
        flags = [
            flag
            for flag, applies in (
                ("moved", moved),
                ("split", split),
                ("trimmed", trimmed),
                ("dropped", dropped),
                ("collapsed", collapsed > 0),
            )
            if applies
        ]
        if flags:
            report["affected"].append(
                {
                    "source_index": source_index,
                    "source_number": cue.number,
                    "source_start_ms": cue.start,
                    "source_end_ms": cue.end,
                    "output": [
                        [fragment.start, fragment.end] for fragment in fragments
                    ],
                    "flags": flags,
                }
            )
        output.extend(fragments)

    output.sort(key=lambda cue: cue.start)
    report["output_cues"] = len(output)
    blocks = []
    for index, cue in enumerate(output, start=1):
        timing = f"{_format_timestamp(cue.start)} --> {_format_timestamp(cue.end)}"
        if cue.position:
            timing += f" {cue.position}"
        blocks.append(f"{index}\n{timing}\n{cue.text}\n")
    return "\n".join(blocks), report
