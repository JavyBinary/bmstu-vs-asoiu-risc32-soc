; ==============================================================================
; Курсовая работа: Вычислительные средства АСОИУ (МГТУ им. Н.Э. Баумана, 2026)
; Студент: Чоботов Л.К., ИУ5-51Б, Вариант №20
; Задача №8 (Оценка «5»): Игра "Catch the Drop" (Ловец капель)
;
; Особенности реализации:
;   - Аппаратные ускорители: RAND_LANE (0x12) + COLLISION_CHK (0x14)
;   - Подпрограмма отрисовки матрицы через JAL / RET (JR R15)
;   - Чтение DIP-переключателей CFG_SWITCHES (0x100F):
;       биты [1:0] = ширина корзины (0 -> 2 px, 1 -> 1 px, 2 -> 3 px)
;       биты [3:2] = лимит промахов (0 -> 5, 1 -> 3, 2 -> 10, 3 -> бесконечность)
;   - Автоускорение по уровням (Уровни 1..5 каждые 5 пойманных капель)
;   - Обновление 7-сегментного индикатора (0x100D) и звуковых событий (0x100E)
;   - Экран окончания игры (мигающий крест на LED 8x8) при достижении лимита
; ==============================================================================

    .equ MMIO_BASE,       0x1000
    .equ OFF_BTN,         0
    .equ OFF_LED0,        4
    .equ OFF_TIMER,       12
    .equ OFF_DISP,        13
    .equ OFF_BUZZER,      14
    .equ OFF_CFG,         15

    .equ RAM_SCORE,       80
    .equ RAM_MISSES,      81
    .equ RAM_FRAMES,      82
    .equ RAM_BASKET_X,    83
    .equ RAM_LAST_RAND,   84
    .equ RAM_SPAWN_TMR,   85
    .equ RAM_DROP_DIV,    86
    .equ RAM_DROP_CNT,    87
    .equ RAM_COMBO,       88
    .equ RAM_LEVEL,       89
    .equ RAM_GAME_OVER,   90
    .equ RAM_MISS_LIM,    91

    .macro CLEAR_DROP_ROWS
        CLR  R5
        CLR  R6
        CLR  R7
        CLR  R8
        CLR  R9
        CLR  R10
        CLR  R11
    .endm

    .macro UPDATE_DISP score_r, lvl_r, base_r, tmp1, tmp2
        LDI  \tmp1, 8
        SHL  \tmp2, \lvl_r, \tmp1
        LDI  \tmp1, 0xFF
        AND  \tmp1, \score_r, \tmp1
        OR   \tmp2, \tmp2, \tmp1
        SW   \tmp2, OFF_DISP(\base_r)
    .endm

    .text
    .org 0x000

    ; --- Инициализация переменных в Data RAM ---
    SW   R0, RAM_SCORE(R0)
    SW   R0, RAM_MISSES(R0)
    SW   R0, RAM_FRAMES(R0)

    LDI  R4, 3
    SW   R4, RAM_BASKET_X(R0)
    SW   R0, RAM_LAST_RAND(R0)

    LDI  R1, 2
    SW   R1, RAM_SPAWN_TMR(R0)

    LDI  R1, 5
    SW   R1, RAM_DROP_DIV(R0)
    SW   R1, RAM_DROP_CNT(R0)

    SW   R0, RAM_COMBO(R0)
    LDI  R1, 1
    SW   R1, RAM_LEVEL(R0)
    SW   R0, RAM_GAME_OVER(R0)
    LDI  R1, 5
    SW   R1, RAM_MISS_LIM(R0)

    CLEAR_DROP_ROWS

    LDI  R14, MMIO_BASE         ; R14 = 0x1000 (фиксированный указатель MMIO)
    LDI  R1, 0b11
    SHL  R12, R1, R4            ; Начальная маска корзины (ширина 2 px, X=3)
    SW   R12, 11(R14)
    SW   R0, OFF_BUZZER(R14)
    LDI  R1, 0x0100
    SW   R1, OFF_DISP(R14)

; ==============================================================================
; Главный игровой цикл (Input -> Logic -> Render)
; ==============================================================================
game_loop:
    ; 1. Ожидание тика кадрового таймера GAME_TIMER (0x100C)
