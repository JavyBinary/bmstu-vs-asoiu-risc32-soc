; ==============================================================================
; Курсовая работа: Вычислительные средства АСОИУ (МГТУ им. Н.Э. Баумана, 2026)
; Студент: Чоботов Л.К., ИУ5-51Б, Вариант №20
; Задача №13 (Оценка «4»): Эхо-терминал UART через MMIO
;
; Режимы работы задаются аппаратными переключателями CFG_SWITCHES (0x100F):
;   0 (по умолчанию) : перевод строчных букв 'a'..'z' в прописные 'A'..'Z'
;   1                : перевод прописных букв 'A'..'Z' в строчные 'a'..'z'
;   2                : инверсия регистра букв ('a'..'z' <-> 'A'..'Z')
;   3                : прозрачное эхо без преобразования
;   4                : шифр Цезаря (+3 для латинских букв)
; ==============================================================================

    .equ MMIO_BASE,  0x1000
    .equ OFF_RX,     1
    .equ OFF_TX,     2
    .equ OFF_STATUS, 3
    .equ OFF_DISP,   13
    .equ OFF_CFG,    15
    .equ CASE_DELTA, 'a' - 'A'

    ; Макрос ожидания установки заданного бита в регистре статуса UART
    .macro WAIT_BIT_SET base, mask_reg, tmp1, tmp2
    wait_set_\@:
        LW   \tmp1, OFF_STATUS(\base)
        AND  \tmp2, \tmp1, \mask_reg
        BEQ  wait_set_\@
    .endm

    ; Макрос ожидания сброса заданного бита в регистре статуса UART
    .macro WAIT_BIT_CLR base, mask_reg, tmp1, tmp2
    wait_clr_\@:
        LW   \tmp1, OFF_STATUS(\base)
        AND  \tmp2, \tmp1, \mask_reg
        BNE  wait_clr_\@
    .endm

    .text
    .org 0x000

    LDI  R1, MMIO_BASE          ; R1 = 0x1000 (базовый адрес MMIO)
    LDI  R4, 'a'                ; R4 = 97
    LDI  R5, 'z'                ; R5 = 122
    LDI  R6, CASE_DELTA         ; R6 = 32 (разница между 'a' и 'A')
    LDI  R7, 0b01               ; R7 = 1 (бит rx_ready)
    LDI  R8, 0b10               ; R8 = 2 (бит tx_busy)
    LDI  R10, 'A'               ; R10 = 65
    LDI  R11, 'Z'               ; R11 = 90
    LDI  R12, 26                ; R12 = длина латинского алфавита

main_loop:
    WAIT_BIT_SET R1, R7, R2, R9

    ; Чтение принятого байта (реальное чтение LW по 0x1001 сбрасывает rx_ready)
    LW   R3, OFF_RX(R1)

    ; Чтение аппаратного режима преобразования из CFG_SWITCHES (0x100F)
    LW   R13, OFF_CFG(R1)

    LDI  R14, 0
    CMP  R13, R14
    BEQ  mode_upper

    LDI  R14, 1
    CMP  R13, R14
    BEQ  mode_lower

    LDI  R14, 2
    CMP  R13, R14
    BEQ  mode_invert

    LDI  R14, 3
    CMP  R13, R14
    BEQ  send_byte

    LDI  R14, 4
    CMP  R13, R14
    BEQ  mode_caesar

mode_upper:
    CMP  R3, R4
    BLT  send_byte
    CMP  R5, R3
    BLT  send_byte
    SUB  R3, R3, R6
    JMP  send_byte

mode_lower:
    CMP  R3, R10
    BLT  send_byte
    CMP  R11, R3
    BLT  send_byte
    ADD  R3, R3, R6
    JMP  send_byte

mode_invert:
    CMP  R3, R10
    BLT  send_byte
    CMP  R11, R3
    BLT  invert_check_low
    ADD  R3, R3, R6
    JMP  send_byte
invert_check_low:
    CMP  R3, R4
    BLT  send_byte
    CMP  R5, R3
    BLT  send_byte
    SUB  R3, R3, R6
    JMP  send_byte

mode_caesar:
    CMP  R3, R10
    BLT  send_byte
    CMP  R11, R3
    BLT  caesar_low
    ADDI R3, R3, 3
    CMP  R11, R3
    BGE  send_byte
    SUB  R3, R3, R12
    JMP  send_byte
caesar_low:
    CMP  R3, R4
    BLT  send_byte
    CMP  R5, R3
    BLT  send_byte
    ADDI R3, R3, 3
    CMP  R5, R3
    BGE  send_byte
    SUB  R3, R3, R12

send_byte:
    ; Отображаем преобразованный код символа на порту 0x100D
    SW   R3, OFF_DISP(R1)

    WAIT_BIT_CLR R1, R8, R2, R9
    SW   R3, OFF_TX(R1)
    JMP  main_loop
