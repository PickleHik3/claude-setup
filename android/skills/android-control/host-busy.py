"""Says why this machine should be left alone: a line per reason, nothing when nobody works on it.

`ad` runs it on the host of a target marked quiet=yes before it leases that target (host_busy in `ad`).
The emulators' own use does not count, nor that of `ad there` scripts: both belong to a lease.
"""
import os
import re
import subprocess
import time

SAMPLE_S = 3
CORES = 1.0       # more than this in use by other things is somebody's job; an idle desktop takes about 0.1
GPU_MB = 1000     # a program holding this much of the graphics card has a model or a render on it
AGENT_MIN = 5     # an agent whose transcript was written this recently is at work
EMULATOR = re.compile(r"qemu-system|android-emulator")


def read(path):
    try:
        with open(path, "rb") as f:
            return f.read().replace(b"\0", b" ").decode("utf-8", "replace")
    except OSError:   # it ended meanwhile
        return ""


def sample():
    """All busy ticks of the machine, and each process as pid -> (ticks, name, cgroup)."""
    total = [int(n) for n in read("/proc/stat").split("\n", 1)[0].split()[1:9]]
    processes = {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        name, _, rest = read("/proc/%s/stat" % pid).partition(" (")[2].rpartition(") ")
        fields = rest.split()
        if len(fields) > 12:
            processes[pid] = (int(fields[11]) + int(fields[12]), name, read("/proc/%s/cgroup" % pid))
    return sum(total) - total[3] - total[4], processes   # without idle and iowait


def cpu():
    there = {read("/proc/%s/cgroup" % pid) for pid in filter(str.isdigit, os.listdir("/proc"))
             if "/.cache/ad/there/run-" in read("/proc/%s/cmdline" % pid)} - {""}
    busy0, before = sample()
    time.sleep(SAMPLE_S)
    busy1, after = sample()
    leased, others = 0, {}
    for pid, (ticks, name, cgroup) in after.items():
        used = ticks - before.get(pid, (0,))[0]
        if EMULATOR.search(name + cgroup) or cgroup in there:
            leased += used
        else:
            others[name] = others.get(name, 0) + used
    # From the machine's total, so that short-lived programs (a compiler's) count too.
    cores = (busy1 - busy0 - leased) / os.sysconf("SC_CLK_TCK") / SAMPLE_S
    if cores > CORES:
        names = sorted(others, key=others.get, reverse=True)[:3]
        print("other work uses %.1f of its %d cores (most: %s)" % (cores, os.cpu_count(), ", ".join(names)))


def gpu():
    try:
        out = subprocess.run(["nvidia-smi", "pmon", "-c", "1", "-s", "m"], capture_output=True, text=True, timeout=8).stdout
    except (OSError, subprocess.TimeoutExpired):
        return
    for line in out.splitlines():
        fields = line.split()   # gpu pid type fb ccpm command
        if len(fields) >= 6 and fields[1].isdigit() and fields[3].isdigit() and int(fields[3]) >= GPU_MB:
            if not EMULATOR.search(fields[5] + read("/proc/%s/cgroup" % fields[1])):
                print("%s holds %s MB of its graphics card" % (fields[5], fields[3]))


def agents():
    home, since, seen = os.path.expanduser("~"), time.time() - AGENT_MIN * 60, set()
    roots = [os.path.join(home, d, "projects") for d in os.listdir(home) if d.startswith(".claude")]
    for root in roots + [os.path.join(home, ".codex", "sessions")]:
        for folder, _, files in os.walk(root):
            for name in files:
                path = os.path.join(folder, name)
                try:
                    if name.endswith(".jsonl") and os.stat(path).st_mtime > since:
                        seen.add(os.path.relpath(path, root).split(os.sep)[0] if root.endswith("projects") else "codex")
                except OSError:
                    pass
    for project in sorted(seen):
        print("an agent was at work there in the last %d min (%s)" % (AGENT_MIN, project))


agents()
gpu()
cpu()