wait_tick:
    LW   R2, OFF_TIMER(R14)
    LDI  R1, 1
    AND  R3, R2, R1
    BEQ  wait_tick

    SW   R0, OFF_TIMER(R14)     ; Сброс флага тика
    SW   R0, OFF_BUZZER(R14)    ; Сброс импульса звукового события

    ; Инкремент счетчика кадров FRAMES++
    LW   R1, RAM_FRAMES(R0)
    ADDI R1, R1, 1
    SW   R1, RAM_FRAMES(R0)

    ; Проверка режима Game Over
    LW   R2, RAM_GAME_OVER(R0)
    CMP  R2, R0
    BNE  game_over_render

    ; 2. Чтение конфигурации CFG_SWITCHES (0x100F)
    LW   R1, OFF_CFG(R14)
    SHR  R2, R1, R0             ; R2 = cfg
    LDI  R3, 0b11
    AND  R2, R2, R3             ; R2 = cfg[1:0] (ширина корзины)

    ; Определяем маску корзины (R13) и максимальную координату X (R3)
    LDI  R13, 3                 ; по умолчанию 2 px (0b11)
    LDI  R3, 6                  ; maxX = 6
    LDI  R15, 1
    CMP  R2, R15
    BNE  chk_w3
    LDI  R13, 1                 ; 1 px (0b01)
    LDI  R3, 7                  ; maxX = 7
    JMP  decode_miss_lim
chk_w3:
    LDI  R15, 2
    CMP  R2, R15
    BNE  decode_miss_lim
    LDI  R13, 7                 ; 3 px (0b111)
    LDI  R3, 5                  ; maxX = 5

decode_miss_lim:
    ; Декодирование лимита промахов из cfg[3:2]
    LDI  R15, 2
    SHR  R2, R1, R15
    LDI  R15, 0b11
    AND  R2, R2, R15
    LDI  R1, 5                  ; cfg=0 -> 5 промахов
    CMP  R2, R0
    BEQ  save_miss_lim
    LDI  R15, 1
    CMP  R2, R15
    BNE  chk_ml10
    LDI  R1, 3                  ; cfg=1 -> 3 промаха
    JMP  save_miss_lim
chk_ml10:
    LDI  R15, 2
    CMP  R2, R15
    BNE  set_ml_inf
    LDI  R1, 10                 ; cfg=2 -> 10 промахов
    JMP  save_miss_lim
set_ml_inf:
    LDI  R1, 0                  ; cfg=3 -> без ограничений
save_miss_lim:
    SW   R1, RAM_MISS_LIM(R0)

    ; Ограничение X при уменьшении поля после смены ширины
    CMP  R4, R3
    BLT  read_buttons
    MOV  R4, R3

read_buttons:
    ; 3. Опрос кнопок BTN_INPUT (0x1000)
    LW   R2, OFF_BTN(R14)

    LDI  R1, 0b01
    AND  R1, R2, R1
    BEQ  check_right
    CMP  R4, R0
    BEQ  check_right
    ADDI R4, R4, -1
    JMP  update_basket

check_right:
    LDI  R1, 0b10
    AND  R1, R2, R1
    BEQ  update_basket
    CMP  R4, R3
    BGE  update_basket
    ADDI R4, R4, 1

update_basket:
    SW   R4, RAM_BASKET_X(R0)
    SHL  R12, R13, R4           ; R12 = (маска << BASKET_X)

    ; 4. Проверка делителя скорости падения капель
    LW   R1, RAM_DROP_CNT(R0)
    ADDI R1, R1, -1
    CMP  R0, R1
    BLT  no_drop_step

    ; Перезагрузка счетчика: effective = max(2, DROP_DIVIDER - (LEVEL - 1))
    LW   R1, RAM_DROP_DIV(R0)
    LW   R2, RAM_LEVEL(R0)
    ADDI R2, R2, -1
    SUB  R1, R1, R2
    LDI  R2, 2
    CMP  R1, R2
    BGE  store_drop_cnt
    LDI  R1, 2
store_drop_cnt:
    SW   R1, RAM_DROP_CNT(R0)

    ; 5. Детекция коллизии через специализированную инструкцию COLLISION_CHK
    CMP  R11, R0
    BEQ  move_drops

    COLLISION_CHK R3, R11, R12  ; R3 = 1 при совпадении, 0 при промахе (1 такт)
    BEQ  drop_missed

    ; --- Поймал каплю ---
    LW   R1, RAM_SCORE(R0)
    ADDI R1, R1, 1
    SW   R1, RAM_SCORE(R0)

    LW   R2, RAM_COMBO(R0)
    ADDI R2, R2, 1
    SW   R2, RAM_COMBO(R0)

    ; Расчет уровня сложности 1..5 (шаг 5 очков)
    LDI  R2, 1
    LDI  R3, 5
    CMP  R1, R3
    BLT  lvl_ready
    LDI  R2, 2
    LDI  R3, 10
    CMP  R1, R3
    BLT  lvl_ready
    LDI  R2, 3
    LDI  R3, 15
    CMP  R1, R3
    BLT  lvl_ready
    LDI  R2, 4
    LDI  R3, 20
    CMP  R1, R3
    BLT  lvl_ready
    LDI  R2, 5
