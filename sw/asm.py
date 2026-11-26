#!/usr/bin/env python3
"""
Двухпроходный макроассемблер для 32-разрядного RISC-процессора (Вариант №20).
Вычислительные средства АСОИУ, МГТУ им. Н.Э. Баумана.
"""

import ast
import re
import argparse

# Таблица кодов операций (6 бит, 22 инструкции ISA)
OPCODES = {
    'NOP':           0x00,
    'ADD':           0x01,
    'SUB':           0x02,
    'AND':           0x03,
    'OR':            0x04,
    'XOR':           0x05,
    'SHL':           0x06,
    'SHR':           0x07,
    'CMP':           0x08,
    'ADDI':          0x09,
    'LW':            0x0A,
    'SW':            0x0B,
    'BEQ':           0x0C,
    'BNE':           0x0D,
    'BLT':           0x0E,
    'BGE':           0x0F,
    'JMP':           0x10,
    'JAL':           0x11,
    'RAND_LANE':     0x12,
    'JR':            0x13,
    'COLLISION_CHK': 0x14,
    'HALT':          0x3F,
}

IMM18_MIN = -(1 << 17)
IMM18_MAX = (1 << 17) - 1
MAX_MACRO_DEPTH = 16


def strip_comment(raw_line):
    """Удаляет комментарии (;) и (//), не затрагивая символьные литералы в кавычках."""
    in_char = False
    i = 0
    n = len(raw_line)
    while i < n:
        ch = raw_line[i]
        if ch == "'" and (i + 2 < n) and raw_line[i + 2] == "'":
            i += 3
            continue
        if ch == ';':
            return raw_line[:i].strip()
        if ch == '/' and i + 1 < n and raw_line[i + 1] == '/':
            return raw_line[:i].strip()
        i += 1
    return raw_line.strip()


def parse_reg(reg_str):
    """Разбирает имя регистра R0..R15 (поддерживаются псевдонимы RA/LR = R15)."""
    s = reg_str.strip().upper()
    if s in ('RA', 'LR'):
        return 15
    m = re.match(r'^R(\d+)$', s)
    if not m:
        raise ValueError(f"Недопустимое имя регистра: '{reg_str}' (ожидается R0..R15)")
    idx = int(m.group(1))
    if idx < 0 or idx > 15:
        raise ValueError(f"Номер регистра вне диапазона 0..15: '{reg_str}'")
    return idx


def _eval_ast_node(node):
    """Безопасно вычисляет целочисленное арифметическое выражение AST."""
    if isinstance(node, ast.Expression):
        return _eval_ast_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, int):
        return int(node.value)
    if isinstance(node, ast.UnaryOp):
        val = _eval_ast_node(node.operand)
        if isinstance(node.op, ast.UAdd):
            return +val
        if isinstance(node.op, ast.USub):
            return -val
        if isinstance(node.op, ast.Invert):
            return ~val
        raise ValueError("Недопустимая унарная операция в константе")
    if isinstance(node, ast.BinOp):
        left = _eval_ast_node(node.left)
        right = _eval_ast_node(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.FloorDiv):
            if right == 0:
                raise ValueError("Деление на ноль в константном выражении")
            return left // right
        if isinstance(node.op, ast.LShift):
            return left << right
        if isinstance(node.op, ast.RShift):
            return left >> right
        if isinstance(node.op, ast.BitAnd):
            return left & right
        if isinstance(node.op, ast.BitOr):
            return left | right
        if isinstance(node.op, ast.BitXor):
            return left ^ right
        raise ValueError("Недопустимая бинарная операция в константе")
    raise ValueError("Недопустимое константное выражение")


def parse_imm(imm_str, constants=None):
    """Разбирает константы (10, 0x10, 0b1010, 'a', .equ-имена и выражения)."""
    s = imm_str.strip()
    if not s:
        raise ValueError("Пустое значение константы")
    if s.startswith("'") and s.endswith("'") and len(s) == 3:
        return ord(s[1])
    if s.startswith(('0x', '0X')) and re.fullmatch(r'0[xX][0-9a-fA-F]+', s):
        return int(s, 16)
    if s.startswith(('0b', '0B')) and re.fullmatch(r'0[bB][01]+', s):
        return int(s, 2)
    if re.fullmatch(r'[+-]?\d+', s):
        return int(s, 10)

    # Подстановка символьных литералов 'x' в числовые коды ASCII
    expr = re.sub(r"'(.)'", lambda m: str(ord(m.group(1))), s)

    # Подстановка констант из таблицы .equ
    if constants:
        def _repl_const(m):
            name = m.group(0)
            if name in constants:
                return f"({constants[name]})"
            return name
        expr = re.sub(r'\b[a-zA-Z_]\w*\b', _repl_const, expr)

    try:
        tree = ast.parse(expr, mode='eval')
        return _eval_ast_node(tree)
    except Exception as exc:
        raise ValueError(f"Некорректное константное выражение '{imm_str}': {exc}")


