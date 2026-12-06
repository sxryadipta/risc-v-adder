# RISC-V integration: PicoRV32 + 8-bit hybrid tiles

This experiment integrates the project's existing 8-bit hybrid configuration
**3B-3C-2B** into the ADD/SUB datapath of the 32-bit PicoRV32 core.

## Architecture

- One 8-bit tile is the existing generated `hyb_3B_3C_2B` design.
- Four tiles are cascaded to form a 32-bit adder. Carry-out from each byte
  feeds carry-in of the next byte.
- SUB uses two's complement: `A + (~B) + 1`.
- Only PicoRV32's ALU ADD/SUB result path is replaced. The processor's
  program-counter, address-generation, comparison, and shift logic are not
  changed.
- This is a 32-bit RV32I core using four instances of the project's 8-bit
  hybrid adder, not an 8-bit CPU.

The four-byte cascade is intentionally a low-risk integration baseline.
It is not claimed to be the optimal 32-bit hybrid partition.

## Files

- `picorv32_hybrid.v`: PicoRV32 core with its ALU ADD/SUB path connected to
  `riscv_hybrid_alu_adder`. Original PicoRV32 MIT license header is retained.
- `hybrid_32bit_3B_3C_2B.v`: generated 8-bit tile, 32-bit cascade, and
  ADD/SUB wrapper.
- `tb_hybrid_alu_adder.v`: directed and 2,000 pseudo-random arithmetic checks.
- `tb_picorv32_hybrid.v`: small RV32I program that executes ADD and SUB and
  checks the stored results.
- `scripts/build_riscv_hybrid.py`: regenerates the hybrid RTL from the
  repository's existing generator.
- `scripts/run_riscv_integration.sh`: runs both simulations.

## Run in Codespaces

From the repository root:

```bash
git switch ppa-analysis-isolated
git pull origin ppa-analysis-isolated
bash scripts/run_riscv_integration.sh
```

Expected successful messages:

```text
PASS: hybrid 32-bit ADD/SUB unit tests (directed + 2000 random cases).
PASS: PicoRV32 executes ADD and SUB using the hybrid adder; stored results are 12 and 2.
```

Requirements: Python 3 and Icarus Verilog (`iverilog` and `vvp`).

## Scope and reporting

This is functional processor integration. It does not, by itself, constitute
processor-level PPA measurement. For a fair processor comparison, synthesize
the unmodified PicoRV32 baseline and this hybrid version with identical Yosys,
Liberty, constraints, and top-level settings. Record the exact core parameters
used. Do not compare these 32-bit processor results directly with the earlier
8-bit standalone-adder PPA numbers.
