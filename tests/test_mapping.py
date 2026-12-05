import json
import unittest
from dataclasses import replace
from fractions import Fraction

from cue_conform.mapping import Timeline


def _edit(at: int, remove: int = 0, insert: int = 0) -> dict:
    return {"at": at, "remove": remove, "insert": insert}


def _timeline(*edits: dict, source_frames: int = 12, fps: int | str = 30) -> Timeline:
    return Timeline.from_dict(
        {"fps": fps, "source_frames": source_frames, "edits": list(edits)}
    )


class TimelineTests(unittest.TestCase):
    def test_round_trip_across_replacement_boundary_deletion_and_eof(self):
        timeline = _timeline(
            _edit(12, insert=2), _edit(4, 2, 3), _edit(9, 1), _edit(0, 2)
        )
        self.assertEqual(timeline.fps, Fraction(30))
        self.assertEqual(timeline.output_frames, 12)
        forward = [timeline.forward(frame) for frame in range(timeline.source_frames)]
        reverse = [timeline.reverse(frame) for frame in range(timeline.output_frames)]
        self.assertEqual(forward, [None, None, 0, 1, None, None, 5, 6, 7, None, 8, 9])
        self.assertEqual(reverse, [2, 3, None, None, None, 6, 7, 8, 10, 11, None, None])
        retained = [frame for frame in forward if frame is not None]
        self.assertEqual(retained, sorted(set(retained)))
        for source_frame, output_frame in enumerate(forward):
            if output_frame is not None:
                self.assertEqual(timeline.reverse(output_frame), source_frame)

    def test_span_splits_at_insert_and_merges_across_delete(self):
        timeline = _timeline(
            _edit(4, 2, 3), _edit(9, 1), _edit(12, insert=2), _edit(0, 2)
        )
        self.assertEqual(
            timeline.span(Fraction(5, 2), Fraction(21, 2)),
            [(Fraction(1, 2), Fraction(2)), (Fraction(5), Fraction(17, 2))],
        )
        self.assertEqual(timeline.span(4, 6), [])
        self.assertEqual(timeline.span(10, 13), [(Fraction(8), Fraction(10))])
        self.assertEqual(timeline.span(12, 13), [])
        self.assertTrue(
            all(isinstance(value, Fraction) for value in timeline.span(2, 4)[0])
        )

    def test_start_insertion_and_end_deletion(self):
        timeline = _timeline(_edit(0, insert=4), _edit(10, remove=2))
        self.assertIsNone(timeline.reverse(0))
        self.assertEqual(timeline.forward(0), 4)
        self.assertIsNone(timeline.forward(11))
        self.assertEqual(timeline.span(0, 12), [(Fraction(4), Fraction(14))])

    def test_full_deletion_and_replacement(self):
        removed = _timeline(_edit(0, remove=12))
        self.assertEqual(removed.output_frames, 0)
        self.assertIsNone(removed.forward(0))
        self.assertEqual(removed.span(0, 12), [])
        with self.assertRaises(ValueError):
            removed.reverse(0)
        replaced = _timeline(_edit(0, remove=12, insert=5), _edit(12, insert=2))
        self.assertEqual(replaced.output_frames, 7)
        self.assertTrue(all(replaced.reverse(frame) is None for frame in range(7)))

    def test_serializes_source_and_output_boundaries(self):
        timeline = _timeline(
            _edit(1, insert=4), _edit(3, remove=1), source_frames=4, fps="30000/1001"
        )
        self.assertEqual(
            json.loads(json.dumps(timeline.to_dict())),
            {
                "fps": "30000/1001",
                "source_frames": 4,
                "output_frames": 7,
                "retained": [
                    {
                        "source_start": 0,
                        "source_end": 1,
                        "output_start": 0,
                        "output_end": 1,
                    },
                    {
                        "source_start": 1,
                        "source_end": 3,
                        "output_start": 5,
                        "output_end": 7,
                    },
                ],
                "inserted": [{"anchor": 1, "output_start": 1, "output_end": 5}],
            },
        )
        self.assertEqual(timeline.fps, Fraction(30000, 1001))
        half_second = Fraction(500, 1000) * timeline.fps
        self.assertEqual(
            _timeline(source_frames=30, fps="30000/1001").span(0, half_second),
            [(Fraction(0), Fraction(15000, 1001))],
        )
        self.assertEqual(_timeline(fps="48000/2000").to_dict()["fps"], 24)

    def test_rejects_malformed_input(self):
        invalid_values = (
            {"fps": True},
            {"fps": 30.0},
            {"fps": 1001},
            {"fps": "-30000/1001"},
            {"fps": "30000/0"},
            {"fps": "30/1 "},
            {"fps": "1001/1"},
            {"fps": "1234567890/1234567890"},
            {"source_frames": 0},
            {"source_frames": True},
            {"source_frames": 1 << 53},
            {"edits": ()},
            {"edits": [{"at": 0, "remove": 1, "insert": 0, "extra": 0}]},
            {"edits": [{"at": 0, "remove": 1}]},
            {"edits": [_edit(-1, insert=1)]},
            {"edits": [_edit(12, remove=1)]},
            {"edits": [_edit(13, insert=1)]},
            {"edits": [_edit(9, remove=4)]},
            {"edits": [_edit(0, remove=-1)]},
            {"edits": [_edit(0, insert=-1)]},
            {"edits": [_edit(0, insert=True)]},
            {"edits": [_edit(True, insert=1)]},
            {"edits": [_edit(0, remove=True)]},
            {"edits": [_edit(3)]},
            {"edits": [_edit(6, insert=1), _edit(6, remove=1)]},
            {"edits": [_edit(2, remove=2), _edit(3, insert=1)]},
            {"edits": [_edit(1, remove=3), _edit(2, remove=1)]},
            {"edits": [_edit(0, insert=(1 << 53) - 1)]},
            {"extra": 0},
        )
        for invalid in invalid_values:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Timeline.from_dict(
                    {"fps": 30, "source_frames": 12, "edits": [], **invalid}
                )
        with self.assertRaises(ValueError):
            Timeline.from_dict({"fps": 30, "source_frames": 12})

    def test_rejects_invalid_coordinates(self):
        timeline = _timeline()
        for operation in (timeline.forward, timeline.reverse):
            for frame in (-1, 12, True, 1.0, Fraction(1)):
                with (
                    self.subTest(operation=operation, frame=frame),
                    self.assertRaises(ValueError),
                ):
                    operation(frame)
        for start, end in ((-1, 2), (2, 2), (2, 1), (False, 1), (0, 1.0)):
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                timeline.span(start, end)

    def test_short_span_seeks_without_scanning_or_copying_retained_ranges(self):
        class CountedRanges:
            def __init__(self, ranges):
                self.ranges = ranges
                self.accesses = 0

            def __len__(self):
                return len(self.ranges)

            def __getitem__(self, index):
                if isinstance(index, slice):
                    raise AssertionError("span copied retained ranges")
                self.accesses += 1
                return self.ranges[index]

        timeline = _timeline(
            *(_edit(frame, insert=1) for frame in range(2, 16000, 2)),
            source_frames=16000,
        )
        counted = CountedRanges(timeline._retained)
        timeline = replace(timeline, _retained=counted)
        self.assertEqual(
            timeline.span(14000, 14001), [(Fraction(21000), Fraction(21001))]
        )
        self.assertLess(counted.accesses, 20)