def check_imm18(val, context="immediate"):
    """Проверяет попадание знакового значения в 18-битный диапазон."""
    if val < IMM18_MIN or val > IMM18_MAX:
        raise ValueError(
            f"Значение {context}={val} выходит за пределы 18-битного знакового диапазона "
            f"[{IMM18_MIN}..{IMM18_MAX}]"
        )
    return val & 0x3FFFF


def parse_mem_operand(op_str, constants=None):
    """
    Разбирает операнды адресации памяти:
      'R1, 0'     -> (base_reg, imm)
      '0(R1)'     -> (base_reg, imm)
      '[R1, 0]'   -> (base_reg, imm)
    """
    s = op_str.strip()
    # Формат [reg, offset] или [reg]
    m = re.match(r'^\[\s*([rR]\d+|[rR][aA]|[lL][rR])\s*(?:,\s*(.+))?\]$', s)
    if m:
        reg = parse_reg(m.group(1))
        imm = parse_imm(m.group(2), constants) if m.group(2) else 0
        return reg, imm

    # Формат offset(reg)
    m = re.match(r'^(.+?)\s*\(\s*([rR]\d+|[rR][aA]|[lL][rR])\s*\)$', s)
    if m and ',' not in m.group(1):
        imm = parse_imm(m.group(1), constants)
        reg = parse_reg(m.group(2))
        return reg, imm

    # Формат reg, imm или reg
    parts = [p.strip() for p in s.split(',', maxsplit=1)]
    if len(parts) == 2:
        return parse_reg(parts[0]), parse_imm(parts[1], constants)
    if len(parts) == 1:
        return parse_reg(parts[0]), 0
    raise ValueError(f"Недопустимый формат операнда памяти: '{op_str}'")


def _split_macro_args(args_str):
    """Разбивает аргументы макроса, учитывая запятые или пробелы при определении."""
    s = args_str.strip()
    if not s:
        return []
    if ',' in s:
        return [a.strip() for a in s.split(',') if a.strip()]
    return [a.strip() for a in s.split() if a.strip()]


def _expand_macro_body(body_lines, params, arg_vals, uid):
    """Подставляет параметры и локальные метки \\@ в тело макроса."""
    expanded = []
    param_map = dict(zip(params, arg_vals))
    for line_num, raw in body_lines:
        out = raw.replace(r'\@', f"__m{uid}")
        for pname, aval in param_map.items():
            out = out.replace(f"\\{pname}", aval)
            out = re.sub(rf'(?<![a-zA-Z0-9_\\]){re.escape(pname)}(?![a-zA-Z0-9_])', aval, out)
        expanded.append((line_num, out))
    return expanded


