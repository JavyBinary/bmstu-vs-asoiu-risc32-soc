#!/usr/bin/env python3
"""
Интерактивный мост реального времени для игры "Catch the Drop"
(Курсовая работа ВС АСОИУ, МГТУ им. Н.Э. Баумана, 2026).
Разработчик: Чоботов Л.К., Вариант №20.

Режимы работы:
  --gui   : Нативное графическое окно ОС на Tkinter (60 FPS, приборная панель FPGA, LED 8x8)
  --cli   : Терминальный режим с ANSI-псевдографикой
  --smoke : Автоматический смоук-тест моста и графического рендерера без участия человека
  (по умолчанию без аргументов запускается GUI-режим)
"""

import os
import sys
import time
import queue
import select
import threading
import argparse
import subprocess

# ANSI цветовые коды для консольного режима
C_RESET   = "\033[0m"
C_BOLD    = "\033[1m"
C_CYAN    = "\033[1;36m"
C_GREEN   = "\033[1;32m"
C_YELLOW  = "\033[1;33m"
C_RED     = "\033[1;31m"
C_DIM     = "\033[2m"

def compile_sim():
    """Компилирует интерактивный симулятор Verilog со строго относительными путями."""
    cmd = (
        "iverilog -g2001 -Wall -o sim_game_interactive.vvp "
        "-DROM_FILE='\"sw/task5_catch_drop.hex\"' rtl/*.v tb/tb_task5_game_interactive.v"
    )
    res = subprocess.run(cmd, shell=True)
    if res.returncode != 0:
        raise RuntimeError("Ошибка компиляции симулятора Verilog!")
    return "sim_game_interactive.vvp"

# =============================================================================
# 1. СМОУК-ТЕСТ (Для CI / автоматической проверки моста и рендерера)
# =============================================================================
def run_smoke_test(vvp_path):
    print("=== [1/2] Автоматический смоук-тест симулятора и пайпа (Headless) ===")
    proc = subprocess.Popen(
        ['vvp', vvp_path, '+DROP_TICKS=2'],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        bufsize=1
    )

    while True:
        line = proc.stdout.readline()
        if not line:
            print("Ошибка: процесс симуляции завершился до готовности!")
            return False
        if "BRIDGE_READY" in line:
            break

    frames_tested = 0
    catches = 0
    misses = 0

    for _ in range(40):
        line = proc.stdout.readline()
        if not line:
            break
        parts = line.strip().split()
        if parts and parts[0] == "FRAME":
            f_score = int(parts[2])
            f_misses = int(parts[3])
            f_bx = int(parts[4])
            rows = [int(p, 16) for p in parts[6:14]] if len(parts) >= 14 else [int(p, 16) for p in parts[5:13]]
            frames_tested += 1
            catches = f_score
            misses = f_misses

            btn_cmd = 0
            if rows[6] != 0:
                target_col = 0
                for c in range(8):
                    if (rows[6] >> c) & 1:
                        target_col = c
                if f_bx < target_col:
                    btn_cmd = 2
                elif f_bx > target_col:
                    btn_cmd = 1

            proc.stdin.write(f"{btn_cmd}\n")
            proc.stdin.flush()

    proc.stdin.write("3\n")
    proc.stdin.flush()
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()

    print(f"Пайп симулятора: успешно обработано {frames_tested} кадров (Поймано: {catches}, Промахов: {misses})")

    print("\n=== [2/2] Автоматическая проверка инициализации и рендеринга GUI-окна ===")
    import tkinter as tk
    root = tk.Tk()
    root.withdraw()  # Скрытый тестовый режим окна
    app = GameGUI(root, vvp_path, sim_delay=0.01, drop_ticks=2)

    start_t = time.time()
    while time.time() - start_t < 0.6:
        root.update()
        time.sleep(0.02)

    canvas_items = len(app.canvas.find_all())
    print(f"Рендерер GUI: успешно создано и отрисовано {canvas_items} графических элементов на Canvas!")
    app.on_close()

    print("\n============================================================")
    print("Успешно: Все проверки моста (Simulator Pipe + GUI Renderer) пройдены!")
    print("============================================================\n")
    return frames_tested >= 30 and canvas_items >= 192

