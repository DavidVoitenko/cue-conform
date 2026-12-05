"""Map half-open frame ranges through source-anchored timeline edits."""

import re
from bisect import bisect_right
from dataclasses import asdict, dataclass
from fractions import Fraction
from operator import attrgetter

_MAX_FRAMES = (1 << 53) - 1
_MAX_FPS = 1000
_RATIONAL_FPS = re.compile(r"[0-9]{1,9}/[0-9]{1,9}")
_BY_SOURCE_END = attrgetter("source_end")
_BY_OUTPUT_END = attrgetter("output_end")


@dataclass(frozen=True, slots=True)
class _Edit:
    at: int
    remove: int
    insert: int


@dataclass(frozen=True, slots=True)
class _Retained:
    source_start: int
    source_end: int
    output_start: int
    output_end: int

    @property
    def offset(self) -> int:
        return self.output_start - self.source_start


@dataclass(frozen=True, slots=True)
class _Inserted:
    anchor: int
    output_start: int
    output_end: int


def _object(value: object, fields: set[str], label: str) -> dict:
    if not isinstance(value, dict) or value.keys() != fields:
        raise ValueError(
            f"{label} must be an object with keys {', '.join(sorted(fields))}"
        )
    return value


def _frame_count(value: object, minimum: int, maximum: int, label: str) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{label} must be an integer from {minimum} to {maximum}")
    return value


def _frame_rate(value: object) -> Fraction:
    if type(value) is int and 0 < value <= _MAX_FPS:
        return Fraction(value)
    if type(value) is str and _RATIONAL_FPS.fullmatch(value):
        numerator, denominator = map(int, value.split("/"))
        if numerator > 0 and denominator > 0 and numerator <= _MAX_FPS * denominator:
            return Fraction(numerator, denominator)
    raise ValueError(f"fps must be a positive integer or N/D up to {_MAX_FPS}")


@dataclass(frozen=True, slots=True)
class Timeline:
    """Source/output frame mapping built from the validated edit document."""

    fps: Fraction
    source_frames: int
    output_frames: int
    _retained: tuple[_Retained, ...]
    _inserted: tuple[_Inserted, ...]

    @classmethod
    def from_dict(cls, payload: object) -> "Timeline":
        data = _object(payload, {"fps", "source_frames", "edits"}, "timeline")
        fps = _frame_rate(data["fps"])
        source_frames = _frame_count(
            data["source_frames"], 1, _MAX_FRAMES, "source_frames"
        )

        if not isinstance(data["edits"], list):
            raise ValueError("edits must be an array")
        edits = []
        for index, value in enumerate(data["edits"]):
            label = f"edits[{index}]"
            edit = _object(value, {"at", "remove", "insert"}, label)
            at = _frame_count(edit["at"], 0, source_frames, f"{label}.at")
            remove = _frame_count(
                edit["remove"], 0, source_frames - at, f"{label}.remove"
            )
            insert = _frame_count(edit["insert"], 0, _MAX_FRAMES, f"{label}.insert")
            if remove == 0 and insert == 0:
                raise ValueError(f"{label} must remove or insert frames")
            edits.append(_Edit(at, remove, insert))

        retained = []
        inserted = []
        source_cursor = 0
        output_cursor = 0
        previous_anchor = None
        for edit in sorted(edits, key=attrgetter("at")):
            if edit.at == previous_anchor:
                raise ValueError(f"duplicate edit anchor at source frame {edit.at}")
            if edit.at < source_cursor:
                raise ValueError(f"overlapping edit at source frame {edit.at}")
            if source_cursor < edit.at:
                output_end = output_cursor + edit.at - source_cursor
                retained.append(
                    _Retained(source_cursor, edit.at, output_cursor, output_end)
                )
                output_cursor = output_end
            if edit.insert:
                output_end = output_cursor + edit.insert
                inserted.append(_Inserted(edit.at, output_cursor, output_end))
                output_cursor = output_end
            source_cursor = edit.at + edit.remove
            previous_anchor = edit.at

        output_frames = output_cursor + source_frames - source_cursor
        if output_frames > _MAX_FRAMES:
            raise ValueError(f"output_frames must not exceed {_MAX_FRAMES}")
        if source_cursor < source_frames:
            retained.append(
                _Retained(source_cursor, source_frames, output_cursor, output_frames)
            )
        return cls(fps, source_frames, output_frames, tuple(retained), tuple(inserted))

    def forward(self, frame: int) -> int | None:
        """Return the output frame corresponding to a source frame."""
        frame = _frame_count(frame, 0, self.source_frames - 1, "source frame")
        index = bisect_right(self._retained, frame, key=_BY_SOURCE_END)
        if index < len(self._retained):
            retained = self._retained[index]
            if frame >= retained.source_start:
                return frame + retained.offset
        return None

    def reverse(self, frame: int) -> int | None:
        """Return the source frame corresponding to an output frame."""
        frame = _frame_count(frame, 0, self.output_frames - 1, "output frame")
        index = bisect_right(self._retained, frame, key=_BY_OUTPUT_END)
        if index < len(self._retained):
            retained = self._retained[index]
            if frame >= retained.output_start:
                return frame - retained.offset
        return None

    def span(
        self, start: Fraction | int, end: Fraction | int
    ) -> list[tuple[Fraction, Fraction]]:
        """Map the retained portions of a source interval to output intervals."""
        if type(start) not in (Fraction, int) or type(end) not in (Fraction, int):
            raise ValueError("span endpoints must be integers or fractions")
        if not 0 <= start < end:
            raise ValueError(
                "span must have a nonnegative start and an end after its start"
            )

        spans: list[tuple[Fraction, Fraction]] = []
        first = bisect_right(self._retained, start, key=_BY_SOURCE_END)
        for index in range(first, len(self._retained)):
            retained = self._retained[index]
            if retained.source_start >= end:
                break
            output_start = Fraction(max(start, retained.source_start) + retained.offset)
            output_end = Fraction(min(end, retained.source_end) + retained.offset)
            if spans and spans[-1][1] == output_start:
                spans[-1] = (spans[-1][0], output_end)
            else:
                spans.append((output_start, output_end))
        return spans

    def to_dict(self) -> dict:
        """Return a JSON-native description of the frame map."""
        return {
            "fps": self.fps.numerator if self.fps.denominator == 1 else str(self.fps),
            "source_frames": self.source_frames,
            "output_frames": self.output_frames,
            "retained": [asdict(retained) for retained in self._retained],
            "inserted": [asdict(inserted) for inserted in self._inserted],
        }
