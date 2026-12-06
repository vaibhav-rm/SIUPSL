from dataclasses import dataclass, field
from typing import List


@dataclass
class PinConfig:
    # BCM numbering
    xclk: int = 4      # GPCLK0 physical pin 7
    pclk: int = 17
    vsync: int = 27
    href: int = 22
    d0_d7: List[int] = field(default_factory=lambda: [5, 6, 13, 19, 26, 16, 20, 21])
    reset: int = -1    # -1 if tied to 3.3V
    pwdn: int = -1     # -1 if tied to GND


@dataclass
class CameraConfig:
    i2c_bus: int = 1
    i2c_addr: int = 0x21  # common OV7670 address; some modules use 0x30
    width: int = 160
    height: int = 120
    frame_format: str = "YUYV"  # YUYV or RGB565
    xclk_mhz: int = 12


@dataclass
class NetworkConfig:
    server_host: str = "127.0.0.1"
    server_port: int = 5005
    mtu_payload: int = 1400


@dataclass
class EdgeConfig:
    pins: PinConfig = field(default_factory=PinConfig)
    camera: CameraConfig = field(default_factory=CameraConfig)
    network: NetworkConfig = field(default_factory=NetworkConfig)
    mode: str = "frame"  # frame or tensor
