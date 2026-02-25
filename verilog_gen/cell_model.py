"""cell_model — internal representation of a Liberty cell for Verilog generation."""
from __future__ import annotations
from dataclasses import dataclass, field


@dataclass
class Port:
    """A single port of a Liberty cell.

    Attributes
    ----------
    name:
        Port name as it appears in Liberty and Verilog (e.g. ``"CLK"``, ``"addr"``).
    direction:
        ``"input"``, ``"output"``, or ``"inout"``.
    width:
        Bit-width: 1 for scalar pins, N for bus pins.
    is_clock:
        True if Liberty declares ``clock : true`` on this pin.
    is_power:
        True for ``pg_pin`` entries (VDD, VSS).  Power ports are excluded from
        the Verilog module port list.
    is_reg:
        True when the generated Verilog port should be declared ``output reg``.
        Set by the caller; not inferred from Liberty.
    """

    name: str
    direction: str      # "input" | "output" | "inout"
    width: int = 1
    is_clock: bool = False
    is_power: bool = False
    is_reg: bool = False


@dataclass
class LibertyCell:
    """All data needed to generate a Verilog module for one Liberty cell.

    Attributes
    ----------
    name:
        Cell / module name (e.g. ``"SRAM_32x4_CM4"``).
    ports:
        Ordered list of ports (power ports included; filtered by generator).
    clock_pin:
        Name of the clock input port.  Used to build ``posedge CLK`` arcs in
        the ``specify`` block.
    tpd:
        Propagation delays keyed by *output* port name.
        Each value is ``(tpd_rise, tpd_fall, trise, tfall)`` in nanoseconds.
    setup:
        Setup times (ns) keyed by *input* port name.
    hold:
        Hold times (ns) keyed by *input* port name.
    min_pulse_width:
        Minimum clock high-pulse width (ns), or ``None`` if not measured.
    """

    name: str
    ports: list[Port]
    clock_pin: str = "CLK"
    tpd: dict[str, tuple[float, float, float, float]] = field(default_factory=dict)
    setup: dict[str, float] = field(default_factory=dict)
    hold: dict[str, float] = field(default_factory=dict)
    min_pulse_width: float | None = None
