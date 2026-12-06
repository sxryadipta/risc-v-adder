#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

command -v python3 >/dev/null || { echo "ERROR: python3 is required"; exit 1; }
command -v iverilog >/dev/null || { echo "ERROR: iverilog is required"; exit 1; }
command -v vvp >/dev/null || { echo "ERROR: vvp is required"; exit 1; }

python3 scripts/build_riscv_hybrid.py
python3 scripts/build_riscv_pure8c.py
mkdir -p build/riscv_integration

iverilog -g2012 -s tb_hybrid_alu_adder \
  -o build/riscv_integration/tb_hybrid_alu_adder.vvp \
  riscv_integration/hybrid_32bit_3B_3C_2B.v \
  riscv_integration/tb_hybrid_alu_adder.v
vvp build/riscv_integration/tb_hybrid_alu_adder.vvp

iverilog -g2012 -s tb_picorv32_hybrid \
  -o build/riscv_integration/tb_picorv32_hybrid.vvp \
  riscv_integration/picorv32_hybrid.v \
  riscv_integration/hybrid_32bit_3B_3C_2B.v \
  riscv_integration/tb_picorv32_hybrid.v
vvp build/riscv_integration/tb_picorv32_hybrid.vvp

iverilog -g2012 -s tb_picorv32_pure8c \
  -o build/riscv_integration/tb_picorv32_pure8c.vvp \
  riscv_integration/picorv32_pure8c.v \
  riscv_integration/pure8c_32bit.v \
  riscv_integration/tb_picorv32_pure8c.v
vvp build/riscv_integration/tb_picorv32_pure8c.vvp