def preprocess_macros(lines):
    """
    Проход 0: сбор определений .macro ... .endm и рекурсивная макроподстановка.
    Возвращает (expanded_lines, macros_info).
    """
    macros = {}
    top_lines = []
    cur_macro = None

    for line_num, raw_line in enumerate(lines, 1):
        clean = strip_comment(raw_line)
        if not clean:
            continue

        low = clean.lower()
        if low.startswith('.macro'):
            if cur_macro is not None:
                raise ValueError(f"Строка {line_num}: Вложенное объявление .macro не допускается")
            rest = clean[6:].strip()
            parts = rest.split(maxsplit=1)
            if not parts:
                raise ValueError(f"Строка {line_num}: Не указано имя макроса после .macro")
            mname = parts[0].rstrip(',').upper()
            if mname in OPCODES:
                raise ValueError(f"Строка {line_num}: Имя макроса '{mname}' конфликтует с инструкцией ISA")
            if mname in macros:
                raise ValueError(f"Строка {line_num}: Повторное объявление макроса '{mname}'")
            params = _split_macro_args(parts[1] if len(parts) > 1 else '')
            cur_macro = {'name': mname, 'params': params, 'body': []}
            continue

        if low == '.endm':
            if cur_macro is None:
                raise ValueError(f"Строка {line_num}: Директива .endm без открывающего .macro")
            macros[cur_macro['name']] = {
                'params': cur_macro['params'],
                'body': cur_macro['body'],
            }
            cur_macro = None
            continue

        if cur_macro is not None:
            cur_macro['body'].append((line_num, clean))
        else:
            top_lines.append((line_num, clean))

    if cur_macro is not None:
        raise ValueError(f"Незакрытый макрос '.macro {cur_macro['name']}' (отсутствует .endm)")

    uid_counter = [0]

    def _expand_seq(seq, depth):
        if depth > MAX_MACRO_DEPTH:
            raise ValueError(f"Превышена глубина рекурсии макросов ({MAX_MACRO_DEPTH})")
        result = []
        for line_num, line in seq:
            work = line
            # Выделяем возможные метки перед вызовом макроса
            prefix_labels = []
            while True:
                m = re.match(r'^([a-zA-Z_]\w*)\s*:\s*(.*)$', work)
                if m:
                    prefix_labels.append(m.group(1) + ":")
                    work = m.group(2).strip()
                else:
                    break
            if not work:
                if prefix_labels:
                    result.append((line_num, " ".join(prefix_labels)))
                continue

            parts = work.split(maxsplit=1)
            head = parts[0].upper()
            args_raw = parts[1] if len(parts) > 1 else ''
            if head in macros:
                mdef = macros[head]
                arg_vals = [a.strip() for a in args_raw.split(',')] if args_raw.strip() else []
                if len(arg_vals) != len(mdef['params']):
                    raise ValueError(
                        f"Строка {line_num}: Макрос '{head}' ожидает {len(mdef['params'])} арг., "
                        f"передано {len(arg_vals)}"
                    )
                if prefix_labels:
                    result.append((line_num, " ".join(prefix_labels)))
                uid_counter[0] += 1
                body_exp = _expand_macro_body(mdef['body'], mdef['params'], arg_vals, uid_counter[0])
                result.extend(_expand_seq(body_exp, depth + 1))
            else:
                result.append((line_num, line))
        return result

    return _expand_seq(top_lines, 0), macros


def _resolve_target(target_str, pc, symbol_table, constants):
    """Вычисляет PC-относительное смещение для переходов и ветвлений."""
    if target_str in symbol_table:
        target_pc = symbol_table[target_str]
        offset = target_pc - (pc + 1)
    else:
        offset = parse_imm(target_str, constants)
    return check_imm18(offset, context=f"branch offset ({target_str})")


