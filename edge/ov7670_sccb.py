"""Minimal OV7670 SCCB register configuration over I2C/SMBus.

OV7670 SCCB is close enough to I2C write for common register setup.
This uses conservative QQVGA/YUYV settings aimed at bare Pi GPIO capture.
"""

from __future__ import annotations

import time
from typing import Iterable, Tuple

from smbus2 import SMBus

# Common register addresses
REG_COM7 = 0x12
REG_COM3 = 0x0C
REG_COM14 = 0x3E
REG_CLKRC = 0x11
REG_TSLB = 0x3A
REG_COM15 = 0x40
REG_MVFP = 0x1E
REG_SCALING_XSC = 0x70
REG_SCALING_YSC = 0x71
REG_SCALING_DCWCTR = 0x72
REG_SCALING_PCLK_DIV = 0x73
REG_SCALING_PCLK_DELAY = 0xA2

# A conservative init sequence: reset, YUYV, QQVGA-ish scaling, PCLK divider.
# Register values vary by module; this is a practical starting point, not a
# datasheet-complete driver.
DEFAULT_REGS: Tuple[Tuple[int, int], ...] = (
    (REG_COM7, 0x80),  # reset
    (0xFF, 0xF0),      # delay marker handled below
    (REG_CLKRC, 0x02),  # internal clock prescaler, lower PCLK pressure
    (REG_COM7, 0x00),   # YUV
    (REG_TSLB, 0x04),
    (REG_COM15, 0xD0),  # output range
    (REG_COM3, 0x04),   # DCW enable
    (REG_COM14, 0x1A),  # PCLK divider
    (REG_SCALING_XSC, 0x3A),
    (REG_SCALING_YSC, 0x35),
    (REG_SCALING_DCWCTR, 0x22),
    (REG_SCALING_PCLK_DIV, 0xF2),
    (REG_SCALING_PCLK_DELAY, 0x02),
    # QQVGA window/scale defaults commonly used by OV7670 libraries
    (0x0C, 0x04),
    (0x3E, 0x1A),
    (0x72, 0x22),
    (0x73, 0xF2),
    (0xA2, 0x02),
    # Color matrix / format tweaks for YUYV readability
    (0x12, 0x00),
    (0x8C, 0x00),
    (0x04, 0x00),
    (0x40, 0xD0),
    (0x14, 0x18),
)


class OV7670SCCB:
    def __init__(self, bus: int = 1, addr: int = 0x21):
        self.bus_num = bus
        self.addr = addr
        self.bus: SMBus | None = None

    def open(self) -> None:
        self.bus = SMBus(self.bus_num)

    def close(self) -> None:
        if self.bus is not None:
            self.bus.close()
            self.bus = None

    def __enter__(self) -> "OV7670SCCB":
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def write_reg(self, reg: int, value: int) -> None:
        if self.bus is None:
            raise RuntimeError("SCCB bus not open")
        self.bus.write_byte_data(self.addr, reg & 0xFF, value & 0xFF)
        time.sleep(0.001)

    def read_reg(self, reg: int) -> int:
        if self.bus is None:
            raise RuntimeError("SCCB bus not open")
        return self.bus.read_byte_data(self.addr, reg & 0xFF) & 0xFF

    def apply_regs(self, regs: Iterable[Tuple[int, int]] = DEFAULT_REGS) -> None:
        for reg, value in regs:
            if reg == 0xFF and value == 0xF0:
                time.sleep(0.1)
                continue
            self.write_reg(reg, value)

    def configure(self, width: int = 160, height: int = 120, fmt: str = "YUYV") -> None:
        # Reset first
        self.write_reg(REG_COM7, 0x80)
        time.sleep(0.1)
        self.apply_regs(DEFAULT_REGS)
        if fmt.upper() == "RGB565":
            self.write_reg(REG_COM7, 0x04)
            self.write_reg(0x40, 0xD0)
        else:
            self.write_reg(REG_COM7, 0x00)
            self.write_reg(0x40, 0xD0)

        # Only QQVGA is supported by this bare-bones capture path.
        if (width, height) != (160, 120):
            raise ValueError(
                "Bare GPIO capture currently supports 160x120 only; "
                "use a FIFO/bridge for larger formats."
            )

    def probe(self) -> int:
        # Read product/version registers if present; return MIDH as sanity.
        return self.read_reg(0x1C)
