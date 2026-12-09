#!/usr/bin/env python3
"""
Интерактивный мост реального времени для игры "Catch the Drop" (Задача №8).
Курсовая работа ВС АСОИУ, МГТУ им. Н.Э. Баумана, 2026 (Чоботов Л.К., ИУ5-51Б).

Режимы запуска:
  --gui   : графическое окно Tkinter с LED-матрицей 8x8 и телеметрией
  --cli   : терминальный режим с ANSI-псевдографикой
  --smoke : неинтерактивный тест симулятора и графического рендерера
"""

import os
import sys
import glob
import time
import queue
import select
import threading
import argparse
import subprocess

C_RESET  = "\033[0m"
C_BOLD   = "\033[1m"
C_CYAN   = "\033[1;36m"
C_GREEN  = "\033[1;32m"
C_YELLOW = "\033[1;33m"
C_RED    = "\033[1;31m"
C_DIM    = "\033[2m"

WIDTH_MAP = {1: 1, 2: 0, 3: 2}
LIMIT_MAP = {5: 0, 3: 1, 10: 2, 0: 3}


def make_cfg(width=2, limit=5):
    w_bits = WIDTH_MAP.get(width, 0)
    l_bits = LIMIT_MAP.get(limit, 0)
    return ((l_bits & 0x3) << 2) | (w_bits & 0x3)


def needs_rebuild(target_path, source_patterns):
    if not os.path.exists(target_path):
        return True
    t_mtime = os.path.getmtime(target_path)
    for pat in source_patterns:
        for p in glob.glob(pat):
            if os.path.getmtime(p) > t_mtime:
                return True
    return False


def compile_sim(vvp_path="sim_game_interactive.vvp"):
    sources = ["rtl/*.v", "tb/tb_task5_game_interactive.v", "sw/task5_catch_drop.hex"]
    if needs_rebuild(vvp_path, sources):
        cmd = (
            f"iverilog -g2001 -Wall -o {vvp_path} "
            "-DROM_FILE='\"sw/task5_catch_drop.hex\"' rtl/*.v tb/tb_task5_game_interactive.v"
        )
        res = subprocess.run(cmd, shell=True, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"Ошибка компиляции симулятора Verilog:\n{res.stderr}")
    return vvp_path


def parse_frame_line(line):
    parts = line.strip().split()
    if not parts or parts[0] != "FRAME":
        return None
    if len(parts) < 18:
        return None
    return {
        "frame": int(parts[1]),
        "score": int(parts[2]),
        "misses": int(parts[3]),
        "basket_x": int(parts[4]),
        "last_rand": int(parts[5]),
        "combo": int(parts[6]),
        "level": int(parts[7]),
        "game_over": int(parts[8]) != 0,
        "buzzer": int(parts[9]),
        "rows": [int(p, 16) for p in parts[10:18]],
    }


