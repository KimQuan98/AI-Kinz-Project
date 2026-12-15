"""M8 S6 (K10): the text a failed render records when its finished output cannot be moved into the project's folder:
the cause and the next step, without the path or code of the operating-system error. Used only at that step and only
by a job type that opts in (tests/test_m8_job_failure_scope.py); every other error is recorded as raised."""
import errno
import re

from studio_api.jobs.runner import output_write_text

RAW = re.compile(r"\[WinError|\[Errno|[A-Za-z]:\\|PermissionError|OSError")


def test_access_denied_names_the_cause_and_the_next_step():
    e = PermissionError(errno.EACCES, "Access is denied", r"C:\data\tmp\x\output.mp4", None, r"C:\data\media\1\p\exports\a.mp4")
    t = output_write_text(e)
    assert "denied" in t and "project's folder" in t and "retry" in t and not RAW.search(t)
    assert not RAW.search(output_write_text(OSError(errno.EROFS, "Read-only file system", "/data/x")))


def test_disk_full_and_other_write_errors():
    t = output_write_text(OSError(errno.ENOSPC, "No space left on device", "/data/x"))
    assert "disk is full" in t and "project's folder" in t and not RAW.search(t)
    for e in (OSError(errno.EIO, "Input/output error", "/data/x"),
              FileNotFoundError(errno.ENOENT, "No such file or directory", r"C:\data\media\1\p\exports")):
        t = output_write_text(e)
        assert "write the result into the project's folder" in t and "retry" in t and not RAW.search(t)
