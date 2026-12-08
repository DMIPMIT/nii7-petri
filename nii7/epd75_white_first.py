"""White-first refresh experiment for GDEW075T7.

The first LUT phase pushes every pixel toward white. Remaining phases stay
identical to the stock full-refresh tables and draw the new image.
"""

from __future__ import annotations

from typing import Any


WHITE_PHASE = [0x20, 30, 0, 0, 0, 1]


def build_white_first_lut(stock_table: list[int]) -> list[int]:
    if len(stock_table) != 42:
        raise ValueError("expected seven 6-byte LUT groups")
    return WHITE_PHASE + list(stock_table[6:])


def show_white_first(driver: Any, buffer: Any) -> None:
    driver.init()
    vcom = driver.LUT_VCOM_7IN5_V2
    ww = driver.LUT_WW_7IN5_V2
    bw = build_white_first_lut(driver.LUT_BW_7IN5_V2)
    wb = build_white_first_lut(driver.LUT_WB_7IN5_V2)
    bb = driver.LUT_BB_7IN5_V2
    driver.SetLut(vcom, ww, bw, wb, bb)
    driver.display(buffer)