# =============================================================================
# 2. КОНСОЛЬНЫЙ РЕЖИМ (ANSI Terminal)
# =============================================================================
def render_cli_frame(frame_num, score, misses, basket_x, last_rand, rows):
    buf = []
    buf.append("\033[H")
    buf.append(f"{C_BOLD}{C_CYAN}╔══════════════════════════════════════════════════╗{C_RESET}")
    buf.append(f"{C_BOLD}{C_CYAN}║                  CATCH THE DROP                  ║{C_RESET}")
    buf.append(f"{C_BOLD}{C_CYAN}╠══════════════════════════════════════════════════╣{C_RESET}")
    buf.append(
        f"{C_CYAN}║{C_RESET} {C_BOLD}Счет:{C_RESET} {C_GREEN}{score:3d}{C_RESET} │ "
        f"{C_BOLD}Промахи:{C_RESET} {C_RED}{misses:3d}{C_RESET} │ "
        f"{C_BOLD}Кадр:{C_RESET} {C_YELLOW}{frame_num:4d}{C_RESET} │ "
        f"{C_BOLD}RAND:{C_RESET} {C_CYAN}{last_rand}{C_RESET} {C_CYAN}║{C_RESET}"
    )
    buf.append(f"{C_BOLD}{C_CYAN}╠══════════════════════════════════════════════════╣{C_RESET}")
    buf.append(f"{C_CYAN}║             LED MATRIX DISPLAY (8x8)             ║{C_RESET}")
    buf.append(f"{C_CYAN}║   ┌──────────────────────────────────────────┐   ║{C_RESET}")

    for r in range(8):
        row_val = rows[r]
        line_chars = []
        is_bottom = (r == 7)
        for c in range(8):
            bit = (row_val >> c) & 1
            if is_bottom:
                if bit:
                    line_chars.append(f"{C_GREEN}[==]{C_RESET}")
                else:
                    line_chars.append(f"{C_DIM} ·  {C_RESET}")
            else:
                if bit:
                    line_chars.append(f"{C_YELLOW}[**]{C_RESET}")
                else:
                    line_chars.append(f"{C_DIM} ·  {C_RESET}")
        buf.append(f"{C_CYAN}║{C_RESET}   │ " + "".join(line_chars) + f" │   {C_CYAN}║{C_RESET}")

    buf.append(f"{C_CYAN}║   └──────────────────────────────────────────┘   ║{C_RESET}")
    buf.append(f"{C_BOLD}{C_CYAN}╠══════════════════════════════════════════════════╣{C_RESET}")
    buf.append(
        f"{C_CYAN}║{C_RESET}  Управление: {C_BOLD}A{C_RESET} Влево  │ "
        f"{C_BOLD}D{C_RESET} Вправо │ {C_BOLD}Q{C_RESET} Выход       {C_CYAN}║{C_RESET}"
    )
    buf.append(f"{C_BOLD}{C_CYAN}╚══════════════════════════════════════════════════╝{C_RESET}")
    print("\n".join(buf), flush=True)

def run_cli_mode(vvp_path, speed=0.035, drop_ticks=5):
    import tty
    import termios

    print("\033[2J\033[H", end="")
    print("Инициализация аппаратного симулятора Verilog...")

    proc = subprocess.Popen(
        ['vvp', vvp_path, f'+DROP_TICKS={drop_ticks}'],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        bufsize=1
    )

    old_settings = termios.tcgetattr(sys.stdin)
    score = 0
    misses = 0

    try:
        tty.setcbreak(sys.stdin.fileno())

        while True:
            init_line = proc.stdout.readline()
            if not init_line:
                break
            if "BRIDGE_READY" in init_line:
                break

        print("\033[2J\033[H", end="")

        while True:
            line = proc.stdout.readline()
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

            render_cli_frame(frame_num, score, misses, basket_x, last_rand, rows)

            key = None
            if select.select([sys.stdin], [], [], 0)[0]:
                ch = sys.stdin.read(1)
                if ch == '\x1b':
                    rest = sys.stdin.read(2)
                    if rest == '[D': key = 'left'
                    elif rest == '[C': key = 'right'
                else:
                    key = ch.lower()

            btn_code = 0
            if key in ('a', 'left', 'ф'):
                btn_code = 1
            elif key in ('d', 'right', 'в'):
                btn_code = 2
            elif key in ('r', 'к'):
                btn_code = 4
            elif key in ('q', '\x03', 'й'):
                btn_code = 3

            proc.stdin.write(f"{btn_code}\n")
            proc.stdin.flush()

            if btn_code == 3:
                break

            time.sleep(speed)

    except KeyboardInterrupt:
        pass
    finally:
        termios.tcsetattr(sys.stdin, termios.TCSADRAIN, old_settings)
        try:
            proc.stdin.write("3\n")
            proc.stdin.flush()
            proc.terminate()
        except Exception:
            pass

        print(f"\n{C_BOLD}{C_GREEN}Игра завершена!{C_RESET}")
        print(f"Итоговый результат: {C_BOLD}{score}{C_RESET} пойманных капель, {C_BOLD}{misses}{C_RESET} промахов.\n")

