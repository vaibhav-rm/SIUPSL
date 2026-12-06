"""Split Intelligence Under Policy-Shaped Loss - live edge/gateway/server demo.

This package implements a working, self-contained version of the architecture
described in the project README:

    Pi camera -> edge (capture -> packetize -> importance -> UDP)
      -> gateway (drop by policy) -> server (reassemble -> reconstruct ->
         classify) -> live dashboard over WebSocket.

The original research training/evaluation matrix is not present in this
repository snapshot; this package focuses on the live network path and the
dashboard that consumes it.
"""

__version__ = "0.1.0"
