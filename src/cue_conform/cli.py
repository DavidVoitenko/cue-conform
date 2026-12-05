"""Command line for conforming SRT and review markers through a timeline edit."""

from __future__ import annotations

import argparse
import json
import os
import sys
from importlib.resources import files
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import __version__
from .mapping import Timeline
from .subtitles import remap_srt

_LANGUAGES = tuple("en ru uk es pt de fr it pl nl sv tr hi fil id".split())
_MAX_INPUT_BYTES = 16_000_000


def _read(path: Path) -> str:
    with path.open("rb") as handle:
        data = handle.read(_MAX_INPUT_BYTES + 1)
    if len(data) > _MAX_INPUT_BYTES:
        raise ValueError(f"input is too large: {path.name}")
    return data.decode("utf-8-sig")


def _emit(text: str, stream) -> None:
    buffer = getattr(stream, "buffer", None)
    if buffer is not None and not stream.isatty():
        stream.flush()
        buffer.write(text.encode("utf-8"))
        buffer.flush()
    else:
        stream.write(text)


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def _write_output(path: Path, text: str, *, force: bool) -> None:
    if not force:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            try:
                with os.fdopen(fd, "wb", closefd=False) as output:
                    output.write(text.encode("utf-8"))
            finally:
                os.close(fd)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(text.encode("utf-8"))
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _same_file(first: Path, second: Path) -> bool:
    try:
        return first.samefile(second)
    except FileNotFoundError:
        return False


def _markers(data: object, timeline: Timeline) -> list[dict]:
    if not isinstance(data, list):
        raise ValueError("marker input must be an array")
    results = []
    seen = set()
    for index, row in enumerate(data, 1):
        if not isinstance(row, dict) or set(row) - {"id", "frame", "label"}:
            raise ValueError(f"invalid marker object at position {index}")
        marker_id, frame, label = row.get("id"), row.get("frame"), row.get("label", "")
        if not isinstance(marker_id, str) or not marker_id.strip() or marker_id in seen:
            raise ValueError(f"marker {index} needs a non-empty, unique string id")
        if type(frame) is not int or not isinstance(label, str):
            raise ValueError(
                f"marker {index} needs an integer frame and an optional text label"
            )
        seen.add(marker_id)
        target = timeline.forward(frame)
        results.append(
            {
                "id": marker_id,
                "label": label,
                "source_frame": frame,
                "output_frame": target,
                "status": "retained" if target is not None else "removed",
            }
        )
    return results


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cue-conform",
        description="Carry subtitles and review markers through frame edits.",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("map", "point", "markers", "subtitles"):
        command = commands.add_parser(name)
        command.add_argument(
            "edits", type=Path, help="JSON edit plan in source-frame coordinates"
        )
        if name == "point":
            command.add_argument("frame", type=int)
            command.add_argument(
                "--reverse",
                action="store_true",
                help="look up an output frame in the source",
            )
        if name in {"markers", "subtitles"}:
            command.add_argument("input", type=Path)
        if name == "subtitles":
            command.add_argument(
                "-o",
                "--output",
                type=Path,
                help="save SRT here and print the report to stdout",
            )
            command.add_argument(
                "--force", action="store_true", help="replace the requested output file"
            )
    guide = commands.add_parser("guide", help="read a localized quick start")
    guide.add_argument("language", choices=_LANGUAGES)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "guide":
            guide = files("cue_conform.guides").joinpath(f"{args.language}.txt")
            _emit(guide.read_text(encoding="utf-8"), sys.stdout)
            return 0
        timeline = Timeline.from_dict(json.loads(_read(args.edits)))
        if args.command == "map":
            result = timeline.to_dict()
        elif args.command == "point":
            frame = (
                timeline.reverse(args.frame)
                if args.reverse
                else timeline.forward(args.frame)
            )
            gap = "inserted" if args.reverse else "removed"
            result = {
                "input_frame": args.frame,
                "direction": "reverse" if args.reverse else "forward",
                "frame": frame,
                "status": "retained" if frame is not None else gap,
            }
        elif args.command == "markers":
            result = _markers(json.loads(_read(args.input)), timeline)
        else:
            output, result = remap_srt(_read(args.input), timeline)
            if args.output is None:
                _emit(output, sys.stdout)
                _emit(_json(result), sys.stderr)
                return 0
            if any(_same_file(args.output, path) for path in (args.input, args.edits)):
                raise ValueError("output would overwrite an input file")
            _write_output(args.output, output, force=args.force)
        _emit(_json(result), sys.stdout)
        return 0
    except FileExistsError:
        print(
            "cue-conform: output already exists; use --force to replace it",
            file=sys.stderr,
        )
        return 1
    except (OSError, ValueError, RecursionError, OverflowError) as exc:
        print(
            f"cue-conform: {str(exc).encode('ascii', 'backslashreplace').decode('ascii')}",
            file=sys.stderr,
        )
        return 1
