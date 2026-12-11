"""M8 S3: the process-memory reader used for P12 (tests/perfmem.py, PHASE3_M8_PLAN.md §9.4.1)."""
import subprocess
import sys
import time

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows process counters")


def test_memory_of_this_process_is_consistent():
    import os
    import perfmem
    m = perfmem.memory(os.getpid())
    assert m and m["working_set"] > 1_000_000
    assert m["peak_working_set"] >= m["working_set"]
    assert m["private"] > 0


def test_working_set_grows_with_touched_memory():
    import os
    import perfmem
    before = perfmem.memory(os.getpid())["working_set"]
    block = bytearray(200 * 2 ** 20)            # 200 MiB, every page written
    for i in range(0, len(block), 4096):
        block[i] = 1
    after = perfmem.memory(os.getpid())["working_set"]
    assert after - before > 150 * 2 ** 20
    del block


def test_gone_process_reads_none():
    import perfmem
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    time.sleep(0.2)
    assert perfmem.memory(p.pid) is None


def test_descendants_and_server_process_find_the_real_interpreter():
    import perfmem
    # a parent that starts a child python and waits: like a venv launcher and the real interpreter
    code = "import subprocess, sys; subprocess.run([sys.executable, '-c', 'import time; time.sleep(5)'])"
    p = subprocess.Popen([sys.executable, "-c", code])
    try:
        kids = []
        for _ in range(50):
            kids = perfmem.descendants(p.pid)
            if any(n.lower().startswith("python") for _, n in kids):
                break
            time.sleep(0.1)
        assert any(n.lower().startswith("python") for _, n in kids)
        real = perfmem.server_process(p.pid, timeout=5)
        assert real != p.pid and real in [k for k, _ in kids]
    finally:
        for k, _ in perfmem.descendants(p.pid):
            subprocess.run(["taskkill", "/F", "/PID", str(k)], capture_output=True)
        p.kill()


def test_sampler_records_phases():
    import os
    import perfmem
    s = perfmem.Sampler(os.getpid(), interval=0.05).start()
    time.sleep(0.2)
    s.phase = "second"
    time.sleep(0.2)
    s.stop()
    phases = {x["phase"] for x in s.samples}
    assert {"start", "second"} <= phases
    assert perfmem.peak(s.samples, "ws") >= perfmem.peak(s.samples, "ws", {"second"}) > 0
    assert all(x["ffmpeg_n"] == 0 for x in s.samples)
