# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Возможные свойства предмета «Верстака» (страница «Крафт»; задание 1 работы «Возможные свойства», 2026-12-16): что может
появиться на предмете в префиксах и суффиксах — от сфер, сущностей и очернения. Строка — свойство, в ней все способы его
получить (вариант Б макета, выбранный автором).

Один расчёт — side_rows(cat, page, side, tags, lang, ilvl, taken, open_sides, icons): строки одной стороны страницы
весов, без предмета и без Desk (дополнение 2 к заданию). Его зовут раздел сайта «Свойства» (без предмета) и карточка
«Верстака» (block — на каждую сторону, с уровнем, занятыми группами и свободными сторонами предмета; сверху — то, что
знает только предмет: годится ли сущность и кость, строка самого предмета, слова шанса). Порядок строк у обоих — _order.
Одна мера с помощником крафта: наборы и шансы — функциями craftplan (page_of, state, room, free_of, pool, chance,
liege_side), тексты — Game (shape, name, ui), правила — rules(cat); своих таблиц свойств нет; перебора путей нет (у pool
своя память).

  * Сфера заголовка — та, что добавит свойство этому предмету сейчас: белый — Сфера превращения, синий со свободным
    местом — Сфера усиления, синий без места — Сфера царей, жёлтый — Сфера возвышения (правило grades, нижняя ступень:
    порог Больших и Совершенных сфер карточка не показывает). Места — по редкости после неё (белый станет синим, синий без
    места — жёлтым). Шанс — доля свойства в наборе свободных сторон (одна общая чаша, как side_share); у стороны без мест
    шанса нет.
  * Сущность годится синему предмету (малая, обычная, большая делают его жёлтым) или жёлтому (снимающая свойство:
    совершенная, Бездны, сплавы); ремесленное на предмете уже есть — не годится (правило limits, как у помощника:
    craftcore._essence). Строки — только то, что бывает на базе предмета: тот же отбор, что у помощника (craftplan.page_of,
    base_page — задание 4): ступени сфер по таблице игры, у сущности с несколькими вариантами (род доспеха у Сущности
    улучшения, атрибут у Сущности бесконечности) — вариант этой базы. Снимающая на стороне без мест снимает свойство
    этой стороны и кладёт своё — источник: Maxroll, «How to Craft in Path of Exile 2», обновлено к 1.0 11.12.2026 («it
    must remove a Prefix to add the Movement Speed»).
  * Очернение — кость рода класса (правило bones) на жёлтый предмет со свободным местом; очернённое на предмете уже есть —
    нельзя (правило limits). Свойства владык (страница: desecrated, lord) — своими строками; на стороне, где они есть по
    уровню предмета, один из трёх вариантов кости — свойство владыки (правило revealLiege, craftplan.liege_side; дополнение
    3). У самоцвета — его очернённые свойства (reveal_part), кость — череп.
  * Числа — как пишет игра, и такими их уже держит каталог (регенерация и заряды — в секунду, похищение — процентом:
    catalog/build.py, «числа свойств: как их пишет игра»): здесь не пересчитывается ничего. Отрицательное — словом игры
    («снижение»: вариант less слоя языка каталога) без знака.

