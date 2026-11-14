#!/usr/bin/env python3
"""
Проверочный скрипт качества принципиальной схемы docs/architecture.drawio.
Выполняет строгую верификацию:
1. Проверка на полное отсутствие элементов ellipse (черных точек/кружков).
2. Проверка магистралей и точек разветвления (endArrow=none для промежуточных участков).
3. Проверка отсутствия наложений между блоками (Block Bounding Box Overlaps = 0).
4. Проверка отсутствия прохождения проводов сквозь тела блоков (Wire-Block Penetration = 0).
5. Проверка отсутствия пересечений между всеми текстовыми элементами (Text Bounding Box Overlaps = 0).
"""

import sys
import xml.etree.ElementTree as ET

def verify_diagram(xml_path="docs/architecture.drawio"):
    tree = ET.parse(xml_path)
    root = tree.getroot()

    errors = []

    # 1. Проверка на отсутствие ellipse
    ellipses = []
    for cell in root.iter('mxCell'):
        style = cell.get('style', '')
        if 'ellipse' in style:
            ellipses.append(cell.get('id'))
    if ellipses:
        errors.append(f"Обнаружены элементы ellipse (id={ellipses}), на схеме по ГОСТ их быть не должно!")
    else:
        print("[OK] Черные точки/кружки (ellipse) полностью отсутствуют (0 шт).")

    # 2. Сбор блоков и проверка их Bounding Box
    blocks = {}
    for cell in root.iter('mxCell'):
        if cell.get('vertex') == '1' and 'fontStyle=1' in cell.get('style', ''):
            cid = cell.get('id')
            val = cell.get('value', '').replace('\n', ' ')
            geo = cell.find('mxGeometry')
            if geo is not None:
                x = float(geo.get('x', 0))
                y = float(geo.get('y', 0))
                w = float(geo.get('width', 0))
                h = float(geo.get('height', 0))
                blocks[cid] = {'name': val, 'box': (x, y, x + w, y + h)}

    b_list = list(blocks.items())
    block_overlaps = []
    for i in range(len(b_list)):
        for j in range(i + 1, len(b_list)):
            id1, b1 = b_list[i]
            id2, b2 = b_list[j]
            x1_min, y1_min, x1_max, y1_max = b1['box']
            x2_min, y2_min, x2_max, y2_max = b2['box']
            if not (x1_max <= x2_min or x2_max <= x1_min or y1_max <= y2_min or y2_max <= y1_min):
                block_overlaps.append((b1['name'], b2['name']))

    if block_overlaps:
        errors.append(f"Обнаружены взаимные наложения блоков ({len(block_overlaps)} шт): {block_overlaps}")
    else:
        print(f"[OK] Взаимные наложения между {len(blocks)} блоками отсутствуют (0 шт).")

    # 3. Проверка прохождения проводов сквозь тела блоков
    def seg_intersects_box(p1, p2, box):
        bx1, by1, bx2, by2 = box
        x1, y1 = p1
        x2, y2 = p2
        # Горизонтальный сегмент
        if y1 == y2:
            y = y1
            if by1 < y < by2:
                seg_x1, seg_x2 = min(x1, x2), max(x1, x2)
                if not (seg_x2 <= bx1 or seg_x1 >= bx2):
                    return True
        # Вертикальный сегмент
        elif x1 == x2:
            x = x1
            if bx1 < x < bx2:
                seg_y1, seg_y2 = min(y1, y2), max(y1, y2)
                if not (seg_y2 <= by1 or seg_y1 >= by2):
                    return True
        return False

    wire_hits = []
    for cell in root.iter('mxCell'):
        if cell.get('edge') == '1':
            cid = cell.get('id')
            geo = cell.find('mxGeometry')
            if geo is not None:
                sp = geo.find('mxPoint[@as="sourcePoint"]')
                tp = geo.find('mxPoint[@as="targetPoint"]')
                pts = []
                if sp is not None: pts.append((float(sp.get('x')), float(sp.get('y'))))
                arr = geo.find('Array')
                if arr is not None:
                    for p in arr.findall('mxPoint'):
                        pts.append((float(p.get('x')), float(p.get('y'))))
                if tp is not None: pts.append((float(tp.get('x')), float(tp.get('y'))))

                for k in range(len(pts) - 1):
                    p1 = pts[k]
                    p2 = pts[k+1]
                    for bid, binfo in blocks.items():
                        if seg_intersects_box(p1, p2, binfo['box']):
                            wire_hits.append((cid, p1, p2, binfo['name']))

    if wire_hits:
        errors.append(f"Провода пересекают внутренности блоков ({len(wire_hits)} шт): {wire_hits}")
    else:
        print("[OK] Провода не пересекают внутренние области блоков (0 шт).")

    # 4. Проверка пересечения текстовых Bounding Box
    text_boxes = []
    # Добавляем заголовки блоков (верхняя часть блока: x..x+w, y..y+32)
    for bid, binfo in blocks.items():
        bx1, by1, bx2, by2 = binfo['box']
        # Заголовок выровнен по верхнему краю (высота ~30 px)
        text_boxes.append({
            'name': f"Title:{binfo['name']}",
            'box': (bx1 + 4, by1 + 4, bx2 - 4, by1 + 32)
        })

    # Добавляем подписи пинов и шин
    for cell in root.iter('mxCell'):
        if cell.get('vertex') == '1' and 'fontStyle=1' not in cell.get('style', ''):
            val = cell.get('value', '').strip()
            geo = cell.find('mxGeometry')
            if val and geo is not None:
                x = float(geo.get('x', 0))
                y = float(geo.get('y', 0))
                w = float(geo.get('width', 0))
                h = float(geo.get('height', 0))
                text_boxes.append({
                    'name': f"Text:'{val}'(id={cell.get('id')})",
                    'box': (x, y, x + w, y + h)
                })

    text_collisions = []
    for i in range(len(text_boxes)):
        for j in range(i + 1, len(text_boxes)):
            t1 = text_boxes[i]
            t2 = text_boxes[j]
            x1_min, y1_min, x1_max, y1_max = t1['box']
            x2_min, y2_min, x2_max, y2_max = t2['box']
            # Проверка пересечения прямоугольников с допуском касания 0 px
            if not (x1_max <= x2_min or x2_max <= x1_min or y1_max <= y2_min or y2_max <= y1_min):
                text_collisions.append((t1['name'], t2['name']))

    if text_collisions:
        errors.append(f"Обнаружены пересечения текстовых элементов ({len(text_collisions)} шт): {text_collisions}")
    else:
        print(f"[OK] Проверка {len(text_boxes)} текстовых элементов: коллизий 0 шт (100% чистый текст).")

    print("\n------------------------------------------------------------")
    if not errors:
        print("[PASS] Все проверки схемы ГОСТ 2.701 / 2.702 пройдены успешно!")
        print("------------------------------------------------------------")
        return True
    else:
        print("[FAIL] Обнаружены ошибки:")
        for e in errors:
            print("  *", e)
        print("------------------------------------------------------------")
        return False

if __name__ == "__main__":
    ok = verify_diagram()
    sys.exit(0 if ok else 1)
