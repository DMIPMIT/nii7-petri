"""Small Linux system-statistics reader with portable fallbacks."""

from __future__ import annotations

import shutil
from pathlib import Path


def format_uptime(seconds: float | int) -> str:
    seconds = int(seconds)
    days, remainder = divmod(seconds, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes = remainder // 60
    return f"{days}D{hours:02d}:{minutes:02d}" if days else f"{hours:02d}:{minutes:02d}"


class SystemStats:
    def __init__(
        self,
        proc_root: str | Path = "/proc",
        thermal_path: str | Path = "/sys/class/thermal/thermal_zone0/temp",
    ) -> None:
        self.proc_root = Path(proc_root)
        self.thermal_path = Path(thermal_path)
        self._previous_cpu: tuple[int, int] | None = None

    def _cpu(self) -> float | None:
        try:
            fields = (self.proc_root / "stat").read_text(encoding="ascii").splitlines()[0].split()
            values = [int(value) for value in fields[1:]]
            total = sum(values)
            idle = values[3] + (values[4] if len(values) > 4 else 0)
            if self._previous_cpu is None:
                self._previous_cpu = (total, idle)
                return 0.0
            previous_total, previous_idle = self._previous_cpu
            self._previous_cpu = (total, idle)
            total_delta = total - previous_total
            if total_delta <= 0:
                return 0.0
            busy_delta = total_delta - (idle - previous_idle)
            return max(0.0, min(100.0, busy_delta * 100.0 / total_delta))
        except (OSError, IndexError, ValueError):
            return None

    def _ram(self) -> float | None:
        try:
            values = {}
            for line in (self.proc_root / "meminfo").read_text(encoding="ascii").splitlines():
                key, raw = line.split(":", 1)
                values[key] = float(raw.strip().split()[0])
            total = values["MemTotal"]
            available = values["MemAvailable"]
            return max(0.0, min(100.0, (total - available) * 100.0 / total))
        except (OSError, KeyError, IndexError, ValueError, ZeroDivisionError):
            return None

    def _temperature(self) -> float | None:
        try:
            return int(self.thermal_path.read_text(encoding="ascii").strip()) / 1000.0
        except (OSError, ValueError):
            return None

    def _uptime(self) -> int | None:
        try:
            return int(float((self.proc_root / "uptime").read_text(encoding="ascii").split()[0]))
        except (OSError, IndexError, ValueError):
            return None

    def _disk(self) -> tuple[float | None, int | None]:
        try:
            usage = shutil.disk_usage("/")
            percent = usage.used * 100.0 / usage.total if usage.total else None
            return percent, usage.free
        except OSError:
            return None, None

    def snapshot(self) -> dict[str, float | int | None]:
        disk, disk_free = self._disk()
        return {
            "cpu": self._cpu(),
            "temp": self._temperature(),
            "ram": self._ram(),
            "uptime": self._uptime(),
            "disk": disk,
            "disk_free": disk_free,
        }
