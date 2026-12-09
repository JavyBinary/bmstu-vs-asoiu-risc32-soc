#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Единая среда управления, верификации и отладки 32-разрядного RISC-процессора и SoC.
Курсовая работа по дисциплине «Вычислительные средства АСОИУ», МГТУ им. Н.Э. Баумана, 2026.
Студент: Чоботов Л.К., группа ИУ5-51Б, вариант №20.
"""

import os
import sys
import glob
import time
import queue
import random
import tempfile
import argparse
import threading
import subprocess

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if os.getcwd() != REPO_ROOT:
    os.chdir(REPO_ROOT)

sys.path.insert(0, os.path.join(REPO_ROOT, "sw"))
import asm as risc_asm
import game_bridge

# =============================================================================
# 1. ДИЗАССЕМБЛЕР ISA (22 ИНСТРУКЦИИ)
# =============================================================================
OPCODE_NAMES = {
    0x00: "NOP",
    0x01: "ADD",
    0x02: "SUB",
    0x03: "AND",
    0x04: "OR",
    0x05: "XOR",
    0x06: "SHL",
    0x07: "SHR",
    0x08: "CMP",
    0x09: "ADDI",
    0x0A: "LW",
    0x0B: "SW",
    0x0C: "BEQ",
    0x0D: "BNE",
    0x0E: "BLT",
    0x0F: "BGE",
    0x10: "JMP",
    0x11: "JAL",
    0x12: "RAND_LANE",
    0x13: "JR",
    0x14: "COLLISION_CHK",
    0x3F: "HALT",
}


def sign_extend_18(val):
    if val & 0x20000:
        return val - 0x40000
    return val


def disassemble_instr(word, pc=0):
    opcode = (word >> 26) & 0x3F
    rd     = (word >> 22) & 0x0F
    rs1    = (word >> 18) & 0x0F
    rs2    = (word >> 14) & 0x0F
    imm18  = word & 0x3FFFF
    simm18 = sign_extend_18(imm18)
    target = (pc + 1 + simm18) & 0x3FF

    name = OPCODE_NAMES.get(opcode, f"UNK(0x{opcode:02X})")
    if opcode == 0x00:
        return "NOP", "R-тип", "Нет операции"
    if opcode in (0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07):
        return f"{name:<4} R{rd}, R{rs1}, R{rs2}", "R-тип", f"R{rd} = R{rs1} op R{rs2}"
    if opcode == 0x08:
        return f"CMP  R{rs1}, R{rs2}", "R-тип", f"Флаги по (R{rs1} - R{rs2})"
    if opcode == 0x09:
        return f"ADDI R{rd}, R{rs1}, {simm18}", "I-тип", f"R{rd} = R{rs1} + {simm18}"
    if opcode == 0x0A:
        return f"LW   R{rd}, {simm18}(R{rs1})", "I-тип", f"R{rd} = MEM[R{rs1} + {simm18}]"
    if opcode == 0x0B:
        return f"SW   R{rd}, {simm18}(R{rs1})", "I-тип", f"MEM[R{rs1} + {simm18}] = R{rd}"
    if opcode in (0x0C, 0x0D, 0x0E, 0x0F):
        return f"{name:<4} 0x{target:03X}", "B-тип", f"Ветвление PC+1{simm18:+d} -> 0x{target:03X}"
    if opcode == 0x10:
        return f"JMP  0x{target:03X}", "J-тип", f"Переход PC+1{simm18:+d} -> 0x{target:03X}"
    if opcode == 0x11:
        return f"JAL  R{rd}, 0x{target:03X}", "J-тип", f"R{rd}=PC+1; PC=0x{target:03X}"
    if opcode == 0x12:
        return f"RAND_LANE R{rd}", "R-тип", f"R{rd} = LFSR(0..7) [1 такт]"
    if opcode == 0x13:
        return f"JR   R{rs1}", "R-тип", f"PC = R{rs1}[9:0]"
    if opcode == 0x14:
        return f"COLLISION_CHK R{rd}, R{rs1}, R{rs2}", "R-тип", f"R{rd} = ((R{rs1} & R{rs2}) != 0)"
    if opcode == 0x3F:
        return "HALT", "J-тип", "Останов счетчика команд"
    return f"{name} 0x{word:08X}", "UNK", "Неизвестная инструкция"


def needs_rebuild(target_path, source_patterns):
    if not os.path.exists(target_path):
        return True
    t_mtime = os.path.getmtime(target_path)
    for pat in source_patterns:
        for p in glob.glob(pat):
            if os.path.getmtime(p) > t_mtime:
                return True
    return False


# =============================================================================
# 2. ИНТЕРАКТИВНЫЕ СИМУЛЯТОРЫ VERILOG (IPC)
# =============================================================================
class CoreSimulator:
    """Мост пошагового управления ядром RISC-32 через tb_core_interactive.v."""

    def __init__(self, rom_path="sw/task3_merge.hex"):
        self.rom_path = rom_path
        self.proc = None
        self.lock = threading.RLock()
        self.latest_tick = None
        self.vvp_path = os.path.join(tempfile.gettempdir(), "risc32_core_interactive.vvp")
        self._compile()
        self._start()

    def _compile(self):
        if needs_rebuild(self.vvp_path, ["rtl/*.v", "tb/tb_core_interactive.v"]):
            cmd = f"iverilog -g2001 -Wall -o {self.vvp_path} rtl/*.v tb/tb_core_interactive.v"
            res = subprocess.run(cmd, shell=True, capture_output=True, text=True)
            if res.returncode != 0:
                raise RuntimeError(f"Ошибка компиляции симулятора ядра:\n{res.stderr}")

    def _start(self):
        with self.lock:
            if self.proc:
                self.quit()
            cmd = ["vvp", self.vvp_path, f"+ROM_FILE={self.rom_path}"]
            self.proc = subprocess.Popen(
                cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True, bufsize=1,
            )
            while True:
                line = self.proc.stdout.readline()
                if not line:
                    break
                line = line.strip()
                if line.startswith("CPU_TICK"):
                    self._parse_tick_line(line)
                    break

    def load_rom(self, new_rom_path):
        with self.lock:
            self.rom_path = new_rom_path
            self._start()

    def step(self):
        with self.lock:
            if not self.proc or self.proc.poll() is not None:
                return self.latest_tick
            try:
                self.proc.stdin.write("STEP\n")
                self.proc.stdin.flush()
                return self._read_tick()
            except Exception:
                return self.latest_tick

    def run_ticks(self, count):
        with self.lock:
            if not self.proc or self.proc.poll() is not None:
                return self.latest_tick
            try:
                self.proc.stdin.write(f"RUN {count}\n")
                self.proc.stdin.flush()
                return self._read_tick()
            except Exception:
                return self.latest_tick

    def reset(self):
        with self.lock:
            if not self.proc or self.proc.poll() is not None:
                self._start()
                return self.latest_tick
            try:
                self.proc.stdin.write("RESET\n")
                self.proc.stdin.flush()
                return self._read_tick()
            except Exception:
                return self.latest_tick

    def write_ram(self, addr, val):
        with self.lock:
            if not self.proc or self.proc.poll() is not None:
                return
            try:
                self.proc.stdin.write(f"WRITE_RAM {addr} {val}\n")
                self.proc.stdin.flush()
                while True:
                    line = self.proc.stdout.readline()
                    if not line or "RAM_WRITE_OK" in line:
                        break
            except Exception:
                pass

    def read_ram(self, addr):
        with self.lock:
            if not self.proc or self.proc.poll() is not None:
                return 0
            try:
                self.proc.stdin.write(f"READ_RAM {addr}\n")
                self.proc.stdin.flush()
                while True:
                    line = self.proc.stdout.readline()
                    if not line:
                        return 0
                    line = line.strip()
                    if line.startswith("RAM_VAL"):
                        parts = line.split()
                        if len(parts) >= 3:
                            return int(parts[2], 16)
            except Exception:
                return 0

    def dump_ram(self, start=0, count=64):
        with self.lock:
            res = {}
            if not self.proc or self.proc.poll() is not None:
                return res
            try:
                self.proc.stdin.write(f"DUMP_RAM {start} {count}\n")
                self.proc.stdin.flush()
                while True:
                    line = self.proc.stdout.readline()
                    if not line:
                        break
                    line = line.strip()
                    if line.startswith("RAM_BLOCK"):
                        parts = line.split()
                        if len(parts) >= 2:
                            base = int(parts[1])
                            for idx, hex_str in enumerate(parts[2:]):
                                res[base + idx] = int(hex_str, 16)
                        break
                return res
            except Exception:
                return res

    def quit(self):
        with self.lock:
            if self.proc:
                try:
                    self.proc.stdin.write("QUIT\n")
                    self.proc.stdin.flush()
                    self.proc.wait(timeout=0.4)
                except Exception:
                    try:
                        self.proc.terminate()
                    except Exception:
                        pass
                self.proc = None

    def _parse_tick_line(self, line):
        parts = line.split()
        kv = {}
        for p in parts[1:]:
            if "=" in p:
                k, v = p.split("=", 1)
                kv[k] = v

        pc = int(kv.get("pc", "0"), 16)
        instr = int(kv.get("instr", "0"), 16)
        flags_str = kv.get("flags", "0000")
        zf = int(flags_str[0]) if len(flags_str) > 0 else 0
        nf = int(flags_str[1]) if len(flags_str) > 1 else 0
        cf = int(flags_str[2]) if len(flags_str) > 2 else 0
        vf = int(flags_str[3]) if len(flags_str) > 3 else 0
        alu_res = int(kv.get("alu", "0"), 16)
        mem_addr = int(kv.get("mem_addr", "0"), 16)
        mem_we = int(kv.get("mem_we", "0"))
        mem_wdata = int(kv.get("mem_wdata", "0"), 16)
        mem_rdata = int(kv.get("mem_rdata", "0"), 16)
        cycles = int(kv.get("cycles", "0"))
        halted = (int(kv.get("halted", "0")) == 1)

        regs = [int(kv.get(f"r{i}", "0"), 16) for i in range(16)]
        disasm, ftype, fdesc = disassemble_instr(instr, pc)

        tick = {
            "pc": pc,
            "instr": instr,
            "opcode": (instr >> 26) & 0x3F,
            "disasm": disasm,
            "format": ftype,
            "desc": fdesc,
            "flags": {"z": zf, "n": nf, "c": cf, "v": vf},
            "alu_res": alu_res,
            "mem_addr": mem_addr,
            "mem_we": mem_we,
            "mem_wdata": mem_wdata,
            "mem_rdata": mem_rdata,
            "cycles": cycles,
            "halted": halted,
            "regs": regs,
        }
        self.latest_tick = tick
        return tick

    def _read_tick(self):
        while True:
            line = self.proc.stdout.readline()
            if not line:
                return self.latest_tick
            line = line.strip()
            if line.startswith("CPU_TICK"):
                return self._parse_tick_line(line)


class UartHardwareSim:
    """Аппаратный симулятор UART RX/TX на базе tb_task4_uart_interactive.v."""

    MODES = {
        "upper": 0,
        "lower": 1,
        "invert": 2,
        "raw": 3,
        "caesar": 4,
    }

    def __init__(self):
        self.vvp_path = os.path.join(tempfile.gettempdir(), "risc32_uart_interactive.vvp")
        self._compile()

    def _compile(self):
        sources = ["rtl/*.v", "tb/tb_task4_uart_interactive.v", "sw/task4_uart_echo.hex"]
        if needs_rebuild(self.vvp_path, sources):
            cmd = (
                f"iverilog -g2001 -Wall -o {self.vvp_path} "
                "-DROM_FILE='\"sw/task4_uart_echo.hex\"' rtl/*.v tb/tb_task4_uart_interactive.v"
            )
            res = subprocess.run(cmd, shell=True, capture_output=True, text=True)
            if res.returncode != 0:
                raise RuntimeError(f"Ошибка компиляции UART симулятора:\n{res.stderr}")

    def transceive(self, text, mode="upper"):
        mode_id = self.MODES.get(mode, 0)
        proc = subprocess.Popen(
            ["vvp", self.vvp_path, f"+MODE={mode_id}"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, bufsize=1,
        )
        try:
            while True:
                line = proc.stdout.readline()
                if not line:
                    raise RuntimeError("Симулятор UART завершился до готовности")
                if "UART_BRIDGE_READY" in line:
                    break

            records = []
            for ch in text:
                b_in = ord(ch) & 0xFF
                proc.stdin.write(f"SEND {b_in}\n")
                proc.stdin.flush()
                while True:
                    resp = proc.stdout.readline()
                    if not resp:
                        raise RuntimeError("Сбой обмена с симулятором UART")
                    parts = resp.strip().split()
                    if parts and parts[0] == "UART_RX":
                        tx_val = int(parts[1], 16)
                        rx_val = int(parts[2], 16)
                        cyc = int(parts[3])
                        records.append((tx_val, rx_val, cyc))
                        break
                    if parts and parts[0] == "UART_TIMEOUT":
                        raise RuntimeError(f"Таймаут ответа UART для байта 0x{b_in:02X}")

            proc.stdin.write("QUIT\n")
            proc.stdin.flush()
            proc.wait(timeout=3)
            return records
        finally:
            if proc.poll() is None:
                proc.kill()


# =============================================================================
# 3. КОНСОЛЬНЫЕ КОМАНДЫ (CLI)
# =============================================================================
def cli_info():
    div = "=" * 74
    passport = (
        div + "\n"
        "      ПАСПОРТ 32-РАЗРЯДНОГО RISC-ПРОЦЕССОРА И СИСТЕМЫ НА КРИСТАЛЛЕ\n" +
        div + "\n"
        "  Архитектура ядра: 32-bit RISC, Гарвардская, Однотактовый тракт (Single-Cycle)\n"
        "  Регистровый файл: 16 РОН (R0..R15, 32 бита). Регистр R0 аппаратно равен 0\n"
        "  АЛУ и Флаги     : АЛУ с флагами Z (Zero), N (Negative), C (Carry), V (Overflow)\n"
        "  Система команд  : 22 инструкции (R/I/B/J-типы + RAND_LANE + COLLISION_CHK + JR)\n"
        "  Ускорители      : RAND_LANE (LFSR 0..7 за 1 такт), COLLISION_CHK (1 такт)\n"
        "  Память команд   : ROM 1024x32 бит (4 КБ, 0x0000..0x03FF)\n"
        "  Память данных   : RAM 1024x32 бит (4 КБ, 0x0000..0x03FF)\n"
        "  Карта MMIO      :\n"
        "    * 0x1000 : BTN_INPUT     (RO: bit 0 = Left, bit 1 = Right)\n"
        "    * 0x1001 : UART_RX_DATA  (RO: прием байта, автосброс rx_ready по LW)\n"
        "    * 0x1002 : UART_TX_DATA  (WO: передача байта)\n"
        "    * 0x1003 : UART_STATUS   (RO: bit 0 = RX_READY, bit 1 = TX_BUSY)\n"
        "    * 0x1004..0x100B : LED_ROW0..LED_ROW7 (RW: матрица LED 8x8)\n"
        "    * 0x100C : GAME_TIMER    (RW: кадровый таймер, bit 0 = tick_flag)\n"
        "    * 0x100D : SCORE_DISP    (RW: регистр индикации счета/уровня)\n"
        "    * 0x100E : BUZZER_CTRL   (RW: код звукового события)\n"
        "    * 0x100F : CFG_SWITCHES  (RO: аппаратные DIP-переключатели)\n" +
        div
    )
    print(passport)


def cli_merge(arr_a=None, arr_b=None):
    if arr_a is None:
        arr_a = [1, 4, 5, 9, 15]
    if arr_b is None:
        arr_b = [2, 3, 8, 12, 20]

    print("-" * 65)
    print("  СЛИЯНИЕ ОТСОРТИРОВАННЫХ МАССИВОВ В ОПЕРАТИВНОЙ ПАМЯТИ (RAM)")
    print("-" * 65)
    print(f"  Массив A (RAM 0x0010..0x0014): {arr_a}")
    print(f"  Массив B (RAM 0x0018..0x001C): {arr_b}")

    sim = CoreSimulator("sw/task3_merge.hex")
    for i in range(5):
        sim.write_ram(0x10 + i, arr_a[i])
        sim.write_ram(0x18 + i, arr_b[i])

    tick = sim.run_ticks(200)
    elapsed_cycles = tick["cycles"] if tick else 0

    res_ram = [sim.read_ram(0x20 + i) for i in range(10)]
    gold = sorted(arr_a + arr_b)
    sim.quit()

    print("\n   Индекс | Адрес RAM | Значение в RAM | Эталон | Статус")
    print("  " + "-" * 55)
    success = True
    for i in range(10):
        v, g = res_ram[i], gold[i]
        ok = (v == g)
        if not ok:
            success = False
        print(f"     {i:2d}   |  0x{0x20 + i:04X}   |   {v:10d}   |  {g:5d}  | {'OK' if ok else 'FAIL'}")
    print("  " + "-" * 55)

    if success:
        print(f"\n  [PASS] Слияние массивов выполнено аппаратно за {elapsed_cycles} тактов!")
        print(f"  Результат: {res_ram}\n")
        return True
    print(f"\n  [FAIL] Несовпадение данных с эталоном: {res_ram}\n")
    return False


def cli_uart(message="Hello World!", mode="upper"):
    print("-" * 68)
    print("  ЭХО-ТЕРМИНАЛ UART (МОДЕЛИРОВАНИЕ ЧЕРЕЗ VERILOG UART RX/TX)")
    print("-" * 68)
    print(f'  Режим CFG_SWITCHES : {mode} (код {UartHardwareSim.MODES.get(mode, 0)})')
    print(f'  Входная строка     : "{message}"')

    uart_sim = UartHardwareSim()
    records = uart_sim.transceive(message, mode=mode)
    out_str = "".join(chr(rx) for _, rx, _ in records)
    avg_cyc = sum(c for _, _, c in records) / max(1, len(records))

    print("\n   №  | TX Символ | TX Hex | RX Символ | RX Hex | Такты UART+CPU")
    print("  " + "-" * 62)
    for idx, (tx_b, rx_b, cyc) in enumerate(records, 1):
        print(f"  {idx:3d} |   {repr(chr(tx_b)):<6s}  |  0x{tx_b:02X}  |   {repr(chr(rx_b)):<6s}  |  0x{rx_b:02X}  | {cyc:6d}")
    print("  " + "-" * 62)
    print(f'\n  Ответ процессора по UART TX : "{out_str}"')
    print(f"  [PASS] Обработано {len(records)} байт, среднее время цикла: {avg_cyc:.1f} тактов.\n")
    return True


def cli_test():
    print("=" * 74)
    print("      СКВОЗНОЕ РЕГРЕССИОННОЕ ТЕСТИРОВАНИЕ ПОДСИСТЕМ ПРОЕКТА")
    print("=" * 74)

    tmp_dir = tempfile.mkdtemp(prefix="risc32_test_")

    def vtest(title, sources, pass_marker="[PASS]"):
        out_vvp = os.path.join(tmp_dir, "sim.vvp")
        src_str = " ".join(sources)
        cmd = f"iverilog -g2001 -Wall -o {out_vvp} {src_str} && vvp {out_vvp}"
        return (title, cmd, pass_marker)

    tests = [
        ("1. Ассемблер (22 инструкции, макросы, кросс-валидация)", "python3 sw/tests/test_asm.py", "[PASS]"),
        vtest("2. RTL Unit: alu + flags_reg", ["rtl/alu.v", "rtl/flags_reg.v", "tb/unit/tb_alu.v"]),
        vtest("3. RTL Unit: reg_file", ["rtl/reg_file.v", "tb/unit/tb_reg_file.v"]),
        vtest("4. RTL Unit: pc", ["rtl/pc.v", "tb/unit/tb_pc.v"]),
        vtest("5. RTL Unit: sign_ext", ["rtl/sign_ext.v", "tb/unit/tb_sign_ext.v"]),
        vtest("6. RTL Unit: branch_logic", ["rtl/branch_logic.v", "tb/unit/tb_branch_logic.v"]),
        vtest("7. RTL Unit: control_unit", ["rtl/control_unit.v", "tb/unit/tb_control_unit.v"]),
        vtest("8. RTL Unit: addr_decoder", ["rtl/addr_decoder.v", "tb/unit/tb_addr_decoder.v"]),
        vtest("9. RTL Unit: data_ram", ["rtl/data_ram.v", "tb/unit/tb_data_ram.v"]),
        vtest("10. RTL Unit: instr_rom", ["rtl/instr_rom.v", "tb/unit/tb_instr_rom.v"]),
        vtest("11. RTL Unit: lfsr_rand", ["rtl/lfsr_rand.v", "tb/unit/tb_lfsr.v"]),
        vtest("12. RTL Unit: mmio_controller", ["rtl/mmio_controller.v", "tb/unit/tb_mmio_controller.v"]),
        vtest("13. Интеграционный смоук-тест SoC Top", ["rtl/*.v", "tb/tb_soc_smoke.v"]),
        vtest("14. Задача на «3» (№24: Слияние массивов)", ["rtl/*.v", "tb/tb_task3_merge.v"]),
        vtest("15. Задача на «4» (№13: UART Эхо-терминал)", ["rtl/*.v", "tb/tb_task4_uart.v"]),
        vtest("16. Задача на «5» (№8: Автотест игры и ускорителей)", ["rtl/*.v", "tb/tb_task5_game_auto.v"]),
        ("17. Смоук-тест интерактивного моста (Pipe + Tkinter)", "python3 sw/game_bridge.py --smoke", "[PASS]"),
    ]

    all_passed = True
    try:
        for title, command, marker in tests:
            print(f"-> {title}...", end=" ", flush=True)
            res = subprocess.run(command, shell=True, capture_output=True, text=True)
            combined = (res.stdout or "") + "\n" + (res.stderr or "")
            if res.returncode == 0 and marker in combined:
                print("[PASS]")
            else:
                print("[FAIL]")
                print(combined.strip())
                all_passed = False

        # Дополнительно проверяем реальный интерактивный UART во всех 5 режимах
        print("-> 18. Интерактивный UART (все 5 режимов CFG_SWITCHES)...", end=" ", flush=True)
        uart_sim = UartHardwareSim()
        cases = [
            ("upper", "Abc1!", "ABC1!"),
            ("lower", "Abc1!", "abc1!"),
            ("invert", "Abc1!", "aBC1!"),
            ("raw", "Abc1!", "Abc1!"),
            ("caesar", "XyZ!", "AbC!"),
        ]
        for m_name, inp, exp in cases:
            recs = uart_sim.transceive(inp, mode=m_name)
            got = "".join(chr(r) for _, r, _ in recs)
            if got != exp:
                print(f"[FAIL] mode={m_name}: {got!r} != {exp!r}")
                all_passed = False
                break
        else:
            print("[PASS]")
    finally:
        for fname in ("wave_task3.vcd", "wave_task4.vcd", "wave_task5_auto.vcd"):
            if os.path.exists(fname):
                try:
                    os.remove(fname)
                except OSError:
                    pass
        try:
            for p in glob.glob(os.path.join(tmp_dir, "*")):
                os.remove(p)
            os.rmdir(tmp_dir)
        except OSError:
            pass

    print("=" * 74)
    if all_passed:
        print("  ИТОГ: ВСЕ 18 ТЕСТОВЫХ НАБОРОВ ПРОЙДЕНЫ УСПЕШНО")
    else:
        print("  ИТОГ: ОБНАРУЖЕНЫ ОШИБКИ ПРИ ТЕСТИРОВАНИИ")
    print("=" * 74 + "\n")
    return all_passed


# =============================================================================
# 4. ТЕМЫ ОФОРМЛЕНИЯ И ГРАФИЧЕСКИЕ ВИДЖЕТЫ PYQT6
# =============================================================================
from PyQt6 import QtWidgets, QtCore, QtGui

THEMES = {
    "dark": {
        "name": "Тёмная (FPGA Lab)",
        "bg": "#0B1120",
        "surface": "#111827",
        "surface_alt": "#1E293B",
        "border": "#334155",
        "text": "#F1F5F9",
        "muted": "#94A3B8",
        "accent": "#3B82F6",
        "accent_hover": "#2563EB",
        "green": "#10B981",
        "red": "#EF4444",
        "amber": "#F59E0B",
        "purple": "#A855F7",
        "led_off": "#1E293B",
    },
    "light": {
        "name": "Светлая",
        "bg": "#F8FAFC",
        "surface": "#FFFFFF",
        "surface_alt": "#F1F5F9",
        "border": "#CBD5E1",
        "text": "#0F172A",
        "muted": "#64748B",
        "accent": "#2563EB",
        "accent_hover": "#1D4ED8",
        "green": "#16A34A",
        "red": "#DC2626",
        "amber": "#D97706",
        "purple": "#7C3AED",
        "led_off": "#E2E8F0",
    },
    "amber": {
        "name": "Янтарная (CRT)",
        "bg": "#120E08",
        "surface": "#1C160D",
        "surface_alt": "#2A2013",
        "border": "#5C4320",
        "text": "#FDE68A",
        "muted": "#D97706",
        "accent": "#F59E0B",
        "accent_hover": "#D97706",
        "green": "#84CC16",
        "red": "#F87171",
        "amber": "#FBBF24",
        "purple": "#FB923C",
        "led_off": "#2A2013",
    },
}

LED_PALETTES = {
    "Синий": ("#3B82F6", "#1D4ED8", "#93C5FD"),
    "Зелёный": ("#10B981", "#047857", "#6EE7B7"),
    "Янтарный": ("#F59E0B", "#B45309", "#FDE68A"),
    "Циан": ("#06B6D4", "#0E7490", "#A5F3FC"),
}


class WorkspaceBackground(QtWidgets.QWidget):
    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.theme = theme

    def set_theme(self, theme):
        self.theme = theme
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), QtGui.QColor(self.theme["bg"]))


class LedMatrixWidget(QtWidgets.QWidget):
    """LED-матрица 8x8 с выбором цвета и эффектом свечения."""

    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.setMinimumSize(280, 280)
        self.rows = [0] * 8
        self.basket_x = 3
        self.game_over = False
        self.theme = theme
        self.led_color_name = "Синий"

    def set_theme(self, theme):
        self.theme = theme
        self.update()

    def set_led_color(self, name):
        self.led_color_name = name
        self.update()

    def set_state(self, rows, bx=3, game_over=False):
        self.rows = list(rows)
        self.basket_x = bx
        self.game_over = game_over
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

        side = min(self.width(), self.height())
        ox = (self.width() - side) / 2.0
        oy = (self.height() - side) / 2.0
        rect = QtCore.QRectF(ox + 6, oy + 6, side - 12, side - 12)

        painter.setBrush(QtGui.QColor(self.theme["surface_alt"]))
        painter.setPen(QtGui.QPen(QtGui.QColor(self.theme["border"]), 1.5))
        painter.drawRoundedRect(rect, 10, 10)

        cell_size = (rect.width() - 16) / 8.0
        r_led = cell_size * 0.36
        drop_fill, drop_edge, drop_glow = LED_PALETTES.get(self.led_color_name, LED_PALETTES["Синий"])

        for r in range(8):
            row_val = self.rows[r] if r < len(self.rows) else 0
            for c in range(8):
                cx = rect.left() + 8 + c * cell_size + cell_size / 2.0
                cy = rect.top() + 8 + r * cell_size + cell_size / 2.0
                is_on = bool((row_val >> c) & 1)
                if is_on:
                    if self.game_over:
                        fill_c, edge_c, glow_c = self.theme["red"], "#991B1B", "#FCA5A5"
                    elif r == 7:
                        fill_c, edge_c, glow_c = self.theme["green"], "#065F46", "#A7F3D0"
                    else:
                        fill_c, edge_c, glow_c = drop_fill, drop_edge, drop_glow

                    g_col = QtGui.QColor(glow_c)
                    g_col.setAlpha(70)
                    painter.setBrush(g_col)
                    painter.setPen(QtCore.Qt.PenStyle.NoPen)
                    painter.drawEllipse(QtCore.QPointF(cx, cy), r_led * 1.28, r_led * 1.28)

                    painter.setBrush(QtGui.QColor(fill_c))
                    painter.setPen(QtGui.QPen(QtGui.QColor(edge_c), 1.0))
                    painter.drawEllipse(QtCore.QPointF(cx, cy), r_led, r_led)
                else:
                    painter.setBrush(QtGui.QColor(self.theme["led_off"]))
                    painter.setPen(QtGui.QPen(QtGui.QColor(self.theme["border"]), 0.5))
                    painter.drawEllipse(QtCore.QPointF(cx, cy), r_led * 0.72, r_led * 0.72)


class DatapathVisualizer(QtWidgets.QWidget):
    """Интерактивная блок-схема тракта данных с подсветкой активных узлов на такте."""

    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(210)
        self.theme = theme
        self.tick = None

    def set_theme(self, theme):
        self.theme = theme
        self.update()

    def set_tick(self, tick):
        self.tick = tick
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        painter.setBrush(QtGui.QColor(self.theme["surface_alt"]))
        painter.setPen(QtGui.QPen(QtGui.QColor(self.theme["border"]), 1.0))
        painter.drawRoundedRect(QtCore.QRectF(0, 0, w - 1, h - 1), 8, 8)

        t = self.tick or {}
        op = t.get("opcode", 0)
        pc = t.get("pc", 0)
        instr = t.get("instr", 0)
        alu_res = t.get("alu_res", 0)
        mem_we = t.get("mem_we", 0)
        mem_addr = t.get("mem_addr", 0)
        halted = t.get("halted", False)

        is_branch = op in (0x0C, 0x0D, 0x0E, 0x0F, 0x10, 0x11, 0x13)
        is_mem = op in (0x0A, 0x0B)
        is_rand = (op == 0x12)
        is_coll = (op == 0x14)
        is_mmio = is_mem and (0x1000 <= mem_addr <= 0x100F)

        # Нормированные координаты блоков
        sx = w / 760.0
        sy = h / 200.0

        def rect(x, y, bw, bh):
            return QtCore.QRectF(x * sx, y * sy, bw * sx, bh * sy)

        blocks = [
            ("PC", f"0x{pc:03X}", rect(18, 22, 82, 54), not halted),
            ("ROM", f"{instr:08X}", rect(122, 22, 108, 54), not halted),
            ("CU", f"OP 0x{op:02X}", rect(122, 112, 108, 58), op != 0),
            ("RegFile", "16x32", rect(260, 22, 102, 62), op in (1,2,3,4,5,6,7,8,9,10,11,17,18,19,20)),
            ("Branch", "PC+1+Imm", rect(260, 112, 102, 58), is_branch),
            ("ALU", f"0x{alu_res:04X}", rect(394, 22, 114, 62), op in (1,2,3,4,5,6,7,8,9,10,11,20)),
            ("LFSR", "RAND_LANE", rect(394, 112, 114, 58), is_rand),
            ("RAM", f"0x{mem_addr:03X}", rect(542, 22, 92, 62), is_mem and not is_mmio),
            ("MMIO", "0x1000..F", rect(542, 112, 92, 58), is_mmio),
            ("MUX WB", "WriteBack", rect(658, 60, 84, 72), op in (1,2,3,4,5,6,7,9,10,17,18,20)),
        ]

        # Шины соединений
        pen_wire = QtGui.QPen(QtGui.QColor(self.theme["border"]), 1.4)
        pen_active = QtGui.QPen(QtGui.QColor(self.theme["accent"]), 2.0)

        wires = [
            ((100, 49), (122, 49), not halted),
            ((230, 49), (260, 49), not halted),
            ((176, 76), (176, 112), True),
            ((362, 53), (394, 53), True),
            ((508, 53), (542, 53), is_mem and not is_mmio),
            ((508, 53), (658, 86), op in (1,2,3,4,5,6,7,9,20)),
            ((508, 141), (658, 112), is_rand),
            ((634, 53), (658, 86), op == 0x0A and not is_mmio),
            ((634, 141), (658, 112), op == 0x0A and is_mmio),
            ((230, 141), (260, 141), is_branch),
            ((508, 53), (542, 141), is_mmio),
        ]
        for (x1, y1), (x2, y2), act in wires:
            painter.setPen(pen_active if act else pen_wire)
            painter.drawLine(QtCore.QPointF(x1 * sx, y1 * sy), QtCore.QPointF(x2 * sx, y2 * sy))

        font_title = QtGui.QFont("Arial", 9, QtGui.QFont.Weight.Bold)
        font_val = QtGui.QFont("Menlo", 8)
        for name, sub, r, active in blocks:
            if active:
                bg = QtGui.QColor(self.theme["accent"])
                bg.setAlpha(45)
                border_c = self.theme["green"] if (name == "LFSR" or (name == "ALU" and is_coll)) else self.theme["accent"]
                painter.setBrush(bg)
                painter.setPen(QtGui.QPen(QtGui.QColor(border_c), 2.0))
            else:
                painter.setBrush(QtGui.QColor(self.theme["surface"]))
                painter.setPen(QtGui.QPen(QtGui.QColor(self.theme["border"]), 1.0))
            painter.drawRoundedRect(r, 6, 6)

            painter.setFont(font_title)
            painter.setPen(QtGui.QColor(self.theme["text"]))
            painter.drawText(r.adjusted(2, 4, -2, -r.height() * 0.4), QtCore.Qt.AlignmentFlag.AlignCenter, name)
            painter.setFont(font_val)
            painter.setPen(QtGui.QColor(self.theme["accent"] if active else self.theme["muted"]))
            painter.drawText(r.adjusted(2, r.height() * 0.45, -2, -3), QtCore.Qt.AlignmentFlag.AlignCenter, sub)


class WaveformWidget(QtWidgets.QWidget):
    """Цифровой осциллограф временных диаграмм ядра с экспортом в PNG."""

    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(340)
        self.theme = theme
        self.history = []
        self.cell_w = 54

    def set_theme(self, theme):
        self.theme = theme
        self.update()

    def set_history(self, history):
        self.history = list(history)
        self.update()

    def set_zoom(self, cell_w):
        self.cell_w = max(32, min(110, cell_w))
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        painter.fillRect(self.rect(), QtGui.QColor(self.theme["surface"]))
        painter.setPen(QtGui.QPen(QtGui.QColor(self.theme["border"]), 1.0))
        painter.drawRect(0, 0, w - 1, h - 1)

        if not self.history:
            painter.setPen(QtGui.QColor(self.theme["muted"]))
            painter.setFont(QtGui.QFont("Arial", 11))
            painter.drawText(self.rect(), QtCore.Qt.AlignmentFlag.AlignCenter,
                             "Нажмите «Шаг» или «Собрать 24 такта» для отображения временных диаграмм")
            return

        left_pad = 110
        top_pad = 28
        channels = [
            ("CLK", "clk"),
            ("PC[9:0]", "pc"),
            ("INSTR", "disasm"),
            ("ALU_RES", "alu"),
            ("MEM_WE", "mem_we"),
            ("FLAG_Z", "z"),
            ("FLAG_N", "n"),
            ("FLAG_C", "c"),
            ("FLAG_V", "v"),
        ]
        row_h = max(26, (h - top_pad - 12) / len(channels))
        max_cols = max(1, int((w - left_pad - 12) / self.cell_w))
        visible = self.history[-max_cols:]

        painter.setFont(QtGui.QFont("Menlo", 9, QtGui.QFont.Weight.Bold))
        for idx, (label, _) in enumerate(channels):
            y0 = top_pad + idx * row_h
            painter.setPen(QtGui.QColor(self.theme["text"]))
            painter.drawText(QtCore.QRectF(8, y0, left_pad - 14, row_h),
                             QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft, label)
            painter.setPen(QtGui.QPen(QtGui.QColor(self.theme["border"]), 0.6, QtCore.Qt.PenStyle.DashLine))
            painter.drawLine(QtCore.QPointF(left_pad, y0 + row_h), QtCore.QPointF(w - 8, y0 + row_h))

        # Заголовки номеров тактов
        painter.setFont(QtGui.QFont("Menlo", 8))
        for c_idx, tk in enumerate(visible):
            x0 = left_pad + c_idx * self.cell_w
            painter.setPen(QtGui.QColor(self.theme["muted"]))
            painter.drawText(QtCore.QRectF(x0, 4, self.cell_w, 20),
                             QtCore.Qt.AlignmentFlag.AlignCenter, f"T{tk['cycles']}")
            painter.setPen(QtGui.QPen(QtGui.QColor(self.theme["border"]), 0.5, QtCore.Qt.PenStyle.DotLine))
            painter.drawLine(QtCore.QPointF(x0, top_pad), QtCore.QPointF(x0, h - 8))

        # Рисование сигналов
        for idx, (_, key) in enumerate(channels):
            y0 = top_pad + idx * row_h + 4
            rh = row_h - 8
            for c_idx, tk in enumerate(visible):
                x0 = left_pad + c_idx * self.cell_w
                x1 = x0 + self.cell_w
                if key == "clk":
                    painter.setPen(QtGui.QPen(QtGui.QColor(self.theme["green"]), 1.8))
                    xm = (x0 + x1) / 2.0
                    painter.drawLine(QtCore.QPointF(x0, y0 + rh), QtCore.QPointF(x0, y0))
                    painter.drawLine(QtCore.QPointF(x0, y0), QtCore.QPointF(xm, y0))
                    painter.drawLine(QtCore.QPointF(xm, y0), QtCore.QPointF(xm, y0 + rh))
                    painter.drawLine(QtCore.QPointF(xm, y0 + rh), QtCore.QPointF(x1, y0 + rh))
                elif key in ("mem_we", "z", "n", "c", "v"):
                    val = tk["mem_we"] if key == "mem_we" else tk["flags"][key]
                    prev_val = (visible[c_idx - 1]["mem_we"] if key == "mem_we" else visible[c_idx - 1]["flags"][key]) if c_idx > 0 else val
                    col = self.theme["amber"] if key == "mem_we" else self.theme["accent"]
                    painter.setPen(QtGui.QPen(QtGui.QColor(col), 2.0))
                    yy = y0 + (2 if val else rh - 2)
                    py = y0 + (2 if prev_val else rh - 2)
                    if c_idx > 0 and py != yy:
                        painter.drawLine(QtCore.QPointF(x0, py), QtCore.QPointF(x0, yy))
                    painter.drawLine(QtCore.QPointF(x0, yy), QtCore.QPointF(x1, yy))
                else:
                    if key == "pc":
                        txt = f"{tk['pc']:03X}"
                        col = self.theme["accent"]
                    elif key == "alu":
                        txt = f"{tk['alu_res'] & 0xFFFF:04X}"
                        col = self.theme["purple"]
                    else:
                        txt = tk["disasm"].split()[0]
                        col = self.theme["green"]
                    painter.setPen(QtGui.QPen(QtGui.QColor(col), 1.4))
                    bus_rect = QtCore.QRectF(x0 + 2, y0 + 1, self.cell_w - 4, rh - 2)
                    painter.drawRoundedRect(bus_rect, 3, 3)
                    painter.setPen(QtGui.QColor(self.theme["text"]))
                    painter.setFont(QtGui.QFont("Menlo", 8))
                    painter.drawText(bus_rect, QtCore.Qt.AlignmentFlag.AlignCenter, txt[:7])


class UartOscilloscopeWidget(QtWidgets.QWidget):
    """Осциллограмма кадра UART (Start + 8 бит LSB + Stop) для TX и RX."""

    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.setFixedHeight(130)
        self.theme = theme
        self.tx_byte = None
        self.rx_byte = None

    def set_theme(self, theme):
        self.theme = theme
        self.update()

    def set_bytes(self, tx_b, rx_b):
        self.tx_byte = tx_b
        self.rx_byte = rx_b
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        painter.fillRect(self.rect(), QtGui.QColor(self.theme["surface_alt"]))
        painter.setPen(QtGui.QPen(QtGui.QColor(self.theme["border"]), 1.0))
        painter.drawRect(0, 0, w - 1, h - 1)

        if self.tx_byte is None or self.rx_byte is None:
            painter.setPen(QtGui.QColor(self.theme["muted"]))
            painter.drawText(self.rect(), QtCore.Qt.AlignmentFlag.AlignCenter,
                             "Отправьте строку для отображения осциллограммы кадра UART (10 бит)")
            return

        left = 100
        bit_w = (w - left - 20) / 12.0
        bit_labels = ["IDLE", "START", "b0", "b1", "b2", "b3", "b4", "b5", "b6", "b7", "STOP", "IDLE"]

        painter.setFont(QtGui.QFont("Menlo", 8))
        for i, lbl in enumerate(bit_labels):
            bx = left + i * bit_w
            painter.setPen(QtGui.QColor(self.theme["muted"]))
            painter.drawText(QtCore.QRectF(bx, 4, bit_w, 16), QtCore.Qt.AlignmentFlag.AlignCenter, lbl)
            painter.setPen(QtGui.QPen(QtGui.QColor(self.theme["border"]), 0.5, QtCore.Qt.PenStyle.DotLine))
            painter.drawLine(QtCore.QPointF(bx, 20), QtCore.QPointF(bx, h - 6))

        def draw_line_uart(label, byte_val, y_top, color):
            bits = [1, 0] + [(byte_val >> k) & 1 for k in range(8)] + [1, 1]
            painter.setFont(QtGui.QFont("Menlo", 9, QtGui.QFont.Weight.Bold))
            painter.setPen(QtGui.QColor(color))
            painter.drawText(QtCore.QRectF(8, y_top, left - 14, 38),
                             QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft,
                             f"{label} 0x{byte_val:02X}")
            painter.setPen(QtGui.QPen(QtGui.QColor(color), 2.2))
            y_hi, y_lo = y_top + 6, y_top + 32
            for i, b in enumerate(bits):
                x0 = left + i * bit_w
                x1 = x0 + bit_w
                yy = y_hi if b else y_lo
                if i > 0:
                    py = y_hi if bits[i - 1] else y_lo
                    if py != yy:
                        painter.drawLine(QtCore.QPointF(x0, py), QtCore.QPointF(x0, yy))
                painter.drawLine(QtCore.QPointF(x0, yy), QtCore.QPointF(x1, yy))

        draw_line_uart("uart_rx", self.tx_byte, 24, self.theme["accent"])
        draw_line_uart("uart_tx", self.rx_byte, 74, self.theme["green"])


class RandHistogramWidget(QtWidgets.QWidget):
    """Гистограмма распределения аппаратного LFSR-ускорителя RAND_LANE (дорожки 0..7)."""

    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(115)
        self.theme = theme
        self.counts = [0] * 8

    def set_theme(self, theme):
        self.theme = theme
        self.update()

    def reset(self):
        self.counts = [0] * 8
        self.update()

    def record_lane(self, lane):
        if 0 <= lane < 8:
            self.counts[lane] += 1
            self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        painter.fillRect(self.rect(), QtGui.QColor(self.theme["surface_alt"]))
        painter.setPen(QtGui.QPen(QtGui.QColor(self.theme["border"]), 1.0))
        painter.drawRoundedRect(0, 0, w - 1, h - 1, 6, 6)

        painter.setFont(QtGui.QFont("Arial", 9, QtGui.QFont.Weight.Bold))
        painter.setPen(QtGui.QColor(self.theme["text"]))
        total = sum(self.counts)
        painter.drawText(10, 18, f"Распределение RAND_LANE по дорожкам 0..7 (вызовов: {total})")

        top_y, bot_y = 26, h - 20
        avail_h = max(20, bot_y - top_y)
        max_c = max(1, max(self.counts))
        bar_area_w = (w - 24) / 8.0

        painter.setFont(QtGui.QFont("Menlo", 8))
        for i in range(8):
            bx = 12 + i * bar_area_w + 4
            bw = max(10, bar_area_w - 8)
            bh = (self.counts[i] / max_c) * avail_h
            by = bot_y - bh
            painter.setBrush(QtGui.QColor(self.theme["accent"]))
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.drawRoundedRect(QtCore.QRectF(bx, by, bw, bh), 3, 3)

            painter.setPen(QtGui.QColor(self.theme["muted"]))
            painter.drawText(QtCore.QRectF(bx, bot_y + 2, bw, 16), QtCore.Qt.AlignmentFlag.AlignCenter, str(i))
            if self.counts[i] > 0:
                painter.setPen(QtGui.QColor(self.theme["text"]))
                painter.drawText(QtCore.QRectF(bx, max(top_y - 2, by - 14), bw, 14),
                                 QtCore.Qt.AlignmentFlag.AlignCenter, str(self.counts[i]))


class CycleBadge(QtWidgets.QWidget):
    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.setFixedSize(110, 30)
        self.cycles = 0
        self.theme = theme

    def set_theme(self, theme):
        self.theme = theme
        self.update()

    def set_cycles(self, c):
        self.cycles = c
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(1, 1, -1, -1)
        painter.setBrush(QtGui.QColor(self.theme["surface_alt"]))
        painter.setPen(QtGui.QPen(QtGui.QColor(self.theme["border"]), 1.0))
        painter.drawRoundedRect(rect, 6, 6)
        painter.setPen(QtGui.QColor(self.theme["text"]))
        painter.setFont(QtGui.QFont("Menlo", 10, QtGui.QFont.Weight.Bold))
        painter.drawText(rect, QtCore.Qt.AlignmentFlag.AlignCenter, f"Такт: {self.cycles}")


class FlagIndicator(QtWidgets.QFrame):
    def __init__(self, name, theme, parent=None):
        super().__init__(parent)
        self.name = name
        self.theme = theme
        self.val = 0
        self.setFixedSize(54, 26)
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.lbl = QtWidgets.QLabel(f"{name}: 0", self)
        self.lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.lbl)
        self.set_value(0)

    def set_theme(self, theme):
        self.theme = theme
        self.set_value(self.val)

    def set_value(self, v):
        self.val = v
        self.lbl.setText(f"{self.name}: {v}")
        if v == 1:
            self.setStyleSheet(
                f"QFrame {{ background: {self.theme['accent']}; border: 1px solid {self.theme['accent']}; border-radius: 4px; }}"
                f"QLabel {{ color: #FFFFFF; font-weight: bold; font-size: 11px; border: none; }}"
            )
        else:
            self.setStyleSheet(
                f"QFrame {{ background: {self.theme['surface_alt']}; border: 1px solid {self.theme['border']}; border-radius: 4px; }}"
                f"QLabel {{ color: {self.theme['muted']}; font-size: 11px; border: none; }}"
            )


class RegisterCell(QtWidgets.QFrame):
    def __init__(self, idx, theme, parent=None):
        super().__init__(parent)
        self.idx = idx
        self.theme = theme
        self.val = 0
        self.changed = False
        self.setFixedHeight(48)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(1)

        top_f = QtWidgets.QHBoxLayout()
        role = " (0)" if idx == 0 else (" (MMIO)" if idx == 14 else (" (RA)" if idx == 15 else ""))
        self.name_lbl = QtWidgets.QLabel(f"R{idx}{role}")
        self.dec_lbl = QtWidgets.QLabel("= 0")
        top_f.addWidget(self.name_lbl)
        top_f.addStretch()
        top_f.addWidget(self.dec_lbl)
        layout.addLayout(top_f)

        self.hex_lbl = QtWidgets.QLabel("00000000")
        layout.addWidget(self.hex_lbl)
        self.set_value(0, changed=False)

    def set_theme(self, theme):
        self.theme = theme
        self.set_value(self.val, self.changed)

    def set_value(self, val, changed=False):
        self.val = val
        self.changed = changed
        self.hex_lbl.setText(f"{val:08X}")
        self.dec_lbl.setText(f"= {val}")
        self.name_lbl.setStyleSheet(f"color: {self.theme['accent']}; font-weight: bold; font-size: 11px; border: none;")
        self.dec_lbl.setStyleSheet(f"color: {self.theme['muted']}; font-size: 10px; border: none;")
        self.hex_lbl.setStyleSheet(f"color: {self.theme['text']}; font-family: Menlo, Consolas; font-weight: bold; font-size: 12px; border: none;")
        if changed:
            self.setStyleSheet(f"QFrame {{ background: {self.theme['surface_alt']}; border: 2px solid {self.theme['accent']}; border-radius: 6px; }}")
        else:
            self.setStyleSheet(f"QFrame {{ background: {self.theme['surface']}; border: 1px solid {self.theme['border']}; border-radius: 6px; }}")


class GameSimWorker(QtCore.QThread):
    frame_ready = QtCore.pyqtSignal(dict)
    error_signal = QtCore.pyqtSignal(str)
    finished_signal = QtCore.pyqtSignal()

    def __init__(self, drop_ticks=12, sim_delay=0.035, cfg=0, parent=None):
        super().__init__(parent)
        self.drop_ticks = drop_ticks
        self.sim_delay = sim_delay
        self.cfg = cfg
        self.paused = False
        self.proc = None
        self.running = False
        self.cmd_queue = queue.Queue(maxsize=16)

    def set_cfg(self, cfg):
        self.cfg = cfg

    def set_paused(self, paused):
        self.paused = paused

    def send_cmd(self, code):
        try:
            self.cmd_queue.put_nowait(code)
        except queue.Full:
            pass

    def run(self):
        self.running = True
        try:
            vvp_path = game_bridge.compile_sim("sim_game_interactive.vvp")
            self.proc = subprocess.Popen(
                ["vvp", vvp_path, f"+DROP_TICKS={self.drop_ticks}", f"+CFG={self.cfg}"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, bufsize=1,
            )
            while self.running:
                line = self.proc.stdout.readline()
                if not line:
                    self.error_signal.emit("Симулятор игры завершился до BRIDGE_READY")
                    self.running = False
                    return
                if "BRIDGE_READY" in line:
                    break
        except Exception as exc:
            self.error_signal.emit(str(exc))
            self.running = False
            return

        while self.running:
            if self.paused:
                try:
                    pending = self.cmd_queue.get_nowait()
                    if pending in (3, 4):
                        self.cmd_queue.put_nowait(pending)
                    else:
                        continue
                except queue.Empty:
                    time.sleep(0.04)
                    continue

            line = self.proc.stdout.readline()
            if not line:
                break
            st = game_bridge.parse_frame_line(line)
            if not st:
                continue

            self.frame_ready.emit(st)

            cmd = 0
            try:
                cmd = self.cmd_queue.get_nowait()
            except queue.Empty:
                pass

            try:
                self.proc.stdin.write(f"{cmd} {self.cfg}\n")
                self.proc.stdin.flush()
            except Exception:
                break

            if cmd == 3:
                break
            time.sleep(self.sim_delay)

        if self.proc:
            try:
                self.proc.stdin.write(f"3 {self.cfg}\n")
                self.proc.stdin.flush()
                self.proc.terminate()
            except Exception:
                pass
        self.finished_signal.emit()

    def stop(self):
        self.running = False
        self.paused = False
        self.send_cmd(3)
        self.wait(1500)


# =============================================================================
# 5. ГЛАВНОЕ ОКНО СРЕДЫ ОТЛАДКИ (WORKBENCH)
# =============================================================================
class SocWorkbench(QtWidgets.QMainWindow):
    def __init__(self, standalone_mode=None):
        super().__init__()
        self.standalone_mode = standalone_mode
        self.setWindowTitle("RISC-32 SoC Workbench — Вариант №20")
        self.resize(1280, 820)
        self.setMinimumSize(1060, 700)

        self.theme_key = "dark"
        self.theme = THEMES[self.theme_key]
        self.sim = None
        self.uart_sim = None
        self.is_running = False
        self.game_worker = None
        self.prev_regs = [0] * 16
        self.wave_history = []
        self.uart_records = []
        self.high_score = 0
        self.last_seen_frame = -1
        self.last_spawn_tick = -1

        try:
            self.sim = CoreSimulator("sw/task3_merge.hex")
        except Exception as exc:
            print(f"[WARN] Ошибка запуска симулятора ядра: {exc}")

        self.run_timer = QtCore.QTimer(self)
        self.run_timer.timeout.connect(self.do_step)

        self._init_ui()
        self._apply_theme(self.theme_key)

        if self.sim and self.sim.latest_tick:
            self._update_telemetry(self.sim.latest_tick)

        if standalone_mode == "merge":
            self.switch_section(4)
            self._switch_task_sub(0)
        elif standalone_mode == "uart":
            self.switch_section(4)
            self._switch_task_sub(1)
        elif standalone_mode == "game":
            self.switch_section(4)
            self._switch_task_sub(2)
            QtCore.QTimer.singleShot(150, self._game_toggle_play)

    def _init_ui(self):
        self.canvas = WorkspaceBackground(self.theme, self)
        self.setCentralWidget(self.canvas)
        root_layout = QtWidgets.QHBoxLayout(self.canvas)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # Левый сайдбар
        self.sidebar = QtWidgets.QFrame()
        self.sidebar.setFixedWidth(210)
        s_layout = QtWidgets.QVBoxLayout(self.sidebar)
        s_layout.setContentsMargins(14, 16, 14, 16)
        s_layout.setSpacing(6)

        self.side_title = QtWidgets.QLabel("RISC-32 SoC")
        self.side_sub = QtWidgets.QLabel("ИУ5-51Б | Вариант №20")
        s_layout.addWidget(self.side_title)
        s_layout.addWidget(self.side_sub)

        sep = QtWidgets.QFrame()
        sep.setFixedHeight(1)
        sep.setObjectName("side_sep")
        s_layout.addWidget(sep)
        s_layout.addSpacing(6)

        self.nav_btns = []
        nav_items = [
            ("Отладчик ядра", 0),
            ("Осциллограф", 1),
            ("Ассемблер IDE", 2),
            ("Память RAM", 3),
            ("Задачи варианта", 4),
            ("Спецификация ISA", 5),
        ]
        for name, idx in nav_items:
            btn = QtWidgets.QPushButton(name)
            btn.setCheckable(True)
            btn.setFixedHeight(34)
            btn.clicked.connect(lambda ch, i=idx: self.switch_section(i))
            s_layout.addWidget(btn)
            self.nav_btns.append(btn)

        s_layout.addStretch()

        # Селектор темы оформления
        self.theme_lbl = QtWidgets.QLabel("Тема интерфейса:")
        s_layout.addWidget(self.theme_lbl)
        self.theme_combo = QtWidgets.QComboBox()
        self.theme_combo.setFixedHeight(30)
        for k, td in THEMES.items():
            self.theme_combo.addItem(td["name"], k)
        self.theme_combo.currentIndexChanged.connect(
            lambda idx: self._apply_theme(self.theme_combo.itemData(idx))
        )
        s_layout.addWidget(self.theme_combo)
        s_layout.addSpacing(8)

        self.btn_exit = QtWidgets.QPushButton("Выход")
        self.btn_exit.setFixedHeight(32)
        self.btn_exit.clicked.connect(self.close)
        s_layout.addWidget(self.btn_exit)

        root_layout.addWidget(self.sidebar)

        # Основная область
        main_zone = QtWidgets.QWidget()
        mz_layout = QtWidgets.QVBoxLayout(main_zone)
        mz_layout.setContentsMargins(14, 12, 14, 12)
        mz_layout.setSpacing(10)

        self.top_bar = QtWidgets.QFrame()
        self.top_bar.setFixedHeight(48)
        tb_layout = QtWidgets.QHBoxLayout(self.top_bar)
        tb_layout.setContentsMargins(10, 0, 10, 0)
        tb_layout.setSpacing(8)

        self.btn_step = QtWidgets.QPushButton("Шаг")
        self.btn_step.setFixedHeight(30)
        self.btn_step.clicked.connect(self.do_step)
        tb_layout.addWidget(self.btn_step)

        self.btn_run = QtWidgets.QPushButton("Пуск")
        self.btn_run.setFixedHeight(30)
        self.btn_run.clicked.connect(self.toggle_run)
        tb_layout.addWidget(self.btn_run)

        self.btn_reset = QtWidgets.QPushButton("Сброс")
        self.btn_reset.setFixedHeight(30)
        self.btn_reset.clicked.connect(self.do_reset)
        tb_layout.addWidget(self.btn_reset)

        self.lbl_spd = QtWidgets.QLabel("Темп:")
        tb_layout.addWidget(self.lbl_spd)

        self.speed_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.speed_slider.setRange(1, 60)
        self.speed_slider.setValue(18)
        self.speed_slider.setFixedWidth(85)
        self.speed_slider.valueChanged.connect(self._on_speed_change)
        tb_layout.addWidget(self.speed_slider)

        self.rom_combo = QtWidgets.QComboBox()
        self.rom_combo.setFixedHeight(28)
        self.rom_combo.addItems([
            "sw/task3_merge.hex",
            "sw/task4_uart_echo.hex",
            "sw/task5_catch_drop.hex",
        ])
        self.rom_combo.currentTextChanged.connect(self._on_rom_change)
        tb_layout.addWidget(self.rom_combo)

        tb_layout.addStretch()

        self.clock_badge = CycleBadge(self.theme)
        tb_layout.addWidget(self.clock_badge)

        self.tb_pc_badge = QtWidgets.QLabel("PC: 0x0000")
        self.tb_instr_badge = QtWidgets.QLabel("NOP")
        tb_layout.addWidget(self.tb_pc_badge)
        tb_layout.addWidget(self.tb_instr_badge)

        mz_layout.addWidget(self.top_bar)

        self.stack = QtWidgets.QStackedWidget()
        mz_layout.addWidget(self.stack)

        self._build_view_core()
        self._build_view_waveform()
        self._build_view_asm_ide()
        self._build_view_ram()
        self._build_view_tasks()
        self._build_view_isa()

        root_layout.addWidget(main_zone)
        self.switch_section(0)

    def _apply_theme(self, key):
        self.theme_key = key
        t = THEMES[key]
        self.theme = t
        self.canvas.set_theme(t)
        self.clock_badge.set_theme(t)
        self.datapath_vis.set_theme(t)
        self.wave_widget.set_theme(t)
        self.uart_osc.set_theme(t)
        self.game_matrix.set_theme(t)
        self.rand_hist.set_theme(t)

        for fc in (self.flag_z, self.flag_n, self.flag_c, self.flag_v):
            fc.set_theme(t)
        for rc in self.reg_cells:
            rc.set_theme(t)

        self.setStyleSheet(f"""
            QWidget {{ color: {t['text']}; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial; }}
            QFrame#card, QFrame#sub_card {{
                background: {t['surface']};
                border: 1px solid {t['border']};
                border-radius: 8px;
            }}
            QFrame#inner_card {{
                background: {t['surface_alt']};
                border: 1px solid {t['border']};
                border-radius: 6px;
            }}
            QLabel {{ border: none; background: transparent; color: {t['text']}; }}
            QLabel#muted {{ color: {t['muted']}; }}
            QLineEdit, QPlainTextEdit, QComboBox {{
                background: {t['surface_alt']};
                color: {t['text']};
                border: 1px solid {t['border']};
                border-radius: 6px;
                padding: 4px 8px;
            }}
            QTableWidget {{
                background: {t['surface']};
                color: {t['text']};
                border: 1px solid {t['border']};
                border-radius: 6px;
                gridline-color: {t['border']};
                font-family: Menlo, Consolas;
                font-size: 11px;
            }}
            QHeaderView::section {{
                background: {t['surface_alt']};
                color: {t['muted']};
                border: none;
                border-bottom: 1px solid {t['border']};
                padding: 5px;
                font-weight: 600;
            }}
            QPushButton#primary {{
                background: {t['accent']}; color: #FFFFFF; border: none;
                border-radius: 6px; padding: 0 14px; font-weight: 600;
            }}
            QPushButton#primary:hover {{ background: {t['accent_hover']}; }}
            QPushButton#secondary {{
                background: {t['surface_alt']}; color: {t['text']};
                border: 1px solid {t['border']}; border-radius: 6px; padding: 0 12px;
            }}
            QPushButton#secondary:hover {{ border-color: {t['accent']}; }}
        """)

        self.sidebar.setStyleSheet(
            f"QFrame {{ background: {t['surface']}; border-right: 1px solid {t['border']}; }}"
        )
        self.side_title.setStyleSheet(f"color: {t['text']}; font-size: 16px; font-weight: 700; border: none;")
        self.side_sub.setStyleSheet(f"color: {t['muted']}; font-size: 11px; border: none; margin-bottom: 6px;")
        self.theme_lbl.setStyleSheet(f"color: {t['muted']}; font-size: 11px; border: none;")
        self.top_bar.setStyleSheet(
            f"QFrame {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 8px; }}"
        )
        self.btn_step.setObjectName("primary")
        self.btn_run.setObjectName("secondary")
        self.btn_reset.setObjectName("secondary")
        self.btn_exit.setObjectName("secondary")
        self.lbl_spd.setStyleSheet(f"color: {t['muted']}; font-size: 11px;")
        self.tb_pc_badge.setStyleSheet(
            f"background: {t['surface_alt']}; color: {t['text']}; font-family: Menlo; font-weight: 600; "
            f"font-size: 11px; padding: 4px 10px; border: 1px solid {t['border']}; border-radius: 6px;"
        )
        self.tb_instr_badge.setStyleSheet(
            f"background: {t['surface_alt']}; color: {t['accent']}; font-family: Menlo; font-weight: 600; "
            f"font-size: 11px; padding: 4px 10px; border: 1px solid {t['border']}; border-radius: 6px;"
        )
        self.switch_section(self.stack.currentIndex())
        self._switch_task_sub(self.task_sub_stack.currentIndex())

    def switch_section(self, idx):
        self.stack.setCurrentIndex(idx)
        t = self.theme
        for i, btn in enumerate(self.nav_btns):
            is_act = (i == idx)
            btn.setChecked(is_act)
            if is_act:
                btn.setStyleSheet(
                    f"QPushButton {{ background: {t['accent']}; color: #FFFFFF; border: none; "
                    f"border-radius: 6px; font-weight: 600; font-size: 12px; text-align: left; padding-left: 12px; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ background: transparent; color: {t['muted']}; border: none; "
                    f"border-radius: 6px; font-size: 12px; text-align: left; padding-left: 12px; }}"
                    f"QPushButton:hover {{ background: {t['surface_alt']}; color: {t['text']}; }}"
                )

    # -------------------------------------------------------------------------
    # ЭКРАН 1: ОТЛАДЧИК ЯДРА + ЖИВОЙ ТРАКТ ДАННЫХ
    # -------------------------------------------------------------------------
    def _build_view_core(self):
        page = QtWidgets.QWidget()
        root = QtWidgets.QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        self.datapath_vis = DatapathVisualizer(self.theme)
        root.addWidget(self.datapath_vis)

        cols = QtWidgets.QHBoxLayout()
        cols.setSpacing(12)

        pipe_box = QtWidgets.QFrame()
        pipe_box.setObjectName("card")
        pb_layout = QtWidgets.QVBoxLayout(pipe_box)
        pb_layout.setContentsMargins(12, 10, 12, 10)
        pb_layout.setSpacing(8)

        h_pipe = QtWidgets.QLabel("Состояние тракта на текущем такте")
        h_pipe.setStyleSheet("font-size: 13px; font-weight: 700;")
        pb_layout.addWidget(h_pipe)

        # Инструкция
        c_fetch = QtWidgets.QFrame()
        c_fetch.setObjectName("inner_card")
        cf_l = QtWidgets.QGridLayout(c_fetch)
        cf_l.setContentsMargins(10, 8, 10, 8)
        self.val_pc = QtWidgets.QLabel("0x0000")
        self.val_word = QtWidgets.QLabel("0x00000000")
        self.val_disasm = QtWidgets.QLabel("NOP")
        self.val_format = QtWidgets.QLabel("R-тип")
        for r, (cap, lbl) in enumerate([
            ("PC:", self.val_pc), ("Машинное слово:", self.val_word),
            ("Инструкция:", self.val_disasm), ("Формат:", self.val_format),
        ]):
            kl = QtWidgets.QLabel(cap)
            kl.setObjectName("muted")
            lbl.setStyleSheet("font-family: Menlo, Consolas; font-size: 11px;")
            cf_l.addWidget(kl, r, 0)
            cf_l.addWidget(lbl, r, 1)
        pb_layout.addWidget(c_fetch)

        # АЛУ + Флаги
        c_alu = QtWidgets.QFrame()
        c_alu.setObjectName("inner_card")
        ca_l = QtWidgets.QVBoxLayout(c_alu)
        ca_l.setContentsMargins(10, 8, 10, 8)
        row_alu = QtWidgets.QHBoxLayout()
        la = QtWidgets.QLabel("Выход АЛУ (alu_res):")
        la.setObjectName("muted")
        self.val_alu_res = QtWidgets.QLabel("0x00000000")
        self.val_alu_res.setStyleSheet("font-family: Menlo, Consolas; font-weight: 700; font-size: 12px;")
        row_alu.addWidget(la)
        row_alu.addWidget(self.val_alu_res)
        row_alu.addStretch()
        ca_l.addLayout(row_alu)

        f_box = QtWidgets.QHBoxLayout()
        self.flag_z = FlagIndicator("Z", self.theme)
        self.flag_n = FlagIndicator("N", self.theme)
        self.flag_c = FlagIndicator("C", self.theme)
        self.flag_v = FlagIndicator("V", self.theme)
        for fc in (self.flag_z, self.flag_n, self.flag_c, self.flag_v):
            f_box.addWidget(fc)
        f_box.addStretch()
        ca_l.addLayout(f_box)
        pb_layout.addWidget(c_alu)

        # Шина памяти
        c_mem = QtWidgets.QFrame()
        c_mem.setObjectName("inner_card")
        cm_l = QtWidgets.QGridLayout(c_mem)
        cm_l.setContentsMargins(10, 8, 10, 8)
        self.val_mem_addr = QtWidgets.QLabel("0x0000")
        self.val_mem_we = QtWidgets.QLabel("Чтение")
        self.val_mem_data = QtWidgets.QLabel("0x00000000")
        for r, (cap, lbl) in enumerate([
            ("Адрес шины:", self.val_mem_addr), ("Режим:", self.val_mem_we), ("Данные:", self.val_mem_data),
        ]):
            kl = QtWidgets.QLabel(cap)
            kl.setObjectName("muted")
            lbl.setStyleSheet("font-family: Menlo, Consolas; font-size: 11px;")
            cm_l.addWidget(kl, r, 0)
            cm_l.addWidget(lbl, r, 1)
        pb_layout.addWidget(c_mem)
        pb_layout.addStretch()
        cols.addWidget(pipe_box, 46)

        rf_box = QtWidgets.QFrame()
        rf_box.setObjectName("card")
        rf_layout = QtWidgets.QVBoxLayout(rf_box)
        rf_layout.setContentsMargins(12, 10, 12, 10)
        h_rf = QtWidgets.QLabel("Регистровый файл (R0..R15, R0 = 0)")
        h_rf.setStyleSheet("font-size: 13px; font-weight: 700;")
        rf_layout.addWidget(h_rf)

        grid_rf = QtWidgets.QGridLayout()
        grid_rf.setSpacing(6)
        self.reg_cells = []
        for i in range(16):
            cell = RegisterCell(i, self.theme)
            grid_rf.addWidget(cell, i // 4, i % 4)
            self.reg_cells.append(cell)
        rf_layout.addLayout(grid_rf)
        rf_layout.addStretch()
        cols.addWidget(rf_box, 54)

        root.addLayout(cols, 1)
        self.stack.addWidget(page)

    # -------------------------------------------------------------------------
    # ЭКРАН 2: ОСЦИЛЛОГРАФ ВРЕМЕННЫХ ДИАГРАММ
    # -------------------------------------------------------------------------
    def _build_view_waveform(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        bar = QtWidgets.QFrame()
        bar.setObjectName("card")
        bar.setFixedHeight(44)
        bl = QtWidgets.QHBoxLayout(bar)
        bl.setContentsMargins(10, 0, 10, 0)

        b_cap = QtWidgets.QPushButton("Собрать 24 такта")
        b_cap.setObjectName("primary")
        b_cap.setFixedHeight(28)
        b_cap.clicked.connect(self._capture_wave_burst)
        bl.addWidget(b_cap)

        b_clr = QtWidgets.QPushButton("Очистить")
        b_clr.setObjectName("secondary")
        b_clr.setFixedHeight(28)
        b_clr.clicked.connect(self._clear_wave_history)
        bl.addWidget(b_clr)

        bl.addWidget(QtWidgets.QLabel("Масштаб:"))
        z_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        z_slider.setRange(36, 100)
        z_slider.setValue(54)
        z_slider.setFixedWidth(120)
        z_slider.valueChanged.connect(lambda v: self.wave_widget.set_zoom(v))
        bl.addWidget(z_slider)
        bl.addStretch()

        b_exp = QtWidgets.QPushButton("Экспорт PNG")
        b_exp.setObjectName("secondary")
        b_exp.setFixedHeight(28)
        b_exp.clicked.connect(self._export_wave_png)
        bl.addWidget(b_exp)

        layout.addWidget(bar)
        self.wave_widget = WaveformWidget(self.theme)
        layout.addWidget(self.wave_widget, 1)
        self.stack.addWidget(page)

    def _capture_wave_burst(self):
        if not self.sim:
            return
        for _ in range(24):
            t = self.sim.step()
            self._update_telemetry(t)
            if t and t["halted"]:
                break

    def _clear_wave_history(self):
        self.wave_history.clear()
        self.wave_widget.set_history(self.wave_history)

    def _export_wave_png(self):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Сохранить осциллограмму", "waveform.png", "PNG (*.png)")
        if path:
            self.wave_widget.grab().save(path)

    # -------------------------------------------------------------------------
    # ЭКРАН 3: АССЕМБЛЕР IDE
    # -------------------------------------------------------------------------
    def _build_view_asm_ide(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        bar = QtWidgets.QFrame()
        bar.setObjectName("card")
        bar.setFixedHeight(44)
        bl = QtWidgets.QHBoxLayout(bar)
        bl.setContentsMargins(10, 0, 10, 0)

        self.ide_tpl_combo = QtWidgets.QComboBox()
        self.ide_tpl_combo.setFixedHeight(28)
        self.ide_tpl_combo.addItems([
            "sw/task4_uart_echo.asm",
            "sw/task5_catch_drop.asm",
            "sw/tests/task3_ref.asm",
        ])
        self.ide_tpl_combo.currentTextChanged.connect(self._ide_load_template)
        bl.addWidget(self.ide_tpl_combo)

        b_asm = QtWidgets.QPushButton("Собрать и прошить в ROM")
        b_asm.setObjectName("primary")
        b_asm.setFixedHeight(28)
        b_asm.clicked.connect(self._ide_compile_and_flash)
        bl.addWidget(b_asm)

        self.ide_status = QtWidgets.QLabel("Готов к сборке.")
        self.ide_status.setObjectName("muted")
        bl.addWidget(self.ide_status)
        bl.addStretch()
        layout.addWidget(bar)

        split = QtWidgets.QHBoxLayout()
        split.setSpacing(10)

        self.ide_editor = QtWidgets.QPlainTextEdit()
        self.ide_editor.setStyleSheet("font-family: Menlo, Consolas; font-size: 11px;")
        split.addWidget(self.ide_editor, 52)

        tabs = QtWidgets.QTabWidget()
        self.ide_listing_tbl = QtWidgets.QTableWidget(0, 3)
        self.ide_listing_tbl.setHorizontalHeaderLabels(["PC", "HEX", "Инструкция"])
        self.ide_listing_tbl.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.ide_listing_tbl.verticalHeader().setVisible(False)
        tabs.addTab(self.ide_listing_tbl, "Листинг")

        self.ide_sym_tbl = QtWidgets.QTableWidget(0, 2)
        self.ide_sym_tbl.setHorizontalHeaderLabels(["Метка", "Адрес"])
        self.ide_sym_tbl.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.ide_sym_tbl.verticalHeader().setVisible(False)
        tabs.addTab(self.ide_sym_tbl, "Метки")

        self.ide_macro_tbl = QtWidgets.QTableWidget(0, 3)
        self.ide_macro_tbl.setHorizontalHeaderLabels(["Макрос", "Параметры", "Строк"])
        self.ide_macro_tbl.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.ide_macro_tbl.verticalHeader().setVisible(False)
        tabs.addTab(self.ide_macro_tbl, "Макросы")

        split.addWidget(tabs, 48)
        layout.addLayout(split, 1)

        self._ide_load_template(self.ide_tpl_combo.currentText())
        self.stack.addWidget(page)

    def _ide_load_template(self, path):
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                self.ide_editor.setPlainText(f.read())

    def _ide_compile_and_flash(self):
        src = self.ide_editor.toPlainText()
        try:
            words, syms, macros, listing = risc_asm.assemble_with_meta(src)
            max_addr = max(words.keys()) if words else 0
            out_hex = os.path.join(tempfile.gettempdir(), "risc32_ide_rom.hex")
            with open(out_hex, "w", encoding="utf-8") as f:
                for addr in range(max_addr + 1):
                    f.write(f"{words.get(addr, 0):08X}\n")

            self.ide_listing_tbl.setRowCount(len(listing))
            for i, row in enumerate(listing):
                for c, v in enumerate((f"0x{row['pc']:03X}", row["hex"], row["source"])):
                    self.ide_listing_tbl.setItem(i, c, QtWidgets.QTableWidgetItem(v))

            sym_items = sorted(syms.items(), key=lambda x: x[1])
            self.ide_sym_tbl.setRowCount(len(sym_items))
            for i, (k, v) in enumerate(sym_items):
                self.ide_sym_tbl.setItem(i, 0, QtWidgets.QTableWidgetItem(k))
                self.ide_sym_tbl.setItem(i, 1, QtWidgets.QTableWidgetItem(f"0x{v:03X} ({v})"))

            m_items = sorted(macros.items())
            self.ide_macro_tbl.setRowCount(len(m_items))
            for i, (mname, minfo) in enumerate(m_items):
                self.ide_macro_tbl.setItem(i, 0, QtWidgets.QTableWidgetItem(mname))
                self.ide_macro_tbl.setItem(i, 1, QtWidgets.QTableWidgetItem(", ".join(minfo["params"]) or "—"))
                self.ide_macro_tbl.setItem(i, 2, QtWidgets.QTableWidgetItem(str(len(minfo["body"]))))

            if self.sim:
                self.sim.load_rom(out_hex)
                self.prev_regs = [0] * 16
                self.wave_history.clear()
                self._update_telemetry(self.sim.latest_tick)

            self.ide_status.setText(f"Собрано {len(words)} слов, меток: {len(syms)}, макросов: {len(macros)}.")
            self.ide_status.setStyleSheet(f"color: {self.theme['green']}; font-weight: 600;")
        except Exception as exc:
            self.ide_status.setText(f"Ошибка: {exc}")
            self.ide_status.setStyleSheet(f"color: {self.theme['red']}; font-weight: 600;")

    # -------------------------------------------------------------------------
    # ЭКРАН 4: ПАМЯТЬ ДАННЫХ RAM
    # -------------------------------------------------------------------------
    def _build_view_ram(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        top_ram = QtWidgets.QFrame()
        top_ram.setObjectName("card")
        top_ram.setFixedHeight(42)
        tr_l = QtWidgets.QHBoxLayout(top_ram)
        tr_l.setContentsMargins(10, 0, 10, 0)
        tr_l.addWidget(QtWidgets.QLabel("Переход:"))

        for name, addr in [("0x0010 (A)", 0x10), ("0x0018 (B)", 0x18), ("0x0020 (C)", 0x20), ("0x0050 (Игра)", 0x50)]:
            jb = QtWidgets.QPushButton(name)
            jb.setObjectName("secondary")
            jb.setFixedHeight(26)
            jb.clicked.connect(lambda ch, a=addr: self._jump_ram(a))
            tr_l.addWidget(jb)

        tr_l.addStretch()
        b_ref = QtWidgets.QPushButton("Обновить")
        b_ref.setObjectName("primary")
        b_ref.setFixedHeight(26)
        b_ref.clicked.connect(self._refresh_ram)
        tr_l.addWidget(b_ref)
        layout.addWidget(top_ram)

        self.ram_table = QtWidgets.QTableWidget(32, 7)
        self.ram_table.setHorizontalHeaderLabels(["Адрес", "+0", "+1", "+2", "+3", "Десятичные", "Область"])
        self.ram_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.ram_table.verticalHeader().setVisible(False)
        layout.addWidget(self.ram_table)

        self._refresh_ram()
        self.stack.addWidget(page)

    def _jump_ram(self, target_addr):
        row = target_addr // 4
        if row < self.ram_table.rowCount():
            self.ram_table.scrollToItem(self.ram_table.item(row, 0), QtWidgets.QAbstractItemView.ScrollHint.PositionAtCenter)
            self.ram_table.selectRow(row)

    def _get_ram_zone(self, addr):
        if addr < 0x10:
            return "Системная область"
        if 0x10 <= addr < 0x18:
            return "Массив A (Задача 24)"
        if 0x18 <= addr < 0x20:
            return "Массив B (Задача 24)"
        if 0x20 <= addr < 0x30:
            return "Результат слияния C (Задача 24)"
        if 0x50 <= addr < 0x60:
            return "Состояние игры (Задача 8)"
        return "Память данных"

    def _refresh_ram(self):
        ram_data = self.sim.dump_ram(0, 128) if self.sim else {}
        for row, base in enumerate(range(0, 128, 4)):
            vs = [ram_data.get(base + k, 0) for k in range(4)]
            vals = [f"0x{base:04X}"] + [f"0x{v:08X}" for v in vs] + [", ".join(str(v) for v in vs), self._get_ram_zone(base)]
            for col, text in enumerate(vals):
                it = QtWidgets.QTableWidgetItem(text)
                it.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter if col < 5 else QtCore.Qt.AlignmentFlag.AlignVCenter)
                if 1 <= col <= 4 and vs[col - 1] != 0:
                    it.setForeground(QtGui.QColor(self.theme["accent"]))
                self.ram_table.setItem(row, col, it)

    # -------------------------------------------------------------------------
    # ЭКРАН 5: ТРИ ЗАДАЧИ ВАРИАНТА №20
    # -------------------------------------------------------------------------
    def _build_view_tasks(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        sub_bar = QtWidgets.QFrame()
        sub_bar.setObjectName("card")
        sub_bar.setFixedHeight(40)
        sb_l = QtWidgets.QHBoxLayout(sub_bar)
        sb_l.setContentsMargins(8, 0, 8, 0)
        sb_l.setSpacing(6)

        self.task_sub_btns = []
        for name, idx in [
            ("Оценка «3»: Слияние массивов (№24)", 0),
            ("Оценка «4»: UART Эхо-терминал (№13)", 1),
            ("Оценка «5»: Ловец капель LED 8x8 (№8)", 2),
        ]:
            b = QtWidgets.QPushButton(name)
            b.setCheckable(True)
            b.setFixedHeight(28)
            b.clicked.connect(lambda ch, i=idx: self._switch_task_sub(i))
            sb_l.addWidget(b)
            self.task_sub_btns.append(b)
        sb_l.addStretch()
        layout.addWidget(sub_bar)

        self.task_sub_stack = QtWidgets.QStackedWidget()
        layout.addWidget(self.task_sub_stack, 1)

        self._build_sub_merge()
        self._build_sub_uart()
        self._build_sub_game()
        self._switch_task_sub(0)
        self.stack.addWidget(page)

    def _switch_task_sub(self, idx):
        self.task_sub_stack.setCurrentIndex(idx)
        t = self.theme
        for i, b in enumerate(self.task_sub_btns):
            act = (i == idx)
            b.setChecked(act)
            if act:
                b.setStyleSheet(
                    f"QPushButton {{ background: {t['accent']}; color: #FFFFFF; border: none; "
                    f"border-radius: 5px; font-weight: 600; font-size: 11px; padding: 0 10px; }}"
                )
            else:
                b.setStyleSheet(
                    f"QPushButton {{ background: transparent; color: {t['muted']}; border: none; "
                    f"border-radius: 5px; font-size: 11px; padding: 0 10px; }}"
                )

    def _build_sub_merge(self):
        w = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        card = QtWidgets.QFrame()
        card.setObjectName("card")
        c_l = QtWidgets.QVBoxLayout(card)
        c_l.setContentsMargins(12, 10, 12, 10)
        c_l.addWidget(QtWidgets.QLabel("Задача №24: Слияние двух отсортированных массивов (машинный код)"))

        form_f = QtWidgets.QHBoxLayout()
        self.in_arr_a = QtWidgets.QLineEdit("1, 4, 5, 9, 15")
        self.in_arr_b = QtWidgets.QLineEdit("2, 3, 8, 12, 20")
        fl = QtWidgets.QVBoxLayout()
        fl.addWidget(QtWidgets.QLabel("Массив A (5 чисел, 0x0010):"))
        fl.addWidget(self.in_arr_a)
        fr = QtWidgets.QVBoxLayout()
        fr.addWidget(QtWidgets.QLabel("Массив B (5 чисел, 0x0018):"))
        fr.addWidget(self.in_arr_b)
        form_f.addLayout(fl)
        form_f.addLayout(fr)
        c_l.addLayout(form_f)

        btn_box = QtWidgets.QHBoxLayout()
        b_rnd = QtWidgets.QPushButton("Случайные массивы")
        b_rnd.setObjectName("secondary")
        b_rnd.setFixedHeight(30)
        b_rnd.clicked.connect(self._merge_randomize)
        btn_box.addWidget(b_rnd)

        b_exec = QtWidgets.QPushButton("Запустить на Verilog-ядре")
        b_exec.setObjectName("primary")
        b_exec.setFixedHeight(30)
        b_exec.clicked.connect(self._gui_exec_merge)
        btn_box.addWidget(b_exec)
        btn_box.addStretch()
        c_l.addLayout(btn_box)

        self.merge_status_lbl = QtWidgets.QLabel("Готов к запуску.")
        self.merge_status_lbl.setObjectName("muted")
        c_l.addWidget(self.merge_status_lbl)
        layout.addWidget(card)

        self.merge_table = QtWidgets.QTableWidget(10, 7)
        self.merge_table.setHorizontalHeaderLabels(["Индекс", "Адрес", "Массив A", "Массив B", "RAM Результат", "Эталон", "Статус"])
        self.merge_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.merge_table.verticalHeader().setVisible(False)
        layout.addWidget(self.merge_table)
        self.task_sub_stack.addWidget(w)

    def _merge_randomize(self):
        a = sorted(random.sample(range(1, 60), 5))
        b = sorted(random.sample(range(1, 60), 5))
        self.in_arr_a.setText(", ".join(str(x) for x in a))
        self.in_arr_b.setText(", ".join(str(x) for x in b))
        self.merge_status_lbl.setText(f"Сгенерированы массивы: A={a}, B={b}")

    def _gui_exec_merge(self):
        try:
            a_vals = sorted([int(x.strip()) for x in self.in_arr_a.text().split(",") if x.strip()])
            b_vals = sorted([int(x.strip()) for x in self.in_arr_b.text().split(",") if x.strip()])
            if len(a_vals) != 5 or len(b_vals) != 5:
                self.merge_status_lbl.setText("Ошибка: требуется ровно по 5 целых чисел в каждом массиве")
                self.merge_status_lbl.setStyleSheet(f"color: {self.theme['red']};")
                return

            self.sim.load_rom("sw/task3_merge.hex")
            for i in range(5):
                self.sim.write_ram(0x10 + i, a_vals[i])
                self.sim.write_ram(0x18 + i, b_vals[i])

            tick = self.sim.run_ticks(200)
            elapsed = tick["cycles"] if tick else 0
            gold = sorted(a_vals + b_vals)
            all_ok = True

            for i in range(10):
                val = self.sim.read_ram(0x20 + i)
                g = gold[i]
                ok = (val == g)
                if not ok:
                    all_ok = False
                row_vals = [str(i), f"0x{0x20 + i:04X}", str(a_vals[i]) if i < 5 else "—",
                            str(b_vals[i - 5]) if i >= 5 else "—", str(val), str(g), "OK" if ok else "FAIL"]
                for col, text in enumerate(row_vals):
                    it = QtWidgets.QTableWidgetItem(text)
                    it.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                    if col == 6:
                        it.setForeground(QtGui.QColor(self.theme["green"] if ok else self.theme["red"]))
                    self.merge_table.setItem(i, col, it)

            if all_ok:
                self.merge_status_lbl.setText(f"Выполнено аппаратно за {elapsed} тактов. Результат совпадает с эталоном.")
                self.merge_status_lbl.setStyleSheet(f"color: {self.theme['green']}; font-weight: 600;")
            else:
                self.merge_status_lbl.setText("Ошибка: несовпадение результата в RAM с эталоном.")
                self.merge_status_lbl.setStyleSheet(f"color: {self.theme['red']}; font-weight: 600;")

            self._refresh_ram()
            if self.sim.latest_tick:
                self._update_telemetry(self.sim.latest_tick)
        except Exception as exc:
            self.merge_status_lbl.setText(f"Ошибка: {exc}")
            self.merge_status_lbl.setStyleSheet(f"color: {self.theme['red']};")

    def _build_sub_uart(self):
        w = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        card = QtWidgets.QFrame()
        card.setObjectName("card")
        c_l = QtWidgets.QVBoxLayout(card)
        c_l.setContentsMargins(12, 10, 12, 10)
        c_l.addWidget(QtWidgets.QLabel("Задача №13: Аппаратный UART эхо-терминал (CFG_SWITCHES 0x100F)"))

        row_f = QtWidgets.QHBoxLayout()
        self.uart_input = QtWidgets.QLineEdit("Hello, IU5-51B!")
        self.uart_mode_combo = QtWidgets.QComboBox()
        self.uart_mode_combo.setFixedHeight(30)
        self.uart_mode_combo.addItem("Режим 0: Верхний регистр (a..z -> A..Z)", "upper")
        self.uart_mode_combo.addItem("Режим 1: Нижний регистр (A..Z -> a..z)", "lower")
        self.uart_mode_combo.addItem("Режим 2: Инверсия регистра", "invert")
        self.uart_mode_combo.addItem("Режим 3: Прозрачное эхо (RAW)", "raw")
        self.uart_mode_combo.addItem("Режим 4: Шифр Цезаря (+3)", "caesar")

        b_send = QtWidgets.QPushButton("Передать по UART (Verilog)")
        b_send.setObjectName("primary")
        b_send.setFixedHeight(30)
        b_send.clicked.connect(self._gui_exec_uart)

        row_f.addWidget(self.uart_input, 45)
        row_f.addWidget(self.uart_mode_combo, 35)
        row_f.addWidget(b_send, 20)
        c_l.addLayout(row_f)

        self.uart_status_lbl = QtWidgets.QLabel("Готов к передаче по последовательной шине UART.")
        self.uart_status_lbl.setObjectName("muted")
        c_l.addWidget(self.uart_status_lbl)
        layout.addWidget(card)

        self.uart_osc = UartOscilloscopeWidget(self.theme)
        layout.addWidget(self.uart_osc)

        self.uart_table = QtWidgets.QTableWidget(0, 6)
        self.uart_table.setHorizontalHeaderLabels(["№", "TX (Хост -> SoC)", "Hex TX", "RX (SoC -> Хост)", "Hex RX", "Такты"])
        self.uart_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.uart_table.verticalHeader().setVisible(False)
        self.uart_table.currentCellChanged.connect(self._on_uart_row_selected)
        layout.addWidget(self.uart_table, 1)
        self.task_sub_stack.addWidget(w)

    def _on_uart_row_selected(self, row, *_):
        if 0 <= row < len(self.uart_records):
            tx_b, rx_b, _ = self.uart_records[row]
            self.uart_osc.set_bytes(tx_b, rx_b)

    def _gui_exec_uart(self):
        text = self.uart_input.text()
        if not text:
            return
        mode = self.uart_mode_combo.currentData()
        try:
            if self.uart_sim is None:
                self.uart_sim = UartHardwareSim()
            records = self.uart_sim.transceive(text, mode=mode)
            self.uart_records = records
            self.uart_table.setRowCount(len(records))
            for idx, (tx_b, rx_b, cyc) in enumerate(records):
                vals = [str(idx + 1), repr(chr(tx_b)), f"0x{tx_b:02X}", repr(chr(rx_b)), f"0x{rx_b:02X}", str(cyc)]
                for col, v in enumerate(vals):
                    it = QtWidgets.QTableWidgetItem(v)
                    it.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                    if col == 3:
                        it.setForeground(QtGui.QColor(self.theme["green"]))
                    self.uart_table.setItem(idx, col, it)
            if records:
                self.uart_osc.set_bytes(records[-1][0], records[-1][1])
            out_str = "".join(chr(r) for _, r, _ in records)
            self.uart_status_lbl.setText(f'Принято от SoC ({len(records)} байт): "{out_str}"')
            self.uart_status_lbl.setStyleSheet(f"color: {self.theme['green']}; font-weight: 600;")
        except Exception as exc:
            self.uart_status_lbl.setText(f"Ошибка UART-симуляции: {exc}")
            self.uart_status_lbl.setStyleSheet(f"color: {self.theme['red']};")

    def _create_hud_card(self, title, default_val, color_key):
        card = QtWidgets.QFrame()
        card.setObjectName("inner_card")
        lay = QtWidgets.QVBoxLayout(card)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(2)
        t_lbl = QtWidgets.QLabel(title)
        t_lbl.setObjectName("muted")
        t_lbl.setStyleSheet("font-size: 9px; font-weight: 700;")
        v_lbl = QtWidgets.QLabel(default_val)
        v_lbl.setObjectName("hud_val")
        v_lbl.setStyleSheet("font-family: Menlo, Consolas; font-size: 16px; font-weight: 700;")
        lay.addWidget(t_lbl)
        lay.addWidget(v_lbl)
        return card, v_lbl

    def _build_sub_game(self):
        w = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        hdr = QtWidgets.QFrame()
        hdr.setObjectName("card")
        hdr.setFixedHeight(42)
        hl = QtWidgets.QHBoxLayout(hdr)
        hl.setContentsMargins(12, 0, 12, 0)
        hl.addWidget(QtWidgets.QLabel("Задача №8: Интерактивная игра «Ловец капель» (Catch the Drop)"))
        hl.addStretch()
        self.game_state_badge = QtWidgets.QLabel("ОЖИДАНИЕ")
        self.game_state_badge.setStyleSheet("font-family: Menlo; font-weight: 700; font-size: 11px;")
        hl.addWidget(self.game_state_badge)
        layout.addWidget(hdr)

        body = QtWidgets.QHBoxLayout()
        body.setSpacing(12)

        # Левая колонка: LED 8x8 и кнопки
        left_box = QtWidgets.QFrame()
        left_box.setObjectName("card")
        lb_l = QtWidgets.QVBoxLayout(left_box)
        lb_l.setContentsMargins(10, 10, 10, 10)
        lb_l.setSpacing(8)

        self.game_matrix = LedMatrixWidget(self.theme)
        lb_l.addWidget(self.game_matrix, 1, QtCore.Qt.AlignmentFlag.AlignCenter)

        ctrl_bar = QtWidgets.QHBoxLayout()
        b_left = QtWidgets.QPushButton("◀ Влево (A)")
        b_left.setObjectName("primary")
        b_left.setFixedHeight(32)
        b_left.clicked.connect(lambda: self._game_send_cmd(1))
        b_right = QtWidgets.QPushButton("Вправо (D) ▶")
        b_right.setObjectName("primary")
        b_right.setFixedHeight(32)
        b_right.clicked.connect(lambda: self._game_send_cmd(2))
        ctrl_bar.addWidget(b_left)
        ctrl_bar.addWidget(b_right)
        lb_l.addLayout(ctrl_bar)

        aux_bar = QtWidgets.QHBoxLayout()
        self.btn_game_toggle = QtWidgets.QPushButton("Пуск")
        self.btn_game_toggle.setObjectName("primary")
        self.btn_game_toggle.setFixedHeight(28)
        self.btn_game_toggle.clicked.connect(self._game_toggle_play)

        self.btn_game_pause = QtWidgets.QPushButton("Пауза")
        self.btn_game_pause.setObjectName("secondary")
        self.btn_game_pause.setFixedHeight(28)
        self.btn_game_pause.setEnabled(False)
        self.btn_game_pause.clicked.connect(self._game_toggle_pause)

        self.btn_game_reset = QtWidgets.QPushButton("Сброс (R)")
        self.btn_game_reset.setObjectName("secondary")
        self.btn_game_reset.setFixedHeight(28)
        self.btn_game_reset.clicked.connect(lambda: self._game_send_cmd(4))

        aux_bar.addWidget(self.btn_game_toggle)
        aux_bar.addWidget(self.btn_game_pause)
        aux_bar.addWidget(self.btn_game_reset)
        lb_l.addLayout(aux_bar)
        body.addWidget(left_box, 44)

        # Правая колонка: HUD, DIP-переключатели, гистограмма LFSR
        right_box = QtWidgets.QFrame()
        right_box.setObjectName("card")
        rb_l = QtWidgets.QVBoxLayout(right_box)
        rb_l.setContentsMargins(10, 10, 10, 10)
        rb_l.setSpacing(8)

        hud_grid = QtWidgets.QGridLayout()
        hud_grid.setSpacing(6)
        c1, self.hud_score_val = self._create_hud_card("ОЧКИ", "0", "green")
        c2, self.hud_best_val = self._create_hud_card("РЕКОРД", "0", "accent")
        c3, self.hud_miss_val = self._create_hud_card("ПРОМАХИ", "0 / 5", "red")
        c4, self.hud_lvl_val = self._create_hud_card("УРОВЕНЬ", "1", "accent")
        c5, self.hud_combo_val = self._create_hud_card("КОМБО", "0", "amber")
        c6, self.hud_rand_val = self._create_hud_card("RAND_LANE", "—", "purple")
        for idx, card in enumerate((c1, c2, c3, c4, c5, c6)):
            hud_grid.addWidget(card, idx // 3, idx % 3)
        rb_l.addLayout(hud_grid)

        # Настройки FPGA (DIP-переключатели)
        cfg_frame = QtWidgets.QFrame()
        cfg_frame.setObjectName("inner_card")
        cfg_l = QtWidgets.QGridLayout(cfg_frame)
        cfg_l.setContentsMargins(8, 8, 8, 8)
        cfg_l.setSpacing(6)

        self.game_spd_combo = QtWidgets.QComboBox()
        self.game_spd_combo.addItem("Медленно (20)", 20)
        self.game_spd_combo.addItem("Нормально (10)", 10)
        self.game_spd_combo.addItem("Быстро (6)", 6)
        self.game_spd_combo.addItem("Турбо (3)", 3)
        self.game_spd_combo.setCurrentIndex(1)
        self.game_spd_combo.currentIndexChanged.connect(self._on_game_speed_changed)

        self.game_width_combo = QtWidgets.QComboBox()
        self.game_width_combo.addItem("2 пикселя (стандарт)", 2)
        self.game_width_combo.addItem("1 пиксель (хардкор)", 1)
        self.game_width_combo.addItem("3 пикселя (широкая)", 3)
        self.game_width_combo.currentIndexChanged.connect(self._on_game_dip_changed)

        self.game_miss_combo = QtWidgets.QComboBox()
        self.game_miss_combo.addItem("5 промахов", 5)
        self.game_miss_combo.addItem("3 промаха", 3)
        self.game_miss_combo.addItem("10 промахов", 10)
        self.game_miss_combo.addItem("Бесконечно", 0)
        self.game_miss_combo.currentIndexChanged.connect(self._on_game_dip_changed)

        self.led_color_combo = QtWidgets.QComboBox()
        self.led_color_combo.addItems(list(LED_PALETTES.keys()))
        self.led_color_combo.currentTextChanged.connect(self.game_matrix.set_led_color)

        cfg_l.addWidget(QtWidgets.QLabel("Скорость капель:"), 0, 0)
        cfg_l.addWidget(self.game_spd_combo, 0, 1)
        cfg_l.addWidget(QtWidgets.QLabel("Ширина корзины:"), 0, 2)
        cfg_l.addWidget(self.game_width_combo, 0, 3)
        cfg_l.addWidget(QtWidgets.QLabel("Лимит промахов:"), 1, 0)
        cfg_l.addWidget(self.game_miss_combo, 1, 1)
        cfg_l.addWidget(QtWidgets.QLabel("Цвет матрицы LED:"), 1, 2)
        cfg_l.addWidget(self.led_color_combo, 1, 3)
        rb_l.addWidget(cfg_frame)

        # Индикатор Buzzer + ускорение
        hw_bar = QtWidgets.QFrame()
        hw_bar.setObjectName("inner_card")
        hwb_l = QtWidgets.QHBoxLayout(hw_bar)
        hwb_l.setContentsMargins(8, 6, 8, 6)
        self.buzzer_lbl = QtWidgets.QLabel("Звуковой порт (0x100E): тишина")
        self.buzzer_lbl.setStyleSheet("font-size: 11px; font-weight: 600;")
        hwb_l.addWidget(self.buzzer_lbl)
        hwb_l.addStretch()
        accel_lbl = QtWidgets.QLabel("Ускорение: RAND_LANE (1 такт vs ~45 SW) + COLLISION_CHK (1 такт)")
        accel_lbl.setObjectName("muted")
        accel_lbl.setStyleSheet("font-size: 10px;")
        hwb_l.addWidget(accel_lbl)
        rb_l.addWidget(hw_bar)

        self.rand_hist = RandHistogramWidget(self.theme)
        rb_l.addWidget(self.rand_hist)

        rb_l.addStretch()
        body.addWidget(right_box, 56)
        layout.addLayout(body, 1)
        self.task_sub_stack.addWidget(w)

    def _current_game_cfg(self):
        w = self.game_width_combo.currentData()
        lim = self.game_miss_combo.currentData()
        return game_bridge.make_cfg(width=w, limit=lim)

    def _on_game_dip_changed(self, *_):
        if self.game_worker and self.game_worker.isRunning():
            self.game_worker.set_cfg(self._current_game_cfg())

    def _on_game_speed_changed(self, *_):
        if self.game_worker and self.game_worker.isRunning():
            self._stop_game_worker()
            self._start_game_worker()

    def _game_send_cmd(self, code):
        if self.game_worker and self.game_worker.isRunning():
            if code == 4:
                self.rand_hist.reset()
                self.last_seen_frame = -1
            self.game_worker.send_cmd(code)

    def _game_toggle_play(self):
        if not self.game_worker or not self.game_worker.isRunning():
            self._start_game_worker()
            self.btn_game_toggle.setText("Стоп")
            self.btn_game_pause.setEnabled(True)
            self.btn_game_pause.setText("Пауза")
            self.game_state_badge.setText("VERILOG RUNNING")
            self.game_state_badge.setStyleSheet(f"color: {self.theme['green']}; font-family: Menlo; font-weight: 700;")
        else:
            self._stop_game_worker()
            self.btn_game_toggle.setText("Пуск")
            self.btn_game_pause.setEnabled(False)
            self.game_state_badge.setText("ОСТАНОВЛЕНО")
            self.game_state_badge.setStyleSheet(f"color: {self.theme['muted']}; font-family: Menlo; font-weight: 700;")

    def _game_toggle_pause(self):
        if not self.game_worker or not self.game_worker.isRunning():
            return
        new_p = not self.game_worker.paused
        self.game_worker.set_paused(new_p)
        self.btn_game_pause.setText("Продолжить" if new_p else "Пауза")
        self.game_state_badge.setText("ПАУЗА" if new_p else "VERILOG RUNNING")

    def _start_game_worker(self):
        dt = self.game_spd_combo.currentData() or 10
        self.rand_hist.reset()
        self.last_seen_frame = -1
        self.last_spawn_tick = -1
        self.game_worker = GameSimWorker(drop_ticks=dt, sim_delay=0.035, cfg=self._current_game_cfg())
        self.game_worker.frame_ready.connect(self._on_game_frame)
        self.game_worker.error_signal.connect(self._on_game_error)
        self.game_worker.start()

    def _stop_game_worker(self):
        if self.game_worker:
            self.game_worker.stop()
            self.game_worker = None

    def _on_game_error(self, msg):
        self.game_state_badge.setText(f"ОШИБКА: {msg[:36]}")
        self.game_state_badge.setStyleSheet(f"color: {self.theme['red']}; font-weight: 700;")

    def _on_game_frame(self, st):
        self.game_matrix.set_state(st["rows"], st["basket_x"], st["game_over"])
        if st["score"] > self.high_score:
            self.high_score = st["score"]
        self.hud_score_val.setText(str(st["score"]))
        self.hud_best_val.setText(str(self.high_score))

        lim = self.game_miss_combo.currentData()
        lim_str = "∞" if lim == 0 else str(lim)
        self.hud_miss_val.setText(f"{st['misses']} / {lim_str}")
        self.hud_lvl_val.setText(str(st["level"]))
        self.hud_combo_val.setText(str(st["combo"]))
        self.hud_rand_val.setText(f"Линия {st['last_rand']}")

        # Учитываем новые капли (по появлению бита в строке 0 или изменению спавна)
        if st["rows"][0] != 0 and st["frame"] != self.last_seen_frame:
            if self.last_spawn_tick != st["frame"] and (st["frame"] - self.last_spawn_tick) >= 2:
                self.rand_hist.record_lane(st["last_rand"])
                self.last_spawn_tick = st["frame"]
        self.last_seen_frame = st["frame"]

        bz_names = {0: "тишина", 1: "ПОИМКА (+1)", 2: "ПРОМАХ!", 3: "НОВЫЙ УРОВЕНЬ!", 4: "GAME OVER!"}
        self.buzzer_lbl.setText(f"Звуковой порт (0x100E): {bz_names.get(st['buzzer'], str(st['buzzer']))}")

        if st["game_over"]:
            self.game_state_badge.setText("GAME OVER — нажмите R")
            self.game_state_badge.setStyleSheet(f"color: {self.theme['red']}; font-family: Menlo; font-weight: 700;")

    def keyPressEvent(self, event):
        if self.stack.currentIndex() == 4 and self.task_sub_stack.currentIndex() == 2:
            key = event.key()
            if key in (QtCore.Qt.Key.Key_Left, QtCore.Qt.Key.Key_A):
                self._game_send_cmd(1)
                event.accept()
                return
            if key in (QtCore.Qt.Key.Key_Right, QtCore.Qt.Key.Key_D):
                self._game_send_cmd(2)
                event.accept()
                return
            if key == QtCore.Qt.Key.Key_R:
                self._game_send_cmd(4)
                event.accept()
                return
            if key == QtCore.Qt.Key.Key_Space:
                self._game_toggle_pause()
                event.accept()
                return
        super().keyPressEvent(event)

    # -------------------------------------------------------------------------
    # ЭКРАН 6: СПЕЦИФИКАЦИЯ ISA (22 ИНСТРУКЦИИ) И КАРТА MMIO
    # -------------------------------------------------------------------------
    def _build_view_isa(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        pass_card = QtWidgets.QFrame()
        pass_card.setObjectName("card")
        pc_l = QtWidgets.QVBoxLayout(pass_card)
        pc_l.setContentsMargins(12, 10, 12, 10)
        h_p = QtWidgets.QLabel("Архитектура процессора RISC-32 SoC (22 инструкции ISA)")
        h_p.setStyleSheet("font-size: 13px; font-weight: 700;")
        pc_l.addWidget(h_p)
        desc = QtWidgets.QLabel(
            "32-bit Гарвардская архитектура (Single-Cycle) | 16 РОН R0..R15 (R0=0) | "
            "ROM 1024x32 | RAM 1024x32 | MMIO 0x1000..0x100F | Ускорители: RAND_LANE, COLLISION_CHK"
        )
        desc.setObjectName("muted")
        pc_l.addWidget(desc)
        layout.addWidget(pass_card)

        tabs = QtWidgets.QTabWidget()

        isa_table = QtWidgets.QTableWidget(22, 4)
        isa_table.setHorizontalHeaderLabels(["Опкод", "Мнемоника", "Формат", "Семантика операции"])
        isa_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        isa_table.verticalHeader().setVisible(False)
        ops = [
            ("0x00", "NOP", "R-тип", "Пустая операция"),
            ("0x01", "ADD", "R-тип", "Rd = Rs1 + Rs2 (NZCV)"),
            ("0x02", "SUB", "R-тип", "Rd = Rs1 - Rs2 (NZCV)"),
            ("0x03", "AND", "R-тип", "Rd = Rs1 & Rs2 (ZN)"),
            ("0x04", "OR",  "R-тип", "Rd = Rs1 | Rs2 (ZN)"),
            ("0x05", "XOR", "R-тип", "Rd = Rs1 ^ Rs2 (ZN)"),
            ("0x06", "SHL", "R-тип", "Rd = Rs1 << (Rs2 & 0x1F) (ZN)"),
            ("0x07", "SHR", "R-тип", "Rd = Rs1 >> (Rs2 & 0x1F) (ZN)"),
            ("0x08", "CMP", "R-тип", "Обновление NZCV по (Rs1 - Rs2) без записи в РОН"),
            ("0x09", "ADDI", "I-тип", "Rd = Rs1 + sext(imm18) (NZCV)"),
            ("0x0A", "LW",  "I-тип", "Rd = MEM[Rs1 + sext(imm18)]"),
            ("0x0B", "SW",  "I-тип", "MEM[Rs1 + sext(imm18)] = Rd"),
            ("0x0C", "BEQ", "B-тип", "Если Z == 1: PC = PC + 1 + sext(imm18)"),
            ("0x0D", "BNE", "B-тип", "Если Z == 0: PC = PC + 1 + sext(imm18)"),
            ("0x0E", "BLT", "B-тип", "Если N != V: PC = PC + 1 + sext(imm18)"),
            ("0x0F", "BGE", "B-тип", "Если N == V: PC = PC + 1 + sext(imm18)"),
            ("0x10", "JMP", "J-тип", "Безусловный переход: PC = PC + 1 + sext(imm18)"),
            ("0x11", "JAL", "J-тип", "Rd = PC + 1; PC = PC + 1 + sext(imm18)"),
            ("0x12", "RAND_LANE", "R-тип", "Rd = LFSR[2:0] (дорожка 0..7 за 1 такт)"),
            ("0x13", "JR", "R-тип", "Переход по регистру: PC = Rs1[9:0] (возврат RET)"),
            ("0x14", "COLLISION_CHK", "R-тип", "Rd = ((Rs1 & Rs2) != 0) ? 1 : 0; установка Z"),
            ("0x3F", "HALT", "J-тип", "Останов счетчика команд PC"),
        ]
        for row, vals in enumerate(ops):
            for col, val in enumerate(vals):
                it = QtWidgets.QTableWidgetItem(val)
                if col in (0, 1):
                    it.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                isa_table.setItem(row, col, it)
        tabs.addTab(isa_table, "Система команд (22 инструкции)")

        mmio_tbl = QtWidgets.QTableWidget(9, 4)
        mmio_tbl.setHorizontalHeaderLabels(["Адрес", "Регистр", "Доступ", "Назначение"])
        mmio_tbl.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        mmio_tbl.verticalHeader().setVisible(False)
        mmio_rows = [
            ("0x1000", "BTN_INPUT", "RO", "Биты [1:0]: кнопки Вправо (1), Влево (0)"),
            ("0x1001", "UART_RX_DATA", "RO", "Принятый байт UART [7:0]; чтение LW сбрасывает rx_ready"),
            ("0x1002", "UART_TX_DATA", "WO", "Запуск передачи байта UART [7:0]"),
            ("0x1003", "UART_STATUS", "RO", "Бит 0: rx_ready, бит 1: tx_busy"),
            ("0x1004..0x100B", "LED_ROW0..7", "RW", "Строки 0..7 видеобуфера матрицы LED 8x8"),
            ("0x100C", "GAME_TIMER", "RW", "Бит 0: tick_flag; запись сбрасывает флаг и задает prescaler[31:16]"),
            ("0x100D", "SCORE_DISP", "RW", "16-битный регистр индикации (уровень и счет)"),
            ("0x100E", "BUZZER_CTRL", "RW", "Код звукового события (поимка, промах, уровень, конец игры)"),
            ("0x100F", "CFG_SWITCHES", "RO", "8-битные аппаратные DIP-переключатели конфигурации"),
        ]
        for row, vals in enumerate(mmio_rows):
            for col, val in enumerate(vals):
                it = QtWidgets.QTableWidgetItem(val)
                if col in (0, 2):
                    it.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                mmio_tbl.setItem(row, col, it)
        tabs.addTab(mmio_tbl, "Карта регистров MMIO (0x1000..0x100F)")

        layout.addWidget(tabs, 1)
        self.stack.addWidget(page)

    # -------------------------------------------------------------------------
    # ОБНОВЛЕНИЕ ТЕЛЕМЕТРИИ
    # -------------------------------------------------------------------------
    def _update_telemetry(self, tick):
        if not tick:
            return
        self.datapath_vis.set_tick(tick)
        self.wave_history.append(tick)
        if len(self.wave_history) > 128:
            self.wave_history.pop(0)
        self.wave_widget.set_history(self.wave_history)

        self.clock_badge.set_cycles(tick["cycles"])
        self.tb_pc_badge.setText(f"PC: 0x{tick['pc']:04X}")
        self.tb_instr_badge.setText(tick["disasm"])

        self.val_pc.setText(f"0x{tick['pc']:04X}")
        self.val_word.setText(f"0x{tick['instr']:08X}")
        self.val_disasm.setText(tick["disasm"])
        self.val_format.setText(f"{tick['format']} ({tick['desc']})")
        self.val_alu_res.setText(f"0x{tick['alu_res']:08X}")

        flags = tick["flags"]
        self.flag_z.set_value(flags["z"])
        self.flag_n.set_value(flags["n"])
        self.flag_c.set_value(flags["c"])
        self.flag_v.set_value(flags["v"])

        self.val_mem_addr.setText(f"0x{tick['mem_addr']:04X}")
        if tick["mem_we"]:
            self.val_mem_we.setText("1 (Запись SW)")
            self.val_mem_data.setText(f"0x{tick['mem_wdata']:08X}")
        else:
            self.val_mem_we.setText("0 (Чтение LW / Нет записи)")
            self.val_mem_data.setText(f"0x{tick['mem_rdata']:08X}")

        curr_regs = tick["regs"]
        for i in range(16):
            v = curr_regs[i]
            self.reg_cells[i].set_value(v, changed=(v != self.prev_regs[i]))
        self.prev_regs = list(curr_regs)

    def do_step(self):
        if self.sim:
            t = self.sim.step()
            self._update_telemetry(t)
            if t and t["halted"] and self.is_running:
                self.toggle_run()

    def toggle_run(self):
        if self.is_running:
            self.is_running = False
            self.run_timer.stop()
            self.btn_run.setText("Пуск")
        else:
            self.is_running = True
            hz = self.speed_slider.value()
            self.run_timer.start(max(10, int(1000 / max(1, hz))))
            self.btn_run.setText("Пауза")

    def _on_speed_change(self, val):
        if self.is_running:
            self.run_timer.setInterval(max(10, int(1000 / max(1, val))))

    def do_reset(self):
        if self.sim:
            if self.is_running:
                self.toggle_run()
            self.wave_history.clear()
            t = self.sim.reset()
            self.prev_regs = [0] * 16
            self._update_telemetry(t)

    def _on_rom_change(self, new_rom):
        if self.sim:
            if self.is_running:
                self.toggle_run()
            self.wave_history.clear()
            self.sim.load_rom(new_rom)
            self.prev_regs = [0] * 16
            self._update_telemetry(self.sim.latest_tick)

    def closeEvent(self, event):
        self._stop_game_worker()
        self.is_running = False
        if self.run_timer.isActive():
            self.run_timer.stop()
        if self.sim:
            self.sim.quit()
        event.accept()


# =============================================================================
# 6. ТОЧКА ВХОДА CLI / GUI
# =============================================================================
def main():
    parser = argparse.ArgumentParser(description="Среда управления и отладки RISC-32 SoC")
    subparsers = parser.add_subparsers(dest="cmd", help="Подкоманды")

    p_merge = subparsers.add_parser("merge", help="Задача №24: слияние массивов в RAM")
    p_merge.add_argument("--gui", action="store_true", help="Открыть в графическом интерфейсе")

    p_uart = subparsers.add_parser("uart", help="Задача №13: эхо-терминал UART MMIO")
    p_uart.add_argument("text", nargs="?", default="Hello World!", help="Строка для передачи")
    p_uart.add_argument("--mode", choices=["upper", "lower", "invert", "raw", "caesar"], default="upper",
                        help="Аппаратный режим CFG_SWITCHES")
    p_uart.add_argument("--gui", action="store_true", help="Открыть в графическом интерфейсе")

    p_game = subparsers.add_parser("game", help="Задача №8: игра «Ловец капель»")
    p_game.add_argument("--cli", action="store_true", help="Запуск в консольном терминале ANSI")
    p_game.add_argument("--speed", type=float, default=0.035, help="Задержка опроса ввода (сек)")
    p_game.add_argument("--drop-ticks", type=int, default=10, help="Тиков на шаг капли")
    p_game.add_argument("--width", type=int, choices=[1, 2, 3], default=2, help="Ширина корзины")
    p_game.add_argument("--limit", type=int, choices=[0, 3, 5, 10], default=5, help="Лимит промахов")
    p_game.add_argument("--gui", action="store_true", help="Запуск в графическом интерфейсе")

    subparsers.add_parser("info", help="Технический паспорт архитектуры RISC-32 SoC")
    subparsers.add_parser("test", help="Полное регрессионное тестирование проекта")
    parser.add_argument("--smoke", action="store_true", help="Автоматический смоук-тест GUI")

    args = parser.parse_args()

    def _create_app():
        app = QtWidgets.QApplication(sys.argv)
        f_family = ".AppleSystemUIFont" if sys.platform == "darwin" else "Segoe UI"
        app.setFont(QtGui.QFont(f_family, 10))
        return app

    if args.smoke:
        print("=== Смоук-тест RISC-32 SoC Workbench ===")
        sim = CoreSimulator("sw/task3_merge.hex")
        t1 = sim.step()
        t2 = sim.step()
        assert t1 and t2 and t2["pc"] != t1["pc"]
        print(f"Симулятор ядра: шаг 1 PC=0x{t1['pc']:04X}, шаг 2 PC=0x{t2['pc']:04X} [OK]")
        sim.load_rom("sw/task4_uart_echo.hex")
        t3 = sim.run_ticks(5)
        assert t3 is not None
        print(f"Переключение ROM без взаимных блокировок: PC=0x{t3['pc']:04X} [OK]")
        sim.quit()

        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        app = QtWidgets.QApplication([])
        studio = SocWorkbench()
        studio.show()
        app.processEvents()
        studio.switch_section(1)
        studio._capture_wave_burst()
        studio.switch_section(2)
        studio._ide_compile_and_flash()
        studio.switch_section(4)
        studio._switch_task_sub(2)
        studio.game_matrix.set_state([0x10, 0, 0, 0, 0, 0, 0, 0x18], 3)
        app.processEvents()
        studio.close()
        app.quit()
        print("[PASS] Смоук-тест Workbench пройден без ошибок!")
        sys.exit(0)

    if args.cmd == "merge":
        if args.gui:
            app = _create_app()
            studio = SocWorkbench(standalone_mode="merge")
            studio.show()
            sys.exit(app.exec())
        sys.exit(0 if cli_merge() else 1)
    elif args.cmd == "uart":
        if args.gui:
            app = _create_app()
            studio = SocWorkbench(standalone_mode="uart")
            studio.show()
            sys.exit(app.exec())
        sys.exit(0 if cli_uart(args.text, args.mode) else 1)
    elif args.cmd == "game":
        if args.cli:
            cmd = (
                f"python3 sw/game_bridge.py --cli --speed {args.speed} "
                f"--drop-ticks {args.drop_ticks} --width {args.width} --limit {args.limit}"
            )
            sys.exit(subprocess.run(cmd, shell=True).returncode)
        app = _create_app()
        studio = SocWorkbench(standalone_mode="game")
        studio.show()
        sys.exit(app.exec())
    elif args.cmd == "info":
        cli_info()
    elif args.cmd == "test":
        sys.exit(0 if cli_test() else 1)
    else:
        app = _create_app()
        studio = SocWorkbench()
        studio.show()
        sys.exit(app.exec())


if __name__ == "__main__":
    main()
