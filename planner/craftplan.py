# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Веса и шансы крафта: что может выпасть на предмет и с каким шансом — по данным игры и весам свойств.

  * Веса свойств по классам, свойства сущностей, очернённые свойства «владык» и правила валюты — часть каталога craft
    (catalog/build.py: выжимка страниц poe2db и catalog/extra/craft.json). Веса — оценка poe2db: шанс — «около».
  * Страница весов — одна на класс (у доспеха — на класс и род): свойства всех его баз вместе. С предметом считают по
    странице его базы (page_of): без ступеней, что на этой базе по таблице игры не выпадают (у посохов и жезлов — до
    четверти веса стороны: уровни камней чужих стихий), и без вариантов сущности для другой базы (род доспеха у Сущности
    улучшения).
  * Шанс шага = вес нужных ступеней / вес всех, что могут выпасть: не выше уровня предмета, на нужной стороне, без
    занятых групп. Сфера с порогом (Большая, Совершенная) убирает ступени ниже порога; у свойства, все ступени которого
    ниже, остаётся высшая (у каждой строки свойства — своя).
  * Очернение (poe2wiki: «Desecrated modifier», «Omen of the Liege» — наблюдения сообщества): сторона — предзнаменованием,
    без него случайно; на стороне со свойствами «владык» один из трёх вариантов — такое свойство (rules: revealLiege),
    весов у них нет — шанс «не меньше» (atleast); обычные варианты — по весам обычных свойств (допущение). Без
    предзнаменования шанс — доля стороны × шанс на ней.
  * Предзнаменование стороны — только когда без него действие задело бы другую сторону; света — только когда Сфере
    отмены есть что снять, кроме очернённого.

