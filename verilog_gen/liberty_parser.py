"""Liberty .lib parser — extracts scalar timing values for Verilog specify blocks.

Parses the subset of Liberty produced by ``liberty_gen`` to populate a
:class:`TimingData` instance.  Uses a brace-counting state machine to extract
``timing ()`` sub-blocks, then regex to pull out timing types, parent pin/bus
names, and LUT value tables.

Only the following Liberty constructs are consumed:

* ``type (xxx) { bit_width : N; }``          — derive addr_bits / data_bits
* ``pin/bus (...) { timing () { ... } }``    — CLK-to-Q, setup, hold arcs
* ``pin (CLK) { ... min_pulse_width ... }``  — optional min pulse width
"""
from __future__ import annotations

import re
import statistics
from typing import Optional

from verilog_gen.timing_data import TimingData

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
    """Return the content (including outer braces) of every block whose
    opening line matches ``keyword`` followed by optional ``(...)`` and ``{``.

    Example: ``_extract_blocks(lib, "timing")`` finds all ``timing () { ... }``
    blocks at any nesting level.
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
                    results.append(text[start : i + 1])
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
    tb = _extract_blocks(block, table_keyword)
    nums: list[float] = []
    for b in tb:
        m = re.search(r"\bvalues\s*\(([^)]+)\)", b, re.DOTALL)
        if m:
            nums.extend(_extract_floats(m.group(1)))
    return nums


# ---------------------------------------------------------------------------
# Pin / bus name resolution
# ---------------------------------------------------------------------------

_PIN_RE  = re.compile(r"\bpin\s*\(([^)]+)\)")
_BUS_RE  = re.compile(r"\bbus\s*\(([^)]+)\)")

# Map Liberty pin/bus names → TimingData keys
_PIN_MAP = {
    "cs":    "CS",
    "write": "WRITE",
    "addr":  "addr",
    "din":   "din",
}


def _pin_key(name: str) -> Optional[str]:
    """Normalise a Liberty pin/bus name to a TimingData dict key, or None."""
    return _PIN_MAP.get(name.lower().strip())


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def parse_liberty(lib_path: str, representative: str = "max") -> TimingData:
    """Parse a Liberty ``.lib`` file produced by ``liberty_gen`` and return a
    :class:`TimingData` with scalar timing parameters.

    Parameters
    ----------
    lib_path:
        Path to the ``.lib`` file.
    representative:
        Strategy for collapsing a 2-D LUT to a scalar:
        ``"max"`` (worst-case), ``"min"`` (best-case), or ``"mean"`` (average).
    """
    text = open(lib_path, encoding="utf-8").read()

    # ── CLK-to-Q ──────────────────────────────────────────────────────────
    tpd_rise = tpd_fall = trise = tfall = 0.0

    for t_block in _extract_blocks(text, "timing"):
        tt = _get_attr(t_block, "timing_type")
        if tt != "rising_edge":
            continue
        rp = _get_attr(t_block, "related_pin")
        if rp and rp.lower() != "clk":
            continue
        cr = _get_values(t_block, "cell_rise")
        cf = _get_values(t_block, "cell_fall")
        rtr = _get_values(t_block, "rise_transition")
        ftr = _get_values(t_block, "fall_transition")
        if cr:
            tpd_rise = _representative(cr, representative)
        if cf:
            tpd_fall = _representative(cf, representative)
        if rtr:
            trise = _representative(rtr, representative)
        if ftr:
            tfall = _representative(ftr, representative)
        break   # only one CLK-to-Q arc expected

    # ── Setup / hold ──────────────────────────────────────────────────────
    # We need to know which pin each timing() block belongs to.
    # Strategy: find all pin(...) and bus(...) blocks that contain timing()
    # sub-blocks, then inspect each timing() for timing_type.

    setup: dict[str, float] = {}
    hold:  dict[str, float] = {}

    for container_kw in ("pin", "bus"):
        for container_block in _extract_blocks(text, container_kw):
            # Determine pin / bus name
            m = (_PIN_RE if container_kw == "pin" else _BUS_RE).search(container_block)
            if not m:
                continue
            key = _pin_key(m.group(1))
            if key is None:
                continue

            for t_block in _extract_blocks(container_block, "timing"):
                tt = _get_attr(t_block, "timing_type")
                if tt == "setup_rising":
                    vals = (_get_values(t_block, "rise_constraint") +
                            _get_values(t_block, "fall_constraint"))
                    if vals:
                        setup[key] = _representative(vals, representative)
                elif tt == "hold_rising":
                    vals = (_get_values(t_block, "rise_constraint") +
                            _get_values(t_block, "fall_constraint"))
                    if vals:
                        hold[key] = _representative(vals, representative)

    # ── Min pulse width ───────────────────────────────────────────────────
    min_pw: Optional[float] = None
    for container_block in _extract_blocks(text, "pin"):
        m = _PIN_RE.search(container_block)
        if not m or m.group(1).lower() != "clk":
            continue
        for t_block in _extract_blocks(container_block, "timing"):
            tt = _get_attr(t_block, "timing_type")
            if tt == "min_pulse_width":
                attr_val = _get_attr(t_block, "rise_constraint")
                if attr_val is None:
                    attr_val = _get_attr(t_block, "fall_constraint")
                if attr_val:
                    nums = _extract_floats(attr_val)
                    if nums:
                        min_pw = _representative(nums, representative)
                break
        break

    return TimingData(
        tpd_rise=tpd_rise,
        tpd_fall=tpd_fall,
        trise=trise,
        tfall=tfall,
        setup=setup,
        hold=hold,
        min_pulse_width=min_pw,
    )
