"""Is the server clock trustworthy? (brief C.2-R11 item 4: audit timestamps are only valid if it is.)

Reads chrony (`chronyc -c tracking`), falling back to systemd-timesyncd (`timedatectl`). On a machine
with neither, such as a Mac, the state is unknown rather than an error.
"""

import shutil
import subprocess
import time
from dataclasses import asdict, dataclass

# chrony stops updating "ref time" while it has no source; past this the clock is free-running.
MAX_SOURCE_AGE_S = 24 * 3600


@dataclass(frozen=True)
class ClockStatus:
    synced: bool | None        # None: no time service found
    source: str                # "chrony", "timesyncd" or "none"
    offset_s: float | None = None
    stratum: int | None = None
    last_sync_age_s: float | None = None
    detail: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


def _run(cmd: list[str]) -> str | None:
    if shutil.which(cmd[0]) is None:
        return None
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=3, check=True)
    except (subprocess.SubprocessError, OSError):
        return None
    return out.stdout.strip()


def parse_chrony(csv: str, max_offset_s: float, now: float | None = None) -> ClockStatus:
    # ref id, name, stratum, ref time, system offset, last offset, rms, freq, resid, skew, root delay,
    # root dispersion, update interval, leap status
    f = csv.splitlines()[0].split(",")
    stratum, ref_time, offset, leap = int(f[2]), float(f[3]), float(f[4]), f[13]
    age = (now or time.time()) - ref_time if ref_time > 0 else None
    if leap == "Not synchronised" or stratum in (0, 16) or ref_time == 0:
        return ClockStatus(False, "chrony", offset, stratum, age, "chrony belum pernah tersinkron sejak menyala")
    if age is not None and age > MAX_SOURCE_AGE_S:
        return ClockStatus(False, "chrony", offset, stratum, age,
                           f"tidak ada sumber waktu selama {age / 3600:.0f} jam")
    if abs(offset) > max_offset_s:
        return ClockStatus(False, "chrony", offset, stratum, age, f"selisih {offset:+.2f} detik dari sumber waktu")
    return ClockStatus(True, "chrony", offset, stratum, age, f"tersinkron ke {f[1]}")


def check(max_offset_s: float = 1.0, run=_run) -> ClockStatus:
    out = run(["chronyc", "-c", "tracking"])
    if out:
        try:
            return parse_chrony(out, max_offset_s)
        except (IndexError, ValueError):
            pass
    out = run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"])
    if out in ("yes", "no"):
        ok = out == "yes"
        return ClockStatus(ok, "timesyncd", detail="tersinkron (timesyncd)" if ok else "timesyncd belum tersinkron")
    return ClockStatus(None, "none", detail="layanan waktu tidak ditemukan; pasang chrony (lihat README)")