lvl_ready:
    LW   R3, RAM_LEVEL(R0)
    SW   R2, RAM_LEVEL(R0)
    CMP  R2, R3
    BNE  buzz_lvlup
    LDI  R3, 1                  ; Звук 1: поимка
    JMP  emit_catch_buzz
buzz_lvlup:
    LDI  R3, 3                  ; Звук 3: повышение уровня
emit_catch_buzz:
    SW   R3, OFF_BUZZER(R14)
    UPDATE_DISP R1, R2, R14, R3, R13
    JMP  move_drops

drop_missed:
    ; --- Пропустил каплю ---
    SW   R0, RAM_COMBO(R0)
    LW   R1, RAM_MISSES(R0)
    ADDI R1, R1, 1
    SW   R1, RAM_MISSES(R0)

    LW   R2, RAM_MISS_LIM(R0)
    CMP  R2, R0
    BEQ  emit_miss_buzz         ; Лимит 0 = бесконечная игра
    CMP  R1, R2
    BLT  emit_miss_buzz

    ; Достигнут лимит промахов -> Game Over
    LDI  R3, 1
    SW   R3, RAM_GAME_OVER(R0)
    LDI  R3, 4                  ; Звук 4: Game Over
    SW   R3, OFF_BUZZER(R14)
    JMP  game_over_render

emit_miss_buzz:
    LDI  R3, 2                  ; Звук 2: промах
    SW   R3, OFF_BUZZER(R14)

    ; 6. Сдвиг матрицы капель сверху вниз
move_drops:
    MOV  R11, R10
    MOV  R10, R9
    MOV  R9,  R8
    MOV  R8,  R7
    MOV  R7,  R6
    MOV  R6,  R5

    ; 7. Генерация новой капли ускорителем RAND_LANE
    LW   R1, RAM_SPAWN_TMR(R0)
    ADDI R1, R1, -1
    CMP  R0, R1
    BLT  no_spawn

    LDI  R1, 3
    SW   R1, RAM_SPAWN_TMR(R0)

    RAND_LANE R1                ; Аппаратный LFSR: дорожка 0..7 за 1 такт
    SW   R1, RAM_LAST_RAND(R0)
    LDI  R2, 1
    SHL  R5, R2, R1
    JMP  do_render

no_spawn:
    SW   R1, RAM_SPAWN_TMR(R0)
    CLR  R5
    JMP  do_render

no_drop_step:
    SW   R1, RAM_DROP_CNT(R0)

do_render:
    JAL  render_matrix
    JMP  game_loop

    ; Экран окончания игры: мигающий символ 'X'
game_over_render:
    LW   R1, RAM_FRAMES(R0)
    LDI  R2, 4
    AND  R1, R1, R2
    BNE  go_blank
    LDI  R5,  0x81
    LDI  R6,  0x42
    LDI  R7,  0x24
    LDI  R8,  0x18
    LDI  R9,  0x18
    LDI  R10, 0x24
    LDI  R11, 0x42
    LDI  R12, 0x81
    JMP  go_draw
go_blank:
    CLEAR_DROP_ROWS
    CLR  R12
go_draw:
    JAL  render_matrix
    JMP  game_loop

; ==============================================================================
; Подпрограмма вывода кадрового буфера в LED-матрицу 8x8 (0x1004..0x100B)
; ==============================================================================
render_matrix:
    SW   R5,  OFF_LED0 + 0(R14)
    SW   R6,  OFF_LED0 + 1(R14)
    SW   R7,  OFF_LED0 + 2(R14)
    SW   R8,  OFF_LED0 + 3(R14)
    SW   R9,  OFF_LED0 + 4(R14)
    SW   R10, OFF_LED0 + 5(R14)
    SW   R11, OFF_LED0 + 6(R14)
    SW   R12, OFF_LED0 + 7(R14)
    RET
