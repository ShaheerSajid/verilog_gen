"""spice_parser — extract port ordering from a SPICE netlist subcircuit.

Provides a single helper that reads a ``.sp`` / ``.spi`` / ``.spice`` file
and returns the port list declared on the ``.subckt`` line for a given
subcircuit name.  Line continuations (``+`` at column 1) are handled
transparently.

Usage::

    from verilog_gen.spice_parser import parse_subckt_ports

    ports = parse_subckt_ports("out/SRAM_32x4_CM4/netlist/SRAM_32x4_CM4.sp",
                               "SRAM_32x4_CM4")
    # → ["CLK", "CS", "WRITE", "addr4", ..., "Q0", ..., "VDD", "VSS"]
"""
from __future__ import annotations

import re


def parse_subckt_ports(sp_path: str, cell_name: str) -> list[str]:
    """Return the port names declared on the ``.subckt`` line in *sp_path*.

    Parameters
    ----------
    sp_path:
        Path to the SPICE netlist file.
    cell_name:
        Subcircuit name to search for (case-insensitive).

    Returns
    -------
    list[str]
        Port names in declaration order, excluding the subcircuit name itself.
        Returns an empty list if the subcircuit is not found.
    """
    with open(sp_path, encoding="utf-8", errors="replace") as fh:
        raw_lines = fh.readlines()

    # Join continuation lines (lines starting with '+')
    joined: list[str] = []
    for line in raw_lines:
        stripped = line.rstrip("\n")
        if stripped.startswith("+") and joined:
            joined[-1] = joined[-1] + " " + stripped[1:]
        else:
            joined.append(stripped)

    # Find the .subckt line for our cell (case-insensitive)
    name_lower = cell_name.lower()
    for line in joined:
        tokens = line.split()
        if not tokens:
            continue
        if tokens[0].lower() != ".subckt":
            continue
        if len(tokens) < 2:
            continue
        if tokens[1].lower() != name_lower:
            continue
        # tokens[0] = ".subckt", tokens[1] = cell_name, tokens[2:] = ports
        return tokens[2:]

    return []
