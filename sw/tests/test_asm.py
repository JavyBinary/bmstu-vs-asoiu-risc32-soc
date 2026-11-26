#!/usr/bin/env python3
"""
Модульные тесты и кросс-верификация кросс-ассемблера sw/asm.py.
Курсовая работа ВС АСОИУ, МГТУ им. Н.Э. Баумана (Чоботов Л.К., ИУ5-51Б, Вариант №20).
"""

import os
import sys
import unittest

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
        src = """
        ADD R1, R2, R3
        SUB R4, R5, R6
        AND R7, R8, R9
        OR  R10, R11, R12
        XOR R13, R14, R15
        SHL R1, R2, R3
        SHR R4, R5, R6
        CMP R1, R2
        COLLISION_CHK R3, R11, R12
        """
        words = asm.assemble(src)
        self.assertEqual(words[0], (0x01 << 26) | (1 << 22) | (2 << 18) | (3 << 14))
        self.assertEqual(words[1], (0x02 << 26) | (4 << 22) | (5 << 18) | (6 << 14))
        self.assertEqual(words[2], (0x03 << 26) | (7 << 22) | (8 << 18) | (9 << 14))
        self.assertEqual(words[3], (0x04 << 26) | (10 << 22) | (11 << 18) | (12 << 14))
        self.assertEqual(words[4], (0x05 << 26) | (13 << 22) | (14 << 18) | (15 << 14))
        self.assertEqual(words[5], (0x06 << 26) | (1 << 22) | (2 << 18) | (3 << 14))
        self.assertEqual(words[6], (0x07 << 26) | (4 << 22) | (5 << 18) | (6 << 14))
        self.assertEqual(words[7], (0x08 << 26) | (0 << 22) | (1 << 18) | (2 << 14))
        self.assertEqual(words[8], (0x14 << 26) | (3 << 22) | (11 << 18) | (12 << 14))

    def test_itype_and_binary_literals(self):
        src = """
        ADDI R1, R0, 0b10000
        LW   R2, 0(R1)
        SW   R2, [R1, 4]
        ADDI R3, R3, -1
        """
        words = asm.assemble(src)
        self.assertEqual(words[0], (0x09 << 26) | (1 << 22) | (0 << 18) | 16)
        self.assertEqual(words[1], (0x0A << 26) | (2 << 22) | (1 << 18) | 0)
        self.assertEqual(words[2], (0x0B << 26) | (2 << 22) | (1 << 18) | 4)
        self.assertEqual(words[3], (0x09 << 26) | (3 << 22) | (3 << 18) | ((-1) & 0x3FFFF))

    def test_custom_and_jr_instructions(self):
        src = """
        RAND_LANE R5
        JR R15
        RET
        LDI R4, 0b1010
        """
        words = asm.assemble(src)
        self.assertEqual(words[0], (0x12 << 26) | (5 << 22))
        self.assertEqual(words[1], (0x13 << 26) | (15 << 18))
        self.assertEqual(words[2], (0x13 << 26) | (15 << 18))
        self.assertEqual(words[3], (0x09 << 26) | (4 << 22) | (0 << 18) | 10)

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
        self.assertEqual(words[0], (0x0C << 26) | 4)
        self.assertEqual(words[1], (0x0D << 26) | 3)
        self.assertEqual(words[2], (0x0E << 26) | 2)
        self.assertEqual(words[3], (0x0F << 26) | 1)
        self.assertEqual(words[4], (0x10 << 26) | ((-5) & 0x3FFFF))
        self.assertEqual(words[5], (0x11 << 26) | (15 << 22) | ((-6) & 0x3FFFF))

    def test_macros_and_equ_expressions(self):
        src = """
        .equ MMIO_BASE, 0x1000
        .equ DELTA, 'a' - 'A'

        .macro INC_MEM base, offset, tmp
            LW \\tmp, \\offset(\\base)
            ADDI \\tmp, \\tmp, 1
            SW \\tmp, \\offset(\\base)
        .endm

        .macro SPIN_UNTIL_NZ reg, mask, tmp
        loop_\\@:
            LW \\tmp, MMIO_BASE + 3(R0)
            AND \\reg, \\tmp, \\mask
            BEQ loop_\\@
        .endm

        LDI R1, DELTA
        INC_MEM R0, 0x50, R2
        SPIN_UNTIL_NZ R3, R1, R4
        SPIN_UNTIL_NZ R5, R1, R4
        """
        words, syms, macros, listing = asm.assemble_with_meta(src)
        self.assertIn("INC_MEM", macros)
        self.assertIn("SPIN_UNTIL_NZ", macros)
        self.assertEqual(words[0], (0x09 << 26) | (1 << 22) | 32)
        # Два вызова SPIN_UNTIL_NZ должны сгенерировать разные уникальные локальные метки
        self.assertIn("loop___m2", syms)
        self.assertIn("loop___m3", syms)
        self.assertEqual(len(listing), 10)

    def test_cross_validation_task3(self):
        ref_asm_path = os.path.join(os.path.dirname(__file__), "task3_ref.asm")
        golden_hex_path = os.path.join(os.path.dirname(__file__), "..", "task3_merge.hex")

        with open(ref_asm_path, "r", encoding="utf-8") as f:
            asm_src = f.read()
        compiled_words = asm.assemble(asm_src)

        with open(golden_hex_path, "r", encoding="utf-8") as f:
            golden_hex_lines = [line.strip() for line in f if line.strip()]

        self.assertEqual(
            len(compiled_words),
            len(golden_hex_lines),
            "Количество скомпилированных слов отличается от эталонного hex!",
        )

        for addr, expected_hex in enumerate(golden_hex_lines):
            actual_val = compiled_words[addr]
            expected_val = int(expected_hex, 16)
            self.assertEqual(
                actual_val,
                expected_val,
                f"Несовпадение по адресу 0x{addr:02X}: собрано 0x{actual_val:08X}, ожидалось 0x{expected_val:08X}",
            )

    def test_syntax_and_bounds_errors(self):
        with self.assertRaises(ValueError):
            asm.assemble("ADD R1, R2")
        with self.assertRaises(ValueError):
            asm.assemble("UNKNOWN_INSTR R1")
        with self.assertRaises(ValueError):
            asm.assemble("ADDI R17, R0, 1")
        with self.assertRaises(ValueError):
            asm.assemble("ADDI R1, R0, 200000")
        with self.assertRaises(ValueError):
            asm.assemble(".macro M a\nNOP")
        with self.assertRaises(ValueError):
            asm.assemble(".macro M a\nNOP\n.endm\nM 1, 2")


if __name__ == '__main__':
    res = unittest.main(exit=False)
    if res.result.wasSuccessful():
        print("[PASS] Assembler cross-verification passed: all 22 instructions and macros verified!")
    else:
        sys.exit(1)
