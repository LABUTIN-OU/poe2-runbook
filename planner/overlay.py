# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Окна поверх игры: список шага, ответ на копию предмета и карточка путевого камня — прямо в игре, без перехода в окно
программы.

Что это. Окна самой программы (страница «Игра» в режимах ?ov=list, ?ov=answer, ?ov=way и ?ov=tree), которые стоят
поверх окна игры, пока оно видно:
  * список шага — внизу по центру окна игры: строка шага и над ней имена дел зоны (одна-две строки — сколько входит
    под кнопками дерева игры, fold_lines); раскрытый — пока зажат Alt (всегда или только под курсором: выбор
    игрока) и всегда, если игрок выбрал «раскрыт» (окно «Настройки» страницы), — всё, что осталось на шаге, строками
    по именам;
  * ответ на копию предмета — по центру окна игры, на высоте скопированного предмета: сравнение. У нового предмета —
    только то, что страница уже нарисовала о нём (сначала знак загрузки, потом ответ): прежний ответ к нему не переезжает;
  * линия к ответу — от места, где был курсор при копии, в ближайший верхний угол ответа, цветом его рамки; уходит
    вместе с ответом. Это своё окно программы (Leader), прозрачное везде, кроме самой линии;
  * карточка путевого камня — сверху по центру, та же, что окно камня в программе: свойства по герою, боссы карт тира,
    поле «Карта или босс», найденная карта с ударами. Выше окна игры — прокрутка внутри. Мышь ловит вся карточка (без
    клавиши); нажатие в поле отдаёт ей клавиатуру, выбор карты — возвращает игре (их слова после сборки 93: «я бы
    предпочел, чтобы прямо в игре тоже была полноценная карточка, можно зафиксировать по центру сверху»);
  * счётчик опыта — справа от столбца списка шага, низом вровень с ним (список им не сдвигается): сколько опыта даёт зона
    и, при недокачке, что делать — «сначала взять N уровней», «нужно ещё N уровней»; под клавишей (Alt) — подробности.
    Мышь не ловит (их выбор 2026-12-10, вариант А: «цели должны остаться по центру, а не смещаться из-за добавленной
    плашки опыта»);
  * дерево — сверху по центру: что брать за свободные очки, с куском карты дерева. Видно, только пока зажата клавиша
    (Alt); несколько секунд после распределения очков под ней видно и взятое: свериться, туда ли поставили. Само не
    появляется, мышь не ловит никогда.

Правила, на которых всё держится.
  * Фокус у игры не забирается никогда, кроме одного случая: игрок нажал в поле карточки камня — пока он набирает, окно
    карточки активно. Окна со страницей мышь не принимают вовсе (щелчок проходит сквозь них в игру)
    и сами не активируются. Нажать по ним можно только с зажатой клавишей (Alt) и курсором над окном: тогда поверх окна
    встаёт своё невидимое «стекло» — оно ловит щелчок и передаёт его странице (ovClick), а активным окном остаётся
    то, что было. Клавиша отпущена или курсор ушёл — стекла нет, мышь снова целиком в игре. Пока клавиша зажата, окна
    показывают рамку — где бы ни была мышь.
  * Окна видны, пока под ними видно окно игры: оно не свёрнуто и в этом месте не закрыто чужим окном (и пока их не
    выключили кнопкой «поверх игры» на странице). Активно ли окно игры — не важно.
  * С экрана программа ничего не читает и в игру отсюда ничего не посылает: где окно игры и где курсор, говорит
    Windows; что показывать — страница берёт у программы, как обычно.
  * Размер окон — доля окна игры, одна на всех экранах: точка страницы — 1/GAME_PT высоты окна игры (page_scale), но не
    мельче границы читаемости. Так растёт и интерфейс самой игры — с высотой её окна; масштаб Windows не влияет ни на
    него, ни теперь на наши окна (масштаб страницы задаёт программа каждому окну: Win.zoom).
  * Режим игры — окно или окно без рамки на весь экран. В монопольном полноэкранном режиме чужие окна поверх игры
    Windows не показывает — так у всех подобных программ.

