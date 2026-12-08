"""Output adapters for local previews and stock Waveshare full refreshes."""

from __future__ import annotations

import importlib
import time
from pathlib import Path
from typing import Any

from PIL import Image


class PNGDisplay:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.width = 800
        self.height = 600

    def show(self, image: Image.Image) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        image.save(self.path)

    def sleep(self) -> None:
        return None


class WaveshareDisplay:
    """Use fast frames between periodic full recovery cycles."""

    def __init__(
        self,
        module_name: str = "epd4in2",
        rotate_180: bool = False,
        full_refresh_seconds: int = 21600,
        refresh_mode: str = "full",
        black_prime: bool = False,
    ) -> None:
        self.module_name = module_name
        self.rotate_180 = rotate_180
        self.refresh_mode = refresh_mode
        self.full_refresh_seconds = max(1, int(full_refresh_seconds))
        self.black_prime = black_prime
        self._driver: Any | None = None
        self._last_full: float | None = None
        self._fast_frames = 0
        self._awake = False

    def _load(self) -> Any:
        if self._driver is None:
            module = importlib.import_module(f"waveshare_epd.{self.module_name}")
            factory = getattr(module, "EPD", None)
            self._driver = factory() if callable(factory) else module
        return self._driver

    @property
    def width(self) -> int:
        return int(self._load().width)

    @property
    def height(self) -> int:
        return int(self._load().height)

    def _full_refresh(self, driver: Any, buffer: Any) -> None:
        if driver.init() == -1:
            raise RuntimeError("e-paper initialization failed")
        self._awake = True
        if self.black_prime:
            black = Image.new("1", (self.width, self.height), 0)
            driver.display(driver.getbuffer(black))
            init_fast = getattr(driver, "init_fast", None)
            if self.refresh_mode == "fast" and callable(init_fast):
                if init_fast() == -1:
                    raise RuntimeError("e-paper fast initialization failed after black prime")
            elif driver.init() == -1:
                raise RuntimeError("e-paper initialization failed after black prime")
        else:
            clear = getattr(driver, "Clear", None)
            if callable(clear):
                clear()
        driver.display(buffer)

    def _fast_refresh(self, driver: Any, buffer: Any) -> None:
        # Restore panel geometry and power settings after deep sleep, without
        # sending an intermediate black/white image to the panel.
        if driver.init() == -1:
            raise RuntimeError("e-paper initialization failed")
        self._awake = True
        if driver.init_fast() == -1:
            raise RuntimeError("e-paper fast initialization failed")
        driver.display(buffer)

    def show(self, image: Image.Image) -> None:
        driver = self._load()
        monochrome = image.convert("1")
        if monochrome.size != (self.width, self.height):
            raise ValueError(
                f"frame size {monochrome.size} does not match panel {(self.width, self.height)}"
            )
        if self.rotate_180:
            monochrome = monochrome.rotate(180)
        buffer = driver.getbuffer(monochrome)
        now = time.monotonic()
        clean_due = (
            self._last_full is None
            or now - self._last_full >= self.full_refresh_seconds
            or self._fast_frames >= 5
        )
        quick = (
            self.refresh_mode == "fast"
            and callable(getattr(driver, "init_fast", None))
            and not clean_due
        )
        try:
            try:
                if quick:
                    self._fast_refresh(driver, buffer)
                else:
                    self._full_refresh(driver, buffer)
            finally:
                self.sleep()
        except Exception:
            # A failed write or sleep leaves panel contents uncertain.
            self._last_full = None
            self._fast_frames = 0
            raise
        if quick:
            self._fast_frames += 1
        else:
            self._last_full = time.monotonic()
            self._fast_frames = 0

    def sleep(self) -> None:
        if self._driver is not None and self._awake:
            sleep = getattr(self._driver, "sleep", None)
            if callable(sleep):
                sleep()
            self._awake = False