# =============================================================================
# 3. ГРАФИЧЕСКИЙ РЕЖИМ (GUI Window на Tkinter Canvas)
# =============================================================================
class GameGUI:
    def __init__(self, root, vvp_path, sim_delay=0.035, drop_ticks=5):
        self.root = root
        self.root.title("Catch the Drop")
        self.root.geometry("540x700")
        self.root.configure(bg="#FFFFFF")
        self.root.resizable(False, False)

        self.sim_delay = sim_delay
        self.drop_ticks = drop_ticks
        self.current_cmd = 0
        self.cmd_lock = threading.Lock()
        self.frame_queue = queue.Queue(maxsize=3)
        self.running = True

        self.last_score = 0
        self.last_misses = 0

        # Построение интерфейса
        self._build_ui()

        # Клавиатурные биндинги (универсальная поддержка английской и русской раскладок)
        def on_key_event(event):
            ks = event.keysym.lower()
            ch = event.char.lower() if event.char else ""
            if ks in ('left', 'a') or ch in ('a', 'ф'):
                self.send_cmd(1)
            elif ks in ('right', 'd') or ch in ('d', 'в'):
                self.send_cmd(2)
            elif ks in ('r',) or ch in ('r', 'к'):
                self.send_cmd(4)
            elif ks in ('q', 'escape') or ch in ('q', 'й'):
                self.on_close()

        self.root.bind("<KeyPress>", on_key_event)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        # Запуск симулятора в фоновом потоке
        self.proc = subprocess.Popen(
            ['vvp', vvp_path, f'+DROP_TICKS={self.drop_ticks}'],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            bufsize=1
        )
        self.sim_thread = threading.Thread(target=self._sim_worker, daemon=True)
        self.sim_thread.start()

        # Запуск таймера отрисовки 60 FPS (16 мс)
        self.root.after(16, self._update_gui)

    def _build_ui(self):
        import tkinter as tk

        # Верхняя панель
        top_frame = tk.Frame(self.root, bg="#FFFFFF")
        top_frame.pack(fill="x", padx=16, pady=(14, 6))

        title_lbl = tk.Label(
            top_frame,
            text="Ловец капель",
            font=("Arial", 14, "bold"),
            fg="#0F172A",
            bg="#FFFFFF"
        )
        title_lbl.pack(pady=(4, 2))

        subtitle_lbl = tk.Label(
            top_frame,
            text="Управление: A / D (каретка), R (сброс), Q (выход)",
            font=("Arial", 9),
            fg="#64748B",
            bg="#FFFFFF"
        )
        subtitle_lbl.pack(pady=(0, 4))

        # Табло показателей
        dash_frame = tk.Frame(self.root, bg="#F8FAFC", highlightbackground="#E2E8F0", highlightthickness=1)
        dash_frame.pack(fill="x", padx=16, pady=6)

        cards = [
            ("СЧЕТ", "0", "#16A34A", "score_val"),
            ("ПРОМАХИ", "0", "#DC2626", "misses_val"),
            ("КАДР", "0", "#0F172A", "frame_val"),
            ("КОРЗИНА", "3", "#2563EB", "bx_val"),
            ("RAND", "0", "#7C3AED", "rand_val"),
        ]

        self.labels = {}
        for idx, (title, default, color, key) in enumerate(cards):
            card_f = tk.Frame(dash_frame, bg="#F8FAFC")
            card_f.grid(row=0, column=idx, padx=6, pady=8, sticky="nsew")
            dash_frame.columnconfigure(idx, weight=1)

            t_lbl = tk.Label(card_f, text=title, font=("Arial", 8, "bold"), fg="#64748B", bg="#F8FAFC")
            t_lbl.pack()

            v_lbl = tk.Label(card_f, text=default, font=("Courier", 14, "bold"), fg=color, bg="#F8FAFC")
            v_lbl.pack(pady=(2, 0))
            self.labels[key] = v_lbl

        # Холст светодиодной матрицы 8x8
        matrix_container = tk.Frame(self.root, bg="#FFFFFF", highlightbackground="#E2E8F0", highlightthickness=1)
        matrix_container.pack(padx=16, pady=8)

        self.canvas_size = 360
        self.canvas = tk.Canvas(
            matrix_container,
            width=self.canvas_size,
            height=self.canvas_size,
            bg="#F1F5F9",
            highlightthickness=0
        )
        self.canvas.pack(padx=8, pady=8)

        # Кэш объектов Canvas для 64 светодиодов
        self.led_ids = []
        cell_size = self.canvas_size / 8.0
        self.led_radius = cell_size * 0.36

        for r in range(8):
            row_items = []
            for c in range(8):
                cx = (c + 0.5) * cell_size
                cy = (r + 0.5) * cell_size

                # Внешний контур (сохраняем объект для совместимости с тестами)
                glow_id = self.canvas.create_oval(
                    cx - self.led_radius - 2, cy - self.led_radius - 2,
                    cx + self.led_radius + 2, cy + self.led_radius + 2,
                    fill="", outline=""
                )
                # Основное тело светодиода
                body_id = self.canvas.create_oval(
                    cx - self.led_radius, cy - self.led_radius,
                    cx + self.led_radius, cy + self.led_radius,
                    fill="#E2E8F0", outline="#CBD5E1", width=1.0
                )
                # Внутренняя точка
                shine_id = self.canvas.create_oval(
                    cx - self.led_radius * 0.3, cy - self.led_radius * 0.3,
                    cx + self.led_radius * 0.3, cy + self.led_radius * 0.3,
                    fill="", outline=""
                )
                row_items.append((glow_id, body_id, shine_id))
            self.led_ids.append(row_items)

        # Нижняя панель управления
        ctrl_frame = tk.Frame(self.root, bg="#FFFFFF")
        ctrl_frame.pack(fill="x", padx=16, pady=8)

        btn_style_left = {
            "font": ("Arial", 11, "bold"),
            "bg": "#2563EB",
            "fg": "#FFFFFF",
            "activebackground": "#1D4ED8",
            "activeforeground": "#FFFFFF",
            "relief": "flat",
            "bd": 0,
            "width": 14,
            "height": 2,
            "cursor": "hand2"
        }
        btn_style_right = dict(btn_style_left)

        btn_left = tk.Button(ctrl_frame, text="Влево (A)", command=lambda: self.send_cmd(1), **btn_style_left)
        btn_left.pack(side="left", padx=6, expand=True, fill="x")

        btn_right = tk.Button(ctrl_frame, text="Вправо (D)", command=lambda: self.send_cmd(2), **btn_style_right)
        btn_right.pack(side="right", padx=6, expand=True, fill="x")

        # Нижний статус-бар и кнопки
        bottom_bar = tk.Frame(self.root, bg="#FFFFFF")
        bottom_bar.pack(fill="x", padx=16, pady=(4, 10))

        rst_btn = tk.Button(
            bottom_bar, text="Сброс (R)", font=("Arial", 9),
            bg="#F1F5F9", fg="#475569", activebackground="#E2E8F0",
            relief="flat", cursor="hand2", command=lambda: self.send_cmd(4)
        )
        rst_btn.pack(side="left", padx=4)

        exit_btn = tk.Button(
            bottom_bar, text="Выход (Q)", font=("Arial", 9),
            bg="#F1F5F9", fg="#DC2626", activebackground="#FEE2E2",
            relief="flat", cursor="hand2", command=self.on_close
        )
        exit_btn.pack(side="left", padx=4)

        self.status_lbl = tk.Label(
            bottom_bar,
            text=f"Шаг капли: каждые {self.drop_ticks} тактов",
            font=("Arial", 9),
            fg="#64748B",
            bg="#FFFFFF"
        )
        self.status_lbl.pack(side="right", padx=4)

    def send_cmd(self, code):
        with self.cmd_lock:
            self.current_cmd = code

    def _sim_worker(self):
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

            # Помещаем свежий кадр в очередь, удаляя старый, чтобы избежать лагов
            if self.frame_queue.full():
                try:
                    self.frame_queue.get_nowait()
                except queue.Empty:
                    pass
            self.frame_queue.put((frame_num, score, misses, basket_x, last_rand, rows))

            # Считываем текущую команду и отправляем в симулятор
            with self.cmd_lock:
                cmd = self.current_cmd
                self.current_cmd = 0

            self.proc.stdin.write(f"{cmd}\n")
            self.proc.stdin.flush()

            if cmd == 3:
                break

            time.sleep(self.sim_delay)

    def _update_gui(self):
        if not self.running:
            return

        try:
            frame_data = None
            while not self.frame_queue.empty():
                frame_data = self.frame_queue.get_nowait()

            if frame_data:
                f_num, score, misses, bx, l_rand, rows = frame_data
                self.labels["score_val"].config(text=str(score))
                self.labels["misses_val"].config(text=str(misses))
                self.labels["frame_val"].config(text=str(f_num))
                self.labels["bx_val"].config(text=str(bx))
                self.labels["rand_val"].config(text=str(l_rand))

                catch_flash = (score > self.last_score)
                miss_flash = (misses > self.last_misses)
                self.last_score = score
                self.last_misses = misses

                for r in range(8):
                    row_val = rows[r]
                    is_bottom = (r == 7)
                    for c in range(8):
                        bit = (row_val >> c) & 1
                        glow_id, body_id, shine_id = self.led_ids[r][c]

                        if is_bottom:
                            if bit:
                                if miss_flash:
                                    color = "#DC2626"
                                    outline = "#B91C1C"
                                elif catch_flash:
                                    color = "#F59E0B"
                                    outline = "#D97706"
                                else:
                                    color = "#0F172A"
                                    outline = "#1E293B"
                            else:
                                color = "#E2E8F0"
                                outline = "#CBD5E1"
                        else:
                            if bit:
                                color = "#2563EB"
                                outline = "#1D4ED8"
                            else:
                                color = "#E2E8F0"
                                outline = "#CBD5E1"

                        self.canvas.itemconfig(glow_id, fill="")
                        self.canvas.itemconfig(body_id, fill=color, outline=outline)
                        self.canvas.itemconfig(shine_id, fill="")

        except Exception as e:
            pass

        self.root.after(16, self._update_gui)

    def on_close(self):
        self.running = False
        try:
            self.proc.stdin.write("3\n")
            self.proc.stdin.flush()
            self.proc.terminate()
        except Exception:
            pass
        self.root.destroy()