Третья сторона — «Гнёзда» (задание 7, часть Б, 17.12.2026; макет 9 утверждён автором): что встаёт в гнёзда предмета —
socket_rows(cat, cls, tags, lang, icons): чистая функция без предмета и без героя (её возьмёт и раздел сайта), строка —
свойство, справа — роды вставок со ступенями; socket_side — она же с гнёздами самого предмета (block); socket_hero —
тонкий слой героя поверх: что ему уже падает и где начнёт (Desk: ilvl, level, falls, drop_where). Числа вставок — из
таблицы вставок каталога, уже в виде игры (без деления)."""
import re

import basepick
import craftdesk
import craftplan
import gamedata
import i18n
import itemcopy
import itemstats
import sockets

SIDES = craftplan.SIDES
MEANS = ('orb', 'ess', 'bone')
# кость: нижняя ступень, обычная, старшая — в порядке строк блока (правило bones: gnawed, preserved, ancient)
BONE_GRADES = ('gnawed', 'preserved', 'ancient')
# имя владыки — из таблиц игры: название узла атласа «Баланс сил: <владыка>» (Balance of Power: Amanamu) на языке
# страницы, после двоеточия (у французского — « : », у китайского — широкое «：»)
LORD_NODE = 'Balance of Power: %s'
_COLON = re.compile(r'\s*[:：]\s*')
# заголовок списка «шанс у [значок] Сферы возвышения»: по-русски название сферы после «у» — в родительном падеже; у всех
# четырёх сфер заголовка (превращения, усиления, царей, возвышения) первое слово — «Сфера». Другие языки название не меняют
RU_OF = ('Сфера ', 'Сферы ')
_GAMES = {}
# память чисел и типов строк записей страницы весов: (Game, запись) -> ответ; запись каталога не меняется, новый каталог —
# новые записи (сверка по тождеству, как у craftplan.pool)
_VALUES, _SHAPES = {}, {}


def _memo(store, game, rec, fn):
    key = (id(game), id(rec))
    got = store.get(key)
    if got is None or got[0] is not rec or got[1] is not game:
        if len(store) > 50000:
            store.clear()
        got = store[key] = (rec, game, fn(game, rec))
    return list(got[2])


def game_of(cat, lang):
    """Game каталога на языке lang — один на каталог и язык (его указатель ступеней собирается раз)."""
    key = (id(cat), lang)
    got = _GAMES.get(key)
    if got is None or got.cat is not cat:
        if len(_GAMES) > 32:
            _GAMES.clear()
        got = _GAMES[key] = craftplan.Game(cat, lang)
    return got


def named(game, en):
    """Название из игры на языке страницы без английского в скобках и само английское: (на языке страницы, English)."""
    if not en:
        return None, None
    full = game.name(en)
    tail = ' (%s)' % en
    return (full[:-len(tail)] if full.endswith(tail) else full), en


def of_name(name, lang):
    """Название сферы заголовка в виде после «у» («шанс у Сферы возвышения»): по-русски — родительный падеж первого слова
    (RU_OF), на других языках — как есть."""
    if lang == 'ru' and isinstance(name, str) and name.startswith(RU_OF[0]):
        return RU_OF[1] + name[len(RU_OF[0]):]
    return name


def key_of(m):
    """Свойство записи страницы весов: (семейства, сторона, статы) — как набор pool."""
    return (tuple(m.get('fams') or ()), m.get('side'), tuple(s[0] for s in m.get('st') or ()))


# --- числа и строки — как пишет игра -----------------------------------------------------------------------------------

def _variant(game, key, less, nums=()):
    """Строка игры key на языке страницы: less — вариант «наоборот» («снижение …»: слой языка less), его нет — первый."""
    said = gamedata.phrase_for(game.cat, game.lang, key, nums, many=True)       # слова зависят от числа: числа nums — как у игры
    if said:
        return said
    if less:
        got = ((game.pack.get('less') or {}).get(key))
        got = got[0] if isinstance(got, list) and got else got
        if isinstance(got, str) and got:
            return got
    got = (game.pack.get('stats') or {}).get(key)
    got = got[0] if isinstance(got, list) and got else got
    return got if isinstance(got, str) and got else None


def _number(v):
    """Число, как его пишет игра: целое — без «.0», дробь — до сотых без лишних нулей («0.43», «3.1»)."""
    if isinstance(v, float):
        if v == int(v):
            return '%d' % v
        return ('%.2f' % v).rstrip('0').rstrip('.')
    return '%s' % v


def _less(pairs):
    """Строка с отрицательными числами (все не больше нуля, хоть одно меньше): игра пишет её словом «наоборот»."""
    return bool(pairs) and all(lo <= 0 and hi <= 0 for lo, hi in pairs) and any(lo < 0 or hi < 0 for lo, hi in pairs)


def _have(game, rec):
    """Числа записи по свойствам, как их держит игра, — со знаком: {код: (от, до)}. У «меньше — лучше» в памяти — размер
    уменьшения (gamedata.turn)."""
    return {s: gamedata.said_span(game.cat, s, lo, hi) for s, lo, hi in rec.get('st') or ()
            if isinstance(lo, (int, float)) and isinstance(hi, (int, float))}


def values(game, rec):
    """Числа свойства по строкам, как их пишет игра: ['+65–79'], ['21–26%', '+20–25']; два числа в строке — словами строки
    игры между ними («5–7 до 10–12»); строка без числа — ''. Числа каталога — уже числа строки (в секунду, процентами:
    catalog/build.py, said_numbers), здесь не пересчитывается ничего; отрицательное — без знака (слово «наоборот» — в типе
    строки, shape). Ответ — из памяти (_memo): запись страницы весов не меняется."""
    return _memo(_VALUES, game, rec, _values)


def _values(game, rec):
    have = _have(game, rec)
    fmts, out = rec.get('fmt') or [], []
    for n, key in enumerate(rec.get('lines') or ()):
        got = [(s, have[s]) for s in key.split() if s in have]
        less = _less([v for _s, v in got])
        spell = _variant(game, key, less, [have.get(s) for s in key.split()])
        if not spell or '#' not in spell or not got:
            out.append('')
            continue
        pieces = spell.split('#')
        text = ''
        for k, (_sid, (lo, hi)) in enumerate(got[:len(pieces) - 1]):
            if less:
                lo, hi = sorted((abs(lo), abs(hi)))
            if k:
                text += pieces[k][1:] if pieces[k].startswith('%') else pieces[k]
            sign = '+' if k == 0 and not less and n < len(fmts) and str(fmts[n]).startswith('+') and lo >= 0 else ''
            text += sign + (_number(lo) if lo == hi else '%s–%s' % (_number(lo), _number(hi)))
            if pieces[k + 1].startswith('%'):
                text += '%'
        out.append(text)
    return out


def shape(game, rec):
    """Тип свойства по строкам — как игра предлагает его одним вариантом, «N» на месте чисел (Game.shape); у свойства с
    отрицательными числами — вариантом «наоборот» («N% снижение …»). Ответ — из памяти (_memo)."""
    return _memo(_SHAPES, game, rec, _shape)


def _shape(game, rec):
    have = _have(game, rec)
    if not any(_less([have[s] for s in key.split() if s in have]) for key in rec.get('lines') or ()):
        return game.shape(rec).split(' / ')
    fmts, out = rec.get('fmt') or [], []
    for n, key in enumerate(rec.get('lines') or ()):
        less = _less([have[s] for s in key.split() if s in have])
        spell = _variant(game, key, less, [have.get(s) for s in key.split()])
        if not spell:
            return game.shape(rec).split(' / ')
        pieces = spell.split('#')
        line = pieces[0]
        for k, piece in enumerate(pieces[1:]):
            line += ('+' if k == 0 and not less and n < len(fmts) and str(fmts[n]).startswith('+') else '') + 'N' + piece
        out.append(line)
    return out


# --- страница весов: что может появиться — с состоянием предмета или без него -----------------------------------------------

# уровень предмета не задан (раздел сайта — без предмета): доступна любая ступень
ANY_LEVEL = 10 ** 6


def _class_word(game, cls):
    """Класс предметов словом игры на языке страницы: слово клиента («Шлемы», «Helmets»), а нет его — название из таблицы
    классов, а нет и его — id класса."""
    for word, cid in (game.pack.get('classes') or {}).items():
        if cid == cls:
            return word
    return (game.pack.get('classNames') or {}).get(cls) or cls


def _lord_name(game, lord):
    """Имя владыки из таблиц игры на языке страницы (узел атласа «Баланс сил: …»); нет — как в данных."""
    en = LORD_NODE % lord.capitalize()
    local, _ = named(game, en)
    if not local or local == en and game.lang != 'en':
        return lord.capitalize()
    return _COLON.split(local)[-1] or lord.capitalize()


def _bone_of(cat, cls):
    """Род кости класса и его запись правила bones: (род, запись) или (None, {})."""
    for kind, rec in (craftplan.rules(cat).get('bones') or {}).items():
        if cls in (rec.get('classes') or ()):
            return kind, rec
    return None, {}


def _essence_groups(game, cat, page, side):
    """Сущности стороны страницы весов (у предмета — уже отобранной по его базе: side_rows) — родами: ступени рода по
    уровню свойства (малая, обычная, большая; правило essenceGrades). [{kind, rows: [(ступень, запись)], removes, alloy}]."""
    rule = craftplan.rules(cat).get('essenceGrades') or {}
    of, grades = rule.get('of') or '', rule.get('grades') or {}
    groups, order = {}, []
    for m in (page.get('essence') or []) + (page.get('perfect_essence') or []):
        if m.get('side') != side or not m.get('essence'):
            continue
        name, grade, kind = m['essence'], None, m['essence']
        if of and of in name:
            head, tail = name.split(of, 1)
            if head in grades:
                grade, kind = head, of + tail
        k = (kind, key_of(m)[2])
        if k not in groups:
            groups[k] = {'kind': kind, 'rows': []}
            order.append(k)
        groups[k]['rows'].append((grade, m))
    out = []
    for k in order:
        g = groups[k]
        g['rows'].sort(key=lambda x: x[1]['lvl'])
        g['removes'] = all(m.get('removes') for _g, m in g['rows'])
        g['alloy'] = bool(g['rows'][0][1].get('alloy'))
        out.append(g)
    out.sort(key=lambda g: (g['alloy'], g['removes']))
    return out


def tag_sets(tags):
    """Наборы меток для отбора страницы (side_rows → craftplan.base_page): метки одной базы (строки) — [они]; перечень
    наборов меток нескольких баз — он сам (строка остаётся, если бывает хоть на одной). Строки вперемешку с наборами —
    ошибка вызова (TypeError)."""
    tags = list(tags or ())
    if all(isinstance(t, str) for t in tags):
        return [tags]
    if any(isinstance(t, str) for t in tags):
        raise TypeError('tags: the tags of one base (strings) or tag sets of several bases, not mixed')
    return [list(t) for t in tags]


def side_rows(cat, page, side, tags, lang=i18n.SOURCE, ilvl=None, taken=frozenset(), open_sides=None, icons=None):
    """Строки одной стороны страницы весов — ОДИН расчёт для раздела сайта «Свойства» (без предмета) и для «Верстака»
    (block зовёт её на каждую сторону и добавляет то, что знает только предмет). Дополнение 2 к заданию 1.

    Вход: cat — каталог (gamedata.load: правила, слой языка, значки); page — словарь страницы весов (вид craft.pages[…]),
    приходит аргументом — по cat['craft']['pages'] функция не ищет; side — 'P' или 'S'; tags — по каким базам отобрать
    строки (craftplan.base_page — тот же отбор, что у помощника: ступени по таблице игры, у сущности с несколькими
    вариантами — вариант базы; задание 4): метки одной базы (строки) — что бывает на ней (так зовёт block); перечень
    наборов меток нескольких баз — что бывает хоть на одной из них (страница класса раздела сайта: метки каждой падающей
    базы вида; дополнение 2 к заданию 4); пусто — страница как есть; lang — язык страницы;
    ilvl — уровень предмета (None — доступны все ступени); taken — занятые группы (семейства свойств); open_sides —
    стороны, куда сфера кладёт свойство (одна чаша, как side_share; None — своя сторона [side]); icons — имена картинок в
    папке (None — не проверять).

    Выход — простые данные (списки и словари; названия и числа игры — на языке страницы; без разметки):
    {'rows': [строка], 'bone': кость стороны или None (у класса кости нет), 'lords': {cls — класс словом игры, other — та
    сторона, lvl — с какого уровня предмета, low — уровня не хватает} или None (свойства владык на этой стороне есть или их
    нет нигде)}.
    Строка: {key — статы свойства через пробел (ключ строки между вызовами); n — место на странице весов (равные при
    сортировке); shape — тип свойства по строкам («N» на месте чисел); groups — её группы (семейства: у свойства сфер —
    их, иначе — всех способов); means — способы строки (orb, ess, bone); busy — группа занята (True / False); p — доля свойства от одной сферы в наборе open_sides (сторона не в open_sides или
    группа занята — None); share — доля в наборе своей стороны; orb — ступени сфер {now: [{v — значения по строкам, как
    пишет игра; lvl — с какого уровня предмета; w — вес}] — доступные на этом уровне, лучшая первой; more: [{v, lvl, w}] —
    выше уровня, по возрастанию} или None (сферой не бывает); ess — роды сущностей: [{name, en, icon — старшей ступени;
    removes — снимает свойство; alloy — сплав; grades — старшая первой: [{g — lesser / normal / greater / perfect (None —
    ступень одна), name, en, icon — эта ступень, v, lvl}]}]; bone — очернение: [{lord — владыка (None — очернённое свойство
    самоцвета), omen — предзнаменование владыки (там, где оно действует: liegeOmens), name, en, icon — кость, v, lvl — с
    какого уровня предмета, w — вес (у владык весов нет — None)}]}.
    Порядок строк: доступное сферой — по убыванию доли; что даёт только сущность или кость; недоступное — с какого уровня
    предмета; занятое — в конце (_order).
    Кость стороны: {kind — род (rib, jaw, collar, cranium), name, en, icon — обычная ступень, well — «Колодец душ», jewel —
    очернение даёт свой список страницы (самоцвет: reveal_part), liege — один из трёх вариантов — свойство владыки
    (правило revealLiege: на стороне есть свойства владык по уровню предмета — craftplan.liege_side), grades: [{g —
    gnawed / preserved / ancient, name, en, icon, n — предел правила boneLimits: до какого уровня предмета (gnawed), с
    какого уровня свойства (ancient)}]}."""
    game = game_of(cat, lang)
    page = craftplan.base_page(cat, page, tag_sets(tags)) if tags else page
    rule = craftplan.rules(cat)
    level = ANY_LEVEL if ilvl is None else ilvl
    taken = frozenset(taken or ())
    open_sides = [side] if open_sides is None else list(open_sides)
    kind, bone = _bone_of(cat, page.get('class'))
    omens = rule.get('liegeOmens') or {}
    omen_of = {lord: o for o, lord in (omens.get('lords') or {}).items()} if kind in (omens.get('bones') or ()) else {}
    reveal = craftplan.reveal_part(page)
    b_local, b_en = named(game, bone.get('preserved'))
    b_icon = _icon(cat, bone.get('preserved'), icons)
    rows, by = [], {}

    def row_of(rec, stats):
        r = by.get(stats)
        if r is None:
            r = by[stats] = {'key': ' '.join(stats), 'n': len(rows), 'shape': shape(game, rec), 'fams': set(), 'tiers': [],
                             'ess': [], 'bone': []}
            rows.append(r)
        r['fams'] |= set(rec.get('fams') or ())
        return r
    # сферы: ступени свойства с весом
    groups = {}
    for m in page.get('normal') or ():
        if m.get('side') == side and m.get('w', 0) > 0:
            groups.setdefault(key_of(m), []).append(m)
    for k, tiers in groups.items():
        tiers.sort(key=lambda m: -m['lvl'])
        r = row_of(tiers[0], k[2])
        r['tiers'] += tiers
        r['orbFams'] = set(k[0]) | r.get('orbFams', set())
    # сущности рода: ступени — старшая первой, у каждой своё название и значок
    for g in _essence_groups(game, cat, page, side):
        top = g['rows'][-1][1]
        several = len(g['rows']) > 1
        local, en = named(game, g['kind'] if several else top['essence'])
        grades = []
        for grade, m in reversed(g['rows']):
            g_local, g_en = named(game, m['essence'])
            grades.append({'g': (grade.strip().lower() or 'normal') if several and grade is not None else None,
                           'name': g_local, 'en': g_en, 'icon': _icon(cat, m['essence'], icons),
                           'v': [v for v in values(game, m) if v], 'lvl': m['lvl']})
        row_of(top, key_of(top)[2])['ess'].append({'name': local, 'en': en, 'icon': _icon(cat, top['essence'], icons),
                                                   'removes': g['removes'], 'alloy': g['alloy'], 'grades': grades})
    # очернение: свойства владык стороны; у самоцвета — его очернённые свойства (с весом)
    for m in page.get('desecrated') or ():
        if m.get('lord') and m.get('side') == side:
            row_of(m, key_of(m)[2])['bone'].append({
                'lord': _lord_name(game, m['lord']), 'omen': named(game, omen_of.get(m['lord']))[0], 'name': b_local,
                'en': b_en, 'icon': b_icon, 'v': [v for v in values(game, m) if v], 'lvl': m.get('lvl') or 0, 'w': None})
    if reveal != 'normal':
        for m in page.get(reveal) or ():
            if m.get('side') == side and m.get('w', 0) > 0:
                row_of(m, key_of(m)[2])['bone'].append({
                    'lord': None, 'omen': None, 'name': b_local, 'en': b_en, 'icon': b_icon,
                    'v': [v for v in values(game, m) if v], 'lvl': m.get('lvl') or 0, 'w': m['w']})
    mine = craftplan.pool(page, level, side, taken)                    # набор своей стороны
    bowl = [m for s in open_sides for m in craftplan.pool(page, level, s, taken)]
    for r in rows:
        r['tiers'].sort(key=lambda m: -m['lvl'])
        r['groups'] = sorted(r.get('orbFams') or r['fams'])
        r['busy'] = bool(taken & set(r['groups']))
        # строка свойства — свои записи страницы: pool отдаёт те же записи, сверка — по ним самим
        ids = {id(m) for m in r['tiers']}
        r['share'] = craftplan.chance(mine, lambda m, k=ids: id(m) in k) if ids and not r['busy'] else 0.0
        r['p'] = ((craftplan.chance(bowl, lambda m, k=ids: id(m) in k) or None)
                  if ids and not r['busy'] and side in open_sides else None)
        r['orb'] = ({'now': [{'v': values(game, m), 'lvl': m['lvl'], 'w': m['w']} for m in r['tiers'] if m['lvl'] <= level],
                     'more': [{'v': values(game, m), 'lvl': m['lvl'], 'w': m['w']} for m in reversed(r['tiers']) if m['lvl'] > level]}
                    if r['tiers'] else None)
        r['means'] = [x for x, have in (('orb', r['tiers']), ('ess', r['ess']), ('bone', r['bone'])) if have]
    _order(rows, level)
    lords_at = {}
    for s in SIDES:
        lv = [m.get('lvl') or 0 for m in page.get('desecrated') or () if m.get('lord') and m.get('side') == s]
        if lv:
            lords_at[s] = min(lv)
    other = craftplan.other_side(side)
    lords = ({'cls': _class_word(game, page.get('class')), 'other': other, 'lvl': lords_at[other],
              'low': ilvl is not None and ilvl < lords_at[other]} if side not in lords_at and other in lords_at else None)
    desc = None
    if kind:
        limits = rule.get('boneLimits') or {}
        grades = []
        for g in BONE_GRADES:
            if bone.get(g):
                g_local, g_en = named(game, bone[g])
                n = limits.get('gnawedMaxItem') if g == 'gnawed' else limits.get('ancientMinMod') if g == 'ancient' else None
                grades.append({'g': g, 'name': g_local, 'en': g_en, 'icon': _icon(cat, bone[g], icons), 'n': n})
        desc = {'kind': kind, 'name': b_local, 'en': b_en, 'icon': b_icon, 'well': game.ui('well')[0],
                'jewel': reveal != 'normal', 'liege': craftplan.liege_side(page, level, side), 'grades': grades}
    keep = ('key', 'n', 'shape', 'groups', 'means', 'busy', 'p', 'share', 'orb', 'ess', 'bone')
    return {'rows': [{k: r[k] for k in keep} for r in rows], 'bone': desc, 'lords': lords}


def _order(rows, level):
    """Порядок строк стороны (side_rows и block — одна мера): доступное сферой — по убыванию доли (p, а у стороны, куда
    сфера не кладёт, — share); что даёт только сущность или кость (годится ли — да или не известно); недоступное — с
    какого уровня предмета; занятое — в конце; равные — местом на странице весов (n). Сортирует rows на месте."""
    def rank(r):
        if r['busy']:
            return 3, 0, r['n']
        if r['orb'] and r['orb']['now']:
            return 0, -(r['p'] if r['p'] is not None else r['share']), r['n']
        if any(e.get('ok') is not False for e in r['ess']) or any(b.get('ok') is not False and b['lvl'] <= level for b in r['bone']):
            return 1, 0, r['n']
        need = [t['lvl'] for t in ((r['orb'] or {}).get('more') or ())] + [b['lvl'] for b in r['bone']]
        return 2, min(need or [0]), r['n']
    rows.sort(key=rank)


# --- гнёзда: что встаёт в гнёзда предмета (задание 7 работы «Возможные свойства», часть Б, 17.12.2026) -------------------

# вид вставки — поле type таблицы вставок игры; вид, которого здесь нет, остаётся своей группой — с типом из данных
KINDS = {'Rune': 'rune', 'SoulCore': 'core', 'Idol': 'idol', 'AbyssalEye': 'eye', 'CongealedMist': 'mist'}
# ступень руны — слово в начале её английского имени, как зовёт руны игра («Lesser Desert Rune», «Desert Rune», «Greater
# Desert Rune», «Perfect Desert Rune»); род — имя без слова; у рода из одной руны ступени нет
RUNE_GRADES = (('Lesser ', 'lesser'), ('Greater ', 'greater'), ('Perfect ', 'perfect'))
_RUNE = re.compile(r'^(?:Lesser |Greater |Perfect )?(\w+ Rune)$')
_RANK = {'perfect': 3, 'greater': 2, 'normal': 1, 'lesser': 0, None: 0}
# как делают безупречную ступень, пока в каталоге нет правила craft.rules.sockets.made (часть А задания 7, договор К3):
# Мастерской руной (Masterwork Rune) на большой руне в гнезде — источник правила socketMade каталога (poe2wiki, Rune:
# «Perfect runes are obtained by using a Masterwork Rune on a socketed Greater rune»). Безупречная ступень есть у рода, чья
# большая ступень живая (потолок выпадения не 0); у самой безупречной потолок 0 (dropCeiling)
MADE = {'by': 'Masterwork Rune', 'from': 'Greater', 'to': 'Perfect'}


def _socket_memo(cat):
    """Память socket_rows — у самого каталога (как craftplan._store): (класс, метки, язык) -> сторона. Новый каталог —
    новая память, прежняя уходит вместе с ним (память уровня модуля держала бы каждый прочитанный каталог); копия каталога
    с другими вставками, частью о крафте или слоем языка — своя память."""
    got = cat.get('_socket_rows')
    if got is None or any(got[k] is not cat.get(k) for k in ('augments', 'craft', 'lang')):
        got = cat['_socket_rows'] = {'augments': cat.get('augments'), 'craft': cat.get('craft'), 'lang': cat.get('lang'), 'rows': {}}
    return got['rows']


def _made_rule(cat):
    """Как делают безупречную ступень: правило каталога craft.rules.sockets.made {by, from, to} (часть А, К3), а нет
    его — MADE."""
    got = (craftplan.rules(cat).get('sockets') or {}).get('made')
    if isinstance(got, dict) and all(isinstance(got.get(k), str) and got[k] for k in ('by', 'from', 'to')):
        return got
    return MADE


def _insert_line(game, key, nums, plus, fill=None, told=()):
    """Строка вставки key на языке game по правилу К1 (задание 7, дополнение 5 и его уточнения): (тип — «N» на месте чисел
    статов, числа статов — как пишет игра) или None — на этом языке так строку не записать.
      1. Написание — первое написание слоя less ключа, если в nums есть отрицательное число и less у ключа есть (числа nums
         тогда пишутся без знака); иначе первое написание stats ключа. Слова строки зависят от числа — написание того же
         списка для чисел told (по свойствам ключа, со знаком игры — gamedata.phrase_for).
      3. Расстановка — fill (augmentFill языка для ключа): элемент на каждый «#» по порядку — целое (номер числа стата в
         nums: в типе «N», число — справа) или строка (число самого текста на этом языке, «10», «0,5»: в тип — как есть,
         справа не идёт). Нет fill — i-й «#» берёт nums[i]; чисел может быть больше, чем «#», — остальные написание пишет
         текстом.
      4. Написание без «#» пишется как есть.
      5. Не записать — написания нет, «#» больше, чем элементов расстановки, номер вне nums.
    Справа — только числа статов; между двумя — слова написания между ними («6 до 9»), а если между ними стоит число самого
    текста (из fill или в самом написании) — « · ». «+» из fmt (plus) — у «#», что берёт nums[0], и только у
    неотрицательного числа: при «-20%» тип без «+».
    Числа каталога — уже числа строки: у «Идола фарисея» — 2%."""
    less = None
    said = gamedata.phrase_for(game.cat, game.lang, key, told)
    if any(v < 0 for v in nums):
        got = (game.pack.get('less') or {}).get(key)
        got = said if isinstance(got, list) and said in got else got[0] if isinstance(got, list) and got else got
        less = got if isinstance(got, str) and got else None
    spell = less or said or _variant(game, key, False)
    if not spell:
        return None
    pieces = spell.split('#')
    holes = len(pieces) - 1
    if not holes:
        return spell, ''
    order = list(fill) if isinstance(fill, list) else list(range(holes))
    if len(order) < holes:
        return None
    order = order[:holes]
    if any(not isinstance(x, str) and (not isinstance(x, int) or isinstance(x, bool) or not 0 <= x < len(nums)) for x in order):
        return None
    shape, text, gap, mark, seen = pieces[0], '', '', False, False
    for x, piece in zip(order, pieces[1:]):
        if isinstance(x, str):          # число самого текста: в тип как есть
            shape += x + piece
            if seen:
                gap, mark = gap + x + piece, True
            continue
        v = abs(nums[x]) if less else nums[x]
        sign = '+' if x == 0 and plus and not less and v >= 0 else ''
        shape += sign + 'N' + piece
        if seen:
            text += ' · ' if mark else (gap[1:] if gap.startswith('%') else gap)
        text += sign + _number(v) + ('%' if piece.startswith('%') else '')
        gap, mark, seen = piece, bool(re.search(r'\d', piece)), True
    return shape, text


def _insert_text(game, body, signs):
    """Тип и числа вставки по строкам её категории ({stats, vals, lines}; договор К1 с частью А задания 7: nums — все числа
    каждой строки текста игры по порядку, fmt — вид числа строки, text — строки игры по-английски дословно): (тип по
    строкам, числа по строкам) или None — вставку не написать. Строка — правилом К1 (_insert_line) на языке страницы, если
    её ключа нет в augmentOff этого языка (расстановка чисел — augmentFill языка); не записать — по-английски тем же
    правилом (augmentOff и augmentFill английского); не вышло и так — text дословно (числа в нём; справа чисел нет).
    Категория без строк (lines пуст) — text целиком, а нет его — вставку не написать. До части А (nums нет) числа — vals по
    статам строки."""
    lines = body.get('lines') or []
    nums, vals, fmts, texts = body.get('nums'), body.get('vals'), body.get('fmt'), body.get('text')
    if not lines:
        whole = [x for x in (texts.split('\n') if isinstance(texts, str) else texts or ()) if isinstance(x, str) and x.strip()]
        return (whole, [''] * len(whole)) if whole else None
    have = dict(zip(body.get('stats') or (), vals)) if isinstance(vals, list) else {}
    langs = [game] + ([game_of(game.cat, 'en')] if game.lang != 'en' else [])
    shape, out = [], []
    for n, key in enumerate(lines):
        if isinstance(nums, list):
            got = [x for x in (nums[n] if n < len(nums) and isinstance(nums[n], list) else ()) if isinstance(x, (int, float))]
        else:
            got = [have[s] for s in key.split() if isinstance(have.get(s), (int, float))]
        fmt = fmts[n] if isinstance(fmts, list) and n < len(fmts) else None
        plus = str(fmt).startswith('+') if isinstance(fmt, str) else bool(signs.get(key))
        told = [gamedata.said_span(game.cat, s, have[s], have[s]) if isinstance(have.get(s), (int, float)) else None for s in key.split()]
        line = None
        for g in langs:
            if key not in (g.pack.get('augmentOff') or ()):
                line = _insert_line(g, key, got, plus, (g.pack.get('augmentFill') or {}).get(key), told)
                if line:
                    break
        if line is None and isinstance(texts, list) and n < len(texts) and isinstance(texts[n], str) and texts[n]:
            line = (texts[n], '')
        if line is None:
            return None
        shape.append(line[0])
        out.append(line[1])
    return shape, out


def socket_rows(cat, cls, tags, lang=i18n.SOURCE, icons=None):
    """Что встаёт в гнёзда предмета — ОДИН расчёт для «Верстака» (block) и раздела сайта «Свойства»: без предмета и без
    героя (что герою уже падает — слой socket_hero). Задание 7 работы «Возможные свойства», часть Б.

    Вход: cat — каталог (gamedata.load); cls — класс предмета (id игры: 'Staff', 'Helmet'); tags — метки базы (категория
    вставки по меткам — gamedata.augment_fits: узкая категория важнее широкой); lang — язык страницы; icons — имена картинок
    в папке (None — не проверять).

    Выход — простые данные (названия и числа игры — на языке страницы, без разметки):
    {'rows': [строка], 'kinds': [виды вставок этого класса: rune, core, idol, eye, mist — в этом порядке, потом прочие (тип
    из данных)], 'made': {by: {name, en, icon} — чем делают безупречную ступень, from, to — из какой ступени какая
    (greater → perfect)} или None (у строк класса безупречной ступени нет), 'only': {вид: зона словами игры — вставки
    вида падают только там (правило dropZones: ядра душ)}}.
    Строка — свойство: {key — ключи строк игры через пробел; shape — тип по строкам («N» на месте чисел); group — 'zone'
    (род падает в зонах обычным предметом: список craft.sockets.zone; с ним — безупречная ступень рода) или вид вставки;
    n — место в таблице вставок игры; lines — роды вставок, что дают свойство: [{kind, name, en, icon — род (обычная
    ступень, а нет её — старшая), n, grades — старшая первой: [{g — lesser / normal / greater / perfect (None — ступень
    одна), name, en, icon, v — числа по строкам, как пишет игра ('' — строка без числа), drop — уровень выпадения
    (craftplan.drop_of), req — требуемый уровень героя, zone — из списка зон, made — её делают (не падает), limit — предел
    числа таких вставок (craft.sockets.limit) или None, family — общий предел рода (договор К2: craft.sockets.family,
    familyName): {id — «AldursLegacy», name, en — название рода} или None; число предела рода — тот же limit, страница
    рода не пишет}]}]}.
    Не строка списка — вставка, которой делают безупречную ступень (made.by; дополнение 5). Не показывается то, что в игре
    не получить: род, у которого потолок выпадения 0 у всех ступеней, кроме безупречной
    (руны видения: «Vision Runes can no longer be obtained», заметки 1.0.0), — с его безупречной; вставка, чью строку не
    написать (_insert_text). Порядок строк и родов — порядок таблицы вставок игры (n)."""
    memo, key = _socket_memo(cat), (cls, tuple(sorted(tags or ())), lang)
    side = memo.get(key)
    if side is None:
        if len(memo) > 256:
            memo.clear()
        side = memo[key] = _socket_rows(cat, cls, tuple(tags or ()), lang)
    pic = lambda name: name if name is None or icons is None or name in icons else None      # noqa: E731
    rows = [dict(r, lines=[dict(x, icon=pic(x['icon']), grades=[dict(g, icon=pic(g['icon'])) for g in x['grades']])
                           for x in r['lines']]) for r in side['rows']]
    made = dict(side['made'], by=dict(side['made']['by'], icon=pic(side['made']['by']['icon']))) if side['made'] else None
    return {'rows': rows, 'kinds': list(side['kinds']), 'made': made, 'only': dict(side['only'])}


def _socket_rows(cat, cls, tags, lang):
    game = game_of(cat, lang)
    part = (cat.get('craft') or {}).get('sockets') or {}
    zone, limits = set(part.get('zone') or ()), part.get('limit') or {}
    family, family_name = part.get('family') or {}, part.get('familyName') or {}
    ceil = craftplan.rules(cat).get('dropCeiling') or {}
    rule = _made_rule(cat)
    made_from, made_to = rule['from'].lower(), rule['to'].lower()
    signs = itemstats.line_signs(cat)
    fams, order = {}, []
    for n, a in enumerate((cat.get('augments') or {}).values()):
        en, on = a.get('name'), a.get('on') or {}
        body = next((on[c] for c in on if gamedata.augment_fits(c, cls, tags, on)), None)
        # чем делают безупречную ступень (made.by: Мастерская руна) — не строка списка: о ней — блок «Безупречные руны»
        if not en or body is None or en == rule['by']:
            continue
        m = _RUNE.match(en) if a.get('type') == 'Rune' else None
        grade = next((g for word, g in RUNE_GRADES if en.startswith(word)), 'normal') if m else None
        kind = KINDS.get(a.get('type'), a.get('type') or 'rune')
        k = (kind, m.group(1) if m else en)
        if k not in fams:
            fams[k] = []
            order.append(k)
        fams[k].append({'n': n, 'en': en, 'g': grade, 'body': body, 'req': a.get('level') or 0})
    rows, kinds = {}, []
    for k in order:
        kind, members = k[0], fams[k]
        # род, которого в игре не получить: потолок 0 у всех ступеней, кроме безупречной (её делают из большой)
        alive = [x for x in members if x['g'] != made_to and ceil.get(x['en']) != 0]
        if not alive:
            continue
        greater = any(x['g'] == made_from for x in alive)
        group = 'zone' if any(x['en'] in zone for x in alive) else kind
        several = len(members) > 1
        for x in sorted(members, key=lambda x: -_RANK[x['g']]):
            made = x['g'] == made_to and several
            if x not in alive and not (made and greater):
                continue
            text = _insert_text(game, x['body'], signs)
            if text is None:
                continue
            # ключ строки — строки игры; у категории без строк — её текст (разные такие вставки не сливаются)
            lines = tuple(x['body'].get('lines') or ()) or ('text: ' + ' / '.join(text[0]),)
            local, en = named(game, x['en'])
            fid = family.get(en)
            fen = family_name.get(fid) if fid else None
            r = rows.get((group, lines))
            if r is None:
                r = rows[(group, lines)] = {'key': ' '.join(lines), 'shape': text[0], 'group': group, 'n': x['n'], 'lines': {}}
            fam = r['lines'].get(k)
            if fam is None:
                fam = r['lines'][k] = {'kind': kind, 'n': x['n'], 'grades': []}
            fam['n'] = min(fam['n'], x['n'])
            r['n'] = min(r['n'], x['n'])
            fam['grades'].append({'g': x['g'] if several else None, 'name': local, 'en': en, 'icon': _icon(cat, en),
                                  'v': text[1], 'drop': craftplan.drop_of(cat, en), 'req': x['req'], 'zone': en in zone,
                                  'made': made, 'limit': limits.get(en),
                                  'family': {'id': fid, 'name': named(game, fen)[0] if fen else None, 'en': fen} if fid else None})
            if kind not in kinds:
                kinds.append(kind)
    out = []
    for r in sorted(rows.values(), key=lambda r: r['n']):
        lines = []
        for fam in sorted(r['lines'].values(), key=lambda f: f['n']):
            top = next((g for g in fam['grades'] if g['g'] in ('normal', None)), fam['grades'][0])
            lines.append(dict(fam, name=top['name'], en=top['en'], icon=top['icon']))
        out.append(dict(r, lines=lines))
    kinds.sort(key=lambda x: (list(KINDS.values()).index(x) if x in KINDS.values() else len(KINDS)))
    by_local, by_en = named(game, rule['by'])
    made = ({'by': {'name': by_local, 'en': by_en, 'icon': _icon(cat, rule['by'])}, 'from': made_from, 'to': made_to}
            if any(g['made'] for r in out for x in r['lines'] for g in x['grades']) else None)
    only = {}
    for kind_type, codes in (craftplan.rules(cat).get('dropZones') or {}).items():
        kind = KINDS.get(kind_type, kind_type)
        if kind in kinds and codes:
            only[kind] = craftdesk.zone_name(cat, codes[0], lang)
    return {'rows': out, 'kinds': kinds, 'made': made, 'only': only}


def socket_hero(side, hero):
    """Слой героя на сторону «Гнёзда» (socket_rows; у «Верстака» — block → sockets): что герою уже падает и где начнёт —
    тем же знанием, что у помощника (Desk). Ступень рода из списка зон падает, если её уровень выпадения не выше уровня, с
    которого герою падают предметы (hero.ilvl), и уровень героя не ниже требуемого (req); потолок выпадения тут не в счёт
    (младшая ступень могла остаться в тайнике); вид, что падает только в своих зонах (dropZones: ядра душ), — hero.falls
    (герой там был); безупречную ступень делают — она не падает; о выпадении прочего (вне списка зон) данных нет — «не
    падает». Где начнёт — у ступени из
    списка зон, что ещё не падает по уровню: hero.drop_where(уровень выпадения). Сфера астромантии (orb, если он есть) —
    hero.falls, где начнёт — так же.

    hero — Desk или что угодно с ilvl, level, falls(имя), drop_where(уровень); None — слоя нет: всё «не падает», без
    «где». Ответ — новая сторона (side не меняется: он в памяти карточки): у ступени now (падает герою) и where (где
    начнёт или None), у строки live (есть что вставить); строки, где есть что вставить, — выше остальных, в прежнем порядке."""
    where, level = {}, getattr(hero, 'level', None) if hero is not None else None

    def start(lv):
        if lv not in where:
            where[lv] = hero.drop_where(lv)
        return where[lv]

    def grade(g, kind):
        now = False
        if hero is not None and not g['made'] and (level is None or g['req'] <= level):
            if g['zone']:
                now = g['drop'] <= hero.ilvl
            elif kind in (side.get('only') or {}):
                now = bool(hero.falls(g['en']))
        far = hero is not None and g['zone'] and not now and g['drop'] > hero.ilvl
        return dict(g, now=now, where=start(g['drop']) if far else None)

    rows = []
    for r in side['rows']:
        lines = [dict(x, grades=[grade(g, x['kind']) for g in x['grades']]) for x in r['lines']]
        rows.append(dict(r, lines=lines, live=any(g['now'] for x in lines for g in x['grades'])))
    rows.sort(key=lambda r: not r['live'])
    out = dict(side, rows=rows)
    orb = side.get('orb')
    if orb:
        now = hero is not None and bool(hero.falls(orb['en']))
        out['orb'] = dict(orb, now=now, where=start(orb['drop']) if hero is not None and not now else None)
    return out


def socket_side(cat, item, base, lang=i18n.SOURCE, icons=None):
    """Сторона «Гнёзда» предмета «Верстака»: socket_rows его класса и меток базы и гнёзда самого предмета (sockets.state):
    {… socket_rows, have — гнёзд на предмете, free — из них пусто, add — сколько добавит Сфера астромантии (предел класса
    минус гнёзда; осквернённому — 0), orb — {name, en, icon, drop — уровень выпадения} или None (правила гнёзд в каталоге
    нет)}. None — у класса гнёзд не бывает (craft.sockets.max 0: кольца, амулеты, пояса, самоцветы) или в его гнездо
    ничего не встаёт. Что герою уже падает — слой socket_hero поверх."""
    if not item or not sockets.limit(cat, item):
        return None
    side = socket_rows(cat, (base or {}).get('class') or item.get('cls_id'), (base or {}).get('tags') or item.get('tags') or (),
                       lang, icons)
    if not side['rows']:
        return None
    st = sockets.state(cat, item)
    orb = sockets.orb(cat)
    side.update(have=st['sockets'], free=st['empty'], add=st['add'],
                orb={'name': named(game_of(cat, lang), orb)[0], 'en': orb, 'icon': _icon(cat, orb, icons),
                     'drop': craftplan.drop_of(cat, orb)} if orb else None)
    return side


# --- предмет «Верстака» -------------------------------------------------------------------------------------------------

def _dead(item, thing, base, page):
    """Почему с предметом ничего не сделать — код причины (страница пишет её словами) или None."""
    if not item:
        return 'empty'
    if item.get('rarity') == 'unique':
        return 'unique'
    if not item.get('identified', True):
        return 'unidentified'
    if item.get('corrupted'):
        return 'corrupted'
    if itemcopy.short(item):
        return 'short'
    if thing is None or base is None or page is None:
        return 'nodata'
    return None


def _orb_act(cat, page, rarity, st):
    """Сфера, что добавит свойство предмету сейчас, и редкость, по которой считаются места после неё: (действие правила
    grades, редкость)."""
    if rarity == 'normal':
        return 'transmute', 'magic'
    if rarity == 'magic':
        free = craftplan.free_of(cat, page, 'magic', st)
        return ('augment', 'magic') if any(free[s] > 0 for s in SIDES) else ('regal', 'rare')
    return 'exalt', 'rare'


def block(cat, item, lang=i18n.SOURCE, icons=None):
    """Карточка «Возможные свойства» о предмете item («Верстак»: копия itemcopy.parse + identify) на языке lang: шапка
    предмета, сфера заголовка, места — и side_rows на каждую сторону с его уровнем, занятыми группами и свободными
    сторонами (тот же расчёт, что у раздела сайта), плюс то, что знает только предмет: годится ли сущность и кость, строка
    самого предмета у занятой группы, слова шанса. Тексты программы складывает страница.

    {at, base, baseEn, rarity, ilvl, icon; dead — почему ничего не сделать (empty, unique, unidentified, corrupted, short,
     nodata; short — простая копия: сторон у свойств нет)
     или None; closed — почему у предмета нет сторон свойств (nodata — нет страницы весов, corrupted, unique, short), хоть он и
     принимает вставку: карточка открыта стороной «Гнёзда» (задание 7, правило 8) — или None; orb — {act, name, en, icon,
     of — название после «у»}: сфера заголовка; room, free — {P, S}: мест на стороне после неё и свободных; sides — {P, S:
     side_rows(…), где у строки ещё: busy — строка предмета, что держит группу (True — строки нет; None — свободна), odds —
     доля словами; у сущности — ok (годится предмету), why (magic, rare, crafted), full (снимет свойство этой же стороны:
     на ней нет мест); у очернения — ok; у кости — ok и why (limit, rare, full)}; sockets — сторона «Гнёзда»
     (socket_side; без слоя героя — его кладёт socket_hero) или None — у класса гнёзд не бывает}."""
    if not (cat or {}).get('craft'):
        return {'dead': 'nodata', 'at': (item or {}).get('at')}
    game = game_of(cat, lang)
    thing = craftplan.copied_item(cat, item) if item else None
    base = basepick.of_item(cat, item)
    page = craftplan.page_of(cat, base) if base else None
    out = {'at': (item or {}).get('at'), 'rarity': (item or {}).get('rarity'), 'ilvl': (item or {}).get('ilvl'),
           'icon': gamedata.item_icon(cat, item, icons) if item else None, 'dead': _dead(item, thing, base, page),
           'closed': None, 'sockets': None}
    if item:
        local, en = named(game, (base or {}).get('name') or item.get('base_en'))
        out['base'] = basepick.name_on(cat, lang, item) or local or item.get('base') or item.get('name')
        out['baseEn'] = en
    # сторона «Гнёзда» — и у предмета без сторон свойств: нет страницы весов, осквернён (вставку принимает, гнезда сфера
    # не добавит), уникальный; не опознанный и пустой стол — как прежде
    if base is not None and out['dead'] in (None, 'nodata', 'corrupted', 'unique', 'short'):
        out['sockets'] = socket_side(cat, item, base, lang, icons)
        if out['dead'] and out['sockets']:
            out['closed'], out['dead'] = out['dead'], None
            return out
    if out['dead']:
        return out
    rule = craftplan.rules(cat)
    lim = rule.get('limits') or {}
    rarity, ilvl = thing['rarity'], thing.get('ilvl') or 0
    st = craftplan.state(game, thing, page)
    act, after = _orb_act(cat, page, rarity, st)
    orb_en = ((rule.get('grades') or {}).get(act) or [[None]])[0][0]
    o_local, _ = named(game, orb_en)
    out['orb'] = {'act': act, 'name': o_local, 'en': orb_en, 'icon': _icon(cat, orb_en, icons), 'of': of_name(o_local, lang)}
    room = craftplan.room(cat, page, after)
    free = craftplan.free_of(cat, page, after, st)
    out['room'] = {s: room + st['more'][s] for s in SIDES}
    out['free'] = free
    open_sides = [s for s in SIDES if free[s] > 0]
    count = lambda how: sum(1 for m in st['mods'] if m.get('how') == how)       # noqa: E731
    crafted = lim.get('crafted') is not None and count('crafted') >= lim['crafted']
    desecrated = lim.get('desecrated') is not None and count('desecrated') >= lim['desecrated']
    # свойство, что уже на предмете, — его строкой (числа у записи страницы весов — ступени, а не брошенные), на языке страницы
    said = itemcopy.lines_on(cat, item, lang)
    own = {f: ' / '.join(craftplan.RANGE.sub('', said(x)) for x in one['lines'])
           for m, one in zip(st['mods'], thing['mods']) if one['lines'] for f in m.get('fams') or ()}
    out['sides'] = {}
    for side in SIDES:
        got = side_rows(cat, page, side, base.get('tags') or (), lang, ilvl=ilvl, taken=st['taken'], open_sides=open_sides,
                        icons=icons)
        full = free[side] <= 0
        # кость: жёлтый предмет, очернённого меньше предела, на стороне есть место (почему нет — код)
        why = 'limit' if desecrated else 'rare' if rarity != 'rare' else 'full' if full else None
        if got['bone'] is not None:
            got['bone'] = dict(got['bone'], ok=why is None, why=why)
        for r in got['rows']:
            r['busy'] = (next((own[f] for f in r['groups'] if own.get(f)), None) or True) if r['busy'] else None
            r['odds'] = craftdesk.luck_words(r['p']) if r['p'] else None
            for e in r['ess']:
                need = 'rare' if e['removes'] else 'magic'
                e['ok'] = rarity == need and not crafted
                e['why'] = None if e['ok'] else ('crafted' if rarity == need else need)
                e['full'] = e['removes'] and full
            for b in r['bone']:
                b['ok'] = b['lvl'] <= ilvl and why is None
        _order(got['rows'], ilvl)
        out['sides'][side] = got
    return out


def _icon(cat, en, icons=None):
    """Значок средства (сферы, сущности, кости) по английскому названию: картинка валюты каталога (craft.icons), если она
    лежит в папке (icons None — не проверять)."""
    name = ((((cat or {}).get('craft') or {}).get('icons') or {}).get(en) or {}).get('icon') if en else None
    return name if name and (icons is None or name in icons) else None
