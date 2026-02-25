"""Liberty .lib parser — extracts cell ports and scalar timing values.

Parses the subset of Liberty produced by ``liberty_gen`` (and compatible tools)
to populate a :class:`LibertyCell` instance.  Uses a brace-counting state
machine to extract blocks, then regex to pull out timing types, pin/bus
names, bus widths, and LUT value tables.

Constructs consumed
-------------------
* ``type (xxx) { bit_width : N; }``         — derive bus widths
* ``pg_pin (VDD/VSS) { ... }``              — power ports (excluded from Verilog)
* ``pin (...) { ... }``                     — scalar I/O and clock pins
* ``bus (...) { bus_type : t; ... }``       — bus I/O
* ``timing () { ... }`` inside pins/buses  — propagation, setup, hold, min-pulse-width
"""
from __future__ import annotations

import re
import statistics
from typing import Optional

from verilog_gen.cell_model import LibertyCell, Port


# ---------------------------------------------------------------------------
# Low-level helpers
# ---------------------------------------------------------------------------

def _extract_floats(text: str) -> list[float]:
    """Return all numbers found in *text* as floats."""
    return [float(m) for m in re.findall(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", text)]


def _representative(values: list[float], method: str) -> float:
    """Collapse a list of LUT values to a single scalar."""
    if not values:
        return 0.0
    if method == "max":
        return max(values)
    if method == "min":
        return min(values)
    return statistics.mean(values)


# ---------------------------------------------------------------------------
# Block extraction — brace-counting state machine
# ---------------------------------------------------------------------------

def _extract_blocks(text: str, keyword: str) -> list[str]:
    """Return content (including braces) of every block whose opening line
    matches ``keyword`` followed by optional ``(...)`` and ``{``.

    Example: ``_extract_blocks(lib, "timing")`` finds all ``timing () { ... }``
    blocks at any nesting level within *text*.
    """
    pattern = re.compile(
        r"\b" + re.escape(keyword) + r"\s*(?:\([^)]*\))?\s*\{",
        re.DOTALL,
    )
    results: list[str] = []
    for m in pattern.finditer(text):
        start = m.start()
        brace_pos = text.index("{", m.start())
        depth = 0
        i = brace_pos
        while i < len(text):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    results.append(text[start: i + 1])
                    break
            i += 1
    return results


def _get_attr(block: str, attr: str) -> Optional[str]:
    """Return the value of a simple ``attr : value;`` attribute, or None."""
    m = re.search(
        r"\b" + re.escape(attr) + r"\s*:\s*([^;]+);", block, re.DOTALL
    )
    return m.group(1).strip().strip('"') if m else None


def _get_values(block: str, table_keyword: str) -> list[float]:
    """Extract all floats from a ``table_keyword (...) { values (...); }`` table."""
    nums: list[float] = []
    for b in _extract_blocks(block, table_keyword):
        m = re.search(r"\bvalues\s*\(([^)]+)\)", b, re.DOTALL)
        if m:
            nums.extend(_extract_floats(m.group(1)))
    return nums


# ---------------------------------------------------------------------------
# Per-pin timing extraction
# ---------------------------------------------------------------------------

def _extract_timing(block: str, pin_name: str,
                    setup: dict[str, float],
                    hold: dict[str, float],
                    tpd: dict[str, tuple[float, float, float, float]],
                    representative: str) -> None:
    """Scan all ``timing ()`` sub-blocks inside *block* and populate the dicts."""
    for t_block in _extract_blocks(block, "timing"):
        tt = _get_attr(t_block, "timing_type")
        if tt == "rising_edge":
            cr  = _get_values(t_block, "cell_rise")
            cf  = _get_values(t_block, "cell_fall")
            rtr = _get_values(t_block, "rise_transition")
            ftr = _get_values(t_block, "fall_transition")
            tpd[pin_name] = (
                _representative(cr,  representative),
                _representative(cf,  representative),
                _representative(rtr, representative),
                _representative(ftr, representative),
            )
        elif tt == "setup_rising":
            vals = (_get_values(t_block, "rise_constraint") +
                    _get_values(t_block, "fall_constraint"))
            if vals:
                setup[pin_name] = _representative(vals, representative)
        elif tt == "hold_rising":
            vals = (_get_values(t_block, "rise_constraint") +
                    _get_values(t_block, "fall_constraint"))
            if vals:
                hold[pin_name] = _representative(vals, representative)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

_PIN_RE = re.compile(r"\bpin\s*\(([^)]+)\)")
_BUS_RE = re.compile(r"\bbus\s*\(([^)]+)\)")
_PG_RE  = re.compile(r"\bpg_pin\s*\(([^)]+)\)")


def parse_cell(lib_path: str, representative: str = "max") -> LibertyCell:
    """Parse a Liberty ``.lib`` file and return a :class:`LibertyCell`.

    Parameters
    ----------
    lib_path:
        Path to the ``.lib`` file.
    representative:
        Strategy for collapsing a 2-D LUT to a scalar timing value:
        ``"max"`` (worst-case), ``"min"`` (best-case), or ``"mean"``.

    Raises
    ------
    ValueError
        If the file contains no ``cell (...)`` block.
    """
    text = open(lib_path, encoding="utf-8").read()

    # ── 1. Bus-type widths: type_name → bit_width ─────────────────────────
    type_widths: dict[str, int] = {}
    for type_block in _extract_blocks(text, "type"):
        m = re.search(r"\btype\s*\(([^)]+)\)", type_block)
        if not m:
            continue
        bw = _get_attr(type_block, "bit_width")
        if bw:
            try:
                type_widths[m.group(1).strip()] = int(bw)
            except ValueError:
                pass

    # ── 2. Find the cell block ─────────────────────────────────────────────
    cell_blocks = _extract_blocks(text, "cell")
    if not cell_blocks:
        raise ValueError(f"No cell(...) block found in {lib_path!r}")
    cell_block = cell_blocks[0]
    cm = re.search(r"\bcell\s*\(([^)]+)\)", cell_block)
    cell_name = cm.group(1).strip() if cm else "unknown"

    ports: list[Port] = []
    setup: dict[str, float] = {}
    hold:  dict[str, float] = {}
    tpd:   dict[str, tuple[float, float, float, float]] = {}
    clock_pin = "CLK"
    min_pw: Optional[float] = None

    # ── 3. Power ports (pg_pin) ────────────────────────────────────────────
    for pg_block in _extract_blocks(cell_block, "pg_pin"):
        m = _PG_RE.search(pg_block)
        if not m:
            continue
        ports.append(Port(name=m.group(1).strip(), direction="inout",
                          width=1, is_power=True))

    # ── 4. Scalar pins ─────────────────────────────────────────────────────
    for pin_block in _extract_blocks(cell_block, "pin"):
        m = _PIN_RE.search(pin_block)
        if not m:
            continue
        pin_name = m.group(1).strip()
        # Skip bus-member pins like "Q[3:0]" (nested inside bus blocks)
        if "[" in pin_name or "]" in pin_name:
            continue

        direction = _get_attr(pin_block, "direction") or "input"
        is_clock  = _get_attr(pin_block, "clock") in ("true", "1")
        if is_clock:
            clock_pin = pin_name

        ports.append(Port(name=pin_name, direction=direction,
                          width=1, is_clock=is_clock))
        _extract_timing(pin_block, pin_name, setup, hold, tpd, representative)

        # Min pulse width on the clock pin
        if is_clock:
            for t_block in _extract_blocks(pin_block, "timing"):
                if _get_attr(t_block, "timing_type") == "min_pulse_width":
                    vals = (_get_values(t_block, "rise_constraint") +
                            _get_values(t_block, "fall_constraint"))
                    if vals:
                        min_pw = _representative(vals, representative)
                    break

    # ── 5. Bus pins ────────────────────────────────────────────────────────
    for bus_block in _extract_blocks(cell_block, "bus"):
        m = _BUS_RE.search(bus_block)
        if not m:
            continue
        bus_name  = m.group(1).strip()
        direction = _get_attr(bus_block, "direction") or "input"
        bus_type  = _get_attr(bus_block, "bus_type") or ""
        width     = type_widths.get(bus_type, 1)

        ports.append(Port(name=bus_name, direction=direction, width=width))
        # Timing lives on nested pin (e.g. pin (Q[3:0])) — still reachable
        # from bus_block via _extract_blocks(bus_block, "timing")
        _extract_timing(bus_block, bus_name, setup, hold, tpd, representative)

    return LibertyCell(
        name=cell_name,
        ports=ports,
        clock_pin=clock_pin,
        tpd=tpd,
        setup=setup,
        hold=hold,
        min_pulse_width=min_pw,
    )
