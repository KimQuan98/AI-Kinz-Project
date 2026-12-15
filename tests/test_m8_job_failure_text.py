"""M8 S6 (K10): a job that fails on an operating-system error records the cause and the next step, not the raw
error with its file path and code; a message the app wrote itself is kept as it is."""
import errno
import re

from studio_api.jobs.runner import failure_text

RAW = re.compile(r"\[WinError|\[Errno|[A-Za-z]:\\|PermissionError|OSError")


def test_access_denied_names_the_cause_and_the_next_step():
    e = PermissionError(errno.EACCES, "Access is denied", r"C:\data\tmp\x\output.mp4", None, r"C:\data\media\1\p\exports\a.mp4")
    t = failure_text(e)
    assert "denied" in t and "retry" in t and not RAW.search(t)
    assert not RAW.search(failure_text(OSError(errno.EROFS, "Read-only file system", "/data/x")))


def test_disk_full_and_missing_file():
    assert "disk is full" in failure_text(OSError(errno.ENOSPC, "No space left on device", "/data/x"))
    t = failure_text(FileNotFoundError(errno.ENOENT, "No such file or directory", r"C:\media\clip.mp4"))
    assert "not found" in t and not RAW.search(t)
    t = failure_text(OSError(errno.EIO, "Input/output error", "/data/x"))
    assert "retry" in t and not RAW.search(t)


def test_app_messages_are_kept():
    assert failure_text(RuntimeError("handler exploded")) == "handler exploded"
    assert failure_text(OSError("The sequence was deleted.")) == "The sequence was deleted."   # no errno: the app's own
    assert failure_text(FileNotFoundError("A clip's file is not available.")) == "A clip's file is not available."
    assert failure_text(ValueError()) == "ValueError"
