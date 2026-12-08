"""Charge-balanced differential refresh for GDEW075T7 / EK79655.

The first partial frame after power-on must be identical to the last full
frame. That synchronizes the controller's OLD buffer with the visible image.
"""

from __future__ import annotations

from typing import Any


class DifferentialRefresh:
    WIDTH = 800
    HEIGHT = 480

    def __init__(self, driver: Any, config: Any | None = None) -> None:
        self.driver = driver
        if config is None:
            from waveshare_epd import epdconfig

            config = epdconfig
        self.config = config

    def _command(self, value: int) -> None:
        self.driver.send_command(value)

    def _data(self, *values: int) -> None:
        for value in values:
            self.driver.send_data(value)

    def _lut(self, command: int, first_byte: int) -> None:
        self._command(command)
        self._data(first_byte, 30, 5, 30, 5, 1)
        self._data(*([0] * 36))

    def _init_differential_mode(self) -> None:
        if self.config.module_init() != 0:
            raise RuntimeError("failed to initialize e-paper GPIO")
        self.driver.reset()

        self._command(0x01)  # POWER SETTING
        self._data(0x07, 0x07, 0x3F, 0x3F)
        self._command(0x00)  # PANEL SETTING
        self._data(0x1F)
        self._command(0x61)  # resolution 800x480
        self._data(0x03, 0x20, 0x01, 0xE0)
        self._command(0x15)
        self._data(0x00)
        self._command(0x50)  # NEW is copied to OLD after each refresh
        self._data(0x29, 0x07)
        self._command(0x60)
        self._data(0x22)

        self._command(0x00)  # partial waveform from registers
        self._data(0x3F)
        self._command(0x82)  # VCOM -2.0 V
        self._data(0x26)
        self._command(0x50)
        self._data(0x39, 0x07)

        self._lut(0x20, 0x00)
        self._lut(0x21, 0x00)
        self._lut(0x22, 0x5A)  # balanced white transition
        self._lut(0x23, 0x84)  # balanced black transition
        self._lut(0x24, 0x00)
        self._lut(0x25, 0x00)

        self._command(0x04)  # POWER ON
        self.config.delay_ms(100)
        self.driver.ReadBusy()

    def _full_differential_window(self) -> None:
        self._command(0x90)
        self._data(0, 0, 3, 15)  # x: 0..799
        self._data(0, 0, 1, 223)  # y: 0..479
        self._data(0x01)

    def show(self, buffer: Any) -> None:
        expected = self.WIDTH * self.HEIGHT // 8
        if len(buffer) != expected:
            raise ValueError(f"expected {expected} framebuffer bytes, got {len(buffer)}")
        self._init_differential_mode()
        self._command(0x13)
        self.driver.send_data2(buffer)
        self._full_differential_window()
        self._command(0x12)
        self.config.delay_ms(100)
        self.driver.ReadBusy()
