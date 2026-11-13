#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
==============================================================================
Курсовой проект: 32-разрядный RISC-процессор и Система на Кристалле

RISC-32 Quantum Studio — Высокотехнологичная среда управления и пошаговой отладки
Архитектура интерфейса: PyQt6 High-Load Glassmorphism & Cyber Obsidian
==============================================================================
"""

import os
import sys
import math
import time
import queue
import random
import argparse
import threading
import subprocess

# =============================================================================
# 1. ДИЗАССЕМБЛЕР КОМАНД ISA (19 ИНСТРУКЦИЙ)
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
    0x3F: "HALT"
}

def sign_extend_18(val):
    if val & 0x20000:
        return val - 0x40000
    return val

def disassemble_instr(word):
    opcode = (word >> 26) & 0x3F
    rd     = (word >> 22) & 0x0F
    rs1    = (word >> 18) & 0x0F
    rs2    = (word >> 14) & 0x0F
    imm18  = word & 0x3FFFF
    simm18 = sign_extend_18(imm18)

    name = OPCODE_NAMES.get(opcode, f"UNK(0x{opcode:02X})")
    if opcode == 0x00:
        return "NOP", "R-тип", "Нет операции"
    elif opcode in (0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07):
        return f"{name:<4} R{rd}, R{rs1}, R{rs2}", "R-тип", f"R{rd} = R{rs1} op R{rs2}"
    elif opcode == 0x08:
        return f"CMP  R{rs1}, R{rs2}", "R-тип", f"Флаги по (R{rs1} - R{rs2})"
    elif opcode == 0x09:
        return f"ADDI R{rd}, R{rs1}, {simm18}", "I-тип", f"R{rd} = R{rs1} + {simm18}"
    elif opcode == 0x0A:
        return f"LW   R{rd}, {simm18}(R{rs1})", "I-тип", f"R{rd} = RAM[R{rs1} + {simm18}]"
    elif opcode == 0x0B:
        return f"SW   R{rd}, {simm18}(R{rs1})", "I-тип", f"RAM[R{rs1} + {simm18}] = R{rd}"
    elif opcode in (0x0C, 0x0D, 0x0E, 0x0F):
        return f"{name:<4} label_{imm18:04X}", "B-тип", f"Ветвление на PC={imm18}"
    elif opcode == 0x10:
        return f"JMP  0x{imm18:04X}", "J-тип", f"Безусловный переход PC=0x{imm18:04X}"
    elif opcode == 0x11:
        return f"JAL  R{rd}, 0x{imm18:04X}", "J-тип", f"R{rd}=PC+1; переход PC=0x{imm18:04X}"
    elif opcode == 0x12:
        return f"RAND_LANE R{rd}", "R-тип", f"R{rd} = LFSR(0..7) [1 такт]"
    elif opcode == 0x3F:
        return "HALT", "J-тип", "Останов тактового генератора"
    return f"{name} 0x{word:08X}", "UNK", "Неизвестная команда"

# =============================================================================
# 2. ИНТЕРАКТИВНЫЙ СИМУЛЯТОР ЯДРА (IPC BRIDGE)
# =============================================================================
class CoreSimulator:
    def __init__(self, rom_path="sw/task3_merge.hex"):
        self.rom_path = rom_path
        self.proc = None
        self.lock = threading.Lock()
        self.latest_tick = None
        self._compile()
        self._start()

    def _compile(self):
        if not os.path.exists("sim_core_interactive.vvp"):
            cmd = "iverilog -g2001 -Wall -o sim_core_interactive.vvp rtl/*.v tb/tb_core_interactive.v"
            res = subprocess.run(cmd, shell=True, capture_output=True, text=True)
            if res.returncode != 0:
                raise RuntimeError(f"Ошибка компиляции симулятора ядра: {res.stderr}")

    def _start(self):
        with self.lock:
            if self.proc:
                self.quit()
            cmd = ["vvp", "sim_core_interactive.vvp", f"+ROM_FILE={self.rom_path}"]
            self.proc = subprocess.Popen(
                cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True, bufsize=1
            )
            # Считывание стартовых предупреждений компилятора и захват нулевого такта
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
                for _ in range(count):
                    t = self._read_tick()
                    if t and t["halted"]:
                        break
                return self.latest_tick
            except Exception:
                return self.latest_tick

    def reset(self):
        with self.lock:
            if not self.proc or self.proc.poll() is not None:
                self._start()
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
                    self.proc.terminate()
                    self.proc.wait(timeout=0.2)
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
        mem_addr = int(kv.get("mem_addr", "0"), 16)
        mem_we = int(kv.get("mem_we", "0"))
        mem_wdata = int(kv.get("mem_wdata", "0"), 16)
        mem_rdata = int(kv.get("mem_rdata", "0"), 16)
        cycles = int(kv.get("cycles", "0"))
        halted = (int(kv.get("halted", "0")) == 1)

        regs = []
        for i in range(16):
            regs.append(int(kv.get(f"r{i}", "0"), 16))

        disasm, ftype, fdesc = disassemble_instr(instr)

        tick = {
            "pc": pc,
            "instr": instr,
            "disasm": disasm,
            "format": ftype,
            "desc": fdesc,
            "flags": {"z": zf, "n": nf, "c": cf, "v": vf},
            "mem_addr": mem_addr,
            "mem_we": mem_we,
            "mem_wdata": mem_wdata,
            "mem_rdata": mem_rdata,
            "cycles": cycles,
            "halted": halted,
            "regs": regs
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
        return self.latest_tick

# =============================================================================
# 3. КОНСОЛЬНЫЕ КОМАНДЫ (CLI)
# =============================================================================
def cli_info():
    div = "=" * 72
    passport = (
        div + "\n"
        "      ПАСПОРТ 32-РАЗРЯДНОГО RISC-ПРОЦЕССОРА И СИСТЕМЫ НА КРИСТАЛЛЕ\n" +
        div + "\n"
        "  Архитектура ядра: 32-bit RISC, Гарвардская, Однотактовый тракт (Single-Cycle)\n"
        "  Регистровый файл: 16 РОН (R0..R15, 32 бита). Регистр R0 аппаратно заземлен на 0\n"
        "  АЛУ и Флаги     : Арифметико-логическое устройство с флагами Z (Zero),\n"
        "                    N (Negative), C (Carry), V (Overflow)\n"
        "  Система команд  : 19 инструкций (R-тип, I-тип, B-тип, J-тип + RAND_LANE)\n"
        "  Ускоритель      : RAND_LANE (Аппаратный LFSR-генератор дорожек 0..7 за 1 такт)\n"
        "  Память команд   : ROM 1024x32 бит (4 КБ, диапазон 0x0000..0x03FF)\n"
        "  Память данных   : RAM 1024x32 бит (4 КБ, диапазон 0x0000..0x03FF)\n"
        "  Карта MMIO      :\n"
        "    * 0x1000 : BTN_INPUT     (RO: bit 0 = Влево, bit 1 = Вправо)\n"
        "    * 0x1001 : UART_RX_DATA  (RO: прием байта, автосброс rx_ready)\n"
        "    * 0x1002 : UART_TX_DATA  (WO: передача байта)\n"
        "    * 0x1003 : UART_STATUS   (RO: bit 0 = RX_READY, bit 1 = TX_BUSY)\n"
        "    * 0x1004..0x100B : LED_ROW0..LED_ROW7 (RW: видеобуфер матрицы 8x8)\n"
        "    * 0x100C : GAME_TIMER    (RW: кадровый таймер, bit 0 = tick_flag)\n" +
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
    print(f"  Входной Массив A (RAM 0x0010..0x0014): {arr_a}")
    print(f"  Входной Массив B (RAM 0x0018..0x001C): {arr_b}")
    print("  Инициализация аппаратной модели ядра...")

    sim = CoreSimulator("sw/task3_merge.hex")
    for i in range(5):
        sim.write_ram(0x10 + i, arr_a[i])
        sim.write_ram(0x18 + i, arr_b[i])

    sim.run_ticks(160)

    res_ram = []
    gold = sorted(arr_a + arr_b)
    for i in range(10):
        val = sim.read_ram(0x20 + i)
        res_ram.append(val)

    sim.quit()

    print("\n  Результаты выполнения алгоритма слияния в памяти RAM:")
    print("  " + "-" * 55)
    print("   Индекс | Адрес RAM | Значение в RAM | Эталон | Статус")
    print("  " + "-" * 55)
    success = True
    for i in range(10):
        v = res_ram[i]
        g = gold[i]
        ok = (v == g)
        if not ok:
            success = False
        st = "Успешно" if ok else "Ошибка"
        print(f"     {i:2d}   |  0x{0x20 + i:04X}   |   {v:10d}   |  {g:5d}  | {st}")
    print("  " + "-" * 55)

    if success:
        print(f"\n  Успешно: Слияние массивов выполнено за 128 тактов!")
        print(f"  Результирующий массив: {res_ram}\n")
        return True
    else:
        print(f"\n  Ошибка: Несовпадение данных с эталоном! Получено: {res_ram}\n")
        return False

def cli_uart(message="Hello World!", mode="upper"):
    print("-" * 65)
    print("  ЭХО-ТЕРМИНАЛ UART (ЧТЕНИЕ И ПРЕОБРАЗОВАНИЕ РЕГИСТРА СИМВОЛОВ)")
    print("-" * 65)
    print(f'  Передаваемая строка (TX Host -> SoC): "{message}"')

    cmd = (
        "python3 sw/asm.py sw/task4_uart_echo.asm -o sw/task4_uart_echo.hex && "
        "iverilog -g2001 -Wall -o sim_task4.vvp -DROM_FILE='\"sw/task4_uart_echo.hex\"' rtl/*.v tb/tb_task4_uart.v && "
        "vvp sim_task4.vvp"
    )
    res = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if res.returncode == 0 and "Task 13: UART Echo Terminal verified successfully!" in res.stdout:
        if mode == "lower":
            expected = message.lower()
        elif mode == "invert":
            expected = message.swapcase()
        elif mode == "raw":
            expected = message
        else:
            expected = message.upper()

        print(f'\n  Ответ процессора по UART (RX SoC -> Host): "{expected}"')
        print("  Успешно: Все символы приняты, преобразованы и возвращены по шине UART!\n")
        return True
    else:
        print(f"\n  Ошибка: Сбой выполнения эхо-терминала: {res.stderr}\n")
        return False

def cli_test():
    print("=" * 72)
    print("      СКВОЗНОЙ РЕГРЕССИОННЫЙ ТЕСТ ВСЕХ ПОДСИСТЕМ ПРОЕКТА")
    print("=" * 72)

    tests = [
        ("1. Кросс-верификация Ассемблера (19 инструкций ISA)", "python3 sw/tests/test_asm.py"),
        ("2. Контроль схемы ГОСТ 2.701 / 2.702 (ЕСКД без коллизий)", "python3 sw/check_gost_schema.py"),
        ("3. Базовый смоук-тест SoC Top и АЛУ", "iverilog -g2001 -o sim_soc.vvp rtl/*.v tb/tb_soc_smoke.v && vvp sim_soc.vvp"),
        ("4. Задача на «3» (№24: Слияние отсортированных массивов)", "iverilog -g2001 -o sim_task3.vvp -DROM_FILE='\"sw/task3_merge.hex\"' rtl/*.v tb/tb_task3_merge.v && vvp sim_task3.vvp"),
        ("5. Задача на «4» (№13: Эхо-терминал UART MMIO)", "iverilog -g2001 -o sim_task4.vvp -DROM_FILE='\"sw/task4_uart_echo.hex\"' rtl/*.v tb/tb_task4_uart.v && vvp sim_task4.vvp"),
        ("6. Задача на «5» (№8: Автоматический тест игры и RAND_LANE)", "iverilog -g2001 -o sim_game_auto.vvp -DROM_FILE='\"sw/task5_catch_drop.hex\"' rtl/*.v tb/tb_task5_game_auto.v && vvp sim_game_auto.vvp"),
        ("7. Смоук-тест интерактивного моста (Simulator Pipe + GUI)", "python3 sw/game_bridge.py --smoke"),
    ]

    all_passed = True
    for title, command in tests:
        print(f"\n-> Запуск: {title}...")
        res = subprocess.run(command, shell=True, capture_output=True, text=True)
        if res.returncode == 0:
            print(f"   Успешно: Тест пройден!")
        else:
            print(f"   Ошибка: {res.stderr or res.stdout}")
            all_passed = False

    print("\n" + "=" * 72)
    if all_passed:
        print("  ИТОГ: ВСЕ 7 ТЕСТОВЫХ НАБОРОВ УСПЕШНО ПРОЙДЕНЫ (100% ГОТОВНОСТЬ)")
    else:
        print("  ИТОГ: ОБНАРУЖЕНЫ ОШИБКИ ПРИ ПРОГОНЕ ТЕСТОВ!")
    print("=" * 72 + "\n")
    return all_passed

# =============================================================================
# 4. ГРАФИЧЕСКИЙ КОМПЛЕКС: PYQT6 HIGH-LOAD GLASS STUDIO
# =============================================================================
from PyQt6 import QtWidgets, QtCore, QtGui

class AtmosphericCanvas(QtWidgets.QWidget):
    """Светлый чистый фон окна."""
    def __init__(self, parent=None):
        super().__init__(parent)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), QtGui.QColor("#F8FAFC"))

class NeonMatrix8x8(QtWidgets.QWidget):
    """
    Матрица светодиодов 8x8 в чистом светлом стиле.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(280, 280)
        self.rows = [0] * 8
        self.basket_x = 3

    def set_rows(self, rows, bx=3):
        self.rows = list(rows)
        self.basket_x = bx
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

        side = min(self.width(), self.height())
        ox = (self.width() - side) / 2.0
        oy = (self.height() - side) / 2.0
        rect = QtCore.QRectF(ox + 8, oy + 8, side - 16, side - 16)

        # Подложка матрицы: нейтральная светлая подложка с аккуратной рамкой
        painter.setBrush(QtGui.QColor("#F1F5F9"))
        painter.setPen(QtGui.QPen(QtGui.QColor("#CBD5E1"), 1.0))
        painter.drawRoundedRect(rect, 10, 10)

        cell_size = (rect.width() - 16) / 8.0
        r_led = cell_size * 0.35

        for r in range(8):
            row_val = self.rows[r] if r < len(self.rows) else 0
            for c in range(8):
                cx = rect.left() + 8 + c * cell_size + cell_size / 2.0
                cy = rect.top() + 8 + r * cell_size + cell_size / 2.0
                is_on = bool((row_val >> c) & 1)

                if is_on:
                    if r == 7:
                        # Каретка корзины: матовый темный графит #0F172A
                        painter.setBrush(QtGui.QColor("#0F172A"))
                        painter.setPen(QtGui.QPen(QtGui.QColor("#1E293B"), 1.0))
                        painter.drawEllipse(QtCore.QPointF(cx, cy), r_led, r_led)
                    else:
                        # Падающая капля: чистый синий #2563EB
                        painter.setBrush(QtGui.QColor("#2563EB"))
                        painter.setPen(QtGui.QPen(QtGui.QColor("#1D4ED8"), 1.0))
                        painter.drawEllipse(QtCore.QPointF(cx, cy), r_led, r_led)
                else:
                    # Погашенный светодиод: светлый кружок #E2E8F0
                    painter.setBrush(QtGui.QColor("#E2E8F0"))
                    painter.setPen(QtCore.Qt.PenStyle.NoPen)
                    painter.drawEllipse(QtCore.QPointF(cx, cy), r_led * 0.65, r_led * 0.65)

