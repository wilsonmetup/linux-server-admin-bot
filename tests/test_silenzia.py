"""
The silence as a deploy script starts it: a separate process that shares only the file.
"""
import subprocess
import sys
import time
from pathlib import Path

import pytest

from silenzia import Silence, parse_minutes

SCRIPT = Path(__file__).parent.parent / "silenzia.py"


def _run(tmp_path, *args):
    return subprocess.run([sys.executable, str(SCRIPT), *args], env={"DATA_DIR": str(tmp_path)},
                          capture_output=True, text=True)


def test_the_script_silences_the_bot(tmp_path):
    done = _run(tmp_path, "60")

    assert done.returncode == 0, done.stderr
    assert 3500 < Silence(tmp_path).until() - time.time() <= 3600


@pytest.mark.parametrize("args", [[], ["ciao"], ["-5"], ["1441"], ["25h"], ["60", "2"]])
def test_a_wrong_duration_is_refused(tmp_path, args):
    done = _run(tmp_path, *args)

    assert done.returncode == 2
    assert Silence(tmp_path).until() is None


@pytest.mark.parametrize("text, minutes", [("60", 60), ("45m", 45), ("2h", 120), (" 2 H ", 120), ("0", 0), ("24h", 1440)])
def test_durations(text, minutes):
    assert parse_minutes(text) == minutes


def test_states(tmp_path):
    silence = Silence(tmp_path)
    assert (silence.active(), silence.expired()) == (False, False)
    silence.start(5)
    assert (silence.active(), silence.expired()) == (True, False)
    silence.start(0)
    assert (silence.active(), silence.expired()) == (False, True)
    silence.clear()
    assert silence.until() is None


def test_a_damaged_file_does_not_silence_forever(tmp_path):
    silence = Silence(tmp_path)
    silence.path.write_text("boh")

    assert (silence.active(), silence.expired()) == (False, True)
