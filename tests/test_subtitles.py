import unittest

from cue_conform.mapping import Timeline
from cue_conform.subtitles import remap_srt


class RemapSrtTests(unittest.TestCase):
    def test_preserves_nonbreaking_space_as_subtitle_text(self):
        timeline = Timeline.from_dict({"fps": 30, "source_frames": 120, "edits": []})
        source = (
            "1\n00:00:00,000 --> 00:00:01,000\nAbove\n\u00a0\nBelow\n"
            " \t\n"
            "2\n00:00:01,000 --> 00:00:02,000\nNext cue\n"
        )
        output, stats = remap_srt(source, timeline)
        self.assertEqual(output, source.replace(" \t\n", "\n"))
        self.assertEqual(stats["input_cues"], 2)

    def test_insertion_splits_cue_and_preserves_multiline_text_and_position(self):
        timeline = Timeline.from_dict(
            {
                "fps": 30,
                "source_frames": 120,
                "edits": [{"at": 30, "remove": 0, "insert": 15}],
            }
        )
        source = (
            "\ufeff7\r\n"
            "00:00:00,800 --> 00:00:01,200 X1:0 X2:99 Y1:20 Y2:40\r\n"
            "<i>Привет</i>\r\nこんにちは\r\n\r\n"
        )
        output, stats = remap_srt(source, timeline)
        self.assertEqual(
            output,
            "1\n00:00:00,800 --> 00:00:01,000 X1:0 X2:99 Y1:20 Y2:40\n"
            "<i>Привет</i>\nこんにちは\n\n"
            "2\n00:00:01,500 --> 00:00:01,700 X1:0 X2:99 Y1:20 Y2:40\n"
            "<i>Привет</i>\nこんにちは\n",
        )
        self.assertEqual(
            stats,
            {
                "input_cues": 1,
                "output_cues": 2,
                "moved": 1,
                "split": 1,
                "dropped": 0,
                "collapsed_spans": 0,
                "affected": [
                    {
                        "source_index": 1,
                        "source_number": 7,
                        "source_start_ms": 800,
                        "source_end_ms": 1200,
                        "output": [[800, 1000], [1500, 1700]],
                        "flags": ["moved", "split"],
                    }
                ],
            },
        )

    def test_deletion_joins_adjacent_content_and_drops_deleted_cue(self):
        timeline = Timeline.from_dict(
            {
                "fps": 25,
                "source_frames": 120,
                "edits": [{"at": 10, "remove": 2, "insert": 0}],
            }
        )
        source = (
            "4\n00:00:00,000 --> 00:00:00,150\nOutside the cut\n\n"
            "17\n00:00:00,360 --> 00:00:00,520\nAcross the cut\n\n"
            "12\n00:00:00,400 --> 00:00:00,480\nInside the cut\n"
        )
        output, stats = remap_srt(source, timeline)
        self.assertEqual(
            output,
            "1\n00:00:00,000 --> 00:00:00,150\nOutside the cut\n\n"
            "2\n00:00:00,360 --> 00:00:00,440\nAcross the cut\n",
        )
        self.assertEqual(stats["moved"], 1)
        self.assertEqual(stats["split"], 0)
        self.assertEqual(stats["dropped"], 1)
        self.assertEqual(
            stats["affected"],
            [
                {
                    "source_index": 2,
                    "source_number": 17,
                    "source_start_ms": 360,
                    "source_end_ms": 520,
                    "output": [[360, 440]],
                    "flags": ["moved", "trimmed"],
                },
                {
                    "source_index": 3,
                    "source_number": 12,
                    "source_start_ms": 400,
                    "source_end_ms": 480,
                    "output": [],
                    "flags": ["dropped"],
                },
            ],
        )

    def test_end_of_timeline_trim_can_keep_the_displayed_boundaries(self):
        timeline = Timeline.from_dict({"fps": 35, "source_frames": 1, "edits": []})
        source = "1\n00:00:00,000 --> 00:00:00,029\nText\n"
        output, stats = remap_srt(source, timeline)
        self.assertEqual(output, source)
        self.assertEqual(stats["moved"], 0)
        self.assertEqual(stats["affected"][0]["flags"], ["trimmed"])
        self.assertEqual(stats["affected"][0]["output"], [[0, 29]])

    def test_fractional_rate_keeps_subframe_boundaries(self):
        timeline = Timeline.from_dict(
            {
                "fps": "30000/1001",
                "source_frames": 120,
                "edits": [{"at": 0, "remove": 1, "insert": 0}],
            }
        )
        output, stats = remap_srt("1\n00:00:00,034 --> 00:00:00,040\nText\n", timeline)
        self.assertEqual(output, "1\n00:00:00,001 --> 00:00:00,007\nText\n")
        self.assertEqual(stats["moved"], 1)

    def test_exact_half_millisecond_rounds_up(self):
        timeline = Timeline.from_dict(
            {
                "fps": 16,
                "source_frames": 32,
                "edits": [{"at": 0, "remove": 0, "insert": 1}],
            }
        )
        output, _ = remap_srt("1\n00:00:00,002 --> 00:00:00,003\nText\n", timeline)
        self.assertEqual(output, "1\n00:00:00,065 --> 00:00:00,066\nText\n")

    def test_collapsed_fragments_are_reported(self):
        timeline = Timeline.from_dict(
            {
                "fps": 30,
                "source_frames": 120,
                "edits": [{"at": 1, "remove": 0, "insert": 1}],
            }
        )
        output, stats = remap_srt("1\n00:00:00,033 --> 00:00:00,035\nText\n", timeline)
        self.assertEqual(output, "1\n00:00:00,067 --> 00:00:00,068\nText\n")
        self.assertEqual(stats["collapsed_spans"], 1)
        self.assertEqual(stats["split"], 0)
        self.assertEqual(stats["dropped"], 0)
        self.assertEqual(stats["affected"][0]["flags"], ["moved", "collapsed"])

    def test_fully_collapsed_cue_is_dropped(self):
        timeline = Timeline.from_dict({"fps": 30, "source_frames": 1, "edits": []})
        output, stats = remap_srt("1\n00:00:00,033 --> 00:00:00,034\nText\n", timeline)
        self.assertEqual(output, "")
        self.assertEqual(stats["collapsed_spans"], 1)
        self.assertEqual(stats["dropped"], 1)
        self.assertEqual(
            stats["affected"][0]["flags"], ["trimmed", "dropped", "collapsed"]
        )

    def test_sort_is_stable_for_equal_starts(self):
        timeline = Timeline.from_dict({"fps": 30, "source_frames": 120, "edits": []})
        source = (
            "7\n00:00:00,400 --> 00:00:00,900\nFirst of the tie\n\n"
            "3\n00:00:00,100 --> 00:00:00,300\nEarliest\n\n"
            "9\n00:00:00,400 --> 00:00:00,500\nSecond of the tie"
        )
        output, stats = remap_srt(source, timeline)
        self.assertEqual(
            output,
            "1\n00:00:00,100 --> 00:00:00,300\nEarliest\n\n"
            "2\n00:00:00,400 --> 00:00:00,900\nFirst of the tie\n\n"
            "3\n00:00:00,400 --> 00:00:00,500\nSecond of the tie\n",
        )
        self.assertEqual(stats["moved"], 0)
        self.assertEqual(stats["affected"], [])

    def test_rejects_malformed_cues(self):
        timeline = Timeline.from_dict({"fps": 30, "source_frames": 120, "edits": []})
        sources = (
            "1\n-00:00:00,000 --> 00:00:01,000\nNegative time",
            "1\n00:00:00,000 --> 00:00:00,000\nZero-length cue",
            "1\n00:00:02,000 --> 00:00:00,000\nBackwards cue",
            "1\n00:00:00,000 --> 00:00:60,000\nOut of range",
            "1\n00:00:00,000 --> 00:00:01,000\n   \n",
            "00:00:00,000 --> 00:00:01,000\nMissing index",
        )
        for source in sources:
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "SRT"):
                remap_srt(source, timeline)

    def test_empty_input_is_valid(self):
        timeline = Timeline.from_dict({"fps": 30, "source_frames": 120, "edits": []})
        output, stats = remap_srt("\ufeff\r\n", timeline)
        self.assertEqual(output, "")
        self.assertEqual(stats["input_cues"], 0)
        self.assertEqual(stats["output_cues"], 0)
        self.assertEqual(stats["affected"], [])