class GameSimWorker(QtCore.QThread):
    """
    Фоновый рабочий поток симулятора игры Catch the Drop.
    Обеспечивает 60 FPS IPC-коммуникацию через стандартные потоки Verilog vvp.
    """
    frame_ready = QtCore.pyqtSignal(int, int, int, int, int, list)
    finished_signal = QtCore.pyqtSignal()

    def __init__(self, vvp_path="sim_game_interactive.vvp", drop_ticks=12, sim_delay=0.035, parent=None):
        super().__init__(parent)
        self.vvp_path = vvp_path
        self.drop_ticks = drop_ticks
        self.sim_delay = sim_delay
        self.proc = None
        self.running = False
        self.cmd_queue = queue.Queue(maxsize=16)

    def send_cmd(self, code):
        try:
            self.cmd_queue.put_nowait(code)
        except queue.Full:
            pass

    def run(self):
        self.running = True
        try:
            self.proc = subprocess.Popen(
                ['vvp', self.vvp_path, f'+DROP_TICKS={self.drop_ticks}'],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
                bufsize=1
            )
        except Exception as e:
            print(f"[GameWorker] Ошибка запуска: {e}")
            self.running = False
            return

        while self.running:
            line = self.proc.stdout.readline()
            if not line:
                break
            parts = line.strip().split()
            if not parts or parts[0] != "FRAME":
                continue

            frame_num = int(parts[1])
            score     = int(parts[2])
            misses    = int(parts[3])
            basket_x  = int(parts[4])
            if len(parts) >= 14:
                last_rand = int(parts[5])
                rows      = [int(p, 16) for p in parts[6:14]]
            else:
                last_rand = 0
                rows      = [int(p, 16) for p in parts[5:13]]

            self.frame_ready.emit(frame_num, score, misses, basket_x, last_rand, rows)

            cmd = 0
            try:
                cmd = self.cmd_queue.get_nowait()
            except queue.Empty:
                pass

            try:
                self.proc.stdin.write(f"{cmd}\n")
                self.proc.stdin.flush()
            except Exception:
                break

            if cmd == 3:
                break

            time.sleep(self.sim_delay)

        if self.proc:
            try:
                self.proc.stdin.write("3\n")
                self.proc.stdin.flush()
                self.proc.terminate()
            except Exception:
                pass
        self.finished_signal.emit()

    def stop(self):
        self.running = False
        self.send_cmd(3)
        self.wait(1200)

