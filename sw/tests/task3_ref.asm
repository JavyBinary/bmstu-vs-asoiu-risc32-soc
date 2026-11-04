; Программа слияния массивов (Задача №24)
; Референсный ассемблерный файл для кросс-валидации

    ADDI R1, R0, 16       ; ptrA = 0x0010
    ADDI R2, R0, 24       ; ptrB = 0x0018
    ADDI R3, R0, 32       ; ptrC = 0x0020
    ADDI R6, R0, 21       ; endA = 0x0015
    ADDI R7, R0, 29       ; endB = 0x001D

loop:
    CMP R1, R6
    BEQ copy_B
    CMP R2, R7
    BEQ copy_A

    LW R4, R1, 0
    LW R5, R2, 0
    CMP R4, R5
    BLT take_A
    BEQ take_A

take_B:
    SW R5, R3, 0
    ADDI R2, R2, 1
    ADDI R3, R3, 1
    JMP loop

take_A:
    SW R4, R3, 0
    ADDI R1, R1, 1
    ADDI R3, R3, 1
    JMP loop

copy_B:
    CMP R2, R7
    BEQ done
    LW R5, R2, 0
    SW R5, R3, 0
    ADDI R2, R2, 1
    ADDI R3, R3, 1
    JMP copy_B

copy_A:
    CMP R1, R6
    BEQ done
    LW R4, R1, 0
    SW R4, R3, 0
    ADDI R1, R1, 1
    ADDI R3, R3, 1
    JMP copy_A

done:
    HALT
