"""Generic Verilog behavioral model generator.

Generates a simulatable / synthesisable Verilog module from a
:class:`~verilog_gen.cell_model.LibertyCell` description.

When *timing* data is present on the cell (``cell.tpd``, ``cell.setup``,
``cell.hold``), a ``specify`` block is embedded and guarded by an
``ifdef FUNCTIONAL`` preprocessor directive so that functional simulations
(compiled with ``+define+FUNCTIONAL``) skip it automatically.

The caller supplies the functional behaviour as an arbitrary Verilog string
(*behavioral_body*).  ``verilog_gen`` itself does not hard-code any
cell-specific logic — it only handles port declarations and the specify block.

Example (SRAM functional model)::

    from verilog_gen import Port, LibertyCell, generate_verilog

    ports = [
        Port("CLK",   "input",  1, is_clock=True),
        Port("CS",    "input",  1),
        Port("WRITE", "input",  1),
        Port("addr",  "input",  5),
        Port("din",   "input",  4),
        Port("Q",     "output", 4, is_reg=True),
    ]
    cell = LibertyCell("SRAM_32x4_CM4", ports)
    body = '''
      reg [3:0] mem [0:31];
      always @(posedge CLK) begin
        if (CS) begin
          if (WRITE) mem[addr] <= din;
          else       Q         <= mem[addr];
        end
      end'''
    verilog_text = generate_verilog(cell, behavioral_body=body)
"""
from __future__ import annotations

from verilog_gen.cell_model import LibertyCell, Port
from verilog_gen.config import VerilogConfig


def _fmt(v: float) -> str:
    """Format a timing value to 4 significant figures."""
    return f"{v:.4g}"


# ---------------------------------------------------------------------------
# Port ordering
# ---------------------------------------------------------------------------

def _ordered_ports(cell: LibertyCell,
                   port_order: list[str] | None) -> list[Port]:
    """Return non-power ports in the requested order.

    If *port_order* is given, ports are emitted in that sequence (ports not
    found in the cell are silently skipped; ports in the cell but not in
    *port_order* are appended at the end in cell-definition order).

    If *port_order* is None: clock ports first, then other inputs, then outputs.
    """
    non_power = [p for p in cell.ports if not p.is_power]

    if port_order is not None:
        by_name = {p.name: p for p in non_power}
        ordered  = [by_name[n] for n in port_order if n in by_name]
        ordered += [p for p in non_power if p not in ordered]
        return ordered

    clocks  = [p for p in non_power if p.is_clock]
    inputs  = [p for p in non_power if not p.is_clock and p.direction == "input"]
    outputs = [p for p in non_power if p.direction == "output"]
    other   = [p for p in non_power if p not in clocks + inputs + outputs]
    return clocks + inputs + outputs + other


# ---------------------------------------------------------------------------
# Port declaration formatting
# ---------------------------------------------------------------------------

def _port_decl(port: Port, is_last: bool) -> str:
    """Return one port declaration line (without leading indentation)."""
    if port.direction == "output" and port.is_reg:
        kw = "output reg"
    else:
        kw = port.direction          # "input" / "output" / "inout"

    width_str = f"[{port.width - 1}:0] " if port.width > 1 else ""
    # Align: keyword padded to 10, width_str padded to 8
    decl = f"    {kw:<10} {width_str:<8}{port.name}"
    return decl + ("" if is_last else ",")


# ---------------------------------------------------------------------------
# Specify block generation
# ---------------------------------------------------------------------------

