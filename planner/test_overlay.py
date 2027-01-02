# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Окна поверх игры (overlay.py): где встают окна и как идёт слежение — на подменах окон Windows и страниц.
Настоящих окон проверки не создают, клавиш и мыши не трогают.

    python -X utf8 -m unittest planner.test_overlay
"""
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import overlay  # noqa: E402

GAME = (100, 50, 4034, 2040)       # клиентская область окна игры, как у игрока: 4034×2040, масштаб экрана 150%
SCALE = 1.5
# Экраны других игроков: окно игры во весь экран и масштаб Windows на нём
SCREENS = [((0, 0, 1920, 1080), 1.0), ((0, 0, 1920, 1080), 1.25), ((0, 0, 1920, 1080), 1.5), ((0, 0, 2560, 1440), 1.0),
           ((0, 0, 3840, 2160), 1.5), ((0, 0, 3840, 2160), 2.0)]


class GeometryTest(unittest.TestCase):
    def test_list_stands_at_the_bottom_centre_of_the_game(self):
        """Список шага — внизу по центру окна игры, над полосой опыта; растёт вверх: низ не двигается."""
        x, y, w, h = overlay.list_box(GAME, SCALE, 200)
        self.assertEqual((w, h), (810, 300))
        self.assertEqual(x + w // 2, GAME[0] + GAME[2] // 2)                  # по центру
        self.assertEqual(y + h, GAME[1] + GAME[3] - 39)                       # 26 точек страницы над нижним краем
        taller = overlay.list_box(GAME, SCALE, 400)
        self.assertEqual((taller[1] + taller[3], taller[0]), (y + h, x))      # выше стал — низ и место те же
        # окно игры ниже списка: список не уходит за верх окна
        self.assertEqual(overlay.list_box((0, 0, 1280, 300), 1.0, 400)[1], 8)

    def test_folded_list_stands_under_the_tree_buttons_of_the_game(self):
        """Свёрнутый список (строка шага и имена дел зоны над ней) целиком стоит под кнопками дерева игры «Подтвердить»
        и отмены (они кончаются на 90,4% высоты окна) и над полосой опыта (она с 98,4%). Сколько строк имён при
        этом входит, зависит от окна игры: в окне игрока и в 2560×1440 — две, в 1920×1080 — одна. Одна строка есть
        всегда — и когда ей тесно (1920×1080 при масштабе экрана 125%)."""
        for game, scale, lines in ((GAME, SCALE, 2), ((0, 0, 2560, 1440), 1.0, 2), ((0, 0, 1920, 1080), 1.0, 1)):
            self.assertEqual(overlay.fold_lines(game, scale), lines)
            x, y, w, h = overlay.list_box(game, scale, overlay.FOLD_BASE + overlay.FOLD_LINE * lines)
            self.assertGreaterEqual(y, game[1] + game[3] * overlay.FOLD_TOP)
            self.assertLess(y + h, game[1] + game[3] * 0.984)
        self.assertEqual(overlay.fold_lines((0, 0, 1920, 1080), 1.25), 1)
        self.assertEqual(overlay.fold_lines((0, 0, 7680, 4320), 1.0), overlay.FOLD_MAX)

    def test_windows_are_the_authors_share_of_the_game_on_every_screen(self):
        """Размер окон — доля окна игры: точка страницы — 1/1360 высоты окна игры (как у автора: окно 2040 точек экрана
        при 150%), масштаб Windows не важен. У автора — его масштаб (окно 2041 при 150%: 1,5007 — отличие меньше 2%):
        страница без своего масштаба, на экране не меняется ничего. На 1920×1080, 2560×1440 и 3840×2160 при любом масштабе
        Windows список, ответ, дерево и карточка — та же доля высоты окна игры, что у автора, пока она не мельче границы
        читаемости; свёрнутый список — под кнопками дерева игры и над полосой опыта."""
        for game in (GAME, (1921, 45, 4074, 2041)):
            self.assertEqual(overlay.page_scale(game, SCALE), SCALE)              # у автора — как было
        share = {part: w * SCALE / GAME[3] for part, (w, _) in overlay.SIZE.items()}   # 810 / 2040 и т. д.
        for game, monitor in SCREENS:
            s = overlay.page_scale(game, monitor)
            h = game[3]
            self.assertEqual(s, overlay.page_scale(game, 1.0 if monitor != 1.0 else 2.0))   # масштаб Windows не важен
            self.assertGreaterEqual(s, h / overlay.GAME_PT)                       # не мельче доли автора
            if h / overlay.GAME_PT >= overlay.READ_MIN:
                for part, (w, _) in overlay.SIZE.items():
                    self.assertAlmostEqual(round(w * s) / h, share[part], delta=1.0 / h, msg=(game, monitor, part))
            lines = overlay.fold_lines(game, s)
            x, y, w, hh = overlay.list_box(game, s, overlay.FOLD_BASE + overlay.FOLD_LINE * lines)
            self.assertGreaterEqual(y, h * overlay.FOLD_TOP, (game, monitor))    # под кнопками дерева игры
            self.assertLess(y + hh, h * 0.984)                                     # над полосой опыта
        # 1920×1080 при любом масштабе Windows: ответ 381 точку экрана, список 429, две строки имён — как у автора
        small = (0, 0, 1920, 1080)
        for monitor in (1.0, 1.25, 1.5):
            s = overlay.page_scale(small, monitor)
            self.assertAlmostEqual(s, 1080 / 1360)
            self.assertEqual((overlay.answer_box(small, s, 300, None)[2], overlay.list_box(small, s, 100)[2],
                              overlay.fold_lines(small, s)), (381, 429, 2))
        # окно игры ниже 1080: текст не мельче, чем на 1920×1080 (граница читаемости), пока список входит под кнопки дерева
        self.assertAlmostEqual(overlay.page_scale((0, 0, 1600, 900), 1.0), 1080 / 1360)
        self.assertAlmostEqual(overlay.page_scale((0, 0, 1366, 768), 1.0),
                               768 * (1 - overlay.FOLD_TOP) / (overlay.LIST_BOTTOM + overlay.FOLD_BASE + overlay.FOLD_LINE))
        # граница читаемости не поднимает свёрнутый список на кнопки дерева игры и в маленьком окне игры
        for h in (400, 600, 768, 900):
            game = (0, 0, round(h * 16 / 9), h)
            s = overlay.page_scale(game, 1.0)
            x, y, w, hh = overlay.list_box(game, s, overlay.FOLD_BASE + overlay.FOLD_LINE)
            self.assertGreaterEqual(y, h * overlay.FOLD_TOP - 1, h)             # точка — на округлении

    def test_answer_stands_in_the_centre_at_the_height_of_the_item(self):
        """Ответ на копию: по ширине — по центру окна игры, где бы ни был предмет (у края панели игры и у курсора он
        ложился на её подсказку о предмете); по высоте — у курсора в момент копии, чуть выше него: глаза уже там."""
        gx, gy, gw, gh = GAME
        for cursor in ((gx + gw - 300, 900), (gx + 200, 900), (gx + gw // 2, 900)):      # инвентарь, тайник, середина
            x, y, w, h = overlay.answer_box(GAME, SCALE, 300, cursor)
            self.assertEqual((w, h, y), (720, 450, 900 - 60))                 # чуть выше курсора
            self.assertEqual(x + w // 2, gx + gw // 2)                        # по центру
        self.assertEqual(overlay.answer_box(GAME, SCALE, 300, (gx + 200, 1300))[1], 1300 - 60)   # предмет ниже — и ответ
        self.assertEqual(overlay.answer_box(GAME, SCALE, 300, None)[1], gy + gh // 2 - 60)      # курсора нет — у середины
        self.assertEqual(overlay.answer_box((0, 0, 1920, 1080), 1.0, 376, (300, 500)), (720, 460, 480, 376))

    def test_answer_never_covers_the_list_or_leaves_the_game(self):
        """По высоте ответ — у курсора, но не поверх списка шага и не за краем окна игры; выше места — обрезается снизу."""
        gx, gy, gw, gh = GAME
        list_top = overlay.list_box(GAME, SCALE, 300)[1]
        low = overlay.answer_box(GAME, SCALE, 400, (gx + gw - 300, gy + gh - 100), list_top)
        self.assertEqual(low[1] + low[3], list_top - 15)                      # над списком, с зазором
        high = overlay.answer_box(GAME, SCALE, 400, (gx + gw - 300, gy + 5), list_top)
        self.assertEqual(high[1], gy + 12)
        near = overlay.answer_box(GAME, SCALE, 400, (gx + gw - 300, 900), list_top)
        self.assertEqual(near[1], 900 - 60)                                   # чуть выше курсора
        huge = overlay.answer_box(GAME, SCALE, 3000, (gx + gw - 300, 900), list_top)
        self.assertEqual((huge[1], huge[1] + huge[3]), (gy + 12, list_top - 15))

    def test_tree_stands_at_the_top_centre_of_the_game(self):
        """Окно дерева — сверху по центру окна игры: под ним дерево игры, список и ответ оно не задевает."""
        x, y, w, h = overlay.tree_box(GAME, SCALE, 260)
        self.assertEqual((w, h, y), (1050, 390, GAME[1] + 105))
        self.assertEqual(x + w // 2, GAME[0] + GAME[2] // 2)
        self.assertLess(y + h, overlay.list_box(GAME, SCALE, 400)[1])
        self.assertEqual(overlay.tree_box((0, 0, 1280, 300), 1.0, 600)[3], 300 - 70 - 8)   # ниже окна игры не уходит

    def test_card_stands_at_the_top_centre_of_the_game(self):
        """Карточка путевого камня — сверху по центру окна игры, там же, где окно дерева; шириной с окно камня в программе
        (900 точек страницы); выше доступной высоты — по ней (карточка прокручивается внутри), шире окна игры — не бывает."""
        x, y, w, h = overlay.way_box(GAME, SCALE, 600)
        self.assertEqual((w, h, y), (1350, 900, GAME[1] + 105))
        self.assertEqual(x + w // 2, GAME[0] + GAME[2] // 2)
        self.assertEqual(y, overlay.tree_box(GAME, SCALE, 600)[1])               # на той же высоте, что окно дерева
        tall = overlay.way_box(GAME, SCALE, 5000)
        self.assertEqual(tall[1] + tall[3], GAME[1] + GAME[3] - 12)               # до нижнего края игры, с отступом
        # малый экран: 1920×1080 при 100% — карточка 900 по ширине и не выше окна игры
        small = overlay.way_box((0, 0, 1920, 1080), 1.0, 1400)
        self.assertEqual(small, (510, 70, 900, 1002))
        self.assertEqual(overlay.way_box((0, 0, 800, 600), 1.0, 300)[2], 784)   # узкое окно игры — карточка уже
        # список шага внизу: карточка не опускается ниже его верха (с зазором), как ответ на копию
        lst = overlay.list_box(GAME, SCALE, 120)
        cut = overlay.way_box(GAME, SCALE, 5000, lst[1])
        self.assertEqual(cut[1] + cut[3], lst[1] - 15)

    def test_xp_counter_stands_right_of_the_list_column(self):
        """Счётчик опыта — справа от столбца списка, низом вровень с ним, между блоками флаконов и умений игры — на всех
        экранах игроков. Окно игры уже 16:9 и места до блока умений нет — у правого края окна игры."""
        lst = overlay.list_box(GAME, SCALE, 100)
        x, y, w, h = overlay.xp_box(GAME, SCALE, 40)
        self.assertEqual((x, y + h, w, h), (lst[0] + lst[2] + round(overlay.XP_GAP * SCALE), lst[1] + lst[3],
                                             round(overlay.XP_W * SCALE), 60))
        for game, monitor in SCREENS + [(GAME, SCALE)]:
            s = overlay.page_scale(game, monitor)
            x, y, w, h = overlay.xp_box(game, s, 40)
            lx, ly, lw, lh = overlay.list_box(game, s, 100)
            self.assertGreater(x, lx + lw)
            self.assertEqual(y + h, ly + lh)
            self.assertLessEqual(x + w, game[0] + game[2] - round(overlay.HUD_SIDE * game[3]))
        # окно игры 4:3: до блока умений места нет — справа от столбца, в окне игры; совсем узкое — у его правого края
        narrow = (0, 0, 1440, 1080)
        s = overlay.page_scale(narrow, 1.0)
        x, y, w, h = overlay.xp_box(narrow, s, 40)
        lx, ly, lw, lh = overlay.list_box(narrow, s, 100)
        self.assertEqual(x, lx + lw + round(overlay.XP_GAP * s))
        thin = (0, 0, 640, 1080)                                              # самое узкое окно игры (MIN_GAME)
        x, y, w, h = overlay.xp_box(thin, s, 40)
        self.assertEqual(x + w, thin[2] - round(overlay.EDGE * s))

    def test_lead_line_goes_from_the_item_to_the_nearest_top_corner(self):
        """Линия к ответу: от точки, где был курсор при копии, в ближайший верхний угол рамки ответа (тайник слева —
        левый, инвентарь справа — правый); окно линии — вокруг неё с запасом на толщину и сглаженный край. Курсор был
        под самим ответом — линии нет."""
        gx, gy, gw, gh = GAME
        box = overlay.answer_box(GAME, SCALE, 300, (gx + 200, 900))
        rect, a, b = overlay.lead_line(box, (gx + 200, 900), 3)
        self.assertEqual((a[0] + rect[0], a[1] + rect[1]), (gx + 200.5, 900.5))          # середина точки под курсором
        self.assertEqual((b[0] + rect[0], b[1] + rect[1]), (box[0] + 1.5, box[1] + 1.5))  # угол рамки толщиной 3
        for x, y in (a, b):
            self.assertTrue(2.5 <= x <= rect[2] - 2.5 and 2.5 <= y <= rect[3] - 2.5)       # запас: половина толщины + 1
        box = overlay.answer_box(GAME, SCALE, 300, (gx + gw - 200, 900))
        rect, a, b = overlay.lead_line(box, (gx + gw - 200, 900), 3)
        self.assertEqual((b[0] + rect[0], b[1] + rect[1]), (box[0] + box[2] - 1.5, box[1] + 1.5))
        self.assertIsNone(overlay.lead_line(box, (gx + gw // 2, 900), 3))                # курсор был под ответом
        self.assertIsNone(overlay.lead_line(box, None, 3))
        self.assertIsNone(overlay.lead_line(None, (1, 1), 3))

    def test_line_pixels_are_the_line_only(self):
        """Картинка окна линии: на линии — её цвет полной плотности (краска умножена на плотность, BGRA), за краем и за
        скруглённым концом — пусто."""
        px = overlay.line_pixels((40, 13), (2.5, 6.5), (37.5, 6.5), 3, (10, 200, 30), 242)
        self.assertEqual(len(px), 40 * 13 * 4)

        def at(x, y):
            return tuple(px[(y * 40 + x) * 4:(y * 40 + x) * 4 + 4])
        self.assertEqual(at(20, 6), (30 * 242 // 255, 200 * 242 // 255, 10 * 242 // 255, 242))
        self.assertEqual((at(20, 5)[3], at(20, 7)[3]), (242, 242))                      # толщина — 3 точки
        self.assertEqual((at(20, 4)[3], at(20, 8)[3], at(20, 0)[3]), (0, 0, 0))         # за краем — пусто
        self.assertEqual((at(38, 6)[3], at(39, 6)[3]), (242, 0))                        # скруглённый конец
        diag = overlay.line_pixels((30, 30), (2.5, 2.5), (27.5, 27.5), 3, (255, 255, 255), 255)
        self.assertEqual(tuple(diag[(15 * 30 + 15) * 4:(15 * 30 + 15) * 4 + 4]), (255, 255, 255, 255))
        self.assertEqual(diag[(2 * 30 + 27) * 4 + 3], 0)                                # вдали от линии — пусто

    def test_inside(self):
        self.assertTrue(overlay.inside((10, 10, 100, 50), (10, 10)))
        self.assertFalse(overlay.inside((10, 10, 100, 50), (110, 30)))
        self.assertTrue(overlay.inside((10, 10, 100, 50), (112, 30), pad=6))
        self.assertFalse(overlay.inside(None, (1, 1)) or overlay.inside((0, 0, 5, 5), None))

    def test_page_tells_only_sane_sizes(self):
        """Страница говорит высоту содержимого и свой масштаб; мусор не принимается. Кроме box, странице ничего не видно."""
        b = overlay.Bridge()
        self.assertEqual(b._size('list'), (0, None))
        b.box('list', 254, 1.5)
        b.box('answer', 310.4)
        b.box('list', -5, 1.5)
        b.box('list', 'много', 1.5)
        b.box('other', 100, 1.5)
        b.box('answer', 120, 99)
        self.assertEqual((b._size('list'), b._size('answer')), ((254, 1.5), (120, None)))
        # масштаб страницы задаёт программа: точка страницы бывает и мельче точки экрана (1920×1080: 0,794)
        b.box('tree', 90, 1080 / 1360)
        self.assertEqual(b._size('tree'), (90, 1080 / 1360))
        for junk in (0.2, True, '1.5', 9):
            b.box('tree', 90, junk)
            self.assertEqual(b._size('tree'), (90, None))
        # список говорит, сколько строк имён он считает разрешёнными в свёрнутом виде: только 1 или 2
        self.assertIsNone(b._room('list'))
        b.box('list', 100, 1.5, None, 2)
        self.assertEqual(b._room('list'), 2)
        b.box('list', 100, 1.5, None, 1.0)
        self.assertEqual(b._room('list'), 1)
        for junk in (0, 3, True, '2', 1.5, None):
            b.box('list', 100, 1.5, None, junk)
            self.assertIsNone(b._room('list'))
        b.box('list', 254, 1.5)
        # карточка камня просит клавиатуру номером просьбы; не число — просьбы нет
        self.assertEqual(b._keys('way'), 0)
        b.box('way', 300, 1.5, None, None, 3)
        self.assertEqual(b._keys('way'), 3)
        for junk in (True, -1, '2', 1.5, None):
            b.box('way', 300, 1.5, None, None, junk)
            self.assertEqual(b._keys('way'), 0)
        # места кнопок: только четвёрки разумных чисел
        b.box('answer', 120, 1.5, [[300, 20, 100, 30], [1, 2, 3], 'x', [5, 6, -7, 8], [True, 1, 2, 3], [10.5, 60, 40, 20]])
        self.assertEqual(b._places('answer'), ((300.0, 20.0, 100.0, 30.0), (10.5, 60.0, 40.0, 20.0)))
        self.assertEqual(b._places('list'), ())
        # ответ говорит цвет своей рамки — им рисуется линия к предмету; не цвет — нет и линии
        b.box('answer', 120, 1.5, None, None, 0, 'rgb(152, 160, 170)')
        self.assertEqual(b._edge('answer'), (152, 160, 170))
        b.box('answer', 120, 1.5, None, None, 0, 'rgba(92, 189, 136, 0.5)')
        self.assertEqual(b._edge('answer'), (92, 189, 136))
        # свой цвет линии (--lead: у «ПРОДАТЬ» рамка тёмная, как игра) страница пишет как в стилях
        self.assertEqual((overlay.colour(' #98a0aa'), overlay.colour('#fff')), ((152, 160, 170), (255, 255, 255)))
        for junk in ('red', 'rgb(300, 0, 0)', 'rgb(1, 2)', 5, None, '', '#12345', '#ggg'):
            b.box('answer', 120, 1.5, None, None, 0, junk)
            self.assertIsNone(b._edge('answer'))
        # ответ и карточка камня называют копию, которую рисуют (её время, как в состоянии программы); не время — не назвали
        self.assertIsNone(b._at('answer'))
        b.box('answer', 120, 1.5, None, None, 0, None, 1764876543.25)
        self.assertEqual(b._at('answer'), 1764876543.25)
        for junk in (True, -1, 0, '1764876543', float('nan'), float('inf'), None):
            b.box('answer', 120, 1.5, None, None, 0, None, junk)
            self.assertIsNone(b._at('answer'))
        self.assertEqual([n for n in dir(b) if not n.startswith('_')], ['box'])


class WaitPicturesTest(unittest.TestCase):
    def test_wait_window_is_the_answer_head_with_a_turning_sign(self):
        """Окно «СЧИТАЮ» — шапка окна ответа в ожидании: плотная карточка цветом фона окна, рамка цветом приглушённого
        слова, знак загрузки — кадры отличаются только квадратом знака (он вращается); слово — маской, которую рисует
        Windows. Подсветка нажатой кнопки — прямоугольник цвета выделения, полупрозрачный."""
        frames = overlay.wait_pixels((720, 87), 1.5, (3, 2, bytes([255, 0, 255, 0, 255, 0])))
        self.assertEqual((len(frames), {len(f) for f in frames}), (overlay.WAIT_FRAMES, {720 * 87 * 4}))
        a = overlay.ALPHA
        pm = lambda c: c * a // 255                                     # noqa: E731
        self.assertEqual(set(frames[0][3::4]), {a})
        self.assertEqual(tuple(frames[0][0:4]), (pm(170), pm(160), pm(152), a))          # угол — рамка
        mid = (40 * 720 + 360) * 4
        self.assertEqual(tuple(frames[0][mid:mid + 4]), (pm(34), pm(29), pm(26), a))     # середина — фон
        ring = round(20 * 1.5)
        left, top = round(2 * 1.5) + round(14 * 1.5), (87 - ring) // 2
        diff = [i // 4 for i in range(0, len(frames[0]), 4) if frames[0][i:i + 4] != frames[3][i:i + 4]]
        self.assertTrue(diff)
        self.assertTrue(all(left <= p % 720 < left + ring and top <= p // 720 < top + ring for p in diff))
        word = (left + ring + 15, (87 - 2) // 2)                                          # первая точка слова
        i = (word[1] * 720 + word[0]) * 4
        self.assertEqual(tuple(frames[0][i:i + 4]), (pm(170), pm(160), pm(152), a))
        shade = overlay.shade_pixels((4, 3))
        k = round(255 * overlay.PRESS_SHADE)
        self.assertEqual(shade[:4], bytes((255 * k // 255, 178 * k // 255, 127 * k // 255, k)))
        self.assertEqual(len(shade), 48)

    def test_page_tells_its_f2_button_and_wait_word(self):
        """Ответ говорит кнопку клавиши F2 (точки страницы) и слово «СЧИТАЮ» на своём языке; негодное — как не сказано;
        у моста по-прежнему одна открытая функция — box."""
        b = overlay.Bridge()
        b.box('answer', 300, 1.5, [[1, 2, 3, 4]], None, 0, None, 10.0, [300, 200, 160, 40], '  BERECHNE ')
        self.assertEqual((b._press('answer'), b._label('answer')), ((300.0, 200.0, 160.0, 40.0), 'BERECHNE'))
        for junk in ([1, 2, 3], 'x', [True, 1, 2, 3], [-1, 0, 1, 1]):
            b.box('answer', 300, 1.5, None, None, 0, None, 10.0, junk, 5)
            self.assertEqual((b._press('answer'), b._label('answer')), (None, None))
        self.assertEqual([n for n in dir(b) if not n.startswith('_')], ['box'])


class FakeWin:
    """Вместо Windows: что впереди, где окно игры и курсор, зажата ли клавиша, что лежит поверх игры — задаёт проверка;
    что сделано с окнами — в calls."""

    def __init__(self):
        self.fg, self.rects, self.mouse, self.keys, self.dressed_set, self.calls = None, {}, (0, 0), set(), set(), []
        self.front_calls, self.fades = [], []
        self.cover = None           # чужое окно, которое лежит поверх окна игры
        self.monitor = SCALE        # масштаб Windows на мониторе игры
        self.zoom_fails = 0         # столько раз подряд масштаб страницы не задаётся (окно закрывают)
        self.folded = set()         # свёрнутые окна
        self.refuse = False         # Windows не пускает окно вперёд
        self.lag = False            # Windows выводит окно вперёд не сразу (как с окном чужого потока)

    def foreground(self):
        return self.fg

    def exists(self, hwnd):
        return hwnd in self.rects or hwnd in (11, 12, 13, 14, 15, 97, 98, 99)

    def alive(self, hwnd):
        return self.exists(hwnd) and hwnd not in self.folded

    def client(self, hwnd):
        return self.rects.get(hwnd)

    def under(self, point):
        if self.cover is not None:
            return self.cover
        return next((h for h, r in self.rects.items() if overlay.inside(r, point)), None)

    def scale(self, hwnd):
        return self.monitor

    def cursor(self):
        return self.mouse

    def key_down(self, vk):
        return vk in self.keys

    def dressed(self, hwnd):
        return hwnd in self.dressed_set

    def dress(self, hwnd, size):
        self.dressed_set.add(hwnd)
        self.calls.append(('dress', hwnd, size))

    def fix_page(self, window, size, bottom):
        self.calls.append(('fix', window.native.Handle.ToInt32(), size, bottom))

    def zoom(self, window, factor):
        if self.zoom_fails:
            self.zoom_fails -= 1
            raise OSError('окно закрывают')
        self.calls.append(('zoom', window.native.Handle.ToInt32(), round(factor, 4)))

    def fade(self, hwnd, alpha):
        self.fades.append((hwnd, alpha))

    def place(self, hwnd, box):
        self.calls.append(('place', hwnd, box))

    def park(self, hwnd):
        self.calls.append(('park', hwnd))

    def to_front(self, hwnd):
        self.front_calls.append(hwnd)
        if self.refuse or self.lag:
            return False            # lag: Windows выведет окно позже — проверка это делает сама (win.fg = …)
        self.fg = hwnd
        return True

    def focus_page(self, window):
        self.calls.append(('focus', window.native.Handle.ToInt32()))


class FakeGlass:
    def __init__(self, hwnd=99):
        self.hwnd, self.box, self.spots = hwnd, None, None

    def cover(self, box, spots=None):
        self.box, self.spots = box, spots

    def hide(self):
        self.box = self.spots = None


class FakeLeader:
    """Вместо окна линии к ответу: что нарисовано и спрятано — в calls (то же самое второй раз не рисуется)."""

    def __init__(self, hwnd=96):
        self.hwnd, self.shown, self.calls = hwnd, None, []

    def draw(self, rect, a, b, width, rgb, alpha, below):
        key = (rect, a, b, width, rgb, alpha, below)
        if key != self.shown:
            self.shown = key
            self.calls.append(('draw',) + key)

    def hide(self):
        if self.shown is not None:
            self.shown = None
            self.calls.append(('hide',))


class FakeNative:
    """Вместо своего окна программы (окно «СЧИТАЮ», подсветка нажатой кнопки): что показано и убрано — в calls; слово
    «рисует» маской 3×2."""

    def __init__(self, hwnd):
        self.hwnd, self.shown, self.calls, self.sizes = hwnd, None, [], {}

    def ready(self, key, frames, size):
        self.sizes[key] = (size, len(frames))
        return True

    def show(self, key, xy, period=None, top=False):
        size, n = self.sizes[key]
        self.shown = tuple(xy) + tuple(size)
        self.calls.append(('show', self.shown, n))
        return True

    def play(self, box, frames, period):
        self.shown = box
        self.calls.append(('play', box, len(frames), round(period, 3)))

    def put(self, box, bits):
        self.shown = box
        self.calls.append(('put', box, len(bits)))

    def hide(self):
        if self.shown is not None:
            self.shown = None
            self.calls.append(('hide',))

    def word_mask(self, text, px):
        return 3, 2, bytes([255, 0, 255, 0, 255, 0])


class FakeWindow:
    """Вместо окна pywebview: окно создано и показано; что позвали у страницы — в js."""

    def __init__(self, hwnd):
        self.js = []
        self.room = []          # отдельно — сколько строк имён свёрнутого списка сказано странице (ovRoom)
        self.events = type('E', (), {'shown': threading.Event()})()
        self.events.shown.set()
        handle = type('H', (), {'ToInt32': lambda s: hwnd})()
        self.native = type('N', (), {'Handle': handle})()

    def run_js(self, script):
        (self.room if script.startswith('window.ovRoom') else self.js).append(script)


class App:
    def __init__(self):
        self.overlay = {'can': True, 'on': True}
        self.copy_cursor = None


ARM = 'window.ovArm && ovArm(%d)'


class OverlayTest(unittest.TestCase):
    def make(self, front=True):
        self.win, self.glass, self.app, self.game_front, self.now = FakeWin(), FakeGlass(), App(), [front], [0.0]
        self.taps, self.cardglass, self.leader = FakeGlass(98), FakeGlass(97), FakeLeader()
        self.waiter, self.presser = FakeNative(95), FakeNative(94)
        self.win.rects[7] = GAME
        self.win.fg = 7 if front else 5
        o = overlay.Overlay(self.app, lambda: self.game_front[0], find_game=lambda: 7, win=self.win, glass=self.glass,
                            taps=self.taps, card=self.cardglass, clock=lambda: self.now[0], leader=self.leader,
                            waiter=self.waiter, presser=self.presser)
        self.lst, self.ans, self.tre, self.card = FakeWindow(11), FakeWindow(12), FakeWindow(13), FakeWindow(14)
        o.add('list', self.lst)
        o.add('answer', self.ans)
        o.add('tree', self.tre)
        o.add('way', self.card)
        return o

    def test_line_leads_from_the_item_to_the_answer(self):
        """Линия от места копии в ближайший верхний угол ответа — цветом его рамки (говорит страница), толщиной с неё,
        прямо под окном ответа. То же — не рисуется снова; цвет сменился — заново; новая копия у инвентаря — к правому
        углу; курсор был под самим ответом, цвета нет, ответ закрылся, окна выключили — линии нет."""
        o = self.make()
        o.api.box('list', 200, 1.5)
        gx, gy, gw, gh = GAME
        grey = 'rgb(152, 160, 170)'
        self.app.copy_cursor = (1.0, (gx + 200, 900))                        # предмет в тайнике слева
        o.api.box('answer', 300, 1.5, None, None, 0, grey)
        o.step()
        ans = o.panes['answer'].box
        rect, a, b = overlay.lead_line(ans, (gx + 200, 900), 3)
        self.assertEqual(self.leader.calls, [('draw', rect, a, b, 3, (152, 160, 170), overlay.ALPHA, 12)])
        self.assertEqual((b[0] + rect[0], b[1] + rect[1]), (ans[0] + 1.5, ans[1] + 1.5))   # левый верхний угол рамки
        o.step()
        self.assertEqual(len(self.leader.calls), 1)                          # ничего не изменилось — не рисуется
        o.api.box('answer', 300, 1.5, None, None, 0, 'rgb(92, 189, 136)')    # ответ сменился — рамка зелёная
        o.step()
        self.assertEqual(self.leader.calls[-1][5], (92, 189, 136))
        self.app.copy_cursor = (2.0, (gx + gw - 200, 1000))                  # новая копия — в инвентаре справа
        o.step()
        ans = o.panes['answer'].box
        rect, a, b = self.leader.calls[-1][1:4]
        self.assertEqual((a[0] + rect[0], a[1] + rect[1]), (gx + gw - 199.5, 1000.5))
        self.assertEqual((b[0] + rect[0], b[1] + rect[1]), (ans[0] + ans[2] - 1.5, ans[1] + 1.5))   # правый верхний
        self.app.copy_cursor = (3.0, (gx + gw // 2, 1000))                   # предмет под самим ответом — линии нет
        o.step()
        self.assertEqual(self.leader.calls[-1], ('hide',))
        self.app.copy_cursor = (4.0, (gx + 200, 900))
        o.step()
        self.assertEqual(self.leader.calls[-1][0], 'draw')
        o.api.box('answer', 300, 1.5)                                        # страница не сказала цвет — линии нет
        o.step()
        self.assertEqual(self.leader.calls[-1], ('hide',))
        o.api.box('answer', 300, 1.5, None, None, 0, grey)
        o.step()
        o.api.box('answer', 0, 1.5)                                          # окно сравнения закрылось — и линия
        o.step()
        self.assertEqual(self.leader.calls[-1], ('hide',))
        o.api.box('answer', 300, 1.5, None, None, 0, grey)
        o.step()
        self.assertEqual(self.leader.calls[-1][0], 'draw')
        self.app.overlay['on'] = False                                       # окна поверх игры выключили
        o.step()
        self.assertEqual(self.leader.calls[-1], ('hide',))

    def later(self, o, seconds=1.0):
        """Прошло время (проверка «видно ли окно игры» идёт не на каждом проходе) — и ещё один проход."""
        self.now[0] += seconds
        return o.step()

    def places(self, hwnd):
        return [c for c in self.win.calls if c[0] == 'place' and c[1] == hwnd]

    def test_windows_follow_the_game_and_the_page_height(self):
        """Окна получают свои свойства один раз; список встаёт внизу по центру окна игры, когда странице есть что
        показать. Страница внутри окна закрепляется один раз — постоянного размера, за нижний край: высота
        сменилась — окно растёт вверх, низ на месте."""
        o = self.make()
        self.assertEqual(o.step(), 0.03)
        self.assertEqual([c for c in self.win.calls if c[0] == 'dress'],
                         [('dress', 11, (810, 1350)), ('dress', 12, (720, 1650)), ('dress', 13, (1050, 1050)),
                          ('dress', 14, (1350, 2100))])
        self.assertEqual(self.places(11), [])                                 # страница ещё не сказала высоту
        o.api.box('list', 200, 1.5)
        o.step()
        box = overlay.list_box(GAME, SCALE, 200)
        self.assertEqual(self.win.calls[-2:], [('fix', 11, (810, 1350), True), ('place', 11, box)])
        self.assertEqual((o.panes['list'].box, o.panes['list'].dy), (box, 1050))
        o.step()
        self.assertEqual(len(self.places(11)), 1)                             # ничего не изменилось — окно не трогают
        o.api.box('list', 229, 1.5)                                           # строка пришла: список вырос вверх
        o.step()
        taller = self.places(11)[-1][2]
        self.assertEqual((taller[3], taller[1] + taller[3], o.panes['list'].dy), (344, box[1] + box[3], 1350 - 344))
        self.assertEqual(len([c for c in self.win.calls if c[0] == 'fix']), 1)   # страница закреплена один раз
        # игрок выключил окна кнопкой «поверх игры»
        self.app.overlay['on'] = False
        self.assertEqual(o.step(), 0.25)
        self.assertEqual((self.win.calls[-1], o.panes['list'].box), (('park', 11), None))
        self.app.overlay['on'] = True
        o.step()
        self.assertEqual(self.places(11)[-1], ('place', 11, taller))
        # показывать нечего (плана нет): окно убрано, хотя игра на месте
        o.api.box('list', 0, 1.5)
        o.step()
        self.assertEqual((self.win.calls[-1], o.panes['list'].box), (('park', 11), None))

    def test_xp_counter_is_its_own_window_and_the_list_stays_in_place(self):
        """Счётчик опыта — своё окно справа от списка: встаёт, когда его страница сказала высоту, страница прижата к низу
        (под клавишей растёт вверх); список стоит там же, где без счётчика. Без клавиши счётчик прозрачен, как список, с
        клавишей — плотный, и его странице сказано, что клавиша зажата (она раскрывает подробности); мышь он не ловит."""
        o = self.make()
        o.add('xp', FakeWindow(15))
        o.api.box('list', 200, 1.5)
        o.api.box('xp', 40, 1.5)
        o.step()
        box = overlay.xp_box(GAME, SCALE, 40)
        self.assertEqual((o.panes['list'].box, o.panes['xp'].box), (overlay.list_box(GAME, SCALE, 200), box))
        self.assertIn(('fix', 15, (box[2], round(overlay.XP_TALL * SCALE)), True), self.win.calls)
        self.assertIn((15, overlay.ALPHA_IDLE), self.win.fades)
        self.win.keys = {overlay.VK_MENU}
        self.win.mouse = (box[0] + 5, box[1] + 5)                             # курсор над счётчиком — стекла нет
        o.step()
        self.assertEqual((o.panes['xp'].level, self.win.fades[-1], o.armed), (1, (15, overlay.ALPHA), None))
        self.assertEqual(o.panes['xp'].window.js[-1], ARM % 1)
        o.api.box('xp', 110, 1.5)                                             # подробности под клавишей — окно выше
        o.step()
        taller = o.panes['xp'].box
        self.assertEqual((taller[1] + taller[3], taller[3]), (box[1] + box[3], 165))
        # героя ещё нет в зоне — счётчика нет, список на месте
        o.api.box('xp', 0, 1.5)
        o.step()
        self.assertEqual((o.panes['xp'].box, o.panes['list'].box), (None, overlay.list_box(GAME, SCALE, 200)))

    def test_list_is_as_clear_as_the_player_chose_and_the_answer_stays_above_it(self):
        """Прозрачность списка без клавиши — настройка игрока (0, 15, 30, 50%; без неё — 30%); с зажатой клавишей список
        плотный. Список раскрылся по клавише и встал поверх всех окон — ответ на копию остаётся над ним."""
        self.assertEqual([overlay.idle_alpha(c) for c in (None, 30, 0, 15, 50, 'x', True, 500)],
                         [178, 178, overlay.ALPHA, 217, 128, 178, 178, 178])
        o = self.make()
        o.api.box('list', 100, 1.5)
        o.step()
        self.assertIn((11, 178), self.win.fades)
        self.app.overlay['clear'] = 50
        o.step()
        self.assertEqual(self.win.fades[-1], (11, 128))
        self.win.keys = {overlay.VK_MENU}                                     # клавиша зажата — список плотный
        o.step()
        self.assertEqual(self.win.fades[-1], (11, overlay.ALPHA))
        self.win.keys = set()
        o.step()
        # ответ на копию показан; список раскрылся (страница сказала новую высоту) — ответ снова ставится поверх
        gx, gy, gw, gh = GAME
        self.app.copy_cursor = (100.0, (gx + gw - 300, 900))
        o.api.box('answer', 300, 1.5)
        o.step()
        ans = o.panes['answer'].box
        self.assertEqual(self.places(12), [('place', 12, ans)])
        o.step()
        self.assertEqual(len(self.places(12)), 1)                             # ничего не менялось — окна не трогают
        o.api.box('list', 420, 1.5)
        o.step()
        self.assertEqual(self.win.calls[-2:], [('place', 11, o.panes['list'].box), ('place', 12, ans)])
        self.assertEqual(o.panes['answer'].box, ans)                          # сам ответ с места не сдвинулся

    def test_page_is_told_how_many_name_lines_the_folded_list_may_take(self):
        """Сколько строк имён входит в свёрнутый список под кнопками дерева игры, странице говорит программа — по высоте
        окна игры. Страница отвечает, что знает; не ответила (ещё грузилась, перезагрузилась) — программа говорит ещё
        раз, но не чаще раза в секунду. Окно игры сменило размер — говорит заново."""
        room = 'window.ovRoom && ovRoom(%d)'
        o = self.make()
        o.api.box('list', 74, 1.5)
        o.step()
        self.assertEqual(self.lst.room, [room % 2])                           # окно игрока: входят две строки
        o.step()
        self.assertEqual(len(self.lst.room), 1)                               # ждём ответа страницы
        self.later(o, 1.5)
        self.assertEqual(self.lst.room, [room % 2, room % 2])                 # не ответила — ещё раз
        o.api.box('list', 100, 1.5, None, 2)                                  # страница знает: две
        self.later(o, 5)
        self.assertEqual(len(self.lst.room), 2)
        self.win.rects[7] = (0, 0, 1920, 1080)                                # окно игры стало маленьким — одна строка
        self.later(o)
        self.assertEqual(self.lst.room[-1], room % 1)
        self.assertEqual((self.ans.room, self.tre.room), ([], []))            # другим окнам это не говорят

    def test_pages_take_the_scale_of_the_game_window(self):
        """У автора (4034×2040 при 150%) масштаб страниц не задаётся вовсе. Окно игры 1920×1080 при 150%: каждой странице
        задан масштаб page_scale / 1,5 — как только окно игры найдено, ещё до входа героя в игру (окна встанут сразу
        своим размером); окна поверх игры выключены — окно игры не меряется. Окна встают по масштабу, который говорит страница (devicePixelRatio), пока не сказала — по
        заданному. Тот же размер окна игры — масштаб снова не задаётся; другой — задаётся заново. Не вышло задать (окно
        закрывают) — ещё раз через секунду."""
        o = self.make()
        playing = [False]
        o.playing = lambda: playing[0]
        o.step()
        zooms = lambda: [c for c in self.win.calls if c[0] == 'zoom']       # noqa: E731
        self.assertEqual(zooms(), [])                                         # у автора — без своего масштаба
        small = (0, 0, 1920, 1080)
        self.win.rects[7] = small
        self.app.overlay['on'] = False                                        # окна поверх игры выключены
        o.step()
        self.assertEqual(zooms(), [])
        self.app.overlay['on'] = True
        o.step()                                                              # герой ещё не в игре: окон нет…
        want = overlay.page_scale(small, SCALE)
        self.assertEqual(sorted(zooms()), [('zoom', h, round(want / SCALE, 4)) for h in (11, 12, 13, 14)])   # …масштаб есть
        self.assertIsNone(o.panes['list'].box)
        # и страница убранного окна — своего размера: раскладывается в свою ширину ещё до показа
        fixes = lambda h: [c for c in self.win.calls if c[0] == 'fix' and c[1] == h]       # noqa: E731
        page = (round(overlay.LIST_W * want), round(overlay.LIST_TALL * want))
        self.assertEqual((fixes(11), fixes(12)), ([('fix', 11, page, True)],
                                                  [('fix', 12, (round(overlay.ANSWER_W * want), round(overlay.ANSWER_TALL * want)), False)]))
        playing[0] = True
        o.api.box('list', 100)                                                # страница ещё не сказала свой масштаб
        o.step()
        self.assertEqual(o.panes['list'].box, overlay.list_box(small, want, 100))
        self.assertEqual(fixes(11), [('fix', 11, page, True)])                # показ — без второго закрепления страницы
        o.api.box('list', 100, want)                                          # сказала — тот же
        self.later(o)
        self.assertEqual((len(zooms()), o.panes['list'].box), (4, overlay.list_box(small, want, 100)))
        o.api.box('list', 100, 1.0)                                           # говорит другой — окно по её слову
        o.step()
        self.assertEqual(o.panes['list'].box, overlay.list_box(small, 1.0, 100))
        wide = (0, 0, 2560, 1440)                                             # окно игры сменило размер
        self.win.rects[7] = wide
        self.win.zoom_fails = 1                                               # окно списка не взяло масштаб с первого раза
        o.step()
        again = round(overlay.page_scale(wide, SCALE) / SCALE, 4)
        self.assertEqual(sorted(zooms()[4:]), [('zoom', h, again) for h in (12, 13, 14)])
        o.step()
        self.assertEqual(len(zooms()), 7)                                     # повтор — не на каждом проходе…
        self.later(o, 1.1)
        self.assertEqual(zooms()[7:], [('zoom', 11, again)])                  # …а через секунду

    def test_folded_list_waits_until_the_page_knows_its_name_lines(self):
        """Страница списка только загрузилась (запуск программы, смена языка) и рисует свёрнутый список одной строкой
        имён, пока программа не скажет, сколько их можно. Раньше он стоял так до секунды и потом вырастал (у автора
        112 → 152 точки). Теперь программа говорит сразу, как страница ответила, а списка нет, пока страница не знает
        своё число строк: он встаёт сразу своей высоты. Страница не узнала за ROOM_WAIT — список встаёт, каким она его
        нарисовала."""
        room = 'window.ovRoom && ovRoom(%d)'
        o = self.make()
        o.api.box('list', 76, 1.5, None, 1)                                   # страница загрузилась: одна строка
        o.step()
        self.assertEqual((self.lst.room, o.panes['list'].box), ([room % 2], None))   # сказано сразу, списка ещё нет
        o.api.box('list', 102, 1.5, None, 2)                                  # узнала: две строки
        o.step()
        self.assertEqual((o.panes['list'].box, len(self.places(11))), (overlay.list_box(GAME, SCALE, 102), 1))
        o.api.box('list', 76, 1.5, None, 1)                                   # перезагрузилась (смена языка)
        o.step()
        self.assertEqual((self.lst.room, o.panes['list'].box), ([room % 2] * 2, None))   # сказано снова сразу
        o.api.box('list', 102, 1.5, None, 2)
        o.step()
        self.assertEqual(o.panes['list'].box, overlay.list_box(GAME, SCALE, 102))
        o.api.box('list', 76, 1.5, None, 1)                                   # не узнаёт: списка нет не дольше ROOM_WAIT
        o.step()
        self.assertIsNone(o.panes['list'].box)
        self.later(o, overlay.ROOM_WAIT / 2)
        self.assertIsNone(o.panes['list'].box)
        self.later(o, overlay.ROOM_WAIT / 2)
        self.assertEqual(o.panes['list'].box, overlay.list_box(GAME, SCALE, 76))

    def test_windows_stay_while_the_game_is_seen(self):
        """Окна держатся, пока окно игры видно под ними, — активно оно или нет: игра стоит в окне рядом с программой, и
        список при ней — часть игры. Свернули игру или закрыли её в этом месте другим окном — окна убраны."""
        o = self.make()
        o.api.box('list', 200, 1.5)
        o.step()
        box = o.panes['list'].box
        self.assertIsNotNone(box)
        # игрок ушёл в окно программы рядом: игра не активна, но видна — список на месте
        self.win.fg, self.game_front[0] = 5, False
        self.assertEqual(self.later(o), 0.03)
        self.assertEqual((o.panes['list'].box, len(self.places(11))), (box, 1))
        # поверх игры в этом месте легло чужое окно (у игры на весь экран — любое другое окно) — список убран
        self.win.cover = 5
        o.step()
        self.assertEqual(o.panes['list'].box, box)                            # проверка идёт не на каждом проходе
        self.later(o)
        self.assertEqual((self.win.calls[-1], o.panes['list'].box), (('park', 11), None))
        self.win.cover = None
        self.later(o)
        self.assertEqual((self.places(11)[-1], o.panes['list'].box), (('place', 11, box), box))
        # стекло самой программы над списком игру не «закрывает»
        self.win.cover = 99
        self.later(o)
        self.assertEqual(o.panes['list'].box, box)
        self.win.cover = None
        # игру свернули
        self.win.folded = {7}
        self.assertEqual(o.step(), 0.25)
        self.assertEqual((self.win.calls[-1], o.panes['list'].box), (('park', 11), None))
        self.win.folded = set()
        self.later(o)
        self.assertEqual(o.panes['list'].box, box)

    def test_windows_are_away_while_the_hero_is_out_of_the_game(self):
        """Экран входа, выбор персонажа: окно игры видно, но героя в игре нет (по логу) — окон поверх игры нет. Герой
        вошёл в игру — окна на месте."""
        o = self.make()
        playing = [True]
        o.playing = lambda: playing[0]
        o.api.box('list', 200, 1.5)
        o.api.box('tree', 260, 1.5)
        o.step()
        box = o.panes['list'].box
        self.assertIsNotNone(box)
        playing[0] = False                                                    # вышли на экран выбора персонажа
        self.assertEqual(o.step(), 0.25)
        self.assertEqual((o.panes['list'].box, o.panes['tree'].box, self.glass.box, self.taps.box), (None, None, None, None))
        self.win.keys = {overlay.VK_MENU}                                     # клавиша там ничего не показывает
        o.step()
        self.assertEqual(o.panes['list'].box, None)
        self.win.keys = set()
        playing[0] = True                                                     # вошли героем
        o.step()
        self.assertEqual(o.panes['list'].box, box)

    def test_game_window_is_found_without_being_in_front(self):
        """Программу запустили при запущенной игре, а впереди — другое окно: окно игры находится само, список встаёт."""
        o = self.make(front=False)
        o.api.box('list', 200, 1.5)
        o.step()
        self.assertEqual((o.game, o.panes['list'].box), (7, overlay.list_box(GAME, SCALE, 200)))
        # игру закрыли — окна убраны; запустили снова (другое окно) — список при ней
        del self.win.rects[7]
        o.find_game = lambda: None
        self.assertEqual(self.later(o, 2), 0.25)
        self.assertEqual((o.game, o.panes['list'].box), (None, None))
        self.win.rects[8] = GAME
        o.find_game = lambda: 8
        self.later(o, 2)
        self.assertEqual((o.game, o.panes['list'].box), (8, overlay.list_box(GAME, SCALE, 200)))

    def test_answer_stands_in_the_centre_at_the_height_of_the_copy(self):
        """Ответ встаёт по центру окна игры, на высоте курсора в момент копии, и не ездит за курсором; вырос — верх на
        месте; список вырос — ответ стоит, где стоял; новая копия — новая высота."""
        o = self.make()
        o.api.box('list', 200, 1.5)
        o.step()
        gx, gy, gw, gh = GAME
        list_top = overlay.list_box(GAME, SCALE, 200)[1]
        self.app.copy_cursor = (100.0, (gx + gw - 300, 900))                  # предмет в инвентаре справа
        o.api.box('answer', 300, 1.5)
        self.win.mouse = (gx + 500, 500)                                      # курсор уже ушёл
        o.step()
        want = overlay.answer_box(GAME, SCALE, 300, (gx + gw - 300, 900), list_top)
        self.assertEqual((want[0] + want[2] // 2, want[1]), (gx + gw // 2, 900 - 60))
        self.assertEqual((o.panes['answer'].box, o.panes['answer'].dy), (want, 0))
        self.assertEqual(self.win.calls[-2:], [('fix', 12, (720, 1650), False), ('place', 12, want)])   # страница — за верх
        self.win.mouse = (gx + 900, 700)
        o.step()
        self.assertEqual(len(self.places(12)), 1)
        o.api.box('answer', 420, 1.5)                                         # ответ вырос (пришли строки) — верх на месте
        o.step()
        self.assertEqual(o.panes['answer'].box[:3], want[:3])
        # копия внизу: ответ — прямо над списком; список вырос (с зажатым Alt он раскрывается) — ответ стоит, где стоял
        self.app.copy_cursor = (150.0, (gx + gw - 300, gy + gh - 100))
        o.step()
        low = o.panes['answer'].box
        self.assertEqual(low[1] + low[3], list_top - 15)
        o.api.box('list', 600, 1.5)
        o.step()
        self.assertEqual(o.panes['answer'].box, low)
        o.api.box('list', 200, 1.5)
        o.step()
        self.app.copy_cursor = (200.0, (gx + 200, 1100))                      # новая копия — у тайника слева, ниже
        o.step()
        self.assertEqual(o.panes['answer'].box[:2], (want[0], 1100 - 60))    # по центру, на новой высоте
        o.api.box('answer', 0, 1.5)                                           # окно сравнения закрылось
        o.step()
        self.assertEqual((self.win.calls[-1], o.panes['answer'].box), (('park', 12), None))
        # копия без места (буфер-файл в проверках): ответ встаёт на высоте курсора, каким он был при появлении
        self.app.copy_cursor = None
        self.win.mouse = (gx + 2000, 800)
        o.api.box('answer', 300, 1.5)
        o.step()
        self.assertEqual(o.panes['answer'].box[:2], (want[0], 800 - 60))

    def test_answer_waits_for_the_page_to_draw_the_new_copy(self):
        """Новая копия предмета (задание 36): пока страница рисует прежнюю, ответа не видно — прежний ответ к новому
        предмету не переезжает, ни его высота, ни линия; первое слово страницы о новой копии (знак загрузки, линия серая)
        ставит ответ у курсора этой копии, ответ потом встаёт на то же место. Копия камня ответ не трогает; карточка
        камня ждёт свою копию так же. Камень скопирован сразу за предметом — ответ всё равно у курсора предмета.
        Страница без времени копии — как прежде."""
        o = self.make()
        o.api.box('list', 200, 1.5)
        gx, gy, gw, gh = GAME
        list_top = overlay.list_box(GAME, SCALE, 200)[1]
        grey, green = 'rgb(152, 160, 170)', 'rgb(92, 189, 136)'
        self.app.copied, self.app.copy_cursor = {'at': 10.0}, (10.0, (gx + 200, 900))
        o.api.box('answer', 300, 1.5, None, None, 0, green, 10.0)
        o.step()
        self.assertEqual(o.panes['answer'].box[1], 900 - 60)
        # новая копия: у программы она есть, страница ещё рисует прежнюю — ответа нет, линии тоже
        self.app.copied, self.app.copy_cursor = {'at': 20.0}, (20.0, (gx + gw - 300, 1100))
        o.step()
        self.assertEqual((o.panes['answer'].box, self.win.calls[-1], self.leader.calls[-1]), (None, ('park', 12), ('hide',)))
        o.api.box('answer', 420, 1.5, None, None, 0, green, 10.0)           # прежняя выросла — её всё равно не видно
        o.step()
        self.assertIsNone(o.panes['answer'].box)
        # страница нарисовала загрузку новой копии: ответ — у курсора этой копии (курсор уже ушёл), линия серая
        self.win.mouse = (gx + 500, 500)
        o.api.box('answer', 90, 1.5, None, None, 0, grey, 20.0)
        o.step()
        wait = o.panes['answer'].box
        self.assertEqual(wait, overlay.answer_box(GAME, SCALE, 90, (gx + gw - 300, 1100), list_top))
        self.assertEqual(self.leader.calls[-1][5], (152, 160, 170))
        # пришёл ответ: на том же месте, выше; линия — цветом ответа
        o.api.box('answer', 300, 1.5, None, None, 0, green, 20.0)
        o.step()
        done = o.panes['answer'].box
        self.assertEqual((done[:3], done[3]), (wait[:3], 450))
        self.assertEqual(self.leader.calls[-1][5], (92, 189, 136))
        # копия камня: у программы новая копия, предмет тот же — ответ стоит, где стоял
        self.app.way, self.app.copy_cursor = {'at': 30.0}, (30.0, (gx + 200, 400))
        o.step()
        self.assertEqual(o.panes['answer'].box, done)
        # карточка камня ждёт свою копию: страница рисует прежний камень — карточки нет; нарисовала новый — есть
        o.api.box('way', 600, 1.5, [[0, 0, 900, 600]], None, 0, None, 25.0)
        o.step()
        self.assertIsNone(o.panes['way'].box)
        o.api.box('way', 600, 1.5, [[0, 0, 900, 600]], None, 0, None, 30.0)
        o.step()
        self.assertEqual(o.panes['way'].box, overlay.way_box(GAME, SCALE, 600, list_top))
        # предмет и сразу за ним камень, страница предмет ещё не нарисовала: ответ — у курсора предмета
        self.app.copied, self.app.copy_cursor = {'at': 40.0}, (40.0, (gx + 300, 650))
        o.step()
        self.app.way, self.app.copy_cursor = {'at': 41.0}, (41.0, (gx + 300, 300))
        o.step()
        self.assertIsNone(o.panes['answer'].box)
        o.api.box('answer', 90, 1.5, None, None, 0, grey, 40.0)
        o.step()
        self.assertEqual(o.panes['answer'].box[1], 650 - 60)
        # сравнение убрали (✕, «Надеть»): копии у программы нет — страница рисует то, что рисует
        self.app.copied = None
        o.api.box('answer', 60, 1.5, None, None, 0, green, 40.0)
        o.step()
        self.assertEqual(o.panes['answer'].box[1], 650 - 60)
        # страница без времени копии (прежняя сборка) — как прежде: место — у последней копии программы
        self.app.copied, self.app.copy_cursor = {'at': 50.0}, (50.0, (gx + 200, 700))
        o.api.box('answer', 300, 1.5, None, None, 0, green)
        o.step()
        self.assertEqual(o.panes['answer'].box[1], 700 - 60)

    def test_f2_answers_at_once_with_a_wait_window(self):
        """F2 без открытого окна ответа (разбор 2026-12-10, их слова: «где видано чтобы между нажатием кнопки и реакцией
        мы фризим поток?»): окно «СЧИТАЮ» встаёт сразу — до копии и до страницы — там, где встанет ответ (у курсора, по
        центру окна игры), знак вращается; копия — то же ожидание, не второе окно; пока страница рисует прежнюю копию,
        ответа не видно; нарисовала новую — «СЧИТАЮ» уходит, ответ встаёт на его место. Под курсором не вещь — «СЧИТАЮ»
        уходит сразу."""
        o = self.make()
        o.api.box('list', 200, 1.5)
        o.api.box('answer', 0, 1.5, None, None, 0, None, None, None, 'BERECHNE')
        o.step()
        gx, gy, gw, gh = GAME
        list_top = overlay.list_box(GAME, SCALE, 200)[1]
        self.win.mouse = (gx + 300, 900)
        self.app.copied = {'at': 10.0}
        o.press('key')
        box = overlay.wait_box(GAME, SCALE, (gx + 300, 900), list_top)
        turn = round(overlay.WAIT_TURN / overlay.WAIT_FRAMES, 3)
        self.assertEqual(self.waiter.calls, [('play', box, overlay.WAIT_FRAMES, turn)])
        self.assertEqual((box[0] + box[2] // 2, box[1], box[3]), (gx + gw // 2, 900 - 60, round(overlay.WAIT_H * SCALE)))
        self.assertIn(((box[2], box[3]), 1.5, 'BERECHNE'), o._frames)       # слово — на языке страницы
        o.press('new')
        self.assertEqual(len(self.waiter.calls), 1)
        # программа приняла копию; страница ещё рисует прежнюю — ответа не видно, «СЧИТАЮ» стоит
        self.app.copied, self.app.copy_cursor = {'at': 20.0}, (20.0, (gx + 300, 900))
        o.api.box('answer', 300, 1.5, None, None, 0, None, 10.0)
        o.step()
        self.assertEqual((o.panes['answer'].box, self.waiter.shown), (None, box))
        # страница нарисовала новую копию — «СЧИТАЮ» уходит, ответ — на его месте
        o.api.box('answer', 90, 1.5, None, None, 0, None, 20.0)
        o.step()
        self.assertEqual((self.waiter.calls[-1], o.panes['answer'].box[:3]), (('hide',), box[:3]))
        # F2 по пустому месту: «СЧИТАЮ» и сразу прочь
        o.api.box('answer', 0, 1.5)
        o.step()
        o.press('key')
        o.press('none')
        self.assertEqual([c[0] for c in self.waiter.calls[-2:]], ['play', 'hide'])
        # копия путевого камня: «СЧИТАЮ» уходит, когда карточка нарисовала новый камень
        o.press('clip')
        self.app.way = {'at': 30.0}
        o.api.box('way', 600, 1.5, [[0, 0, 900, 600]], None, 0, None, 30.0)
        o.step()
        self.assertEqual(self.waiter.calls[-1], ('hide',))

    def test_f2_on_an_open_answer_presses_its_button(self):
        """F2, когда окно ответа открыто: его кнопка с этой клавишей («F2 Надеть») сразу нажата — подсветка поверх неё;
        та же вещь («Надеть») — подсветка стоит, пока страница окна не сменится («НАДЕТО»); другая вещь — подсветка
        уходит, встаёт «СЧИТАЮ», прежний ответ не виден. Щелчок по кнопке окна (стекло, без клавиши) подсвечивает её
        сразу — в потоке стекла, до прохода; страница не сменилась — подсветка уходит через PRESS_MAX."""
        o = self.make()
        o.api.box('list', 200, 1.5)
        gx, gy, gw, gh = GAME
        self.app.copied, self.app.copy_cursor = {'at': 10.0}, (10.0, (gx + 300, 900))
        button = [[300, 200, 160, 40]]
        o.api.box('answer', 300, 1.5, button, None, 0, None, 10.0, button[0], 'СЧИТАЮ')
        o.step()
        ans = o.panes['answer'].box
        o.press('key')
        want = (ans[0] + 450, ans[1] + 300, 240, 60)
        self.assertEqual((self.presser.calls[-1][:2], self.waiter.calls), (('show', want), []))
        o.press('same')
        o.step()
        self.assertEqual(self.presser.shown, want)                    # страница не сменилась — кнопка нажата
        o.api.box('answer', 60, 1.5, None, None, 0, None, 10.0, None, 'СЧИТАЮ')      # «НАДЕТО»
        o.step()
        self.assertEqual(self.presser.calls[-1], ('hide',))
        # снова сравнение; F2 по другой вещи — подсветка уходит, «СЧИТАЮ» встаёт, прежний ответ не виден
        o.api.box('answer', 300, 1.5, button, None, 0, None, 10.0, button[0], 'СЧИТАЮ')
        o.step()
        o.press('key')
        o.press('new')
        self.assertEqual((self.presser.calls[-1], self.waiter.calls[-1][0]), (('hide',), 'play'))
        o.step()
        self.assertIsNone(o.panes['answer'].box)
        o.press('none')
        # щелчок по кнопке на стекле — подсветка сразу: места стекла — с запасом TAP_PAD
        o.api.box('answer', 300, 1.5, button, None, 0, None, 10.0, button[0], 'СЧИТАЮ')
        o.step()
        ans = o.panes['answer'].box
        o.taps['answer'].click(460, 310)
        pad = overlay.TAP_PAD
        self.assertEqual(self.presser.calls[-1][:2],
                         ('show', (ans[0] + 450 - pad, ans[1] + 300 - pad, 240 + 2 * pad, 60 + 2 * pad)))
        o.taps['answer'].click(5, 5)                                  # мимо кнопок — подсветка не меняется
        self.assertEqual(self.presser.calls[-1][0], 'show')
        # подсветки готовы заранее, в проходе (одним вызовом в миг нажатия): кнопка F2 и места стекла
        self.assertIn(('one', 240, 60), self.presser.sizes)
        self.assertIn(('one', 240 + 2 * pad, 60 + 2 * pad), self.presser.sizes)
        self.now[0] += overlay.PRESS_MAX + 0.1
        o.step()
        self.assertEqual(self.presser.calls[-1], ('hide',))

    def test_close_takes_the_window_away_at_once(self):
        """«Закрыть» (F3): окна не видно в ближайшем проходе, хоть страница его ещё рисует — программа ждёт замок. Открыты оба — уходит то, чья копия
        позже; новая копия снова видна."""
        o = self.make()
        o.api.box('list', 200, 1.5)
        gx, _gy, _gw, _gh = GAME
        self.app.copied, self.app.copy_cursor, self.app.way = {'at': 10.0}, (10.0, (gx + 300, 900)), {'at': 5.0}
        o.api.box('answer', 300, 1.5, None, None, 0, None, 10.0, None, 'СЧИТАЮ')
        o.api.box('way', 600, 1.5, [[0, 0, 900, 600]], None, 0, None, 5.0)
        o.step()
        seen = lambda: [bool(o.panes[p].box) for p in ('answer', 'way')]           # noqa: E731
        self.assertEqual(seen(), [True, True])
        o.press('shut')
        o.step()
        self.assertEqual(seen(), [False, True])
        o.press('shut')
        o.step()
        self.assertEqual(seen(), [False, False])
        self.app.copied, self.app.copy_cursor = {'at': 20.0}, (20.0, (gx + 300, 900))
        o.api.box('answer', 300, 1.5, None, None, 0, None, 20.0, None, 'СЧИТАЮ')
        o.step()
        self.assertTrue(o.panes['answer'].box)

    def test_press_needs_the_windows_and_the_game(self):
        """Окна поверх игры выключены, окна игры ещё не видели или его не видно — ответа на месте нет."""
        o = self.make()
        o.press('key')
        self.assertEqual(self.waiter.calls, [])
        o.api.box('list', 200, 1.5)
        o.step()
        self.app.overlay['on'] = False
        o.step()
        o.press('key')
        self.assertEqual(self.waiter.calls, [])

    def test_slow_answer_is_noted_in_the_program_log(self):
        """Окно ответа встало позже SLOW_REPLY после F2 — строка в журнал программы (сколько ждали, когда встало
        «СЧИТАЮ»); страница так и не нарисовала копию — «СЧИТАЮ» уходит через WAIT_MAX, без строки."""
        import contextlib
        import io
        o = self.make()
        o.api.box('list', 200, 1.5)
        o.step()
        self.app.copied = {'at': 10.0}
        o.press('key')
        self.app.copied = {'at': 20.0}
        self.now[0] += 2.5
        o.api.box('answer', 90, 1.5, None, None, 0, None, 20.0)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            o.step()
        self.assertIn('reaction: F2 -> answer window 2.5 s after the key (wait sign 0 ms)', out.getvalue())
        o.api.box('answer', 0, 1.5)
        o.step()
        o.press('key')
        self.now[0] += overlay.WAIT_MAX + 0.1
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            o.step()
        self.assertEqual((self.waiter.calls[-1], out.getvalue()), (('hide',), ''))

    def test_key_shows_the_frame_and_the_cursor_lets_click(self):
        """Клавиша зажата — окна показывают рамку, где бы ни была мышь: видно, что они слушают. Курсор над окном —
        встаёт стекло, страница раскрыта целиком, щелчок и движение уходят ей в её точках. Клавишу отпустили — стекла
        нет, рамки нет."""
        o = self.make()
        o.api.box('list', 200, 1.5)
        o.step()
        box = o.panes['list'].box
        self.win.mouse = (box[0] + 100, box[1] + 30)
        o.step()
        self.assertEqual((self.glass.box, self.lst.js), (None, []))           # курсор над окном, клавиша не зажата
        self.win.mouse = (box[0] - 900, box[1] - 600)                         # мышь у героя, клавиша зажата — рамка
        self.win.keys = {overlay.VK_MENU}
        o.step()
        self.assertEqual((self.glass.box, self.lst.js), (None, [ARM % 1]))
        self.win.mouse = (box[0] + 100, box[1] + 30)                          # курсор пришёл на список — можно нажимать
        o.step()
        self.assertEqual((self.glass.box, self.lst.js), (box, [ARM % 1, ARM % 2]))
        o._click(150, 45)                                                     # точки стекла — экранные, от его угла
        o._move(300, 60)
        o.step()
        # в точках страницы: её верх на 1050 точек экрана выше верха окна (страница прижата к низу)
        self.assertEqual(self.lst.js[2:], ['window.ovClick && ovClick(100,730)', 'window.ovHover && ovHover(200,740)'])
        o.step()
        self.assertEqual(len(self.lst.js), 4)                                 # то же место — второй раз не шлём
        # курсор ушёл с окна, клавиша ещё зажата: стекла нет, рамка осталась
        self.win.mouse = (box[0] - 200, box[1])
        o.step()
        self.assertEqual((self.glass.box, self.lst.js[-1]), (None, ARM % 1))
        n = len(self.lst.js)
        o.step()
        self.assertEqual(len(self.lst.js), n)
        # появился ответ: клавиша зажата — рамка и у него; курсор над ответом — нажимать можно по нему
        self.app.copy_cursor = (1.0, (GAME[0] + 2000, 600))
        o.api.box('answer', 300, 1.5)
        o.step()
        ans = o.panes['answer'].box
        self.assertEqual(self.ans.js, [ARM % 1])
        self.win.mouse = (ans[0] + 30, ans[1] + 30)
        o.step()
        self.assertEqual((self.glass.box, self.ans.js, self.lst.js[-1]), (ans, [ARM % 1, ARM % 2], ARM % 1))
        o._click(30, 30)
        o.step()
        self.assertEqual(self.ans.js[-1], 'window.ovClick && ovClick(20,20)')
        self.win.keys = set()
        o.step()
        self.assertEqual((self.glass.box, self.ans.js[-1], self.lst.js[-1]), (None, ARM % 0, ARM % 0))
        o._click(30, 30)                                                      # запоздавший щелчок без клавиши не уходит
        o.step()
        self.assertEqual(self.ans.js[-1], ARM % 0)
        # окно убрали при зажатой клавише — странице сказано, что рамки больше нет
        self.win.keys = {overlay.VK_MENU}
        o.step()
        self.assertEqual(self.lst.js[-1], ARM % 1)
        self.app.overlay['on'] = False
        o.step()
        self.assertEqual((self.lst.js[-1], o.panes['list'].level), (ARM % 0, 0))

    def test_answer_buttons_take_clicks_without_the_key(self):
        """Кнопки окна ответа («Надеть», ✕, выбор слота) нажимаются и без клавиши: стекло лежит только на них, остальное
        окно мышь пропускает в игру. Места кнопок называет страница; ответа нет — стекла нет."""
        o = self.make()
        o.api.box('list', 200, 1.5)
        self.app.copy_cursor = (1.0, (GAME[0] + 2000, 600))
        o.api.box('answer', 300, 1.5, [[300, 20, 100, 30], [20, 80, 60, 20]])
        o.step()
        ans = o.panes['answer'].box
        self.assertEqual((self.taps.box, self.taps.spots), (ans, [(447, 27, 156, 51), (27, 117, 96, 36)]))
        self.assertEqual((self.glass.box, self.ans.js), (None, []))           # клавиша не зажата — большого стекла нет
        o.taps['answer'].click(460, 40)                                       # щелчок по кнопке: точки стекла — экранные
        o.taps['answer'].move(470, 45)
        o.step()
        self.assertEqual(self.ans.js, ['window.ovClick && ovClick(307,27)', 'window.ovHover && ovHover(313,30)'])
        o.taps['answer'].leave()                                              # курсор ушёл с кнопки — подсветка снята
        o.step()
        self.assertEqual(self.ans.js[-1], 'window.ovHover && ovHover(-1,-1)')
        o.api.box('answer', 300, 1.5, [[300, 20, 100, 30]])                   # кнопок стало меньше (слот выбран)
        o.step()
        self.assertEqual(self.taps.spots, [(447, 27, 156, 51)])
        o.api.box('answer', 300, 1.5)                                         # кнопок нет — стекла нет
        o.step()
        self.assertEqual(self.taps.box, None)
        o.api.box('answer', 300, 1.5, [[300, 20, 100, 30]])
        o.step()
        self.assertEqual(self.taps.box, ans)
        # стекло кнопок игру «не закрывает»: окно ответа остаётся
        self.win.cover = 98
        self.later(o)
        self.assertEqual(o.panes['answer'].box, ans)
        self.win.cover = None
        o.api.box('answer', 0, 1.5)                                           # окно сравнения закрылось
        o.taps['answer'].click(460, 40)
        o.step()
        self.assertEqual((self.taps.box, o.taps['answer'].clicks, o.panes['answer'].box), (None, [], None))
        n = len(self.ans.js)
        o.step()
        self.assertEqual(len(self.ans.js), n)                                 # запоздавший щелчок никуда не ушёл

    def test_card_takes_the_mouse_and_the_wheel_without_the_key(self):
        """Карточка путевого камня: страница назвала высоту — окно сверху по центру игры, страница внутри — ровно по окну
        (выше окна игры она прокручивается внутри). Мышь ловит вся карточка, без клавиши: щелчок, движение и колесо уходят
        странице в её точках. Плотная всегда; рамки клавиши у неё нет. Закрылась — стекла нет."""
        o = self.make()
        o.api.box('way', 600, 1.5, [[0, 0, 900, 600]])
        o.step()
        box = overlay.way_box(GAME, SCALE, 600)
        self.assertEqual((o.panes['way'].box, self.places(14)), (box, [('place', 14, box)]))
        self.assertIn(('fix', 14, (box[2], box[3]), False), self.win.calls)
        self.assertEqual((self.cardglass.box, self.cardglass.spots), (box, [(0, 0, 1350, 900)]))
        o.taps['way'].click(150, 300)
        o.taps['way'].roll(150, 300, -120)
        o.taps['way'].move(160, 310)
        o.step()
        self.assertEqual(self.card.js, ['window.ovClick && ovClick(100,200)', 'window.ovWheel && ovWheel(100,200,-120)',
                                        'window.ovHover && ovHover(107,207)'])
        self.win.keys = {overlay.VK_MENU}                                     # Alt: карточке клавишу не говорят
        self.win.mouse = (box[0] + 20, box[1] + 20)
        o.step()
        self.assertEqual((len(self.card.js), self.glass.box), (3, None))
        self.assertEqual([f for f in self.win.fades if f[0] == 14], [(14, overlay.ALPHA_FULL)])   # плотная совсем
        # выше окна игры — по нему; страница — по окну
        o.api.box('way', 2000, 1.5, [[0, 0, 900, 1282]])
        o.step()
        tall = overlay.way_box(GAME, SCALE, 2000)
        self.assertEqual((o.panes['way'].box, self.win.calls[-2]), (tall, ('fix', 14, (tall[2], tall[3]), False)))
        o.api.box('way', 0, 1.5)
        o.step()
        self.assertEqual((o.panes['way'].box, self.cardglass.box, self.win.calls[-1]), (None, None, ('park', 14)))

    def test_card_stays_above_the_list_and_an_answer_over_it_is_solid(self):
        """Карточка не опускается ниже верха списка шага (список виден, сквозь карточку не просвечивает); окно сравнения,
        легшее на карточку, — совсем плотное, как она сама; ушла карточка — ответ снова обычной плотности."""
        o = self.make()
        o.api.box('list', 200, 1.5)
        o.api.box('way', 5000, 1.5, [[0, 0, 900, 600]])
        o.step()
        lst, card = o.panes['list'].box, o.panes['way'].box
        self.assertEqual(card[1] + card[3], lst[1] - 15)
        self.app.copy_cursor = (1.0, (GAME[0] + 2000, 600))                   # сравнение по центру — над карточкой
        o.api.box('answer', 300, 1.5, [[300, 20, 100, 30]])
        o.step()
        self.assertTrue(overlay.overlap(o.panes['answer'].box, card))
        self.assertEqual([f for f in self.win.fades if f[0] == 12][-1], (12, overlay.ALPHA_FULL))
        o.api.box('way', 0, 1.5)
        o.step()
        self.assertEqual([f for f in self.win.fades if f[0] == 12][-1], (12, overlay.ALPHA))

    def test_card_takes_the_keyboard_only_when_asked(self):
        """Нажали в поле карточки — страница просит клавиатуру (новый номер просьбы): окно карточки вперёд, страница в
        фокусе, ей сказано. Та же просьба — ничего не делается снова. Страница отпустила (карта выбрана, Esc) — вперёд
        снова игра. Игрок нажал мимо карточки (впереди игра) — странице сказано, игру никто не трогает. Карточку закрыли,
        пока клавиатура у неё, — клавиатура снова у игры. Windows не пустила окно вперёд — странице сказано «нет»."""
        o = self.make()
        spots = [[0, 0, 900, 600]]
        o.api.box('way', 600, 1.5, spots)
        o.step()
        self.assertEqual(self.win.front_calls, [])
        o.api.box('way', 600, 1.5, spots, None, 1)                            # нажали в поле
        o.step()
        self.assertEqual((self.win.front_calls, self.win.calls[-1], self.card.js[-1]),
                         ([14], ('focus', 14), 'window.ovKeys && ovKeys(1)'))
        self.assertTrue(o.panes['way'].typing)
        o.step()
        self.assertEqual(self.win.front_calls, [14])                          # та же просьба — второй раз не исполняется
        o.api.box('way', 640, 1.5, spots)                                     # карта выбрана: просьбы нет
        o.step()
        self.assertEqual((self.win.front_calls, self.win.fg, o.panes['way'].typing), ([14, 7], 7, False))
        o.api.box('way', 640, 1.5, spots, None, 2)                            # снова в поле…
        o.step()
        self.win.fg = 7                                                       # …и нажали мимо карточки: впереди игра
        o.step()
        self.assertEqual((self.card.js[-1], o.panes['way'].typing, self.win.front_calls), ('window.ovKeys && ovKeys(0)', False, [14, 7, 14]))
        o.api.box('way', 640, 1.5, spots, None, 3)
        o.step()
        o.api.box('way', 0, 1.5)                                              # карточку закрыли (F3 в поле)
        o.step()
        self.assertEqual((self.win.front_calls[-2:], self.win.fg, o.panes['way'].typing), ([14, 7], 7, False))
        self.win.refuse = True                                                # Windows не пустила окно вперёд
        o.api.box('way', 600, 1.5, spots, None, 4)
        o.step()
        self.assertNotEqual(self.card.js[-1], 'window.ovKeys && ovKeys(0)')    # ждём: Windows выводит окна не сразу
        n = len(self.win.front_calls)
        self.now[0] += overlay.KEY_WAIT / 2
        o.step()
        self.assertEqual(len(self.win.front_calls), n + 1)                   # на половине — ещё одна попытка
        self.now[0] += overlay.KEY_WAIT / 2
        o.step()
        self.assertEqual((self.card.js[-1], o.panes['way'].typing), ('window.ovKeys && ovKeys(0)', False))

    def test_one_click_types_even_when_windows_is_slow(self):
        """Сборка 97 в настоящей игре: «чтобы начать писать нужно сделать 2 клика» — окно чужого потока Windows делает
        активным не сразу, а проверка сразу после вызова видела ещё игру и говорила странице «нет». Теперь первое нажатие
        ждёт: окно карточки стало активным — фокус странице и ovKeys(1), второго нажатия не нужно. С возвратом игре —
        так же: ждём, на половине — ещё попытка."""
        o = self.make()
        spots = [[0, 0, 900, 600]]
        o.api.box('way', 600, 1.5, spots)
        o.step()
        self.win.lag = True
        o.api.box('way', 600, 1.5, spots, None, 1)                            # одно нажатие в поле
        o.step()
        self.assertEqual((self.win.front_calls, [j for j in self.card.js if 'ovKeys' in j]), ([14], []))
        self.now[0] += 0.1
        self.win.fg = 14                                                       # Windows вывела окно карточки
        o.step()
        self.assertEqual((self.win.calls[-1], self.card.js[-1], o.panes['way'].typing),
                         (('focus', 14), 'window.ovKeys && ovKeys(1)', True))
        self.assertEqual(self.win.front_calls, [14])                         # второго нажатия и второго вызова нет
        o.api.box('way', 640, 1.5, spots)                                     # Esc / выбор карты: клавиатуру отпустили
        o.step()
        self.assertEqual((self.win.front_calls, o.panes['way'].keys), ([14, 7], 'back'))
        self.now[0] += overlay.KEY_WAIT / 2
        o.step()
        self.assertEqual(self.win.front_calls, [14, 7, 7])                   # игра ещё не впереди — ещё попытка
        self.win.fg = 7                                                       # Windows вывела игру
        o.step()
        self.assertEqual((o.panes['way'].keys, o.panes['way'].typing), (None, False))
        self.assertNotIn('window.ovKeys && ovKeys(0)', self.card.js)          # странице «нет» не говорили

    def test_windows_stay_while_the_card_holds_the_keyboard(self):
        """Пока клавиатура у карточки камня (её окно активно), окна поверх игры не пропадают: видимость держится на том,
        что под окнами видна игра, а не на том, что она активна; окно карточки сквозное, под ним — её стекло (своё),
        под списком — игра. Свойства окна карточки за это время не возвращают: это спрятало бы его на миг."""
        o = self.make()
        o.api.box('list', 200, 1.5)
        spots = [[0, 0, 900, 600]]
        o.api.box('way', 600, 1.5, spots)
        o.step()
        card = o.panes['way'].box
        self.win.rects[97] = card                                             # над карточкой — её стекло
        o.api.box('way', 600, 1.5, spots, None, 1)
        o.step()
        self.assertEqual((self.win.fg, o.panes['way'].typing), (14, True))
        for _ in range(4):
            self.later(o)
        self.assertEqual((o.panes['way'].box, o.panes['list'].box is not None), (card, True))
        self.assertTrue(o.panes['way'].typing)
        dressed = len([c for c in self.win.calls if c[0] == 'dress'])
        self.win.dressed_set.discard(14)                                      # WinForms сбросил свойства при активации
        self.later(o)
        self.assertEqual(len([c for c in self.win.calls if c[0] == 'dress']), dressed)
        o.api.box('way', 600, 1.5, spots)                                     # карта выбрана — клавиатура у игры
        o.step()
        self.later(o)
        self.assertEqual([c for c in self.win.calls if c[0] == 'dress'][-1], ('dress', 14, (1350, 2100)))

    def test_tree_window_yields_to_the_card(self):
        """Окно дерева и карточка камня — оба сверху по центру: пока карточка открыта, дерева нет и под клавишей (окно,
        которое игрок вызвал сам, главнее окна под клавишей); карточка закрылась — дерево снова по клавише."""
        o = self.make()
        self.win.keys = {overlay.VK_MENU}
        o.step()
        self.assertEqual(self.tre.js, [ARM % 1])
        o.api.box('tree', 260, 1.5)
        o.step()
        self.assertIsNotNone(o.panes['tree'].box)
        o.api.box('way', 600, 1.5, [[0, 0, 900, 600]])                        # скопировали камень
        o.step()
        self.assertEqual((self.tre.js[-1], o.panes['tree'].box), (ARM % 0, None))
        self.assertIsNotNone(o.panes['way'].box)
        o.api.box('way', 0, 1.5)
        o.step()
        self.assertEqual((self.tre.js[-1], o.panes['tree'].box), (ARM % 1, overlay.tree_box(GAME, SCALE, 260)))

    def test_tree_window_comes_by_the_key_and_never_takes_the_mouse(self):
        """Окно дерева: клавишу его странице говорят и убранному — по ней страница решает показаться и называет высоту
        (без клавиши — ноль: само окно не появляется, их слова из игры 2026-11-26); программа ставит окно по высоте,
        которую назвала страница, и сама ничего не решает. Мышь оно не ловит никогда: под ним дерево игры."""
        o = self.make()
        o.api.box('list', 200, 1.5)
        o.step()
        self.assertEqual((self.tre.js, o.panes['tree'].box), ([], None))
        self.win.keys = {overlay.VK_MENU}
        self.win.mouse = (GAME[0] + 2000, GAME[1] + 200)                      # курсор там, где встанет окно дерева
        o.step()
        self.assertEqual((self.tre.js, o.panes['tree'].box), ([ARM % 1], None))   # страница узнала о клавише
        o.api.box('tree', 260, 1.5)                                           # …и показалась
        o.step()
        box = overlay.tree_box(GAME, SCALE, 260)
        self.assertEqual((o.panes['tree'].box, self.win.calls[-2:]), (box, [('fix', 13, (1050, 1050), False), ('place', 13, box)]))
        self.assertTrue(overlay.inside(box, self.win.mouse))
        self.assertEqual((self.glass.box, o.armed, self.tre.js), (None, None, [ARM % 1]))   # курсор над ним — стекла нет
        self.win.keys = set()
        o.step()
        self.assertEqual((self.tre.js[-1], o.panes['tree'].box), (ARM % 0, box))   # клавишу отпустили: страница решит сама
        o.api.box('tree', 0, 1.5)
        o.step()
        self.assertEqual((self.win.calls[-1], o.panes['tree'].box, len(self.tre.js)), (('park', 13), None, 2))
        # высоту назвала страница — окно стоит по ней: показаться или нет, решает страница, а не программа
        o.api.box('tree', 300, 1.5)
        o.step()
        self.assertEqual(o.panes['tree'].box, overlay.tree_box(GAME, SCALE, 300))
        self.assertEqual([f for f in self.win.fades if f[0] == 13], [(13, overlay.ALPHA)])   # дерево плотное всегда

    def test_list_is_fainter_until_the_key_is_held(self):
        """Список шага стоит поверх игры всё время — без клавиши он прозрачнее; клавиша зажата — плотный, как окно
        ответа. Ответ плотный всегда: его вызывают, чтобы прочитать."""
        o = self.make()
        o.api.box('list', 200, 1.5)
        o.api.box('answer', 300, 1.5)
        fades = lambda: [f for f in self.win.fades if f[0] not in (13, 14)]    # дерево и карточка — в своих проверках
        o.step()
        self.assertEqual(sorted(fades()), [(11, overlay.ALPHA_IDLE), (12, overlay.ALPHA)])
        self.assertLess(overlay.ALPHA_IDLE, overlay.ALPHA)
        o.step()
        self.assertEqual(len(fades()), 2)                              # ничего не изменилось — окно не трогают
        self.win.keys = {overlay.VK_MENU}
        o.step()
        self.assertEqual(fades()[2:], [(11, overlay.ALPHA)])
        self.win.keys = set()
        o.step()
        self.assertEqual(fades()[3:], [(11, overlay.ALPHA_IDLE)])
        # свойства окна сброшены и возвращены — плотность задаётся заново
        self.win.dressed_set.discard(11)
        o.step()
        self.assertEqual(fades()[4:], [(11, overlay.ALPHA_IDLE)])

    def test_window_properties_come_back_if_lost(self):
        """WinForms сбросил свойства окна (или окно создано заново) — они возвращаются, страница закрепляется и место
        ставится снова."""
        o = self.make()
        o.api.box('list', 200, 1.5)
        o.step()
        self.assertEqual(len(self.places(11)), 1)
        self.win.dressed_set.discard(11)
        o.step()
        self.assertEqual([c for c in self.win.calls if c[0] == 'dress' and c[1] == 11][1:], [('dress', 11, (810, 1350))])
        self.assertEqual((len(self.places(11)), len([c for c in self.win.calls if c[0] == 'fix'])), (2, 2))
        # окно ещё не создано: шаг не падает
        o.add('answer', type('W', (), {'events': type('E', (), {'shown': threading.Event()})(), 'native': None})())
        o.step()
        self.assertIsNone(o.panes['answer'].hwnd)

    def test_program_and_game_switch(self):
        """«Программа ↔ игра»: впереди игра (или что угодно) — вперёд окно программы; впереди программа — назад в игру."""
        o = self.make()
        o.step()
        self.assertTrue(o.switch(3))
        self.assertEqual((self.win.front_calls, self.win.fg), ([3], 3))
        self.assertTrue(o.switch(3))
        self.assertEqual(self.win.front_calls, [3, 7])                        # игру видели впереди — в неё и возвращаемся
        o.game = None                                                         # игру впереди ещё не видели: её окно ищут
        self.win.fg = 3
        self.assertTrue(o.switch(3))
        self.assertEqual(self.win.front_calls, [3, 7, 7])
        o.find_game = lambda: None                                            # игра не запущена — ничего
        self.win.fg = 3
        self.assertFalse(o.switch(3))


if __name__ == '__main__':
    unittest.main()
