"""verilog_gen — generic Verilog behavioral model generator.

Generates a simulation-ready Verilog module from a Liberty cell description
and an optional behavioral body supplied by the caller.

Public API::

    from verilog_gen import Port, LibertyCell, VerilogConfig
    from verilog_gen import parse_cell, parse_subckt_ports, generate_verilog

Minimal usage (functional model, no timing)::

    ports = [
        Port("CLK",   "input",  1, is_clock=True),
        Port("CS",    "input",  1),
        Port("WRITE", "input",  1),
        Port("addr",  "input",  5),
        Port("din",   "input",  4),
        Port("Q",     "output", 4, is_reg=True),
    ]
    cell = LibertyCell("SRAM_32x4_CM4", ports)
    text = generate_verilog(cell, behavioral_body="  // ...")

With Liberty timing data::

    cell = parse_cell("out/SRAM_32x4_CM4/lib/SRAM_32x4_CM4_027C_1p80V.lib")
    for port in cell.ports:
        if port.direction == "output":
            port.is_reg = True
    text = generate_verilog(cell, behavioral_body="  // ...")

SPICE port ordering (optional)::

    port_order = parse_subckt_ports("out/.../netlist/SRAM_32x4_CM4.sp",
                                    "SRAM_32x4_CM4")
    text = generate_verilog(cell, behavioral_body="...", port_order=port_order)
"""
from verilog_gen.cell_model import Port, LibertyCell
from verilog_gen.config import VerilogConfig
from verilog_gen.liberty_parser import parse_cell
from verilog_gen.spice_parser import parse_subckt_ports
from verilog_gen.generator import generate_verilog

__all__ = [
    "Port",
    "LibertyCell",
    "VerilogConfig",
    "parse_cell",
    "parse_subckt_ports",
    "generate_verilog",
]
