# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Шанс всего пути крафта найденного предмета (задание 34, «кандидат на крафт» для поздних карт).

На поздних картах на надетом шесть свойств, и одного редкого шага найденной базе мало: нужен шанс ВСЕГО пути. Путь идёт
шагами самого ядра (craftcore.Core): в каждом состоянии предмета ядро называет следующий шаг предмета в работе
(Core.steps с in_work, Core.pick), и исход этого шага разыгрывается:
- Сфера превращения (у ловли — её первая сфера; вторую, Сферу усиления, ядро назовёт на синем само), Сфера усиления,
  Сфера царей, Сфера возвышения — случайная строка набора шага (craftplan.pool: сторона, занятые группы, порог уровня
  ступени средства) по весам; сторона — шага, когда у шага предзнаменование стороны или свободна одна сторона, иначе
  любая свободная; число строки — случайный бросок ступени;
- кость — сторона шага (без предзнаменования — по доле стороны, craftplan.side_share), варианты раскрытия этой стороны
  (craftplan.reveal_draws: три, на стороне со свойствами владык — два обычных; группы не повторяются, как в
  craftplan.all_miss), у каждого — своё брошенное число; игрок берёт лучший по мере ядра (Core.gain на самом предмете,
  Core.better: класс, потом прибавка); раскрытие нераскрытой строки — так же, на её стороне; строки владык без весов в
  розыгрыш не входят (шанс от этого только ниже); кость с предзнаменованием владыки, где вариантами будут все его строки
  (certain), — лучшая строка цели; шаг с неизвестным шансом — путь кончен;
- верные шаги: сущность — её строка (число — бросок ступени), снятие очернённого (clear) — строка уходит.
После каждого шага предмет меряется с планкой (Core.versus): «лучше» — успех, путь кончен. Легла строка, до которой герой
не дорос (Core.early: предмет стал ему не по уровню), — неудача: сейчас его не надеть. Продолжается ли путь и
каким шагом — одно правило, next_step: шаг ядра есть — путь идёт им; шага нет — неудача; снятий очернённого в пути не
больше CLEARS (запаса Предзнаменований света программа не знает — в безопасную сторону); не больше STEPS шагов. Только
средства, что падают герою, — это решает ядро.

Путь идёт так, как вело бы окно, и кончается там же (задание 34, шаг 2: прогулка по советам окна; правило автора 05.12):
на каждом состоянии — слово окна предмету (лестница без ступени пути: Desk.plain_word, сегодня — Desk.hold_word); на
промежуточных состояниях — его лёгкий режим, когда он есть (Desk.plain_word(..., light=True): то же слово и тот же
следующий шаг без точного шанса — решение ведущей 05.12 о времени); первое состояние пути — словом целиком: его шаг
видит игрок.
«Оставить» и «попробовать» — путь идёт шагом окна: синими сферами — сфера выбранной ступени (Desk.cheap), редким шагом,
у белого и у «оставить» — первый из шагов ответа (Desk.answer_steps); «оставить» без своего шага — шаг ядра в работе
(задание 40); условий ступени пути там нет: окно ведёт дальше — и прогулка. «Продать» — ступень пути (правило 1в брифа,
решения ведущей 05.12): путь идёт дальше, когда база достойная (не осквернён, нет строки без пользы на стоящей стороне —
Core.junk_sides; строка цели слабее той же у надетого — не стоп; база не слабее падающей), есть потенциал (potential:
верхняя оценка — строки целей сверх мест — лучше надетого) и есть шаг ядра в работе — без отсева исходов по ответу окна
(Core.steps raw: путь сам проверяет следующее состояние): дешёвый (сфера превращения, усиления,
ловля — правила price) и верный (сущность, Сфера царей, снятие очернённого, раскрытие: кость уже брошена) — всегда; на
удачу (кость, Сфера возвышения) — когда шанс САМОГО шага (pTop из Core.detail: верхняя ступень цели, с предзнаменованием
стороны, без отголосков — число окна у шага) не ниже FLOOR. Вложенных решений нет. Решения окна помнятся вместе с шагом
ядра (_STEP), у каждого — причина конца пути (why).

Счёт. Решение ядра — на каноническом предмете: найденный предмет как есть, добавленные строки по порядку записей
серединой ступени (сущность — нижним числом, как Core.after_essence: так ядро строит и свой путь — Core._path,
Core.after_item); брошенные числа — для исхода и сравнения с планкой. Решения помнятся по подписи состояния программы
(Desk.memo_sig), месту и подписи канонического предмета — между предметами, как память дешёвого пути (_CHEAP в
craftdesk.py). Белая база без своих строк считается чистой базой того же вида и уровня (Desk.white_of) — один счёт на
(слот, база, уровень предмета). Выборка — с постоянным зерном от слота, места и номера пути; зерно одно на все
предметы, планки, миры расчёта, уходящие места и состояния программы (путь номер r у всех — тот же поток случайных
чисел: разница чисел двух вопросов — разница их путей, а не шум двух выборок): всегда N_MAX путей (правило 1в:
раннего выхода нет). Ответ — память по подписи (_PATH). Память решений — одной подписи состояния программы (_purge:
первый счёт под новой подписью убирает прежние записи) и не больше STEP_MAX записей (_keep); кэши самого счёта — в
пределах (_Count._bound: пик памяти, задание 47).

