"""VerilogConfig — generation parameters for the SRAM Verilog model."""
from __future__ import annotations
from dataclasses import dataclass


@dataclass
class VerilogConfig:
    """Parameters that control Verilog model generation.

    Attributes
    ----------
    timescale:
        Verilog timescale directive string (e.g. ``"1ns/1ps"``).
    functional_define:
        Name of the preprocessor macro used to gate out the ``specify`` block.
        Compile with ``+define+<functional_define>`` (e.g. ``+define+FUNCTIONAL``)
        to get a pure functional simulation without timing checks.
    representative:
        How to collapse a 2-D Liberty LUT into a single scalar for the
        ``specparam`` values.  ``"max"`` → worst-case, ``"min"`` → best-case,
        ``"mean"`` → average.
    """

    timescale: str = "1ns/1ps"
    functional_define: str = "FUNCTIONAL"
    representative: str = "max"   # "max" | "min" | "mean"