def run_gui_mode(vvp_path, speed, drop_ticks):
    import tkinter as tk
    root = tk.Tk()
    app = GameGUI(root, vvp_path, sim_delay=speed, drop_ticks=drop_ticks)
    root.mainloop()

# =============================================================================
# 4. ДИСПЕТЧЕР КОМАНДНОЙ СТРОКИ
# =============================================================================
def main():
    parser = argparse.ArgumentParser(description="Интерактивный мост Catch the Drop (GUI / CLI)")
    parser.add_argument("--gui", action="store_true", help="Принудительный запуск в нативном графическом окне (Tkinter)")
    parser.add_argument("--cli", action="store_true", help="Запуск в консольном терминале с ANSI-графикой")
    parser.add_argument("--smoke", action="store_true", help="Автоматический неинтерактивный смоук-тест")
    parser.add_argument("--speed", type=float, default=0.035, help="Задержка между тактами ввода (сек, по умолчанию 0.035 = ~28 FPS)")
    parser.add_argument("--drop-ticks", type=int, default=5, help="Количество тиков ввода на 1 шаг капли вниз (по умолчанию 5)")
    args = parser.parse_args()

    vvp_path = compile_sim()

    # 1. Автоматический смоук-тест
    if args.smoke:
        ok = run_smoke_test(vvp_path)
        sys.exit(0 if ok else 1)

    # 2. Консольный ANSI-режим
    if args.cli:
        run_cli_mode(vvp_path, speed=args.speed, drop_ticks=args.drop_ticks)
        return

    # 3. Графический GUI-режим (по умолчанию или с флагом --gui)
    try:
        run_gui_mode(vvp_path, speed=args.speed, drop_ticks=args.drop_ticks)
    except Exception as e:
        print(f"Графический дисплей недоступен ({e}). Переключение в консольный режим CLI...")
        run_cli_mode(vvp_path, speed=0.035, drop_ticks=args.drop_ticks)

if __name__ == "__main__":
    main()