def assemble_with_meta(source_code):
    """
    Полная сборка исходного кода:
      Проход 0: макроподстановка (.macro / .endm)
      Проход 1: сбор меток (symbol_table), констант (.equ) и директив (.org, .word)
      Проход 2: кодирование инструкций в 32-битные слова и формирование листинга.
    Возвращает (output_words, symbol_table, macros_info, listing_lines).
    """
    lines = source_code.splitlines()
    expanded_lines, macros_info = preprocess_macros(lines)

    clean_lines = []
    symbol_table = {}
    constants = {}
    current_pc = 0

    # Проход 1: разбор меток, констант .equ и директив
    for line_num, line in expanded_lines:
        work = line
        while True:
            m = re.match(r'^([a-zA-Z_]\w*)\s*:\s*(.*)$', work)
            if m:
                label = m.group(1)
                if label in symbol_table:
                    raise ValueError(f"Строка {line_num}: Повторное определение метки '{label}'")
                symbol_table[label] = current_pc
                work = m.group(2).strip()
            else:
                break

        if not work:
            continue

        if work.startswith('.'):
            parts = work.split(maxsplit=1)
            directive = parts[0].lower()
            args = parts[1] if len(parts) > 1 else ''

            if directive == '.equ':
                eq_parts = [p.strip() for p in args.split(',', maxsplit=1)]
                if len(eq_parts) != 2 or not re.match(r'^[a-zA-Z_]\w*$', eq_parts[0]):
                    raise ValueError(f"Строка {line_num}: Некорректный синтаксис .equ (ожидается .equ ИМЯ, ВЫРАЖЕНИЕ)")
                constants[eq_parts[0]] = parse_imm(eq_parts[1], constants)
            elif directive == '.org':
                current_pc = parse_imm(args, constants)
            elif directive == '.word':
                words = [w.strip() for w in args.split(',') if w.strip()]
                for w in words:
                    clean_lines.append((current_pc, '.word', w, line_num))
                    current_pc += 1
            elif directive in ('.text', '.data'):
                pass
            else:
                raise ValueError(f"Строка {line_num}: Неизвестная директива '{directive}'")
            continue

        clean_lines.append((current_pc, work, line_num))
        current_pc += 1

    # Проход 2: кодирование машинных инструкций
    output_words = {}
    listing_lines = []

    for item in clean_lines:
        if len(item) == 4 and item[1] == '.word':
            pc, _, val_str, line_num = item
            word = parse_imm(val_str, constants) & 0xFFFFFFFF
            output_words[pc] = word
            listing_lines.append({
                'pc': pc,
                'word': word,
                'hex': f"{word:08X}",
                'source': f".word {val_str}",
                'line_num': line_num,
            })
            continue

        pc, line, line_num = item
        orig_line = line
        parts = line.split(maxsplit=1)
        mnemonic = parts[0].upper()
        args_str = parts[1] if len(parts) > 1 else ''

        if mnemonic not in OPCODES:
            # Псевдоинструкции
            if mnemonic == 'MOV':
                tokens = [s.strip() for s in args_str.split(',')]
                if len(tokens) != 2:
                    raise ValueError(f"Строка {line_num}: MOV ожидает 2 операнда (rd, rs)")
                mnemonic = 'ADD'
                args_str = f"{tokens[0]}, {tokens[1]}, R0"
            elif mnemonic == 'CLR':
                rd_s = args_str.strip()
                if not rd_s:
                    raise ValueError(f"Строка {line_num}: CLR ожидает регистр (rd)")
                mnemonic = 'ADD'
                args_str = f"{rd_s}, R0, R0"
            elif mnemonic == 'LDI':
                tokens = [s.strip() for s in args_str.split(',', maxsplit=1)]
                if len(tokens) != 2:
                    raise ValueError(f"Строка {line_num}: LDI ожидает 2 операнда (rd, imm)")
                mnemonic = 'ADDI'
                args_str = f"{tokens[0]}, R0, {tokens[1]}"
            elif mnemonic == 'RET':
                mnemonic = 'JR'
                args_str = 'R15'
            else:
                raise ValueError(f"Строка {line_num}: Неизвестная инструкция '{mnemonic}'")

        op = OPCODES[mnemonic]

        try:
            if mnemonic == 'NOP':
                word = 0x00000000

            elif mnemonic in ('ADD', 'SUB', 'AND', 'OR', 'XOR', 'SHL', 'SHR', 'COLLISION_CHK'):
                tokens = [t.strip() for t in args_str.split(',')]
                if len(tokens) != 3:
                    raise ValueError("Ожидается 3 операнда: rd, rs1, rs2")
                rd = parse_reg(tokens[0])
                rs1 = parse_reg(tokens[1])
                rs2 = parse_reg(tokens[2])
                word = (op << 26) | (rd << 22) | (rs1 << 18) | (rs2 << 14)

            elif mnemonic == 'CMP':
                tokens = [t.strip() for t in args_str.split(',')]
                if len(tokens) != 2:
                    raise ValueError("Ожидается 2 операнда: rs1, rs2")
                rs1 = parse_reg(tokens[0])
                rs2 = parse_reg(tokens[1])
                word = (op << 26) | (0 << 22) | (rs1 << 18) | (rs2 << 14)

            elif mnemonic == 'ADDI':
                tokens = [t.strip() for t in args_str.split(',', maxsplit=2)]
                if len(tokens) != 3:
                    raise ValueError("Ожидается 3 операнда: rd, rs1, imm")
                rd = parse_reg(tokens[0])
                rs1 = parse_reg(tokens[1])
                imm = check_imm18(parse_imm(tokens[2], constants), context="ADDI imm18")
                word = (op << 26) | (rd << 22) | (rs1 << 18) | imm

            elif mnemonic == 'LW':
                tokens = [t.strip() for t in args_str.split(',', maxsplit=1)]
                if len(tokens) != 2:
                    raise ValueError("Неверный формат операндов LW")
                rd = parse_reg(tokens[0])
                rs1, imm = parse_mem_operand(tokens[1], constants)
                imm_enc = check_imm18(imm, context="LW offset")
                word = (op << 26) | (rd << 22) | (rs1 << 18) | imm_enc

            elif mnemonic == 'SW':
                tokens = [t.strip() for t in args_str.split(',', maxsplit=1)]
                if len(tokens) != 2:
                    raise ValueError("Неверный формат операндов SW")
                rs2 = parse_reg(tokens[0])
                rs1, imm = parse_mem_operand(tokens[1], constants)
                imm_enc = check_imm18(imm, context="SW offset")
                word = (op << 26) | (rs2 << 22) | (rs1 << 18) | imm_enc

            elif mnemonic in ('BEQ', 'BNE', 'BLT', 'BGE', 'JMP'):
                target_str = args_str.strip()
                offset_enc = _resolve_target(target_str, pc, symbol_table, constants)
                word = (op << 26) | offset_enc

            elif mnemonic == 'JAL':
                tokens = [t.strip() for t in args_str.split(',')]
                if len(tokens) == 2:
                    rd = parse_reg(tokens[0])
                    target_str = tokens[1]
                elif len(tokens) == 1 and tokens[0]:
                    rd = 15
                    target_str = tokens[0]
                else:
                    raise ValueError("Неверные аргументы для JAL")
                offset_enc = _resolve_target(target_str, pc, symbol_table, constants)
                word = (op << 26) | (rd << 22) | offset_enc

            elif mnemonic == 'RAND_LANE':
                rd = parse_reg(args_str.strip())
                word = (op << 26) | (rd << 22)

            elif mnemonic == 'JR':
                rs1 = parse_reg(args_str.strip())
                word = (op << 26) | (rs1 << 18)

            elif mnemonic == 'HALT':
                word = (op << 26)

            else:
                raise ValueError(f"Не реализована инструкция '{mnemonic}'")

            word &= 0xFFFFFFFF
            output_words[pc] = word
            listing_lines.append({
                'pc': pc,
                'word': word,
                'hex': f"{word:08X}",
                'source': orig_line,
                'line_num': line_num,
            })

        except Exception as exc:
            raise ValueError(f"Ошибка в строке {line_num}: '{orig_line}' -> {exc}")

    return output_words, symbol_table, macros_info, listing_lines


