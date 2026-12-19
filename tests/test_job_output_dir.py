"""Output folders that can't be made end in a plain message, not "Something went wrong"."""

from pathlib import Path

import pytest

from umc.core.errors import ConversionError
from umc.core.job import ConversionJob, folder_problem


def test_output_dir_that_cant_be_made_is_a_plain_error(tmp_path):
    blocker = tmp_path / "file.txt"
    blocker.write_text("x")
    job = ConversionJob(files=[], target=None, options=None, output_dir=blocker / "out")
    with pytest.raises(ConversionError) as info:
        job.output_dir_for(tmp_path / "a.png")
    assert "Can't save into" in str(info.value)
    assert "Choose another Save-to folder" in str(info.value)


def test_folder_problem(tmp_path):
    assert folder_problem(tmp_path) is None
    assert folder_problem(tmp_path / "new" / "deeper") is None  # made on demand
    assert not (tmp_path / "new").exists()  # ...but not by the check
    blocker = tmp_path / "file.txt"
    blocker.write_text("x")
    assert "Can't save into" in folder_problem(blocker / "out")
    assert "Can't save into" in folder_problem(blocker)


def test_folder_problem_read_only(tmp_path):
    import os
    import sys

    if sys.platform == "win32" or os.geteuid() == 0:
        pytest.skip("needs POSIX permissions as a normal user")
    ro = tmp_path / "ro"
    ro.mkdir()
    ro.chmod(0o555)
    try:
        assert "Can't save into" in folder_problem(ro)
        assert "Can't save into" in folder_problem(Path(ro) / "sub")
    finally:
        ro.chmod(0o755)