def run_smoke_test(vvp_path):
    print("=== [1/2] Автоматический тест пайпа симулятора игры ===")
    cfg = make_cfg(width=2, limit=0)
    proc = subprocess.Popen(
        ["vvp", vvp_path, "+DROP_TICKS=2", f"+CFG={cfg}"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        bufsize=1,
    )

    while True:
        line = proc.stdout.readline()
        if not line:
            print("[FAIL] Процесс симулятора завершился до готовности")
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
        st = parse_frame_line(line)
        if not st:
            continue
        frames_tested += 1
        catches = st["score"]
        misses = st["misses"]
        rows = st["rows"]
        bx = st["basket_x"]

        btn_cmd = 0
        if rows[6] != 0:
            target_col = 0
            for c in range(8):
                if (rows[6] >> c) & 1:
                    target_col = c
            if bx < target_col:
                btn_cmd = 2
            elif bx > target_col:
                btn_cmd = 1

        proc.stdin.write(f"{btn_cmd} {cfg}\n")
        proc.stdin.flush()

    proc.stdin.write(f"3 {cfg}\n")
    proc.stdin.flush()
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()

    print(f"Пайп симулятора: обработано {frames_tested} кадров (очки: {catches}, промахи: {misses})")

    print("\n=== [2/2] Проверка инициализации и рендеринга GUI ===")
    import tkinter as tk
    root = tk.Tk()
    root.withdraw()
    app = GameGUI(root, vvp_path, sim_delay=0.01, drop_ticks=2, cfg=cfg)

    start_t = time.time()
    while time.time() - start_t < 0.6:
        root.update()
        time.sleep(0.02)

    canvas_items = len(app.canvas.find_all())
    print(f"Рендерер GUI: отрисовано {canvas_items} элементов на Canvas")
    app.on_close()

    ok = frames_tested >= 30 and canvas_items >= 192
    if ok:
        print("\n[PASS] Проверка интерактивного моста (Simulator Pipe + GUI) пройдена!")
    else:
        print("\n[FAIL] Проверка интерактивного моста не пройдена!")
    return ok


def render_cli_frame(st):
    buf = ["\033[H"]
    buf.append(f"{C_BOLD}{C_CYAN}+----------------------------------------------------+{C_RESET}")
    buf.append(f"{C_BOLD}{C_CYAN}|            CATCH THE DROP (RISC-32 SoC)            |{C_RESET}")
    buf.append(f"{C_BOLD}{C_CYAN}+----------------------------------------------------+{C_RESET}")
    buf.append(
        f"{C_CYAN}|{C_RESET} Счет: {C_GREEN}{st['score']:3d}{C_RESET} | "
        f"Промахи: {C_RED}{st['misses']:2d}{C_RESET} | "
        f"Ур.: {C_YELLOW}{st['level']}{C_RESET} | "
        f"Комбо: {C_CYAN}{st['combo']:2d}{C_RESET} | "
        f"RAND: {C_BOLD}{st['last_rand']}{C_RESET} {C_CYAN}|{C_RESET}"
    )
    buf.append(f"{C_BOLD}{C_CYAN}+----------------------------------------------------+{C_RESET}")

    for r in range(8):
        row_val = st["rows"][r]
        line_chars = []
        is_bottom = (r == 7)
        for c in range(8):
            bit = (row_val >> c) & 1
            if st["game_over"]:
                line_chars.append(f"{C_RED}[XX]{C_RESET}" if bit else f"{C_DIM} ·  {C_RESET}")
            elif is_bottom:
                line_chars.append(f"{C_GREEN}[==]{C_RESET}" if bit else f"{C_DIM} ·  {C_RESET}")
            else:
                line_chars.append(f"{C_YELLOW}[**]{C_RESET}" if bit else f"{C_DIM} ·  {C_RESET}")
        buf.append(f"{C_CYAN}|{C_RESET}    " + "".join(line_chars) + f"    {C_CYAN}|{C_RESET}")

    buf.append(f"{C_BOLD}{C_CYAN}+----------------------------------------------------+{C_RESET}")
    if st["game_over"]:
        buf.append(f"{C_CYAN}|{C_RESET} {C_RED}{C_BOLD}GAME OVER! Нажмите R для рестарта или Q для выхода{C_RESET} {C_CYAN}|{C_RESET}")
    else:
        buf.append(f"{C_CYAN}|{C_RESET}  Управление: {C_BOLD}A{C_RESET} Влево | {C_BOLD}D{C_RESET} Вправо | {C_BOLD}R{C_RESET} Сброс | {C_BOLD}Q{C_RESET} Выход  {C_CYAN}|{C_RESET}")
    buf.append(f"{C_BOLD}{C_CYAN}+----------------------------------------------------+{C_RESET}")
    print("\n".join(buf), flush=True)


def run_cli_mode(vvp_path, speed=0.035, drop_ticks=5, cfg=0):
    import tty
    import termios

    print("\033[2J\033[H", end="")
    print("Запуск симулятора Verilog...")

    proc = subprocess.Popen(
        ["vvp", vvp_path, f"+DROP_TICKS={drop_ticks}", f"+CFG={cfg}"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        bufsize=1,
    )

    old_settings = termios.tcgetattr(sys.stdin)
    last_score = 0
    last_misses = 0

    try:
        tty.setcbreak(sys.stdin.fileno())
        while True:
            init_line = proc.stdout.readline()
            if not init_line or "BRIDGE_READY" in init_line:
                break

        print("\033[2J\033[H", end="")
        while True:
            line = proc.stdout.readline()
            if not line:
                break
            st = parse_frame_line(line)
            if not st:
                continue

            last_score = st["score"]
            last_misses = st["misses"]
            render_cli_frame(st)

            key = None
            if select.select([sys.stdin], [], [], 0)[0]:
                ch = sys.stdin.read(1)
                if ch == "\x1b":
                    rest = sys.stdin.read(2)
                    if rest == "[D":
                        key = "left"
                    elif rest == "[C":
                        key = "right"
                else:
                    key = ch.lower()

            btn_code = 0
            if key in ("a", "left", "ф"):
                btn_code = 1
            elif key in ("d", "right", "в"):
                btn_code = 2
            elif key in ("r", "к"):
                btn_code = 4
            elif key in ("q", "\x03", "й"):
                btn_code = 3

            proc.stdin.write(f"{btn_code} {cfg}\n")
            proc.stdin.flush()
            if btn_code == 3:
                break
            time.sleep(speed)
    except KeyboardInterrupt:
        pass
    finally:
        termios.tcsetattr(sys.stdin, termios.TCSADRAIN, old_settings)
        try:
            proc.stdin.write(f"3 {cfg}\n")
            proc.stdin.flush()
            proc.terminate()
        except Exception:
            pass
        print(f"\n{C_BOLD}{C_GREEN}Игра завершена.{C_RESET} Поймано: {last_score}, промахов: {last_misses}\n")


class GameGUI:
    def __init__(self, root, vvp_path, sim_delay=0.035, drop_ticks=5, cfg=0):
        self.root = root
        self.root.title("Catch the Drop — RISC-32 SoC")
        self.root.geometry("560x740")
        self.root.configure(bg="#FFFFFF")
        self.root.resizable(False, False)

        self.sim_delay = sim_delay
        self.drop_ticks = drop_ticks
        self.cfg = cfg
        self.current_cmd = 0
        self.paused = False
        self.cmd_lock = threading.Lock()
        self.frame_queue = queue.Queue(maxsize=3)
        self.running = True
        self.last_score = 0
        self.last_misses = 0

        self._build_ui()

        def on_key_event(event):
            ks = event.keysym.lower()
            ch = event.char.lower() if event.char else ""
            if ks in ("left", "a") or ch in ("a", "ф"):
                self.send_cmd(1)
            elif ks in ("right", "d") or ch in ("d", "в"):
                self.send_cmd(2)
            elif ks == "r" or ch in ("r", "к"):
                self.send_cmd(4)
            elif ks == "space":
                self.toggle_pause()
            elif ks in ("q", "escape") or ch in ("q", "й"):
                self.on_close()

        self.root.bind("<KeyPress>", on_key_event)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.proc = subprocess.Popen(
            ["vvp", vvp_path, f"+DROP_TICKS={self.drop_ticks}", f"+CFG={self.cfg}"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        self.sim_thread = threading.Thread(target=self._sim_worker, daemon=True)
        self.sim_thread.start()
        self.root.after(16, self._update_gui)

    def _build_ui(self):
        import tkinter as tk

        top_frame = tk.Frame(self.root, bg="#FFFFFF")
        top_frame.pack(fill="x", padx=16, pady=(14, 6))

        tk.Label(top_frame, text="Ловец капель (Catch the Drop)", font=("Arial", 14, "bold"), fg="#0F172A", bg="#FFFFFF").pack()
        tk.Label(
            top_frame,
            text="A / D — движение | Пробел — пауза | R — сброс | Q — выход",
            font=("Arial", 9), fg="#64748B", bg="#FFFFFF",
        ).pack(pady=(2, 4))

        dash_frame = tk.Frame(self.root, bg="#F8FAFC", highlightbackground="#E2E8F0", highlightthickness=1)
        dash_frame.pack(fill="x", padx=16, pady=6)

        cards = [
            ("СЧЕТ", "0", "#16A34A", "score_val"),
            ("ПРОМАХИ", "0", "#DC2626", "misses_val"),
            ("УРОВЕНЬ", "1", "#2563EB", "lvl_val"),
            ("КОМБО", "0", "#D97706", "combo_val"),
            ("RAND", "0", "#7C3AED", "rand_val"),
        ]
        self.labels = {}
        for idx, (title, default, color, key) in enumerate(cards):
            card_f = tk.Frame(dash_frame, bg="#F8FAFC")
            card_f.grid(row=0, column=idx, padx=6, pady=8, sticky="nsew")
            dash_frame.columnconfigure(idx, weight=1)
            tk.Label(card_f, text=title, font=("Arial", 8, "bold"), fg="#64748B", bg="#F8FAFC").pack()
            v_lbl = tk.Label(card_f, text=default, font=("Courier", 14, "bold"), fg=color, bg="#F8FAFC")
            v_lbl.pack(pady=(2, 0))
            self.labels[key] = v_lbl

        matrix_container = tk.Frame(self.root, bg="#FFFFFF", highlightbackground="#E2E8F0", highlightthickness=1)
        matrix_container.pack(padx=16, pady=8)

        self.canvas_size = 360
        self.canvas = tk.Canvas(
            matrix_container, width=self.canvas_size, height=self.canvas_size,
            bg="#F1F5F9", highlightthickness=0,
        )
        self.canvas.pack(padx=8, pady=8)

        self.led_ids = []
        cell_size = self.canvas_size / 8.0
        self.led_radius = cell_size * 0.36
        for r in range(8):
            row_items = []
            for c in range(8):
                cx = (c + 0.5) * cell_size
                cy = (r + 0.5) * cell_size
                glow_id = self.canvas.create_oval(
                    cx - self.led_radius - 2, cy - self.led_radius - 2,
                    cx + self.led_radius + 2, cy + self.led_radius + 2,
                    fill="", outline="",
                )
                body_id = self.canvas.create_oval(
                    cx - self.led_radius, cy - self.led_radius,
                    cx + self.led_radius, cy + self.led_radius,
                    fill="#E2E8F0", outline="#CBD5E1", width=1.0,
                )
                shine_id = self.canvas.create_oval(
                    cx - self.led_radius * 0.3, cy - self.led_radius * 0.3,
                    cx + self.led_radius * 0.3, cy + self.led_radius * 0.3,
                    fill="", outline="",
                )
                row_items.append((glow_id, body_id, shine_id))
            self.led_ids.append(row_items)

        ctrl_frame = tk.Frame(self.root, bg="#FFFFFF")
        ctrl_frame.pack(fill="x", padx=16, pady=8)

        btn_style = {
            "font": ("Arial", 11, "bold"), "bg": "#2563EB", "fg": "#FFFFFF",
            "activebackground": "#1D4ED8", "activeforeground": "#FFFFFF",
            "relief": "flat", "bd": 0, "width": 14, "height": 2, "cursor": "hand2",
        }
        tk.Button(ctrl_frame, text="Влево (A)", command=lambda: self.send_cmd(1), **btn_style).pack(
            side="left", padx=6, expand=True, fill="x"
        )
        tk.Button(ctrl_frame, text="Вправо (D)", command=lambda: self.send_cmd(2), **btn_style).pack(
            side="right", padx=6, expand=True, fill="x"
        )

        bottom_bar = tk.Frame(self.root, bg="#FFFFFF")
        bottom_bar.pack(fill="x", padx=16, pady=(4, 10))

        self.pause_btn = tk.Button(
            bottom_bar, text="Пауза (Space)", font=("Arial", 9),
            bg="#F1F5F9", fg="#0F172A", relief="flat", cursor="hand2", command=self.toggle_pause,
        )
        self.pause_btn.pack(side="left", padx=4)

        tk.Button(
            bottom_bar, text="Сброс (R)", font=("Arial", 9),
            bg="#F1F5F9", fg="#475569", relief="flat", cursor="hand2", command=lambda: self.send_cmd(4),
        ).pack(side="left", padx=4)

        tk.Button(
            bottom_bar, text="Выход (Q)", font=("Arial", 9),
            bg="#F1F5F9", fg="#DC2626", relief="flat", cursor="hand2", command=self.on_close,
        ).pack(side="left", padx=4)

        self.status_lbl = tk.Label(
            bottom_bar, text=f"Шаг капли: {self.drop_ticks} тиков",
            font=("Arial", 9), fg="#64748B", bg="#FFFFFF",
        )
        self.status_lbl.pack(side="right", padx=4)

    def send_cmd(self, code):
        with self.cmd_lock:
            self.current_cmd = code

    def toggle_pause(self):
        self.paused = not self.paused
        self.pause_btn.config(text="Продолжить" if self.paused else "Пауза (Space)")

    def _sim_worker(self):
        while self.running:
            if self.paused:
                with self.cmd_lock:
                    pending = self.current_cmd
                    self.current_cmd = 0
                if pending in (3, 4):
                    pass
                else:
                    time.sleep(0.05)
                    continue

            line = self.proc.stdout.readline()
            if not line:
                break
            st = parse_frame_line(line)
            if not st:
                continue

            if self.frame_queue.full():
                try:
                    self.frame_queue.get_nowait()
                except queue.Empty:
                    pass
            self.frame_queue.put(st)

            with self.cmd_lock:
                cmd = self.current_cmd
                self.current_cmd = 0

            self.proc.stdin.write(f"{cmd} {self.cfg}\n")
            self.proc.stdin.flush()
            if cmd == 3:
                break
            time.sleep(self.sim_delay)

    def _update_gui(self):
        if not self.running:
            return
        try:
            st = None
            while not self.frame_queue.empty():
                st = self.frame_queue.get_nowait()
            if st:
                self.labels["score_val"].config(text=str(st["score"]))
                self.labels["misses_val"].config(text=str(st["misses"]))
                self.labels["lvl_val"].config(text=str(st["level"]))
                self.labels["combo_val"].config(text=str(st["combo"]))
                self.labels["rand_val"].config(text=str(st["last_rand"]))

                if st["game_over"]:
                    self.status_lbl.config(text="ИГРА ОКОНЧЕНА (нажмите R)", fg="#DC2626")
                else:
                    self.status_lbl.config(text=f"Кадр: {st['frame']}", fg="#64748B")

                catch_flash = st["score"] > self.last_score
                miss_flash = st["misses"] > self.last_misses
                self.last_score = st["score"]
                self.last_misses = st["misses"]

                for r in range(8):
                    row_val = st["rows"][r]
                    is_bottom = (r == 7)
                    for c in range(8):
                        bit = (row_val >> c) & 1
                        glow_id, body_id, shine_id = self.led_ids[r][c]
                        if st["game_over"]:
                            color = "#DC2626" if bit else "#E2E8F0"
                            outline = "#B91C1C" if bit else "#CBD5E1"
                        elif is_bottom and bit:
                            if miss_flash:
                                color, outline = "#DC2626", "#B91C1C"
                            elif catch_flash:
                                color, outline = "#F59E0B", "#D97706"
                            else:
                                color, outline = "#0F172A", "#1E293B"
                        elif bit:
                            color, outline = "#2563EB", "#1D4ED8"
                        else:
                            color, outline = "#E2E8F0", "#CBD5E1"
                        self.canvas.itemconfig(glow_id, fill="")
                        self.canvas.itemconfig(body_id, fill=color, outline=outline)
                        self.canvas.itemconfig(shine_id, fill="")
        except Exception:
            pass
        self.root.after(16, self._update_gui)

    def on_close(self):
        self.running = False
        try:
            self.proc.stdin.write(f"3 {self.cfg}\n")
            self.proc.stdin.flush()
            self.proc.terminate()
        except Exception:
            pass
        self.root.destroy()


def run_gui_mode(vvp_path, speed, drop_ticks, cfg):
    import tkinter as tk
    root = tk.Tk()
    GameGUI(root, vvp_path, sim_delay=speed, drop_ticks=drop_ticks, cfg=cfg)
    root.mainloop()


def main():
    parser = argparse.ArgumentParser(description="Интерактивный мост Catch the Drop (GUI / CLI)")
    parser.add_argument("--gui", action="store_true", help="Графическое окно Tkinter")
    parser.add_argument("--cli", action="store_true", help="Консольный терминал ANSI")
    parser.add_argument("--smoke", action="store_true", help="Автоматический смоук-тест")
    parser.add_argument("--speed", type=float, default=0.035, help="Интервал опроса ввода (сек)")
    parser.add_argument("--drop-ticks", type=int, default=5, help="Тиков на шаг падения капли")
    parser.add_argument("--width", type=int, choices=[1, 2, 3], default=2, help="Ширина корзины (px)")
    parser.add_argument("--limit", type=int, choices=[0, 3, 5, 10], default=5, help="Лимит промахов (0=безлимит)")
    args = parser.parse_args()

    vvp_path = compile_sim()
    cfg = make_cfg(args.width, args.limit)

    if args.smoke:
        ok = run_smoke_test(vvp_path)
        sys.exit(0 if ok else 1)

    if args.cli:
        run_cli_mode(vvp_path, speed=args.speed, drop_ticks=args.drop_ticks, cfg=cfg)
        return

    try:
        run_gui_mode(vvp_path, speed=args.speed, drop_ticks=args.drop_ticks, cfg=cfg)
    except Exception as exc:
        print(f"Графический дисплей недоступен ({exc}). Переключение в режим CLI...")
        run_cli_mode(vvp_path, speed=args.speed, drop_ticks=args.drop_ticks, cfg=cfg)


if __name__ == "__main__":
    main()
