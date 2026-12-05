import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from cue_conform.cli import main

SAMPLE = Path(__file__).resolve().parents[1] / "examples"
LANGUAGES = "en ru uk es pt de fr it pl nl sv tr hi fil id".split()


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        with (
            redirect_stdout(io.StringIO()) as output,
            redirect_stderr(io.StringIO()) as errors,
        ):
            status = main([str(arg) for arg in args])
        return status, output.getvalue(), errors.getvalue()

    def test_sample_reports_markers_and_output_inserts(self):
        status, report, _ = self.run_cli(
            "markers", SAMPLE / "edits.json", SAMPLE / "markers.json"
        )
        self.assertEqual(status, 0)
        markers = json.loads(report)
        self.assertEqual(markers[0]["output_frame"], 360)
        self.assertEqual(markers[1]["status"], "removed")
        self.assertIsNone(markers[1]["output_frame"])
        status, report, _ = self.run_cli(
            "point", SAMPLE / "edits.json", "600", "--reverse"
        )
        self.assertEqual(status, 0)
        self.assertEqual(json.loads(report)["status"], "inserted")

    def test_subtitles_write_a_new_file_and_preserve_inputs(self):
        with tempfile.TemporaryDirectory(prefix="cue-conform-") as directory:
            source = Path(directory) / "original.srt"
            source.write_bytes((SAMPLE / "source.srt").read_bytes())
            original = source.read_bytes()
            output = source.with_name("final.srt")
            args = ("subtitles", SAMPLE / "edits.json", source, "-o")
            status, report, _ = self.run_cli(*args, output)
            self.assertEqual(status, 0)
            counts = json.loads(report)
            self.assertEqual(
                (
                    counts["input_cues"],
                    counts["output_cues"],
                    counts["split"],
                    counts["dropped"],
                ),
                (3, 3, 1, 1),
            )
            result = output.read_text(encoding="utf-8")
            self.assertIn("00:00:18,000 --> 00:00:19,000", result)
            self.assertIn("00:00:22,000 --> 00:00:23,000", result)
            self.assertEqual(self.run_cli(*args, output)[0], 1)
            self.assertEqual(self.run_cli(*args, source, "--force")[0], 1)
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(self.run_cli(*args, output, "--force")[0], 0)

    def test_guides_are_installed_and_use_current_commands(self):
        for language in LANGUAGES:
            with self.subTest(language=language):
                status, guide, _ = self.run_cli("guide", language)
                self.assertEqual(status, 0)
                self.assertIn("cue-conform map examples/edits.json", guide)