def _specify_block(cell: LibertyCell,
                   ordered: list[Port],
                   cfg: VerilogConfig) -> list[str]:
    """Return lines for the ifdef-guarded specify block.

    Returns an empty list when the cell carries no timing data.
    """
    has_timing = bool(cell.tpd or cell.setup or cell.hold
                      or cell.min_pulse_width is not None)
    if not has_timing:
        return []

    fd = cfg.functional_define
    lines: list[str] = []
    a = lines.append

    a(f"`ifdef {fd}")
    a(f"`else")
    a(f"  specify")
    a("")

    # ── Propagation delays (one block per output port) ─────────────────────
    if cell.tpd:
        a(f"    // CLK-to-Q propagation delays (ns)")
        for pname, (rise, fall, tr, tf) in cell.tpd.items():
            pu = pname.upper()
            a(f"    specparam tCQ_{pu}_rise = {_fmt(rise)};  "
              f"specparam tCQ_{pu}_fall = {_fmt(fall)};")
            a(f"    specparam tTR_{pu}      = {_fmt(tr)};    "
              f"specparam tTF_{pu}      = {_fmt(tf)};")
        a("")

    # ── Min pulse width ────────────────────────────────────────────────────
    if cell.min_pulse_width is not None:
        a(f"    // Minimum {cell.clock_pin} high-pulse width (ns)")
        a(f"    specparam tMPW = {_fmt(cell.min_pulse_width)};")
        a(f"    $width(posedge {cell.clock_pin}, tMPW);")
        a("")

    # ── Setup / hold specparams ────────────────────────────────────────────
    all_sh_pins = sorted(set(list(cell.setup.keys()) + list(cell.hold.keys())))
    if all_sh_pins:
        a(f"    // Setup / hold times (ns)")
        for pname in all_sh_pins:
            su = cell.setup.get(pname, 0.0)
            hd = cell.hold.get(pname, 0.0)
            pu = pname.upper()
            a(f"    specparam tSETUP_{pu:<6} = {_fmt(su)};  "
              f"specparam tHOLD_{pu:<6} = {_fmt(hd)};")
        a("")

    # ── CLK-to-Q timing arcs ───────────────────────────────────────────────
    if cell.tpd:
        a(f"    // CLK-to-Q timing arcs")
        for pname in cell.tpd:
            pu = pname.upper()
            a(f"    (posedge {cell.clock_pin} *> {pname}) = "
              f"(tCQ_{pu}_rise, tCQ_{pu}_fall);")
        a("")

    # ── Setup / hold checks ────────────────────────────────────────────────
    if all_sh_pins:
        a(f"    // Setup / hold checks")
        # Build a port-name → Port map for width lookup
        port_map = {p.name: p for p in ordered}
        for pname in all_sh_pins:
            pu = pname.upper()
            port = port_map.get(pname)
            width = port.width if port else 1
            if width > 1:
                for i in range(width):
                    a(f"    $setuphold(posedge {cell.clock_pin}, "
                      f"{pname}[{i}], tSETUP_{pu}, tHOLD_{pu});")
            else:
                a(f"    $setuphold(posedge {cell.clock_pin}, "
                  f"{pname}, tSETUP_{pu}, tHOLD_{pu});")
        a("")

    a(f"  endspecify")
    a(f"`endif  // {fd}")
    a("")
    return lines


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_verilog(
    cell: LibertyCell,
    behavioral_body: str | None = None,
    port_order: list[str] | None = None,
    cfg: VerilogConfig | None = None,
) -> str:
    """Generate a Verilog behavioral model string for *cell*.

    Parameters
    ----------
    cell:
        Cell description with ports and optional timing data.
    behavioral_body:
        Verilog statements to insert between the port declarations and the
        ``specify`` block (or ``endmodule``).  Indentation is preserved as
        given.  If ``None``, a comment stub is emitted.
    port_order:
        Optional list of port names controlling module port declaration order.
        Power ports (``is_power=True``) are always excluded from the module
        regardless.  Ports not mentioned in *port_order* are appended in
        cell-definition order.
    cfg:
        Generator configuration.  Defaults to :class:`VerilogConfig`.
    """
    if cfg is None:
        cfg = VerilogConfig()

    ordered = _ordered_ports(cell, port_order)

    lines: list[str] = []
    a = lines.append

    # ── Header ──────────────────────────────────────────────────────────────
    a("// Auto-generated by verilog_gen \u2014 DO NOT EDIT")
    a(f"// {cell.name}")
    a(f"`timescale {cfg.timescale}")
    a("")

    # ── Module declaration ───────────────────────────────────────────────────
    a(f"module {cell.name} (")
    for i, port in enumerate(ordered):
        a(_port_decl(port, is_last=(i == len(ordered) - 1)))
    a(");")
    a("")

    # ── Behavioral body ──────────────────────────────────────────────────────
    if behavioral_body is not None:
        # Ensure body ends without a trailing blank line before endmodule
        body = behavioral_body.rstrip("\n")
        a(body)
    else:
        a("  // TODO: insert behavioral model here")
    a("")

    # ── Specify block ────────────────────────────────────────────────────────
    lines.extend(_specify_block(cell, ordered, cfg))

    # ── End of module ────────────────────────────────────────────────────────
    a(f"endmodule  // {cell.name}")
    a("")

    return "\n".join(lines)