Как устроено. Окно со страницей создаёт desktop.py (pywebview, WebView2) — скрытым; здесь оно получает свои свойства
(поверх всех, без активации, сквозное для мыши, без кнопки на панели задач) и место. Прозрачным окно WebView2 в
Windows быть не умеет, поэтому окно стоит ровно по содержимому: страница сообщает его высоту (Bridge.box). А чтобы
строка шага на экране не дёргалась, когда строки приходят и уходят, сама страница внутри окна — постоянного размера
и закреплена за его край (Win.fix_page): список — за нижний, ответ — за верхний. Окно меняет высоту — страница на
экране стоит на месте и под новый размер не перерисовывается, окно лишь открывает её больше или меньше. Проверено на
этом компьютере (2026-11-25): 360 замеров при быстрой смене высоты — ни одного кадра со сдвигом.
Что не подошло: область окна (SetWindowRgn) — вне её Windows рисует тёмную подложку окна (#202020), а не то, что под
окном, поэтому и скруглений у окон нет; «ключевой» цвет (прозрачность WinForms) на эту подложку не действует.
Геометрия (list_box, answer_box) — обычные функции: их проверяют тесты (test_overlay.py), как и шаг слежения — на
подменах окон.
"""
import ctypes
import math
import re
import sys
import threading
import time

LIST_W, LIST_TALL = 540, 900        # список шага: ширина окна и высота страницы внутри него, точки страницы
ANSWER_W, ANSWER_TALL = 480, 1100   # ответ на копию
# дерево: что брать за свободные очки (окно очков дерева со страницы). Шире 640: уже — страница ставит список узлов
# под карту, и окно выходит вдвое выше
TREE_W, TREE_TALL = 700, 700
TREE_TOP = 70           # дерево — на столько ниже верхнего края окна игры
# карточка путевого камня: ширина — как у окна камня в программе (колонка страницы, --col); высота страницы — по окну:
# карточка выше окна игры прокручивается внутри
WAY_W, WAY_TALL = 900, 1400
# Счётчик опыта: своё окно справа от столбца списка шага; высота страницы — с запасом на подробности под клавишей
XP_W, XP_TALL = 200, 300
XP_GAP = 8              # между столбцом списка и счётчиком, точки страницы
# Блоки флаконов (слева) и умений (справа) игры занимают низ окна на столько ВЫСОТ окна от своего края (замер по кадрам
# игры 2026-11-25: «flask block to 0.52 H from the left, skill block from W − 0.52 H»): между ними — свободная полоса, в
# ней стоят список и счётчик
HUD_SIDE = 0.52
SIZE = {'list': (LIST_W, LIST_TALL), 'answer': (ANSWER_W, ANSWER_TALL), 'tree': (TREE_W, TREE_TALL), 'way': (WAY_W, WAY_TALL),
        'xp': (XP_W, XP_TALL)}
# Список — на столько выше нижнего края окна игры: вплотную над полосой опыта (она — нижние ~1,5% высоты окна).
# Было 40; ниже — чтобы свёрнутый список целиком вставал под кнопками дерева игры (FOLD_TOP).
LIST_BOTTOM = 26
# Свёрнутый список не поднимается выше этой доли высоты окна игры: над ней по центру — кнопки дерева игры «Подтвердить»
# (Apply Points) и отмены (они на 83–90,4% высоты окна; окно камней умений кончается на ~88%, окно торговца — на ~85,5%; замер
# по кадрам игры 2026-11-25). Раскрытый список их закрывает, свёрнутый — нет.
FOLD_TOP = 0.904
# Высота свёрнутого списка, точки страницы: рамка, поля и строка шага (FOLD_BASE) и каждая строка имён (FOLD_LINE).
# Замер на стенде 2026-12-04: с одной строкой имён — 75–76 точек, с двумя — 101–102 (было 48: на 1366×768 список вставал
# на 1,5 точки экрана выше кнопок дерева)
FOLD_BASE, FOLD_LINE = 50, 26
FOLD_MAX = 2            # больше строк имён свёрнутому списку не нужно
EDGE = 8                # ближе к краю окна игры окна не встают
# Размер окон поверх игры — доля окна игры, как у автора (их вопрос 2026-12-04: «не съедет ли верстка на другом компе»).
# Интерфейс самой игры растёт с высотой её окна, и только с ней: своей шкалы интерфейса для мыши и клавиатуры у PoE2 0.5
# нет — раздел «Масштаб интерфейса» её настроек меняет подсказки предметов, надписи на земле и текст описаний, «Масштаб
# HUD» — только у геймпада (строки клиента UIOptionsSectionTitleAccessibility, GamepadSettingHUDScaleTitle; ключи
# popup_size_scale, descriptive_text_scale, gamepad_hud_scale в poe2_production_Config.ini). Наши окна стояли в точках
# страницы × масштаб Windows: на 1920×1080 при 150% ответ занимал 37,5% ширины игры (у автора 18%), свёрнутый список
# задевал кнопки дерева игры. Теперь в высоте окна игры — GAME_PT точек страницы (у автора окно 2040 точек экрана при
# 150%: 1360), масштаб страницы задаёт программа каждому окну (Win.zoom).
GAME_PT = 1360
# Граница читаемости: мельче окна не бывают (точек экрана в точке страницы) — какие они на экране 1920×1080, где они
# уже доля автора (их выбор 2026-12-04 из двух картинок: «А — доля как у меня»; граница 1,0 — как окно программы при
# масштабе Windows 100% — оставила бы на 1920×1080 одну строку имён в свёрнутом списке). Окно игры ниже 1080 точек —
# текст мельче, чем на 1920×1080, не становится, пока свёрнутый список входит под кнопки дерева игры
READ_MIN = 1080 / GAME_PT
# Масштаб Windows отличается от нужного меньше чем на столько — страница остаётся без своего масштаба: у автора окно игры
# 2041 точка при 150% (2041 / 1360 = 1,5007) — на его экране не меняется ничего
SNAP = 0.02
# Ответ на копию: по ширине — по центру окна игры, по высоте — у скопированного предмета (курсор в момент копии), чуть
# выше него. У края панели игры и у курсора он ложился на её подсказку о предмете: подсказка встаёт рядом с предметом,
# к центру экрана (их слова 2026-12-04: «есть такие позиции с обеих сторон когда конфликт происходит с внутренней
# всплывающей подсказкой, кажется самым безопасным местом остается центр экрана»). Сборка 109 ставила ответ в центр и по
# высоте; после игры: «должно быть по горизонтали как сейчас, а по вертикали как было раньше».
ANSWER_LIFT = 40        # верх ответа — на столько точек страницы выше курсора в момент копии
# Время копии (секунды, как в состоянии программы): страница называет копию, которую рисует (Bridge.box: at), — одна и та
# же копия, если времена ближе этого
COPY_EPS = 0.001
# Линия от скопированного предмета к ответу (их слова 2026-12-04: «чтобы от места нажатия F2 до ближайшего верхнего
# угла была линия, в цвет рамки окна сравнения, и чтобы она убиралась при закрытии окна сравнения… это поможет лучше
# помнить что я смотрю»): толщина — как у рамки ответа (#cmp: border 2px), точки страницы
LEAD_W = 2
ALPHA = 242             # плотность окна (из 255): чуть видно, что под ним
# Список шага стоит поверх игры всё время — пока клавиша не зажата, он прозрачнее (их слова из игры 2026-11-25:
# «можно ли его сделать ещё более прозрачным, а при нажатии alt сделать таким как сейчас»). Окно ответа остаётся
# плотным: его вызывают, чтобы прочитать, и вспоминать ради этого про Alt не должны.
ALPHA_IDLE = 178
# Карточка камня — вся плотная, и окно сравнения, когда оно легло на неё: текст под текстом читать нельзя
ALPHA_FULL = 255


def idle_alpha(clear):
    """Плотность списка шага, пока клавиша не зажата. clear — на сколько процентов он прозрачен: настройка игрока
    (0, 15, 30, 50; окно «Настройки»), без неё — 30 (ALPHA_IDLE). Плотнее, чем с зажатой клавишей, список не бывает."""
    if isinstance(clear, bool) or not isinstance(clear, (int, float)) or not 0 <= clear <= 90:
        return ALPHA_IDLE
    return min(ALPHA, round(255 * (100 - clear) / 100))
TAP_PAD = 3             # запас вокруг кнопки ответа, точки экрана: попасть легче
VK_MENU = 0x12          # Alt: с ним по окнам можно нажимать
MIN_GAME = (640, 400)   # окно игры меньше — поверх него ничего не ставим
PAD = 6                 # запас вокруг окна, в котором зажатая клавиша ещё «над окном»
COVER_EVERY = 0.25      # как часто проверять, не закрыто ли окно игры под окном поверх неё, секунды
# Сколько ждать, пока Windows выведет окно вперёд (карточку — для набора, игру — после него), секунды. Окно другого
# потока Windows делает активным не мгновенно: проверка сразу после вызова видит ещё прежнее окно (так в настоящей игре
# на сборке 97 первое нажатие в поле «не срабатывало» — их слова: «чтобы начать писать нужно сделать 2 клика»)
KEY_WAIT = 0.7
# Сколько свёрнутый список ждёт, пока его страница узнает своё число строк имён (ovRoom), секунды: не узнала — встаёт,
# каким она его нарисовала
ROOM_WAIT = 1.0
# Ответ на ввод — на месте и сразу (разбор 2026-12-10, их слова: «где видано чтобы между нажатием кнопки и реакцией мы
# фризим поток?… именно для этого и нужно отображать загрузку внутри окна»). В миг F2 программа сама, своим окном,
# ставит «СЧИТАЮ» туда, где встанет ответ, — до копии у игры, до общего замка и до страницы; нажатая кнопка окна ответа
# подсвечивается в миг нажатия. Окно «СЧИТАЮ» — шапка окна ответа в ожидании (#cmp.cx.a-wait: фон --card, рамка
# 2 точки цветом --muted, вращающийся знак и слово 30 точек тем же цветом); его убирает страница, нарисовав новую копию.
WAIT_H = 58             # высота окна «СЧИТАЮ», точки страницы
WAIT_FRAMES = 12        # кадров вращения знака на оборот
WAIT_TURN = 0.9         # оборот знака, секунды (как у страницы: .cx-spin)
WAIT_MAX = 15.0         # страница не нарисовала новую копию дольше — «СЧИТАЮ» убирается
PRESS_MAX = 3.0         # подсветка нажатой кнопки стоит, пока страница окна не сменилась, — не дольше
PRESS_SHADE = 0.35      # плотность подсветки нажатой кнопки (цвет --accent: так страница рисует кнопку под курсором)
SLOW_REPLY = 1.0        # окно ответа встало позже стольких секунд после F2 — строка в журнал программы
CARD, LINE, MUTED, ACCENT = (26, 29, 34), (45, 50, 58), (152, 160, 170), (127, 178, 255)     # цвета страницы (:root)


def page_scale(game, monitor):
    """Сколько точек экрана в точке страницы у окон поверх игры: высота окна игры / GAME_PT — доля окна игры у всех,
    как у автора; не мельче READ_MIN, но эта граница не поднимает свёрнутый список (строка шага и строка имён) на кнопки
    дерева игры (FOLD_TOP). monitor — масштаб Windows на мониторе игры (1.5 при 150%): отличается от нужного меньше чем
    на SNAP — он и остаётся (страница без своего масштаба)."""
    h = game[3]
    under = h * (1 - FOLD_TOP) / (LIST_BOTTOM + FOLD_BASE + FOLD_LINE)      # крупнее — список встал бы на кнопки
    scale = max(h / GAME_PT, min(READ_MIN, under))
    return monitor if monitor and abs(scale / monitor - 1) < SNAP else scale


def list_box(game, scale, height):
    """Место списка шага: (x, y, ширина, высота) в точках экрана. game — клиентская область окна игры
    (x, y, ширина, высота), scale — сколько точек экрана в точке страницы (1.5 при 150%), height — высота содержимого,
    точки страницы."""
    gx, gy, gw, gh = game
    w, h = round(LIST_W * scale), round(height * scale)
    x = gx + (gw - w) // 2
    y = gy + gh - round(LIST_BOTTOM * scale) - h
    return (x, max(gy + round(EDGE * scale), y), w, h)


def xp_box(game, scale, height):
    """Место счётчика опыта: справа от столбца списка шага (список — по центру окна игры, list_box; счётчик его не
    сдвигает: место столбца не зависит от того, показан ли список), низом вровень со списком — над полосой опыта игры,
    до блока умений игры (HUD_SIDE). Окно игры уже 16:9 и места до блока нет — справа у края окна игры: лучше лечь на
    блок умений, чем пропасть (слева тесно так же: блоки игры по краям одинаковые, список — посередине)."""
    gx, gy, gw, gh = game
    w, h, lw = round(XP_W * scale), round(height * scale), round(LIST_W * scale)
    x = gx + (gw - lw) // 2 + lw + round(XP_GAP * scale)
    if x + w > gx + gw - round(HUD_SIDE * gh):
        x = min(x, gx + gw - round(EDGE * scale) - w)
    y = gy + gh - round(LIST_BOTTOM * scale) - h
    return (x, max(gy + round(EDGE * scale), y), w, h)


def fold_lines(game, scale):
    """Сколько строк имён входит в свёрнутый список так, чтобы он целиком стоял под кнопками дерева игры (FOLD_TOP):
    одна или две — по высоте окна игры и масштабу страницы. Одна строка есть всегда, даже когда и ей тесно (маленькое
    окно игры при крупном масштабе экрана)."""
    room = game[3] * (1 - FOLD_TOP) / scale - LIST_BOTTOM
    return max(1, min(FOLD_MAX, int((room - FOLD_BASE) // FOLD_LINE)))


def answer_box(game, scale, height, cursor, list_top=None):
    """Место ответа на копию: по ширине — по центру окна игры; по высоте — у курсора в момент копии (cursor — точка
    экрана; нет её — середина окна игры): верх на ANSWER_LIFT точек страницы выше него, но ответ не ложится на список шага
    (list_top — его верх) и не выходит за край окна игры: не вошёл — встаёт выше, выше окна игры — обрезается снизу."""
    gx, gy, gw, gh = game
    w, h = round(ANSWER_W * scale), round(height * scale)
    cy = cursor[1] if cursor else gy + gh // 2
    top = gy + round(EDGE * scale)
    bottom = (list_top if list_top is not None else gy + gh) - round(10 * scale)
    h = max(1, min(h, bottom - top))
    y = max(top, min(cy - round(ANSWER_LIFT * scale), bottom - h))
    return (gx + (gw - w) // 2, y, w, h)


def tree_box(game, scale, height):
    """Место окна дерева: сверху по центру окна игры; ниже нижнего края окна игры не уходит."""
    gx, gy, gw, gh = game
    w, top = round(TREE_W * scale), round(TREE_TOP * scale)
    h = max(1, min(round(height * scale), gh - top - round(EDGE * scale)))
    return (gx + (gw - w) // 2, gy + top, w, h)


def way_box(game, scale, height, list_top=None):
    """Место карточки путевого камня: сверху по центру окна игры, на том же месте, что окно дерева (TREE_TOP); шире окна
    игры не бывает; вниз — не дальше верха списка шага (list_top), как ответ на копию, иначе — до края окна игры; выше
    доступной высоты — по ней (тогда карточка прокручивается внутри)."""
    gx, gy, gw, gh = game
    edge, top = round(EDGE * scale), round(TREE_TOP * scale)
    w = max(1, min(round(WAY_W * scale), gw - 2 * edge))
    bottom = list_top - round(10 * scale) if list_top is not None else gy + gh - edge
    h = max(1, min(round(height * scale), bottom - gy - top))
    return (gx + (gw - w) // 2, gy + top, w, h)


def overlap(a, b):
    """Прямоугольники a и b (x, y, ширина, высота) лежат друг на друге."""
    return bool(a and b) and a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def inside(box, point, pad=0):
    """Точка экрана point внутри прямоугольника box (x, y, ширина, высота) с запасом pad."""
    if not box or not point:
        return False
    x, y, w, h = box
    return x - pad <= point[0] < x + w + pad and y - pad <= point[1] < y + h + pad


def lead_line(box, point, width):
    """Линия от места копии point (точка экрана, где был курсор) в ближайший верхний угол окна ответа box — в угол его
    рамки толщиной width (точки экрана). Ответ: (место окна линии (x, y, ширина, высота), начало, конец) — концы в
    точках этого окна, с запасом на толщину и сглаженный край. Курсор был под самим ответом — линии нет (None)."""
    if not box or not point:
        return None
    x, y, w, h = box
    if inside(box, point):
        return None
    half = width / 2
    sx, sy = point[0] + 0.5, point[1] + 0.5                 # середина точки под курсором
    ex = x + half if sx < x + w / 2 else x + w - half       # ближайший верхний угол — середина рамки в нём
    ey = y + half
    reach = half + 1
    left, top = math.floor(min(sx, ex) - reach), math.floor(min(sy, ey) - reach)
    right, bottom = math.ceil(max(sx, ex) + reach), math.ceil(max(sy, ey) + reach)
    return (left, top, right - left, bottom - top), (sx - left, sy - top), (ex - left, ey - top)


def line_pixels(size, a, b, width, rgb, alpha):
    """Картинка окна линии: линия от a до b (точки окна, дробные) толщиной width со скруглёнными концами и сглаженным
    краем, цветом rgb и плотностью alpha (0–255); вокруг — пусто. size — (ширина, высота); точки построчно сверху вниз,
    по 4 байта BGRA, краска умножена на плотность — так картинку берёт UpdateLayeredWindow. Считаются только точки у
    самой линии: по длинной оси — каждая, по короткой — полоса шириной в линию."""
    w, h = size
    out = bytearray(w * h * 4)
    (ax, ay), (bx, by) = a, b
    dx, dy = bx - ax, by - ay
    ll = dx * dx + dy * dy
    half = width / 2
    reach = half + 1
    steep = abs(dy) > abs(dx)
    major = abs(dy) if steep else abs(dx)
    spread = reach * (math.sqrt(ll) / major if major else 1)  # полоса линии по короткой оси
    lo, hi = (min(ay, by), max(ay, by)) if steep else (min(ax, bx), max(ax, bx))
    r, g, bl = rgb
    for m in range(max(0, int(lo - reach)), min(h if steep else w, int(hi + reach) + 1)):
        c = m + 0.5
        t = min(1.0, max(0.0, ((c - ay) / dy if steep else (c - ax) / dx) if major else 0.0))
        mid = ax + t * dx if steep else ay + t * dy
        for n in range(max(0, int(mid - spread)), min(w if steep else h, int(mid + spread) + 1)):
            col, row = (n, m) if steep else (m, n)
            px, py = col + 0.5, row + 0.5
            s = min(1.0, max(0.0, ((px - ax) * dx + (py - ay) * dy) / ll)) if ll else 0.0
            cover = min(1.0, half + 0.5 - math.hypot(px - ax - s * dx, py - ay - s * dy))
            if cover <= 0:
                continue
            k = round(alpha * cover)
            i = (row * w + col) * 4
            if k > out[i + 3]:
                out[i:i + 4] = bytes((bl * k // 255, g * k // 255, r * k // 255, k))
    return out


_COLOUR = re.compile(r'rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*(?:,\s*[\d.]+\s*)?\)')
_HEX = re.compile(r'#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})')


def colour(text):
    """Цвет, как его пишет страница: «rgb(r, g, b)», «rgba(r, g, b, a)» (getComputedStyle) или «#rrggbb», «#rgb»
    (свойство --lead): (r, g, b); иное — None."""
    if not isinstance(text, str):
        return None
    m = _HEX.fullmatch(text.strip())
    if m:
        h = m.group(1) if len(m.group(1)) == 6 else ''.join(c * 2 for c in m.group(1))
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    m = _COLOUR.fullmatch(text)
    rgb = tuple(int(n) for n in m.groups()) if m else None
    return rgb if rgb and max(rgb) <= 255 else None


def wait_box(game, scale, cursor, list_top=None):
    """Место окна «СЧИТАЮ»: там же, где встанет ответ на копию (answer_box), высотой WAIT_H."""
    return answer_box(game, scale, WAIT_H, cursor, list_top)


def _premul(buf, alpha):
    """Точки BGR (3 байта) -> BGRA с краской, умноженной на плотность alpha, как берёт UpdateLayeredWindow."""
    n = len(buf) // 3
    table = bytes(c * alpha // 255 for c in range(256))
    out = bytearray(n * 4)
    out[0::4] = bytes(buf[0::3]).translate(table)
    out[1::4] = bytes(buf[1::3]).translate(table)
    out[2::4] = bytes(buf[2::3]).translate(table)
    out[3::4] = bytes((alpha,)) * n
    return bytes(out)


def _mix(buf, i, rgb, cover):
    """Точка буфера BGR с начала i — её цвет, смешанный с rgb в доле cover (0…1)."""
    if cover >= 1:
        buf[i], buf[i + 1], buf[i + 2] = rgb[2], rgb[1], rgb[0]
    elif cover > 0:
        buf[i] = round(buf[i] + (rgb[2] - buf[i]) * cover)
        buf[i + 1] = round(buf[i + 1] + (rgb[1] - buf[i + 1]) * cover)
        buf[i + 2] = round(buf[i + 2] + (rgb[0] - buf[i + 2]) * cover)


def wait_pixels(size, scale, word, frames=WAIT_FRAMES):
    """Кадры окна «СЧИТАЮ» размером size (точки экрана): карточка CARD, рамка 2 точки страницы цветом MUTED, знак
    загрузки — кольцо цветом LINE с дугой в четверть цветом MUTED, повёрнутой на k/frames оборота по часовой (как
    .cx-spin страницы), — и слово: word = (ширина, высота, маска покрытия точки буквой 0…255) — его рисует Windows
    (Native.word_mask). Знак и слово — строкой посередине высоты, слева отступ, как у окна ответа. -> [bytes BGRA] по
    кадру, плотность ALPHA. Кадры отличаются только квадратом знака."""
    w, h = size
    base = bytearray(bytes((CARD[2], CARD[1], CARD[0])) * (w * h))
    edge = max(1, round(2 * scale))
    rim = bytes((MUTED[2], MUTED[1], MUTED[0]))
    for y in range(h):
        row = y * w * 3
        if y < edge or y >= h - edge:
            base[row:row + w * 3] = rim * w
        else:
            base[row:row + edge * 3] = rim * edge
            base[row + (w - edge) * 3:row + w * 3] = rim * edge
    ring = max(6, round(20 * scale))            # .66em слова 30 точек
    thick = max(1.5, 3.3 * scale)               # .11em
    left = edge + round(14 * scale)
    top = (h - ring) // 2
    ww, wh, mask = word
    wx, wy = left + ring + round(10 * scale), (h - wh) // 2
    for y in range(max(edge, wy), min(h - edge, wy + wh)):
        for x in range(max(edge, wx), min(w - edge, wx + ww)):
            m = mask[(y - wy) * ww + (x - wx)]
            if m:
                _mix(base, (y * w + x) * 3, MUTED, m / 255)
    r_out, r_in, mid = ring / 2, ring / 2 - thick, ring / 2
    out = []
    for k in range(frames):
        buf = bytearray(base)
        turn = 2 * math.pi * k / frames
        for y in range(ring):
            for x in range(ring):
                if not (0 <= top + y < h and 0 <= left + x < w):
                    continue
                dx, dy = x + 0.5 - mid, y + 0.5 - mid
                d = math.hypot(dx, dy)
                cover = min(1.0, max(0.0, r_out - d + 0.5)) * min(1.0, max(0.0, d - r_in + 0.5))
                if cover <= 0:
                    continue
                # дуга — верхняя четверть кольца (ось y вниз: от -135° до -45°), повёрнутая на turn по часовой
                ang = (math.atan2(dy, dx) - turn) % (2 * math.pi)
                _mix(buf, ((top + y) * w + left + x) * 3, MUTED if 1.25 * math.pi <= ang <= 1.75 * math.pi else LINE, cover)
        out.append(_premul(buf, ALPHA))
    return out


def shade_pixels(size):
    """Подсветка нажатой кнопки: прямоугольник size цветом ACCENT плотностью PRESS_SHADE. -> bytes BGRA."""
    w, h = size
    a = round(255 * PRESS_SHADE)
    return _premul(bytes((ACCENT[2], ACCENT[1], ACCENT[0])) * (w * h), a)


class Bridge:
    """То, что страница зовёт у программы (window.pywebview.api) — одно: box. pywebview отдаёт странице все методы
    объекта без подчёркивания в имени, поэтому здесь нет ничего, кроме него."""

    def __init__(self):
        self._boxes, self._spots, self._rooms, self._asks = {}, {}, {}, {}
        self._counts = {}       # сколько раз страница окна говорила (box): новый ответ — она жива и слушает
        self._edges = {}        # цвет рамки окна (r, g, b) — у ответа: им рисуется линия к предмету
        self._drawn = {}        # время копии, которую окно рисует: у ответа — предмета, у карточки — камня
        self._presses = {}      # у ответа — кнопка клавиши «Сравнить / Надеть» (F2): её программа сама нажимает в миг F2
        self._labels = {}       # у ответа — слово «СЧИТАЮ» на языке страницы: его пишет окно «СЧИТАЮ» программы

    def box(self, part, height, ratio=None, spots=None, room=None, keys=None, edge=None, at=None, press=None,
            label=None):
        """Страница окна part говорит высоту своего содержимого (0 — показывать нечего), сколько точек экрана в её
        точке (devicePixelRatio: масштаб Windows × масштаб, который программа задала странице, — Win.zoom) и где на ней
        кнопки (spots: [[x, y, ширина, высота], …] в точках страницы) — по ним
        нажимают и без клавиши. Список говорит ещё, сколько строк имён он считает разрешёнными в свёрнутом виде
        (room): программа сверяет со своим счётом. Карточка камня говорит, нужна ли ей клавиатура (keys): 0 — нет,
        иначе номер просьбы — каждое нажатие в поле просит заново. Ответ говорит цвет своей рамки (edge: «rgb(r, g, b)»)
        — им программа рисует линию от предмета к нему. Ответ и карточка камня говорят и время копии, которую рисуют
        (at — как в состоянии программы): пока у программы копия новее, окна не видно (Overlay.step). Ответ говорит и где
        его кнопка с клавишей F2 (press: [x, y, ширина, высота] в точках страницы — в миг F2 программа сама рисует её
        нажатой) и слово «СЧИТАЮ» на языке страницы (label — его пишет окно ожидания программы)."""
        if part in SIZE and isinstance(height, (int, float)) and 0 <= height < 10000:
            ok = isinstance(ratio, (int, float)) and not isinstance(ratio, bool) and 0.25 <= ratio <= 8
            self._boxes[part] = (int(height), float(ratio) if ok else None)
            self._spots[part] = self._rects(spots)
            ok = isinstance(room, (int, float)) and not isinstance(room, bool) and room in range(1, FOLD_MAX + 1)
            self._rooms[part] = int(room) if ok else None
            ok = isinstance(keys, int) and not isinstance(keys, bool) and 0 <= keys < 10 ** 9
            self._asks[part] = keys if ok else 0
            self._edges[part] = colour(edge)
            ok = isinstance(at, (int, float)) and not isinstance(at, bool) and 0 < at < 10 ** 11
            self._drawn[part] = float(at) if ok else None
            rect = self._rects([press])
            self._presses[part] = rect[0] if rect else None
            self._labels[part] = label.strip()[:40] if isinstance(label, str) and label.strip() else None
            self._counts[part] = self._counts.get(part, 0) + 1

    @staticmethod
    def _rects(spots):
        out = []
        for r in (spots if isinstance(spots, (list, tuple)) else ())[:24]:
            if (isinstance(r, (list, tuple)) and len(r) == 4
                    and all(isinstance(n, (int, float)) and not isinstance(n, bool) and 0 <= n < 10000 for n in r)):
                out.append(tuple(float(n) for n in r))
        return tuple(out)

    def _size(self, part):
        return self._boxes.get(part, (0, None))

    def _places(self, part):
        return self._spots.get(part, ())

    def _room(self, part):
        return self._rooms.get(part)

    def _keys(self, part):
        return self._asks.get(part, 0)

    def _heard(self, part):
        return self._counts.get(part, 0)

    def _edge(self, part):
        return self._edges.get(part)

    def _at(self, part):
        return self._drawn.get(part)

    def _press(self, part):
        return self._presses.get(part)

    def _label(self, part):
        return self._labels.get(part)


# --- Windows -------------------------------------------------------------------------------------------------------

GWL_EXSTYLE = -20
WS_EX_TOPMOST, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_LAYERED, WS_EX_NOACTIVATE = 0x8, 0x20, 0x80, 0x80000, 0x8000000
WS_EX_APPWINDOW = 0x40000       # «окно — на панель задач»: WinForms ставит его каждому окну; окну поверх игры оно не нужно
DRESS = WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_NOACTIVATE
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x1, 0x2, 0x4, 0x10, 0x40
HWND_TOPMOST = -1
PARK = (-32000, -32000)     # «убранное» окно стоит за краем экрана: скрытое по-настоящему перестаёт считать страницу


class Win:
    """Системные вызовы Windows, которые нужны окнам поверх игры."""

    def __init__(self):
        if sys.platform != 'win32':
            raise OSError('windows only')
        from ctypes import wintypes as w
        self.w = w
        u = self.u = ctypes.WinDLL('user32', use_last_error=True)
        k = self.k = ctypes.WinDLL('kernel32', use_last_error=True)
        u.GetForegroundWindow.restype = w.HWND
        u.WindowFromPoint.argtypes, u.WindowFromPoint.restype = [w.POINT], w.HWND
        u.GetAncestor.argtypes, u.GetAncestor.restype = [w.HWND, w.UINT], w.HWND
        u.IsWindow.argtypes, u.IsWindow.restype = [w.HWND], w.BOOL
        u.IsIconic.argtypes, u.IsIconic.restype = [w.HWND], w.BOOL
        u.IsWindowVisible.argtypes, u.IsWindowVisible.restype = [w.HWND], w.BOOL
        u.GetClientRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
        u.ClientToScreen.argtypes = [w.HWND, ctypes.POINTER(w.POINT)]
        u.GetCursorPos.argtypes = [ctypes.POINTER(w.POINT)]
        u.GetAsyncKeyState.argtypes, u.GetAsyncKeyState.restype = [ctypes.c_int], ctypes.c_short
        u.SetWindowPos.argtypes = [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT]
        u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
        u.SetForegroundWindow.argtypes, u.SetForegroundWindow.restype = [w.HWND], w.BOOL
        u.BringWindowToTop.argtypes = [w.HWND]
        u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
        u.GetWindowThreadProcessId.restype = w.DWORD
        u.AttachThreadInput.argtypes = [w.DWORD, w.DWORD, w.BOOL]
        u.SetLayeredWindowAttributes.argtypes = [w.HWND, w.DWORD, ctypes.c_ubyte, w.DWORD]
        u.MonitorFromWindow.argtypes, u.MonitorFromWindow.restype = [w.HWND, w.DWORD], w.HANDLE
        u.GetDpiForWindow.argtypes, u.GetDpiForWindow.restype = [w.HWND], w.UINT
        get, put = getattr(u, 'GetWindowLongPtrW', u.GetWindowLongW), getattr(u, 'SetWindowLongPtrW', u.SetWindowLongW)
        get.argtypes, get.restype = [w.HWND, ctypes.c_int], ctypes.c_ssize_t
        put.argtypes, put.restype = [w.HWND, ctypes.c_int, ctypes.c_ssize_t], ctypes.c_ssize_t
        self._get, self._put = get, put
        k.GetCurrentThreadId.restype = w.DWORD
        try:
            s = self.shcore = ctypes.WinDLL('shcore', use_last_error=True)
            s.GetDpiForMonitor.argtypes = [w.HANDLE, ctypes.c_int, ctypes.POINTER(w.UINT), ctypes.POINTER(w.UINT)]
        except OSError:
            self.shcore = None

    def foreground(self):
        return self.u.GetForegroundWindow()

    def exists(self, hwnd):
        return bool(hwnd) and bool(self.u.IsWindow(hwnd))

    def alive(self, hwnd):
        """Окно есть и не свёрнуто."""
        return self.exists(hwnd) and not self.u.IsIconic(hwnd)

    def client(self, hwnd):
        """Клиентская область окна на экране: (x, y, ширина, высота); None — окна нет."""
        r, p = self.w.RECT(), self.w.POINT(0, 0)
        if not self.u.GetClientRect(hwnd, ctypes.byref(r)) or not self.u.ClientToScreen(hwnd, ctypes.byref(p)):
            return None
        return (p.x, p.y, r.right - r.left, r.bottom - r.top)

    def scale(self, hwnd):
        """Масштаб монитора, на котором стоит окно (1.5 при 150%). Нужен, пока страница не сказала свой."""
        dpi = 0
        if self.shcore is not None:
            x, y = self.w.UINT(0), self.w.UINT(0)
            mon = self.u.MonitorFromWindow(hwnd, 2)                    # MONITOR_DEFAULTTONEAREST
            if mon and self.shcore.GetDpiForMonitor(mon, 0, ctypes.byref(x), ctypes.byref(y)) == 0:
                dpi = x.value
        return (dpi or self.u.GetDpiForWindow(hwnd) or 96) / 96

    def under(self, point):
        """Окно верхнего уровня, которое получило бы щелчок в этой точке экрана. Сквозные для мыши окна (наши окна со
        страницей, чужие прозрачные окна поверх игры) Windows при этом пропускает — как и сам щелчок."""
        hwnd = self.u.WindowFromPoint(self.w.POINT(int(point[0]), int(point[1])))
        return self.u.GetAncestor(hwnd, 2) if hwnd else None           # GA_ROOT

    def cursor(self):
        p = self.w.POINT()
        return (p.x, p.y) if self.u.GetCursorPos(ctypes.byref(p)) else None

    def key_down(self, vk):
        return bool(self.u.GetAsyncKeyState(vk) & 0x8000)

    def dressed(self, hwnd):
        """Свойства окна со страницей на месте и окно показано (WinForms при смене своих свойств их сбрасывает)."""
        ex = self._get(hwnd, GWL_EXSTYLE)
        return ex & DRESS == DRESS and not ex & WS_EX_APPWINDOW and bool(self.u.IsWindowVisible(hwnd))

    def dress(self, hwnd, size):
        """Свойства окна со страницей: поверх всех, не активируется, сквозное для мыши, без кнопки на панели задач.
        Окно получает размер страницы и встаёт за край экрана — показанным, но без активации. Стиль меняется у
        скрытого окна: так панель задач не оставляет его кнопку."""
        self.u.ShowWindow(hwnd, 0)
        self._put(hwnd, GWL_EXSTYLE, (self._get(hwnd, GWL_EXSTYLE) | DRESS | WS_EX_TOPMOST) & ~WS_EX_APPWINDOW)
        self.u.SetLayeredWindowAttributes(hwnd, 0, ALPHA, 2)           # LWA_ALPHA
        self.u.SetWindowPos(hwnd, HWND_TOPMOST, PARK[0], PARK[1], size[0], size[1], SWP_NOACTIVATE)
        self.u.ShowWindow(hwnd, 4)                                      # SW_SHOWNOACTIVATE

    def fix_page(self, window, size, bottom):
        """Страница внутри окна pywebview — постоянного размера size (точки экрана) и закреплена за нижний край окна
        (bottom) или за верхний. Тогда окно меняет высоту, а страница на экране не двигается и под новый размер не
        перерисовывается. Свойства элемента WinForms меняются в потоке окна."""
        from System import Func, Type                      # pythonnet: его уже загрузил pywebview
        from System.Drawing import Point, Size
        import System.Windows.Forms as WinForms
        form = window.native
        page = form.browser.webview                        # элемент WebView2 внутри окна

        def fix():
            page.Dock = getattr(WinForms.DockStyle, 'None')
            page.Anchor = (WinForms.AnchorStyles.Bottom if bottom else WinForms.AnchorStyles.Top) | WinForms.AnchorStyles.Left
            page.Size = Size(size[0], size[1])
            page.Location = Point(0, form.ClientSize.Height - size[1] if bottom else 0)
        form.Invoke(Func[Type](fix))

    def zoom(self, window, factor):
        """Масштаб страницы в окне pywebview (ZoomFactor элемента WebView2): точка страницы — factor × масштаб Windows
        точек экрана; devicePixelRatio страницы — столько же. Держится и после перезагрузки страницы, и после перехода на
        другой адрес (проверено 2026-12-04 на WebView2 этого компьютера); раскладка страницы — в её точках, как была.
        Свойство элемента WinForms меняется в потоке окна, как у fix_page."""
        from System import Func, Type                      # pythonnet: его уже загрузил pywebview
        form = window.native
        page = form.browser.webview

        def put():
            page.ZoomFactor = float(factor)
        form.Invoke(Func[Type](put))

    def focus_page(self, window):
        """Клавиатура — странице окна pywebview: окно активно (to_front), элемент WebView2 получает фокус — в потоке
        окна, как у fix_page."""
        from System import Func, Type                      # pythonnet: его уже загрузил pywebview
        form = window.native
        page = form.browser.webview

        def focus():
            form.Activate()
            page.Focus()
        form.Invoke(Func[Type](focus))

    def fade(self, hwnd, alpha):
        """Плотность окна со страницей: 255 — непрозрачное."""
        self.u.SetLayeredWindowAttributes(hwnd, 0, alpha, 2)           # LWA_ALPHA

    def place(self, hwnd, box):
        """Поставить окно в box (x, y, ширина, высота) — поверх всех, без активации."""
        self.u.SetWindowPos(hwnd, HWND_TOPMOST, box[0], box[1], box[2], box[3], SWP_NOACTIVATE | SWP_SHOWWINDOW)

    def park(self, hwnd):
        self.u.SetWindowPos(hwnd, None, PARK[0], PARK[1], 0, 0, SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOZORDER)

    def to_front(self, hwnd):
        """Окно — вперёд (и из свёрнутого). Зовётся по своей клавише игрока: Windows в ответ на неё это разрешает; не
        разрешила — тот же вызов с подключением к очереди ввода активного окна."""
        u = self.u
        if not self.exists(hwnd):
            return False
        if u.IsIconic(hwnd):
            u.ShowWindow(hwnd, 9)                                       # SW_RESTORE
        if u.SetForegroundWindow(hwnd) and u.GetForegroundWindow() == hwnd:
            return True
        fg = u.GetForegroundWindow()
        mine, other = self.k.GetCurrentThreadId(), u.GetWindowThreadProcessId(fg, None) if fg else 0
        if other and other != mine and u.AttachThreadInput(mine, other, True):
            try:
                u.BringWindowToTop(hwnd)
                u.SetForegroundWindow(hwnd)
            finally:
                u.AttachThreadInput(mine, other, False)
        return u.GetForegroundWindow() == hwnd


class Glass:
    """Невидимое окно программы поверх окна со страницей: ловит щелчок и движение мыши. Само не активируется
    (WM_MOUSEACTIVATE -> «не активировать») — активным остаётся то окно, что было. Живёт в своём потоке со своей
    очередью сообщений; on_click(x, y) и on_move(x, y) зовутся в этом потоке — точки внутри стекла, экранные;
    on_leave() — курсор ушёл со стекла.

    Стёкол три. Одно закрывает окно целиком, пока зажата клавиша и курсор над окном. Другое лежит только на кнопках
    окна ответа (cover с местами spots): по ним нажимают и без клавиши, а всё остальное окно мышь пропускает в игру.
    Третье лежит на всей карточке путевого камня: её нажимают без клавиши, колесо её прокручивает (on_wheel(x, y,
    delta): delta — шаги колеса, 120 на щелчок, вверх — больше нуля)."""

    COUNT = [0]

    def __init__(self, on_click, on_move, on_leave=None, on_wheel=None):
        from ctypes import wintypes as w
        Glass.COUNT[0] += 1
        self.name = 'PoE2RunbookGlass%d' % Glass.COUNT[0]      # у класса окна одна функция окна — у каждого стекла свой
        self.w, self.on_click, self.on_move, self.on_leave, self.on_wheel = w, on_click, on_move, on_leave, on_wheel
        self.hwnd, self.shown, self._tracked = None, None, False
        self.u = ctypes.WinDLL('user32', use_last_error=True)
        self.k = ctypes.WinDLL('kernel32', use_last_error=True)
        g = self.g = ctypes.WinDLL('gdi32', use_last_error=True)
        g.CreateRectRgn.argtypes, g.CreateRectRgn.restype = [ctypes.c_int] * 4, w.HRGN
        g.CombineRgn.argtypes = [w.HRGN, w.HRGN, w.HRGN, ctypes.c_int]
        g.DeleteObject.argtypes = [w.HANDLE]
        self.u.SetWindowRgn.argtypes = [w.HWND, w.HRGN, w.BOOL]
        self._ready = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()
        self._ready.wait(5)

    def _run(self):
        w, u, k = self.w, self.u, self.k
        lresult = ctypes.c_ssize_t
        proc_type = ctypes.WINFUNCTYPE(lresult, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

        class WNDCLASS(ctypes.Structure):
            _fields_ = [('style', w.UINT), ('lpfnWndProc', proc_type), ('cbClsExtra', ctypes.c_int),
                        ('cbWndExtra', ctypes.c_int), ('hInstance', w.HINSTANCE), ('hIcon', w.HANDLE),
                        ('hCursor', w.HANDLE), ('hbrBackground', w.HANDLE), ('lpszMenuName', w.LPCWSTR),
                        ('lpszClassName', w.LPCWSTR)]

        class TRACKMOUSEEVENT(ctypes.Structure):
            _fields_ = [('cbSize', w.DWORD), ('dwFlags', w.DWORD), ('hwndTrack', w.HWND), ('dwHoverTime', w.DWORD)]

        u.DefWindowProcW.argtypes, u.DefWindowProcW.restype = [w.HWND, w.UINT, w.WPARAM, w.LPARAM], lresult
        u.RegisterClassW.argtypes, u.RegisterClassW.restype = [ctypes.POINTER(WNDCLASS)], w.ATOM
        u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                      ctypes.c_int, w.HWND, w.HANDLE, w.HINSTANCE, w.LPVOID]
        u.CreateWindowExW.restype = w.HWND
        u.GetMessageW.argtypes = [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT]
        u.TranslateMessage.argtypes = u.DispatchMessageW.argtypes = [ctypes.POINTER(w.MSG)]
        u.LoadCursorW.argtypes, u.LoadCursorW.restype = [w.HINSTANCE, w.LPCWSTR], w.HANDLE
        u.SetLayeredWindowAttributes.argtypes = [w.HWND, w.DWORD, ctypes.c_ubyte, w.DWORD]
        u.SetWindowPos.argtypes = [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT]
        u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
        u.TrackMouseEvent.argtypes = [ctypes.POINTER(TRACKMOUSEEVENT)]
        u.ScreenToClient.argtypes = [w.HWND, ctypes.POINTER(w.POINT)]
        k.GetModuleHandleW.argtypes, k.GetModuleHandleW.restype = [w.LPCWSTR], w.HMODULE

        def xy(lp):
            return ctypes.c_short(lp & 0xffff).value, ctypes.c_short((lp >> 16) & 0xffff).value

        def proc(hwnd, msg, wp, lp):
            try:
                if msg == 0x0021:                       # WM_MOUSEACTIVATE
                    return 3                            # MA_NOACTIVATE: щелчок окно не активирует
                if msg == 0x0201:                       # WM_LBUTTONDOWN
                    self.on_click(*xy(lp))
                    return 0
                if msg == 0x0200:                       # WM_MOUSEMOVE
                    if not self._tracked:               # попросить Windows сказать, когда курсор уйдёт со стекла
                        self._tracked = True
                        u.TrackMouseEvent(ctypes.byref(TRACKMOUSEEVENT(ctypes.sizeof(TRACKMOUSEEVENT), 2, hwnd, 0)))
                    self.on_move(*xy(lp))
                    return 0
                if msg == 0x02A3:                       # WM_MOUSELEAVE
                    self._tracked = False
                    if self.on_leave is not None:
                        self.on_leave()
                    return 0
                if msg == 0x020A and self.on_wheel is not None:     # WM_MOUSEWHEEL: точка — экранная
                    p = w.POINT(*xy(lp))
                    u.ScreenToClient(hwnd, ctypes.byref(p))
                    self.on_wheel(p.x, p.y, ctypes.c_short((wp >> 16) & 0xffff).value)
                    return 0
            except Exception as e:                      # ошибка обработчика не должна ронять очередь сообщений
                print('overlay glass: %r' % (e,), flush=True)
            return u.DefWindowProcW(hwnd, msg, wp, lp)

        self._proc = proc_type(proc)                    # держим ссылку: иначе функцию соберёт сборщик мусора
        inst = k.GetModuleHandleW(None)
        hand = u.LoadCursorW(None, ctypes.cast(32649, w.LPCWSTR))      # курсор-рука: видно, что сейчас нажмётся
        cls = WNDCLASS(0, self._proc, 0, 0, inst, None, hand, None, None, self.name)
        u.RegisterClassW(ctypes.byref(cls))
        self.hwnd = u.CreateWindowExW(WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST, self.name, '',
                                      0x80000000, 0, 0, 10, 10, None, None, inst, None)       # WS_POPUP
        u.SetLayeredWindowAttributes(self.hwnd, 0, 1, 2)   # почти невидимо; совсем прозрачное окно мышь не ловит
        self._ready.set()
        msg = w.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u.TranslateMessage(ctypes.byref(msg))
            u.DispatchMessageW(ctypes.byref(msg))

    def cover(self, box, spots=None):
        """Встать поверх прямоугольника box (без активации). spots — места внутри него (x, y, ширина, высота): мышь
        ловится только в них, остальное стекло для неё не существует; None — ловится во всём прямоугольнике."""
        key = (box, tuple(spots) if spots is not None else None)
        if not self.hwnd or key == self.shown:
            return
        self.shown = key
        rgn = None
        if spots is not None:
            rgn = self.g.CreateRectRgn(0, 0, 0, 0)
            for x, y, w, h in spots:
                part = self.g.CreateRectRgn(x, y, x + w, y + h)
                self.g.CombineRgn(rgn, rgn, part, 2)                    # RGN_OR
                self.g.DeleteObject(part)
        if not self.u.SetWindowRgn(self.hwnd, rgn, False) and rgn:
            self.g.DeleteObject(rgn)                                    # область не взята — она осталась нашей
        self.u.SetWindowPos(self.hwnd, HWND_TOPMOST, box[0], box[1], box[2], box[3], SWP_NOACTIVATE | SWP_SHOWWINDOW)

    def hide(self):
        if self.hwnd and self.shown is not None:
            self.shown = None
            self.u.ShowWindow(self.hwnd, 0)


class Taps:
    """Стекло, по которому окно нажимают без клавиши, и что от мыши пришло до следующего прохода: у окна ответа оно лежит
    на кнопках, у карточки путевого камня — на всей карточке (и колесо: карточка выше окна игры прокручивается).
    on_press(x, y) — щелчок, сразу, в потоке стекла (окно ответа подсвечивает нажатую кнопку, не дожидаясь прохода)."""

    def __init__(self, glass=None, on_press=None):
        self.clicks, self.hover, self.sent, self.left, self.wheel = [], None, None, False, []
        self.on_press = on_press
        self.glass = glass or Glass(self.click, self.move, self.leave, self.roll)

    def click(self, x, y):
        self.clicks.append((x, y))
        if self.on_press is not None:
            self.on_press(x, y)

    def move(self, x, y):
        self.hover, self.left = (x, y), False

    def leave(self):
        self.hover, self.left = None, True

    def roll(self, x, y, delta):
        self.wheel.append((x, y, delta))

    def reset(self):
        self.glass.hide()
        del self.clicks[:], self.wheel[:]
        self.hover, self.sent, self.left = None, None, False


class Leader:
    """Линия от скопированного предмета к окну ответа (их слова 2026-12-04: «от места нажатия F2 до ближайшего верхнего
    угла… линия, в цвет рамки окна сравнения… это поможет лучше помнить что я смотрю»). Своё окно программы поверх
    игры: прозрачное везде, кроме самой линии (у каждой точки своя прозрачность — UpdateLayeredWindow; окно WebView2 так
    не умеет), сквозное для мыши, не активируется, стоит прямо под окном ответа — конец линии уходит под угол его рамки.
    Окно живёт в своём потоке со своей очередью сообщений (через неё Windows говорит окну о его месте и показе); линию
    рисует тот, кто зовёт draw: картинка готовится в памяти и отдаётся окну целиком — экран при этом не читается."""

    COUNT = [0]

    def __init__(self):
        from ctypes import wintypes as w
        Leader.COUNT[0] += 1
        self.name = 'PoE2RunbookLead%d' % Leader.COUNT[0]
        self.w, self.hwnd, self.shown = w, None, None
        u = self.u = ctypes.WinDLL('user32', use_last_error=True)
        self.k = ctypes.WinDLL('kernel32', use_last_error=True)
        g = self.g = ctypes.WinDLL('gdi32', use_last_error=True)

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [('biSize', w.DWORD), ('biWidth', w.LONG), ('biHeight', w.LONG), ('biPlanes', w.WORD),
                        ('biBitCount', w.WORD), ('biCompression', w.DWORD), ('biSizeImage', w.DWORD),
                        ('biXPelsPerMeter', w.LONG), ('biYPelsPerMeter', w.LONG), ('biClrUsed', w.DWORD),
                        ('biClrImportant', w.DWORD)]

        class BLENDFUNCTION(ctypes.Structure):
            _fields_ = [('BlendOp', ctypes.c_ubyte), ('BlendFlags', ctypes.c_ubyte),
                        ('SourceConstantAlpha', ctypes.c_ubyte), ('AlphaFormat', ctypes.c_ubyte)]

        self._head, self._blend = BITMAPINFOHEADER, BLENDFUNCTION
        u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
        u.SetWindowPos.argtypes = [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT]
        u.UpdateLayeredWindow.argtypes = [w.HWND, w.HDC, ctypes.POINTER(w.POINT), ctypes.POINTER(w.SIZE), w.HDC,
                                          ctypes.POINTER(w.POINT), w.DWORD, ctypes.POINTER(BLENDFUNCTION), w.DWORD]
        u.UpdateLayeredWindow.restype = w.BOOL
        g.CreateCompatibleDC.argtypes, g.CreateCompatibleDC.restype = [w.HDC], w.HDC
        g.CreateDIBSection.argtypes = [w.HDC, ctypes.POINTER(BITMAPINFOHEADER), w.UINT, ctypes.POINTER(ctypes.c_void_p),
                                       w.HANDLE, w.DWORD]
        g.CreateDIBSection.restype = w.HBITMAP
        g.SelectObject.argtypes, g.SelectObject.restype = [w.HDC, w.HGDIOBJ], w.HGDIOBJ
        g.DeleteObject.argtypes = [w.HGDIOBJ]
        g.DeleteDC.argtypes = [w.HDC]
        self._ready = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()
        self._ready.wait(5)

    def _run(self):
        w, u, k = self.w, self.u, self.k
        lresult = ctypes.c_ssize_t
        proc_type = ctypes.WINFUNCTYPE(lresult, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

        class WNDCLASS(ctypes.Structure):
            _fields_ = [('style', w.UINT), ('lpfnWndProc', proc_type), ('cbClsExtra', ctypes.c_int),
                        ('cbWndExtra', ctypes.c_int), ('hInstance', w.HINSTANCE), ('hIcon', w.HANDLE),
                        ('hCursor', w.HANDLE), ('hbrBackground', w.HANDLE), ('lpszMenuName', w.LPCWSTR),
                        ('lpszClassName', w.LPCWSTR)]

        u.DefWindowProcW.argtypes, u.DefWindowProcW.restype = [w.HWND, w.UINT, w.WPARAM, w.LPARAM], lresult
        u.RegisterClassW.argtypes, u.RegisterClassW.restype = [ctypes.POINTER(WNDCLASS)], w.ATOM
        u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                      ctypes.c_int, w.HWND, w.HANDLE, w.HINSTANCE, w.LPVOID]
        u.CreateWindowExW.restype = w.HWND
        u.GetMessageW.argtypes = [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT]
        u.TranslateMessage.argtypes = u.DispatchMessageW.argtypes = [ctypes.POINTER(w.MSG)]
        k.GetModuleHandleW.argtypes, k.GetModuleHandleW.restype = [w.LPCWSTR], w.HMODULE

        def proc(hwnd, msg, wp, lp):
            if msg == 0x0021:                           # WM_MOUSEACTIVATE
                return 3                                # MA_NOACTIVATE
            if msg == 0x0084:                           # WM_NCHITTEST: мышь проходит сквозь окно
                return -1                               # HTTRANSPARENT
            return u.DefWindowProcW(hwnd, msg, wp, lp)

        self._proc = proc_type(proc)                    # держим ссылку: иначе функцию соберёт сборщик мусора
        inst = k.GetModuleHandleW(None)
        cls = WNDCLASS(0, self._proc, 0, 0, inst, None, None, None, None, self.name)
        u.RegisterClassW(ctypes.byref(cls))
        self.hwnd = u.CreateWindowExW(WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST,
                                      self.name, '', 0x80000000, 0, 0, 1, 1, None, None, inst, None)       # WS_POPUP
        self._ready.set()
        msg = w.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u.TranslateMessage(ctypes.byref(msg))
            u.DispatchMessageW(ctypes.byref(msg))

    def draw(self, rect, a, b, width, rgb, alpha, below):
        """Нарисовать линию: место окна линии rect (x, y, ширина, высота — точки экрана), концы a и b в его точках,
        толщина width, цвет rgb, плотность alpha; окно встаёт прямо под окном below. То же, что уже нарисовано, — не
        рисуется снова."""
        key = (rect, a, b, width, rgb, alpha, below)
        if not self.hwnd or key == self.shown:
            return
        self.shown = key
        w, u, g = self.w, self.u, self.g
        x, y, wd, ht = rect
        bits = line_pixels((wd, ht), a, b, width, rgb, alpha)
        head = self._head(ctypes.sizeof(self._head), wd, -ht, 1, 32, 0, 0, 0, 0, 0, 0)      # точки сверху вниз
        mem = g.CreateCompatibleDC(None)                # контекст в памяти — не экран
        ptr = ctypes.c_void_p()
        bmp = g.CreateDIBSection(mem, ctypes.byref(head), 0, ctypes.byref(ptr), None, 0)
        try:
            if not bmp or not ptr.value:
                return
            ctypes.memmove(ptr, bytes(bits), len(bits))
            old = g.SelectObject(mem, bmp)
            blend = self._blend(0, 0, 255, 1)           # AC_SRC_OVER, своя прозрачность у каждой точки (AC_SRC_ALPHA)
            ok = u.UpdateLayeredWindow(self.hwnd, None, ctypes.byref(w.POINT(x, y)), ctypes.byref(w.SIZE(wd, ht)), mem,
                                       ctypes.byref(w.POINT(0, 0)), 0, ctypes.byref(blend), 2)     # ULW_ALPHA
            g.SelectObject(mem, old)
            if not ok:
                print('overlay lead: UpdateLayeredWindow %d' % ctypes.get_last_error(), flush=True)
                return
            # прямо под окном ответа: конец линии уходит под угол его рамки
            u.SetWindowPos(self.hwnd, below or HWND_TOPMOST, 0, 0, 0, 0,
                           SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW)
        finally:
            if bmp:
                g.DeleteObject(bmp)
            g.DeleteDC(mem)

    def hide(self):
        if self.hwnd and self.shown is not None:
            self.shown = None
            self.u.ShowWindow(self.hwnd, 0)


class Native:
    """Своё окно программы поверх игры с картинкой, которую рисует сама программа: окно «СЧИТАЮ» в миг F2 и подсветка
    нажатой кнопки — ответ на ввод на месте, не дожидаясь страницы (разбор 2026-12-10). Как окно линии (Leader): у каждой
    точки своя прозрачность (UpdateLayeredWindow), сквозное для мыши, не активируется, поверх всех; живёт в своём потоке
    со своей очередью сообщений, показывают его из любого потока — картинка готовится в памяти и отдаётся окну целиком,
    экран не читается. Кадры готовятся заранее (ready — в контексты памяти, в проходе окон поверх игры), показ — один
    вызов Windows с местом (show; play / put — то же с подготовкой), уборка — за край экрана: показ не ждёт
    интерпретатор, даже когда его держит счёт. Кадров несколько — по кругу в своём потоке (знак загрузки вращается),
    пока окно не убрали или не показали другое. word_mask — слово, нарисованное Windows в памяти: доля покрытия точки
    буквой."""

    COUNT = [0]

    def __init__(self, tag='Native'):
        from ctypes import wintypes as w
        Native.COUNT[0] += 1
        self.name = 'PoE2Runbook%s%d' % (tag, Native.COUNT[0])
        self.w, self.hwnd, self.shown = w, None, None
        self._lock = threading.Lock()
        self._show = 0          # номер показа: поток кадров живёт, пока номер тот же
        self._dcs = {}          # ключ картинки -> (размер, [(контекст в памяти, рисунок, прежний рисунок)]) — готовые кадры
        self._on = None         # ключ картинки на экране: её готовые кадры не выбрасываются
        u = self.u = ctypes.WinDLL('user32', use_last_error=True)
        self.k = ctypes.WinDLL('kernel32', use_last_error=True)
        g = self.g = ctypes.WinDLL('gdi32', use_last_error=True)

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [('biSize', w.DWORD), ('biWidth', w.LONG), ('biHeight', w.LONG), ('biPlanes', w.WORD),
                        ('biBitCount', w.WORD), ('biCompression', w.DWORD), ('biSizeImage', w.DWORD),
                        ('biXPelsPerMeter', w.LONG), ('biYPelsPerMeter', w.LONG), ('biClrUsed', w.DWORD),
                        ('biClrImportant', w.DWORD)]

        class BLENDFUNCTION(ctypes.Structure):
            _fields_ = [('BlendOp', ctypes.c_ubyte), ('BlendFlags', ctypes.c_ubyte),
                        ('SourceConstantAlpha', ctypes.c_ubyte), ('AlphaFormat', ctypes.c_ubyte)]

        self._head, self._blend = BITMAPINFOHEADER, BLENDFUNCTION
        u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
        u.SetWindowPos.argtypes = [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT]
        u.UpdateLayeredWindow.argtypes = [w.HWND, w.HDC, ctypes.POINTER(w.POINT), ctypes.POINTER(w.SIZE), w.HDC,
                                          ctypes.POINTER(w.POINT), w.DWORD, ctypes.POINTER(BLENDFUNCTION), w.DWORD]
        u.UpdateLayeredWindow.restype = w.BOOL
        g.CreateCompatibleDC.argtypes, g.CreateCompatibleDC.restype = [w.HDC], w.HDC
        g.CreateDIBSection.argtypes = [w.HDC, ctypes.POINTER(BITMAPINFOHEADER), w.UINT, ctypes.POINTER(ctypes.c_void_p),
                                       w.HANDLE, w.DWORD]
        g.CreateDIBSection.restype = w.HBITMAP
        g.SelectObject.argtypes, g.SelectObject.restype = [w.HDC, w.HGDIOBJ], w.HGDIOBJ
        g.DeleteObject.argtypes = [w.HGDIOBJ]
        g.DeleteDC.argtypes = [w.HDC]
        g.CreateFontW.argtypes = [ctypes.c_int] * 5 + [w.DWORD] * 8 + [w.LPCWSTR]
        g.CreateFontW.restype = w.HFONT
        g.GetTextExtentPoint32W.argtypes = [w.HDC, w.LPCWSTR, ctypes.c_int, ctypes.POINTER(w.SIZE)]
        g.SetBkMode.argtypes = [w.HDC, ctypes.c_int]
        g.SetTextColor.argtypes = [w.HDC, w.DWORD]
        g.TextOutW.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int, w.LPCWSTR, ctypes.c_int]
        g.GdiFlush.argtypes = []
        self._ready = threading.Event()
        self._kick = threading.Event()     # кадров несколько — поток вращения берёт показ (свой поток с начала: запуск
        self._job = None                   # нового потока в миг показа ждал бы интерпретатор)
        threading.Thread(target=self._run, daemon=True).start()
        threading.Thread(target=self._spin, daemon=True).start()
        self._ready.wait(5)

    def _run(self):
        w, u, k = self.w, self.u, self.k
        lresult = ctypes.c_ssize_t
        proc_type = ctypes.WINFUNCTYPE(lresult, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

        class WNDCLASS(ctypes.Structure):
            _fields_ = [('style', w.UINT), ('lpfnWndProc', proc_type), ('cbClsExtra', ctypes.c_int),
                        ('cbWndExtra', ctypes.c_int), ('hInstance', w.HINSTANCE), ('hIcon', w.HANDLE),
                        ('hCursor', w.HANDLE), ('hbrBackground', w.HANDLE), ('lpszMenuName', w.LPCWSTR),
                        ('lpszClassName', w.LPCWSTR)]

        u.RegisterClassW.argtypes, u.RegisterClassW.restype = [ctypes.POINTER(WNDCLASS)], w.ATOM
        u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                      ctypes.c_int, w.HWND, w.HANDLE, w.HINSTANCE, w.LPVOID]
        u.CreateWindowExW.restype = w.HWND
        u.GetMessageW.argtypes = [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT]
        u.TranslateMessage.argtypes = u.DispatchMessageW.argtypes = [ctypes.POINTER(w.MSG)]
        k.GetModuleHandleW.argtypes, k.GetModuleHandleW.restype = [w.LPCWSTR], w.HMODULE
        # Оконная процедура — сама Windows (DefWindowProcW), без Python: сообщения, которые окну шлют показ и место из
        # других потоков, Windows обрабатывает, не дожидаясь интерпретатора, — а его может держать счёт «Крафта» (замер
        # 2026-12-10: с процедурой на Python показ рядом с одним потоком счёта занимал 250 мс, с двумя — 390 мс). Мышь
        # окно и так пропускает (WS_EX_LAYERED + WS_EX_TRANSPARENT), активным его не делает WS_EX_NOACTIVATE.
        self._proc = proc_type(ctypes.cast(u.DefWindowProcW, ctypes.c_void_p).value)
        inst = k.GetModuleHandleW(None)
        cls = WNDCLASS(0, self._proc, 0, 0, inst, None, None, None, None, self.name)
        u.RegisterClassW(ctypes.byref(cls))
        hwnd = u.CreateWindowExW(WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST,
                                 self.name, '', 0x80000000, PARK[0], PARK[1], 1, 1, None, None, inst, None)   # WS_POPUP
        # показано за краем экрана: дальше показ — одно UpdateLayeredWindow с местом, уборка — одно перемещение за край
        u.SetWindowPos(hwnd, HWND_TOPMOST, PARK[0], PARK[1], 1, 1, SWP_NOACTIVATE | SWP_SHOWWINDOW)
        self.hwnd = hwnd
        self._ready.set()
        msg = w.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u.TranslateMessage(ctypes.byref(msg))
            u.DispatchMessageW(ctypes.byref(msg))

    def ready(self, key, frames, size):
        """Кадры картинки key (BGRA, краска умножена на плотность; size — ширина и высота) — заранее в контексты памяти:
        готовит поток, у которого есть время (проход окон поверх игры); показ потом — одним вызовом Windows."""
        w, g = self.w, self.g
        with self._lock:
            if key in self._dcs:
                return True
            wd, ht = size
            if wd < 1 or ht < 1 or not frames or any(len(f) != wd * ht * 4 for f in frames):
                return False
            head = self._head(ctypes.sizeof(self._head), wd, -ht, 1, 32, 0, 0, 0, 0, 0, 0)      # точки сверху вниз
            dcs = []
            for bits in frames:
                mem = g.CreateCompatibleDC(None)        # контекст в памяти — не экран
                ptr = ctypes.c_void_p()
                bmp = g.CreateDIBSection(mem, ctypes.byref(head), 0, ctypes.byref(ptr), None, 0)
                if not bmp or not ptr.value:
                    g.DeleteDC(mem)
                    self._drop(dcs)
                    return False
                ctypes.memmove(ptr, bits, len(bits))
                dcs.append((mem, bmp, g.SelectObject(mem, bmp)))
            self._dcs[key] = (size, dcs)
            for old in [k for k in self._dcs if k != key and k != self._on][:max(0, len(self._dcs) - 8)]:
                self._drop(self._dcs.pop(old)[1])
            return True

    def _drop(self, dcs):
        for mem, bmp, old in dcs:
            self.g.SelectObject(mem, old)
            self.g.DeleteObject(bmp)
            self.g.DeleteDC(mem)

    def _update(self, xy, size, mem):
        w = self.w
        blend = self._blend(0, 0, 255, 1)               # AC_SRC_OVER, своя прозрачность у каждой точки (AC_SRC_ALPHA)
        ok = self.u.UpdateLayeredWindow(self.hwnd, None, ctypes.byref(w.POINT(*xy)), ctypes.byref(w.SIZE(*size)), mem,
                                        ctypes.byref(w.POINT(0, 0)), 0, ctypes.byref(blend), 2)     # ULW_ALPHA
        if not ok:
            print('overlay native: UpdateLayeredWindow %d' % ctypes.get_last_error(), flush=True)
        return ok

    def show(self, key, xy, period=None, top=False):
        """Показать готовую картинку key (ready) с точки экрана xy; top — поднять над всеми окнами поверх всех (подсветка
        ложится на окно ответа, а его могли поставить позже); кадров несколько — по кругу, кадр на period секунд.
        Картинки нет — ничего (False). Без top — один вызов Windows: окно и так поверх всех, а окно ответа под ним, пока
        ждём, убрано."""
        with self._lock:
            got = self._dcs.get(key)
            if not got or not self.hwnd:
                return False
            self._show += 1
            me, (size, dcs) = self._show, got
            if not self._update(xy, size, dcs[0][0]):
                return False
            if top:
                self.u.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
            self.shown, self._on = (xy, size), key
        if period and len(dcs) > 1:
            self._job = (me, key, xy, period)
            self._kick.set()
        return True

    def play(self, box, frames, period):
        """Кадры frames в box по кругу (знак загрузки вращается); готовятся здесь, если их не приготовили заранее."""
        if self.ready(id(frames), frames, (box[2], box[3])):
            self.show(id(frames), (box[0], box[1]), period)

    def put(self, box, bits):
        """Одна картинка bits в box (подсветка кнопки: одна на размер — ключ по размеру)."""
        key = ('one', box[2], box[3])
        if self.ready(key, [bits], (box[2], box[3])):
            self.show(key, (box[0], box[1]), top=True)

    def _spin(self):
        """Поток вращения: показ с несколькими кадрами — кадр за кадром по кругу, пока это тот же показ."""
        while True:
            self._kick.wait()
            self._kick.clear()
            job = self._job
            if job is None:
                continue
            me, key, xy, period = job
            k = 0
            while True:
                time.sleep(period)
                with self._lock:
                    got = self._dcs.get(key)
                    if self._show != me or not got:
                        break
                    size, dcs = got
                    k = (k + 1) % len(dcs)
                    self._update(xy, size, dcs[k][0])

    def hide(self):
        """Убрать: за край экрана (окно остаётся показанным — следующий показ одним вызовом)."""
        with self._lock:
            self._show += 1
            if self.hwnd and self.shown is not None:
                self.shown = None
                self.u.SetWindowPos(self.hwnd, None, PARK[0], PARK[1], 0, 0, SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOZORDER)

    def word_mask(self, text, px):
        """Слово text жирным «Segoe UI» высотой px точек, нарисованное Windows в памяти (сглаженно, без ClearType):
        (ширина, высота, bytes — доля покрытия каждой точки буквой 0…255, построчно сверху вниз)."""
        w, g = self.w, self.g
        font = g.CreateFontW(-max(6, int(px)), 0, 0, 0, 700, 0, 0, 0, 1, 0, 0, 4, 0, 'Segoe UI')   # ANTIALIASED_QUALITY
        mem = g.CreateCompatibleDC(None)
        old_font = g.SelectObject(mem, font)
        try:
            size = w.SIZE()
            g.GetTextExtentPoint32W(mem, text, len(text), ctypes.byref(size))
            wd, ht = max(1, size.cx + 2), max(1, size.cy + 2)
            head = self._head(ctypes.sizeof(self._head), wd, -ht, 1, 32, 0, 0, 0, 0, 0, 0)
            ptr = ctypes.c_void_p()
            bmp = g.CreateDIBSection(mem, ctypes.byref(head), 0, ctypes.byref(ptr), None, 0)
            if not bmp or not ptr.value:
                return 1, 1, b'\x00'
            old_bmp = g.SelectObject(mem, bmp)
            g.SetBkMode(mem, 1)                         # TRANSPARENT: фон — нули картинки (чёрный)
            g.SetTextColor(mem, 0x00FFFFFF)             # белые буквы: яркость точки — её покрытие буквой
            g.TextOutW(mem, 1, 1, text, len(text))
            g.GdiFlush()
            raw = ctypes.string_at(ptr, wd * ht * 4)
            g.SelectObject(mem, old_bmp)
            g.DeleteObject(bmp)
            return wd, ht, bytes(raw[1::4])
        finally:
            g.SelectObject(mem, old_font)
            g.DeleteObject(font)
            g.DeleteDC(mem)


class Pane:
    """Одно окно со страницей: его окно pywebview и место на экране."""

    def __init__(self, part, window):
        self.part, self.window = part, window
        self.hwnd = None
        self.box = None         # где окно стоит на экране; None — убрано за край экрана
        self.fixed = None       # размер страницы внутри окна, когда он закреплён (точки экрана)
        self.dy = 0             # на сколько верх страницы выше верха окна (у списка: страница прижата к низу)
        self.scale = 1.0        # сколько точек экрана в точке страницы
        self.level = 0          # что знает страница о клавише: 0 — не зажата, 1 — зажата, 2 — зажата и курсор над окном
                                # (окну дерева клавишу говорят и убранному: оно само решает, показаться ли)
        self.alpha = None       # плотность, которая задана окну сейчас
        self.zoom = 1.0         # масштаб страницы, заданный окну (Win.zoom); 1 — свой масштаб WebView2
        self.zoom_retry = 0.0   # не вышло задать — когда пробовать снова
        self.room = None        # сколько строк имён свёрнутого списка странице сказано в последний раз, и когда
        self.room_at = 0.0
        self.room_heard = 0     # на какой по счёту ответ страницы сказано
        self.room_wait = None   # с какого времени страница говорит другое число строк (её список ещё не той высоты)
        self.seen = None        # (место, когда проверяли, видно ли там окно игры)
        self.asked = 0          # карточка камня: последняя просьба страницы о клавиатуре, которую уже исполнили
        self.typing = False     # карточка камня: клавиатура у неё или вот-вот будет (её окно выводится вперёд)
        self.keys = None        # что с клавиатурой: 'ask' — окно карточки выводится вперёд, 'typing' — оно впереди,
                                # 'back' — вперёд выводится игра; None — клавиатура у игры
        self.keys_at = 0.0      # когда началось 'ask' или 'back'
        self.retried = False    # в этом 'ask' / 'back' вывод вперёд уже повторяли


class Overlay:
    """Окна поверх игры: следит за окном игры, ставит и убирает окна, включает нажатия по зажатой клавише.

    Окна стоят, пока окно игры ВИДНО под ними: оно не свёрнуто и в этом месте не закрыто чужим окном. Активно ли оно —
    не важно (их слова после первого запуска 2026-11-25: «плашка пропадает когда игровое окно не в фокусе, это
    специально так сделано или это просто баг?»): игра стоит в окне рядом с программой, и список при ней — часть игры.
    Игрок ушёл в окно, которое игру закрывает (так выходит у игры на весь экран), — окна убираются.

    И ещё окна убраны, пока герой вне игры — экран входа, выбор персонажа (playing: тот же признак из лога игры, по
    которому программа останавливает время и пишет «вне игры»): там показывать нечего, а список вставал поверх кнопки
    «Войти» (их снимок 2026-11-25: «окно появилось, когда я вне игры… можем ли мы его использовать чтобы скрывать»).

    Клавиша (Alt): зажата — страницы всех окон показывают рамку, где бы ни была мышь («alt срабатывает только когда
    мышка находится над нашей плашкой» — без отклика казалось, что клавиша не работает); курсор над окном — встаёт
    стекло, окно раскрыто целиком, по нему можно нажимать. Раскрывается список только под курсором: иначе он рос бы
    поверх ответа каждый раз, когда игрок держит Alt, читая тиры предмета.

    Карточка путевого камня стоит сверху по центру; мышь ловит вся она, без клавиши (третье стекло, taps['way']); пока
    она открыта, окно дерева под клавишей не показывается — окно, которое игрок вызвал сам, главнее. Нажатие в её поле —
    страница просит клавиатуру: окно карточки становится активным; карта выбрана или Esc в пустом поле — клавиатура
    снова у игры; игрок нажал мимо карточки — игра активна и так, странице сказано.

    Кнопки окна ответа («Надеть», ✕, выбор слота) нажимаются и без клавиши: второе стекло (taps['answer']) лежит только
    на них, остальное окно мышь пропускает в игру. Их слова из игры 2026-11-25: «хочется нажать без alt чтобы надеть или
    закрыть… alt очень удобно для нижней панели, но для попапов хочется принять решение и нажать без того чтобы
    вспоминать про alt… особенно в кейсе где выбор слота (оружие и кольца), которые с клавиатуры не выбрать». Ответ
    вызывают сами (F2), поэтому его кнопки — как кнопки игры: видна — нажимается.

    app — server.App: включены ли окна (app.overlay), где был курсор при копии (app.copy_cursor) и какие копии предмета и
    камня у программы сейчас (app.copied, app.way: их время at); front() — впереди
    ли окно игры (как у буфера обмена и клавиш: clip.WinClipboard.game_in_front) — так узнаётся само окно игры;
    find_game() — окно запущенной игры, пока его впереди ещё не видели; playing() — герой сейчас в игре (по логу;
    не задано — считается, что в игре). Окна pywebview добавляет add(); страницы
    говорят свою высоту в api (Bridge — его отдают окнам при создании). Создавать после запуска окон pywebview: до
    него программа ещё не объявила Windows, что сама учитывает масштаб экрана, и стекло встало бы не туда.
    win, glass, taps, card, leader, clock, waiter, presser — подмены для проверок (taps — стекло кнопок ответа, card —
    стекло карточки камня, leader — окно линии к ответу, waiter — окно «СЧИТАЮ», presser — подсветка нажатой кнопки).

    Ответ на ввод — на месте и сразу (press): в миг F2 окно «СЧИТАЮ» встаёт туда, где встанет ответ, а открытое окно
    ответа показывает нажатой свою кнопку с этой клавишей; щелчок по кнопке окна ответа подсвечивает её сразу. Это рисует
    программа своими окнами (Native) из потока клавиш и стекла — не дожидаясь ни копии у игры, ни общего замка, ни
    страницы; «СЧИТАЮ» уходит, когда страница нарисовала новую копию, подсветка — когда страница окна сменилась."""

    def __init__(self, app, front, find_game=None, api=None, win=None, glass=None, taps=None, key=VK_MENU,
                 clock=time.monotonic, playing=None, card=None, leader=None, waiter=None, presser=None):
        self.app, self.front, self.find_game, self.key, self.clock = app, front, find_game, key, clock
        self.playing = playing
        self.win = win or Win()
        self.api = api or Bridge()
        self.panes = {}
        self.game = None            # окно игры: то, что видели впереди последним (или нашли запущенным)
        self.sought = None          # когда последний раз искали запущенную игру
        self.armed = None           # окно под курсором при зажатой клавише: по нему сейчас можно нажимать
        self.clicks, self.hover, self._hover_sent = [], None, None
        self.cursor_at = None       # копия, для которой уже выбрано место ответа
        self.anchor = None          # курсор в момент копии: ответ стоит на его высоте
        self.floor = None           # сколько места внизу окна игры занимал тогда список: ответ встал над ним
        self.cursors = []           # последние копии (время, курсор): ответ встаёт у курсора своей копии
        self.drawn = None           # копия, которую рисовала страница ответа, когда выбиралось его место
        self.glass = glass or Glass(self._click, self._move)
        # стёкла нажатий без клавиши: на кнопках ответа (щелчок подсвечивает кнопку сразу) и на всей карточке камня
        self.taps = {'answer': Taps(taps, on_press=self._tap), 'way': Taps(card)}
        self.leader = leader or Leader()        # линия от скопированного предмета к ответу
        self.wait_win = waiter or Native('Wait')        # «СЧИТАЮ» в миг F2
        self.press_win = presser or Native('Press')     # подсветка нажатой кнопки окна ответа
        self.last = None            # (окно игры, масштаб, верх списка) последнего прохода: по ним «СЧИТАЮ» встаёт сразу
        self.waiting = None         # «СЧИТАЮ» на экране: {t — миг нажатия, copied / way — копии у программы тогда, shown}
        self.shut = {}              # окна, которые игрок закрыл клавишей: {part: копия, что оно рисовало} — не видны сразу (press)
        self.pressing = None        # подсветка на экране: {t, part, heard — сколько раз страница окна говорила тогда}
        self.spots = ()             # места кнопок окна ответа на его стекле (точки экрана от угла окна)
        self._frames = {}           # (размер, масштаб, слово) -> кадры окна «СЧИТАЮ»
        self._shaded = set()        # размеры кнопок, чья подсветка уже готова (Native.ready)
        self.stop = False

    def add(self, part, window):
        self.panes[part] = Pane(part, window)

    def _click(self, x, y):
        self.clicks.append((x, y))

    def _move(self, x, y):
        self.hover = (x, y)

    def _js(self, pane, script):
        """Позвать функцию страницы. Страница ещё грузится или окно закрывают — следующий проход повторит."""
        try:
            pane.window.run_js(script)
        except Exception as e:
            print('overlay js: %r' % (e,), flush=True)

    def _ready(self, pane):
        """Окно pywebview создано — дать ему свойства окна поверх игры (и вернуть их, если WinForms их сбросил)."""
        win = self.win
        if pane.hwnd and not win.exists(pane.hwnd):
            pane.hwnd = pane.box = pane.fixed = None
        if pane.hwnd is None:
            try:
                if not pane.window.events.shown.is_set():
                    return
                pane.hwnd = pane.window.native.Handle.ToInt32()
            except Exception:
                return
            pane.box = pane.fixed = pane.alpha = None
            pane.zoom = 1.0                 # окно новое — и масштаб у его страницы свой
        # пока клавиатура у карточки камня (или её окно выводится вперёд), окно не трогают: возврат свойств прячет его
        # на миг — набор бы оборвался
        if not win.dressed(pane.hwnd) and not pane.typing:
            w, tall = SIZE[pane.part]
            scale = win.scale(pane.hwnd)
            win.dress(pane.hwnd, (round(w * scale), round(tall * scale)))
            pane.box = pane.fixed = pane.alpha = None

    def _clear(self, pane, box):
        """В этом месте игрок видит окно игры: под окном поверх игры — она, а не чужое окно. Проверяется не чаще раза
        в COVER_EVERY секунд: вопрос «чьё окно в этой точке» Windows задаёт самим окнам."""
        now = self.clock()
        if pane.seen is None or pane.seen[0] != box or now - pane.seen[1] >= COVER_EVERY:
            x, y, w, h = box
            edge = min(8, w // 4)
            points = ((x + w // 2, y + h // 2), (x + edge, y + h // 2), (x + w - 1 - edge, y + h // 2))
            ours = (self.game, self.glass.hwnd, self.leader.hwnd, self.wait_win.hwnd, self.press_win.hwnd) + \
                tuple(t.glass.hwnd for t in self.taps.values())
            pane.seen = (box, now, all(self.win.under(point) in ours for point in points))
        return pane.seen[2]

    def _show(self, pane, box, scale, bottom):
        """Поставить окно в box. Страница внутри — постоянного размера: у списка прижата к низу окна (bottom), у ответа
        — к верху; закрепляется один раз (и заново, если сменился масштаб). У карточки камня страница — ровно по окну:
        выше окна игры она прокручивается внутри, а это видно, только когда её окно и есть видимая часть."""
        if pane.part == 'way':
            size = (box[2], box[3])
        else:
            size = (box[2], max(box[3], round(SIZE[pane.part][1] * scale)))
        if size != pane.fixed:
            self.win.fix_page(pane.window, size, bottom)
            pane.fixed = size
        if box != pane.box:
            self.win.place(pane.hwnd, box)
            pane.box = box
        pane.scale, pane.dy = scale, (size[1] - box[3] if bottom else 0)

    def _hide(self, pane):
        if pane.box is not None and pane.hwnd:
            self.win.park(pane.hwnd)
        pane.box = None
        if pane.level and pane.part != 'tree':
            pane.level = 0
            self._js(pane, 'window.ovArm && ovArm(0)')
        if pane.part in self.taps:
            self.taps[pane.part].reset()
        if pane.part == 'answer':
            self.leader.hide()                  # ответ ушёл — и линия к нему
        if pane.typing or pane.keys:
            # карточку закрыли, пока клавиатура была у неё (✕, F3 в поле): клавиатура — снова игре
            pane.typing, pane.keys = False, None
            if self.win.foreground() == pane.hwnd and self.win.exists(self.game):
                self.win.to_front(self.game)

    def _taps(self, pane):
        """Окно ловит мышь и без клавиши — там, где страница назвала места (у ответа — кнопки, у карточки камня — вся
        она): стекло встаёт только на них; щелчок, движение и колесо уходят странице в её точках, курсор ушёл —
        странице сказано."""
        t = self.taps[pane.part]
        scale, dy, w, h = pane.scale, pane.dy, pane.box[2], pane.box[3]
        spots = []
        for x, y, sw, sh in self.api._places(pane.part):
            x0, y0 = max(0, round(x * scale) - TAP_PAD), max(0, round(y * scale) - dy - TAP_PAD)
            x1, y1 = min(w, round((x + sw) * scale) + TAP_PAD), min(h, round((y + sh) * scale) - dy + TAP_PAD)
            if x1 - x0 >= 4 and y1 - y0 >= 4:
                spots.append((x0, y0, x1 - x0, y1 - y0))
        if pane.part == 'answer':
            self.spots = tuple(spots)               # щелчок по стеклу подсвечивает кнопку сразу (_tap)
            for s in spots:
                self._shade_ready((s[2], s[3]))
            rect = self.api._press('answer')        # кнопка F2 — её подсветка тоже заранее
            if rect:
                self._shade_ready((round(rect[2] * scale), round(rect[3] * scale)))
        if not spots:
            t.reset()
            return
        t.glass.cover(pane.box, spots)
        point = lambda x, y: (round(x / scale), round((y + dy) / scale))          # noqa: E731
        while t.clicks:
            self._js(pane, 'window.ovClick && ovClick(%d,%d)' % point(*t.clicks.pop(0)))
        while t.wheel:
            x, y, delta = t.wheel.pop(0)
            self._js(pane, 'window.ovWheel && ovWheel(%d,%d,%d)' % (point(x, y) + (delta,)))
        if t.left:
            t.left, t.sent = False, None
            self._js(pane, 'window.ovHover && ovHover(-1,-1)')
        elif t.hover is not None and t.hover != t.sent:
            t.sent = t.hover
            self._js(pane, 'window.ovHover && ovHover(%d,%d)' % point(*t.hover))

    def _lead(self, pane):
        """Линия от места копии (курсор в момент копии) в ближайший верхний угол ответа — цветом его рамки (его говорит
        страница: рамка — цвет ответа) и толщиной с неё. Курсор был под самим ответом или цвета ещё нет — линии нет."""
        rgb = self.api._edge(pane.part)
        width = max(1, round(LEAD_W * pane.scale))
        line = lead_line(pane.box, self.anchor, width) if rgb else None
        if line is None:
            self.leader.hide()
        else:
            self.leader.draw(line[0], line[1], line[2], width, rgb, ALPHA, pane.hwnd)

    def _keys(self, pane):
        """Клавиатура у карточки камня. Страница попросила (нажали в её поле: номер просьбы новый) — окно карточки
        выводится вперёд; когда Windows его вывела (не дольше KEY_WAIT; на половине — ещё одна попытка), странице — фокус
        (Win.focus_page) и ovKeys(1): курсор в поле, набор идёт в него, игра клавиш не получает. Не вывела — странице
        сказано «нет» (ovKeys(0)). Страница отпустила (карта выбрана, Esc) — вперёд выводится игра, тоже с проверкой и
        одной повторной попыткой. Окно карточки ушло назад само — игрок нажал мимо неё (в игру) или ушёл в другое окно:
        странице сказано (ovKeys(0)), просить снова — новым нажатием."""
        win, want, now = self.win, self.api._keys(pane.part), self.clock()
        if want and want != pane.asked:
            pane.asked = want
            pane.keys, pane.keys_at, pane.retried, pane.typing = 'ask', now, False, True
            win.to_front(pane.hwnd)
        if pane.keys == 'ask':
            if win.foreground() == pane.hwnd:
                try:
                    win.focus_page(pane.window)
                except Exception as e:      # фокус в странице не встал — страница поставит его сама (ovKeys)
                    print('overlay focus: %r' % (e,), flush=True)
                pane.keys = 'typing'
                self._js(pane, 'window.ovKeys && ovKeys(1)')
            elif now - pane.keys_at >= KEY_WAIT:
                pane.keys, pane.typing = None, False
                self._js(pane, 'window.ovKeys && ovKeys(0)')
            elif not pane.retried and now - pane.keys_at >= KEY_WAIT / 2:
                pane.retried = True
                win.to_front(pane.hwnd)
        elif pane.keys == 'typing':
            if not want:
                # страница отпустила клавиатуру — вперёд игру
                pane.keys, pane.keys_at, pane.retried, pane.typing = 'back', now, False, False
                if win.exists(self.game):
                    win.to_front(self.game)
            elif win.foreground() != pane.hwnd:
                pane.keys, pane.typing = None, False
                self._js(pane, 'window.ovKeys && ovKeys(0)')
        elif pane.keys == 'back':
            if win.foreground() != pane.hwnd or now - pane.keys_at >= KEY_WAIT:
                pane.keys = None
            elif not pane.retried and now - pane.keys_at >= KEY_WAIT / 2 and win.exists(self.game):
                pane.retried = True
                win.to_front(self.game)

    def _zoom(self, pane, scale, monitor):
        """Масштаб страницы окна (Win.zoom): точка страницы — scale точек экрана при масштабе Windows monitor. Задаётся,
        когда нужен другой. Убранное окно тут же получает и страницу своего размера (Win.fix_page): она и до показа
        раскладывается в свою ширину в точках страницы — первый показ встаёт сразу по её высоте. Не вышло (окно
        закрывают, страница ещё не создана) — ещё раз через секунду."""
        factor = scale / monitor
        if not pane.hwnd or abs(factor - pane.zoom) < 1e-4 or self.clock() < pane.zoom_retry:
            return
        try:
            self.win.zoom(pane.window, factor)
            pane.zoom = factor
            if pane.box is None:
                w, tall = SIZE[pane.part]
                size = (round(w * scale), round(tall * scale))
                self.win.fix_page(pane.window, size, pane.part in ('list', 'xp'))
                pane.fixed = size
        except Exception as e:
            pane.zoom_retry = self.clock() + 1.0
            print('overlay zoom: %r' % (e,), flush=True)

    def _unhand(self):
        """Стекло убрано: мышь снова целиком у игры."""
        self.armed = None
        self.glass.hide()
        del self.clicks[:]
        self.hover = self._hover_sent = None

    def _held(self, name):
        """Время копии, которая сейчас у программы: name 'copied' — предмет (его рисует окно ответа), 'way' — путевой
        камень (карточка). Копии нет — 0."""
        it = getattr(self.app, name, None)
        at = it.get('at') if isinstance(it, dict) else None
        return at if isinstance(at, (int, float)) and not isinstance(at, bool) else 0

    def hide_all(self):
        self._unhand()
        self._unwait()
        self._unpress()
        self.last = None
        for pane in self.panes.values():
            self._hide(pane)

    # --- ответ на ввод на месте ------------------------------------------------------------------------------------

    def press(self, kind):
        """Ввод игрока — ответ на месте, сразу: зовут поток клавиш и сторож буфера обмена, до копии у игры и до общего
        замка. kind 'key' — нажата F2: окно ответа на экране — его кнопка с этой клавишей («Надеть») нажата, иначе
        «СЧИТАЮ» встаёт там, где встанет ответ; 'new' — копия оказалась другой вещью, 'clip' — вещь скопировали сами
        (Ctrl+Alt+C): «СЧИТАЮ», прежний ответ уходит сразу; 'same' — та же вещь, «Надеть»: кнопка нажата, пока страница не
        сменится; 'none' — под курсором не вещь или нажатие ничего не сделало: ответ на месте убирается; 'shut' — нажата «Закрыть» (F3): верхнее
        окно уходит в ближайшем проходе, а не когда программа дождётся замка и пересчитает состояние (слова автора 31.12.2026: «при закрытии очень
        странно ждать несколько секунд»). Окна поверх игры
        выключены или окна игры нет — ничего."""
        try:
            if not (self.app.overlay.get('on') and self.last):
                return
            now = self.clock()
            ans = self.panes.get('answer')
            if kind == 'key':
                rect = self.api._press('answer') if ans is not None and ans.box else None
                if rect:
                    self._press_page(ans, rect, now)
                else:
                    self._wait(now)
            elif kind in ('new', 'clip'):
                self._unpress()
                self._wait(now)
            elif kind == 'same':
                self._unwait()
            elif kind == 'none':
                self._unwait()
                self._unpress()
            elif kind == 'shut':
                self._unwait()
                self._unpress()
                up = [p for p in ('answer', 'way') if self.panes.get(p) is not None and self.panes[p].box]
                if up:              # верхнее — чья копия позже, как у страниц (ovBehind)
                    part = max(up, key=lambda p: self._held('copied' if p == 'answer' else 'way'))
                    self.shut[part] = self.api._at(part)
        except Exception as e:      # ответ на месте не должен ронять поток клавиш
            print('overlay press: %r' % (e,), flush=True)

    def _word(self):
        """Слово окна «СЧИТАЮ» — на языке страницы ответа (она говорит его, как только загрузилась); ещё не сказала —
        окно без слова, со знаком."""
        return self.api._label('answer') or ''

    def _wait_frames(self, size, scale, word):
        key = (size, round(scale, 4), word)
        got = self._frames.get(key)
        if got is None:
            mask = self.wait_win.word_mask(word, round(30 * scale)) if word else (1, 1, b'\x00')
            got = self._frames[key] = wait_pixels(size, scale, mask)
            while len(self._frames) > 4:
                self._frames.pop(next(iter(self._frames)))
            self.wait_win.ready(id(got), got, size)     # в контексты памяти — сейчас, в проходе: показ — одним вызовом
        return got

    def _shade_ready(self, size):
        """Подсветка кнопки размера size — заранее, в проходе: в миг нажатия она встаёт одним вызовом Windows."""
        if size not in self._shaded and size[0] >= 2 and size[1] >= 2:
            self._shaded.add(size)
            self.press_win.ready(('one',) + size, [shade_pixels(size)], size)

    def _wait(self, now):
        """«СЧИТАЮ» там, где встанет ответ (у курсора, по центру окна игры), поверх всех окон. Прежний ответ убирает
        ближайший проход (пока ждём, ответ не виден): окно страницы принадлежит потоку окна pywebview, и двигать его отсюда
        — ждать тот поток."""
        if self.waiting is not None:
            return                  # уже стоит: F2, а потом и копия — то же ожидание
        game, scale, list_top = self.last
        box = wait_box(game, scale, self.win.cursor(), list_top)
        frames = self._wait_frames((box[2], box[3]), scale, self._word())
        self.wait_win.play(box, frames, WAIT_TURN / len(frames))
        self.waiting = {'t': now, 'copied': self._held('copied'), 'way': self._held('way'), 'shown': self.clock()}

    def _unwait(self):
        if self.waiting is not None:
            self.waiting = None
            self.wait_win.hide()

    def _press_page(self, pane, rect, now):
        """Кнопка страницы окна pane (rect — точки страницы) — нажата: подсветка поверх неё."""
        x, y, w, h = rect
        s = pane.scale
        self._shade((pane.box[0] + round(x * s), pane.box[1] + round(y * s) - pane.dy, round(w * s), round(h * s)),
                    pane.part, now)

    def _shade(self, box, part, now):
        size = (box[2], box[3])
        if size[0] < 2 or size[1] < 2:
            return
        if size in self._shaded:
            self.press_win.show(('one',) + size, (box[0], box[1]), top=True)    # готова заранее (_shade_ready)
        else:
            self.press_win.put(box, shade_pixels(size))
        self.pressing = {'t': now, 'part': part, 'heard': self.api._heard(part)}

    def _unpress(self):
        if self.pressing is not None:
            self.pressing = None
            self.press_win.hide()

    def _tap(self, x, y):
        """Щелчок по стеклу кнопок окна ответа (поток стекла): кнопка под ним подсвечивается сразу — страница узнает о
        щелчке только на следующем проходе."""
        try:
            ans = self.panes.get('answer')
            spot = next((s for s in self.spots if inside(s, (x, y))), None) if ans is not None and ans.box else None
            if spot:
                self._shade((ans.box[0] + spot[0], ans.box[1] + spot[1], spot[2], spot[3]), 'answer', self.clock())
        except Exception as e:
            print('overlay tap: %r' % (e,), flush=True)

    def _settle(self, now):
        """Ответ на месте уходит: «СЧИТАЮ» — когда страница нарисовала новую копию (предмета — окно ответа, камня —
        карточка) или прошло WAIT_MAX; подсветка нажатой кнопки — когда страница её окна сменилась или прошло PRESS_MAX.
        Окно ответа встало позже SLOW_REPLY после F2 — строка в журнал программы: где ждали."""
        w = self.waiting
        if w is not None:
            copied, way = self._held('copied'), self._held('way')
            drawn = ((copied != w['copied'] and self._drew('answer', copied))
                     or (way != w['way'] and self._drew('way', way)))
            if drawn or now - w['t'] > WAIT_MAX:
                if drawn and now - w['t'] > SLOW_REPLY:
                    print('reaction: F2 -> answer window %.1f s after the key (wait sign %.0f ms)'
                          % (now - w['t'], (w['shown'] - w['t']) * 1000), flush=True)
                self._unwait()
        p = self.pressing
        if p is not None and (self.api._heard(p['part']) != p['heard'] or now - p['t'] > PRESS_MAX):
            self._unpress()

    def _drew(self, part, at):
        drawn = self.api._at(part)
        return bool(at) and drawn is not None and abs(drawn - at) <= COPY_EPS

    def _game(self, fg):
        """Окно игры: то, что видели впереди; закрылось или ещё не видели — запущенная игра (ищем не чаще раза в секунду)."""
        win = self.win
        ours = bool(fg) and fg in ([p.hwnd for p in self.panes.values()] + [self.glass.hwnd, self.leader.hwnd]
                                   + [self.wait_win.hwnd, self.press_win.hwnd] + [t.glass.hwnd for t in self.taps.values()])
        if not ours and self.front():
            self.game = fg
        if not win.exists(self.game):
            self.game = None
            now = self.clock()
            if self.find_game is not None and (self.sought is None or now - self.sought >= 1.0):
                self.sought = now
                self.game = self.find_game() or None
        return self.game

    def step(self):
        """Один проход. Возвращает, сколько ждать до следующего (секунды)."""
        win = self.win
        for pane in self.panes.values():
            self._ready(pane)
        game = self._game(win.foreground())
        on = bool(self.app.overlay.get('on')) and bool(game) and win.alive(game)
        # масштаб страниц — по окну игры, пока окна поверх игры включены, — и пока окна убраны (экран входа): герой вошёл
        # в игру — страницы уже в своём масштабе, окна сразу встают своим размером
        rect = win.client(game) if on else None
        if rect and rect[2] >= MIN_GAME[0] and rect[3] >= MIN_GAME[1]:
            monitor = win.scale(game)
            want = page_scale(rect, monitor)
            for pane in self.panes.values():
                self._zoom(pane, want, monitor)
        on = on and (self.playing is None or bool(self.playing()))      # герой вне игры — окон нет
        game = rect if on else None
        if not game or game[2] < MIN_GAME[0] or game[3] < MIN_GAME[1]:
            self.hide_all()
            return 0.25
        cursor = win.cursor()
        lst, ans, tre, card = self.panes.get('list'), self.panes.get('answer'), self.panes.get('tree'), self.panes.get('way')
        xpp = self.panes.get('xp')
        # список шага
        list_top, list_moved = None, False
        if lst is not None and lst.hwnd:
            height, ratio = self.api._size('list')
            scale = ratio or want           # страница говорит свой масштаб; ещё не сказала — тот, что ей задан
            # сколько строк имён входит в свёрнутый список в этом окне игры, странице говорит программа; страница
            # отвечает, что знает (box). Не совпало — сказать ещё раз: сразу, как страница ответила (она только
            # загрузилась или перезагрузилась — смена языка — и рисует одну строку), а без её ответа — не чаще раза в
            # секунду (она ещё грузится)
            room, now, said, heard = fold_lines(game, scale), self.clock(), self.api._room('list'), self.api._heard('list')
            if said != room and (lst.room != room or now - lst.room_at >= 1.0 or heard != lst.room_heard):
                lst.room, lst.room_at, lst.room_heard = room, now, heard
                self._js(lst, 'window.ovRoom && ovRoom(%d)' % room)
            # Пока страница говорит другое число строк, её высота — для него: список встал бы не той высоты и через миг
            # вырос (после загрузки страницы он до секунды стоял одной строкой, потом двумя — у автора 112 → 152 точки).
            # Списка нет, пока страница не узнает своё число, но не дольше ROOM_WAIT
            late = said is not None and said != room
            lst.room_wait = (now if lst.room_wait is None else lst.room_wait) if late else None
            wait = late and now - lst.room_wait < ROOM_WAIT
            box = list_box(game, scale, min(height, LIST_TALL)) if height > 0 and not wait else None
            if box and self._clear(lst, box):
                list_moved = box != lst.box
                self._show(lst, box, scale, bottom=True)
                list_top = box[1]
            else:
                self._hide(lst)
        # счётчик опыта: своё окно справа от столбца списка (xp_box), низом вровень с ним; страница прижата к низу окна,
        # как у списка, — под клавишей он растёт вверх. Показывать нечего (героя ещё нет в зоне) — окна нет
        if xpp is not None and xpp.hwnd:
            height, ratio = self.api._size('xp')
            scale = ratio or want
            box = xp_box(game, scale, min(height, XP_TALL)) if height > 0 else None
            if box and self._clear(xpp, box):
                self._show(xpp, box, scale, bottom=True)
            else:
                self._hide(xpp)
        # ответ на месте: окно «СЧИТАЮ» встаёт по этим окну игры и масштабу сразу, в миг нажатия (press); кадры — заранее
        self.last = (game, want, list_top)
        self._wait_frames((round(ANSWER_W * want), round(WAIT_H * want)), want, self._word())
        self._settle(self.clock())
        # ответ на копию: по ширине — по центру окна игры; по высоте — у курсора в момент копии и над списком, каким тот
        # был тогда, — один раз на копию. Потом ответ не ездит: ни за курсором, ни за списком, когда тот растёт или убывает.
        # Страница называет копию, которую рисует (at). У программы копия предмета новее — ответа не видно: прежний ответ к
        # новому предмету не переезжает (задание 36; их слова 2026-12-04: «при открытии очищайте старое содержимое»).
        # Первое слово страницы о новой копии (знак загрузки) ставит ответ у курсора этой копии, ответ встаёт на то же
        # место. Копия камня место ответа не трогает
        got = getattr(self.app, 'copy_cursor', None)
        if got and got not in self.cursors:
            self.cursors = (self.cursors + [got])[-8:]
        if ans is not None and ans.hwnd:
            height, ratio = self.api._size('answer')
            box, scale = None, ratio or want
            drawn = self.api._at('answer')
            # копия новее той, что рисует страница, или ответ на F2 ещё ждёт новую копию: прежний ответ не виден
            late = (drawn is not None and self._held('copied') - drawn > COPY_EPS) or self.waiting is not None or drawn is not None and self.shut.get('answer') == drawn
            if height > 0 and not late:
                fresh = ans.box is None
                if drawn is None:
                    # страница не называет копию (прежняя сборка): место — у последней копии, как прежде
                    if got and got != self.cursor_at:
                        self.cursor_at, self.anchor, fresh = got, got[1], True
                elif drawn != self.drawn:
                    mine = [c for t, c in self.cursors if abs(t - drawn) <= COPY_EPS]
                    self.drawn, self.anchor, fresh = drawn, mine[-1] if mine else cursor, True
                if self.anchor is None:
                    self.anchor = cursor
                if fresh:
                    self.floor = game[1] + game[3] - list_top if list_top is not None else None
                top = game[1] + game[3] - self.floor if self.floor is not None else None
                box = answer_box(game, scale, min(height, ANSWER_TALL), self.anchor, top)
            elif not late:
                self.anchor = self.drawn = None
            if box and self._clear(ans, box):
                same = box == ans.box
                self._show(ans, box, scale, bottom=False)
                if list_moved and same:
                    # список сменил размер (раскрылся по клавише) и встал поверх всех окон — ответ на копию остаётся
                    # над ним: его читают, а список в этом месте лишь заслонён
                    win.place(ans.hwnd, box)
                self._taps(ans)
                self._lead(ans)
            else:
                self._hide(ans)
        # карточка путевого камня: сверху по центру, неподвижно; выше окна игры — по нему, прокрутка внутри. Мышь ловит
        # вся карточка, клавиатуру — по просьбе страницы
        card_on = False
        if card is not None and card.hwnd:
            height, ratio = self.api._size('way')
            scale = ratio or want
            # новая копия камня — карточки не видно, пока страница рисует прежний камень (задание 36)
            drawn = self.api._at('way')
            late = drawn is not None and self._held('way') - drawn > COPY_EPS or drawn is not None and self.shut.get('way') == drawn
            box = way_box(game, scale, height, list_top) if height > 0 and not late else None
            if box and self._clear(card, box):
                self._show(card, box, scale, bottom=False)
                self._taps(card)
                self._keys(card)
                card_on = True
            else:
                self._hide(card)
        # дерево: показаться или нет, решает его страница (только пока зажата клавиша) и говорит высоту; мышь это
        # окно не ловит никогда — под ним дерево игры, по которому нажимают. Пока открыта карточка камня, дерева нет:
        # оба окна сверху по центру, а окно, которое игрок вызвал сам, главнее окна под клавишей
        if tre is not None and tre.hwnd:
            height, ratio = self.api._size('tree')
            scale = ratio or want
            box = tree_box(game, scale, min(height, TREE_TALL)) if height > 0 and not card_on else None
            if box and self._clear(tre, box):
                self._show(tre, box, scale, bottom=False)
            else:
                self._hide(tre)
        # Клавиша зажата — все окна показывают рамку: видно, что они слушают мышь. Курсор над окном — оно раскрыто, по
        # нему можно нажимать: стекло ловит мышь. Клавишу отпустили — мышь снова целиком у игры.
        held = bool(cursor) and win.key_down(self.key)
        over = None
        if held:
            over = next((p for p in (ans, lst) if p is not None and p.box and inside(p.box, cursor, round(PAD * p.scale))), None)
        for pane in (ans, lst, tre, card, xpp):
            if pane is None or not pane.hwnd:
                continue
            if pane.part == 'tree':
                # клавишу окну дерева говорят всегда: по ней оно появляется (пока нет карточки камня)
                level = 1 if held and not card_on else 0
            elif pane.part == 'way':
                level = 0                          # карточку нажимают и так: рамки клавиши у неё нет
            elif not pane.box:
                continue
            else:
                level = 0 if not held else 2 if pane is over else 1
            if level != pane.level:
                pane.level = level
                self._js(pane, 'window.ovArm && ovArm(%d)' % level)
            # список прозрачнее, пока клавиша не зажата (на сколько — настройка игрока); ответ и дерево плотные; карточка
            # камня и ответ поверх неё — совсем плотные
            if pane.part in ('list', 'xp') and not level:
                alpha = idle_alpha(self.app.overlay.get('clear'))
            elif pane.part == 'way' or (pane.part == 'answer' and card_on and overlap(pane.box, card.box)):
                alpha = ALPHA_FULL
            else:
                alpha = ALPHA
            if alpha != pane.alpha:
                pane.alpha = alpha
                win.fade(pane.hwnd, alpha)
        if over is not self.armed:
            self._unhand()
            self.armed = over
        pane = self.armed
        if pane is not None and pane.box:
            self.glass.cover(pane.box)
            dy, scale = pane.dy, pane.scale        # точки стекла — от угла окна; страница начинается выше на dy
            while self.clicks:
                x, y = self.clicks.pop(0)
                self._js(pane, 'window.ovClick && ovClick(%d,%d)' % (round(x / scale), round((y + dy) / scale)))
            if self.hover is not None and self.hover != self._hover_sent:
                x, y = self._hover_sent = self.hover
                self._js(pane, 'window.ovHover && ovHover(%d,%d)' % (round(x / scale), round((y + dy) / scale)))
        return 0.03

    def switch(self, main):
        """«Программа ↔ игра» (своя клавиша): впереди окно программы main — назад в игру; иначе — окно программы вперёд."""
        win = self.win
        if win.foreground() != main:
            return win.to_front(main)
        game = self.game if win.exists(self.game) else None
        if game is None and self.find_game is not None:
            game = self.find_game()
        return bool(game) and win.to_front(game)

    def run(self):
        while not self.stop:
            try:
                pause = self.step()
            except Exception as e:  # слежение не должно умирать из-за одной ошибки
                print('overlay: %r' % (e,), flush=True)
                pause = 0.5
            time.sleep(pause)
