CUE CONFORM
===========

Download the wheel or source archive from the latest release.
  https://github.com/DavidVoitenko/cue-conform/releases/latest

Read the full guides in 15 languages.
  https://github.com/DavidVoitenko/cue-conform/tree/main/src/cue_conform/guides

Keep existing SRT timings and frame-based review markers useful after edits.
Cue Conform applies a small edit list without opening or encoding video. Its
frame map is suitable for a local script or a render and review pipeline.

Install and try
---------------
Requires Python 3.11 or later. Run inside a Python virtual environment.
To install a downloaded wheel, use `python -m pip install ./FILE.whl`.
Replace FILE.whl with the downloaded filename.
The repository and source archive contain the example files.

  git clone https://github.com/DavidVoitenko/cue-conform.git
  cd cue-conform
  python -m pip install .
  cue-conform map examples/edits.json
  cue-conform subtitles examples/edits.json examples/source.srt -o final.srt
  cue-conform markers examples/edits.json examples/markers.json
  cue-conform point examples/edits.json 600 --reverse

In the sample, source frame 420 moves to 360, source frame 330 was removed,
and output frame 600 belongs to an insert. The cue at 20–22 seconds is split
into two cues around the insert. The cue entirely inside the removal drops.

Edit files
----------
A plan has fps, source_frames, and edits. The frame rate is a positive integer
or a quoted fraction such as "30000/1001". Edits have an at, remove, and insert
frame count. All anchors are zero-based coordinates on the original timeline.
A removal at 300 of 60 frames removes [300, 360). Both counts can be positive
for a replacement. Distinct edit anchors may touch but removals cannot overlap.
Only an insertion can occur at the end of the source.

Use the base video or speech timeline when preparing the edit file. A visual
overlay that leaves the running time unchanged needs no edit. An insertion's
source anchor comes before the shift from earlier edits. The first release
handles flat 1× timelines with one frame rate.

Output and review
-----------------
Save the review report while writing a separate SRT file.

  cue-conform subtitles examples/edits.json examples/source.srt -o final.srt > review.json

For a repeated run, choose a new output name or use --force deliberately.

SRT is UTF-8. Saving with -o prints a JSON report to stdout. Without -o, SRT
is printed to stdout and the report to stderr. Subtitle text is kept, and
cues are clipped to the source timeline. Insertions can split a cue. Review the
split and trimmed cues before delivery. The report lists each affected cue,
its original number and time, output intervals, and the reason it changed.
Counts also include fragments too short for SRT millisecond precision.

With -o, Cue Conform requests owner-only access for new files. On filesystems
without POSIX permissions, access depends on the system and mount settings.

Marker input is a JSON array with a unique string id, integer frame, and
optional text label. Output keeps removed markers with a null output_frame.
The point and map commands also distinguish output inserts from source footage.

Run cue-conform guide ru for the Russian quick start. Available languages are
en, ru, uk, es, pt, de, fr, it, pl, nl, sv, tr, hi, fil, and id.
Run python -m unittest discover -s tests for offline tests.

The frame mapping comes from the source-anchor approach used for inserting
segments in the author's video production pipeline.

MIT license. Published by Davyd Voitenko.

The GitHub Actions python-source artifact is the distribution tarball. Its
filesystem ownership and timestamps are normalized before upload.
