# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Места предметов на герое — из игры, а не из плана.

Окно снаряжения игры: оружие и вторая рука, шлем, нательный доспех, перчатки, сапоги, пояс, амулет и два кольца. Эти
десять мест одни и те же в любом плане: их не заводят, не называют и не убирают. Что игра пускает в место — тоже её
правило: в руки — классы из таблицы рук (каталог hands.json: в какую руку класс встаёт), в остальные места — один класс.
Любой предмет такого класса можно сравнить и надеть, даже если план о нём молчит (посох вне плана).

Чего план хочет в месте и когда — только его цели-предметы: база («Увядший жезл (Withered Wand)»), группа игры
(«Жезлы (Wand)», «Щиты · Броня / Энергощит (…)») или «любой», каждая со своего шага (use). Из них место получает
периоды — в том же виде, в каком их раньше записывал автор (slotwear: wear [{from, classes, kind}]), поэтому остальная
программа (герой, крафт, сравнение, проверка рук) читает их как прежде:
  - период — цели места с одним use (нет use — с начала забега), по порядку шагов; период «с начала» есть всегда;
  - классы периода — те, что называют его цели-предметы (база — свой класс, группа — свой); «любой» класса не
    называет. Не назвала ни одна — классы прошлого периода, а у первого — всё, что игра пускает в место;
  - род базы — тот, что называют все названные цели периода одинаково (группа с родом, база этого рода); иначе рода
    нет — как у этапа.
Период кончается и раньше, если дальше игра в это место ничего не пустит: вторая рука — при двуручном оружии (free_hand),
любое место — при уникальном предмете, который его закрывает (shut: «Невозможно использовать нагрудную броню»).

