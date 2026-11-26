import subprocess
import sys

import pytest

from spl_ml.metrics import char_accuracy, edit_distance, wilson_interval


def test_edit_distance():
    assert edit_distance("51K12345", "51K12346") == 1
    assert edit_distance("", "abc") == 3
    assert edit_distance("59F123456", "59F12345") == 1


def test_char_accuracy():
    assert char_accuracy(None, "51K12345") == 0.0
    assert char_accuracy("51K1234", "51K12345") == pytest.approx(1 - 1 / 8)
    assert char_accuracy("XXXXXXXXXXXX", "51K1234") == 0.0


def test_wilson_interval():
    assert wilson_interval(41, 45) == pytest.approx((0.7927, 0.9649), abs=1e-3)
    assert wilson_interval(0, 10) == pytest.approx((0.0, 0.2775), abs=1e-3)
    assert wilson_interval(0, 0) == (0.0, 1.0)


@pytest.mark.gpu
def test_gpu_check_runs():
    command = [sys.executable, "-m", "spl_ml.gpu_check"]
    done = subprocess.run(command, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "20 optimiser steps finished" in done.stdout
