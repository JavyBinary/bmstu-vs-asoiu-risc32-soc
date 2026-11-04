#!/usr/bin/env python3
"""
Unit tests and cross-verification for sw/asm.py.
Part of Coursework IU5 BMSTU (Chobotov L.K., Variant 20).
"""

import os
import sys
import unittest

# Ensure we can import asm from sw
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
import asm

class TestAssembler(unittest.TestCase):
    def test_nop_and_halt(self):
        src = """
        NOP
        HALT
        """
        words = asm.assemble(src)
        self.assertEqual(words[0], 0x00000000)
        self.assertEqual(words[1], 0xFC000000)

    def test_rtype_instructions(self):
        # ADD R1, R2, R3 -> op=1, rd=1, rs1=2, rs2=3
        # (1 << 26) | (1 << 22) | (2 << 18) | (3 << 14) = 0x0448C000
        src = """
        ADD R1, R2, R3
        SUB R4, R5, R6
        AND R7, R8, R9
        OR  R10, R11, R12
        XOR R13, R14, R15
        SHL R1, R2, R3
        SHR R4, R5, R6
        CMP R1, R2
        """
        words = asm.assemble(src)
        self.assertEqual(words[0], (0x01 << 26) | (1 << 22) | (2 << 18) | (3 << 14))
        self.assertEqual(words[1], (0x02 << 26) | (4 << 22) | (5 << 18) | (6 << 14))
        self.assertEqual(words[2], (0x03 << 26) | (7 << 22) | (8 << 18) | (9 << 14))
        self.assertEqual(words[3], (0x04 << 26) | (10 << 22) | (11 << 18) | (12 << 14))
        self.assertEqual(words[4], (0x05 << 26) | (13 << 22) | (14 << 18) | (15 << 14))
        self.assertEqual(words[5], (0x06 << 26) | (1 << 22) | (2 << 18) | (3 << 14))
        self.assertEqual(words[6], (0x07 << 26) | (4 << 22) | (5 << 18) | (6 << 14))
        # CMP R1, R2 -> op=8, rd=0, rs1=1, rs2=2
        self.assertEqual(words[7], (0x08 << 26) | (0 << 22) | (1 << 18) | (2 << 14))

    def test_itype_instructions(self):
        # ADDI R1, R0, 16
        # LW R2, 0(R1)
        # SW R2, [R1, 4]
        # ADDI R3, R3, -1
        src = """
        ADDI R1, R0, 16
        LW   R2, 0(R1)
        SW   R2, [R1, 4]
        ADDI R3, R3, -1
        """
        words = asm.assemble(src)
        self.assertEqual(words[0], (0x09 << 26) | (1 << 22) | (0 << 18) | (16 & 0x3FFFF))
        self.assertEqual(words[1], (0x0A << 26) | (2 << 22) | (1 << 18) | 0)
        self.assertEqual(words[2], (0x0B << 26) | (2 << 22) | (1 << 18) | 4)
        self.assertEqual(words[3], (0x09 << 26) | (3 << 22) | (3 << 18) | ((-1) & 0x3FFFF))

    def test_custom_instruction(self):
        # RAND_LANE R5 -> op=0x12, rd=5
        src = "RAND_LANE R5"
        words = asm.assemble(src)
        self.assertEqual(words[0], (0x12 << 26) | (5 << 22))

    def test_branch_and_jumps(self):
        src = """
        start:
            BEQ target
            BNE target
            BLT target
            BGE target
            JMP start
        target:
            JAL LR, start
        """
        words = asm.assemble(src)
        # target is at 5.
        # BEQ at 0: offset = 5 - (0 + 1) = 4
        self.assertEqual(words[0], (0x0C << 26) | 4)
        # BNE at 1: offset = 5 - (1 + 1) = 3
        self.assertEqual(words[1], (0x0D << 26) | 3)
        # BLT at 2: offset = 5 - (2 + 1) = 2
        self.assertEqual(words[2], (0x0E << 26) | 2)
        # BGE at 3: offset = 5 - (3 + 1) = 1
        self.assertEqual(words[3], (0x0F << 26) | 1)
        # JMP at 4: start is at 0. offset = 0 - (4 + 1) = -5
        self.assertEqual(words[4], (0x10 << 26) | ((-5) & 0x3FFFF))
        # JAL LR, start at 5: offset = 0 - (5 + 1) = -6, rd = 15
        self.assertEqual(words[5], (0x11 << 26) | (15 << 22) | ((-6) & 0x3FFFF))

    def test_cross_validation_task3(self):
        ref_asm_path = os.path.join(os.path.dirname(__file__), "task3_ref.asm")
        golden_hex_path = os.path.join(os.path.dirname(__file__), "..", "task3_merge.hex")

        with open(ref_asm_path, "r", encoding="utf-8") as f:
            asm_src = f.read()
        compiled_words = asm.assemble(asm_src)

        with open(golden_hex_path, "r", encoding="utf-8") as f:
            golden_hex_lines = [line.strip() for line in f if line.strip()]

        self.assertEqual(len(compiled_words), len(golden_hex_lines),
                         "Количество скомпилированных слов отличается от эталонного hex!")

        for addr, expected_hex in enumerate(golden_hex_lines):
            actual_val = compiled_words[addr]
            expected_val = int(expected_hex, 16)
            self.assertEqual(actual_val, expected_val,
                             f"Несовпадение по адресу 0x{addr:02X}: собрано 0x{actual_val:08X}, ожидалось 0x{expected_val:08X}")

    def test_syntax_errors(self):
        with self.assertRaises(ValueError):
            asm.assemble("ADD R1, R2")  # Missing operand
        with self.assertRaises(ValueError):
            asm.assemble("UNKNOWN_INSTR R1")  # Invalid mnemonic
        with self.assertRaises(ValueError):
            asm.assemble("ADDI R17, R0, 1")  # Invalid register R17

if __name__ == '__main__':
    res = unittest.main(exit=False)
    if res.result.wasSuccessful():
        print("[PASS] Assembler cross-verification passed: all 19 instructions match golden bit patterns!")
    else:
        sys.exit(1)