Счёт может идти вне общего замка (задание 34, шаг 2): tick — функция, которую счёт зовёт перед каждым шагом каждого пути
(и вложенного); она может придержать счёт, пока замок занят (как Desk.pause у «Поиска»), и вернуть True — «прекратить»:
тогда ответа нет и в память ответов ничего не кладётся. Готовый ответ без счёта — known (тот же ключ, что у chance):
окно спрашивает его под общим замком; ответа нет — счёт уходит в поток пути. Памяти модуля — только get и присваивание:
их может очистить предел памяти (gctune.shed) посреди счёта. Сборщик мусора на время счёта выключен — только в его
границах: прежнее состояние возвращается, параллельные счёты — счётчиком под своим замком (выключение — на весь
процесс); до включения счёт убирает за собой память своего ядра и подписи предметов (craftcore._SIG)."""
import bisect
import copy
import contextlib
import gc
import hashlib
import inspect
import math
import random
import threading
import time
import types

import basepick
import craftcore
import craftdesk
import craftplan
import gamedata
import gctune

FLOOR = craftdesk.DEAR_FLOOR    # порог автора: шаг на удачу (кость, Сфера возвышения) — когда его шанс не ниже
STEPS = 16                      # шагов ядра в одном пути, не больше
N_MAX = 400                     # путей в выборке — всегда: показываемый шанс ±3,3–4 пункта (граница Уилсона 90%)
Z = 1.645                       # граница Уилсона: 90% с двух сторон
SURE, POOR = 4.0, 3.0           # та же граница для слова раньше числа (chance: over). SURE — «шанс больше порога»: число придёт следом и слова
                                # менять не должно, мимо границы оно окажется раз на десятки тысяч. POOR — «не больше»: числа за ним нет
CLEARS = 1                      # снятий очернённого в одном пути, не больше (None — сколько скажет ядро, до STEPS)
THIRDS = 3                      # решение окна — по долям ступени броска строки сущности (низ, середина, верх)
STOPS = True                    # путь кончается там же, где окно (False — как сборка 2: только шаг ядра)
PAUSE_GC = True                 # сборщик мусора на время счёта выключен (числа от этого не зависят)
DEBT = 50000                    # молодых объектов после счётов без сборок: больше — прогрев убирает их сам (debt, tidy)
DRAIN = 0.005                   # уборка счёта — частями не дольше 5 мс, между частями — tick (окно идёт)
STEP_MAX = 50000                # записей памяти решений, не больше: больше — очистка (запись ≈ 0,6 КБ)
HTOT_MAX = 3000                 # пик памяти счёта (задание 47) — кэши самого счёта, не больше: итогов героя копии Desk,
MEMO_MAX = 200000               # записей памяти ядра счёта: ответов,
MADE_MAX = 60000                # предметов, что ядро счёта собрало само (вид, откуда, каким его слышит сравнение),
NAMES_MAX = 300000              # номеров, по которым оно узнаёт предметы и строки,
SIG_MAX = 2000                  # подписей предметов (craftcore._SIG); больше — очистка в tick (это кэши: ответы те же;
                                # белые базы h79a: пик +454 МБ вместо +861, время +3%)

_PATH = {}      # (подпись состояния, слот, место, …, подпись планки, подпись предмета) -> ответ chance
_EARLY = {}     # тот же ключ -> {first, cheap, luck, least и most — границы готового числа (ahead)}: слово без числа (early, low)
_STEP = {}      # (подпись состояния, …, подпись канонического предмета) -> (шаг, None); + ('window', трети[, 'first'])
                # -> (шаг окна | None, причина конца | None)
_NOW = {'sig': None}    # подпись состояния программы последнего счёта: записи _STEP других подписей — прочь (_purge)
WHY = ('corrupted', 'places', 'base', 'potential', 'luck', 'nostep', 'clears', 'outcome', 'steps', 'level')   # причины конца
DESK_MEMO = gctune.DESK                                             # свои памяти Desk (паспорта, итоги героя)
DESK_ITEMS = ('_pp', '_bare', '_six', '_kin', '_arm')                       # из них — по самим предметам и их паспортам
DESK_SIDE = ('_CHEAP', '_DEAR', '_KEEP_FIRST')                      # памяти слова окна уровня модуля craftdesk
_PARAMS = {}    # (функция, параметр) -> есть ли он у неё: light у Desk.plain_word
_GC_LOCK = threading.Lock()
_GC = {'depth': 0, 'on': True}  # идущих счётов; был ли сборщик включён до первого из них


# --- случайность -----------------------------------------------------------------------------------------------------

def _pick(pool, rng):
    """Запись набора по весам; None — набор пуст."""
    total = sum(m['w'] for m in pool)
    x = rng.random() * total
    for m in pool:
        x -= m['w']
        if x < 0:
            return m
    return pool[-1] if pool else None


def _rolls(cat, rec):
    """Броски ступени строки с одним числом, по возрастанию: по числу на бросок игры (gamedata.rolls); None — строка не
    такая."""
    st = [x for x in rec.get('st') or () if x[1] is not None and x[2] is not None]
    if len(st) != 1 or not all(isinstance(v, (int, float)) for v in st[0][1:3]):
        return None
    return gamedata.rolls(cat, st[0][0], *sorted(st[0][1:3]))


def roll(rng, rec, cat):
    """Брошенное число строки с одним числом — любой бросок ступени, поровну (_rolls); у строки с несколькими числами —
    None: craftdesk.with_rec пишет своё число только одно, там середина ступени."""
    s = _rolls(cat, rec)
    return s[min(int(rng.random() * len(s)), len(s) - 1)] if s else None


def _third(rec, val, cat):
    """Треть ступени, куда лёг бросок строки с одним числом (0 — низ, 1 — середина, 2 — верх); без броска или у строки с
    несколькими числами — 1."""
    s = _rolls(cat, rec)
    if val is None or not s or len(s) < 2:
        return 1
    return min(THIRDS - 1, THIRDS * bisect.bisect_left(s, val) // len(s))


def _third_val(rec, t, cat):
    """Число середины трети t ступени строки с одним числом; None — строка не такая."""
    s = _rolls(cat, rec)
    return s[min(len(s) - 1, int(len(s) * (2 * t + 1) / (2.0 * THIRDS)))] if s else None


def _options(pool, n, rng):
    """Варианты раскрытия: n записей подряд по весам, выпавшее убирает свою группу (общее семейство), как
    craftplan.all_miss."""
    left, out = list(pool), []
    for _ in range(n):
        m = _pick(left, rng)
        if m is None:
            break
        out.append(m)
        fams = set(m.get('fams') or ())
        left = [x for x in left if x is not m and not (fams & set(x.get('fams') or ()))]
    return out


def _rng(seed, run):
    """Случайность пути номер run: своё зерно у каждого пути (зерно слота и места и номер) — путь всегда тот же,
    сколько бы случайных чисел ни взяли пути до него."""
    return random.Random((seed << 12) + run)


# --- предмет пути ----------------------------------------------------------------------------------------------------

def _with(core, item, rec, how, val, rarity):
    """Предмет со строкой rec: val — брошенное число (None — середина ступени; у сущности — нижнее число, как
    Core.after_essence); редкость — пути; подробная копия (advanced)."""
    if how == 'crafted' or val is not None:
        new = core.put(item, rec, how, low=True, val=val)
    else:
        new = core.put(item, rec, how)
    return None if new is None else core.turn(new, rarity)


class State:
    """Состояние пути: base — найденный предмет (без снятых и раскрытых его строк), added — добавленные пути строки
    [(запись, how, брошенное число)], rarity, item — предмет с брошенными числами."""
    __slots__ = ('base', 'added', 'rarity', 'item', '_canon', '_mid')

    def __init__(self, base, added, rarity, item):
        self.base, self.added, self.rarity, self.item, self._canon, self._mid = base, added, rarity, item, None, None

    def key(self, core, slot, key):
        """Подпись канонического предмета, не собирая его: подпись base, редкость, записи строк по порядку (с how). Строку, которой не слышит ни
        одно сравнение (Core.moot), называет её свойство, а не ступень: место и группу она занимает те же, и решение у всех её ступеней
        одно."""
        lines = tuple(sorted((core.moot(slot, key, self.base, rec) or rec['id'], how or '') for rec, how, _v in self.added))
        return craftcore.sig(self.base), self.rarity, lines

    def canon(self, core):
        """Канонический предмет для решения ядра: строки по порядку записей, серединой ступени (сущность — нижним
        числом). Собирается раз на состояние."""
        if self._canon is None:
            cur = core.turn(self.base, self.rarity)
            for rec, how, _v in sorted(self.added, key=lambda x: (x[0]['id'], x[1] or '')):
                cur = _with(core, cur, rec, how, None, self.rarity) or cur
            self._canon = cur
        return self._canon

    def thirds(self, core):
        """Трети бросков строк сущности: от броска зависит слово окна (низкий бросок — окно скажет «продать», где
        высокий ведёт дальше), решение окна помнится по ним."""
        return tuple(sorted((rec['id'], _third(rec, v, core.cat)) for rec, how, v in self.added if how == 'crafted'))

    def _rep(self, core, rec, how, v):
        return _third_val(rec, _third(rec, v, core.cat), core.cat) if how == 'crafted' else None

    def canon_mid(self, core):
        """Предмет для слова окна на промежуточном состоянии: строки по порядку записей серединой ступени, строки
        сущности — серединой своей трети броска (окно видит брошенное число; нижнее число у решения шага — в безопасную
        сторону, у стопа оно обрывало бы пути, которые окно ведёт). Собирается раз на состояние."""
        if self._mid is None:
            cur = core.turn(self.base, self.rarity)
            for rec, how, v in sorted(self.added, key=lambda x: (x[0]['id'], x[1] or '')):
                val = self._rep(core, rec, how, v)
                new = core.put(cur, rec, how, val=val) if val is not None else core.put(cur, rec, how)
                cur = core.turn(new, self.rarity) if new is not None else cur
            self._mid = cur
        return self._mid

    def early(self, core):
        """Легла ли в пути строка, до которой герой не дорос (Core.early): предмет сейчас не надеть — удачи в пути нет."""
        return any(core.early(self.base, rec) for rec, _how, _v in self.added)

    def plus(self, core, rec, how, val, rarity):
        """Состояние со строкой rec (брошенное число val). None — строку не написать."""
        new = _with(core, self.item, rec, how, val, rarity)
        return None if new is None else State(self.base, self.added + ((rec, how, val),), rarity, new)

    def rebuilt(self, core, base, added):
        """То же, без строк, которых больше нет (снятие, раскрытие): предмет — заново из base и added."""
        item = core.turn(base, self.rarity)
        for rec, how, val in added:
            item = _with(core, item, rec, how, val, self.rarity) or item
        return State(base, tuple(added), self.rarity, item)


def _open(core, item, rarity):
    """(parts, свободные стороны) предмета, будь он этой редкости."""
    p = core.parts(core.turn(item, rarity, False))
    free = craftplan.free_of(core.cat, p[1], rarity, p[2])
    return p, [s for s in craftcore.SIDES if free[s] > 0]


def _grade_lvl(core, act, name):
    """Порог уровня свойства ступени средства по её имени (правила grades): у шагов transmute и regal ядро его не
    пишет."""
    return dict((core.rule.get('grades') or {}).get(act) or ()).get(name, 0)


def _gain(core, slot, key, item, rec, new):
    """Что строка rec (уже на предмете new, своим числом) даёт предмету item — мерой ядра, как Core.line: строку, чьи
    свойства не идут ни в один стат этапа, ядро не меряет (исход 0); строка, до которой герой не дорос (Core.early), — 0."""
    if not core.reaches({x[0] for x in rec.get('st') or ()}, item.get('cls_id')) or core.early(item, rec):
        return {'cls': 0, 'value': (0,), 'amount': 0.0, 'stats': []}
    return core.gain(slot, key, new, item, parent=item)


# --- исход шага ------------------------------------------------------------------------------------------------------

def _orb(core, s0, side, lvl, rng, rarity):
    """Случайная строка сферы на свободное место (сторона side или — None — любая свободная), по весам набора."""
    p, sides = _open(core, s0.item, rarity)
    thing, page, st = p
    if side is not None:
        sides = [side] if side in sides else []
    pool = [m for x in sides for m in craftplan.pool(page, core.ilvl_of(thing), x, st['taken'], lvl)]
    while pool:
        rec = _pick(pool, rng)
        got = s0.plus(core, rec, None, roll(rng, rec, core.cat), rarity)
        if got is not None:
            return got
        pool = [m for m in pool if m is not rec]       # строку не написать — выпадет другая
    return None


def _bone(core, slot, key, s0, s, rng):
    """Кость и раскрытие: варианты стороны, у каждого — своё брошенное число; лучший по мере ядра на самом предмете."""
    if s.get('reveal'):
        i, side = craftcore.veiled_at(s0.base)
        if i is None:
            return None
        s0 = s0.rebuilt(core, craftdesk.without(core.cat, s0.base, i), s0.added)
    else:
        side = s.get('side')
    item = s0.item
    thing, page, st = core.parts(item)
    ilvl, lvl = core.ilvl_of(thing), s.get('lvl') or 0
    if side is None:
        # предзнаменования стороны нет: сторону выбирает случай — доля её набора (как у шага ядра)
        free = craftplan.free_of(core.cat, page, 'rare', st)
        sides = [x for x in craftcore.SIDES if free[x] > 0]
        if not sides:
            return None
        share = [craftplan.side_share(page, ilvl, x, st['taken'], lvl, sides) for x in sides]
        x = rng.random() * sum(share)
        side = sides[-1]
        for sd, k in zip(sides, share):
            x -= k
            if x < 0:
                side = sd
                break
    draws = craftplan.reveal_draws(core.cat, page, ilvl, side)[0]
    best = None
    got = _options(craftplan.pool(page, ilvl, side, st['taken'], lvl, craftplan.reveal_part(page)), draws, rng)
    # строку не по уровню герою (Core.early) берут, только когда других вариантов нет: предмет с ней сейчас не надеть
    for rec in sorted(got, key=lambda m: core.early(item, m)):
        val = roll(rng, rec, core.cat)
        new = _with(core, item, rec, 'desecrated', val, 'rare')
        if new is None:
            continue
        g = _gain(core, slot, key, item, rec, new)
        if best is None or core.better(g, best[1]):
            best = (rec, g, val, new)
    if best is None:
        return None
    rec, _g, val, new = best
    return State(s0.base, s0.added + ((rec, 'desecrated', val),), 'rare', new)


def _emotion(core, s0, s, rng):
    """Жидкая эмоция (Core._emotion_steps): строка — одна из строк эмоции на этой базе поровну (Core.emotions_of), уходит
    одно из свойств её стороны поровну (Core.emotion_outcomes: сторона занята целиком — иначе исход не известен и шага у
    ядра нет); число строки — бросок ступени."""
    p = core.parts(s0.item)
    if not p:
        return None
    lines = core.emotions_of(p[1], p[2]).get((s.get('tool') or [None])[0]) or []
    if not lines:
        return None
    rec = lines[min(int(rng.random() * len(lines)), len(lines) - 1)]
    gen = 'prefix' if rec.get('side') == 'P' else 'suffix'
    mods = s0.item.get('mods') or ()
    side = [i for i, m in enumerate(mods) if m.get('kind') == 'explicit' and m.get('gen') == gen]
    if not side:
        return None
    i = side[min(int(rng.random() * len(side)), len(side) - 1)]
    n = len(s0.base.get('mods') or ())
    if i < n:
        rest = s0.rebuilt(core, craftdesk.without(core.cat, s0.base, i), s0.added)
    else:
        rest = s0.rebuilt(core, s0.base, s0.added[:i - n] + s0.added[i - n + 1:])
    return rest.plus(core, rec, 'crafted', roll(rng, rec, core.cat), 'rare')


def _clear(core, s0):
    """Снятие очернённой строки (Предзнаменование света и Сфера отмены): первая очернённая строка предмета уходит."""
    if any(m.get('how') == 'desecrated' for m in s0.base.get('mods') or ()):
        i = next(n for n, m in enumerate(s0.base['mods']) if m.get('how') == 'desecrated')
        return s0.rebuilt(core, craftdesk.without(core.cat, s0.base, i), s0.added)
    k = next((n for n, x in enumerate(s0.added) if x[1] == 'desecrated'), None)
    return None if k is None else s0.rebuilt(core, s0.base, s0.added[:k] + s0.added[k + 1:])


def _play(core, slot, key, s0, s, rng):
    """Исход шага ядра s из состояния s0: (состояние | None — исхода нет, на удачу ли шаг)."""
    act = s['act']
    if act == 'essence':
        return s0.plus(core, s['rec'], 'crafted', roll(rng, s['rec'], core.cat), 'rare'), False
    if act == 'clear':
        return _clear(core, s0), False
    if act == 'emotion':
        return _emotion(core, s0, s, rng), not s.get('sure')
    if act in ('transmute', 'catch'):
        # белый: строка Сферы превращения — из всего набора; у ловли вторую сферу ядро назовёт на синем само
        return _orb(core, s0, None, _grade_lvl(core, 'transmute', s['tool'][0]), rng, 'magic'), True
    if act == 'augment':
        _p, sides = _open(core, s0.item, 'magic')
        return _orb(core, s0, s.get('side') if len(sides) == 1 else None, s.get('lvl') or 0, rng, 'magic'), True
    if act == 'regal':
        return _orb(core, s0, None, _grade_lvl(core, 'regal', s['tool'][0]), rng, 'rare'), True
    if act == 'exalt':
        _p, sides = _open(core, s0.item, 'rare')
        side = s.get('side') if (s['tool'][1:2] and s['tool'][1]) or len(sides) == 1 else None
        return _orb(core, s0, side, s.get('lvl') or 0, rng, 'rare'), True
    if act == 'bone':
        if s.get('unknown') or (s.get('lord') and s.get('best') is None):
            return None, True               # строки владык без весов: исход не разыграть — путь кончен
        if s.get('lord'):
            return s0.plus(core, s['best'], 'desecrated', roll(rng, s['best'], core.cat), 'rare'), True
        return _bone(core, slot, key, s0, s, rng), True
    return None, False


# --- шаг ядра --------------------------------------------------------------------------------------------------------

def _slim(core, s):
    """Что нужно розыгрышу от шага ядра (память решений держит только это)."""
    if s is None:
        return None
    out = {k: s.get(k) for k in ('act', 'side', 'tool', 'lvl', 'reveal', 'index', 'lord', 'unknown', 'certain', 'rec')}
    if s.get('act') == 'emotion':
        out['sure'] = s.get('sure')         # эмоция: все исходы удачны — верный шаг, иначе — на удачу (step_kind)
    if s.get('lord'):
        best = None
        for rec, g in s.get('aim') or ():
            if g.get('new') is not None and (best is None or core.better(g, best[1])):
                best = (rec, g)
        out['best'] = best[0] if best else None
    return out


def step_of(core, slot, key, item, bar):
    """Шаг ядра предмету в работе (Core.steps in_work, Core.pick) — как его называет ядро; для пути — без отсева исходов
    по ответу окна (raw=True, решение ведущей 05.12: отсев писался для окна без пути, путь сам проверяет следующее
    состояние). None — шага нет."""
    p = core.parts(item)
    if not p:
        return None
    return core.pick(core.steps(slot, key, item, bar, True, raw=True), p[0]['rarity'])


def _core_slim(core, slot, key, item, full):
    """Шаг ядра full предмету item для памяти решений (_slim); у шага на удачу (step_kind luck) — и шанс самого шага:
    pTop из Core.detail (верхняя ступень цели, с предзнаменованием стороны, без отголосков — то число, что окно пишет у
    шага)."""
    slim = _slim(core, full)
    if slim is not None and step_kind(core, slim) == 'luck':
        slim['pTop'] = core.detail(dict(full), slot, key, item).get('pTop', full.get('p'))
    return slim


def _decide(core, slot, key, s0, bar, mkey):
    """Запись памяти решений состояния пути: (ключ, (шаг ядра на его каноническом предмете, решение окна | None — не
    спрашивали)). Только get и присваивание: память может очиститься посреди счёта — тогда запись считается заново."""
    k = mkey + (s0.key(core, slot, key),)
    got = _STEP.get(k)
    if got is None:
        canon = s0.canon(core)
        got = (_core_slim(core, slot, key, canon, step_of(core, slot, key, canon, bar)), None)
        _keep(k, got)
    return k, got


def _keep(k, v):
    """Запись в память решений; записей больше STEP_MAX — сначала очистка (только присваивание и clear: память может
    очистить и предел памяти программы, gctune.shed)."""
    if len(_STEP) > STEP_MAX:
        _STEP.clear()
    _STEP[k] = v


def _purge(sig):
    """Счёт под подписью состояния программы sig (Desk.memo_sig — первое в ключе памяти решений): записи прежних
    подписей больше не встретятся (решения зависят от состояния) — убрать их, раз на смену подписи. У меры окна
    (Desk.as_found) подпись — пара, состояние — первая из неё: решения других мер того же состояния остаются. Только get и
    pop."""
    of = lambda s: s[0] if isinstance(s, tuple) else s      # noqa: E731
    if _NOW['sig'] == of(sig):
        return
    _NOW['sig'] = of(sig)
    for k in [k for k in list(_STEP) if of(k[0]) != of(sig)]:
        _STEP.pop(k, None)


def next_step(core, slot, key, s0, bar, mkey, clears, ctx=None, first=False):
    """Продолжается ли путь из состояния s0 и каким шагом — одно правило на весь модуль. Без счёта (ctx) — шаг ядра
    предмету в работе (на каноническом предмете, из памяти решений). В счёте — шаг, которым повело бы окно (_window):
    слово окна и ступень пути; first — первое состояние пути: его шаг видит игрок — там слово окна целиком, на остальных
    — лёгкий режим (word). Снятий очернённого в пути уже CLEARS — дальше игрок не снимает, путь кончен. None — путь
    кончен (почему — _next)."""
    return _next(core, slot, key, s0, bar, mkey, clears, ctx, first)[0]


def _next(core, slot, key, s0, bar, mkey, clears, ctx=None, first=False):
    """next_step с причиной конца: (шаг | None, причина | None); причины — WHY: corrupted, places, base (условие 3),
    potential, luck, nostep (_window), clears — снятий в пути уже CLEARS."""
    if ctx is not None and STOPS:
        vk = mkey + (s0.key(core, slot, key), 'window', s0.thirds(core)) + (('first',) if first else ())
        w = _STEP.get(vk)
        if w is None:
            w = _window(ctx, slot, key, s0, bar, mkey, first)
            _keep(vk, w)
        s, why = w
    else:
        s = _decide(core, slot, key, s0, bar, mkey)[1][0]
        why = None if s is not None else 'nostep'
    if s is not None and s['act'] == 'clear' and CLEARS is not None and clears >= CLEARS:
        return None, 'clears'
    return s, why


def _walk(core, slot, key, start, bar, mkey, rng, log=None, ctx=None):
    """Один путь: (успех, шагов на удачу). log — список, куда писать ходы (trace; у последнего хода неудачи — why,
    причина конца); ctx — счёт (стопы окна; tick — перед каждым шагом)."""
    cur, luck, clears = start, 0, 0
    for n in range(STEPS):
        if ctx is not None:
            ctx.check()             # tick перед каждым шагом (и перед путём — его первый): ход окну
        s, why = _next(core, slot, key, cur, bar, mkey, clears, ctx, n == 0)
        if s is None:
            if log is not None:
                log.append({'step': None, 'why': why, 'canon': cur.canon(core), 'mid': cur.canon_mid(core),
                            'item': None, 'vs': None})
            return False, luck
        new, lucky = _play(core, slot, key, cur, s, rng)
        luck += lucky
        clears += s['act'] == 'clear'
        if new is None:
            if log is not None:
                log.append({'step': s, 'why': 'outcome', 'canon': cur.canon(core), 'item': None, 'vs': None})
            return False, luck
        early = new.early(core)
        vs = None if early else core.versus(slot, key, new.item, bar)
        won = vs == 'better' and core.won(slot, key, new.item, bar)
        if log is not None:
            log.append(dict({'step': s, 'canon': cur.canon(core), 'item': new.item, 'vs': vs}, **({'why': 'level'} if early else {})))
        if early:
            return False, luck
        cur = new
        if vs == 'better':
            return won, luck            # лучше надетого, а сфер не стоит: его уже носят — путь кончен, и не удачей
    if log is not None:
        log.append({'step': None, 'why': 'steps', 'canon': cur.canon(core), 'mid': cur.canon_mid(core), 'item': None,
                    'vs': None})
    return False, luck


# --- слово окна на промежуточном состоянии ---------------------------------------------------------------------------

def word(ctx, slot, key, item, light=False):
    """Слово окна предмету — лестница без ступени пути (Desk.plain_word, когда она есть; иначе Desk.hold_word: сегодня
    ступени пути в нём нет) на Desk счёта: копия Desk с ядром счёта (как Desk.for_gone) — память ядра окна не растёт.
    light — промежуточное состояние пути: лёгкий режим слова, Desk.plain_word(..., light=True), когда он есть (решение
    ведущей 05.12 о времени: то же слово и тот же следующий шаг, без точного шанса там, где пути нужен только ответ
    «есть ли удача»); нет его — слово целиком. Из слова путь берёт: kind, dear, white, cheap (white, grade — tool, lvl)
    и шаги ответа (Desk.answer_steps с этим словом) — window_step."""
    d = ctx.desk
    fn = getattr(d, 'plain_word', None)
    if fn is None:
        return d.hold_word(slot, key, item)
    if light and _takes(fn, 'light'):
        return fn(slot, key, item, light=True)
    return fn(slot, key, item)


def _takes(fn, name):
    """Есть ли у функции параметр name — лёгкий режим слова окна (light у Desk.plain_word); по функции, из памяти _PARAMS."""
    f = getattr(fn, '__func__', fn)
    got = _PARAMS.get((f, name))
    if got is None:
        try:
            got = name in inspect.signature(f).parameters
        except (TypeError, ValueError):
            got = False
        _PARAMS[(f, name)] = got
    return got


def cond3_why(core, slot, key, item):
    """Достойная база — пункт 2 правила 1в (решение ведущей 05.12): None — выполнено; иначе причина: corrupted —
    осквернён; places — лишняя строка: строка без пользы на стоящей стороне (Desk.spoilt; строка цели слабее той же
    у надетого — не стоп: дальше решают потенциал и итоговое сравнение); base — база слабее падающей
    (Desk.weak_base)."""
    if item.get('corrupted'):
        return 'corrupted'
    if core.d.spoilt(slot, key, item):
        return 'places'
    if core.d.weak_base(slot, key, item, core.sure(slot, key, item)[0] or item) is not None:
        return 'base'
    return None


def cond3(core, slot, key, item):
    """Условие 3 брифа шага 2 выполнено (cond3_why)."""
    return cond3_why(core, slot, key, item) is None


def cheap_step(core, s):
    """Дешёвый ли шаг (правила price: сфера превращения, усиления, ловля)."""
    return s is not None and craftcore.price_of(core.rule, s['act']) == 'cheap'


def step_kind(core, s):
    """Вид шага для ступени пути (правило 1в): cheap — дешёвый (правила price); luck — тратит кость или Сферу
    возвышения на удачу (порог — шанс самого шага, pTop); sure — остальные: сущность, Сфера царей, снятие очернённого,
    раскрытие (кость уже брошена — шаг ничего не стоит). None — шага нет."""
    if s is None:
        return None
    if cheap_step(core, s):
        return 'cheap'
    if s['act'] == 'exalt' or (s['act'] == 'bone' and not s.get('reveal')) or (s['act'] == 'emotion' and not s.get('sure')):
        return 'luck'
    return 'sure'


_top = craftcore.top_of


def potential(core, slot, key, item, bar):
    """Пункт 3 правила 1в — потенциал, оценка сверху (решение ведущей 05.12): на каждой стороне с k свободными местами
    (очернённая строка — тоже место: её снимают или раскрывают) для каждого свойства игры, что идёт в стат этапа
    (core.reaches), — k лучших родов по нему (старшая ступень по уровню предмета, верх броска; строки владык и, у белого и
    синего, сущностей — тоже; род — один раз); объединение — на предмет сверх мест. Лучше планки bar (Core.versus)?
    Каждое свойство у такого предмета не меньше, чем у любого заполнения мест, сравнение растёт со статами: «не лучше» —
    лучше планки предмет не станет ничем (на шанс пути это не влияет: из такого состояния удачи нет и так). Нет планки —
    True."""
    if bar is None:
        return True
    p = core.parts(item)
    if not p:
        return False
    thing, page, st = p
    ilvl = core.ilvl_of(thing)
    # мест на сторону у жёлтого — место класса и строки «+1 допустимых свойств» (craftplan.room, state more)
    room = {s: craftplan.room(core.cat, page, 'rare') + (st.get('more') or {}).get(s, 0) for s in craftcore.SIDES}
    stay = [m for m in st['mods'] if m.get('how') != 'desecrated']
    taken = frozenset(f for m in stay for f in m.get('fams') or ())
    ess = (core.essences(item, page, st) if thing.get('rarity') in ('normal', 'magic') else [])
    chosen = {}
    for side in craftcore.SIDES:
        k = room[side] - sum(1 for m in stay if m.get('side') == side)
        if k <= 0:
            continue
        recs = [(m, None) for m in craftplan.pool(page, ilvl, side, taken, 0) if not core.early(item, m)]
        recs += [(m, 'desecrated') for m in craftplan.desecration_lines(page, ilvl, side, taken) if not core.early(item, m)]
        recs += [(m, 'crafted') for m in ess if m.get('side') == side and not taken & set(m.get('fams') or ())]
        best = {}                       # (свойство игры, род) -> (величина, запись, how)
        for m, how in recs:
            fam = tuple(m.get('fams') or ()) or ('id', m.get('id'))
            for sid, lo, hi in m.get('st') or ():
                if lo is not None and hi is not None and core.reaches((sid,), item.get('cls_id')):
                    v = abs(_top(lo, hi))
                    got = best.get((sid, fam))
                    if got is None or v > got[0]:
                        best[(sid, fam)] = (v, m, how)
        by_sid = {}
        for (sid, _fam), x in best.items():
            by_sid.setdefault(sid, []).append(x)
        for xs in by_sid.values():
            for _v, m, how in sorted(xs, key=lambda x: -x[0])[:k]:
                chosen[(side, m.get('id'), how)] = (m, how)
    cur = core.bared(slot, key, item)
    for (_side, _id, _how), (m, how) in sorted(chosen.items(), key=lambda x: (x[0][0], str(x[0][1]), str(x[0][2]))):
        new = core.put(cur, core.topped(m), how)
        if new is not None:
            cur = core.turn(new, 'rare')
    return core.won(slot, key, cur, bar)


def window_step(ctx, slot, key, item, h):
    """Шаг, которым ведёт окно словом h («оставить», «попробовать»), — для розыгрыша: синими сферами — сфера
    выбранной ступени (Desk.cheap: у белого — Сфера превращения, у синего с одной строкой — Сфера усиления); редким
    шагом, у белого и у «оставить» — первый из шагов ответа (Desk.answer_steps). None — своего шага у окна нет."""
    if h['kind'] == 'try' and not h.get('dear') and not h.get('white'):
        cheap = h.get('cheap') or {}
        g = cheap.get('grade') or {}
        if not g.get('tool'):
            return None
        if cheap.get('white'):
            return {'act': 'transmute', 'tool': (g['tool'],)}
        return {'act': 'augment', 'tool': (g['tool'],), 'lvl': g.get('lvl') or 0}
    steps = ctx.desk.answer_steps(slot, key, item, h) if hasattr(ctx.desk, 'answer_steps') else []
    if not steps:
        return None
    s = steps[0][0]
    if s.get('act') == 'transmute' and not s.get('tool'):
        return {'act': 'transmute', 'tool': (None,)}       # верный путь белого: сфера без ступени, строка — любая
    return _slim(ctx.core, s)


def _window(ctx, slot, key, s0, bar, mkey, first):
    """Каким шагом повело бы окно с состояния s0 (слово на State.canon_mid): (шаг | None — путь кончен, причина конца |
    None). «Оставить», «попробовать» — шагом окна, без условий ступени пути (окно ведёт дальше — и прогулка); «оставить»
    без своего шага — шагом ядра в работе (задание 40). «Продать» — ступень пути (правило 1в): база достойная
    (cond3_why), есть потенциал (potential), есть шаг ядра в работе; дешёвый и верный — всегда, на удачу — когда шанс
    самого шага (pTop) не ниже FLOOR (step_kind). first — первое состояние счёта: его шаг видит игрок — слово окна
    целиком; на остальных — лёгкий режим (word)."""
    core = ctx.core
    item = s0.canon_mid(core)
    h = word(ctx, slot, key, item, light=not first)
    if h['kind'] in ('keep', 'try'):
        ws = window_step(ctx, slot, key, item, h)
        if ws is None and h['kind'] == 'keep':
            ws = _decide(core, slot, key, s0, bar, mkey)[1][0]
        return ws, (None if ws is not None else 'nostep')
    why = cond3_why(core, slot, key, item)
    if why is not None:
        return None, why
    if not potential(core, slot, key, item, bar):
        return None, 'potential'
    s = _decide(core, slot, key, s0, bar, mkey)[1][0]          # шаг ядра — только там, где он нужен
    if s is None:
        return None, 'nostep'
    if step_kind(core, s) == 'luck' and (s.get('pTop') or 0.0) < FLOOR - 1e-9:
        return None, 'luck'
    return s, None


# --- выборка ---------------------------------------------------------------------------------------------------------

def bounds(wins, n, z=None):
    """Граница Уилсона доли wins / n (z, по умолчанию Z): (нижняя, верхняя)."""
    if not n:
        return 0.0, 1.0
    z = Z if z is None else z
    p, z2 = wins / float(n), z * z
    den = 1 + z2 / n
    mid = (p + z2 / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / den
    return max(0.0, mid - half), min(1.0, mid + half)


def ahead(wins, r, n):
    """Каким выйдет готовое число — доля удач всей выборки из n путей, — когда пройдены r из них и удач wins: (не меньше — SURE, не больше — POOR).
    Чем меньше путей осталось, тем оно вернее: выборка без возврата, её граница — та же, а пройденных путей будто в (n − 1) / (n − r) раз больше."""
    k = (n - 1.0) / (n - r)
    return max(wins / float(n), bounds(wins * k, r * k, SURE)[0]), min((wins + n - r) / float(n), bounds(wins * k, r * k, POOR)[1])


def _keys(core, slot, key, item, bar):
    """(ключ памяти решений, ключ ответа, зерно): подпись состояния программы, слот, место, уходящие места, мир расчёта,
    подпись планки; у ответа — и подпись предмета. Зерно — только от слота и места (сборка 8): одно на все предметы,
    планки, миры расчёта, уходящие места и подписи состояния — разница их чисел — разница путей, а не шум выборок."""
    world = tuple(sorted((k, craftcore.sig(v)) for k, v in (core.world or {}).items()))
    bar_sig = craftcore.sig(bar) if bar is not None else None
    mkey = (core.d.memo_sig(), slot, key, tuple(core.gone or ()), world, bar_sig)
    pkey = mkey + (craftcore.sig(item),)
    seed = int(hashlib.md5(repr((slot, key)).encode('utf-8')).hexdigest()[:16], 16)
    return mkey, pkey, seed


class _Stop(Exception):
    """tick велела прекратить счёт."""


class _Count:
    """Один счёт: ядро счёта (тот же Desk, те же взятые узлы, мир расчёта и уходящие места — ответы те же, — но своя
    память: тысячи состояний пути не остаются в памяти ядра окна), Desk слова окна (копия Desk с этим ядром), tick."""
    __slots__ = ('core', 'memo', 'desk', 'tick', 'had')

    def __init__(self, core, tick=None):
        self.memo = {}
        taken = [n.get('id') for n in core.voided.values()]
        # копия Desk со своими памятями паспортов и итогов героя: и ядро счёта, и слово окна меряют через неё —
        # насчитанное счётом уходит вместе с ним (не оседает в памятях Desk окна)
        self.desk = copy.copy(core.d)
        # без ссылок на ядра Desk окна: копии (gctune.COPIES), ядро мира после «Нужд» и общая память ядер — заново, от копии
        self.desk._rows, self.desk._gone, self.desk._gauges, self.desk._seats, self.desk._elder = {}, {}, {}, {}, {}
        self.desk._core_after, self.desk._memo, self.desk._core_kept = None, None, {}
        # меры ядра (Desk.prep: паспорт, итоги героя) — методами копии: иначе ядро счёта мерило бы памятями Desk окна
        self.desk.prep = {k: (getattr(self.desk, v.__name__) if isinstance(v, types.MethodType) and v.__self__ is core.d
                              else v) for k, v in (core.d.prep or {}).items()}
        for name in DESK_MEMO:
            if isinstance(getattr(self.desk, name, None), dict):
                setattr(self.desk, name, {})
        self.core = craftcore.Core(self.desk, taken, memo=self.memo, world=core.world, gone=core.gone)
        self.core.brief = True
        self.desk.core = self.core
        self.tick = tick
        # памяти слова окна уровня модуля (craftdesk): что в них положит счёт (промежуточные состояния пути — окну они
        # больше не встретятся), он и уберёт — иначе после включения сборщика их обходила бы полная сборка
        self.had = {name: set(getattr(craftdesk, name)) for name in DESK_SIDE
                    if isinstance(getattr(craftdesk, name, None), dict)}

    def check(self):
        """Перед каждым шагом пути: пределы кэшей самого счёта (_bound), потом tick."""
        self._bound()
        if self.tick is not None and self.tick():
            raise _Stop()

    def _bound(self):
        """Пик памяти счёта (задание 47): итоги героя копии Desk (больше HTOT_MAX), память ядра счёта — ответы (больше MEMO_MAX
        записей) и собранные им предметы (craftcore.ITEMS; больше MADE_MAX) — и подписи предметов (больше SIG_MAX) — очистка. Это
        кэши: ответы те же; их значения не трогаем — бывают общими (как в dispose)."""
        trim(self.desk, ('_htot',))
        subs = [('made' if k in craftcore.ITEMS else 'names' if k in craftcore.NAMES else None, m)
                for top in self.memo.values() if isinstance(top, dict) for k, m in top.items() if isinstance(m, dict)]
        for kind, most in ((None, MEMO_MAX), ('made', MADE_MAX), ('names', NAMES_MAX)):
            some = [m for of, m in subs if of == kind]
            if sum(len(m) for m in some) > most:
                if kind == 'made':      # паспорта и итоги сторон держали бы ушедшие предметы
                    some += [getattr(self.desk, name) for name in DESK_ITEMS] + [self.core._parts] + [
                        p['slot'] for p in (self.core.prep, self.core.prep_seen)]
                for m in some:
                    m.clear()
        if len(craftcore._SIG) > SIG_MAX:
            craftcore._SIG.clear()

    def dispose(self):
        """Убрать за собой до включения сборщика: кэши ядра счёта (словари только этого счёта; их значения не трогаем —
        предметы и ответы бывают общими с Desk) и подписи предметов (craftcore._SIG держит предметы прогулок) — уходят
        сразу, счётом ссылок, сборщику их обходить не придётся. Частями (_drain), между частями — tick: уборка белой
        базы — сотни миллисекунд под интерпретатором, окно в это время шло бы только после неё."""
        tick = self.tick
        pause = (lambda: tick()) if tick is not None else None     # «прекратить» в уборке ничего не значит
        for name in gctune.SHARED:
            setattr(self.desk, name, {})        # эта память — и того Desk, от которого счёт взят: её убирать ему
        # всё, что растёт у этой копии Desk, её ядра и его короткого счёта (Core._twin). Значения (предметы, ответы) не трогаем — бывают общими
        release(self.desk, pause)
        # Desk и ядро держат друг друга: разомкнуть — и они уйдут сейчас, а не полной уборкой
        self.desk.core, self.desk.prep = None, {}
        for name, had in self.had.items():
            m = getattr(craftdesk, name)
            for k in [k for k in list(m) if k not in had]:
                m.pop(k, None)
        self.had = {}
        self.core = self.desk = self.tick = None
        _drain(craftcore._SIG, pause)


def _drain(m, pause):
    """Очистить словарь m частями, каждая — не дольше DRAIN (и не меньше 64 записей); между частями — pause (tick
    счёта: поток пути отдаёт ход окну). Уходят только ссылки — значения освобождает счёт ссылок, как при clear."""
    while m:
        t0 = time.perf_counter()
        while True:                         # часть — хотя бы 64 записи: уборка идёт при любом DRAIN
            try:
                for _i in range(64):
                    m.popitem()
            except KeyError:
                return
            if time.perf_counter() - t0 >= DRAIN:
                break
        if m and pause is not None:
            pause()


def _gc_pause():
    """Сборщик мусора на время счёта (решение ведущей к заданию 37: только в границах счёта): первый из идущих счётов
    запоминает прежнее состояние и выключает; параллельные счёты (поток окна и поток счёта) — счётчиком под своим
    замком; вложенные решения порога идут внутри своего счёта и сборщик не трогают."""
    with _GC_LOCK:
        if _GC['depth'] == 0:
            _GC['on'] = gc.isenabled()
            if PAUSE_GC:
                gc.disable()
        _GC['depth'] += 1


def _gc_resume():
    """Последний из идущих счётов убирает молодое поколение (там только объекты, созданные, пока сборщик стоял, — у
    ядра и у набора сфер есть вложенные функции, что ссылаются сами на себя, craftcore.Core.order_key и
    craftplan.all_miss: за долгий счёт их циклов — десятки тысяч; без этого их обходила бы первая полная сборка после
    включения) и возвращает сборщику прежнее состояние (был выключен до нас — не включает)."""
    with _GC_LOCK:
        _GC['depth'] -= 1
        if _GC['depth'] == 0:
            if PAUSE_GC:
                gc.collect(0)
            if _GC['on'] and not gc.isenabled():
                gc.enable()


@contextlib.contextmanager
def quiet():
    """Без сборок мусора, как у счёта пути (_gc_pause): так идут и слова прогрева строк «под крафт» (App._warm_run) — полная
    сборка, до секунды, пришлась бы на ответ окна."""
    _gc_pause()
    try:
        yield
    finally:
        _gc_resume()


def debt():
    """Много ли молодых объектов оставили счёты без сборок (quiet, _gc_pause): больше DEBT — первая же сборка после них
    долгая, и ждёт её тот, кто создаёт объекты следующим. Идёт счёт (сборщик выключен) — False."""
    return gc.isenabled() and sum(len(gc.get_objects(generation=g)) for g in (0, 1)) > DEBT


def tidy():
    """Отдать этот долг полной уборкой. Идёт счёт (сборщик выключен) — ничего."""
    if gc.isenabled():
        gc.collect()


def release(desk, pause=None):
    """Desk прошлого состояния больше не нужен: все его растущие памяти (gctune.memories) уходят счётом ссылок, частями (_drain), между
    частями — pause; прервёт счёт pause — остальное в другой раз. Иначе их разом разбирала бы полная уборка: сотни тысяч объектов, до
    секунды."""
    for m in gctune.memories(desk):
        _drain(m, pause)


def undo(desk, pause=None):
    """Desk отслужил, и больше его никто не спросит: сначала его памяти (release), потом он сам с ядрами и копиями. Друг друга они держат десятком
    ссылок, и без этого их разобрала бы только уборка по всей памяти, а её ждать часами (lagwatch). Сам Desk — последним: прервёт pause — в другой
    раз найдётся и остальное."""
    release(desk, pause)
    t0 = time.perf_counter()
    for x in gctune.cores(desk) + gctune.family(desk)[::-1]:
        vars(x).clear()
        if pause is not None and time.perf_counter() - t0 >= DRAIN:
            pause()
            t0 = time.perf_counter()


def trim(desk, names=DESK_MEMO):
    """Свои памяти Desk (names), что растут с каждым предметом счёта, — не больше HTOT_MAX записей каждая, больше — очистка на
    месте (это кэши: ответы те же, как у gctune.shed). У счёта пути — итоги героя перед каждым шагом (_Count._bound), у строки
    «искать» — все после неё (App._seek_run)."""
    for name in names:
        m = getattr(desk, name, None)
        if isinstance(m, dict) and len(m) > HTOT_MAX:
            m.clear()


def busy():
    """Идёт ли сейчас счёт пути (в любом потоке)."""
    return _GC['depth'] > 0


def plain_white(core, item):
    """Белая база без своих строк — чистая база того же вида и уровня предмета (Desk.white_of: собственное свойство —
    нижним числом): один счёт на (слот, база, уровень предмета), у меры окна (Desk.for_found) — и на число ячеек для
    оберегов у пояса: окно их считает. Иначе — сам предмет."""
    if (not item or item.get('rarity') != 'normal' or item.get('corrupted')
            or any(m.get('kind') == 'explicit' for m in item.get('mods') or ())):
        return item
    cells = core.d.charm_slots(item) if getattr(core.d, 'gauge', None) else None
    white = core.d.white_of(basepick.of_item(core.cat, item), item.get('ilvl') or core.d.ilvl, cells)
    return dict(white, advanced=True) if white is not None else item


def _ask(core, slot, key, item, bar):
    """Общее начало chance и known — одно место ключа: (предмет счёта — plain_white, ключ решений, ключ ответа, зерно,
    готовый ответ из памяти ответов _PATH | None)."""
    item = plain_white(core, item)
    mkey, pkey, seed = _keys(core, slot, key, item, bar)
    return item, mkey, pkey, seed, _PATH.get(pkey)


def _told(step):
    """Строки «было → стало» исходов шага и шага за ним (craftcore.full_of) — сразу: ответ живёт дольше счёта, а отложенные держали бы его ядро и
    Desk."""
    while step:
        for _rec, g in step.get('aim') or ():
            if g.get('full') is not None:
                craftcore.full_of(g)
                g['full'] = None
        step = step.get('then')


def known(core, slot, key, item, bar):
    """Готовый ответ пути без счёта (крючок окна): тот же ответ, что вернул бы chance(core, slot, key, item, bar), если
    он уже посчитан и лежит в памяти ответов (_PATH); иначе None. Ключ — тот же, что у chance (_ask). Путей не считает,
    в памяти пути (_PATH, _STEP), ядра и Desk окна не пишет — годится под общим замком: ответа нет — окно показывает
    «СЧИТАЮ», счёт идёт в потоке пути (chance с tick), по готовности окно спрашивает снова. Счёт, остановленный tick,
    ответа не кладёт — known после него None; память ответов, очищенная своим пределом, — тоже None. Подписи ключа — те
    же, что у chance (craftcore.sig, Desk.memo_sig, Desk.white_of): их кэши — те же записи, что сделал бы chance на этом
    предмете (craftcore._SIG чистит каждый счёт)."""
    got = _ask(core, slot, key, item, bar)[4]
    return dict(got) if got is not None else None


def early(core, slot, key, item, bar, over):
    """Слово пути, чьё число ещё считается: {first — первый шаг, cheap, luck — пока, p: None}, когда шанс уже наверняка больше over
    (chance с over); None — этого не известно. Как known: без счёта, годится под общим замком."""
    got = _EARLY.get(_ask(core, slot, key, item, bar)[2])
    return dict(got, p=None) if got is not None and got['least'] > over + craftdesk.EPS else None


def low(core, slot, key, item, bar, over):
    """Числа ещё нет, но шанс уже наверняка не больше over (chance с over): пути, что чего-то стоит, у предмета нет. Как known:
    без счёта, годится под общим замком."""
    got = _EARLY.get(_ask(core, slot, key, item, bar)[2])
    return got is not None and got['most'] <= over + craftdesk.EPS


def chance(core, slot, key, item, bar, tick=None, over=None):
    """Шанс пути найденного предмета item к «лучше планки» bar — надетого как есть (удача пути — «НАДЕТЬ» окна;
    «улучшение против улучшения» — в словах окна по дороге, не в планке; None — слот пуст) шагами окна. {p — шанс (доля
    удачных путей), n — путей в выборке, wins — удачных, lo, hi — граница Уилсона шанса (Z), luck — шагов на удачу в
    пути в среднем, luckWin — то же у удачных (None — их нет), first — первый шаг пути — шаг окна на этом состоянии (шаг
    ядра — с Core.detail; сфера дешёвого пути окна — {act, tool, lvl}; cheap — дешёвый ли он; None — шага нет), cheap —
    дешёвый ли первый шаг, why — почему путь не начался (first None: причина из WHY; иначе None)}. Выборка — всегда
    N_MAX путей (правило 1в). Предмет уже лучше планки — p 1, путей 0. Память — по подписи (_PATH). tick — зовётся до
    первого шага и перед каждым шагом каждого пути; вернула True — счёт прекращён: None, в памяти ответов ничего
    (решения ядра и окна в памяти решений _STEP — те же, что при полном счёте, — остаются). over — хватит и слова без числа:
    счёт кончается, как только шанс наверняка больше over (больше нуля — с первой удачи) или наверняка не больше, — {…, p: None}, оно
    ждёт в early и low; полный счёт потом берёт решения готовыми."""
    item, mkey, pkey, seed, got = _ask(core, slot, key, item, bar)
    if got is not None:
        return dict(got)
    _purge(mkey[0])
    ctx = None
    _gc_pause()
    try:
        ctx = _Count(core, tick)
        out = _chance(ctx, slot, key, item, bar, mkey, seed, over)
        _told(out['first'])
    except _Stop:
        out = None
    finally:
        if ctx is not None:
            ctx.dispose()
        _gc_resume()
    if out is None:
        return None
    to = _PATH if out['p'] is not None else _EARLY
    if len(to) > 256:
        to.clear()                  # у ответа — первый шаг ядра с целями (слова окна): память держит немного
    if out['p'] is None and pkey in to:         # о другом пороге уже спрашивали: верно и то, и другое
        out = dict(out, least=max(out['least'], to[pkey]['least']), most=min(out['most'], to[pkey]['most']))
    to[pkey] = out
    return dict(out)


def _chance(ctx, slot, key, item, bar, mkey, seed, over=None):
    core = ctx.core
    ctx.check()
    start = dict(item, advanced=True)
    out = {'p': 0.0, 'n': 0, 'wins': 0, 'lo': 0.0, 'hi': 0.0, 'luck': 0.0, 'luckWin': None, 'first': None,
           'cheap': None, 'why': None}
    if core.versus(slot, key, start, bar) == 'better':
        out.update(p=1.0, lo=1.0, hi=1.0)
        return out
    s0 = State(start, (), start.get('rarity'), start)
    with core.whole():
        full = step_of(core, slot, key, start, bar)         # его видит игрок: сведения шага — о самих предметах
    _STEP.setdefault(mkey + (s0.key(core, slot, key),), (_core_slim(core, slot, key, start, full), None))
    if STOPS:
        first, why = _next(core, slot, key, s0, bar, mkey, 0, ctx, True)
    else:
        first, why = _slim(core, full), (None if full is not None else 'nostep')
    if first is None:
        out['why'] = why
        return out
    same = full is not None and (full['act'], full.get('side'), tuple(full.get('tool') or ())) == \
        (first['act'], first.get('side'), tuple(first.get('tool') or ()))
    cheap = cheap_step(core, first)
    out['first'] = dict(core.detail(dict(full), slot, key, start) if same else first, cheap=cheap)
    out['cheap'] = cheap
    wins = luck = luck_w = 0
    n = N_MAX
    for r in range(n):
        ok, k = _walk(core, slot, key, s0, bar, mkey, _rng(seed, r), ctx=ctx)
        wins += ok
        luck += k
        luck_w += k if ok else 0
        if over is not None and r + 1 < n:
            least, most = ahead(wins, r + 1, n)
            if least > over + craftdesk.EPS or most <= over + craftdesk.EPS:
                return {'p': None, 'least': least, 'most': most, 'first': out['first'], 'cheap': cheap, 'luck': luck / (r + 1.0)}
    lo, hi = bounds(wins, n)
    out.update(p=wins / float(n), n=n, wins=wins, lo=lo, hi=hi, luck=luck / float(n),
               luckWin=(luck_w / float(wins)) if wins else None)
    return out


def trace(core, slot, key, item, bar, runs=8):
    """Те же пути, что считает chance (то же зерно, тот же порядок), — ходами, для проверки: [{ok, luck, moves —
    [{step — шаг ядра (поля розыгрыша; None — путь кончен), canon — канонический предмет, на котором ядро его назвало,
    item — предмет после шага с брошенными числами (None — исхода нет), vs — ответ сравнения с планкой; у последнего
    хода неудачи — why: причина конца из WHY (outcome — исхода нет, steps — шагов STEPS)}]}]."""
    item = plain_white(core, item)
    mkey, _pkey, seed = _keys(core, slot, key, item, bar)
    _gc_pause()
    ctx = _Count(core)
    try:
        start = dict(item, advanced=True)
        s0 = State(start, (), start.get('rarity'), start)
        out = []
        for r in range(runs):
            log = []
            ok, k = _walk(ctx.core, slot, key, s0, bar, mkey, _rng(seed, r), log, ctx)
            out.append({'ok': ok, 'luck': k, 'moves': log})
        return out
    finally:
        ctx.dispose()
        _gc_resume()