План, где слоты записал сам автор (раздел slots файла билда — прежний вид), сначала переводится (upgrade): id слота —
в место игры (по id, иначе по классам: руки — по таблице рук, остальное — по классу, два слота одного класса — по
порядку), за ним идут цели, свои списки статов этапов и узлы с предметов в версиях дерева. То, что период слота говорил
о классе и роде, а его цели — нет, становится целью-группой без срока с того же шага («Фокусы (Focus)» второй руки
с «Карт», «Шлемы · Энергощит (…)» шлема). Классы, названные периодом рядом с названными целями (скипетр в оружии до
жезла), были разрешением, а не желанием: надеть их можно и так — целью они не становятся.
"""
import re

import coins
import flaskplaces
import gamedata
import hands as hands_rules
import i18n
import ladders
import seek
import slotwear
from i18n import tr

# Десять мест окна снаряжения (кукла «Игры») и за ними места пояса — флакон жизни, обереги, флакон маны (flaskplaces:
# порядок пояса игры; обереги — место с ячейками, как гнёзда самоцветов).
GEAR = ('weapon', 'offhand', 'helmet', 'body', 'gloves', 'boots', 'belt', 'amulet', 'ring1', 'ring2')
IDS = GEAR + flaskplaces.IDS
# Места, которые есть не у всякого плана (apply: OPTIONAL[id](план, каталог) — нужно ли): «Монеты» — у плана, в восхождении
# которого есть «Клинок Просперо», или с целями-монетами (coins.wanted). Стоят после мест пояса.
OPTIONAL = {coins.ID: lambda raw, cat: coins.wanted(raw, cat)}
# Названия мест — словами клиента; на другие языки их переводит слой plan языковых файлов (как названия плана).
NAMES = dict({'weapon': 'Оружие', 'offhand': 'Вторая рука', 'helmet': 'Шлем', 'body': 'Нательный доспех',
              'gloves': 'Перчатки', 'boots': 'Сапоги', 'belt': 'Пояс', 'amulet': 'Амулет', 'ring1': 'Кольцо 1',
              'ring2': 'Кольцо 2'}, **flaskplaces.NAMES, **{coins.ID: coins.NAME})
# Место — один класс игры (окно снаряжения). Руки — по таблице рук каталога: какая рука и какие классы в неё встают.
ONE = dict({'helmet': 'Helmet', 'body': 'Body Armour', 'gloves': 'Gloves', 'boots': 'Boots', 'belt': 'Belt',
            'amulet': 'Amulet', 'ring1': 'Ring', 'ring2': 'Ring'}, **flaskplaces.CLASS, **{coins.ID: coins.CLASS})
HAND = {'weapon': hands_rules.MAIN, 'offhand': hands_rules.OFF}
RE_KIND = re.compile(r'^(?:str|dex|int)(?:_(?:dex|int))?_armour$')      # род базы защиты среди меток базы


def takes(cat, pid, on=()):
    """Классы предметов, которые игра пускает в место pid (по порядку таблицы рук); on — исключения рук, с которыми она
    пускает больше («Кровь гиганта» — двуручные топоры, булавы и мечи и во вторую руку; «Врата на талии (Waistgate)» —
    флаконы здоровья и маны в любую из двух ячеек); без каталога — пусто."""
    if pid in ONE:
        own = ONE[pid]
        more = [c for e in hands_rules.saying(cat, 'mixes', on) if own in e['mixes'] for c in e['mixes'] if c != own]
        return [own, *dict.fromkeys(more)]
    return hands_rules.Rules(cat, active=on).classes_in(HAND.get(pid))


def exceptions(cat, raw):
    """Исключения рук, которые даёт план: {id} — узлами всех версий дерева и Восхождения и уникальными предметами своих целей
    (item_exceptions): место у плана одно на весь забег, как и список того, что игра в него пускает. Встанет ли предмет на
    своём шаге — free_hand и проверка билда (exceptions_at). Узлы исключений сервер кладёт в каталог (_handNodes), без них
    узлы не в счёт."""
    nodes_of = (cat or {}).get('_handNodes') or {}
    taken = {n.get('id') for key in ('tree', 'ascendancy') if isinstance((raw or {}).get(key), dict)
             for ph in raw[key].get('phases') or () if isinstance(ph, dict)
             for n in ph.get('nodes') or () if isinstance(n, dict)} if nodes_of else set()
    return {eid for eid, ids in nodes_of.items() if taken & set(ids)} | {
        eid for _, _, got in item_exceptions(cat, raw) for eid in got}


def _items(raw):
    """Предметы плана по местам и периодам: [(место, первый шаг, последний, [цели-предметы])] — с начала периода до следующего
    предмета этого места (номера шагов)."""
    raw = raw if isinstance(raw, dict) else {}
    idx = slotwear.step_index(raw.get('steps'))
    by = {}
    for g in raw.get('goals') or ():
        if isinstance(g, dict) and isinstance(g.get('slot'), str) and not g.get('part') and not g.get('stat'):
            by.setdefault(g['slot'], {}).setdefault(idx.get(_line(g, idx), 0), []).append(g)
    out = []
    for pid, rows in by.items():
        starts = sorted(rows)
        out += [(pid, lo, nxt - 1, rows[lo]) for lo, nxt in zip(starts, starts[1:] + [max(idx.values(), default=0) + 1])]
    return out


def rules_of(cat, g, always=False):
    """Исключения рук, которые даёт сам предмет цели (уникальный; каталог: uniques[…].hands): [id]. always — без тех, что бывают
    у него не всегда (may таблицы рук: у одной копии «Вертекса (The Vertex)» такое свойство, у другой — иное)."""
    got = gamedata.unique_named(cat, g.get('title')) if not g.get('any') else None
    ids = (got[1].get('hands') or []) if got else []
    return [e['id'] for e in hands_rules.table(cat).get('exceptions') or () if e['id'] in ids and got[0] not in (e.get('may') or ())] if always and ids else ids


def bans_of(cat, g):
    """Запреты на умения (правило bans таблицы рук), которые предмет цели g несёт всегда: [(класс предмета, исключение)] — своими свойствами
    уникальный («Хватка тирании (Tyranny's Grip)») или собственным свойством названная база («Церемониальная алебарда (Ceremonial Halberd)»);
    названо несколько баз — запрет есть у каждой. По цели «любой» и по группе баз не сказать."""
    rules = hands_rules.saying(cat, 'bans')
    if not rules or not g.get('slot') or g.get('part') or g.get('stat') or g.get('any'):
        return []
    got = gamedata.unique_named(cat, g.get('title'))
    if got:
        ids = rules_of(cat, g, always=True)
        cls = ((cat.get('bases') or {}).get(got[1].get('base')) or {}).get('class') or got[1].get('class')
        return [(cls, e) for e in rules if e['id'] in ids]
    recs = gamedata.named_bases(cat, g.get('title'), None)[1]
    return [(recs[0].get('class'), e) for e in rules if recs and all(set(b.get('implicits') or ()) & set(e.get('mods') or ()) for b in recs)]


def bans(cat, raw):
    """Запреты на умения, которые на герое по плану точно есть (lasting): [(номер первого шага, последнего, цель-предмет, класс предмета,
    исключение)]."""
    if not hands_rules.saying(cat, 'bans'):
        return []
    has = {id(g): bans_of(cat, g) for g in (raw or {}).get('goals') or () if isinstance(g, dict)}
    by = {e['id']: e for rows in has.values() for _cls, e in rows}
    return [(lo, hi, gs[0], next(c for c, x in has[id(gs[0])] if x['id'] == eid), by[eid])
            for _pid, lo, hi, gs, eid in lasting(raw, by, lambda g: [e['id'] for _cls, e in has[id(g)]])] if by else []


def silent(cat, raw):
    """Когда умения плана выключает его же предмет (bans): {id цели-умения: {номер шага: (цель-предмет, исключение)}}. Шаг, на котором
    умение снимают, — уже не его: вещь с запретом надевают вместо него."""
    rows, out = bans(cat, raw), {}
    if not rows:
        return out
    idx = slotwear.step_index(raw.get('steps'))
    for g in raw.get('goals') or ():
        if not isinstance(g, dict) or g.get('kind') != 'skill' or g.get('for') or not g.get('id'):
            continue
        first = idx.get(g.get('need'), 0)
        last = max(first, idx[g['until']] - 1) if g.get('until') in idx else len(idx) - 1
        en = gamedata.english(g.get('title'))
        for lo, hi, x, cls, e in rows:
            if hands_rules.banned(en, [(cls, e)]):
                for pos in range(max(lo, first), min(hi, last) + 1):
                    out.setdefault(g['id'], {}).setdefault(pos, (x, e))
    return out


def item_exceptions(cat, raw):
    """Исключения рук, которые дают уникальные предметы плана («Древохваты (Treefingers)» — «Кровь гиганта»; каталог:
    uniques[…].hands): [(первый шаг, последний, {id})] — номера шагов, пока предмет по плану в своём месте: с начала его
    периода до следующего предмета этого места. Предметы одного периода сменяют друг друга, когда их найдут, — в счёт любой."""
    rows = [(lo, hi, {eid for g in gs for eid in rules_of(cat, g)}) for _pid, lo, hi, gs in _items(raw)]
    return [r for r in rows if r[2]]


def uniques(cat, raw):
    """Уникальные предметы плана: [(первый шаг, последний, {английское имя})] — номера шагов, пока предмет по плану в своём месте, как у
    item_exceptions: предметы одного периода сменяют друг друга, когда их найдут, — в счёт любой."""
    rows = [(lo, hi, {u[0] for g in gs if not g.get('any') for u in [gamedata.unique_named(cat, g.get('title'))] if u})
            for _pid, lo, hi, gs in _items(raw)]
    return [r for r in rows if r[2]]


def surely(cat, raw, rules, of=None):
    """Когда уникальный предмет с исключением из rules (записи таблицы рук) на герое по плану точно есть (lasting): [(место, номер
    первого шага, последнего, цель-предмет, исключение)]. of — какие из rules (id) несёт предмет цели, когда правила не из таблицы рук
    (attrneed.unique_gives); нет — rules_of."""
    by = {e['id']: e for e in rules or ()}
    return [(pid, lo, hi, gs[0], by[eid]) for pid, lo, hi, gs, eid in lasting(raw, by, of or (lambda g: rules_of(cat, g, always=True)))]


def lasting(raw, marks, has):
    """Когда предмет с признаком на герое по плану точно есть: [(место, номер первого шага, последнего, цели-предметы, признак)] — со
    своего срока, если дальше в этом периоде все предметы такие же; без срока — с начала периода, в котором других предметов нет. В
    остальном план не говорит, надет ли он. has(цель) — какие из признаков marks у её предмета."""
    if not marks or not isinstance(raw, dict):
        return []
    idx, out = slotwear.step_index(raw.get('steps')), []
    rows = [(pid, lo, hi, gs, {id(g): set(has(g)) for g in gs}) for pid, lo, hi, gs in _items(raw)]
    if not any(any(own.values()) for *_row, own in rows):
        return []
    place = {id(g): k for k, g in enumerate(ladders.order(list(raw.get('goals') or ()), raw.get('steps')))}
    for pid, lo, hi, gs, own in rows:
        gs = sorted(gs, key=lambda g: place[id(g)])         # порядок замен: следующий предмет периода сменяет прежний
        for mark in marks:
            n = next((k for k, g in enumerate(reversed(gs)) if mark not in own[id(g)]), len(gs))      # сколько последних — такие
            if not n:
                continue
            at = idx.get(gs[-n].get('need'), lo if n == len(gs) else None)
            if at is not None and max(at, lo) <= hi:
                out.append((pid, max(at, lo), hi, gs[-n:], mark))
    return out


def boosting(cat, raw):
    """Уникальные предметы плана, которые усиливают бонусы других мест (каталог: uniques[…].boosts — «Вдовья доля (Widowhail)»: бонусы
    надетого колчана): [(место, номер первого шага, последнего, свойство игры, число)], пока предмет на герое по плану точно есть
    (lasting). Число — наименьшее: какое выпадет, план не знает."""
    def has(g):
        got = gamedata.unique_named(cat, g.get('title')) if not g.get('any') else None
        return {gid: lo for gid, lo, _hi in got[1].get('boosts') or ()} if got else {}
    return [(pid, lo, hi, gid, min(has(g)[gid] for g in gs)) for pid, lo, hi, gs, gid in lasting(raw, hands_rules.bonus_rules(cat), has)]


def closings(cat, raw):
    """Места, которые по плану закрывает уникальный предмет другого места («Несущий дождь (The Bringer of Rain)»: «Невозможно
    использовать нагрудную броню», «Воровская мука (Thief's Torment)»: «Невозможно использовать другие кольца» — правило closes
    таблицы рук): [{slot — закрытое место, by — чьё место его закрыло, lo, hi — номера шагов, goal — цель-предмет, stat —
    свойство игры}]. Закрыто только тогда, когда такой предмет на герое по плану точно есть (surely); иначе место открыто."""
    return [{'slot': p, 'by': pid, 'lo': lo, 'hi': hi, 'goal': g, 'stat': e['stats'][0]}
            for pid, lo, hi, g, e in surely(cat, raw, hands_rules.saying(cat, 'closes'))
            if e['closes'] not in {x['opens'] for x in hands_rules.saying(cat, 'opens', rules_of(cat, g))}     # даёт своё за вещь там
            for p in IDS if ONE.get(p) == e['closes'] and p != pid]


def exceptions_at(plan, nodes_of, items, lo, hi):
    """Исключения рук, которые план даёт на шагах lo…hi: {id} — узлами версий дерева и Восхождения этих шагов (nodes_of —
    {id: [узлы]}, hands.exception_nodes) и предметами, которые в эти шаги в ходу (items — item_exceptions)."""
    import buildstage
    taken = set()
    for pos in range(lo, hi + 1):
        for key in ('tree', 'ascendancy'):
            ph = buildstage.version(plan, key, pos) or {}
            taken.update(n.get('id') for n in ph.get('nodes') or () if isinstance(n, dict))
    return {eid for eid, ids in nodes_of.items() if taken & set(ids)} | {
        eid for a, b, got in items if a <= hi and lo <= b for eid in got}


def hand_takes(cat, plan):
    """Что игра пускает в руки и в ячейки флаконов по этому плану — для редактора: {on — исключения рук, которые он даёт
    (exceptions), takes — {место: классы}}. Узел взяли, предмет назвали или убрали на странице — новый ответ приходит с
    проверкой плана (server.check_page)."""
    on = exceptions(cat, plan)
    return {'on': sorted(on), 'takes': {pid: takes(cat, pid, on) for pid in (*HAND, *flaskplaces.FLASKS)}}


def widened(plan, rules):
    """План, в руки которого идёт и то, что пускают исключения самого героя (rules — hands.Rules): узел взял он, а план о нём
    молчит, или свойство даёт надетый предмет. В ячейки флаконов — ровно то, что пускает герой: «Врата на талии» из плана на
    нём ещё не надеты. Менять нечего — тот же план."""
    out, more = [], False
    for s in plan.get('slots') or ():
        if isinstance(s, dict) and s.get('id') in flaskplaces.FLASKS and isinstance(s.get('takes'), list):
            take = takes(rules.cat, s['id'], rules.active)
            if take != s['takes']:
                s, more = dict(s, takes=take), True
        elif isinstance(s, dict) and s.get('id') in HAND and isinstance(s.get('takes'), list):
            add = [c for c in rules.classes_in(HAND[s['id']]) if c not in s['takes']]
            if add:
                s, more = dict(s, takes=s['takes'] + add), True
        out.append(s)
    return dict(plan, slots=out) if more else plan


def authored(plan):
    """Записал ли слоты сам план (прежний вид): в разделе slots есть слот, который не место игры."""
    return any(isinstance(s, dict) and not s.get('place') for s in (plan or {}).get('slots') or [])


def ids_of(build):
    """Id слотов файла билда: записанных автором (прежний вид) — их, иначе места игры."""
    if authored(build):
        return {s['id'] for s in build['slots'] if isinstance(s, dict) and isinstance(s.get('id'), str)}
    return set(IDS) | set(OPTIONAL)


def named_ids(build):
    """То же с названиями: {id слота: как он называется} — слотов автора (прежний вид), иначе мест игры."""
    own = {s['id']: s.get('name') for s in (build or {}).get('slots') or [] if isinstance(s, dict) and isinstance(s.get('id'), str)}
    return {sid: own.get(sid) or NAMES.get(sid) or sid for sid in ids_of(build)}


def _kind(base):
    kinds = [t for t in (base.get('tags') or ()) if isinstance(t, str) and RE_KIND.match(t)]
    return kinds[0] if len(kinds) == 1 else None


def named(cat, g, take):
    """Что о классе и роде базы говорит цель-предмет: (классы, род или None); ничего (любой предмет, стат, название не
    из игры, класс, которого игра в это место не пускает) — None."""
    if not isinstance(g, dict) or g.get('any') or g.get('part') or g.get('stat'):
        return None
    title = g.get('title') if isinstance(g.get('title'), str) else ''
    spec = gamedata.group_spec(cat, title) if title else None
    if spec:
        cls, kind = slotwear.spec_parts(spec)
        return ([cls], kind) if cls in take else None
    recs = [b for b in (gamedata.named_bases(cat, title, take)[1] if title else []) if b.get('class') in take]
    if recs:
        classes = list(dict.fromkeys(b['class'] for b in recs))
        kinds = {_kind(b) for b in recs}
        return classes, (kinds.pop() if len(kinds) == 1 else None)
    gear = g.get('gear')            # прежнее поле «что за вещь» — у цели, название которой игра не знает
    if isinstance(gear, str) and gear.strip():
        cls, kind = slotwear.spec_parts(gear)
        return ([cls], kind) if cls in take else None
    return None


def _line(g, idx):
    return g['use'] if g.get('use') in idx else None


def derive(cat, goals, steps, extra=(), on=(), sought=None):
    """Места игры с периодами, выведенными из целей плана: [{id, name, takes, hand?, place, wear}]. sought — план, чьи записи «Ищем»
    (seek.rows) ложатся в периоды (wear: seek); период заводит и одна такая запись. extra — места из
    OPTIONAL, которые плану нужны (apply), — после мест пояса; on — исключения рук плана (exceptions)."""
    idx = slotwear.step_index(steps)
    goals = [g for g in goals or () if isinstance(g, dict)]
    out = []
    for pid in IDS + tuple(p for p in OPTIONAL if p in extra):
        take = takes(cat, pid, on)
        mine = [g for g in goals if g.get('slot') == pid]
        lines, wish = [None], {ln: stats for ln, stats in seek.of_slot(sought, pid).items() if ln is None or ln in idx}
        for ln in [_line(g, idx) for g in mine] + list(wish):
            if ln not in lines:
                lines.append(ln)
        lines.sort(key=lambda ln: idx[ln] if ln else -1)
        # о чём план молчит: у рук — всё, что пускает игра, у места одного класса — он сам
        wear, prev = [], ([ONE[pid]] if pid in ONE else list(take), None)
        for ln in lines:
            classes, kinds = [], set()
            for g in mine:
                got = named(cat, g, take) if _line(g, idx) == ln else None
                if got:
                    classes += [c for c in got[0] if c not in classes]
                    kinds.add(got[1])
            if classes:
                kind = next(iter(kinds)) if len(kinds) == 1 else None
            else:
                classes, kind = prev
            rec = dict({'from': ln} if ln else {}, classes=list(classes))
            if kind:
                rec['kind'] = kind
            if wish.get(ln):
                rec['seek'] = list(wish[ln])
            wear.append(rec)
            prev = (list(classes), kind)
        rec = {'id': pid, 'name': NAMES[pid], 'takes': take, 'place': True, 'wear': wear}
        if pid in HAND:
            rec['hand'] = HAND[pid]
        out.append(rec)
    return out


def apply(cat, raw):
    """План, слоты которого — места игры с периодами из его целей (derive), а вторая рука следует за основной по
    правилам рук и закрытое место — за предметом, который его закрыл (settled). План, где слоты записал сам автор (прежний
    вид), и план без каталога рук идут как есть:
    такой план программа сначала переводит (upgrade). Повторный вызов выводит места заново — по целям, какие они сейчас."""
    if not isinstance(raw, dict) or authored(raw) or not (((cat or {}).get('hands') or {}).get('classes')):
        return raw
    extra = tuple(pid for pid, want in OPTIONAL.items() if want(raw, cat))
    return dict(raw, slots=settled(cat, raw, derive(cat, raw.get('goals'), raw.get('steps'), extra, exceptions(cat, raw), raw)))


def settled(cat, raw, slots):
    """Места (derive), периоды которых кончаются там, где игра больше ничего в место не пускает: вторая рука — free_hand,
    место, которое закрыл уникальный предмет, — shut."""
    return shut(cat, raw, free_hand(cat, raw, slots))


def shut(cat, raw, slots):
    """Место, которое закрыл уникальный предмет плана (closings), — как вторая рука при двуручном оружии (free_hand): период
    кончается на шаге, с которого предмет надет (until — шаг перед ним, cut — {at, why}); период, закрытый уже на первом своём
    шаге, не трогается — о нём скажет проверка (buildcheck.closed_findings); период, в котором план о месте молчит, закрыт хоть
    с первого шага, а открылось место снова — идёт дальше (gaps)."""
    rows = closings(cat, raw)
    if not rows:
        return slots
    idx = slotwear.step_index(raw.get('steps'))
    order, out = sorted(idx, key=idx.get), []
    for s in slots:
        mine = sorted((r for r in rows if r['slot'] == s.get('id')), key=lambda r: r['lo'])
        starts = [idx.get(p.get('from'), 0) for p in s['wear']] if mine else []
        wear = []
        for p, lo, hi in zip(s['wear'], starts, [n - 1 for n in starts[1:]] + [len(order) - 1]) if mine else ():
            p, quiet = dict(p), slotwear.silent(s, raw.get('goals'), idx, p.get('from'))
            for r in mine:
                at, to = max(r['lo'], lo), min(r['hi'], hi)
                if at > to or (at == lo and not quiet) or p.get('cut'):
                    continue
                cut = {'at': order[at], 'why': tr('место закрывает «%s»') % i18n.ItemName.short(r['goal']['title'])}
                if quiet and to < hi:
                    p['gaps'] = [*(p.get('gaps') or ()), dict(cut, to=order[to + 1])]
                    continue
                p['cut'] = cut
                if at > lo:
                    p['until'] = order[at - 1]
            wear.append(p)
        out.append(dict(s, wear=wear) if mine else s)
    return out


def free_hand(cat, raw, slots):
    """Вторая рука следует за основной по правилам игры (их решение 2026-12-15: «По правилам рук»; их слова: «хочется
    единообразия с умениями, когда предмет это единица которую можно снять, а не задавать "надеть ничего"»). Период
    второй руки кончается на шаге, с которого основная рука по плану берёт то, с чем его не надеть (двуручное оружие,
    второй скипетр…): дальше вторая рука свободна, пока не начнётся её следующий период. У такого периода until — шаг
    перед этим, cut — {at: шаг, с которого вторая рука свободна, why: почему — словами правил рук}. Исключения («Кровь
    гиганта», «Орудия власти») — по узлам версий дерева и Восхождения этапов и по уникальным предметам на этом шаге
    (exceptions_at); какие узлы их дают, сервер кладёт в каталог (_handNodes: hands.exception_nodes), без них узлы не в счёт.
    Период, который рядом с основной рукой
    не надеть уже на его первом шаге, не трогается: это ошибка плана, о ней скажет проверка (buildcheck.hand_findings).

    Период, в котором план о второй руке молчит (slotwear.silent), — не желание автора, а всё, что игра в неё пускает: она
    свободна, пока в неё ничего не надеть, — хоть с первого своего шага (тогда у периода cut без until). Основная рука или узел
    снова что-то пускают — период идёт дальше, а промежуток, где рука свободна, лежит в нём: gaps — [{at, why, to: шаг, с
    которого она снова нужна}], по порядку шагов."""
    steps = [s for s in raw.get('steps') or () if isinstance(s, dict) and s.get('id')]
    idx = slotwear.step_index(steps)
    order = [s['id'] for s in steps]
    role = {h: pid for pid, h in HAND.items()}
    by = {s.get('id'): s for s in slots if isinstance(s, dict)}
    main, off = by.get(role.get(hands_rules.MAIN)), by.get(role.get(hands_rules.OFF))
    if not main or not off or not order:
        return slots
    raw = dict(raw, steps=steps, stages=[st for st in raw.get('stages') or () if isinstance(st, dict) and st.get('id')])
    nodes_of = (cat or {}).get('_handNodes') or {}
    items = item_exceptions(cat, raw)
    roles = {hands_rules.MAIN: main['id'], hands_rules.OFF: off['id']}
    made = {}

    def rules(pos):
        on = frozenset(exceptions_at(raw, nodes_of, items, pos, pos))
        if on not in made:
            made[on] = hands_rules.Rules(cat, roles, set(on))
        return made[on]

    def why(rl, fit, cls):
        # узел исключения — его названием: «нужен узел «Царь дикой природы (Lord of the Wilds)»»
        rl.names = rl.names or hands_rules.node_words(cat, None, nodes_of)
        return (hands_rules.words(rl, fit, cls) or {}).get('why')

    def start(p):
        return idx[p['from']] if p.get('from') in idx else 0

    held = [m for m in main.get('wear') or () if isinstance(m, dict)]
    # шаги, с которых сменяются исключения: новый этап (его дерево), предмет с исключением надет или снят
    turns = ({idx.get(st.get('from')) for st in raw['stages']} | {x for a, b, _ in items for x in (a, b + 1)}) - {None}
    wear = [dict(p) for p in off.get('wear') or () if isinstance(p, dict)]
    for k, p in enumerate(wear):
        lo = start(p)
        hi = start(wear[k + 1]) - 1 if k + 1 < len(wear) else len(order) - 1
        quiet, cut, gaps = slotwear.silent(off, raw.get('goals'), idx, p.get('from')), None, []
        # шаги, с которых пара рук другая: у основной новый период; у руки, о которой план молчит, — и другие исключения
        for at in sorted({start(m) for m in held} | (turns if quiet else set())):
            mains = next((m.get('classes') for m in reversed(held) if start(m) <= at), None)
            if not (lo < at + quiet <= hi + quiet) or not mains or not p.get('classes'):
                continue
            rl = rules(at)
            fits = any(rl.valid(cm, co) for cm in mains for co in p['classes'])
            if fits and cut:
                gaps.append(dict(cut, to=order[at]))
                cut = None
            if fits or cut:
                continue
            no = [(rl.fit(hands_rules.OFF, c, {hands_rules.MAIN: mains[0]}), c) for c in p['classes']]
            # класса план не назвал — причина в самом оружии («двуручное»), а не в узле, с которым встал бы один из них
            fit, cls = next((x for x in no if quiet and x[0].get('code') == 'two'), no[0])
            cut = {'at': order[at], 'why': why(rl, fit, cls)}
            if not quiet:
                break
        if cut:
            if idx[cut['at']] > lo:
                p['until'] = order[idx[cut['at']] - 1]
            p['cut'] = cut
        if gaps:
            p['gaps'] = gaps
    return [dict(s, wear=wear) if s is off else s for s in slots]


# --- перевод прежнего вида ---------------------------------------------------------------------------------------------

def mapping(cat, slots):
    """Записанные автором слоты -> места игры: {id слота: id места}. Сначала по id (слот уже зовётся как место), потом
    руки — по таблице рук (hands.which), потом по классу (два слота одного класса — по порядку). Чего не узнать —
    того в ответе нет (цель такого слота останется с ним — проверка плана скажет, что слота нет)."""
    out, used = {}, set()
    rows = [s for s in slots or () if isinstance(s, dict) and isinstance(s.get('id'), str)]
    for s in rows:
        if s['id'] in IDS and s['id'] not in used:
            out[s['id']] = s['id']
            used.add(s['id'])
    roles = hands_rules.which(cat, [s for s in rows if s['id'] not in out])
    for role, sid in roles.items():
        pid = next((p for p, h in HAND.items() if h == role), None)
        if pid and pid not in used and sid not in out:
            out[sid] = pid
            used.add(pid)
    for s in rows:
        if s['id'] in out:
            continue
        cl = set(slotwear.classes_of(s))
        pid = next((p for p in IDS if p in ONE and p not in used and cl and cl <= {ONE[p]}), None)
        if pid:
            out[s['id']] = pid
            used.add(pid)
    return out


def _group(cat, cls, kind):
    """Группа игры для класса и рода: (название, описание базы) — «Шлемы · Энергощит (Helmet · Energy Shield)»,
    «Helmet int_armour»; группы такого рода нет — группа класса; нет и её — None."""
    rows = gamedata.base_groups(cat)['rows'].get(cls) or []
    pick = next((r for r in rows if kind and r['spec'] == '%s %s' % (cls, kind)), None) or next(
        (r for r in rows if r['spec'] == cls), None)
    return (pick['name'], pick['spec']) if pick else None


def _slug(text):
    return re.sub(r'[^a-z0-9]+', '-', (text or '').lower()).strip('-')


def wishes(cat, slots, goals, steps, where, on=()):
    """Цели-группы, которые сохраняют то, что период записанного слота говорил о классе и роде, когда его цели-предметы
    класса не называют: [(место, цель)]. Период, где цель-предмет класс называет, ничего не добавляет. on — исключения рук
    плана (exceptions)."""
    idx = slotwear.step_index(steps)
    ids = {g.get('id') for g in goals or () if isinstance(g, dict)}
    out = []
    for s in slots or ():
        pid = where.get(s.get('id')) if isinstance(s, dict) else None
        if not pid:
            continue
        take = takes(cat, pid, on)
        for per in slotwear.periods(s, goals or [], idx):
            items = [g for g in goals or () if isinstance(g, dict) and g.get('slot') == s['id'] and not g.get('part')
                     and _line(g, idx) == per['from']]
            if any(named(cat, g, take) for g in items):
                continue
            classes = [c for c in per['classes'] if c in take]
            if not classes or (set(classes) == set(take) and not per.get('kind')):
                continue
            for cls in classes:
                grp = _group(cat, cls, per.get('kind'))
                if not grp:
                    continue
                title, spec = grp
                base = '%s-%s' % (pid, _slug(spec))
                gid, n = base, 2
                while gid in ids:
                    gid, n = '%s-%d' % (base, n), n + 1
                ids.add(gid)
                rec = {'id': gid, 'slot': pid, 'title': title}
                if per['from']:
                    rec['use'] = per['from']
                out.append((pid, rec))
    return out


def _remap_tree(sec, where):
    if not isinstance(sec, dict):
        return sec
    out = dict(sec)
    for key in ('versions', 'phases'):
        if isinstance(sec.get(key), list):
            out[key] = [dict(v, items=[dict(x, slot=where.get(x.get('slot'), x.get('slot'))) if isinstance(x, dict) else x
                                       for x in v['items']])
                        if isinstance(v, dict) and isinstance(v.get('items'), list) else v for v in sec[key]]
    return out


def with_amulet(build):
    """Узел, который версия дерева берёт с предмета, а с какого — в файле не записано (его правили руками), — с амулета:
    узлы зачаровывают на нём. Всё записано, или амулета в билде нет, — тот же build."""
    sec = build.get('tree') if isinstance(build, dict) else None
    phases = sec.get('phases') if isinstance(sec, dict) else None

    def rows(ph):
        return ph['items'] if isinstance(ph, dict) and isinstance(ph.get('items'), list) else ()

    def bare(x):
        return isinstance(x, dict) and x.get('slot') is None
    if not isinstance(phases, list) or not any(bare(x) for ph in phases for x in rows(ph)):
        return build
    pid = next(p for p, c in ONE.items() if c == 'Amulet')
    if authored(build):
        pid = next((s['id'] for s in build['slots'] if isinstance(s, dict) and s.get('id') and ONE[pid] in slotwear.classes_of(s)), None)
    if not pid:
        return build
    return dict(build, tree=dict(sec, phases=[
        dict(ph, items=[dict(x, slot=pid) if bare(x) else x for x in rows(ph)]) if any(map(bare, rows(ph))) else ph for ph in phases]))


def upgrade(cat, build, steps):
    """Файл билда, где слоты записал автор (прежний вид), — в новом: слотов нет (раздел slots пуст), цели названы местами
    игры, к ним добавлены цели-группы, которые хранят то, что говорили периоды (wishes); свои списки статов этапов
    и узлы с предметов в версиях дерева — тоже по местам. Переводить нечего (или нет каталога рук) — тот же build."""
    if not isinstance(build, dict) or not authored(build) or not (((cat or {}).get('hands') or {}).get('classes')):
        return build
    slots = [s for s in build['slots'] if isinstance(s, dict) and s.get('id')]
    goals = [g for g in build.get('goals') or []]
    where = mapping(cat, slots)
    added = wishes(cat, slots, goals, steps, where, exceptions(cat, build))
    out = []
    for g in goals:
        if isinstance(g, dict) and g.get('slot') in where:
            g = dict(g, slot=where[g['slot']])
        out.append(g)
    for pid, rec in added:
        # цель-группа — за последней целью своего места (в файле цели места стоят вместе)
        at = max((k for k, g in enumerate(out) if isinstance(g, dict) and g.get('slot') == pid), default=len(out) - 1)
        out.insert(at + 1, rec)
    new = dict(build, slots=[], goals=out)
    if isinstance(build.get('stages'), list):
        new['stages'] = [dict(st, slotStats={where.get(k, k): v for k, v in st['slotStats'].items()})
                         if isinstance(st, dict) and isinstance(st.get('slotStats'), dict) else st for st in build['stages']]
    for key in ('tree', 'atlas', 'ascendancy'):
        if key in build:
            new[key] = _remap_tree(build[key], where)
    return new