def assemble(source_code):
    """Двухпроходная сборка исходного кода в словарь {адрес: 32-битное слово}."""
    words, _, _, _ = assemble_with_meta(source_code)
    return words


def format_listing(listing_lines, symbol_table):
    """Форматирует текстовый листинг прошивки и таблицу меток."""
    lines = [
        "PC     | HEX      | Инструкция",
        "-------+----------+------------------------------------------",
    ]
    for row in listing_lines:
        lines.append(f"0x{row['pc']:04X} | {row['hex']} | {row['source']}")
    if symbol_table:
        lines.append("\nТаблица меток:")
        for sym, addr in sorted(symbol_table.items(), key=lambda x: x[1]):
            lines.append(f"  {sym:<20s} = 0x{addr:04X} ({addr})")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Макроассемблер 32-битного RISC процессора")
    parser.add_argument("input", help="Входной .asm файл")
    parser.add_argument("-o", "--output", required=True, help="Выходной .hex файл для $readmemh")
    parser.add_argument("-l", "--listing", help="Необязательный выходной файл листинга (.lst)")
    args = parser.parse_args()

    with open(args.input, "r", encoding="utf-8") as f:
        src = f.read()

    words_dict, sym_tab, macros_info, listing = assemble_with_meta(src)
    max_addr = max(words_dict.keys()) if words_dict else 0

    with open(args.output, "w", encoding="utf-8") as f:
        for addr in range(max_addr + 1):
            w = words_dict.get(addr, 0)
            f.write(f"{w:08X}\n")

    if args.listing:
        with open(args.listing, "w", encoding="utf-8") as f:
            f.write(format_listing(listing, sym_tab))

    print(
        f"Скомпилировано {len(words_dict)} слов (0x000..0x{max_addr:03X}), "
        f"меток: {len(sym_tab)}, макросов: {len(macros_info)} -> {args.output}"
    )


if __name__ == "__main__":
    main()
