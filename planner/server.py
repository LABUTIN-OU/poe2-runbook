# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Локальная страница маршрута PoE2.

Читает лог игры (Client.txt), хранит отметки игрока в папке runs и отдаёт
страницу на http://127.0.0.1:<порт>/. Игру не трогает: читает её лог и текст вещи,
который игрок сам скопировал в игре (Ctrl+Alt+C) — см. clip.py; в игру ничего не посылает.

Запуск: python planner/server.py [--port 4717] [--open] [--no-clip]
"""
import argparse
import collections
import contextlib
import errno
import functools
import hashlib
import json
import os
import re
import secrets
import shutil
import statistics
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import about  # noqa: E402
import affinity  # noqa: E402
import anoint  # noqa: E402
import appsettings  # noqa: E402
import appversion  # noqa: E402
import ascendancy  # noqa: E402
import attrneed  # noqa: E402
import bossdanger  # noqa: E402
import bossfight  # noqa: E402
import buildplan  # noqa: E402
import buildstage  # noqa: E402
import charmuse  # noqa: E402
import clip  # noqa: E402
import coins  # noqa: E402
import core  # noqa: E402
import craftdesk  # noqa: E402
import craftplan  # noqa: E402
import datafile  # noqa: E402
import flaskplaces  # noqa: E402
import f2log  # noqa: E402
import faults  # noqa: E402
import filtereval  # noqa: E402
import gamedata  # noqa: E402
import gamepaths  # noqa: E402
import gctune  # noqa: E402
import geardmg  # noqa: E402
import pobcount  # noqa: E402
import granted  # noqa: E402
import hands  # noqa: E402
import handrow  # noqa: E402
import heromodel  # noqa: E402
import herodamage  # noqa: E402
import heroinput  # noqa: E402
import herostats  # noqa: E402
import invest  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import jewelradius  # noqa: E402
import jewels  # noqa: E402
import keepfile  # noqa: E402
import ladders  # noqa: E402
import landmarks  # noqa: E402
import limits  # noqa: E402
import logtext  # noqa: E402
import modsref  # noqa: E402
import oldclasses  # noqa: E402
import oldnodes  # noqa: E402
import buildcheck  # noqa: E402
import planfiles  # noqa: E402
import planlib  # noqa: E402
import places  # noqa: E402
import plancat  # noqa: E402
import review  # noqa: E402
import signed  # noqa: E402
import toughness  # noqa: E402
import update  # noqa: E402
import weapondmg  # noqa: E402
import routeplan  # noqa: E402
import seek  # noqa: E402
import slotwear  # noqa: E402
import treegeo  # noqa: E402
import treeplan  # noqa: E402
import lagwatch  # noqa: E402
import waystone  # noqa: E402
import wearcheck  # noqa: E402
from i18n import tr  # noqa: E402
import i18n  # noqa: E402

# Где игра (её лог, настройки, фильтры с сайта), программа ищет сама — см. gamepaths.py: Steam на любом диске,
# клиент с сайта игры, запущенная игра. Параметры --log, --config, --filters нужны только проверкам.
# Картинки умений и вещей лежат рядом со страницей: /icons/<id цели умения или поле icon вещи>.webp
RE_ICON = re.compile(r'/icons/([a-z0-9-]+\.webp)')
# Картинка 512 рядом со значком босса — снимок набора как есть (catalog/boss_pics.py: big_name): кадр в развёрнутых
# ударах (задание work/bestiary/TASK-boss-big-picture-2026-12-19.md, макет 3)
SHOT = '-512'


def boss_pictures(names):
    """Картинки боссов среди имён картинок папки (без «.webp»): {слаг: [имя без «boss-», …] по порядку частей записи} —
    boss-<слаг> — первый названный босс записи, boss-<слаг>--2 — второй (catalog/boss_pics.py: icon_name). Картинки 512
    рядом с ними (boss-<имя>-512) — не значки: их знает boss_shots."""
    got = {}
    for n in names:
        if not n.startswith('boss-') or n.endswith(SHOT):
            continue
        rest = n[len('boss-'):]
        slug, sep, part = rest.rpartition('--')
        if sep and part.isdigit():
            got.setdefault(slug, []).append((int(part), rest))
        else:
            got.setdefault(rest, []).append((1, rest))
    return {s: [r for _k, r in sorted(v)] for s, v in got.items()}


def boss_shots(names):
    """Картинки 512 среди имён картинок папки (без «.webp»): {имя значка без «boss-»}, рядом с которым лежит
    boss-<имя>-512."""
    return {n[len('boss-'):-len(SHOT)] for n in names if n.startswith('boss-') and n.endswith(SHOT)}


# Группа в кадре (пара, тройка; правка ведущей 2026-12-19): рамки фигур картинок 512 лежат рядом с ними
# (catalog/boss_pics.py: write_boxes) — {имя: [x0, y0, x1, y1]} в точках картинки 512
SHOT_BOXES, SHOT_SIDE = 'boss-512.json', 512
OVERLAP = 0.25          # нахлёст соседних фигур группы — не больше четверти ширины фигуры (узкой из двух)


def shot_boxes(path):
    """Рамки фигур из файла (shot_stand): {имя: [x0, y0, x1, y1]}; рамка вне картинки или пустая — не в счёт; нет файла
    или он испорчен — {}; занят другой программой — None (datafile)."""
    data, sure = datafile.read(path)
    if not sure:
        return None
    if not isinstance(data, dict):
        return {}

    def ok(b):
        return (isinstance(b, list) and len(b) == 4 and all(isinstance(v, int) and not isinstance(v, bool) for v in b)
                and 0 <= b[0] < b[2] <= SHOT_SIDE and 0 <= b[1] < b[3] <= SHOT_SIDE)
    return {k: v for k, v in data.items() if isinstance(k, str) and ok(v)}


def shot_stand(boxes):
    """Как группа стоит в квадратном кадре (правка ведущей 2026-12-19): каждая фигура — по своей рамке (непрозрачные
    точки картинки 512), все одной высоты, ноги на нижнем крае, слева направо в порядке имён, по середине кадра; не
    помещаются в ширину — соседи заходят друг на друга, но не больше чем на четверть ширины узкой из двух (OVERLAP);
    высота — наибольшая, при которой все входят в кадр. boxes — рамки фигур по порядку; хоть одной нет — None.
    -> [{x, w, h — место фигуры в кадре, ix, iy, iw, ih — место картинки 512 в рамке фигуры}], проценты ширины кадра
    (x, w, h) и рамки фигуры (ix, iy, iw, ih). h — общая высота фигур: она же высота кадра группы (страница ставит кадр
    той же ширины и этой высоты: верх фигур — у верхнего края, как у одного босса; правка после дополнения 1)."""
    if len(boxes) < 2 or not all(boxes):
        return None
    a = [(b[2] - b[0]) / (b[3] - b[1]) for b in boxes]          # ширина фигуры в её высотах
    s = sum(a)
    lap = [OVERLAP * min(a[i], a[i + 1]) for i in range(len(a) - 1)]
    m = sum(lap)
    if s <= 1:
        k, t = 1.0, 0.0                 # входят во всю высоту кадра без нахлёста
    elif s - m <= 1:
        k, t = 1.0, (s - 1) / m         # во всю высоту — с нахлёстом, сколько нужно
    else:
        k, t = 1 / (s - m), 1.0         # нахлёст до предела, высота — по ширине кадра
    x = (1 - k * (s - t * m)) / 2
    out = []
    for i, b in enumerate(boxes):
        bw, bh = b[2] - b[0], b[3] - b[1]
        place = {'x': x, 'w': k * a[i], 'h': k,
                 'ix': -b[0] / bw, 'iy': -b[1] / bh, 'iw': SHOT_SIDE / bw, 'ih': SHOT_SIDE / bh}
        out.append({key: round(v * 100, 3) for key, v in place.items()})
        if i < len(lap):
            x += k * (a[i] - t * lap[i])
    return out


# Петли ударов боссов (задание work/bestiary/TASK-hit-clips-system-2026-12-20.md, часть Б; формат набора — договор частей
# work/bestiary/boss-clips/CONTRACT.md, формат 1). Набор лежит рядом со страницей: static/clips/<связка>/ — index.json
# связки, которую принял автор, её петли и кадры still-*.webp (кладёт planner/clipset.py). Связка — страницы сайта с одной
# моделью тела и одним видом: петли у них общие. Петли — одного вида, того, что играет в окне программы (WebView2;
# проверка части Б): CLIP_KIND; петля без файла этого вида — не петля.
CLIP_KIND = 'av1'
CLIP_FORMAT = 1
RE_CLIP_DIR = re.compile(r'[a-z0-9][a-z0-9-]*')
RE_CLIP_FILE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]*\.(mp4|webp)')
RE_CLIP = re.compile(r'/clips/([a-z0-9][a-z0-9-]*)/([A-Za-z0-9][A-Za-z0-9_.-]*\.(mp4|webp))')
CLIP_SLACK = 1 / 30         # отметка попадания позже конца ролика не больше чем на кадр — на конце ролика


def _clip_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and abs(x) != float('inf')


def clip_index(folder, kind=None):
    """Связка набора петель (index.json в folder, договор п. 2) — для страницы: {pages, stances — {ключ стойки: имена по
    языкам}, hits — {ключ удара: запись}}; запись — {loops: [{file — имя файла петли вида kind, stance, len, hits}]} (по
    порядку стоек), {silent: 'name', part_of, still — имя кадра или None} или {silent: 'server'}. Чего нет или что не
    сходится с договором, — не в счёт: петля без файла этого вида, с незнакомой стойкой, с отметкой попадания вне ролика —
    не петля; удар без единой петли — без записи (лучше без петли, чем неверная). index.json нет или он не читается,
    формат не 1, связка названа не по своей папке — None: у связки петель нет."""
    folder = Path(folder)
    idx = datafile.read(folder / 'index.json')[0]
    try:
        have = {e.name for e in os.scandir(folder) if e.is_file()}
    except OSError:
        return None
    if not isinstance(idx, dict) or idx.get('format') != CLIP_FORMAT or idx.get('bundle') != folder.name:
        return None
    stances = {}
    for s in idx.get('stances') if isinstance(idx.get('stances'), list) else ():
        if isinstance(s, dict) and isinstance(s.get('key'), str):
            names = s.get('names') if isinstance(s.get('names'), dict) else {}
            stances[s['key']] = {k: v for k, v in names.items() if isinstance(k, str) and isinstance(v, str)}
    files = idx.get('files') if isinstance(idx.get('files'), dict) else {}
    pattern = files.get(kind or CLIP_KIND)
    pattern = pattern if isinstance(pattern, str) and '{file}' in pattern else None

    def loop(lp):
        if not (isinstance(lp, dict) and lp.get('stance') in stances and isinstance(lp.get('file'), str) and pattern
                and _clip_num(lp.get('len')) and lp['len'] > 0 and isinstance(lp.get('hits'), list)
                and all(_clip_num(t) for t in lp['hits'])):
            return None
        name = pattern.replace('{file}', lp['file'])
        if not RE_CLIP_FILE.fullmatch(name) or not name.endswith('.mp4') or name not in have:
            return None
        if any(t < 0 or t > lp['len'] + CLIP_SLACK for t in lp['hits']):
            return None
        return {'file': name, 'stance': lp['stance'], 'len': float(lp['len']),
                'hits': [float(min(t, lp['len'])) for t in lp['hits']]}
    hits = {}
    for key, rec in (idx['hits'].items() if isinstance(idx.get('hits'), dict) else ()):
        if not isinstance(rec, dict):
            continue
        if 'loops' in rec:
            loops = [x for x in map(loop, rec['loops'] if isinstance(rec['loops'], list) else ()) if x]
            if loops:
                hits[key] = {'loops': loops}
            continue
        quiet = rec.get('silent') if isinstance(rec.get('silent'), dict) else {}
        if quiet.get('reason') == 'name' and isinstance(quiet.get('part_of'), str):
            still = quiet.get('still')
            ok = isinstance(still, str) and bool(RE_CLIP_FILE.fullmatch(still)) and still.endswith('.webp') and still in have
            hits[key] = {'silent': 'name', 'part_of': quiet['part_of'], 'still': still if ok else None}
        elif quiet.get('reason') == 'server':
            hits[key] = {'silent': 'server'}
    pages = [p for p in idx.get('pages') if isinstance(p, str)] if isinstance(idx.get('pages'), list) else []
    return {'pages': pages, 'stances': stances, 'hits': hits}


def clip_sets(folder, kind=None):
    """Принятые связки набора петель в папке (static/clips): {связка: clip_index}; папки нет — {}."""
    try:
        names = sorted(e.name for e in os.scandir(folder) if e.is_dir() and RE_CLIP_DIR.fullmatch(e.name))
    except OSError:
        return {}
    got = ((n, clip_index(Path(folder) / n, kind)) for n in names)
    return {n: x for n, x in got if x is not None}


def clip_stamp(folder):
    """Признак папки набора петель: имена, размеры и время файлов в папках связок; папки нет — None."""
    try:
        out = []
        for d in sorted(os.scandir(folder), key=lambda e: e.name):
            if d.is_dir():
                for f in sorted(os.scandir(d.path), key=lambda e: e.name):
                    if f.is_file():
                        st = f.stat()
                        out.append((d.name, f.name, st.st_size, st.st_mtime_ns))
        return tuple(out)
    except OSError:
        return None


def clip_name(names, lang):
    """Имя стойки на языке страницы; нет его — английское; нет и его — пусто (строка стоек под кадром пустая)."""
    names = names or {}
    return names.get(lang) or names.get('en') or ''


def byte_range(header, size):
    """Кусок файла по заголовку Range (один промежуток байтов, RFC 7233): (первый, последний) — ответ 206; None —
    заголовка нет или он не такой (несколько промежутков, не байты, конец раньше начала) — весь файл, ответ 200; 'bad' —
    промежуток вне файла — ответ 416."""
    m = re.fullmatch(r'\s*bytes\s*=\s*(\d*)\s*-\s*(\d*)\s*', header or '')
    if not m or not (m.group(1) or m.group(2)):
        return None
    if m.group(1):
        a = int(m.group(1))
        if m.group(2) and int(m.group(2)) < a:
            return None
        if a >= size:
            return 'bad'
        return a, min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
    n = int(m.group(2))
    if n == 0 or size == 0:
        return 'bad'
    return max(0, size - n), size - 1
# Что даёт узел на языке страницы: /treestats.<язык>.json рядом с /treestats.json (собирает planner/treegeo.py) и
# /atlasstats.<язык>.json рядом с /atlasstats.json (planner/atlasgeo.py)
RE_TREESTATS = re.compile(r'/(tree|atlas)stats\.([a-z]{2}(?:-[a-z]{2,4})?)\.json')
# Фильтры, полученные из аккаунта, игра кладёт в «Документы»\My Games\Path of Exile 2\OnlineFilters; файл
# переписывается при каждой загрузке. Это хранилище скачанного, а не список фильтров аккаунта: файлы фильтров, которые
# сейчас не выбраны, игра оттуда убирает. Какие фильтры есть в игре, говорит их список в логе (core.RE_FLIST_LINE).
# Файл фильтра из аккаунта игра начинает своей шапкой: «#Online Item Filter», затем строки «#ключ:значение» —
# name (название, как на сайте), version, realm, hash, lastUpdate… Название фильтра программа берёт отсюда: игроку
# не нужно называть фильтр самому.
FILTER_HEAD = '#Online Item Filter'
RE_FILTER_FIELD = re.compile(r'#(\w+):(.*)')


def filter_header(path):
    """Шапка файла фильтра из аккаунта: {ключ: значение}; {} — файл не такой или не читается. Занят другой программой — его ждут (datafile): отпустят,
    и отметка фильтров сменится (App._filters_stamp)."""
    try:
        with open(path, encoding='utf-8-sig', errors='replace') as f:
            if f.readline().strip() != FILTER_HEAD:
                return {}
            head = {}
            for _ in range(40):
                m = RE_FILTER_FIELD.fullmatch(f.readline().strip())
                if not m:
                    break
                head[m.group(1)] = m.group(2).strip()
            return head
    except OSError as e:
        datafile.missed(path, e)
        return {}


def filter_order(item):
    """Порядок фильтров игры (filter_names, выбор фильтра шага в редакторе): (id, запись) — сначала те, что есть в
    игре, по названию, потом без названия, потом прочие."""
    fid, rec = item
    return rec.get('inGame') is not True, not rec.get('name'), (rec.get('name') or fid).lower()
# Настройки игры (там же, в «Документах»): строка item_filter= говорит, какой фильтр выбран (None — выключен).
# Сравнение скопированной вещи со слотом само уходит со страницы через минуту после копии: вещь к тому
# времени или надели, или выбросили. Продлить его нельзя и не нужно — проще скопировать вещь в игре ещё раз.
COPY_SECONDS = 60
READ_SECONDS = 20       # сколько ответ, которого пришлось ждать, остаётся на экране самое меньшее (App._keep_open)
# «Сравнить» и «Надеть» — одна клавиша в игре: второе нажатие по тому же предмету — «Надеть», но не раньше этого
# времени после сравнения: случайное двойное нажатие ничего не отмечает. Было 1 с — игрок успевал взглянуть на ответ и
# нажать снова раньше, нажатие пропадало молча (их слова из игры 2026-11-26: «задержка надевания F2 очень большая,
# прямо раза в 3 уменьшить нужно, сейчас по 3 раза нажимаю чтобы что-то надеть»). 0,3 с — втрое меньше, как просили:
# дрожь клавиши и случайный двойной удар обычно короче.
SAME_GUARD = 0.3
# задание 36: тяжёлый счёт новой копии ждёт, пока её лёгкий шаг («СЧИТАЮ») уйдёт всем подключённым окнам, не дольше
# этого (секунд от копии): окно над игрой не ждёт своей загрузки из-за страницы «Игра», а отстающее окно — всех
LIGHT_WAIT = 0.05
# К1(36): сколько (секунд) окно ждёт на условии копию, что несёт другой поток, — страховка: обычно её принимают сразу, как
# освободится замок, и будят всех
COPY_HOLD = 15.0
# сколько секунд запрос страницы о боях (/api/bz, /api/bzt) ждёт счёт: боёв тира — секунда, четырёх тиров — до пяти
FIGHTS = 12.0
# задание 47: задание пути без копии (прогрев строк «под крафт») молчит столько секунд после новой копии — её лёгкий и
# тяжёлый шаг окна идут без него
PATH_QUIET = 1.0
# строки «под крафт» уже у страницы: столько секунд подряд никто ничего не просит — прогрев отдаёт долг уборки мусора
WARM_CALM = 1.0
SPENT = 8           # столько Desk прошлых состояний ждут разбора (App._retire)
REST = 0.05         # столько секунд поток пути разбирает их и лишнее у окна, когда задание уже ждёт (App._path_rest)
HOLD = 20000        # записей в памятях его Desk, не больше: без них, о надетом, следующая вещь считалась бы на 30 мс дольше, а больше — 30 МБ


class PathYield(Exception):
    """Прогрев строк «под крафт» прерван посреди счёта: поток пути нужен заданию с копией, или подпись памяти сменилась
    (App._warm_line)."""


# копия у игры по F2 дольше стольких секунд, команда ввода ждала общий замок или держала его дольше — строка в журнал
# программы: где ждали и кто держал замок (Commands, lock_holder)
SLOW_STEP = 0.5
# Что игрок выбирает об окнах поверх игры (окно «Настройки» в шапке страниц): имя в App.overlay -> (ключ в settings.json,
# возможные значения, значение по умолчанию). on — окна включены; list — список шага свёрнут ('fold': строка шага и
# имена дел зоны над ней) или раскрыт всегда ('open'); alt — по клавише (Alt) список раскрыт всегда ('any') или только
# когда курсор над ним ('over'); clear — на сколько процентов список прозрачен, пока клавиша не зажата.
OVERLAY_CHOICES = {'on': ('overlay', (True, False), True), 'list': ('overlayList', ('fold', 'open'), 'fold'),
                   'alt': ('overlayAlt', ('any', 'over'), 'any'), 'clear': ('overlayClear', (0, 15, 30, 50), 30)}


def show_in_folder(path):
    """Проводник открывает папку файла, файл в ней выделен."""
    subprocess.Popen('"%s" /select,"%s"' % (os.path.join(os.environ.get('SystemRoot') or r'C:\Windows', 'explorer.exe'), path))


def _choice(value, choices):
    """Значение — одно из возможных, того же вида: 1 не сойдёт за True, '30' — за 30."""
    return any(type(value) is type(c) and value == c for c in choices)


def overlay_from(settings):
    """Настройки окон поверх игры из файла настроек программы: чего в файле нет или что в нём не из возможного — по
    умолчанию."""
    return {name: settings.get(key) if _choice(settings.get(key), choices) else default
            for name, (key, choices, default) in OVERLAY_CHOICES.items()}


class Book:
    """Один план, каким его видит программа: файл оглавления (или план одним файлом), план в рабочем виде,
    каталог данных игры с его своими статами, замечания, отметка времени файлов. id — имя папки плана в
    библиотеке ('' — программа запущена с одним планом, без библиотеки)."""

    def __init__(self, path, pid=''):
        self.id = pid
        self.path = Path(path)
        self.plan = core.norm_plan({})[0]
        self.catalog = None
        self.problems = []
        self.unsure = False      # замечания посчитаны без части данных игры (App._data_short): страницам их не показывают
        self.error = None
        self.mtime = None
        self.parts = []          # файлы частей плана (маршрут, билд), если план собран из них
        self.read = False        # план прочитан хотя бы раз
        self.deaf = False        # лог читали, пока плана ещё не было: реплики, которых он ждёт, в прочитанном не найдены (App.hear_again)
        self.stages_up = None    # этапы прежнего вида, переведённые в новый (для файла), — пока файл не переписан
        self.written = None      # отпечаток файлов сразу после последней записи из редактора — App.save_build
        self.page_save = None    # последняя запись из редактора: (её запрос, отпечаток файлов после неё) — App.save_page


def _book_field(name):
    """Поле плана у программы — поле книги, на которую она сейчас смотрит (App.book)."""
    return property(lambda app: getattr(app.book, name), lambda app, value: setattr(app.book, name, value))


class App:
    """Состояние программы. Все обращения идут под замком self.cond.

    Планов может быть несколько (библиотека plans/, planlib). Каждый герой идёт по своему плану (runs/plans.json):
    программа держит книгу плана героя текущего забега (active) — по ней разбирается лог и собирается страница
    «Игра». Редактор может открыть и другой план: на время его запроса программа смотрит на книгу того плана
    (editing). Поля plan, catalog, plan_problems… — поля книги, на которую программа смотрит сейчас (book)."""

    plan = _book_field('plan')
    catalog = _book_field('catalog')
    plan_problems = _book_field('problems')
    plan_error = _book_field('error')
    _plan_mtime = _book_field('mtime')
    _plan_parts = _book_field('parts')
    _stages_up = _book_field('stages_up')
    plan_path = property(lambda app: app.book.path, lambda app, value: setattr(app.book, 'path', Path(value)))

    def __init__(self, log_path, plan_path, runs_dir, filters_dir=None, archive_dir=None, config_path=None,
                 icons_dir=None, catalog_dir=None, knowledge_dir=None, backup_dir=None, plans_dir=None, clips_dir=None):
        # Библиотека планов (plans/): нет её — программа работает с одним планом plan_path, как раньше.
        # plan_path при библиотеке — оглавление плана, с которого начать (пока лог не назвал героя).
        self.plans_dir = Path(plans_dir) if plans_dir else None
        start = Path(plan_path)
        self.book = self.active = Book(start, start.parent.name if self.plans_dir else '')
        self.books = {self.book.id: self.book} if self.plans_dir else {}
        self._lib = {}                # строки списка планов: id -> (отметка файлов — None: файл занят, строка planlib.summary)
        self._lib_back = False        # занятый файл плана отпустили, его строка прочитана: страницам — новый список
        self.run_plans = {}           # забег -> {'plan': id плана, 'at': когда сказано, 'ask'?: спросить у нового героя}
        self._data_seen = len(datafile.freed)   # докуда прочитан список файлов данных, которые отпустила другая программа (data_again)
        self._data_stuck = []         # какие файлы данных не читаются сейчас: страница о них говорит (kept_rows)
        self._data_turn = 0           # сколько раз данные дочитывали: счёт, начатый по прежним, — под другой подписью (_stats_view)
        self._cat_due = False         # каталог надо прочитать заново, а его файл занят (data_again)
        self.catalog_dir = Path(catalog_dir) if catalog_dir else ROOT / 'catalog' / 'data'
        self.use_catalog(gamedata.load(self.catalog_dir))
        # Картинки умений и вещей; какие из них есть, страница узнаёт из состояния (поле icons)
        self.icons_dir = Path(icons_dir) if icons_dir else HERE / 'static' / 'icons'
        self.tree_path = HERE / 'static' / 'tree.json'   # геометрия дерева для карты (см. treegeo.py)
        self.treestats_path = HERE / 'static' / 'treestats.json'   # что даёт каждый узел — для правки дерева
        # то же для дерева атласа (см. atlasgeo.py): карта и правка у двух деревьев общие
        self.atlas_path = HERE / 'static' / 'atlas.json'
        self.atlasstats_path = HERE / 'static' / 'atlasstats.json'
        # деревья восхождений (см. treegeo.ascendancies): что даёт узел — те же treestats*.json дерева героя
        self.ascendancy_path = HERE / 'static' / 'ascendancy.json'
        self._geo = {}                # данные деревьев для проверки правок: 'tree' / 'atlas' -> (время файла, данные)
        self._tree_lines = (None, {})  # что даёт каждый узел дерева героя: (время файла, данные)
        self._tree_values = (None, {})  # то же числами игры (treevalues.json): (время файла, данные)
        self._faced = {}                # строки и числа узлов для класса героя плана: {'lines' | 'values': (ключ, данные)}
        self._sorts = (None, None, {}, {})      # (дерево, Восхождение, сорта узлов, соседи) — node_values
        self._turns = None      # (узлы вокруг гнёзд, числа узлов, заменённые, взятые, самоцветы, Turns) — node_turns
        self._near = (None, None, {}, None, 0)  # (дерево, взятые узлы, узлы вокруг гнёзд, события, сколько их) — near_sockets
        self._gifts = None      # что взятые узлы меняют у самоцветов в гнёздах (jewelradius.gifts) — near_sockets
        self._seats = (None, 0, [], [])         # (события, сколько их, самоцветы памяти, что из них в счёте) — jewel_seats
        self._kinship = ([], {})                # (надетое, сколько на нём меток родства) — kinship
        self._seated = {}                       # самоцвет в гнезде: (id предмета, узлы в радиусе) -> (предмет, копия) — seated
        self._replaced = (None, None, {})       # (дерево, самоцветы в гнёздах, узлы, которые они заменили) — replaced_nodes
        self._own_lines = (None, None, {})      # (строки узлов, заменённые узлы, строки узлов героя) — hero_lines
        self._hand_nodes = (None, {})   # узлы, которые дают исключения рук: (строки узлов, {исключение: [узлы]})
        # Куда складывать прежние версии файла плана перед правкой со страницы (у плана библиотеки — своя папка
        # внутри: части разных планов называются одинаково) и убранные из библиотеки планы
        self.backup_dir = Path(backup_dir) if backup_dir else (
            self.plans_dir.parent / 'backup' if self.plans_dir else Path(plan_path).resolve().parent / 'backup')
        self.config_path = Path(config_path) if config_path else None
        self.selected_filter = None   # что выбрано в настройках игры; None — настройки не прочитаны
        self._config_mtime = None
        # Язык клиента игры (строка language= настроек) и что игра пишет в лог на этом языке: шаблоны
        # системных строк и реплики по кодам строк (logtext.LogText). Пока настройки не прочитаны — русские строки.
        self.client_lang = None
        self._lang_said = None        # чем язык назвали: слово настроек или узнанный по логу (set_client_lang)
        self._lang_seen = (None, 0)   # какой лог и до какого места по нему уже смотрели (detect_client_lang)
        self._log_pack = None         # тексты каталога, из которых собран log_text; None — их нет или файл ещё не прочитан
        self.log_text = logtext.LogText()
        self._speech = {}             # реплики игры для редактора: язык страницы -> {код: «Имя: текст»}
        self._stats = {}              # тексты свойств для поля награды редактора: язык страницы -> {коды: текст}
        self._pending_at = None       # когда короткий заход превратится в смену шага
        self.opener = webbrowser.open  # чем открыть страницу в браузере системы (в проверках — подмена)
        self.revealer = show_in_folder  # чем показать файл в его папке (в проверках — подмена)
        self.journal = None            # журнал программы (program.log): есть только у её окна (desktop.py)
        self.f2 = None                 # журнал ответов F2 (f2log.Journal) — там же и у него же
        # Вещь, которую игрок скопировал в игре (Ctrl+Alt+C): разобранный текст, живёт только в памяти.
        self.copied = None
        self.copy_until = None        # когда сравнение с этой вещью само уйдёт со страницы
        self._copy_held = None        # копия (её at), чей ответ ещё считается: окно его дождётся (_keep_open)
        # Последний скопированный предмет — для блока «На столе» режима «Крафт»: живёт, пока не скопируют другой (сравнение
        # уходит со страницы через минуту, а предмет на столе остаётся). Только в памяти, как и копия.
        self.desk = None
        # карточка «Возможные свойства» предмета на столе (modsref.block): по языку — (признак предмета и каталога, данные)
        self._mods_mem = {}
        self._foes_mem = None        # удары боссов впереди для живучести (_foes): (от чего зависят, они)
        self._desk_args = {}          # из чего режим «Крафт» считает: то же, что последнее состояние «Игры» (по языку)
        self._desk_kw = {}            # и что ему ещё нужно: картинки, что лежат в папке, строки слотов «Игры» по слоту
        self._grow_mem = (None, {})   # кэш «Крафта» на одно состояние без копий (state_version, язык): окно и страница
        self._craft = (None, None)    # (признак, ответ /api/craft строкой): тот же признак — тот же ответ
        # задание 36 — публикация копии в два шага: поток событий -> (это поток «Крафта», ключ копии, чей лёгкий шаг он
        # уже отдал); когда пришла копия (time.monotonic) — отсрочка тяжёлого счёта от неё; прежнее состояние окна
        # последнего полного прохода (ключ копии, переведённое состояние) и данных «Крафта» — по языку: из них лёгкий шаг
        self._streams = {}
        self._copy_mono = 0.0
        # задание 8: забег, чья запись надетого взяла свежий уровень умения от копии (fresh_grants), — в файл забега и в
        # пересчёт состояния, когда ответ окна о копии ушёл (fresh_due)
        self._grants_due = None
        self._last_state = {}
        self._last_craft = {}
        # К1(36), шаг 2 разбора «F2 ждёт»: ввод, что ждёт замок, — отметки потока команд (Commands: одна на команду в
        # очереди, ставит её тот, кто кладёт, до ожидания замка; кортеж — читают его без замка); своя маленькая защёлка
        # — у неё же очередь команд (общий замок в это время занят счётом)
        self._carriers = ()
        self._carry = threading.Lock()
        # версия состояния без копий: «Нужды» и «Слоты» от скопированного предмета не зависят — копия их не пересчитывает
        self.state_version = 0
        self._desks = {}              # язык -> (state_version, Desk, посчитаны ли «Нужды» и «Слоты»)
        # задание 34, шаг 2 (ступень пути): счёт пути — своим потоком вне общего замка (_path_loop), задания по одному,
        # последнее побеждает ((подпись памяти, язык, копия, слот, место, подпись предмета) -> {state, lang, at, slot,
        # key, item, bar, fail}); ключи упавшего счёта (Desk.path_failed: слово без ступени); мс счёта у копии (cp.took);
        # Desk счёта по снимку состояния — (подпись памяти, язык, Desk); подпись памяти нынешнего состояния по языку
        # (_path_sig: последняя — для _path_yield без замка; по набору данных «Игры» — пока окна его не считали)
        self._path_sigs = {}
        self._path_argsig = {}
        self._path_jobs = {}
        self._path_cv = threading.Condition(threading.Lock())
        self._path_thread = None
        self._path_running = None
        self._path_failed = set()
        self._path_ms = {}
        self._path_desk = None
        # Desk прошлых состояний — окон, страницы и счёта пути: сами они не уходят (Desk и его ядро держат друг друга, а уборку по всей памяти
        # сторож бережёт, lagwatch) — их памяти отпускает поток пути, частями, перед своими заданиями (_retire, _path_rest)
        self._spent = []
        self._full = False              # память ответов окна больше предела (gctune.LIMIT): лишнее уберёт он же (_path_rest)
        # задание 47: прогрев строк «под крафт» — (подпись памяти, язык) -> {слот: строка или None}; толчок только
        # «Крафту» — свой счётчик (craft_version: поток «Крафта» будит и он, поток «Игры» — нет); warm — прогрев включён
        # (prepare: программа; App тестов — выключен, пока тест его не включит)
        self._warm = {}
        self.craft_version = 0
        self.warm = False
        # у каких слотов строка «под крафт» стояла до смены подписи: язык -> слоты (_craft_lines: место не прыгает); сколько
        # счётов страницы «Крафт» идёт (craft_json) — прогрев их ждёт (_warm_page)
        self._warm_was = {}
        self._craft_counts = 0
        # опасность боссов (bossdanger.py): посчитанное по признаку того, от чего оно зависит (числа героя, уровень боя,
        # надетое) — состояние меняется на каждую строку лога, а числа героя и удары — редко
        self._bz_mem = {}
        # время боя с боссами блока по герою из программы (herodamage.py, heroinput.py): вход героя — по признаку того, из
        # чего он (надетое, отметки, взятые узлы, уровень героя); бой — по входу, монстру и уровню
        self._dmg = (None, None)
        self._dmg_mem = {}
        self._gear = (None, None)       # прежний счёт урона героя (_damage_old): (признак, invest.Damage)
        self.counter = None             # кто держит счёт Path of Building (pobcount.Keeper, serve); None — его нет
        self._asked = (None, None)      # о какой копии счёт уже спросили наперёд (_count_ahead): (счёт, вещь)
        self._shares_wait = False       # окно ответило раньше, чем счёт сказал, из чего «Урон героя» (_damage_told): скажет — дорисовать
        self._shares_sign = None        # о чём его спросили в последний раз
        self._meters = (None, {}, None, (None, None))   # счёты для сравнения вещей (_meter): (чей, {подпись: geardmg.Meter}, …)
        self._counting = False          # он ещё открывает нынешнего героя: ответа о вещи окно ждёт
        self._early = None              # state_version, в которой окно его ещё ждало: «Крафт» этого состояния посчитан без урона
        self._counted = (None, None)    # (state_version, счёт, которым она уже отвечает): его толчок ей ничего нового не скажет (_count_ready)
        self._hitter = None             # чей счёт меряет бои героя (_meter) и сам боец (_boss_fighter); _shown — времена, что страница видит
        self._fighter, self._shown = None, {}
        # умения с монстром, чьего урона он не знает (_meter): без них его число, а то и вовсе нет числа; и слова об этом у боёв блока
        self._without, self._told = (), (None, None, None)
        # тиры одной атакой (/api/bzt): язык -> (признак, [(шаг, тир, уровень)], неизвестных слотов) последнего состояния
        self._dmg_tiers = {}
        # окно сравнения (задание 23): предмет ПОСЛЕ своего верного шага у строк «УЛУЧШИТЬ» — по языку {строка: предмет};
        # строку боссов «после сущности» блок боссов считает с ним
        self._keep_after = {}
        self._copy_ctx = {}           # задание 31: что _stats_view посчитал на шаге — для ответа о предмете на столе
        self._faulted = {}            # копия, ответ о которой сорвался и причина уже в журнале: {предмет или камень: сама копия} (_fault_of)
        # боссы тира путевого камня с его свойствами — последний счёт по языку: (sig, счёт, файл ударов, номер языка) —
        # карты и удары окна страница берёт отдельно (/api/way, way_json)
        self._way_last = {}
        # числа героя последнего счёта блока боссов по языку: (герой, файл ударов, номер языка) — бои карт тира страница
        # берёт отдельно (/api/bz, bz_view)
        self._bz_last = {}
        # картинки боссов (planner/static/icons/boss-<слаг>.webp, catalog/boss_pics.py): {слаг: имена картинок по
        # порядку частей} — по папке картинок при каждой сборке состояния (boss_pictures); у каких из них рядом картинка
        # 512 (boss_shots); рамки фигур картинок 512 (shot_boxes) и признак файла, по которому они прочитаны
        self._boss_pics = {}
        self._boss_shots = set()
        self._shot_boxes, self._boxes_seen = {}, None
        # петли ударов боссов (static/clips: clip_sets): связки набора, {слаг страницы: связка} и признак папки, по которому
        # они прочитаны (_clips_now)
        self.clips_dir = Path(clips_dir) if clips_dir else HERE / 'static' / 'clips'
        self._clips, self._clip_pages, self._clips_seen = {}, {}, None
        self.wore = None             # последний «надеть»: строка, время, имя — окно страницы коротко говорит «ГОТОВО · надето»
        self.copy_pick = None         # (время копии, строка): слот, выбранный для неё на странице (кольцо 1 или 2)
        self.clip = 'off'             # чтение буфера: 'on', 'off' или текст ошибки
        self.keys = None              # клавиши страницы в игре — «Надеть» и «Закрыть» (clip.WinKeys): их state — на странице
        # какие клавиши держать: первые функциональные, которых игра не занимает (по её настройкам, load_config):
        # «Сравнить / Надеть», «Закрыть» и «Программа ↔ игра»
        self.key_choice = clip.pick_keys(names=clip.ALL_KEYS)
        self.key_copies = False       # клавиша «Надеть» ещё и сравнивает: сама копирует предмет под курсором (serve)
        self.heard = None             # что игра сказала о характеристиках героя в текстах копий: {hero, least, most} (_hear)
        self.copied_raw = None        # текст предмета в окне сравнения: тот же предмет под курсором ещё раз — «Надеть»
        self.copy_mod = clip.VK_MENU  # клавиша «подробное описание предмета» в игре: с ней «Сравнить» копирует тиры
        self.copy_cursor = None       # где был курсор, когда пришла копия: на его высоте встанет окно ответа поверх игры
        # Окна поверх игры (overlay.py; есть только у окна программы, desktop.py): can — программа их умеет, on — игрок
        # их не выключил (настройка overlay в settings.json). window_toggle — «Программа ↔ игра»: окно программы вперёд
        # или назад в игру; window_front — впереди ли окно программы (клавиша слушается и в нём).
        # Остальное в overlay — выбор игрока (OVERLAY_CHOICES): list, alt, clear.
        self.overlay = dict(overlay_from({}), can=False)
        self.window_toggle = None
        self.window_front = None
        # ответ на ввод на месте (окна поверх игры: Overlay.press) — зовётся в миг F2 и копии, до копии у игры и до
        # общего замка: 'key', 'new', 'same', 'clip', 'none' (f2_press); нет окон поверх игры — None
        self.press_hook = None
        # Обновление программы (update.Updater): есть только у окна программы (desktop.py) — сервер из исходников о новых
        # версиях не спрашивает. Его состояние — /api/update (шапка всех страниц) и поле update состояния «Игры».
        self.updater = None
        # Каталог одобренных планов (plancat.py): спрашивается вместе с проверкой обновлений (окно программы:
        # update.Updater.also) и когда игрок открывает «Каталог» в редакторе; файл плана — только по «Поставить» /
        # «Обновить». Ключ подписи — тот же, что у обновлений; нет его — каталог не спрашивается.
        self.plancat = plancat.Catalog(signed.embedded_key(), 'PoE2Runbook/%s' % (
            appversion.program((self.base_catalog or {}).get('version')) or '%s.%d' % (appversion.GAME, appversion.BUILD)))
        self._plancat_jobs = {}       # uid плана, который сейчас качается («Поставить» / «Обновить») -> 'load'
        self._shas = {}               # SHA-256 файла плана библиотеки (planlib.bundle_sha): id -> (отметка файлов, sha)
        self.shut_at = None           # когда нажата «Закрыть» в игре: страница убирает своё верхнее окно
        # Путевой камень, скопированный в игре: страница отвечает «идти / без босса / не идти». Плана для
        # ответа не нужно: класс опасности каждого аффикса лежит в базе знаний (knowledge/waystones.json),
        # файл перечитывается при изменении.
        self.way = None
        self._res_mem = {}          # язык -> (признак, ответ о ресурсе): _res_view
        self.know_path = Path(knowledge_dir if knowledge_dir else ROOT / 'knowledge') / 'waystones.json'
        # Справочник игры: боссы, задания и награды по зонам (knowledge/landmarks.json). План ссылается на его
        # записи; файл перечитывается вместе с планом.
        self.marks_path = self.know_path.with_name('landmarks.json')
        # Шаблон кампании (knowledge/campaign.json): маршрут из того, что задаёт игра, — основа «Нового плана»
        self.template_path = self.know_path.with_name(planlib.TEMPLATE)
        self.load_zones()
        self.marks = {}               # {id: запись}
        self.marks_game = None        # версия игры, для которой справочник составлен
        self.know = None
        self.know_problems = []
        self._know_mtime = False      # False — файл ещё не читали (None — читали, файла нет)
        self._names = {}              # названия плана на языке страницы: язык -> (признак, i18n.Names)
        self._geo_lang = {}           # файлы геометрии деревьев с названиями узлов на языке страницы (geo_file)
        self._words = (None, {}, {})  # слова игры на языке программы для событий лога (game_words): каталог, зоны, классы
        self.cond = threading.Condition()
        # ввод игрока (клавиши в игре, копия из буфера, кнопки страниц) — командами в очередь: кто кладёт, замка не ждёт
        self.commands = Commands(self)
        self.version = 0
        # Лог игры; None — игра не найдена (страница так и говорит). Папка игры, если её нашла или узнала программа:
        # по ней буфер и клавиша «Надеть» узнают окно игры. follow — как спросить Windows, из какой папки запущена
        # игра (None — не спрашивать: лог назван параметром); picker — окно выбора папки (есть только у окна
        # программы, desktop.py); settings_path — где программа помнит папку игры.
        self.log_path = Path(log_path) if log_path else None
        self.game_dir = None
        self.follow = None
        self.picker = None
        self.settings_path = None
        self.clip_source = None
        self.game_problem = None     # игрок указал папку, в которой игры нет: страница говорит это вместо статуса
        self._follow_at = 0.0
        self.plan_path = Path(plan_path)
        self.runs_dir = Path(runs_dir)
        self.filters_dir = Path(filters_dir) if filters_dir else None
        self.archive_dir = Path(archive_dir) if archive_dir else None
        self._fcache_key = None
        self._fcache = None
        self._fnames = (False, {})    # фильтры игры с названиями: (отметка фильтров, {id: {name, inGame}}); False — ещё не читали
        self.parser = core.LogParser(free=self.asc_free())
        self.run = core.Run()
        # Все забеги из лога по порядку (id -> Run); текущий — self.run. Забег начинает новый герой,
        # а вернуться к прежнему герою можно только словом игрока: в логе нет имени вошедшего.
        self.runs = {}
        # уровни зон забегов по версии игры: id забега -> [(код зоны, уровень, версия игры в логе)] — для крафта: сыгранный
        # забег того же маршрута на той же версии (played_levels, задание 11)
        self._zone_tags = {}
        self._played = (None, None)
        self.session_ts = None   # когда в последний раз был экран выбора персонажа
        self.claims = {}         # время такого экрана -> id забега, который с него продолжается
        self._asc = {}           # счёт вознесений героя каждого забега
        self._sums = {}          # короткие сведения о забегах для списка на странице
        self._reviews = {}       # разборы времени героев (review_of): (забег, план) -> (признак свежести, разбор)
        self._run_times = {}     # нажатия «Шаг пройден» и паузы героев из их файлов: забег -> (время файла, списки)
        self._again = None       # где карты начинали заново, по всем героям (restarts_view): (признак свежести, данные)
        self.gone = set()        # забеги, о героях которых игрок сказал: его больше нет (погиб, удалён)
        # Атлас общий у героев одной лиги, а лигу лог не пишет: её называет игрок. atlas_links — забег ->
        # забег героя, чей атлас продолжает его герой, или '' — атлас новый; atlas_had — забег -> узлы,
        # которые игрок отметил взятыми до лога (runs/atlas.json)
        self.atlas_links, self.atlas_had = {}, {}
        self._astate = None      # атлас героя и атласы, из которых он выбирает (_atlas_state): (признак свежести, данные)
        # Файлы со словами игрока (keepfile): путь -> файл. Файлы забегов прибавляются, когда забег становится текущим (attach_run)
        self.kept = {}
        self._kept_fault = None  # на чём споткнулось повторное чтение: одно и то же — одна строка в журнале
        self._kept_stuck = False # сказанное сейчас никуда не записывается (again)
        self.lost = {}           # что пропало с испорченным файлом: имя файла -> с какого времени сказанного нет (0 — ничего не осталось)
        self._plans_due = []     # новые герои, которым план ещё не дан: чей он, скажет plans.json, а он занят (give_plan)
        for path, kind, take, give, late in (
                (self._claims_path(), list, self._take_claims, self._give_claims, self._late_claims),
                (self._gone_path(), list, self._take_gone, self._give_gone, None),
                (self._atlas_words_path(), dict, self._take_atlas_words, self._give_atlas_words, None),
                (self._run_plans_path(), list, self._take_run_plans, self._give_run_plans, self._late_run_plans)):
            self.kept[path] = keepfile.Kept(path, kind, take, give, late=late)
            self.kept[path].load()
        self.log_ok = False
        self.loop_error = None   # что сломалось в цикле чтения: пока он падает, «лог читается» было бы неправдой
        self._loop_fault = None  # само исключение словами Python: пока оно то же, журнал и страница о нём уже знают
        self.last_log_ts = None
        self.game_tag = None     # версия игры у игрока, как её называет лог при каждом запуске игры («0.5.5h»)
        self._pos = 0
        self._buf = b''
        self._blank = {k: deepcopy(getattr(self, k)) for k in self.FROM_DATA}

    # --- данные игры ------------------------------------------------------

    # Память о том, что посчитано по файлам данных: их дочитали после запуска (_data_back) — она снова пуста, какой была в начале. Новая память
    # о посчитанном по ним дописывается сюда
    FROM_DATA = ('_geo', '_tree_lines', '_tree_values', '_faced', '_hand_nodes', '_names', '_geo_lang', '_words', '_stats', '_speech', '_lang_seen',
                 '_boxes_seen', '_clips_seen', '_mods_mem', '_desk_args', '_desk_kw', '_grow_mem', '_craft', '_last_state', '_last_craft', '_desks',
                 '_path_sigs', '_path_argsig', '_path_jobs', '_path_failed', '_path_ms', '_path_desk', '_spent', '_warm', '_warm_was', '_bz_mem',
                 '_bz_last', '_dmg', '_dmg_mem', '_dmg_tiers', '_keep_after', '_copy_ctx', '_way_last', '_res_mem', '_sums', '_reviews', '_again',
                 '_astate', '_played', '_sorts', '_near', '_gifts', '_turns', '_seats', '_seated', '_kinship', '_replaced', '_own_lines', '_gear', '_meters',
                 '_asked', '_counted', '_hitter', '_fighter', '_shown', '_without', '_told', '_foes_mem')
    # то же у модулей: ключи их памяти — подписи и номера объектов, а не сами данные
    MODULES_FROM_DATA = (('anoint', '_CACHE'), ('craftcore', '_SIG'), ('craftdesk', '_CHEAP'), ('craftdesk', '_KEEP_FIRST'), ('craftdesk', '_DEAR'),
                         ('craftdesk', '_BEST'), ('craftdesk', '_WHITES'), ('craftdesk', '_LOCAL'), ('craftpath', '_PATH'), ('craftpath', '_STEP'), ('flaskplaces', '_LAG'),
                         ('heroinput', '_NAMES'), ('craftpath', '_EARLY'), ('invest', '_INSERTS'), ('riskorb', '_MEM'))

    def use_catalog(self, cat):
        """Каталог данных игры cat (gamedata.load) — всей программе: при запуске и ещё раз, когда его дочитали (_data_back)."""
        # Каталог данных игры (catalog/data): по нему план разворачивает строки аффиксов в ступени, а вещь
        # из буфера находит свою строку. Нет каталога — план с такими строками сообщит об этом сам.
        # base_catalog — каталог как он лежит на диске; catalog — он же со своими статами билда, который
        # сейчас прочитан (gamedata.with_stats): им пользуется всё, что считает статы.
        self.base_catalog = cat
        for book in {self.book, self.active, *self.books.values()}:
            book.catalog, book.mtime = cat, None        # план перечитается: его свои статы — в этом каталоге
        # подписи копии предмета на всех языках клиента — из таблицы строк игры в каталоге
        itemcopy.use_catalog(self.base_catalog)
        # чем игра называет вещи слотов: словарь собран до первого вопроса редактора (item_readings идёт без замка)
        gamedata.item_reading(self.base_catalog, '')
        # Зоны с собственным уровнем (узлы механик, арены боссов): этап карт они не открывают
        self.own_level = gamedata.own_level(self.catalog)
        # Зоны внутри другой боевой зоны (Глубины бездны, Руины ваал): заход в них — часть зоны, откуда вошли (core.with_host)
        self.side_areas = gamedata.side_areas(self.catalog)
        # Зоны, которые герой проходит не как обычные (города, арены, зоны внутри зоны, комнаты испытаний): что сейчас
        # падает, по ним не считают
        self.special_zones = gamedata.special_zones(self.catalog)
        # Уровни боевых зон по данным игры: фильтр в городе проверяется для шага впереди (core.ground_level)
        self.zone_levels = gamedata.zone_levels(self.catalog)
        # Как игра поднимает уровень зоны с прохождением (флаги таблицы зон): уровень зоны впереди — по нему
        self.zone_rule = gamedata.zone_rule(self.catalog)
        # Опыт обычного монстра по уровню 1…100 (таблица игры: damage.json.gz, levels.experience) — мерка опыта за
        # убийство у счётчика опыта (core.xp_kill). Читается один раз с каталогом и передаётся в derive, как zone_levels:
        # view() идёт под общим замком, файлов он не читает
        self.xp_exp = ((herodamage.load_cat(self.catalog) or {}).get('levels') or {}).get('experience')
        # Тир путевого камня по уровню карты (таблица камней каталога): счётчик опыта на картах пишет тир (core.xp_maps)
        self.tiers = gamedata.waystone_tiers(self.catalog)

    def load_zones(self):
        """Что база знаний говорит о зонах: читается при запуске и ещё раз, когда данные дочитали (_data_back)."""
        # Зоны кампании с одним названием (knowledge/area-variants.json): какая из них мирная, какая боевая, какой в
        # прохождении не бывает — редактор и «Разбор» пишут это рядом с названием
        self.variants = gamedata.area_variants(self.know_path.with_name('area-variants.json'))
        # Зоны без возврата (knowledge/no-return.json): режим «Крафт» не называет их местом ловли (задание 17, правило Г)
        self.no_return = gamedata.no_return(self.know_path.with_name('no-return.json'))

    def _unread(self):
        """Каких частей каталогу недостаёт, потому что файл держит другая программа (gamedata.load)."""
        return (self.base_catalog or {}).get('_unread') or ()

    def _program_data(self, path):
        """Файл из тех, что ждёт datafile, — данные программы, а не фильтр игрока (filter_header)."""
        return not any(d is not None and d in Path(path).parents for d in (self.filters_dir, self.archive_dir))

    def data_stuck(self):
        """Файлы данных программы, которые не читаются дольше datafile.LONG: [(путь, отказ)]. О справочнике игры говорит сам план (load_plan)."""
        return [(p, e) for p, e in datafile.busy(datafile.LONG) if self._program_data(p) and p != str(self.marks_path)]

    def _data_short(self):
        """Каких данных игры — каталога, деревьев, справочника — не хватает, чтобы судить план: [(путь, отказ)]. Их файлы держит другая программа или
        отпустила только что, а посчитанное без них ещё не пересчитано (data_again). Файла нет вовсе — судят по тому, что есть."""
        own = {str(p) for p in (self.tree_path, self.atlas_path, self.ascendancy_path, self.treestats_path, self.treestats_path.with_name('treevalues.json'),
                                self.marks_path)}
        late = datafile.busy() + [(p, OSError(errno.EACCES, '', p)) for p in datafile.freed[self._data_seen:]]
        return [(x[2], OSError(*x)) for x in self._unread()] + [
            (p, e) for p, e in late if p in own or (self.base_catalog is None and self.catalog_dir in Path(p).parents)]

    def data_again(self, lock):
        """Файлы данных, которые держала другая программа (datafile), — ещё раз, без общего замка. Отпустили — под ним заново считается всё, что считали
        без них (_data_back): один раз на все файлы, занятые вместе. True — о файле, который не читается, страница ещё не сказала (kept_rows)."""
        datafile.again()
        was, stuck = self._data_stuck, self.data_stuck()
        self._data_stuck = [p for p, _ in stuck]
        for p, e in stuck:
            if p not in was:
                faults.why(e, 'data file busy')         # в журнал — один раз, а не каждые полсекунды
        upto = len(datafile.freed)
        if self._data_seen == upto or datafile.soon():
            return self._data_stuck != was
        files = [p for p in datafile.freed[self._data_seen:upto] if self._program_data(p)]
        try:
            if files:
                cat = self.base_catalog
                # из переводов каталог берёт названия готовых статов (flaskplaces.prime)
                self._cat_due = self._cat_due or cat is None or bool(self._unread()) or any(i18n.LANG_DIR in Path(p).parents for p in files)
                if self._cat_due:
                    got = gamedata.load(self.catalog_dir, 0)
                    self._cat_due, cat = got is None, got or cat        # обязательный файл как раз заняли — ещё раз, когда отпустят
                with lock:
                    self._input_gate()          # ввод ждёт замок — сначала его применят
                    self._data_seen = upto      # раньше пересчёта: он судит план уже по этим файлам (_data_short)
                    self._data_back(cat, files)
                    self._bump()                # под тем же замком: ответ, что ещё считается без этих файлов, — уже о прошлом состоянии
                i18n.say('data files read again: %s' % ', '.join(sorted({os.path.basename(p) for p in files})), flush=True)
        finally:
            self._data_seen = upto          # и когда пересчёт не удался; до него ответы страницам — ещё без этих файлов (data_late)
        return not files and self._data_stuck != was

    def data_late(self):
        """Ответ, который сейчас считают, — без файла данных: его ещё ждут или только что отпустили. Страница спросит снова. Под замком."""
        return datafile.soon(since=self._data_seen)

    def _data_back(self, cat, files):
        """Файлы данных files дочитаны, cat — каталог (тот же или прочитанный заново): всё, что посчитано без них, — заново, как при запуске. Под замком."""
        whole = cat is not self.base_catalog
        self.use_catalog(cat and {k: v for k, v in cat.items() if not k.startswith('_') or k == '_unread'})     # без посчитанного в нём самом
        with self._path_cv:             # очередь счёта пути — под своей защёлкой
            self._data_turn += 1
            for name, blank in self._blank.items():
                setattr(self, name, deepcopy(blank))
        for module, name in self.MODULES_FROM_DATA:
            getattr(sys.modules.get(module), name, {}).clear()
        self.load_zones()
        if self.counter is not None:
            self.counter.use(self._count_rules())
        self._know_mtime = False
        self.load_plan()
        self.load_know()
        # лог разобран по прежним данным: язык клиента, названия зон, дерево героя, а без справочника игры — и без реплик плана
        if self.set_client_lang(self._lang_said):
            pass
        elif self._pos and (whole or {str(self.tree_path), str(self.ascendancy_path), str(self.marks_path)} & set(files)):
            self.replay()
        elif self.run.id in self.runs:
            self.attach_run()
        self._copy_back()

    def _copy_back(self):
        """Скопированное разбирается заново: без дочитанных данных предмет могли узнать не до конца, и ответ окна был неполным."""
        item, text, place = self.copied, self.copied_raw, self.copy_cursor
        if self.desk is not None and self.desk is not item:
            itemcopy.identify(self.catalog, self.desk)          # предмет «Верстака»: после него скопировали ресурс
        if item is None:
            return
        if self.desk is item:
            self.desk = None
        self.copied = self.copied_raw = None
        self.take_copy(text, item['at'])
        self.copy_cursor = place            # окно остаётся там, где стояло

    # --- план -------------------------------------------------------------

    def _plan_stamp(self):
        """Время изменения файла плана, файлов его частей (маршрут, билд, личное), справочника игры и фильтров
        игры (их названия входят в план): изменился любой — план перечитывается. Файлу, которого пока нет на
        диске, соответствует None."""
        return (self.plan_path.stat().st_mtime,) + self._parts_stamp()

    def _parts_stamp(self):
        """Отметка плана без его оглавления: (время каждой части…, время справочника игры, фильтры игры)."""
        stamp = []
        for path in list(self._plan_parts) + [self.marks_path]:
            try:
                stamp.append(path.stat().st_mtime)
            except OSError:
                stamp.append(None)
        return tuple(stamp) + (self._filters_stamp(),)

    def _filters_stamp(self):
        """Фильтры игры, какими их сейчас видно: (файлы её папки фильтров с их временем, последний список фильтров
        аккаунта из лога). Новый фильтр из аккаунта, удалённый или переименованный на сайте меняет отметку. Файлов
        None — папку фильтров игры не прочесть (не названа, нет игры на этой машине); списка None — его в логе ещё
        не было."""
        try:
            # файл держит другая программа — времени у него нет: отпустят, и отметка сменится
            files = tuple(sorted((p.name, None if datafile.waits(p) else p.stat().st_mtime) for p in self.filters_dir.iterdir() if p.is_file()))
        except (OSError, AttributeError):
            files = None
        return files, self.parser.account_filters

    def filter_names(self):
        """Фильтры игры с названиями: {id: {name, inGame}}; id — код фильтра, как его называет лог. Фильтры игры —
        фильтры аккаунта (свои и те, на которые подписан игрок), их последний список игра пишет в лог, когда открывают
        выбор фильтра в настройках (core.LogParser.account_filters). inGame: True — фильтр в этом списке или его файл
        лежит в папке фильтров игры (игра пишет туда фильтр, который загружает): его можно выбрать в игре; False —
        список есть, а фильтра в нём нет (удалён из аккаунта, на него не подписаны); None — не известно: списка в
        логе ещё не было, а файла нет (папка — лишь хранилище скачанного, невыбранные фильтры игра из неё убирает).
        Название — из шапки файла, которую пишет сама игра (filter_header), а файла нет — с последней копии в архиве
        версий ('' — не известно): игроку называть фильтры не нужно, а прежние забеги и план называют фильтр словами,
        а не кодом. Сначала фильтры в игре по названию, потом без названия, потом прочие."""
        stamp = self._filters_stamp()
        if self._fnames[0] is not False and stamp == self._fnames[0]:
            return self._fnames[1]
        files, listed = stamp
        copies = {}
        try:
            for path in sorted(self.archive_dir.glob('*_*_*.filter')):    # имя копии: <id>_<время>_<хеш>.filter
                head = filter_header(path)
                if head.get('name'):
                    copies[path.name.rsplit('_', 2)[0]] = head['name']    # последняя по времени копия — последней
        except (OSError, AttributeError):
            pass
        names = {}
        for fid, _ in files or ():
            names[fid] = {'name': filter_header(self.filters_dir / fid).get('name') or copies.get(fid, ''), 'inGame': True}
        for fid in listed or ():
            names.setdefault(fid, {'name': copies.get(fid, ''), 'inGame': True})
        for fid, name in copies.items():
            names.setdefault(fid, {'name': name, 'inGame': None if listed is None else False})
        names = dict(sorted(names.items(), key=filter_order))
        self._fnames = (stamp, names)
        return names

    def plan_filters(self, raw):
        """Фильтры плана — фильтры игры (filter_names) и фильтры, названные шагами маршрута. Название фильтра
        в игре — из игры (шапка его файла, копия в архиве версий), а не известно оно — то, что шаг записал из игры
        автора (filterName). Фильтра в игре нет или это не известно (у игрока плана он ещё не подписан, у автора
        удалён из аккаунта) — название, записанное шагом, а нет его — с копии в архиве версий. Фильтр шага, которого
        игра не знает совсем: inGame False, если список фильтров аккаунта из лога известен, иначе None."""
        own = {}
        for s in raw.get('steps') or []:
            fid = s.get('filter') if isinstance(s, dict) else None
            if isinstance(fid, str) and fid and fid != core.NO_FILTER:
                name = s.get('filterName') if isinstance(s.get('filterName'), str) else ''
                if name or fid not in own:
                    own[fid] = name or own.get(fid) or ''
        names = self.filter_names()
        listed = self._fnames[0][1] is not None                 # список фильтров аккаунта из лога известен
        out = {}
        for fid, rec in names.items():
            name = (rec['name'] or own.get(fid) or '') if rec['inGame'] else (own.get(fid) or rec['name'])
            out[fid] = dict(rec, name=name)
        for fid, name in own.items():
            if fid not in out:
                out[fid] = {'name': name, 'inGame': False if listed else None}
        return out

    def load_plan(self):
        """Перечитывает план, если изменился его файл или файл любой его части. Битый файл не ломает
        работу: показан прежний план и сказано, что не так. Отметка файлов — какой она была до чтения: файл, который
        сменили, пока план читался, прочтёт следующий проход. С отметкой, взятой после чтения, новый файл считался
        прочитанным, и прежний план стоял до следующей правки или до перезапуска."""
        try:
            stamp = self._plan_stamp()
        except OSError:
            # plans/<id>/plan.json: в полном пути стоит имя пользователя
            return self._plan_away(tr('Файл плана не найден: %s') % i18n.Raw('/'.join(self.plan_path.parts[-3:])))
        if stamp == self._plan_mtime:
            return False
        busy = self._plan_print()[1]
        if busy is not None:
            said = tr('План не прочитан, показан прежний: %s') % faults.why(busy, None)
            if said != self.plan_error:
                faults.why(busy, 'plan %s' % self.plan_path)        # в журнал — один раз, а не каждые полсекунды
            return self._plan_away(said)
        gone = False            # какой-то части нет ещё до чтения: появится — сменится и отметка
        try:
            raw = planfiles.read(self.plan_path, tr('плана'), self.plan_path.name)
            notes = []
            # узлы исключений рук (hand_nodes) — в каталог: по ним места игры видят, когда вторая рука по плану свободна
            # (places.free_hand), так же, как проверка билда
            if self.base_catalog:
                self.base_catalog['_handNodes'] = self.hand_nodes()
            if planfiles.is_manifest(raw):
                # план из частей: plan.json — оглавление, сами маршрут и билд лежат в своих файлах
                self._plan_parts = list(planfiles.part_paths(self.plan_path, raw).values())
                stamp = stamp[:1] + self._parts_stamp()     # оглавление могло назвать другие части
                gone = None in stamp[1:-2]
                parts = planfiles.read_parts(self.plan_path, raw)
                # справочник игры: на его записи (боссы, задания, награды) ссылаются цели маршрута
                self.marks, self.marks_game, notes = landmarks.load(self.marks_path, there=stamp[-2] is not None)
                version = (self.base_catalog or {}).get('version')
                if self.marks and self.marks_game and version and self.marks_game != version:
                    notes.append(tr('Справочник игры составлен для версии %s, а данные игры — версии %s: сверьте его')
                                 % (self.marks_game, version))
                if raw.get('profile'):
                    # личного у плана больше нет: фильтр по шагам — поле шага маршрута
                    notes.append(tr('Личное больше не читается: фильтр — поле шага маршрута. Уберите из %s строку «profile»')
                                 % self.plan_path.name)
                steps = (parts.get('route') or {}).get('steps')
                # классы предметов прежней версии игры (Shield 0.5.5 — три класса щитов 1.0) — классами этой версии;
                # раньше перевода слотов в места игры: места читают классы периодов уже новыми
                build = oldclasses.upgrade(self.base_catalog, parts.get('build'), steps)
                build = places.upgrade(self.base_catalog, build, steps)
                build = places.with_amulet(build)
                # камни поддержки прежнего файла (по срокам) — в порядке, в каком их показывали, без сроков (ladders.upgrade)
                build = ladders.upgrade(build, steps)
                # умение уникального предмета, записанное прежней программой несколькими целями, — одной (granted.upgrade)
                build = granted.upgrade(self.base_catalog, build, parts.get('route'))
                raw, more = planfiles.compose(raw, parts.get('route'), build, self.marks)
                notes += more
            else:
                self._plan_parts = []
            # фильтры с названиями — из самой игры (шапка файла фильтра): план говорит, какой фильтр с какого шага
            if isinstance(raw, dict):
                raw = dict(raw, filters=self.plan_filters(raw))
            # свойство игры из нескольких строк (жезл, посох, фокус) план называет одним id — любой id его строк значит его
            # целиком (gamedata.same_stats)
            raw = gamedata.same_stats(self.base_catalog, raw)
            # названия камней и вещей, которых прежняя программа не знала по-русски («Crater (Crater)»), — нынешние
            raw = gamedata.titles_now(self.base_catalog, raw)
            # узлы деревьев, которых в этой версии игры больше нет, — узлами, что их заменили
            raw = oldnodes.upgrade(self.base_catalog, raw, self.tree_geo)
            # узлы, которых герой не возьмёт (в игре их нет, или они другого восхождения), — дальше план идёт без них
            raw = oldnodes.real(raw, self.tree_geo)
            # свои статы билда и свойства игры, на которые план ссылается, встают в таблицу статов каталога — до проверки
            # плана: этапы и цели на них ссылаются
            # отклонение урона входит в выживаемость героя — его считают на любой вещи, назвал его план или нет
            cat, more = gamedata.with_stats(self.base_catalog, raw.get('statDefs') if isinstance(raw, dict) else None,
                                            gamedata.stat_refs(raw) + [toughness.DEFLECT])
            # умения, которые дают предметы плана и узлы восхождения: появляются сами, шаги «Надеть» и «Снять» у них —
            # от источника (granted.py); раньше справки игры — она узнаёт их по названию, как остальные умения
            raw = granted.add(self.base_catalog, raw, self.tree_geo('ascendancy'))
            # справка игры о названных в плане вещах (уровень камня умения, уровень зоны базы, какая база даёт
            # умение) — из данных игры: автор её не пишет
            raw = gamedata.with_facts(self.base_catalog, raw, set(self.icon_names()))
            # то же о дереве восхождения героя: какой узел какое умение даёт (умение узла ведётся само)
            raw = ascendancy.mark(raw, self.tree_geo('ascendancy'), self.base_catalog)
            plan, problems = core.norm_plan(raw, cat)
            # Этапы прежнего вида (наследование, список статов без групп) — в новый, с чистого листа: так их видят
            # сравнение, «Игра» и редактор. Свой план программа переводит и в файле — один раз, с резервной копией.
            self.plan, self._stages_up = self.upgraded(plan, cat)
            self.catalog = cat
            self.plan_problems = notes + more + problems
            self.plan_error = None
            self.book.read = True
            self.book.unsure = bool(self._data_short())
            # Реплики, которых ждёт план: новая фраза ловится в строках лога с этого момента,
            # а в уже прочитанных — после перезапуска программы (лог читается заново). Лог разбирается
            # по плану героя: план, открытый только в редакторе, реплик не задаёт.
            if self.book is self.active:
                self.parser.watch = core.heard_ids(self.plan)
            # Реплика плана — код строки таблицы игры: код, которого в данных игры нет (опечатка, старый план с
            # фразой вместо кода, строку убрали патчем), не услышится никогда — об этом говорит проверка плана.
            say = self.log_text.say or (gamedata.log_pack(self.base_catalog, 'en') or {}).get('say') or {}
            lost = [x for x in core.heard_ids(self.plan) if say and x not in say]
            if lost:
                self.plan_problems.append(tr('Реплик с такими кодами нет в данных игры: %s') % ', '.join(lost))
            # Награда плана — коды свойств игры (их же находит строка награды лога на любом языке клиента):
            # кода нет в описаниях свойств игры — награда не узнается никогда.
            stats = self.log_text.stat or (gamedata.log_pack(self.base_catalog, 'en') or {}).get('stat') or {}
            odd = sorted({k for g in self.plan.get('goals') or [] for k in core.reward_of(g)
                          if stats and k != logtext.POINTS and k not in stats})
            if odd:
                self.plan_problems.append(tr('Наград с такими кодами нет в данных игры: %s') % ', '.join(odd))
        except Exception as e:   # noqa: BLE001 — план не того вида, что ждёт программа: страница живёт, о плане сказано
            # файл не открылся, хотя только что был на месте: его заняли или убрали, пока план читался
            away = not gone and (isinstance(e, OSError) or isinstance(e.__context__, OSError))
            said = tr('План не прочитан, показан прежний: %s') % faults.why(e, None)
            if not away or said != self.plan_error:
                faults.why(e, 'plan %s' % self.plan_path)
            if away:
                return self._plan_away(said)
            self.plan_error = said
        if self.plan_error is None and self._stages_up is not None and not self._unread() and not datafile.busy():
            # пока какие-то данные заняты другой программой, перевод неполон: в файл игрока он не идёт
            self.write_upgraded()       # записанное здесь следующий проход прочтёт ещё раз: переводить будет уже нечего
        self._plan_mtime = stamp
        return True

    def _plan_away(self, said):
        """Файлов плана не прочесть: их нет, или их держит другая программа. Вернутся — план прочтётся, даже если вернулись
        прежними. said — что сказать; True — страница этого ещё не знает."""
        fresh, self.plan_error, self._plan_mtime = said != self.plan_error, said, None
        return fresh

    # --- библиотека планов --------------------------------------------------

    def library(self):
        """Планы библиотеки: [{id, title, cls, uid, received?, from?}] (planlib.summary) по id; без библиотеки — []. Строка читается заново, когда
        меняются файлы плана. Файл занят другой программой — план остаётся в списке прежней строкой, а прочтётся, как только его отпустят."""
        if not self.plans_dir:
            return []
        lib = {}
        for rec in planlib.scan(self.plans_dir, busy=True):
            pid, known = rec['id'], self._lib.get(rec['id'])
            # с самим оглавлением: оно прочитано раньше отметки, и время в ней может быть уже не его
            stamp = None if rec['manifest'] is None else (planlib.stamp(rec), rec['manifest'])
            if known and stamp is not None and stamp == known[0]:
                lib[pid] = known
                continue
            try:
                if stamp is None:
                    raise rec['error']
                lib[pid] = (stamp, planlib.summary(rec))
                self._lib_back = self._lib_back or bool(known and known[0] is None)
            except OSError as e:
                if not known or known[0] is not None:
                    faults.why(e, 'plan %s: its files are busy' % pid)      # в журнал — один раз
                lib[pid] = (None, known[1] if known else {'id': pid, 'title': pid, 'cls': None, 'uid': None})
        self._lib = lib
        return [row for _, row in lib.values()]

    def default_plan(self):
        """План, по которому идёт герой, о котором слова нет и чей предшественник неизвестен: первый в библиотеке."""
        lib = self.library()
        return lib[0]['id'] if lib else self.active.id

    def book_for(self, pid):
        """Книга плана pid (прочитанная, с отметкой времени файлов); None — такого плана в библиотеке нет.
        Без библиотеки — книга единственного плана."""
        if not self.plans_dir:
            return self.active
        path = planlib.manifest_path(self.plans_dir, pid)
        if path is None or not path.is_file():
            return None
        book = self.books.get(pid)
        if book is None:
            book = self.books[pid] = Book(path, pid)
            book.catalog = self.base_catalog
        return self._fresh(book)

    def _fresh(self, book):
        """Книга плана, перечитанная, если изменились его файлы. План героя запрос страницы может прочесть раньше цикла
        (tick): цикл новости уже не увидит, поэтому «Игре» о ней говорится здесь."""
        saved, self.book = self.book, book
        try:
            if self.load_plan() and book is self.active:
                self._bump()
        finally:
            self.book = saved
        return book

    @contextlib.contextmanager
    def editing(self, pid):
        """Запрос редактора о плане pid: пока он идёт, программа смотрит на книгу этого плана — всё, что
        редактор спрашивает и записывает, относится к нему, а не к плану героя. pid пустой — план героя.
        Нет такого плана — KeyError. Изменившиеся файлы плана сначала перечитываются: иначе страница получила бы
        отпечаток новых файлов рядом с прежним планом, и её запись затёрла бы чужую правку."""
        book = self.book_for(pid) if pid and self.plans_dir else self._fresh(self.active)
        if book is None:
            raise KeyError(pid)
        saved, self.book = self.book, book
        try:
            yield book
        finally:
            self.book = saved

    def use_plan(self, pid):
        """Герой текущего забега идёт по плану pid: его книга становится действующей — по ней разбирается лог
        и собирается страница «Игра». Плана нет — первый в библиотеке. True — план сменился."""
        if not self.plans_dir:
            return False
        book = self.book_for(pid) or self.book_for(self.default_plan())
        if book is None or book is self.active:
            return False
        self.active = self.book = book
        book.deaf = book.deaf or not book.read
        self.parser.watch = core.heard_ids(self.plan)
        return True

    def hear_again(self):
        """Лог героя прочитан, пока файлы его плана держала другая программа, а теперь план прочитан: лог читается заново, как при запуске, — реплики,
        которых план ждёт, находятся, а в файл забега встаёт он сам, а не пустой. Файлы ещё заняты — попробует следующий проход. True — лог перечитан."""
        if not any(b.deaf and (b.read or self._fresh(b).read) for b in {self.active, *self.books.values()}):
            return False
        self.replay()
        return True

    def plan_of(self, rid, ids=None):
        """id плана, по которому идёт герой забега rid: что сказал игрок или что получил новый герой. О забеге
        слова нет или его плана в библиотеке больше нет — первый план библиотеки. ids — id планов библиотеки,
        если уже собраны (для списка героев: библиотека читается один раз). Забега нет (rid пустой: лог ещё
        не начинал забег) — план, который игрок выбрал для первого героя (запись с пустым run)."""
        if ids is None:
            ids = [p['id'] for p in self.library()]
        rec = self.run_plans.get(rid if rid in self.runs else '')
        if rec and rec['plan'] in ids:
            return rec['plan']
        return ids[0] if ids else self.active.id

    def _run_plans_path(self):
        return self.runs_dir / 'plans.json'

    def _take_run_plans(self, saved):
        """По какому плану идёт каждый герой (runs/plans.json): это факт забегов, а не плана."""
        self.run_plans = {}
        for c in saved:
            if isinstance(c, dict) and isinstance(c.get('run'), str) and isinstance(c.get('plan'), str):
                rec = {'plan': c['plan'], 'at': c['at'] if isinstance(c.get('at'), str) else None}
                if c.get('ask') is True:
                    rec['ask'] = True
                self.run_plans[c['run']] = rec

    def _give_run_plans(self):
        return [dict({'run': rid}, **rec) for rid, rec in sorted(self.run_plans.items())]

    def _late_run_plans(self):
        """plans.json был занят, а теперь прочитан: новым героям — план тех, кем играли до них. По какому плану шёл каждый, известно лишь теперь —
        лог читается заново: реплики в нём ищутся по плану своего героя."""
        due, self._plans_due = self._plans_due, []
        for rid, prev in due:
            self.give_plan(rid, prev)
        self.replay()

    def save_run_plans(self):
        return self._keep(self._run_plans_path(), tr('Не удалось записать план героя: %s'))

    def _keep(self, path, said):
        """Слова игрока — в файл (keepfile). Не записались никуда — строка said в журнал, одна на беду. -> записаны ли."""
        kept = self.kept[path]
        known = kept.failed is not None
        if kept.save():
            return True
        if not known:
            i18n.say(said % kept.failed, flush=True)
        return False

    def load_lost(self):
        """Что пропало с испорченными файлами и ещё не прочитано игроком: список лежит в настройках программы и переживает перезапуск."""
        saved = appsettings.load(self.settings_path).get('lost')
        self.lost = {name: ts for name, ts in (saved if isinstance(saved, dict) else {}).items()
                     if isinstance(ts, (int, float)) and not isinstance(ts, bool)}
        self.note_lost()

    def note_lost(self):
        """Файл со словами игрока оказался испорчен, и копия старше него (или её нет): часть сказанного пропала — в список lost."""
        files = [k for k in [*self.kept.values(), appsettings.kept(self.settings_path)] if k is not None and k.lost is not None]
        if not files:
            return
        for k in files:
            self.lost[k.path.name] = min(k.lost, self.lost.get(k.path.name, k.lost))
            k.lost = None
        try:
            appsettings.update(self.settings_path, lost=self.lost)
        except OSError:
            pass                    # до перезапуска программа помнит и так
        self._bump()

    # Файл со словами игрока -> его имя в строке о пропавшем (kept_rows); прочие — файлы героев
    KEPT_FILES = {'plans.json': 'plans', 'switches.json': 'switches', 'gone.json': 'gone', 'atlas.json': 'atlas', 'settings.json': 'settings'}

    def kept_rows(self):
        """Что не так с файлами, где лежит сказанное игроком, — для страницы «Игра», по строке на файл. Пропало вместе с испорченным файлом —
        {file — что за файл, hero — чей, at — с какого времени сказанного нет (0 — нет ничего), lost — имя файла: такую строку убирает игрок}.
        Не записывается никуда — {say}: уйдёт сама, как только запишется. Тем же видом — о данных игры, которые долго не читаются (data_stuck)."""
        rows, names = [], {r['id']: r['name'] or core.fmt_ts(r['started']) for r in self.run_list()} if self.lost else {}
        for name, since in sorted(self.lost.items()):
            file = self.KEPT_FILES.get(name, 'hero')
            rows.append({'file': file, 'hero': names.get(name.removesuffix('.json'), name) if file == 'hero' else None, 'at': since, 'lost': name})
        why = self._kept_failed()
        if why is not None:
            self._kept_stuck = True         # строка показана: again уберёт её, даже если записалось раньше, чем он смотрел
            rows.append({'say': tr('Новые отметки и надетое не записываются: %s. Закроете программу — они пропадут.') % faults.why(why, None)})
        stuck = self.data_stuck()
        if stuck:
            rows.append({'say': self._unread_text(stuck)})
        return rows

    @staticmethod
    def _unread_text(files):
        """Строка для страниц о данных игры, которые не читаются: files — [(путь, отказ)]."""
        e, names = files[0][1], ', '.join(sorted({os.path.basename(p) for p, _ in files})[:3])
        return tr('Часть данных игры не прочитана, подсказки неполные: %s. Прочтётся сама, когда файл освободится.') % faults.why(
            OSError(e.errno, e.strerror, names), None)

    def _kept_failed(self):
        """Почему сказанное не записалось никуда и живёт только в памяти (keepfile.Kept.failed); записано — None."""
        return next((k.failed for k in self.kept.values() if k.failed is not None), None)

    def close_lost(self, name):
        """Игрок прочёл строку о пропавшем и убрал её."""
        if name not in self.lost:
            return False
        del self.lost[name]
        try:
            appsettings.update(self.settings_path, lost=self.lost)
        except OSError:
            pass                    # до перезапуска программа помнит и так
        self._bump()
        return True

    def open_journal(self):
        """Папка с журналом программы — по нажатию в окне «Настройки». Путь — только свой: от страницы он не приходит."""
        if not self.journal:
            return False
        try:
            self.revealer(self.journal)
            return True
        except OSError as e:
            i18n.say('journal folder not opened: %s' % e, flush=True)
            return False

    def give_plan(self, rid, prev):
        """Новый герой (забег rid) идёт по плану героя, которым играли до него (prev — id того забега). Если планов
        больше одного, страница спросит, так ли это (ask): ответ — выбор плана в шапке. Первый герой (забегов до
        него не было) берёт план, который игрок выбрал заранее, и не спрашивает; не выбирал — спросит."""
        if not self.plans_dir or rid in self.run_plans:
            return
        if self.kept[self._run_plans_path()].blind:
            self._plans_due.append((rid, prev))     # есть ли у героя план, пока не прочесть: чужой ему не даётся
            return
        rec = {'plan': self.plan_of(prev), 'at': planlib.stamp_text()}
        chosen = prev not in self.runs and '' in self.run_plans
        if len(self.library()) > 1 and not chosen:
            rec['ask'] = True
        self.run_plans[rid] = rec
        self.save_run_plans()

    def bind_plan(self, pid):
        """Игрок выбрал план (строка списка планов, «Новый план»): текущий герой идёт по плану pid, и обе страницы —
        «Игра» и «Редактор» — о нём (новый герой — это ответ на вопрос «по какому плану?»). Героя ещё нет (лог
        не начинал забег) — по плану pid пойдёт первый герой. Отметки забега остаются в его файле: цели с теми же
        id (копия плана) остаются отмеченными, остальные вернутся, если герой вернётся к прежнему плану.
        Возвращает (получилось, замечания)."""
        if not self.plans_dir:
            return False, [tr('библиотеки планов нет: программа запущена с одним планом')]
        if not any(p['id'] == pid for p in self.library()):
            return False, [tr('плана «%s» нет') % pid]
        key = self.run.id if self.run.id in self.runs else ''
        before = self.run_plans.get(key)
        self.run_plans[key] = {'plan': pid, 'at': planlib.stamp_text()}
        if not self.save_run_plans():
            if before is None:
                self.run_plans.pop(key, None)
            else:
                self.run_plans[key] = before
            return False, [tr('план героя не записан')]
        self.use_plan(pid)
        if key:
            self.save_run()           # снимок плана в файле забега — уже нового
        self._bump()
        return True, []

    def in_game(self):
        """Герой текущего забега сейчас в игре: лог не сказал, что он вышел (экран персонажей, игра закрыта). Тогда
        смена плана переспрашивает: шаг, цели и фильтр шага станут по другому плану прямо в игре."""
        return self.run.id in self.runs and self.parser.in_game

    def plans_view(self, rows=None):
        """Планы для шапки обеих страниц: {library — есть ли библиотека, list — планы (planlib.summary) с heroes —
        сколько живых героев идёт по плану, current — выбранный план: по нему идёт текущий герой, его играет «Игра»
        и правит «Редактор», ask — новый герой ещё не сказал, по какому плану идёт, inGame — герой сейчас в игре:
        смена плана переспросит}. rows — забеги (run_list), если уже посчитаны."""
        # класс героя плана — словом клиента («Чародейка»): страница на другом языке переводит его, как класс из лога
        words = ((((self.base_catalog or {}).get('lang') or {}).get(i18n.SOURCE) or {}).get('heroClasses') or {})
        if not self.plans_dir:
            hero = (self.active.plan.get('hero') or {}) if isinstance(self.active.plan.get('hero'), dict) else {}
            return {'library': False, 'current': '', 'ask': False, 'inGame': False,
                    'list': [{'id': '', 'title': i18n.Raw(self.active.plan.get('title') or ''), 'cls': hero.get('class'),
                              'clsName': words.get(hero.get('class'), hero.get('class')), 'heroes': 1}]}
        rows = self.run_list() if rows is None else rows
        lib = self.library()
        ids = [p['id'] for p in lib]
        alive = {}
        for r in rows:
            if r['current'] or r['fate'] == 'alive':
                pid = self.plan_of(r['id'], ids)
                alive[pid] = alive.get(pid, 0) + 1
        rec = self.run_plans.get(self.run.id) or {}
        # в каталоге планов версия новее той, что у игрока: newer — её номер (редактор показывает «есть новая версия»)
        newer = {}
        with self.plancat.lock:
            entries = list((self.plancat.data or {}).get('plans') or ())
        for e in entries:
            p = next((x for x in lib if x.get('uid') == e['uid']), None)
            if p is not None and self.plancat_state(e, p)[0] == 'update':
                newer[p['id']] = e['version']
        return {'library': True, 'current': self.active.id, 'ask': bool(rec.get('ask')) and len(lib) > 1,
                'inGame': self.in_game(),
                'template': self.template_path.is_file(),          # есть шаблон кампании — основа «Нового плана»
                'list': [self._plan_row(p, heroes=alive.get(p['id'], 0), clsName=words.get(p['cls'], p['cls']),
                                        **({'newer': newer[p['id']]} if p['id'] in newer else {})) for p in lib]}

    @staticmethod
    def _plan_row(p, **more):
        """Строка плана для страницы: название плана, название того, с чего сделана копия, имя присланного файла и имя
        автора из каталога — слова людей, их не переводят (план «Ведьма · проба» на английской странице не становится
        «Witch · проба»)."""
        row = dict(p, title=i18n.Raw(p['title']), **more)
        if isinstance(p.get('from'), dict):
            row['from'] = dict(p['from'], title=i18n.Raw(p['from'].get('title') or ''))
        if isinstance(p.get('received'), dict):
            row['received'] = dict(p['received'], file=i18n.Raw(p['received'].get('file') or ''))
        if isinstance(p.get('catalog'), dict):
            row['catalog'] = dict(p['catalog'], author=dict(p['catalog']['author'], name=i18n.Raw(p['catalog']['author']['name'])))
        return row

    def copy_plan(self, src, title=None):
        """Копия плана src (новый план на базе готового): (id копии или None, замечания)."""
        if not self.plans_dir:
            return None, [tr('библиотеки планов нет: программа запущена с одним планом')]
        try:
            pid = planlib.copy(self.plans_dir, src, title)
        except (OSError, ValueError) as e:
            return None, [tr('копия не сделана: %s') % faults.why(e, 'plan %s: not copied' % src)]
        self._bump()
        return pid, []

    def import_plan(self, req):
        """Присланный файл плана — в библиотеку. req: {import — файл плана (planlib.FORMAT), file — его имя,
        replace — id присланного плана, который он обновляет, separate — добавить отдельным планом, даже если
        такой уже есть}. Ответ: {ok, plan, title} или {ok: false, same: план с той же меткой} (страница
        спрашивает, заменить ли его) или {ok: false, problems}."""
        if not self.plans_dir:
            return {'ok': False, 'problems': [tr('библиотеки планов нет: программа запущена с одним планом')]}
        data = req.get('import')
        if not (req.get('file') is None or isinstance(req.get('file'), str)) or not (
                req.get('replace') in (None, '', False) or isinstance(req.get('replace'), str)):
            return {'ok': False, 'problems': [tr('план не добавлен: %s') % tr('это не файл плана')]}
        pid = kept = None
        try:
            planlib.parse_bundle(data)
            if req.get('replace'):
                pid = str(req['replace'])
                if planlib.manifest_path(self.plans_dir, pid) is None:
                    raise ValueError(tr('плана «%s» нет') % '?')
                kept = planlib.files(self.plans_dir, pid)
                planlib.replace(self.plans_dir, pid, data, req.get('file'), backup_dir=self.backup_dir / 'plans' / pid)
                fresh = False
            else:
                uid = None
                same = planlib.same(self.plans_dir, data)
                if same and not req.get('separate'):
                    if same.get('received'):
                        return {'ok': False, 'same': same}
                    uid = planlib.new_uid()      # свой же план вернулся файлом: отдельным планом, со своей меткой
                elif same:
                    uid = planlib.new_uid()
                pid = planlib.add(self.plans_dir, data, req.get('file'), uid=uid)
                fresh = True
        except (OSError, ValueError, TypeError) as e:
            back = self._plan_back(pid, kept)       # сначала прежний план на место, потом слова
            return {'ok': False, 'problems': [tr('план не добавлен: %s') % faults.why(e, 'plan not added')] + back}
        book = self.book_for(pid)
        if book is None or book.error:
            why = book.error if book is not None else tr('план не читается')
            if fresh:
                shutil.rmtree(self.plans_dir / pid, ignore_errors=True)
                self.books.pop(pid, None)
            return {'ok': False, 'problems': [tr('план не добавлен: %s') % why] + self._plan_back(pid, kept)}
        if book is self.active:
            self.load_plan()
        self._bump()
        return {'ok': True, 'plan': pid, 'title': book.plan.get('title') or pid}

    def _plan_back(self, pid, kept):
        """Новая версия плана pid не встала или не читается — прежняя на место, байт в байт (kept — planlib.files до установки;
        None — плана до неё не было). -> замечания: пусто — прежняя на месте; диск её не пустил — почему и где её копия (их
        делает planlib.replace)."""
        if kept is None:
            return []
        try:
            planlib.put_back(kept)
        except OSError as e:
            i18n.say('plan %s: the previous version was not put back (%r)' % (pid, e), flush=True)
            return [tr('прежнюю версию плана вернуть не удалось: {0}. Её копия — в папке backup/plans/{1}').format(faults.why(e, None), pid)]
        finally:
            self.book_for(pid)
        return []

    def remove_plan(self, pid):
        """Убирает план из библиотеки (папка — в backup/removed). Нельзя убрать последний план и план, по которому
        идёт живой герой. Возвращает (получилось, замечания)."""
        if not self.plans_dir:
            return False, [tr('библиотеки планов нет: программа запущена с одним планом')]
        lib = self.library()
        if not any(p['id'] == pid for p in lib):
            return False, [tr('плана «%s» нет') % pid]
        if len(lib) < 2:
            return False, [tr('это единственный план: убрать его нельзя')]
        users = [r.get('name') or core.fmt_ts(r['started']) for r in self.run_list()
                 if (r['current'] or r['fate'] == 'alive') and self.plan_of(r['id']) == pid]
        if users:
            return False, [tr('по этому плану идёт герой: %s — сначала дайте ему другой план или скажите «Нет героя»')
                           % i18n.Raw(', '.join(users))]
        try:
            planlib.remove(self.plans_dir, pid, self.backup_dir / 'removed')
        except (OSError, ValueError) as e:
            return False, [tr('план не убран: %s') % faults.why(e, 'plan %s: not removed' % pid)]
        self.books.pop(pid, None)
        if self.active.id == pid:
            # убран выбранный план (его герой погиб или его нет): выбран план, который теперь числится за героем
            self.use_plan(self.plan_of(self.run.id))
        self._bump()
        return True, []

    def plan_file(self, pid):
        """Файл плана pid для обмена (planlib.bundle) и имя файла; без библиотеки — единственный план."""
        if not self.plans_dir:
            raise ValueError(tr('библиотеки планов нет: программа запущена с одним планом'))
        data = planlib.bundle(self.plans_dir, pid)
        return data, '%s.plan.json' % pid

    def save_plan_file(self, pid):
        """Файл плана pid — в папку export рядом с библиотекой: для браузера, который файлы не скачивает (встроенный
        браузер приложения Claude). Ответ: {ok, path} или {ok: false, problems}."""
        try:
            data, name = self.plan_file(pid)
            folder = self.plans_dir.parent / 'export'
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / name
            tmp = path.with_name(name + '.tmp')
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
            os.replace(tmp, path)
        except (OSError, ValueError) as e:
            return {'ok': False, 'problems': [tr('файл плана не записан: %s') % faults.why(e, 'plan %s: its file not written' % pid)]}
        return {'ok': True, 'path': i18n.Raw(str(path))}

    # --- каталог одобренных планов (plancat.py) --------------------------------

    def _bundle_sha(self, pid):
        """SHA-256 файла плана pid для обмена (planlib.bundle_sha) — пересчитывается, когда меняются его файлы. None — не прочесть: спросить снова."""
        self.library()
        mark = self._lib.get(pid, (None, None))[0]
        if mark is None or self._shas.get(pid, (None, None))[0] != mark:
            sha = planlib.bundle_sha(self.plans_dir, pid)
            if mark is None or sha is None:
                return sha
            self._shas[pid] = (mark, sha)
        return self._shas[pid][1]

    def plancat_state(self, e, p):
        """Что запись каталога e значит для плана библиотеки p с той же меткой (None — такого плана нет): (state, have).
        state: new — плана у игрока нет («Поставить»); update — в каталоге версия новее («Обновить»); have — поставлен,
        та же версия; older — в каталоге версия старее поставленной (не ставится); own — у игрока СВОЙ план с этой
        меткой (его правит он сам — каталог его не меняет). have — версия у игрока (None — не известна). Полученный
        план без записи каталога (пришёл файлом или с программой) — та же версия, если его файл плана байт в байт как
        файл каталога."""
        if p is None:
            return 'new', None
        if not p.get('received'):
            return 'own', None
        have = (p.get('catalog') or {}).get('version')
        if have is None:
            return ('have', e['version']) if self._bundle_sha(p['id']) == e['sha256'] else ('update', None)
        return ('update' if e['version'] > have else 'have' if e['version'] == have else 'older'), have

    @staticmethod
    def plancat_record(e):
        """Запись каталога для оглавления плана (planlib catalog): версия и автор — из подписанного каталога."""
        rec = {'version': e['version'], 'author': dict(e['author']), 'at': planlib.stamp_text()}
        if e.get('published'):
            rec['published'] = e['published']
        return rec

    def plancat_sync(self):
        """Полученный план, который каталог узнал (та же метка, файл плана байт в байт как файл каталога), запоминает
        версию и автора из каталога (оглавление, planlib.set_catalog): автор виден в списке планов и без сети. Свои
        планы не трогаются. True — что-то записано."""
        if not self.plans_dir:
            return False
        with self.plancat.lock:
            entries = list((self.plancat.data or {}).get('plans') or ())
        done = False
        for e in entries:
            p = next((x for x in self.library() if x.get('uid') == e['uid']), None)
            if p is None or not p.get('received') or p.get('catalog') or self.plancat_state(e, p)[0] != 'have':
                continue
            try:
                planlib.set_catalog(self.plans_dir, p['id'], self.plancat_record(e))
                done = True
            except (OSError, ValueError) as x:
                i18n.say('plan catalogue: %s not marked: %s' % (p['id'], i18n.logged(x)), flush=True)
        return done

    def net_allowed(self):
        """Может ли программа сама спрашивать свой сайт — настройка «Проверять обновления»: у окна программы — как её
        поставил игрок (update.Updater.on), у сервера из исходников — по файлу настроек (settings.json: updates); нет
        его — да."""
        if self.updater is not None:
            return bool(self.updater.on)
        return appsettings.load(self.settings_path).get(update.SETTING) is not False

    def plancat_refresh(self, ask=False):
        """«Каталог» редактора. Открыли список планов — каталог спрашивается, только если программе можно спрашивать
        сайт самой (net_allowed), и не чаще plancat.FRESH; ask — игрок нажал «Спросить каталог»: спрашивается сразу и
        при выключенной настройке. True — запрос был (или прошлый был только что)."""
        if not ask and not self.net_allowed():
            return False
        self.plancat_check(5 if ask else plancat.FRESH)
        return True

    def plancat_check(self, fresh=None):
        """Спросить каталог планов (сеть — без замка программы) и запомнить у планов библиотеки, что из него узнано
        (plancat_sync). Зовут проверка обновлений по расписанию (update.Updater.also) и раздел «Каталог» редактора
        (fresh — не чаще). True — сайт ответил."""
        reached = self.plancat.check(fresh)
        with self.cond:
            if self.plancat_sync():
                self._bump()
        return reached

    # что ответил последний запрос каталога — строкой раздела «Каталог»
    PLANCAT_TEXTS = {
        'ok': tr('каталог получен'),
        'none': tr('в каталоге пока нет планов'),
        'net': tr('нет связи с сайтом программы'),
        'http': tr('сайт программы ответил ошибкой %s'),
        'tls': tr('защищённое соединение с сайтом программы не установлено'),
        'sig': tr('подпись не сошлась — файл не принят'),
        'format': tr('каталог не того вида — не принят'),
        'nokey': tr('в этой сборке нет ключа подписи — проверять нечем'),
        'error': tr('ошибка программы — подробности в журнале программы'),
    }
    # почему план из каталога не ставится
    PLANCAT_NO = {
        'have': tr('этот план уже поставлен — та же версия'),
        'older': tr('в каталоге версия старее поставленной — не ставится'),
        'own': tr('в библиотеке ваш план с этой меткой — каталог его не меняет'),
    }

    def plancat_view(self, lang):
        """Раздел «Каталог» редактора на языке lang: {can — в сборке есть ключ подписи (без него каталог не
        спрашивается), auto — программа спрашивает каталог сама (настройка «Проверять обновления» не выключена; иначе —
        только кнопкой «Спросить каталог»), library, busy — запрос идёт, game — версия игры программы, got — когда принят каталог, last —
        что ответил последний запрос {at, code, text}, list — планы каталога}. Строка плана: uid, version, title,
        author {name, url?}, cls / asc (названия из данных игры на языке страницы), game, other — для другой версии
        игры, published, summary, changed, state (plancat_state), have, plan — id в библиотеке, job — качается. Порядок:
        что обновить, что поставить, что уже стоит; внутри — новые раньше. Слова каталога не переводятся."""
        cat = self.plancat
        with cat.lock:
            data, got, busy = cat.data, cat.got, cat.busy
            last = dict(cat.last) if cat.last else None
        made = appversion.stem((self.base_catalog or {}).get('version'))
        names = ((((self.base_catalog or {}).get('lang') or {}).get(lang) or {}).get('heroClasses') or {})
        raw = lambda t: i18n.Raw(t or '')       # noqa: E731 — слова автора каталога: не переводятся
        lib = self.library()
        rows = []
        for e in (data or {}).get('plans') or ():
            p = next((x for x in lib if x.get('uid') == e['uid']), None)
            state, have = self.plancat_state(e, p) if self.plans_dir else ('new', None)
            author = {'name': raw(e['author']['name'])}
            if e['author'].get('url'):
                author['url'] = e['author']['url']
            rows.append({'uid': e['uid'], 'version': e['version'], 'title': raw(plancat.in_lang(e['title'], lang)),
                         'author': author, 'cls': raw(names.get(e['cls'], e['cls'])), 'asc': raw(names.get(e['asc'], e['asc'])),
                         'game': e['game'], 'other': bool(e['game'] and made and e['game'] != made),
                         'published': e['published'], 'summary': raw(plancat.in_lang(e['summary'], lang)),
                         'changed': raw(plancat.in_lang(e['changed'], lang)), 'state': state, 'have': have,
                         'plan': p['id'] if p else None, 'job': e['uid'] in self._plancat_jobs})
        rank = {'update': 0, 'new': 1}
        rows.sort(key=lambda r: (rank.get(r['state'], 2), -int((r['published'] or '0').replace('-', '')), str(r['title']).lower()))
        if last is not None:
            code = 'none' if last['code'] == 'http' and str(last['detail']) == '404' else last['code']
            text = self.PLANCAT_TEXTS.get(code, self.PLANCAT_TEXTS['error'])
            last = {'at': last['at'], 'code': code, 'text': text % last['detail'] if code == 'http' else text}
        return {'can': cat.point is not None, 'auto': self.net_allowed(), 'library': bool(self.plans_dir), 'busy': busy,
                'game': made or '', 'got': got, 'last': last, 'list': rows}

    def plancat_get(self, uid):
        """«Поставить» / «Обновить»: файл плана из каталога (скачан и сверен с подписанным каталогом — plancat.load) —
        в библиотеку обычным приёмом плана: новый план (planlib.add) или новая версия плана, который у игрока уже есть
        (planlib.replace: папка, id и метка остаются — герой идёт дальше по новой версии, его отметки — в его файле).
        Запоминаются версия и автор из каталога. Сеть — без замка программы. Ответ: {ok, plan, title, version, fresh}
        или {ok: false, problems}."""
        no = lambda text: {'ok': False, 'problems': [text]}        # noqa: E731
        if not self.plans_dir:
            return no(tr('библиотеки планов нет: программа запущена с одним планом'))
        with self.cond:
            e = self.plancat.entry(uid) if isinstance(uid, str) else None
            if e is None:
                return no(tr('этого плана нет в каталоге'))
            state = self.plancat_state(e, next((x for x in self.library() if x.get('uid') == uid), None))[0]
            if state not in ('new', 'update'):
                return no(self.PLANCAT_NO[state])
            if uid in self._plancat_jobs:
                return no(tr('этот план уже качается'))
            self._plancat_jobs[uid] = 'load'
        try:
            try:
                data = self.plancat.load(e)
            except plancat.Refused as x:
                i18n.say('plan catalogue: %s refused (%s %s)' % (uid, x.code, x.detail), flush=True)
                return no(tr('файл плана не сошёлся с каталогом — план не поставлен'))
            except update.NetError as x:
                i18n.say('plan catalogue: %s not loaded (%s %s)' % (uid, x.code, x.detail), flush=True)
                return no(tr('файл плана не скачан: %s') % (self.PLANCAT_TEXTS['http'] % x.detail if x.code == 'http'
                                                             else self.PLANCAT_TEXTS['tls'] if x.code == 'tls'
                                                             else self.PLANCAT_TEXTS['net']))
            with self.cond:
                p = next((x for x in self.library() if x.get('uid') == uid), None)
                state = self.plancat_state(e, p)[0]         # пока файл качался, библиотека могла измениться
                if state not in ('new', 'update'):
                    return no(self.PLANCAT_NO[state])
                record, pid, old = self.plancat_record(e), None, None
                try:
                    if p is None:
                        planlib.same(self.plans_dir, data)      # чьё-то оглавление занято: может быть, это тот же план — второй раз не ставится
                        pid = planlib.add(self.plans_dir, data, '', uid=uid, extra={'catalog': record})
                    else:
                        pid = p['id']
                        old = planlib.files(self.plans_dir, pid)
                        planlib.replace(self.plans_dir, pid, data, '', backup_dir=self.backup_dir / 'plans' / pid,
                                        extra={'catalog': record})
                except (OSError, ValueError, TypeError) as x:
                    back = self._plan_back(pid, old)
                    return {'ok': False, 'problems': [tr('план не поставлен: %s') % faults.why(x, 'plan %s: not set' % uid)] + back}
                book = self.book_for(pid)
                if book is None or book.error:
                    why = book.error if book is not None else tr('план не читается')
                    if old is None:
                        shutil.rmtree(self.plans_dir / pid, ignore_errors=True)
                        self.books.pop(pid, None)
                    # новая версия не читается — прежняя на место, как была (и та же запись каталога)
                    return {'ok': False, 'problems': [tr('план не поставлен: %s') % why] + self._plan_back(pid, old)}
                if book is self.active:
                    self.load_plan()
                    if self.run.id in self.runs:
                        self.save_run()           # снимок плана в файле героя — уже новой версии
                self._bump()
                return {'ok': True, 'plan': pid, 'title': i18n.Raw(book.plan.get('title') or pid), 'version': e['version'],
                        'fresh': old is None}
        finally:
            with self.cond:
                self._plancat_jobs.pop(uid, None)

    def open_author(self, uid):
        """Страница автора плана из каталога — в браузере системы (окно «Каталог» во встроенном браузере приложения
        Claude). Адрес — только из подписанного каталога и только http(s); адрес от страницы не принимается."""
        e = self.plancat.entry(uid) if isinstance(uid, str) else None
        url = plancat.web_url((e or {}).get('author', {}).get('url'))
        if not url:
            return False
        try:
            return bool(self.opener(url))
        except Exception as x:   # noqa: BLE001 — браузер системы не открылся: странице говорим «не удалось»
            i18n.say('author page not opened: %s' % x, flush=True)
            return False

    # --- правка дерева ----------------------------------------------------

    def tree_geo(self, kind='tree'):
        """Данные дерева (kind: 'tree' — героя, 'atlas' — атласа) для проверки правок: виды узлов, соседи.
        Перечитываются, если файл изменился."""
        path = {'atlas': self.atlas_path, 'ascendancy': self.ascendancy_path}.get(kind, self.tree_path)
        try:
            mtime = path.stat().st_mtime
            if self._geo.get(kind, (None, None))[0] != mtime:
                geo = treeplan.load_geo(path)
                if kind == 'atlas':
                    geo['opts'] = self.atlas_options()
                self._geo[kind] = (mtime, geo)
        except (OSError, ValueError, KeyError, IndexError):
            if not datafile.waits(path):        # держит другая программа — работает прочитанное раньше
                self._geo.pop(kind, None)
        return self._geo.get(kind, (None, None))[1]

    def loose(self):
        """Откуда у героя узлы дерева без пути от старта (jewels.loose): самоцветы и узел Восхождения — с размерами игры."""
        return jewels.loose(self.base_catalog, self.tree_lines(), self.tree_geo('ascendancy'))

    def asc_free(self):
        """Узлы восхождения, которые очка не стоят (данные дерева): разбор лога не принимает их за новое восхождение."""
        return (self.tree_geo('ascendancy') or {}).get('free') or ()

    def atlas_options(self):
        """Сколько вариантов у каждого узла атласа с выбором: {id узла: число} — из текстов узлов
        (atlasstats.json). По ним проверяется номер выбранного варианта; файла нет — проверяется только,
        что это номер."""
        data = datafile.read(self.atlasstats_path)[0]
        return {nid: len(v['opts']) for nid, v in (data or {}).items() if isinstance(v, dict) and v.get('opts')}

    def tree_lines(self, plan=None):
        """Что даёт каждый узел дерева героя (treestats.json, строки из данных GGG): по ним видно, какой
        стат обнуляет дерево этапа («Maximum Life is 1»). Перечитывается, если файл изменился. Узлы, которые у
        класса героя плана (plan, по умолчанию — текущего) в игре другие, дают то, что их замены (hero_face)."""
        try:
            mtime = self.treestats_path.stat().st_mtime
            if self._tree_lines[0] != mtime:
                self._tree_lines = (mtime, datafile.plain(datafile.raw(self.treestats_path)))
        except (OSError, ValueError):
            if not datafile.waits(self.treestats_path):
                self._tree_lines = (None, {})
        return self._face('lines', self._tree_lines, plan)

    def tree_values(self, plan=None):
        """Что даёт каждый узел дерева и Восхождения числами игры (treevalues.json, treegeo.py): {id: [[код
        свойства, значение]]} — по ним модель героя складывает дерево со снаряжением. Перечитывается, если файл
        изменился; нет файла — {}. Узлы, которые у класса героя плана другие, — числами своих замен (как tree_lines)."""
        path = self.treestats_path.with_name('treevalues.json')
        try:
            mtime = path.stat().st_mtime
            if self._tree_values[0] != mtime:
                self._tree_values = (mtime, datafile.plain(datafile.raw(path)))
        except (OSError, ValueError):
            if not datafile.waits(path):
                self._tree_values = (None, {})
        return self._face('values', self._tree_values, plan)

    def node_values(self, nodes, also=()):
        """Числа взятых узлов nodes такими, какими их получает герой (heromodel.hero_values: «50% increased effect of Small
        Passive Skills», «+200 to Armour for each Connected Notable …», «25% reduced Effect of Small Passive Skills in Radius»
        вставленного самоцвета): {id: [[код свойства, значение]]}; also — и узлов, которые план возьмёт следующими."""
        tree, asc = self.tree_geo('tree'), self.tree_geo('ascendancy')
        if self._sorts[0] is not tree or self._sorts[1] is not asc:
            near = dict((asc or {}).get('near') or {}, **((tree or {}).get('near') or {}))
            self._sorts = (tree, asc, treeplan.sorts(tree, asc), near)
        values, new = self.tree_values(), self.replaced_nodes()
        return heromodel.hero_values(self.catalog, dict(values, **new) if new else values, nodes, *self._sorts[2:], also=also,
                                     effects=self.jewel_effects())

    def hero_lines(self):
        """Строки узлов (tree_lines) такими, какие они у героя: у узла, который заменил вневременной самоцвет, прежних строк нет."""
        lines, new = self.tree_lines(), self.replaced_nodes()
        if not new:
            return lines
        if self._own_lines[0] is not lines or self._own_lines[1] is not new:
            self._own_lines = (lines, new, dict(lines, **dict.fromkeys(new, [])))
        return self._own_lines[2]

    def near_sockets(self):
        """Взятые узлы дерева вокруг каждого взятого гнезда (jewelradius.around): заново — только когда дерево героя другое (в
        логе прибавилось событие или забег другой)."""
        tree, events = self.tree_geo('tree'), self.run.events
        was = self._near
        if was[0] is not tree or was[3] is not events or was[4] != len(events):
            main, asc = wearcheck.taken(events)
            given = jewelradius.gifts(self.catalog, self.tree_values(), main + asc)
            same = was[0] is tree and was[1] == main and self._gifts == given
            self._near = (tree, was[1] if same else main, was[2] if same else jewelradius.around(tree, main, given) if tree else {},
                          events, len(events))
            self._gifts = given
        return self._near[2]

    def kinship(self):
        """Сколько надетых предметов несут свойства каждой метки родства (affinity.counts): заново — когда надетое другое."""
        worn = [e['item'] for e in self.run.worn.values() if isinstance(e, dict) and e.get('item')]
        was = self._kinship
        if len(was[0]) != len(worn) or any(a is not b for a, b in zip(was[0], worn)):
            was = self._kinship = (worn, affinity.counts(self.catalog, worn))
        return was[1]

    def seated(self, key, item):
        """Самоцвет item в гнезде места key («jewels/<узел>») — с тем, сколько узлов у него в радиусе (jewelradius.seated) и сколько бонусов его
        родству открыло надетое: каким его видит счёт героя. Одному предмету в одном гнезде — одна и та же копия, пока узлы вокруг те же."""
        socket = jewels.node_of(key)
        shift = self.node_turns().at(socket) if socket is not None else None
        got = jewelradius.seated(self.catalog, item, self.near_sockets().get(socket), shift, self.kinship())
        if got is item:
            return item
        mark = (id(item), id(shift), json.dumps(got['around'], sort_keys=True))
        hit = self._seated.get(mark)
        if hit is None or hit[0] is not item:
            if len(self._seated) > 256:
                self._seated.clear()
            hit = self._seated[mark] = (item, got)
        return hit[1]

    def live_jewels(self, spots):
        """Вставленные самоцветы, что идут в счёт героя (jewels.live), — в своих гнёздах (seated)."""
        got = jewels.live(self.run.worn, self.run.events, spots)
        return {key: dict(e, item=self.seated(key, e['item'])) for key, e in got.items()}

    def jewel_seats(self):
        """Вставленные самоцветы, что идут в счёт героя: [(самоцвет, гнездо)]."""
        if not self.near_sockets():
            return []
        worn = [(key, e.get('item'), e.get('at')) for key, e in self.run.worn.items()
                if jewels.node_of(key) is not None and isinstance(e, dict)]
        events, was = self._near[3:], self._seats
        if was[0] is not events[0] or was[1] != events[1] or len(was[2]) != len(worn) or any(
                a[0] != b[0] or a[1] is not b[1] or a[2] != b[2] for a, b in zip(was[2], worn)):
            live = jewels.live(self.run.worn, events[0], jewels.spots(self.plan, self._near[1]))
            self._seats = events + (worn, [(e['item'], jewels.node_of(key)) for key, e in live.items()])
        return self._seats[3]

    def jewel_effects(self):
        """На сколько процентов вставленные самоцветы меняют узлы героя в своём радиусе: {узел: %} (jewelradius.node_effects)."""
        near = self.near_sockets()
        return jewelradius.node_effects(self.catalog, [(item, near.get(socket)) for item, socket in self.jewel_seats()])

    def node_turns(self):
        """Что станет с узлами дерева, если самоцвет в гнезде сменить (jewelradius.Turns): одно на дерево и вставленные самоцветы."""
        near, seats, values, new = self.near_sockets(), self.jewel_seats(), self.tree_values(), self.replaced_nodes()
        main, asc = wearcheck.taken(self.run.events)
        was = self._turns
        if (was is None or was[0] is not near or was[1] is not values or was[2] is not new or was[3] != main + asc
                or [(id(a), b) for a, b in was[4]] != [(id(a), b) for a, b in seats]):
            self.node_values(())        # сорта узлов и соседи — нынешнего дерева (_sorts)
            tree = functools.partial(heromodel.hero_values, self.catalog, dict(values, **new) if new else values, main + asc, *self._sorts[2:])
            was = self._turns = (near, values, new, main + asc, seats,
                                 jewelradius.Turns(self.catalog, lambda effects: tree(effects=effects), seats, near))
        return was[5]

    def replaced_nodes(self):
        """Узлы дерева, которые у героя заменил вставленный вневременной самоцвет: {узел: числа нового} (jewelradius.replaced)."""
        tree, seats = self.tree_geo('tree'), self.jewel_seats()
        was = self._replaced[1]
        if (self._replaced[0] is not tree or was is None or len(was) != len(seats)
                or any(a[0] is not b[0] or a[1] != b[1] for a, b in zip(was, seats))):
            self._replaced = (tree, seats, jewelradius.replaced(self.catalog, tree, seats))
        return self._replaced[2]

    def hero_traits(self, v):
        """Черты героя для путевых камней и боссов (waystone.hero_traits) — по узлам, что у него действуют: «Иммунитета к хаосу»
        (Chaos Inoculation), который заменил вневременной самоцвет, у героя нет."""
        new = self.replaced_nodes()
        return waystone.hero_traits(self.know, [n for n in (v.get('tree') or {}).get('have') or () if n not in new])

    def hero_counts(self, v, items):
        """Сколько у героя того, от чего игра считает строки узлов, а в статах этого нет (heromodel.context, counts): камней
        поддержки, вставленных в его умения, по цветам — supports.str (красные), supports.dex, supports.int и supports.each
        (столько есть каждого цвета), вставок в надетых предметах items, кроме идолов, — augments. Вставку, которую данные
        игры не узнают, считаем: по ней герой теряет сопротивления («-4% to all Elemental Resistances per non-Idol Augment»)."""
        sups = attrneed.view_sockets(self.catalog, v)
        kinds = {a.get('name'): a.get('type') for a in (self.catalog.get('augments') or {}).values()}
        out = {'supports.' + a: sups.get(a, 0) for a in heromodel.ATTRS}
        out['supports.each'] = min(out.values())
        out['augments'] = sum(1 for it in items for r in itemstats.rune_parts(self.catalog, it) if kinds.get(r['name']) != 'Idol')
        return out

    def hero_face(self, plan=None):
        """Узлы дерева, которые у героя плана (plan, по умолчанию — текущего; его класс и вознесение — hero) в игре
        другие: {id узла дерева: id замены} (treeplan.face). Класс в плане не назван — замен нет."""
        return treeplan.face(self.tree_geo('tree'), ((plan if plan is not None else self.plan) or {}).get('hero'))

    def _face(self, slot, loaded, plan):
        """Данные узлов loaded — (время файла, {id: …}) — для героя плана (treeplan.faced); собранное помнится, пока
        не сменились файл и замены."""
        swap = self.hero_face(plan)
        if not swap:
            return loaded[1]
        key = (loaded[0], tuple(sorted(swap.items())))
        hit = self._faced.get(slot)
        if not hit or hit[0] != key:
            hit = self._faced[slot] = (key, treeplan.faced(loaded[1], swap))
        return hit[1]

    def hero_nodes(self, v, events):
        """Узлы дерева героя, которые действуют: взятые (лог) — дерево и Восхождение — и узлы с надетых предметов
        (зачарование амулета)."""
        main, asc = wearcheck.taken(events)
        return main + asc + [a['node'] for a in (v.get('tree') or {}).get('anoint') or ()
                             if a.get('node') and a['node'] not in main]

    def hand_rules(self, run=None, plan=None):
        """Правила рук героя (hands.Rules): таблица каталога, роли слотов плана и исключения, которые у героя действуют —
        взятые узлы дерева и Восхождения (лог) и надетые предметы (память надетого). run и plan — чей разбор времени
        («Разбор» идёт по плану своей книги); без них — героя, которым играют, по его плану."""
        run = run or self.run
        main, asc = wearcheck.taken(run.events)
        items = [(e or {}).get('item') for e in (run.worn or {}).values()]
        nodes = self.hand_nodes()
        mine = set(main + asc) - set(self.replaced_nodes() if run is self.run else ())
        taken = {eid: next(n for n in ids if n in mine) for eid, ids in nodes.items() if set(ids) & mine}
        rules = hands.Rules(self.catalog, (self.plan if plan is None else plan).get('hands'), taken, self.hand_names(nodes), taken)
        # предмет, который узел носить не даёт (редкость не та), своих правил герою не приносит
        rules.active |= hands.active(self.catalog, items=[it for it in items if it and not rules.refuses(it)])
        return rules

    def hand_nodes(self):
        """Узлы дерева и Восхождения, которые дают исключения рук: {id исключения: [узлы]} (hands.exception_nodes) —
        считаются заново, только когда файл строк узлов сменился."""
        lines = self.tree_lines()
        if self._hand_nodes[0] is not lines:
            self._hand_nodes = (lines, hands.exception_nodes(self.catalog, lines))
        return self._hand_nodes[1]

    def hand_names(self, nodes):
        """Как назвать исключение рук в словах «нужен узел «…»»: {id: «Русское (English)»} — по первому узлу, который его
        даёт (русское — таблицы игры, английское — данные дерева)."""
        return hands.node_words(self.catalog, self.tree_geo('tree'), nodes, self.hero_face())

    def _share_words(self, st):
        """Доли бонусов сравнения (herostats.shares_told) — словами: name — что их меняет (узлы — названиями игры, предметы уже
        словом), of — чьи бонусы (слоты)."""
        sh = st.get('share')
        for x in [sh] + (sh.get('also') or []) if sh else ():
            if x['id'] is not None:
                # правило рук (фокус при посохе): узел, который даёт исключение
                x['name'] = self.hand_names(self.hand_nodes()).get(x['id']) or x['id']
                continue
            nodes = hands.node_words(self.catalog, self.tree_geo('tree'), {n: [n] for n in x.pop('nodes')}, self.hero_face())
            x['name'] = i18n.join(', ', list(dict.fromkeys(nodes.values())) + x.pop('items'))
            x['of'] = i18n.join(', ', x['of'])

    def worn_items(self, v):
        """Что на герое: {слот: предмет} — память надетого (core: wornAt)."""
        return {sid: (self.run.worn.get(spot) or {}).get('item') for sid, spot in (v.get('wornAt') or {}).items()}

    def shut_places(self, v, rules):
        """Места, которые закрыл надетый уникальный предмет или взятый узел (правило closes таблицы рук): {слот: почему —
        словами}. В них не встанет ничего."""
        if not hands.saying(self.catalog, 'closes', rules.active):
            return {}
        kinds = slotwear.kinds(self.plan)
        return dict(rules.closed(kinds), **{
            p: tr('место закрывает «%s»') % hands.item_name(self.catalog, item) for sid, item in self.worn_items(v).items()
            for p in hands.shuts(self.catalog, sid, item, kinds)})

    def _emptied(self, view, sid, item, gone):
        """В место sid встал item, а записи gone («слот/…») уходят: места, где теперь наверняка пусто. Это место, которое item
        закрывает; место, закрытое раньше, если запись в нём оставила прежняя версия; место, откуда item переложили (кинжал или
        скипетр из второй руки в основную). Второй руки, которую освободило двуручное оружие, здесь нет: у героя с двумя
        наборами щит никуда не делся, и о щите хуже него окно сказало бы «НАДЕТЬ»."""
        shut = self.shut_places(view, self.hand_rules())
        left = {x.split('/', 1)[0] for x in gone if x.split('/', 1)[0] in shut or itemcopy.same_item((self.run.worn[x] or {}).get('item'), item)}
        return left.union(hands.shuts(self.catalog, sid, item, slotwear.kinds(self.plan))) - {sid}

    def _bare_places(self, view, places):
        """Места places опустели — их освободило «Надеть» (_emptied) или «Снять»: отметка «надето» у их баз уходит вместе с вещью, как
        у баз повыше (itemcopy.wear_marks). Иначе окно сочтёт место занятым неизвестно чем: «надетое не запомнено», а о втором
        кинжале или о кольце для пустого «Кольца 2» — «НЕ НУЖНО». «Найдено» и отметка, которую игрок поставил уже закрытому
        месту, остаются."""
        for r in itemcopy.slot_rows(view):
            for gid in (r.get('base') or {}).get('chain') or () if r['slot'] in places else ():
                if self._status(gid) == 2:
                    self._put(gid, 0)

    def _bare_cell(self, spot):
        """Из ячейки spot вынимают оберег или монету («Снять»). Их цели закрывает сама запись, отметок «Надеть» им не ставит, но
        цель, которую закрывал этот предмет, игрок мог отметить и рукой: «надето» уходит и тогда, как у мест (_bare_places)."""
        view = core.derive(self.plan, self.run, time.time())
        for part, n in (('charms', flaskplaces.cell_of(spot)), ('coins', coins.cell_of(spot))):
            for gid, cell in ((view.get(part) or {}).get('fit') or {}).items():
                if cell == n and self._status(gid) == 2:
                    self._put(gid, 0)

    def hand_fit(self, v, item, rules):
        """Правило рук для строк копии (itemcopy.compare, fit): слот -> {state, why, line, gone — слот, чей предмет
        уйдёт; у ok — где лежит он сам: его перекладывают оттуда} или None — сказать нечего (или правил рук нет). Тем же ответом — о месте, которое закрыл надетый уникальный предмет
        или взятый узел (no), о предмете, чью редкость узел носить не даёт (no), и о предмете, который сам закроет занятое место
        (swap: «Несущий дождь» при нательном доспехе). Что надето — память надетого (core: wornAt)."""
        if not rules.on or not item:
            return None
        roles, worn = self.plan.get('hands') or {}, self.worn_items(v)
        held = {h: worn.get(roles.get(h)) for h in (hands.MAIN, hands.OFF)}
        slots = {s['id']: s.get('name') or s['id'] for s in self.plan.get('slots') or []}
        names = {h: slots.get(roles.get(h)) for h in (hands.MAIN, hands.OFF)}
        hand_of = {sid: h for h, sid in roles.items()} if roles.get(hands.MAIN) else {}
        shut, kinds, refused = self.shut_places(v, rules), slotwear.kinds(self.plan), rules.refuses(item)
        # Основная рука не записана, а во второй — оружие, которого без основной там не держат (скипетр): в игре так не
        # бывает, значит, в основной что-то есть, а программа его не видела — правило рук о второй руке не судит
        blind = set()
        if held[hands.MAIN] is None and held[hands.OFF] is not None:
            alone, code, _ = rules.pair(None, held[hands.OFF])
            if not alone and code != 'unknown':
                blind.add(roles.get(hands.MAIN))

        def place(slot):
            # закрыто ли место, носят ли предмет такой редкости и какое место закроет он сам
            why = shut.get(slot) or refused
            if why:
                return {'state': 'no', 'why': why, 'line': why}
            gone = next((p for p in hands.shuts(self.catalog, slot, item, kinds) if worn.get(p)), None)
            if gone is None:
                return None
            why = tr('уйдёт: %s') % hands.item_name(self.catalog, worn[gone])
            return {'state': 'swap', 'why': why, 'line': why, 'gone': gone}

        def fit(slot):
            h = hand_of.get(slot)
            if h is None:
                return place(slot)
            if roles.get(hands.OFF if h == hands.MAIN else hands.MAIN) in blind:
                return None
            f = rules.fit(h, item, held)
            if f is None:
                return None
            out = {'state': f['state']}
            w = hands.words(rules, f, item, names)
            if w:
                out.update(why=w['why'], line=w['line'])
            if f.get('gone') is not None:
                out['gone'] = roles.get(f['otherHand'])
            return out if f['state'] != 'ok' else place(slot) or out
        return fit

    def hand_takes(self, v, rules, held=None):
        """Крафт: встанет ли предмет (или класс) в слот и останется ли при нём остальное надетое — (слот, предмет) -> да / нет: в
        руку — при том, что надето в другой (hands.Rules.takes), в прочие — если место не закрыто и сам он занятого не закроет.
        held — что в руках, когда не надетое (handrow: переезд)."""
        roles, worn = self.plan.get('hands') or {}, self.worn_items(v)
        held = held or {h: worn.get(roles.get(h)) for h in (hands.MAIN, hands.OFF)}
        hand_of = {sid: h for h, sid in roles.items()}
        shut, kinds = self.shut_places(v, rules), slotwear.kinds(self.plan)

        def takes(slot, what):
            if slot in shut or rules.refuses(what) or slot in hand_of and not rules.takes(hand_of[slot], hands.cls_of(what), held):
                return False
            return not any(worn.get(p) for p in hands.shuts(self.catalog, slot, what, kinds))
        return takes

    def _hand_slot_words(self, slots, v, at):
        """«Слоты» крафта: в руку, куда с надетым в другой ничего из её периода не встанет, и в место, которое закрыл надетый
        уникальный предмет или взятый узел, крафт не ищет (craftdesk: hands) — строка говорит почему, тем же видом, что «на этом слоте ничего не
        ищем»: «Готово · пока: …»."""
        roles = self.plan.get('hands') or {}
        rules = self.hand_rules()
        if not rules.on:
            return
        hand_of, worn = {sid: h for h, sid in roles.items()} if roles.get(hands.MAIN) else {}, self.worn_items(v)
        held, shut = {h: worn.get(roles.get(h)) for h in (hands.MAIN, hands.OFF)}, self.shut_places(v, rules)
        names = {s['id']: s.get('name') or s['id'] for s in self.plan.get('slots') or []}
        for row in [r for grp in (slots or {}).values() for r in grp or ()]:
            sid = row.get('slot')
            if sid not in hand_of and sid not in shut or row.get('base') or row.get('worn') or row.get('done'):
                continue
            if sid in shut:
                row['done'] = {'answer': craftdesk.WORDS['done'], 'why': tr('пока: %s') % shut[sid]}
                row['none'] = True
                continue
            spec = next((s for s in at.get('slots') or () if s.get('id') == sid), None) or {}
            classes = [c for c, _ in (gamedata.spec_parts(x) for x in spec.get('specs') or [spec.get('gear')] if x) if c]
            fits = [(c, rules.fit(hand_of[sid], c, held)) for c in classes]
            if fits and all(f and f['state'] == 'no' for _, f in fits):
                why = hands.words(rules, fits[0][1], fits[0][0], {h: names.get(s) for h, s in roles.items()})['why']
                row['done'] = {'answer': craftdesk.WORDS['done'], 'why': tr('пока: %s') % why}
                row['none'] = True

    def _hand_after_forget(self, sid):
        """Игрок снял предмет основной руки, а во второй — оружие, которое без основной там не держат (скипетр): игра
        сама перекладывает его в основную (правила рук: game, вики Off-hand 0.3.0) — память делает то же. Ответ — место,
        которое в итоге опустело: вторая рука, если оружие из неё перешло в основную, иначе само sid."""
        roles = self.plan.get('hands') or {}
        if sid != roles.get(hands.MAIN) or not roles.get(hands.OFF):
            return sid
        rules = self.hand_rules()
        if (rules.game.get('main-emptied-with-weapon-off') or {}).get('does') != 'to-main':
            return sid
        off = [spot for spot in self.run.worn if spot.split('/', 1)[0] == roles[hands.OFF]]
        if len(off) != 1:
            return sid
        entry = self.run.worn[off[0]]
        if rules.pair(None, entry.get('item'))[1] != 'to-main':
            return sid
        del self.run.worn[off[0]]
        self.run.worn[herostats.worn_key(sid)] = dict(entry, at=time.time())
        return roles[hands.OFF]

    def hero_context(self, v, events, attrs, attr_parts=None, items=(), attr_free=None):
        """То, что у героя не с надетого, для модели стата (heromodel.context): взятые узлы дерева и Восхождения (и
        узлов с надетых предметов — зачарование амулета), их числа, награды из лога, уровень героя, его атрибуты
        (wearcheck) и из чего они (attr_parts: сумма числом и повышение; attr_free — без надетого), штраф сопротивлений за акты и
        статы, которые взятое дерево обнуляет («Maximum Life is 1») или не берёт с надетого («Cannot gain Spirit from Equipment»),
        те, которые герой тратит своими умениями (heroinput.spent), и доля здоровья, которую они удерживают (heroinput.life_held);
        items — надетые предметы: их вставки (hero_counts)."""
        nodes = self.hero_nodes(v, events)
        values, gems = self.node_values(nodes), self.catalog.get('gems')
        void, no_gear = (herostats.version_voids(rules(self.catalog), {'nodes': [{'id': n} for n in nodes]}, self.hero_lines())
                         for rules in (herostats.void_rules, herostats.no_gear_rules))
        return heromodel.context(self.catalog, values, nodes, [*events, *(v.get('gainedRows') or ())], (v.get('hero') or {}).get('level'),
                                 attrs, herostats.res_penalty(events), voided=void, given=v.get('gainedHand'),
                                 attr_parts=attr_parts, attr_free=attr_free, not_from_gear=no_gear,
                                 spent=heroinput.spent(self.catalog, gems, v, self.plan, nodes),
                                 counts=self.hero_counts(v, items),
                                 companion=heroinput.companion(self.catalog, gems, v, self.plan, nodes),
                                 stages=heroinput.stages(self.catalog, gems, v, self.plan, nodes),
                                 held=heroinput.life_held(self.catalog, gems, v, self.plan, nodes, values))

    def gem_levels(self):
        """Уровни камней умений, которые программа знает по забегу: {id умения: уровень} — самая высокая ступень «уровень
        N», отмеченная сделанной (последняя отметка цели решает)."""
        status = {}
        for m in self.run.marks:
            status[m['goal']] = m['status']
        out = {}
        for g in self.plan.get('goals') or []:
            if (g.get('kind') == 'gem' and g.get('part') == 'level' and g.get('for') and str(g.get('title')).isdigit()
                    and status.get(g['id']) == 2):
                out[g['for']] = max(out.get(g['for'], 0), int(g['title']))
        return out

    # --- правка билда (страница /admin) ------------------------------------

    def build_view(self, lang=i18n.SOURCE):
        """Данные для страницы «Билд»: разделы билда, которые на ней правят, и из чего выбирать."""
        if not self.catalog or not self.catalog.get('stats'):
            return {'error': tr('нет каталога данных игры (catalog/data) — править билд не из чего')}
        # отпечаток файлов, какими их прочла страница: запись она присылает с ним (см. plan_stamp). Снят до чтения: сменят
        # файл, пока страница собирается, — её запись не примут. И план в памяти — не старше этого отпечатка
        stamp = self.plan_stamp()
        self._fresh(self.book)
        parts = self.plan_parts() or {}
        geo = self.tree_geo('tree')
        view = buildplan.describe(self.catalog, self.plan, self.tree_lines(), lang, build=parts.get('build'),
                                  route=parts.get('route'),
                                  geo=geo, heard=self.heard_names())
        view['stamp'] = stamp
        # откуда узлы дерева без пути (правила игры): размеры, название источника и у какого героя он есть — карте дерева
        view['loose'] = jewels.loose_view(self.catalog, self.loose(), self.tree_geo('ascendancy'), lang)
        # из чего выбирать узел с амулета в версии дерева: узлы зачарования и их рецепты (anoint.py) и слоты амулета
        view['anoint'] = dict(anoint.choices(self.catalog, geo, lang), slots=sorted(anoint.amulet_slots(self.catalog, self.plan)),
                              potentAtlas=anoint.potent_atlas(self.tree_geo('atlas')))
        if parts.get('route') is not None:
            view.update(routeplan.describe(self.catalog, parts['route'], self.zone_names()))
            # справочник игры: что предлагать шагу; варианты наград — и на языке страницы (here)
            names = self.names(lang)
            view['landmarks'] = landmarks.describe(self.marks, (lambda s: i18n.to(s, lang, names)) if names else None)
            # из чего выбирать фильтр шага: фильтры игры (filter_names) с названиями из игры, а не знает их игра — с теми,
            # что записали шаги маршрута (plan_filters)
            view['gameFilters'] = [dict(rec, id=fid) for fid, rec in
                                   sorted(self.plan_filters(parts['route']).items(), key=filter_order)]
        # проверка гайда по записанному плану (раздел «Проверка билда» и замечания у камней и вещей); пока
        # на странице есть несохранённые правки, она спрашивает проверку сама (/api/check)
        try:
            view['findings'] = self._findings(self.catalog, self.plan, self.tree_lines(), geo, self.plan_problems, lang)
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            i18n.say(tr('Проверка гайда не посчитана: %s') % e, flush=True)
        # что на каком месте в какой период бывает — из этого поле «Ищем» предлагает свойства
        try:
            view['stageView'] = herostats.stage_view(self.catalog, self.plan, self.tree_lines(), lang)
            # слот самоцветов: его имя словом клиента («Самоцветы») — строка в «по слотам» и карточка на «Предметах»
            view['jewelName'] = jewels.class_word(self.catalog, lang)
        except (KeyError, TypeError, ValueError, AttributeError, IndexError) as e:
            i18n.say(tr('Списки статов слотов не посчитаны: %s') % e, flush=True)
        # атрибуты героя с каждой версией дерева, без вещей: их показывает вкладка «Дерево»
        try:
            view['treeAttrs'] = attrneed.versions_attrs(self.plan, self.tree_lines(), geo, self.catalog)
        except (KeyError, TypeError, ValueError, AttributeError, IndexError) as e:
            i18n.say(tr('Атрибуты версий дерева не посчитаны: %s') % e, flush=True)
        # пределы статов по этапам (сколько духа занимают умения, сколько атрибута требуют вещи и камни) и цена духа
        # умений — строки статов на «Этапах» и справка «Из игры» на «Умениях» (limits.py)
        try:
            view.update(self.limits_view(self.catalog, self.plan))
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            i18n.say(tr('Пределы статов не посчитаны: %s') % e, flush=True)
        # класс героя по логу предлагается назвать в билде, только если этот герой и идёт по этому плану
        view['heroSeen'] = self.hero_seen() if self.book is self.active else {}
        # какой план правится (planId — папка в библиотеке, '' — программа с одним планом), что о нём известно
        # (присланный, чья копия) и планы с героями — для списка в шапке
        # (список в шапке показывают, а не правят: его слова — на языке страницы, как на «Игре»)
        shown = lambda x: i18n.render(x, lang, self.names(lang), plain=True)   # noqa: E731
        rows = self.run_list()
        view['planId'] = self.book.id
        view['planInfo'] = shown(next((self._plan_row(p) for p in self.library() if p['id'] == self.book.id), {}))
        view['plans'] = shown(self.plans_view(rows))
        view['runs'] = shown(rows)
        # Редактор показывает названия сам (пары «Русское (English)» из плана и списков выбора, зоны). Зона в плане
        # названа словами игры на языке программы (ru — из таблиц игры; этим словом редактор и называет новый шаг), лог
        # героя называл её так же (own: App.game_words), а зону, которую лог не называл, план — названием шага; на другом
        # языке игры к ним — название зоны на этом языке (here), названия из игры на этом языке (gameNames) и названия, что стоят
        # в плане без пары, потому что их не перевёл и русский клиент (bareNames).
        packs = (self.catalog or {}).get('lang') or {}
        ru = (packs.get(i18n.SOURCE) or {}).get('areas') or {}
        there = ((packs.get(lang) or {}).get('areas') or {}) if lang not in ('en', i18n.SOURCE) else {}
        for a in view.get('areas') or ():
            if ru.get(a.get('code')):
                a['ru'] = ru[a['code']]
            if there.get(a.get('code')):
                a['here'] = there[a['code']]
            if a.get('code') in self.variants:
                a['variant'] = self.variants[a['code']]      # зона с одним названием: какая она (мирная, боевая…)
        if lang not in ('en', i18n.SOURCE):
            view['gameNames'], view['bareNames'] = self.names(lang).game_names(view), self.names(lang).bare
        return dict(view, problems=[] if self.book.unsure else list(self.plan_problems), error=self.plan_error)

    def _findings(self, cat, plan, lines, geo, problems, lang):
        """Замечания проверки билда (buildcheck.run) к плану plan. Данных игры, по которым она судит, не хватает (_data_short) — вместо замечаний
        одна строка об этом: судить нечем, и «замечаний нет» тоже не скажешь."""
        more = {'zones': self.zones_seen(), 'atlas': self.tree_geo('atlas'), 'values': self.tree_values(plan), 'asc': self.tree_geo('ascendancy')}
        short = self._data_short()          # после чтения деревьев: занят ли файл, видно, только когда его читали
        if short:
            return [{'kind': 'data', 'level': 'bad', 'text': self._unread_text(short)}]
        return buildcheck.run(cat, plan, lines, geo, problems, lang, **more)

    def zones_seen(self):
        """Уровни боевых зон, какими их видели забеги (лог): код зоны -> младший из виденных уровней. У зон, чей
        уровень растёт с порядком прохождения (ветки второго акта, острова четвёртого, интерлюдии), он выше, чем в
        данных игры: по нему проверка билда судит, что к шагу уже может выпасть (buildcheck.step_reach). Младший —
        потому что в зону возвращаются и позже, уже старше (испытание Сехем ради следующего вознесения)."""
        seen = {}
        for run in list(self.runs.values()) + [self.run]:
            for e in run.events:
                if e.get('type') == 'zone' and isinstance(e.get('code'), str) and core.is_int(e.get('level')):
                    seen[e['code']] = min(seen.get(e['code'], e['level']), e['level'])
        return seen

    def heard_names(self):
        """Названия узлов деревьев, как их называл лог игры (в любом из забегов): {id узла: название}. У узла,
        которого герой ни разу не брал, остаётся название из данных дерева."""
        heard = {}
        for run in list(self.runs.values()) + [self.run]:
            for e in run.events:
                if e.get('type') == 'passive' and e.get('name'):
                    heard[e['id']] = e['name']
        return heard

    @staticmethod
    def with_hero(build, req):
        """Билд с героем, которого прислал тот же запрос: восхождение сменили и узлы нового отметили одной правкой — сверять их
        нужно с новым. Героя запрос не прислал — билд как есть."""
        hero = req.get('hero') if isinstance(req, dict) else None
        return dict(build or {}, hero=hero) if isinstance(hero, dict) else build

    @staticmethod
    def asc_marked(build, req):
        """Узлы Восхождения, которые план берёт: {id} — в версиях, присланных тем же запросом, а не прислал — в записанных."""
        sent = req.get('ascendancy') if isinstance(req, dict) else None
        old = (build or {}).get('ascendancy')
        vers = sent.get('versions') if isinstance(sent, dict) else old.get('phases') if isinstance(old, dict) else None
        rows = [v.get('nodes') for v in vers if isinstance(v, dict)] if isinstance(vers, list) else []
        return {n['id'] for nodes in rows if isinstance(nodes, list) for n in nodes if isinstance(n, dict) and isinstance(n.get('id'), str)}

    def tree_section(self, kind, raw, build, users, marked=()):
        """Раздел дерева (kind: 'tree' — героя, 'atlas' — атласа) для файла билда из того, что прислала страница
        «Билд»: {versions: полный набор версий [{id, name, nodes}]}. Атрибут каждого узла «Характеристика»
        страница присылает явно, поэтому прежний атрибут дерева «по умолчанию» из раздела уходит; страница,
        открытая до этой перемены, ещё присылает его полем attr — тогда раздел пишется по-старому.
        users — {id версии: [названия этапов, которые её назвали]}: такую версию убрать нельзя. marked — узлы Восхождения,
        которые план берёт (asc_marked): какой из них даёт узлы дерева без пути, проверка принимает и так.
        Возвращает (раздел или None, замечания)."""
        geo = self.tree_geo(kind)
        if geo is None:
            return None, [tr('нет данных дерева (planner/static/%s.json)') % kind]
        if kind == 'ascendancy':
            # восхождение у героя одно — то, что назвал билд: узлы других план брать не может
            asc = ((build or {}).get('hero') or {}).get('ascendancy')
            geo = treeplan.one_tree(geo, asc)
            if geo is None:
                return None, [tr('восхождение героя не названо или его нет в данных дерева — назовите его на вкладке «Билд»')]
        elif kind == 'tree':
            # узлы без пути: самоцветы бывают у любого героя, узел Восхождения — у героя своего Восхождения
            asc = ((build or {}).get('hero') or {}).get('ascendancy')
            geo = dict(geo, loose=[dict(r, given=r.get('node') in marked) for r in self.loose() if r.get('asc') in (None, asc)])
        if not isinstance(raw, dict):
            return None, [tr('%s: нужен набор версий') % (tr('атлас') if kind == 'atlas' else tr('дерево'))]
        tree = build.get(kind) if isinstance((build or {}).get(kind), dict) else {}
        # узлы с предметов (зачарование амулета) привязаны к местам игры (в файле прежнего вида — к слотам билда)
        slots = places.named_ids(build or {})
        # название нового узла — слово русского клиента: его и записывает план, на каком бы языке ни шла игра (лог). У атласа оно
        # стоит в самих данных дерева, у дерева героя и восхождений — в таблицах игры
        said = (gamedata.names_pack(self.catalog, i18n.SOURCE) or {}).get('nodes') or {}
        game = {nid: w if i18n.CYR.search(w) else said.get(nid) for nid, w in geo['name'].items()}
        game = {nid: w for nid, w in game.items() if w}
        names = treeplan.known_names(tree, dict(self.heard_names(), **game))
        versions, problems = treeplan.check_all(raw.get('versions'), users, geo, slots if kind == 'tree' else None, dict(names, **game),
                                                {ph['id']: ph['name'] for ph in tree.get('phases') or [] if ph.get('id') and ph.get('name')})
        if problems:
            return None, problems
        for v in versions:
            for x in v.get('items') or []:
                names.setdefault(x['id'], anoint.name_of(self.catalog, geo, x['id'], i18n.SOURCE, x['id']))
        old_page = kind == 'tree' and isinstance(raw.get('attr'), str)
        return treeplan.apply_all(tree, versions, names, geo, raw.get('attr') if old_page else None,
                                  drop_default=kind == 'tree' and not old_page), []

    def tree_users(self, kind, req):
        """Где версии дерева названы после этой правки: {id версии: [названия этапов]} — по этапам, присланным
        тем же запросом, а если этапы не присланы — по записанному плану."""
        if isinstance(req.get('stages'), list):
            return buildstage.users({'stages': [st for st in req['stages'] if isinstance(st, dict) and st.get('id')]}, kind)
        return buildstage.users(self.plan, kind)

    def hero_seen(self):
        """Класс и вознесение героя текущего забега, как их показывает лог: {class?, ascendancy?} — именами
        из данных дерева. Класс — по слову из строки уровня («Чародейка»), вознесение — по id взятых узлов
        вознесения (AscendancySorceress3…) или по тому же слову («Ученица Варашты»). Страница «Билд»
        предлагает назвать героя билда так же."""
        classes = (self.tree_geo('tree') or {}).get('classes') or {}
        words = {}
        for pack in ((self.catalog or {}).get('lang') or {}).values():
            for en, own in (pack.get('heroClasses') or {}).items():
                words[own] = en
        by_code = {a['id']: (cid, a['name']) for cid, c in classes.items() for a in c.get('ascendancies') or []}
        by_name = {name: cid for cid, name in by_code.values()}
        out = {}
        for e in self.run.events:
            if e.get('type') == 'level' and e.get('cls'):
                word = words.get(e['cls'], e['cls'])
                if word in classes:
                    out = {'class': word}
                elif word in by_name:
                    out = {'class': by_name[word], 'ascendancy': word}
            elif e.get('type') == 'passive' and e.get('op') == 'take' and str(e.get('id')).startswith(core.ASCENDANCY_NODE):
                code = max((c for c in by_code if e['id'].startswith(core.ASCENDANCY_NODE + c)), key=len, default=None)
                if code:
                    out = {'class': by_code[code][0], 'ascendancy': by_code[code][1]}
        return out

    def hero_words(self, hero):
        """Класс и вознесение героя словами клиента — для шапки страницы забега: (класс, вознесение).
        hero — герой из состояния забега (core.derive): cls и asc — слова лога, ascNode — последний взятый узел
        вознесения. Лог зовёт героя одним словом: до вознесения это класс («Чародейка»), после — вознесение
        («Ученица Варашты»), и новое слово приходит только со следующим уровнем. Поэтому вознесение,
        которого строка об уровне ещё не назвала, берётся по узлу (AscendancySorceress3…): чьё оно, знают
        данные дерева, а как его зовёт клиент — словарь каталога. Плана билда здесь нет: только лог."""
        cls, asc, node = hero.get('cls'), hero.get('asc'), hero.get('ascNode')
        classes = (self.tree_geo('tree') or {}).get('classes') or {}
        by_code = {a['id']: (cid, a['name']) for cid, c in classes.items() for a in c.get('ascendancies') or []}
        base_of = {name: cid for cid, name in by_code.values()}
        # словарь языка клиента — тот, что знает слово из лога: имя из данных дерева -> слово клиента
        own = next((pack['heroClasses'] for pack in ((self.catalog or {}).get('lang') or {}).values()
                    if cls and cls in (pack.get('heroClasses') or {}).values()), {})
        name_of = {word: name for name, word in own.items()}
        if cls and not asc and name_of.get(cls, cls) in base_of:
            # лог начался уже после вознесения: первое же слово — вознесение, класс — тот, чьё оно
            cls, asc = own.get(base_of[name_of.get(cls, cls)], base_of[name_of.get(cls, cls)]), cls
        if not asc and node:
            code = max((c for c in by_code if str(node).startswith(core.ASCENDANCY_NODE + c)), key=len, default=None)
            if code:
                asc = own.get(by_code[code][1], by_code[code][1])
                cls = cls or own.get(by_code[code][0], by_code[code][0])
        return cls, asc

    def open_filter(self, fid):
        """Открывает страницу фильтра на сайте игры в браузере системы — по нажатию «страница фильтра» там, где
        страница сама отдельную вкладку открыть не может: встроенный браузер открывает такие ссылки в той же
        вкладке, и страница программы сменилась бы сайтом. На сайте игрок подписывается на фильтр (Follow), а
        вошёл он на сайт в своём браузере. Адрес собирается здесь из кода фильтра — адреса от страницы программа
        не принимает."""
        if not (isinstance(fid, str) and core.RE_SITE_FILTER.fullmatch(fid)):
            return False
        try:
            return bool(self.opener(core.FILTER_PAGE % fid))
        except Exception as e:   # noqa: BLE001 — браузер системы не открылся: странице говорим «не удалось»
            i18n.say(tr('Страница фильтра не открыта: %s') % e, flush=True)
            return False

    def open_site(self):
        """Открывает официальный сайт программы (about.SITE) в браузере системы — по нажатию на адрес в окне «О программе»
        там, где страница сама отдельную вкладку открыть не может (как open_filter). Адрес — только свой."""
        try:
            return bool(self.opener(about.SITE))
        except Exception as e:   # noqa: BLE001 — браузер системы не открылся: странице говорим «не удалось»
            i18n.say('official site not opened: %s' % e, flush=True)
            return False

    def about_view(self):
        """Что показывает окно «О программе»: версия программы и игры, под которую она сделана, автор, официальный адрес,
        какие тексты лицензий лежат в папке программы, сторонние компоненты сборки (about.view)."""
        made = (self.base_catalog or {}).get('version')
        return about.view(appversion.program(made), appversion.stem(made))

    def now_zone(self):
        """Зона, где герой текущего забега сейчас: {code, name — как зону назвал лог} или {}, если забег
        ещё не начат. Редактор плана предлагает её первой, когда шагу маршрута выбирают зону."""
        for e in reversed(self.run.events):
            if e.get('type') == 'zone' and e.get('code'):
                return {'code': e['code'], 'name': e.get('name') or ''}
        return {}

    def zone_names(self):
        """Названия зон, как их называл лог игры (в любом из забегов): {код зоны: название}. По ним страница
        подписывает зону на языке игрока: в данных игры названия зон только английские."""
        names = {}
        for run in list(self.runs.values()) + [self.run]:
            for e in run.events:
                if e.get('type') == 'zone' and e.get('name') and e.get('code'):
                    names.setdefault(e['code'], e['name'])
        return names

    def point_names(self):
        """Названия зон для точек перехода: как зону называл лог игры (в любом из забегов), а не называл — как она
        названа в слое языка каталога (русские названия из таблиц игры: новичок, у которого лога ещё нет, видит
        «Грельвуд», а не «The Grelwood»; страница на другом языке переводит их, как названия из лога), а нет и там —
        английским названием данных игры."""
        names = {code: a['name'] for code, a in ((self.base_catalog or {}).get('areas') or {}).items()
                 if isinstance(a, dict) and a.get('name')}
        own = (((self.base_catalog or {}).get('lang') or {}).get(i18n.SOURCE) or {}).get('areas') or {}
        names.update({code: name for code, name in own.items() if isinstance(name, str) and name})
        names.update(self.zone_names())
        return names

    def plan_stamp(self):
        """Отпечаток файлов плана, который сейчас правят (оглавление и его части), какими они лежат на диске. Страница
        редактора получает его вместе с планом и присылает при записи: не совпал — файлы изменились после того, как
        страница их прочла (запись из другой вкладки, правка программой), и такая запись затёрла бы те правки целиком.
        None — файлы не читаются."""
        return self._plan_print()[0]

    def _plan_print(self):
        """(отпечаток файлов плана — plan_stamp, исключение — когда файл на месте, но не открывается: его держит другая программа
        или не хватает прав). О файле, которого нет или который записан не так, говорит чтение плана: здесь — (None, None)."""
        h = hashlib.sha1()
        try:
            raw = json.loads(self.plan_path.read_text(encoding='utf-8-sig'))
            paths = [self.plan_path] + (list(planfiles.part_paths(self.plan_path, raw).values())
                                        if planfiles.is_manifest(raw) else [])
            for p in paths:
                h.update(Path(p).read_bytes())
        except (FileNotFoundError, ValueError, TypeError):
            return None, None
        except OSError as e:
            return None, e
        return h.hexdigest()[:16], None

    def upgraded(self, plan, cat):
        """План с этапами нового вида (buildstage: с чистого листа, список статов группами): (план, этапы для файла —
        None, если раздел уже нового вида). Перевод — herostats.upgrade_stages: что программа считала на этапе редким,
        встаёт в «решают по порядку»."""
        try:
            up = herostats.upgrade_stages(cat, plan, self.tree_lines(plan))
        except (KeyError, TypeError, ValueError, AttributeError, IndexError) as e:
            i18n.say(tr('Этапы прежнего вида не переведены: %s') % e, flush=True)
            return plan, None
        if up is None:
            return plan, None
        found = []
        stages = core.norm_stages({'stages': up}, plan, cat, found)
        return dict(plan, stages=stages), up

    def write_upgraded(self):
        """Этапы прежнего вида — в файл билда своего плана, один раз: раздел stages переписан в новом виде, прежний
        файл — резервной копией (<файл>.before-stages-<время>). Присланный план не трогается: его этапы переводятся
        при каждом чтении. Не вышло — план работает переведённым в памяти, а почему, сказано в журнале."""
        try:
            raw = json.loads(self.plan_path.read_text(encoding='utf-8-sig'))
            if not planfiles.is_manifest(raw) or raw.get('received') or raw.get('catalog'):
                return False
            path = planfiles.part_paths(self.plan_path, raw).get('build')
            if not path:
                return False
            text, bom = buildplan.read_text(path)
            if buildstage.clean(json.loads(text).get('stages')):
                return False
            new = buildplan.render_sections(text, {'stages': self._stages_up})
            buildplan.write_text(path, new, bom, self.book_backup(), 'before-stages')
            i18n.say(tr('Этапы плана переведены в новый вид (с чистого листа, статы группами): %s') % path, flush=True)
            return True
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
            i18n.say(tr('Этапы плана не записаны в новом виде: %s') % e, flush=True)
            return False

    def plan_parts(self):
        """Части плана как они лежат в файлах: {'manifest', 'route', 'build'}. None — план одним
        файлом (без частей) или части не читаются: тогда цели билда со страницы не правятся."""
        try:
            raw = json.loads(self.plan_path.read_text(encoding='utf-8-sig'))
            if not planfiles.is_manifest(raw):
                return None
            parts = dict(planfiles.read_parts(self.plan_path, raw), manifest=raw)
            # Классы предметов прежней версии игры (Shield 0.5.5 — три класса щитов 1.0) — классами этой версии
            # (oldclasses), раньше остальных переводов; oldClasses — на диске файл ещё прежний: при записи любого
            # раздела билда цели (и слоты, если они в файле остаются) пишутся переведёнными.
            new = oldclasses.upgrade(self.base_catalog, parts.get('build'), (parts.get('route') or {}).get('steps'))
            if new is not parts.get('build'):
                old = parts.get('build') or {}
                parts['oldClasses'] = {'changed': [k for k in ('slots', 'goals') if new.get(k) != old.get(k)]}
                parts['build'] = new
            # Файл билда старого вида (classes и gear у слота, until и gear у его целей) страница получает уже
            # в новом — с периодами слотов (slotwear); oldWear — на диске он ещё старый: при записи слотов или
            # целей переписываются оба раздела.
            new = slotwear.upgrade(parts.get('build'), (parts.get('route') or {}).get('steps'))
            if new is not parts.get('build'):
                parts['build'], parts['oldWear'] = new, True
            # Слоты, записанные автором, — в места игры (places): цели названы местами, то, что говорили периоды, —
            # целями-группами; oldSlots — на диске файл ещё прежний: при записи любого раздела билда слоты уходят из
            # него, а цели и этапы пишутся переведёнными.
            new = places.upgrade(self.base_catalog, parts.get('build'), (parts.get('route') or {}).get('steps'))
            if new is not parts.get('build'):
                # какие разделы перевод правда поменял: только их запись и перепишет (раздел слотов уходит всегда)
                old = parts.get('build') or {}
                parts['oldSlots'] = {'changed': [k for k in ('goals', 'stages', 'tree', 'atlas', 'ascendancy') if new.get(k) != old.get(k)]}
                parts['build'] = new
            # узел с предмета, у которого место не записано, — с амулета: метки old… нет, место встаёт в файл с записью дерева
            parts['build'] = places.with_amulet(parts.get('build'))
            # Камни поддержки прежнего файла (по срокам) — в порядке, в каком их показывали, без сроков, без записанных
            # ступеней уровня камня (ladders.upgrade); oldGems — на диске файл ещё прежний: при записи любого раздела
            # билда файл получает новую версию, а цели, если перевод их поменял, пишутся переведёнными.
            new = ladders.upgrade(parts.get('build'), (parts.get('route') or {}).get('steps'))
            if new is not parts.get('build'):
                parts['oldGems'] = {'goals': new.get('goals') != (parts.get('build') or {}).get('goals')}
                parts['build'] = new
            # Умение уникального предмета, которое прежняя программа записала несколькими целями, — одной, со всеми его камнями
            # (granted.upgrade). Метки old… нет: файл ради этого не переписывается, одной целью оно встаёт в него, когда автор
            # сам записывает цели.
            parts['build'] = granted.upgrade(self.base_catalog, parts.get('build'), parts.get('route'))
            # Этапы прежнего вида (файл ещё не переписан) — уже переведёнными, как их видит программа (upgraded);
            # oldStages: при записи любого раздела билда этапы переписываются тоже.
            if self._stages_up is not None and isinstance(parts.get('build'), dict) and not buildstage.clean(
                    parts['build'].get('stages')):
                parts['build'], parts['oldStages'] = dict(parts['build'], stages=self._stages_up), True
            # Названия камней и вещей — нынешние (load_plan). Метки old… нет: файл ради этого не переписывается, новое название
            # встаёт в него, только когда автор сам записывает цели.
            parts['build'] = gamedata.titles_now(self.base_catalog, parts.get('build'))
            # и узлы деревьев, которых в этой версии игры больше нет (oldnodes): тоже без метки
            parts['build'] = oldnodes.upgrade(self.base_catalog, parts.get('build'), self.tree_geo)
            return parts
        except (OSError, ValueError):
            return None

    def compose_with(self, parts, sections):
        """План, каким он станет с такими разделами билда (название, герой, свои статы, слоты, этапы, цели)
        и таким маршрутом (route): (план в рабочем виде, каталог с его своими статами, замечания сборки)."""
        build, route = parts['build'], parts.get('route')
        for key in buildplan.SECTIONS + buildplan.TREES:
            if key in sections:
                build = dict(build, **{key: sections[key]})
        if 'route' in sections:
            route = dict(route or {}, **sections['route'])
        composed, notes = planfiles.compose(parts['manifest'], route, build, self.marks)
        composed = dict(composed, filters=self.plan_filters(composed))     # названия фильтров — из игры (load_plan)
        composed = gamedata.same_stats(self.base_catalog, composed)        # свойство — одним id (load_plan)
        cat, more = gamedata.with_stats(self.base_catalog, composed.get('statDefs'), gamedata.stat_refs(composed))
        composed = oldnodes.real(composed, self.tree_geo)                  # как в load_plan
        composed = granted.add(self.base_catalog, composed, self.tree_geo('ascendancy'))     # как в load_plan
        composed = gamedata.with_facts(self.base_catalog, composed)
        composed = ascendancy.mark(composed, self.tree_geo('ascendancy'), self.base_catalog)
        plan, problems = core.norm_plan(composed, cat)
        plan = self.upgraded(plan, cat)[0]
        return plan, cat, notes + more + problems

    def limits_view(self, cat, plan):
        """Для редактора: skillSpirit — цена духа умений (limits.skills)."""
        return {'skillSpirit': limits.skills(cat, plan)}

    def plan_with(self, parts, sections):
        """Замечания к плану, каким он станет с такими разделами (compose_with), — только новые: тех, что
        у плана уже есть, страница не добавила."""
        return [p for p in self.compose_with(parts, sections)[2] if p not in self.plan_problems]

    def check_build(self, req, lang=i18n.SOURCE):
        """Замечания проверки гайда к плану, каким он станет с присланными разделами (check_page)."""
        return self.check_page(req, lang)['findings']

    def item_readings(self, ask, on=()):
        """Что программа понимает под названиями предметов ask — [[место, название]] (gamedata.item_reading): редактор спрашивает,
        пока название печатают; on — исключения рук плана на странице (places.exceptions; их называет проверка плана: с «Кровью
        гиганта» двуручный меч — предмет и второй руки). Замок не нужен: ответ — из данных игры, а проверка плана держит замок
        дольше, чем пишется слово. Места такого в игре нет — {}."""
        takes = {slot: [jewels.CLASS] if slot == jewels.ID else places.takes(self.base_catalog, slot, on) for slot, _title in ask}
        return [gamedata.item_reading(self.base_catalog, title, takes[slot]) if takes[slot] else {} for slot, title in ask]

    def check_page(self, req, lang=i18n.SOURCE):
        """Проверка гайда для страницы «Билд»: {findings — замечания (buildcheck) к плану, каким он станет
        с присланными разделами; stageView — что на местах такого плана бывает
        (herostats.stage_view); treeAttrs — атрибуты героя с каждой версией дерева такого плана
        (attrneed.versions_attrs); hands — что игра пускает в руки по такому плану (places.hand_takes); их нет, если план
        не собрался}. Разделы — те же, что при записи, но ничего
        не пишется и не проверяется построчно: план собирается так же, как из файлов, и всё, что в нём
        не сходится, уходит в замечания."""
        geo, lines = self.tree_geo('tree'), self.tree_lines()
        parts = self.plan_parts()
        keys = buildplan.PAYLOAD + buildplan.TREES + ('route',)
        if not parts or not isinstance(req, dict) or not any(k in req for k in keys):
            return dict({'findings': self._findings(self.catalog, self.plan, lines, geo, self.plan_problems, lang),
                         'stageView': herostats.stage_view(self.catalog, self.plan, lines, lang),
                         # правок нет: и умения предметов — какими они записаны («Отменить правки» вернуло прежний предмет)
                         'granted': granted.view(self.plan),
                         'hands': places.hand_takes(self.catalog, self.plan),
                         'treeAttrs': attrneed.versions_attrs(self.plan, lines, geo, self.catalog)}, **self.limits_view(self.catalog, self.plan))
        sections = {k: req[k] for k in keys if k in req}
        more = []
        try:
            # деревья приходят набором версий: в раздел файла их превращает та же проверка, что и при записи;
            # не прошло — дерево остаётся прежним, а почему, сказано замечанием
            for kind in buildplan.TREES:
                if kind in sections:
                    new, found = self.tree_section(kind, sections.pop(kind), self.with_hero(parts['build'], req),
                                                   self.tree_users(kind, req), self.asc_marked(parts['build'], req))
                    more += found
                    if new is not None:
                        sections[kind] = new
            for key, kind in (('goals', list), ('route', dict)):
                if key in sections and not isinstance(sections[key], kind):
                    raise ValueError(tr('раздел %s прислан не так') % key)
            if 'route' in sections and not isinstance(sections['route'].get('steps'), list):
                raise ValueError(tr('у маршрута нет шагов'))
            plan, cat, problems = self.compose_with(parts, sections)
            lines = self.tree_lines(plan)       # герой плана с правками: класс тоже мог смениться
            return dict({'findings': self._findings(cat, plan, lines, geo, more + problems, lang),
                         'stageView': herostats.stage_view(cat, plan, lines, lang),
                         # умения предметов и узлов восхождения такого плана: правка предмета или узла их меняет (granted)
                         'granted': granted.view(plan),
                         'hands': places.hand_takes(cat, plan),
                         'treeAttrs': attrneed.versions_attrs(plan, lines, geo, cat)}, **self.limits_view(cat, plan))
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            why = faults.why(e, 'plan %s with the edits: not put together' % self.plan_path)
            return {'findings': [{'kind': 'plan', 'level': 'bad', 'text': tr('план с такими правками не собирается: %s') % why}]}

    def save_build(self, req):
        """Правка плана со страницы «Билд»: присланные разделы билда (название, герой, свои статы, слоты,
        этапы, цели) целиком
        записываются в файл билда, маршрут (route: шаги — с фильтром шага — и их цели) — в файл маршрута.
        Возвращает (получилось, замечания). Ничего не записано, если хоть что-то не прошло проверку: тексты
        всех файлов готовятся заранее, пишутся в конце."""
        if not self.catalog or not self.catalog.get('stats'):
            return False, [tr('нет каталога данных игры')]
        if self._unread():
            # часть каталога держит другая программа: по неполному план игрока не переписывается
            return False, [tr('план не записан: %s') % faults.why(OSError(*self._unread()[0]), 'plan %s: not saved' % self.plan_path)]
        if isinstance(req, dict) and 'profile' in req:
            # страница прежнего вида (открыта до обновления программы): личного больше нет
            return False, [tr('личное больше не правится: фильтр — поле шага маршрута. Обновите страницу редактора')]
        if isinstance(req, dict) and 'slots' in req:
            # страница прежнего вида: слоты — места игры (places), страница их не присылает
            return False, [tr('слоты больше не правятся: это места игры (оружие, шлем…), их не заводят и не называют. Обновите страницу редактора')]
        if not isinstance(req, dict) or not any(k in req for k in buildplan.PAYLOAD + buildplan.TREES + ('route',)):
            return False, [tr('нечего записывать: нет ни одного раздела плана')]
        parts = self.plan_parts()
        sections, problems = {}, []
        # свойство игры из нескольких строк — одним id (gamedata.same_stats): присланные списки, цели и награды называют
        # его так же, как план после чтения; в файл встаёт один id
        sub = {k: req[k] for k in ('stages', 'seek', 'goals', 'route') if k in req}
        sub['statDefs'] = req['statDefs'] if 'statDefs' in req else self.plan.get('statDefs')
        canon = gamedata.same_stats(self.base_catalog, sub)
        if canon is not sub:
            req = dict(req, **{k: canon[k] for k in ('stages', 'seek', 'goals', 'route') if k in req})
        # Деревья (версии дерева героя и атласа) — первыми: этапы, присланные тем же запросом, могут называть
        # версию, которая только что создана.
        trees = {}
        for kind in buildplan.TREES:
            if kind not in req:
                continue
            if not parts:
                problems.append(tr('деревья правятся только у плана из частей (маршрут, билд)'))
                break
            new, found = self.tree_section(kind, req[kind], self.with_hero(parts['build'], req), self.tree_users(kind, req),
                                           self.asc_marked(parts['build'], req))
            problems += found
            if new is not None:
                trees[kind] = new
        # свои статы билда, какими они станут после этой правки, и свойства игры, на которые план будет ссылаться (статы
        # программы: присланный раздел может назвать свойство, только что выбранное на странице): этапы, цели и награды
        # маршрута сверяются с ними
        refs = gamedata.stat_refs({k: req[k] for k in ('stages', 'seek', 'goals', 'route') if k in req}) + gamedata.stat_refs(self.plan)
        cat = gamedata.with_stats(self.base_catalog, req['statDefs'] if 'statDefs' in req else self.plan.get('statDefs'), refs)[0]
        ids = lambda goals: {g.get('id') for g in goals or [] if isinstance(g, dict)}   # noqa: E731
        if 'route' in req:
            if not parts:
                problems.append(tr('маршрут правится только у плана из частей (маршрут, билд)'))
            else:
                # id целей шага и целей билда не должны совпасть: берём те цели билда, что придут этим же запросом
                taken = ids(req['goals']) if isinstance(req.get('goals'), list) else ids(parts['build'].get('goals'))
                # фильтр шага выбирают из фильтров игры: их названия шаг записывает себе (routeplan.check_steps); нельзя
                # только тот, которого в игре точно нет (его нет в списке фильтров аккаунта из лога)
                filters = {fid: rec['name'] for fid, rec in self.plan_filters(parts.get('route') or {}).items()
                           if rec['inGame'] is not False}
                sections['route'] = routeplan.check(req['route'], parts.get('route'), taken, problems,
                                                    stats=set((cat.get('stats') or {}).get('stats') or {}), marks=self.marks,
                                                    filters=filters)
        if any(k in req for k in buildplan.PAYLOAD):
            route, plan = (parts or {}).get('route'), self.plan
            for kind, sec in trees.items():
                plan = dict(plan, **{kind: dict(plan.get(kind) or {}, phases=sec['phases'])})
            if 'route' in sections and sections['route']:
                # маршрут пришёл этим же запросом: разделы билда сверяются уже с его шагами и их целями
                route = dict(route or {}, **sections['route'])
                plan = dict(plan, steps=sections['route']['steps'])
            sec, found = buildplan.check({k: req[k] for k in buildplan.PAYLOAD if k in req}, plan, cat,
                                         build=(parts or {}).get('build'), route=route, geo=self.tree_geo('tree'))
            sections.update(sec)
            problems += found
        if not problems and parts:
            problems += self.plan_with(parts, dict(sections, **trees))
        if problems:
            return False, problems
        try:
            writes = []                 # (файл, новый текст, метка порядка байтов, вид копии)
            mine = {k: v for k, v in sections.items() if k != 'route'}
            if parts and parts.get('oldClasses') and (mine or trees):
                # классы прежней версии игры (oldclasses): файл билда пишется — цели и слоты в нём встают классами этой
                # версии, если перевод их поменял (слоты прежнего вида уходят ниже, вместе с переводом в места игры);
                # раньше oldWear: цели, взятые здесь, тянут за собой и слоты старого вида
                for key in parts['oldClasses']['changed']:
                    if isinstance(parts['build'].get(key), list):
                        mine.setdefault(key, parts['build'][key])
            if parts and parts.get('oldWear') and ('slots' in mine or 'goals' in mine):
                # файл старого вида: слоты и цели переписываются вместе — период слота и срок его целей
                # не расходятся (раздел, которого страница не прислала, берётся переведённым в новый вид)
                mine.setdefault('slots', parts['build']['slots'])
                mine.setdefault('goals', parts['build']['goals'])
            if parts and parts.get('oldStages') and (mine or trees):
                # этапы прежнего вида: файл билда пишется — этапы в нём встают в новом виде
                mine.setdefault('stages', parts['build']['stages'])
            if parts and parts.get('oldSlots') and (mine or trees):
                # слоты прежнего вида (записаны автором): файл билда пишется — слотов в нём больше нет; цели, этапы и узлы
                # с предметов в версиях дерева — по местам игры (places.upgrade), если перевод их поменял
                changed = parts['oldSlots']['changed']
                if 'goals' in changed:
                    mine.setdefault('goals', parts['build']['goals'])
                if 'stages' in changed and isinstance(parts['build'].get('stages'), list):
                    mine.setdefault('stages', parts['build']['stages'])
                for kind in buildplan.TREES:
                    if kind in changed and kind not in trees and isinstance(parts['build'].get(kind), dict):
                        trees[kind] = parts['build'][kind]
                mine['slots'] = []
            if parts and (mine or trees) and 'statDefs' not in mine:
                # запись своего стата, которая на деле свойство игры (её заводил редактор, пока свойства не были статами
                # программы: buildplan.defs_kept), страница не показывает: файл билда пишется — она из него уходит, план
                # ссылается на свойство тем же id
                keep = buildplan.defs_kept(self.base_catalog, parts['build'].get('statDefs'))
                if keep is not None:
                    mine['statDefs'] = keep
            if parts and (parts.get('oldGems') or {}).get('goals') and (mine or trees):
                # камни поддержки прежнего файла (по срокам): файл билда пишется — цели в нём встают переведёнными
                mine.setdefault('goals', parts['build']['goals'])
            paths = planfiles.part_paths(self.plan_path, parts['manifest']) if parts else {}
            if mine or trees:
                path = self.tree_file()
                text, bom = buildplan.read_text(path)
                if isinstance(mine.get('goals'), list):
                    mine['goals'] = gamedata.groups_stored(self.base_catalog, mine['goals'])
                new = buildplan.render_sections(text, mine)
                if parts and parts.get('oldGems'):
                    new = buildplan.splice_value(new, 'version', ladders.GEMS_BY_PLAN)
                for kind, sec in trees.items():
                    new = treeplan.splice(new, sec, kind)
                if new != text:             # страница присылает разделы целиком: файл, где ничего не изменилось, не трогаем
                    writes.append((path, new, bom, 'build'))
            if 'route' in sections:
                text, bom = buildplan.read_text(paths['route'])
                new = routeplan.render(text, sections['route'])
                if new != text:
                    writes.append((paths['route'], new, bom, 'route'))
            if 'stamp' in req:          # запись страницы (save_page): файлы могли сменить, пока правка проверялась
                now, busy = self._plan_print()
                if busy is not None:
                    raise busy
                if now != req['stamp']:
                    return False, [tr('План изменился после того, как эта страница его открыла '
                                      '(запись из другой вкладки или программой): обновите '
                                      'страницу — несохранённые правки этой вкладки пропадут')]
            for path, text, bom, tag in writes:
                buildplan.write_text(path, text, bom, self.book_backup(), tag)
        except (OSError, ValueError, AttributeError, TypeError, KeyError) as e:
            return False, [tr('план не записан: %s') % faults.why(e, 'plan %s: not saved' % self.plan_path)]
        self.book.written = self.plan_stamp()       # до перечитывания: сменят файл за это время — странице он уже чужой
        if self.load_plan():
            self._bump()
        return True, []

    def save_plan(self, pid, req):
        """Правка редактора — в план pid ('' — план героя). Правится только свой план: присланный — только для
        просмотра (он остаётся, каким его прислали, и новая версия от автора ложится поверх); чтобы его менять,
        делают свой план на его основе («Новый план»). Ответ: {ok, problems, plan — id плана}."""
        with self.editing(pid) as book:
            target = book.id
            info = next((p for p in self.library() if p['id'] == book.id), {})
        if info.get('received'):
            return {'ok': False, 'plan': target,
                    'problems': [tr('присланный план только для просмотра — чтобы его менять, сделайте свой план на его основе')]}
        with self.editing(target):
            ok, problems = self.save_build(req)
        return {'ok': ok, 'problems': problems, 'plan': target}

    def save_page(self, pid, req, lang=i18n.SOURCE):
        """Запись со страницы редактора (POST /api/build): разделы плана pid ('' — план героя) и отпечаток файлов, какими их
        знает страница (stamp, см. plan_stamp). Файлы с тех пор изменились (запись из другой вкладки, правка программой) —
        отказ: её запись затёрла бы те правки, страницу обновляют. Та же запись ещё раз, а после неё ничего не писали, —
        ответ на неё до страницы не дошёл (связь сорвалась), и страница повторяет: второй раз не пишется, ответ — «записано».

        Возвращает (записано ли, ответ строкой JSON). Записано — в ответе план, каким он лёг в файлы (view — то же, что GET
        /api/build), и отпечаток этих файлов (stamp): страница берёт записанное отсюда, а не вторым запросом. Пока она
        перечитывала план сама, сорвавшийся запрос (22.12.2026) оставлял её с прежним планом и прежним отпечатком:
        «сохранено» написано, «Сохранить» горит, а следующую запись программа отклоняет как чужую. Плана pid нет — KeyError."""
        mark = hashlib.sha1(json.dumps(req).encode('utf-8')).hexdigest()
        with self.cond:
            with self.editing(pid) as book:
                now, busy = self._plan_print()
            if book.page_save == (mark, now):
                res = {'ok': True, 'problems': [], 'plan': book.id}
            elif busy is not None:      # менял ли их кто-то, не узнать: сказать, что мешает, а не «обновите страницу»
                res = {'ok': False, 'problems': [tr('план не записан: %s') % faults.why(busy, 'plan %s: not saved' % book.path)]}
            elif req.get('stamp') != now:
                res = {'ok': False, 'problems': [tr('План изменился после того, как эта страница его открыла '
                                                   '(запись из другой вкладки или программой): обновите '
                                                   'страницу — несохранённые правки этой вкладки пропадут')]}
            else:
                res = self.save_plan(pid, req)
            if not res['ok']:
                return False, self.answer(res, lang)
            with self.editing(res['plan']) as book:
                res['stamp'] = book.written or self.plan_stamp()        # сразу после записи файл мог быть занят
                book.page_save = (mark, res['stamp'])
        with self.cond:
            self._input_gate()      # пока шла запись, ввод игрока ждал замок — сначала его применят, план для страницы после
            with self.editing(res['plan']):     # и названия в ответе — по данным этого плана, а не плана героя
                try:
                    return True, self.answer(dict(res, view=self.build_view(lang)), lang)
                except Exception as e:      # план уже записан: страница узнает об этом и без вида — останется со своим
                    i18n.say('plan view after saving: %r' % (e,), flush=True)
                return True, self.answer(res, lang)

    def new_plan(self, req):
        """«Новый план» — единственный способ завести свой план. req: {title — название, base — 'template' (шаблон
        кампании) или id плана библиотеки, take — 'all' (план целиком) или 'route' (только маршрут, билд пустой)}.
        У шаблона берётся только маршрут. Ответ: {ok, plan} или {ok: false, problems}."""
        if not self.plans_dir:
            return {'ok': False, 'problems': [tr('библиотеки планов нет: программа запущена с одним планом')]}
        title = req.get('title').strip()[:120] if isinstance(req.get('title'), str) else ''
        base, take = req.get('base'), req.get('take')
        if not title:
            return {'ok': False, 'problems': [tr('у нового плана нет названия')]}
        if take not in ('all', 'route'):
            return {'ok': False, 'problems': [tr('непонятно, что взять: план целиком или только маршрут')]}
        try:
            if base == 'template':
                text = self.template_path.read_bytes().decode('utf-8-sig')
                route_id = json.loads(text).get('id') or 'campaign'
                pid = planlib.create(self.plans_dir, title, text, planlib.empty_build(title, route_id),
                                     planlib.TEMPLATE_GROUPS, {'template': 'campaign'})
            else:
                rec = next((r for r in planlib.scan(self.plans_dir, busy=True) if r['id'] == base), None)
                if rec is None:
                    return {'ok': False, 'problems': [tr('плана «%s» нет') % base]}
                if rec['manifest'] is None:
                    raise rec['error']
                if take == 'all':
                    pid = planlib.copy(self.plans_dir, base, title)
                else:
                    info = planlib.summary(rec)
                    paths = planfiles.part_paths(rec['path'], rec['manifest'])
                    text = buildplan.read_text(paths['route'])[0]
                    route_id = json.loads(text).get('id') or 'campaign'
                    groups = rec['manifest'].get('groups') if isinstance(rec['manifest'].get('groups'), list) else None
                    pid = planlib.create(self.plans_dir, title, planlib.route_only(text), planlib.empty_build(title, route_id),
                                         groups, {'uid': info['uid'] or '', 'title': info['title'], 'take': 'route'})
        except (OSError, ValueError, KeyError) as e:
            return {'ok': False, 'problems': [tr('план не создан: %s') % faults.why(e, 'plan not made')]}
        book = self.book_for(pid)
        if book is None or book.error:
            shutil.rmtree(self.plans_dir / pid, ignore_errors=True)
            self.books.pop(pid, None)
            return {'ok': False, 'problems': [tr('план не создан: %s') % (book.error if book else tr('план не читается'))]}
        # новый план — сразу выбранный: по нему идёт текущий герой, его играет «Игра» и правит «Редактор»
        ok, problems = self.bind_plan(pid)
        self._bump()
        return {'ok': True, 'plan': pid, 'problems': problems}

    def book_backup(self):
        """Куда класть прежние версии файлов плана, который сейчас правится: у плана библиотеки — своя папка
        (backup/plans/<id>): части разных планов называются одинаково (route.json, build.json)."""
        return self.backup_dir / 'plans' / self.book.id if self.plans_dir else self.backup_dir

    def tree_file(self):
        """Файл, в котором записано дерево плана: билд (план из частей) или сам файл плана."""
        raw = json.loads(self.plan_path.read_text(encoding='utf-8-sig'))
        if planfiles.is_manifest(raw):
            return planfiles.part_paths(self.plan_path, raw).get('build')
        return self.plan_path

    # --- база знаний ------------------------------------------------------

    def load_know(self):
        """Перечитывает базу знаний о путевых камнях, если её файл изменился. Нет каталога данных игры —
        нет и аффиксов камней: тогда файл не читается и замечаний о нём нет. Файл держит другая программа — работает
        прочитанное раньше, а его прочтёт следующий проход."""
        if not self.catalog or not self.catalog.get('waystones'):
            return False
        try:
            stamp = self.know_path.stat().st_mtime
        except OSError:
            stamp = None
        if stamp == self._know_mtime:
            return False
        know, problems = waystone.load_knowledge(self.know_path, self.catalog)
        if datafile.waits(self.know_path):
            return False
        self._know_mtime, self.know, self.know_problems = stamp, know, problems
        return True

    # --- настройки игры ---------------------------------------------------

    def load_config(self):
        """Читает из настроек игры выбранный фильтр, язык клиента и клавиши, которые игра держит за собой (клавиши
        страницы в игре берутся из свободных). Файла нет, он не читается или языка в нём нет — язык узнаётся по логу
        (guess_lang), а появится файл — верят ему. Возвращает True, если фильтр или язык изменились."""
        if not self.config_path:
            return False
        try:
            mtime = self.config_path.stat().st_mtime
            if mtime == self._config_mtime:
                return self.guess_lang()
            value, lang = None, None
            with open(self.config_path, encoding='utf-8-sig', errors='replace') as f:
                text = f.read()
            for line in text.splitlines():
                if line.startswith('item_filter='):
                    value = line.split('=', 1)[1].strip()
                elif line.startswith('language='):
                    lang = line.split('=', 1)[1].strip()
        except OSError:
            return self.guess_lang()
        self._config_mtime = mtime          # прочитан; файл, который игра как раз пишет, прочтёт следующий проход
        keys = clip.pick_keys(clip.game_keys(text), clip.ALL_KEYS)
        if keys != self.key_choice:
            self.key_choice = keys
            self._bump()
        self.copy_mod = clip.game_key(text, 'show_advanced_item_descriptions') or clip.VK_MENU
        changed = value != self.selected_filter
        self.selected_filter = value
        return self.set_client_lang(lang) or changed

    def set_client_lang(self, code):
        """Язык клиента из настроек игры: лог дальше читается его строками. Код, которого нет среди языков
        каталога (или настройки его не называют), узнаётся по самому логу — по системным строкам. Язык или его тексты
        (файл держала другая программа, и его дочитали) сменились, когда лог уже прочитан, — лог перечитывается заново.
        Возвращает True, если сменились."""
        self._lang_said = code
        langs = (self.base_catalog or {}).get('logs') or []
        lang = logtext.CONFIG_LANGS.get((code or '').strip().lower())
        if lang not in langs:
            lang = self.detect_client_lang() or lang
        pack = gamedata.log_pack(self.base_catalog, lang)
        if lang == self.client_lang and pack is self._log_pack:
            return False
        self.client_lang, self._log_pack = lang, pack
        self.log_text = logtext.LogText(pack, lang or 'ru')
        if self._pos:
            self.replay()
        else:
            self.parser = core.LogParser(core.heard_ids(self.plan) if self.plan else (), self.log_text, self.asc_free())
        return True

    def detect_client_lang(self, since=0):
        """Язык клиента по последним строкам лога, с места since (уровень героя, награда, гибель, очки умений); не узнан — None."""
        if not self.log_path:
            return None
        try:
            size = os.path.getsize(self.log_path)
            with open(self.log_path, 'rb') as f:
                f.seek(max(since, size - 3_000_000))
                lines = f.read().decode('utf-8', 'replace').splitlines()
        except OSError:
            return None
        self._lang_seen = (self.log_path, size)
        return logtext.detect(lines, gamedata.log_msgs(self.base_catalog))

    LANG_BACK = 2000        # байт: длиннее строк, по которым узнаётся язык

    def guess_lang(self):
        """Языка клиента никто не назвал — он узнаётся по логу, как только там появится строка, по которой его видно: смотрятся только новые строки (с
        запасом LANG_BACK — прошлая попытка могла застать строку недописанной). True — узнан."""
        if self.client_lang is not None or not self.log_path:
            return False
        try:
            size = os.path.getsize(self.log_path)
        except OSError:
            return False
        path, seen = self._lang_seen
        if path != self.log_path or size < seen:
            seen = 0                    # другой лог или начатый заново
        elif size == seen:
            return False
        lang = self.detect_client_lang(max(0, seen - self.LANG_BACK))
        return lang is not None and self.set_client_lang(lang)

    def log_rows(self, part, lang):
        """Строки таблиц лога для поиска редактора: (тексты игры на языке страницы, {код: строка}); part — stat (свойства) или say
        (реплики). Языка в каталоге нет — английские. Служебных записей («[DNT-UNUSED] …») среди них нет: игрок их в логе не увидит.
        Какая запись служебная, говорит английская строка: в переводе пометка местами потеряна."""
        en = gamedata.log_pack(self.base_catalog, 'en') or {}
        pack = gamedata.log_pack(self.base_catalog, lang) or en
        said = en.get(part) or {}
        return pack, {key: row for key, row in (pack.get(part) or {}).items()
                      if row and not gamedata.RE_NOT_SAID.search((said.get(key) or row)[0])}

    def stat_lines(self, lang):
        """Тексты свойств игры для поля «Награда в логе» редактора на языке страницы: {коды свойств: текст с «#»
        на месте чисел}; плюс очки пассивных умений (logtext.POINTS). Языка в каталоге нет — английские."""
        if lang not in self._stats:
            pack, rows = self.log_rows('stat', lang)
            out = {logtext.POINTS: tr('очки пассивных умений')} if pack else {}
            for key, temps in rows.items():
                out[key] = logtext.stat_text(temps[0])
            self._stats[lang] = {k: i18n.to(v, lang) if k == logtext.POINTS else v for k, v in out.items()}
        return self._stats[lang]

    def speech_lines(self, lang):
        """Реплики игры для редактора на языке страницы: {код строки: «Имя: текст»}. Языка в каталоге нет —
        английские; каталога нет — пусто."""
        if lang not in self._speech:
            pack, rows = self.log_rows('say', lang)
            t = logtext.LogText(pack, lang)
            out = {}
            for lid, row in rows.items():
                who = sorted(t.speakers(lid))
                out[lid] = ('%s: %s' % (who[0], logtext.clean(row[0])) if who else logtext.clean(row[0]))
            self._speech[lang] = out
        return self._speech[lang]

    # --- лог --------------------------------------------------------------

    def poll_log(self, initial=False):
        """Дочитывает новые строки лога. Возвращает True, если что-то изменилось: событие, версия игры, лог нашёлся или пропал.
        Строка без события — чат, смена окна — ничего не меняет: в городе их десяток в минуту, и на каждую «Игра» и «Крафт»
        собирались бы заново."""
        try:
            if not self.log_path:
                raise FileNotFoundError('no game')
            size = os.path.getsize(self.log_path)
        except OSError:
            changed = self.log_ok
            self.log_ok = False
            return changed
        changed = not self.log_ok
        self.log_ok = True
        if size < self._pos:
            # Файл лога начат заново (его удалили): читаем сначала, а забег в памяти остаётся как есть.
            self._pos, self._buf = 0, b''
            self.game_tag = None
            self.parser = core.LogParser(core.heard_ids(self.plan), self.log_text, self.asc_free())
        if size == self._pos:
            # лог затих: список фильтров аккаунта, если он только что пришёл, — целиком (план перечитает его сам: список
            # входит в отметку фильтров, _filters_stamp)
            self.parser.settle()
            return changed
        self.active.deaf = self.active.deaf or not self.active.read
        with open(self.log_path, 'rb') as f:
            f.seek(self._pos)
            data = f.read(size - self._pos)
        self._pos += len(data)
        lines = (self._buf + data).split(b'\n')
        self._buf = lines.pop()
        for raw in lines:
            line = raw.decode('utf-8', 'replace').rstrip('\r')
            ts = core.line_ts(line)
            if ts is not None:
                self.last_log_ts = ts     # подсказке страницы; само время строки состояния не меняет (строка чата, смена окна)
            tag = appversion.game_tag(line)
            if tag and tag != self.game_tag:
                self.game_tag = tag       # игра назвала свою версию: так она делает при каждом запуске
                changed = True
            for ev in self.parser.feed(line):
                self._apply(ev, initial)
                changed = True
        if initial:
            self.parser.settle()      # лог прочитан до конца: последний список фильтров аккаунта в нём — целиком
        return changed

    def replay(self):
        """Собирает забеги заново, перечитав лог с начала — так же, как при запуске.

        Нужно после слова игрока «сейчас играю этим героем»: события текущей сессии переходят
        в выбранный забег, а самый надёжный способ их переложить — тот же разбор, что и при запуске.
        """
        self._pos, self._buf = 0, b''
        self.game_tag = None
        self.parser = core.LogParser(core.heard_ids(self.plan), self.log_text, self.asc_free())
        self.run = core.Run()
        self.runs, self._asc, self._sums, self.session_ts = {}, {}, {}, None
        self._zone_tags, self._played = {}, (None, None)
        self._astate = None
        self._reviews = {}       # разборы считались по событиям прежнего прочтения лога
        self._again = None
        self._plans_due = []
        for book in {self.active, *self.books.values()}:
            book.deaf = False
        self.poll_log(initial=True)
        self.use_plan(self.plan_of(self.run.id))
        self.attach_run()

    # --- где игра -------------------------------------------------------------

    def set_game(self, game_dir, log):
        """Игра в другой папке (её запустили оттуда или её указал игрок): лог читается этот — с начала, забеги
        собираются заново, как при запуске; буфер и клавиша «Надеть» узнают окно игры по этой папке; папку
        программа запоминает."""
        self.game_dir, self.log_path = Path(game_dir), Path(log)
        self.game_problem = None
        self.log_ok, self.last_log_ts = False, None
        src = self.clip_source
        if src is not None and hasattr(src, 'game_dir'):
            src.game_dir = os.path.normcase(os.path.abspath(str(game_dir)))
            src._front = None
        self.replay()
        try:
            appsettings.update(self.settings_path, gameDir=str(self.game_dir))
        except OSError:
            pass
        i18n.say(tr('Лог игры: %s (%s)') % (self.log_path, tr('читается') if self.log_ok else tr('НЕ НАЙДЕН')), flush=True)
        self._bump()

    def choose_game(self, path):
        """Папка, которую игрок указал в окне выбора: сама папка игры, её logs или папка, где лежит папка игры.
        Ответ — {ok, problems}; игры там нет — страница говорит это строкой состояния, пока игру не найдут."""
        game = gamepaths.game_at(path)
        if not game:
            self.game_problem = tr('в этой папке нет лога игры: %s') % i18n.Raw(str(path))
            self._bump()
            return {'ok': False, 'problems': [self.game_problem]}
        self.set_game(game, gamepaths.log_in(game))
        return {'ok': True, 'problems': []}

    def follow_game(self):
        """Игра запущена не из той папки, чей лог читается (второй клиент, игра нашлась только теперь), — лог
        берётся её. Windows спрашивается не чаще раза в две секунды. Возвращает True, если лог сменился."""
        if not self.follow:
            return False
        now = time.monotonic()
        if now < self._follow_at:
            return False
        self._follow_at = now + 2.0
        running = self.follow()
        if not running or gamepaths.same(running, self.game_dir):
            return False
        log = gamepaths.log_in(running)
        if not log:
            return False
        self.set_game(running, log)
        return True

    def _session(self, ts, initial):
        """Экран выбора персонажа: дальше может играть другой герой.

        Сам лог героя не называет, поэтому без слова игрока сессия продолжает тот же забег. Если игрок
        сказал про эту сессию «играю героем забега X» (claims), с этого места события идут в X.
        """
        self.session_ts = ts
        self._asc[self.run.id] = self.parser.ascension_state()
        target = self.runs.get(self.claims.get(ts))
        if target is None or target is self.run:
            return
        self.run = target
        self.use_plan(self.plan_of(target.id))      # у того героя может быть свой план: лог дальше — по нему
        self.parser.set_ascension_state(self._asc.get(target.id))
        # Фильтр в игре общий для всех героев: загруженный при другом герое действует и здесь.
        loaded = [e['id'] for e in target.events if e['type'] == 'filter' and e.get('ok', True)]
        last = self.parser.last_filter
        if last and (not loaded or loaded[-1] != last):
            target.events.append({'type': 'filter', 'ts': ts, 'id': last, 'ok': True, 'carried': True})
        if not initial:
            self.attach_run()

    def _apply(self, ev, initial):
        if ev['type'] == 'start':
            prev = self.run.id
            self.run = core.Run(core.run_id(ev['ts']), ev['ts'])
            # новый герой — дерево с пустого места: его клики сверяются с правилом игры (core.TreeMend)
            geo = self.tree_geo('tree') or {}
            self.run.mend = core.TreeMend(geo.get('near'), geo.get('starts'))
            self.runs[self.run.id] = self.run
            # новый герой идёт по плану героя, которым играли до него (или по тому, что сказал игрок)
            self.give_plan(self.run.id, prev)
            self.use_plan(self.plan_of(self.run.id))
            if not initial:
                self.attach_run()
                i18n.say(tr('Новый герой: %s') % core.fmt_ts(ev['ts']), flush=True)
            return
        if ev['type'] == 'session':
            self._session(ev['ts'], initial)
            return
        self.game_words(ev)
        # Глубины бездны и другие зоны внутри боевой зоны помнят, откуда в них вошёл этот герой: маршрут считает их
        # той зоной (core.placed)
        ev = core.with_host(ev, self.run.events, self.side_areas)
        # клик по дереву, которого по правилу игры не могло быть без узлов, «снятых» только в логе (возврат не
        # применили), — перед ним эти узлы снова взяты (core.TreeMend)
        self.run.events.extend(self.run.mend.feed(ev) if self.run.mend else [ev])
        if ev['type'] == 'zone' and ev.get('code') and ev.get('level'):
            self._zone_tags.setdefault(self.run.id, []).append((ev['code'], ev['level'], self.game_tag))
        if not initial:
            self.save_run()
            if ev['type'] == 'filter':
                self.archive_filter(ev)

    def game_words(self, ev):
        """Слова клиента в событии лога — словами игры на языке программы (i18n.SOURCE): название зоны — по её коду,
        класс и Восхождение героя — по слою языка каталога, который знает это слово. Лог пишет их на языке клиента
        игрока, а программа считает на своём языке и переводит на выходе: зона, которую английский клиент назвал
        «Clearfell», на русской странице — «Клирфелл», на немецкой — названием из немецких таблиц игры. Чего данные
        игры не знают (зона новее каталога), остаётся словом лога."""
        cat = self.base_catalog or {}
        if self._words[0] is not cat:
            packs = cat.get('lang') or {}
            src = packs.get(i18n.SOURCE) or {}
            classes = {}
            for pack in packs.values():
                for en, word in (pack.get('heroClasses') or {}).items():
                    if isinstance(word, str) and word:
                        classes.setdefault(word, (src.get('heroClasses') or {}).get(en) or en)
            self._words = (cat, dict(src.get('areas') or {}), classes)
        _, areas, classes = self._words
        if ev.get('type') == 'zone' and areas.get(ev.get('code')):
            ev['name'] = areas[ev['code']]
        elif ev.get('type') == 'level' and ev.get('cls') in classes:
            ev['cls'] = classes[ev['cls']]

    # --- файл фильтра -----------------------------------------------------

    def archive_filter(self, ev):
        """Сохраняет копию только что загруженной версии фильтра, чтобы версии можно было сравнить.

        Игра переписывает файл в момент загрузки, поэтому копия берётся, только если время
        файла совпадает со временем загрузки из лога.
        """
        if not (self.filters_dir and self.archive_dir and ev.get('ok', True) and ev.get('hash')):
            return None
        src = self.filters_dir / ev['id']
        try:
            if abs(src.stat().st_mtime - ev['ts']) > 120:
                return None
            # Та же версия (тот же хеш) уже сохранена — второй копии не нужно.
            if self.archive_dir.is_dir():
                same = sorted(self.archive_dir.glob('%s_*_%s.filter' % (ev['id'], ev['hash'][:8])))
                if same:
                    return same[0]
            name = '%s_%s_%s.filter' % (ev['id'], core.run_id(ev['ts']), ev['hash'][:8])
            dst = self.archive_dir / name
            self.archive_dir.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(src.read_bytes())
            return dst
        except OSError as e:
            i18n.say(tr('Не удалось сохранить версию фильтра: %s') % e, flush=True)
            return None

    def _filter_blocks(self, fid):
        """Разобранный файл текущего фильтра; перечитывается, когда файл изменился."""
        if not (self.filters_dir and fid):
            return None
        path = self.filters_dir / fid
        try:
            key = (str(path), path.stat().st_mtime)
            if key != self._fcache_key:
                self._fcache = filtereval.parse(path)
                self._fcache_key = key
            return self._fcache
        except OSError:
            return None

    def filter_check(self, level=None):
        """Что текущий фильтр сделает с целями плана в зоне такого уровня: {id цели: show / hide / unsure}. Уровень
        называет сборка состояния (core.ground_level: в городе на шаге без боевой зоны — шаг впереди); без него —
        уровень последней боевой зоны."""
        fid, last = core.current_filter_and_level(self.run)
        if level is None:
            level = last
        if self.selected_filter is not None:
            fid = None if self.selected_filter in ('None', '') else self.selected_filter
        blocks = self._filter_blocks(fid)
        if not blocks:
            return {}
        ground = {}
        slots = {s.get('id'): s for s in self.plan.get('slots') or [] if isinstance(s, dict)}
        for g in self.plan['goals']:
            item = self._ground_item(g, level, slots)
            if item is not None:
                ground[g['id']] = filtereval.state(filtereval.verdict(blocks, item))
        return ground

    def _ground_item(self, g, level, slots):
        """Предмет цели, каким он лежал бы на земле в зоне такого уровня, — образец для проверки фильтра. None —
        проверять нечего: предмет здесь не падает (иначе фильтр прокачки, который белое скрывает, «скрывал» бы белые
        базы для карт с первого акта) или о нём сказано не всё.
        Предмет слота, название которого игра знает: базу называет сама цель (gamedata.ground_base) — точное
        название даёт эту базу, общее («Ростовой щит») — ту из баз, что падает на этом уровне; уровень базы и её
        защита — из данных игры; класс — как его называет таблица классов игры (gamedata.filter_class); редкость —
        параметр цели (rarity): не выбрана — проверки нет.
        Прежняя запись образца (probe) читается там, где параметра нет: у цели по стату и у названия не из игры
        («жёлтый щит») — целиком; у предмета без выбранной редкости — её редкость."""
        cat = self.base_catalog
        p = g.get('probe') if isinstance(g.get('probe'), dict) and g['probe'].get('Class') else None
        known, base = gamedata.ground_base(cat, g, gamedata.slot_classes(slots.get(g.get('slot'))), level) if cat else (False, None)
        if not known:
            if not p or (isinstance(p.get('DropLevel'), (int, float)) and level < p['DropLevel']):
                return None
            return filtereval.gear(p['Class'], p.get('Rarity', 'Magic'), level, p.get('BaseType'), DropLevel=p.get('DropLevel'))
        rarity = g.get('rarity') or (p.get('Rarity', 'Magic') if p else None)
        if base is None or rarity not in filtereval.RANK:
            return None
        word = gamedata.filter_class(cat, base.get('class'))
        if not word and p:
            # каталог собран до таблицы классов: слово класса — из прежней записи образца, если она о том же классе
            was = gamedata.fact_index(cat)['bases'].get(p.get('BaseType')) or []
            if not was or any(x.get('class') == base.get('class') for x in was):
                word = p['Class']
        if not word:
            return None
        return filtereval.gear(word, rarity, level, base['name'], DropLevel=base.get('level') or 1,
                               **gamedata.base_defences(base))

    # --- файл забега ------------------------------------------------------

    def _run_path(self, run=None):
        return self.runs_dir / ('%s.json' % (run or self.run).id)

    def attach_run(self, run=None):
        """Подхватывает сказанное о герое забега (без указания — текущего), если оно уже было сохранено. Файл занят — берётся его копия, а новое
        прибавится к нему, когда его отпустят (keepfile, again)."""
        run = run or self.run
        self._read_run(run)
        self.save_run(run)

    def save_run(self, run=None):
        run = run or self.run
        kept = self.kept.get(self._run_path(run))
        if kept is None or kept.run is not run:     # файл этого героя ещё не читали: сказанное прибавится к тому, что в нём
            was, now = (keepfile.dump(self._give_run(x)) for x in (core.Run(run.id, run.started), run))
            self._read_run(run).add(was, now)
        self._keep(self._run_path(run), tr('Не удалось сохранить данные героя: %s'))

    def _read_run(self, run):
        """Сказанное о герое — из его файла в память забега run. Программа этот файл уже ведёт (лог перечитан, к герою вернулись) — не теряется и то,
        что на диск ещё не легло: оно переходит из памяти прежнего забега. -> файл (keepfile.Kept)."""
        def take(saved):
            self._take_run(run, saved)

        def give():
            return self._give_run(run)

        def more():
            return self._run_more(run)
        path = self._run_path(run)
        kept = self.kept.get(path)
        if kept is None:
            kept = self.kept[path] = keepfile.Kept(path, dict, take, give, more=more)
            kept.load()
        else:
            kept.hand(take, give, more)
        kept.run = run
        return kept

    def _take_run(self, run, saved):
        """Сказанное игроком о герое — из файла забега в память. Чего в файле нет или что записано не так — пусто."""
        def rows(key):
            return [x for x in (saved.get(key) if isinstance(saved.get(key), list) else ()) if isinstance(x, dict)]

        def pairs(key):
            return {k: x for k, x in (saved.get(key) if isinstance(saved.get(key), dict) else {}).items() if isinstance(k, str)}

        def number(x, *kinds):
            return isinstance(x, kinds or (int, float)) and not isinstance(x, bool)
        run.marks = [m for m in rows('marks') if 'goal' in m and m.get('status') in (0, 1, 2)]
        run.moves = [m for m in rows('moves') if 'step' in m and 'ts' in m]
        run.hold = [h for h in rows('hold') if number(h.get('ts')) and isinstance(h.get('on'), bool)]
        run.worn = {k: e for k, e in pairs('worn').items()
                    if isinstance(e, dict) and isinstance(e.get('item'), dict) and isinstance(e['item'].get('mods'), list)}
        # надетое — разобрано тем каталогом и тем разбором, что сейчас: аффикс, которого прежняя программа не знала
        # (тройной «Верный» на доспехе), узнаётся и у вещи, надетой раньше
        for e in run.worn.values():
            try:
                itemcopy.identify(self.catalog, e['item'])
            except (KeyError, TypeError, ValueError, AttributeError):
                pass
        run.picks = {k: a for k, a in pairs('picks').items() if a in wearcheck.ATTRS}
        run.off = {k: t for k, t in pairs('off').items() if number(t)}
        # сколько гнёзд под камни поддержки открыто у камня умения (сферы златокузнеца): умение -> число
        run.gem_sockets = {k: n for k, n in pairs('gemSockets').items() if number(n, int) and 2 <= n <= core.MAX_SOCKETS}
        # когда игрок это сказал: у умения от предмета в счёт, только пока надет тот же предмет (core: sockets_of)
        run.gem_sockets_at = {k: t for k, t in pairs('gemSocketsAt').items() if number(t)}
        # уровень камня умения в гнезде мета-умения (говорит игрок): цель камня -> уровень
        run.socket_gem_levels = {k: n for k, n in pairs('socketGemLevels').items() if number(n, int) and 1 <= n <= 40}
        # камни поддержки, которые игрок вставил в умение от предмета, когда умения нет в плане: [{ts, skill, support}]
        run.sockets = [dict(x, support=gamedata.title_now(self.catalog, x['support'])) for x in rows('sockets')
                       if isinstance(x.get('skill'), str) and isinstance(x.get('support'), str) and number(x.get('ts'))]

    @staticmethod
    def _give_run(run):
        """Сказанное игроком о герое — для файла забега."""
        return {
            'id': run.id,
            'started': run.started,
            'startedText': core.fmt_ts(run.started),
            'marks': run.marks,
            'moves': run.moves,
            # пауза игрока: «Пауза» / «Продолжить» на странице — [{'ts', 'on'}]
            'hold': run.hold,
            # Надетые вещи целиком — как их скопировал и подтвердил «надеть» игрок (herostats.py).
            'worn': run.worn,
            # что игрок взял в узлах «Характеристика» не по плану: узел -> атрибут
            'picks': run.picks,
            # умения, которые игрок снял сам (кнопка «Снять» на шаге «Снять» или в «Опаздываю»): цель -> когда
            'off': getattr(run, 'off', None) or {},
            # сколько гнёзд под камни поддержки открыто у камня умения (сферы златокузнеца): умение -> число
            'gemSockets': getattr(run, 'gem_sockets', None) or {},
            # когда игрок сказал число гнёзд: умение -> время (у умения от предмета гнёзда от сферы — у предмета)
            'gemSocketsAt': getattr(run, 'gem_sockets_at', None) or {},
            # уровень камня умения в гнезде мета-умения: цель камня -> уровень (предел уровня врагов — core.caps)
            'socketGemLevels': getattr(run, 'socket_gem_levels', None) or {},
            # камни поддержки в умении от предмета, которого нет в плане: [{ts, skill, support}] (core: itemSkills)
            'sockets': getattr(run, 'sockets', None) or [],
        }

    def _run_more(self, run):
        """Остальное в файле забега: события лога и план героя на момент сохранения — при разборе видно, по какому плану и с какой его версией шёл
        забег (planId — папка плана в библиотеке; '' — программа работала с одним планом)."""
        # план этого героя: у текущего — действующий, у другого (покинутый при смене героя) — его собственный
        book = self.active if run is self.run or not self.plans_dir else (self.book_for(self.plan_of(run.id)) or self.active)
        return {'events': run.events, 'planId': book.id, 'plan': book.plan}

    # --- несколько забегов ------------------------------------------------

    def _claims_path(self):
        return self.runs_dir / 'switches.json'

    def _take_claims(self, saved):
        """Слова игрока «с этого входа в игру идёт забег X» — они переживают перезапуск."""
        self.claims = {}
        for c in saved:
            if not isinstance(c, dict) or not isinstance(c.get('run'), str):
                continue
            ts = c.get('ts')
            if isinstance(ts, (int, float)) and not isinstance(ts, bool):
                self.claims[float(ts)] = c['run']

    def _give_claims(self):
        return [{'ts': ts, 'at': core.fmt_ts(ts), 'run': rid} for ts, rid in sorted(self.claims.items())]

    def _late_claims(self):
        """switches.json был занят, а теперь прочитан: кем играли, известно лишь теперь — лог читается заново."""
        left = self.run.id
        self.replay()
        if self.run.id != left and left in self.runs:
            self.attach_run(self.runs[left])

    def save_claims(self):
        return self._keep(self._claims_path(), tr('Не удалось записать смену героя: %s'))

    def _gone_path(self):
        return self.runs_dir / 'gone.json'

    def _take_gone(self, saved):
        """Слова игрока «героя этого забега больше нет» — они переживают перезапуск."""
        self.gone = {c['run'] for c in saved if isinstance(c, dict) and isinstance(c.get('run'), str)}

    def _give_gone(self):
        return [{'run': r} for r in sorted(self.gone)]

    def mark_gone(self, req):
        """Игрок говорит о герое забега: его больше нет ({'run': id, 'on': true}) — или: он есть (on: false).
        Лог об удалённом герое молчит, а о гибели говорит не всегда (герой погиб, когда программа лог
        не читала). Текущему забегу такое сказать нельзя: им сейчас играют."""
        rid, on = str(req.get('run')), bool(req.get('on'))
        if rid not in self.runs or (on and rid == self.run.id) or on == (rid in self.gone):
            return False
        before = set(self.gone)
        (self.gone.add if on else self.gone.discard)(rid)
        if not self._keep(self._gone_path(), tr('Не удалось записать пометку героя: %s')):
            self.gone = before
            return False
        self._bump()
        return True

    # --- атлас лиги -------------------------------------------------------
    # Дерево атласа — общее у всех героев одной лиги учётной записи: новый герой получает его открытым.
    # Лог пишет только клики и лигу не называет. Чей атлас продолжает герой, программа узнаёт по правилу игры
    # (узел берут только рядом со взятым): клики героя сходятся только поверх кликов одного атласа. Когда лог
    # этого не решает, говорит игрок — одним словом на героя; его слово важнее лога. Взятое до героя — клики тех
    # героев из того же лога. Узлы, взятые до начала лога, игрок отмечает на карте сам.

    def _atlas_words_path(self):
        return self.runs_dir / 'atlas.json'

    def _take_atlas_words(self, saved):
        """Слова игрока об атласах — они переживают перезапуск."""
        self.atlas_links, self.atlas_had = {}, {}
        links, had = saved.get('from'), saved.get('had')
        for rid, src in (links if isinstance(links, dict) else {}).items():
            if isinstance(rid, str) and isinstance(src, str) and src != rid:
                self.atlas_links[rid] = src
        for rid, nodes in (had if isinstance(had, dict) else {}).items():
            if isinstance(rid, str) and isinstance(nodes, list):
                nodes = list(dict.fromkeys(n for n in nodes if isinstance(n, str)))
                if nodes:
                    self.atlas_had[rid] = nodes

    def _give_atlas_words(self):
        return {
            # забег -> забег героя, чей атлас продолжает его герой (та же лига), или '' — атлас новый
            'from': dict(sorted(self.atlas_links.items())),
            # забег -> узлы атласа, которые игрок отметил взятыми до лога
            'had': {rid: nodes for rid, nodes in sorted(self.atlas_had.items()) if nodes},
        }

    def save_atlas_words(self):
        return self._keep(self._atlas_words_path(), tr('Не удалось записать слово об атласе: %s'))

    def _atlas_state(self):
        """Атлас героя, которым играют сейчас, и атласы, из которых он может выбирать.

        Клики — по героям, которые их сделали (core.atlas_lives: по строкам лога с именем героя, до его гибели), а не
        по забегам. Кто с кем в одном атласе — слово игрока, а без слова — правило игры: клики героя сходятся только
        поверх кликов одного атласа (core.atlas_groups). Так программа сама узнаёт, чей атлас продолжает герой, как
        только он взял узел рядом с чужим; спрашивает — когда лог этого не решает.

        Слово игрока хранится по забегам (runs/atlas.json): забег, которым играли, -> забег героя, чей атлас он
        продолжает. Забег здесь — его герой (жизнь, run_life). Слово прежних версий называло забег, в котором тот
        герой кликал, — оно читается как герой, чьих кликов в том забеге больше всех.

        Считается заново, когда меняется лог, герой, которым играют, или слово игрока."""
        geo = self.tree_geo('atlas')
        sign = (self.run.id, len(self.runs), sum(len(r.events) for r in self.runs.values()), geo is not None,
                json.dumps([self.atlas_links, self.atlas_had], sort_keys=True))
        if self._astate and self._astate[0] == sign:
            return self._astate[1]
        lives, run_life = core.atlas_lives([(rid, run.events) for rid, run in self.runs.items()])
        g = {'near': geo['near'] if geo else None,
             'roots': {i for i, k in geo['kind'].items() if k == treegeo.START} if geo else (),
             'names': geo['name'] if geo else {}}

        def life(rid):
            return run_life.get(rid) or rid

        def target(rid):
            """Чей атлас называет слово «как у героя rid»."""
            if rid in lives and lives[rid]['clicks']:
                return rid
            here = {}
            for lid, x in lives.items():
                here[lid] = sum(1 for c in x['clicks'] if c['in'] == rid)
            best = max(here, key=here.get) if here else None
            return best if best and here[best] else life(rid)

        words = {}
        for a, b in self.atlas_links.items():
            src, dst = life(a), (target(b) if b else '')
            if dst != src:
                words[src] = dst
        marks = {}
        for rid, nodes in self.atlas_had.items():
            got = marks.setdefault(life(rid), [])
            got.extend(n for n in nodes if n not in got)
        cur = life(self.run.id)
        full = core.atlas_groups(lives, words, g, marks)
        alone = core.atlas_groups(lives, words, g, marks, skip=cur)
        mine = full['of'].get(cur, cur)

        def first(x):
            return lives[x]['clicks'][0]['ts'] if x in lives and lives[x]['clicks'] else float('inf')
        group = sorted({x for x, r in full['of'].items() if r == mine} | {cur}, key=first)
        own = lives[cur]['clicks'] if cur in lives else None
        league = dict(g, own=own, clicks=[c for x in group if x != cur and x in lives for c in lives[x]['clicks']],
                      marks=[n for x in group for n in marks.get(x, [])])
        # Из каких атласов выбирает герой: атласы, сложенные без его слова и без его кликов. У каждого — герои, которые
        # в нём кликали; fit — клики героя сами по себе не сходятся, а поверх этого атласа сходятся.
        gaps = core.atlas_gaps(own, [], g, marks.get(cur, ())) if own else 0
        mine_alone = alone['of'].get(cur, cur)
        atlases = {}
        for x in lives:
            if lives[x]['clicks'] and alone['of'].get(x, x) != mine_alone:
                atlases.setdefault(alone['of'].get(x, x), []).append(x)
        offers = []
        for root, members in atlases.items():
            members.sort(key=first)
            clicks = [c for x in members for c in lives[x]['clicks']]
            mk = [n for x, r in alone['of'].items() if r == root for n in marks.get(x, [])]
            last = max(clicks, key=lambda c: c['ts'])
            offers.append({'run': last['run'], 'names': [i18n.Raw(lives[x]['name']) for x in members],
                           'nodes': len(core.atlas_fold([], {'clicks': clicks, 'marks': mk})['taken']),
                           'last': last['ts'], 'on': all(full['of'].get(x) == mine for x in members),
                           'fit': bool(gaps) and not core.atlas_gaps(own, clicks, g, mk + marks.get(cur, []))})
        offers.sort(key=lambda o: (not o['fit'], -o['last']))
        state = {
            'lives': lives, 'cur': cur, 'life': life, 'target': target, 'group': set(group), 'league': league,
            # чей атлас продолжает герой: слово игрока (id героя, '' — атлас новый, None — слова нет) и как это узнано —
            # 'word' (слово), 'log' (правило игры), None (не узнано); with — герои того же атласа, кликавшие до него
            'from': words.get(cur), 'how': full['how'].get(cur),
            'with': [i18n.Raw(lives[x]['name']) for x in group if x != cur and x in lives and lives[x]['clicks']],
            # о герое сказано: его слово или слово героя, который продолжил его атлас
            'told': cur in words or any(w == cur for x, w in words.items() if x != cur),
            'offers': offers,
        }
        self._astate = (sign, state)
        return state

    def atlas_league(self):
        """Что было в атласе до героя текущего забега (core.atlas_fold): свои клики героя (own — по строкам лога с его
        именем), клики героев того же атласа и отметки игрока; данные атласа — для проверки «взят не рядом со взятым»."""
        return self._atlas_state()['league']

    def atlas_offers(self):
        """Чей атлас может продолжать герой текущего забега: по одному на атлас (герои, связанные словом игрока или
        правилом игры, — один атлас); первым — тот, к которому примыкают клики героя, дальше свежие. run — герой,
        кликавший в нём последним (его и запоминает слово игрока); names — герои атласа по порядку; nodes — сколько
        узлов взято; on — его продолжает герой сейчас; fit — клики героя сходятся только поверх этого атласа."""
        return self._atlas_state()['offers']

    def atlas_answer(self, req):
        """Игрок говорит, чей атлас у героя текущего забега: {'run': id} — тот же, что у героя id (та же лига; id —
        забег, где этот герой начат, как у предложений atlas_offers), или {'run': ''} — атлас новый. Слово важнее
        лога: им же игрок поправляет программу, если она узнала атлас по логу неверно."""
        rid = req.get('run')
        st = self._atlas_state()
        if not (rid == '' or (isinstance(rid, str) and rid != self.run.id and (rid in self.runs or rid in st['lives'])
                              and st['target'](rid) != st['cur'])):
            return False
        before = dict(self.atlas_links)
        self.atlas_links[self.run.id] = rid
        if not self.save_atlas_words():
            self.atlas_links = before
            return False
        self._bump()
        return True

    def atlas_mark(self, req):
        """Игрок отмечает узел атласа взятым до лога ({'node': id, 'on': true}) — или снимает отметку (on: false;
        снимается у всех забегов того же атласа). Отметка — слово игрока, не лог: страница рисует её иначе."""
        geo = self.tree_geo('atlas')
        node, on = req.get('node'), bool(req.get('on'))
        if not geo or not isinstance(node, str) or geo['kind'].get(node) in (None, treegeo.START):
            return False
        before = {rid: list(nodes) for rid, nodes in self.atlas_had.items()}
        st = self._atlas_state()
        if on:
            if node in st['league']['marks']:
                return False
            self.atlas_had.setdefault(self.run.id, []).append(node)
        else:
            hit = [rid for rid, nodes in self.atlas_had.items() if node in nodes and st['life'](rid) in st['group']]
            if not hit:
                return False
            for rid in hit:
                self.atlas_had[rid] = [n for n in self.atlas_had[rid] if n != node]
        if not self.save_atlas_words():
            self.atlas_had = before
            return False
        self._bump()
        return True

    def switch_run(self, rid):
        """Игрок говорит: сейчас играю героем забега rid.

        Действует с последнего экрана выбора персонажа, а не с момента нажатия: всё, что герой успел
        сделать после входа, переходит в его забег и уходит из того, куда попало по ошибке. Новый герой
        (первая зона на 1 уровне) по-прежнему начинает свой забег сам.
        """
        if rid not in self.runs or rid == self.run.id or self.session_ts is None:
            return False
        if next(r['fate'] for r in self.run_list() if r['id'] == rid) != 'alive':
            return False        # погибшим или удалённым героем играть нельзя
        left = self.run.id
        before = dict(self.claims)
        self.claims[self.session_ts] = rid
        if not self.save_claims():
            self.claims = before
            return False
        self.replay()
        if self.run.id != rid:
            # В этой сессии создан новый герой — она его, а не выбранного забега: слово не принято.
            self.claims = before
            self.save_claims()
            self.replay()
            self._bump()
            return False
        # Журнал покинутого забега тоже переписывается: чужие события из него ушли, отметки остались.
        if left in self.runs:
            self.attach_run(self.runs[left])
        i18n.say(tr('Снова тот же герой: %s') % core.fmt_ts(self.run.started), flush=True)
        self._bump()
        return True

    def run_list(self):
        """Забеги из лога для списка на странице: чей, когда начат, докуда дошёл и можно ли им играть.

        Играть нельзя погибшим героем (в лиге «Хардкор» гибель окончательна) и удалённым: имя героя
        в игре занято, пока герой есть, поэтому забег, чьё имя носит более новый забег, — герой,
        которого уже удалили. О герое, про которого лог ничего такого не сказал, это говорит игрок
        (mark_gone): у такого забега byHand — пометку можно снять.
        """
        out = []
        for run in self.runs.values():
            n = len(run.events)
            got = self._sums.get(run.id)
            if not got or got[0] != n:
                zone = cls = name = None
                level, deaths = 1, []
                for e in run.events:
                    if e['type'] == 'zone':
                        zone = e['name']
                    elif e['type'] == 'level':
                        # имя — по первой строке об уровне: если этим забегом по ошибке «поиграл»
                        # другой герой (забыли переключить), его имя забегу не достанется
                        level, cls, name = e['level'], e['cls'], name or e.get('name')
                    elif e['type'] == 'death':
                        deaths.append(e)
                # гибель считается, если это гибель героя забега (имя совпало или ещё неизвестно)
                died = [d for d in deaths if not name or not d.get('name') or d['name'] == name]
                last = run.events[-1]['ts'] if run.events else run.started
                # имя героя дал игрок: на странице на другом языке оно не переводится, даже если совпало со словом игры
                got = (n, {'id': run.id, 'started': run.started, 'name': i18n.Raw(name) if name else name, 'level': level, 'cls': cls,
                           'zone': zone, 'last': last, 'died': died[-1]['ts'] if died else None,
                           # сколько забег занял чистого времени — по нему сравнивают забеги между собой: у погибшего —
                           # до гибели (что лог писал после неё — уже не эта игра); паузы героя, которым сейчас не
                           # играют, — из его файла (review_run). Так же время героя считает «Разбор».
                           'spent': core.clean_time(run.events, run.started, died[0]['ts'] if died else last,
                                                    (self.review_run(run.id) or run).hold)})
                if self._run_times.get(run.id, (0,))[0] is not None:       # None — файл героя занят: паузы спросим ещё раз
                    self._sums[run.id] = got
            row = dict(got[1], current=run is self.run)
            if row['current'] and not row['died']:
                # текущий забег ещё идёт: его время — на сейчас
                row['spent'] = core.clean_time(run.events, run.started, time.time(), run.hold)
            out.append(row)
        newest = {}
        for row in out:
            if row['name']:
                newest[row['name']] = row['id']
        ids = [p['id'] for p in self.library()] if self.plans_dir else []
        for row in out:
            said = row['id'] in self.gone and not row['current']
            row['fate'] = ('dead' if row['died'] else
                           'gone' if said or (row['name'] and newest[row['name']] != row['id']) else 'alive')
            if said and not row['died']:
                row['byHand'] = True
            if self.plans_dir:
                # по какому плану идёт герой; '' — его план из библиотеки убран (так бывает только у погибших)
                rec = self.run_plans.get(row['id'])
                row['plan'] = '' if rec and rec['plan'] not in ids else self.plan_of(row['id'], ids)
        return out

    # --- разбор времени героя (режим «Разбор») ----------------------------
    # Куда ушло время героя — по шагам его плана и по месту: зоны шага, город, вне маршрута (review.py). Разбирать
    # можно любого героя из лога, и погибшего: его события — в логе, а нажатия «Шаг пройден» и паузы — в его файле.
    # Это только чтение: героя, которым играют, план и файлы забегов разбор не меняет.

    def review_run(self, rid):
        """Забег героя rid для разбора (None — такого нет): события — из лога, как у всей программы; нажатия «Шаг
        пройден» и паузы героя, которым сейчас не играют, — из его файла (в памяти они только у текущего). Файла нет
        (герой играл, когда программа не работала) — нажатий и пауз у него нет. Файл занят — берётся его копия, а в следующий раз он читается снова."""
        run = self.runs.get(rid)
        if run is None or run is self.run:
            return run
        path = self._run_path(run)
        try:
            mtime = path.stat().st_mtime
        except OSError:
            return run
        hit = self._run_times.get(rid)
        if not hit or hit[0] != mtime:
            def timed(x):
                return isinstance(x, dict) and isinstance(x.get('ts'), (int, float)) and not isinstance(x.get('ts'), bool)
            moves, hold = run.moves, run.hold
            saved, sure = keepfile.peek(path, dict)
            if saved is not None:
                moves, hold = ([x for x in saved.get(key) if timed(x)] if isinstance(saved.get(key), list) else [] for key in ('moves', 'hold'))
                moves, hold = [m for m in moves if 'step' in m], [h for h in hold if isinstance(h.get('on'), bool)]
            hit = self._run_times[rid] = (mtime if sure else None, (moves, hold))
        copy = core.Run(run.id, run.started)
        copy.events, (copy.moves, copy.hold) = run.events, hit[1]
        return copy

    def review_of(self, rid, book, part='all'):
        """Разбор времени героя rid по плану книги book — для страницы (review.page) и кто он: id, name, cls, asc
        (словами клиента), level, started, fate — 'dead' (погиб), 'now' (им играют) или 'left' (им больше не играют).
        part — какая часть игры героя (review.PARTS): вся, кампания или карты. None — такого героя нет. Считается
        заново, когда у героя прибавилось событий, нажатий или пауз либо изменился план; у героя, которым играют, —
        каждый раз: его время идёт."""
        run = self.review_run(rid)
        if run is None:
            return None
        end, dead = review.end_of(run)
        current = self.runs.get(rid) is self.run
        live = current and not dead
        stamp = (len(run.events), len(run.moves), len(run.hold), repr(book.mtime))
        hit = self._reviews.get((rid, book.id, part))
        if hit and hit[0] == stamp and not live:
            return hit[1]
        now = time.time() if live else end
        v = core.derive(book.plan, run, now or 0, own_level=self.own_level, zone_levels=self.zone_levels,
                        hand_rules=self.hand_rules(run, book.plan))
        data = review.page(review.split(book.plan, run, v['posLog'], now if live else None, part), self.variants)
        hero = v['hero']
        cls, asc = self.hero_words(hero)
        data.update({'id': rid, 'name': i18n.Raw(hero['name']) if hero.get('name') else None, 'cls': cls, 'asc': asc,
                     'level': hero.get('level'), 'started': run.started,
                     'fate': 'dead' if dead else 'now' if current else 'left'})
        if not live:
            self._reviews[(rid, book.id, part)] = (stamp, data)
        return data

    @staticmethod
    def review_pick(rows, hero=None, last=None, since=None):
        """Чей разбор показать (id забега; None — героев нет). rows — герои (run_list). Герой назван (его выбрали в
        списке; страница обновляет того, кого уже показывает) — он. Иначе — герой, которым играют: разбор открывают
        посмотреть на свою игру, и не только после гибели. Страница говорит, кого показывала в прошлый раз (last) и
        когда (since): пока с тех пор никто не играл, остаётся прежний — выбранного в списке героя не сбивает уход на
        другую страницу и обратно. Героя, которым играют, нет — тот, кем играли последним."""
        ids = {r['id'] for r in rows}
        if hero in ids:
            return hero
        played = max((r.get('last') or 0 for r in rows), default=0)
        if last in ids and since is not None and played <= since:
            return last
        cur = next((r['id'] for r in rows if r.get('current')), None)
        return cur or (max(rows, key=lambda r: r.get('last') or r.get('started') or 0)['id'] if rows else None)

    def restarts_view(self):
        """Где карты начинали заново — по всем героям лога (core.restarts): {'heroes' — сколько героев в счёте,
        'rows': [{'n' — зона, 'came' — сколько героев в ней было, 'who' — сколько из них начинали её заново, 'q' —
        сколько раз, 'lost' — секунд в брошенных копиях}]} — только зоны, которые начинали заново; сначала те, где
        ушло больше времени. Время героя кончается его гибелью; паузы героя, которым не играют, — из его файла.
        Считается заново, когда у героев прибавилось событий."""
        stamp = (len(self.runs), sum(len(r.events) for r in self.runs.values()))
        if self._again and self._again[0] == stamp:
            return self._again[1]
        zones, heroes = {}, 0
        for rid in list(self.runs):
            run = self.review_run(rid)
            end = review.end_of(run)[0]
            if not end:
                continue
            heroes += 1
            for code, rec in core.restarts(run.events, run.hold, run.started, end).items():
                z = zones.setdefault(code, {'n': review.zone_word(rec['name'], code, self.variants), 'came': 0, 'who': 0, 'q': 0,
                                            'lost': 0})
                z['came'] += 1
                z['who'] += 1 if rec['again'] else 0
                z['q'] += rec['again']
                z['lost'] += rec['lost']
        rows = sorted((dict(z, lost=int(round(z['lost']))) for z in zones.values() if z['q']),
                      key=lambda z: (-z['lost'], -z['q'], z['n']))
        data = {'heroes': heroes, 'rows': rows}
        self._again = (stamp, data)
        return data

    # С кем сравнивать героя: до стольких героев сразу (на странице — медиана их времени по каждому шагу)
    REVIEW_BASES = 5

    def review_view(self, hero=None, base=None, last=None, since=None, part='all'):
        """Данные режима «Разбор»: {'plans', 'runs' — планы и герои для шапки и списка героев (как у /api/plans);
        'pick' — чей разбор показан (review_pick); 'plan': {id, title} — по какому плану он посчитан: план этого героя
        из библиотеки, как он есть сейчас; 'part' — какая часть игры разобрана (review.PARTS: вся, кампания или карты;
        у каждого героя — по его собственному первому выходу на карты); 'hero' — разбор (review_of); 'bases' — с кем
        сравнивать: разборы героев base (список id или строка через запятую; сам герой, повторы и неизвестные — не в
        счёт, не больше REVIEW_BASES) по ТОМУ ЖЕ плану (иначе шаги героев не сопоставить), у каждого ownPlan — название
        его собственного плана, если тот другой; 'base' — первый из них (None — сравнивают с целями плана); 'again' —
        где карты начинали заново, по всем героям (restarts_view); 'error' — расчёт не удался (тогда hero — None)}."""
        part = part if part in review.PARTS else 'all'
        rows = self.run_list()
        out = {'plans': self.plans_view(rows), 'runs': rows, 'pick': self.review_pick(rows, hero, last, since),
               'plan': None, 'part': part, 'hero': None, 'base': None, 'bases': [], 'again': None, 'error': None}
        rid = out['pick']
        if rid is None:
            return out
        try:
            book = (self.book_for(self.plan_of(rid)) if self.plans_dir else None) or self.active
            out['plan'] = {'id': book.id, 'title': i18n.Raw(book.plan.get('title') or '')}
            out['hero'] = self.review_of(rid, book, part)
            asked = base if isinstance(base, (list, tuple)) else str(base or '').split(',')
            for bid in dict.fromkeys(x.strip() for x in asked if x and x.strip()):
                if bid == rid or len(out['bases']) >= self.REVIEW_BASES:
                    continue
                other = self.review_of(bid, book, part)
                if other is None:
                    continue
                own = self.plan_of(bid) if self.plans_dir else book.id
                if own != book.id:
                    title = next((p['title'] for p in self.library() if p['id'] == own), '')
                    other = dict(other, ownPlan=i18n.Raw(title))
                out['bases'].append(other)
            out['base'] = out['bases'][0] if out['bases'] else None
            out['again'] = self.restarts_view()
        except Exception as e:   # noqa: BLE001 — странный лог давнего героя не должен ронять страницу
            out['hero'] = out['base'] = None
            out['bases'] = []
            out['error'] = faults.why(e, 'review not counted')
        return out

    # --- отметки ----------------------------------------------------------

    def _context(self):
        zones = [e for e in self.run.events if e['type'] == 'zone']
        levels = [e for e in self.run.events if e['type'] == 'level']
        cur = zones[-1] if zones else None
        return {
            'zone': cur['code'] if cur else None,
            'zoneName': cur['name'] if cur else None,
            'heroLevel': levels[-1]['level'] if levels else 1,
        }

    def _status(self, goal_id):
        st = 0
        for m in self.run.marks:
            if m['goal'] == goal_id:
                st = m['status']
        return st

    def _renews(self, goal_id, status):
        """Отметка «вставлен» камня поддержки в умении, которое даёт предмет или узел восхождения, пишется заново и при той
        же записанной: такой камень стоит, только если его отметили, когда предмет уже был надет (core.mark_of), — надели
        предмет снова, и прежняя отметка не в счёт, а страница показывает «нет»."""
        if status != 2:
            return False
        goals = {g['id']: g for g in self.plan.get('goals') or () if isinstance(g, dict) and g.get('id')}
        g = goals.get(goal_id) or {}
        skill = goals.get(g.get('for')) or {}
        return g.get('part') != 'level' and bool(skill.get('fromItem') or skill.get('fromNode'))

    def _put(self, goal_id, status):
        """Дописывает отметку в журнал, если она что-то меняет. Не сохраняет и не оповещает."""
        if self._status(goal_id) == status and not self._renews(goal_id, status):
            return False
        rec = {'ts': time.time(), 'goal': goal_id, 'status': status}
        rec.update(self._context())
        self.run.marks.append(rec)
        return True

    def mark(self, goal_id, status):
        if status not in (0, 1, 2) or isinstance(status, bool):
            return False
        if goal_id not in {g['id'] for g in self.plan['goals']}:
            return False
        if self._put(goal_id, status):
            self.save_run()
            self._bump()
        return True

    def set_rung(self, req):
        """Ставит лесенку на выбранную ступень одним действием — выбор уровня камня из списка.

        chain — ступени лесенки по порядку, to — ступень, которая теперь есть (None — ни одной:
        остаётся стартовый уровень). Отметки выше неё снимаются, иначе уровень не опустить: побеждает
        самая высокая отметка. take — заодно отметить само умение (камня не было), drop — снять его.
        """
        ids = {g['id'] for g in self.plan['goals']}
        chain, to = req.get('chain'), req.get('to')
        take, drop = req.get('take'), req.get('drop')
        def known(x):
            return isinstance(x, str) and x in ids

        if not isinstance(chain, list) or not chain or len(chain) > 64 or not all(known(c) for c in chain):
            return False
        if to is not None and not (isinstance(to, str) and to in chain):
            return False
        if take is not None and not (isinstance(take, dict) and known(take.get('goal'))
                                     and take.get('status') in (1, 2) and not isinstance(take.get('status'), bool)):
            return False
        if drop is not None and not known(drop):
            return False
        changed = False
        if take:
            changed = self._put(take['goal'], take['status']) or changed
        for gid in (chain[chain.index(to) + 1:] if to is not None else chain):
            changed = self._put(gid, 0) or changed
        if to is not None:
            changed = self._put(to, 2) or changed
        if drop:
            changed = self._put(drop, 0) or changed
        if changed:
            self.save_run()
            self._bump()
        return True

    # --- вещь из буфера обмена --------------------------------------------

    def bring_copy(self, text, key=False, at=None, cursor=None):
        """К1(36): копия из буфера (сторож) или клавишей «Сравнить / Надеть» (key — hotkey_item) — командой в очередь с
        ответом (Commands.call): отметка «ввод идёт» стоит ДО ожидания замка — пока копия ждёт замок, окна не начинают
        тяжёлый счёт и не отправляют ответ о прежней копии (_events, _input_gate); снимается под замком после приёма —
        окна, увидев её пустой, видят уже новый ключ копии; все ждущие будятся. at, cursor — время и курсор нажатия (у
        предмета, который копировали). Сторож буфера и клавиша кладут копию в очередь без ожидания (serve, f2_press).
        -> то, что вернул take_copy / hotkey_item."""
        return self.commands.call('copy', lambda: self.hotkey_item(text, now=at, cursor=cursor) if key
                                  else self.take_copy(text, ts=at, cursor=cursor))

    def input_coming(self):
        """К1(36), шаг 2: несёт ли ввод другой поток — команда в очереди или применяется (отметка потока команд,
        Commands); сам поток команд своих отметок не видит."""
        me = threading.get_ident()
        return any(t != me for t in self._carriers)

    def _input_gate(self):
        """К1(36), шаг 2: под замком — ввод, что несёт другой поток (команда в очереди), ждёт замок: тяжёлый счёт не
        начинать, уступить замок ожиданием на условии, пока команды не применят (поток команд будит всех). Ждать не
        дольше COPY_HOLD."""
        self.cond.wait_for(lambda: not self.input_coming(), timeout=COPY_HOLD)

    def take_copy(self, text, ts=None, cursor=None):
        """Игрок скопировал вещь в игре: запоминаем её (только в памяти) и показываем против слота.
        Сама копия ничего не отмечает: где вещь лежит, из текста не узнать."""
        item = itemcopy.parse(text)
        if item is None:
            return False
        itemcopy.identify(self.catalog, item)     # база и семейства аффиксов — по каталогу данных игры
        said = wearcheck.heard(self.catalog, item)
        item = self.known_mods(item)
        item['at'] = ts if ts is not None else time.time()
        # где курсор: копию делают, наведя его на предмет, — на этой высоте встанет окно ответа поверх игры
        src = self.clip_source
        # курсор нажатия (cursor: клавиша и сторож буфера берут его в миг нажатия — команда может ждать в очереди, а
        # курсор за это время уйти); не дали — где курсор сейчас
        if cursor is not None:
            self.copy_cursor = (item['at'], cursor)
        else:
            self.copy_cursor = (item['at'], src.cursor()) if src is not None and hasattr(src, 'cursor') else None
        # Путевой камень — не вещь для слота: на него страница отвечает своим окном «идти / не идти»,
        # а вещь, которая сейчас сравнивается со слотом, остаётся на месте.
        stone = waystone.read(self.catalog, item)
        self._copy_mono = time.monotonic()        # задание 36: отсрочка тяжёлого счёта — от этой минуты
        if stone is not None:
            stone['at'] = item['at']
            self.way = stone
            self._bump(copy=True)
            return True
        self.copied = item
        self.copied_raw = _plain(text)
        # сравнение и ответ о ресурсе сами уходят со страницы: на предмет посмотрели и решили — окно больше не отвлекает
        self.copy_until = item['at'] + COPY_SECONDS
        res = invest.read(self.catalog, item)
        if res is not None:
            # ресурс (сфера, сущность, руна, камень) — не вещь для слота: окно отвечает, куда его вложить (_res_view), а предмет
            # на «Верстаке» остаётся
            item['res'] = dict(res, at=item['at'])
            self._bump(copy=True)
            gctune.after_copy(self)
            return True
        self.desk = item
        # задание 8: копия — тот же предмет, что записан надетым, а строка дарованного умения у неё другая (игра пишет
        # текущий уровень умения: он растёт и падает вместе с героем) — запись надетого берёт свежий предмет сразу («Игра»
        # видит свежий уровень с ответом окна), в файл забега — когда ответ окна уйдёт
        if self.fresh_grants(item):
            self._grants_due = self.run
        # копия сказала о характеристиках героя то, чего счёт не знал, — герой уже другой, и у «Крафта» тоже
        self._bump(copy=not self._hear(said))
        gctune.after_copy(self)
        return True

    def _hear(self, said):
        """Запомнить, что скопированный предмет сказал о характеристиках героя (said — wearcheck.heard), к сказанному прежде; новое слово вернее
        старого. True — счёт этого не знал."""
        if said is None:
            return False
        was = self._heard_now() or {'least': {}, 'most': {}}
        least, most = dict(was['least']), dict(was['most'])
        for a, n in said['least'].items():
            least[a] = max(n, least.get(a, 0))
            if most.get(a, n + 1) <= n:
                del most[a]
        for a, n in said['most'].items():
            most[a] = min(n, most.get(a, n))
            if least.get(a, 0) >= n:
                del least[a]
        self.heard = {'hero': self._heard_hero(), 'least': least, 'most': most}
        if (least, most) == (was['least'], was['most']):
            return False
        known = next((c['state']['b']['attrs'] for c in self._copy_ctx.values() if c.get('state')), None)
        return known is None or any(n > known[a]['lo'] for a, n in least.items()) or any(
            known[a]['hi'] is None or known[a]['hi'] >= n for a, n in most.items())

    def _heard_hero(self):
        """О каком герое слово игры: забег, сколько раз тронуто дерево и что надето (предмет изменили крафтом — запись другая)."""
        run = self.run
        return run.id, sum(e.get('type') == 'passive' for e in run.events), {k: (e.get('at'), id(e.get('item'))) for k, e in run.worn.items()}

    def _heard_now(self):
        """Слово игры о характеристиках нынешнего героя (_hear); None — его нет, или с тех пор герой другой: надел, снял, взял или вернул узел."""
        return self.heard if self.heard is not None and self.heard['hero'] == self._heard_hero() else None

    def known_mods(self, item):
        """Простая копия (Ctrl+C) предмета, который программа уже знает по подробной — он надет или лежит на «Верстаке»:
        свойства — оттуда, со сторонами, ступенями и пределами броска, остальное — из новой копии. Иначе окно не узнало бы
        надетое, а запись его обеднела бы (fresh_grants). Прочая копия — какая есть."""
        if item.get('advanced'):
            return item
        seen = [self.desk] + [(e or {}).get('item') for e in self.run.worn.values()]
        had = next((x for x in seen if x and x.get('advanced') and itemcopy.same_item(x, item)), None)
        return dict(item, mods=json.loads(json.dumps(had['mods'], ensure_ascii=False)), advanced=True) if had else item

    def fresh_grants(self, item):
        """Задание 8: записи надетого, где лежит этот же предмет (itemcopy.same_item — строка дарованного умения в нём без
        уровня и приписки предела), а текст у копии item другой (игра сменила уровень умения; обновлённый клиент пишет
        другие границы, названия и слова; или сам предмет изменили — качеством, руной, сферой: itemcopy.reworked, прежнего больше
        нет), берут свежий предмет — копию; время, когда его надели (at), прежнее. Текст тот
        же — ничего не меняется. Все пути копии (клавиша, Ctrl+Alt+C, буфер, файл копии пробы) идут через take_copy.
        Переменились слова самого предмета (herostats.signature) — состояние, посчитанное с прежней записью, считается
        заново до ответа окна: ответ о крафте надетого узнаёт его в этом состоянии по словам. Так бывает раз на
        предмет, после обновления игры; уровень умения подписи не меняет — его состояние ждёт ухода ответа (fresh_due).
        -> переменилась ли запись."""
        def said(x):
            return [x.get('name'), x.get('base'), [m.get('lines') for m in x.get('mods') or () if isinstance(m, dict)],
                    [p.get('text') for p in x.get('plain') or () if isinstance(p, dict)]]
        fresh = reworded = False
        for spot, entry in list(self.run.worn.items()):
            had = (entry or {}).get('item')
            if not itemcopy.same_item(had, item) and not itemcopy.reworked(had, item):
                continue
            if said(had) == said(item):
                continue
            reworded = reworded or herostats.signature(had) != herostats.signature(item)
            # новая запись, а не правка прежней: состояние, посчитанное до копии, держит свою
            self.run.worn[spot] = dict(entry, item=json.loads(json.dumps(item, ensure_ascii=False)))
            fresh = True
        if reworded:
            self._bump()
        return fresh

    def fresh_due(self):
        """Задание 8: запись надетого, взявшая свежий уровень умения (fresh_grants), — в файл забега, и состояние считается
        заново («Нужды» и «Слоты» — с нуждой в характеристиках по нему), когда ответ окна о копии ушёл: после тишины
        PATH_QUIET от копии (у цикла чтения, tick). Ответ окна их не ждёт. -> записано ли (тогда состояние переменилось)."""
        if self._grants_due is None or time.monotonic() - self._copy_mono < PATH_QUIET:
            return False
        run, self._grants_due = self._grants_due, None
        self.save_run(run)
        return True

    def pick(self, req):
        """Игрок назвал, какой атрибут взят у его героя в узле «Характеристика»: {node, attr} — str, dex
        или int; пустой attr — снова как в плане. Запоминается в забеге."""
        geo = self.tree_geo('tree')
        node, attr = req.get('node'), req.get('attr')
        if not geo or not isinstance(node, str) or geo['kind'].get(node) != treegeo.ATTRIBUTE:
            return False
        if attr in wearcheck.ATTRS:
            self.run.picks[node] = attr
        elif attr in (None, ''):
            self.run.picks.pop(node, None)
        else:
            return False
        self.save_run()
        self._bump()
        return True

    def take_off(self, req):
        """Игрок снял умение — кнопка «Снять» на странице: {goal, on}; on: false — отметку убрать. Снять так можно только то,
        что план снимает: умение или камень поддержки с шагом «Снять». Игра снятие камня в лог не пишет."""
        gid, on = req.get('goal'), req.get('on', True)
        g = next((x for x in self.plan['goals'] if x['id'] == gid), None) if isinstance(gid, str) else None
        if (g is None or not isinstance(on, bool) or g.get('slot') or g.get('kind') not in ('skill', 'support')
                or not g.get('until')):
            return False
        if on == (gid in self.run.off):
            return True
        if on:
            self.run.off[gid] = time.time()
        else:
            del self.run.off[gid]
        self.save_run()
        self._bump()
        return True

    def set_gem_sockets(self, req):
        """Сколько гнёзд под камни поддержки открыто у умения плана: {skill — цель умения, n — от 2 до 5}. Сферу
        златокузнеца игра в лог не пишет — говорит игрок, нажав на гнездо (или на сферу над закрытым гнездом) в карточке
        умения на «Игре». У умения восхождения гнёзда открывает уровень героя: его число не пишется. Два — как у любого
        камня: такой записи не хранится."""
        gid, n = req.get('skill'), req.get('n')
        g = next((x for x in self.plan['goals'] if x['id'] == gid), None) if isinstance(gid, str) else None
        if (g is None or g.get('slot') or g.get('kind') != 'skill' or not isinstance(n, int) or isinstance(n, bool)
                or not 2 <= n <= core.MAX_SOCKETS or (g.get('sockets') or {}).get('by') == 'hero'):
            return False
        have = getattr(self.run, 'gem_sockets', None)
        if have is None:
            have = self.run.gem_sockets = {}
        when = getattr(self.run, 'gem_sockets_at', None)
        if when is None:
            when = self.run.gem_sockets_at = {}
        # у умения от предмета то же число могли сказать про прежний предмет: время пишется заново (core: sockets_of)
        if have.get(gid, 2) == n and not g.get('fromItem'):
            return True
        if n == 2:
            have.pop(gid, None)
            when.pop(gid, None)
        else:
            have[gid] = n
            when[gid] = time.time()
        self.save_run()
        self._bump()
        return True

    def set_socket_gem_level(self, req):
        """Уровень камня умения в гнезде мета-умения: {goal — цель камня в гнезде (камень умения: skillGem —
        gamedata.with_facts), level — от уровня огранки до 40; null — отметку снять}. Лог этого не пишет — говорит игрок,
        выбрав уровень в карточке мета-умения на «Игре»; по нему видно, на врагов какого уровня проклятие ещё накладывается."""
        gid, n = req.get('goal'), req.get('level')
        g = next((x for x in self.plan['goals'] if x['id'] == gid), None) if isinstance(gid, str) else None
        if g is None or g.get('kind') != 'support' or not isinstance(g.get('skillGem'), int):
            return False
        have = getattr(self.run, 'socket_gem_levels', None)
        if have is None:
            have = self.run.socket_gem_levels = {}
        if n is None:
            have.pop(gid, None)
        elif isinstance(n, int) and not isinstance(n, bool) and g['skillGem'] <= n <= 40:
            have[gid] = n
        else:
            return False
        self.save_run()
        self._bump()
        return True

    def socket(self, req):
        """Камень поддержки в умении от надетого предмета, которого нет в плане: {skill — английское имя умения, support —
        название камня «Русское (English)», on}; on: false — камень вынули. Камень — из данных игры; умение — то, что
        сейчас даёт надетый предмет (core: itemSkills). Камни плана отмечают на их целях, не здесь."""
        skill, sup, on = req.get('skill'), req.get('support'), req.get('on', True)
        if not (isinstance(skill, str) and isinstance(sup, str) and isinstance(on, bool)) or len(skill) > 120 or len(sup) > 160:
            return False
        # камень узнаётся по английскому имени: страница показывает его на своём языке
        en = core.english_name(sup)
        if on:
            row = next((r for r in buildplan.gem_choices(self.catalog)['supports'] if core.english_name(r['name']) == en), None)
            if row is None:
                return False
            sup = row['name']
            view = core.derive(self.plan, self.run, time.time())
            if not any(x['skill'] == skill for x in view.get('itemSkills') or ()):
                return False
        socks = getattr(self.run, 'sockets', None)
        if socks is None:
            socks = self.run.sockets = []
        left = [x for x in socks if not (x.get('skill') == skill and core.english_name(x.get('support')) == en)]
        if on:
            left.append({'ts': time.time(), 'skill': skill, 'support': sup})
        elif len(left) == len(socks):
            return True
        self.run.sockets = left
        self.save_run()
        self._bump()
        return True

    def expire_copy(self, now=None):
        """Убирает сравнение со скопированной вещью, когда его время вышло. Возвращает, убрано ли."""
        now = now or time.time()
        if self.copied is None or self.copy_until is None or now < self.copy_until:
            return False
        if self._copy_held == self.copied['at'] and now < self.copy_until + COPY_SECONDS:
            return False            # ответ ещё считается: раньше него окно не закрывается
        self.copied = None
        return True

    def _keep_open(self, cp, wait):
        """Ответ о копии cp ещё считается (wait) — сравнение само не уйдёт (expire_copy), но и не ждёт дольше лишней минуты; стал готов — прочесть
        его остаётся не меньше READ_SECONDS."""
        at = self.copied['at']
        if wait:
            self._copy_held = at
        elif self._copy_held == at:
            self._copy_held = None
            self.copy_until = max(self.copy_until or 0, time.time() + READ_SECONDS)
            cp['until'] = self.copy_until

    def wear(self, req):
        """Слово игрока о скопированной вещи.

        row — «надеть»: отметки этой строки слота встают по вещи, а сама вещь запоминается целиком как надетая
        в этом слоте — с ней будут сравнивать следующие. Слот помнит один предмет: прежняя запись слота уходит, тот же
        предмет, запомненный в другой руке, — тоже (его переложили), а двуручное оружие и вторая рука друг друга
        вытесняют, как в игре. Тот же предмет, записанный в другом слоте того же вида (кольцо 1 / кольцо 2), не снимается
        (задание 23): этот слот занят другим предметом — ничего не меняется; пуст — записывается второй такой же предмет.
        Сравнение считается заново здесь, страница присылает только имя строки.
        drop — убрать вещь со страницы, ничего не отмечая.
        forget — забыть вещь, запомненную в этом слоте (место «слот/»): её снимают, а новую не надевают.
        Отмены у «надеть» нет: надел не то — копируют то, что надето на деле, и снова «надеть» (их решение 2026-11-25).
        """
        if req.get('drop'):
            if self.copied is not None:
                self.copied = None
                self._bump(copy=True)
            return True
        if req.get('choose') is not None:
            # слот, выбранный для копии на странице (кольцо 2): в него «Надеть» и клавиша в игре
            if self.copied is None:
                return False
            self.copy_pick = (self.copied.get('at'), str(req['choose']))
            self._bump(copy=True)
            return True
        if req.get('forget') is not None and (flaskplaces.cell_of(str(req['forget'])) is not None
                                              or coins.cell_of(str(req['forget'])) is not None):
            # оберег или монета Просперо: только эта ячейка («Снять» в карточке ячейки)
            spot = str(req['forget'])
            if spot not in self.run.worn:
                return False
            self._bare_cell(spot)
            del self.run.worn[spot]
            self.save_run()
            self._bump()
            return True
        if req.get('forget') is not None and jewels.node_of(str(req['forget'])):
            # самоцвет: только это гнездо («Вынуть» в карточке гнезда) — журнал игры о вынутом молчит
            spot = str(req['forget'])
            if spot not in self.run.worn:
                return False
            del self.run.worn[spot]
            self.save_run()
            self._bump()
            return True
        if req.get('forget') is not None:
            # все записи слота: и «слот/», и прежнего вида — «слот/шаг» (slotwear.settle)
            sid = str(req['forget']).split('/', 1)[0]
            gone = [spot for spot in self.run.worn if spot.split('/', 1)[0] == sid]
            if not gone:
                return False
            for spot in gone:
                del self.run.worn[spot]
            bare = self._hand_after_forget(sid)
            self._bare_places(core.derive(self.plan, self.run, time.time()), {bare})    # подсказка кнопки: «слот останется пустым»
            self.save_run()
            self._bump()
            return True
        row = req.get('row')
        if not isinstance(row, str) or self.copied is None:
            return False
        view = self.view(bosses=False)
        cmp_view = view.get('copy')
        cmp_row = next((x for x in (cmp_view or {}).get('rows') or [] if x['row'] == row), None)
        if cmp_row is None or (cmp_row.get('hand') or {}).get('state') == 'no':
            return False        # в эту руку предмет при том, что в другой, не встанет (hands.py)
        keep = cmp_row.get('key') if cmp_row.get('keep') else None
        if keep and self._twin_blocks(cmp_row, self._twin_spots(self.copied, view.get('wornAt') or {})):
            # задание 23: предмет уже записан в другом слоте того же вида (кольцо 1 / кольцо 2), а этот слот занят другим —
            # «Надеть» ничего не меняет ни одним путём (кнопка, клавиша, запрос): записи не пропадают
            return False
        puts = itemcopy.wear_marks(cmp_view, row) or []
        if not puts and not keep:
            return False       # ни запомнить вещь (нет каталога), ни отметить её базу в плане
        known = {g['id'] for g in self.plan['goals']}
        if any(gid not in known for gid, _ in puts):
            return False
        changed = False
        for gid, st in puts:
            changed = self._put(gid, st) or changed
        if keep:
            # Тот же предмет, скопированный ещё раз (тот же текст или он же, улучшенный сферами: редкий с тем же именем,
            # синий, на котором остались все прежние свойства, — itemcopy.improved), не снимали: время, когда его надели,
            # остаётся прежним — камни поддержки в умении от него не «выпадают» (core: стоят камни, вставленные после
            # того, как предмет надели).
            old = self.run.worn.get(keep) or {}
            prev = old.get('item') or {}
            again = isinstance(old.get('at'), (int, float)) and (itemcopy.same_item(prev, self.copied)
                                                                  or itemcopy.improved(prev, self.copied))
            hand = cmp_row.get('hand') or {}
            cell_of = (flaskplaces.cell_of if flaskplaces.cell_of(keep) is not None
                       else coins.cell_of if coins.cell_of(keep) is not None else None)
            if cell_of is not None:
                # оберег или монета: тот же предмет, записанный в другой ячейке того же места, переложили сюда — та запись
                # уходит; прежний предмет этой ячейки снимается (его место занято)
                out = [spot for spot, e in self.run.worn.items() if spot != keep and cell_of(spot) is not None
                       and itemcopy.same_item((e or {}).get('item'), self.copied)]
                for spot in out:
                    del self.run.worn[spot]
                self.run.worn[keep] = {'at': old['at'] if again else time.time(), 'item': self.copied}
                self.wore = {'run': self.run.id, 'row': row, 'at': time.time(), 'name': self.copied_name()}
                self.copied = None
                self.save_run()
                self._bump()
                return True
            if jewels.node_of(keep):
                # самоцвет: тот же самоцвет, записанный в другом гнезде, переложили сюда — та запись уходит; вещей
                # слотов «Вставить» не трогает
                out = [spot for spot, e in self.run.worn.items() if spot != keep and jewels.node_of(spot)
                       and itemcopy.same_item((e or {}).get('item'), self.copied)]
                for spot in out:
                    del self.run.worn[spot]
                self.run.worn[keep] = {'at': old['at'] if again else time.time(), 'item': self.copied}
                self.wore = {'run': self.run.id, 'row': row, 'at': time.time(), 'name': self.copied_name(), 'jewel': True}
                self.copied = None
                self.save_run()
                self._bump()
                return True
            out, moved = self.displaced(keep, self.copied, [hand['gone']] if hand.get('gone') else (), self.hand_stays()), None
            if hand.get('shift') and old:
                # копьё — в основную руку, а скипетр из неё — во вторую: он на герое, а то, что там было, ушло
                # (moved: и пустая до сих пор вторая рука — теперь его место, прежней записью она не считается)
                spot = moved = herostats.worn_key(hand['shift'])
                self.run.worn[spot] = {'at': time.time(), 'item': prev}
                out = [x for x in out if x != spot]
                self._bare_places(view, {hand['shift']})
                goals = {g['id']: g for g in self.plan['goals']}
                for r in itemcopy.slot_rows(view):
                    if r['slot'] == hand['shift']:
                        marks = [{'row': r['id'], 'base': itemcopy.base_row(r.get('base'), goals, prev)}]
                        for gid, st in itemcopy.wear_marks({'rows': marks}, r['id']):
                            self._put(gid, st)
            # запись, которую память не читает (пары с другой рукой в игре не бывает; место закрыл уникальный предмет: core), —
            # игра бы её не приняла: уходит, а не оживает, когда сменили другую руку или тот предмет
            for sid in (*(self.plan.get('hands') or {}).values(), *self.shut_places(view, self.hand_rules())):
                spot = herostats.worn_key(sid)
                if spot not in (keep, moved) and spot in self.run.worn and sid not in (view.get('wornAt') or {}) and spot not in out:
                    out.append(spot)
            self._bare_places(view, self._emptied(view, cmp_row['slot'], self.copied, out))
            for spot in out:
                del self.run.worn[spot]
            self.run.worn[keep] = {'at': old['at'] if again else time.time(), 'item': self.copied}
            # ячеек оберегов с этой вещью меньше (пояс с одной ячейкой): обереги лишних ячеек падают в инвентарь
            for spot in cmp_row.get('cellsGone') or ():
                self.run.worn.pop(spot, None)
            changed = True
        self.wore = {'run': self.run.id, 'row': row, 'at': time.time(), 'name': self.copied_name()} if changed else None
        self.copied = None
        if changed:
            self.save_run()
        self._bump()
        return True

    def set_overlay_opt(self, name, value):
        """Игрок выбрал настройку окон поверх игры (окно «Настройки» в шапке страниц; имена и значения —
        OVERLAY_CHOICES). Запоминается в настройках программы; окна прячет и показывает overlay.py (он читает
        self.overlay), список рисует его страница — она узнаёт о смене сразу. Окон поверх игры нет — менять нечего."""
        key, choices, _ = OVERLAY_CHOICES.get(name, (None, (), None))
        if key is None or not _choice(value, choices) or not self.overlay.get('can'):
            return False
        if value != self.overlay.get(name):
            self.overlay[name] = value
            try:
                appsettings.update(self.settings_path, **{key: value})
            except OSError:
                pass
            self._bump()
        return True

    def set_overlay(self, on):
        """Окна поверх игры включены или выключены."""
        return self.set_overlay_opt('on', on)

    def set_overlay_list(self, mode):
        """Список шага поверх игры: 'fold' — свёрнут, 'open' — раскрыт всегда."""
        return self.set_overlay_opt('list', mode)

    def settings_view(self):
        """Что показывает окно «Настройки»: окна поверх игры (can — они есть только у окна программы) и папка игры
        (found — лог игры в ней найден; pick — указать папку можно: окно выбора есть только у окна программы)."""
        return {'overlay': dict(self.overlay),
                'game': {'dir': str(self.game_dir or ''), 'found': bool(self.log_path), 'pick': bool(self.picker)},
                'about': {'name': about.NAME, 'author': about.AUTHOR, 'year': about.YEAR},     # первая строка окна
                'journal': bool(self.journal),      # последняя строка: папку журнала программы можно открыть
                # «Проверять обновления»: строка есть только у окна программы (can) — сервер из исходников не спрашивает
                'update': self.updater.setting() if self.updater else {'can': False}}

    def hotkey_close(self, at=None):
        """Клавиша «Закрыть» в игре: страница убирает своё верхнее окно (сравнение, путевой камень, очки дерева) — какое из
        них верхнее, знает только страница, поэтому программа лишь говорит ей время нажатия (поле shut). at — время
        нажатия (команда могла ждать в очереди); не дали — сейчас."""
        self.shut_at = time.time() if at is None else at
        self._bump()
        return True

    def hotkey_wear(self):
        """Клавиша «Надеть» в игре — то же, что «Надеть» в окне сравнения: в слот, выбранный для копии (на странице — у колец;
        иначе тот, что программа выбрала сама). Сравнения нет, предмет уже надет или запомнить его нечем — ничего."""
        if self.copied is None:
            return False
        cp = self.view(bosses=False).get('copy') or {}
        row = next((r for r in cp.get('rows') or [] if r['row'] == cp.get('pick')), None)
        if (row is None or row.get('verdict') == 'worn' or (row.get('hand') or {}).get('state') == 'no'
                or not (row.get('keep') or (row.get('base') or {}).get('to'))):
            return False
        return self.wear({'row': row['row']})

    def hotkey_item(self, text, now=None, cursor=None):
        """Клавиша «Сравнить / Надеть» в игре: text — предмет, который программа скопировала под курсором (None — под
        курсором не предмет). Новый предмет — сравнить, даже когда окно сравнения открыто (так предметы перебирают
        подряд). Тот же предмет, что в окне сравнения, — «Надеть»; раньше SAME_GUARD секунд после сравнения — ничего
        (случайное двойное нажатие). Под курсором не предмет — ничего: молчание игры за «Надеть» не принимается.
        now, cursor — время и курсор нажатия (команда могла ждать в очереди: двойное нажатие считается по времени
        нажатий, ответ встаёт у предмета); не дали — сейчас."""
        if not text:
            return False
        now = time.time() if now is None else now
        if self.copied is None or self.copied_raw != _plain(text):
            return self.take_copy(text, ts=now, cursor=cursor)
        if now - self.copied['at'] < SAME_GUARD:
            return False
        return self.hotkey_wear()

    def displaced(self, keep, item, gone=(), stays=None):
        """Записи памяти надетого, которые «надеть» предмета item в место keep («слот/») вытесняет — так память остаётся
        тем, что на герое на деле: прежние записи того же слота другого вида (место по периоду, slotwear.settle); тот же
        предмет, запомненный в другом слоте (его переложили — скипетр из второй руки в оружие); слоты gone — руку,
        которая по правилу рук уходит (hands.py: вторая рука, когда в основную встаёт двуручное); и запись другой руки,
        с которой item в паре не бывает (stays — (слот записи, её предмет, слот item, item) -> останется ли: старая запись
        второго скипетра). Сама keep сюда не входит: её «надеть» перезаписывает. Тот же предмет в другом слоте того же вида
        (кольцо 1 / кольцо 2: те же классы предметов) не вытесняется (задание 23): это второй такой же предмет; переложить
        его можно только между слотами разного вида (руки)."""
        sid = keep.split('/', 1)[0]
        out = []
        for spot, entry in self.run.worn.items():
            if spot == keep:
                continue
            other, had = spot.split('/', 1)[0], (entry or {}).get('item')
            moved = itemcopy.same_item(had, item) and not self._same_kind(other, sid)
            if (other == sid or other in gone or moved
                    or (stays is not None and not stays(other, had, sid, item))):
                out.append(spot)
        return out

    def hand_stays(self):
        """Для displaced: останется ли запись руки other с предметом had, когда в руку sid надевают item — пара бывает в
        игре (hands.Rules.valid); не руки — остаются."""
        rules, roles = self.hand_rules(), self.plan.get('hands') or {}
        hand_of = {s: h for h, s in roles.items()}

        def stays(other, had, sid, item):
            if other not in hand_of or sid not in hand_of or other == sid:
                return True
            return rules.valid(item, had) if hand_of[sid] == hands.MAIN else rules.valid(had, item)
        return stays

    def set_hold(self, on):
        """«Пауза» / «Продолжить» на странице: время забега и шага стоит, пока игрок не продолжит или не зайдёт в боевую
        зону (core.stopped_spans). То же слово дважды ничего не меняет."""
        self.run.hold.append({'ts': time.time(), 'on': bool(on)})
        self.save_run()
        self._bump()
        return True

    def move_to(self, step_id):
        """Ручная поправка: сделать шаг текущим, если страница ошиблась с позицией."""
        if step_id not in {s['id'] for s in self.plan['steps']}:
            return False
        self.run.moves.append({'ts': time.time(), 'step': step_id})
        self.save_run()
        self._bump()
        return True

    # --- выдача -----------------------------------------------------------

    def played_levels(self):
        """Уровни зон сыгранного забега того же маршрута (задание 11, правка 3): другой забег из лога с тем же планом
        (герой ↔ план), на той же версии игры, что сейчас (её называет лог при каждом запуске игры; забег на другой версии
        не берётся — после патча уровни зон могут быть другими); из таких — тот, что прошёл дальше по маршруту; уровень
        зоны — последний, с каким она создана в нём. {код: уровень} или None — такого забега нет."""
        tag = self.game_tag
        if not tag:
            return None
        ids = [p['id'] for p in self.library()] if self.plans_dir else None
        mine = self.plan_of(self.run.id, ids) if self.plans_dir else None
        sign = (tag, self.run.id, mine, id(self.plan), tuple((r, len(rows)) for r, rows in self._zone_tags.items()))
        if self._played[0] == sign:
            return self._played[1]
        index = {}
        for i, s in enumerate(self.plan.get('steps') or []):
            for code in [s.get('zone')] + list(s.get('also') or []):
                if code and code not in index:
                    index[code] = i
        best = None
        for rid, rows in self._zone_tags.items():
            if rid == self.run.id or rid not in self.runs or (self.plans_dir and self.plan_of(rid, ids) != mine):
                continue
            levels = {}
            for code, level, t in rows:
                if t == tag:
                    levels[code] = level
            far = max((index[c] for c in levels if c in index), default=-1)
            if far >= 0 and (best is None or far > best[0]):
                best = (far, levels)
        self._played = (sign, best[1] if best else None)
        return self._played[1]

    def count_on(self, home):
        """Счёт урона героя Path of Building — в работу: его файлы лежат в папке home; нет их — ответы без него."""
        home = Path(home)
        if not (home / pobcount.CORE).exists():
            i18n.say('damage count: no files, answers without it', flush=True)
            return
        # время боёв показывает «Игра»: вещи героя и «Крафт» — те же, его счёт из-за них не начинается сначала
        self.counter = pobcount.Keeper(home, self._count_rules(), self._count_ready, fought=functools.partial(self._bump, copy=True))

    def _count_ready(self):
        """Толчок счёта урона (Keeper.ready): он ответил или пропал. Состояние, что его уже взяло, пока толчок ждал замка, — то же:
        страница «Крафт» посреди своего счёта не начинает сначала."""
        with self.cond:
            state, count = self._counted
            self._bump(copy=bool(count) and state == self.state_version and count is self.counter.newest())

    def _count_rules(self):
        return pobcount.Rules(self.know_path.with_name('damage-rules.json'))

    def _bump(self, copy=False):
        # Замок повторно входимый, поэтому вызов безопасен и под уже взятым замком. copy — переменилась только копия
        # (скопированный предмет, выбранный для неё слот): состояние «Крафта» без неё то же
        with self.cond:
            self.version += 1
            if not copy:
                self.state_version += 1
            self.cond.notify_all()

    def icon_names(self):
        """Имена картинок, которые лежат в папке (без «.webp»). Страница рисует картинку вещи, только
        если файл есть: запроса за несуществующей картинкой и пустого места на плитке не бывает.
        Папку читаем каждый раз: в ней несколько десятков файлов, а время изменения папки — плохой
        признак (файл, добавленный в тот же миг, что и прошлое чтение, остался бы незамеченным)."""
        try:
            names = [e.name[:-len('.webp')] for e in os.scandir(self.icons_dir)
                     if e.is_file() and RE_ICON.fullmatch('/icons/' + e.name)]
        except OSError:
            return []
        return sorted(names)

    def _given(self):
        """Узлы дерева с надетых предметов (зачарование амулета, anoint.py) для сборки состояния: объект-функция
        (id узлов версии, взятые очком, шаг) -> (что есть с предметов, что брать очком не нужно), у которого
        on_items(шаг) — id узлов с надетых предметов (по ним выбирается версия дерева: core.waiting), и словарь,
        куда он кладёт найденное (rows — строки о них, had — сами узлы, spare — что они сберегают): по нему после сборки
        строятся строки блока «Дерево». Что надето, зависит от шага (периоды слотов), а шаг знает только сборка."""
        found = {}
        geo = self.tree_geo('tree')
        if not self.catalog or not geo or not geo.get('anoint'):
            return None, found
        app = self

        class Given:
            def rows(self, pos):
                if found.get('pos', -1) != pos or 'rows' not in found:
                    # что надето в каждом слоте на этом шаге (одна запись на слот: slotwear.settle)
                    found.update(pos=pos, rows=anoint.worn_nodes(app.catalog, geo, app.run.worn,
                                                                 slotwear.settle(app.plan, app.run.worn, pos).values()))
                return found['rows']

            def on_items(self, pos):
                try:
                    return {i for a in self.rows(pos) for i in a['ids']}
                except (KeyError, TypeError, ValueError, AttributeError, IndexError) as e:
                    i18n.say(tr('Узлы дерева с предметов не посчитаны: %s') % e, flush=True)
                    return set()

            def __call__(self, order, taken, pos):
                try:
                    had = {anoint.pick(a['ids'], set(order)) for a in self.rows(pos)} - {None}
                    spare = anoint.spare(order, had, taken, geo)
                except (KeyError, TypeError, ValueError, AttributeError, IndexError) as e:
                    i18n.say(tr('Узлы дерева с предметов не посчитаны: %s') % e, flush=True)
                    return set(), set()
                found.update(spare=spare, had=had)
                return had, set().union(*spare.values())
        return Given(), found

    def _limits_prep(self, nodes, values=None):
        """Счёт пределов (limits.Prep) героя, чьи узлы — nodes: их числа — какими их получает он (values — node_values), а узлов плана, до
        которых герой ещё не дошёл, — какие в дереве: с ними считается дух на шагах впереди."""
        return limits.Prep(self.catalog, self.plan, self.hero_lines(), dict(self.tree_values(), **(values or self.node_values(nodes))))

    def _spirit_price(self, found):
        """Сколько духа займёт умение плана, которого у героя ещё нет, — для «нужно N духа» у цели (core.derive): тот же счёт и те же
        узлы героя, что у предела духа шага (limits.Prep.price); у приручённого зверя — доля всего духа словами («27,4%»: Prep.share).
        Готовится, когда о духе спросили, и остаётся в found (prep): пределы шага этой же сборки берут готовый (_stats_view). found —
        что _given нашёл о узлах с надетых предметов. Без каталога — None."""
        def price(g, level):
            try:
                if 'prep' not in found:
                    had = found['had'] if 'had' in found else {anoint.pick(a['ids'], ()) for a in found.get('rows') or ()} - {None}
                    nodes = self.hero_nodes({'tree': {'anoint': [{'node': n} for n in sorted(had)]}}, self.run.events)
                    found['prep'] = nodes, self._limits_prep(nodes)
                nodes, prep = found['prep']
                share = prep.share(g, nodes)
                if share is None:
                    return prep.price(g, level, nodes)
                whole, frac = ('%.1f' % share).split('.')
                return '%s%%' % whole if frac == '0' else tr('{0},{1}%##д').format(whole, frac)
            except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
                i18n.say(tr('Пределы статов не посчитаны: %s') % e, flush=True)
                return None
        return price if self.catalog else None

    def _tree_now(self, v, pos):
        """Версия дерева, которая действует на деле (её назвала сборка состояния: tree.now — с учётом запасной версии,
        пока узла с амулета нет); без неё — версия этапа."""
        now = (v.get('tree') or {}).get('now')
        return (next((ph for ph in self.plan['tree']['phases'] if ph.get('id') == now), None) if now
                else None) or buildstage.version(self.plan, 'tree', pos)

    def _stats_view(self, v, icons=(), lang=i18n.SOURCE, rules=None, ready=None):
        """Инвентарь на статах (herostats.py): вещь каждого слота (что на ней работает на билд) и ответ
        на вещь из буфера — чем она лучше надетой.
        icons — имена картинок, которые лежат в папке. ready — (узлы героя, limits.Prep), если пределы при этой сборке уже готовили
        (_spirit_price)."""
        # Что надето: в каждом слоте один предмет (core: wornAt — где он в памяти; запись прежнего вида читается так же)
        cat = self.catalog
        worn = {herostats.worn_key(sid): self.run.worn[spot] for sid, spot in (v.get('wornAt') or {}).items()
                if spot in self.run.worn}
        # Билд, каким он действует на текущем шаге: этап билда (до вознесения — урон оружия, после —
        # приспешники; броня в кампании, энергощит на картах) решает, какие статы идут в карточку слота
        # и в сравнение вещей и какого рода базы у слотов.
        pos, lines = v.get('pos'), self.hero_lines()
        # узлы дерева, которые герой взял (из лога): стат, который отменяет узел версии дерева этапа, пока узел не взят,
        # стоит в «если остальное равно»; взят — не в счёт (herostats.stage_lists)
        main_nodes, asc_nodes = wearcheck.taken(self.run.events)
        plan = herostats.at_step(cat, self.plan, pos, lines, taken=main_nodes + asc_nodes)
        # самоцветы во взятых гнёздах — вещи героя, как надетые (места «jewels/<узел>»: herostats.hero_keys); гнездо
        # сняли после вставки — запись не в счёт (jewels.live)
        if plan.get('jewels'):
            worn.update(self.live_jewels(plan['jewels']['spots']))
        # обереги в ячейках — вещи героя по местам «charms/<N>» (herostats.hero_keys); место закрыл узел — они не действуют
        hand_rules = rules or self.hand_rules()
        shut = self.shut_places(v, hand_rules)
        if flaskplaces.CHARMS not in shut and any(s.get('id') == flaskplaces.CHARMS for s in plan.get('slots') or ()):
            worn.update({flaskplaces.cell_key(n): e for n, e in flaskplaces.worn_cells(self.run.worn).items()})
        # монеты Просперо в ячейках — вещи героя по местам «coins/<N>», пока узел «Клинок Просперо» у героя взят (без него
        # ячеек нет — их запись не в счёт)
        if any(s.get('id') == coins.ID for s in plan.get('slots') or ()):
            top = coins.hero_cells(asc_nodes, cat)
            worn.update({coins.cell_key(n): e for n, e in coins.worn_cells(self.run.worn).items() if n <= top})
        extra = herostats.rest(cat, v.get('gained'), self.run.events)
        # уровень вещей, какие сейчас падают: самая высокая обычная зона забега — города, арены со своим уровнем,
        # зоны внутри другой зоны и комнаты испытаний не в счёт (gamedata.special_zones: один заход на арену 79-го
        # уровня не значит, что предметы 79-го падают там, куда герой ходит)
        ilvl = gamedata.drop_level(self.run.events, self.special_zones)
        # строка слота меряется билдом текущего шага: рюкзака нет, вещи на потом не меряют
        plan_of = lambda row: plan      # noqa: E731

        hero_level = (v.get('hero') or {}).get('level')
        # настоящие уровни зон забега (у интерлюдий уровень зависит от порядка): где падают базы нужного уровня
        zone_levels = {e['code']: e['level'] for e in self.run.events if e['type'] == 'zone' and e.get('level')}
        # Слоты, где вещь отмечена надетой, а программа её не видела: атрибуты с вещей героя известны не все.
        # Пустой слот (ничего не отмечено и не запомнено) сюда не идёт — в нём просто ничего нет.
        places = herostats.hero_keys(plan)
        # (флаконы атрибутов не дают и не требуют: их места сюда не идут)
        blind = [r['kind'] for r in v.get('holders') or []
                 if r.get('slot') and r['slot'] not in flaskplaces.IDS and places.get(r['slot']) not in worn
                 and (r.get('base') or {}).get('have')]
        # Атрибуты героя — по плану дерева (узел в версии этапа считается назначенным ему атрибутом, узел вне
        # плана не считается, выбор игрока важнее плана) — и сверка с тем, что на герое уже работает.
        # Класс героя — тот, которым играют (по логу), а не названный билдом.
        state = None
        nodes = self.hero_nodes(v, self.run.events)
        values = self.node_values(nodes)
        try:
            state = wearcheck.hero_state(cat, self.plan, v, self.run.events, worn, places, lines,
                                         self.tree_geo('tree'), self._tree_now(v, pos),
                                         (self.plan.get('tree') or {}).get('attr'), self.run.picks,
                                         blind, lang=lang, cls=self.hero_seen().get('class'),
                                         # узлы дерева с надетых предметов (зачарование амулета) — в атрибуты героя
                                         extra=[a['node'] for a in (v.get('tree') or {}).get('anoint') or [] if a.get('node')],
                                         boosts=hands.boosts(cat, values, nodes), effects=self.jewel_effects(), said=self._heard_now())
            v['heroAttrs'] = wearcheck.hero_view(state)
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            i18n.say(tr('Атрибуты героя не посчитаны: %s') % e, flush=True)
        # Модель стата героя (heromodel): дерево и Восхождение, награды из лога, уровень и атрибуты — чтобы карточки
        # слотов и сравнение говорили итогом героя, как его окно, а не суммой чисел вещей
        battrs = ((state or {}).get('b') or {}).get('attrs', {})
        attrs = {a: x['value'] for a, x in battrs.items()}
        on = [worn[k]['item'] for k in sorted(set(places.values())) if (worn.get(k) or {}).get('item')]
        whole = {}
        try:
            hero = self.hero_context(v, self.run.events, attrs,
                                     attr_parts={a: (x['flat'], x['inc'], x.get('more', 1)) for a, x in battrs.items() if 'flat' in x},
                                     attr_free={a: x['free'] for a, x in battrs.items() if 'free' in x},
                                     items=on)
            hero['immune'] = charmuse.standing(main_nodes + asc_nodes, self.tree_values())          # нужен ли оберег (charmuse.Held)
            hero['foes'] = self._foes(v, hero, [worn[k]['item'] for k in sorted(set(places.values()))
                                                if (worn.get(k) or {}).get('item') and flaskplaces.cell_of(k) is None], ilvl)
            # стат, который герой целиком превращает в другой, этапу нужен тем другим
            whole = heromodel.turned_whole(hero, [(itemstats.passport(cat, it), it.get('cls_id')) for it in on])
            plan = herostats.turn_lists(plan, whole)
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            hero = None
            i18n.say(tr('Модель героя не посчитана: %s') % e, flush=True)
        # Пределы статов (limits.py): дух — сколько занимают умения, атрибуты — сколько требуют вещи и камни и то, что
        # надето. Уровни камней — какие у героя по забегу (иначе по плану), дерево — взятые героем узлы. Для оценки вещей —
        # наибольшая потребность от этого шага до конца этапа (limits: план готовится к умениям, которые придут в этом же
        # этапе); для предупреждения «умениям не хватит» — то, что в ходу на самом шаге (limitsNow). Отдельными полями
        # билда на шаге: карточки слотов и окно сравнения берут их явно; крафт — своим заданием.
        lims, lims_now, prep = {}, {}, None
        try:
            prep = ready[1] if ready and set(ready[0]) == set(nodes) else self._limits_prep(nodes, values)
            args = dict(nodes=nodes, levels=self.gem_levels(),
                        worn=wearcheck.worn_needs(state), rules=wearcheck.rules_on(state),
                        # вставленные камни поддержки и умения надетых предметов с их уровнем — то, что у героя на деле
                        sockets=attrneed.view_sockets(cat, v), granted=attrneed.view_granted(v), off=tuple(v.get('barred') or ()))
            at_pos = pos if pos is not None else 0
            lims, lims_now = prep.ahead(at_pos, **args), prep.at(at_pos, **args)
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            i18n.say(tr('Пределы статов не посчитаны: %s') % e, flush=True)
        plan['limits'], plan['limitsNow'] = lims, lims_now
        # Оружие сравнивают уроном (weapondmg): у окна сравнения и «Крафта» статы списка, что меняют само оружие, — один
        # «Урон оружия», и каталог — с этим статом; карточки слотов, цели и редактор читают план как есть
        arm_cat, arm_plan = weapondmg.measured(cat, plan)
        # все вещи — уроном героя (geardmg), а оружие — когда его считает Path of Building: один счёт на все сравнения этого героя
        old = self._damage_old(v, arm_cat, worn, places, ilvl, attrs.get('dex')) if hero is not None else None
        meter = self._meter(v, old)
        if meter is not None:
            # итог героя известен целиком: чего он не видит (дух, скорость бега, ячейки оберегов), стоит у всех планов одинаково
            fair = lambda p: herostats.common(p, herostats.lacks(arm_cat, p, worn, hero, lims_now))        # noqa: E731
            arm_plan = fair(arm_plan)
        else:
            fair = lambda p: p          # noqa: E731
        if self._counting:
            self._early = self.state_version
        elif self._early == self.state_version:
            # счёт уже ответил, а его толчок (Keeper.ready) ещё ждёт замка: посчитанное без урона — о прошлом состоянии,
            # иначе слово окна было бы с уроном, а причина под ним — без него
            self.state_version += 1
        self._counted = self.state_version, self._counted[1]
        # строка руки, чей список не тот, что у слота на этом шаге, или ради чьего предмета надетое перекладывают (handrow)
        seats = handrow.Rows(cat, plan, self.plan, pos,
                             lambda n: fair(herostats.turn_lists(herostats.at_step(cat, self.plan, n, lines, taken=main_nodes + asc_nodes), whole)),
                             worn, places, hand_rules, meter,
                             closed=set(shut).union(r['slot'] for r in v.get('holders') or () if r.get('slot')
                                                    and places.get(r['slot']) not in worn and (r.get('base') or {}).get('have')),
                             worth=lambda p: self._arm_worth(old, p, worn, places), bench=lambda own: self._row_bench(own, v, desk_from))
        if meter is not None:
            hero['meter'] = meter
            self._count_ahead(v.get('copy'), meter, arm_plan, worn, places, seats)
        if arm_cat is not cat:
            herostats.carriers(arm_cat, arm_plan)       # раз на план: первая копия предмета этого счёта не ждёт
            if hero is not None:
                hero['worth'] = self._arm_worth(old, arm_plan, worn, places)
        # самоцветы на «Игре»: плитки взятых гнёзд под куклой, номера гнёзд для карты дерева, строки журнала
        v['jewels'] = self._jewel_view(plan, worn, extra, ilvl, lang, hero, lims, icons)
        if v['jewels'] is not None:
            # гнездо сняли после вставки: самоцвет не в счёте, запись забыта — строка журнала (новые сверху, как у core)
            gone = [{'ts': g['ts'], 'kind': 'mark', 'text': tr('Гнездо %d снято: «%s» больше не в счёте') % (g['n'] or 0, g['name'])}
                    for g in jewels.gone(self.run.worn, self.run.events, v['jewels']['numbers'], cat)]
            if gone:
                v['history'] = sorted(list(v.get('history') or []) + gone, key=lambda x: -(x.get('ts') or 0))[:14]
        for r in itemcopy.slot_rows(v):
            at = plan_of(r)
            r['wornKey'] = herostats.hero_keys(at).get(r['slot'])
            at, _ = flaskplaces.judged(at, r['slot'], (worn.get(r['wornKey']) or {}).get('item'))
            r['item'] = herostats.slot_item(cat, at, r['slot'], r['wornKey'], worn, extra, ilvl, lang, hero=hero, limits=lims)
            # картинка вещи (у уникального — своя, иначе базы) — только если её файл есть: за несуществующей страница
            # не пойдёт; нет своего рисунка уникального — рисунок базы
            if r['item']:
                r['item']['icon'] = gamedata.item_icon(cat, (worn.get(r['wornKey']) or {}).get('item'), icons)
            if r['slot'] in flaskplaces.FLASKS and r['item']:
                # лист 6: база флакона отстаёт — те же сравнения, что окно на белую копию базы (flaskplaces.better_bases)
                try:
                    r['lag'] = flaskplaces.better_bases(cat, at, r['slot'], r['wornKey'], worn, extra, ilvl, lang, hero=hero,
                                                        limits=lims, hero_level=hero_level, goals=self.plan.get('goals'))
                except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
                    r['lag'] = None
                    i18n.say(tr('Флакон не посчитан: %s') % e, flush=True)
        # Режим «Крафт» считает из того же: билд на шаге, надетое, модель героя, что сейчас падает (craftdesk.Desk).
        # Самоцветы (кусок 3): слот самоцветов — среди слотов билда (jewels.with_slot), вставленные во взятых гнёздах — вещи
        # героя по местам «jewels/<узел>» (у класса Jewel есть страницы наборов крафта; места слота — Desk.spots)
        # Флаконы и обереги (задание 2) «Крафт» не знает до задания 3: билд — без их мест и статов, надетое — без них
        # Монеты Просперо не крафтят (осквернены: изменить нельзя): билд — без места «Монеты»; надетые в ячейках монеты —
        # вещи героя (их статы в итогах «Крафта», как на «Игре»: Desk.keys «coins:<N>»)
        desk_at, desk_worn = self._desk_plan(arm_plan), self._desk_worn(worn)
        desk_extra = {k: x for k, x in extra.items() if k != flaskplaces.CELLS}
        self._desk_args[lang] = (arm_cat, self.plan, desk_at, desk_worn, hero, desk_extra, ilvl, hero_level, zone_levels, pos, lines)
        # рисунки ресурсов и баз — только те, чьи файлы есть; строки слотов — чтобы ответ о надетом предмете говорил
        # то же, что строка его слота в «Слотах»
        if self._grow_mem[0] != (self.state_version, lang):
            self._grow_mem = ((self.state_version, lang), {})
        # узлы дерева, которые герой взял (из лога): стат, который план отменяет узлом, снят, только когда узел взят героем
        self._desk_kw[lang] = {'icons': set(icons or ()),
                               'holders': {h['slot']: h for h in itemcopy.slot_rows(v)
                                           if h.get('slot') and h['slot'] not in flaskplaces.IDS},
                               'grow': self._grow_mem[1], 'taken': main_nodes + asc_nodes,
                               # в руку крафт ищет только то, что встанет при надетом в другой (hands.py)
                               'hands': self.hand_takes(v, rules) if rules is not None else None,
                               # и не делает волшебным и редким то, что по взятому узлу носят только обычным
                               'plain': rules.plain(slotwear.kinds(self.plan)) if rules is not None else None,
                               # и чего предмет требует у этого героя: узлы дерева снижают, «Кровь гиганта» утраивает (wearcheck.py)
                               'asks': wearcheck.asker(cat, state),
                               # чего требуют надетое и камни героя: от них зависит, что с новым предметом перестанет работать (Desk.costs)
                               'demands': [state['gems'], state['sups'], state['b']['attrs'], state['level']] if state is not None else None,
                               # хватит ли духа на новое умение — счётом предела духа шага, по умениям, что у героя стоят
                               'spirit': functools.partial(prep.joins, nodes) if prep is not None else None,
                               # уровни зон сыгранного забега того же маршрута на той же версии игры (задание 11)
                               'played': self.played_levels(),
                               # зоны без возврата — не места ловли (задание 17, правило Г)
                               'no_return': self.no_return,
                               # советы надетому держат порог ответа F2 о ресурсе
                               'weigh': self._weigh(v, lang),
                               # взятые узлы вокруг гнёзд: один утерянный самоцвет в разных гнёздах даёт герою разное
                               'near': self.near_sockets(), 'turn': self.node_turns().at, 'kinship': self.kinship(),
                               # чем зачаровать надетый амулет: узел плана или путь дерева, что очками ещё не взят
                               'oils': anoint.todo(v.get('tree') or {}, anoint.amulet_slots(self.catalog, self.plan), self.catalog,
                                                   self.tree_geo('tree'), lang, ilvl or 0),
                               # взятые узлы атласа: с ними падают густые и древние жидкие эмоции
                               'atlas': (v.get('atlas') or {}).get('have') or (),
                               # чем меряет окно сравнения: найденный предмет крафт судит той же мерой (Desk.for_found)
                               'window': {'plan': arm_plan, 'worn': worn, 'extra': extra, 'limits': lims}}
        desk_from = self._desk_args[lang], self._desk_kw[lang]
        self._warm_want(lang)           # задание 47: новая подпись памяти — прогрев строк «под крафт»
        # окно сравнения и «Верстак» найденного предмета (задание 31): ответ о копии считает одна функция (_copy_rows);
        # «Верстак» зовёт её и тогда, когда окно ушло, а предмет лежит на столе (craft_view, _desk_row)
        self._copy_ctx[lang] = {'cat': arm_cat, 'plan': arm_plan, 'worn': worn, 'extra': extra, 'ilvl': ilvl, 'hero': hero, 'lims': lims,
                                'lims_now': lims_now, 'state': state, 'icons': icons, 'pos': pos, 'gained': v.get('gained'), 'lang': lang,
                                'shut': shut.get(flaskplaces.CHARMS), 'fitted': attrneed.view_fitted(v), 'hands': seats}
        seats.ctx = {k: x for k, x in self._copy_ctx[lang].items() if k != 'hands'}
        # что помешает надеть находку после её верного шага: «УЛУЧШИТЬ» обещает «НАДЕТЬ» (Desk.halts)
        self._desk_kw[lang]['fits'] = functools.partial(self._halts, seats.ctx)
        # флаконы и обереги на «Игре»: ряд под куклой — флакон жизни, ячейки оберегов, флакон маны (вариант А)
        try:
            v['charms'] = self._charm_view(v, plan, worn, extra, ilvl, lang, hero, lims, icons, pos, shut.get(flaskplaces.CHARMS))
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            v['charms'] = None
            i18n.say(tr('Обереги не посчитаны: %s') % e, flush=True)
        # монеты Просперо на «Игре»: ряд «Монеты» под куклой — две ячейки узла «Клинок Просперо» (макет, лист 2)
        try:
            v['coins'] = self._coin_view(v, plan, worn, extra, ilvl, lang, hero, lims, icons, pos)
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            v['coins'] = None
            i18n.say(tr('Монеты не посчитаны: %s') % e, flush=True)
        cp = v.get('copy')
        if not cp or not cp.get('rows') or not self.copied:
            return
        self._keep_after[lang] = {}
        self._copy_rows(cp, self.copied, lang, self._copy_ctx[lang], self._keep_after[lang])
        self._damage_told(cp, lang, self._keep_after[lang])

    def _desk_plan(self, at):
        """Билд шага для «Крафта» (craftdesk.Desk): со слотом самоцветов, без мест, которых он не делает, — флаконов, оберегов, монет."""
        out = jewels.with_slot(coins.strip(flaskplaces.strip(at)))
        # данные игры дочитали (_data_back): посчитанное без них, и тем счётом, что ещё идёт, помнится под другой подписью (Desk.memo_sig)
        return dict(out, dataTurn=self._data_turn) if self._data_turn else out

    @staticmethod
    def _desk_worn(worn):
        """Надетое для «Крафта»: без флаконов и оберегов."""
        return {k: e for k, e in worn.items() if flaskplaces.cell_of(k) is None and str(k).split('/', 1)[0] not in flaskplaces.IDS}

    def _row_bench(self, own, v, desk_from):
        """Из чего Desk «Крафта» со счётом строки руки own (handrow.Rows; craftdesk.Desk.for_row): (args, kw). desk_from — те же у самого
        состояния, v — его «Игра»."""
        (_cat, plan, _at, _worn, _hero, *more), kw = desk_from
        kw = dict(kw, window=dict(kw['window'], plan=own['plan'], worn=own['worn']), fits=functools.partial(self._halts, own))
        if own['moved']:
            roles = self.plan.get('hands') or {}
            # основная рука — для нового предмета, во второй — то, что переложили; что план говорит о базах рук, — о надетых по-старому
            kw['holders'] = {s: h for s, h in kw['holders'].items() if s not in roles.values()}
            if kw['hands'] is not None:
                kw['hands'] = self.hand_takes(v, own['rules'], {hands.MAIN: None, hands.OFF: own['moved']['item']})
        return (own['cat'], plan, self._desk_plan(own['plan']), self._desk_worn(own['worn']), own['hero'], *more), kw

    def _row_own(self, lang, item, row):
        """Свой счёт строки окна row о предмете item (handrow.Rows), каким её посчитал _copy_rows; None — общий."""
        seats = (self._copy_ctx.get(lang) or {}).get('hands')
        return seats.taken.get((id(item), (row or {}).get('row'))) if seats is not None else None

    def _copy_rows(self, cp, item, lang, ctx, keep_after, desk=None):
        """Ответ о скопированном предмете по строкам окна (cp.rows): сравнение со слотом, проверка надевания, строка о
        крафте, зачарование, ответ строки (row.answer, _answer_rows), строка по умолчанию (cp.pick) и слово окна (cp.answer).
        item — копия: у окна — self.copied, у «Верстака» найденного предмета — self.desk (задание 31: тот же ответ той же
        функцией, и после того, как окно ушло); ctx — то, что _stats_view уже посчитал на этом шаге (билд, надетое, герой,
        пределы, атрибуты, картинки); keep_after — предмет после шага у «оставить» (строки боссов окна)."""
        if cp.get('jewel'):
            return self._jewel_rows(cp, item, lang, ctx, keep_after, desk)
        if cp.get('charm'):
            return self._charm_rows(cp, item, lang, ctx, keep_after)
        if cp.get('coin'):
            return self._coin_rows(cp, item, lang, ctx)
        cat = ctx['cat']        # каталог сравнения: с «Уроном оружия», когда план назвал его статы (weapondmg.measured)
        plan, worn, extra, ilvl = ctx['plan'], ctx['worn'], ctx['extra'], ctx['ilvl']
        hero, lims, lims_now, icons = ctx['hero'], ctx['lims'], ctx['lims_now'], ctx['icons']
        seen = item.get('identified', True)
        # чем меряют строку: общим счётом или своим (handrow) — у руки, чей предмет судит не список её слота на этом шаге, и у
        # той, ради которой надетое перекладывают
        seats, own = ctx.get('hands'), {}
        of = lambda row: own.get(row['row']) or ctx         # noqa: E731
        # Правило рук и закрытых мест (hand_fit, row hand): в место, куда предмет при том, что надето, не встанет (no), — ни
        # сравнения, ни «Надеть»; место, куда он встанет, если освободится другое (swap), меряется против ПАРЫ — то, что уйдёт
        # (gone), в счёте «было».
        gone_of = lambda row: [herostats.worn_key((row.get('hand') or {})['gone'])] if (row.get('hand') or {}).get('gone') else []   # noqa: E731
        for row in cp['rows']:
            key = herostats.hero_keys(plan).get(row['slot'])
            if (row.get('hand') or {}).get('state') == 'no':
                row.update(key=key, keep=False, empty=False, verdict='unknown')
                continue
            here, st = (worn.get(key) or {}).get('item'), None
            known = key in worn or bool(gone_of(row))
            if seen:
                # о самом надетом окно говорит то же, что его слот в «Крафте»: общим счётом
                again = here is not None and herostats.signature(here) == herostats.signature(item)
                mine = seats.own(row['slot'], item, gone_of(row)) if seats is not None and not again else None
                if mine:
                    own[row['row']] = seats.taken[(id(item), row['row'])] = mine
                    if mine['moved']:
                        # надетое не уходит: его перекладывают во вторую руку, а уходит то, что было в ней
                        known, line = True, hands.moved_words(cat, mine['moved']['item'])
                        row.update(hand={'state': 'ok', 'why': line, 'line': line, 'shift': mine['moved']['slot']})
                at, _ = flaskplaces.judged((mine or ctx)['plan'], row['slot'], here, item)
                st = herostats.compare((mine or ctx)['cat'], at, row['slot'], key, item, (mine or ctx)['worn'], extra, ilvl, lang=lang,
                                       base=None if mine and mine['moved'] else row.get('base'), hero=(mine or ctx)['hero'], limits=lims, gone=gone_of(row))
            row['key'] = key
            row['keep'] = st is not None       # вещь можно запомнить надетой в этом слоте
            # В слоте ничего нет: ни запомненной вещи, ни отметки базы. Тогда вещь лучше пустого места — кроме той, с которой герой
            # слабее сам: урона или живучести у него меньше, чем с пустым слотом (щит у героя, что бьёт голыми руками).
            row['empty'] = not known and not row.get('held')
            if st is None or not (known or row['empty']):
                # Сравнить не с чем: вещь не опознана, нет данных игры, либо слот отмечен занятым, а что
                # в нём надето, программа не видела (lost) — надетую вещь нужно скопировать и запомнить.
                row['verdict'] = 'unknown'
                row['lost'] = st is not None
                continue
            # строка «база по плану»: роды баз — короткими названиями, как на кнопках этапа («AR/ES»)
            for ln in st['lines']:
                if ln.get('cls') == 'kind':
                    for k in ('want', 'now', 'new'):
                        ln[k + 'Name'] = buildplan.kind_short(cat, ln.get(k), lang)
            self._share_words(st)
            row['st'] = st
            weaker = st['verdict'] == 'worse' and (st.get('by') or {}).get('id') in (herostats.DAMAGE, herostats.SURVIVAL)
            row['verdict'] = st['verdict'] if known or weaker else 'better'
            row['up'], row['down'] = st['up'], st['down']
        self._shares_ask([row.get('st') for row in cp['rows']])
        # Хватит ли герою уровня и атрибутов надеть вещь и не перестанет ли после замены работать что-то
        # из надетого. Надетая уже надета — у неё вопроса нет.
        for row in cp['rows']:
            hand, c = row.get('hand') or {}, of(row)
            if hand.get('state') == 'no':
                # сюда не встанет — это и есть ответ: «НЕ НУЖНО» и почему (hand_fit)
                row['wear'] = wearcheck.describe(cat, c['state'], row['key'], item, hand=hand)
                continue
            if not seen or c['state'] is None or row.get('verdict') == 'worn':
                continue
            row['wear'] = self._wearing(c, row['slot'], row['key'], item, gone_of(row), hand)
        # Строка о крафте под строками сравнения (craftdesk): один ответ — следующий шаг, нехватка стата с пределом, если
        # предмет надеть, или достойна ли белая база синих сфер. Цель крафта — лучше надетого — сравнением самого окна
        # (Desk.for_found: пороги автора, ячейки пояса, база, которую план зовёт по имени); целями числа автора плана (срок,
        # «от N») не становятся: это тревоги, они на «Игре».
        desk = (desk or self.desk_for(lang)) if seen else None     # desk — Desk craft_json до установки (К3(122))
        laid = {}
        for row in cp['rows']:
            # атрибут, которого не хватит, даст руна: дальше герой в этой строке — с ней
            if desk is not None and ((row.get('wear') or {}).get('lacking') or {}).get('short') and row['slot'] not in flaskplaces.IDS and row.get('st'):
                gone = gone_of(row)
                laid[row['row']] = self._cover_row(row, desk.for_row(own.get(row['row'])).for_gone(gone), of(row), item, extra, ilvl, lang, lims, gone)
        # Ответ «оставить или продать» — о предмете, не о руке: у руки, куда он не встанет, он есть, только когда годной
        # руки у предмета нет вовсе (щит при двуручном: другого места у щита нет)
        anywhere = any((r.get('hand') or {}).get('state') != 'no' for r in cp['rows'])
        for row in cp['rows']:
            if anywhere and (row.get('hand') or {}).get('state') == 'no':
                row['craftLine'] = None
                continue
            try:
                # строка руки «нельзя» (годной руки нет вовсе): надеть нельзя — «оставить или продать», как при «ХУЖЕ»;
                # строка swap (двуручное в основную) — против пары, как шапка: вещь другой руки уходит (поправка 5)
                no, gone = (row.get('hand') or {}).get('state') == 'no', gone_of(row)
                d = desk.for_row(own.get(row['row'])) if desk else None
                if not d or row['slot'] in flaskplaces.IDS:
                    # флакон: крафта флаконов нет до задания 3, а качество поднимают и ему
                    row['craftLine'] = self._flask_line(d, item, lang) if d and row.get('verdict') == 'worn' else None
                elif no:
                    row['craftLine'] = self._found_desk(d, row, item).answer(row['slot'], row.get('key'), item, row.get('verdict'),
                                                                                unwearable=True)
                else:
                    row['craftLine'] = self._found_desk(d, row, item, gone).answer(row['slot'], row.get('key'), item, row.get('verdict'), gone=gone,
                                                                                   lacking=(row.get('wear') or {}).get('lacking'))
                    if row.get('verdict') == 'worn':
                        row['more'], row['lack'] = d.more_rows(row.get('key'), item), d.lack_words(row.get('key'))
            except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
                row['craftLine'] = None
                i18n.say(tr('Крафт не посчитан: %s') % e, flush=True)
        # Узел дерева на предмете (зачарование амулета): ответ по статам его не считает — страница говорит о нём
        # строкой: что на копии, что теряется с надетого и чем его зачаровать заново (anoint.py)
        geo = self.tree_geo('tree')
        on_copy = anoint.describe(cat, geo, item, lang)
        if on_copy:
            cp['anoint'] = on_copy
        for row in cp['rows']:
            had = anoint.describe(cat, geo, (worn.get(row.get('key')) or {}).get('item'), lang)
            if had:
                row['anoint'] = had
        # Задание 23: окно сравнения отвечает одним словом — вид ответа у каждой строки (row.answer), слово окна (cp.answer)
        # — ниже, когда строка по умолчанию выбрана
        try:
            self._answer_rows(cp, plan, worn, extra, ilvl, lang, hero, lims, desk, gone_of, icons, item=item,
                              keep_after=keep_after, cat=cat, own=own, laid=laid)
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            # ответа нет, а «Надеть» в окне есть: о том, что она снимет, оно говорит и тогда (о предмете другой руки — строка
            # проверки надевания, об обереге лишней ячейки — _cells_after)
            for row in cp['rows']:
                old = (of(row)['worn'].get(row.get('key')) or {}).get('item')
                row['answer'] = {'kind': 'unknown', 'word': 'unknown', 'offs': [],
                                 'vs': [{'name': gamedata.item_title(cat, old), 'icon': gamedata.item_icon(cat, old, icons)}] if old else []}
            i18n.say(tr('Крафт не посчитан: %s') % e, flush=True)
        itemcopy.forge_answers(cp, worn)    # из этой базы рунами куют базу плана: продать её окно не советует
        # что уходит с героя кроме предмета самого места; у переезда надетое в нём остаётся, а уходит то, что было во второй руке
        out_of = lambda row: [own[row['row']]['moved']['key']] if (row.get('hand') or {}).get('shift') else gone_of(row)     # noqa: E731
        try:
            self._cells_after(cp, item, worn, extra, hero, out_of, icons)
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            i18n.say(tr('Обереги не посчитаны: %s') % e, flush=True)
        self._fitted_after(cp, item, worn, out_of, ctx.get('fitted') or {})
        # Куда вещь пойдёт по умолчанию: слот, где она уже надета; иначе — где она лучше всего. При равном ответе —
        # строка, где план называет именно эту базу (скипетр — во вторую руку, а не в оружие, где годится любое).
        order = {'worn': 0, 'better': 1, 'same': 2, 'worse': 3, 'unknown': 4}
        # рука, куда предмет не встанет, по умолчанию не выбирается (только когда другой нет)
        live = [r for r in cp['rows'] if (r.get('hand') or {}).get('state') != 'no'] or cp['rows']
        cp['pick'] = min(live, key=lambda r: (order.get(r['verdict'], 5), not (r.get('base') or {}).get('byName'),
                                              -(r['st']['score'] if r.get('st') else 0)))['row']
        # задание 23: «лучше» нет — по умолчанию строка, что сказала не продавать (keep)
        if not any(r['verdict'] in ('better', 'worn') for r in live):
            kept = next((r for r in live if (r.get('answer') or {}).get('kind') == 'keep'), None)
            if kept is not None:
                cp['pick'] = kept['row']
        # Предмет уже надет в слоте, где план его сейчас не ждёт, а в другом слоте план называет именно его (скипетр после
        # вознесения: надет во второй руке, а ждут его в оружии) — по умолчанию строка того слота: туда его перекладывают.
        here = next((r for r in cp['rows'] if r['verdict'] == 'worn'), None)
        there = None
        if here is not None and not (here.get('base') or {}).get('to'):
            there = next((r for r in live if r is not here and (r.get('base') or {}).get('byName')), None)
            if there is not None:
                cp['pick'] = there['row']
        # Слот, выбранный для этой копии на странице (кольцо 2 вместо кольца 1), важнее: в него «Надеть» и клавиша в игре.
        chosen = self.copy_pick[1] if self.copy_pick and self.copy_pick[0] == item.get('at') else None
        if any(r['row'] == chosen for r in cp['rows']):
            cp['pick'] = chosen
        else:
            chosen = None
        try:
            cp['answer'] = self._answer_window(cp, here, there, chosen, item=item)
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            cp['answer'] = None
            i18n.say(tr('Крафт не посчитан: %s') % e, flush=True)
        # П4: у предмета на два слота слово окна, его тело, «Надеть» и клавиша в игре — одна строка. Пока игрок слот не
        # выбрал, по умолчанию — строка, что дала слово окна (у «надеть» — где предмет лучше, у «попробовать» — с большим
        # шансом); выбор игрока не перебивается (слово тогда — от его строки, _answer_window)
        said = (cp.get('answer') or {}).get('row')
        if chosen is None and said and said != cp['pick'] and (cp.get('answer') or {}).get('mode') == 'found':
            cp['pick'] = said

    # --- окно сравнения отвечает одним словом (задание 23) -----------------------------------------------------------

    def _wearing(self, c, slot, key, item, gone=(), hand=None):
        """Проверка надевания предмета item на место key слота slot: хватит ли герою уровня и атрибутов, не перестанет ли после замены работать
        что-то из надетого, хватит ли умениям духа. c — чем меряют строку окна (_copy_ctx, handrow.Rows), gone — места вещей, что уходят вместе
        с надетым, hand — правило рук строки. {state, lines, lacking, …} (wearcheck.describe); None — сказать нечего."""
        w, lang, worst = None, c['lang'], lambda state: wearcheck.WORST.index(state or 'ok')      # noqa: E731
        try:
            w = wearcheck.describe(c['cat'], c['state'], key, item, gone=gone, called=self._called_now(slot, item))
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            i18n.say(tr('Требования предмета не сверены: %s') % e, flush=True)
        if (hand or {}).get('line'):
            # что уйдёт из другой руки или места (swap) или «правила рук нет — проверьте в игре» (unknown) — строкой под шапкой
            w = w or {'state': 'ok', 'lines': [], 'hero': None, 'notes': []}
            w['lines'] = list(w.get('lines') or []) + [hand['line']]
            if hand['state'] == 'unknown' and worst(w.get('state')) > worst('check'):
                w['state'] = 'check'
        # Предупреждение о нехватке: после замены духа станет меньше, чем занимают умения, которые в ходу на шаге (limits.py, limitsNow), —
        # говорится всегда, в списке статов слота дух или нет: «ОСТОРОЖНО», как у вещи, без которой перестанет работать надетое
        try:
            short = herostats.shortfall(c['cat'], c['plan'], slot, key, item, c['worn'], c['extra'], c['hero'], c['lims_now'], lang, gone=gone)
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            short = []
            i18n.say(tr('Требования предмета не сверены: %s') % e, flush=True)
        if short:
            w = w or {'state': 'ok', 'lines': [], 'hero': None, 'notes': []}
            w['lines'] = list(w.get('lines') or []) + [tr('%s после замены %s из %s — умениям не хватит') % (
                s['name'], s['after'], s['limit']) for s in short]
            was = w.get('lacking') or {'level': None, 'lacks': [], 'stops': []}
            w['lacking'] = dict(was, lacks=was['lacks'] + [tr('{0} духа').format(s['limit'] - s['after']) for s in short],
                                stops=was['stops'] + [tr('умениям не хватит духа')])
            if worst(w.get('state')) > worst('drop'):
                w['state'] = 'drop'
        return w

    def _halts(self, c, slot, key, item, gone=(), lost=False):
        """Чего не хватит, чтобы надеть предмет, которого у героя ещё нет: находку после её верного шага, белую базу под крафт
        (craftdesk.Desk.halts), — как у строки окна (_wearing: lacking). None — всего хватает. lost — только когда после него что-то перестанет
        работать из-за атрибутов (Desk.costs спрашивает об этом каждый удачный исход крафта; дух она считает сама)."""
        if c['state'] is None:
            return None
        if not lost:
            return (self._wearing(c, slot, key, item, gone) or {}).get('lacking')
        try:
            got = (wearcheck.describe(c['cat'], c['state'], key, item, gone=gone, called=self._called_now(slot, item)) or {}).get('lacking')
        except (KeyError, TypeError, ValueError, AttributeError):
            return None         # о сбое проверки скажет строка окна (_wearing)
        return got if (got or {}).get('stops') else None

    def _answer_rows(self, cp, at, worn, extra, ilvl, lang, hero, lims, desk, gone_of, icons, item=None, keep_after=None,
                     cat=None, own=None, laid=None):
        """Вид ответа у каждой строки окна сравнения (row.answer) — найденный, не надетый предмет:
          wear — надеть: можно (проверка надевания не «нельзя» и не «ОСТОРОЖНО», рука не «нельзя») и лучше надетого или слот
                 пуст;
          keep — не продавать: лучше надетого, а надеть пока нельзя (уровень, атрибуты, умениям не хватит духа); итог героя выше, а
                 живучесть ниже — решать игроку (herostats.hero_word: split); или после своего верного шага лучше
                 надетого после его верного шага (craftdesk.Desk.keep_word — та же мера, что у ответа «Верстака»). Есть верный шаг
                 (step) — страница пишет «УЛУЧШИТЬ», иначе — «ПОЗЖЕ»;
          sell — не нужен: ни того, ни другого; uncounted — программа не знает: уникальный со свойствами, которых она не оценивает, простая
                 копия, крафт не посчитан;
          no — место «нельзя» (правило рук, закрытое место); unknown — сравнить не с чем (не опознан, надетое не запомнено); worn — это и
          есть надетый предмет.
        {kind, word — слово кнопки слота (better / same / worse / empty / no / unknown / worn), why — причина строки, said — чем предмет
        отличается от надетого, словом и числом (craftdesk.differs_by),
        vs — [{name, icon}] надетое, что он сменит (у двуручного — и вещь второй руки), hole — янтарная строка «Не хватит:
        …» (стат с пределом, если надеть), step — у keep с верным шагом: {tools — [{tool, icons}], out — {text, odds},
        caption — «после сущности»}, after — строки о герое для предмета после шага, offs — «не в счёт» / «уйдёт» (всё,
        что есть на предмете и на надетом, но не в строках о герое), same — статы, равные на обоих (не показаны), twin —
        предмет записан в другом слоте того же вида, а этот слот занят: «Надеть» сюда сервер не сделает}. cat — каталог
        сравнения (_copy_ctx); own — свой счёт строк рук: {строка: handrow.Rows}; laid — {строка: {место: вещь с руной атрибута}} (_cover_row)."""
        common = {'cat': cat if cat is not None else self.catalog, 'plan': at, 'worn': worn, 'hero': hero}
        item = item if item is not None else self.copied       # задание 31: и предмет на столе (_copy_rows)
        keep_after = keep_after if keep_after is not None else self._keep_after.setdefault(lang, {})
        seen = item.get('identified', True)
        unique = (item.get('rarity') or '').lower() == 'unique'
        corrupted = bool(item.get('corrupted'))
        twins = self._twin_spots(item, {k.split('/', 1)[0] for k in worn})
        base_desk = desk
        for row in cp['rows']:
            key = row.get('key')
            hand = row.get('hand') or {}
            gone = gone_of(row)
            mine = (own or {}).get(row['row'])
            cat, at, worn, hero = ((mine or common)[k] for k in ('cat', 'plan', 'worn', 'hero'))
            desk = base_desk.for_row(mine) if base_desk is not None else None
            entry = worn.get(key) if key else None
            # сам предмет, когда его перекладывают из другой руки, не уходит
            olds = [x['item'] for x in ([entry] if entry else []) + [worn.get(g) for g in gone] if x and x.get('item')
                    and not (x is not entry and itemcopy.same_item(x['item'], item))]
            place = next((s.get('name') or s['id'] for s in self.plan.get('slots') or () if s['id'] == hand.get('shift')), None)
            vs = [dict({'name': gamedata.item_title(cat, x), 'icon': gamedata.item_icon(cat, x, icons)}, **({'place': place} if place else {}))
                  for x in olds]
            ans = {'kind': 'unknown', 'word': 'unknown', 'why': None, 'vs': vs, 'hole': None, 'step': None, 'after': None,
                   'offs': [], 'same': [], 'twin': bool(twins) and self._twin_blocks(row, twins)}
            row['answer'] = ans
            verdict = row.get('verdict')
            if hand.get('state') == 'no':
                step = self._called_later(row['slot'], item, (self._copy_ctx.get(lang) or {}).get('pos')) if unique else None
                why = tr('по плану с шага «{0}»').format(step) if step else hand.get('line') or hand.get('why')
                ans.update(kind='no', word='no', why=why, later=bool(step))
                continue
            if verdict == 'worn':
                ans.update(kind='worn', word='worn')
                continue
            if verdict == 'unknown' or not seen or not row.get('st'):
                continue
            st = row['st']
            ans['word'] = 'empty' if row.get('empty') and verdict == 'better' else verdict
            ans['offs'], ans['same'] = self._offs(item, st, olds, lang, cat, [x for x in olds if x is not (entry or {}).get('item')])
            # характеристика, которой с предметом кому-то не хватит, решает слово — «не в счёт» её не зовут: числа — янтарной строкой
            short = ((row.get('wear') or {}).get('lacking') or {}).get('attrs') or ()
            ans['offs'] = [o for o in ans['offs'] if o.get('kind') != 'stat' or o['id'] not in short]
            old = (entry or {}).get('item')
            said = ans['said'] = craftdesk.differs_by(st, lang, cat, old)
            # на уникальном предмете есть строка, которой не видят ни герой, ни его урон (или свойств не видно вовсе)
            blind = unique and (not item.get('mods') or any(o['kind'] == 'text' for o in ans['offs']))
            whole, lacking = st.get('whole') or {}, (row.get('wear') or {}).get('lacking')
            if (lacking or {}).get('off'):
                # предмет выключает умение героя: «НЕ НУЖНО», чем бы он ни был хорош и что бы из него ни вышло (решение автора 31.12.2026); а
                # зовёт его план позже — «ПОЗЖЕ»
                step = self._called_later(row['slot'], item, (self._copy_ctx.get(lang) or {}).get('pos')) if unique else None
                better = verdict == 'better' or whole.get('split')
                ans.update(kind='keep' if step else 'sell', why=i18n.join(' · ', [tr('по плану с шага «{0}»').format(step), said]) if step
                           else craftdesk.word_of(st, lang, cat, old, lacking, bool(row.get('empty')))[1] if better
                           else i18n.join(' · ', [said, *lacking['stops']]))
                continue
            put = (laid or {}).get(row['row'])
            if (put or lacking and not lacking.get('level')) and desk is not None and key is not None and row['slot'] not in flaskplaces.IDS and not (
                    unique or corrupted or row.get('empty')) and (verdict == 'better' or whole.get('split')):
                # прежде чем платить руной или ждать атрибута — крафт: по готовой вещи видно, стоит ли она того (слова автора 31.12.2026)
                trial, tried = dict(ans), dict(row)
                if self._craft_first(trial, tried, desk.for_gone(gone), key, item, st, at, worn, extra, ilvl, lang, hero, lims, gone, keep_after, cat, put):
                    ans.update(trial)
                    row['st'] = tried['st']
                    continue
            if verdict == 'better' or whole.get('split'):
                kind, why = craftdesk.word_of(st, lang, cat, old, lacking, bool(row.get('empty')), told=bool((row.get('wear') or {}).get('lines')))
                if kind != 'sell' or unique or corrupted or desk is None:
                    ans.update(kind=kind, why=why)
                    if kind == 'sell':
                        self._not_counted(ans, blind)
                    if kind == 'wear':
                        ans['runes'] = herostats.runes_said(st, self._place_names(at), lang)
                        ans['hole'] = self._short_of(desk, row, key, item, gone)
                    if kind == 'wear' or whole.get('own') and not whole.get('split'):
                        self._decided(ans, st, lang)        # иначе слово решила помеха, а не строка о герое
                    continue
            if row.get('empty'):
                # с пустым слотом герой сильнее; крафта ради пустого слота нет — решает само сравнение
                ans.update(kind='sell', why=tr('пустой слот лучше'))
                self._not_counted(ans, blind)
                self._decided(ans, st, lang)
                continue
            if unique:
                # предмет — цель слота, а решил итог героя (herostats.outdone): кто он для плана и что решило
                aim = (row.get('base') or {}).get('byName') and verdict == 'worse'
                step = self._called_later(row['slot'], item, (self._copy_ctx.get(lang) or {}).get('pos'))
                if step:
                    ans.update(kind='keep', why=i18n.join(' · ', [tr('по плану с шага «{0}»').format(step), said]))
                    continue
                ans.update(kind='sell', why=said)
                self._not_counted(ans, blind)
                if aim:
                    ans['why'] = i18n.join(' · ', [tr('цель плана'), ans['why']])
                if aim:
                    self._decided(ans, st, lang)
                continue
            if row['slot'] in flaskplaces.IDS:
                # Флакон, что не лучше надетого, а база у него лучше («как база — лучше»; лист 6 по базе, дополнение 2):
                # ждёт свойств — той же строкой, что у плитки флакона, «как база: восстановление здоровья 450 → 710»
                # (flaskplaces.base_line); а раньше — уровня героя, если надеть пока нельзя. Надет уникальный — о базе не
                # говорим (как у плитки). Только «Флакон жизни» и «Флакон маны».
                mine, home = flaskplaces.judged(at, row['slot'], (entry or {}).get('item'), item)
                line = (flaskplaces.base_line(cat, mine, row['slot'], entry['item'], item, lang)
                        if row['slot'] in flaskplaces.FLASKS and st.get('basis') == 'better' and entry and entry.get('item')
                        and (entry['item'].get('rarity') or '').lower() != 'unique' else None)
                if line:
                    wait = [tr('ждёт свойства')]
                    if lacking:
                        wait.insert(0, tr('с {0} уровня героя').format(lacking['level']) if lacking.get('level') else tr('надеть пока нельзя'))
                    ans.update(kind='keep', why=i18n.join(' · ', [i18n.join(', ', wait), line]))
                    continue
                # флакон, что не лучше надетого: крафта флаконов нет до задания 3; в списке места нет ничего, что флакон несёт, — «на
                # этом слоте ничего не ищем» (правило всех мест)
                ans.update(kind='sell', why=tr('на этом слоте ничего не ищем') if self._nothing_sought(mine, home) else said)
                continue
            if corrupted:
                ans.update(kind='sell', why=i18n.join(' · ', [said, tr('осквернён — изменить нельзя')]))
                self._told_apart(ans, st, lang)
                continue
            d = desk.for_gone(gone) if (desk and gone) else desk
            if d is None or st.get('whole') and d.nothing_sought(row['slot']):
                # крафту мерить нечем, а итог героя отвечает и без списка
                ans.update(kind='sell', why=said)
                self._told_apart(ans, st, lang)
                continue
            if d.nothing_sought(row['slot']):
                ans.update(kind='sell', why=tr('на этом слоте ничего не ищем'))
                continue
            # задание 24: слово найденного предмета — одна мера с блоком о крафте (Desk.hold_word): «оставить» (верный путь;
            # у белого — только наверняка), «попробовать N%» (шанс синих сфер), «продать» с причиной. Мера — та же, что у
            # шапки (Desk.for_found). Счёт не вышел — «не считаю» и чем предмет отличается: окно отвечает всегда
            try:
                self._hold_answer(ans, row, self._found_desk(d, row, item), key, item, st, at, worn, extra, ilvl, lang, hero, lims,
                                  gone, keep_after, cat, put)
            except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
                keep_after.pop(row['row'], None)
                row['st'] = st
                ans.update(kind='uncounted', why=said, step=None, after=None)
                i18n.say(tr('Крафт не посчитан: %s') % e, flush=True)

    def _cover_row(self, row, desk, c, item, extra, ilvl, lang, lims, gone):
        """Не хватит одного атрибута, а его даст руна (craftdesk.Desk.cover) — строка окна row меряет героя уже с этой руной: ждать нечего, и
        крафт её не ждёт; чем закрыть, скажет wear.cover. Гнездо — то, с которым герой живучее: cover меряет его тем же счётом, что окно. Слова автора
        31.12.2026: «крафт блокируется, хотя это как с рунами параллельные процессы». Ответ — {место: вещь с этой руной} или None."""
        try:
            got = desk.cover(row['slot'], row['key'], item, row['wear']['lacking'])
            st = herostats.compare(c['cat'], c['plan'], row['slot'], row['key'], item, c['worn'], extra, ilvl, lang=lang, base=row.get('base'),
                                   hero=c['hero'], limits=lims, gone=gone, laid=got['laid']) if got else None
            if not ((st or {}).get('whole') or {}).get('pure'):
                return None
            runes, laid = got['runes'], got['laid']
            for ln in st['lines']:
                if ln.get('cls') == 'kind':
                    for k in ('want', 'now', 'new'):
                        ln[k + 'Name'] = buildplan.kind_short(c['cat'], ln.get(k), lang)
            self._share_words(st)
            row.update(st=st, verdict=st['verdict'], up=st['up'], down=st['down'])
            row['wear'] = dict(row['wear'], lacking=None, cover=desk.cover_words(runes))
            return laid
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            i18n.say(tr('Крафт не посчитан: %s') % e, flush=True)
            return None

    def _craft_first(self, ans, row, d, key, item, st, at, worn, extra, ilvl, lang, hero, lims, gone, keep_after, cat, laid):
        """Ответ о крафте предмета, который уже лучше надетого, а надеть его мешает атрибут, — в ans; False — крафта у него нет."""
        try:
            found = self._found_desk(d, row, item)
            # с руной атрибута нужен только верный шаг: нет его — белых баз места (hold_word: fair) ради этого не считают, их счёт стоит секунд
            if laid and found.plain_word(row['slot'], key, item, light=True)['kind'] != 'keep':
                return False
            self._hold_answer(ans, row, found, key, item, st, at, worn, extra, ilvl, lang, hero, lims, gone, keep_after, cat, laid)
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            i18n.say(tr('Крафт не посчитан: %s') % e, flush=True)
            return False
        # с руной атрибута (laid) предмет сильнее надетого уже сейчас: раньше неё — только верный шаг, а пытать удачу можно и на надетом
        return bool(ans.get('step')) and (ans['kind'] == 'keep' or ans['kind'] == 'try' and not laid)

    @staticmethod
    def _not_counted(ans, blind):
        """Уникальный предмет со свойствами, которых программа не оценивает (blind), — «не считаю», и чем он хуже без них."""
        if blind:
            ans.update(kind='uncounted', why=tr('без уникальных свойств — {0}').format(ans['why']) if ans.get('why')
                       else tr('уникальные свойства программа не оценивает'))

    def _called_later(self, slot, item, pos):
        """С какого шага план зовёт этот предмет в слот slot, когда герой до шага не дошёл (pos — нынешний), — название шага. Цель называет сам
        предмет: уникальный, оберег или монету (slotwear.fits); базу, род базы и «любой» план найдёт и потом — ждать с ними нечего. None — не
        зовёт или уже пора."""
        steps = self.plan.get('steps') or []
        idx, got = {s.get('id'): n for n, s in enumerate(steps)}, []
        for g in self.plan.get('goals') or ():
            if g.get('slot') == slot and not g.get('part') and not g.get('stat') and (g.get('unique') or slot in (flaskplaces.CHARMS, coins.ID)):
                at = max(idx.get(g.get('use'), -1), idx.get(g.get('need'), -1) if g.get('unique') else -1)
                if at > (pos or 0) and slotwear.fits(g, item):
                    got.append(at)
        return (steps[min(got)].get('name') or steps[min(got)]['id']) if got else None

    def _called_now(self, slot, item):
        """Зовёт ли план уже на этом шаге в слот slot предмет с запретом на умения (places.bans_of), и это он, item: «Хватка тирании»
        в плане стоит вместе со своим запретом — решил автор плана."""
        if not hands.bans_on(self.catalog, [item]):
            return False
        idx = {s.get('id'): n for n, s in enumerate(self.plan.get('steps') or ())}
        pos = next((c.get('pos') for c in self._copy_ctx.values()), None) or 0
        return any(g.get('slot') == slot and max(idx.get(g.get('use'), 0), idx.get(g.get('need'), 0)) <= pos <= idx.get(g.get('until'), pos)
                   and slotwear.fits(g, item) and places.bans_of(self.catalog, g) for g in self.plan.get('goals') or ())

    @staticmethod
    def _place_names(at):
        """{место: имя его слота} — где меняют руны (herostats.runes_said); at — билд на шаге."""
        names = {s['id']: s.get('name') or s['id'] for s in at.get('slots') or ()}
        return {key: names[sid] for sid, key in herostats.hero_keys(at).items() if sid in names}

    def _short_of(self, desk, row, key, item, gone=()):
        """«Не хватит: холод 44 из 75 · закрыть: …» — янтарной строкой под словом «НАДЕТЬ», слова — ответа блока о крафте (задание 10):
        предмет лучше надетого, а стат с пределом роняет ниже предела. Говорит она и о предмете, у которого есть шаг крафта (ответ
        блока тогда — о шаге), и о том, где шага не бывает: осквернённый, уникальный. Сопротивления — внутри «Живучести героя», и
        нехватку их строки сами не покажут. None — всего хватит."""
        c = row.get('craftLine') or {}
        if c.get('kind') != 'hole' and desk is not None and key is not None and row['slot'] not in flaskplaces.IDS:
            try:
                d = self._found_desk(desk, row, item, gone)
                hole = d.hole(key, item)
                c = d.hole_answer(hole, key, item) if hole else {}
            except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
                i18n.say(tr('Крафт не посчитан: %s') % e, flush=True)
        return {'text': c.get('answer'), 'why': c.get('why'), 'icons': c.get('whyIcons') or []} if c.get('kind') == 'hole' else None

    @staticmethod
    def _found_desk(desk, row, item, gone=()):
        """Desk, который меряет предмет item строки окна row так же, как её шапка: против пары, если вместе с надетым уходит вещь
        другой руки (gone), и мерой окна (Desk.for_found)."""
        return desk.for_gone(gone).for_found(row['slot'], row.get('key'), item, row.get('base'))

    def _flask_line(self, d, item, lang):
        """Надетому флакону с неполным качеством — «Стекольная масса», верным шагом: на картах флакон носят долго (слова автора 31.12.2026 о надетом:
        «он говорит готово, но можно еще накинуть качество»). Видом ответа Desk.answer; None — делать нечего."""
        got = flaskplaces.polish(self.catalog, item, lang) if (d.ilvl or 0) >= craftplan.MAPS_FROM else None
        if not got:
            return None
        name = flaskplaces.BAUBLE
        return {'kind': 'next', 'step': {'act': 'quality', 'tool': d.game.name(name), 'icons': d.icons_of([name]), 'odds': tr('наверняка')}, 'rows': [
            {'label': '', 'text': got['said'], 'odds': tr('наверняка')}, {'label': '', 'text': tr('качество %d → %d%%') % (got['was'], got['top']), 'mut': True}]}

    def _hold_answer(self, ans, row, d, key, item, st, at, worn, extra, ilvl, lang, hero, lims, gone, keep_after, cat=None, laid=None):
        """Слово найденного предмета, что не лучше надетого (задание 24; одна мера с блоком о крафте — Desk.hold_word):
        «оставить» (верный путь; у белого — только наверняка) со строками о герое ПОСЛЕ шага, «попробовать N%» (шанс
        синих сфер или редкого шага), «продать» с причиной — в ответ строки ans. Общий у окна вещи (_answer_rows) и окна
        самоцвета (_jewel_rows, кусок 3): у самоцвета верный шаг жёлтого — жидкая эмоция («после эмоции»). cat — каталог
        сравнения (_copy_ctx)."""
        cat = cat if cat is not None else self.catalog
        wear = row.get('wear') or {}
        h = None if itemcopy.short(item) else d.hold_word(row['slot'], key, item, lacking=wear.get('lacking'), told=bool(wear.get('lines')),
                                                          said=craftdesk.differs_by(st, lang, cat, (worn.get(key) or {}).get('item')) if laid else None)
        if h is None or h['kind'] == 'sell' and h['got'].get('unseen'):
            # простая копия — предмет или надетое, с которым он равен: мест не видно, и «оставить» или «продать» не сказать
            ans.update(kind='uncounted', unseen=True, why=i18n.join(' · ', [
                craftdesk.differs_by(st, lang, cat, (worn.get(key) or {}).get('item')), craftdesk.unseen(worn=h is not None)]))
            return
        got, old = h['got'], (worn.get(key) or {}).get('item')
        after = lambda made: herostats.compare(cat, at, row['slot'], key, made, worn, extra, ilvl, lang=lang, base=row.get('base'),      # noqa: E731
                                               hero=hero, limits=lims, gone=gone, laid=laid)
        if h['kind'] == 'sell':
            ans.update(kind='sell', why=h['why'], **({'how': h['how']} if h.get('how') else {}))
            if laid and not h.get('easy') and got.get('weak') is None and any(s.get('act') == 'essence' for s in got.get('steps') or ()):
                # с руной атрибута герой после сущности другой, чем у счёта крафта
                then = after(d.core.sure(row['slot'], key, item)[0] or item)
                ans['why'] = i18n.join(' · ', [ans['said'], tr('с сущностью — {0}').format(craftdesk.differs_by(then, lang, cat, old))])
            self._told_apart(ans, st, lang)
            return
        if h.get('awaits'):
            # чего-то ждёт сам предмет: средство крафта герою ещё не падает (Desk.awaits) — шага нет, строки о герое обычные; после верного
            # шага его не надеть (Desk.halts) — шаг и строки «после сущности» ниже те же, что у «УЛУЧШИТЬ»: о них и говорит причина
            ans.update(kind='keep', why=h['why'], awaits=True)
            if h['kind'] != 'keep' or h['awaits'] is not True:
                return
        if h.get('ripe'):
            # вещь прошлого, более высокого героя: сейчас крафтить незачем, а с уровня ripe — есть (Desk.ripe): шага нет,
            # строки о герое — обычные
            ans.update(kind='keep', why=h['why'], by=h['by'], ripe=h['ripe'])
            return
        step = d.hold_step(item, h)
        if h['kind'] == 'try':
            # строк о герое нет — у предмета ещё нет будущих чисел (макет, лист 1)
            ans.update(kind='try', why=h['why'], odds=h['p'], oddsText=craftdesk.try_words(h),
                       step=dict(step, ifText=tr('если выпадет') if step['lines'] else None))
            if h.get('dear'):
                ans['dear'] = True          # задание 29: редкий шаг (кость, Сфера возвышения), не синие сферы
            if craftdesk.sure_try(h):
                ans['sure'] = True          # исход известен точно: окно говорит «УЛУЧШИТЬ», а не «ПОПРОБОВАТЬ 100%»
            if h.get('path'):
                ans['path'] = True          # задание 34, шаг 2: «попробовать» полным крафтом
                if h.get('wait'):
                    ans['counting'] = True  # слово уже точно, число ещё считается (Desk.path_rung)
            return
        room = got.get('room') if not h.get('awaits') else None
        if room:
            # задание 26: предмет без сущности по свойствам как надетое после его шага, мест больше — строки о герое
            # обычные (жёлтый и синий — без верного шага, у белого он — Сфера превращения: каким предмет станет, не
            # известно), строка «Свободные места» последней, обведена
            row['st'] = dict(st, lines=list(st.get('lines') or ()) + [d.room_line(room)])
            ans.update(kind='keep', why=h['why'], by=h['by'], dec='room')
            if step['tools']:
                ans['step'] = step          # белому — Сфера превращения; синему — Сфера усиления, когда у него есть цель (задание 30)
            else:
                ans['why'] = i18n.join(' · ', [tr('ждёт свойства'), h['why']])
            return
        white = any(s.get('act') == 'transmute' for s in got['steps'])
        ans.update(kind='keep', why=h['why'],
                   step=dict(step, caption=tr('после эмоции') if any(s.get('act') == 'emotion' for s in got['steps'])
                             else tr('после превращения и сущности') if white else tr('после сущности')))
        # строки о герое — предмет ПОСЛЕ шага против надетого как есть (лист 4 макета)
        st2 = after(got['after'])
        if laid and st2 is not None:
            # с руной атрибута герой после шага другой, чем у счёта крафта: причина — теми же числами, что строки под ней
            then = tr('с сущностью — {0}').format(craftdesk.differs_by(st2, lang, cat, old))
            if st2['verdict'] != 'better':
                ans.update(kind='sell', step=None, why=i18n.join(' · ', [ans['said'], then]))
                return
            ans['why'] = i18n.join(' · ', [tr('сейчас {0}').format(craftdesk.differs_by(st, lang, cat, old)), then])
        if st2 is not None:
            for ln in st2['lines']:
                if ln.get('cls') == 'kind':
                    for k in ('want', 'now', 'new'):
                        ln[k + 'Name'] = buildplan.kind_short(cat, ln.get(k), lang)
            ans['after'] = {'lines': st2['lines'], 'bz': None}
            keep_after[row['row']] = got['after'], st2
            self._decided(ans, st2, lang)
            # стат, что строкой «после сущности» уже назван, в «не в счёт» не повторяется
            ids = {ln.get('id') for ln in st2['lines'] if ln.get('id')}
            ans['offs'] = [o for o in ans['offs'] if o.get('kind') != 'stat' or o['id'] not in ids]

    def _told_apart(self, ans, st, lang):
        """«Решает …» у «НЕ НУЖНО», когда в причине нет числа (herostats.said): решил стат, которого итог героя не видит."""
        whole = (st or {}).get('whole')
        if whole and (whole['own'] or not whole['pure']):
            self._decided(ans, st, lang)

    @staticmethod
    def _two_colors(lines):
        """Среди строк о герое есть и зелёные, и красные — цвета так, как их рисует окно (cxLine): сверх предела, мелкая
        разница, «если остальное равно», пока не решила, строка без разницы и род базы, пока не решил, — без цвета."""
        up = dn = False
        for ln in lines or ():
            d = ln.get('delta') or 0
            if ln.get('cls') == 'kind':
                if not ln.get('decides'):
                    continue
            elif (ln.get('cls') == 'over' or ln.get('minor') or (ln.get('group') == 'tie' and not ln.get('decides'))
                  or not d):
                continue
            up, dn = up or d > 0, dn or d < 0
        return up and dn

    def _decided(self, ans, st, lang):
        """Задание 24, часть Б: что решило ответ «лучше» (НАДЕТЬ; УЛУЧШИТЬ — сравнение «после сущности»; у НЕ НУЖНО причина
        своя, как на листе 1 макета) — когда среди строк о герое есть и зелёные, и красные, в причине «решает X: a → b» (стат
        из st.by, числа героя его строки; без чисел героя — числа предметов), dec — id этой строки (окно её обводит). Строки
        одного цвета — причина прежняя; скорость, чью потерю причина уже назвала (craftdesk.weighed), — не в счёт. Решил стат, которого итог
        героя не видит (herostats.said: без числа), — сказан всегда; прибавка скорости — тоже: она в числе, а какая, число не говорит."""
        by = (st or {}).get('by')
        lines = (st or {}).get('lines') or []
        whole = (st or {}).get('whole') or {}
        if craftdesk.by_seek(st):
            ans['dec'] = by['id']           # причина уже названа (herostats.seek_said): «на шлеме ищем …»
            return
        rest = [ln for ln in lines if not craftdesk.weighed(ln)]
        fast = bool(by) and by.get('id') == herostats.RUN and any(ln.get('id') == herostats.RUN for ln in rest)
        if not by or not (whole.get('own') or whole and not whole['pure'] or fast or self._two_colors(rest)):
            return
        ln = next((x for x in lines if x.get('id') == by.get('id')), None)
        if ln is None:
            return
        name, value = craftdesk.moved(self.catalog, by, ln, lang)
        if craftdesk.stronger(st):
            # что помешало, причина уже назвала (craftdesk.yet): «лучше на 10%, но скорость передвижения 21 → 0%»
            if st['verdict'] == 'worse':
                ans['dec'] = by.get('id')
            return
        # свойство игры: значение — на месте числа её строки, а не после «#»
        ans['by'] = (tr('решает {0}').format(i18n.beside(name, value)) if isinstance(name, i18n.PropName)
                     else tr('решает {0}: {1}').format(name, value))
        ans['dec'] = by.get('id')

    def _answer_window(self, cp, here, there, chosen=None, item=None):
        """Слово окна (cp.answer) — по строкам (row.answer) и строке по умолчанию; chosen — строка, которую игрок выбрал
        сам (П4): слово, шанс и причина найденного предмета — только от неё; item — какой предмет меряют (задание 31).
        Найденный предмет: wear (есть строка «надеть») / keep / try / sell / uncounted / unknown (сравнить не с чем — окно как
        прежде). Надетый (строка worn): слово из ответа блока о крафте надетого — improve («Дальше: средство», наверняка), try (шаг на
        удачу — «ПОПРОБОВАТЬ N%», как находке: Desk.worn_luck), done, replace («на замену»), noinvest (готово; why — почему средство шага не
        стоит тратить: порог F2 по ресурсу), wait (ждёт средства), unchangeable (осквернён), uncounted (из простой копии мест не видно), worn
        (ответа нет); into —
        строка «Надеть в <слот>»: второй слот того же вида пуст (второй такой же предмет; ничего не снимает) или рука, где
        план ждёт этот предмет (скипетр из второй руки в оружие — его перекладывают)."""
        rows = cp['rows']
        by_row = {r['row']: r for r in rows}
        pick = by_row.get(cp.get('pick'))
        if here is not None:
            c = here.get('craftLine') or {}
            kind = c.get('kind')
            small = c.get('small') if kind in ('next', 'yes') else None
            luck = c.get('luck') if kind in ('next', 'yes') and not small else None
            # «УЛУЧШИТЬ» — только наверняка, и там, где шаг выбрал список слота (итог героя не посчитан): шанс — самого шага
            odds = (c.get('step') or {}).get('odds')
            luck = luck or ({'odds': odds, 'why': None} if kind in ('next', 'yes') and not small and odds not in (None, tr('наверняка')) else None)
            word = ('noinvest' if small else ('try' if luck else 'improve') if kind in ('next', 'yes') else kind if kind in ('done', 'wait')
                    else 'unchangeable' if kind == 'stop' else ('replace' if c.get('replace') else 'noinvest')
                    if kind in ('keep', 'no') else 'uncounted' if kind == 'short' else 'worn')
            into = None
            if there is not None:
                into = there['row']
            else:
                empty = next((r for r in rows if r is not here and r.get('empty') and self._same_kind(r['slot'], here['slot'])
                              and (r.get('answer') or {}).get('kind') != 'no' and r.get('keep')), None)
                into = empty['row'] if empty is not None else None
            # блок под словом — сегодняшние строки ответа о крафте надетого (лист 2 макета): средство первой строкой с
            # картинкой, без метки «Крафт» и слова «Дальше:»; подпись «даёт» у первой строки верного шага — лишняя: что
            # даёт, сказано строкой средства
            step = c.get('step') if kind in ('next', 'yes') else None
            lines = [dict(r) for r in c.get('rows') or ()]
            # база, что сама не падает: как её получить — тихой строкой под «искать» (Desk.forge_words)
            lines = [x for r in lines for x in ([r] + ([{'label': '', 'text': r.pop('how'), 'mut': True}] if r.get('how') else []))]
            if step and lines and lines[0].get('label') == tr('даёт'):
                lines[0]['label'] = ''
            # что искать в особых местах и почему руна сильнее не нужна (Desk.more_rows): последними, слова ответа они не меняют
            # а когда у шага есть итог героя (after), — под ним, отдельно: к шагу они не относятся
            more, after = [dict(r) for r in here.get('more') or ()], {'lines': c['gain']} if step and c.get('gain') else None
            if more and after is None:
                lines, more = (lines or ([{'label': '', 'text': c['why']}] if c.get('why') and not small else [])) + more, []
            # intoKind: twin — второй такой же предмет в пустой слот того же вида (тихая кнопка: в начале игры кольцо одно,
            # нажатие по привычке не должно записать второе, которого нет; поправка К3), move — рука, куда его перекладывают
            return {'mode': 'worn', 'kind': word, 'why': luck['why'] if luck else small or here.get('lack'), **({'oddsText': luck['odds']} if luck else {}),
                    'row': here['row'], 'slotName': here.get('slotName'),
                    'into': into, 'intoName': by_row[into].get('slotName') if into else None,
                    'intoKind': ('move' if there is not None else 'twin') if into else None,
                    'tool': {'text': step.get('tool'), 'icons': step.get('icons') or []} if step else None,
                    # герой после верного шага — строками сравнения: итог и его части (Desk.after_step)
                    'after': after, **({'more': more} if more else {}),
                    'lines': lines, 'text': None if lines or step and c.get('gain') else c.get('why'), 'textIcons': c.get('whyIcons') or [],
                    **({'jewel': True} if here.get('slot') == jewels.ID else {})}
        ans = [(r, r.get('answer') or {}) for r in rows]
        if chosen is not None and any(r['row'] == chosen for r, _ in ans):
            # П4, вторая половина: слот выбран игроком — окно говорит о выбранной строке, а не о двух слотах
            ans = [(r, a) for r, a in ans if r['row'] == chosen]
        if all(a.get('kind') == 'no' for _, a in ans):
            # предмет не встанет никуда (щит при двуручном, доспех при «Несущем дожде»): не нужен, и почему — правило рук или закрытого
            # места; план зовёт его позже — ждёт своего шага
            a = next((a for _r, a in ans if a.get('later')), ans[0][1])
            return {'mode': 'found', 'kind': 'keep' if a.get('later') else 'nowear', 'why': a.get('why'), 'row': None}
        live = [(r, a) for r, a in ans if a.get('kind') not in ('no', None)]
        known = [(r, a) for r, a in live if a['kind'] != 'unknown']
        if not known:
            return {'mode': 'found', 'kind': 'unknown', 'why': None, 'row': None}
        wear = [(r, a) for r, a in known if a['kind'] == 'wear']
        if wear:
            r, a = next(((r, a) for r, a in wear if r is pick), wear[0])
            return {'mode': 'found', 'kind': 'wear', 'row': r['row'], 'why': a['why'], 'by': a.get('by'), 'runes': a.get('runes')}
        keep = [(r, a) for r, a in known if a['kind'] == 'keep' and not a.get('ripe') and not a.get('awaits')]
        if keep:
            r, a = next(((r, a) for r, a in keep if r is pick), keep[0])
            return {'mode': 'found', 'kind': 'keep', 'row': r['row'], 'why': a['why'], 'by': a.get('by')}
        # задание 24: «ПОПРОБОВАТЬ N%» — строка по умолчанию, если у неё «попробовать», иначе строка с большим шансом
        tries = [(r, a) for r, a in known if a['kind'] == 'try']
        ripe = [(r, a) for r, a in known if a.get('ripe')]
        if any(a.get('counting') for _, a in tries) and (ripe or len(tries) > 1 and all(r is not pick for r, _ in tries)):
            return None         # какая строка скажет слово, решит число, которое ещё считается: окно ждёт его (_path_hold)
        if ripe and all(a.get('path') and a['odds'] is not None and a['odds'] < craftdesk.DEAR_FLOOR for _, a in tries):
            # вещь не по уровню герою (Desk.ripe): сначала то, что можно сделать сейчас, кроме малого шанса полного крафта
            r, a = min(ripe, key=lambda x: (x[1]['ripe'], x[0] is not pick))
            return {'mode': 'found', 'kind': 'keep', 'row': r['row'], 'why': a['why'], 'by': a['by']}
        if tries:
            r, a = next(((r, a) for r, a in tries if r is pick), max(tries, key=lambda x: x[1].get('odds') or 0))
            return {'mode': 'found', 'kind': 'try', 'row': r['row'], 'odds': a.get('odds'), 'oddsText': a.get('oddsText'),
                    'why': a['why'], **{k: True for k in ('counting', 'sure') if a.get(k)}}
        waits = [(r, a) for r, a in known if a.get('awaits')]
        if waits:
            r, a = next(((r, a) for r, a in waits if r is pick), waits[0])
            return {'mode': 'found', 'kind': 'keep', 'row': r['row'], 'why': a['why'], 'by': None}
        blind = [(r, a) for r, a in known if a['kind'] == 'uncounted']
        if blind:
            # причина — строки по умолчанию
            r, a = next(((r, a) for r, a in blind if r is pick), blind[0])
            return {'mode': 'found', 'kind': 'uncounted', 'row': None, 'why': a.get('why'), 'by': a.get('by')}
        void = next((a for r, a in known if r.get('empty')), None)
        if void is not None:
            # с пустым слотом герой сильнее, чем с этим предметом; на другом месте того же вида — чем предмет отличается от надетого там
            why = [a['said'] for r, a in known if not r.get('empty') and a.get('said')][:1] + [void['why']]
            return {'mode': 'found', 'kind': 'sell', 'row': None, 'why': i18n.join(' · ', why), 'by': void.get('by')}
        # у двух мест (кольца) причина — выбранной строки: там, где предмет ближе всего к надетому
        a = next((a for r, a in known if r is pick), known[0][1])
        return {'mode': 'found', 'kind': 'sell', 'row': None, 'why': a['why'], 'by': a.get('by'), **({'how': a['how']} if a.get('how') else {})}

    # --- самоцветы (работа «Самоцветы», кусок 2): слот без записи в плане, места — взятые героем гнёзда -----------------

    def _jewel_slot(self):
        """Есть ли у героя слот самоцветов: у плана в версии дерева этапа есть гнёзда или герой взял гнездо сам."""
        if jewels.has(self.plan):
            return True
        main, _asc = wearcheck.taken(self.run.events)
        return any(jewels.is_socket(x) for x in main)

    def _worn_counted(self, shut=()):
        """Память надетого, как она идёт в счёт героя: записи слотов как есть, кроме мест, которые закрыл уникальный предмет
        или узел (shut: shut_places), и предметов, чью редкость узел носить не даёт (hands.Rules.refuses); самоцветы — только те,
        что в счёте (jewels.live: гнездо взято, самоцвет вставлен после последнего снятия гнезда)."""
        main, asc = wearcheck.taken(self.run.events)
        # флаконы и обереги (задание 2) в счёт героя для боя не идут — как до их мест: их строк модель боя не знает;
        # монеты Просперо идут, пока узел «Клинок Просперо» у героя взят (без него ячеек нет)
        cells, refuses = coins.hero_cells(asc, self.catalog), self.hand_rules().refuses
        out = {k: e for k, e in (self.run.worn or {}).items() if jewels.node_of(k) is None
               and str(k).split('/', 1)[0] not in (*flaskplaces.IDS, *shut) and not refuses((e or {}).get('item'))
               and (coins.cell_of(k) is None or coins.cell_of(k) <= cells)}
        out.update(self.live_jewels(jewels.spots(self.plan, main)))
        return out

    def _copy_head(self, item):
        """Шапка предмета из копии — одна у окон «Игры» и «Верстака», у лёгкого шага и у полного ответа: {at, name, base, cls, rarity,
        ilvl}; имя, база и класс — словами языка страницы, а не клиента (gamedata.item_words, item_class)."""
        name, base = gamedata.item_words(self.catalog, item)
        return {'at': item.get('at'), 'name': name, 'base': base, 'cls': gamedata.item_class(self.catalog, item),
                'rarity': item.get('rarity'), 'ilvl': item.get('ilvl')}

    def _copy_lost(self, why):
        """Скопированный предмет, ответ о котором сорвался: «?», имя и почему (why — слова faults.why), как у предмета, которому в плане
        нет места. Строк мест нет, а с ними и «Надеть»: надетым такой предмет ронял бы «Игру» и дальше."""
        item = self.copied
        out = {'at': item.get('at'), 'until': self.copy_until, 'name': i18n.Raw(item.get('name') or ''), 'rows': [], 'pick': None,
               'note': i18n.join(' · ', [tr('не посчитано'), why])}
        try:
            out.update(self._copy_head(item), icon=gamedata.item_icon(self.catalog, item, set(self.icon_names())))
        except Exception:       # noqa: BLE001 — сорвалось и название: имя остаётся как в копии
            pass
        return out

    def copied_name(self):
        """Имя скопированного предмета на языке страницы — слово «ГОТОВО» окна (wore)."""
        return gamedata.item_words(self.catalog, self.copied)[0]

    def _res_name(self, res, lang):
        """Название скопированного ресурса, пока ответ о нём считается, — то же, что будет в шапке ответа (invest.title_of): на языке
        страницы. Окон этого языка ещё не открывали (Desk нет) — английское имя из данных игры или строка клиента."""
        desk = (self._desks.get(lang) or (None, None))[1]
        return invest.title_of(desk.game, res) if desk is not None else res.get('en') or i18n.Raw(res['name'])

    def _jewel_copy(self, item):
        """Окно на копию самоцвета: строка на каждое взятое героем гнездо, куда этот самоцвет встанет, — {row: 'jewel:<узел>', slot,
        slotName — «Гнездо N», jewel: {node, n}}; таких у героя ещё нет — одна строка {row: 'jewel:', jewel: {later: True, shut —
        гнёзда взяты, но ни в одно он не встанет}}. Ответ строк и слово окна считает _jewel_rows (из _copy_rows)."""
        out = dict(self._copy_head(item), rows=[], pick=None, note=None, jewel=True)
        if 'tags' in item and not item.get('tags'):
            out['note'] = tr('база «%s» не найдена в данных игры') % item.get('base')
            return out
        if not item.get('identified', True):
            out['note'] = tr('предмет не опознан')
        main, _asc = wearcheck.taken(self.run.events)
        # такой же самоцвет, скопированный из гнезда, переложить можно в любое; второй игра пустит, если предел не выбран
        spots = jewels.spots(self.plan, main, item)
        others = {k: e for k, e in self.live_jewels(spots).items() if not itemcopy.same_item(e['item'], item)}
        for sp in jewels.welcome(self.catalog, item, others, spots):
            out['rows'].append({'row': 'jewel:' + sp['node'], 'slot': jewels.ID, 'slotName': tr('Гнездо %d') % sp['n'],
                                'line': None, 'base': None, 'held': False, 'hand': None, 'jewel': {'node': sp['node'], 'n': sp['n']}})
        if not out['rows']:
            out['rows'].append({'row': 'jewel:', 'slot': jewels.ID, 'slotName': jewels.class_word(self.catalog),
                                'line': None, 'base': None, 'held': False, 'hand': None,
                                'jewel': {'later': True, 'shut': bool(jewels.spots(self.plan, main))}})
        out['pick'] = out['rows'][0]['row']
        return out

    def _jewel_rows(self, cp, item, lang, ctx, keep_after=None, desk=None):
        """Ответ о скопированном самоцвете — та же мера herostats.compare по списку слота самоцветов (действующий список
        этапа: свой или общий), строка на каждое взятое гнездо. Выбор — место, где самоцвет даёт больше всего: пустое
        гнездо, иначе самый слабый вставленный. Ответ один (cp.answer): ВСТАВИТЬ (insert) или НЕ НУЖНО (sell);
        гнёзд у героя ещё нет — ПОЗЖЕ (later), самоцвет судится по списку этапа, где гнёзда появятся, — числами самого
        самоцвета (чисел героя нет: гнезда нет); это тот самоцвет, что уже вставлен, — ГОТОВО (inserted). Причина —
        правда при любом числе вставленных: «в пустое гнездо N»; «лучше на 4%», «хуже на 8%» — против самого слабого; решило то,
        чего итог героя не видит, — «лучше всех вставленных», «лучше N из M вставленных». Кусок 3 (крафт): у строки гнезда — ответ о крафте (Desk.answer, craftLine);
        самоцвет, что не лучше выбранного места, — слово крафта той же мерой, что у вещей (_hold_answer: УЛУЧШИТЬ / ПОЗЖЕ /
        ПОПРОБОВАТЬ N% / НЕ НУЖНО; пустое гнездо — мерка «пустое место»); вставленный (тот же самоцвет) — слово окна
        надетого (_answer_window: УЛУЧШИТЬ / ГОТОВО / НА ЗАМЕНУ / НЕ ВКЛАДЫВАТЬ / ПОКА НЕЧЕМ). Утерянный самоцвет в каждом
        гнезде даёт своё — по узлам в радиусе (seated)."""
        cat = self.catalog
        plan, worn, extra, ilvl = ctx['plan'], ctx['worn'], ctx['extra'], ctx['ilvl']
        hero, lims, icons = ctx['hero'], ctx['lims'], ctx['icons']
        at = jewels.with_slot(plan)
        seen = item.get('identified', True)
        keep_after = keep_after if keep_after is not None else self._keep_after.setdefault(lang, {})
        desk = (desk or self.desk_for(lang)) if seen else None
        here = {}       # строка окна -> самоцвет в её гнезде
        # гнездо держит только уникальный самоцвет, который назвал план: о нём план знает то, чего не покажет ни одно число; прочие виды — решает итог героя
        named = [g for g in jewels.due(self.plan, ctx.get('pos')) if g.get('unique')]
        # есть ли на уникальном самоцвете строка, которой программа не оценивает, — о ней говорит само слово
        unique = item.get('rarity') == 'unique'
        blind = unique and seen and jewelradius.beyond(cat, item)
        for row in cp['rows']:
            later = bool(row['jewel'].get('later'))
            key = None if later else jewels.place(row['jewel']['node'])
            lad = None if later else jewels.ladder(named, row['jewel']['node'], worn)
            said = itemcopy.base_row(lad, named, item)
            if said and (lad['have'] or {}).get('unique') and not said['byName']:
                said.update(delta=-1, wish=True)        # уникальный, которого назвал план, держит гнездо и против самоцвета, о котором план молчит
            elif said and said['byName'] and blind and not lad['have']:
                said.update(delta=1, wish=True)         # и встаёт в него, когда программе его не посчитать; посчитанному решает итог героя
            row['aimed'] = bool(said and said['byName'] and said['to'] != (lad['have'] or {}).get('id'))        # цель плана, которой в гнезде ещё нет
            row['base'] = said and dict(said, to=None)      # отметки у такой цели нет: её состояние — вставленный самоцвет (jewels.closes)
            mine = here[row['row']] = item if later else self.seated(key, item)
            st = None
            if seen:
                try:
                    st = herostats.compare(cat, at, jewels.ID, key, mine, {} if later else worn, extra, ilvl, lang=lang,
                                           base=row['base'], hero=None if later else hero, limits=None if later else lims)
                except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
                    i18n.say(tr('Самоцвет не сравнён: %s') % e, flush=True)
            known = key is not None and key in worn
            row.update(key=key, keep=st is not None and not later, empty=not known and not later)
            if st is None:
                row['verdict'] = 'unknown'
                continue
            if later:
                # числа самого самоцвета: «Энергощит +19%» (герою вставить ещё некуда)
                for ln in st['lines']:
                    pct = ln.get('pctNew') or 0
                    ln['only'] = {'v': pct if pct else ln.get('new') or 0, 'unit': '%' if pct else ln.get('unit') or ''}
            self._share_words(st)
            row['st'] = st
            row['verdict'] = st['verdict']
            if later or not known:
                # пустое гнездо и «гнёзд ещё нет»: лучше пустого — самоцвет, на котором есть стат из списка (как любой
                # предмет лучше пустого слота); сколько он даст герою сейчас, тут не решает — «увеличение» энергощита у
                # героя без энергощита стоит ноль, а гнездо пустым от этого лучше не станет. «Есть стат» — любая строка,
                # которой стат самоцвет считает (itemstats.carried): и «энергощит от фокуса в руках» при щите в руке
                has = itemstats.carried(cat, mine)
                # «Урон героя» и «Выживаемость героя» есть и без самоцвета: у них «есть» — то, что их прибавилось
                gain = row['aimed'] or any(ln['id'] in has or (ln['delta'] if ln['id'] in (herostats.DAMAGE, herostats.SURVIVAL)
                                               else ln.get('pctNew') or ln.get('new') or 0) > 0
                           for ln in st['lines'] if ln.get('cls') not in ('base', 'kind'))
                row['verdict'] = 'better' if gain else 'same'
            # ответ о крафте у строки гнезда (как у вещей: строка о крафте окна, ответ надетого, «Верстак») — по тому же
            # вердикту строки, что у окна: у пустого гнезда — после правила пустого гнезда
            try:
                row['craftLine'] = (self._found_desk(desk, row, mine).answer(jewels.ID, key, mine, row['verdict'])
                                    if desk is not None and not later else None)
            except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
                row['craftLine'] = None
                i18n.say(tr('Крафт не посчитан: %s') % e, flush=True)
            row['up'], row['down'] = st['up'], st['down']
        rows = cp['rows']
        for row in rows:
            st = row.get('st')
            entry = worn.get(row['key']) if row.get('key') else None
            ans = {'kind': 'unknown', 'word': 'unknown', 'why': None, 'vs': [], 'hole': None, 'step': None, 'after': None,
                   'offs': [], 'same': [], 'twin': False}
            row['answer'] = ans
            if entry and entry.get('item'):
                ans['vs'] = [{'name': gamedata.item_title(cat, entry['item']),
                              'icon': gamedata.item_icon(cat, entry['item'], icons),
                              'place': tr('гнездо %d##самоцвет') % row['jewel']['n']}]
            if st is None:
                continue
            ans['offs'], ans['same'] = self._offs(here[row['row']], st, [entry['item']] if entry and entry.get('item') else [], lang)
            v = row['verdict']
            if v == 'worn':
                ans.update(kind='inserted', word='worn', why=tr('Гнездо %d') % row['jewel']['n'])
            elif row['jewel'].get('later'):
                ans.update(kind='later' if v == 'better' else 'sell', word='empty')
            else:
                ans.update(kind='insert' if v == 'better' else 'sell', word='empty' if row['empty'] else v)
                if v == 'better':
                    ans['hole'] = self._short_of(desk, row, row['key'], here[row['row']])
                    ans['runes'] = herostats.runes_said(st, self._place_names(at), lang)
                if row['empty'] and v == 'better':
                    ans['why'] = i18n.join(' · ', [tr('цель плана')] * row['aimed'] + [tr('в пустое гнездо %d') % row['jewel']['n']])
            if v == 'better':
                self._decided(ans, st, lang)
        # выбор: тот же самоцвет уже вставлен — его гнездо; гнёзд ещё нет — строка «позже»; есть пустое гнездо — оно (где
        # самоцвет даёт больше: утерянному — узлы вокруг; поровну — меньший номер); иначе самый слабый вставленный — так же
        order = {'worn': 0, 'better': 1, 'same': 2, 'worse': 3, 'unknown': 4}
        filled = [r for r in rows if not r.get('empty') and not r['jewel'].get('later') and r['verdict'] != 'unknown']
        gives = lambda r: (order.get(r['verdict'], 5), -(r['st']['score'] if r.get('st') else 0))       # noqa: E731
        pick = (next((r for r in rows if r['verdict'] == 'worn'), None)
                or next((r for r in rows if r['jewel'].get('later')), None)
                or min((r for r in rows if r.get('empty')), key=gives, default=None)
                or min(rows, key=gives))
        if pick['verdict'] in ('same', 'worse') and desk is not None and any(here[r['row']] is not item for r in filled):
            pick = self._best_seat(desk, sorted(filled, key=gives), here) or pick
        cp['pick'] = pick['row']
        # гнездо, выбранное игроком для этой копии (карточка гнезда на «Игре»), важнее
        chosen = self.copy_pick[1] if self.copy_pick and self.copy_pick[0] == item.get('at') else None
        if any(r['row'] == chosen for r in rows):
            cp['pick'] = chosen
        row = next(r for r in rows if r['row'] == cp['pick'])
        a = row['answer']
        kind, why = a['kind'], a.get('why')
        step = self._called_later(jewels.ID, item, ctx.get('pos')) if unique and kind == 'sell' else None
        # план ждёт его уже сейчас, но в гнезде, которого у героя ещё нет: до него — в тайник
        waits = tr('по плану с шага «{0}»').format(step) if step else self._jewel_waits(item, worn, ctx.get('pos')) if unique and kind == 'sell' else None
        if kind == 'sell' and not unique and craftdesk.less_sought(row.get('st')):
            # на самоцвете меньше того, что автор плана ищет на самоцветах (seek.py): крафт об этом не спрашивают
            a.update(kind='sell', why=craftdesk.differs_by(row['st'], lang, cat), dec=row['st']['by']['id'])
            cp['answer'] = {'mode': 'found', 'kind': 'sell', 'why': a['why'], 'row': cp['pick'], 'by': None}
            return
        if kind == 'sell' and not row['jewel'].get('later') and row.get('st') is not None and desk is not None:
            # кусок 3: не лучше выбранного места — слово крафта той же мерой, что у вещей (Desk.hold_word)
            try:
                mine = here[row['row']]
                d = self._found_desk(desk, row, mine)
                if unique and not row.get('empty'):
                    a.update(kind='sell', why=d.differs(row['slot'], row['key'], mine))         # уникальный не крафтят
                elif item.get('corrupted') and not unique and not row.get('empty'):
                    # осквернённый — как и предметы прочих мест (_answer_rows)
                    a.update(kind='sell', why=i18n.join(' · ', [d.differs(row['slot'], row['key'], mine), tr('осквернён — изменить нельзя')]))
                    self._told_apart(a, row['st'], lang)
                else:
                    self._hold_answer(a, row, d, row['key'], mine, row['st'], at, worn, extra, ilvl, lang, hero, lims, (), keep_after)
            except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
                i18n.say(tr('Крафт не посчитан: %s') % e, flush=True)
            else:
                if waits:
                    a.update(kind='keep', why=waits)
                elif a['kind'] == 'sell':
                    if blind and row.get('empty'):
                        a['why'] = None         # гнездо пусто: «ничего из списка» о строках, которых программа не знает, не говорят
                    self._not_counted(a, blind)
                    if row['aimed']:
                        a['why'] = i18n.join(' · ', [tr('цель плана')] + ([a['why']] if a['why'] else []))
                cp['answer'] = {'mode': 'found', 'kind': a['kind'], 'why': a.get('why'), 'row': cp['pick'], 'by': a.get('by')}
                if a['kind'] == 'try':
                    cp['answer'].update(odds=a.get('odds'), oddsText=a.get('oddsText'),
                                        **{k: True for k in ('counting', 'sure') if a.get(k)})
                return
        if kind == 'inserted' and (row.get('craftLine') or {}).get('kind'):
            # кусок 3: тот же самоцвет, что вставлен, — слово окна надетого по его ответу о крафте
            cp['answer'] = self._answer_window(cp, row, None, item=item)
            return
        if kind == 'later' and row['jewel'].get('shut'):
            # гнёзда взяты, но этот самоцвет ни в одно не встанет: какое это гнездо — словами игры (строка узла, который его даёт)
            why = i18n.join(' · ', [i18n.find_node_line(x, jewels.ZAROKH) for x in self.tree_lines().get(jewels.ZAROKH) or ()]
                            + [tr('уникальный самоцвет сюда не вставить')])
        elif kind == 'later':
            step = jewels.first(self.plan, item)[0]
            name = next((s.get('name') for s in self.plan.get('steps') or [] if s.get('id') == step), None) if step else None
            why = i18n.join(' · ', [tr('гнёзд ещё нет'), tr('первое по плану — шаг «%s»') % name]) if name else tr('гнёзд ещё нет')
        elif kind == 'sell' and (row.get('empty') or row['jewel'].get('later')):
            # сравнить не с чем — пустое гнездо или гнёзд нет: самоцвет не несёт ничего из списка (о незнакомых строках — _not_counted)
            why = tr('в нём нет ничего из списка самоцветов') if not blind else None
        elif kind == 'insert' and not row.get('empty'):
            better, whole = [r for r in filled if r['verdict'] == 'better'], (row.get('st') or {}).get('whole') or {}
            # решил итог героя — с числом, как у прочих предметов; решило то, чего итог не видит, — словами о вставленных
            why = (herostats.said(row['st'], lang) if whole.get('total') and whole.get('pure') and not whole.get('own') or craftdesk.by_seek(row['st'])
                   else tr('лучше всех вставленных') if len(better) == len(filled)
                   else tr('лучше %d из %d вставленных') % (len(better), len(filled)))
            if row['aimed']:
                why = tr('цель плана') if blind else i18n.join(' · ', [tr('цель плана'), why])
        elif kind == 'sell':
            why = craftdesk.differs_by(row.get('st'), lang, cat)
        if kind == 'sell':
            a.update(kind='keep' if waits else 'sell', why=waits or why)
            if not waits:
                self._not_counted(a, blind)
            kind, why = a['kind'], a['why']
        cp['answer'] = {'mode': 'found', 'kind': kind, 'why': why, 'row': cp['pick'], 'by': a.get('by'), 'runes': a.get('runes')}

    def _jewel_waits(self, item, worn, pos):
        """Почему уникальный самоцвет item держат, хоть герою он сейчас не лучше: план назвал его в гнезде, которого герой ещё не взял, —
        «цель плана · гнездо 2». None — план его не ждёт, он уже вставлен или его гнездо у героя есть (тогда решает итог героя)."""
        main, _asc = wearcheck.taken(self.run.events)
        aim = next((g for g in jewels.due(self.plan, pos) if g['place'] not in main and slotwear.fits(g, item) and jewels.closes(g, worn) is None), None)
        n = aim and jewels.numbers(self.plan, main).get(aim['place'])
        return i18n.join(' · ', [tr('цель плана')] + ([tr('гнездо %d##самоцвет') % n] if n else [])) if aim else None

    def _best_seat(self, desk, rows, here):
        """Гнездо, чьё слово о найденном утерянном самоцвете лучше прочих — порядком окна (_found_answer): «оставить» под эмоцию — где после
        неё итог героя выше; «попробовать» — с большим шансом; «оставить» без шага (не по уровню). Эмоция даёт больше
        там, где взятых узлов много, а не там, где самоцвет сильнее сейчас. rows — строки гнёзд, что не «вставить», сильнейшая первой:
        она и остаётся, когда слова равны. None — везде «продать» или крафт не посчитан."""
        best, mark = None, (0, 0.0)
        for row in rows:
            if craftdesk.less_sought(row.get('st')):
                continue            # на нём меньше того, что автор ищет на самоцветах
            mine, key, got = here[row['row']], row['key'], (0, 0.0)
            try:
                d = self._found_desk(desk, row, mine)
                h = d.hold_word(row['slot'], key, mine) if not itemcopy.short(mine) else {'kind': None}
                if h['kind'] == 'keep' and (h.get('ripe') or h.get('awaits')):
                    got = 1, 0.0
                elif h['kind'] == 'keep':
                    after = h['got'].get('after')
                    got = 3, d.core.raised(row['slot'], key, after, d.core.worn_of(key)) if after is not None else 0
                elif h['kind'] == 'try':
                    got = 2, h.get('p') or 0.0
            except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError):
                pass            # о сбое скажет строка гнезда
            if got > mark:
                best, mark = row, got
        return best

    def _jewel_view(self, plan, worn, extra, ilvl, lang, hero, lims, icons):
        """Самоцветы на «Игре»: None — слота нет (у плана гнёзд нет, герой их не брал). {name — «Самоцветы», tiles —
        [{id — строка окна «jewel:<узел>», n — номер гнезда, node, key, item — плитка вставленного (herostats.slot_item:
        имя, картинка, строки, полоска свойств) или None — гнездо пусто}] по номеру, taken — взятых гнёзд, filled — с
        самоцветом, numbers — {узел: N} (подписи «Гнездо N» на карте дерева)}. Гнездо сняли после вставки — строка в
        журнале страницы (history), самоцвет не в счёте."""
        jw = plan.get('jewels')
        if not jw:
            return None
        cat = self.catalog
        at = jewels.with_slot(plan)
        tiles = []
        for sp in jw['spots']:
            item = None
            if sp['key'] in worn:
                try:
                    item = herostats.slot_item(cat, at, jewels.ID, sp['key'], worn, extra, ilvl, lang, hero=hero, limits=lims)
                except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
                    i18n.say(tr('Самоцвет не посчитан: %s') % e, flush=True)
                if item:
                    item['icon'] = gamedata.item_icon(cat, worn[sp['key']]['item'], icons)
                    # строка «этого стата на самоцвете нет» — только если его вид стат несёт (скорость — на изумруде, не
                    # на сапфире): вид — то же, что класс у вещи слота (herostats.may_carry)
                    mine = set(worn[sp['key']]['item'].get('tags') or ()) & set(jewels.SIMPLE)
                    carry = jewels.carry(cat)
                    item['lines'] = [ln for ln in item['lines'] if not ln.get('missing') or not mine
                                     or mine & set(carry.get(ln['id']) or ())]
            tiles.append({'id': 'jewel:' + sp['node'], 'n': sp['n'], 'node': sp['node'], 'key': sp['key'], 'item': item})
        return {'name': jw['name'], 'tiles': tiles, 'taken': len(tiles), 'filled': sum(1 for t in tiles if t['item']),
                'numbers': jw['numbers']}

    def _same_kind(self, a, b):
        """Слоты одного вида — те же классы предметов (кольцо 1 и кольцо 2; оружие и вторая рука — нет). Места флаконов — тоже, пока
        надеты «Врата на талии»: флаконы здоровья и маны встают в любое."""
        flask = {a, b} <= set(flaskplaces.FLASKS)
        kinds = slotwear.kinds(places.widened(self.plan, self.hand_rules()) if flask else self.plan)
        return a != b and bool(kinds.get(a)) and kinds.get(a) == kinds.get(b)

    def _twin_spots(self, item, at=None):
        """Места памяти надетого, где записан этот же предмет (itemcopy.same_item) — задание 23: второй такой же предмет
        в слоте того же вида «Надеть» не снимает. at — слоты, чью запись память читает (core: wornAt): в месте, которое закрыл
        уникальный предмет, на герое ничего нет. None — все."""
        return [spot for spot, entry in self.run.worn.items() if (at is None or spot.split('/', 1)[0] in at)
                and itemcopy.same_item((entry or {}).get('item'), item)]

    def _twin_blocks(self, row, twins):
        """«Надеть» в эту строку сервер не сделает: предмет записан в другом слоте того же вида, а этот слот занят другим
        предметом (App.wear) — записи не пропадают."""
        sid = row.get('slot')
        if not any(self._same_kind(spot.split('/', 1)[0], sid) for spot in twins):
            return False
        return any(spot.split('/', 1)[0] == sid and (entry or {}).get('item') is not None
                   and not itemcopy.same_item(entry['item'], self.copied) for spot, entry in self.run.worn.items())

    def _offs(self, item, st, worn_items, lang, cat=None, whole=()):
        """«не в счёт» (задание 23, 2.5): всё, что есть на скопированном предмете и на надетом, который он сменит, но не
        вошло в строки о герое. Стат модели героя — {kind: stat, id, name, diff, unit} (разница со знаком и тогда, когда он
        только на одном предмете; числа — без вставок, как само сравнение, herostats.compare). Строка, которую модель не
        читает, и вставка в гнезде (руна: сравнение идёт без вставок) — текстом игры: на скопированном {kind: text, text},
        только на надетом {kind: gone, text}. Равное на обоих не показывается — оно второй частью ответа (для проверки
        полноты: каждая строка предмета — в строках о герое, в «не в счёт» или равна на обоих). Строки, что уже внутри
        «Урона оружия» (weapondmg), «Урона героя» и «Выживаемости героя» (dealt), — не «не в счёт». cat — каталог сравнения (_copy_ctx).
        whole — что из worn_items уходит вместе с вещью слота (вторая рука): в сравнении оно со вставками, и они — обычные его строки."""
        cat = cat if cat is not None else self.catalog
        table = ((cat.get('stats') or {}).get('stats')) or {}
        names = herostats._names(cat, lang)
        shown = {ln.get('id') for ln in st.get('lines') or () if ln.get('id')}.union(*(ln.get('told') or () for ln in st.get('lines') or ()))
        same = set(st.get('same') or ())
        shown |= weapondmg.parts_shown(cat, shown | same)
        # уклонение предмета у героя, который всё уклонение превращает в броню («Стальные нервы»), — уже в строке брони; процентам
        # самого уклонения там множить нечего: они не в счёт. Превращает сам предмет — только с ним: у надетого — до замены, у
        # нового — после
        was_in, now_in = ({sid for sid, to in side.items() if to in shown | same} for side in st.get('turned') or ({}, {}))
        level = self._context()['heroLevel']        # «-1 ко всем характеристикам за уровень» — числом у этого героя
        dealt = st.get('dealt') or {'stats': (), 'lines': ()}
        shown |= set(dealt['stats'])
        # строки, что усиливают бонусы другого надетого предмета и уже в счёте (herostats.shares_told: lines)
        sh = st.get('share') or {}
        shares = {gid for x in [sh] + (sh.get('also') or []) for gid in x.get('lines') or ()}

        def parts(it):
            p = itemstats.at_level(cat, itemstats.passport(cat, it), level)
            if p is None:
                return {}, {}
            asis = any(x is it for x in whole)
            b = p if asis else itemstats.bare(p)
            got = {(sid, ''): v for sid, v in (b.get('stats') or {}).items() if v}
            above = set(b.get('above') or ())
            loose = [ln for ln in p.get('otherLines') or () if (asis or ln.get('src') != 'rune') and ln['text'] not in dealt['lines']
                     and ln.get('of') not in dealt['lines']]        # бонус родства, чья строка меняет урон героя
            # «25% усиление бонусов, полученных от левого надетого кольца», а кольца нет: герою строка сейчас не даёт ничего
            idle = [x for x in p.get('boosts') or () if x['gid'] not in shares]
            loose += [{'shape': x['gid'], 'text': x['text'], 'values': [x['v']]} for x in idle]
            told = {x['gid'] for x in idle}
            # строка, которую план держит в списке ею самой («80% увеличение брони от надетого нательного доспеха»), — уже в строках о
            # герое: статом, который она ему даёт, «не в счёт» её не зовут
            own = {sid for sid in shown if (table.get(sid) or {}).get('own')}
            counted = {y.get('text') for sid in own for y in (p.get('parts') or {}).get(sid) or ()}
            # и строка о нескольких статах сразу («Ваш максимум сопротивлений: 78%»), когда хоть один из них — в строках о герое
            counted |= {y.get('text') for y in b.get('layered') or ()
                        if y['stat'] in own or y['stat'] in shown and y['layer'] in (*itemstats.WORDED, 'capUp')}
            caps = {}       # прибавки к пределу — строка предмета раз на все её статы
            for x in b.get('layered') or ():
                # «больше» стата с «больше» (above) уже внутри его числа у вещи (itemstats.above_value) — второй строкой не идёт; строка
                # «Преобразует всю броню в уклонение» — в строке уклонения; умение, что дарует предмет (aura), — не его свойство
                if (x['stat'] not in table or not x.get('v') or (x['layer'] == 'more' and x['stat'] in above) or x['layer'] == 'aura'
                        or x['layer'] in ('convert', 'convertAll') and x['cls'] in shown):
                    continue
                if x['stat'] not in shown and x.get('text') in counted:
                    continue
                if x['layer'] == 'capUp':
                    # «3% к максимальному сопротивлению огню» — к его пределу, а не к нему самому: строкой игры, а не «сопротивление огню, +3%»
                    if x['stat'] not in shown:
                        caps[x['text']] = dict(itemcopy.stat_line(x['text']), text=x['text'])
                    continue
                if x['layer'] in itemstats.WORDED:
                    # «здоровье в размере 35% от щита нательного доспеха», «на 20% больше брони от него», «у вас отсутствует дух»:
                    # число строки — не число стата; нет строки стата о герое — строка предмета словами игры
                    gid = x.get('gid') or x['cls']
                    if x['stat'] not in shown and gid not in told:
                        told.add(gid)
                        loose.append({'shape': gid, 'text': x['text'], 'values': [x['v']]})
                    continue
                k = (x['stat'], x['layer'])
                got[k] = got.get(k, 0) + x['v']
            for m in () if asis else it.get('mods') or ():
                if isinstance(m, dict) and m.get('kind') == 'rune':
                    loose += [{'shape': sh_, 'text': tx, 'values': list(vs)}
                              for sh_, tx, vs in zip(m.get('shapes') or (), m.get('lines') or (), m.get('values') or ())]
            by, on = {}, itemcopy.lines_on(cat, it, lang)
            for ln in [*loose, *caps.values()]:
                shape = ln['shape']
                if it.get('lang') != lang and shape not in told:
                    # надетое и находка — копии клиентов разных языков: та же ли это строка, говорят её слова на языке страницы
                    here = itemcopy.stat_line(on(ln['text']))
                    shape = itemstats.own_line(cat, lang, here['shape'], here['values'])[0]
                by.setdefault(itemstats.norm(shape), []).append(dict(ln, on=on))
            return got, by
        a, la = parts(item)
        b, lb = {}, {}
        for it in worn_items:
            x, lx = parts(it)
            for k, v in x.items():
                b[k] = b.get(k, 0) + v
            for k, ls in lx.items():
                lb.setdefault(k, []).extend(ls)
        out, eq, why = [], [], self._uncounted()
        if why and any(geardmg.touches(cat, it) for it in [item, *worn_items]):
            out.append({'kind': 'text', 'line': None, 'text': why})

        def told(kind, ls):
            # строка предмета: line — текстом копии, как в подсказке игры: без пределов броска, что дописывает подробная копия
            # («10(8-11)%»), — по нему её узнают дальше (зачарование, оберег, монета); text — она же на языке страницы
            for x in ls:
                t = ' '.join(itemcopy.RE_RANGE.sub('', x['text']).split())
                here = x['on'](t)
                yield {'kind': kind, 'line': t, 'text': (tr('уйдёт: %s') if kind == 'gone' else tr('не в счёт: %s')) % here}

        feeds, inside = {}, set(dealt['lines'])     # строка предмета -> статы, которым она даёт число; строки внутри урона и живучести
        for p in (itemstats.passport(cat, it) or {} for it in [item, *worn_items]):
            for sid, xs in [*(p.get('parts') or {}).items(), *((x['stat'], [x]) for x in p.get('layered') or ())]:
                for x in xs:
                    feeds.setdefault(x.get('text'), set()).add(sid)

        def said(it, sid, layer):
            # строки предмета, что дают стат sid (layer — слоем): у «от 3 до 9 урона» в паспорте два числа одной строки, «больше» стата с
            # above — внутри его числа; вставки — в loose
            p, on = itemstats.passport(cat, it) or {}, itemcopy.lines_on(cat, it, lang)
            real = lambda x: x.get('text') and (x['src'] != 'rune' or any(w is it for w in whole))        # noqa: E731
            rows, more = ([x for x in xs or () if real(x)] for xs in ((p.get('parts') or {}).get(sid), p.get('layered')))
            got, deep = [] if layer else rows[::2 if (table.get(sid) or {}).get('scale') else 1], layer or sid in (p.get('above') or ()) and 'more'
            return [{'text': x['text'], 'on': on} for x in got + [x for x in more if x['stat'] == sid and x['layer'] == deep]]

        def gifts(it):
            # умения с уровнем, что дарует предмет: {умение: его строка — «Дарует умение: Слепящий свет 13 уровня»}. None — она стоит среди
            # свойств, с ними и названа. Скопировал клиент другого языка — та же строка словами игры на языке страницы («Дарует умение:
            # Слепящий свет 13 (Макс. уровень 15)»: слова «уровня» у неё нет); строки нет (белая база) — подпись и название
            pack = (gamedata.names_pack(cat, lang) or {}).get('names') or {}
            head, most = (x if lang == 'en' else pack.get(x) for x in ('Grants Skill', 'Max Level'))
            if not head or not gamedata.grant_level(cat, it):
                return {}
            got = {g['skill']: '%s: %s' % (head, g['title']) for g in gamedata.item_grants(cat, it)}
            for i, g in gamedata.grant_lines(cat, it):
                if i is None or (it.get('lang') or 'ru') == lang:
                    got[g['skill']] = None if i is None else it['plain'][i]['text']
                    continue
                got[g['skill']] = ('%s: %s' % (head, gamedata.gem_name(cat, lang, g['skill'])) + (' %d' % g['level'] if g['level'] else '')
                                   + (' (%s %d)' % (most, g['max']) if g['max'] and most else ''))
            return got
        # умения, чья аура уже в строках о герое («Спасение от хаоса» — в его сопротивлении хаосу)
        lit = {name for name, rows in itemstats.auras(cat).items() if all(s in shown for s, _by in rows)}
        # стат, что зовётся строкой игры (свойство игры, стат флакона), -> её ключ
        by_line = lambda s: table[s].get('line') or '#' in (names.get(s) or (s,))[0] and (table[s].get('ids') or (None,))[0]      # noqa: E731
        for k in list(a) + [k for k in b if k not in a]:
            sid = k[0]
            x, y = (0 if sid in side and not k[1] else got.get(k, 0) for got, side in ((a, now_in), (b, was_in)))
            if sid in shown or not x and not y:
                continue
            if (table.get(sid) or {}).get('granted'):
                # умение дарует один предмет или каждый своё: которое — говорит строка, а не разница уровней
                both = gifts(item), {n: t for w in worn_items for n, t in gifts(w).items()}
                new, old = ({n: t for n, t in side.items() if n not in lit} for side in both)
                if any(both) and not new and not old:
                    continue
                if set(new) != set(old):
                    for kind, ours, theirs in (('text', new, old), ('gone', old, new)):
                        out += told(kind, [{'text': t, 'on': str} for n, t in ours.items() if t and n not in theirs])
                    continue
                # умения те же, другие у них только уровни: каждое — своим названием, а не «уровень дарованного умения»
                now, was = dict(gamedata.grants_now(cat, item)), {n: lv for w in worn_items for n, lv in gamedata.grants_now(cat, w)}
                ups = [n for n in new if n in now and n in was and now[n] != was[n]]
                if ups:
                    out += [{'kind': 'text', 'line': None, 'text': tr('не в счёт: %s') % self._skill_levels(cat, n, was[n], now[n])} for n in ups]
                    continue
            if sid in same or abs(x - y) < 1e-9:
                eq.append(sid)
                continue
            d, rec = x - y, table.get(sid) or {}
            name = (names.get(sid) or (sid, sid))[0]
            # стат, который зовётся строкой игры (свойство игры, стат флакона: «#% увеличение урона хаосом»), — самой строкой предмета:
            # число в ней на своём месте, и справа его нет. Она на обоих предметах — одной строкой с обоими числами, как у строк о герое
            # (cxLine): «8 → 12% увеличение урона хаосом», справа — разница
            both, line = None, not k[1] and sid in table and by_line(sid)
            new, old = said(item, *k), [s for w in worn_items for s in said(w, *k)]
            if line:
                # ту же строку («12% к сопротивлению всем стихиям») считает и стат со своим именем — его строка о ней и говорит
                if any(s in shown | same or not by_line(s) for s in itemstats.fed_with(cat, sid)):
                    continue
                here, new, old = new + old, *([s for s in xs if s['text'] not in inside] for xs in (new, old))
                if here and not new and not old:
                    continue
                if x > 0 and y > 0 and bool(new) == bool(old):
                    both = i18n.fill(gamedata.line_text(cat, line, lang), '%g → %g' % (y, x), gamedata.prop_plus(cat, sid))
                if not both and (new or old):
                    out += [*told('text', new), *told('gone', old)]
                    continue
            elif new + old and all(s['text'] in inside and not (feeds[s['text']] - {sid}) & shown for s in new + old):
                continue        # каждая строка, что его даёт, — внутри урона или живучести героя, и не другим статом («ко всем характеристикам»)
            # имя стата в строке — со строчной по правилу языка (i18n.low: «энергетический щит», «energy shield»; немецкое
            # существительное — с прописной); своё имя автора — его словами: строчная только первая буква, и то если
            # дальше заглавных нет (по-немецки — как есть)
            if both:
                name = both
            elif not rec.get('own'):
                name = i18n.low(name, lang)
            elif lang != 'de' and name[1:] == name[1:].lower():
                name = name[:1].lower() + name[1:]
            out.append({'kind': 'stat', 'id': sid, 'name': name, 'text': tr('не в счёт: %s') % name,
                        'diff': int(d) if float(d).is_integer() else round(d, 2),
                        'unit': '%' if k[1] else rec.get('unit') or ''})

        for k, ls in la.items():
            if [x['values'] for x in ls] == [x['values'] for x in lb.get(k, [])]:
                eq.append(k)
                continue
            out += told('text', ls)
        for k, ls in lb.items():
            if k in la and [x['values'] for x in ls] == [x['values'] for x in la[k]]:
                continue
            out += told('gone', ls)
        # задание 35, Д: строка зачарования надетого амулета («уйдёт: Активирует …») — с меткой: имя узла и рецепт на
        # языке страницы (anoint.describe); вид пишет «уйдёт: зачарование «узел»» и «заново: …»; метки нет — как было
        geo = self.tree_geo('tree')
        for w in worn_items:
            nodes = anoint.on_item(cat, geo, w)
            if not nodes:
                continue
            head, tail = anoint._pack(cat, geo, w.get('lang') or 'en')[:2]
            lines = {' '.join((head + a['name'] + tail).split()): d for a, d in zip(nodes, anoint.describe(cat, geo, w, lang))}
            for o in out:
                if o['kind'] == 'gone' and o['line'] in lines and 'anoint' not in o:
                    o['anoint'] = lines[o['line']]
        return out, eq

    # --- флаконы и обереги (работа «Флаконы и обереги», задание 2): обереги — по ячейкам героя ---------------------------

    def _craft_plan(self, rules=None):
        """План, каким его видит «Крафт» до задания 3: без мест флаконов и оберегов (предмет такого класса на «Верстаке» —
        как до их мест: «класс не из плана»). rules — правила рук героя: в руки идёт и то, что пускают его исключения."""
        plan = places.widened(self.plan, rules) if rules else self.plan
        return dict(plan, slots=[s for s in plan.get('slots') or []
                                 if s.get('id') not in flaskplaces.IDS and s.get('id') != coins.ID])

    def _nothing_sought(self, at, slot):
        """В действующем списке места флакона нет ни одного стата, который флакон несёт: «на этом слоте ничего не ищем»."""
        lst = herostats.slot_list(at, slot)
        if lst is None or seek.stats_of(at, slot)[1]:
            return False
        ids = {x.get('id') if isinstance(x, dict) else x for g in buildstage.GROUPS for x in lst.get(g) or ()}
        return not ids & set(flaskplaces.place_stats(self.catalog, slot))

    def _charm_slot(self):
        """Есть ли у плана место «Обереги» (места игры: places.apply)."""
        return any(isinstance(s, dict) and s.get('id') == flaskplaces.CHARMS for s in self.plan.get('slots') or ())

    def _cells_open(self, worn, hero, extra, minus=(), plus=None):
        """Сколько ячеек оберегов у героя: готовый стат «Ячейки для оберегов» — строки надетого (без самих оберегов), узлы
        дерева и восхождения, награды (модель героя; без неё — сумма вещей и extra). minus — места памяти, чьи вещи уходят,
        plus — вещь, что встаёт вместо них. Не больше flaskplaces.MAX_CELLS."""
        cat = self.catalog
        pairs = []
        for k, e in (worn or {}).items():
            if k in minus or flaskplaces.cell_of(k) is not None or not (e or {}).get('item'):
                continue
            pairs.append((itemstats.passport(cat, e['item']) or herostats.EMPTY, e['item'].get('cls_id')))
        if plus is not None:
            pairs.append((itemstats.passport(cat, plus) or herostats.EMPTY, plus.get('cls_id')))
        n = None
        if hero is not None:
            tot = heromodel.totals(cat, hero, pairs, detail=False, only={flaskplaces.CELLS})
            n = (tot.get(flaskplaces.CELLS) or {}).get('total')
        if n is None:
            n = sum(((p or {}).get('stats') or {}).get(flaskplaces.CELLS, 0) for p, _c in pairs) + (extra or {}).get(flaskplaces.CELLS, 0)
        return max(0, min(flaskplaces.MAX_CELLS, int(n or 0)))

    def _cells_top(self, worn, hero, extra):
        """Открытые ячейки: насчитанные (_cells_open) — и ячейка, куда оберег уже надет сверх них (её открыл тот, кто надел)."""
        cells = flaskplaces.worn_cells(worn)
        return max([self._cells_open(worn, hero, extra)] + list(cells))

    def _cell_opener(self, worn, gained=None, pos=None):
        """Что откроет следующую ячейку по плану — словами, тем же счётом, что ячейки плана (flaskplaces.plan_cells на шаге):
        пояс плана («откроет пояс с 2 ячейками»; уникальный пояс периода — «откроет «Волшебная кровь (Mageblood)»»), уникальный
        с ячейками на другом месте, которого на герое нет, награда («откроет «Медальон (Medallion)» · шаг «Долина Титанов»»),
        узел («откроет узел «…»»); нечему — None."""
        cat = self.catalog
        idx = {s.get('id'): i for i, s in enumerate(self.plan.get('steps') or [])}
        belt = (worn.get(herostats.worn_key('belt')) or {}).get('item')
        has = ((itemstats.passport(cat, belt) or {}).get('stats') or {}).get(flaskplaces.CELLS, 0) if belt else 0
        _n, rows = flaskplaces.plan_cells(cat, self.plan, pos or 0, idx)
        by_id = {g.get('id'): g for g in self.plan.get('goals') or () if isinstance(g, dict)}

        def wears(row):
            it = (worn.get(herostats.worn_key(row['slot'])) or {}).get('item')
            g = by_id.get(row.get('goal'))
            return bool(it and g and slotwear.fits(g, it))
        for r in rows:
            if r['what'] == 'belt' and has < r['n']:
                return tr('откроет пояс с %d ячейками') % r['n']
            if r['what'] == 'unique' and not wears(r):
                return tr('откроет «%s»') % r['title']
        done = bool((gained or {}).get(flaskplaces.CELLS))
        for g in self.plan.get('goals') or ():
            if flaskplaces.is_cell_reward(g) and not done:
                step = (self.plan.get('steps') or [])[idx[g['need']]] if g.get('need') in idx else None
                return (tr('откроет «%s» · шаг «%s»') % (flaskplaces.reward_title(g), step.get('name') or step['id'])
                        if step else tr('откроет «%s»') % flaskplaces.reward_title(g))
        main, asc = wearcheck.taken(self.run.events)
        have = set(main) | set(asc)
        want = set()
        for key in ('tree', 'ascendancy'):
            ph = buildstage.version(self.plan, key, pos or 0) or {}
            want.update(n.get('id') for n in ph.get('nodes') or () if isinstance(n, dict))
        for node in flaskplaces.cell_nodes(cat):
            if node['id'] in want and node['id'] not in have:
                return tr('откроет узел «%s»') % i18n.NodeName(node['name'], node['id'], node['name'])
        return None

    def _charm_copy(self, item):
        """Окно на копию оберега: строка на каждую ячейку {row: 'charm:<N>', slot: 'charms', slotName — «Ячейка N», cell: {n}};
        какие из них открыты и ответ строк — _charm_rows (из _copy_rows: ячейки героя знает модель героя)."""
        out = dict(self._copy_head(item), rows=[], pick=None, note=None, charm=True)
        if 'tags' in item and not item.get('tags'):
            out['note'] = tr('база «%s» не найдена в данных игры') % item.get('base')
            return out
        if not item.get('identified', True):
            out['note'] = tr('предмет не опознан')
        for n in range(1, flaskplaces.MAX_CELLS + 1):
            out['rows'].append({'row': 'charm:%d' % n, 'slot': flaskplaces.CHARMS, 'slotName': tr('Ячейка %d') % n,
                                'line': None, 'base': None, 'held': False, 'hand': None, 'cell': {'n': n}})
        out['pick'] = out['rows'][0]['row']
        return out

    def _charm_rows(self, cp, item, lang, ctx, keep_after=None):
        """Ответ о скопированном обереге — мера herostats.compare по списку места «Обереги», строка на каждую открытую ячейку
        (ячеек нет — одна строка «позже»; место закрыл взятый узел — одна строка «НЕ НУЖНО» с причиной, как у прочих закрытых
        мест). Правила (макет, листы 4б–4г, ответы ведущей):
          * тот же оберег уже надет — его ячейка, ГОТОВО; а ничего герою не даёт (charmuse) — НА ЗАМЕНУ и почему; польза — только в
            свойстве, которого программа не знает, — НЕ СЧИТАЮ;
          * такой же базы в ячейке — сравнение с ним: лучше — НАДЕТЬ, иначе НЕ НУЖНО «такой же в ячейке N лучше»;
          * герою ничего не даёт — НЕ НУЖНО и почему («огонь уже 83% из 75%»); в пустую ячейку оберег плана надевают и такой;
          * в ячейке оберег, который герою ничего не даёт, — НАДЕТЬ вместо него, есть новый в плане или нет; и в пустую ячейку тоже;
          * у периода есть цели-обереги, а этого оберега среди них нет — НЕ НУЖНО «такого оберега в плане нет» (F2 надевает);
          * оберег из плана: пустая ячейка — НАДЕТЬ «в пустую ячейку N»; иначе ячейка с оберегом не из плана — НАДЕТЬ вместо
            него; иначе нужен раньше самого позднего надетого — НАДЕТЬ вместо того; иначе ПОЗЖЕ «пустой ячейки нет · откроет
            …» (F2 тусклая, «вместо» — самый поздний);
          * его цель уже закрыл оберег в другой ячейке M (spare) — плану второй не нужен: такой же базы и не хуже —
            НЕ НУЖНО «такой же в ячейке M лучше»; иначе вместо оберега не из плана — мера списка, вместо оберега плана — ПОЗЖЕ;
          * у периода целей-оберегов нет — мера списка, как у самоцветов: пустая ячейка, иначе самый слабый надетый; списка план не
            написал, а базы разные — ПОЗЖЕ, когда план зовёт его потом, иначе НЕ СЧИТАЮ: что нужнее, решает игрок.
        Слово ячейки — о самих оберегах: базы разные, работают оба, списка нет — «другой», а не «лучше» или «хуже»."""
        cat = self.catalog
        plan, worn, extra, ilvl = ctx['plan'], ctx['worn'], ctx['extra'], ctx['ilvl']
        hero, lims, icons, pos = ctx['hero'], ctx['lims'], ctx['icons'], ctx.get('pos')
        seen = item.get('identified', True)
        cells = flaskplaces.worn_cells(worn)
        place = dict(cp['rows'][0], row='charm:', slotName=herostats.class_word(cat, flaskplaces.CLASS[flaskplaces.CHARMS], lang))
        why = ctx.get('shut')
        if why:
            hand = {'state': 'no', 'why': why, 'line': why}
            cp['rows'] = [dict(place, cell={'n': None}, key=None, keep=False, empty=False, verdict='unknown', craftLine=None, hand=hand,
                               wear=wearcheck.describe(cat, ctx.get('state'), None, item, hand=hand),
                               answer={'kind': 'no', 'word': 'no', 'why': why, 'vs': [], 'hole': None, 'step': None, 'after': None,
                                       'offs': [], 'same': [], 'twin': False})]
            cp['pick'], cp['answer'] = 'charm:', self._answer_window(cp, None, None, item=item)
            return
        top = self._cells_top(worn, hero, extra)
        rows = [r for r in cp['rows'] if r['cell'].get('n') and r['cell']['n'] <= top]
        if not rows:
            rows = [dict(place, cell={'n': None, 'later': True})]
        cp['rows'] = rows
        idx = {s.get('id'): i for i, s in enumerate(self.plan.get('steps') or [])}
        goals = sorted(flaskplaces.period_goals(self.plan, pos, idx),
                       key=lambda g: idx.get(g.get('need'), len(idx)))
        fit = flaskplaces.assign(goals, cells, slotwear.fits)
        holder = {n: gid for gid, n in fit.items()}
        by_id = {g['id']: g for g in goals}
        mine = (next((g for g in goals if slotwear.fits(g, item) and g['id'] not in fit), None)
                or next((g for g in goals if slotwear.fits(g, item)), None))
        need = lambda g: idx.get((g or {}).get('need'), len(idx))      # noqa: E731
        same_base = lambda e: bool(e) and (e.get('item') or {}).get('base_en') == item.get('base_en')    # noqa: E731
        # что у героя работает из действия нового и надетых оберегов
        have = charmuse.facts(cat, hero, worn, sum(wearcheck.taken(self.run.events), []), self.tree_values())
        use = charmuse.of(cat, item, have, lang) if seen else None
        uses = {n: charmuse.of(cat, e['item'], have, lang) for n, e in cells.items() if e.get('item')}
        idle = lambda u: u is not None and u.idle       # noqa: E731
        gauge, usual = flaskplaces.charm_measure(cat, plan)
        for row in rows:
            n = row['cell'].get('n')
            later = n is None
            key = None if later else flaskplaces.cell_key(n)
            st = None
            if seen:
                try:
                    # своими числами, без героя: оберег держит его сопротивление секунды, и запас сверх предела ничего не решает
                    st = herostats.compare(cat, gauge, flaskplaces.CHARMS, key, item, {} if later else worn, extra, ilvl, lang=lang,
                                           prep={'passport': charmuse.measured(cat, have)})
                except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
                    i18n.say(tr('Оберег не сравнён: %s') % e, flush=True)
            entry = cells.get(n) if n else None
            row.update(key=key, keep=st is not None and not later, empty=entry is None and not later, craftLine=None)
            if st is None:
                row['verdict'] = 'unknown'
                continue
            row['st'] = st
            row['verdict'] = st['verdict'] if entry else 'better'
            if entry and st['verdict'] != 'worn':
                gone = idle(uses.get(n))
                own = (('same' if gone else 'worse') if idle(use) else 'better' if gone else 'other' if usual and not same_base(entry) else None)
                if own:         # решили не числа оберегов
                    row['verdict'], st['by'] = own, None
            charmuse.lines(st, use, uses.get(n), same_base(entry))
            row['up'], row['down'] = st['up'], st['down']
            if not later and row['verdict'] != 'worn' and ctx.get('state') is not None:
                # хватит ли уровня надеть (у оберега требование уровня) — как у вещей (wearcheck)
                try:
                    row['wear'] = wearcheck.describe(cat, ctx['state'], key, item)
                except (KeyError, TypeError, ValueError, AttributeError) as e:
                    i18n.say(tr('Требования предмета не сверены: %s') % e, flush=True)
        # «такой же в ячейке N лучше» — только когда он и правда лучше; равный — «не хуже»
        alike = lambda n, v: (tr('такой же в ячейке %d лучше') if v == 'worse' else tr('такой же в ячейке %d не хуже')) % n      # noqa: E731
        # ячейки с оберегом такой же базы, который новый не лучше
        twins = [r['cell']['n'] for r in rows if r['cell'].get('n') and r.get('verdict') != 'better'
                 and same_base(cells.get(r['cell']['n']))]
        for row in rows:
            n = row['cell'].get('n')
            entry = cells.get(n) if n else None
            ans = {'kind': 'unknown', 'word': 'unknown', 'why': None, 'vs': [], 'hole': None, 'step': None, 'after': None,
                   'offs': [], 'same': [], 'twin': False}
            row['answer'] = ans
            if entry and entry.get('item'):
                ans['vs'] = [{'name': gamedata.item_title(cat, entry['item']),
                              'icon': gamedata.item_icon(cat, entry['item'], icons), 'place': tr('ячейка %d') % n}]
            st = row.get('st')
            if st is None:
                continue
            offs, ans['same'] = self._offs(item, st, [entry['item']] if entry and entry.get('item') else [], lang)
            # «когда срабатывает» (неявное свойство оберега) — свойство базы, не стат: в «не в счёт» и «уйдёт» его нет
            when = {' '.join(itemcopy.RE_RANGE.sub('', t).split())
                    for it in [item] + ([entry['item']] if entry and entry.get('item') else [])
                    for m in it.get('mods') or () if m.get('kind') == 'implicit' for t in m.get('lines') or ()}
            ans['offs'] = charmuse.offs([o for o in offs if not (o.get('kind') in ('text', 'gone') and o.get('line') in when)],
                                        use, uses.get(n) if entry else None, same_base(entry))
            v = row['verdict']
            ans['word'] = 'empty' if row.get('empty') else v
            spare = mine is not None and fit.get(mine['id'], n) != n        # цель закрыта оберегом в другой ячейке
            if row['cell'].get('later'):
                ans.update(kind='later', why=i18n.join(' · ', [x for x in (tr('ячеек ещё нет'), self._cell_opener(worn, ctx.get('gained'), pos)) if x]))
            elif v == 'worn':
                ans.update(kind='worn', word='worn')
                if idle(use):
                    row['craftLine'] = {'kind': 'keep', 'replace': True, 'why': tr('ничего вам не даёт: {0}').format(use.why())}
                elif use is not None and use.doubt:
                    row['craftLine'] = {'kind': 'short', 'why': tr('без уникальных свойств ничего вам не даёт: {0}').format(use.why())}
            elif idle(use) and not (entry is None and mine is not None):
                ans.update(kind='sell', why=use.why())
            elif same_base(entry):
                if v == 'better':
                    ans.update(kind='wear', why=herostats.said(st, lang))
                else:
                    ans.update(kind='sell', why=alike(n, v))
            elif idle(uses.get(n)) and not (spare and twins):
                ans.update(kind='wear', why=tr('надетый в ячейке %d ничего вам не даёт') % n)        # почему — у строк «уйдёт»
            elif entry is None:
                ans.update(kind='wear', why=tr('в пустую ячейку %d') % n)
            elif goals and mine is None:
                step = self._called_later(flaskplaces.CHARMS, item, pos)
                ans.update(kind='later', why=tr('по плану с шага «{0}»').format(step)) if step else ans.update(
                    kind='sell', why=tr('такого оберега в плане нет'))
            elif spare and twins:
                ans.update(kind='sell', why=alike(twins[0], next(r['verdict'] for r in rows if r['cell'].get('n') == twins[0])))
            elif not goals and v == 'other':
                step = self._called_later(flaskplaces.CHARMS, item, pos)
                ans.update(kind='later', why=tr('по плану с шага «{0}»').format(step)) if step else ans.update(
                    kind='uncounted', why=tr('действие у них разное: что нужнее, решать вам'))
            elif not goals or (spare and holder.get(n) is None):
                ans.update(kind='wear' if v == 'better' else 'sell', why=craftdesk.differs_by(st, lang, cat))
            elif holder.get(n) is None:
                ans.update(kind='wear', why=tr('надетый в ячейке %d — не из плана') % n)
            elif not spare and need(mine) < need(by_id.get(holder[n])):
                step = (self.plan.get('steps') or [])[need(mine)] if need(mine) < len(idx) else None
                ans.update(kind='wear', why=tr('нужен раньше: к шагу «%s»') % ((step or {}).get('name') or (step or {}).get('id') or ''))
            else:
                opens, at = self._cell_opener(worn, ctx.get('gained'), pos), need(mine)
                if opens is None and (pos or 0) < at < len(idx):
                    step = self.plan['steps'][at]
                    ans.update(kind='later', why=i18n.join(' · ', [tr('по плану с шага «{0}»').format(step.get('name') or step['id']), tr('пустой ячейки нет')]))
                else:       # ячейку ничто не откроет — ждать нечего
                    ans.update(kind='later' if opens else 'sell', why=i18n.join(' · ', [x for x in (tr('пустой ячейки нет'), opens) if x]))
                ans['dim'] = True
            if ans['kind'] == 'wear' and (row.get('wear') or {}).get('state') == 'no':
                # лучше, а надеть пока нельзя (уровень) — ждёт его, как прочие предметы (craftdesk.word_of)
                level = (row['wear'].get('lacking') or {}).get('level')
                ans.update(kind='keep', why=tr('{0}: {1}').format(tr('с {0} уровня героя').format(level) if level else tr('надеть пока нельзя'), ans['why']))
            if ans['kind'] in ('wear', 'keep') and st:
                self._decided(ans, st, lang)
        # строка по умолчанию: тот же оберег — его ячейка; такой же базы — её; пустая (меньший номер); из ячеек с оберегом не
        # из плана — та, где новый даёт больше; у периода с целями — ячейка самого позднего по сроку; без целей — самый слабый
        # надетый
        order = {'worn': 0, 'better': 1, 'same': 2, 'other': 2, 'worse': 3, 'unknown': 4}
        cand = (next((r for r in rows if r.get('verdict') == 'worn'), None)
                or next((r for r in rows if same_base(cells.get(r['cell'].get('n')))), None)
                or next((r for r in rows if r.get('empty')), None)
                or next((r for r in rows if idle(uses.get(r['cell'].get('n')))), None)
                or (min([r for r in rows if r['cell'].get('n') and holder.get(r['cell']['n']) is None],
                        key=lambda r: (order.get(r.get('verdict'), 5), -(r['st']['score'] if r.get('st') else 0)), default=None)
                    if goals else None))
        if cand is None and goals:
            held = [r for r in rows if r['cell'].get('n') and holder.get(r['cell']['n'])]
            cand = max(held, key=lambda r: need(by_id.get(holder[r['cell']['n']]))) if held else None
        if cand is None:
            cand = min(rows, key=lambda r: (order.get(r.get('verdict'), 5), -(r['st']['score'] if r.get('st') else 0)))
        cp['pick'] = cand['row']
        chosen = self.copy_pick[1] if self.copy_pick and self.copy_pick[0] == item.get('at') else None
        if any(r['row'] == chosen for r in rows):
            cp['pick'] = chosen
        row = next(r for r in rows if r['row'] == cp['pick'])
        a = row.get('answer') or {}
        if a.get('kind') == 'worn':
            cp['answer'] = self._answer_window(cp, row, None, item=item)
            return
        cp['answer'] = {'mode': 'found', 'kind': a.get('kind') or 'unknown', 'why': a.get('why'), 'row': cp['pick'],
                        'by': a.get('by')}
        if a.get('dim'):
            cp['answer']['dim'] = True

    def _cells_after(self, cp, item, worn, extra, hero, gone_of, icons):
        """Вещь меняет ячейки оберегов (пояс с одной ячейкой вместо двух): у строки, после «Надеть» которой ячеек станет
        меньше, чем занято, — «уйдёт: <оберег> · ячейка N» первыми строками «не в счёт / уйдёт» (их окно показывает при любом
        ответе), cellsGone — места памяти этих оберегов (App.wear их забывает: обереги лишних ячеек падают в инвентарь). Вещь стоит надеть, а
        лишний оберег — в другой ячейке (herostats.cells_told: off): выпавшему нужному место — там."""
        cells = flaskplaces.worn_cells(worn)
        if not cells or not self._charm_slot():
            return
        top = self._cells_top(worn, hero, extra)
        # ячейка, которую программа не насчитала, останется и с новой вещью; а уходит пояс, которого программа не запомнила, — ячейка его
        uncounted, belt = top - self._cells_open(worn, hero, extra), herostats.worn_key('belt')
        unseen = not itemstats.passport(self.catalog, (worn.get(belt) or {}).get('item'))
        for row in cp['rows']:
            if row['slot'] in flaskplaces.IDS or not row.get('keep') or row.get('verdict') == 'worn':
                continue
            stays = (row.get('hand') or {}).get('shift')        # надетое не уходит: его перекладывают в другую руку
            goes = ([] if stays else [row.get('key')]) + gone_of(row)
            after = (0 if unseen and belt in goes else uncounted) + self._cells_open(worn, hero, extra, minus=goes, plus=item)
            if after >= top:
                continue
            gone = [(n, e) for n, e in cells.items() if n > after]
            if not gone:
                continue
            row['cellsGone'] = [flaskplaces.cell_key(n) for n, _e in gone]
            ans = row.get('answer')
            if isinstance(ans, dict):
                off = next((ln['off'] for ln in (row.get('st') or {}).get('lines') or () if ln.get('off')), ()) if ans.get('kind') == 'wear' else ()
                room, text = [name for n, name in off if n <= after], {}
                for n, e in gone:
                    text[n] = tr('уйдёт: %s · ячейка %d') % (gamedata.item_title(self.catalog, e['item']), n)
                    if room and n not in dict(off):
                        text[n] = i18n.join(' — ', [text[n], tr('верните его вместо {0}').format(i18n.quoted([room.pop(0)]))])
                ans['offs'] = [{'kind': 'gone', 'line': None, 'cell': n, 'text': text[n]} for n, _e in gone] + list(ans.get('offs') or [])

    @staticmethod
    def _fitted_after(cp, item, worn, gone_of, fitted):
        """Умение даёт надетый предмет, и в нём стоят камни поддержки (fitted — attrneed.view_fitted): у строки, чьё «Надеть»
        снимет этот предмет, — «уйдёт: 2 камня поддержки · <умение>» первой строкой «не в счёт / уйдёт», как оберег лишней ячейки
        (_cells_after). И когда новый предмет даёт то же умение: камни игра вынимает вместе с предметом (core: item_skills), вставить
        их снова — дело игрока. Тот же предмет после сфер камней не теряет; даёт это умение и другой надетый — молчим."""
        gives = lambda it: {g['skill'] for g in (it or {}).get('grants') or () if isinstance(g, dict) and g.get('skill')}      # noqa: E731
        for row in cp['rows']:
            ans, mine = row.get('answer'), (worn.get(row.get('key')) or {}).get('item')
            if (not fitted or not isinstance(ans, dict) or row['slot'] in flaskplaces.IDS or not row.get('keep')
                    or row.get('verdict') == 'worn'):
                continue
            off = set(gone_of(row))
            if not (mine and (itemcopy.same_item(mine, item) or itemcopy.improved(mine, item))):
                off.add(row.get('key'))
            left = set().union(*(gives((e or {}).get('item')) for k, e in worn.items() if k not in off))
            out = set().union(*(gives((worn.get(k) or {}).get('item')) for k in off)) - left
            ans['offs'] = [{'kind': 'gone', 'line': None, 'sup': n, 'text': tr('уйдёт: %s') % i18n.join(' · ', [
                i18n.join(' ', [str(n), i18n.plural(n, 'камень поддержки|камня поддержки|камней поддержки')]), title])}
                for skill, (title, n) in fitted.items() if skill in out] + list(ans.get('offs') or [])

    def _charm_view(self, v, plan, worn, extra, ilvl, lang, hero, lims, icons, pos, shut=None):
        """Флаконы и обереги на «Игре» (вариант А: ряд под куклой): None — у плана места «Обереги» нет. {name — «Флаконы и
        обереги», open — открытых ячеек, tiles — [{id — строка окна «charm:<N>», n, key, item — плитка надетого оберега
        (herostats.slot_item) или None, open — ячейка открыта, why — закрытая: что её откроет по плану}] по номеру; ячеек
        столько, сколько открыто или сколько оберегов хочет период (не больше 6), goals и fit — цели-обереги периода и какой
        оберег закрывает какую (core)}. shut — почему место закрыто (узел; shut_places): закрыты все ячейки, причина — у каждой."""
        if not any(s.get('id') == flaskplaces.CHARMS for s in plan.get('slots') or ()):
            return None
        cat = self.catalog
        core_view = v.get('charms') or {}
        cells = flaskplaces.worn_cells(worn)
        top = self._cells_top(worn, hero, extra)
        want = len(core_view.get('goals') or ())
        shown = min(flaskplaces.MAX_CELLS, max(top, want))
        if shut:
            top = 0
        opener = shut or (self._cell_opener(worn, v.get('gained'), pos) if shown > top else None)
        tiles = []
        for n in range(1, shown + 1):
            key, item = flaskplaces.cell_key(n), None
            if n in cells:
                try:
                    item = herostats.slot_item(cat, plan, flaskplaces.CHARMS, key, worn, extra, ilvl, lang, hero=hero, limits=lims)
                except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
                    i18n.say(tr('Оберег не посчитан: %s') % e, flush=True)
                if item:
                    item['icon'] = gamedata.item_icon(cat, cells[n]['item'], icons)
            tiles.append({'id': 'charm:%d' % n, 'n': n, 'key': key, 'item': item, 'open': n <= top,
                          'why': None if n <= top else opener})
        return {'name': tr('Флаконы и обереги'), 'open': top, 'tiles': tiles, 'want': want,
                'goals': core_view.get('goals') or [], 'fit': core_view.get('fit') or {}}

    # --- монеты Просперо (работа «Монеты Просперо»; макет принят автором 2026-12-19) ----------------------------------

    def _coin_slot(self):
        """Есть ли у плана место «Монеты» (места игры: places.apply — у плана с узлом «Клинок Просперо» или с целями-монетами)."""
        return any(isinstance(s, dict) and s.get('id') == coins.ID for s in self.plan.get('slots') or ())

    def _coin_node(self):
        """Узел, что даёт ячейки монет, — названием игры на языке страницы (i18n.NodeName): «Клинок Просперо»."""
        rule = coins.rule(self.catalog)
        nid = rule['node']
        en = rule.get('name') or nid
        ru = ((gamedata.names_pack(self.catalog, 'ru') or {}).get('nodes') or {}).get(nid) or en
        return i18n.NodeName(ru, nid, en)

    def _coin_cells(self):
        """Сколько ячеек монет открыто у героя: узел взят по журналу — правило каталога (2), иначе 0."""
        _main, asc = wearcheck.taken(self.run.events)
        return coins.hero_cells(asc, self.catalog)

    def _coin_copy(self, item, lang=i18n.SOURCE):
        """Окно на копию монеты: строка на каждую ячейку {row: 'coin:<N>', slot: 'coins', slotName — «Ячейка N», cell: {n}};
        ответ строк — _coin_rows. Имя окна — имя монеты в игре (её суффикс), база — «Монета Просперо»."""
        cat = self.catalog
        fam = coins.fam_of(item)
        out = dict(self._copy_head(item), rows=[], pick=None, note=None, coin=True)
        out['name'] = (coins.name(cat, fam, lang) if fam else None) or out['name']
        # база — словом языка страницы («Монета Просперо»): у волшебного предмета строка названия — имя целиком
        out['base'] = gamedata.base_word(cat, item) or out['base']
        if 'tags' in item and not item.get('tags'):
            out['note'] = tr('база «%s» не найдена в данных игры') % item.get('base')
            return out
        if not item.get('identified', True):
            out['note'] = tr('предмет не опознан')
        for n in range(1, coins.rule(cat)['cells'] + 1):
            out['rows'].append({'row': 'coin:%d' % n, 'slot': coins.ID, 'slotName': tr('Ячейка %d') % n,
                                'line': None, 'base': None, 'held': False, 'hand': None, 'cell': {'n': n}})
        out['pick'] = out['rows'][0]['row']
        return out

    def _coin_rows(self, cp, item, lang, ctx):
        """Ответ о скопированной монете — мера herostats.compare по списку места «Монеты», строка на каждую ячейку (узла у
        героя нет — одна строка «ПОЗЖЕ · ячейки откроет узел …»). Шагов крафта нет (монета осквернена): слова — НАДЕТЬ,
        НЕ НУЖНО, ПОЗЖЕ, ГОТОВО. Правила (макет, лист 3, «Да, строить»):
          * та же монета уже надета — её ячейка, ГОТОВО;
          * монета с тем же суффиксом в ячейке — сравнение с ней: лучше — НАДЕТЬ «лучше надетой», иначе НЕ НУЖНО «такая же в
            ячейке N лучше»;
          * монета — цель периода: пустая ячейка — НАДЕТЬ «цель плана · в пустую ячейку N»; ячейка с монетой не из плана —
            НАДЕТЬ «цель плана» вместо неё; нужна раньше цели, что в ячейке, — НАДЕТЬ вместо той; иначе ПОЗЖЕ (тускло);
          * цель уже закрыла монета в другой ячейке — плану вторая такая же не нужна: для остальных ячеек она — как монета
            не из плана;
          * монета не из плана: ячейка под целью плана — не её; ячейки обе под целями — НЕ НУЖНО «ячейки заняты монетами
            плана»; пустая ячейка — НАДЕТЬ «в пустую ячейку N», если в монете есть что-то из списка, иначе НЕ НУЖНО «в ней
            нет ничего из списка монет»; монета не из плана в ячейке — мера списка: «лучше надетой» / «хуже надетой»;
          * суффикс без числа («Физический урон от ударов удачлив») от второй такой же монеты герою ничего не прибавляет
            (herostats.one_is_enough), и в пустую ячейку её не зовут — НЕ НУЖНО «такая же в ячейке M лучше»; суффикс с числом
            складывается."""
        cat = self.catalog
        plan, worn, extra, ilvl = ctx['plan'], ctx['worn'], ctx['extra'], ctx['ilvl']
        hero, lims, icons, pos = ctx['hero'], ctx['lims'], ctx['icons'], ctx.get('pos')
        seen = item.get('identified', True)
        cells = coins.worn_cells(worn)
        top = self._coin_cells()
        rows = [r for r in cp['rows'] if r['cell'].get('n') and (r['cell']['n'] <= top or r['cell']['n'] in cells)]
        if not rows:
            rows = [dict(cp['rows'][0], row='coin:', slotName=herostats.class_word(cat, coins.CLASS, lang),
                         cell={'n': None, 'later': True})]
        cp['rows'] = rows
        idx = {s.get('id'): i for i, s in enumerate(self.plan.get('steps') or [])}
        goals = sorted(coins.period_goals(self.plan, pos, idx), key=lambda g: idx.get(g.get('need'), len(idx)))
        fit = coins.assign(goals, cells)
        holder = {n: gid for gid, n in fit.items()}
        by_id = {g['id']: g for g in goals}
        mine = (next((g for g in goals if coins.fits(g, item) and g['id'] not in fit), None)
                or next((g for g in goals if coins.fits(g, item)), None))
        need = lambda g: idx.get((g or {}).get('need'), len(idx))      # noqa: E731
        lst = herostats.slot_list(plan, coins.ID)
        silent = lst is not None and not any(lst.get(g) for g in buildstage.GROUPS)
        fam = coins.fam_of(item)
        for row in rows:
            n = row['cell'].get('n')
            later = n is None
            key = None if later else coins.cell_key(n)
            st = None
            if seen:
                try:
                    st = herostats.compare(cat, plan, coins.ID, key, item, {} if later else worn, extra, ilvl,
                                           lang=lang, hero=None if later else hero, limits=None if later else lims)
                except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
                    i18n.say(tr('Монета не сравнена: %s') % e, flush=True)
            entry = cells.get(n) if n else None
            row.update(key=key, keep=st is not None and not later, empty=entry is None and not later, craftLine=None)
            if st is None:
                row['verdict'] = 'unknown'
                continue
            self._share_words(st)
            row['st'] = st
            # пустая ячейка ничего не теряет: годится и малая прибавка к списку (+9% к хаосу — доля процента живучести)
            gives = any(ln['delta'] > 0 and (ln.get('group') != 'tie' or ln.get('decides')) for ln in st['lines'])
            row['verdict'] = st['verdict'] if entry else ('better' if gives else 'same')
            row['up'], row['down'] = st['up'], st['down']
        node = self._coin_node()
        own = {' '.join(itemcopy.RE_RANGE.sub('', ln).split()) for m in item.get('mods') or ()
               if isinstance(m, dict) and m.get('gen') == 'suffix' for ln in m.get('lines') or ()}
        all_held = bool(rows) and all(r['cell'].get('n') and holder.get(r['cell']['n']) for r in rows)
        # суффикс без чисел: ячейки с монетой такого же, которую новая не лучше, — вторая рядом с ней ничего не прибавит
        keys = (coins.family(cat, fam) or {}).get('lines') or ()
        twins = [r['cell']['n'] for r in rows if r['cell'].get('n') and r.get('verdict') != 'better'
                 and coins.fam_of((cells.get(r['cell']['n']) or {}).get('item')) == fam
                 ] if keys and all(gamedata.is_flag(cat, k) for k in keys) else []
        for row in rows:
            n = row['cell'].get('n')
            entry = cells.get(n) if n else None
            ans = {'kind': 'unknown', 'word': 'unknown', 'why': None, 'vs': [], 'hole': None, 'step': None, 'after': None,
                   'offs': [], 'same': [], 'twin': False}
            row['answer'] = ans
            if entry and entry.get('item'):
                ef = coins.fam_of(entry['item'])
                ans['vs'] = [{'name': (coins.name(cat, ef, lang) if ef else None) or gamedata.item_title(cat, entry['item']),
                              'icon': gamedata.item_icon(cat, entry['item'], icons), 'place': tr('ячейка %d') % n}]
            st = row.get('st')
            if row['cell'].get('later'):
                ans.update(kind='later', word='later', why=tr('ячейки откроет узел «%s»') % node)
                continue
            if st is None:
                continue
            offs, ans['same'] = self._offs(item, st, [entry['item']] if entry and entry.get('item') else [], lang)
            # цель, которую закрыла монета в другой ячейке, для этой ячейки — не причина
            aim = mine if mine is not None and fit.get(mine['id'], n) == n else None
            # монета — цель плана: строки её суффикса и есть причина («цель плана»), в «не в счёт» их нет (макет, лист 3)
            ans['offs'] = [o for o in offs if not (aim is not None and o.get('kind') == 'text' and o.get('line') in own)]
            v = row['verdict']
            ans['word'] = 'empty' if row.get('empty') else v
            same_fam = bool(entry and fam and coins.fam_of(entry.get('item')) == fam)
            if v == 'worn':
                ans.update(kind='worn', word='worn')
            elif same_fam:
                if v == 'better':
                    ans.update(kind='wear', why=tr('лучше надетой'))
                else:
                    ans.update(kind='sell', why=tr('такая же в ячейке %d лучше') % n)
            elif aim is not None:
                if entry is None:
                    ans.update(kind='wear', why=i18n.join(' · ', [tr('цель плана'), tr('в пустую ячейку %d##монета') % n]))
                elif holder.get(n) is None:
                    ans.update(kind='wear', why=tr('цель плана'))
                elif need(aim) < need(by_id.get(holder[n])):
                    step = (self.plan.get('steps') or [])[need(aim)] if need(aim) < len(idx) else None
                    ans.update(kind='wear', why=tr('нужна раньше: к шагу «%s»') % ((step or {}).get('name') or (step or {}).get('id') or ''))
                elif (pos or 0) < need(aim) < len(idx):
                    step = self.plan['steps'][need(aim)]
                    ans.update(kind='later', dim=True, why=i18n.join(' · ', [
                        tr('по плану с шага «{0}»').format(step.get('name') or step['id']), tr('ячейки заняты монетами плана')]))
                else:
                    ans.update(kind='sell', why=tr('ячейки заняты монетами плана'), dim=True)
            elif all_held:
                ans.update(kind='sell', why=tr('ячейки заняты монетами плана'))
            elif holder.get(n):
                ans.update(kind='sell', why=tr('ячейка %d — под монетой плана') % n)
            elif entry is None:
                # план это ищет — целью или свойством списка, — но у героя оно уже есть; план без списка о монетах молчит — в пустую годится любая
                known = mine is not None or silent or any(ln.get('flag') and ln.get('new') for ln in st['lines'])
                if v == 'better' or (known and not twins):
                    ans.update(kind='wear', why=tr('в пустую ячейку %d##монета') % n)
                elif known:
                    ans.update(kind='sell', why=tr('такая же в ячейке %d лучше') % twins[0])
                else:
                    ans.update(kind='sell', why=tr('в ней нет ничего из списка монет'))
            else:
                ans.update(kind='wear' if v == 'better' else 'sell',
                           why=tr('лучше надетой') if v == 'better' else tr('хуже надетой') if v == 'worse' else tr('почти так же'))
            step = self._called_later(coins.ID, item, pos) if ans['kind'] == 'sell' and mine is None else None
            if step:
                ans.update(kind='later', why=tr('по плану с шага «{0}»').format(step))
            # «решает …» — только где решила мера списка (та же монета или монета не из плана); у цели плана решает цель
            if ans['kind'] == 'wear' and st and (same_fam or aim is None):
                self._decided(ans, st, lang)
        # строка по умолчанию: та же монета — её ячейка; та же по суффиксу — её; пустая (меньший номер); из ячеек с монетой
        # не из плана — та, где новая даёт больше (самая слабая надетая, как у двух колец); у цели при занятых — ячейка самой
        # поздней по сроку; иначе — лучшая по мере
        order = {'worn': 0, 'better': 1, 'same': 2, 'worse': 3, 'unknown': 4}
        weakest = lambda rs: min(rs, key=lambda r: (order.get(r.get('verdict'), 5),      # noqa: E731
                                                    -(r['st']['score'] if r.get('st') else 0))) if rs else None
        cand = (next((r for r in rows if r.get('verdict') == 'worn'), None)
                or next((r for r in rows if fam and coins.fam_of((cells.get(r['cell'].get('n')) or {}).get('item')) == fam), None)
                or next((r for r in rows if r.get('empty')), None)
                or weakest([r for r in rows if r['cell'].get('n') and holder.get(r['cell']['n']) is None]))
        if cand is None and mine is not None:
            held = [r for r in rows if r['cell'].get('n') and holder.get(r['cell']['n'])]
            cand = max(held, key=lambda r: need(by_id.get(holder[r['cell']['n']]))) if held else None
        if cand is None:
            cand = min(rows, key=lambda r: (order.get(r.get('verdict'), 5), -(r['st']['score'] if r.get('st') else 0)))
        cp['pick'] = cand['row']
        chosen = self.copy_pick[1] if self.copy_pick and self.copy_pick[0] == item.get('at') else None
        if any(r['row'] == chosen for r in rows):
            cp['pick'] = chosen
        row = next(r for r in rows if r['row'] == cp['pick'])
        a = row.get('answer') or {}
        if a.get('kind') == 'worn':
            cp['answer'] = self._answer_window(cp, row, None, item=item)
            return
        cp['answer'] = {'mode': 'found', 'kind': a.get('kind') or 'unknown', 'why': a.get('why'), 'row': cp['pick'],
                        'by': a.get('by')}
        if a.get('dim'):
            cp['answer']['dim'] = True

    def _coin_view(self, v, plan, worn, extra, ilvl, lang, hero, lims, icons, pos):
        """Монеты Просперо на «Игре» (ряд под куклой, макет лист 2): None — у плана места «Монеты» нет. {name — «Монеты»,
        open — открытых ячеек, tiles — [{id — строка окна «coin:<N>», n, key, item — плитка надетой монеты (herostats.slot_item;
        имя — имя монеты в игре, суффикс) или None, open — ячейка открыта, why — закрытая: «откроет «Клинок Просперо»»}],
        goals и fit — цели-монеты периода и какая монета закрывает какую (core)}."""
        if not any(s.get('id') == coins.ID for s in plan.get('slots') or ()):
            return None
        cat = self.catalog
        core_view = v.get('coins') or {}
        cells = coins.worn_cells(worn)
        top = self._coin_cells()
        why = tr('откроет «%s»') % self._coin_node()
        tiles = []
        for n in range(1, coins.rule(cat)['cells'] + 1):
            key, item = coins.cell_key(n), None
            if n in cells:
                try:
                    item = herostats.slot_item(cat, plan, coins.ID, key, worn, extra, ilvl, lang, hero=hero, limits=lims)
                except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
                    i18n.say(tr('Монета не посчитана: %s') % e, flush=True)
                if item:
                    item['icon'] = gamedata.item_icon(cat, cells[n]['item'], icons)
                    fam = coins.fam_of(cells[n]['item'])
                    item['name'] = (coins.name(cat, fam, lang) if fam else None) or item.get('name')
            opened = n <= top or n in cells
            tiles.append({'id': 'coin:%d' % n, 'n': n, 'key': key, 'item': item, 'open': opened,
                          'why': None if opened else why})
        return {'name': tr('Монеты'), 'open': top, 'tiles': tiles,
                'goals': core_view.get('goals') or [], 'fit': core_view.get('fit') or {}}

    def desk_for(self, lang):
        """Desk режима «Крафт» на это состояние без копий (под замком): тот же, пока переменилась только копия — «Нужды»,
        «Слоты» и кэш ядра у него уже посчитаны; иначе новый из последнего состояния «Игры»."""
        got = self._desks.get(lang)
        if got and got[0] == self.state_version:
            return got[1]
        desk = craftdesk.Desk(*self._desk_args[lang], lang=lang, **self._desk_kw.get(lang, {}))
        desk.path_failed = self._path_failed        # задание 34, шаг 2: упавший счёт пути — слово без ступени
        desk.brisk = True                           # под замком трёх белых баз места не считают (Desk.white_word): это ведёт прогрев
        self._desks[lang] = (self.state_version, desk, False)
        self._retire(got and got[1])
        return desk

    def crowded(self):
        """Памяти ответов окна больше предела (gctune.after_copy) — позвать поток пути убрать лишнее. Под замком."""
        self._full = True
        with self._path_cv:
            self._path_cv.notify()

    def _retire(self, desk):
        """Desk больше не нужен (None — его не было) — в очередь потоку пути: тот отпустит его памяти и его самого (_drop). Не больше SPENT: поток
        занят долгим счётом — старший уйдёт полной уборкой. Под замком."""
        if desk is not None and not any(d is desk for d in self._spent):
            self._spent = (self._spent + [desk])[-SPENT:]
            with self._path_cv:
                self._path_cv.notify()

    # --- опасность боссов --------------------------------------------------

    def _boss_view(self, v, lang):
        """Насколько боссы опасны герою (bossdanger.py): блок «Боссы» карточки шага, список поверх игры, окно сравнения.

        v['bz'] = {hero — {life, es, ward, pool} или None (модели героя нет), goals — {id цели-босса: бой}, zone — [бой босса
        зоны, где герой, которого нет среди боссов шага; zone — код зоны этого боя; на карте эндгейма у боя goal: True —
        там босс всегда цель],
        tiers — {id шага карт: «Боссы карт T<N>»: {tier, level, sig —
        признак счёта (бои карт тира страница берёт по нему отдельно: /api/bz, bz_view), danger}}, game, powerful}; None —
        файла ударов в каталоге нет. Бой — _bz_fight. Строка окна сравнения на шаге карт получает bz — {tier, before,
        after — боссы тира против героя ({one, may, safe, risk}: bossdanger.stage_danger), total}, когда счёт тира с предметом
        другой. Числа героя — те же, что у «Крафта» (Desk.totals); посчитанное
        помнится по тому, от чего зависит (_bz_mem): числа героя меняются редко, а состояние — на каждую строку лога.
        Возвращает числа героя (bossdanger.hero_of) или None — их считает и окно путевого камня (_way_view)."""
        v['bz'] = None
        data = bossdanger.load(self.catalog)
        if data is None:
            return None
        li = data.lang(lang)
        desk = hero = None
        # иммунитет к хаосу (Chaos Inoculation): узел дерева взят — тот же признак, что у окна путевого камня
        ci = 'ci' in self.hero_traits(v)
        if self._desk_args.get(lang):
            try:
                desk = self.desk_for(lang)
                hero = bossdanger.hero_of(*desk.totals(), ci=ci)
            except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
                i18n.say('boss danger: hero numbers not counted: %s' % e, flush=True)
        if len(self._bz_mem) > 800:
            self._bz_mem.clear()
        hk = bossdanger.hero_key(hero)
        seen, goals = self._goal_fights(v, data)
        areas = (self.catalog or {}).get('areas') or {}
        steps = self.plan.get('steps') or []
        tiers, tier_of = self._bz_tiers()
        # бои карт тира (/api/bz) считаются по этим же числам героя
        self._bz_last[lang] = (hero, data, li)

        def fight(slugs, level, zone=None):
            return self._bz_fight(data, hero, li, slugs, level, zone)

        out = {'hero': {k: hero[k] for k in ('life', 'es', 'ward', 'pool')} if hero else None,
               'goals': {}, 'zone': [], 'tiers': {}, 'game': data.game,
               # значок узла атласа «мощный босс карты»: числа блока — для обычного узла, насколько сильнее — данных нет
               'powerful': i18n.Raw(data.powerful[li]) if data.powerful else None}
        # боссы карточек шагов
        for gid, x in goals.items():
            out['goals'][gid] = fight([x[0]], x[1], x[2]) if x else None
        # босс зоны, где герой сейчас, которого нет среди боссов шага (карта, зона вне плана): виден, пока герой там
        cur = v.get('zone') or {}
        code, inner = cur.get('code'), cur.get('side')
        # уровень зоны code; у зоны внутри другой он свой (Глубины бездны — на единицу выше карты, арены Бездны — 79), а
        # код — зоны входа: её уровень — по логу
        level = inner and seen.get(code) or cur.get('level') or seen.get(code)
        here = set()
        for c in [v.get('step')] + [x for x in v.get('cards') or [] if v.get('pending') and x.get('id') == v['pending'].get('id')]:
            for g in (c or {}).get('bosses') or []:
                if data.by_key.get(g.get('id')):
                    here.add(data.by_key[g['id']])

        def bosses_at(code, level):
            # босса зоны называет таблица зон игры; кого она не называет (комнаты храма Атзири…), ставит расчёт (zone_bosses)
            slugs = [s for s in data.zone_bosses(code, (areas.get(code) or {}).get('bosses')) if s not in here]
            if slugs and all(data.bosses[s]['section'] == 'maps' for s in slugs):
                groups = [slugs]          # пара боссов одной карты — одна строка, удары вместе
            else:
                groups = [[s] for s in slugs]
            # Карта эндгейма (зона «Map…»: core.is_endgame — тот же признак «после кампании», что у этапов карт): её
            # босс — всегда цель, без него карта не закрыта, а без закрытых карт кончаются путевые камни. Список поверх
            # игры показывает такого босса строкой цели (goal); босса зоны кампании вне плана — нет: там цели решает план.
            # Слова автора 2026-12-08: «на картах, босс всегда "цель", иначе карта не засчитается закрытой… нужно строго
            # разделять карты эндгейма и компании». Карта или арена, чей код не «Map…» (завоеватели, экспедиция, Колония
            # улья, арена Севиры), — по расчёту: он ставит сюда босса карт или вершинного.
            goal = core.is_endgame(code) or all(data.bosses[s]['section'] in ('maps', 'pinnacle')
                                                and any(p['zone'] == code for p in data.bosses[s]['places']) for s in slugs)
            rows = []
            for group in groups:
                b = data.bosses[group[0]]
                lv = bossdanger.pick_level(next((p['levels'] for p in b['places'] if p['zone'] == code), b['levels']), level)
                rows.append(dict(fight(group, lv, code), zone=code, **({'goal': True} if goal else {})))
            return rows

        if code and not cur.get('town'):
            # Зона внутри другой (core.placed) для маршрута — зона входа, а боссы в ней свои: у храма Атзири — боссы его
            # комнат, у арен Бездны — Тасгул и Вандрот. От зоны входа остаётся только цель — босс карты: её ещё
            # закрывать. Своих боссов нет (Глубины бездны) — боссы зоны входа, как и были
            own = bosses_at(inner, cur.get('level')) if inner else []
            out['zone'] = own + [f for f in bosses_at(code, level) if f.get('goal') or not own]
        # шаги карт: «Боссы карт T<N>» — тир карты, где герой сейчас; вне карты — последней карты этого шага по логу; не
        # было — младший тир шага. Пока герой в кампании, строки тира нет: «убьют 85 из 85» ему ничего не говорит
        start = core.endgame_from(steps)
        pos = v.get('pos')
        reached = start is not None and pos is not None and pos >= start
        stages = [(i, s) for i, s in enumerate(steps) if core.is_int(s.get('level'))] if reached else []
        map_levels = sorted(tiers.values()) or list(range(65, 81))
        on_map = lambda c: core.is_endgame(c) and not core.is_town(c)      # noqa: E731
        here_lv = level if on_map(code) else None
        maps_seen = [e['level'] for e in self.run.events if e.get('type') == 'zone' and on_map(e.get('code')) and e.get('level')]
        for j, (i, s) in enumerate(stages):
            lo = s['level']
            hi = stages[j + 1][1]['level'] - 1 if j + 1 < len(stages) else 10 ** 6
            level = None
            if here_lv is not None and (lo <= here_lv <= hi or i == v.get('pos')):
                level = here_lv
            if level is None:
                level = next((x for x in reversed(maps_seen) if lo <= x <= hi), None)
            level = bossdanger.pick_level(map_levels, level if level is not None else lo)
            got = self._bz_tier(data, hero, level, li) if hero is not None else None
            if got is not None:
                # строки поиска: слаги боссов (keys) странице не нужны — бой карты она берёт отдельно, по названию;
                # картинки — у боссов, у которых они есть (pics); биомы — у одноимённых карт
                got = dict(got, maps=[dict({k: x for k, x in m.items() if k != 'keys'}, map=i18n.Raw(m['map']),
                                           boss=i18n.Raw(m['boss']), pics=self._pics(m['keys']),
                                           **({'biomes': [i18n.Raw(x) for x in m['biomes']]} if 'biomes' in m else {}),
                                           **({'mapEn': i18n.Raw(m['mapEn']), 'bossEn': i18n.Raw(m['bossEn'])}
                                              if 'mapEn' in m else {}),
                                           **({'also': [i18n.Raw(x) for x in m['also']]} if 'also' in m else {}))
                                      for m in got['maps']],
                           biomes=[dict(b, name=i18n.Raw(b['name']), safe=[i18n.Raw(x) for x in b['safe']])
                                   for b in got['biomes']])
            out['tiers'][s['id']] = {'tier': tier_of(level), 'level': level, 'danger': got,
                                     'sig': self._bz_sig(hk, level, li, data) if got is not None else None}
        # окно сравнения на шаге карт: как изменится шанс, что удар босса тира убьёт, и сколько боссов убьют наверняка и
        # могут, если надеть предмет
        step_tier = out['tiers'].get((v.get('step') or {}).get('id')) if v.get('step') else None
        cp = v.get('copy')
        if (step_tier and step_tier.get('danger') and cp and cp.get('rows') and self.copied and desk is not None
                and self.copied.get('identified', True)):
            level, stands = step_tier['level'], desk.totals()
            for row in cp['rows']:
                if not row.get('st') or not row.get('key') or row.get('verdict') == 'worn':
                    continue
                swap, hand = {row['key']: self.copied}, row.get('hand') or {}
                if hand.get('gone'):
                    swap[herostats.worn_key(hand['gone'])] = None
                if hand.get('shift'):
                    swap[herostats.worn_key(hand['shift'])] = (self.run.worn.get(row['key']) or {}).get('item')
                try:
                    before = self._boss_counts(data, stands, row['st'], 0, level, ci)
                    after = self._boss_counts(data, desk.totals(swap=swap), row['st'], 1, level, ci)
                except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
                    i18n.say('boss danger: swap not counted: %s' % e, flush=True)
                    continue
                self._in_fight(row, desk, swap, lang)
                if after is not None and after != before:
                    row['bz'] = {'tier': step_tier['tier'], 'before': before, 'after': after,
                                 'total': step_tier['danger']['m']}
                # задание 23: у «УЛУЧШИТЬ» строки о герое — предмет после своего верного шага; строка боссов — с ним же
                then, st2 = self._keep_after.get(lang, {}).get(row['row']) or (None, None)
                ans = row.get('answer') or {}
                if then is None or not ans.get('after'):
                    continue
                try:
                    after = self._boss_counts(data, desk.totals(swap=dict(swap, **{row['key']: then})), st2, 1, level, ci)
                except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
                    i18n.say('boss danger: swap not counted: %s' % e, flush=True)
                    continue
                if after is not None and after != before:
                    ans['after']['bz'] = {'tier': step_tier['tier'], 'before': before, 'after': after,
                                          'total': step_tier['danger']['m']}
        v['bz'] = out
        return hero

    def _boss_counts(self, data, totals, st, side, level, ci):
        """Боссы тира (bossdanger.stage_danger) против героя с итогами totals (Desk.totals) — раз на его числа (_bz_mem).
        Руны у него стоят как лучше, как в самом сравнении st (herostats.compare: fitted; side: 0 — с надетым, 1 — с новым предметом):
        строка о боссах — о тех же двух героях, что «Выживаемость героя». None — чисел героя нет."""
        fitted = {s: x[side] for s, x in (st.get('fitted') or {}).items()}
        hero = bossdanger.hero_of(dict(totals[0], **fitted), totals[1], ci=ci)
        if hero is None:
            return None
        key = ('c', bossdanger.hero_key(hero), level)
        if key not in self._bz_mem:
            self._bz_mem[key] = bossdanger.stage_danger(data, hero, level)
        return self._bz_mem[key]

    @staticmethod
    def _in_fight(row, desk, swap, lang):
        """Строка скопированного предмета о том, как удар ложится на героя («10% увеличение получаемого урона»), — не «не в счёт»,
        когда бой с этим предметом (swap) её считает: она остаётся строкой игры, без пометки (heromodel.bearing)."""
        offs = [o for o in (row.get('answer') or {}).get('offs') or () if o['kind'] == 'text']
        if not offs or desk.hero is None:
            return
        # места, которых «Крафт» не держит (оберег), в итогах героя нет: строк о бое у такого предмета не бывает
        at = next((i for i, (key, _it) in enumerate(desk.items(swap)) if key == row['key']), None)
        if at is None:
            return
        on = itemcopy.lines_on(desk.cat, swap[row['key']], lang)
        counted = {' '.join(itemcopy.RE_RANGE.sub('', text).split()) for text, _got in heromodel.bearing(desk.cat, desk.hero, desk.pairs(swap), at)}
        for o in offs:
            if o['line'] in counted:
                o['text'] = i18n.Raw(on(o['line']))

    def _goal_fights(self, v, data):
        """Боссы карточек шагов: (уровни зон по логу, {id цели: (слаг, уровень боя, зона шага) или None — ударов босса в данных
        нет}). Уровень боя — по логу, если в зоне босса герой уже был, иначе по правилам расчёта; в зону кампании, которая
        растёт по ходу сюжета (zone_rule), герой ещё придёт или вернётся — с уровнем, какой ей даст игра."""
        seen = {}
        for e in self.run.events:
            if e.get('type') == 'zone' and e.get('level'):
                seen[e['code']] = e['level']
        areas = (self.catalog or {}).get('areas') or {}
        shift = bossdanger.interlude_shift(seen, {c: a.get('level') for c, a in areas.items()})
        steps, cur = self.plan.get('steps') or [], v.get('zone') or {}
        been, out = core.been_in(self.run.events), {}
        for k, c in enumerate(v.get('cards') or []):
            def ahead(code, k=k):
                here = code in (cur.get('code'), cur.get('side'))       # герой в ней: уровень назвал лог
                return None if here else core.fight_zone_level(steps, v['pos'], k, code, self.zone_levels, self.zone_rule, been)
            zone = steps[k].get('zone')
            for g in c.get('bosses') or []:
                slug = data.by_key.get(g.get('id'))
                out[g['id']] = (slug, bossdanger.fight_level(data.bosses[slug], zone, seen, shift, g['status'] != 2 and ahead), zone) \
                    if slug is not None else None
        return seen, out

    def _ahead(self, v, bosses, lang=i18n.SOURCE):
        """Боссы плана впереди — цели шагов, ещё не убитые: [(слаг, уровень боя, имя)]."""
        goals, out = self._goal_fights(v, bosses)[1], []
        for c in v.get('cards') or ():
            for b in c.get('bosses') or ():
                got = goals.get(b.get('id'))
                if b.get('status') != 2 and got and got[1]:
                    out.append((got[0], got[1], i18n.Raw(bosses.joined_name([got[0]], bosses.lang(lang)))))
        return tuple(out)

    def _foes(self, v, hero, items, zone):
        """Сильнейшие удары боссов, что ждут героя впереди (toughness.Foes), — вторая половина его живучести: боссы плана, чей бой рядом с
        уровнем его зон (bossdanger.AHEAD), а когда кампания пройдена — и боссы всех карт: они там на каждом шагу. hero — heromodel.context,
        items — надетое, zone — уровень зон, где герой играет. None — ударов в каталоге нет или впереди никого."""
        data = bossdanger.load(self.catalog)
        if data is None or not zone:
            return None
        fights = {slug: level for slug, level, _name in self._ahead(v, data)
                  if zone + bossdanger.AHEAD[0] <= level <= zone + bossdanger.AHEAD[1]}
        if zone >= craftplan.MAPS_FROM:
            for slug in data.maps:
                fights.setdefault(slug, min(zone, bossdanger.MAPS_TOP))
        pairs = [(p, it.get('cls_id')) for p, it in ((itemstats.passport(self.catalog, it), it) for it in items) if p]
        tot = heromodel.totals(self.catalog, hero, pairs) if fights else {}
        me = bossdanger.hero_of(dict({s: x.get('total') for s, x in tot.items()}, traits=heromodel.traits(self.catalog, hero, pairs),
                                     idle=[s for s, x in tot.items() if x.get('idle')]),
                                {s: x['cap'] for s, x in tot.items() if x.get('cap') is not None}) if fights else None
        if me is None:
            return None
        key = bossdanger.hero_key(me), tuple(sorted(fights.items()))
        if self._foes_mem is None or self._foes_mem[0] != key:
            strikes = bossdanger.strongest(data, sorted(fights.items()), me)
            self._foes_mem = key, toughness.Foes(data.crit, bossdanger.felt(data, strikes, me)) if strikes else None
        return self._foes_mem[1]

    def _measure_of(self, v, lang):
        """От чего зависит, стоит ли тратить ресурс (invest.Hero): (вход счёта урона или None, его признак, боссы плана
        впереди — цели шагов, ещё не убитые: [(слаг, уровень боя, имя)], взят ли иммунитет к хаосу)."""
        data, bosses = herodamage.load_cat(self.catalog), bossdanger.load(self.catalog)
        prep = self._damage_prep(v, data) if data is not None else None
        ahead = self._ahead(v, bosses, lang) if bosses is not None else ()
        ci = 'ci' in self.hero_traits(v)
        return prep and prep['hin'], prep and prep['hk'], ahead, ci

    def _weigh(self, v, lang):
        """Мера советов «Крафта» надетому (Desk.weighed) — та же, что у ответа F2 о ресурсе: Desk -> invest.measure. Не
        посчиталось — None: советы без порога, как были."""
        try:
            hin, _hk, ahead, ci = self._measure_of(v, lang)
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            i18n.say(tr('Ресурс не посчитан: %s') % e, flush=True)
            return None
        return lambda desk: invest.measure(desk, hin, ahead, ci)

    def _damage_view(self, v, lang, rules=None):
        """Время боя у боёв блока боссов (bossfight: тем же счётом, что и вещи героя; задание
        work/damage/TASK-fight-time-2026-12-04.md, слова автора: «число к каждому типу атаки, если драться только ей…
        и брать лучший»). У каждого боя целей-боссов шага и боя зоны — time (_fight_time); у блока — unknownSlots (в
        скольких слотах из десяти надетое программе неизвестно), without и uncounted — чьего урона нет во времени и почему нет
        времени (_unknown, _uncounted), и timeSig — признак запроса тиров (/api/bzt, bzt_view):
        уровни тиров — те же, что у tiers блока, и язык страницы. Вход героя — раз на признак (_damage_prep), атаки боя —
        раз на героя, монстра и уровень (_dmg_mem). Чего счёт ещё не сказал, то спрошено фоном (_fights_due): до ответа —
        прежнее время того же боя."""
        bz = v.get('bz')
        if not bz:
            return
        bz['unknownSlots'] = heroinput.unknown_slots(self.run.worn, self.shut_places(v, rules or self.hand_rules()))
        bz['timeSig'] = None
        data = herodamage.load_cat(self.catalog)
        bzd = bossdanger.load(self.catalog)
        prep = self._damage_prep(v, data) if data is not None and bzd is not None else None
        h = self._fighter = self._boss_fighter(data, prep)
        # без чьего урона это время, а нет его — из-за кого; счёт героя открывает — прежние слова, как и время
        if h != bossfight.SOON or self._told[0] != self.run.id:
            self._told = (self.run.id, self._unknown() if h is not None else None, self._uncounted())
        _run, bz['without'], bz['uncounted'] = self._told
        # «через 2 уровня» — у боссов шагов кампании впереди (нынешний шаг и дальше): «стоит ли взять еще 2 уровня … или
        # идти на боса сразу»; у пройденных шагов и шагов карт — нет
        order = {s.get('id'): i for i, s in enumerate(self.plan.get('steps') or [])}
        steps = {s.get('id'): s for s in self.plan.get('steps') or []}
        pos = v.get('pos') if isinstance(v.get('pos'), int) else 0
        campaign = set()
        for c in v.get('cards') or []:
            if order.get(c.get('id'), -1) >= pos and not core.is_int((steps.get(c.get('id')) or {}).get('level')):
                campaign.update(g.get('id') for g in c.get('bosses') or [])
        # зона боя — по её монстрам берутся монстры боя (у варианта босса для каждой карты свой id): у цели — зона её
        # шага, у боя зоны — своя (zone строки: _boss_view)
        zone_of = {}
        for c in v.get('cards') or []:
            for g in c.get('bosses') or []:
                zone_of[g.get('id')] = (steps.get(c.get('id')) or {}).get('zone')
        for gid, f in (bz.get('goals') or {}).items():
            if f is not None:
                f['time'] = (self._fight_time(data, bzd, h, f, lang, ahead=gid in campaign, zone=zone_of.get(gid))
                             if h else None)
        for f in bz.get('zone') or []:
            f['time'] = self._fight_time(data, bzd, h, f, lang, zone=f.get('zone')) if h else None
        if h is None:
            return
        levels = tuple((sid, t.get('tier'), t.get('level')) for sid, t in (bz.get('tiers') or {}).items()
                       if isinstance(t.get('level'), int))
        if levels and h != bossfight.SOON:
            self._dmg_tiers[lang] = ('%08x' % (hash(('t', h.sign, levels, lang)) & 0xffffffff), levels, bz['unknownSlots'], self.run.id)
        if levels and (self._dmg_tiers.get(lang) or (None,))[-1] == self.run.id:
            bz['timeSig'] = self._dmg_tiers[lang][0]
        self._fights_due()

    def _unknown(self):
        """Чьего урона программа не знает (_without) — словами; None — такого нет."""
        return tr('программа не знает урона %s') % i18n.quoted(self._without) if self._without else None

    def _uncounted(self):
        """Почему урона героя нет вовсе: чем бьёт его зверь или призрак, программа не знает. None — урон есть, ещё считается, или причина другая."""
        return tr('Урон героя не посчитан: %s') % self._unknown() if self._without and self._hitter is None else None

    def _boss_fighter(self, data, prep):
        """Чьим счётом меряются бои нынешнего героя (bossfight.Old, Counted) — тем же, что и его вещи (_meter). SOON — Path of Building
        героя ещё открывает; None — урона героя не знает никто."""
        if prep is None or not self._counting and self._hitter is None:
            return None
        if self._counting:
            return bossfight.SOON
        h = self._fighter
        if h in (None, bossfight.SOON) or h.prep is not prep or h.count is not (None if self._hitter == 'old' else self._hitter):
            h = bossfight.Old(data, prep) if self._hitter == 'old' else bossfight.Counted(data, self._hitter, prep)
        return h

    def _fights_due(self):
        """О боях, чьего времени счёт ещё не сказал, — спросить его фоном (Keeper.fights): ответит — состояние обновится. -> ждём ли его."""
        h = self._fighter
        if h == bossfight.SOON:
            return True
        if h is None or not h.wishes:
            return False
        self.counter.fights(h.count, list(h.wishes))
        h.wishes.clear()
        return True

    def waited(self, view, *args):
        """Ответ view, которому нужны бои: счёт о них ещё не сказал (None) — подождать, отпустив замок: он отвечает в своём потоке и
        зовёт _bump. Дольше FIGHTS секунд не ждать: last — ответить тем, что есть."""
        end = time.monotonic() + FIGHTS
        got = view(*args, last=False)
        while got is None:
            self.cond.wait(1.0)
            got = view(*args, last=time.monotonic() >= end)
        return got

    def _damage_old(self, v, cat, worn, places, ilvl, dex):
        """Прежний счёт урона героя (invest.Damage) с нынешними вещами; None — программа его не знает. Живёт между состояниями,
        пока герой, надетое и уровень зоны те же: строка лога его не меняет."""
        try:
            data = herodamage.load_cat(self.catalog)
            prep = self._damage_prep(v, data) if data is not None else None
            if not prep:
                return None
            key = (prep['hk'], id(cat), ilvl, dex, tuple(sorted(places.items())),
                   tuple(sorted((k, id((e or {}).get('item'))) for k, e in worn.items())))
            if self._gear[0] != key:
                self._gear = (key, invest.Damage(cat, prep['hin'], worn, places, ilvl, dex))
            return self._gear[1]
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            i18n.say('gear damage: not counted: %s' % e, flush=True)
            return None

    def _meter(self, v, old):
        """Счёт урона героя для сравнения вещей (geardmg.Meter); None — урона героя программа не знает, и сравнение прежнее. Урон
        считает Path of Building (counter); герой у него ещё не открыт — _counting: ответа о вещи окно подождёт (_count_hold).
        Чары и приказы меряет old — прежний счёт того же героя (_damage_old), — когда новый героя не открыл или не берёт (Rules.heroes) или
        урона его главного умения не видит вовсе. Чей счёт меряет вещи, тот и бои с боссами (_hitter)."""
        self._counting, self._hitter, self._without, self._counted = False, None, (), (None, None)
        if old is None:
            return None
        try:
            if self._meters[0] != id(old):
                self._meters = (id(old), {}, old, geardmg.main_skill(old))
            _id, meters, _old, (gem, by) = self._meters
            # удара оружием и приручённых зверей прежний счёт в бою не видит: таким героям — новый или никто
            self._hitter = 'old' if by not in (None, 'attack') else None
            if self.counter is None:
                return None
            hero, count = None, old
            if not by or by in self.counter.rules.heroes:
                hero = self._count_hero(v, old, gem)
                count = self.counter.get(self.catalog, hero, geardmg.codes(old.table))
                self._counted = None, count
            self._counting = count is None
            if count is False and by in pobcount.CASTERS:
                count = old
            if not count:
                self._without = geardmg.named(old.hin['skills'], self.counter.without(hero) if count is False else ())
                return None
            if count is not old:
                more = by != 'attack' and old.damage0 > count.damage0 and not count.strikes(gem)
                if more:
                    self._hitter = 'old'
                elif count.model.by in self.counter.rules.heroes or self._hitter is None:
                    self._hitter = count
                if more or count.model.by not in self.counter.rules.heroes:
                    count = old
            self._without = geardmg.named(old.hin['skills'], (self._hitter if self._hitter not in (None, 'old') else geardmg.Own(old)).without)
            if count is old and not old.damage0 > 0:
                return None
            sign = '' if count is old else count.sign
            meter = meters.get(sign)
            if meter is None:
                meters.clear()
                meter = meters[sign] = geardmg.Meter(old if count is old else count.beside(old), flaskplaces.IDS)
                if count is not old:
                    self.counter.warm(meter.dmg, meter.spots())
            real = [x for x in (self.copied, self.desk) if (x or {}).get('cls_id')]
            # утерянный самоцвет — в гнезде (seated): счёт даёт узлам вокруг своё и без подсказки, таблица цен — нет, и сверенная по нему
            # без гнезда брала бы его прибавку дважды
            real = [self.seated(jewels.place(node), x) for x in real if jewels.is_jewel(x) for node in self.near_sockets()] + real
            meter.pin(real + [(e or {}).get('item') for e in old.worn.values()])
            return meter
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            i18n.say('gear damage: not counted: %s' % e, flush=True)
            return None

    def _count_hero(self, v, old, gem):
        """Нынешний герой словами программы для счёта (pobcount.describe): класс и Восхождение — по логу, узлы — взятые, выбор
        атрибута у узлов — игрока, а не сказал — плана; gem — камень, которым герой бьёт больше всего. None — класса не знает и лог."""
        seen = self.hero_seen()
        cls = seen.get('class') or (v.get('hero') or {}).get('class')
        geo = ((self.tree_geo('tree') or {}).get('classes') or {}).get(cls) or {}
        asc = next((a['id'] for a in geo.get('ascendancies') or () if a.get('name') == seen.get('ascendancy')), None)
        chosen, _n = wearcheck.choices(self.run.events, self._tree_now(v, v.get('pos')), (self.plan.get('tree') or {}).get('attr'), self.run.picks)
        speech = self.counter.words(self.catalog)
        return pobcount.describe(self.catalog, old.hin, old.worn, {'class': cls, 'ascendancy': asc},
                                 {n['id']: n['attr'] for n in chosen if n.get('attr')},
                                 [a['node'] for a in (v.get('tree') or {}).get('anoint') or () if a.get('node')],
                                 speech.gifts([*self.run.events, *(v.get('gainedRows') or ())], v.get('gainedHand')), self.counter.config(old.zone), speech, gem,
                                 pobcount.inner_gems(self.catalog, v, self.plan, getattr(self.run, 'socket_gem_levels', None)))

    def _count_ahead(self, cp, meter, plan, worn, places, seats):
        """Игрок скопировал вещь: спросить о ней счёт сразу — пока окно готовит остальное, ответы для сравнения уже есть. Раз на вещь."""
        item, slots = self.copied, [r.get('slot') for r in (cp or {}).get('rows') or ()]
        if not item or not slots or not meter.dmg.whole or self._asked[0] is meter and self._asked[1] is item:
            return
        self._asked = (meter, item)
        try:
            asks, cls = [], item.get('cls_id')
            for slot, key in places.items():
                # у самоцветов и монет слот один, а мест несколько: «jewels:<узел>»
                here, one = (worn.get(key) or {}).get('item'), slot.split(':', 1)[0]
                if one in slots and meter.judges(key, (here or {}).get('cls_id'), cls, herostats.awaited(plan, one)):
                    listed = [w['id'] for w, _g in herostats.slot_seq(plan, one)]
                    asks += meter.ahead(key, here, item, listed)
                    moving = seats.moving(item) if slot == seats.main else None
                    if moving:
                        asks += seats.moved_meter(moving).ahead(key, moving[1], item, listed)
            if asks:
                self.counter.ahead(meter.dmg, asks, *meter.strange(item))
        except (KeyError, TypeError, ValueError, AttributeError, IndexError) as e:
            i18n.say('gear damage: not counted: %s' % e, flush=True)

    def _shares_ask(self, sts):
        """Из чего «Урон героя» в сравнениях sts (herostats.compare: _shares) — спросить счёт фоном: пока окно пишет ответ, он обычно
        успевает, а нет — ответ его не ждёт (_damage_told). -> есть ли, чего ждать."""
        count, asks = None, []
        try:
            for one in (st['_shares'] for st in sts if st and st.get('_shares')):
                count = one['meter'].dmg
                asks += one['meter'].share_asks(*one['ask'])
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            i18n.say('gear damage: parts not counted: %s' % e, flush=True)
            return False
        if not asks or count.has(asks):
            return False
        self.counter.tell(count, asks, self._shares_heard)
        return True

    def _shares_heard(self):
        """Счёт ответил, из чего «Урон героя» (Keeper.tell): окно, что его не дождалось, — дорисовать."""
        with self.cond:
            if self._shares_wait:
                self._shares_wait = False
                self._bump(copy=True)

    def _damage_told(self, cp, lang, keep_after):
        """Расшифровка «Урона героя» в строках окна cp (geardmg.Meter.shares): у его строки — of: [{text — строка предмета словами игры
        (свойство на обоих — «+3 → 2 к уровню…», дарованное умение — названием и уровнем, у оружия — база и качество), up — прибавила ли она урона, rel — на сколько
        процентов (None — без неё урона нет вовсе)}]. Урон почти прежний, но одна строка его отняла, а другая вернула, — строка о нём
        встаёт и сама. keep_after — предмет после верного шага (_hold_answer). Счёт ещё не ответил — сейчас без неё."""
        sts = [st for row in cp.get('rows') or () for st in (row.get('st'), (keep_after.get(row.get('row')) or (None, None))[1])
               if st and st.get('_shares')]
        waits, cat = [], self._copy_ctx[lang]['cat']
        try:
            for st in sts:
                one = st['_shares']
                got = one['meter'].shares(*one['ask'])
                if got is None:
                    waits.append(st)
                    continue
                ln = next((x for x in st['lines'] if x['id'] == herostats.DAMAGE), None)
                if got and ln is None and one['line']:
                    ln = one['line']
                    st['lines'].insert(one['at'], ln)
                if got and ln is not None:
                    ln['of'] = [self._share_row(cat, lang, *x) for x in got]
            sign = (cp.get('at'), [(str(st['_shares']['meter']), st['_shares']['ask'][0]) for st in waits])
            if waits and sign != self._shares_sign:         # о том же второй раз не спрашивают: не ответил — окно останется без расшифровки
                self._shares_sign, self._shares_wait = sign, True
                self._shares_wait = self._shares_ask(waits) and self._shares_wait
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            i18n.say('gear damage: parts not counted: %s' % e, flush=True)      # ответ окна из-за расшифровки не пропадает
        finally:
            for st in sts:
                st.pop('_shares', None)

    def _share_row(self, cat, lang, share, whose):
        """Одна часть «Урона героя» (_damage_told): доля и чьи это строки (geardmg.Meter._tries)."""
        if isinstance(whose, dict):
            text = (tr('качество %d → %d%%') % whose['quality'] if 'quality' in whose else
                    tr('база: {0} → {1}').format(*(gamedata.base_word(cat, it) or it.get('base') for it in whose['base'])))
        elif isinstance(whose, tuple):
            text = self._skill_levels(cat, *whose)
        else:
            text = itemcopy.was_now(*(itemcopy.lines_on(cat, it, lang)(' '.join(itemcopy.RE_RANGE.sub('', line).split())) for it, line in whose))
        return {'text': text, 'up': share is None or share > 0, 'rel': None if share is None else int(round(100 * share))}

    @staticmethod
    def _skill_levels(cat, skill, was, now):
        """Умение, которое дарует предмет, — названием и уровнем: «Приспешник скелет-воин (Skeletal Warrior) 14 → 13 уровня»; с одной стороны его
        нет (None) — один уровень."""
        title = gamedata.skill_title(cat, skill)
        if was is None or now is None:
            return tr('{0} {1} уровня').format(title, now if was is None else was)
        return tr('{0} {1} → {2} уровня').format(title, was, now)

    def _count_hold(self, cp):
        """Счёт урона ещё открывает героя (_meter) — копия остаётся «СЧИТАЮ», как при счёте пути (_path_hold): без него ответ о
        вещи был бы другим. Флаконов и оберегов счёт не касается. -> ждёт ли копия."""
        if not self._counting or cp.get('charm') or not any(r.get('slot') not in flaskplaces.IDS for r in cp.get('rows') or ()):
            return False
        cp['pending'] = True
        cp['answer'] = None
        for row in cp.get('rows') or ():
            row['answer'] = row['craftLine'] = None
        return True

    def _arm_worth(self, old, at, worn, places):
        """Сколько урона герою прибавляет единица каждого стата, что план ищет на оружии ({слот: {стат: доля}}:
        invest.Damage.worth): этой мерой сравнение ставит уровень умений и крит рядом с уроном оружия. Урона героя программа не
        знает — пусто, мера прежняя. old — прежний счёт (_damage_old): оружие меряет он."""
        if old is None:
            return {}
        try:
            return {slot: {sid: round(x, 6) for sid, x in
                           old.worth(slot, [w['id'] for w, _g in herostats.slot_seq(at, slot)]).items()}
                    for slot in ('weapon', 'offhand') if places.get(slot) in worn}
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            i18n.say('weapon worth: not counted: %s' % e, flush=True)
            return {}

    def _damage_prep(self, v, data):
        """Вход счёта урона героя и его источники (heroinput.hero_input, herodamage.hero_sources и scale_all) — и то же у
        героя через два уровня по плану (heroinput.ahead_input): раз на признак того, из чего вход (надетое — время записи
        слотов и сам предмет, отметки целей, взятые узлы и Восхождение, уровень героя, шаг — по нему уровень камня, какой
        игрок не отметил, — снятое, вставленное в умения вещей).
        Одного времени мало: у надетого, что улучшили сферой (wear) или скопировали со свежим уровнем его умения
        (fresh_grants), предмет в записи новый, а время прежнее. None — не посчитан (ошибка сказана в журнал)."""
        run = self.run
        raw = (id(self.plan), self.catalog.get('version'), (v.get('hero') or {}).get('level'), v.get('pos'),
               # at предмета — когда его скопировали: тот же предмет от новой копии другим не становится
               tuple((k, (e or {}).get('at'), dict((e or {}).get('item') or {}, at=None)) for k, e in sorted((run.worn or {}).items())),
               tuple((m.get('goal'), m.get('status')) for m in run.marks),
               tuple((e.get('op'), e.get('id')) for e in run.events if e.get('type') in ('passive', 'ascend')),
               # свободные очки — и те, что дало задание: на них план берёт узлы «через два уровня»
               (v.get('tree') or {}).get('free'),
               tuple(sorted((getattr(run, 'off', None) or {}).items())),
               tuple((x.get('skill'), x.get('support')) for x in getattr(run, 'sockets', None) or ()))
        if self._dmg[0] != raw:
            if len(self._dmg_mem) > 4000:
                self._dmg_mem.clear()
            try:
                gems = self.catalog.get('gems') or {}
                anoint = [a['node'] for a in (v.get('tree') or {}).get('anoint') or () if a.get('node')]
                # узлы, что план возьмёт следующими, нужны счёту «через два уровня» (ahead_input)
                values = self.node_values(self.hero_nodes(v, run.events),
                                          [n.get('id') for n in (v.get('tree') or {}).get('next') or () if n.get('id')])
                counted = self._worn_counted(self.shut_places(v, self.hand_rules()))
                levels = functools.lru_cache(1)(lambda: limits.Prep(self.catalog, self.plan))       # план читают, только когда спросят
                hin = heroinput.hero_input(self.catalog, gems, v, self.plan, run.events, counted, values, anoint,
                                           lambda goal: levels().planned(goal, v.get('pos') or 0))
                hk = '%08x' % (hash(repr(raw)) & 0xffffffff)
                prep = self._damage_hero(data, hin, hk)
                later, what, _why = heroinput.ahead_input(self.catalog, gems, v, self.plan, hin, values)
                prep['ahead'] = self._damage_hero(data, later, hk + '+2') if later else None
                prep['what'] = what
                self._dmg = (raw, prep)
            except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
                i18n.say('hero damage: not counted: %s' % e, flush=True)
                self._dmg = (raw, None)
        return self._dmg[1]

    def _damage_hero(self, data, hin, hk):
        """Источники героя по его входу: {hk, hin, low, high, notes, pre — прибавки обеих границ раз на героя}."""
        gems = self.catalog.get('gems') or {}
        low, ctx = herodamage.hero_sources(data, gems, hin['skills'], 'low')
        high, _ctx = herodamage.hero_sources(data, gems, hin['skills'], 'high')
        return {'hk': hk, 'hin': hin, 'low': low, 'high': high, 'notes': ctx['notes'],
                'pre': (herodamage.scale_all(low, hin['mods'], hin['context'], 'low', grow=False),
                        herodamage.scale_all(high, hin['mods'], hin['context'], 'high', grow=False))}

    def _boss_attacks(self, data, bzd, h, slugs, level, zones):
        """Атаки героя h (bossfight) против боссов боя (слаги блока боссов) на уровне level, по возрастанию быстрой границы:
        в каждой зоне боя (_fight_zones) — её монстры боя (_zone_slots) подряд, у места из вариантов — дольший; у боя из
        нескольких зон — по каждой атаке дольшая (сторона риска: варианты босса разной силы). Атака, которой нет против
        одного из монстров (урона по нему нет), — не атака этого боя. None — босса нет в данных урона; SOON — счёт ещё не
        ответил."""
        lists, soon = [], False
        for z in zones or (None,):
            slots = self._zone_slots(data, bzd, slugs, z)
            if not slots:
                return None
            per = []
            for slot in slots:
                alts = []
                for bid in slot:
                    got = (data.get('bosses') or {}).get(bid)
                    if not got:
                        return None
                    key = ('a', h.sign, got[0], level)
                    if key not in self._dmg_mem:
                        one = h.attacks(got[0], level)
                        if one == bossfight.SOON:
                            soon = True
                            continue
                        self._dmg_mem[key] = one
                    alts.append(self._dmg_mem[key])
                if not soon:
                    per.append(herodamage.combine(alts, 'max'))
            if not soon:
                lists.append(herodamage.combine(per, 'sum'))
        return bossfight.SOON if soon else herodamage.combine(lists, 'max')

    def _placed(self):
        """id монстров, что стоят хоть в одной зоне каталога (areas.json, bosses) — раз на каталог."""
        areas = (self.catalog or {}).get('areas') or {}
        key = ('placed', (self.catalog or {}).get('version'), id(areas))
        if key not in self._dmg_mem:
            self._dmg_mem[key] = frozenset(i for a in areas.values() for i in a.get('bosses') or ())
        return self._dmg_mem[key]

    def _zone_slots(self, data, bzd, slugs, zone):
        """Монстры боя в зоне zone (herodamage.zone_slots: id записи, что стоят в зоне, и id, что не стоят нигде; варианты
        одного монстра — по имени в данных урона). zone None — зона не известна: все id записей боя подряд. None — у
        какой-то записи в зоне нет ни одного её монстра."""
        records = [(bzd.bosses.get(s) or {}).get('ids') or () for s in slugs]
        if zone is None:
            return [[i] for ids in records for i in ids]
        areas = (self.catalog or {}).get('areas') or {}
        mons, bosses = data.get('monsters') or {}, data.get('bosses') or {}

        def name_of(bid):
            got = bosses.get(bid)
            return ((mons.get(got[0]) or {}).get('name') or bid) if got else bid
        return herodamage.zone_slots(records, (areas.get(zone) or {}).get('bosses'), self._placed(), name_of)

    def _fight_zones(self, data, bzd, f, slugs, zone, li):
        """Зоны, по монстрам которых считается бой: зона известна (шаг цели, зона героя) и в ней есть монстры боя — она;
        бой карты (строка поиска /api/bz, цель на карте) — зоны его строки: места всех боссов боя с названием карты боя
        на языке страницы и с тем же набором боссов карт (у карты из нескольких зон — все: «Башня Предтеч» разных
        биомов, обычная и квестовая «Медная цитадель»); иначе — общие места боссов боя. Только зоны, где есть монстры
        боя; [] — таких нет."""
        if zone and self._zone_slots(data, bzd, slugs, zone):
            return [zone]
        places = [[p['zone'] for p in (bzd.bosses.get(s) or {}).get('places') or ()] for s in slugs]
        common = [z for z in places[0] if all(z in p for p in places[1:])] if places else []
        name = (f.get('map') or {}).get('name')
        if name is not None and all(bzd.bosses[s]['section'] == 'maps' for s in slugs):
            named = [z for z in common
                     if next((p['name'][li] for p in bzd.bosses[slugs[0]]['places'] if p['zone'] == z), None) == str(name)]
            key = ('mapset', id(bzd))
            if key not in self._dmg_mem:
                at = {}
                for s in bzd.maps:
                    for p in bzd.bosses[s]['places']:
                        at.setdefault(p['zone'], set()).add(s)
                self._dmg_mem[key] = at
            exact = [z for z in named if self._dmg_mem[key].get(z) == set(slugs)]
            common = exact or named or common
        return [z for z in common if self._zone_slots(data, bzd, slugs, z)]

    def _title_name(self, title, lang):
        """Название камня с монстром («Призрак: {0}») — по названию умения в плане, «Русское (English)»: на другом языке — как камень зовёт его
        клиент игры."""
        return title.split(' (')[0] if lang == i18n.SOURCE else gamedata.gem_name(self.catalog, lang, core.english_name(title))

    def _attack_label(self, a, lang):
        gems = self.catalog.get('gems') or {}
        if a.get('title') and '{0}' in ((gems.get(a.get('gem')) or {}).get('name') or ''):
            return i18n.Raw(self._title_name(a['title'], lang))
        return i18n.Raw(heroinput.attack_name(self.catalog, gems, a, lang))

    def _slugs_of(self, bzd, f):
        """Слаги боссов боя: у боя карты из нескольких боссов — те, что строка называет (sites), иначе — ключ боя."""
        keys = [x['key'] for x in f.get('sites') or () if x.get('key') in bzd.bosses]
        return keys if len(keys) > 1 else [f['key']]

    def _fight_time(self, data, bzd, h, f, lang, ahead=False, zone=None):
        """time боя: {best: {name, seconds, from}, top: [до трёх], usual, ratio, ahead} или None — урона нет или босса
        нет в данных урона. best — чем бой короче: всем уроном героя сразу (name — None) или одной атакой; top — атаки
        порознь. h — чьим счётом (_boss_fighter); он ещё не ответил — прежнее время того же боя. Бой — по монстрам его зоны (_fight_zones; zone — зона шага цели или зона героя). usual и
        ratio — у боя карты и контента карты: медиана лучшей атаки по боссам карт на его уровне и отношение к ней; ahead — у босса шага
        кампании (ahead=True): {levels, name, seconds, from, what} у героя через два уровня по плану, если бой короче
        хотя бы на 5%, иначе None."""
        if not f or not isinstance(f.get('level'), int) or f.get('key') not in bzd.bosses:
            return None
        level, slugs = f['level'], self._slugs_of(bzd, f)
        fight = (self.run.id, tuple(slugs), zone, str((f.get('map') or {}).get('name')), level, lang, ahead)
        if h == bossfight.SOON:
            return self._shown.get(fight)
        key = ('t', h.sign) + fight
        if key in self._dmg_mem:
            self._shown[fight] = self._dmg_mem[key]
            return self._dmg_mem[key]
        zones = self._fight_zones(data, bzd, f, slugs, zone, bzd.lang(lang))
        attacks = self._boss_attacks(data, bzd, h, slugs, level, zones)
        usual = (self._tier_usual(data, bzd, h, level)
                 if attacks and all(bzd.bosses[s]['section'] in ('maps', 'content') for s in slugs) else None)
        later = self._boss_attacks(data, bzd, h.ahead, slugs, level, zones) if attacks and ahead and h.ahead else None
        if bossfight.SOON in (attacks, usual, later):
            return self._shown.get(fight)
        got = herodamage.fight_time(attacks, lambda a: self._attack_label(a, lang)) if attacks else None
        if got:
            got = {'best': got['best'], 'top': got['top'], 'usual': None, 'ratio': None, 'ahead': None}
            if usual:
                got['usual'], got['ratio'] = usual, got['best']['seconds'] / usual
            lt = herodamage.fight_time(later, lambda a: self._attack_label(a, lang)) if later else None
            if lt and lt['best']['seconds'] < got['best']['seconds'] * 0.95:
                mine = h.ahead.gems(later[0])
                what = [w for w in h.what if w['kind'] == 'node' or w.get('gem') in mine]
                got['ahead'] = dict(lt['best'], levels=2, what=self._ahead_what(what, lang))
        if len(self._shown) > 4000:
            self._shown.clear()
        self._dmg_mem[key] = self._shown[fight] = got
        return got

    def _ahead_what(self, what, lang):
        """Что добавится через два уровня — словами страницы: узел — {kind, id, name — названием игры на языке страницы
        по id, тем же правилом, что _local_nodes (он ходит только по разделам деревьев)}, камень — {kind, name — название
        камня на языке страницы, level}."""
        out = []
        names = (self.tree_geo('tree') or {}).get('en') or {}
        faces = (self.tree_geo('tree') or {}).get('faces') or {}
        swap = self.hero_face()
        local = ((gamedata.names_pack(self.catalog, lang) or {}).get('nodes') or {}) if lang != 'en' else {}
        for w in what or ():
            if w['kind'] == 'gem':
                en = w.get('name') or ''
                if '{0}' in en:
                    name = self._title_name(w.get('title') or en, lang)
                else:
                    name = heroinput.gem_label(self.catalog, en, lang) or en
                out.append({'kind': 'gem', 'name': i18n.Raw(name), 'level': w.get('level')})
            else:
                nid, plan_name = w.get('id'), w.get('name')
                # узел, который у класса героя другой, — названием своей замены; чего нет в таблицах этого языка: на
                # другом языке — английским, по-русски — как записано в плане
                fid = swap.get(nid, nid)
                other = (faces.get(fid) or plan_name) if fid != nid else \
                    plan_name if lang == i18n.SOURCE else (names.get(nid) or plan_name)
                name = core.clean_markup(local.get(fid) or other) or plan_name
                out.append({'kind': 'node', 'id': nid, 'name': i18n.Raw(name)})
        return out

    def _tier_boss_best(self, data, bzd, h, level):
        """Лучшая атака каждого босса карт на уровне level: [(секунды, слаг, атаки)] по возрастанию — раз на героя и
        уровень; SOON — счёт ещё не ответил. Босс — по монстрам его мест (у варианта для каждой карты свой id), из
        вариантов — дольший: то же правило, что у боя карты (_boss_attacks)."""
        key = ('u', h.sign, level)
        if key not in self._dmg_mem:
            rows, soon = [], False
            for s in bzd.maps:
                b = bzd.bosses[s]
                if level not in (b.get('levels') or ()):
                    continue
                zones = [p['zone'] for p in b.get('places') or () if self._zone_slots(data, bzd, [s], p['zone'])]
                attacks = self._boss_attacks(data, bzd, h, [s], level, zones)
                soon = soon or attacks == bossfight.SOON
                if attacks and not soon and attacks[0]['fast']['seconds'] != float('inf'):
                    rows.append((attacks[0]['fast']['seconds'], s, attacks))
            if soon:
                return bossfight.SOON
            self._dmg_mem[key] = sorted(rows, key=lambda r: (r[0], r[1]))
        return self._dmg_mem[key]

    def _tier_usual(self, data, bzd, h, level):
        """Обычное время для тира: медиана лучшей атаки по боссам карт на уровне level (None — боссов нет; SOON — счёт ещё не
        ответил)."""
        rows = self._tier_boss_best(data, bzd, h, level)
        return statistics.median([r[0] for r in rows]) if rows and rows != bossfight.SOON else rows or None

    def bzt_view(self, lang, sig, last=True):
        """Тиры шагов карт плана (/api/bzt?sig=; задание work/damage/TASK-fight-time-2026-12-04.md): {sig, unknownSlots,
        whole — время всем уроном героя сразу, tiers: [{step, tier, level, seconds — медиана по боссам карт тира, from — у
        обычного босса, top — три лучшие атаки на обычном боссе тира (его время — ближе всех к медиане)}]}. Уровни — те же,
        что у tiers блока боссов последнего состояния на этом языке (timeSig). Их много (по 85 боёв на тир) — отдельно от
        состояния, раз на героя. Признак не тот или урона нет — {sig: None}; счёт ещё не ответил — None (waited), а ждать
        больше некогда (last) — тоже {sig: None}."""
        now = self._dmg_tiers.get(lang)
        data = herodamage.load_cat(self.catalog)
        bzd = bossdanger.load(self.catalog)
        h = self._fighter
        if not now or now[0] != sig or h is None or data is None or bzd is None:
            return {'sig': None}
        got = [] if h == bossfight.SOON else [self._tier_boss_best(data, bzd, h, level) for _step, _tier, level in now[1]]
        if self._fights_due():
            return {'sig': None} if last else None
        _sig, levels, unknown, _run = now
        tiers, whole = [], False
        for (step, tier, level), rows in zip(levels, got):
            if not rows:
                tiers.append({'step': step, 'tier': tier, 'level': level, 'seconds': None, 'from': None, 'top': []})
                continue
            med = statistics.median([r[0] for r in rows])
            usual = min(rows, key=lambda r: (abs(r[0] - med), r[0]))
            one = herodamage.fight_time(usual[2], lambda a: self._attack_label(a, lang)) or {}
            best = one.get('best') or {}
            whole = whole or bool(best) and best['name'] is None
            tiers.append({'step': step, 'tier': tier, 'level': level, 'seconds': med, 'from': best.get('from'), 'top': one.get('top') or []})
        return {'sig': sig, 'unknownSlots': unknown, 'whole': whole, 'tiers': tiers}

    def _bz_tiers(self):
        """Тиры карт по каталогу ({тир: уровень зоны}) и функция «уровень зоны → тир» (нет в каталоге — уровень − 64)."""
        tiers = {int(t): x.get('area') for t, x in ((self.catalog or {}).get('waystones') or {}).get('tiers', {}).items()
                 if str(t).isdigit()}
        return tiers, lambda level: next((t for t, a in tiers.items() if a == level), level - 64)

    @staticmethod
    def _bz_sig(hk, level, li, data):
        """Признак счёта тира: те же числа героя, уровень, язык и файл ударов — те же бои карт (/api/bz)."""
        return '%08x' % (hash(('bz', hk, level, li, data.game)) & 0xffffffff)

    def _bz_tier(self, data, hero, level, li):
        """«Боссы карт T<N>» (bossdanger.tier_block) — раз на числа героя, уровень и язык (_bz_mem)."""
        key = ('t', bossdanger.hero_key(hero), level, li)
        if key not in self._bz_mem:
            self._bz_mem[key] = bossdanger.tier_block(data, hero, level, li)
        return self._bz_mem[key]

    def _pics(self, slugs):
        """Картинки боссов боя (имена файлов без «boss-» и «.webp»), по порядку имени боя: у записи из нескольких
        названных боссов («Ранбу… и Гаркам…») — по картинке на каждого; нет ни одной — []."""
        return [n for s in dict.fromkeys(slugs) for n in self._boss_pics.get(s, ())]

    def _shots(self, slugs):
        """Картинки боя (_pics), рядом с которыми лежит картинка 512 (/icons/boss-<имя>-512.webp): кадр в развёрнутых
        ударах — у пары обе фигуры в одном кадре; нет ни одной — [] (голова боя без кадра)."""
        return [n for n in self._pics(slugs) if n in self._boss_shots]

    def _stand(self, shots):
        """Как пара и тройка стоят в кадре (shot_stand) по рамкам фигур; одна фигура или рамки нет — None (страница
        ставит картинки как есть)."""
        return shot_stand([self._shot_boxes.get(n) for n in shots]) if len(shots) > 1 else None

    def _boxes_now(self):
        """Рамки фигур картинок 512 (shot_boxes) — файл перечитывается, только когда он поменялся (время и размер)."""
        try:
            st = (self.icons_dir / SHOT_BOXES).stat()
            seen = (st.st_mtime_ns, st.st_size)
        except OSError:
            seen = None
        if seen != self._boxes_seen:
            boxes = shot_boxes(self.icons_dir / SHOT_BOXES) if seen else {}
            if boxes is not None:           # None — держит другая программа: рамки прежние, файл прочтёт следующее обращение
                self._shot_boxes, self._boxes_seen = boxes, seen
        return self._shot_boxes

    def _clips_now(self):
        """Набор петель (clip_sets) — папка перечитывается, только когда в ней что-то поменялось (clip_stamp) или index.json
        связки держала другая программа (datafile)."""
        seen = clip_stamp(self.clips_dir)
        if seen != self._clips_seen and not datafile.paused(self.clips_dir):
            self._clips = clip_sets(self.clips_dir) if seen else {}
            pages = {}
            for bundle, idx in self._clips.items():
                for page in idx['pages']:
                    pages.setdefault(page, bundle)
            self._clip_pages, self._clips_seen = pages, None if datafile.waits(self.clips_dir) else seen
        return self._clips

    def _clips_of(self, data, slugs, li):
        """Петли ударов боя для страницы (набор static/clips, _clips_now): {ключ удара: запись} у ударов боссов боя, чья
        страница — в принятой связке; петли — {loops: [{src — адрес ролика, stance — имя стойки на языке страницы, len,
        hits — моменты попадания, с}]} по порядку стоек; без своего движения — {silent: 'name', part — имя удара, частью
        которого он назван, на языке страницы, still — адрес кадра или None} или {silent: 'server'} (приём выбирает
        сервер игры). Ключ, который есть у двух боссов боя из разных связок (пара одной карты), — без записи: чья петля,
        по ключу не сказать. Ни одной записи — None: бой без петель, как раньше."""
        lang = data.langs[li] if 0 <= li < len(data.langs) else 'en'
        out, whose, clash = {}, {}, set()
        for s in dict.fromkeys(slugs):
            bundle = self._clip_pages.get(s)
            idx = self._clips.get(bundle) if bundle else None
            if not idx:
                continue
            boss = data.bosses[s]
            for a in boss.get('attacks') or ():
                key = a.get('key')
                rec = idx['hits'].get(key)
                if rec is None or key in clash:
                    continue
                if whose.get(key, bundle) != bundle:
                    clash.add(key)
                    out.pop(key, None)
                    continue
                whose[key] = bundle
                got = self._clip_hit(data, boss, bundle, idx, rec, lang, li)
                if got:
                    out[key] = got
        return out or None

    @staticmethod
    def _clip_hit(data, boss, bundle, idx, rec, lang, li):
        """Запись удара набора (clip_index) для страницы — адреса файлов, слова на языке страницы (_clips_of)."""
        base = '/clips/%s/' % bundle
        if 'loops' in rec:
            return {'loops': [{'src': i18n.Raw(base + lp['file']),
                               'stance': i18n.Raw(clip_name(idx['stances'].get(lp['stance']), lang)),
                               'len': lp['len'], 'hits': list(lp['hits'])} for lp in rec['loops']]}
        if rec['silent'] == 'name':
            part = next((a for a in boss.get('attacks') or () if a.get('key') == rec['part_of']), None)
            if part is None:
                return None
            return {'silent': i18n.Raw('name'), 'part': i18n.Raw(data.names[part['n']][li]),
                    'still': i18n.Raw(base + rec['still']) if rec['still'] else None}
        return {'silent': i18n.Raw('server')}

    def _bz_fight(self, data, hero, li, slugs, level, zone=None):
        """Бой — строка блока боссов: {key — слаг первого (id складки), name, level — уровень боя, cond — оговорка боя,
        lead, sites — [{key, name}] боссов боя, у которых есть страница сайта (у пары и тройки боссов одной карты — у
        каждого своя), pics — картинки боссов боя (страница ставит их перед именем: /icons/boss-<имя>.webp), shots —
        те из них, у которых есть картинка 512 (кадр в развёрнутых ударах: /icons/boss-<имя>-512.webp), stand — как
        пара и тройка стоят в этом кадре (shot_stand; у одной фигуры — None), clips — петли ударов боя (_clips_of; нет
        — None), map — {name, tier} у босса карты, у босса контента карт — название контента и content: True, danger — счёт bossdanger.block с единицами словами сайта или None —
        «данных об ударах нет»}. Один и тот же для босса карты, где герой, и для карты, найденной в поле «Карта или
        босс», — числа одни и те же."""
        if len(slugs) > 1 and all(data.bosses[s]['section'] == 'maps' for s in slugs):
            # пара и тройка одной карты — по порядку файла ударов, как в строке поиска: имя и кнопки читаются одинаково
            slugs = [s for s in data.maps if s in slugs]
        bs = [data.bosses[s] for s in slugs]
        one = bs[0]
        shots = self._shots(slugs)
        out = {'key': slugs[0], 'name': i18n.Raw(data.joined_name(slugs, li)), 'level': level,
               'cond': i18n.Raw(one['cond'][li]) if len(bs) == 1 and one.get('cond') else None,
               'lead': i18n.Raw(one['lead'][li]) if len(bs) == 1 and one.get('lead') else None,
               'sites': [{'key': s, 'name': i18n.Raw(data.bosses[s]['name'][li])} for s in dict.fromkeys(slugs)
                         if data.bosses[s].get('page')],
               'pics': self._pics(slugs), 'shots': shots, 'stand': self._stand(shots),
               'clips': self._clips_of(data, slugs, li),
               'danger': self._bz_danger(data, hero, li, slugs, level)}
        if all(b['section'] in ('maps', 'content') for b in bs):
            place = next((p for p in one['places'] if p['zone'] == zone), one['places'][0] if one['places'] else None)
            out['map'] = {'name': i18n.Raw(place['name'][li]) if place else '', 'tier': self._bz_tiers()[1](level)}
            if one['section'] == 'content':
                out['map']['content'] = True
        return out

    def _bz_danger(self, data, hero, li, slugs, level):
        """Счёт боя (bossdanger.block) — раз на числа героя, боссов, уровень и язык (_bz_mem); имена ударов и единицы —
        словами сайта. Чисел героя нет или ударов на уровне нет — None."""
        if hero is None:
            return None
        key = ('b', bossdanger.hero_key(hero), tuple(slugs), level, li)
        if key not in self._bz_mem:
            self._bz_mem[key] = bossdanger.block(data, slugs, level, hero, li)
        got = self._bz_mem[key]
        if got is None:
            return None
        return dict(got, rows=[dict(r, name=i18n.Raw(r['name']), unit=i18n.Raw(data.unit(r['unit'], li)))
                               for r in got['rows']],
                    resist=[dict(x, name=i18n.Raw(x['name'])) for x in got['resist']])

    def bz_view(self, lang, level, last=True):
        """Бои карт тира для карты, найденной в поле «Карта или босс» блока боссов (/api/bz?level=; слова автора
        2026-12-03: «открывая босса я хочу видеть тоже самое что показывается когда я вхожу на карту по текущему боссу»):
        {sig, level, maps — [{map, biomes?, twin? и boss (одноимённые строки контента карт), fight — тот же бой, что у
        «Босса карты» (_bz_fight), на уровне тира}]}. Страница
        находит карту по названию, как поле, и рисует её бой тем же видом. Их много, а смотрят одну, — поэтому отдельно от
        состояния. Чисел героя нет или на уровне нет боссов карт — {sig: None}. Счёт ещё не сказал, сколько идут бои, — None
        (waited), а ждать больше некогда (last) — без времени."""
        now = self._bz_last.get(lang)
        if not now or now[0] is None or not isinstance(level, int):
            return {'sig': None}
        hero, data, li = now
        hk = bossdanger.hero_key(hero)
        key = ('f', hk, level, li)
        if key not in self._bz_mem:
            got = self._bz_tier(data, hero, level, li)
            maps = []
            for m in got['maps'] if got else ():
                f = self._bz_fight(data, hero, li, m['keys'], level)
                # название карты — как в строке поля (у карты нескольких зон — то же, что у всех её зон)
                f['map']['name'] = i18n.Raw(m['map'])
                maps.append(dict({'map': i18n.Raw(m['map'])},
                                 **({'biomes': [i18n.Raw(x) for x in m['biomes']]} if 'biomes' in m else {}),
                                 **({'twin': True, 'boss': i18n.Raw(m['boss'])} if m.get('twin') else {}), fight=f))
            self._bz_mem[key] = {'sig': self._bz_sig(hk, level, li, data), 'level': level, 'maps': maps} if got else None
        got = self._bz_mem[key]
        if not got:
            return {'sig': None}
        # время боя — счётом героя последнего состояния; память боёв — не трогаем
        dmg, bzd = herodamage.load_cat(self.catalog), bossdanger.load(self.catalog)
        h = self._fighter
        if h is None or dmg is None or bzd is None:
            return dict(got, maps=[dict(m, fight=dict(m['fight'], time=None)) for m in got['maps']])
        maps = [dict(m, fight=dict(m['fight'], time=self._fight_time(dmg, bzd, h, m['fight'], lang))) for m in got['maps']]
        return None if self._fights_due() and not last else dict(got, maps=maps)

    # --- путевой камень по числам героя и босса -----------------------------------------------------

    def _res_view(self, v, lang):
        """Ответ окна на скопированный ресурс (invest.py): куда его вложить или не тратить — {verdict, why, rows} в v['copy'].
        Ответ о предметах помнится по тому, от чего зависит (_res_mem): новая строка лога его не пересчитывает; о камнях
        умений — нет: он зависит и от «Игры». Счёт урона ещё открывает героя (_meter) — «СЧИТАЮ», как у вещи (_count_hold)."""
        cp, res, took = v['copy'], self.copied['res'], time.perf_counter()
        wait = self._counting and res['kind'] != 'other'
        self._keep_open(cp, wait)
        if wait:
            cp.update(pending=True, icon=invest.icon_of(self.catalog, set(self.icon_names()), res))
            return
        try:
            desk = self.desk_for(lang)
            hin, hk, ahead, ci = self._measure_of(v, lang)
            key = (res['at'], desk.memo_sig(), hk, ahead, ci)
            got = self._res_mem.get(lang)
            if got is None or got[0] != key or res['kind'] in ('uncut', 'links'):
                got = self._res_mem[lang] = (key, invest.answer(desk, res, v, hin, ahead, ci))
            cp.update(got[1])
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            cp.update(verdict='uncounted', why=tr('не посчитано'), rows=[], icon=None)
            i18n.say(tr('Ресурс не посчитан: %s') % e, flush=True)
        cp['took'] = round((time.perf_counter() - took) * 1000)

    def _way_view(self, v, lang, hero, bosses=True):
        """Окно путевого камня (waystone.judge, задание work/bestiary/TASK-waystone-2026-12-03.md). Свойства, что меняют
        размер удара (waystone.HIT), — по числам героя: очки — десятые доли прибавки урона по герою от ударов боссов карт
        тира камня на уровне его зоны (bossdanger.stone_tier); остальные — по таблице knowledge/waystones.json. why —
        почему очки по таблице: 'hero' — чисел героя нет (модель «Крафта» не посчиталась), 'data' — ударов боссов на
        уровне зоны камня нет; None — по числам героя (или свойства камня скрыты). bz — боссы карт тира с камнем: {sig,
        tier, level, lv, c — сколько боссов какого вида ({one, may, safe}), m, c0 — без камня, used — свойства камня,
        учтённые в ударах (семейства по порядку камня),
        hero — {life, es, ward, pool}}; карты для поиска и удары их боссов страница берёт отдельно (way_json,
        по sig) — их много, а окно живёт секунды. Состояние без боссов (bosses False — «Крафт», «Надеть») окна не рисует:
        там очки по таблице."""
        stone = self.way
        level = (v.get('hero') or {}).get('level')
        traits = self.hero_traits(v)
        got = sig = why = None
        if bosses and not (stone.get('blind') or stone.get('dark')):
            data = bossdanger.load(self.catalog)
            if hero is None:
                why = 'hero'
            elif data is None:
                why = 'data'
            else:
                got, sig = self._way_tier(data, hero, stone, lang)
                if got is None:
                    why = 'data'
        w = waystone.judge(self.catalog, self.know, stone, level, traits, lang, got['more'] if got else None, hero,
                           exp=self.xp_exp)
        w['why'], w['bz'] = why, None
        if got:
            used = list(dict.fromkeys(m['fam'] for m in stone['mods'] if m.get('fam') in waystone.HIT))
            w['bz'] = {'sig': sig, 'tier': stone['tier'], 'level': stone['area'], 'lv': got['lv'], 'c': got['c'],
                       'm': got['m'], 'c0': got['c0'], 'used': used, 'chaos': got['chaos'],
                       'hero': {k: hero[k] for k in ('life', 'es', 'ward', 'pool')}}
        return w

    def _way_lost(self, why):
        """Путевой камень, ответ о котором сорвался: тир, зона и почему (why — слова faults.why), без свойств и боссов."""
        return {'at': self.way.get('at'), 'name': self.way.get('name'), 'tier': self.way['tier'], 'area': self.way['area'], 'hero': None, 'over': 0,
                'verdict': 'unknown', 'score': 0, 'rows': [], 'note': i18n.join(' · ', [tr('не посчитано'), why]), 'xp': None, 'gems': [],
                'gemNeed': {}, 'by': 'table', 'why': None, 'bz': None}

    def _way_tier(self, data, hero, stone, lang):
        """Боссы карт тира камня с его свойствами (bossdanger.stone_tier) — раз на камень, числа героя и язык (_bz_mem):
        (счёт или None, sig — признак счёта для страницы)."""
        li = data.lang(lang)
        key = ('way', stone.get('at'), stone['area'], bossdanger.hero_key(hero), li)
        if key not in self._bz_mem:
            full, singles = waystone.hit_mods(self.catalog, stone)
            self._bz_mem[key] = bossdanger.stone_tier(data, hero, stone['area'], li, full, singles)
        got = self._bz_mem[key]
        sig = '%08x' % (hash(key) & 0xffffffff)
        self._way_last[lang] = (sig, got, data, li)
        return got, sig

    def way_json(self, lang):
        """Карты тира для поиска «Карта или босс» окна путевого камня и удары их боссов — то, что страница берёт отдельно
        от состояния (/api/way): {sig, maps — [{map, biomes?, boss, keys — слаги боссов, lv, c — сколько ударов какого
        вида с камнем, c0 — без камня, m, top, resist — защита боссов, sites — [{key, name}]
        боссов карты со страницей сайта, pics — картинки боссов карты, shots — те из них, у которых есть картинка 512
        (кадр в развёрнутых ударах), stand — как пара и тройка стоят в кадре (shot_stand), clips — петли ударов боссов
        карты (_clips_of)}], hits — {слаг: [строки ударов с камнем (bossdanger.row_out), unit — словами сайта, pct0 — без
        камня]}}. Счёта ещё нет — {sig: null}."""
        last = self._way_last.get(lang)
        if not last or last[1] is None:
            return json.dumps({'sig': None})
        sig, got, data, li = last
        maps = []
        for m in got['maps']:
            shots = self._shots(m['keys'])
            maps.append(dict(m, sites=[{'key': s, 'name': data.bosses[s]['name'][li]} for s in m['keys']
                                       if data.bosses[s].get('page')], pics=self._pics(m['keys']),
                             shots=shots, stand=self._stand(shots), clips=self._clips_of(data, m['keys'], li)))
        hits = {s: [dict(r, unit=data.unit(r['unit'], li)) for r in rows] for s, rows in got['hits'].items()}
        return json.dumps({'sig': sig, 'maps': maps, 'hits': hits}, ensure_ascii=False)

    def open_boss(self, key, lang):
        """Страница босса на сайте программы — в браузере системы (как open_site); key '' — список боссов (строка «Боссы карт
        T<N>»). Адрес собирает программа: слаг — только из файла ударов каталога, у которого есть страница; язык — язык
        страницы программы (английский — без своей папки, с ?lang=en: иначе сайт уведёт на язык браузера)."""
        data = bossdanger.load(self.catalog)
        if data is None or not isinstance(key, str):
            return False
        if key and not (data.bosses.get(key) or {}).get('page'):
            return False
        code = lang if lang in data.langs else 'en'
        url = '%s/%sbosses/%s%s' % (about.SITE, '' if code == 'en' else code + '/', key + '/' if key else '',
                                    '?lang=en' if code == 'en' else '')
        try:
            return bool(self.opener(url))
        except Exception as e:   # noqa: BLE001 — браузер системы не открылся: странице говорим «не удалось»
            i18n.say('boss page not opened: %s' % e, flush=True)
            return False

    def craft_view(self, lang=i18n.SOURCE, v=None):
        """Данные режима «Крафт» (адрес /craft): {'plans', 'runs' — для шапки, как у «Разбора»; 'hero' — уровень героя;
        'drop' — какого уровня предметы сейчас падают (ilvl, tier — тир карт); 'needs' — нужды (стат с пределом);
        'slots' — {change, keep}: что искать в каждом слоте и где ловить; 'table' — последний скопированный предмет
        (craftdesk.Desk.table_card); 'mods' — его возможные свойства (modsref.block: что может появиться в префиксах и
        суффиксах от сфер, сущностей и очернения и что встаёт в гнёзда; считаются вместе с «Верстаком», без Desk; сторона
        «Гнёзда» — со слоем героя этого состояния, mods_card); 'worn' — сколько слотов надето; 'statFill' — свойства игры с одним местом числа и знак их строки, как у
        «Игры»: по ним ряды окна сравнения на «Верстаке» пишут значение на месте «#» (задание 2 stat-props)}. Считается из
        того же состояния, что «Игра» (v — оно уже собрано)."""
        rows = self.run_list()
        v = v if v is not None else self.view(lang, bosses=False)
        out = {'plans': self.plans_view(rows), 'runs': rows, 'hero': {'level': (v.get('hero') or {}).get('level')},
               'drop': None, 'needs': [], 'slots': {'change': [], 'keep': []}, 'table': None, 'worn': 0,
               'statFill': dict(v.get('statFill') or {}), 'mods': None}
        args = self._desk_args.get(lang)
        if not args or not (self.catalog or {}).get('craft'):
            out['mods'] = self.mods_card(lang)
            return out
        desk = self.desk_for(lang)
        # сторона «Гнёзда» — с героем этого состояния: что ему уже падает (задание 7, правило 7)
        out['mods'] = self.mods_card(lang, hero=desk)
        out['worn'] = len(desk.items())
        out['drop'] = {'ilvl': desk.ilvl, 'tier': craftdesk.tier_of(self.catalog, desk.ilvl)}
        out['findAt'] = desk.find_at()          # заголовок «Поиска» (задание 22): где падают предметы этого уровня
        try:
            out['needs'] = desk.needs()
            # слоты, где предмет отмечен надетым, а программа его не видела: числа «Нужд» посчитаны без них
            out['blind'] = desk.blind_words()
            out['unseen'] = desk.unseen_words()     # то же о синем надетом из простой копии: сущность на нём не названа
            out['slots'] = desk.slots([r for r in itemcopy.slot_rows(v) if r['slot'] not in flaskplaces.IDS])
            self._hand_slot_words(out['slots'], v, args[2])
            out['slots'] = dict(self._craft_lines(desk, out['slots'], lang), aims=self._jewel_aims(v, desk, lang))      # задание 47: строка «под крафт»
            if self.desk is not None:
                self._craft_table(lang, v, desk, out)
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            out['error'] = faults.why(e, 'craft not computed')
        return out

    def _craft_table(self, lang, v, desk, out, risk=True):
        """«Верстак» в данных «Крафта» (out['table']): предмет на столе этим Desk. risk — спросить ли поток пути о блоке «Рискнуть», когда он ещё не
        посчитан. Под замком."""
        if jewels.is_jewel(self.desk) and self._jewel_slot():
            # самоцвет на «Верстаке» (кусок 3): места — гнёзда героя, расчёт — тот же, что у окна (_jewel_rows)
            cand = self._jewel_copy(self.desk)
        else:
            rules = self.hand_rules()
            cand = itemcopy.compare(self._craft_plan(rules), v, self.desk, self.hand_fit(v, self.desk, rules)) or {}
            if coins.is_coin(self.desk) and self.desk.get('corrupted') and self._coin_slot():
                # монета Просперо — место плана, но не крафта: «Верстак» говорит, почему (не «класс не из плана»)
                cand['note'] = tr('осквернён — изменить нельзя')
        rows = cand.get('rows') or []
        # задание 31: «Верстак» найденного предмета — строка окна (выбор игрока или cp.pick) и её ответ (row.answer,
        # той же функцией); надетый — как прежде
        win, said = self._desk_row(v, cand, lang, desk)
        pick = [r for r in rows if win is not None and r.get('row') == win.get('row')]
        if pick and win.get('slot') == jewels.ID and win.get('key'):
            # самоцвет (кусок 3): гнездо и вердикт строки окна — вставленный сравнивается со своим гнездом
            pick = [dict(pick[0], key=win['key'], verdict=win.get('verdict'))]
        found = (win or {}).get('answer') if win is not None and win.get('verdict') != 'worn' else None
        found = self._found_of(found, said)
        if (found or {}).get('kind') in (None, 'unknown', 'worn'):
            found = None
        # задание 35: надетый — блок окна надетого (ответ окна о нём, mode worn) — тот же объект
        own = said if (said or {}).get('mode') == 'worn' else None
        mine = desk.for_row(self._row_own(lang, self.desk, win))
        thing = self.seated(win['key'], self.desk) if pick and win.get('slot') == jewels.ID and win.get('key') else self.desk
        out['table'] = mine.table_card(thing, pick or [r for r in rows if (r.get('hand') or {}).get('state') != 'no'] or rows,
                                       found=found, own=own)
        if (out['table'] or {}).get('risk') == 'wait':
            del out['table']['risk']            # встанет, когда посчитан: слово окна его не ждёт
            if risk:
                self._risk_want(lang, win['slot'], win['key'], thing)
        due = self._path_due_of(desk, self.desk)
        if due and out['table'] is not None:
            # задание 34, шаг 2: путь ещё считается — «Верстак» в «СЧИТАЮ», как у лёгкого шага (craft_light)
            out['table'] = self._table_wait(self.desk)
            # К1(121): предмет на столе без живой копии — задание «Верстака» (без копии, с отметкой стола): по
            # готовности и при сбое счёта — толчок «Крафту»
            self._path_want(lang, due, table=None if self.copied is self.desk else self.desk)
        elif out['table'] is None:
            out['table'] = {**{k: self._copy_head(self.desk)[k] for k in ('name', 'base')}, 'none': cand.get('note') or True}
        elif 'found' in out['table'] and win.get('wear') is not None:
            # поправка ведущей к договору данных: проверка надевания той же строки, что дала found (row.wear:
            # state, lines, hero, notes) — строка «нельзя / ОСТОРОЖНО · атрибуты» в блоке «Верстака»
            out['table']['wear'] = win['wear']

    def _jewel_aims(self, v, desk, lang):
        """Самоцветы, которые план назвал, а у героя их ещё нет, — строками «Поиска экипировки»: у каждого гнезда ближайший по плану. [{name, icon, nest —
        «Гнездо N», step — к какому шагу, got — где берут, foe — бой с боссом, с которого он падает (_jewel_foe)}]. Того, что ищут позже, здесь нет; уникального
        до карт — тоже, пока не подошёл его срок: боссы и места, где их берут, — на картах."""
        out, seen = [], set()
        for g in sorted(v.get('jewelAims') or (), key=lambda g: (g['n'] or 99, 999 if g['needIdx'] is None else g['needIdx'])):
            got = g['got'] or {}
            if (g['urgency'] not in ('seek', 'due', 'overdue') or g['nest'] in seen
                    or g['unique'] and g['urgency'] == 'seek' and (desk.ilvl or 0) < craftplan.MAPS_FROM):
                continue
            seen.add(g['nest'])
            out.append({'name': g['title'], 'icon': g['icon'], 'nest': tr('Гнездо %d') % g['n'] if g['n'] else jewels.class_word(self.catalog, lang),
                        'step': g['needName'], 'got': jewels.got_words(got, True) if got else None,
                        'foe': self._jewel_foe(got['boss'], v, desk, lang) if got.get('boss') else None, 'oil': self._jewel_oil(g, desk, lang)})
        return out

    def _jewel_oil(self, g, desk, lang):
        """Чем намазать самоцвет, который назвал план (g — jewelAims): эмоцией плана, а не назвал он её — той, с которой герою больше пользы (Desk.best_oil):
        {name, icon, said — «лучше на 4%» против него же без эмоции, atlas — узлы атласа, без которых она герою не падает}. Узлы вокруг гнезда — у героя, а
        гнезда он ещё не взял — по дереву плана к сроку цели. None — на такой самоцвет эмоций нет или польза не посчитана, а план эмоции не назвал."""
        if not g['base'] or not gamedata.jewel_oils(self.catalog, g['base']):
            return None
        try:
            near, tree = self.near_sockets().get(g['nest']), self.tree_geo('tree')
            if near is None and tree and jewelradius.lost(desk.white_of(g['base'])):
                pos = len(self.plan.get('steps') or ()) if g['needIdx'] is None else g['needIdx']
                nodes = [n.get('id') if isinstance(n, dict) else n for n in (jewels.stage_versions(self.plan)[buildstage.number(self.plan, pos) or 0][1] or {}).get('nodes') or ()]
                near = jewelradius.around(tree, [*nodes, g['nest']], jewelradius.gifts(self.catalog, self.tree_values(), nodes)).get(g['nest'])
            got = desk.best_oil(g['base'], near, g['emotion'])
            name = g['emotion'] or got and got[0]
            if not name or not g['emotion'] and got[1] <= 0:
                return None
            lacks = [n for n, names in (desk.rule.get('dropAtlas') or {}).items() if name in names and desk.atlas is not None and n not in desk.atlas]
            atlas = self.tree_geo('atlas') or {}
            return {'name': desk.game.name(name), 'icon': next((x['icon'] for x in desk.icons_of([name]) if x.get('icon')), None),
                    'said': tr('лучше на {0}').format('%d%%' % int(got[1] + 0.5)) if got and got[1] >= 0.5 else None,
                    'atlas': [i18n.NodeName((atlas.get('name') or {}).get(n) or (atlas.get('en') or {}).get(n) or n, n, (atlas.get('en') or {}).get(n) or n) for n in lacks]}
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            i18n.say(tr('Крафт не посчитан: %s') % e, flush=True)
            return None

    def _jewel_foe(self, slug, v, desk, lang):
        """Бой героя с боссом slug, как он есть сейчас: {one — сколько ударов убьют, may — сколько ещё могут, m — всего} (bossdanger.block); первый бой с
        вершинным боссом — на меньшем уровне. None — ударов этого босса или чисел героя в данных нет."""
        data = bossdanger.load(self.catalog)
        boss = data.bosses.get(slug) if data is not None else None
        try:
            hero = bossdanger.hero_of(*desk.totals(), ci='ci' in self.hero_traits(v)) if boss else None
            seen = {e['code']: e['level'] for e in self.run.events if e.get('type') == 'zone' and e.get('level')} if hero else {}
            got = self._bz_danger(data, hero, data.lang(lang), [slug], bossdanger.fight_level(boss, None, seen, ahead=lambda code: None)) if hero else None
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            i18n.say('boss danger: hero numbers not counted: %s' % e, flush=True)
            return None
        return dict(one=got['c']['one'], may=got['c']['may'], m=got['m']) if got else None

    # --- счёт пути (задание 34, шаг 2) --------------------------------------------------------------------------------

    def _path_due_of(self, desk, item):
        """Задания счёта пути, что этот Desk поставил предмету item (Desk.path_due: слово окна ждёт ответа модуля
        пути). [] — нет."""
        if desk is None or item is None:
            return []
        # место белой базы предмета — (место, 'white'); утерянный самоцвет крафт знает в гнезде — с узлами вокруг (seated)
        mine = lambda key: craftdesk.craftcore.sig(self.seated(key[0] if isinstance(key, tuple) else key, item))      # noqa: E731
        return [j for (_slot, key, s), j in list(desk.path_due.items()) if s == mine(key)]

    def _path_hold(self, cp, lang):
        """Окну нужен счёт пути, а готового ответа модуля нет (задания у Desk этой копии) — копия остаётся «СЧИТАЮ»
        (cp.pending, как лёгкий шаг задания 36): слова о предмете в данных нет ни в каком виде — ни ответа окна,
        ни слова строк, ни блока о крафте; задания — потоку пути. Слово уже точно у каждой строки, что ждёт, и у окна
        (answer.counting: не хватает только числа) — копия отвечает, на месте числа — знак счёта. Под замком. -> ждёт ли
        копия счёта."""
        due = self._path_due_of((self._desks.get(lang) or (None, None))[1], self.copied)
        if not due:
            return False
        said = {(r['slot'], r.get('key')) for r in cp.get('rows') or () if (r.get('answer') or {}).get('counting')}
        if cp.get('answer') and all((j['slot'], j['key']) in said for j in due):
            self._path_want(lang, due)
            return False
        cp['pending'] = True
        cp['answer'] = None
        for row in cp.get('rows') or ():
            row['answer'] = None
            row['craftLine'] = None
        self._path_want(lang, due)
        return True

    def _seek_want(self, cp, lang):
        """Окно надетого, чьей строки «искать» ещё нет: какую белую базу места крафтить, не посчитано (Desk.white_row). Ответ её не ждёт — слово уже
        точно (answer.counting), строку досчитает поток пути (_seek_run) и толкнёт окно. Под замком."""
        ans, desk = cp.get('answer') or {}, (self._desks.get(lang) or (None, None))[1]
        row = next((r for r in cp.get('rows') or () if r['row'] == ans.get('row')), None) if ans.get('mode') == 'worn' else None
        job = desk.seek_due.get((row['slot'], row.get('key'))) if row is not None and desk is not None else None
        if job is not None:
            ans['counting'] = True
            self._path_want(lang, [job])

    def _table_wait(self, item):
        """«Верстак» в «СЧИТАЮ», пока путь считается: шапка предмета и t.pending — как у лёгкого шага (craft_light)."""
        return dict(self._copy_head(item), pending=True, icon=gamedata.item_icon(self.catalog, item, set(self.icon_names())))

    def _path_live(self, job):
        """Задание счёта ещё о нынешней копии (у задания без копии — копии нет) и о нынешней подписи памяти
        (Desk.memo_sig, _path_sig — то, от чего зависит ответ модуля пути: его память по ней же): строка лога, что подписи
        не меняет (зона того же уровня), счёт не прерывает; меняет (новый уровень героя) — прерывает. Под замком."""
        if job['at'] is not None and (self.copied or {}).get('at') != job['at']:
            return False
        return self._path_sig(job['lang']) == job['fail'][0]

    def _path_sig(self, lang):
        """Подпись памяти (Desk.memo_sig) нынешнего состояния: у Desk окон этого состояния (desk_for), иначе — у Desk по
        последним данным «Игры» (_desk_args; раз на их набор — view ставит новый). Окна нового состояния ещё не
        спрашивали (данные прежние) — подпись прежняя: счёт идёт, решит tick после их счёта. Под замком; последняя
        подпись — в _path_sigs (её читает _path_yield без замка). None — данных нет."""
        got = self._desks.get(lang)
        if got and got[0] == self.state_version:
            sig = got[1].memo_sig()
        else:
            args = self._desk_args.get(lang)
            if args is None:
                return None
            mem = self._path_argsig.get(lang)
            if mem is not None and mem[0] is args:
                sig = mem[1]
            else:
                desk = craftdesk.Desk(*args, lang=lang, **dict(self._desk_kw.get(lang, {}), grow={}))
                sig = desk.memo_sig()
                self._path_argsig[lang] = (args, sig)
                self._retire(desk)
        self._path_sigs[lang] = sig
        return sig

    def path_prefetch(self, lang, slot, key, item, bar):
        """Задание пути без копии (решение ведущей, п. 3 — место для прогрева белой базы слота): путь предмета item на
        слоте slot (планка bar — надетое как есть) считается тем же потоком пути, ответ ложится в память модуля (окно
        возьмёт его через craftpath.known); ничего не публикует; уступает заданию с копией — прекращается и встаёт в
        очередь заново. Под замком."""
        desk = self.desk_for(lang)
        sig = craftdesk.craftcore.sig(item)
        job = {'slot': slot, 'key': key, 'item': item, 'bar': bar, 'fail': (desk.memo_sig(), slot, key, sig),
               'state': self.state_version, 'lang': lang, 'at': None}
        k = self._path_key(job)
        with self._path_cv:
            if k not in self._path_jobs and k != self._path_running:
                self._path_jobs[k] = job
            if self._path_thread is None:
                self._path_thread = threading.Thread(target=self._path_loop, name='path', daemon=True)
                self._path_thread.start()
            self._path_cv.notify()

    @staticmethod
    def _path_key(job):
        """Ключ задания в очереди пути: то же задание не ставится дважды; слово без числа (over) и полный счёт — разные."""
        return job['fail'][0], job['lang'], job['at'], job['slot'], job['key'], job['fail'][3], job.get('over') is not None

    def _path_want(self, lang, jobs, table=None):
        """Задания счёта пути — потоку пути: прежней копии и прежней подписи памяти уходят (последнее побеждает), то же
        задание не ставится дважды (и то, что уже считается: ключ — подпись памяти, не версия состояния — строка лога,
        что подписи не меняет, счёта не повторяет). table — предмет на «Верстаке» без живой копии (К1(121)): задания —
        без копии, с отметкой стола (_table_live: толчок «Крафту» по готовности и при сбое); слова без числа (over) он не
        показывает — счёт сразу полный. Под замком."""
        at, state = (self.copied or {}).get('at'), self.state_version
        sigs = {lg: self._path_sig(lg) for lg in {lang} | {j['lang'] for j in list(self._path_jobs.values())}}
        with self._path_cv:
            for k in [k for k, j in self._path_jobs.items()
                      if j['fail'][0] != sigs.get(j['lang']) or (j['at'] is not None and j['at'] != at)]:
                del self._path_jobs[k]
            self._path_ms = {a: ms for a, ms in self._path_ms.items() if a == at}
            for j in jobs:
                j = dict(j, state=state, lang=lang, table=table, **({'at': at} if table is None else {'at': None, 'over': None}))
                k = self._path_key(j)
                if k not in self._path_jobs and k != self._path_running:
                    self._path_jobs[k] = j
            if self._path_jobs and self._path_thread is None:
                self._path_thread = threading.Thread(target=self._path_loop, name='path', daemon=True)
                self._path_thread.start()
            self._path_cv.notify()

    def _path_loop(self):
        """Поток пути: задания по одному (_path_jobs), счёт — вне общего замка (_path_run); ошибка задания поток не
        роняет."""
        while True:
            self._path_rest()
            with self._path_cv:
                if not self._path_jobs:
                    continue
                # с копией — первым, потом «Верстака» (К3(122)), потом прогрев и прочие без копии; у копии сначала слова всех
                # её мест (over), потом числа; внутри — по очереди
                k = min(self._path_jobs, key=lambda x: (self._path_rank(self._path_jobs[x]), self._path_jobs[x].get('over') is None))
                job = self._path_jobs.pop(k)
                self._path_running = k
            try:
                with pobcount.quiet():      # счёту урона вопросы этого потока — фоновые
                    self._path_run(job)
            except pobcount.Old:            # герой уже другой: о нём окно спросит само
                pass
            except pobcount.Gone:
                self._count_gone()
            except Exception as e:          # noqa: BLE001 — поток пути живёт: следующее задание считается
                i18n.say('path: worker error (%s)' % type(e).__name__, flush=True)
            finally:
                with self._path_cv:
                    self._path_running = None

    def _path_rest(self):
        """Перед заданием — отпустить Desk прошлых состояний (_retire) и лишнее у окна (gctune.shed): вопросы подряд пауз не оставляют, и память ждала
        бы полной уборки. Задание уже ждёт — не дольше REST секунд. Заданий нет — ещё и памяти своего Desk, когда их больше HOLD, а потом ждать."""
        import craftpath
        end = time.monotonic() + REST

        def go_on():
            if self._path_jobs and time.monotonic() > end:
                raise PathYield
        try:
            self._drop(craftpath, go_on)
            if self._full:
                gctune.shed(self, pause=self._between(go_on))       # замок берёт сама уборка: взятый и здесь, он в её паузах не освобождался бы
                self._full = False
            if self._path_jobs:
                return
            if self._path_desk is not None and sum(map(len, gctune.memories(self._path_desk[2]))) > HOLD:
                craftpath.release(self._path_desk[2], go_on)
        except PathYield:
            return
        except Exception as e:          # noqa: BLE001 — поток пути живёт: не вышло — памяти уйдут полной уборкой
            i18n.say('path: worker error (%s)' % type(e).__name__, flush=True)
            with self.cond:
                self._spent, self._full = [], False
        with self._path_cv:
            while not self._path_jobs and not self._spent and not self._full:
                self._path_cv.wait()

    def _between(self, go_on):
        """Пауза между частями уборки под общим замком: отпустить его тому, кто ждёт; go_on — прервать уборку (PathYield)."""
        def tick():
            self.cond.release()
            try:
                time.sleep(0.001)
                go_on()
            finally:
                self.cond.acquire()
        return tick

    def _path_yield(self, job):
        """Desk.pause Desk счёта пути (его зовёт слово окна на каждом состоянии пути): ввод несут (копию, клавишу, кнопку
        — команда в очереди) или копия уже сменилась — счёт уступает интерпретатор на 50 мс, окна отдают лёгкий шаг;
        прекратит счёт ближайший tick. Задание
        без копии уступает и задания с копией, и любую копию PATH_QUIET секунд после неё (задание 47); прогрев — ещё и счёту
        страницы «Крафт» (_warm_page)."""
        if job['at'] is None:
            wait = (self.input_coming() or any(j['at'] is not None for j in list(self._path_jobs.values()))
                    or time.monotonic() - self._copy_mono < PATH_QUIET or job.get('warm') and self._craft_counts > 0)
        else:
            wait = (self.input_coming() or (self.copied or {}).get('at') != job['at']
                    or self._path_sigs.get(job['lang'], job['fail'][0]) != job['fail'][0])
        if wait:
            time.sleep(0.05)

    def _path_stop(self, job):
        """tick модуля пути (между путями): уступить общий замок, если его держат (как _find_pause), и сказать
        «прекратить» (True), когда копия или подпись памяти сменились (_path_live) — тогда ответа нет и в память ничего
        не кладётся. Задание без копии сначала уступает интерпретатор, как в слове окна (_path_yield)."""
        if job['at'] is None:
            self._path_yield(job)
        with self.cond:
            if any(self._path_rank(j) < self._path_rank(job) for j in list(self._path_jobs.values())):
                return True             # уступает заданию с копией или «Верстака» (К3(122)); встанет в очередь заново
            return not self._path_live(job)

    @staticmethod
    def _path_rank(job):
        """Очередь потока пути (К3(122)): 0 — задание с копией, 1 — «Верстака» без живой копии (отметка стола), 2 —
        прогрев и прочие без копии."""
        return 0 if job['at'] is not None else (1 if job.get('table') is not None else 2)

    def _path_run(self, job):
        """Счёт пути одного задания: Desk по снимку состояния (как «Поиск» в craft_json) — один на подпись памяти и
        язык, вне App._desks (gctune его не чистит, окна его не трогают); данные «Игры» уже другой подписи — задание
        устарело, счёта нет; craftpath.chance с tick (_path_stop); планка —
        надетое как есть (её дал Desk.path_rung). Готово — время счёта в cp.took и толчок окнам (_bump копии): слово
        приходит целиком; упал — ключ в path_failed (слово без ступени, сказанное — без числа), строка в журнал программы (слот, класс
        ошибки — без текста предмета) и толчок окнам."""
        import craftpath
        if job.get('warm'):
            return self._warm_run(job, craftpath)
        if job.get('seek'):
            return self._seek_run(job, craftpath)
        if job.get('risk'):
            return self._risk_run(job)
        desk = self._count_desk(job)
        if desk is None:
            return
        desk = desk.for_row(job.get('seat'))         # свой счёт строки руки
        if job.get('gauge'):
            desk = desk.as_found(job['gauge'])      # мера окна у найденного предмета — та, с которой задание поставлено
        t0 = time.perf_counter()
        try:
            out = craftpath.chance(desk.core, job['slot'], job['key'], job['item'], job['bar'], tick=lambda: self._path_stop(job),
                                   **({'over': job['over']} if job.get('over') is not None else {}))
        except pobcount.Gone:
            raise
        except Exception as e:              # noqa: BLE001 — упавший счёт: слово без ступени, поток живёт
            with self.cond:
                self._path_failed.add(job['fail'])
                i18n.say('path: not counted (%s, %s)' % (job['slot'], type(e).__name__), flush=True)
                if job['at'] is not None and self._path_live(job):
                    self._bump(copy=True)
                elif self._table_live(job):
                    self._craft_bump()          # К1(121): «Верстак» — слово без ступени
            return
        if out is None:
            if job['at'] is None:
                with self.cond:
                    live = self._path_live(job)
                if live:
                    with self._path_cv:
                        self._path_jobs.setdefault(self._path_key(job), job)    # уступил заданию с копией — снова в очередь
            return                          # прекращён: копия или подпись памяти сменились
        if job['at'] is None:
            # задание без копии ничего не публикует (ответ — в памяти модуля), кроме задания «Верстака» (К1(121))
            with self.cond:
                if self._table_live(job):
                    self._craft_bump()
            return
        with self.cond:
            if self._path_live(job):
                self._path_ms[job['at']] = self._path_ms.get(job['at'], 0) + round((time.perf_counter() - t0) * 1000)
                self._bump(copy=True)

    def _seek_run(self, job, craftpath):
        """Строка «искать» надетого, чьё окно ответило без неё (_seek_want): выбор белой базы места и её шанс — синими сферами, а ниже порога всем
        крафтом (Desk.white_row) — в память, которую окно и прочтёт; толчок окну. Копия сменилась — счёт прекращён. Сбой или ответа всё нет — строка
        в журнал (слот, класс ошибки — без текста предмета), и окно больше не просит."""
        desk = self._count_desk(job)
        if desk is None:
            return
        slot, key, why = job['slot'], job['key'], None
        try:
            with craftpath.quiet(), craftdesk.ticking(lambda: self._warm_tick(job)):
                desk.seek_due.clear()
                desk.white_row(slot, key)
                ask = desk.white_ask(slot, key) if desk.seek_due else None
                for more in ({'over': desk.least() - 2 * craftdesk.EPS}, {}) if ask is not None else ():
                    if craftpath.chance(*ask, tick=lambda: self._path_stop(job), **more) is None:
                        raise PathYield
                    desk.seek_due.clear()
                    desk.white_row(slot, key)
                    if not desk.seek_due:
                        break
                craftpath.trim(desk)
                why = 'no answer' if desk.seek_due else None
        except PathYield:
            return
        except pobcount.Gone:
            raise
        except Exception as e:                          # noqa: BLE001 — сбой места: окно остаётся без строки, поток живёт
            why = type(e).__name__
        with self.cond:
            if why:
                self._path_failed.add(job['fail'])
                i18n.say('path: not counted (%s, %s)' % (slot, why), flush=True)
            if self._path_live(job):
                self._bump(copy=True)

    def _table_live(self, job):
        """К1(121): задание «Верстака» без живой копии ещё о предмете на столе (тот же предмет) и о нынешней подписи
        памяти. Под замком."""
        return job.get('table') is not None and self.desk is job['table'] and self._path_live(job)

    def _count_desk(self, job):
        """Desk счёта пути (задания пути и прогрев): один на подпись памяти и язык, по последним данным «Игры», вне
        App._desks (gctune его не чистит, окна его не трогают); слово окна в счёте уступает интерпретатор новой копии
        (pause). Задание не живо или данные «Игры» уже другой подписи — None (задание устарело)."""
        with self.cond:
            if not self._path_live(job):
                return None
            args, kw = self._desk_args.get(job['lang']), self._desk_kw.get(job['lang'], {})
        if not args:
            return None
        got = self._path_desk
        if got is None or got[:2] != (job['fail'][0], job['lang']):
            desk = craftdesk.Desk(*args, lang=job['lang'], **dict(kw, grow={}))
            fits = desk.memo_sig() == job['fail'][0]
            with self.cond:
                self._retire((got and got[2]) if fits else desk)
            if not fits:
                return None
            desk.path_failed = self._path_failed
            self._path_desk = got = (job['fail'][0], job['lang'], desk)
        got[2].pause = lambda: self._path_yield(job)
        return got[2]

    def stream_version(self, craft):
        """Версия, по которой поток событий шлёт данные: «Игре» — версия состояния, «Крафту» — она и толчок «Крафту»
        (задание 47: craft_version)."""
        return (self.version, self.craft_version) if craft else self.version

    def _craft_bump(self):
        """Задание 47: толчок только «Крафту» (строка «под крафт» готова): окна «Игры» не пересчитываются."""
        with self.cond:
            self.craft_version += 1
            self.cond.notify_all()

    def _warm_want(self, lang):
        """Задание 47: прогрев строк «под крафт» — новой подписью памяти состояния (Desk.memo_sig; не страницей
        «Крафт»): одно задание потоку пути без копии — по слотам, после заданий с копией, уступая им; прежние подписи
        этого языка уходят. Счёт урона ещё открывает героя — уходят тоже: прогрев начнётся, когда он ответит, и с начала (прежний мог
        прерваться на полпути, а подпись — остаться той же). Под замком."""
        if not self.warm or not (self.catalog or {}).get('craft'):
            return
        sig = None if self._counting else self._path_sig(lang)
        if not self._counting and (sig is None or (sig, lang) in self._warm):
            return
        for k, old in self._warm.items():
            if k[1] == lang:            # не досчитанные слоты — как были до того
                self._warm_was[lang] = ({x for x, line in old.items() if line is not None}
                                        | {x for x in self._warm_was.get(lang, ()) if x not in old})
        self._warm = {k: x for k, x in self._warm.items() if k[1] != lang}
        if self._counting:
            return
        self._warm[(sig, lang)] = {}
        was = self._desks.get(lang)
        if was and was[0] != self.state_version:
            self._retire(was[1])            # Desk окон прошлого состояния
        job = {'warm': True, 'slot': None, 'key': None, 'item': None, 'bar': None, 'fail': (sig, None, None, None),
               'state': self.state_version, 'lang': lang, 'at': None}
        k = (sig, lang, None, None, None, None)
        with self._path_cv:
            # и когда задание этой подписи ещё идёт (_path_running): подпись ушла и вернулась, память строк заведена заново, а
            # оно часть слотов уже прошло или уходит. Лишнее задание по готовым слотам выходит сразу
            self._path_jobs.setdefault(k, job)
            if self._path_thread is None:
                self._path_thread = threading.Thread(target=self._path_loop, name='path', daemon=True)
                self._path_thread.start()
            self._path_cv.notify()

    def _warm_run(self, job, craftpath):
        """Задание 47: прогрев строк «под крафт» — на Desk счёта (_count_desk), в _warm. Сначала — первая белая база каждого места: с нею
        окно под нажатием сравнивает находку, пока выбор не посчитан (_warm_first). Потом — слова окна о белых базах слотов (большинству строк
        счёт пути не нужен): у кого база одна — одним толчком «Крафту», список встаёт сразу; у кого её выбирают из нескольких (Desk.white_word:
        до полминуты на слот) — толчок после каждого. Потом — пути, чьего ответа у модуля нет, толчок после каждого. За словами и за путями —
        белые базы, с какими окно сравнивает синие и жёлтые находки (_warm_white). После каждого прохода — уборка за собой (_warm_tidy). Уступил
        заданию с копией — задание снова в очередь, посчитанные слоты снова не считаются; подпись сменилась — прекращено (прогрев
        новой подписи ставит view)."""
        desk = self._count_desk(job)
        if desk is None:
            return

        def clear():
            """За местом уходит и его память: следующее спрашивает о других предметах. Заново считать почти не приходится (замер 1.1.2027: сравнений
            больше на 2–6%), а копилась бы она до конца прогрева — программа заняла бы на 220 МБ больше."""
            craftpath.release(desk, lambda: self._warm_tick(job))
            self._warm_drop(job, craftpath)
        news = False                                    # странице есть что показать
        try:
            with craftpath.quiet():
                self._warm_first(job, desk, craftpath)
                clear()
        except PathYield:
            return self._warm_again(job, news)
        # порядок баз места уже в памяти (_warm_first); его счёт упал — место идёт с прочими
        many = lambda slot: len((desk._white_lists.get((slot, desk.keys.get(slot), desk.gone)) or ((),))[0]) > 1        # noqa: E731
        slots = [(s.get('id'), many(s.get('id'))) for s in desk.at.get('slots') or ()]
        for paths in (False, True):
            for slot, many in sorted(slots, key=lambda x: x[1]):
                try:
                    with craftpath.quiet():             # сборка мусора ответам окна не мешает, как у счёта пути
                        if many and news:
                            self._craft_bump()
                            news = False
                        news = self._warm_slot(job, desk, slot, paths, craftpath) or news
                        if (paths or many) and news:    # число готово — странице сразу, до уборки памяти
                            self._craft_bump()
                            news = False
                        clear()
                except PathYield:
                    return self._warm_again(job, news)
            if news:
                self._craft_bump()
                news = False
            try:
                with craftpath.quiet():
                    self._warm_white(job, desk, paths, craftpath)
                    if not paths:
                        self._warm_risk(job, desk)
                    clear()
            except PathYield:
                return self._warm_again(job, news)
            if not self._warm_tidy(job, craftpath):
                return self._warm_again(job, news)

    def _warm_first(self, job, desk, craftpath):
        """Шанс первой белой базы (Desk.white_bases) каждого места, где что-то надето, — в память дешёвого пути; прежде — всё, что и до первого слова
        (_warm_slot): страница досчитала своё, памяти прошлых состояний ушли. Сбой места ответов не меняет: окно посчитает само."""
        self._warm_page(job, desk)
        self._warm_drop(job, craftpath)

        def white(slot, key):
            bases = desk.white_bases(slot, key)
            if bases:
                desk.white_odds(slot, key, bases[0][1])
        # сначала — вставки в гнёзда и зачарование надетого (invest._INSERTS): о своих вещах F2 спрашивают первыми, и окно их не ждёт
        own = lambda key, item: (desk.best_insert(key), desk.anoint_step(key, item), desk.catalyst_for(key, item))       # noqa: E731
        for ask in (lambda _slot, key: own(key, desk.worn[key]['item']), white):
            for slot, key in list(desk.keys.items()):
                if not (desk.worn.get(key) or {}).get('item'):
                    continue
                self._warm_tick(job)
                try:
                    with craftdesk.ticking(lambda: self._warm_tick(job)):
                        ask(slot, key)
                except (PathYield, pobcount.Gone):
                    raise
                except Exception as e:                      # noqa: BLE001 — сбой места: прогрев идёт дальше
                    i18n.say('path: not counted (%s, %s)' % (slot, type(e).__name__), flush=True)

    def _warm_risk(self, job, desk):
        """Блок «Рискнуть» каждой надетой вещи (Desk.risk_of) — в память riskorb: «Верстак» показывает его готовым. Слова окна о белых базах уже есть:
        по ним видно, кончен ли крафт вещи."""
        import riskorb
        for key in list(desk.keys.values()):
            item = (desk.worn.get(key) or {}).get('item')
            if item:
                self._warm_tick(job)
                with craftdesk.ticking(lambda: self._warm_tick(job)):
                    if desk.risk_of(key, item) == 'wait':
                        riskorb.count(desk, key, item)

    def _risk_want(self, lang, slot, key, item):
        """Блок «Рискнуть» вещи на «Верстаке» ещё не посчитан: задание потоку пути, впереди прогрева. Под замком."""
        sig = self._path_sig(lang)
        job = {'risk': True, 'slot': slot, 'key': key, 'item': item, 'bar': None, 'fail': (sig, 'risk', key, craftdesk.craftcore.sig(item)),
               'state': self.state_version, 'lang': lang, 'at': None, 'table': self.desk}
        with self._path_cv:
            self._path_jobs.setdefault(self._path_key(job) + ('risk',), job)
            if self._path_thread is None:
                self._path_thread = threading.Thread(target=self._path_loop, name='path', daemon=True)
                self._path_thread.start()
            self._path_cv.notify()

    def _risk_run(self, job):
        """Счёт этого блока (riskorb.count) и толчок «Крафту». Уступил заданию с копией — снова в очередь."""
        import riskorb
        desk = self._count_desk(job)
        if desk is None:
            return
        try:
            with craftdesk.ticking(lambda: self._warm_tick(job)):
                riskorb.count(desk, job['key'], job['item'])
        except PathYield:
            with self.cond:
                live = self._table_live(job)
            if live:
                with self._path_cv:
                    self._path_jobs.setdefault(self._path_key(job) + ('risk',), job)
            return
        with self.cond:
            if self._table_live(job):
                self._craft_bump()

    def _warm_white(self, job, desk, paths, craftpath):
        """Шанс белой базы каждого места, где что-то надето: с ним окно сравнивает синюю и жёлтую находку. Сначала — синими сферами
        (Desk.white_word), с paths — всем крафтом: больше ли он того, рядом с чем находке хватает и наименьшего шанса, и число — только у
        таких (Desk.white_path). Счёт места стоит до десятка секунд; посчитан здесь — ответ окна его не ждёт. Сбой места ответов не меняет:
        окно посчитает само."""
        over = desk.enough(craftdesk.DEAR_FLOOR)
        for slot, key in list(desk.keys.items()):
            if not (desk.worn.get(key) or {}).get('item'):
                continue
            self._warm_tick(job)
            try:
                with craftdesk.ticking(lambda: self._warm_tick(job)):
                    ask = desk.white_ask(slot, key) if paths else desk.white_word(slot, key) and None
                for more in ({'over': over}, {}) if ask is not None else ():
                    if craftpath.known(*ask) is not None or craftpath.low(*ask, over):
                        break
                    if more and craftpath.early(*ask, over) is not None:
                        continue                        # больше порога — уже ясно: осталось число
                    if craftpath.chance(*ask, tick=lambda: self._path_stop(job), **more) is None:
                        raise PathYield
            except (PathYield, pobcount.Gone):
                raise
            except Exception as e:                      # noqa: BLE001 — сбой места: прогрев идёт дальше
                i18n.say('path: not counted (%s, %s)' % (slot, type(e).__name__), flush=True)

    def _warm_tidy(self, job, craftpath):
        """Пока шли слова и пути, сборка мусора стояла (craftpath.quiet). Её долг прогрев отдаёт сам, в тихий миг: строки у
        страницы, WARM_CALM секунд никто ничего не просил, ответ окна не считается (уборка — под замком). Иначе его платил
        бы приём следующего уровня героя (замер: 0,3–0,75 с под замком вместо 0,2). -> False — поток нужен копии или подпись
        сменилась."""
        with self.cond:
            if not craftpath.debt():
                return True
        calm = time.monotonic()
        while not self._path_stop(job):
            with self.cond:
                now = time.monotonic()
                if self.input_coming() or self._craft_counts or now - self._copy_mono < PATH_QUIET:
                    calm = now
                elif now - calm >= WARM_CALM:
                    craftpath.tidy()
                    return True
            time.sleep(0.02)
        return False

    def _warm_slot(self, job, desk, slot, paths, craftpath):
        """Строка «под крафт» одного слота — в _warm: слово окна о его белой базе (Desk.craft_line), а с paths — и счёт пути,
        когда ответа модуля нет (craftpath.chance с tick). Сбой — строки нет, строка в журнал (слот, класс ошибки — без текста
        предмета). Поток нужен копии или подпись сменилась — PathYield. -> меняется ли что-то у страницы: строка есть или
        стоял знак счёта."""
        sig, lang = job['fail'][0], job['lang']
        self._warm_page(job, desk)
        self._warm_drop(job, craftpath)
        with self.cond:
            done = self._warm.get((sig, lang))
            if done is None or not self._path_live(job):
                raise PathYield
            if slot in done:
                return False
            stood = slot in self._warm_was.get(lang, ())
        try:
            line = self._warm_line(job, desk, slot)
            if line is not None and line.get('pending'):
                if not paths:
                    return False                        # путь — после слов всех слотов
                key, white, _base = desk.craft_gate(slot)
                worn = (desk.worn.get(key) or {}).get('item')
                d = desk.for_white(slot, key, white)
                # меньше порога (Desk.least) строки не бывает: сначала — достанет ли до него шанс, число — тому, у кого его покажут
                for more in ([{'over': d.least() - 2 * craftdesk.EPS}] if d.counted else []) + [{}]:
                    if craftpath.chance(d.core, slot, key, white, worn, tick=lambda: self._path_stop(job), **more) is None:
                        raise PathYield
                    line = self._warm_line(job, desk, slot)
                    if not (line or {}).get('pending'):
                        break
        except (PathYield, pobcount.Gone):
            raise
        except Exception as e:                          # noqa: BLE001 — сбой слота: строки нет, прогрев идёт дальше
            line = None
            i18n.say('path: not counted (%s, %s)' % (slot, type(e).__name__), flush=True)
        with self.cond:
            done = self._warm.get((sig, lang))
            if done is None or not self._path_live(job):
                raise PathYield
            done[slot] = None if (line or {}).get('pending') else line
            return done[slot] is not None or desk.craft_pending(slot, stood) is not None

    def _warm_page(self, job, desk):
        """Страница «Крафт» считает «Нужды» и «Слоты» (craft_json) — прогрев ждёт: интерпретатор у потоков один, а её
        «Поиск» того же состояния он берёт себе готовым (Desk.take_search)."""
        while self._craft_counts and not self._path_stop(job):
            time.sleep(0.02)
        with self.cond:
            _state, page, ready = self._desks.get(job['lang']) or (None, None, False)
        if ready and page.memo_sig() == job['fail'][0]:
            desk.take_search(page)

    def _warm_tick(self, job):
        """Прогрев уступает окнам (_path_yield), а заданию с копией отдаёт поток сразу — PathYield."""
        if self._path_stop(job):
            raise PathYield

    def _warm_drop(self, job, craftpath):
        """Памяти Desk прошлых состояний — окон (_warm_want) и счёта (_count_desk) — уходят до новых слов, частями
        (craftpath.release): памяти двух состояний вместе не живут, а уборке (_warm_tidy) разбирать их не приходится. Часть — под
        замком, как всё с Desk окон; между частями замок свободен — тому, кто его ждёт. Прервали — остальное в другой раз."""
        self._drop(craftpath, lambda: self._warm_tick(job))

    def _drop(self, craftpath, go_on):
        """Отпустить Desk прошлых состояний (_spent): памяти, а у кого уже есть смена — и его самого; go_on — между частями: прервать — PathYield."""
        with self.cond:
            while self._spent:
                desk = self._spent[-1]
                last = any(got[1] is desk for got in self._desks.values())      # окна нового состояния ещё не спрашивали: он у них последний
                (craftpath.release if last else craftpath.undo)(desk, self._between(go_on))
                self._spent = [d for d in self._spent if d is not desk]

    def _warm_line(self, job, desk, slot):
        """Строка «под крафт» слота (Desk.craft_line) в потоке пути: слово окна считается до полутора секунд, и перед каждым
        его сравнением прогрев уступает (_warm_tick)."""
        self._warm_tick(job)
        with craftdesk.ticking(lambda: self._warm_tick(job)):
            return desk.craft_line(slot)

    def _warm_again(self, job, news):
        """Прогрев прерван: пока его подпись нынешняя, посчитанное — странице (news), а задание — снова в очередь."""
        sig, lang = job['fail'][0], job['lang']
        with self.cond:
            live = self._path_live(job) and (sig, lang) in self._warm
        if live:
            if news:
                self._craft_bump()
            with self._path_cv:
                self._path_jobs.setdefault((sig, lang, None, None, None, None), job)

    def _craft_lines(self, desk, slots, lang):
        """Задание 47: строка «под крафт» в записи «Поиска» слота — поле craft, свежей копией строки (строки Desk не
        меняются): посчитанная прогревом (_warm этой подписи и языка: строка или None — строки нет), иначе — знак счёта
        ({base, icon, pending}), когда видно, что она будет, или она стояла до смены состояния (Desk.craft_pending). Строка
        руки, куда ничего не встанет (none), — без неё. Под замком: только память."""
        done, was = self._warm.get((desk.memo_sig(), lang)) or {}, self._warm_was.get(lang, ())
        out = {}
        for group, rows in (slots or {}).items():
            new = []
            for r in rows or ():
                slot, f = r.get('slot'), r.get('find')
                c = None
                if f is not None and slot and not r.get('none'):
                    c = done[slot] if slot in done else desk.craft_pending(slot, slot in was)
                new.append(dict(r, find=dict(f, craft=c)) if c is not None else r)
            out[group] = new
        return out

    def _desk_row(self, v, cand, lang, desk=None):
        """Строка окна для предмета на столе (задание 31, «Верстак» найденного предмета): та, что выбрало окно (выбор игрока
        или cp.pick), с ответом окна (row.answer). Окно открыто — его же строки; ушло (минута копии), а предмет на столе —
        тот же расчёт той же функцией (_copy_rows) над строками «Верстака» (cand). -> (строка, ответ окна cp.answer);
        (None, None) — строк нет или не посчитано."""
        cp = v.get('copy') if self.copied is not None and self.copied is self.desk else None
        if cp is None or not cp.get('rows'):
            ctx = self._copy_ctx.get(lang)
            if ctx is None or not cand.get('rows'):
                return None, None
            cp = cand
            try:
                after = {}
                self._copy_rows(cp, self.desk, lang, ctx, after, desk=desk)
                self._damage_told(cp, lang, after)
            except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
                i18n.say(tr('Крафт не посчитан: %s') % e, flush=True)
                return None, None
        return next((r for r in cp.get('rows') or () if r.get('row') == cp.get('pick')), None), cp.get('answer')

    @staticmethod
    def _found_of(row_answer, said):
        """Ответ найденного предмета для «Верстака» (задание 31, поправка ведущей к договору данных): слово, шанс, причина
        и «решает» — ответа ОКНА (said — cp.answer: у предмета на два слота причина своя, «лучше обоих надетых», «…ни одного
        из надетых…»), шаги и прочее — строки, что выбрало окно (row_answer). Ответа окна о найденном нет — строка как есть."""
        if row_answer is None or not said or said.get('mode') != 'found':
            return row_answer
        out = {k: x for k, x in dict(row_answer, kind=said.get('kind'), why=said.get('why'), by=said.get('by')).items() if k != 'how'}
        for k in ('odds', 'oddsText', 'sure', 'how'):
            if k in said:
                out[k] = said[k]
        return out

    def craft_json(self, lang, early=None):
        """Данные режима «Крафт» строкой JSON на языке lang; пока состояние то же (версия, предмет на столе) — тот же ответ.
        «Нужды» и «Слоты» считаются раз на состояние без копий — вне общего замка (окно сравнения его не ждёт), своим
        Desk по снимку состояния; посчитанный, он становится Desk состояния. Копия пересчитывает только «На столе». Счёту урона
        его вопросы — фоновые (окно спрашивает первым); пропал счёт — заново. early — кому отдать предмет на столе раньше остального (_craft_early)."""
        with pobcount.quiet():
            for _ in range(pobcount.TRIES):
                try:
                    return self._craft_json(lang, early)
                except pobcount.Old:
                    continue                    # герой сменился, пока считали
                except pobcount.Gone:
                    self._count_gone()
            return self._craft_json(lang)

    def _craft_json(self, lang, early=None):
        snap, limit, left = None, time.monotonic() + pobcount.WAIT, 3
        while left:
            left -= 1
            with self.cond:
                self._input_gate()          # К1(36): ввод ждёт замок — счёт не начинать
                sign = (self.version, self.craft_version, lang, (self.desk or {}).get('at'))
                if self._craft[0] == sign:
                    return self._craft[1]
                got = self._desks.get(lang)
                if (got and got[0] == self.state_version and got[2]) or not (self.catalog or {}).get('craft'):
                    self._craft = (sign, self._craft_text(lang, snap[1] if snap and snap[0] == self.version else None))
                    return self._craft[1]
                v = self.view(lang, bosses=False)
                if self._counting and time.monotonic() < limit:
                    # счёт урона открывает героя: без него «Крафт» пришлось бы считать дважды
                    self.cond.wait_for(lambda was=self.version: self.version != was, 1.0)
                    left += 1
                    continue
                args, state, snap = self._desk_args.get(lang), self.state_version, (self.version, v)
                if not args:
                    self._craft = (sign, self._craft_text(lang, v))
                    return self._craft[1]
                kw = dict(self._desk_kw.get(lang, {}), grow={})
                self._craft_counts += 1             # прогрев ждёт этот счёт и берёт его «Поиск» (_warm_page)
            desk = None
            try:
                desk = craftdesk.Desk(*args, lang=lang, **kw)
                desk.pause = self._find_pause           # «Поиск» уступает тому, кто держит замок (окну сравнения)
                desk.path_failed = self._path_failed    # задание 34, шаг 2
                desk.brisk = True                       # белые базы мест выбирает прогрев (Desk.white_word): страница их не ждёт
                self._table_first(lang, v, desk)        # К3(122): «Верстак» — до счёта «Нужд» и «Слотов» страницы
                text = self._craft_early(lang, desk, snap) if early is not None else None
                if text is not None:
                    early(text)
                try:
                    desk.needs()
                    desk.slots([r for r in itemcopy.slot_rows(v) if r['slot'] not in flaskplaces.IDS])
                except pobcount.Gone:
                    raise
                except Exception as e:      # переменилось состояние, пока считали, — посчитается снова под замком
                    i18n.say(tr('Крафт не посчитан: %s') % e, flush=True)
                    continue
                with self.cond:
                    if self.state_version == state:
                        was, self._desks[lang], desk = self._desks.get(lang), (state, desk, True), None
                        self._grow_mem = ((state, lang), kw['grow'])
                        self._retire(was and was[1])
            finally:
                with self.cond:
                    self._craft_counts -= 1
                    self._retire(desk)              # не досчитан, или его состояние уже прошло
        with self.cond:
            self._input_gate()
            sign = (self.version, self.craft_version, lang, (self.desk or {}).get('at'))
            if self._craft[0] != sign:
                self._craft = (sign, self._craft_text(lang))
            return self._craft[1]

    def _craft_early(self, lang, desk, snap):
        """Предмет на столе — странице «Крафт» сразу, раньше «Нужд» и «Поиска» нового состояния: те считают все места героя, после каждой перемены
        надетого — секунд десять, а смотрит игрок на предмет. Голова данных — прошлого счёта (как у лёгкого шага, craft_light), «Верстак» и свойства —
        этого состояния, тем же Desk: второй раз он их берёт из своей памяти. None — рано: прошлого счёта на этом языке нет, стол пуст, слово о предмете
        ещё считает поток пути, данные уже другие (snap — их версия и сами данные: пришла новая копия). Берёт замок сам. -> строка JSON."""
        with self.cond:
            self._input_gate()
            prev, out, (version, v) = self._last_craft.get(lang), {'table': None}, snap
            if prev is None or self.desk is None or self.version != version:
                return None
            try:
                self._craft_table(lang, v, desk, out, risk=False)
            except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError):
                return None                     # полный счёт скажет, что не вышло
            if not out['table'] or out['table'].get('pending'):
                return None
            return self._join(prev[0], [(k, i18n.render(x, lang, self.names(lang), plain=True))
                                        for k, x in (('statFill', v.get('statFill') or {}), ('table', out['table']), ('mods', self.mods_card(lang, hero=desk)))])

    def _table_first(self, lang, v, desk):
        """К3(122): предмет на «Верстаке» без живой копии — его задание пути ставится сразу по новому состоянию, до
        тяжёлого счёта «Нужд» и «Слотов» страницы: слово окна о нём — Desk craft_json (тот, что станет Desk состояния: другого
        Desk не строится), той же функцией, что у «Верстака» (_desk_row); задания из path_due — с отметкой стола, в очереди
        перед прогревом. Ответ в памяти — заданий нет. Берёт замок сам."""
        with self.cond:
            if (self.desk is None or self.copied is self.desk or not (self.catalog or {}).get('craft')
                    or not self._desk_args.get(lang)):
                return
            try:
                rules = self.hand_rules()
                cand = itemcopy.compare(self._craft_plan(rules), v, self.desk, self.hand_fit(v, self.desk, rules)) or {}
                self._desk_row(v, cand, lang, desk)
            except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError):
                return                      # «Верстак» посчитает craft_view, как прежде
            due = self._path_due_of(desk, self.desk)
            if due:
                self._path_want(lang, due, table=self.desk)

    def _find_pause(self):
        """Пауза счёта «Поиска» (задание 22, п. Б; Desk.pause): счёт идёт вне замка, но интерпретатор у потоков один —
        пока замок держит другой поток (окно сравнения, состояние «Игры», чтение лога), «Поиск» ждёт его. Под своим
        же замком (повторно входимым) не ждёт."""
        with self.cond:
            pass

    def _craft_text(self, lang, v=None):
        data = i18n.render(self.craft_view(lang, v), lang, self.names(lang), plain=True)
        # задание 36: «Верстак» — в конце строки; голова — всё остальное — запоминается: из неё лёгкий шаг «Верстака».
        # Возможные свойства (mods) — о том же предмете: тоже в конце, лёгкий шаг ставит их нового предмета
        # Числа свойств (statFill) — и предмета на столе: шаг, что показывает новый предмет раньше остального (_craft_early), несёт свои
        head = json.dumps({k: x for k, x in data.items() if k not in ('table', 'mods', 'statFill')}, ensure_ascii=False)[:-1]
        self._last_craft[lang] = (head, {}, data.get('statFill'))
        return self._join(head, [('statFill', data.get('statFill')), ('table', data.get('table')), ('mods', data.get('mods'))])

    def mods_card(self, lang, icons=None, hero=None):
        """Карточка «Возможные свойства» предмета на столе (modsref.block) на языке lang: раз на предмет, каталог и язык —
        тот же ответ полному проходу «Крафта» и его лёгкому шагу (лёгкий шаг новой копии считает её первым — полный проход
        берёт готовую). icons — имена картинок, что лежат в папке (по умолчанию — набор «Крафта» последнего состояния, а
        нет его — папка). Сбой расчёта — карточка без данных («nodata»), а «Верстак» и остальная страница — как были.
        hero — Desk состояния: на сторону «Гнёзда» слой героя (modsref.socket_hero: что ему уже падает и где начнёт)
        кладётся на каждый ответ поверх памяти — поднялся уровень, сменилась зона, герой зашёл в зону ядер — сторона это
        показывает без новой копии (задание 7, правило 7); None — без слоя."""
        item = self.desk
        sign = (id(self.catalog), id(item), (item or {}).get('at'))
        got = self._mods_mem.get(lang)
        if got is not None and got[0] == sign:
            return self._mods_hero(got[1], hero)
        if icons is None:
            icons = (self._desk_kw.get(lang) or {}).get('icons')
        try:
            data = modsref.block(self.catalog, item, lang, icons if icons is not None else set(self.icon_names()))
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            i18n.say(tr('Возможные свойства не посчитаны: %s') % e, flush=True)
            data = {'dead': 'nodata', 'at': (item or {}).get('at')}
        self._mods_mem[lang] = (sign, data)
        return self._mods_hero(data, hero)

    @staticmethod
    def _mods_hero(data, hero):
        """Карточка с героем: сторона «Гнёзда» — слоем героя (modsref.socket_hero; карточка в памяти не меняется). Сбой слоя
        — сторона без героя («не падает», без «где»)."""
        if not data.get('sockets'):
            return data
        try:
            side = modsref.socket_hero(data['sockets'], hero)
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            i18n.say(tr('Возможные свойства не посчитаны: %s') % e, flush=True)
            side = modsref.socket_hero(data['sockets'], None)
        return dict(data, sockets=side)

    def view(self, lang=i18n.SOURCE, bosses=True):
        """Состояние страницы забега. Счёт урона пропал на полпути (упал его процесс) — собрать заново, уже без него."""
        for _ in range(pobcount.TRIES):
            try:
                return self._view(lang, bosses)
            except pobcount.Gone:
                self._count_gone()
        return self._view(lang, bosses)

    def _count_gone(self):
        """Счёт урона пропал посреди ответа (Gone): всё, что им меряет, больше не нужно — новое состояние. Фоном он открывает героя
        снова, а не вышло — ответы без него."""
        self.counter.lost()
        self._bump()

    def _view(self, lang, bosses):
        """Состояние — и тогда, когда ответ о скопированном предмете сорвался, в каком бы месте счёта это ни случилось: собрано без
        предмета, а о нём сказано, что он не посчитан (_copy_lost). Остальная «Игра» и окна поверх игры остаются с ответом."""
        try:
            return self._game_view(lang, bosses)
        except pobcount.Gone:
            raise                   # счёт урона упал: view соберёт заново, уже без него
        except Exception as e:      # noqa: BLE001 — сбой любого вида; есть он и без предмета — предмет ни при чём, и сбой уходит дальше
            if self.copied is None:
                raise
            v = self._game_view(lang, bosses, bare=True)
            v['copy'] = self._copy_lost(faults.why(e, self._fault_of('copied item', self.copied)))
            if self.f2 is not None and self.copied_raw:
                self._f2_note(v['copy'], lang)
            return v

    def _fault_of(self, what, thing):
        """Каким словом назвать в журнале сбой ответа об этой копии (faults.why): причина идёт туда раз на копию, а не на каждую строку
        лога игры, — дальше None."""
        old, self._faulted[what] = self._faulted.get(what), thing
        return None if old is thing else what + ': not counted'

    def _game_view(self, lang, bosses, bare=False):
        # bosses — со строками опасности боссов (_boss_view); «Крафту» и «Надеть» нужно состояние без них; bare — без ответа о
        # скопированном предмете: он сорвался (_view)
        # Фильтр проверяется для зоны, уровень которой называет сама сборка состояния: шаг знает только она.
        check = {}

        def ground(level):
            check['ground'] = self.filter_check(level)
            return check['ground']
        # Статы запомненных вещей — до сборки состояния: по ним сами отмечаются цели по стату.
        self.run.gear = herostats.gear(self.catalog, self.run.worn)
        given, found = self._given()
        rules = self.hand_rules()
        v = core.derive(self.plan, self.run, time.time(), ground, self.selected_filter, self.own_level,
                        zone_names=self.point_names(), zone_levels=self.zone_levels, xp_exp=self.xp_exp,
                        zone_rule=self.zone_rule, tiers=self.tiers,
                        atlas_league=self.atlas_league(),
                        given=given, hand_rules=rules, spirit_price=self._spirit_price(found))
        if v.get('tree') is not None and (found.get('rows') or v['tree'].get('items') or v['tree'].get('target')):
            slots = {s['id']: s.get('name') or s['id'] for s in self.plan.get('slots') or []}
            v['tree']['anoint'] = anoint.view(found.get('rows') or [], v['tree'], found.get('spare') or {}, self.catalog,
                                              self.tree_geo('tree'), lang, slots, anoint.amulet_slots(self.catalog, self.plan))
        # Чей атлас продолжает герой: слово игрока (from: id героя, '' — новый, None — слова нет), как это узнано
        # (how: 'word' — слово, 'log' — по логу: клики героя сходятся только поверх одного атласа), герои того же
        # атласа (with) и из чего выбирать (offers). Вопрос (ask) — когда герой на картах, слова о его атласе нет (ни
        # своего, ни героя, который продолжил его атлас), лог этого не решил, а в логе есть атласы других героев.
        a = v['atlas']
        st = self._atlas_state()
        a['from'], a['how'], a['with'] = st['from'], st['how'], st['with']
        a['offers'] = st['offers'] if a['open'] or a['from'] is not None else []
        a['ask'] = bool(a['open'] and not st['told'] and st['how'] != 'log' and a['offers'])
        # Заход, который станет сменой шага, если игрок останется: к этому времени страницу обновим сами.
        # То же после кнопки «сменить шаг» во время захода: по истечении порога время шага уточняется.
        self._pending_at = v.get('recheckAt') or (v['pending']['at'] if v['pending'] else None)
        # герой в шапке — словами клиента и только по логу
        v['hero']['cls'], v['hero']['asc'] = self.hero_words(v['hero'])
        # error — проход цикла чтения падает: страница говорит это вместо «лог читается»
        # found — игра найдена (иначе страница просит её запустить); pick — у окна программы есть выбор папки игры;
        # problem — указанная игроком папка не та
        v['log'] = {'ok': self.log_ok, 'lastTs': self.last_log_ts, 'path': str(self.log_path or ''),
                    'error': self.loop_error, 'found': bool(self.log_path), 'pick': bool(self.picker),
                    'problem': self.game_problem}
        # Версии. program — программа: «версия игры, под которую она сделана» и номер сборки («0.5.5.4»); made — та
        # версия игры тремя числами; game — какая игра у игрока (её называет лог игры при каждом запуске; None — лог
        # её ещё не назвал); newer — игра новее программы: страница говорит «нужна новая версия программы».
        made = (self.base_catalog or {}).get('version')
        v['version'] = {'program': appversion.program(made), 'made': appversion.stem(made), 'game': self.game_tag,
                        'newer': appversion.newer(self.game_tag, made)}
        # обновление программы: есть ли новая версия (тогда у красной строки «нужна новая версия программы» — кнопка
        # «Обновить») и счёт перемен (шапка спрашивает /api/update заново); None — программа о новых версиях не
        # спрашивает (сервер из исходников)
        v['update'] = self.updater.brief() if self.updater else None
        v['planError'] = self.plan_error
        v['kept'] = self.kept_rows()
        v['planProblems'] = [] if self.book.unsure else self.plan_problems
        v['wayProblems'] = self.know_problems     # база знаний о путевых камнях разошлась с данными игры
        v['runs'] = self.run_list()
        # планы для шапки: какие есть, по какому идёт герой, спросить ли нового героя о плане
        v['plans'] = self.plans_view(v['runs'])
        # название плана — слова автора: на странице на другом языке оно остаётся как записано
        v['planTitle'] = i18n.Raw(v.get('planTitle') or '')
        # Картинки баз снаряжения и уникальных предметов (art-…, uniq-…, их сотни) страница по имени не ищет: программа
        # сама кладёт имя в вещь слота, когда файл есть. Картинки умений и камней поддержки (skill-…, sup-…: все камни
        # игры, тоже сотни) страница берёт по названию из плана и списка не спрашивает. В список идут остальные —
        # рисунки предметов плана и силуэты типов.
        icons = self.icon_names()
        have = set(icons)
        v['icons'] = [n for n in icons if not n.startswith(('art-', 'uniq-', 'skill-', 'sup-', 'boss-'))]
        # картинки боссов (boss-<слаг>): у каких боссов файл есть, говорят сами строки блока боссов (pics); у каких есть
        # и картинка 512 для кадра в развёрнутых ударах — их бои (shots), как пара и тройка стоят в кадре — тоже (stand)
        self._boss_pics = boss_pictures(have)
        self._boss_shots = boss_shots(have)
        self._shot_boxes = self._boxes_now()
        # петли ударов боссов: какие связки в наборе (их бои получают clips)
        self._clips_now()
        # умение от надетого предмета, которого нет в плане, — тоже своей группой, если оно постоянное (метка игры)
        gems = gamedata.fact_index(self.catalog)['gems'] if self.catalog else {}
        for x in v.get('itemSkills') or ():
            x['persistent'] = bool((gems.get(x.get('skill')) or {}).get('persistent'))
        # Скопированная в игре вещь против своего слота; после «надеть» — что надето (wore: окно коротко говорит «НАДЕТО»).
        # У строки — правило рук и закрытых мест (hand_fit): встанет ли предмет сюда при том, что надето в другой руке, и не
        # закрыл ли это место уникальный предмет.
        took = time.perf_counter()        # задание 36: cp.took — сколько миллисекунд считался ответ (для проб)
        res = (self.copied or {}).get('res')
        if bare:
            v['copy'] = res = None
        elif res:
            # ресурс: места для него — ниже, когда посчитаны боссы и урон героя (_res_view)
            v['copy'] = {'res': True, 'at': res['at'], 'until': self.copy_until, 'name': self._res_name(res, lang), 'rows': []}
        elif self.copied and jewels.is_jewel(self.copied) and self._jewel_slot():
            # самоцвет: места — взятые героем гнёзда (кусок 2 «Самоцветы»); гнёзд нет — одна строка «позже»
            v['copy'] = self._jewel_copy(self.copied)
        elif self.copied and flaskplaces.is_charm(self.copied) and self._charm_slot():
            # оберег: места — ячейки героя (задание 2); ячеек нет — одна строка «позже»
            v['copy'] = self._charm_copy(self.copied)
        elif self.copied and coins.is_coin(self.copied) and self._coin_slot():
            # монета Просперо: места — две ячейки узла «Клинок Просперо»; узла у героя нет — одна строка «позже»
            v['copy'] = self._coin_copy(self.copied, lang)
        else:
            v['copy'] = (itemcopy.compare(places.widened(self.plan, rules), v, self.copied, self.hand_fit(v, self.copied, rules))
                         if self.copied else None)
        if v['copy'] is not None and not res:
            # паспорт вещи: всё, что на ней есть, суммой по статам героя (аффиксы, гибриды, руны, свойства)
            v['copy']['stats'] = itemstats.view(self.catalog, self.copied, lang)
            # рисунок вещи (у уникального — свой, иначе базы) — в шапку её карточки; как и у надетой, только если файл
            # рисунка есть
            v['copy']['icon'] = gamedata.item_icon(self.catalog, self.copied, have)
            v['copy']['until'] = self.copy_until      # когда сравнение само уйдёт со страницы
        desk = (self._desks.get(lang) or (None, None))[1]
        if desk is not None:
            desk.path_due.clear()       # задание 34, шаг 2: что ждёт счёта пути — у этого прохода окна
            desk.seek_due.clear()       # и строки «искать», что ждут выбора белой базы
        self._stats_view(v, have, lang, rules, found.get('prep'))
        if v['copy'] is not None and not res:
            # задание 34, шаг 2: путь ещё считается — копия «СЧИТАЮ», слова нет ни в каком виде; готов — took
            # со счётом пути
            wait = self._count_hold(v['copy']) or self._path_hold(v['copy'], lang)
            self._keep_open(v['copy'], wait)
            v['copy']['took'] = (round((time.perf_counter() - took) * 1000)
                                 + (0 if wait else self._path_ms.get((self.copied or {}).get('at'), 0)))
            if not wait:
                self._seek_want(v['copy'], lang)
            if self.f2 is not None and not wait and self.copied_raw:
                self._f2_note(v['copy'], lang)
        hero = self._boss_view(v, lang) if bosses else None
        if bosses:
            self._damage_view(v, lang, rules)
            if res:
                self._res_view(v, lang)
        w = self.wore
        v['wore'] = ({'row': w['row'], 'at': w['at'], 'name': w['name'], 'jewel': bool(w.get('jewel'))}
                     if w and w['run'] == self.run.id else None)
        v['clip'] = self.clip
        # Клавиши страницы в игре: какая клавиша («F2») и её состояние — 'idle' / 'on' — слушается (пока игра впереди),
        # 'busy' — клавишу держит другая программа; None — клавиш нет (буфер не читается, не Windows). shut — когда
        # нажата «Закрыть»: страница убирает своё верхнее окно.
        v['keys'] = ({name: {'key': clip.key_name(self.key_choice.get(name)), 'state': self.keys.state.get(name, 'idle')}
                      for name in clip.KEY_IDS if name in self.keys.state} if self.keys is not None else None)
        if v['keys'] and 'wear' in v['keys'] and self.key_copies:
            v['keys']['wear']['copy'] = True      # эта же клавиша сравнивает: по предмету под курсором
        v['shut'] = self.shut_at
        # окна поверх игры: умеет ли их программа (только её собственное окно) и включены ли они
        v['overlay'] = dict(self.overlay)
        # Скопированный путевой камень: ответ считается заново при каждой выдаче — уровень героя растёт,
        # база знаний правится, герой берёт узлы дерева, от которых часть свойств перестаёт действовать.
        # Сорвался — «ПРОВЕРИТЬ» и почему, как у камня, чьи свойства не прочитаны: камень держится до следующего, и «Игра» с ним
        try:
            v['way'] = self._way_view(v, lang, hero, bosses) if self.way else None
        except Exception as e:      # noqa: BLE001 — сбой любого вида
            v['way'] = self._way_lost(faults.why(e, self._fault_of('waystone', self.way)))
        self._local_nodes(v, lang)
        if isinstance(v.get('tree'), dict):
            # узлы, которые у класса героя плана в игре другие: карта называет их и пишет, что они дают, по заменам
            v['tree']['face'] = self.hero_face()
        return v

    def _f2_note(self, cp, lang):
        """Готовый ответ окна о скопированной вещи — в журнал F2 (f2log.py). Ответ важнее журнала: сбой записи его не трогает."""
        try:
            said = i18n.render(f2log.said(cp), lang, self.names(lang), plain=True)
            self.f2.note(self.run, self.copied, self.copied_raw, said, appversion.program((self.base_catalog or {}).get('version')))
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            i18n.say('f2 journal: not written: %s' % e, flush=True)

    # --- язык страницы ----------------------------------------------------

    def geo_file(self, path, lang):
        """Файл геометрии дерева (tree.json, atlas.json) для страницы на языке lang. На языке игры, кроме английского,
        к нему добавлены названия узлов на этом языке (here: id узла -> название; данные игры, names-<язык>) — и
        по-русски тоже: в файле названия английские; по-английски — файл как есть. Собранное помнится, пока не
        изменился файл. Файл названий держит другая программа — OSError, пока его ждут (datafile.soon): страница берёт карту
        один раз и спросит ещё раз сама (askData)."""
        seen = path.stat().st_mtime         # до чтения: сменят файл сразу после него — следующий запрос соберёт новый
        body = path.read_bytes()
        freed = len(datafile.freed)
        nodes = ((gamedata.names_pack(self.catalog, lang) or {}).get('nodes') or {}) if lang != 'en' else {}
        if not nodes and lang != 'en' and datafile.soon(since=freed):
            raise BlockingIOError(errno.EAGAIN, 'names of the nodes: busy', str(path))
        if not nodes:
            return body
        key = (str(path), lang, len(body), seen)
        hit = self._geo_lang.get(key)
        if hit is None:
            geo = json.loads(body.decode('utf-8'))
            geo['here'] = {n[0]: nodes[n[0]] for n in geo.get('nodes') or () if isinstance(n, list) and n and n[0] in nodes}
            # узлы-замены классов и вознесений (treegeo.faces) и узлы восхождений, которые открывают узлы дерева (openers): своего
            # места на карте у них нет, названия — по id тоже
            geo['here'].update({nid: nodes[nid] for part in ('faces', 'openers') for nid in geo.get(part) or () if nid in nodes})
            hit = json.dumps(geo, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
            self._geo_lang = {k: v for k, v in self._geo_lang.items() if k[:2] != key[:2]}
            self._geo_lang[key] = hit
        return hit

    def page_lang(self, given):
        """Язык страницы по параметру запроса lang. Назван язык — он, если на него есть перевод (иначе язык по
        умолчанию); 'auto' — пользователь язык не выбирал: язык клиента игры, если на него есть перевод, иначе язык по
        умолчанию; параметра нет — страница, открытая до появления языков: язык кода."""
        if given is None:
            return i18n.SOURCE
        return i18n.pick((self.client_lang or '') if given == 'auto' else given)

    def names(self, lang):
        """Как показать на языке lang названия из плана (i18n.Names): слова программы, попавшие в план, пары
        «Русское (English)», названия зон из лога. Для языка кода — None: названия идут как записаны.
        Собирается заново, когда меняется каталог (перечитан план), файл перевода или лог назвал новую зону."""
        if lang == i18n.SOURCE:
            return None
        zones = self.zone_names()
        stamp = (id(self.catalog), len(zones), id(i18n.table(lang)))
        hit = self._names.get(lang)
        if not hit or hit[0] != stamp:
            # тексты свойств игры (варианты наград, строки наград): описания свойств из файлов игры — русские и этого языка
            stats = tuple((gamedata.log_pack(self.catalog, code) or {}).get('stat') or {} for code in (i18n.SOURCE, lang))
            hit = self._names[lang] = (stamp, i18n.Names(lang, self.catalog, zones, gamedata.names_pack(self.catalog, lang),
                                                         stats))
        return hit[1]

    def _local_nodes(self, v, lang):
        """Названия узлов деревьев в состоянии страницы — на языке lang, названиями игры по id узла. План и лог
        называют узел по-своему: план — как его записал автор (узел, взятый на карте, — английским названием из
        данных дерева), лог — словами клиента игрока. Английское название узла знают данные дерева (tree.json,
        atlas.json), название на другом языке игры, русском тоже, — её таблицы (names-<язык>).
        Узел-цель («Иммунитет к хаосу») назван своей целью и идёт как название из плана."""
        if lang == 'en':
            local = {}
        else:
            pack = gamedata.names_pack(self.catalog, lang)
            if pack is None and lang == i18n.SOURCE:
                return          # каталог без русского слоя названий: узлы — как их назвали план и лог
            local = (pack or {}).get('nodes') or {}
        swap = self.hero_face()
        faces = (self.tree_geo('tree') or {}).get('faces') or {}
        for kind in ('tree', 'atlas', 'ascendancy'):
            names = (self.tree_geo(kind) or {}).get('en') or {}

            def walk(x):
                if isinstance(x, dict):
                    if isinstance(x.get('name'), str) and x.get('id') in names and not x.get('goal'):
                        # узел, который у класса героя плана другой, — названием своей замены (план и лог зовут его
                        # названием узла дерева); чего нет в таблицах этого языка: на другом языке — английским,
                        # по-русски — как записано
                        nid = swap.get(x['id'], x['id'])
                        if nid != x['id']:
                            other = faces.get(nid) or names[x['id']]
                        else:
                            other = x['name'] if lang == i18n.SOURCE else names[x['id']]
                        x['name'] = core.clean_markup(local.get(nid) or other) or x['name']
                    for val in x.values():
                        walk(val)
                elif isinstance(x, list):
                    for val in x:
                        walk(val)

            if names:
                walk(v.get(kind))
        walk = None             # функция ссылалась сама на себя и оставалась бы в памяти от каждой перерисовки

    def view_json(self, lang):
        """Состояние страницы забега на языке lang строкой JSON. Для языка кода — ровно то, что собрал расчёт. Задание 36:
        копия и камень — в конце строки (порядок полей JSON странице не важен), голова — всё остальное — запоминается: из
        неё лёгкий шаг новой копии без повторной сборки JSON всего состояния. К1(36): ввод, что несёт другой поток (копия,
        клавиша, кнопка — команда в очереди), ждёт замок — сначала его применят (_input_gate)."""
        self._input_gate()
        key = self.copy_key()
        state = i18n.render(self.view(lang), lang, self.names(lang), plain=True)
        head = json.dumps({k: x for k, x in state.items() if k not in ('copy', 'way')}, ensure_ascii=False)[:-1]
        self._last_state[lang] = (key, head, state, {})
        return self._join(head, [('copy', state.get('copy')), ('way', state.get('way'))])

    @staticmethod
    def _join(head, parts):
        """Строка JSON из головы (JSON объекта без закрывающей скобки) и полей в конце ([(имя, значение)])."""
        tail = ', '.join('%s: %s' % (json.dumps(k), json.dumps(x, ensure_ascii=False)) for k, x in parts)
        return head + ((', ' if head != '{' else '') + tail if tail else '') + '}'

    @staticmethod
    def stamp(body, at=None):
        """Строка JSON состояния (объект) с часами программы в миг отправки окну: поле sent — секунды эпохи, по умолчанию
        сейчас. Часы окно сверяет по sent, а не по now: now — миг, о котором состояние, а лёгкий шаг новой копии несёт
        голову прошлого полного прохода — его now отстаёт от часов на всю тишину до копии. По такому now карточка камня
        жила свои 15 с и ещё эту тишину (слова автора 2026-12-06: «подсказка о сложности путевого камня не закрывается по
        истечении таймера, даже если поиск босса не начинался»), а часы забега и зоны на миг отскакивали назад."""
        return App._join(body[:-1], [('sent', time.time() if at is None else at)])

    # --- публикация копии в два шага (задание 36) ------------------------------------------------------------------------

    def copy_key(self, craft=False):
        """Какая копия сейчас у окон: у «Игры» и окон над игрой — (at копии, at камня), у «Крафта» — (at предмета на
        столе, at последнего «надеть»). Новое at — новая копия: окну сначала лёгкий шаг. «Надеть» — тоже: «Верстак»
        сразу говорит «СЧИТАЮ», пока считается ответ о надетом (их слова 14.12: «нет индикации, что считается»)."""
        if craft:
            return ((self.desk or {}).get('at'), (self.wore or {}).get('at'))
        return ((self.copied or {}).get('at'), (self.way or {}).get('at'))

    @staticmethod
    def fresh_copy(lit, key):
        """Пришла ли новая копия (камень) против ключа, чей лёгкий шаг окно отдало: новое, не пустое at. Копия ушла
        (минута вышла) — не новая."""
        return any(k is not None and k != w for k, w in zip(key, lit))

    def all_lit(self):
        """Лёгкий шаг нынешней копии ушёл всем подключённым окнам (счётчик по соединениям)."""
        return all(lit == self.copy_key(craft) for craft, lit in self._streams.values())

    def _light_copy(self, lang, state):
        """Копия лёгкого шага (раздел 2а брифа): pending, at, until, имя, база, редкость, картинка и строки без счёта —
        слоты-кандидаты по классу предмета (itemcopy.compare над строками слотов прежнего состояния): {row, slot,
        slotName}; pick нет."""
        item = self.copied
        if item.get('res'):
            light = {'pending': True, 'res': True, 'at': item['at'], 'until': self.copy_until, 'name': self._res_name(item['res'], lang), 'rows': [],
                     'icon': invest.icon_of(self.catalog, set(self.icon_names()), item['res'])}
            return i18n.render(light, lang, self.names(lang), plain=True)
        try:
            rows = (itemcopy.compare(places.widened(self.plan, self.hand_rules()), state, item) or {}).get('rows') or []
        except (KeyError, TypeError, ValueError, AttributeError, IndexError):
            rows = []
        head = self._copy_head(item)
        light = {'pending': True, 'at': head['at'], 'until': self.copy_until, 'name': head['name'], 'base': head['base'], 'rarity': head['rarity'],
                 'icon': gamedata.item_icon(self.catalog, item, set(self.icon_names())),
                 'rows': [{'row': r['row'], 'slot': r['slot'], 'slotName': r['slotName']} for r in rows]}
        return i18n.render(light, lang, self.names(lang), plain=True)

    def view_light(self, lang):
        """Лёгкий шаг новой копии для окна страницы забега: прежнее состояние окна последнего полного прохода на этом
        языке (его голова JSON уже собрана), а в нём новая копия — шапкой (_light_copy), новый камень — way.pending с
        именем и at. Строка одна на язык и копию: окна одного языка её делят. Прежнего прохода нет — None: окно сразу
        получит полный ответ. -> строка JSON или None."""
        prev = self._last_state.get(lang)
        if prev is None:
            return None
        was, head, state, made = prev
        key = self.copy_key()
        if key not in made:
            copy, way = state.get('copy'), state.get('way')
            if key[0] != was[0]:
                copy = self._light_copy(lang, state) if self.copied is not None else None
            if key[1] != was[1]:
                way = (i18n.render({'pending': True, 'name': self.way.get('name'), 'at': self.way.get('at')}, lang,
                                   self.names(lang), plain=True) if self.way is not None else None)
            made[key] = self._join(head, [('copy', copy), ('way', way)])
        return made[key]

    def craft_light(self, lang):
        """Лёгкий шаг новой копии для «Крафта»: прежние данные «Крафта» на этом языке (голова JSON без «Верстака»), а
        «Верстак» — t.pending с шапкой (name, base, rarity, ilvl, icon, at). Прежних нет — None. -> строка JSON."""
        prev, item = self._last_craft.get(lang), self.desk
        if prev is None or item is None:
            return None
        head, made, fill = prev
        key = self.copy_key(True)
        if key not in made:
            # после «надеть» предмета со стола шапка уже говорит «надет» (с копией после надевания at «надеть» позже)
            worn = self.copied is None and (self.wore or {}).get('at', 0) >= (item.get('at') or 0)
            names = set(self.icon_names())
            made[key] = self._join(head, [('statFill', fill), ('table', i18n.render(
                dict(self._copy_head(item), pending=True, icon=gamedata.item_icon(self.catalog, item, names),
                     worn=worn, jewel=bool(worn and (self.wore or {}).get('jewel'))),
                lang, self.names(lang), plain=True)),
                # возможные свойства нового предмета — сразу: счёт лёгкий (наборы страницы весов), ждать пути не нужно;
                # сторона «Гнёзда» — с героем последнего посчитанного состояния (новый Desk здесь не строится)
                ('mods', i18n.render(self.mods_card(lang, names, hero=(self._desks.get(lang) or (None, None))[1]), lang,
                                     self.names(lang), plain=True))])
        return made[key]

    def answer(self, data, lang):
        """Ответ редактору плана на языке lang строкой JSON: тексты программы переведены, записи плана — как
        в файлах (редактор их правит и присылает обратно)."""
        return json.dumps(i18n.render(data, lang, self.names(lang)), ensure_ascii=False)

    def tick(self):
        """Один проход цикла чтения. Ошибка цикл не останавливает, но и не прячется: пока проход падает,
        страница вместо «лог читается» говорит, что чтение сломано (log.error в состоянии) — иначе зелёный
        индикатор горел бы и над программой, которая ничего не читает."""
        try:
            with self.cond:
                self._input_gate()      # шаг 2: ввод ждёт замок (команда в очереди) — сначала его применят
                changed = self.follow_game()
                changed = self.poll_log() or changed
                changed = self.load_plan() or changed
                changed = self.hear_again() or changed
                changed = self.load_know() or changed
                changed = self.load_config() or changed
                if self._pending_at and time.time() >= self._pending_at:
                    self._pending_at = None
                    changed = True
                changed = self.expire_copy() or changed
                changed = self.fresh_due() or changed
                changed = bool(self.counter and self.counter.late()) or changed     # счёт урона долго открывает героя: ответить без него
                if self.loop_error:
                    self.loop_error = self._loop_fault = None     # проход снова удался
                    changed = True
                if changed:
                    self._bump()
        except Exception as e:  # цикл не должен умирать из-за одной ошибки
            text = '%s: %s' % (type(e).__name__, e)
            if text != self._loop_fault:
                i18n.say(tr('Ошибка в цикле чтения: %r') % e, flush=True)
                self._loop_fault, self.loop_error = text, faults.why(e, None)
                self._bump()

    def again(self):
        """Файлы, которые держала другая программа, — ещё раз. Файлы данных (data_again) и со словами игрока (keepfile) читаются без общего замка:
        ввод игрока их не ждёт. Планы — с ним, как всегда: их строки в списке (library) короткие."""
        def plans(lock):
            with lock:
                self._input_gate()      # ввод ждёт замок — сначала его применят
                if any(mark is None for mark, _ in self._lib.values()):
                    self.library()
                back, self._lib_back = self._lib_back, False
                return back

        def lost(lock):
            with lock:
                self.note_lost()        # сразу: испорченный файл уже отставлен, и следующий запуск о нём не узнает
                # сказанное не записалось никуда — или наконец записалось: строка об этом на «Игре» (kept_rows) сама
                was, self._kept_stuck = self._kept_stuck, self._kept_failed() is not None
                return was != self._kept_stuck
        fault = None
        for name, turn in [('data', self.data_again), ('plans', plans), *((kept.path.name, kept.again) for kept in list(self.kept.values())),
                           ('lost', lost)]:
            try:
                if turn(self.cond):
                    with self.cond:
                        self._bump()
            except Exception as e:  # noqa: BLE001 — из-за одного файла цикл не останавливается
                fault = 'busy files, %s: %s: %s (%s)' % (name, type(e).__name__, e, faults.place(e))
        if fault and fault != self._kept_fault:
            i18n.say(fault, flush=True)
        self._kept_fault = fault

    def loop(self):
        while True:
            time.sleep(0.5)
            self.again()
            self.tick()


# Content-Security-Policy страниц программы — вторая стена после esc на самих страницах: если текст чужого плана
# где-то всё же ляжет на страницу разметкой, браузер не выполнит из него ничего. Скрипт и стиль страницы — только
# те, что пришли с ней (метка nonce — новая на каждый ответ, сервер ставит её в теги <script> и <style> страницы);
# встроенные обработчики (onerror=…), eval, чужие скрипты и стили не выполняются. Атрибут style в разметке
# страниц нужен (ширины, цвета) — он разрешён. Картинки — только с самого сервера, запросы — только к нему
# (/api/…, поток событий). Окно программы (pywebview) вставляет свой мост через WebView2 — политика его не касается.
# Фоновый скрипт — только с самого сервера (worker-src 'self'): общий поток событий всех окон (static/stream.js,
# SharedWorker); у самого скрипта своя политика WORKER_POLICY — запросы только к серверу.
PAGE_POLICY = ("default-src 'none'; script-src 'nonce-{n}'; style-src 'nonce-{n}'; style-src-attr 'unsafe-inline'; "
               "img-src 'self'; media-src 'self'; connect-src 'self'; worker-src 'self'; base-uri 'none'; form-action 'none'; "
               "frame-ancestors 'none'")
WORKER_POLICY = "default-src 'none'; connect-src 'self'"
RE_PAGE_TAG = re.compile(rb'(?m)^<(script|style)>')
# Общие части страниц: страница зовёт часть строкой-меткой «<!--#имя.html-->» (одна в своей строке), сервер ставит на её
# место файл части из static — сейчас это список выбора по названию (pick.html), один код для «Игры» и «Редактора». Теги
# <style> и <script> части стоят в начале строк: метку ответа (with_nonce) они получают так же, как теги самой страницы.
RE_PAGE_PART = re.compile(rb'(?m)^<!--#(pick\.html)-->(?=\r?$)')


def page_body(name, static=None):
    """Текст страницы static/<name> с её общими частями на местах меток (RE_PAGE_PART). Файл держит другая программа — его
    недолго ждут (datafile.Patient): окно открывает страницу один раз."""
    static, read = Path(static) if static else HERE / 'static', datafile.Patient()
    body = read(static / name)
    return RE_PAGE_PART.sub(lambda m: read(static / m.group(1).decode('ascii')).rstrip(b'\r\n'), body)


def page_nonce():
    return secrets.token_urlsafe(18)


def with_nonce(body, nonce):
    """Текст страницы с меткой ответа в её тегах <script> и <style> (они стоят в начале своей строки)."""
    return RE_PAGE_TAG.sub(lambda m: b'<%s nonce="%s">' % (m.group(1), nonce.encode('ascii')), body)


def no_constant(name):
    """NaN и Infinity в теле запроса — не JSON: страница таких чисел не шлёт."""
    raise ValueError(name)


class PageServer(ThreadingHTTPServer):
    """Сервер страниц. Соединения, которых он ещё не принял, ждут в длинной очереди: в обычной места на пять, шестое Windows
    отклоняет, и страница «не открывалась» (net::ERR_CONNECTION_REFUSED). При запуске окна открывают страницы все разом.

    Занятый порт — отказ, и prepare говорит о нём словами: с обычным allow_reuse_address Windows пустила бы на него и второй
    сервер, а отвечал бы первый."""
    allow_reuse_address = False
    request_queue_size = 128

    def handle_error(self, request, client_address):
        """Ошибка ответа — в журнал. Соединение оборвала сама страница (её закрыли, ролик больше не нужен) — это не ошибка."""
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


def make_handler(app, port):
    allowed_hosts = {'127.0.0.1:%d' % port, 'localhost:%d' % port}
    allowed_origins = {'http://' + h for h in allowed_hosts}

    class Handler(BaseHTTPRequestHandler):
        server_version = 'PoE2Planner/0.1'

        def log_message(self, fmt, *args):
            pass

        def _send(self, code, body, ctype, cache=False):
            data = body if isinstance(body, bytes) else body.encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(data)))
            # картинки умений не меняются — их браузер держит у себя; всё остальное всегда свежее
            self.send_header('Cache-Control', 'max-age=86400' if cache else 'no-store')
            self.end_headers()
            self.wfile.write(data)

        def _no_file(self, e):
            """Файла данных нет — 404; его держит другая программа — 503: страница спросит ещё раз (askData)."""
            if datafile.held(e):
                return self._busy()
            return self._send(404, 'not found', 'text/plain; charset=utf-8')

        def _busy(self):
            return self._send(503, 'busy', 'text/plain; charset=utf-8')

        def _clip(self, path, ctype):
            """Петля удара или кадр still набора петель — целиком или куском (Range: так движок окна читает видео)."""
            try:
                data = path.read_bytes()
            except OSError as e:
                return self._no_file(e)
            span = byte_range(self.headers.get('Range'), len(data))
            if span == 'bad':
                self.send_response(416)
                self.send_header('Content-Range', 'bytes */%d' % len(data))
                self.send_header('Content-Length', '0')
                self.end_headers()
                return None
            first, last = span or (0, len(data) - 1)
            part = data[first:last + 1]
            self.send_response(206 if span else 200)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(part)))
            self.send_header('Accept-Ranges', 'bytes')
            if span:
                self.send_header('Content-Range', 'bytes %d-%d/%d' % (first, last, len(data)))
            self.send_header('Cache-Control', 'max-age=86400')     # набор меняется только с программой
            self.end_headers()
            self.wfile.write(part)
            return None

        def _page(self, body):
            """Страница программы: с политикой (PAGE_POLICY) и меткой этого ответа в её скриптах и стилях."""
            nonce = page_nonce()
            data = with_nonce(body, nonce)
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Security-Policy', PAGE_POLICY.format(n=nonce))
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.end_headers()
            self.wfile.write(data)

        def _to_play(self):
            """Вместо этой страницы — «Игра»."""
            self.send_response(302)
            self.send_header('Location', '/')
            self.send_header('Content-Length', '0')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()

        def _script(self, name):
            """Фоновый скрипт страниц (static/<name>, SharedWorker) — с самого сервера, со своей строгой политикой."""
            try:
                data = datafile.Patient()(HERE / 'static' / name)
            except OSError:
                return self._send(404, 'not found', 'text/plain; charset=utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/javascript; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Security-Policy', WORKER_POLICY)
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(data)

        def _local_only(self):
            """Страница доступна только с этого компьютера и только самой себе."""
            if self.headers.get('Host') not in allowed_hosts:
                return False
            origin = self.headers.get('Origin')
            return origin is None or origin in allowed_origins

        def _lang(self):
            """Язык запроса — параметр lang адреса. Сервер языка не помнит: его называет страница в каждом
            обращении, поэтому вкладки на разных языках друг другу не мешают. Запрос без lang — от страницы,
            открытой до появления языков: ей отвечают как раньше, по-русски."""
            given = urllib.parse.parse_qs(self.path.partition('?')[2]).get('lang')
            return app.page_lang(given[0] if given else None)

        def _plan(self):
            """План, о котором спрашивает редактор, — параметр plan адреса (id папки плана); нет — план героя."""
            given = urllib.parse.parse_qs(self.path.partition('?')[2]).get('plan')
            return given[0] if given else ''

        def _no_plan(self, lang):
            body = app.answer({'ok': False, 'error': tr('плана «%s» нет в библиотеке') % self._plan(),
                               'problems': [tr('плана «%s» нет в библиотеке') % self._plan()]}, lang)
            return self._send(404, body, 'application/json; charset=utf-8')

        def do_GET(self):
            if not self._local_only():
                return self._send(403, 'forbidden', 'text/plain; charset=utf-8')
            path = self.path.split('?', 1)[0]
            if path in ('/', '/index.html', '/admin', '/review', '/craft'):
                # '/admin' — страница «Билд»: правка разделов билда, которые не видны на карте дерева;
                # '/review' — режим «Разбор», '/craft' — режим «Крафт»: та же страница, что «Игра» (шапка у них общая),
                # какой режим показать, она узнаёт по своему адресу
                if path == '/admin' and getattr(app.updater, 'closing', False):
                    # программу закрывает обновление, и окно «Редактор» о правках уже не спросит: открывается «Игра»
                    return self._to_play()
                try:
                    body = page_body('admin.html' if path == '/admin' else 'index.html')
                except OSError:
                    # у адреса страницы языка нет (его выбирает она сама) — язык клиента игры
                    return self._send(500, i18n.to(tr('Нет файла страницы'), app.page_lang('auto')), 'text/plain; charset=utf-8')
                return self._page(body)
            if path == '/stream.js':
                # общий поток событий всех окон (SharedWorker): один поток /api/events на все окна программы — у движка
                # окна к одному адресу не больше 6 соединений (разбор 2026-12-10)
                return self._script('stream.js')
            lang = self._lang()
            if path == '/api/lang':
                # тексты страницы на языке lang и список языков для переключателя
                freed = len(datafile.freed)
                body = json.dumps(i18n.page(lang), ensure_ascii=False)
                late = datafile.soon(i18n.LANG_DIR, freed)
                return self._busy() if late else self._send(200, body, 'application/json; charset=utf-8')
            if path == '/api/settings':
                # настройки программы — для окна «Настройки» в шапке (оно одно на всех страницах)
                with app.cond:
                    body = json.dumps(app.settings_view(), ensure_ascii=False)
                return self._send(200, body, 'application/json; charset=utf-8')
            if path == '/api/update':
                # обновление программы — для шапки всех страниц: есть ли версия новее, как идёт «Обновить», объявление
                # для всех, когда была последняя проверка и что ответила (окно «О программе»)
                upd = app.updater
                body = json.dumps(i18n.render(upd.view(lang) if upd else {'can': False}, lang), ensure_ascii=False)
                return self._send(200, body, 'application/json; charset=utf-8')
            if path == '/api/about':
                # окно «О программе» (в окне «Настройки»): чья программа, версия, лицензия, сторонние компоненты
                with app.cond:
                    body = json.dumps(app.about_view(), ensure_ascii=False)
                return self._send(200, body, 'application/json; charset=utf-8')
            if path == '/api/legal':
                # текст LICENSE / NOTICE.md / THIRD-PARTY.md из папки программы — окно «О программе» показывает его в себе
                given = urllib.parse.parse_qs(self.path.partition('?')[2]).get('file')
                text = about.legal_text(given[0] if given else '')
                if text is None:
                    return self._send(404, 'not found', 'text/plain; charset=utf-8')
                return self._send(200, text, 'text/plain; charset=utf-8')
            if path == '/api/build':
                # данные редактора о плане ?plan=… (нет — о плане героя)
                with app.cond:
                    try:
                        with app.editing(self._plan()):
                            body = app.answer(app.build_view(lang), lang)
                    except KeyError:
                        return self._no_plan(lang)
                    late = app.data_late()
                return self._busy() if late else self._send(200, body, 'application/json; charset=utf-8')
            if path == '/api/stats':
                # тексты свойств игры для поля «Награда в логе» редактора: коды свойств -> текст на языке страницы
                with app.cond:
                    body, late = json.dumps(app.stat_lines(lang), ensure_ascii=False), app.data_late()
                return self._busy() if late else self._send(200, body, 'application/json; charset=utf-8')
            if path == '/api/speech':
                # реплики игры для поля «Реплики в логе» редактора: код строки -> «Имя: текст» на языке страницы
                with app.cond:
                    body, late = json.dumps(app.speech_lines(lang), ensure_ascii=False), app.data_late()
                return self._busy() if late else self._send(200, body, 'application/json; charset=utf-8')
            if path == '/api/plans':
                # планы библиотеки и герои — для списка в шапке редактора (страница «Игра» получает их в состоянии)
                with app.cond:
                    rows = app.run_list()
                    # список показывают, а не правят: слова — на языке страницы, как в состоянии «Игры»
                    body = json.dumps(i18n.render({'plans': app.plans_view(rows), 'runs': rows}, lang, app.names(lang), plain=True),
                                      ensure_ascii=False)
                return self._send(200, body, 'application/json; charset=utf-8')
            if path == '/api/plancat':
                # раздел «Каталог» редактора: что в каталоге одобренных планов и что из этого уже стоит (сеть — нет:
                # спросить каталог заново — POST {refresh})
                with app.cond:
                    body = json.dumps(i18n.render(app.plancat_view(lang), lang, app.names(lang), plain=True), ensure_ascii=False)
                return self._send(200, body, 'application/json; charset=utf-8')
            if path == '/api/plan-file':
                # файл плана для обмена: его отдают другому игроку, тот добавляет его в свою библиотеку
                with app.cond:
                    try:
                        data, name = app.plan_file(self._plan())
                    except (OSError, ValueError) as e:
                        why = faults.why(e, 'plan file not given')
                        return self._send(404, str(i18n.to(why, lang, app.names(lang))), 'text/plain; charset=utf-8')
                body = json.dumps(data, ensure_ascii=False, indent=1).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Disposition', 'attachment; filename="%s"' % name)
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(body)
                return None
            if path == '/api/supports':
                # камни поддержки из данных игры — выбор на «Игре» для умения от предмета, которого нет в плане
                lang = self._lang()
                with app.cond:
                    names = app.names(lang)
                    rows = [{'name': r['name'], 'shown': names.of(r['name']) if names else r['name']}
                            for r in buildplan.gem_choices(app.catalog)['supports']]
                    body = json.dumps({'supports': rows}, ensure_ascii=False)
                return self._send(200, body, 'application/json; charset=utf-8')
            if path == '/api/zone':
                # где герой сейчас — редактору плана, для выбора зоны шага
                with app.cond:
                    body = json.dumps(app.now_zone(), ensure_ascii=False)
                return self._send(200, body, 'application/json; charset=utf-8')
            icon = RE_ICON.fullmatch(path)
            if icon:
                # Картинка умения или вещи: файл из папки static/icons (у умения имя — id цели, у вещи —
                # поле icon цели). Имя проверено шаблоном, поэтому выйти за пределы папки запросом нельзя.
                try:
                    body = (app.icons_dir / icon.group(1)).read_bytes()
                except OSError as e:
                    return self._no_file(e)     # занята другой программой — не «нет»: страница помнит только 404 (NO_PIC)
                return self._send(200, body, 'image/webp', cache=True)
            cm = RE_CLIP.fullmatch(path)
            if cm:
                # Петля удара или кадр still набора петель (static/clips/<связка>/, clip_sets): имя проверено шаблоном —
                # выйти за пределы папки запросом нельзя
                return self._clip(app.clips_dir / cm.group(1) / cm.group(2),
                                  'video/mp4' if cm.group(3) == 'mp4' else 'image/webp')
            if path == '/tree.json':
                # Геометрия дерева пассивных умений для карты: её собирает planner/treegeo.py из данных,
                # которые выкладывает GGG. Нет файла — у страницы просто нет карты, строка «Дерево» работает.
                try:
                    body = app.geo_file(app.tree_path, lang)
                except (OSError, ValueError) as e:
                    return self._no_file(e)
                return self._send(200, body, 'application/json; charset=utf-8')
            if path == '/treestats.json':
                # Что даёт каждый узел дерева (строки из данных GGG) — нужно только при правке дерева:
                # страница берёт файл, когда правку открывают. Собирает его тоже planner/treegeo.py.
                try:
                    body = datafile.raw(app.treestats_path)
                except OSError as e:
                    return self._no_file(e)
                return self._send(200, body, 'application/json; charset=utf-8')
            lang_stats = RE_TREESTATS.fullmatch(path)
            if lang_stats:
                # Те же строки на языке страницы (treestats.de.json, atlasstats.de.json) — словами игры: их собирают
                # planner/treegeo.py и planner/atlasgeo.py из описаний свойств в файлах игры. Страницы берут файл своего
                # языка; нет файла — общий. Имя проверено шаблоном: выйти за папку запросом нельзя.
                try:
                    body = datafile.raw(app.treestats_path.with_name('%sstats.%s.json' % lang_stats.groups()))
                except OSError as e:
                    return self._no_file(e)
                return self._send(200, body, 'application/json; charset=utf-8')
            if path == '/ascendancy.json':
                # Деревья восхождений (planner/treegeo.py): страница рисует одно — то, что назвал билд
                try:
                    body = app.geo_file(app.ascendancy_path, lang)
                except (OSError, ValueError) as e:
                    return self._no_file(e)
                return self._send(200, body, 'application/json; charset=utf-8')
            if path in ('/atlas.json', '/atlasstats.json'):
                # То же для дерева атласа: геометрия для карты и что даёт каждый узел. Оба файла собирает
                # planner/atlasgeo.py из выгрузки таблиц игры. Нет файла — у страницы нет карты атласа.
                try:
                    body = app.geo_file(app.atlas_path, lang) if path == '/atlas.json' else datafile.raw(app.atlasstats_path)
                except (OSError, ValueError) as e:
                    return self._no_file(e)
                return self._send(200, body, 'application/json; charset=utf-8')
            if path == '/api/review':
                # режим «Разбор»: куда ушло время героя ?hero=… и, для сравнения, героев ?base=a,b,… по тому же плану.
                # Герой не назван — кого показать, решает программа (App.review_pick): героя, которым играют;
                # last и since — кого страница показывала в прошлый раз и когда; part — какая часть игры: all, camp
                # (кампания, до первого выхода на карты) или maps (карты, с него)
                q = urllib.parse.parse_qs(self.path.partition('?')[2])
                arg = {k: (q.get(k) or [None])[0] for k in ('hero', 'base', 'last', 'since', 'part')}
                try:
                    since = float(arg['since']) if arg['since'] else None
                except ValueError:
                    since = None
                with app.cond:
                    data = app.review_view(arg['hero'], arg['base'], arg['last'], since, arg['part'] or 'all')
                    body = json.dumps(i18n.render(data, lang, app.names(lang), plain=True), ensure_ascii=False)
                return self._send(200, body, 'application/json; charset=utf-8')
            if path == '/api/view':
                with app.cond:
                    body = app.view_json(lang)
                return self._send(200, body, 'application/json; charset=utf-8')
            if path == '/api/way':
                # окно путевого камня: карты тира для поиска и удары их боссов с камнем и без (App.way_json)
                with app.cond:
                    body = app.way_json(lang)
                return self._send(200, body, 'application/json; charset=utf-8')
            if path == '/api/bz':
                # блок боссов: бои карт тира на его уровне — для карты, найденной в поле «Карта или босс» (App.bz_view)
                raw = (urllib.parse.parse_qs(self.path.partition('?')[2]).get('level') or [''])[0]
                level = int(raw) if raw.isdigit() and 0 < int(raw) <= 100 else None
                with app.cond:
                    body = json.dumps(i18n.render(app.waited(app.bz_view, lang, level), lang), ensure_ascii=False)
                return self._send(200, body, 'application/json; charset=utf-8')
            if path == '/api/bzt':
                # блок боссов: время боя по тирам шагов карт плана — по признаку героя из состояния (App.bzt_view)
                sig = (urllib.parse.parse_qs(self.path.partition('?')[2]).get('sig') or [''])[0][:32]
                with app.cond:
                    body = json.dumps(i18n.render(app.waited(app.bzt_view, lang, sig), lang), ensure_ascii=False)
                return self._send(200, body, 'application/json; charset=utf-8')
            if path == '/api/craft':
                # режим «Крафт»: нужды, слоты, предмет на столе (App.craft_view); замок берёт сам — счёт «Нужд» и «Слотов»
                # идёт без него
                body = app.craft_json(lang)
                return self._send(200, body, 'application/json; charset=utf-8')
            if path == '/api/events':
                # ?what=craft — поток режима «Крафт»: при каждой перемене — его данные, а не состояние «Игры»
                what = (urllib.parse.parse_qs(self.path.partition('?')[2]).get('what') or [''])[0]
                return self._events(lang, what == 'craft')
            return self._send(404, 'not found', 'text/plain; charset=utf-8')

        def _events(self, lang=i18n.SOURCE, craft=False):
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            last, me = -1, object()
            with app.cond:
                lit = app.copy_key(craft)
                app._streams[me] = (craft, lit)
            try:
                while True:
                    light = None
                    with app.cond:
                        # задание 47: поток «Крафта» будит и толчок «Крафту» (craft_version); поток «Игры» он не будит
                        app.cond.wait_for(lambda: app.stream_version(craft) != last or app.input_coming(), timeout=15)
                        # К1(36), шаг 2: ввод (копию, клавишу, кнопку) несёт другой поток и ждёт замок — уступить его
                        # ожиданием на условии, пока его не применят
                        app.cond.wait_for(lambda: not app.input_coming(), timeout=COPY_HOLD)
                        ver, key = app.stream_version(craft), app.copy_key(craft)
                        if key != lit:
                            # задание 36: новая копия (камень) — этому окну сначала лёгкий шаг («СЧИТАЮ»), потом ответ
                            if app.fresh_copy(lit, key):
                                light = app.craft_light(lang) if craft else app.view_light(lang)
                            lit = key
                    def early(text):
                        # «Крафт»: предмет на столе уже посчитан, остальная страница — следом; пришла новая копия — этот ответ не о ней
                        if app.copy_key(craft) == lit:
                            self.wfile.write(('data: ' + text + '\n\n').encode('utf-8'))
                            self.wfile.flush()
                    if light is not None:
                        # окнам «Игры» — и часы программы в миг отправки (App.stamp): у лёгкого шага now старое
                        self.wfile.write(('data: ' + (light if craft else app.stamp(light)) + '\n\n').encode('utf-8'))
                        self.wfile.flush()
                    with app.cond:
                        if app._streams.get(me) != (craft, lit):
                            app._streams[me] = (craft, lit)       # лёгкий шаг ушёл этому окну
                            app.cond.notify_all()
                        if light is not None:
                            # тяжёлый счёт копии — когда лёгкий шаг ушёл всем подключённым окнам или прошла отсрочка
                            app.cond.wait_for(lambda: app.copy_key(craft) != lit or app.input_coming() or app.all_lit(),
                                              timeout=max(0.0, app._copy_mono + LIGHT_WAIT - time.monotonic()))
                        if app.copy_key(craft) != lit or app.input_coming():
                            continue        # пришла ещё копия или ввод несут: сначала он, тяжёлый счёт не начинать
                        payload = app.view_json(lang) if ver != last and not craft else None
                    if craft and ver != last:
                        payload = app.craft_json(lang, early)      # замок берёт сам: первый счёт идёт без него
                    if payload is not None and (app.copy_key(craft) != lit or app.input_coming()):
                        continue        # К1(36): пока считали, пришла новая копия или ввод несут — прежний ответ не отправлять
                    if payload is None:
                        self.wfile.write(b': ping\n\n')
                    else:
                        self.wfile.write(('data: ' + (payload if craft else app.stamp(payload)) + '\n\n').encode('utf-8'))
                        last = ver
                    self.wfile.flush()
            except OSError:
                pass
            finally:
                with app.cond:
                    app._streams.pop(me, None)
                    app.cond.notify_all()

        def do_POST(self):
            if not self._local_only():
                return self._send(403, 'forbidden', 'text/plain; charset=utf-8')
            path, lang = self.path.split('?', 1)[0], self._lang()
            if path not in ('/api/mark', '/api/build', '/api/check', '/api/open', '/api/plans', '/api/game', '/api/update',
                            '/api/plancat', '/api/named'):
                return self._send(404, 'not found', 'text/plain; charset=utf-8')
            try:
                n = int(self.headers.get('Content-Length') or 0)
                # отметка — короткая; версии дерева — три списка по сотне узлов; разделы билда — этапы
                # и цели с заметками (сотня записей); присланный файл плана — маршрут и билд целиком
                if not 0 < n <= {'/api/mark': 4096, '/api/open': 256, '/api/game': 256, '/api/update': 256, '/api/plancat': 256,
                                 '/api/plans': 2 * planlib.MAX_TEXT + 65536}.get(path, 262144):
                    raise ValueError('bad length')
                req = json.loads(self.rfile.read(n).decode('utf-8'), parse_constant=no_constant)
                if not isinstance(req, dict):
                    raise ValueError('bad body')
            except (ValueError, OSError, RecursionError):
                return self._send(400, '{"ok": false}', 'application/json')
            if path == '/api/game':
                # «указать папку игры»: окно выбора папки открывает сама программа (оно есть только у окна программы),
                # путь от страницы не принимается. Пока окно выбора открыто, замок не держим — страница живёт.
                picker = app.picker
                if not (req.get('pick') is True and picker):
                    return self._send(400, '{"ok": false}', 'application/json')
                try:
                    folder = picker()
                except Exception as e:       # окно выбора не открылось — это не повод ронять ответ
                    folder = None
                    i18n.say('folder dialog: %r' % (e,), flush=True)
                if not folder:
                    return self._send(200, json.dumps({'ok': False, 'cancelled': True}), 'application/json')
                with app.cond:
                    body = app.answer(app.choose_game(folder), lang)
                return self._send(200, body, 'application/json; charset=utf-8')
            if path == '/api/update':
                # «Обновить» (go) — скачать, сверить и запустить установщик новой версии; «Проверять обновления» (on) —
                # настройка окна «Настройки». Адрес и файл берёт сама программа: от страницы — только «да» и «вкл/выкл».
                upd = app.updater
                if upd is None:
                    ok = False
                elif req.get('go') is True:
                    ok = upd.install()
                elif 'on' in req:
                    ok = upd.set_on(req['on'])
                else:
                    ok = False
                return self._send(200 if ok else 400, json.dumps({'ok': bool(ok)}), 'application/json')
            if path == '/api/plancat':
                # «Каталог» редактора: открыли список планов (refresh — каталог спрашивается, только пока включено
                # «Проверять обновления», и не чаще plancat.FRESH), нажали «Спросить каталог» (ask — сразу) или поставить
                # план из него (get — метка плана). Сеть — без замка программы: страницы живут, пока идёт запрос.
                if req.get('refresh') is True or req.get('ask') is True:
                    app.plancat_refresh(ask=req.get('ask') is True)
                    with app.cond:
                        res = dict(app.plancat_view(lang), ok=True)
                elif isinstance(req.get('get'), str):
                    res = app.plancat_get(req['get'])
                else:
                    res = {'ok': False, 'problems': [tr('непонятно, что сделать с планом')]}
                with app.cond:
                    body = json.dumps(i18n.render(res, lang, app.names(lang), plain=True), ensure_ascii=False)
                return self._send(200 if res['ok'] else 400, body, 'application/json; charset=utf-8')
            if path == '/api/open':
                # страница просит открыть в браузере системы страницу фильтра на сайте игры (App.open_filter), официальный
                # сайт программы (App.open_site), страницу автора плана из каталога (App.open_author) или страницу босса
                # на сайте программы (App.open_boss): адрес собирает программа — адрес от страницы не принимается
                ok = app.open_filter(req.get('id')) if req.get('page') == 'filter' else \
                    app.open_site() if req.get('page') == 'site' else \
                    app.open_boss(req.get('key'), lang) if req.get('page') == 'boss' else \
                    app.open_journal() if req.get('page') == 'journal' else \
                    app.open_author(req.get('uid')) if req.get('page') == 'author' else False
                return self._send(200 if ok else 400, json.dumps({'ok': bool(ok)}), 'application/json')
            if path == '/api/named':
                # что значат названия предметов, которые сейчас печатают в редакторе (App.item_readings — без замка)
                ask, on = req.get('ask'), req.get('on', [])
                if (not isinstance(ask, list) or not all(isinstance(x, list) and len(x) == 2 and all(isinstance(v, str) for v in x) for x in ask)
                        or not isinstance(on, list) or not all(isinstance(v, str) for v in on)):
                    return self._send(400, '{"ok": false}', 'application/json')
                return self._send(200, json.dumps({'named': app.item_readings(ask, on)}, ensure_ascii=False), 'application/json; charset=utf-8')
            if path == '/api/check':
                # проверка гайда: те же разделы, что при записи, но ничего не пишется — только замечания
                # и то, что страница показывает по плану «как сейчас на ней» (редкие статы этапов)
                with app.cond:
                    try:
                        with app.editing(self._plan()):
                            body = app.answer(app.check_page(req, lang), lang)
                    except KeyError:
                        return self._no_plan(lang)
                return self._send(200, body, 'application/json; charset=utf-8')
            if path == '/api/build':
                # правка плана на странице /admin (?plan=… — какого): разделы целиком; в ответе — что не так, если
                # не записано, и в какой план записано (присланный план сам не правится — правки ложатся в копию);
                # записано — план, каким он лёг в файлы (App.save_page)
                try:
                    ok, body = app.save_page(self._plan(), req, lang)
                except KeyError:
                    with app.cond:
                        return self._no_plan(lang)
                return self._send(200 if ok else 400, body, 'application/json; charset=utf-8')
            if path == '/api/plans':
                # библиотека планов из шапки: герою — план (use), копия плана (copy), файл плана в библиотеку
                # (import), убрать план (remove), файл плана — в папку export (save)
                with app.cond:
                    if isinstance(req.get('use'), str):
                        ok, problems = app.bind_plan(req['use'])
                        res = {'ok': ok, 'problems': problems}
                    elif isinstance(req.get('create'), dict):
                        res = app.new_plan(req['create'])
                    elif isinstance(req.get('copy'), str):
                        pid, problems = app.copy_plan(req['copy'], req.get('title') if isinstance(req.get('title'), str) else None)
                        res = {'ok': pid is not None, 'plan': pid, 'problems': problems}
                    elif isinstance(req.get('import'), dict):
                        res = app.import_plan(req)
                    elif isinstance(req.get('remove'), str):
                        ok, problems = app.remove_plan(req['remove'])
                        res = {'ok': ok, 'problems': problems}
                    elif isinstance(req.get('save'), str):
                        res = app.save_plan_file(req['save'])
                    else:
                        res = {'ok': False, 'problems': [tr('непонятно, что сделать с планом')]}
                    body = app.answer(res, lang)
                return self._send(200 if res['ok'] or res.get('same') else 400, body, 'application/json; charset=utf-8')
            # кнопки страниц «Игры» и окон над игрой — командой в очередь (Commands): применяет поток команд под общим
            # замком, в одном порядке с клавишами в игре и раньше проходов окон; запрос ждёт ответа (страница уже
            # показала кнопку нажатой), а сам замок не ждёт никто из тех, кто слушает ввод

            def apply():
                if isinstance(req.get('set'), dict):
                    ok = app.set_rung(req['set'])
                elif isinstance(req.get('pick'), dict):
                    # какой атрибут взят в узле «Характеристика» у героя — выбор на карте дерева
                    ok = app.pick(req['pick'])
                elif isinstance(req.get('off'), dict):
                    # «Снять»: умение снимают на шаге, где план его снимает, или позже — из «Опаздываю» (или отметку убрали)
                    ok = app.take_off(req['off'])
                elif isinstance(req.get('gemSockets'), dict):
                    # сколько гнёзд открыто у камня умения: нажатие на гнездо или на сферу над закрытым гнездом
                    ok = app.set_gem_sockets(req['gemSockets'])
                elif isinstance(req.get('socket'), dict):
                    # камень поддержки в умении от надетого предмета, которого нет в плане (вставили или вынули)
                    ok = app.socket(req['socket'])
                elif isinstance(req.get('gemLevel'), dict):
                    # уровень камня умения в гнезде мета-умения: выбор в карточке на «Игре»
                    ok = app.set_socket_gem_level(req['gemLevel'])
                elif isinstance(req.get('atlasFrom'), dict):
                    # чей атлас продолжает герой: тот же, что у героя другого забега, или новый
                    ok = app.atlas_answer(req['atlasFrom'])
                elif isinstance(req.get('atlasHad'), dict):
                    # узел атласа взят до лога — отметка игрока на карте атласа (или снять её)
                    ok = app.atlas_mark(req['atlasHad'])
                elif isinstance(req.get('wear'), dict):
                    # скопированная вещь: «надеть», выбрать ей слот, убрать со страницы или забыть надетую («Снять»)
                    ok = app.wear(req['wear'])
                elif isinstance(req.get('lost'), str):
                    # строка о пропавшем вместе с испорченным файлом прочитана — «Убрать»
                    ok = app.close_lost(req['lost'])
                elif 'moveTo' in req:
                    ok = app.move_to(str(req['moveTo']))
                elif any(c[0] in req for c in OVERLAY_CHOICES.values()):
                    # окна поверх игры: выбор игрока в окне «Настройки» — включены ли, вид списка, прозрачность
                    name = next(n for n, c in OVERLAY_CHOICES.items() if c[0] in req)
                    ok = app.set_overlay_opt(name, req[OVERLAY_CHOICES[name][0]])
                elif 'hold' in req:
                    # «Пауза» / «Продолжить»: время забега и шага стоит
                    ok = app.set_hold(req['hold'] is True)
                elif isinstance(req.get('gone'), dict):
                    # «героя этого забега больше нет» — или «он есть»
                    ok = app.mark_gone(req['gone'])
                elif 'run' in req:
                    # «сейчас играю героем этого забега»
                    ok = app.switch_run(str(req['run']))
                else:
                    ok = app.mark(str(req.get('goal')), req.get('status'))
                return ok
            ok = app.commands.call('page ' + (sorted(req)[0][:16] if req else '-'), apply)
            return self._send(200 if ok else 400, json.dumps({'ok': ok}), 'application/json')

    return Handler


def _plain(text):
    """Текст предмета для сравнения «тот же ли это предмет»: без пробелов по краям строк и разницы в концах строк."""
    return '\n'.join(line.rstrip() for line in str(text or '').replace('\r\n', '\n').strip().split('\n'))


def options(argv=None):
    """Параметры запуска. Где игра, программа находит сама; --log, --config и --filters — для проверок."""
    ap = argparse.ArgumentParser(description='Страница маршрута PoE2')
    ap.add_argument('--port', type=int, default=4717)
    ap.add_argument('--log', default=os.environ.get('POE2_LOG'), help='путь к Client.txt')
    ap.add_argument('--plan', help='работать с одним этим планом (оглавление plan.json), без библиотеки планов')
    ap.add_argument('--plans', default=str(ROOT / 'plans'), help='папка библиотеки планов: в ней у каждого плана своя папка')
    ap.add_argument('--runs', default=str(ROOT / 'runs'))
    ap.add_argument('--filters', help='папка OnlineFilters игры')
    ap.add_argument('--archive', default=str(ROOT / 'filters'), help='куда складывать версии фильтра')
    ap.add_argument('--config', help='файл настроек игры')
    ap.add_argument('--settings', help='файл, где программа помнит папку игры')
    ap.add_argument('--open', action='store_true', help='открыть страницу в браузере')
    ap.add_argument('--catalog', default=str(ROOT / 'catalog' / 'data'), help='папка каталога данных игры')
    ap.add_argument('--knowledge', default=str(ROOT / 'knowledge'), help='папка базы знаний (опасность аффиксов путевых камней)')
    ap.add_argument('--count', default=str(ROOT / pobcount.HOME), help='Path of Building (pobcount.py)')
    ap.add_argument('--no-clip', action='store_true', help='не читать буфер обмена (копии предметов из игры)')
    ap.add_argument('--clip-file', help='для проверок: брать «буфер» из этого файла; настоящий буфер не трогается')
    ap.add_argument('--hotkey-file', help='для проверок: каждая смена этого файла — нажатие клавиши в игре '
                                          '(слово close в файле — «Закрыть», иначе — «Надеть»)')
    ap.add_argument('--lang', help='язык сообщений в этом окне: ru, en… (страницы выбирают язык сами)')
    ap.add_argument('--offline', action='store_true', help='для проверок: в сеть не ходить (каталог планов не спрашивается)')
    return ap.parse_args(argv)


def prepare(argv=None):
    """Всё, что до ответов страницам: параметры, где игра, план, лог, порт. Возвращает (app, httpd, url, args);
    порт занят — None. Окно программы (desktop.py) зовёт это и serve() само — со своими папками данных."""
    args = options(argv)

    # Русский текст в окне консоли и в журнале запуска не должен превращаться в кракозябры.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass

    if args.lang:
        i18n.CONSOLE[0] = i18n.pick(args.lang)
    plans_dir, plan_path = None, args.plan
    if not plan_path:
        # Библиотека планов. Прежний единственный план (plan.json рядом с папкой библиотеки) переезжает в неё
        # при первом запуске — своей папкой, с теми же маршрутом и билдом.
        plans_dir = Path(args.plans)
        old = plans_dir.parent / 'plan.json'
        if not planlib.scan(plans_dir, busy=True) and old.is_file():
            try:
                pid = planlib.adopt(old, plans_dir)
                i18n.say(tr('План переехал в библиотеку планов: %s') % (plans_dir / pid), flush=True)
            except (OSError, ValueError) as e:
                i18n.say(tr('План не перенесён в библиотеку: %s') % e, flush=True)
        lib = planlib.scan(plans_dir, busy=True)
        plan_path = lib[0]['path'] if lib else plans_dir / 'plan' / planlib.MANIFEST
    # Где игра (gamepaths.py). Лог назван параметром (проверки, пробный сервер) — читается он, и за запущенной игрой
    # программа не следит; иначе — запущенная игра, запомненная папка, Steam, клиент с сайта.
    wins, game_dir, log = None, None, args.log
    if log:
        game_dir = Path(log).resolve().parent.parent
    else:
        wins = gamepaths.windows()
        running = wins.running_game() if wins else None
        game_dir, log = gamepaths.find(appsettings.load(args.settings).get('gameDir'), running, gamepaths.registry())
    docs = gamepaths.game_docs()
    app = App(log, plan_path, args.runs, args.filters or docs / 'OnlineFilters', args.archive,
              args.config or gamepaths.config_in(docs), catalog_dir=args.catalog, knowledge_dir=args.knowledge,
              plans_dir=plans_dir)
    app.game_dir, app.settings_path = game_dir, args.settings
    app.warm = True                                 # задание 47: прогрев строк «под крафт» — у программы
    if args.offline:
        app.plancat.fetch = plancat.offline         # проверки страниц: наружу ничего не уходит
    if wins:
        app.follow = wins.running_game
        if game_dir:
            try:
                appsettings.update(args.settings, gameDir=str(game_dir))
            except OSError:
                pass
    with app.cond:
        app.load_plan()
        app.load_know()
        app.load_config()
        app.poll_log(initial=True)
        app.use_plan(app.plan_of(app.run.id))       # план героя, которым играют сейчас
        app.attach_run()
        app.load_lost()
        # Версия, которая загружена сейчас, тоже попадает в архив.
        loads = [e for e in app.run.events if e['type'] == 'filter' and e.get('ok', True) and e.get('hash')]
        if loads:
            app.archive_filter(loads[-1])

    try:
        httpd = PageServer(('127.0.0.1', args.port), make_handler(app, args.port))
    except OSError as e:
        i18n.say(tr('Порт %d занят: возможно, программа уже запущена. (%s)') % (args.port, e), flush=True)
        return None

    url = 'http://127.0.0.1:%d/' % args.port
    i18n.say(tr('Страница маршрута: %s') % url, flush=True)
    i18n.say(tr('Лог игры: %s (%s)') % (app.log_path or '—', tr('читается') if app.log_ok else tr('НЕ НАЙДЕН')), flush=True)
    i18n.say(tr('План: %s%s') % (app.plan_path, ' — ' + app.plan_error if app.plan_error else ''), flush=True)
    i18n.say(tr('Каталог данных игры: %s') % (tr('версия ') + app.catalog['version'] if app.catalog else tr('не найден')), flush=True)
    i18n.say(tr('Путевые камни: %s') % (tr('опасность задана %d аффиксам%s') % (
        len(app.know['mods']), tr(', замечаний: %d') % len(app.know_problems) if app.know_problems else '')
        if app.know else tr('база знаний не прочитана')), flush=True)
    i18n.say(tr('Герой: %s, событий: %d, отметок: %d') % (app.run.id, len(app.run.events), len(app.run.marks)), flush=True)
    return app, httpd, url, args


class Commands:
    """Ввод игрока — командами в одну очередь (разбор «F2 ждёт», шаг 2, 2026-12-10; их слова: «где видано чтобы между
    нажатием кнопки и реакцией мы фризим поток?»). Клавиши в игре (F2 — копия и «Надеть», F3 — «Закрыть»), копия из
    буфера обмена и кнопки страниц (/api/mark) не ждут общего замка App.cond: кто кладёт команду, тот сразу свободен —
    поток клавиш слушает следующие клавиши, сторож буфера — буфер. Команды по одной, в порядке прихода, применяет поток
    команд под общим замком.

    Право первой на замок: пока команда в очереди или применяется, в App._carriers стоит отметка потока команд (одна на
    команду; ставит её тот, кто кладёт, — до ожидания замка): окна не начинают свой проход и уходят с замка
    (App._input_gate, поток событий), счёт пути уступает интерпретатор (App._path_yield), чтение лога ждёт (tick);
    отметка снимается под замком сразу после команды — окна будятся и видят уже новое состояние (как у копии, К1(36)).

    Сторож: команда ждала замок (вместе с очередью) или держала его дольше SLOW_STEP — строка в журнал программы; пока
    ждёт, раз в SLOW_STEP запоминает, кто держит замок (поток и место в коде, lock_holder), — в той же строке."""

    def __init__(self, app, clock=time.monotonic):
        self.app, self.clock = app, clock
        self._q = collections.deque()           # задания; первое — то, что применяется или ждёт замок
        self._cv = threading.Condition(app._carry)
        self._thread = None

    def _runner(self):
        """Поток команд (зовётся под app._carry): запускается с первой командой (и снова, если его нет). -> его ident."""
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, name='commands', daemon=True)
            self._thread.start()
        return self._thread.ident

    def put(self, name, fn, then=None):
        """Положить команду и сразу вернуться. fn() применит поток команд под общим замком; then(что вернула fn) — после
        неё, без замка (ответ на месте: например, убрать «СЧИТАЮ», если копию не приняли). name — для журнала (слово
        программы, не текст игрока). -> задание: {'done': threading.Event, 'result', 'error', …}."""
        job = {'name': name, 'fn': fn, 'then': then, 't': self.clock(), 'done': threading.Event(), 'result': None,
               'error': None}
        with self._cv:
            self._q.append(job)
            self.app._carriers = self.app._carriers + (self._runner(),)
            self._cv.notify_all()
        return job

    def call(self, name, fn):
        """Команда, ответа на которую ждут (кнопка страницы ждёт ответа на свой запрос): положить и дождаться. Поток, что
        уже держит общий замок, и сам поток команд применяют её сами — иначе ждали бы себя. -> что вернула fn; её
        ошибка — здесь же."""
        if self.app.cond._is_owned() or (self._thread is not None and threading.get_ident() == self._thread.ident):
            return fn()
        job = self.put(name, fn)
        job['done'].wait()
        if job['error'] is not None:
            raise job['error']
        return job['result']

    def idle(self, timeout=None):
        """Для проверок и проб: дождаться, пока очередь опустеет (последняя команда — со своим then). -> пуста ли."""
        end = None if timeout is None else self.clock() + timeout
        with self._cv:
            while self._q:
                left = None if end is None else end - self.clock()
                if left is not None and left <= 0:
                    return False
                self._cv.wait(left)
        return True

    def _run(self):
        me = threading.get_ident()
        while True:
            with self._cv:
                while not self._q:
                    self._cv.wait()
                job = self._q[0]
            try:
                self._apply(job, me)
            except Exception as e:  # noqa: BLE001 — поток команд живёт: следующая команда применится
                i18n.say('input: %s lost (%s)' % (job['name'], type(e).__name__), flush=True)
            finally:
                with self._cv:
                    self._unmark(job, me)      # отметка не остаётся и тогда: иначе окна ждали бы ввод, которого нет
                    self._q.popleft()
                    self._cv.notify_all()
                job['done'].set()

    def _unmark(self, job, me):
        """Снять отметку команды job (под app._carry) — один раз."""
        if not job.get('unmarked'):
            marks = list(self.app._carriers)
            if me in marks:
                marks.remove(me)
            self.app._carriers = tuple(marks)
            job['unmarked'] = True

    def _apply(self, job, me):
        """Одна команда: общий замок (пока ждём — кто его держит), fn под ним, отметка долой и все будятся — под ним же;
        then — без замка; долго — строка в журнал программы."""
        app, seen = self.app, []
        while not app.cond.acquire(timeout=SLOW_STEP):
            try:
                who = lock_holder(app.cond)
            except Exception:  # noqa: BLE001 — сторож команде не мешает
                who = None
            if who and who not in seen and len(seen) < 3:
                seen.append(who)
        try:
            t1 = self.clock()
            job['result'] = job['fn']()
        except Exception as e:  # noqa: BLE001 — ошибка команды — тому, кто её ждёт (call), и в журнал
            job['error'] = e
            i18n.say('input: %s failed (%s)' % (job['name'], type(e).__name__), flush=True)
        finally:
            with self._cv:
                self._unmark(job, me)
            app.cond.notify_all()
            app.cond.release()
        waited, ran = t1 - job['t'], self.clock() - t1
        if waited > SLOW_STEP or ran > SLOW_STEP:
            lagwatch.note('input', waited + ran)
            i18n.say('input: %s waited %.1f s for the program state%s, ran %.1f s' % (
                job['name'], waited, ' (held by %s)' % '; '.join(seen) if seen else '', ran), flush=True)
        if job['then'] is not None:
            try:
                job['then'](job['result'])
            except Exception as e:  # noqa: BLE001
                i18n.say('input: %s answer failed (%s)' % (job['name'], type(e).__name__), flush=True)


def lock_holder(cond):
    """Кто держит общий замок: «поток место-в-коде» (строка журнала: где ждал ввод); None — никто или не узнать. Хозяин —
    из описания замка (у _thread.RLock: owner=…)."""
    m = re.search(r'owner=(\d+)', repr(getattr(cond, '_lock', cond)))
    tid = int(m.group(1)) if m else 0
    if not tid:
        return None
    name = next((t.name for t in threading.enumerate() if t.ident == tid), 'thread %d' % tid)
    frame = sys._current_frames().get(tid)
    return '%s %s' % (name, lagwatch.where(frame) if frame is not None else '-')


def cursor_of(source):
    """Где курсор в миг нажатия (у предмета, который копируют: на этой высоте встанет ответ) — у настоящего буфера
    (WinClipboard.cursor); None — не узнать (буфер-файл в проверках)."""
    try:
        return source.cursor() if source is not None and hasattr(source, 'cursor') else None
    except OSError:
        return None


def f2_press(app, copier, clock=time.monotonic):
    """Клавиша «Сравнить / Надеть» в игре (поток клавиш). Сначала — ответ на месте (app.press_hook: окно «СЧИТАЮ» или
    нажатая кнопка «Надеть» — до копии у игры), время и курсор нажатия, потом копия под курсором (copier.grab); решение
    App.hotkey_item — командой в очередь (App.commands, шаг 2): поток клавиш общего замка не ждёт и сразу слушает
    следующие клавиши. Без своей копии (буфер — файл в проверках) клавиша — только «Надеть». Копия у игры дольше
    SLOW_STEP — строка в журнал программы. -> задание очереди (None — под курсором не предмет: класть нечего)."""
    hook = app.press_hook if copier is not None else None
    if hook is not None:
        hook('key')
    if copier is None:
        return app.commands.put('wear', app.hotkey_wear)
    at, cursor = time.time(), cursor_of(getattr(copier, 'source', None))
    t0 = clock()
    text = copier.grab()
    took = clock() - t0
    if took > SLOW_STEP:
        i18n.say('F2: copy from the game %.1f s' % took, flush=True)
    if not text:
        if hook is not None:
            hook('none')
        return None
    if hook is not None:
        # та же вещь, что в окне сравнения, — «Надеть», другая — сравнить: решает hotkey_item под замком, здесь — только
        # вид ответа на месте (без замка)
        hook('same' if app.copied is not None and app.copied_raw == _plain(text) else 'new')

    def then(done):
        if hook is not None and not done:
            hook('none')
    return app.commands.put('copy', lambda: app.hotkey_item(text, now=at, cursor=cursor), then)


def serve(app, httpd, url, args):
    """Буфер обмена, клавиша «Надеть», цикл чтения лога — и ответы страницам, пока программу не закроют."""
    keepfile.copies.apart = True        # копии слов игрока — своим потоком: нажатие диска не ждёт
    app.count_on(args.count)
    # сторож отзывчивости (lagwatch.py): остановки интерпретатора, долгие сборки мусора, раз в 10 минут — здоровье
    app.lagwatch = lagwatch.Watchdog(say=lambda text: i18n.say(text, flush=True)).start()
    # Вещь, скопированная в игре (Ctrl+Alt+C): буфер читается только при активном окне игры — программе
    # из папки игры (там лежит logs\Client.txt). Игра не найдена — окно игры узнаётся по заголовку; нашлась
    # позже — App.set_game скажет буферу её папку. Подробности и оговорки — в clip.py.
    source = None
    if args.clip_file:
        source = clip.FileClipboard(args.clip_file)
    elif not args.no_clip:
        try:
            source = clip.WinClipboard(game_dir=app.game_dir)
        except OSError as e:
            app.clip = tr('Буфер обмена не читается: %s') % faults.why(e, 'clipboard')
    app.clip_source = source
    watcher = None
    if source is not None:
        def on_item(text):
            hook = app.press_hook
            if hook is not None:
                hook('clip')            # ответ на месте: «СЧИТАЮ» — до ожидания замка
            at, cursor = time.time(), cursor_of(source)
            # копия — командой в очередь (К1(36): намерение — до ожидания замка): сторож буфера сразу свободен
            app.commands.put('clip', lambda: app.take_copy(text, ts=at, cursor=cursor),
                             lambda done: done or hook is None or hook('none'))
        app.clip = 'on'
        watcher = clip.Watcher(source, on_item)
        threading.Thread(target=watcher.run, daemon=True).start()
    if args.clip_file:
        i18n.say(tr('Буфер обмена: вместо него читаю файл %s') % args.clip_file, flush=True)
    elif app.clip == 'on':
        i18n.say(tr('Буфер обмена: читаю копии предметов (Ctrl+Alt+C), только когда активно окно игры'), flush=True)
    else:
        i18n.say(tr('Буфер обмена не читается%s') % ('' if app.clip == 'off' else ': ' + app.clip), flush=True)

    # Клавиши страницы в игре — «Надеть» и «Закрыть» (по умолчанию F2 и F3: первые две функциональные, которых игра не
    # занимает): слушаются, только пока впереди окно игры — то же, что и для буфера. В игру ничего не посылается. Без
    # буфера (копий нет) и вне Windows их нет.
    # «Сравнить» — та же клавиша, что «Надеть»: программа сама нажимает в игре копию предмета под курсором (одна копия
    # на одно нажатие игрока) и возвращает в буфер то, что в нём лежало (clip.Copier); что это нажатие значит, решает
    # App.hotkey_item. Только с настоящим буфером: без него (буфер — файл в проверках) клавиша — только «Надеть».
    copier = (clip.Copier(source, watcher, lambda: app.copy_mod)
              if isinstance(source, clip.WinClipboard) and watcher is not None else None)
    app.key_copies = copier is not None

    def on_wear():
        f2_press(app, copier)

    def on_close():
        at = time.time()        # время нажатия: команда может ждать в очереди
        if app.press_hook is not None:
            app.press_hook('shut')          # окно уходит сразу, а состояние узнает о нём, когда дойдёт очередь (overlay.press)
        app.commands.put('close', lambda: app.hotkey_close(at))
    press = {'wear': on_wear, 'close': on_close}
    fronts = {}
    # «Программа ↔ игра»: есть только у окна программы (desktop.py); слушается и когда впереди само окно программы
    if app.window_toggle is not None:
        press['app'] = app.window_toggle
        if isinstance(source, clip.WinClipboard):
            fronts['app'] = lambda: source.game_in_front() or bool(app.window_front and app.window_front())
    if args.hotkey_file:
        app.keys = clip.FileKeys(args.hotkey_file, press)
        i18n.say(tr('Клавиши в игре: вместо них слежу за файлом %s') % args.hotkey_file, flush=True)
    elif isinstance(source, clip.WinClipboard):
        try:
            app.keys = clip.WinKeys(source.game_in_front, lambda: app.key_choice, press, fronts)
            i18n.say(tr('Клавиши в игре: %s — «Надеть», %s — «Закрыть»; только когда активно окно игры') % (
                clip.key_name(app.key_choice.get('wear')) or '—', clip.key_name(app.key_choice.get('close')) or '—'),
                flush=True)
            if copier is not None:
                i18n.say(tr('Клавиша «Сравнить»: %s — программа сама копирует предмет под курсором и возвращает буфер обмена') % (
                    clip.key_name(app.key_choice.get('wear')) or '—'), flush=True)
        except OSError as e:
            i18n.say(tr('Клавиши в игре не работают: %s') % e, flush=True)
    if app.keys is not None:
        threading.Thread(target=app.keys.run, daemon=True).start()

    threading.Thread(target=app.loop, daemon=True).start()
    if args.open:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    httpd.serve_forever()


def main(argv=None):
    ready = prepare(argv)
    if ready is None:
        return 1
    try:
        serve(*ready)
    except KeyboardInterrupt:
        pass
    keepfile.copies.flush(2)            # копии слов игрока пишет свой поток, а он кончится вместе с программой
    return 0


if __name__ == '__main__':
    sys.exit(main())
