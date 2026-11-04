#!/usr/bin/env python3
"""
Двухпроходный кросс-ассемблер для 32-разрядного RISC-процессора (Вариант №20)
Вычислительные средства АСОИУ, МГТУ им. Н.Э. Баумана.
"""

import sys
import re
import argparse

# Опкоды инструкций (6 бит)
OPCODES = {
    'NOP':       0x00,
    'ADD':       0x01,
    'SUB':       0x02,
    'AND':       0x03,
    'OR':        0x04,
    'XOR':       0x05,
    'SHL':       0x06,
    'SHR':       0x07,
    'CMP':       0x08,
    'ADDI':      0x09,
    'LW':        0x0A,
    'SW':        0x0B,
    'BEQ':       0x0C,
    'BNE':       0x0D,
    'BLT':       0x0E,
    'BGE':       0x0F,
    'JMP':       0x10,
    'JAL':       0x11,
    'RAND_LANE': 0x12,
    'HALT':      0x3F,
}

def parse_reg(reg_str):
    """Парсит имя регистра R0..R15."""
    s = reg_str.strip().upper()
    if s == 'RA' or s == 'LR':
        return 15
    m = re.match(r'^R(\d+)$', s)
    if not m:
        raise ValueError(f"Недопустимое имя регистра: '{reg_str}' (ожидается R0..R15)")
    idx = int(m.group(1))
    if idx < 0 or idx > 15:
        raise ValueError(f"Номер регистра вне диапазона 0..15: '{reg_str}'")
    return idx

def parse_imm(imm_str):
    """Парсит числовые константы (10, 0x10, -5, 'a')."""
    s = imm_str.strip()
    if s.startswith("'") and s.endswith("'") and len(s) == 3:
        return ord(s[1])
    if s.startswith(('0x', '0X')):
        return int(s, 16)
    if s.startswith(('0b', '0B')):
        return int(s, 2)
    return int(s, 10)

def parse_mem_operand(op_str):
    """
    Разбирает операнды памяти вида:
    'R1, 0' -> (base_reg, imm)
    '0(R1)' -> (base_reg, imm)
    '[R1, 0]' -> (base_reg, imm)
    """
    s = op_str.strip()
    # Формат offset(reg)
    m = re.match(r'^([+-]?\w+)\s*\(\s*([rR]\d+|[rR][aA]|[lL][rR])\s*\)$', s)
    if m:
        imm = parse_imm(m.group(1))
        reg = parse_reg(m.group(2))
        return reg, imm
    # Формат [reg, offset] или [reg]
    m = re.match(r'^\[\s*([rR]\d+|[rR][aA]|[lL][rR])\s*(?:,\s*([+-]?\w+))?\s*\]$', s)
    if m:
        reg = parse_reg(m.group(1))
        imm = parse_imm(m.group(2)) if m.group(2) else 0
        return reg, imm
    # Обычный формат reg, imm
    parts = [p.strip() for p in s.split(',')]
    if len(parts) == 2:
        return parse_reg(parts[0]), parse_imm(parts[1])
    elif len(parts) == 1:
        return parse_reg(parts[0]), 0
    raise ValueError(f"Недопустимый формат операнда памяти: '{op_str}'")

