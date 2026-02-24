"""TimingData — internal representation of SRAM timing parameters."""
from __future__ import annotations
from dataclasses import dataclass, field


@dataclass
class TimingData:
    """Scalar timing parameters extracted from a Liberty characterization.

    All times are in **nanoseconds**.

    Attributes
    ----------
    tpd_rise:
        CLK-to-Q propagation delay, output rising (ns).
    tpd_fall:
        CLK-to-Q propagation delay, output falling (ns).
    trise:
        Output rise transition time, 10 %→90 % (ns).
    tfall:
        Output fall transition time, 90 %→10 % (ns).
    setup:
        Worst-case setup time per constrained pin (ns).
        Keys: ``"CS"``, ``"WRITE"``, ``"addr"``, ``"din"``.
    hold:
        Worst-case hold time per constrained pin (ns).
        Keys: same as ``setup``.
    min_pulse_width:
        Minimum CLK high-pulse width (ns), or ``None`` if not measured.
    """

    tpd_rise: float
    tpd_fall: float
    trise:    float
    tfall:    float
    setup: dict[str, float] = field(default_factory=dict)
    hold:  dict[str, float] = field(default_factory=dict)
    min_pulse_width: float | None = None