«Хотя бы одно нужное среди нескольких» считается точно, перебором групп (all_miss). Какой шаг делать, решает ядро
(craftcore.py); здесь — чем считать шанс: набор ступеней (pool), очернение (reveal), ловля на белой базе (catch). Те же
данные говорят проверке билда, какого порога цели к её сроку в игре ещё не бывает (too_early, Total). Как часто порог
выпадает к сроку, план не судит (решение автора программы 2026-12-02): норму выпадения предметов игра не открывает и
меняет на сервере без обновления, а игра у каждого автора своя — срок остаётся на совести автора плана.
"""
import bisect
import math

import basepick
import gamedata
import herostats
import i18n
import itemcopy
import itemstats
import slotstats
import weapondmg
from i18n import tr

PARTS = ('normal', 'essence', 'perfect_essence', 'desecrated', 'crafted')
SIDES = ('P', 'S')
EPS = 1e-9
# мест на сторону, если правила их не называют (вещи: редкий — 3, остальные — 0; правила крафта slots)
ROOM = {'rare': 3}
# свойства игры строки «+1 допустимых свойств-префиксов / суффиксов» (ремесленная строка жидкой эмоции самоцвета): пока она
# стоит, на этой стороне мест больше на её число (кусок 3 работы «Самоцветы», правило 1)
MORE_PLACES = {'local_maximum_prefixes_allowed_+': 'P', 'local_maximum_suffixes_allowed_+': 'S'}
# диапазон броска в строке копии («8(6.1-9)»): у подписи свойства самого предмета его нет — «Регенерация 8 здоровья в секунду»
RANGE = itemcopy.RE_RANGE


def rules(cat):
    """Правила валюты из каталога (catalog/extra/craft.json)."""
    return ((cat or {}).get('craft') or {}).get('rules') or {}


def drops(cat):
    """С какого уровня зоны падает средство: английское название -> уровень (каталог: craft.drops — таблица игры и ручной
    пол правил dropFloor)."""
    return ((cat or {}).get('craft') or {}).get('drops') or {}


def drop_of(cat, name):
    """Уровень выпадения средства name: таблица игры (drops), а у сущности рода, где таблица уровня не знает (1 у всех
    ступеней), — уровень её ступени (правило essenceGrades — допущение с источником)."""
    table = drops(cat)
    lv = table.get(name) or 1
    rule = rules(cat).get('essenceGrades') or {}
    of, grades = rule.get('of'), rule.get('grades') or {}
    if lv <= 1 and of and isinstance(name, str) and of in name:
        grade, kind = name.split(of, 1)
        lesser = next((g for g, v in grades.items() if v == min(grades.values())), None)
        if grade in grades and (lesser + of + kind) in table:
            return grades[grade]
    return lv


def got_from(cat, name):
    """С какого уровня зоны средство name у игрока уже бывает: падает само (drop_of) или сделано из младшей ступени.
    Верстак «три в одну» (правило bench: стоит с зоны zone) поднимает руну и сущность на ступень — Малая, обычная, Большая;
    безупречную руну, которая сама не падает (dropCeiling 0), делают из большой (правило sockets.made). inf — никак."""
    law, table = rules(cat), drops(cat)
    bench, made = law.get('bench') or {}, (law.get('sockets') or {}).get('made') or {}
    never = (law.get('dropCeiling') or {}).get(name) == 0
    level = math.inf if never else drop_of(cat, name)
    grades = bench.get('grades') or ()
    for below, grade in zip(grades, grades[1:]):
        lower = below + name[len(grade):]
        if name.startswith(grade) and lower in table:
            level = min(level, max(bench['zone'], got_from(cat, lower)))
    if never and made and name.startswith(made['to'] + ' '):
        level = min(level, max(drop_of(cat, made['by']), got_from(cat, made['from'] + name[len(made['to']):])))
    return level


def falls(cat, name, drop):
    """Падает ли средство name там, где падают предметы уровня drop: не ниже уровня выпадения (drop_of) и не выше
    потолка правил (dropCeiling — допущение). drop None или name None — не спрашивают."""
    if name is None or drop is None:
        return True
    ceil = (rules(cat).get('dropCeiling') or {}).get(name)
    return drop_of(cat, name) <= drop and (ceil is None or drop <= ceil)


def class_page(cat, base):
    """Страница весов класса базы, как её даёт каталог: по классу, у доспеха — и по роду («str_int_armour» — «strint»:
    метка игры пишет род через «_», poe2db — слитно); страница с bases (самоцветы: набор у каждого вида свой) — только для
    этих баз. Свойства всех баз класса вместе: считать с ней шансы предмета нельзя — для этого page_of."""
    pages = ((cat or {}).get('craft') or {}).get('pages') or {}
    kind = next((t[:-len('_armour')] for t in (base or {}).get('tags') or () if t in gamedata.ARMOUR_KINDS), None)
    kind = kind.replace('_', '') if kind else None
    cls = (base or {}).get('class')
    for page in pages.values():
        if page.get('class') == cls and (
                page.get('attr') is None or str(page['attr']).replace('_', '') == kind) and (
                not page.get('bases') or (base or {}).get('name') in page['bases']):
            return page
    return None


def page_of(cat, base, among=None):
    """Страница весов базы — с ней «Крафт» считает всё о предмете этой базы (задание 4 работы «Возможные свойства»): страница
    класса (class_page), из которой убраны ступени, что на этой базе по таблице игры не выпадают (base_page). among — базы,
    о которых говорит строка без одной названной базы (слот, где годится любая база набора): ступень остаётся, если
    выпадает хоть на одной из них (из тех, чья страница класса — та же). None — страницы нет."""
    page = class_page(cat, base)
    if page is None:
        return None
    if not among:
        return base_page(cat, page, [(base or {}).get('tags') or ()])
    memo = _store(cat)['among']
    key = (id(page), id(base), tuple(id(b) for b in among))
    got = memo.get(key)
    if got is None or got[0] is not page or got[1] is not base or len(got[2]) != len(among) or any(
            x is not y for x, y in zip(got[2], among)):
        same = [b for b in among if b is not base and class_page(cat, b) is page]
        if len(memo) > 4096:
            memo.clear()
        got = memo[key] = (page, base, tuple(among),
                           [(base or {}).get('tags') or ()] + [b.get('tags') or () for b in same])
    return base_page(cat, page, got[3])


# --- набор страницы по базе: ступени, что на базе выпадают ------------------------------------------------------------

# части страницы, где строки — исходы одного средства (сущности, жидкой эмоции самоцвета), и поле с его названием
OUTCOME_OF = {'essence': 'essence', 'perfect_essence': 'essence', 'crafted': 'emotion'}


class BasePage(dict):
    """Страница весов, отобранная по базе (base_page): словарь той же формы без строк, что на базе не выпадают; whole —
    страница класса, из которой она отобрана (свойство самого предмета узнаётся по ней: _records)."""
    __slots__ = ('whole',)


def _store(cat):
    """Память отбора — у самого каталога (как _drops и _any_whites «Крафта»): указатель ступеней (id -> ступень),
    отобранные страницы по наборам меток и по набору убранных строк, наборы меток баз строки слота, вставки и порча класса
    (extras). Новый каталог — новая память, прежняя уходит вместе с ним (память уровня модуля держала бы страницы каждого
    прочитанного каталога)."""
    got = cat.get('_base_pages')
    if got is None:
        mods = cat.get('mods')
        index = {m['id']: m for fam in mods.values() for m in fam.get('mods') or ()} if isinstance(mods, dict) else {}
        got = cat['_base_pages'] = {'index': index, 'views': {}, 'one': {}, 'among': {}, 'extras': {}, 'seats': {}}
    return got


def base_page(cat, page, tag_sets):
    """Страница весов page, из которой убраны строки, что ни на одной базе с метками из tag_sets по таблице игры не
    выпадают (gamedata.fits: решает первая метка свойства, что есть у базы):
      * обычные и очернённые свойства — ступень каталога (cat['mods']) на базе не выпадает — строки нет;
      * исходы средства — сущности (essence, perfect_essence), жидкой эмоции самоцвета (crafted): у средства, чей исход на
        классе — один из нескольких вариантов («броня, уклонение или энергощит», «сила, ловкость или интеллект»; меткость
        оружия или перчаток у Большой сущности битвы), база получает вариант, что на ней бывает, — остальные убраны;
        единственный исход средство даёт как есть, хоть на базе он сам не выпадает («Сущность истерии» — увеличение бонуса
        критического урона перчаткам, по таблице оно только на амулетах; «Жидкое отвращение» Изумруду — свойство Сапфира);
      * строка без записи в каталоге остаётся, как была.
    Меток нет (у сайта — страница класса без базы) или таблицы свойств в каталоге нет — страница как есть. Ничего не убрано —
    сама page (тождество то же: память pool и прочих — по нему); иначе — BasePage с теми же записями (не копиями) в
    оставшихся строках, одна на страницу и набор убранных строк. Раз на страницу и наборы меток (память — _store)."""
    if not page or not isinstance(cat, dict):
        return page
    sets = frozenset(frozenset(t) for t in tag_sets or ())
    if not sets or not all(sets):
        return page
    store = _store(cat)
    index = store['index']
    if not index:
        return page
    key = (id(page), sets)
    got = store['views'].get(key)
    if got is not None and got[0] is page:
        return got[1]
    keep = lambda rec: any(gamedata.fits(rec, tags) for tags in sets)        # noqa: E731
    gone = {}
    for part, rows in page.items():
        if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict) or 'id' not in rows[0]:
            continue
        field = OUTCOME_OF.get(part)
        if field is None:
            out = [r for r in rows if r.get('id') in index and not keep(index[r['id']])]
        else:
            by = {}
            for r in rows:
                if r.get('id') in index:
                    by.setdefault(r.get(field) or r['id'], []).append(r)
            out = [r for group in by.values() if len(group) > 1 for r in group if not keep(index[r['id']])]
        if out:
            gone[part] = out
    view = page
    if gone:
        sign = (id(page), tuple(sorted((part, tuple(sorted(id(r) for r in rows))) for part, rows in gone.items())))
        one = store['one'].get(sign)
        if one is not None and one[0] is page:
            view = one[1]
        else:
            view = BasePage(page)
            view.whole = class_of(page)
            for part, rows in gone.items():
                drop = {id(r) for r in rows}
                view[part] = [r for r in page[part] if id(r) not in drop]
            if len(store['one']) > 4096:
                store['one'].clear()
            store['one'][sign] = (page, view)
    if len(store['views']) > 4096:
        store['views'].clear()
    store['views'][key] = (page, view)
    return view


def _seat_row(cat, rec, near):
    """Строка rec глазами героя с самоцветом в гнезде (seat_page)."""
    kind = rec.get('rad')
    n = near.get(kind) if kind else 0
    if not n:
        return rec
    ids = [itemstats.unwrap(x[0]) for x in rec['st']]
    mine = lambda gid, v: None if v is None else itemstats.node_line(cat, gid, v, near, kind) * n        # noqa: E731
    return dict(rec, st=[[gid, mine(gid, x[1]), mine(gid, x[2])] for gid, x in zip(ids, rec['st'])], of=rec)


def as_on_item(rec):
    """Строка самоцвета в гнезде (seat_page) — свойства героя те же, а числа такие, какие игрок прочтёт на самоцвете."""
    own = rec.get('of')
    return dict(rec, st=[[x[0], y[1], y[2]] for x, y in zip(rec['st'], own['st'])]) if own else rec


def seat_page(cat, page, near):
    """Страница весов page глазами самоцвета в гнезде (near — поле around предмета, jewelradius.seated): строка узлов в радиусе
    («Малые пассивные умения в радиусе также дают …») — свойством героя и числом, какое он от неё получит: сколько даст узел ×
    сколько таких узлов взято. Сама строка игры — в поле of: ею пишут предмет (craftdesk.line_of) и слова (Game.said). Узлов
    этого вида в радиусе нет — строка как была: свойства в обёртке ни в один стат героя не идут. Таких строк нет — сама page.
    Одна на страницу и числа узлов (память — _store)."""
    if not page or not near or not any(r.get('rad') for part in PARTS for r in page.get(part) or ()):
        return page
    seats = _store(cat)['seats']
    key = (id(page),) + tuple((kind, near.get(kind) or 0, (near.get('effect') or {}).get(kind) or 0) for kind in ('small', 'notable'))
    got = seats.get(key)
    if got is None or got[0] is not page:
        whole, rows = class_of(page), {}

        def view(src):
            out = BasePage(src)
            for part in PARTS:
                if src.get(part):
                    out[part] = [rows.get(id(r)) or rows.setdefault(id(r), _seat_row(cat, r, near)) for r in src[part]]
            return out
        every = view(whole)
        every.whole = every
        mine = view(page) if page is not whole else every
        mine.whole = every
        if len(seats) > 4096:
            seats.clear()
        got = seats[key] = (page, mine)
    return got[1]


def sure_essences(page, taken=frozenset()):
    """Строки сущностей страницы, чей исход известен наверняка — один. Где на базе бывает один из нескольких («к силе, ловкости или
    интеллекту»), какой — решает случай, и такой сущности здесь нет. taken — роды свойств, что на предмете уже стоят."""
    rows = [r for r in (page or {}).get('essence') or () if not taken & set(r.get('fams') or ())]
    seen, many = set(), set()
    for r in rows:
        (many if r.get('essence') in seen else seen).add(r.get('essence'))
    return [r for r in rows if r.get('essence') not in many] if many else rows


def class_of(page):
    """Страница класса, из которой отобрана page (base_page); сама page — если она не отобранная."""
    return getattr(page, 'whole', page)


def room(cat, page, rarity):
    """Мест на сторону у предмета редкости rarity: правило класса на странице весов (slots — самоцвет: синий 1 + 1,
    жёлтый 2 + 2), иначе (вещи; редкость, которой правило класса не называет) — общее правило крафта (rules.slots: 1 + 1,
    3 + 3)."""
    own = (page or {}).get('slots') or {}
    if rarity in own:
        return own[rarity]
    return (rules(cat).get('slots') or {}).get(rarity, ROOM.get(rarity, 0))


def free_of(cat, page, rarity, st):
    """Свободных мест на каждой стороне предмета редкости rarity (state st): место класса (room) и строки «+1 допустимых
    свойств» (st more) минус занятые; свойство сверх предела мест не даёт и не отнимает — 0, не меньше. {P: n, S: n}."""
    n = room(cat, page, rarity)
    return {s: max(0, n + ((st or {}).get('more') or {}).get(s, 0) - st['used'][s]) for s in SIDES}


def guessed(page):
    """Веса страницы — оценка целиком, и каждый шанс по ней — «оценка» (craftdesk.estimated): у самоцветов — допущение
    «свойства вида равновероятны» (equal), у класса, которому poe2db не дал ни одного веса, — по весам тех же свойств
    других классов (est, catalog/build.py class_weights)."""
    return bool((page or {}).get('equal') or (page or {}).get('est'))


def reveal_part(page):
    """Часть страницы весов, из которой очернение (кость, «Сохранившийся череп») даёт варианты: у вещей — обычные свойства
    (normal; свойства владык — отдельно, lord), у самоцвета — свои очернённые свойства (страница: reveal)."""
    return (page or {}).get('reveal') or 'normal'


class Game:
    """Каталог глазами помощника: названия и тексты на языке страницы, что даёт свойство."""

    def __init__(self, cat, lang=i18n.SOURCE):
        self.cat, self.lang = cat, lang
        self.stats = (cat.get('stats') or {}).get('stats') or {}
        self.pack = (cat.get('lang') or {}).get(lang) or {}
        self._ids = {}
        self._tier = None

    def base(self, name, rid=None):
        return base_named(self.cat, name, rid)

    def base_of(self, thing):
        """Запись базы предмета в виде для помощника (copied_item)."""
        return base_named(self.cat, thing.get('base'), thing.get('base_id')) if thing else None

    def name(self, en):
        """Название предмета из игры на языке страницы: «Сфера царей (Regal Orb)». Базы снаряжения и камни знает слой языка
        каталога, валюту (сферы, сущности, кости) на любом языке — таблицы игры этого языка (names-<язык>). Камень — только из
        слоя: в тех таблицах под его словом бывает другая вещь — «Decay» и камень «Тлен», и узел дерева «Разложение»."""
        local = (self.pack.get('bases') or {}).get(en) or (self.pack.get('gems') or {}).get(en)
        if not local and self.lang != 'en':
            local = ((gamedata.names_pack(self.cat, self.lang) or {}).get('names') or {}).get(en)
        return i18n.game_name(local, en, self.lang)

    def base_name(self, base):
        """То же — записи базы base (из каталога) её собственным именем: записи с одним английским названием клиент зовёт и по-разному
        (basepick.own_name)."""
        local = basepick.own_name(self.cat, self.lang, base)
        return i18n.game_name(local, base['name'], self.lang) if local else self.name(base['name'])

    def item_base(self, item):
        """То же — базы опознанного предмета item: имя, что стоит на нём самом (basepick.name_on)."""
        local = basepick.name_on(self.cat, self.lang, item)
        return i18n.game_name(local, item['base_en'], self.lang) if local else self.name(item['base_en'])

    def ui(self, key):
        """Слово интерфейса игры (слой языка каталога ui — таблица строк игры ClientStrings; задание 27: место раскрытия
        well — «Колодец душ», кнопка reveal — «Раскрыть»): (на языке страницы, по-английски); каталог его не знает —
        (None, None)."""
        en = ((((self.cat.get('lang') or {}).get('en') or {}).get('ui')) or {}).get(key)
        return ((self.pack.get('ui') or {}).get(key) or en), en

    def stat_name(self, sid):
        return (herostats._names(self.cat, self.lang).get(sid) or [sid])[0]

    def goal_name(self, sid):
        """Имя стата после «поймать» — как в крафте (Desk.goal_name): свой стат — как написал автор, в кавычках языка
        страницы; стат каталога — со строчной, в винительном, где он другой (statNamesAcc)."""
        if ((((self.cat.get('stats') or {}).get('stats') or {}).get(sid)) or {}).get('own'):
            return self.say(sid)
        acc = (((self.cat.get('lang') or {}).get(self.lang) or {}).get('statNamesAcc') or {}).get(sid)
        return self.low(acc[0] if acc else self.stat_name(sid))

    def say(self, sid):
        """Имя стата внутри фразы: свой стат автора (statDefs) — как написал автор, в кавычках языка страницы (задание 13);
        стат каталога — со строчной."""
        if ((((self.cat.get('stats') or {}).get('stats') or {}).get(sid)) or {}).get('own'):
            quoted = tr('«%s»##свой стат') % self.stat_name(sid)
            # свойство игры с одним местом числа: значение рядом встанет на место числа со знаком строки в игре
            # (i18n.with_value, задание 2, поправка П2)
            if gamedata.prop_one(self.cat, sid):
                return i18n.PropName(self.stat_name(sid), quoted, gamedata.prop_plus(self.cat, sid))
            return quoted
        return self.low(self.stat_name(sid))

    def low(self, text):
        """Название со строчной буквы внутри строки («уровень умений приспешников от +3») — по правилу языка страницы,
        одному на всю программу (i18n.low): по-немецки существительное пишут с прописной — как есть."""
        return i18n.low(text, self.lang)

    def ids(self, sid):
        """Свойства игры, строкой которых предмет даёт стат: числом (ids), числом самой вещи (local) и у стата с «больше»
        (above: свой стат, свойство-стат) — строкой «больше» (more): ступень «На 58–66% больше урона от чар» даёт стат."""
        if sid not in self._ids:
            st = self.stats.get(sid) or {}
            self._ids[sid] = (set(st.get('ids') or ()) | set(st.get('local') or ())
                              | (set(st.get('more') or ()) if st.get('above') else set()))
        return self._ids[sid]

    def _row(self, rec, sid):
        """Первое свойство записи, которое идёт в стат билда: (его код, от, до); None — не идёт. У строки «Добавляет от N до M»
        кодов два, и стату она даёт середину — как мера предмета (slotstats.given)."""
        ids, st = self.ids(sid), self.stats.get(sid) or {}
        r = next((r for r in rec.get('st') or () if r[0] in ids), None)
        if r is None or not st.get('scale'):
            return r
        return (r[0], *slotstats.given(st, r[0], [x[0] for x in rec['st']], [x[1:3] for x in rec['st']]))

    def span(self, rec, sid):
        """(от, до) первого свойства записи, которое идёт в стат билда (_row); None — не идёт."""
        r = self._row(rec, sid)
        return None if r is None else (r[1], r[2])

    def gives(self, rec, sid, minimum=None):
        """Даёт ли свойство стат билда (и не ниже порога, если он задан). Порог стата, который стоит строкой самой вещи
        (щит и броня доспеха, дух скипетра, блок щита), — про итог на предмете: свойство, которое меняет саму вещь (local),
        даёт ему процент или прибавку к базе, и его число с порогом не сравнивают («101–110% увеличение энергетического
        щита» — не 100 щита)."""
        r = self._row(rec, sid)
        return r is not None and (minimum is None or (r[1] is not None and r[1] >= minimum
                                                      and r[0] not in ((self.stats.get(sid) or {}).get('local') or ())))

    def tier(self, mod_id):
        """Ступень обычного свойства в каталоге: (семейство, ступень) или None."""
        if self._tier is None:
            self._tier = {m['id']: (fam, m) for fam in self.cat['mods'].values() for m in fam['mods']}
        return self._tier.get(mod_id)

    def said(self, rec, key, many=False):
        """Строка игры key записи rec на языке страницы: (написание, [(от, до)]) — как её пишет игра (gamedata.worded: у
        «меньше — лучше» — уменьшением; many — словами для многих); написания нет — None. Строка самоцвета в гнезде (seat_page) —
        своей записью игры: на предмете число одного узла."""
        vals = {s: (lo, hi) for s, lo, hi in (rec.get('of') or rec).get('st') or ()}
        return gamedata.worded(self.cat, self.lang, key, [(s,) + vals[s] for s in key.split() if s in vals], many)

    def text(self, rec):
        """Строка свойства на языке страницы с числами ступени: «27–32% увеличение духа»."""
        fmts, out = rec.get('fmt') or [], []
        for n, key in enumerate(rec.get('lines') or []):
            said = self.said(rec, key)
            if said is None:
                return rec.get('text') or rec.get('id') or ''
            spell, nums = said
            pieces = spell.split('#')
            line = pieces[0]
            for k, piece in enumerate(pieces[1:]):
                if nums:
                    lo, hi = nums.pop(0)
                    sign = '+' if k == 0 and n < len(fmts) and str(fmts[n]).startswith('+') else ''
                    line += sign + (str(lo) if lo == hi else '%s–%s' % (lo, hi))
                else:
                    line += '#'
                line += piece
            out.append(line)
        return ' / '.join(out) if out else (rec.get('text') or rec.get('id') or '')

    def shape(self, rec):
        """Тип строки — как игра предлагает её одним вариантом, «N» вместо чисел: «+N к максимуму энергетического щита»,
        «N% увеличение энергетического щита / +N к максимуму здоровья». Ступени одной строки — один тип."""
        fmts, out = rec.get('fmt') or [], []
        for n, key in enumerate(rec.get('lines') or []):
            said = self.said(rec, key, many=True)
            if said is None:
                return rec.get('text') or rec.get('id') or ''
            pieces = said[0].split('#')
            line = pieces[0]
            for k, piece in enumerate(pieces[1:]):
                line += ('+' if k == 0 and n < len(fmts) and str(fmts[n]).startswith('+') else '') + 'N' + piece
            out.append(line)
        return ' / '.join(out) if out else (rec.get('text') or rec.get('id') or '')

    def first_num(self, rec):
        """Число первой строки свойства, как его пишет игра: «+61–73», «33–38%», «+31–35%». '' — числа нет."""
        lines = rec.get('lines') or []
        spell, nums = (self.said(rec, lines[0]) if lines else None) or ('', [])
        if '#' not in spell or not nums:
            return ''
        lo, hi = nums[0]
        fmts = rec.get('fmt') or []
        at = spell.index('#')
        return (('+' if fmts and str(fmts[0]).startswith('+') else '') + (str(lo) if lo == hi else '%s–%s' % (lo, hi))
                + ('%' if spell[at + 1:at + 2] == '%' else ''))


# --- шансы -------------------------------------------------------------------------------------------------------

_POOL = {}      # память pool: (страница по тождеству, уровень, сторона, занятые группы, порог, часть) -> (страница, ступени)


def pool(page, ilvl, side=None, taken=frozenset(), min_lvl=0, part='normal'):
    """Ступени, что могут выпасть: не выше уровня предмета, на стороне side, без занятых групп; порог min_lvl
    убирает ступени ниже, но у каждой строки свойства, целиком ниже порога, остаётся высшая. part — часть страницы
    (normal; у очернения самоцвета — его очернённые свойства, reveal_part). Ответ — из памяти: те же входы — те же
    ступени (страница весов каталога не меняется; новый каталог — новые страницы, тождество другое)."""
    key = (id(page), ilvl, side, frozenset(taken), min_lvl) + ((part,) if part != 'normal' else ())
    got = _POOL.get(key)
    if got is None or got[0] is not page:
        if len(_POOL) > 4096:
            _POOL.clear()
        got = _POOL[key] = (page, _pool(page, ilvl, side, taken, min_lvl, part))
    return list(got[1])


def _pool(page, ilvl, side, taken, min_lvl, part='normal'):
    lines = {}
    for m in page.get(part) or ():
        if m['lvl'] > ilvl or m['w'] <= 0 or (side and m['side'] != side) or taken & set(m['fams']):
            continue
        lines.setdefault((tuple(m['fams']), m['side'], tuple(s[0] for s in m.get('st') or ())), []).append(m)
    out = []
    for tiers in lines.values():
        keep = [m for m in tiers if m['lvl'] >= min_lvl]
        out += keep or [max(tiers, key=lambda m: m['lvl'])]
    return out


def chance(mods, pred):
    total = sum(m['w'] for m in mods)
    return sum(m['w'] for m in mods if pred(m)) / total if total else 0.0


def all_miss(mods, pred, draws, cap=None):
    """Вероятность, что draws свойств подряд все не те: выпавшее убирает свою группу; cap — не больше стольких на
    сторону; набор кончился — дальше ничего. Точно, перебором групп."""
    order, groups = {}, []
    for m in mods:
        key = (tuple(m['fams']), m['side'])
        i = order.get(key)
        if i is None:
            i = order[key] = len(groups)
            groups.append([0.0, 0.0, 0 if m['side'] == 'P' else 1, frozenset(m['fams'])])
        groups[i][0] += m['w']
        if not pred(m):
            groups[i][1] += m['w']
    n = len(groups)
    w, ms, sd = [g[0] for g in groups], [g[1] for g in groups], [g[2] for g in groups]
    # кого убирает из набора свойство группы: все группы, у которых с ней есть общее семейство
    out_of = [[j for j, h in enumerate(groups) if g[3] & h[3]] for g in groups]
    mask = [sum(1 << j for j in js) for js in out_of]

    tot = [sum(w[i] for i in range(n) if sd[i] == s) for s in (0, 1)]
    mis = [sum(ms[i] for i in range(n) if sd[i] == s) for s in (0, 1)]
    g = (n, w, ms, sd, out_of, mask, cap)
    return _miss_go(g, (1 << n) - 1, draws, tot, mis, [0, 0]) if n and draws > 0 else 1.0


def _miss_last(cap, tot, mis, used):
    """all_miss: последнее свойство — шанс, что и оно не то."""
    open_p, open_s = cap is None or used[0] < cap, cap is None or used[1] < cap
    total = (tot[0] if open_p else 0.0) + (tot[1] if open_s else 0.0)
    if total <= EPS:
        return 1.0
    return ((mis[0] if open_p else 0.0) + (mis[1] if open_s else 0.0)) / total


def _miss_go(g, alive, left, tot, mis, used):
    """all_miss: перебор групп; g — (n, w, ms, sd, out_of, mask, cap). На уровне модуля: вложенная рекурсивная функция
    на каждый вызов была циклом для сборщика мусора (задание 34, шаг 2); расчёт — тот же, в том же порядке."""
    n, w, ms, sd, out_of, mask, cap = g
    if left == 1:
        return _miss_last(cap, tot, mis, used)
    open_side = [cap is None or used[0] < cap, cap is None or used[1] < cap]
    total = (tot[0] if open_side[0] else 0.0) + (tot[1] if open_side[1] else 0.0)
    if total <= EPS:
        return 1.0
    acc = 0.0
    for i in range(n):
        if not alive >> i & 1 or ms[i] <= 0 or not open_side[sd[i]]:
            continue
        t2, m2 = [tot[0], tot[1]], [mis[0], mis[1]]
        for j in out_of[i]:
            if alive >> j & 1:
                t2[sd[j]] -= w[j]
                m2[sd[j]] -= ms[j]
        u2 = [used[0], used[1]]
        u2[sd[i]] += 1
        acc += ms[i] / total * _miss_go(g, alive & ~mask[i], left - 1, t2, m2, u2)
    return acc


def liege_side(page, ilvl, side):
    """Есть ли у класса на стороне side свойства «владык», которые этому уровню предмета уже доступны (страница весов:
    desecrated — сторона, уровень свойства не выше уровня предмета)."""
    return side in SIDES and any(m.get('lord') and m.get('side') == side and (m.get('lvl') or 0) <= ilvl
                                 for m in page.get('desecrated') or ())


def lord_lines(page, ilvl, side, lord, taken=frozenset()):
    """Строки владыки lord (страница весов: desecrated, lord; None — любого), что могут лечь на сторону side: уровень
    свойства не выше уровня предмета, группа свободна. [запись]"""
    return [m for m in page.get('desecrated') or () if m.get('lord') and (lord is None or m.get('lord') == lord)
            and m.get('side') == side and (m.get('lvl') or 0) <= ilvl and not taken & set(m.get('fams') or ())]


def desecration_lines(page, ilvl, side, taken=frozenset()):
    """Строки, которые бывают только очернением (сверх обычного набора): у вещей — строки владык (lord_lines), у
    самоцвета — его очернённые свойства (reveal_part — не обычный набор). [запись]"""
    out = lord_lines(page, ilvl, side, None, taken)
    if reveal_part(page) != 'normal':
        out += pool(page, ilvl, side, taken, 0, reveal_part(page))
    return out


def reveal_draws(cat, page, ilvl, side):
    """Сколько обычных вариантов даёт раскрытие очернённого свойства на стороне side: (число, есть ли среди вариантов
    свойство владыки). Три; на стороне со свойствами владык — два (третий вариант — свойство владыки, весов нет)."""
    rule = rules(cat)
    n = rule.get('reveal') or 3
    if liege_side(page, ilvl, side):
        return (rule.get('revealLiege') or n - 1), True
    return n, False


def reveal(cat, page, ilvl, side, taken, pred, min_lvl=0, rerolls=0):
    """Очернение на сторону side: хотя бы одно нужное среди обычных вариантов этой стороны (reveal_draws: три, на
    стороне со свойствами владык — два; rerolls — отголоски Бездны: ещё набор)."""
    draws, _liege = reveal_draws(cat, page, ilvl, side)
    mods = pool(page, ilvl, side, taken, min_lvl, reveal_part(page))
    if not any(pred(m) for m in mods):
        return 0.0          # нужного в наборе нет (группа занята): ровно 0, а не 1 − 0,999…9 = 1e-16
    p = 1.0 - all_miss(mods, pred, draws) ** (rerolls + 1)
    return p if p > EPS else 0.0


def side_share(page, ilvl, side, taken, min_lvl, open_sides):
    """Доля стороны side, когда сторону выбирает случай (кость без предзнаменования стороны): вес её набора против
    веса наборов всех свободных сторон open_sides — как у случайного свойства (допущение)."""
    weights = {s: sum(m['w'] for m in pool(page, ilvl, s, taken, min_lvl, reveal_part(page))) for s in open_sides}
    total = sum(weights.values())
    return weights.get(side, 0.0) / total if total > EPS else 0.0


def catch_both(page, ilvl, pred, t_lvl, a_lvl, early=None):
    """Шанс поймать строку pred на белой базе, когда цели на обеих сторонах: Сфера превращения попала; легла мимо на
    сторону — Сфера усиления на другую сторону. Одна формула на «Слоты» (catch) и шаг ловли «На столе» (Core.steps;
    поправка 9 ведущей). early(запись) — ступень герою рано (Core.early): легла первой — предмет не по уровню, вторую
    сферу на него не тратят. (шанс превращения, итог, доля превращений мимо — после них нужна Сфера усиления)."""
    every = pool(page, ilvl, None, frozenset(), t_lvl)
    p_t = chance(every, pred)
    p, miss = p_t, 0.0
    for s in SIDES:
        m_s = chance(every, lambda m, s=s: m['side'] == s and not pred(m) and not (early is not None and early(m)))
        miss += m_s
        p += m_s * chance(pool(page, ilvl, other_side(s), frozenset(), a_lvl), pred)
    return p_t, p, miss


def catch(cat, page, ilvl, pred, side, drop=None):
    """Белая база → синий с нужным свойством: превращение, легло на другую сторону — усиление. По ступеням сфер:
    (превращение, усиление, шанс за каждое, итог на базу, доля превращений на другую сторону); drop — ступени, что ещё
    не падают, не считаются. side None — цели на обеих сторонах: по сторонам (catch_both); доля — промахи превращения,
    шанс усиления — средний после промаха (поправка 9 ведущей: прежде шанс превращения складывался с самим собой)."""
    grades = rules(cat).get('grades') or {}
    out = []
    for (t_name, lvl), (a_name, a_lvl) in zip(grades.get('transmute') or (), grades.get('augment') or ()):
        if not (falls(cat, t_name, drop) and falls(cat, a_name, drop)) or max(lvl, a_lvl) > ilvl:
            continue        # задание 45: ступень с порогом выше уровня предмета игра к нему не применяет
        if side is None:
            p_t, p, miss = catch_both(page, ilvl, pred, lvl, a_lvl)
            out.append((t_name, a_name, p_t, (p - p_t) / miss if miss > 0 else 0.0, p, miss))
            continue
        mods = pool(page, ilvl, None, frozenset(), lvl)
        p_t = chance(mods, pred)
        other = chance(mods, lambda m: m['side'] != side)
        p_a = chance(pool(page, ilvl, side, frozenset(), lvl), pred)
        out.append((t_name, a_name, p_t, p_a, p_t + other * p_a, other))
    return out


# --- предмет ---------------------------------------------------------------------------------------------------------

def state(game, item, page):
    """Что на предмете: свойства записями страницы весов, стороны, занятые группы, ремесленное и очернённое места.
    Свойство, которого на странице нет, занимает место на своей стороне, а из набора ничего не исключает."""
    by_id = _records(page)
    mods = []
    for m in item.get('mods') or []:
        rec = by_id.get(m.get('id')) if m.get('id') else None
        if rec is None:
            got = game.tier(m.get('id')) if m.get('id') else None
            side = m.get('side') or ('P' if got and got[0]['gen'] == 'prefix' else 'S')
            rec = {'id': m.get('id'), 'side': side, 'fams': [], 'lvl': got[1]['level'] if got else 0,
                   'st': [[s, v[0], v[1]] for s, v in zip(got[0]['stats'], got[1]['vals'])] if got else [],
                   'lines': got[0].get('lines') or [] if got else [], 'fmt': got[0].get('fmt') or [] if got else [],
                   'text': m.get('text')}
        mods.append(dict(rec, how=m.get('how')))
    # строка «+1 допустимых свойств-префиксов / суффиксов» (ремесленная, самоцвет): мест на той стороне больше на её число
    more = {s: 0 for s in SIDES}
    for m in mods:
        for sid, lo, _hi in m.get('st') or ():
            if sid in MORE_PLACES and isinstance(lo, (int, float)) and lo > 0:
                more[MORE_PLACES[sid]] += int(lo)
    return {'mods': mods, 'taken': frozenset(f for m in mods for f in m['fams']),
            'used': {s: sum(1 for m in mods if m['side'] == s) for s in SIDES}, 'more': more,
            # что Сфера отмены может снять на стороне: расколотое не снимается
            'loose': {s: sum(1 for m in mods if m['side'] == s and m['how'] != 'fractured') for s in SIDES},
            'crafted': any(m['how'] == 'crafted' for m in mods),
            'desecrated': any(m['how'] == 'desecrated' for m in mods)}


def other_side(side):
    return 'S' if side == 'P' else 'P'


def side_omen(cat, kind, side, room):
    """Предзнаменование стороны (exalt, bone, annul) для side — только когда без него действие задело бы другую
    сторону (room — свободные места или что снять там). 0 — лишнее, None — не нужно."""
    return ((rules(cat).get('omens') or {}).get(kind) or {}).get(side) if room > 0 else None


def fit_form(game, page, form):
    """Порог цели — про одно свойство («+3»), только если хоть одна его обычная ступень на этом классе до него дотягивает.
    Иначе он про сумму на предмете («дух от 120», «энергетический щит от 100» на доспехе: база, прибавка и процент
    вместе — Game.gives) — тогда свойству порог не ставится. Осквернённая строка и сущность — не мерка: порога, который
    дают только они, проверка срока не судит."""
    return [e if e.get('min') is None or any(game.gives(m, e['stat'], e['min']) for m in page['normal'])
            else {k: v for k, v in e.items() if k != 'min'} for e in form]


# --- форма и предмет из копии ------------------------------------------------------------------------------------


_TIERS = {}     # память _tier: (семейство по тождеству, метки базы) -> (семейство, [(ступень, диапазоны её чисел)])


def _tier(fam, mod, tags):
    """Ступень семейства, которая стоит на предмете: по диапазонам чисел из копии («28(27-32)»; у уменьшения игра пишет
    диапазон от сильного к слабому: «14(15-10)% уменьшение …»); у свойства с одним числом диапазона в копии нет («+3 к
    уровню…») — по самому числу; иначе по номеру «Уровень: N», а у строки совсем без чисел («Улучшает радиус до среднего») — и
    единственная ступень семейства."""
    key = (id(fam), tuple(tags or ()))
    got = _TIERS.get(key)
    if got is None or got[0] is not fam:
        if len(_TIERS) > 4096:
            _TIERS.clear()
        spans = lambda t: sorted((float(v[0]), float(v[1])) for v in t.get('vals') or ()        # noqa: E731
                                 if v[0] is not None and v[1] is not None)
        got = _TIERS[key] = (fam, [(t, spans(t)) for t in (
            gamedata.tiers(fam, tags) if tags else [dict(m, tier=None) for m in fam['mods']])])
    have = sorted((float(min(lo, hi)), float(max(lo, hi))) for line in mod.get('ranges') or () for lo, hi in line)
    if not have:
        # числа без диапазонов: ступень, у которой каждое число одно и оно же стоит на предмете
        have = sorted((float(x), float(x)) for line in mod.get('raw') or mod.get('values') or () for x in line)
    if have:
        same = [t for t, nums in got[1] if nums == have]
        if len(same) == 1:
            return same[0]
    n = mod.get('tier')
    if not n and not have and len(got[1]) == 1:
        return got[1][0][0]
    return next((t for t, _nums in got[1] if n and t.get('tier') == n), None)


def base_named(cat, name, rid=None):
    """База каталога по английскому имени (basepick.named: rid — номер записи; без него из нескольких с одним именем — та,
    что падает)."""
    return basepick.named(cat, name, rid)


_BY_ID = {}


def _records(page):
    """Записи страницы весов по id (первая с таким id по частям PARTS) — раз на страницу. У страницы, отобранной по базе
    (base_page), — записи всей страницы класса: свойство, что уже стоит на предмете, узнаётся со своими группами, даже
    если его на этой базе по таблице игры не бывает (отбор — о том, что может появиться)."""
    page = class_of(page)
    got = _BY_ID.get(id(page))
    if got is None or got[0] is not page:
        if len(_BY_ID) > 64:
            _BY_ID.clear()
        by_id = {}
        for part in PARTS:
            for r in page.get(part) or ():
                by_id.setdefault(r['id'], r)
        got = _BY_ID[id(page)] = (page, by_id)
    return got[1]


def _said(shape, phrases):
    """Строка предмета shape — одна из фраз phrases. Свойство в несколько строк: у фразы каталога после переноса бывает
    пробел, у копии предмета — нет."""
    return shape in phrases or ('\n' in shape and ' '.join(shape.split()) in (' '.join(x.split()) for x in phrases))


def copied_item(cat, item):
    """Предмет из копии (itemcopy.parse и identify) — в том виде, который читает plan. None — помощнику сказать
    нечего: предмет не опознан, уникален, из простой копии (что на нём префикс, а что суффикс, она не говорит:
    itemcopy.short) или его базы нет в данных игры."""
    if (not item or not item.get('base_en') or not item.get('identified', True)
            or item.get('rarity') not in ('normal', 'magic', 'rare') or itemcopy.short(item)):
        return None
    base = basepick.of_item(cat, item)
    page = class_page(cat, base)       # свойство самого предмета ищется по всей странице класса (как _records)
    texts = ((cat.get('lang') or {}).get(item.get('lang')) or {}).get('stats') or {}
    mods = []
    for m in item.get('mods') or []:
        if m.get('kind') != 'explicit':
            continue
        side = 'P' if m.get('gen') == 'prefix' else 'S' if m.get('gen') == 'suffix' else None
        veil = itemcopy.veiled(m, item.get('lang'))
        if veil:
            # нераскрытое очернённое свойство (задание 27): место своей стороны занято очернённым, строки ещё нет
            mods.append({'id': None, 'side': side or ('P' if veil == 'prefix' else 'S'), 'how': 'desecrated',
                         'text': ' / '.join(m.get('lines') or ()), 'lines': m.get('lines') or ()})
            continue
        one = {'id': None, 'side': side, 'how': m.get('how'), 'text': ' / '.join(m.get('lines') or ()), 'lines': m.get('lines') or ()}
        fam = cat['mods'].get(m.get('fam')) if m.get('fam') else None
        tier = _tier(fam, m, item.get('tags')) if fam else None
        if tier:
            one['id'] = tier['id']
        elif page:
            # свойства сущности и очернённого в семействах каталога нет: ищем его на странице весов по строкам текста
            shapes = sorted(s.replace('+#', '#') for s in m.get('shapes') or ())
            for part in ('essence', 'perfect_essence', 'desecrated', 'crafted'):
                hit = next((r for r in page.get(part) or () if r.get('lines') and (side is None or r['side'] == side)
                            and len(r['lines']) == len(shapes)
                            and all(any(_said(sh, texts.get(k, ())) for k in r['lines']) for sh in shapes)), None)
                if hit:
                    one['id'] = hit['id']
                    one['how'] = one['how'] or ('desecrated' if part == 'desecrated' else 'crafted')
                    break
        mods.append(one)
    return dict({'base': item['base_en'], 'ilvl': item.get('ilvl') or 0, 'rarity': item['rarity'],
                 'corrupted': bool(item.get('corrupted')), 'mods': mods}, **basepick.tag(cat, base))


# --- весь путь: от белой базы до готового предмета ------------------------------------------------------------------


def _period(cat, at, slot_id, chain=(), goals=()):
    """Что носят в слоте на шаге at: [(класс, род, базы-кандидаты, название цели)] по странице весов; названная
    цель-база периода (chain) — кандидаты её базы, иначе все базы класса и рода. Награды, сделанные рунами и те, которых в
    игре не получить (basepick.choice), — не в счёт."""
    slot = next((s for s in at.get('slots') or [] if s.get('id') == slot_id), None)
    if slot is None:
        return []
    specs = [s for s in (slot.get('specs') or [slot.get('gear')]) if s]
    parts = [gamedata.spec_parts(s) for s in specs]
    classes = [c for c, _ in parts if c]
    by_id = {g.get('id'): g for g in goals or () if isinstance(g, dict)}
    named = [by_id[gid] for gid in chain or () if gid in by_id and not by_id[gid].get('any') and not by_id[gid].get('part')]
    for g in reversed(named):
        # уникальный предмет не крафтят: его ищут готовым (или сферой удачи) — о нём крафт молчит, как о «любом»
        if gamedata.unique_named(cat, g.get('title')):
            continue
        exact, bases = gamedata.named_bases(cat, g.get('title'), classes or None)
        group = None if exact or not bases else gamedata.group_spec(cat, g.get('title'))
        if group:
            # группа игры: любая база класса и рода — как период без названной базы, только класс и род — её
            cls, kind = gamedata.spec_parts(group)
            return [(cls, kind, bases, None)]
        if bases:
            cls = bases[0]['class']
            kind = next((k for c, k in parts if c == cls), None)
            return [(cls, kind, bases, None if exact else g.get('title'))]
    out = []
    for cls, kind in parts:
        bases = basepick.choice([b for b in cat['bases'].values() if b.get('class') == cls and b.get('name')
                                 and (kind is None or kind in (b.get('tags') or ()))
                                 and 'demigods' not in (b.get('tags') or ()) and not basepick.made(b)])
        if bases:
            out.append((cls, kind, bases, None))
    return out


def best_bar(cat, game, page, sid, ilvl):
    """Порог «к максимуму» для стата на этом уровне предмета: нижнее значение свойства — не меньше 0,8 лучшего, что
    здесь бывает (правило good каталога), целым числом. None — стат на этом уровне не бывает."""
    tops = [r[1] for m in page['normal'] if m['lvl'] <= ilvl for r in [game.span(m, sid)] if r and r[1] is not None]
    if not tops:
        return None
    bar = max(tops) * (rules(cat).get('good') or 0.8)
    return int(bar) if bar == int(bar) else int(bar) + 1


# --- слова шага: чем и на что; тир карт -------------------------------------------------------------------------------

MAPS_FROM = 65                                           # с этого уровня зоны — карты (тир 1)


def _num(rec, x):
    """Число в виде свойства: «+3», «75–89%» — по формату строки свойства в игре."""
    fmt = str((rec.get('fmt') or [''])[0])
    return ('+' if fmt.startswith('+') else '') + x + ('%' if '%' in fmt else '')


def _aim(game, s):
    """На что шаг, коротко: «уровень умений приспешников от +3», «урон союзников в присутствии 75–89%»."""
    if s.get('label'):
        return s['label']
    mod, sid = s.get('mod'), s.get('stat')
    if mod and sid:
        sid = weapondmg.part_for(game.cat, sid, [x[0] for x in mod.get('st') or ()])      # строка оружия — её свойством
    r = game.span(as_on_item(mod), sid) if mod and sid else None
    if r:
        lo, hi = r
        return i18n.beside(game.say(sid), _num(mod, str(lo) if lo == hi else '%s–%s' % (lo, hi)))
    return tr('случайное свойство')


def _tool(game, s):
    """Чем делают шаг — названиями игры. Ловля на белой базе называет одну сферу — ту, что жмут сейчас: ступень Сферы
    превращения (задание 12, пункт 1); усиление — следующий шаг («дальше»)."""
    uses = [x for x in s.get('uses') or () if x]
    if s['act'] == 'catch' and uses:
        return game.name(uses[0])
    return i18n.join(' + ', [game.name(x) for x in uses])


def _tier_of(cat, level):
    """Тир путевого камня, зона которого этого уровня (или ближайший ниже). None — уровень ниже карт."""
    tiers = sorted(((int(t), x.get('area') or 0) for t, x in ((cat.get('waystones') or {}).get('tiers') or {}).items()),
                   key=lambda t: t[1])
    hit = [t for t, area in tiers if area <= level]
    return hit[-1] if hit and level >= MAPS_FROM else None


# --- срок раньше, чем бывает в игре -----------------------------------------------------------------------------------

# собственные свойства баз о гнёздах: предел класса больше; гнёзд ровно столько; вставки — как в предмете другого класса
SOCKETS_MORE, SOCKETS_HERE = 'local_item_max_sockets_+', 'local_has_X_sockets'
SOCKETS_AS = {'local_item_benefit_socketable_as_if_%s' % c.lower(): c for c in ('Helmet', 'Gloves', 'Boots')}


def best_lines(rows, places):
    """Наибольшая сумма строк на одном предмете. rows — [(число, сторона, роды, ремесленная ли)], places — мест (префиксов,
    суффиксов): из рода игры на предмете одна строка, ремесленная (сущность, сплав) — тоже одна."""
    best = {}
    for v, *key in rows:
        best[tuple(key)] = max(v, best.get(tuple(key), 0))
    rows = sorted(((v,) + key for key, v in best.items()), key=lambda r: -r[0])

    def go(n, left, taken, crafted):
        top = 0
        for j in range(n, len(rows)):
            v, side, fams, made = rows[j]
            if v * sum(left.values()) <= top:
                break                   # дальше строки не больше этой: лучшего набора из них уже не собрать
            if left[side] > 0 and not fams & taken and not (made and crafted):
                top = max(top, v + go(j + 1, dict(left, **{side: left[side] - 1}), taken | fams, made or crafted))
        return top
    got = go(0, dict(zip(SIDES, places)), frozenset(), False)
    go = None                           # функция ссылалась сама на себя: счёт ссылок её бы не убрал
    return got


def extras(cat, cls, tags, other=None):
    """Что бывает на предмете класса cls с метками tags сверх строк: (вставки, зачарования порчи). Вставка — (с какого
    уровня, название, [числа по категориям, что к предмету подходят]), зачарование — (усилено ли, числа); числа —
    [(свойство игры, от, до)], строка вставки без числа («Нельзя …») — единица, как у свойств игры. other — класс, как в
    котором вставки действуют и здесь (SOCKETS_AS)."""
    memo = _store(cat)['extras']
    if (cls, tags, other) not in memo:
        inserts = []
        for a in (cat.get('augments') or {}).values():
            fit = []
            for category, body in (a.get('on') or {}).items():
                if not (gamedata.augment_fits(category, cls, tags, a['on'])
                        or other and gamedata.augment_fits(category, other, ('armour',), a['on'])):
                    continue
                if body.get('vals'):
                    fit.append([(s, v, v) for s, v in zip(body.get('stats') or (), body['vals'])])
                else:
                    # чисел по свойствам нет — числа строк: их сборщик взял из текста вставки
                    fit.append([(s, gamedata.way(cat, s) * v, gamedata.way(cat, s) * v)
                                for key, nums in zip(body.get('lines') or (), body.get('nums') or ())
                                for s, v in zip(key.split(), nums or [1])])
            if fit and a.get('name'):
                inserts.append((got_from(cat, a['name']), a['name'], fit))
        spoiled = [(bool(r.get('up')), r['st']) for r in (cat.get('craft') or {}).get('corrupted') or ()
                   if gamedata.fits(r, tags)]
        memo[cls, tags, other] = inserts, spoiled
    return memo[cls, tags, other]


class Total:
    """Сколько числа бывает на одном предмете баз bases (страница весов page) — всё, что игра пускает на предмет вместе, в
    лучшем броске (решение автора программы 2026-12-23: строки и вставки складывать): собственное свойство базы, строки
    (best_lines), вставки в гнёзда, порча, качество бижутерии и освящение (правило raise). Число — свойства игры ids: на
    предмете они складываются; k — доля строки в стате («от 3 до 9 урона» — среднее).

    Это предел сверху: проверка говорит только о невозможном, и сомнение — в пользу «бывает». Средство — с самого раннего
    уровня, когда оно есть (got_from), мешают ли способы друг другу — не проверяется. Не в счёт: уникальные предметы — их
    чисел в каталоге нет; Forgemark — механика лиги; и то, что по данным 1.0 не меняет ни одного ответа (замер —
    work/craft/reports/early-sum-2026-12-23): усиление вставок, расплавы, второе зачарование, лишние места и гнёзда,
    кузница рун."""

    def __init__(self, cat, page, bases, ids, k=1, plain=False):
        law, table = rules(cat), cat.get('implicits') or {}
        vaal, part = law.get('corrupt') or {}, (cat.get('craft') or {}).get('sockets') or {}
        self.k, self.limit, self.family = k, part.get('limit') or {}, part.get('family') or {}
        self.vaal = got_from(cat, vaal['by']) if vaal.get('by') else math.inf
        self.upgrade = max(self.vaal, vaal.get('upgrade') or math.inf)          # усиленные зачарования
        cls = bases[0]['class']
        # во сколько раз ещё больше бывают строки и свойство базы: (с какого уровня, само число, качество поверх него)
        self.raises = [(max(r.get('zone') or 1, got_from(cat, r['by']) if r.get('by') else 1),
                        1 + r.get('roll', 0) / 100, 1 + r.get('quality', 0) / 100)
                       for r in law.get('raise') or () if cls in (r.get('classes') or (cls,))]

        def nums(rows):
            return tuple(max(lo, hi) for s, lo, hi in rows or () if s in ids and lo is not None and hi is not None)
        # строки: (с какого уровня, числа, сторона, роды, ремесленная ли); у сущности и сплава уровень — самого средства
        self.lines = [(got_from(cat, m[tool]) if tool else m['lvl'], v, m['side'],
                       frozenset(m.get('fams') or (m['id'],)), bool(tool))
                      for name in PARTS for tool in [OUTCOME_OF.get(name)] for m in page.get(name) or ()
                      if not tool or m.get(tool) for v in [nums(m.get('st'))] if sum(v) > 0]
        if plain:
            self.lines = []         # предмет обычный: строк на нём не бывает, остальное — вставки, порча, свойство базы — бывает
        self.hosts, self.inserts, corrupted = {}, {}, {}
        for b in bases:
            own = [(s, lo, hi) for x in b.get('implicits') or () for r in [table.get(x) or {}]
                   for s, (lo, hi) in zip(r.get('stats') or (), r.get('vals') or ())]
            of = lambda sid: sum(hi or 0 for s, _lo, hi in own if s == sid)                       # noqa: E731
            tags = frozenset(b.get('tags') or ())
            most = (part.get('max') or {}).get(cls) or 0
            other = next((c for sid, c in SOCKETS_AS.items() if of(sid)), None)
            if (tags, other) not in self.inserts:
                inserts, spoiled = extras(cat, cls, tags, other)
                self.inserts[tags, other] = [(level, v, name) for level, name, fit in inserts
                                             for v in [max(self._sum(nums(r)) for r in fit)] if v > 0]
                corrupted[tags] = tuple((start, max((self._sum(nums(r)) for up, r in spoiled if up is which), default=0))
                                        for start, which in ((self.vaal, False), (self.upgrade, True)))
            places = tuple(max(0, room(cat, page, 'rare') + sum(of(s) for s, x in MORE_PLACES.items() if x == side))
                           for side in SIDES)
            spots = max(most + of(SOCKETS_MORE), of(SOCKETS_HERE), 1 if other else 0)
            host = (nums(own), places, spots, vaal.get('socket', 0) if most else 0, corrupted[tags], (tags, other))
            self.hosts[host] = min(self.hosts.get(host, math.inf), b.get('level') or 1)

    def _sum(self, nums, roll=1, quality=1):
        """Число стата от чисел строки, поднятых в roll раз и качеством — в quality: игра округляет каждое, половину roll —
        вверх, качество — вниз; дробное число — без округления."""
        def up(x):
            whole = float(x).is_integer()
            return max(x, math.floor(math.floor(x * roll + .5 + EPS) * quality + EPS) if whole else x * roll * quality)
        return self.k * sum(nums if roll == quality == 1 else map(up, nums))

    def _fill(self, rows, spots):
        """Сумма лучших вставок в spots гнёзд: rows — [(число, название)]; вставка с пределом («Limited to: 1») — столько
        раз, вставки рода с общим пределом — вместе."""
        total, used = 0, {}
        for v, name in sorted(rows, reverse=True):
            key = self.family.get(name, name)
            n = min(spots, self.limit[name] - used.get(key, 0)) if name in self.limit else spots
            if n > 0:
                total, spots, used[key] = total + v * n, spots - n, used.get(key, 0) + n
        return total

    def levels(self):
        """Уровни, на которых число может вырасти."""
        have = {r[0] for rows in [self.lines, self.raises, *self.inserts.values()] for r in rows} | {self.vaal, self.upgrade}
        return {x for x in have | set(self.hosts.values()) if x != math.inf}

    def most(self, level):
        """Наибольшее число на одном предмете там, где падают предметы уровня level; −inf — ни одной базы такого уровня."""
        times = [math.prod(x) for x in zip(*[r[1:] for r in self.raises if r[0] <= level])]
        rows = [(self._sum(v, *times), side, fams, made) for start, v, side, fams, made in self.lines if start <= level]
        lines, out = {}, -math.inf
        for (own, places, spots, more, corrupted, key), base in self.hosts.items():
            if base > level:
                continue
            if places not in lines:
                lines[places] = best_lines(rows, places)
            fit = [(v, name) for start, v, name in self.inserts[key] if start <= level]
            sockets = self._fill(fit, spots)
            # порча даёт одно из двух: зачарование или гнездо сверх предела
            vaal = [v for start, v in corrupted if start <= level] + [self._fill(fit, spots + more) - sockets]
            out = max(out, self._sum(own, *times) + lines[places] + sockets + (max(vaal) if self.vaal <= level else 0))
        return out


def _from_level(cat, game, page, bases, sid, minimum, plain=False):
    """С какого уровня предметов порог стата бывает на одном предмете (Total); None — так его не набрать. Цель закрывает
    стат вещи целиком (herostats.gear), поэтому в счёт идёт весь предмет. Стат с «больше» (above): сумма и каждое «больше»
    взяты лучшими порознь — это не меньше того, что бывает. plain — на обычном предмете, без строк."""
    st = game.stats.get(sid) or {}
    more = list(st.get('more') or ()) if st.get('above') else []
    parts = [Total(cat, page, bases, set(st.get('ids') or ()), st.get('scale', 1), plain)]    # scale: «от 3 до 9 урона» — среднее
    parts += [Total(cat, page, bases, {x}, plain=plain) for x in more]

    def reached(level):
        got = [p.most(level) for p in parts]
        if more and got[0] > -math.inf:
            got[0] = itemstats.above_value(got[0], dict(zip(more, got[1:])))
        return got[0] >= minimum - EPS
    steps = sorted(set().union(*(p.levels() for p in parts)))
    n = bisect.bisect_left(steps, True, key=reached)            # выше уровень — больше средств: итог не убывает
    return steps[n] if n < len(steps) else None


def too_early(cat, at, goal, drop):
    """Порог цели по стату, которого к её сроку в игре ещё не бывает: на предмете, что к концу шага-срока уже можно собрать
    (drop — уровень зоны + core.DROP_ABOVE), его не набрать ничем вместе (Total). {'early': с какого уровня предметов он
    бывает (_from_level), 'stat', 'min'}; из классов периода — самый ранний. None — к сроку его взять можно (хоть
    случайным броском: как часто — план не судит, см. начало модуля), уровень зоны к сроку неизвестен (drop None),
    порог про сумму на предмете («дух от 120»), весов нет или стата на классе не бывает."""
    if (drop is None or not (cat or {}).get('craft') or not goal.get('slot') or not goal.get('stat')
            or isinstance(goal.get('min'), bool) or not isinstance(goal.get('min'), (int, float))):
        return None
    game = Game(cat)
    line = goal.get('use')
    chain = [g['id'] for g in at.get('goals') or () if isinstance(g, dict) and g.get('slot') == goal['slot']
             and not g.get('part') and not g.get('any') and g.get('use') == line]
    early = None
    for cls, kind, bases, family in _period(cat, at, goal['slot'], chain, at.get('goals')):
        page = page_of(cat, bases[0], bases)        # любая база периода: ступень, что бывает хоть на одной из них
        if page is None:
            continue
        entry = fit_form(game, page, [{'stat': goal['stat'], 'role': 'key', 'min': goal['min']}])[0]
        if entry.get('min') is None:
            return None                     # порог про сумму на предмете: одним свойством его не взять
        start = _from_level(cat, game, page, bases, entry['stat'], entry['min'])
        if start is not None and start <= drop:
            return None                     # к сроку бывает: всё, из чего он складывается, уже есть
        if start is not None and (early is None or start < early['early']):
            early = {'early': start, 'stat': entry['stat'], 'min': entry['min']}
    return early


def rarity_meets(cat, at, goal, rarity, drop=None):
    """Выполнит ли цель слота предмет редкости rarity — единственной, какую в этом месте сейчас носят (правило rarity таблицы рук:
    «Можно использовать только обычный нательный доспех»). Цель-предмет — не уникальный и не другой редкости. Порог стата — когда
    его несёт сама база (броня) или на обычном предмете уровня до drop (None — любого) его набирают вставки, порча и свойство базы
    (Total без строк). True — и когда сказать нельзя: порога нет, весов нет, порог — про сумму на предмете."""
    if not goal.get('part') and not goal.get('stat'):
        named = goal.get('unique') or not goal.get('any') and gamedata.unique_named(cat, goal.get('title'))
        return not named and (goal.get('rarity') or rarity).lower() == rarity
    mn = goal.get('min')
    if rarity != 'normal' or not (cat or {}).get('craft') or isinstance(mn, bool) or not isinstance(mn, (int, float)):
        return True
    game = Game(cat)
    st = game.stats.get(goal.get('stat')) or {}
    if not st or st.get('prop') or st.get('base') or st.get('granted') or st.get(weapondmg.KEY):
        return True
    periods = _period(cat, at, goal['slot'], (), at.get('goals'))
    for _cls, _kind, bases, _family in periods:
        page = page_of(cat, bases[0], bases)
        entry = fit_form(game, page, [{'stat': goal['stat'], 'role': 'key', 'min': mn}])[0] if page else {}
        if entry.get('min') is None:
            return True
        start = _from_level(cat, game, page, bases, entry['stat'], entry['min'], plain=True)
        if start is not None and (drop is None or start <= drop):
            return True
    return not periods


def threshold_text(cat, stat, mn, lang=i18n.SOURCE):
    """Порог цели словами на языке страницы: «уровень умений приспешников от +3», «урон союзников от 75%», «энергетический
    щит от 200» — число в виде игры: знак «+» только у стата, который игра так пишет (gamedata.plus_stats)."""
    unit = ((((cat.get('stats') or {}).get('stats') or {}).get(stat)) or {}).get('unit')
    sign = '+' if stat in gamedata.plus_stats(cat) else ''
    return gamedata.from_value(Game(cat, lang).goal_name(stat), sign + (('%g%%' % mn) if unit == '%' else '%g' % mn))
