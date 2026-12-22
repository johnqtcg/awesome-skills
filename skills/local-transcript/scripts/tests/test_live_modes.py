"""Transcribe a real clip in every mode. Skipped unless LOCAL_TRANSCRIPT_LIVE=1.

The rest of the suite replaces the ASR library with a fake, which is how two of
the three modes stayed broken: `accurate` asked mlx-whisper for beam search, which
it does not have, and `fast` named a model that does not exist. Only a real run
finds that. The command and its requirements are in references/quality-evaluation.md.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "local_transcript.py"

pytestmark = pytest.mark.skipif(
    os.environ.get("LOCAL_TRANSCRIPT_LIVE") != "1",
    reason="real transcription; set LOCAL_TRANSCRIPT_LIVE=1 on Apple Silicon",
)


@pytest.mark.parametrize("mode", ["fast", "balanced", "accurate"])
def test_mode_transcribes_real_speech(tmp_path, mode):
    clip = tmp_path / "clip.aiff"
    subprocess.run(
        ["say", "-v", "Tingting", "-o", str(clip), "今天天气很好，我们去公园散步。最后请记住，一共四十二。"],
        check=True,
    )
    out = tmp_path / "out.txt"
    run = subprocess.run(
        [sys.executable, str(SCRIPT), str(clip), "--mode", mode, "--output", str(out)],
        capture_output=True, text=True,
        env={**os.environ, "LOCAL_TRANSCRIPT_CACHE": str(tmp_path / "cache")},
    )
    assert run.returncode == 0, run.stderr[-800:]
    text = out.read_text(encoding="utf-8")
    assert "天气" in text and "公园" in text
    assert "四十二" in text or "42" in text, "the short ending is gone"
