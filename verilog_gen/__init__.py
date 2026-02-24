"""verilog_gen — Verilog behavioral model generator for SRAM macros.

Public API::

    from verilog_gen import generate_verilog, parse_liberty
    from verilog_gen import VerilogConfig, TimingData

Minimal usage (functional model only)::

    text = generate_verilog("SRAM_32x4_CM4", num_words=32,
                             addr_bits=5, data_bits=4)

With Liberty timing data::

    timing = parse_liberty("out/SRAM_32x4_CM4/lib/SRAM_32x4_CM4_027C_1p80V.lib")
    text = generate_verilog("SRAM_32x4_CM4", num_words=32,
                             addr_bits=5, data_bits=4, timing=timing)
"""
from verilog_gen.config import VerilogConfig
from verilog_gen.timing_data import TimingData
from verilog_gen.liberty_parser import parse_liberty
from verilog_gen.generator import generate_verilog

__all__ = ["VerilogConfig", "TimingData", "parse_liberty", "generate_verilog"]
