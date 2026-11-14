#!/usr/bin/env python3
"""
Генератор принципиальной архитектурной схемы процессора и SoC
в строгом стиле ГОСТ 2.701 / ГОСТ 2.702 (ЕСКД).
Вычислительные средства АСОИУ (2026).
Студент: Чоботов Л.К., Вариант №20.

Требования ЕСКД:
- Полное отсутствие черных точек/кружков (ellipse).
- Стрелки ТОЛЬКО на входах в целевые блоки (endArrow=none для магистралей и разветвлений).
- Строгие прямоугольники (rounded=0, whiteSpace=wrap, fillColor=#ffffff, strokeColor=#000000).
- Заголовки блоков выровнены по верхнему краю (verticalAlign=top; spacingTop=8).
- Полная детализация трактов (PC декомпозирован на сумматоры, компаратор и MUX).
- Нулевые пересечения текста (Bounding Box check = 0 collisions).
"""

import xml.etree.ElementTree as ET

def create_gost_diagram():
    mxfile = ET.Element("mxfile", host="app.diagrams.net", type="device")
    diagram = ET.SubElement(mxfile, "diagram", id="SoC_Architecture_GOST", name="Архитектура SoC (ГОСТ 2.701 / 2.702)")
    model = ET.SubElement(
        diagram, "mxGraphModel",
        dx="2800", dy="1300", grid="1", gridSize="10",
        guides="1", tooltips="1", connect="1", arrows="1",
        fold="1", page="1", pageScale="1",
        pageWidth="2900", pageHeight="1150", math="0", shadow="0"
    )
    root = ET.SubElement(model, "root")

    ET.SubElement(root, "mxCell", id="0")
    ET.SubElement(root, "mxCell", id="1", parent="0")

    cell_id = 100

    def get_id():
        nonlocal cell_id
        cell_id += 1
        return str(cell_id)

    # Стили ГОСТ
    BLOCK_STYLE = (
        "rounded=0;whiteSpace=wrap;html=1;fillColor=#ffffff;strokeColor=#000000;"
        "fontColor=#000000;fontFamily=Arial;fontSize=11;fontStyle=1;strokeWidth=1.5;"
        "verticalAlign=top;spacingTop=8;"
    )
    TABLE_BLOCK_STYLE = (
        "rounded=0;whiteSpace=pre;html=1;fillColor=#ffffff;strokeColor=#000000;"
        "fontColor=#000000;fontFamily=Courier;fontSize=9;fontStyle=1;strokeWidth=1.5;"
        "verticalAlign=top;spacingTop=6;align=left;spacingLeft=10;"
    )
    MUX_STYLE = (
        "rounded=0;whiteSpace=wrap;html=1;fillColor=#ffffff;strokeColor=#000000;"
        "fontColor=#000000;fontFamily=Arial;fontSize=10;fontStyle=1;strokeWidth=1.5;"
        "verticalAlign=top;spacingTop=6;"
    )
    PIN_L_STYLE = (
        "text;html=1;align=left;verticalAlign=middle;fontSize=9;fontFamily=Arial;"
        "fontColor=#000000;strokeColor=none;fillColor=none;spacing=1;"
    )
    PIN_R_STYLE = (
        "text;html=1;align=right;verticalAlign=middle;fontSize=9;fontFamily=Arial;"
        "fontColor=#000000;strokeColor=none;fillColor=none;spacing=1;"
    )
    PIN_T_STYLE = (
        "text;html=1;align=center;verticalAlign=top;fontSize=9;fontFamily=Arial;"
        "fontColor=#000000;strokeColor=none;fillColor=none;spacing=1;"
    )
    PIN_B_STYLE = (
        "text;html=1;align=center;verticalAlign=bottom;fontSize=9;fontFamily=Arial;"
        "fontColor=#000000;strokeColor=none;fillColor=none;spacing=1;"
    )
    WIRE_ARROW_STYLE = (
        "edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;html=1;"
        "strokeColor=#000000;strokeWidth=1.5;endArrow=classic;endFill=1;endSize=5;"
    )
    WIRE_TRUNK_STYLE = (
        "edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;html=1;"
        "strokeColor=#000000;strokeWidth=1.5;endArrow=none;"
    )
    BUS_LABEL_STYLE = (
        "text;html=1;align=center;verticalAlign=bottom;fontSize=9;fontFamily=Arial;"
        "fontColor=#000000;strokeColor=none;fillColor=none;spacing=0;"
    )

    def add_block(x, y, w, h, text, style=BLOCK_STYLE):
        bid = get_id()
        cell = ET.SubElement(root, "mxCell", id=bid, value=text, style=style, vertex="1", parent="1")
        ET.SubElement(cell, "mxGeometry", x=str(x), y=str(y), width=str(w), height=str(h), **{"as": "geometry"})
        return bid

    def add_pin(x, y, w, h, text, style):
        pid = get_id()
        cell = ET.SubElement(root, "mxCell", id=pid, value=text, style=style, vertex="1", parent="1")
        ET.SubElement(cell, "mxGeometry", x=str(x), y=str(y), width=str(w), height=str(h), **{"as": "geometry"})
        return pid

    def add_wire(points, label=None, label_pos=None, is_trunk=False):
        wid = get_id()
        style = WIRE_TRUNK_STYLE if is_trunk else WIRE_ARROW_STYLE
        cell = ET.SubElement(root, "mxCell", id=wid, value="", style=style, edge="1", parent="1")
        geo = ET.SubElement(cell, "mxGeometry", **{"as": "geometry"})
        ET.SubElement(geo, "mxPoint", x=str(points[0][0]), y=str(points[0][1]), **{"as": "sourcePoint"})
        ET.SubElement(geo, "mxPoint", x=str(points[-1][0]), y=str(points[-1][1]), **{"as": "targetPoint"})
        if len(points) > 2:
            arr = ET.SubElement(geo, "Array", **{"as": "points"})
            for p in points[1:-1]:
                ET.SubElement(arr, "mxPoint", x=str(p[0]), y=str(p[1]))

        if label and label_pos:
            lid = get_id()
            lcell = ET.SubElement(root, "mxCell", id=lid, value=label, style=BUS_LABEL_STYLE, vertex="1", parent="1")
            ET.SubElement(lcell, "mxGeometry", x=str(label_pos[0]), y=str(label_pos[1]), width="44", height="14", **{"as": "geometry"})
        return wid

    # =========================================================================
    # 1. РАЗМЕЩЕНИЕ БЛОКОВ И ПИНОВ
    # =========================================================================

    # 1.1 ТРАКТ СЛЕДУЮЩЕГО АДРЕСА (Декомпозиция бывшей «Логики PC»)
    # 1.1.1 Сумматор инкремента +1 (X=60, Y=180, W=130, H=80)
    add_block(60, 180, 130, 80, "Сумматор PC+1\n(ADD +1)")
    add_pin(64, 215, 30, 14, "pc", PIN_L_STYLE)
    add_pin(64, 235, 20, 14, "+1", PIN_L_STYLE)
    add_pin(155, 220, 32, 14, "pc+1", PIN_R_STYLE)

    # 1.1.2 Сумматор перехода PC+Imm (X=60, Y=290, W=130, H=90)
    add_block(60, 290, 130, 90, "Сумматор перехода\n(Branch Add)")
    add_pin(64, 325, 30, 14, "pc", PIN_L_STYLE)
    add_pin(64, 355, 38, 14, "imm18", PIN_L_STYLE)
    add_pin(145, 335, 42, 14, "target", PIN_R_STYLE)

    # 1.1.3 Логика условий перехода (X=60, Y=410, W=130, H=120)
    add_block(60, 410, 130, 120, "Логика условий\n(Branch Logic)")
    add_pin(64, 445, 40, 14, "branch", PIN_L_STYLE)
    add_pin(64, 475, 30, 14, "jump", PIN_L_STYLE)
    add_pin(64, 505, 36, 14, "NZCV", PIN_L_STYLE)
    add_pin(145, 475, 42, 14, "taken", PIN_R_STYLE)

    # 1.1.4 MUX Next PC (X=230, Y=200, W=75, H=170)
    add_block(230, 200, 75, 170, "MUX\nNext PC", MUX_STYLE)
    add_pin(234, 245, 40, 14, "0:pc+1", PIN_L_STYLE)
    add_pin(234, 325, 44, 14, "1:target", PIN_L_STYLE)
    add_pin(255, 372, 24, 14, "sel", PIN_B_STYLE)
    add_pin(275, 275, 26, 14, "out", PIN_R_STYLE)

    # 1.1.5 Счетчик команд PC (X=345, Y=210, W=110, H=130)
    add_block(345, 210, 110, 130, "Счетчик команд\n(PC)")
    add_pin(349, 250, 46, 14, "next_pc", PIN_L_STYLE)
    add_pin(349, 280, 25, 14, "en", PIN_L_STYLE)
    add_pin(349, 305, 38, 14, ">CLK", PIN_L_STYLE)
    add_pin(419, 250, 32, 14, "pc", PIN_R_STYLE)

    # 1.2 Память команд (Instruction ROM) (X=520, Y=180, W=150, H=140)
    add_block(520, 180, 150, 140, "ROM инструкций\n1024x32")
    add_pin(524, 235, 32, 14, "addr", PIN_L_STYLE)
    add_pin(626, 235, 40, 14, "instr", PIN_R_STYLE)

    # 1.3 Расщепитель полей команды IR (X=700, Y=160, W=95, H=170)
    add_block(700, 160, 95, 170, "Регистр IR\n[31:0]", MUX_STYLE)
    add_pin(704, 235, 38, 14, "in[31:0]", PIN_L_STYLE)
    add_pin(748, 205, 44, 14, "[31:26]", PIN_R_STYLE)
    add_pin(748, 230, 44, 14, "[25:22]", PIN_R_STYLE)
    add_pin(748, 255, 44, 14, "[21:18]", PIN_R_STYLE)
    add_pin(748, 280, 44, 14, "[17:14]", PIN_R_STYLE)
    add_pin(748, 305, 44, 14, "[17:0]", PIN_R_STYLE)

    # 1.4 Устройство управления (Control Unit) (X=520, Y=410, W=180, H=230)
    add_block(520, 410, 180, 230, "Устройство\nуправления (CU)")
    add_pin(524, 455, 65, 14, "opcode[5:0]", PIN_L_STYLE)
    add_pin(646, 455, 50, 14, "alu_op", PIN_R_STYLE)
    add_pin(634, 480, 62, 14, "alu_b_sel", PIN_R_STYLE)
    add_pin(646, 505, 50, 14, "reg_we", PIN_R_STYLE)
    add_pin(642, 530, 54, 14, "mem_we", PIN_R_STYLE)
    add_pin(646, 555, 50, 14, "wb_sel", PIN_R_STYLE)
    add_pin(640, 580, 56, 14, "flags_we", PIN_R_STYLE)
    add_pin(626, 605, 70, 14, "branch_cond", PIN_R_STYLE)
    add_pin(646, 625, 50, 14, "halt", PIN_R_STYLE)

    # 1.5 MUX rs2 (X=840, Y=210, W=75, H=95)
    add_block(840, 210, 75, 95, "MUX\nrs2", MUX_STYLE)
    add_pin(844, 245, 15, 14, "0", PIN_L_STYLE)
    add_pin(844, 275, 15, 14, "1", PIN_L_STYLE)
    add_pin(866, 307, 24, 14, "sel", PIN_B_STYLE)
    add_pin(885, 260, 26, 14, "out", PIN_R_STYLE)

    # 1.6 Регистровый файл 16x32 (X=960, Y=170, W=180, H=210)
    add_block(960, 170, 180, 210, "Регистровый файл\n16x32 (R0=0)")
    add_pin(964, 218, 30, 14, "rs1", PIN_L_STYLE)
    add_pin(964, 240, 30, 14, "rs2", PIN_L_STYLE)
    add_pin(964, 265, 30, 14, "rd", PIN_L_STYLE)
    add_pin(964, 290, 30, 14, "wd", PIN_L_STYLE)
    add_pin(964, 315, 30, 14, "we", PIN_L_STYLE)
    add_pin(964, 345, 38, 14, ">CLK", PIN_L_STYLE)
    add_pin(1098, 220, 38, 14, "rd1", PIN_R_STYLE)
    add_pin(1098, 280, 38, 14, "rd2", PIN_R_STYLE)

    # 1.7 Знаковое расширение 18->32 (X=960, Y=420, W=180, H=70)
    add_block(960, 420, 180, 70, "Знаковое\nрасширение")
    add_pin(964, 460, 40, 14, "imm18", PIN_L_STYLE)
    add_pin(1094, 460, 42, 14, "imm32", PIN_R_STYLE)

    # 1.8 MUX B (X=1220, Y=230, W=75, H=95)
    add_block(1220, 230, 75, 95, "MUX\nB", MUX_STYLE)
    add_pin(1224, 265, 15, 14, "0", PIN_L_STYLE)
    add_pin(1224, 295, 15, 14, "1", PIN_L_STYLE)
    add_pin(1246, 327, 24, 14, "sel", PIN_B_STYLE)
    add_pin(1265, 280, 26, 14, "out", PIN_R_STYLE)

    # 1.9 АЛУ 32-бит (X=1350, Y=170, W=170, H=160)
    add_block(1350, 170, 170, 160, "АЛУ\n(32-бит)")
    add_pin(1410, 152, 50, 14, "alu_op", PIN_T_STYLE)
    add_pin(1354, 220, 20, 14, "A", PIN_L_STYLE)
    add_pin(1354, 280, 20, 14, "B", PIN_L_STYLE)
    add_pin(1494, 245, 22, 14, "R", PIN_R_STYLE)
    add_pin(1415, 334, 40, 14, "NZCV", PIN_B_STYLE)

    # 1.10 Регистр флагов (X=1350, Y=370, W=170, H=80)
    add_block(1350, 370, 170, 80, "Флаги\n(NZCV)")
    add_pin(1420, 352, 30, 14, "in", PIN_T_STYLE)
    add_pin(1354, 420, 25, 14, "we", PIN_L_STYLE)
    add_pin(1420, 454, 30, 14, "out", PIN_B_STYLE)

    # 1.11 LFSR 16-бит / RAND_LANE (X=1350, Y=490, W=170, H=80)
    add_block(1350, 490, 170, 80, "LFSR 16-бит\n(RAND_LANE)")
    add_pin(1354, 535, 38, 14, ">CLK", PIN_L_STYLE)
    add_pin(1474, 535, 42, 14, "rand", PIN_R_STYLE)

    # 1.12 MUX WB (X=1610, Y=180, W=85, H=170)
    add_block(1610, 180, 85, 170, "MUX\nWB", MUX_STYLE)
    add_pin(1614, 225, 40, 14, "0:ALU", PIN_L_STYLE)
    add_pin(1614, 255, 40, 14, "1:MEM", PIN_L_STYLE)
    add_pin(1614, 285, 40, 14, "2:RND", PIN_L_STYLE)
    add_pin(1614, 315, 40, 14, "3:PC",  PIN_L_STYLE)
    add_pin(1640, 354, 24, 14, "sel", PIN_B_STYLE)
    add_pin(1665, 260, 26, 14, "out", PIN_R_STYLE)

    # 1.13 Декодер адреса (X=1790, Y=180, W=180, H=200)
    add_block(1790, 180, 180, 200, "Декодер адреса\n(Address Decoder)")
    add_pin(1794, 240, 30, 14, "addr", PIN_L_STYLE)
    add_pin(1794, 280, 52, 14, "mem_we", PIN_L_STYLE)
    add_pin(1910, 225, 56, 14, "ram_bus", PIN_R_STYLE)
    add_pin(1900, 260, 66, 14, "ram_rdata", PIN_R_STYLE)
    add_pin(1905, 295, 61, 14, "mmio_bus", PIN_R_STYLE)
    add_pin(1895, 330, 71, 14, "mmio_rdata", PIN_R_STYLE)
    add_pin(1905, 365, 61, 14, "read_data", PIN_R_STYLE)

    # 1.14 RAM 1024x32 (X=2090, Y=160, W=180, H=140)
    add_block(2090, 160, 180, 140, "RAM\n1024x32")
    add_pin(2094, 205, 50, 14, "addr/we", PIN_L_STYLE)
    add_pin(2094, 235, 38, 14, "wdata", PIN_L_STYLE)
    add_pin(2094, 265, 38, 14, ">CLK", PIN_L_STYLE)
    add_pin(2226, 235, 40, 14, "rdata", PIN_R_STYLE)

    # 1.15 MMIO шина устройств (X=2090, Y=340, W=180, H=160)
    add_block(2090, 340, 180, 160, "Контроллер MMIO\n(Регистры периферии)")
    add_pin(2094, 375, 70, 14, "addr/sel/we", PIN_L_STYLE)
    add_pin(2094, 415, 38, 14, "wdata", PIN_L_STYLE)
    add_pin(2094, 455, 38, 14, ">CLK", PIN_L_STYLE)
    add_pin(2226, 415, 40, 14, "rdata", PIN_R_STYLE)
    add_pin(2155, 504, 65, 14, "periph_bus", PIN_B_STYLE)

    # 1.16 Периферийные устройства в нижнем ряду (Y=740..820)
    add_block(1770, 740, 120, 80, "Кнопки L/R\n(0x1000)")
    add_pin(1805, 722, 50, 14, "btn[1:0]", PIN_T_STYLE)

    add_block(1930, 740, 130, 80, "UART Echo\n(0x1001-0x1003)")
    add_pin(1970, 722, 50, 14, "rx/tx/st", PIN_T_STYLE)

    add_block(2100, 740, 120, 80, "Таймер FPS\n(0x100C)")
    add_pin(2140, 722, 40, 14, "timer", PIN_T_STYLE)

    add_block(2260, 740, 140, 80, "Матрица LED 8x8\n(0x1004-0x100B)")
    add_pin(2295, 722, 70, 14, "matrix[63:0]", PIN_T_STYLE)

    # 1.17 ТАБЛИЦА СИГНАЛОВ УПРАВЛЕНИЯ (Матрица декодирования команд)
    table_text = (
        "ТАБЛИЦА СИГНАЛОВ УПРАВЛЕНИЯ УУ (19 ИНСТРУКЦИЙ ISA)\n"
        "----------------------------------------------------------------------------------------------------------\n"
        "Инструкция | OpCode | alu_op | b_sel | reg_we | mem_we | wb_sel | flags_we | branch | is_jump | is_halt \n"
        "----------------------------------------------------------------------------------------------------------\n"
        "NOP        | 000000 | ADD    | rs2   |   0    |   0    |  ALU   |    0     |  NONE  |    0    |    0    \n"
        "ADD        | 000001 | ADD    | rs2   |   1    |   0    |  ALU   |    1     |  NONE  |    0    |    0    \n"
        "SUB        | 000010 | SUB    | rs2   |   1    |   0    |  ALU   |    1     |  NONE  |    0    |    0    \n"
        "AND/OR/XOR | 01..05 | LOGIC  | rs2   |   1    |   0    |  ALU   |    1     |  NONE  |    0    |    0    \n"
        "SHL/SHR    | 06..07 | SHIFT  | rs2   |   1    |   0    |  ALU   |    1     |  NONE  |    0    |    0    \n"
        "CMP        | 001000 | SUB    | rs2   |   0    |   0    |  ---   |    1     |  NONE  |    0    |    0    \n"
        "ADDI       | 001001 | ADD    | imm32 |   1    |   0    |  ALU   |    1     |  NONE  |    0    |    0    \n"
        "LW         | 001010 | ADD    | imm32 |   1    |   0    |  MEM   |    0     |  NONE  |    0    |    0    \n"
        "SW         | 001011 | ADD    | imm32 |   0    |   1    |  ---   |    0     |  NONE  |    0    |    0    \n"
        "BEQ/BNE    | 0C..0D | ---    | ---   |   0    |   0    |  ---   |    0     | COND   |    0    |    0    \n"
        "BLT/BGE    | 0E..0F | ---    | ---   |   0    |   0    |  ---   |    0     | COND   |    0    |    0    \n"
        "JMP        | 010000 | ---    | ---   |   0    |   0    |  ---   |    0     |  NONE  |    1    |    0    \n"
        "JAL        | 010001 | ---    | ---   |   1    |   0    |  PC+1  |    0     |  NONE  |    1    |    0    \n"
        "RAND_LANE  | 010010 | ---    | ---   |   1    |   0    |  RAND  |    0     |  NONE  |    0    |    0    \n"
        "HALT       | 111111 | ---    | ---   |   0    |   0    |  ---   |    0     |  NONE  |    0    |    1    \n"
        "----------------------------------------------------------------------------------------------------------"
    )
    add_block(60, 720, 800, 280, table_text, style=TABLE_BLOCK_STYLE)

    # =========================================================================
    # 2. ТРАССИРОВКА ЛИНИЙ (Стрелки ТОЛЬКО на входах в целевые блоки!)
    # =========================================================================

    # 1. Тракт PC инкремента и переходов
    # Сумматор PC+1 -> MUX Next PC (порт 0) и верхняя магистраль PC+1 к MUX WB
    add_wire([(190, 225), (210, 225)], is_trunk=True)
    add_wire([(210, 225), (230, 225)]) # в MUX Next PC порт 0
    # ответвление PC+1 наверх к MUX WB
    add_wire([(210, 225), (210, 95), (1580, 95), (1580, 320), (1610, 320)], label="pc+1 (JAL)", label_pos=(950, 80))

    # Сумматор перехода -> MUX Next PC (порт 1)
    add_wire([(190, 345), (210, 345), (210, 325), (230, 325)])

    # Логика условий (taken) -> MUX Next PC (sel снизу)
    add_wire([(190, 480), (267, 480), (267, 370)], label="taken", label_pos=(215, 465))

    # MUX Next PC -> Счетчик команд PC
    add_wire([(305, 275), (325, 275), (325, 250), (345, 250)], label="next_pc", label_pos=(302, 235))

    # Выход PC -> ROM команд и обратная связь в сумматоры
    add_wire([(455, 250), (485, 250)], label="10", label_pos=(455, 235), is_trunk=True)
    add_wire([(485, 250), (520, 250)]) # в ROM addr
    # Обратная связь pc к Сумматорам (Y=135)
    add_wire([(485, 250), (485, 135), (40, 135), (40, 220), (60, 220)], label="pc [9:0]", label_pos=(260, 120))
    add_wire([(40, 220), (40, 330), (60, 330)]) # в Сумматор перехода pc

    # ROM -> IR Register
    add_wire([(670, 235), (700, 235)], label="instr [31:0]", label_pos=(665, 220))

    # IR [31:26] -> Control Unit opcode
    add_wire([(795, 205), (810, 205), (810, 370), (490, 370), (490, 460), (520, 460)], label="[31:26]", label_pos=(640, 355))

    # IR [25:22] -> MUX rs2 (порт 1) и RegFile (rd)
    add_wire([(795, 230), (820, 230), (820, 280), (840, 280)], label="[25:22]", label_pos=(800, 215))
    add_wire([(820, 280), (820, 315), (930, 315), (930, 265), (960, 265)]) # в rd

    # IR [21:18] -> RegFile (rs1)
    add_wire([(795, 255), (830, 255), (830, 195), (930, 195), (930, 218), (960, 218)], label="[21:18]", label_pos=(835, 180))

    # IR [17:14] -> MUX rs2 (порт 0)
    add_wire([(795, 280), (825, 280), (825, 250), (840, 250)], label="[17:14]", label_pos=(795, 285))

    # IR [17:0] -> Знаковое расширение и Сумматор перехода
    add_wire([(795, 305), (815, 305)], label="[17:0]", label_pos=(800, 330), is_trunk=True)
    add_wire([(815, 305), (815, 395), (960, 395), (960, 465)]) # в imm_ext
    add_wire([(815, 305), (815, 390), (50, 390), (50, 360), (60, 360)]) # в Сумматор перехода imm18

    # MUX rs2 -> RegFile (rs2)
    add_wire([(915, 265), (960, 265)], label="4", label_pos=(920, 250))

    # Control Unit: mem_we -> MUX rs2 (sel) и Декодер адреса
    add_wire([(700, 535), (877, 535), (877, 305)], label="mem_we", label_pos=(770, 520))
    add_wire([(877, 535), (877, 585), (1760, 585), (1760, 285), (1790, 285)])

    # RegFile: rd1 -> ALU (A)
    add_wire([(1140, 225), (1350, 225)], label="32", label_pos=(1210, 210))

    # RegFile: rd2 -> MUX B (порт 0) и шина wdata
    add_wire([(1140, 285), (1170, 285)], label="32", label_pos=(1145, 270), is_trunk=True)
    add_wire([(1170, 285), (1170, 270), (1220, 270)]) # в MUX B порт 0
    # ответвление wdata к RAM и MMIO (через верх Y=150)
    add_wire([(1170, 285), (1170, 150), (2050, 150)], label="wdata", label_pos=(1550, 135), is_trunk=True)
    add_wire([(2050, 150), (2050, 240), (2090, 240)]) # в RAM wdata
    add_wire([(2050, 150), (2050, 420), (2090, 420)]) # в MMIO wdata

    # Знаковое расширение: imm32 -> MUX B (порт 1)
    add_wire([(1140, 465), (1190, 465), (1190, 300), (1220, 300)], label="32", label_pos=(1155, 450))

    # MUX B -> ALU (B)
    add_wire([(1295, 285), (1350, 285)], label="32", label_pos=(1300, 270))

    # Control Unit: alu_b_sel -> MUX B (sel) [обход под imm_ext по Y=510]
    add_wire([(700, 480), (715, 480), (715, 510), (1257, 510), (1257, 325)], label="alu_b_sel", label_pos=(870, 495))

    # Control Unit: alu_op -> ALU (верх) [обход справа от IR по X=805]
    add_wire([(700, 460), (805, 460), (805, 115), (1435, 115), (1435, 170)], label="alu_op [3:0]", label_pos=(1050, 100))

    # Control Unit: reg_we -> RegFile (we)
    add_wire([(700, 510), (940, 510), (940, 320), (960, 320)], label="reg_we", label_pos=(810, 495))

    # Control Unit: wb_sel -> MUX WB (sel) [обход под LFSR по Y=580]
    add_wire([(700, 555), (720, 555), (720, 580), (1645, 580), (1645, 350)], label="wb_sel [1:0]", label_pos=(1150, 565))

    # Control Unit: flags_we -> Flags (we)
    add_wire([(700, 585), (1330, 585), (1330, 425), (1350, 425)], label="flags_we", label_pos=(1020, 570))

    # Control Unit: branch_cond -> Логика условий (слева внизу)
    add_wire([(520, 610), (30, 610), (30, 460), (60, 460)], label="branch/jump", label_pos=(280, 595))

    # ALU -> Flags (NZCV)
    add_wire([(1435, 330), (1435, 370)], label="4", label_pos=(1455, 345))

    # Flags -> Логика условий (обратная связь NZCV по магистрали Y=660)
    add_wire([(1435, 450), (1540, 450), (1540, 660), (45, 660), (45, 510), (60, 510)], label="NZCV [3:0]", label_pos=(750, 645))

    # ALU (R) -> MUX WB (порт 0) и Декодер адреса (addr)
    add_wire([(1520, 250), (1560, 250)], label="32", label_pos=(1525, 235), is_trunk=True)
    add_wire([(1560, 250), (1560, 230), (1610, 230)]) # в MUX WB 0:ALU
    add_wire([(1560, 250), (1560, 160), (1750, 160), (1750, 245), (1790, 245)], label="addr", label_pos=(1670, 145))

    # LFSR -> MUX WB (порт 2)
    add_wire([(1520, 540), (1580, 540), (1580, 290), (1610, 290)], label="3", label_pos=(1545, 525))

    # MUX WB -> RegFile (wd) [Шина обратной записи через Y=65]
    add_wire([(1695, 265), (1720, 265), (1720, 65), (930, 65), (930, 295), (960, 295)], label="wb_data [31:0]", label_pos=(1300, 50))

    # Декодер адреса -> RAM (ram_bus)
    add_wire([(1970, 230), (2090, 230)], label="ram_bus", label_pos=(2010, 215))

    # RAM rdata -> Декодер адреса
    add_wire([(2270, 240), (2310, 240), (2310, 325), (2040, 325), (2040, 265), (1970, 265)], label="ram_rdata", label_pos=(2010, 250))

    # Декодер адреса -> MMIO (mmio_bus)
    add_wire([(1970, 300), (2030, 300), (2030, 380), (2090, 380)], label="mmio_bus", label_pos=(2010, 285))

    # MMIO rdata -> Декодер адреса
    add_wire([(2270, 420), (2320, 420), (2320, 325), (2020, 325), (2020, 335), (1970, 335)], label="mmio_rdata", label_pos=(2010, 320))

    # Декодер адреса -> MUX WB (read_data, порт 1)
    add_wire([(1970, 370), (1990, 370), (1990, 400), (1570, 400), (1570, 260), (1610, 260)], label="read_data", label_pos=(1710, 385))

    # MMIO шина -> Периферийные устройства внизу
    add_wire([(2180, 500), (2180, 630)], label="MMIO Periph Bus", label_pos=(2185, 570), is_trunk=True)
    add_wire([(2180, 630), (1830, 630), (1830, 740)]) # к Кнопкам
    add_wire([(2180, 630), (1990, 630), (1990, 740)]) # к UART
    add_wire([(2180, 630), (2160, 630), (2160, 740)]) # к Таймеру
    add_wire([(2180, 630), (2330, 630), (2330, 740)]) # к LED Matrix

    xml_str = ET.tostring(mxfile, encoding="utf-8")
    return xml_str

def main():
    xml_bytes = create_gost_diagram()
    out_path = "docs/architecture.drawio"
    with open(out_path, "wb") as f:
        f.write(b'<?xml version="1.0" encoding="UTF-8"?>\n')
        f.write(xml_bytes)
    print(f"Файл {out_path} успешно сгенерирован по ГОСТ 2.701 / 2.702!")

if __name__ == "__main__":
    main()