def assemble(source_code):
    """Двухпроходная сборка исходного кода в список 32-битных машинных слов."""
    lines = source_code.splitlines()

    # Проход 1: Удаление комментариев, разбор меток и определение адресов
    clean_lines = []
    symbol_table = {}
    current_pc = 0

    for line_num, raw_line in enumerate(lines, 1):
        # Удаление комментариев (;) и (//)
        line = re.sub(r'(;|//).*$', '', raw_line).strip()
        if not line:
            continue

        # Обработка меток (label:)
        while True:
            m = re.match(r'^([a-zA-Z_]\w*)\s*:\s*(.*)$', line)
            if m:
                label = m.group(1)
                if label in symbol_table:
                    raise ValueError(f"Строка {line_num}: Повторное определение метки '{label}'")
                symbol_table[label] = current_pc
                line = m.group(2).strip()
            else:
                break

        if not line:
            continue

        # Директивы
        if line.startswith('.'):
            parts = line.split(maxsplit=1)
            directive = parts[0].lower()
            args = parts[1] if len(parts) > 1 else ''

            if directive == '.org':
                current_pc = parse_imm(args)
            elif directive == '.word':
                words = [parse_imm(w.strip()) for w in args.split(',')]
                for w in words:
                    clean_lines.append((current_pc, '.word', str(w), line_num))
                    current_pc += 1
            elif directive in ('.text', '.data'):
                pass
            else:
                raise ValueError(f"Строка {line_num}: Неизвестная директива '{directive}'")
            continue

        clean_lines.append((current_pc, line, line_num))
        current_pc += 1

    # Проход 2: Кодирование машинных инструкций
    output_words = {}

    for item in clean_lines:
        if len(item) == 4 and item[1] == '.word':
            pc, _, val_str, line_num = item
            output_words[pc] = parse_imm(val_str) & 0xFFFFFFFF
            continue

        pc, line, line_num = item

        parts = line.split(maxsplit=1)
        mnemonic = parts[0].upper()
        args_str = parts[1] if len(parts) > 1 else ''

        if mnemonic not in OPCODES:
            # Псевдоинструкции
            if mnemonic == 'MOV':
                # MOV rd, rs -> ADD rd, rs, R0
                rd_s, rs_s = [s.strip() for s in args_str.split(',')]
                mnemonic = 'ADD'
                args_str = f"{rd_s}, {rs_s}, R0"
            elif mnemonic == 'CLR':
                # CLR rd -> ADD rd, R0, R0
                rd_s = args_str.strip()
                mnemonic = 'ADD'
                args_str = f"{rd_s}, R0, R0"
            else:
                raise ValueError(f"Строка {line_num}: Неизвестная инструкция '{mnemonic}'")

        op = OPCODES[mnemonic]

        try:
            if mnemonic == 'NOP':
                word = 0x00000000

            elif mnemonic in ('ADD', 'SUB', 'AND', 'OR', 'XOR', 'SHL', 'SHR'):
                # Формат: rd, rs1, rs2
                tokens = [t.strip() for t in args_str.split(',')]
                if len(tokens) != 3:
                    raise ValueError(f"Ожидается 3 операнда: rd, rs1, rs2")
                rd = parse_reg(tokens[0])
                rs1 = parse_reg(tokens[1])
                rs2 = parse_reg(tokens[2])
                word = (op << 26) | (rd << 22) | (rs1 << 18) | (rs2 << 14)

            elif mnemonic == 'CMP':
                # Формат: rs1, rs2
                tokens = [t.strip() for t in args_str.split(',')]
                if len(tokens) != 2:
                    raise ValueError(f"Ожидается 2 операнда: rs1, rs2")
                rs1 = parse_reg(tokens[0])
                rs2 = parse_reg(tokens[1])
                word = (op << 26) | (0 << 22) | (rs1 << 18) | (rs2 << 14)

            elif mnemonic == 'ADDI':
                # Формат: rd, rs1, imm
                tokens = [t.strip() for t in args_str.split(',')]
                if len(tokens) != 3:
                    raise ValueError(f"Ожидается 3 операнда: rd, rs1, imm")
                rd = parse_reg(tokens[0])
                rs1 = parse_reg(tokens[1])
                imm = parse_imm(tokens[2])
                word = (op << 26) | (rd << 22) | (rs1 << 18) | (imm & 0x3FFFF)

            elif mnemonic == 'LW':
                # Формат: rd, rs1, imm  ИЛИ  rd, imm(rs1)
                tokens = [t.strip() for t in args_str.split(',', maxsplit=1)]
                rd = parse_reg(tokens[0])
                rs1, imm = parse_mem_operand(tokens[1])
                word = (op << 26) | (rd << 22) | (rs1 << 18) | (imm & 0x3FFFF)

            elif mnemonic == 'SW':
                # Формат: rs2, rs1, imm  ИЛИ  rs2, imm(rs1)
                tokens = [t.strip() for t in args_str.split(',', maxsplit=1)]
                rs2 = parse_reg(tokens[0])
                rs1, imm = parse_mem_operand(tokens[1])
                # В SW rs2 находится в битах [25:22], rs1 в битах [21:18]
                word = (op << 26) | (rs2 << 22) | (rs1 << 18) | (imm & 0x3FFFF)

            elif mnemonic in ('BEQ', 'BNE', 'BLT', 'BGE', 'JMP'):
                target_str = args_str.strip()
                if target_str in symbol_table:
                    target_pc = symbol_table[target_str]
                    offset = target_pc - (pc + 1)
                else:
                    offset = parse_imm(target_str)
                word = (op << 26) | (offset & 0x3FFFF)

            elif mnemonic == 'JAL':
                # Формат: rd, target  ИЛИ  target (rd=R15)
                tokens = [t.strip() for t in args_str.split(',')]
                if len(tokens) == 2:
                    rd = parse_reg(tokens[0])
                    target_str = tokens[1]
                elif len(tokens) == 1:
                    rd = 15 # default Link Register
                    target_str = tokens[0]
                else:
                    raise ValueError(f"Неверные аргументы для JAL")

                if target_str in symbol_table:
                    target_pc = symbol_table[target_str]
                    offset = target_pc - (pc + 1)
                else:
                    offset = parse_imm(target_str)
                word = (op << 26) | (rd << 22) | (offset & 0x3FFFF)

            elif mnemonic == 'RAND_LANE':
                rd = parse_reg(args_str.strip())
                word = (op << 26) | (rd << 22)

            elif mnemonic == 'HALT':
                word = (op << 26)

            else:
                raise ValueError(f"Не реализована инструкция '{mnemonic}'")

            output_words[pc] = word & 0xFFFFFFFF

        except Exception as e:
            raise ValueError(f"Ошибка в строке {line_num}: '{line}' -> {e}")

    return output_words

def main():
    parser = argparse.ArgumentParser(description="Кросс-ассемблер 32-битного RISC процессора")
    parser.add_argument("input", help="Входной .asm файл")
    parser.add_argument("-o", "--output", required=True, help="Выходной .hex файл для $readmemh")
    args = parser.parse_args()

    with open(args.input, "r", encoding="utf-8") as f:
        src = f.read()

    words_dict = assemble(src)

    if not words_dict:
        max_addr = 0
    else:
        max_addr = max(words_dict.keys())

    # Генерация непрерывного hex-файла от адреса 0 до max_addr
    with open(args.output, "w", encoding="utf-8") as f:
        for addr in range(max_addr + 1):
            w = words_dict.get(addr, 0)
            f.write(f"{w:08X}\n")

    print(f"Скомпилировано {len(words_dict)} слов (диапазон 0x000..0x{max_addr:03X}) в {args.output}")

if __name__ == "__main__":
    main()