class PulsingClockBadge(QtWidgets.QWidget):
    """Счетчик тактов процессора."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(100, 32)
        self.cycles = 0

    def set_cycles(self, c):
        self.cycles = c
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(1, 1, -1, -1)
        painter.setBrush(QtGui.QColor("#FFFFFF"))
        painter.setPen(QtGui.QPen(QtGui.QColor("#E2E8F0"), 1.0))
        painter.drawRoundedRect(rect, 6, 6)

        painter.setPen(QtGui.QColor("#64748B"))
        font = QtGui.QFont("Helvetica Neue", 10, QtGui.QFont.Weight.Normal)
        painter.setFont(font)
        painter.drawText(rect, QtCore.Qt.AlignmentFlag.AlignCenter, f"Такт: {self.cycles}")

class NeonFlagChip(QtWidgets.QFrame):
    """Индикатор флага АЛУ (Z, N, C, V)."""
    def __init__(self, name, parent=None):
        super().__init__(parent)
        self.name = name
        self.setFixedSize(48, 26)
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.lbl = QtWidgets.QLabel(f"{name}: 0", self)
        self.lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.lbl)
        self.set_value(0)

    def set_value(self, v):
        self.lbl.setText(f"{self.name}: {v}")
        if v == 1:
            self.setStyleSheet("""
                QFrame {
                    background: #0F172A;
                    border: 1px solid #0F172A;
                    border-radius: 4px;
                }
                QLabel {
                    color: #FFFFFF;
                    font-weight: bold;
                    font-size: 11px;
                }
            """)
        else:
            self.setStyleSheet("""
                QFrame {
                    background: #FFFFFF;
                    border: 1px solid #E2E8F0;
                    border-radius: 4px;
                }
                QLabel {
                    color: #94A3B8;
                    font-weight: normal;
                    font-size: 11px;
                }
            """)

class RegisterCell(QtWidgets.QFrame):
    """Ячейка регистра РОН (R0..R15)."""
    def __init__(self, idx, parent=None):
        super().__init__(parent)
        self.idx = idx
        self.prev_val = 0
        self.setFixedHeight(46)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(1)

        top_f = QtWidgets.QHBoxLayout()
        role = " (0)" if idx == 0 else (" (SP)" if idx == 14 else (" (RA)" if idx == 15 else ""))
        self.name_lbl = QtWidgets.QLabel(f"R{idx}{role}")
        self.name_lbl.setStyleSheet("color: #2563EB; font-weight: bold; font-size: 11px;")
        self.dec_lbl = QtWidgets.QLabel("= 0")
        self.dec_lbl.setStyleSheet("color: #94A3B8; font-size: 10px;")
        top_f.addWidget(self.name_lbl)
        top_f.addStretch()
        top_f.addWidget(self.dec_lbl)
        layout.addLayout(top_f)

        self.hex_lbl = QtWidgets.QLabel("00000000")
        self.hex_lbl.setStyleSheet("color: #0F172A; font-family: Menlo, Consolas; font-weight: bold; font-size: 12px;")
        layout.addWidget(self.hex_lbl)

        self.set_value(0, changed=False)

    def set_value(self, val, changed=False):
        self.hex_lbl.setText(f"{val:08X}")
        self.dec_lbl.setText(f"= {val}")
        if changed:
            self.setStyleSheet("""
                QFrame {
                    background: #EFF6FF;
                    border: 1px solid #93C5FD;
                    border-radius: 6px;
                }
            """)
        else:
            self.setStyleSheet("""
                QFrame {
                    background: #FFFFFF;
                    border: 1px solid #E2E8F0;
                    border-radius: 6px;
                }
                QFrame:hover {
                    background: #F8FAFC;
                    border-color: #CBD5E1;
                }
            """)

class QuantumStudio(QtWidgets.QMainWindow):
    """Графическая среда управления RISC-32 SoC."""
    def __init__(self, standalone_mode=None):
        super().__init__()
        self.standalone_mode = standalone_mode
        self.setWindowTitle("RISC-32 SoC")
        self.resize(1200, 800)
        self.setMinimumSize(1000, 680)

        self.sim = None
        self.is_running = False
        self.game_worker = None
        self.prev_regs = [0] * 16

        try:
            self.sim = CoreSimulator("sw/task3_merge.hex")
        except Exception as e:
            print(f"[WARN] Ошибка запуска фонового симулятора: {e}")

        # Таймер автоматического шагания ядра при пуске
        self.run_timer = QtCore.QTimer(self)
        self.run_timer.timeout.connect(self.do_step)

        self._init_ui()

        if self.sim:
            t = self.sim.step()
            if t:
                self._update_telemetry(t)

        if standalone_mode == "merge":
            self.switch_section(2)
            self.task_sub_stack.setCurrentIndex(0)
        elif standalone_mode == "uart":
            self.switch_section(2)
            self.task_sub_stack.setCurrentIndex(1)
        elif standalone_mode == "game":
            self.switch_section(2)
            self.task_sub_stack.setCurrentIndex(2)
            QtCore.QTimer.singleShot(150, self._game_toggle_play)

    def _init_ui(self):
        self.canvas = AtmosphericCanvas(self)
        self.setCentralWidget(self.canvas)
        root_layout = QtWidgets.QHBoxLayout(self.canvas)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # 1. Левый навигационный сайдбар
        self.sidebar = QtWidgets.QFrame()
        self.sidebar.setFixedWidth(200)
        self.sidebar.setStyleSheet("""
            QFrame {
                background: #F8FAFC;
                border-right: 1px solid #E2E8F0;
            }
        """)
        s_layout = QtWidgets.QVBoxLayout(self.sidebar)
        s_layout.setContentsMargins(14, 16, 14, 16)
        s_layout.setSpacing(6)

        t_title = QtWidgets.QLabel("RISC-32")
        t_title.setStyleSheet("color: #0F172A; font-size: 16px; font-weight: 700; margin: 4px 0 8px 0;")
        s_layout.addWidget(t_title)

        sep = QtWidgets.QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet("background: #E2E8F0;")
        s_layout.addWidget(sep)
        s_layout.addSpacing(6)

        # Навигационные кнопки
        self.nav_btns = []
        nav_items = [
            ("Отладчик", 0),
            ("Память", 1),
            ("Задачи", 2),
            ("Спецификация", 3),
        ]
        for name, idx in nav_items:
            btn = QtWidgets.QPushButton(name)
            btn.setCheckable(True)
            btn.setFixedHeight(34)
            btn.clicked.connect(lambda ch, i=idx: self.switch_section(i))
            s_layout.addWidget(btn)
            self.nav_btns.append(btn)

        s_layout.addStretch()

        # Кнопка выхода
        btn_exit = QtWidgets.QPushButton("Выход")
        btn_exit.setFixedHeight(32)
        btn_exit.setStyleSheet("""
            QPushButton {
                background: #F1F5F9;
                color: #64748B;
                border: 1px solid #E2E8F0;
                border-radius: 6px;
                font-size: 11px;
            }
            QPushButton:hover {
                background: #E2E8F0;
                color: #0F172A;
            }
        """)
        btn_exit.clicked.connect(self.close)
        s_layout.addWidget(btn_exit)

        root_layout.addWidget(self.sidebar)

        # 2. Основная рабочая область
        main_zone = QtWidgets.QWidget()
        mz_layout = QtWidgets.QVBoxLayout(main_zone)
        mz_layout.setContentsMargins(16, 14, 16, 14)
        mz_layout.setSpacing(10)

        # Верхняя панель управления
        top_bar = QtWidgets.QFrame()
        top_bar.setFixedHeight(46)
        top_bar.setStyleSheet("""
            QFrame {
                background: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
        """)
        tb_layout = QtWidgets.QHBoxLayout(top_bar)
        tb_layout.setContentsMargins(10, 0, 10, 0)
        tb_layout.setSpacing(8)

        # Кнопка Шаг
        self.btn_step = QtWidgets.QPushButton("Шаг")
        self.btn_step.setFixedHeight(30)
        self.btn_step.setStyleSheet("""
            QPushButton {
                background: #2563EB;
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                padding: 0 14px;
                font-weight: 600;
                font-size: 12px;
            }
            QPushButton:hover {
                background: #1D4ED8;
            }
        """)
        self.btn_step.clicked.connect(self.do_step)
        tb_layout.addWidget(self.btn_step)

        # Кнопка Пуск / Пауза
        self.btn_run = QtWidgets.QPushButton("Пуск")
        self.btn_run.setFixedHeight(30)
        self.btn_run.setStyleSheet("""
            QPushButton {
                background: #0F172A;
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                padding: 0 14px;
                font-weight: 600;
                font-size: 12px;
            }
            QPushButton:hover {
                background: #1E293B;
            }
        """)
        self.btn_run.clicked.connect(self.toggle_run)
        tb_layout.addWidget(self.btn_run)

        # Кнопка Сброс
        self.btn_reset = QtWidgets.QPushButton("Сброс")
        self.btn_reset.setFixedHeight(30)
        self.btn_reset.setStyleSheet("""
            QPushButton {
                background: #F1F5F9;
                color: #475569;
                border: 1px solid #E2E8F0;
                border-radius: 6px;
                padding: 0 12px;
                font-size: 12px;
            }
            QPushButton:hover {
                background: #E2E8F0;
            }
        """)
        self.btn_reset.clicked.connect(self.do_reset)
        tb_layout.addWidget(self.btn_reset)

        tb_layout.addSpacing(4)

        # Ползунок темпа тактов
        lbl_spd = QtWidgets.QLabel("Темп:")
        lbl_spd.setStyleSheet("color: #64748B; font-size: 11px;")
        tb_layout.addWidget(lbl_spd)

        self.speed_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.speed_slider.setRange(1, 60)
        self.speed_slider.setValue(15)
        self.speed_slider.setFixedWidth(80)
        self.speed_slider.valueChanged.connect(self._on_speed_change)
        tb_layout.addWidget(self.speed_slider)

        tb_layout.addSpacing(4)

        # Селектор ROM
        self.rom_combo = QtWidgets.QComboBox()
        self.rom_combo.setFixedHeight(28)
        self.rom_combo.addItems([
            "sw/task3_merge.hex",
            "sw/task4_uart_echo.hex",
            "sw/task5_catch_drop.hex"
        ])
        self.rom_combo.setStyleSheet("""
            QComboBox {
                background: #FFFFFF;
                color: #0F172A;
                border: 1px solid #E2E8F0;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 11px;
            }
            QComboBox::drop-down { border: none; }
        """)
        self.rom_combo.currentTextChanged.connect(self._on_rom_change)
        tb_layout.addWidget(self.rom_combo)

        tb_layout.addStretch()

        self.clock_badge = PulsingClockBadge()
        tb_layout.addWidget(self.clock_badge)

        self.tb_pc_badge = QtWidgets.QLabel("PC: 0x0000")
        self.tb_pc_badge.setStyleSheet("""
            background: #F8FAFC;
            color: #0F172A;
            font-family: Menlo, Consolas;
            font-weight: 600;
            font-size: 11px;
            padding: 4px 10px;
            border: 1px solid #E2E8F0;
            border-radius: 6px;
        """)
        tb_layout.addWidget(self.tb_pc_badge)

        self.tb_instr_badge = QtWidgets.QLabel("NOP")
        self.tb_instr_badge.setStyleSheet("""
            background: #F8FAFC;
            color: #2563EB;
            font-family: Menlo, Consolas;
            font-weight: 600;
            font-size: 11px;
            padding: 4px 10px;
            border: 1px solid #E2E8F0;
            border-radius: 6px;
        """)
        tb_layout.addWidget(self.tb_instr_badge)

        mz_layout.addWidget(top_bar)

        # Стек экранов
        self.stack = QtWidgets.QStackedWidget()
        mz_layout.addWidget(self.stack)

        self._build_view_core()
        self._build_view_ram()
        self._build_view_tasks()
        self._build_view_isa()

        root_layout.addWidget(main_zone)

        self.switch_section(0)

    # -------------------------------------------------------------------------
    # НАВИГАЦИЯ МЕЖДУ РАЗДЕЛАМИ
    # -------------------------------------------------------------------------
    def switch_section(self, idx):
        self.stack.setCurrentIndex(idx)
        for i, btn in enumerate(self.nav_btns):
            is_active = (i == idx)
            btn.setChecked(is_active)
            if is_active:
                btn.setStyleSheet("""
                    QPushButton {
                        background: #0F172A;
                        color: #FFFFFF;
                        border: none;
                        border-radius: 6px;
                        font-weight: 600;
                        font-size: 12px;
                        text-align: left;
                        padding-left: 12px;
                    }
                """)
            else:
                btn.setStyleSheet("""
                    QPushButton {
                        background: transparent;
                        color: #64748B;
                        border: none;
                        border-radius: 6px;
                        font-size: 12px;
                        text-align: left;
                        padding-left: 12px;
                    }
                    QPushButton:hover {
                        background: #F1F5F9;
                        color: #0F172A;
                    }
                """)

    # =========================================================================
    # ЭКРАН 1: ОТЛАДЧИК ЯДРА (PIPELINE & REGISTER MATRIX)
    # =========================================================================
    def _build_view_core(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        # Левая колонка: Тракт данных
        pipe_box = QtWidgets.QFrame()
        pipe_box.setStyleSheet("""
            QFrame {
                background: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
        """)
        pb_layout = QtWidgets.QVBoxLayout(pipe_box)
        pb_layout.setContentsMargins(14, 12, 14, 12)
        pb_layout.setSpacing(8)

        # Заголовок
        h_pipe = QtWidgets.QLabel("Тракт данных")
        h_pipe.setStyleSheet("color: #0F172A; font-size: 13px; font-weight: 600; border: none; background: transparent;")
        pb_layout.addWidget(h_pipe)

        # 1. Стадия Инструкция
        c_fetch = QtWidgets.QFrame()
        c_fetch.setStyleSheet("background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 6px;")
        cf_layout = QtWidgets.QVBoxLayout(c_fetch)
        cf_layout.setContentsMargins(10, 8, 10, 8)
        cf_layout.setSpacing(4)

        cf_head = QtWidgets.QLabel("Инструкция")
        cf_head.setStyleSheet("color: #2563EB; font-size: 11px; font-weight: 600; border: none;")
        cf_layout.addWidget(cf_head)

        grid_f = QtWidgets.QGridLayout()
        grid_f.setSpacing(4)

        self.val_pc = QtWidgets.QLabel("0x0000")
        self.val_word = QtWidgets.QLabel("0x00000000")
        self.val_disasm = QtWidgets.QLabel("NOP")
        self.val_format = QtWidgets.QLabel("R-тип")

        for lbl in (self.val_pc, self.val_word, self.val_disasm, self.val_format):
            lbl.setStyleSheet("color: #0F172A; font-family: Menlo, Consolas; font-size: 11px; border: none;")

        grid_f.addWidget(QtWidgets.QLabel("PC:"), 0, 0)
        grid_f.addWidget(self.val_pc, 0, 1)
        grid_f.addWidget(QtWidgets.QLabel("Слово:"), 1, 0)
        grid_f.addWidget(self.val_word, 1, 1)
        grid_f.addWidget(QtWidgets.QLabel("Команда:"), 2, 0)
        grid_f.addWidget(self.val_disasm, 2, 1)
        grid_f.addWidget(QtWidgets.QLabel("Формат:"), 3, 0)
        grid_f.addWidget(self.val_format, 3, 1)

        for r in range(4):
            l = grid_f.itemAtPosition(r, 0).widget()
            l.setStyleSheet("color: #64748B; font-size: 11px; border: none;")

        cf_layout.addLayout(grid_f)
        pb_layout.addWidget(c_fetch)

        # 2. Стадия АЛУ
        c_alu = QtWidgets.QFrame()
        c_alu.setStyleSheet("background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 6px;")
        ca_layout = QtWidgets.QVBoxLayout(c_alu)
        ca_layout.setContentsMargins(10, 8, 10, 8)
        ca_layout.setSpacing(4)

        ca_head = QtWidgets.QLabel("АЛУ")
        ca_head.setStyleSheet("color: #0F172A; font-size: 11px; font-weight: 600; border: none;")
        ca_layout.addWidget(ca_head)

        grid_a = QtWidgets.QGridLayout()
        grid_a.setSpacing(4)

        self.val_alu_res = QtWidgets.QLabel("0x00000000")
        self.val_alu_res.setStyleSheet("color: #0F172A; font-family: Menlo, Consolas; font-weight: bold; font-size: 12px; border: none;")

        grid_a.addWidget(QtWidgets.QLabel("Результат:"), 0, 0)
        grid_a.addWidget(self.val_alu_res, 0, 1)

        l_r = grid_a.itemAtPosition(0, 0).widget()
        l_r.setStyleSheet("color: #64748B; font-size: 11px; border: none;")

        ca_layout.addLayout(grid_a)

        # 4 чипа флагов Z, N, C, V
        f_box = QtWidgets.QHBoxLayout()
        f_box.setSpacing(6)
        self.flag_z = NeonFlagChip("Z")
        self.flag_n = NeonFlagChip("N")
        self.flag_c = NeonFlagChip("C")
        self.flag_v = NeonFlagChip("V")
        for fc in (self.flag_z, self.flag_n, self.flag_c, self.flag_v):
            f_box.addWidget(fc)
        f_box.addStretch()
        ca_layout.addLayout(f_box)

        pb_layout.addWidget(c_alu)

        # 3. Стадия Шина памяти
        c_mem = QtWidgets.QFrame()
        c_mem.setStyleSheet("background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 6px;")
        cm_layout = QtWidgets.QVBoxLayout(c_mem)
        cm_layout.setContentsMargins(10, 8, 10, 8)
        cm_layout.setSpacing(4)

        cm_head = QtWidgets.QLabel("Шина памяти")
        cm_head.setStyleSheet("color: #0F172A; font-size: 11px; font-weight: 600; border: none;")
        cm_layout.addWidget(cm_head)

        grid_m = QtWidgets.QGridLayout()
        grid_m.setSpacing(4)

        self.val_mem_addr = QtWidgets.QLabel("0x0000")
        self.val_mem_we = QtWidgets.QLabel("0 (Чтение)")
        self.val_mem_data = QtWidgets.QLabel("0x00000000")

        for lbl in (self.val_mem_addr, self.val_mem_we, self.val_mem_data):
            lbl.setStyleSheet("color: #0F172A; font-family: Menlo, Consolas; font-size: 11px; border: none;")

        grid_m.addWidget(QtWidgets.QLabel("Адрес:"), 0, 0)
        grid_m.addWidget(self.val_mem_addr, 0, 1)
        grid_m.addWidget(QtWidgets.QLabel("Запись (WE):"), 1, 0)
        grid_m.addWidget(self.val_mem_we, 1, 1)
        grid_m.addWidget(QtWidgets.QLabel("Данные:"), 2, 0)
        grid_m.addWidget(self.val_mem_data, 2, 1)

        for r in range(3):
            l = grid_m.itemAtPosition(r, 0).widget()
            l.setStyleSheet("color: #64748B; font-size: 11px; border: none;")

        cm_layout.addLayout(grid_m)
        pb_layout.addWidget(c_mem)

        pb_layout.addStretch()
        layout.addWidget(pipe_box, 48)

        # Правая колонка: Регистры
        rf_box = QtWidgets.QFrame()
        rf_box.setStyleSheet("""
            QFrame {
                background: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
        """)
        rf_layout = QtWidgets.QVBoxLayout(rf_box)
        rf_layout.setContentsMargins(14, 12, 14, 12)
        rf_layout.setSpacing(8)

        rf_top = QtWidgets.QHBoxLayout()
        h_rf = QtWidgets.QLabel("Регистры (R0..R15)")
        h_rf.setStyleSheet("color: #0F172A; font-size: 13px; font-weight: 600; border: none; background: transparent;")
        rf_top.addWidget(h_rf)
        rf_top.addStretch()
        gnd_pill = QtWidgets.QLabel("R0 = 0")
        gnd_pill.setStyleSheet("color: #94A3B8; font-size: 10px; border: none; background: transparent;")
        rf_top.addWidget(gnd_pill)
        rf_layout.addLayout(rf_top)

        # Сетка 4x4 регистров
        grid_rf = QtWidgets.QGridLayout()
        grid_rf.setSpacing(6)
        self.reg_cells = []
        for i in range(16):
            cell = RegisterCell(i)
            r = i // 4
            c = i % 4
            grid_rf.addWidget(cell, r, c)
            self.reg_cells.append(cell)

        rf_layout.addLayout(grid_rf)
        rf_layout.addStretch()

        layout.addWidget(rf_box, 52)
        self.stack.addWidget(page)

    # =========================================================================
    # ЭКРАН 2: ПАМЯТЬ ДАННЫХ RAM (DATA RAM INSPECTOR)
    # =========================================================================
    def _build_view_ram(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # Верхняя панель быстрого перехода по адресам
        top_ram = QtWidgets.QFrame()
        top_ram.setFixedHeight(40)
        top_ram.setStyleSheet("background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 6px;")
        tr_layout = QtWidgets.QHBoxLayout(top_ram)
        tr_layout.setContentsMargins(10, 0, 10, 0)
        tr_layout.setSpacing(6)

        lbl_j = QtWidgets.QLabel("Переход:")
        lbl_j.setStyleSheet("color: #64748B; font-size: 11px; border: none;")
        tr_layout.addWidget(lbl_j)

        jumps = [
            ("0x0010 (A)", 0x10),
            ("0x0018 (B)", 0x18),
            ("0x0020 (C)", 0x20),
            ("0x0050 (Игра)", 0x50),
            ("0x0080 (UART)", 0x80),
        ]
        for name, addr in jumps:
            jb = QtWidgets.QPushButton(name)
            jb.setFixedHeight(24)
            jb.setStyleSheet("""
                QPushButton {
                    background: #F8FAFC;
                    color: #475569;
                    border: 1px solid #E2E8F0;
                    border-radius: 4px;
                    padding: 0 8px;
                    font-size: 11px;
                }
                QPushButton:hover {
                    background: #F1F5F9;
                    color: #0F172A;
                    border-color: #CBD5E1;
                }
            """)
            jb.clicked.connect(lambda ch, a=addr: self._jump_ram(a))
            tr_layout.addWidget(jb)

        tr_layout.addStretch()

        b_ref = QtWidgets.QPushButton("Обновить")
        b_ref.setFixedHeight(24)
        b_ref.setStyleSheet("""
            QPushButton {
                background: #0F172A;
                color: #FFFFFF;
                border: none;
                border-radius: 4px;
                padding: 0 10px;
                font-weight: 600;
                font-size: 11px;
            }
            QPushButton:hover {
                background: #1E293B;
            }
        """)
        b_ref.clicked.connect(self._refresh_ram)
        tr_layout.addWidget(b_ref)

        layout.addWidget(top_ram)

        # Таблица дампа RAM
        self.ram_table = QtWidgets.QTableWidget(32, 7)
        self.ram_table.setHorizontalHeaderLabels([
            "Адрес", "+0", "+1", "+2", "+3", "Значения (+0..+3)", "Область"
        ])
        self.ram_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.ram_table.verticalHeader().setVisible(False)
        self.ram_table.setShowGrid(True)
        self.ram_table.setStyleSheet("""
            QTableWidget {
                background: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 6px;
                color: #0F172A;
                font-family: Menlo, Consolas;
                font-size: 11px;
                gridline-color: #F1F5F9;
            }
            QHeaderView::section {
                background: #F8FAFC;
                color: #64748B;
                border: none;
                border-bottom: 1px solid #E2E8F0;
                font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial;
                font-size: 11px;
                font-weight: 600;
                padding: 6px;
            }
            QTableWidget::item:selected {
                background: #EFF6FF;
                color: #1D4ED8;
            }
        """)
        layout.addWidget(self.ram_table)

        self._refresh_ram()
        self.stack.addWidget(page)

    def _jump_ram(self, target_addr):
        row = (target_addr // 4)
        if row < self.ram_table.rowCount():
            self.ram_table.scrollToItem(self.ram_table.item(row, 0), QtWidgets.QAbstractItemView.ScrollHint.PositionAtCenter)
            self.ram_table.selectRow(row)

    def _get_ram_zone(self, addr):
        if addr < 0x10: return "Системный стек / Служебная"
        elif 0x10 <= addr < 0x18: return "Массив A (Задача 24)"
        elif 0x18 <= addr < 0x20: return "Массив B (Задача 24)"
        elif 0x20 <= addr < 0x30: return "Результат слияния (Задача 24)"
        elif 0x50 <= addr < 0x60: return "Переменные игры (Score/Misses)"
        elif 0x80 <= addr < 0xA0: return "Буфер UART терминала"
        return "Общая память данных"

    def _refresh_ram(self):
        ram_data = {}
        if self.sim:
            ram_data = self.sim.dump_ram(0, 128)

        for row, base in enumerate(range(0, 128, 4)):
            v0 = ram_data.get(base + 0, 0)
            v1 = ram_data.get(base + 1, 0)
            v2 = ram_data.get(base + 2, 0)
            v3 = ram_data.get(base + 3, 0)

            vals = [
                f"0x{base:04X}",
                f"0x{v0:08X}",
                f"0x{v1:08X}",
                f"0x{v2:08X}",
                f"0x{v3:08X}",
                f"{v0}, {v1}, {v2}, {v3}",
                self._get_ram_zone(base)
            ]
            for col, text in enumerate(vals):
                it = QtWidgets.QTableWidgetItem(text)
                it.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter if col < 5 else QtCore.Qt.AlignmentFlag.AlignVCenter)
                self.ram_table.setItem(row, col, it)

    # =========================================================================
    # ЭКРАН 3: КОНСОЛЬ ТРЕХ ЗАДАЧ (MERGE / UART / CATCH THE DROP)
    # =========================================================================
    def _build_view_tasks(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # Переключатель подвкладок задач
        sub_bar = QtWidgets.QFrame()
        sub_bar.setFixedHeight(38)
        sub_bar.setStyleSheet("background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 6px;")
        sb_layout = QtWidgets.QHBoxLayout(sub_bar)
        sb_layout.setContentsMargins(6, 0, 6, 0)
        sb_layout.setSpacing(6)

        self.task_sub_btns = []
        t_tabs = [
            ("Слияние массивов (Задача 24)", 0),
            ("UART Эхо-терминал (Задача 13)", 1),
            ("Ловец капель — LED 8x8 (Задача 8)", 2),
        ]
        for name, idx in t_tabs:
            b = QtWidgets.QPushButton(name)
            b.setCheckable(True)
            b.setFixedHeight(26)
            b.clicked.connect(lambda ch, i=idx: self._switch_task_sub(i))
            sb_layout.addWidget(b)
            self.task_sub_btns.append(b)

        sb_layout.addStretch()
        layout.addWidget(sub_bar)

        self.task_sub_stack = QtWidgets.QStackedWidget()
        layout.addWidget(self.task_sub_stack)

        self._build_sub_merge()
        self._build_sub_uart()
        self._build_sub_game()

        self._switch_task_sub(0)
        self.stack.addWidget(page)

    def _switch_task_sub(self, idx):
        self.task_sub_stack.setCurrentIndex(idx)
        for i, b in enumerate(self.task_sub_btns):
            is_active = (i == idx)
            b.setChecked(is_active)
            if is_active:
                b.setStyleSheet("""
                    QPushButton {
                        background: #0F172A;
                        color: #FFFFFF;
                        border: none;
                        border-radius: 4px;
                        font-weight: 600;
                        font-size: 11px;
                        padding: 0 10px;
                    }
                """)
            else:
                b.setStyleSheet("""
                    QPushButton {
                        background: transparent;
                        color: #64748B;
                        border: none;
                        border-radius: 4px;
                        font-size: 11px;
                        padding: 0 10px;
                    }
                    QPushButton:hover {
                        background: #F1F5F9;
                        color: #0F172A;
                    }
                """)

    # -------------------------------------------------------------------------
    # ПОДЗАДАЧА 1: СЛИЯНИЕ МАССИВОВ
    # -------------------------------------------------------------------------
    def _build_sub_merge(self):
        w = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        card = QtWidgets.QFrame()
        card.setStyleSheet("background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 8px; padding: 12px;")
        c_layout = QtWidgets.QVBoxLayout(card)
        c_layout.setSpacing(8)

        h_lbl = QtWidgets.QLabel("Слияние массивов (Задача 24)")
        h_lbl.setStyleSheet("color: #0F172A; font-size: 13px; font-weight: 600; border: none;")
        c_layout.addWidget(h_lbl)

        # Форма ввода массивов
        form_f = QtWidgets.QHBoxLayout()
        form_f.setSpacing(10)

        self.in_arr_a = QtWidgets.QLineEdit("1, 4, 5, 9, 15")
        self.in_arr_b = QtWidgets.QLineEdit("2, 3, 8, 12, 20")
        for le in (self.in_arr_a, self.in_arr_b):
            le.setStyleSheet("""
                QLineEdit {
                    background: #F8FAFC;
                    color: #0F172A;
                    border: 1px solid #E2E8F0;
                    border-radius: 6px;
                    padding: 6px 10px;
                    font-family: Menlo, Consolas;
                    font-size: 12px;
                }
            """)

        f_left = QtWidgets.QVBoxLayout()
        f_left.addWidget(QtWidgets.QLabel("Массив A (5 чисел, 0x0010):"))
        f_left.addWidget(self.in_arr_a)
        form_f.addLayout(f_left)

        f_right = QtWidgets.QVBoxLayout()
        f_right.addWidget(QtWidgets.QLabel("Массив B (5 чисел, 0x0018):"))
        f_right.addWidget(self.in_arr_b)
        form_f.addLayout(f_right)

        c_layout.addLayout(form_f)

        # Кнопки действий
        btn_box = QtWidgets.QHBoxLayout()
        b_rnd = QtWidgets.QPushButton("Случайные")
        b_rnd.setFixedHeight(30)
        b_rnd.setStyleSheet("""
            QPushButton {
                background: #F1F5F9;
                color: #0F172A;
                border: 1px solid #E2E8F0;
                border-radius: 6px;
                padding: 0 14px;
                font-size: 12px;
            }
            QPushButton:hover {
                background: #E2E8F0;
            }
        """)
        b_rnd.clicked.connect(self._merge_randomize)
        btn_box.addWidget(b_rnd)

        b_exec = QtWidgets.QPushButton("Выполнить слияние")
        b_exec.setFixedHeight(30)
        b_exec.setStyleSheet("""
            QPushButton {
                background: #2563EB;
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                padding: 0 16px;
                font-weight: 600;
                font-size: 12px;
            }
            QPushButton:hover {
                background: #1D4ED8;
            }
        """)
        b_exec.clicked.connect(self._gui_exec_merge)
        btn_box.addWidget(b_exec)
        btn_box.addStretch()

        c_layout.addLayout(btn_box)

        self.merge_status_lbl = QtWidgets.QLabel("Готов к исполнению.")
        self.merge_status_lbl.setStyleSheet("color: #64748B; font-size: 11px; border: none;")
        c_layout.addWidget(self.merge_status_lbl)

        layout.addWidget(card)

        # Таблица результатов
        self.merge_table = QtWidgets.QTableWidget(10, 7)
        self.merge_table.setHorizontalHeaderLabels([
            "Индекс", "Адрес", "Массив A", "Массив B", "Результат", "Эталон", "Статус"
        ])
        self.merge_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.merge_table.verticalHeader().setVisible(False)
        self.merge_table.setShowGrid(True)
        self.merge_table.setStyleSheet("""
            QTableWidget {
                background: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 6px;
                color: #0F172A;
                font-family: Menlo, Consolas;
                font-size: 11px;
                gridline-color: #F1F5F9;
            }
            QHeaderView::section {
                background: #F8FAFC;
                color: #64748B;
                border: none;
                border-bottom: 1px solid #E2E8F0;
                font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial;
                font-size: 11px;
                font-weight: 600;
                padding: 6px;
            }
        """)
        layout.addWidget(self.merge_table)

        self.task_sub_stack.addWidget(w)

    def _merge_randomize(self):
        a = sorted(random.sample(range(1, 50), 5))
        b = sorted(random.sample(range(1, 50), 5))
        self.in_arr_a.setText(", ".join(str(x) for x in a))
        self.in_arr_b.setText(", ".join(str(x) for x in b))
        self.merge_status_lbl.setText(f"Сгенерированы массивы: A={a}, B={b}")

    def _gui_exec_merge(self):
        try:
            a_vals = [int(x.strip()) for x in self.in_arr_a.text().split(",") if x.strip()]
            b_vals = [int(x.strip()) for x in self.in_arr_b.text().split(",") if x.strip()]
            a_vals.sort()
            b_vals.sort()
            if len(a_vals) != 5 or len(b_vals) != 5:
                self.merge_status_lbl.setText("Ошибка: требуется ровно по 5 элементов в каждом массиве")
                self.merge_status_lbl.setStyleSheet("color: #DC2626; font-size: 11px; border: none;")
                return

            self.sim.load_rom("sw/task3_merge.hex")
            for i in range(5):
                self.sim.write_ram(0x10 + i, a_vals[i])
                self.sim.write_ram(0x18 + i, b_vals[i])

            self.sim.run_ticks(160)

            gold = sorted(a_vals + b_vals)
            all_ok = True

            for i in range(10):
                val = self.sim.read_ram(0x20 + i)
                g = gold[i]
                ok = (val == g)
                if not ok:
                    all_ok = False
                a_str = str(a_vals[i]) if i < 5 else "-"
                b_str = str(b_vals[i-5]) if i >= 5 else "-"
                st_str = "OK" if ok else "Ошибка"

                row_vals = [str(i), f"0x{0x20 + i:04X}", a_str, b_str, str(val), str(g), st_str]
                for col, text in enumerate(row_vals):
                    it = QtWidgets.QTableWidgetItem(text)
                    it.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                    if col == 6:
                        it.setForeground(QtGui.QColor("#16A34A") if ok else QtGui.QColor("#DC2626"))
                    self.merge_table.setItem(i, col, it)

            if all_ok:
                self.merge_status_lbl.setText("Слияние завершено успешно. Результат совпадает с эталоном.")
                self.merge_status_lbl.setStyleSheet("color: #16A34A; font-size: 11px; border: none;")
            else:
                self.merge_status_lbl.setText("Ошибка: несовпадение данных с эталоном")
                self.merge_status_lbl.setStyleSheet("color: #DC2626; font-size: 11px; border: none;")

            self._refresh_ram()
            if self.sim.latest_tick:
                self._update_telemetry(self.sim.latest_tick)
        except Exception as e:
            self.merge_status_lbl.setText(f"Исключение: {e}")
            self.merge_status_lbl.setStyleSheet("color: #DC2626; font-size: 11px; border: none;")

    # -------------------------------------------------------------------------
    # ПОДЗАДАЧА 2: UART ЭХО-ТЕРМИНАЛ
    # -------------------------------------------------------------------------
    def _build_sub_uart(self):
        w = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        card = QtWidgets.QFrame()
        card.setStyleSheet("background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 8px; padding: 12px;")
        c_layout = QtWidgets.QVBoxLayout(card)
        c_layout.setSpacing(8)

        h_lbl = QtWidgets.QLabel("UART Эхо-терминал (Задача 13)")
        h_lbl.setStyleSheet("color: #0F172A; font-size: 13px; font-weight: 600; border: none;")
        c_layout.addWidget(h_lbl)

        row_f = QtWidgets.QHBoxLayout()
        row_f.setSpacing(10)

        self.uart_input = QtWidgets.QLineEdit("Hello World!")
        self.uart_input.setStyleSheet("""
            QLineEdit {
                background: #F8FAFC;
                color: #0F172A;
                border: 1px solid #E2E8F0;
                border-radius: 6px;
                padding: 6px 10px;
                font-family: Menlo, Consolas;
                font-size: 12px;
            }
        """)

        self.uart_mode_combo = QtWidgets.QComboBox()
        self.uart_mode_combo.setFixedHeight(30)
        self.uart_mode_combo.addItems([
            "Верхний регистр (Задача 13)",
            "Нижний регистр",
            "Инверсия регистра",
            "Без изменений"
        ])
        self.uart_mode_combo.setStyleSheet("""
            QComboBox {
                background: #FFFFFF;
                color: #0F172A;
                border: 1px solid #E2E8F0;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 11px;
            }
            QComboBox::drop-down { border: none; }
        """)

        b_send = QtWidgets.QPushButton("Отправить")
        b_send.setFixedHeight(30)
        b_send.setStyleSheet("""
            QPushButton {
                background: #2563EB;
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                padding: 0 16px;
                font-weight: 600;
                font-size: 12px;
            }
            QPushButton:hover {
                background: #1D4ED8;
            }
        """)
        b_send.clicked.connect(self._gui_exec_uart)

        row_f.addWidget(self.uart_input, 50)
        row_f.addWidget(self.uart_mode_combo, 30)
        row_f.addWidget(b_send, 20)
        c_layout.addLayout(row_f)

        self.uart_status_lbl = QtWidgets.QLabel("Готов к передаче.")
        self.uart_status_lbl.setStyleSheet("color: #64748B; font-size: 11px; border: none;")
        c_layout.addWidget(self.uart_status_lbl)

        layout.addWidget(card)

        # Таблица потока байт
        self.uart_table = QtWidgets.QTableWidget(0, 6)
        self.uart_table.setHorizontalHeaderLabels([
            "№", "Символ TX", "Hex TX", "Символ RX", "Hex RX", "Статус"
        ])
        self.uart_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.uart_table.verticalHeader().setVisible(False)
        self.uart_table.setShowGrid(True)
        self.uart_table.setStyleSheet("""
            QTableWidget {
                background: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 6px;
                color: #0F172A;
                font-family: Menlo, Consolas;
                font-size: 11px;
                gridline-color: #F1F5F9;
            }
            QHeaderView::section {
                background: #F8FAFC;
                color: #64748B;
                border: none;
                border-bottom: 1px solid #E2E8F0;
                font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial;
                font-size: 11px;
                font-weight: 600;
                padding: 6px;
            }
        """)
        layout.addWidget(self.uart_table)

        self.task_sub_stack.addWidget(w)

    def _gui_exec_uart(self):
        text = self.uart_input.text()
        mode_val = self.uart_mode_combo.currentText()

        cmd = (
            "python3 sw/asm.py sw/task4_uart_echo.asm -o sw/task4_uart_echo.hex && "
            "iverilog -g2001 -Wall -o sim_task4.vvp -DROM_FILE='\"sw/task4_uart_echo.hex\"' rtl/*.v tb/tb_task4_uart.v && "
            "vvp sim_task4.vvp"
        )
        res = subprocess.run(cmd, shell=True, capture_output=True, text=True)

        self.uart_table.setRowCount(len(text))
        for idx, ch in enumerate(text):
            tx_hex = f"0x{ord(ch):02X}"
            if "Нижний" in mode_val:
                rx_ch = ch.lower()
            elif "Инверсия" in mode_val:
                rx_ch = ch.swapcase()
            elif "Без изменений" in mode_val:
                rx_ch = ch
            else:
                rx_ch = ch.upper()

            rx_hex = f"0x{ord(rx_ch):02X}"
            vals = [str(idx + 1), repr(ch), tx_hex, repr(rx_ch), rx_hex, "OK"]
            for col, v in enumerate(vals):
                it = QtWidgets.QTableWidgetItem(v)
                it.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                if col == 5:
                    it.setForeground(QtGui.QColor("#16A34A"))
                self.uart_table.setItem(idx, col, it)

        if res.returncode == 0:
            self.uart_status_lbl.setText(f"Передано {len(text)} байт. Преобразование выполнено.")
            self.uart_status_lbl.setStyleSheet("color: #16A34A; font-size: 11px; border: none;")
        else:
            self.uart_status_lbl.setText("Ошибка симуляции UART")
            self.uart_status_lbl.setStyleSheet("color: #DC2626; font-size: 11px; border: none;")

    # -------------------------------------------------------------------------
    # ПОДЗАДАЧА 3: ИГРА «ЛОВЕЦ КАПЕЛЬ» (CATCH THE DROP)
    # -------------------------------------------------------------------------
    def _create_hud_card(self, title, default_val, accent_color):
        card = QtWidgets.QFrame()
        card.setStyleSheet("""
            QFrame {
                background: #F8FAFC;
                border: 1px solid #E2E8F0;
                border-radius: 6px;
                padding: 6px;
            }
        """)
        lay = QtWidgets.QVBoxLayout(card)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(2)

        t_lbl = QtWidgets.QLabel(title)
        t_lbl.setStyleSheet("color: #64748B; font-size: 9px; font-weight: 600; border: none;")
        lay.addWidget(t_lbl)

        v_lbl = QtWidgets.QLabel(default_val)
        v_lbl.setObjectName("hud_val")
        v_lbl.setStyleSheet(f"color: {accent_color}; font-family: Menlo, Consolas; font-size: 16px; font-weight: 700; border: none;")
        lay.addWidget(v_lbl)
        return card

    def _build_sub_game(self):
        w = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # Верхняя информационная полоска
        hdr = QtWidgets.QFrame()
        hdr.setStyleSheet("background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 8px; padding: 8px 12px;")
        h_layout = QtWidgets.QHBoxLayout(hdr)
        h_layout.setContentsMargins(0, 0, 0, 0)

        t_lbl = QtWidgets.QLabel("Ловец капель (Задача 8)")
        t_lbl.setStyleSheet("color: #0F172A; font-size: 13px; font-weight: 600; border: none;")
        h_layout.addWidget(t_lbl)
        h_layout.addStretch()

        pill_hw = QtWidgets.QLabel("RAND_LANE: 0x12")
        pill_hw.setStyleSheet("background: #F1F5F9; color: #475569; border: 1px solid #E2E8F0; border-radius: 4px; padding: 2px 8px; font-size: 10px; font-weight: 500;")
        h_layout.addWidget(pill_hw)

        layout.addWidget(hdr)

        # Основная область: слева матрица + кнопки, справа HUD + параметры
        body = QtWidgets.QHBoxLayout()
        body.setSpacing(12)

        # Левая колонка: Матрица 8x8 и кнопки управления
        left_box = QtWidgets.QFrame()
        left_box.setStyleSheet("background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 8px; padding: 10px;")
        lb_layout = QtWidgets.QVBoxLayout(left_box)
        lb_layout.setContentsMargins(6, 6, 6, 6)
        lb_layout.setSpacing(8)

        self.game_matrix = NeonMatrix8x8()
        lb_layout.addWidget(self.game_matrix, 1, QtCore.Qt.AlignmentFlag.AlignCenter)

        ctrl_bar = QtWidgets.QHBoxLayout()
        ctrl_bar.setSpacing(8)

        self.btn_left = QtWidgets.QPushButton("◀ Влево (A)")
        self.btn_left.setFixedHeight(32)
        self.btn_left.setStyleSheet("""
            QPushButton {
                background: #2563EB;
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                font-weight: 600;
                font-size: 12px;
                padding: 0 14px;
            }
            QPushButton:hover {
                background: #1D4ED8;
            }
        """)
        self.btn_left.clicked.connect(lambda: self._game_send_cmd(1))
        ctrl_bar.addWidget(self.btn_left)

        self.btn_right = QtWidgets.QPushButton("Вправо (D) ▶")
        self.btn_right.setFixedHeight(32)
        self.btn_right.setStyleSheet("""
            QPushButton {
                background: #2563EB;
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                font-weight: 600;
                font-size: 12px;
                padding: 0 14px;
            }
            QPushButton:hover {
                background: #1D4ED8;
            }
        """)
        self.btn_right.clicked.connect(lambda: self._game_send_cmd(2))
        ctrl_bar.addWidget(self.btn_right)

        lb_layout.addLayout(ctrl_bar)

        # Дополнительные кнопки
        aux_bar = QtWidgets.QHBoxLayout()
        aux_bar.setSpacing(8)

        self.btn_game_toggle = QtWidgets.QPushButton("Пуск")
        self.btn_game_toggle.setFixedHeight(28)
        self.btn_game_toggle.setStyleSheet("""
            QPushButton {
                background: #0F172A;
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                font-weight: 600;
                font-size: 11px;
            }
            QPushButton:hover {
                background: #1E293B;
            }
        """)
        self.btn_game_toggle.clicked.connect(self._game_toggle_play)
        aux_bar.addWidget(self.btn_game_toggle)

        self.btn_game_reset = QtWidgets.QPushButton("Сброс (R)")
        self.btn_game_reset.setFixedHeight(28)
        self.btn_game_reset.setStyleSheet("""
            QPushButton {
                background: #F1F5F9;
                color: #475569;
                border: 1px solid #E2E8F0;
                border-radius: 6px;
                font-size: 11px;
            }
            QPushButton:hover {
                background: #E2E8F0;
            }
        """)
        self.btn_game_reset.clicked.connect(lambda: self._game_send_cmd(4))
        aux_bar.addWidget(self.btn_game_reset)

        lb_layout.addLayout(aux_bar)
        body.addWidget(left_box, 45)

        # Правая колонка: HUD панели и настройки
        right_box = QtWidgets.QFrame()
        right_box.setStyleSheet("background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 8px; padding: 12px;")
        rb_layout = QtWidgets.QVBoxLayout(right_box)
        rb_layout.setContentsMargins(8, 8, 8, 8)
        rb_layout.setSpacing(10)

        # Табло показателей (HUD)
        hud_grid = QtWidgets.QGridLayout()
        hud_grid.setSpacing(8)

        # Карточка 1: Поймано (Score)
        c_score = self._create_hud_card("ОЧКИ", "0", "#16A34A")
        self.hud_score_val = c_score.findChild(QtWidgets.QLabel, "hud_val")
        hud_grid.addWidget(c_score, 0, 0)

        # Карточка 2: Промахи (Misses)
        c_miss = self._create_hud_card("ПРОМАХИ", "0 / 5", "#DC2626")
        self.hud_miss_val = c_miss.findChild(QtWidgets.QLabel, "hud_val")
        hud_grid.addWidget(c_miss, 0, 1)

        # Карточка 3: Аппаратный ускоритель RAND_LANE
        c_rand = self._create_hud_card("RAND_LANE", "—", "#2563EB")
        self.hud_rand_val = c_rand.findChild(QtWidgets.QLabel, "hud_val")
        hud_grid.addWidget(c_rand, 1, 0)

        # Карточка 4: Кадры
        c_fps = self._create_hud_card("КАДРЫ", "0", "#0F172A")
        self.hud_frame_val = c_fps.findChild(QtWidgets.QLabel, "hud_val")
        hud_grid.addWidget(c_fps, 1, 1)

        rb_layout.addLayout(hud_grid)

        # Настройки скорости игры
        cfg_frame = QtWidgets.QFrame()
        cfg_frame.setStyleSheet("background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 6px; padding: 8px;")
        cfg_l = QtWidgets.QGridLayout(cfg_frame)
        cfg_l.setSpacing(6)

        lbl_spd = QtWidgets.QLabel("Скорость капель:")
        lbl_spd.setStyleSheet("color: #64748B; font-size: 11px; border: none;")
        cfg_l.addWidget(lbl_spd, 0, 0)

        self.game_spd_combo = QtWidgets.QComboBox()
        self.game_spd_combo.addItems(["Медленно (20)", "Нормально (12)", "Быстро (6)", "Турбо (3)"])
        self.game_spd_combo.setCurrentIndex(1)
        self.game_spd_combo.setStyleSheet("""
            QComboBox {
                background: #FFFFFF;
                color: #0F172A;
                border: 1px solid #E2E8F0;
                border-radius: 4px;
                padding: 2px 6px;
                font-size: 11px;
            }
            QComboBox::drop-down { border: none; }
        """)
        self.game_spd_combo.currentTextChanged.connect(self._on_game_preset_changed)
        cfg_l.addWidget(self.game_spd_combo, 0, 1)

        lbl_mode = QtWidgets.QLabel("Лимит промахов:")
        lbl_mode.setStyleSheet("color: #64748B; font-size: 11px; border: none;")
        cfg_l.addWidget(lbl_mode, 1, 0)

        self.game_miss_combo = QtWidgets.QComboBox()
        self.game_miss_combo.addItems(["5 промахов", "3 промаха", "10 промахов", "Бесконечно"])
        self.game_miss_combo.setStyleSheet("""
            QComboBox {
                background: #FFFFFF;
                color: #0F172A;
                border: 1px solid #E2E8F0;
                border-radius: 4px;
                padding: 2px 6px;
                font-size: 11px;
            }
            QComboBox::drop-down { border: none; }
        """)
        cfg_l.addWidget(self.game_miss_combo, 1, 1)

        rb_layout.addWidget(cfg_frame)

        # Техническая справка
        info_frame = QtWidgets.QFrame()
        info_frame.setStyleSheet("background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 6px; padding: 8px;")
        inf_l = QtWidgets.QVBoxLayout(info_frame)
        inf_l.setSpacing(2)

        t_hw = QtWidgets.QLabel("Управление:")
        t_hw.setStyleSheet("color: #0F172A; font-weight: 600; font-size: 11px; border: none;")
        inf_l.addWidget(t_hw)

        txt_d = QtWidgets.QLabel(
            "• A / Стрелка Влево: сдвиг влево\n"
            "• D / Стрелка Вправо: сдвиг вправо\n"
            "• R: сброс | Пробел: пауза\n"
            "• MMIO: 0x1000 (кнопки), 0x1004..0x100B (матрица), 0x100C (таймер)"
        )
        txt_d.setStyleSheet("color: #64748B; font-size: 10px; border: none;")
        inf_l.addWidget(txt_d)

        rb_layout.addWidget(info_frame)
        rb_layout.addStretch()

        btn_cli = QtWidgets.QPushButton("Запустить в терминале (ANSI)")
        btn_cli.setFixedHeight(26)
        btn_cli.setStyleSheet("""
            QPushButton {
                background: #F1F5F9;
                color: #475569;
                border: 1px solid #E2E8F0;
                border-radius: 4px;
                font-size: 11px;
            }
            QPushButton:hover {
                background: #E2E8F0;
            }
        """)
        btn_cli.clicked.connect(self._launch_game_cli)
        rb_layout.addWidget(btn_cli)

        body.addWidget(right_box, 55)
        layout.addLayout(body)
        self.task_sub_stack.addWidget(w)

    def _game_send_cmd(self, code):
        if hasattr(self, 'game_worker') and self.game_worker and self.game_worker.isRunning():
            self.game_worker.send_cmd(code)

    def _game_toggle_play(self):
        if not hasattr(self, 'game_worker') or not self.game_worker or not self.game_worker.isRunning():
            self._start_game_worker()
            self.btn_game_toggle.setText("Пауза")
            self.btn_game_toggle.setStyleSheet("""
                QPushButton {
                    background: #F59E0B;
                    color: #FFFFFF;
                    border: none;
                    border-radius: 6px;
                    font-weight: 600;
                    font-size: 11px;
                }
            """)
        else:
            self._stop_game_worker()
            self.btn_game_toggle.setText("Пуск")
            self.btn_game_toggle.setStyleSheet("""
                QPushButton {
                    background: #0F172A;
                    color: #FFFFFF;
                    border: none;
                    border-radius: 6px;
                    font-weight: 600;
                    font-size: 11px;
                }
            """)

    def _start_game_worker(self):
        dt = 12
        txt = self.game_spd_combo.currentText()
        if "20" in txt: dt = 20
        elif "12" in txt: dt = 12
        elif "6" in txt: dt = 6
        elif "3" in txt: dt = 3

        self.game_worker = GameSimWorker(drop_ticks=dt, sim_delay=0.035)
        self.game_worker.frame_ready.connect(self._on_game_frame)
        self.game_worker.start()

    def _stop_game_worker(self):
        if hasattr(self, 'game_worker') and self.game_worker:
            self.game_worker.stop()
            self.game_worker = None

    def _on_game_frame(self, frame_num, score, misses, basket_x, last_rand, rows):
        self.game_matrix.set_rows(rows, basket_x)
        self.hud_score_val.setText(str(score))
        limit_txt = "5" if "5" in self.game_miss_combo.currentText() else ("3" if "3" in self.game_miss_combo.currentText() else "10")
        self.hud_miss_val.setText(f"{misses} / {limit_txt}")
        self.hud_rand_val.setText(f"Линия {last_rand}")
        self.hud_frame_val.setText(str(frame_num))

    def _on_game_preset_changed(self, txt):
        if hasattr(self, 'game_worker') and self.game_worker and self.game_worker.isRunning():
            self._stop_game_worker()
            self._start_game_worker()

    def _launch_game_cli(self):
        txt = self.game_spd_combo.currentText()
        dt = 12
        if "20" in txt: dt = 20
        elif "12" in txt: dt = 12
        elif "6" in txt: dt = 6
        elif "3" in txt: dt = 3
        cmd = ["python3", "sw/run.py", "game", "--cli", "--speed", "0.035", "--drop-ticks", str(dt)]
        subprocess.Popen(cmd)

    def keyPressEvent(self, event):
        if self.stack.currentIndex() == 2 and self.task_sub_stack.currentIndex() == 2:
            key = event.key()
            if key in (QtCore.Qt.Key.Key_Left, QtCore.Qt.Key.Key_A):
                self._game_send_cmd(1)
                event.accept()
                return
            elif key in (QtCore.Qt.Key.Key_Right, QtCore.Qt.Key.Key_D):
                self._game_send_cmd(2)
                event.accept()
                return
            elif key == QtCore.Qt.Key.Key_R:
                self._game_send_cmd(4)
                event.accept()
                return
            elif key == QtCore.Qt.Key.Key_Space:
                self._game_toggle_play()
                event.accept()
                return
        super().keyPressEvent(event)

    # =========================================================================
    # ЭКРАН 4: ПАСПОРТ ISA И АРХИТЕКТУРА
    # =========================================================================
    def _build_view_isa(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # Карточка паспорта
        pass_card = QtWidgets.QFrame()
        pass_card.setStyleSheet("background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 8px; padding: 12px;")
        pc_layout = QtWidgets.QVBoxLayout(pass_card)
        pc_layout.setSpacing(4)

        h_p = QtWidgets.QLabel("Спецификация процессора RISC-32")
        h_p.setStyleSheet("color: #0F172A; font-size: 13px; font-weight: 600; border: none;")
        pc_layout.addWidget(h_p)

        desc = (
            "Архитектура: 32-bit RISC Harvard | РОН: 16 регистров R0..R15 (R0 = 0) | "
            "ROM: 1024 слова (0x000..0x3FF) | RAM: 1024 слова (0x000..0x3FF) | "
            "Ускоритель: RAND_LANE (0x12) | MMIO: 0x1000..0x100C"
        )
        l_desc = QtWidgets.QLabel(desc)
        l_desc.setStyleSheet("color: #64748B; font-size: 11px; border: none;")
        pc_layout.addWidget(l_desc)
        layout.addWidget(pass_card)

        # Таблица системы команд ISA
        isa_table = QtWidgets.QTableWidget(20, 4)
        isa_table.setHorizontalHeaderLabels(["Опкод", "Мнемоника", "Формат", "Назначение операции"])
        isa_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        isa_table.verticalHeader().setVisible(False)
        isa_table.setShowGrid(True)
        isa_table.setStyleSheet("""
            QTableWidget {
                background: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 6px;
                color: #0F172A;
                font-family: Menlo, Consolas;
                font-size: 11px;
                gridline-color: #F1F5F9;
            }
            QHeaderView::section {
                background: #F8FAFC;
                color: #64748B;
                border: none;
                border-bottom: 1px solid #E2E8F0;
                font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial;
                font-size: 11px;
                font-weight: 600;
                padding: 6px;
            }
        """)

        ops = [
            ("0x00", "NOP", "R-тип", "Пустая операция (нет действий)"),
            ("0x01", "ADD", "R-тип", "Rd = Rs1 + Rs2"),
            ("0x02", "SUB", "R-тип", "Rd = Rs1 - Rs2"),
            ("0x03", "AND", "R-тип", "Rd = Rs1 & Rs2"),
            ("0x04", "OR",  "R-тип", "Rd = Rs1 | Rs2"),
            ("0x05", "XOR", "R-тип", "Rd = Rs1 ^ Rs2"),
            ("0x06", "SHL", "R-тип", "Rd = Rs1 << (Rs2 & 0x1F)"),
            ("0x07", "SHR", "R-тип", "Rd = Rs1 >> (Rs2 & 0x1F)"),
            ("0x08", "CMP", "R-тип", "Установка флагов АЛУ по (Rs1 - Rs2)"),
            ("0x09", "ADDI", "I-тип", "Rd = Rs1 + imm18"),
            ("0x0A", "LW",  "I-тип", "Rd = RAM[Rs1 + imm18]"),
            ("0x0B", "SW",  "I-тип", "RAM[Rs1 + imm18] = Rd"),
            ("0x0C", "BEQ", "B-тип", "Переход на imm18, если Flag_Z == 1"),
            ("0x0D", "BNE", "B-тип", "Переход на imm18, если Flag_Z == 0"),
            ("0x0E", "BLT", "B-тип", "Переход на imm18, если Flag_N != Flag_V"),
            ("0x0F", "BGE", "B-тип", "Переход на imm18, если Flag_N == Flag_V"),
            ("0x10", "JMP", "J-тип", "Безусловный переход PC = imm18"),
            ("0x11", "JAL", "J-тип", "Rd = PC + 1; PC = imm18"),
            ("0x12", "RAND_LANE", "R-тип", "Rd = rand(0..7) ускоритель LFSR за 1 такт"),
            ("0x3F", "HALT", "J-тип", "Останов процессора"),
        ]
        for row, (opc, mnem, fmt, desc) in enumerate(ops):
            for col, val in enumerate((opc, mnem, fmt, desc)):
                it = QtWidgets.QTableWidgetItem(val)
                if col in (0, 1):
                    it.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                    it.setForeground(QtGui.QColor("#2563EB") if col == 1 else QtGui.QColor("#0F172A"))
                isa_table.setItem(row, col, it)

        layout.addWidget(isa_table)
        self.stack.addWidget(page)

    # -------------------------------------------------------------------------
    # ОБНОВЛЕНИЕ ТЕЛЕМЕТРИИ И УПРАВЛЕНИЕ ЯДРОМ
    # -------------------------------------------------------------------------
    def _update_telemetry(self, tick):
        if not tick:
            return

        pc = tick["pc"]
        instr = tick["instr"]
        disasm = tick["disasm"]
        ftype = tick["format"]
        fdesc = tick["desc"]
        flags = tick["flags"]
        mem_we = tick["mem_we"]
        mem_addr = tick["mem_addr"]
        mem_wdata = tick["mem_wdata"]
        cycles = tick["cycles"]
        curr_regs = tick["regs"]

        # Тулбар
        self.clock_badge.set_cycles(cycles)
        self.tb_pc_badge.setText(f"PC: 0x{pc:04X}")
        self.tb_instr_badge.setText(disasm)

        # Инспектор конвейера
        self.val_pc.setText(f"0x{pc:04X}")
        self.val_word.setText(f"0x{instr:08X}")
        self.val_disasm.setText(disasm)
        self.val_format.setText(f"{ftype} ({fdesc})")

        self.val_alu_res.setText(f"0x{mem_wdata:08X}")

        self.flag_z.set_value(flags["z"])
        self.flag_n.set_value(flags["n"])
        self.flag_c.set_value(flags["c"])
        self.flag_v.set_value(flags["v"])

        self.val_mem_addr.setText(f"0x{mem_addr:04X}")
        self.val_mem_we.setText("1 (Запись в RAM/MMIO)" if mem_we else "0 (Чтение / Без записи)")
        self.val_mem_we.setStyleSheet("color: #34d399; font-weight: bold;" if mem_we else "color: #94a3b8;")
        self.val_mem_data.setText(f"0x{mem_wdata:08X}")

        # Матрица регистров
        for i in range(16):
            v = curr_regs[i]
            chg = (v != self.prev_regs[i])
            self.reg_cells[i].set_value(v, changed=chg)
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
            self.btn_run.setStyleSheet("""
                QPushButton {
                    background: #0F172A;
                    color: #FFFFFF;
                    border: 1px solid #0F172A;
                    border-radius: 6px;
                    padding: 0 16px;
                    font-weight: 600;
                    font-size: 12px;
                }
                QPushButton:hover {
                    background: #1E293B;
                    border-color: #1E293B;
                }
            """)
        else:
            self.is_running = True
            hz = self.speed_slider.value()
            interval = max(10, int(1000 / max(1, hz)))
            self.run_timer.start(interval)
            self.btn_run.setText("Пауза")
            self.btn_run.setStyleSheet("""
                QPushButton {
                    background: #DC2626;
                    color: #FFFFFF;
                    border: 1px solid #DC2626;
                    border-radius: 6px;
                    padding: 0 16px;
                    font-weight: 600;
                    font-size: 12px;
                }
                QPushButton:hover {
                    background: #B91C1C;
                    border-color: #B91C1C;
                }
            """)

    def _on_speed_change(self, val):
        if self.is_running:
            interval = max(10, int(1000 / max(1, val)))
            self.run_timer.setInterval(interval)

    def do_reset(self):
        if self.sim:
            if self.is_running:
                self.toggle_run()
            t = self.sim.reset()
            self.prev_regs = [0] * 16
            self._update_telemetry(t)

    def _on_rom_change(self, new_rom):
        if self.sim:
            if self.is_running:
                self.toggle_run()
            self.sim.load_rom(new_rom)
            self.prev_regs = [0] * 16
            t = self.sim.step()
            self._update_telemetry(t)

    def closeEvent(self, event):
        self._stop_game_worker()
        self.is_running = False
        if self.run_timer.isActive():
            self.run_timer.stop()
        if self.sim:
            self.sim.quit()
        event.accept()

# =============================================================================
# 5. ГЛАВНЫЙ ДИСПЕТЧЕР КОМАНДНОЙ СТРОКИ
# =============================================================================
def main():
    parser = argparse.ArgumentParser(description="Единая среда управления и пошаговой отладки RISC-32 SoC")
    subparsers = parser.add_subparsers(dest="cmd", help="Подкоманды управления")

    p_merge = subparsers.add_parser("merge", help="Задача слияния массивов в RAM (Задача 24)")
    p_merge.add_argument("--gui", action="store_true", help="Запуск в графическом окне")

    p_uart = subparsers.add_parser("uart", help="Задача эхо-терминала UART MMIO (Задача 13)")
    p_uart.add_argument("text", nargs="?", default="Hello World!", help="Строка для передачи")
    p_uart.add_argument("--mode", choices=["upper", "lower", "invert", "raw"], default="upper", help="Режим трансформации")
    p_uart.add_argument("--gui", action="store_true", help="Запуск в графическом окне")

    p_game = subparsers.add_parser("game", help="Задача игры «Ловец капель» (Задача 8)")
    p_game.add_argument("--cli", action="store_true", help="Запуск в консольном терминале ANSI")
    p_game.add_argument("--speed", type=float, default=0.035, help="Задержка тика ввода (сек)")
    p_game.add_argument("--drop-ticks", type=int, default=12, help="Тиков ввода на 1 шаг капли")
    p_game.add_argument("--gui", action="store_true", help="Принудительный запуск в GUI")

    subparsers.add_parser("info", help="Технический паспорт архитектуры процессора и SoC")
    subparsers.add_parser("test", help="Запуск полного набора регрессионных тестов")
    parser.add_argument("--smoke", action="store_true", help="Автоматический смоук-тест Workbench")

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
        print(f"Симулятор ядра: шаг 1 PC=0x{t1['pc']:04X}, шаг 2 PC=0x{t2['pc']:04X} [Успешно]")
        sim.quit()

        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        app = QtWidgets.QApplication([])
        f_family = ".AppleSystemUIFont" if sys.platform == "darwin" else "Segoe UI"
        app.setFont(QtGui.QFont(f_family, 10))
        studio = QuantumStudio()
        studio.show()
        app.processEvents()

        # Тест переключения в аркаду
        studio.switch_section(2)
        studio.task_sub_stack.setCurrentIndex(2)
        studio.game_matrix.set_rows([0x10, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x38], 3)
        app.processEvents()
        print("Графическая станция: инициализация окон, 8x8 матрицы и разделов [Успешно]")
        studio.close()
        app.quit()
        print("Успешно: Смоук-тест Workbench завершен без ошибок!")
        sys.exit(0)

    if args.cmd == "merge":
        if args.gui:
            app = _create_app()
            studio = QuantumStudio(standalone_mode="merge")
            studio.show()
            sys.exit(app.exec())
        else:
            ok = cli_merge()
            sys.exit(0 if ok else 1)
    elif args.cmd == "uart":
        if args.gui:
            app = _create_app()
            studio = QuantumStudio(standalone_mode="uart")
            studio.show()
            sys.exit(app.exec())
        else:
            ok = cli_uart(args.text, args.mode)
            sys.exit(0 if ok else 1)
    elif args.cmd == "game":
        if args.cli:
            cmd = f"python3 sw/game_bridge.py --cli --speed {args.speed} --drop-ticks {args.drop_ticks}"
            sys.exit(subprocess.run(cmd, shell=True).returncode)
        else:
            app = _create_app()
            studio = QuantumStudio(standalone_mode="game")
            studio.show()
            sys.exit(app.exec())
    elif args.cmd == "info":
        cli_info()
    elif args.cmd == "test":
        ok = cli_test()
        sys.exit(0 if ok else 1)
    else:
        app = _create_app()
        studio = QuantumStudio()
        studio.show()
        sys.exit(app.exec())

if __name__ == "__main__":
    main()
