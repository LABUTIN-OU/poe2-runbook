# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Стат героя целиком — так, как его считает игра.

    итог = (база героя + все плоские прибавки) × (1 + сумма «увеличений» / 100) × произведение (1 + «more» / 100)

  * база героя — здоровье и мана по уровню и атрибутам (раздел hero таблицы статов каталога: 28 здоровья на 1 уровне,
    +12 за уровень, +2 за единицу силы; мана — 34, +4, +2 за интеллект), уклонение — 7;
  * плоские прибавки — собственные числа предметов («Энергетический щит: 249»: проценты самого доспеха уже внутри),
    их строки, узлы дерева и Восхождения, награды маршрута из лога;
  * прибавка от числа на надетом предмете (слой byItem: «+1 к уклонению за каждые 1 энергетического щита на надетом
    шлеме», «+1 к максимуму энергетического щита за каждые 12 уклонения на надетом нательном доспехе») — тоже плоская:
    считается от числа, как оно написано на предмете (item_number: подсказки игры «Броня предмета», «Энергетический щит
    предмета»), целым вниз по каждой строке; дальше на неё действуют все проценты героя;
  * «увеличения» — проценты со всех источников складываются в один; «… с надетого щита» (слой from) — такой же процент, но
    только к собственному числу одной вещи: он складывается с общими, а не множит их (шлем 283 ЭЩ при общих 156% и 70%
    «от надетого шлема» — это 283 × 3,26);
  * «больше» одной вещи (слой fromMore: «На 50% больше брони от надетого нательного доспеха») множит только её число;
  * «more» перемножаются: значения одного свойства игры со всех источников сначала складываются, разные свойства игры —
    перемножаются (у строки слоя more — её свойство игры, gid);
  * у сопротивлений — сумма, порог (75 и прибавки к нему, слой capUp; выше 90, capMax, порога нет — подсказка игры «Maximum
    resistances cannot be raised above 90%»; строка «Ваш максимум сопротивлений: 78%», слой capSet, — сам порог, прибавки к нему
    ничего не меняют) и штраф актов;
  * шанс блока — число щита и прибавки к нему («+15% к шансу блока»), на которые действуют «увеличения»; больше максимума (most:
    50% и прибавки к нему теми же слоями capUp и capSet) его не бывает: итог уже не выше него. Строка «35% базового шанса блока
    от надетого щита вместо его собственного» ставит своё число на место числа щита;
  * рунический барьер — последний запас: удар снимает его, когда здоровье кончилось (подсказка игры «Рунический барьер»).
    Число предмета («Рунический барьер: 56») — с его качеством и рунами внутри, проценты героя множат сумму. Строка «Весь
    получаемый урон обходит рунический барьер» (слой idle) числа не меняет: урона такой барьер не принимает. Барьер, который
    герой тратит сам — умением с ценой в барьере, строкой «Атаки расходуют 5% …» или узлом (слой spent), — числа не меняет тоже, но
    к удару его может не быть: в запас он не идёт (bossdanger.hero_of);
  * строка, что меняет сам счёт стата: стата у героя нет (zero: «У вас отсутствует мана»), итог — во сколько-то раз (times:
    «50% less Spirit», «Сопротивление хаосу удваивается»), здоровье и мана за единицу атрибута — другие (inherent: «Кровь
    гиганта» — вдвое меньше здоровья от силы);
  * один стат из другого — до процентов: доля (convert), весь целиком (convertAll: «Мистический накопитель» — весь энергощит
    в ману, «Стальные нервы» — всё уклонение в броню) или прибавка, от которой первый не убывает (gain); от итога героя
    (byHero: «+1 к максимуму маны за каждые 6 максимума здоровья», «… за каждые 10 интеллекта»). Поэтому статы считаются
    по порядку: сначала те, из которых берут (_groups);
  * стат с «больше» из строк плана (свой стат, свойство-стат: above в таблице — gamedata.layers_of) — на сколько
    процентов итог выше базы: база 100, строки, что складываются, — плоские прибавки к ней, итог − 100:
    (100 + сумма) × произведение (1 + «больше» / 100) − 100.

Какое свойство игры в какой слой идёт, говорит таблица статов каталога: ids — плоские, прочие слои — itemstats.LAYERS и
KEYED; правила о числах самих узлов — её раздел passives (hero_values), о самом ударе по герою — раздел taken (traits).
Дерево и Восхождение — числами игры из planner/static/treevalues.json (treegeo.py), награды — из событий лога (у награды коды
свойств игры и текст с числом). Атрибуты героя считает wearcheck (класс, дерево с выбором в узлах «Характеристика», награды
маршрута, снаряжение): сколько их без надетого, модель берёт у него, а надетое прибавляет сама (attrs_of) — вместе с предметом
меняются и здоровье от силы, и мана от интеллекта. Округляет их одна функция на всю программу — attr_total.

Чистые функции: на входе каталог, взятые узлы, события и паспорта надетых вещей, на выходе числа.
"""
import math
import re

import gamedata
import hands
import itemstats

RE_NUM = re.compile(r'[+-]?\d+(?:[.,]\d+)?')
ATTRS = ('str', 'dex', 'int')


def _num(x):
    x = round(x, 1)
    return int(x) if x == int(x) else x


def _table(cat):
    return ((cat or {}).get('stats') or {}).get('stats') or {}


def attr_total(flat, inc):
    """Атрибут героя: сумма числом flat (класс, дерево, награды, надетое) с повышением на inc процентов — целым, к ближайшему
    (половина — вверх), как в окне героя: 137 с повышением на 7% — 146,59, это 147, и камень с требованием 147 у такого героя
    работает. Дробь самой суммы (половина бонуса фокуса при посохе) отбрасывается до повышения: число предмета у игры целое.
    Меньше нуля атрибута не бывает: «-1 ко всем характеристикам за уровень» забирает не больше, чем есть."""
    return max(0, int((math.floor(flat + 1e-9) * (100 + inc) + 50) // 100))


def attr_flat(total, inc):
    """Сколько атрибута числом нужно, чтобы с повышением на inc процентов вышло не меньше total (обратное к attr_total)."""
    return int(-((50 - total * 100) // (100 + inc)))


def attr_inc(inc, more=1):
    """Процент к атрибуту целиком, каким его берут attr_total и attr_flat: повышение на inc процентов, а «20% less Attributes»
    (more — 0,8) множит уже повышенное: 10% и 0,8 — это −12%."""
    x = round((100 + inc) * more - 100, 6)
    return int(x) if x == int(x) else x


def attr_pct(cat, items):
    """На сколько процентов надетое (items — [(паспорт, класс)]) повышает атрибуты («8% увеличение силы», «5% увеличение
    характеристик»; свойства — pct в записи атрибута таблицы статов): {атрибут: процент}."""
    if not any((p or {}).get('asked') for p, _cls in items):
        return dict.fromkeys(ATTRS, 0)
    table, rows = _table(cat), [x for p, _cls in items for x in (p or {}).get('asked') or ()]
    of = {a: (table.get(a) or {}).get('pct') or () for a in ATTRS}
    return {a: _num(sum([x['v'] for x in rows if x['gid'] in of[a]])) for a in ATTRS}


def attrs_of(cat, ctx, items):
    """Атрибуты героя в надетом items ([(паспорт, класс)], числами героя — hands.handed): сколько их без надетого (attrFree у ctx:
    {атрибут: (сумма числом, повышение в процентах, множитель «20% less Attributes»)} — wearcheck) и что даёт надетое, числом и
    процентом (attr_pct). Сколько их без надетого, не сказано — те, что названы (attrs): с предметом такие не меняются."""
    out, free = dict((ctx or {}).get('attrs') or {}), (ctx or {}).get('attrFree') or {}
    if free:
        pct, worn = attr_pct(cat, items), [p['stats'] for p, _cls in items if p and p.get('stats')]
        for a, (flat, inc, more) in free.items():
            out[a] = attr_total(flat + sum([stats[a] for stats in worn if a in stats]), attr_inc(inc + pct[a], more))
    return out


def by_attrs(cat, ctx, items=()):
    """Статы, которые герою даёт атрибут: {стат: [атрибут]} — здоровье от силы и мана от интеллекта (раздел hero таблицы статов) и
    строки «за каждые 10 интеллекта» (byHero) узлов, наград (ctx) и надетого (items). Пусто, когда атрибуты с предметом не меняются
    (attrs_of)."""
    if not (ctx or {}).get('attrFree'):
        return {}
    table = _table(cat)
    out = {sid: list(r['per']) for sid, r in (((cat or {}).get('stats') or {}).get('hero') or {}).items() if r.get('per') and sid in table}
    for sid, rec in _tying(ctx, items):
        for gid in rec.get('byHero') or ():
            of = ((table[sid].get('byHero') or {}).get(gid) or {}).get('of') if sid in table else None
            if of in ATTRS and of not in out.setdefault(sid, []):
                out[sid].append(of)
    return out


def _route(cat, gid):
    """Куда идёт свойство игры у героя: [(стат, слой, класс)] — слой flat (ids таблицы) или слой модели. Свойство
    самой вещи (local) у героя не бывает."""
    out = [(sid, 'flat', None) for sid, field in itemstats.stat_index(cat).get(gid, ()) if field == 'ids']
    return out + list(itemstats.layer_index(cat).get(gid, ()))


def modelled(cat, sid):
    """Считает ли модель стат иначе, чем сумму чисел вещей: у него есть «увеличение», «more», увеличение одной вещи
    или база героя (здоровье, ЭЩ, броня, уклонение, мана, дух). У такого стата сравнение меряет итог героя."""
    st = _table(cat).get(sid) or {}
    hero = ((cat or {}).get('stats') or {}).get('hero') or {}
    return bool(st.get('inc') or st.get('more') or st.get('from') or sid in hero)


def numbers_of(rule):
    """Какие числа предмета складывает строка «за каждые N …» (слой byItem): одно или несколько — «за каждые 5 брони и
    уклонения на надетом нательном доспехе»: сначала сумма, потом «за каждые»."""
    return rule['of'] if isinstance(rule['of'], list) else [rule['of']]


def item_number(p, of):
    """Число на самом предмете, от которого игра считает строки «за каждые N … на надетом …» (слой byItem): of — стат, чьё
    свойство предмет несёт («Энергетический щит: 81» — со своими процентами, качеством и вставками, без увеличений героя), или
    req.<атрибут> — требование предмета, или worn — сам предмет: надет — единица («Body Armour grants 15% increased maximum
    Life»). Нет такого — 0."""
    if of == 'worn':
        return 1 if p else 0
    if of.startswith('req.'):
        return ((p or {}).get('req') or {}).get(of[4:]) or 0
    return sum(x['v'] for x in ((p or {}).get('parts') or {}).get(of) or () if x['src'] == 'property')


def by_item(rule, v, items):
    """Прибавка к стату от числа на надетых предметах (слой byItem): rule — правило строки в таблице статов {of — какое число
    (numbers_of), on — классы предметов, per — за сколько}, v — число строки, items — [(паспорт, класс)]. «+2 к броне за каждые 1 …» —
    v за каждые per, «+1 … за каждые 12 …» (per — x) — по одному за каждые v, «150% от …» (per — %) — доля. Целое вниз."""
    return _per(rule, v, sum(item_number(p, of) for p, cls in items if cls in rule['on'] for of in numbers_of(rule)))


def _per(rule, v, n):
    """Сколько даёт строка с числом v «за каждые …» от числа n по правилу rule: per — за сколько (число, x — число самой строки и
    есть «за каждые», % — доля); from — с какого n строка работает вся («… при 10 красных камнях поддержки»). Целое вниз."""
    if rule.get('from') is not None:
        return v if n >= rule['from'] else 0
    if rule['per'] == '%':
        return math.floor(n * v / 100.0 + 1e-9)
    if rule['per'] == 'x':
        return math.floor(n / float(v) + 1e-9) if v > 0 else 0
    return v * math.floor(n / float(rule['per']) + 1e-9)


def rate(rule, v):
    """Сколько стата строка «от числа на надетом предмете» (слой byItem) даёт за единицу этого числа — без округления."""
    if rule['per'] == '%':
        return v / 100.0
    if rule['per'] == 'x':
        return 1.0 / v if v > 0 else 0.0
    return v / float(rule['per'])


def feeds(cat, ctx, items=()):
    """Строки «от числа на надетом предмете» (слой byItem), что действуют у героя, — узлов и наград (ctx) и самих предметов
    (items — [(паспорт, класс)]): {стат: [(какое число предмета, классы предметов, правило, число строки)]} — по записи на каждое
    число строки (numbers_of). По ним видно, какие статы героя сменятся вместе с числом предмета, хотя самого стата на нём нет."""
    table, out = _table(cat), {}

    def add(sid, gid, v):
        rule = ((table.get(sid) or {}).get('byItem') or {}).get(gid)
        if rule:
            out.setdefault(sid, []).extend((of, rule['on'], rule, v) for of in numbers_of(rule))
    for sid, rec in ((ctx or {}).get('fixed') or {}).items():
        for gid, vs in (rec.get('byItem') or {}).items():
            for x in vs:
                add(sid, gid, x[0])
    for p, _cls in items:
        for x in (p or {}).get('layered') or ():
            if x['layer'] == 'byItem':
                add(x['stat'], x['cls'], x['v'])
    return out


def _of(table, sid, gid):
    """От какого стата таблицы приходит прибавка byHero gid стата sid; None — от атрибута или счёта героя (counts), а не стата."""
    of = (((table.get(sid) or {}).get('byHero') or {}).get(gid) or {}).get('of')
    return of if of in table and of not in ATTRS else None


def _links(table, sid, rec):
    """Пары (из какого стата, в какой), что связывают строки rec стата sid: слои itemstats.LINKS и byHero от стата."""
    out = [(sid, to) for layer in ('convert', 'convertAll') for to in rec.get(layer) or ()]
    out += [(frm, sid) for layer in ('gain', 'capGain') for frm in rec.get(layer) or ()]
    return out + [(of, sid) for of in (_of(table, sid, gid) for gid in rec.get('byHero') or ()) if of]


_TIES = {}          # id строк контекста -> (они, таблица, пары): у тысяч сравнений «Крафта» узлы и награды одни и те же


def _ties(table, fixed):
    """Пары статов, что связывают строки узлов и наград (_links; fixed контекста), — раз на контекст."""
    got = _TIES.get(id(fixed)) if fixed else (fixed, table, [])
    if got is None or got[0] is not fixed or got[1] is not table:
        if len(_TIES) > 100:
            _TIES.clear()
        got = _TIES[id(fixed)] = (fixed, table, [pair for sid, rec in fixed.items() for pair in _links(table, sid, rec)])
    return got[2]


def binds(p):
    """Есть ли на предмете строка, с которой герой получает один стат от другого или от числа предмета (feeds, turned)."""
    return any(x['layer'] in itemstats.LINKS or x['layer'] in ('byItem', 'byHero') for x in (p or {}).get('layered') or ())


def tied(cat, p):
    """Пары статов героя (из какого, в какой), которые связывает надетый предмет (_links)."""
    table = _table(cat)
    return [pair for x in (p or {}).get('layered') or () if x['layer'] in itemstats.LINKS or x['layer'] == 'byHero'
            for pair in _links(table, x['stat'], {x['layer']: {x['cls']: ()}})]


def _joined(only, ties):
    """Статы only и все, что связаны с ними парами ties — хоть через третий стат: меняются они вместе."""
    only = set(only)
    while True:
        more = {sid for pair in ties if not only.isdisjoint(pair) for sid in pair} - only
        if not more:
            return only
        only |= more


def turned(cat, ctx, items=()):
    """Статы, которые у героя делаются из другого стата — строкой узла, награды (ctx) или надетого (items — [(паспорт, класс)]):
    «5% максимума здоровья превращается в ЭЩ», «Convert 100% of maximum Energy Shield to maximum Mana», «+1 к максимуму маны за
    каждые 6 максимума здоровья», — и те, что даёт атрибут (by_attrs: здоровье от силы): {какой: [из каких]}. Меняются вместе с ним,
    хотя самого стата на предмете нет."""
    table, out = _table(cat), {}
    for sid, rec in _tying(ctx, items):
        for frm, to in _links(table, sid, rec):
            if frm not in out.setdefault(to, []):
                out[to].append(frm)
    for sid, attrs in by_attrs(cat, ctx, items).items():
        out[sid] = out.get(sid, []) + attrs
    return out


def _tying(ctx, items):
    """Строки героя, что могут связать стат с другим (_links): [(стат, {слой: {ключ: …}})] — ctx (context) и надетого items."""
    return list(((ctx or {}).get('fixed') or {}).items()) + [
        (x['stat'], {x['layer']: {x['cls']: ()}}) for p, _cls in items for x in (p or {}).get('layered') or ()
        if x['layer'] in itemstats.LINKS or x['layer'] == 'byHero']


def turned_whole(ctx, items=()):
    """Статы, которые герой превращает в другой целиком («Converts all Evasion Rating to Armour», «Convert 100% of maximum Energy
    Shield to maximum Mana» — узлом или надетым предметом): {какой: в какой}. Два навстречу друг другу не в счёт."""
    out = {sid: to for sid, rec in _tying(ctx, items) for to in rec.get('convertAll') or ()}
    return {sid: to for sid, to in out.items() if to not in out}


def gives(stats, sid, whole):
    """Сколько стата sid приходит герою от чисел предмета stats, когда один стат целиком становится другим (whole — turned_whole):
    уклонение доспеха с «Преобразует всю броню в уклонение» — с его бронёй вместе, а брони герою от него нет."""
    return 0 if sid in whole else stats.get(sid, 0) + sum(stats.get(x, 0) for x, to in whole.items() if to == sid)


def sources(sid, fed, turns, cls=None, shut=()):
    """Статы, строка с которыми на предмете класса cls (None — любого) меняет стат sid героя: он сам — кроме стата, которого
    надетое герою не даёт (shut — notFromGear), — статы, от чьего числа на таком предмете он приходит (fed — feeds), и всё то же
    для статов, что узел в него превращает (turns — turned)."""
    out, seen, todo = [], set(), [sid]
    while todo:
        s = todo.pop(0)
        if s in seen:
            continue
        seen.add(s)
        out += [x for x in ([] if s in shut else [s]) + [row[0] for row in fed.get(s, ()) if cls is None or cls in row[1]] if x not in out]
        todo += turns.get(s, [])
    return out


def item_layers(p, sid):
    """Слои модели героя на вещи по стату: {(слой, класс): сумма} — «12% увеличение максимума ЭЩ» на амулете. Превращение
    («5% максимума здоровья превращается в ЭЩ») — и у того, кому оно даёт: ключ — от какого стата; тот, от которого берут сверх
    (gain: «Дарует 5% от максимума здоровья в виде дополнительного максимума рунического барьера»), от строки не меняется."""
    out = {}
    for x in (p or {}).get('layered') or ():
        k = ((x['layer'], x.get('cls')) if x['stat'] == sid else
             (x['layer'], x['stat']) if x['layer'] in ('convert', 'convertAll') and x.get('cls') == sid else None)
        if k is not None:
            out[k] = _num(out.get(k, 0) + x['v'])
    return out


def _add(parts, sid, layer, v, src, cls=None, gid=None):
    rec = parts.get(sid)
    if rec is None:
        rec = parts[sid] = dict({k: [] for k in ('flat',) + itemstats.LAYERS}, **{k: {} for k in itemstats.KEYED})
    if layer in itemstats.KEYED:
        # ключ — класс вещи, стат или свойство игры (itemstats.layer_index); у fromMore — и свойство (more_mult)
        rec[layer].setdefault(cls, []).append((v, src, gid) if layer == 'fromMore' else (v, src))
    elif layer == 'more' and gid is not None:
        rec[layer].append((v, src, gid))                     # «больше» — с его свойством игры (more_mult)
    else:
        rec[layer].append((v, src))


def more_mult(entries):
    """Множитель слоя more: [(число, источник[, свойство игры])] — значения одного свойства игры складываются, разные
    перемножаются; строка без свойства игры — своим множителем (как прежде)."""
    by, out = {}, 1.0
    for x in entries or ():
        if len(x) > 2 and x[2] is not None:
            by[x[2]] = by.get(x[2], 0) + x[0]
        else:
            out *= 1 + x[0] / 100.0
    for v in by.values():
        out *= 1 + v / 100.0
    return out


def hero_values(cat, values, nodes, kinds=None, near=None, also=(), effects=None):
    """Числа взятых узлов nodes такими, какими их получает герой: {id узла: [[свойство игры, число]]} — values (treevalues.json)
    с правилами раздела passives таблицы статов каталога, {свойство игры: правило}:
      * of — сорта узлов (treeplan.sorts), чьи числа свойство усиливает на столько процентов, сколько в нём самом («50% increased
        effect of Small Passive Skills»): каждое число узла — целым вниз (itemstats.share_line);
      * near и gives — строка узла даёт свойство gives столько раз, сколько взято соседних с ним узлов сорта near («+200 to
        Armour for each Connected Notable Passive Skill Allocated»).
    kinds — {id узла: сорт (treeplan.sorts)}, near — {id узла: [соседние]}; без них — числа как в файле. also — узлы, которых у
    героя ещё нет, а числа нужны (следующие по плану): какими он их получит. effects — на сколько процентов узлы меняют
    самоцветы, в чьём радиусе они стоят ({узел: %}, jewelradius.node_effects): с процентами of складываются."""
    rules = (((cat or {}).get('stats') or {}).get('passives')) or {}
    own, effects = set(nodes or ()), effects or {}
    out = {nid: (values or {}).get(nid) or [] for nid in list(nodes or ()) + [x for x in also or () if x not in own]}
    if not rules or not kinds:
        return out
    more = [(set(rules[gid]['of']), v) for nid in own for gid, v in out[nid] if (rules.get(gid) or {}).get('of')]
    for nid, rows in out.items() if more or effects else ():
        k = sum(v for of, v in more if kinds.get(nid) in of) + effects.get(nid, 0)
        if k:
            out[nid] = [[gid, itemstats.share_line(cat, gid, v, 1 + k / 100.0)] for gid, v in rows]
    for nid, rows in list(out.items()):
        for gid, v in rows:
            r = rules.get(gid) or {}
            if r.get('gives'):
                n = sum(1 for x in set((near or {}).get(nid) or ()) if x in own and kinds.get(x) == r['near'])
                out[nid] = out[nid] + ([[r['gives'], v * n]] if n else [])
    return out


def node_parts(cat, values, nodes, src='tree'):
    """Что дают узлы (values — treevalues.json: {id узла: [[код свойства, значение]]}, nodes — id взятых узлов) по
    статам героя и слоям: {стат: {flat и слои itemstats.LAYERS — [(число, источник)], слои KEYED — {ключ: [(число,
    источник)]}}}.
    Свойство, которое идёт в стат несколькими кодами одного слоя, считается один раз. Числа дерева — числа игры, со знаком:
    у «меньше — лучше» в стат идёт размер уменьшения (gamedata.way), как со строки предмета."""
    parts = {}
    for nid in nodes or ():
        for gid, v in (values or {}).get(nid) or ():
            seen = set()
            for sid, layer, cls in _route(cat, gid):
                if (sid, layer, cls) not in seen:
                    seen.add((sid, layer, cls))
                    _add(parts, sid, layer, gamedata.way(cat, gid) * v, src, cls, gid)
    return parts


def either_parts(cat, values, nodes, src='tree'):
    """Увеличения узлов, что действуют попеременно (either таблицы статов — свойства игры по состояниям, из которых герой всегда в
    одном: «если недавно вы получали удар» и «если не получали»), — частями node_parts. В счёт идёт то, что верно в любом из
    состояний, — меньшая из сумм: «Стратегия бегства» (+100% и −30%) с «Тщательным планированием» (−30% и +100%) — это +70% всегда,
    одна строка «+40%, если …» — ничего, одна «Стратегия бегства» — −30%."""
    got, parts = {}, {}
    for nid in nodes or ():
        for gid, v in (values or {}).get(nid) or ():
            got[gid] = got.get(gid, 0) + gamedata.way(cat, gid) * v
    for sid, st in _table(cat).items():
        v = min((sum(got.get(gid, 0) for gid in ids) for ids in st.get('either') or ()), default=0)
        if v:
            _add(parts, sid, 'inc', _num(v), src)
    return parts


# раз в сколько секунд удар доходит до героя у босса и среди обычных монстров: он снимает все ступени защиты разом (staged)
BOSS_GAP, CROWD_GAP = 8.0, 3.0


def stood(most, every, gap):
    """Сколько ступеней из most стоит на герое в среднем, когда приходит удар: ступень прибывает за every секунд, а удар, что снимает их
    все, доходит раз в gap секунд."""
    return sum(math.exp(-n * every / gap) for n in range(1, int(most) + 1))


def staged(stages):
    """{стат: во сколько раз он больше (у босса, среди обычных монстров, со всеми ступенями — как в окне персонажа, пока по герою не попали)} —
    stages: [(стат, % за ступень, сколько ступеней, за сколько секунд ступень)]."""
    out = {}
    for sid, pct, most, every in stages or ():
        was = out.get(sid) or (1.0, 1.0, 1.0)
        out[sid] = tuple(k * (1 + pct * n / 100.0) for k, n in zip(was, (stood(most, every, BOSS_GAP), stood(most, every, CROWD_GAP), most)))
    return out


def seen(t):
    """Число стата, каким его показывает окно персонажа: рядом компаньон, и все ступени умений на месте (shown у totals). Итог (total) меньше:
    им меряют удар босса, когда герой один и часть ступеней снята."""
    n, k = (t or {}).get('total'), (t or {}).get('shown')
    if n is None or not k:
        return n
    whole = t['whole'] if abs(t['whole'] - n) <= 0.5 + 1e-6 else n
    return math.floor(whole * k + 0.5)


def shown(tot):
    """Статы, чьё число в окне персонажа другое (seen), — ((стат, число), …): их помнят рядом с итогами (craftdesk.seen_in)."""
    return tuple(sorted((sid, seen(t)) for sid, t in tot.items() if t.get('shown')))


def near_parts(cat, values, nodes):
    """{стат: на сколько процентов его растят узлы, пока рядом компаньон} (near таблицы статов)."""
    of = {gid: [sid for sid, st in _table(cat).items() if gid in (st.get('near') or ())] for st in _table(cat).values() for gid in st.get('near') or ()}
    out = {}
    for nid in nodes or ():
        for gid, v in (values or {}).get(nid) or ():
            for sid in of.get(gid) or ():
                out[sid] = out.get(sid, 0) + _num(gamedata.way(cat, gid) * v)
    return out


def reward_parts(cat, events):
    """Награды маршрута из лога: у события reward — коды свойств игры (keys) и текст, в котором число награды
    («+40 к духу», «5% увеличение максимума здоровья»). Награда, которую игра пишет несколькими кодами одного стата
    («к духу» — base_spirit и base_spirit_from_equipment), идёт в стат один раз."""
    parts = {}
    for e in events or ():
        if e.get('type') != 'reward' or not e.get('keys'):
            continue
        m = RE_NUM.search(e.get('text') or '')
        if not m:
            continue
        v = float(m.group(0).replace(',', '.'))
        seen = set()
        for gid in e['keys']:
            for sid, layer, cls in _route(cat, gid):
                if (sid, layer) not in seen:
                    seen.add((sid, layer))
                    _add(parts, sid, layer, _num(v), 'reward', cls, gid)
    return parts


def reward_flat(cat, events, given=None, sids=ATTRS):
    """Сколько статам sids дают числом награды маршрута: из лога (events) и те, что закрыл не лог (given — {стат: число},
    отметка игрока). Так атрибуты героя получают «+5 к ловкости» татуировки акта 4 — до повышения дерева, как всё остальное."""
    parts = reward_parts(cat, events)
    return {sid: _num(sum(x[0] for x in (parts.get(sid) or {}).get('flat') or ()) + ((given or {}).get(sid) or 0)) for sid in sids}


def merge(*many):
    """Части статов нескольких источников — вместе."""
    out = {}
    for parts in many:
        for sid, rec in (parts or {}).items():
            for layer in ('flat',) + itemstats.LAYERS:
                for x in rec.get(layer) or ():
                    _add(out, sid, layer, x[0], x[1], None, x[2] if len(x) > 2 else None)
            for layer in itemstats.KEYED:
                for cls, vs in (rec.get(layer) or {}).items():
                    for x in vs:
                        _add(out, sid, layer, x[0], x[1], cls, x[2] if len(x) > 2 else None)
    return out


def asked(cat, values, nodes, events):
    """Числа строк, которые правило спрашивает по имени свойства игры (itemstats.asked), — узлов и наград: {свойство: [число]}."""
    want, out = itemstats.asked(cat), {}
    if want:
        for nid in nodes or ():
            for gid, v in (values or {}).get(nid) or ():
                if gid in want:
                    out.setdefault(gid, []).append(v)
        for e in events or ():
            m = RE_NUM.search(e.get('text') or '') if e.get('type') == 'reward' and want.intersection(e.get('keys') or ()) else None
            for gid in sorted(want.intersection(e['keys'])) if m else ():
                out.setdefault(gid, []).append(_num(float(m.group(0).replace(',', '.'))))
    return out


def said(ctx, items, gid):
    """Сумма чисел строки gid у героя: узлов и наград (asked контекста) и надетого (asked паспортов; items — [(паспорт, класс)])."""
    return (sum(((ctx or {}).get('asked') or {}).get(gid) or ())
            + sum(x['v'] for p, _cls in items for x in (p or {}).get('asked') or () if x['gid'] == gid))


def aura(rec, up):
    """Сколько стату дают ауры, что даруют надетые вещи: rec — его строки по слоям (слой aura: {умение: [(число, источник)]}), up — на сколько
    процентов герой их усиливает. Число — целым, к ближайшему, как в окне героя (16% с «+10%» — 17,6, это 18: снимок автора 01.01.2027);
    одну ауру двух вещей герой получает раз — сильнейшую."""
    return sum(math.floor(max(v for v, _src in vs) * (1 + up / 100.0) + 0.5 + 1e-9) for vs in (rec.get('aura') or {}).values())


ROWS = ('soak', 'rolls', 'deflect')                 # черты из нескольких чисел: чему и от чего (traits)
SIGNED = ('rolls', 'deflectInc', 'deflectMore')     # черты, у которых минус — тоже число строки: «… удачлив», «уменьшение отклонения»


def traits(cat, ctx, items=()):
    """Чем удар по этому герою отличается от удара по герою с такими же здоровьем, щитом, бронёй и сопротивлениями — строками узлов,
    наград (ctx) и надетого (items — [(паспорт, класс)]); какая строка что значит, говорит раздел taken таблицы статов. Числа — в
    процентах: {bypass — урона проходит мимо энергощита, bypassDot — то же, но только урона во времени, reserved — здоровья занято («Reserves 33% of Life», умениями — held из ctx), more — урона герой
    получает больше, moreDot — больше урона во времени, crit — больше бонус критического удара по герою, armour — больше броня
    против удара, armourCap — предел снижения физического урона, armourGone — от ударов броня не спасает: они её ломают (1), esCap — энергощит не восстанавливается выше брони (1), esGone —
    энергощит герой жертвует, как только он полон (1), noRes — (стихия, …), урону которой сопротивление героя не помеха, turn —
    ((какой урон, каким принимается, %, только от ударов), …), ci — здоровья 1, а хаос не трогает (1), soak — ((стат, какой урон, %), …):
    эта доля брони, уклонения или щита гасит его, как броня — физический, less — физический урон слабее сверх брони, rolls — ((какой
    урон, %), …): с таким шансом его бросают дважды и берут меньший (минус — больший), avoid — шанс избежать снаряда, evadeCap —
    предел шанса уклониться, deflect — ((стат, %), …): отклонение от него, deflectInc — его увеличение, deflectMore — на столько больше
    гасит отклонённый удар, blocked — столько урона доходит от заблокированного удара, blockLuck — шанс блока удачлив (1), mana —
    (сколько процентов урона, что дошёл бы до здоровья, принимает мана, сколько маны у героя)}; чего нет — того поля нет.
    Строка с числом в правиле (value) двумя источниками не складывается; предел (…Cap) из нескольких — меньший."""
    rules = (((cat or {}).get('stats') or {}).get('taken')) or {}
    got, held = {gid: sum(vs) for gid, vs in ((ctx or {}).get('asked') or {}).items() if gid in rules}, (ctx or {}).get('held') or 0
    if not got and not held and not any(x['gid'] in rules for p, _cls in items for x in (p or {}).get('asked') or ()):
        return {}           # обычный герой: таких строк ни у него, ни на вещах
    worn = hands.handed(cat, items, ctx)
    for p, _cls in worn:
        for x in (p or {}).get('asked') or ():
            if x['gid'] in rules:
                got[x['gid']] = got.get(x['gid'], 0) + x['v']
    out, turn, rows = {'reserved': held} if held else {}, [], {}
    for gid in [gid for gid in rules if gid in got]:        # по порядку правил
        r, v = rules[gid], got[gid]
        kind = r['as']
        if not v or v < 0 and kind not in SIGNED or r.get('on') and not any(p and cls in r['on'] for p, cls in worn):
            continue
        if kind == 'turn':
            turn += [(frm, r['to'], v, bool(r.get('hits'))) for frm in r['from']]
        elif kind == 'noRes':
            out['noRes'] = out.get('noRes', ()) + (r['to'],)
        elif kind in ROWS:
            for to in r.get('to') or (None,):
                key = tuple(x for x in (r.get('of'), to) if x)
                part = rows.setdefault(kind, {})
                part[key] = part.get(key, 0) + r.get('value', v * r.get('times', 1))
        elif kind in ('armourCap', 'evadeCap'):
            out[kind] = min(out.get(kind, 100), r['value'])
        elif 'value' in r or kind == 'esCap':
            out[kind] = r.get('value', 1)
        else:
            out[kind] = _num(out.get(kind, 0) + v)
    if turn:
        out['turn'] = tuple(turn)
    if out.get('mana'):         # вместе с самой маной: на сколько её хватит, решает счёт запаса (bossdanger.hero_of)
        out['mana'] = min(100, out['mana']), (totals(cat, ctx, items, detail=False, only={'mana'}).get('mana') or {}).get('total') or 0
    for kind, part in rows.items():
        out[kind] = tuple(key + (_num(v),) for key, v in sorted(part.items()) if v)
    return out


def bearing(cat, ctx, items, at):
    """Строки предмета items[at] (items — [(паспорт, класс)] надетого), что меняют сам удар по герою: [(текст строки, черты героя с нею
    одной — traits)]. Строка, чьё число черт не даёт («уменьшение получаемого урона»), и та, что достаётся не герою, не названы."""
    ctx, out = dict(ctx or {}, asked={}, held=0), []
    for x in (items[at][0] or {}).get('asked') or ():
        got = traits(cat, ctx, [(dict(p or {}, asked=[x] if i == at else []), cls) for i, (p, cls) in enumerate(items)])
        if got:
            out.append((x['text'], got))
    return out


def context(cat, tree_values=None, nodes=(), events=(), level=None, attrs=None, penalty=0, voided=(), given=None,
            attr_parts=None, not_from_gear=(), spent=(), counts=None, held=0, attr_free=None, companion=False, stages=()):
    """То, что у героя не с надетого: дерево и Восхождение (nodes — id взятых узлов, tree_values — их числа, hero_values),
    награды из лога (events), уровень героя, его атрибуты ({str, dex, int} — wearcheck), штраф сопротивлений за акты (penalty),
    voided — статы, которые дерево героя обнуляет («Maximum Life is 1»: здоровье), given — награды целей маршрута,
    которые закрыл не лог (отметка игрока): {стат: число}; attr_parts — из чего атрибуты героя ({атрибут: (сумма числом
    со всем надетым, повышение в процентах, множитель «20% less Attributes»)} — wearcheck): по ним предел атрибута узнаёт,
    сколько у героя станет, если вещь сменить (herostats.hero_attr); attr_free — то же без надетого: по ним totals считает атрибуты
    с любым набором (attrs_of); not_from_gear — статы, которых герою не даёт надетое
    (узел «Вы не можете получать дух от снаряжения»); spent — статы, которые герой тратит своими умениями (heroinput.spent);
    counts — сколько у героя того, от чего игра считает строки узлов, а в статах этого нет: камней поддержки во вставленных
    умениях по цветам (supports.str, supports.dex, supports.int, supports.each — столько есть каждого), вставок в надетом,
    кроме идолов (augments); не сказано — ноль; held — сколько процентов здоровья удерживают его умения (heroinput.life_held); companion — есть ли у него компаньон
    (heroinput.companion): по нему — near, статы рядом с компаньоном (near_parts); stages — ступени защиты его умений (heroinput.stages). Ответ —
    словарь для totals; boosts в нём — узлы, что усиливают бонусы надетых
    предметов (hands.boosts: доля предмета — hands.shares)."""
    hand = {}
    for sid, v in (given or {}).items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            _add(hand, sid, 'flat', v, 'reward')
    fixed = merge(node_parts(cat, tree_values, nodes), either_parts(cat, tree_values, nodes), reward_parts(cat, events), hand)
    # стат, который узел забирает строкой слоя zero или convertAll, — ноль: его считает totals, а не «итога нет»
    gone = {sid for sid, rec in fixed.items() if rec.get('zero') or rec.get('convertAll')}
    # строка узла, что обнуляет стат, с одним числом («Maximum Life is 1» — «Иммунитет к хаосу»): стат героя равен ему —
    # число из строки узла данных игры (voided — herostats.version_voids: {стат: {node, line}})
    becomes = {}
    for sid, info in (voided.items() if isinstance(voided, dict) else ()):
        nums = RE_NUM.findall(str((info or {}).get('line') or '')) if isinstance(info, dict) else []
        if len(nums) == 1:
            becomes[sid] = _num(float(nums[0].replace(',', '.')))
    return {'fixed': fixed, 'level': level, 'attrs': dict(attrs or {}), 'penalty': penalty or 0,
            'voided': set(voided or ()) - gone, 'becomes': becomes, 'attrParts': dict(attr_parts or {}), 'attrFree': dict(attr_free or {}),
            'notFromGear': set(not_from_gear or ()), 'spent': set(spent or ()), 'boosts': hands.boosts(cat, tree_values, nodes),
            'counts': dict(counts or {}), 'held': held or 0, 'asked': asked(cat, tree_values, nodes, events),
            'near': near_parts(cat, tree_values, nodes) if companion else {}, 'stages': staged(stages)}


def per_attr(cat, sid, lines, attr):
    """Во сколько раз строки lines (слой inherent стата sid: {свойство игры: …}) меняют то, что герой получает за единицу
    атрибута attr: «Inherent Life granted by Strength is halved» — 0,5, «Inherent bonuses gained from Attributes are doubled» — 2,
    обе — 1. Одна строка с двух источников действует один раз."""
    rules, k = (_table(cat).get(sid) or {}).get('inherent') or {}, 1
    for gid in lines or ():
        k *= (rules.get(gid) or {}).get(attr, 1)
    return k


def hero_base(cat, sid, level, attrs, inherent=None):
    """База героя без снаряжения: (число, [(слагаемое, источник)]) — по уровню и атрибутам (раздел hero таблицы
    статов; inherent — строки, что меняют счёт за атрибут: per_attr). Нет правила или уровня — (0, [])."""
    rule = (((cat or {}).get('stats') or {}).get('hero') or {}).get(sid)
    if not rule or not level:
        return 0, []
    parts = [(rule.get('start', 0) + rule.get('perLevel', 0) * (level - 1), 'level')]
    for a, k in (rule.get('per') or {}).items():
        k *= per_attr(cat, sid, inherent, a)
        if (attrs or {}).get(a) and k:
            parts.append((_num(k * attrs[a]), a))
    return sum(v for v, _ in parts), parts


def _groups(table, parts):
    """Статы таблицы в порядке счёта — группами: каждая берёт только из прежних (_links: здоровье — раньше маны, что приходит от
    него, энергощит — раньше маны, в которую превращается). Кольцо (уклонение в броню и броня в уклонение разом) — последней
    группой: там берут от сумм, какими они были до превращений."""
    need = {}
    for sid in table:
        for frm, to in _links(table, sid, parts.get(sid) or {}):
            if frm in table and to in table:
                need.setdefault(to, set()).add(frm)
    if not need:
        return [list(table)]
    out, todo = [], list(table)
    while todo:
        ready = [sid for sid in todo if need.get(sid, set()).isdisjoint(todo)]
        out.append(ready or todo)
        todo = [sid for sid in todo if sid not in ready] if ready else []
    return out


def own_mult(t, cls):
    """Сколько герой получает с единицы собственного числа предмета класса cls («Энергетический щит: 249»): увеличение этого
    предмета (from) складывается с общими, «больше» его одного (fromMore) множит только его. t — итог стата из totals."""
    if cls not in t['from'] and cls not in t['fromMore']:
        return t['mult']
    return round((1 + (t['inc'] + t['from'].get(cls, 0)) / 100.0) * t['fromMore'].get(cls, 1) * t['more'], 4)


def totals(cat, ctx, items, detail=True, only=None, index=None):
    """Статы героя целиком: {стат: {total, flat, inc, more, mult, from, fromMore, byItem, came, whole, cap?, parts}}. items —
    [(паспорт вещи, класс вещи)] надетого (паспорт — itemstats.passport или bare). flat — сумма, на которую действуют общие
    проценты (собственные числа вещей — уже с «больше» одной вещи), byItem — сколько стату дали строки «от числа на надетом
    предмете», came — сколько плоским пришло от других статов героя (превращение, прибавка, «за каждые 6 здоровья») и от атрибутов. mult —
    во сколько раз итог больше суммы плоских прибавок ((1 + inc / 100) × more): столько герой получает с каждой единицы плоского
    стата, а с единицы собственного числа вещи — own_mult: from — {класс: проценты к числу вещи этого класса}, fromMore —
    {класс: множитель его «больше»}. whole — итог до округления и вычетов. cap — порог стата с прибавками (capUp), most — так же
    максимум, выше которого стата у героя не бывает (итог уже не больше него). near — во сколько раз стат больше, пока рядом компаньон.
    turns — {класс: сколько из пришедшего (came) — числа самих вещей, ставшие этим статом}: и на них ложатся from и fromMore. total
    None — стат обнулён деревом (voided). Стата, что забрала строка (zero, convertAll), у героя нет: итог 0, mult 0.
    idle — True: урона этот стат не принимает («Весь получаемый урон обходит рунический барьер»), итог его тот же. spent —
    True: герой тратит этот стат сам — умением (spent у ctx), строкой предмета («Атаки расходуют 5% от вашего максимума рунического
    барьера …») или узлом, чьё умение на выбор его тратит; итог — тоже прежний.

    Превращение (слой convert: «5% максимума здоровья превращается в ЭЩ») — до процентов: стат теряет эту долю своей
    плоской суммы (целым числом, дробь отбрасывается), другой стат получает её плоским, и уже на неё действуют его
    «увеличения» (у здоровья собственных чисел на вещах нет: доля берётся от плоского). convertAll — так же вся сумма; gain —
    доля приходит другому стату («5% от максимума здоровья в виде дополнительного максимума рунического барьера»), а этот её
    не теряет: здоровья и маны (whole в таблице) — целым к ближайшему (9% от 2538 здоровья — 228 ЭЩ, 10% от 2857 — 286),
    уклонения и брони — как есть (8% от 2157 уклонения — 172,56 брони, 8% от 767 — 61,36): окна героев сайта лестницы, тот же
    счёт у Path of Building 2. У стата с pure — доля только этих его строк («Modifiers to Fire Resistance also grant Cold and
    Lightning Resistance»); capGain — так же его прибавки к порогу. Стат, которого у героя нет или чьё число ставит узел
    («Maximum Life is 1»), другим не даёт ничего.

    Итог стата, который модель считает иначе суммы, — целым, как в окне героя: дробь округляется (броня 825 × 1,3 = 1072,5 —
    окно пишет 1073). detail — False: без разбивки parts (крафт её не читает). only — только эти статы: каждый стат считается
    из своих частей, те же сложения в том же порядке; строка, что берёт один стат из другого (_links; у героя или на вещах),
    связывает статы — тогда и все связанные с ними (_joined), а с атрибутом — и всё, что он даёт (by_attrs). index — у only: паспорт ->
    (слои по статам, части по статам, какие статы он связывает — tied) — строки стата берутся из него, без перебора всех строк вещи
    (тот же порядок).

    Предмет, чьи бонусы герой получает долей (колчан с «увеличением бонусов от надетого колчана», фокус при посохе —
    «Орудия власти», hands.handed), — числами героя: его паспорт с долей; паспорт, уже взятый долей, — как есть."""
    items = worn = hands.handed(cat, items, ctx)
    table = _table(cat)
    ctx = ctx or {}
    fixed = ctx.get('fixed') or {}
    no_gear = ctx.get('notFromGear') or ()          # «Вы не можете получать дух от снаряжения»: чисел с надетого у стата нет
    ix = [(index(p), cls) for p, cls in items] if only is not None and index is not None else None
    if only is not None and not set(only).isdisjoint(ATTRS):
        only = set(only) | {sid for sid, by in by_attrs(cat, ctx, worn).items() if not set(only).isdisjoint(by)}
    known, base_of = {}, ((cat or {}).get('stats') or {}).get('hero') or {}

    def attrs():
        """Атрибуты героя с этим надетым (attrs_of) — раз на счёт и только когда нужны."""
        if not known:
            known.update(attrs_of(cat, ctx, worn))
        return known
    if only is not None:
        ties = _ties(table, fixed) + ([pair for i, _c in ix for pair in i[2]] if ix is not None else
                                      [pair for p, _c in items for pair in tied(cat, p)])
        only = _joined(only, ties) if ties else only
        fixed = {sid: rec for sid, rec in fixed.items() if sid in only}
        table = {sid: st for sid, st in table.items() if sid in only}
    parts = merge(fixed)
    # «… с надетого щита» и другие слои — со всех источников, включая сами вещи
    gear = {}
    if ix is not None:
        # строки только статов only — по указателю, в том же порядке вещей и строк
        for (lay, prt, _conv), cls in ix:
            for sid in only:
                for x in lay.get(sid, ()):
                    _add(parts, x['stat'], x['layer'], x['v'], x['src'], x.get('cls'), x.get('gid'))
                for x in prt.get(sid, ()) if sid not in no_gear else ():
                    g = gear.setdefault(sid, {'own': [], 'flat': [], 'base': []})
                    if x['src'] == 'base':
                        g['base'].append(x['v'])
                    elif x['src'] == 'property':
                        g['own'].append((x['v'], cls))
                    else:
                        g['flat'].append(x['v'])
        items = ()
    for p, cls in items:
        for x in (p or {}).get('layered') or ():
            if only is not None and x['stat'] not in only:
                continue
            _add(parts, x['stat'], x['layer'], x['v'], x['src'], x.get('cls'), x.get('gid'))
    for p, cls in items:
        for sid, ps in ((p or {}).get('parts') or {}).items():
            if (only is not None and sid not in only) or sid in no_gear:
                continue
            for x in ps:
                g = gear.setdefault(sid, {'own': [], 'flat': [], 'base': []})
                if x['src'] == 'base':
                    g['base'].append(x['v'])                  # штраф скорости базы: множитель, а не слагаемое
                elif x['src'] == 'property':
                    g['own'].append((x['v'], cls))
                else:
                    g['flat'].append(x['v'])
    # плоские суммы — до процентов: по ним идут превращения
    flats, bases, froms, mores, extras, gains, adds, owns = {}, {}, {}, {}, {}, {}, {}, {}
    lit = {sid: aura(rec, said(ctx, worn, itemstats.AURA_UP)) for sid, rec in parts.items() if rec.get('aura')}
    for sid, st in table.items():
        rec = parts.get(sid) or {}
        g = gear.get(sid) or {'own': [], 'flat': [], 'base': []}
        # собственные числа вещей: «больше» одной вещи множит её число, увеличение одной вещи (from) складывается с общими —
        # extras: сколько оно прибавляет сверх общих, до «больше» героя
        frm = froms[sid] = {cls: sum(v for v, _ in vs) for cls, vs in (rec.get('from') or {}).items()}
        unit = st.get('fromMore') or {}
        one = mores[sid] = {cls: max(0, more_mult([(v * unit[cls][gid], src, gid) for v, src, gid in vs]))
                            for cls, vs in (rec.get('fromMore') or {}).items()}
        own = [(v * one.get(cls, 1), cls) for v, cls in g['own']]
        extras[sid] = sum(v * frm.get(cls, 0) / 100.0 for v, cls in own)
        owns[sid] = list(g['own'])
        # прибавки от чисел на самих предметах: каждая строка — целым; куда — слой правила (layer: плоским, процентом, к порогу)
        gains[sid] = [(by_item(st['byItem'][gid], v, worn), gid) for gid, vs in (rec.get('byItem') or {}).items() for v, _ in vs]
        adds[sid] = {}
        for n, gid in gains[sid]:
            layer = st['byItem'][gid].get('layer', 'flat')
            adds[sid][layer] = adds[sid].get(layer, 0) + n
        base, bases[sid] = (0, []) if sid in ATTRS else hero_base(
            cat, sid, ctx.get('level'), attrs() if (base_of.get(sid) or {}).get('per') else None, rec.get('inherent'))
        # стат с «больше» (above): база — 100, строки, что складываются, — прибавки к ней
        flats[sid] = (sum(v for v, _ in own) + sum(g['flat']) + sum(v for v, _ in rec.get('flat') or ())
                      + adds[sid].get('flat', 0) + base + (st.get('above') or 0) + (0 if sid in itemstats.AURA_TOTAL else lit.get(sid, 0)))
    out, left, came, turns = {}, {}, {}, {}
    becomes, voided, counts, nigh = ctx.get('becomes') or {}, ctx.get('voided') or (), ctx.get('counts') or {}, ctx.get('near') or {}
    lifted = ctx.get('stages') or {}
    gives = {}          # стат -> [(кому он даёт прибавку gain, сколько процентов)]
    for sid in table:
        for frm, vs in ((parts.get(sid) or {}).get('gain') or {}).items():
            gives.setdefault(frm, []).append((sid, sum(v for v, _ in vs)))

    def pure(sid, layer):
        """Сколько стату sid дали строки только о нём (pure) — числом (ids) или к порогу (capUp)."""
        st = table[sid]
        return (sum(said(ctx, worn, gid) for gid in st.get('pure') or () if gid in (st.get(layer) or ()))
                + (sum(n for n, gid in gains[sid] if gid in st['pure']) if layer == 'ids' else 0))

    def heroic(sid, rec):
        """Прибавки byHero стата sid: от итога другого стата (он уже посчитан), от атрибута и от счёта героя (counts)."""
        for gid, vs in (rec.get('byHero') or {}).items():
            rule = table[sid]['byHero'][gid]
            of = rule['of']
            n = (attrs().get(of) if of in ATTRS else (out.get(of) or {}).get('total') if of in table
                 else counts.get(of)) or 0
            layer = rule.get('layer', 'flat')
            for v, _src in vs:
                n_in = _per(rule, v, max(0, n))
                adds[sid][layer] = adds[sid].get(layer, 0) + n_in
                if layer == 'flat' and n_in:
                    flats[sid] += n_in
                    came.setdefault(sid, []).append((n_in, of))

    def passed(sid, to, have, pct):
        """Доля pct плоской суммы have стата sid, что становится статом to: (сколько это, {класс: сколько в ней — числа самих вещей}).
        Число вещи переходит таким, какое на ней стоит: проценты к прежнему стату его не растят, а к новому — растят, и общие, и «от
        нательного доспеха» (справка игры, «Stat Conversion»; так же считает Path of Building 2, basePerSlot)."""
        own = {}
        for v, cls in owns[sid] if have else ():
            own[cls] = own.get(cls, 0) + v
        have += sum(v * (mores[to].get(cls, 1) - mores[sid].get(cls, 1)) for cls, v in own.items())
        return have if pct == 100 else have * pct / 100.0, {cls: v * pct / 100.0 for cls, v in own.items()}

    def pour(group):
        """Превращения и прибавки статов группы — от сумм, какими они были до них."""
        moves = []
        for sid in group:
            rec = parts.get(sid) or {}
            whole = rec.get('convertAll')
            have = 0 if flats[sid] < 0 or sid in becomes or sid in voided or rec.get('zero') else flats[sid]
            for to, vs in (rec.get('convert') or {}).items() if not whole else ():
                n = math.floor(have * min(100, sum(v for v, _ in vs)) / 100.0 + 1e-9)
                if n and to in flats:
                    moves.append((sid, to, n, n, {}))
            for to in whole or ():
                if to in flats:
                    n, mine = passed(sid, to, have, 100)
                    moves.append((sid, to, n, have, mine))
            own = table[sid].get('pure')
            for to, pct in gives.get(sid, ()):
                # прибавка — от всей суммы, хотя бы часть её и превращалась (PoB2, CalcDefence.lua: одна globalBase на обе доли);
                # целым — доля здоровья и маны (whole), а у доли сопротивления округление с окном героя не сверено — вниз
                n, mine = (pure(sid, 'ids') * pct / 100.0, {}) if own and have else passed(sid, to, have, pct)
                if own or table[sid].get('whole'):
                    n = math.floor(n + (0 if own else 0.5) + 1e-9)
                if n > 0:
                    moves.append((sid, to, n, None, mine))
        for sid, to, n, lost, mine in moves:
            if lost is not None:
                flats[sid] -= lost
                left.setdefault(sid, []).append((-lost, to))
            flats[to] += n
            came.setdefault(to, []).append((n, sid))
            for cls, v in mine.items():
                owns[to].append((v, cls))
                extras[to] += v * mores[to].get(cls, 1) * froms[to].get(cls, 0) / 100.0
                turns.setdefault(to, {})[cls] = turns.get(to, {}).get(cls, 0) + v
        for sid in group:
            if (parts.get(sid) or {}).get('convertAll'):
                flats[sid], extras[sid] = 0, 0

    def settled():
        """Статы по порядку счёта (_groups), когда их плоская сумма уже готова: всё, что шло от других, пришло."""
        for group in _groups(table, parts):
            for sid in group:
                heroic(sid, parts.get(sid) or {})
            pour(group)
            yield from group
    for sid in settled():
        st, rec = table[sid], parts.get(sid) or {}
        g = gear.get(sid) or {'own': [], 'flat': [], 'base': []}
        frm, base_parts, flat = froms[sid], bases[sid], flats[sid]
        inc = sum(v for v, _ in rec.get('inc') or ()) + adds[sid].get('inc', 0)
        more = more_mult(rec.get('more'))
        for gid in rec.get('times') or ():
            more *= st['times'][gid]
        steps = lifted.get(sid)
        if steps:
            more *= steps[0]                              # ступени защиты: сколько их стоит, когда бьёт босс (staged)
        if rec.get('zero') or rec.get('convertAll'):
            more = 0                                      # стата у героя нет: ни число, ни процент ему ничего не дадут
        mult = (1 + inc / 100.0) * more
        whole = flat * mult + extras[sid] * more + (lit.get(sid, 0) if sid in itemstats.AURA_TOTAL else 0)
        total = whole - (st.get('above') or 0)             # стат с «больше» — на сколько процентов итог выше базы
        if g['base']:
            # скорость: штраф базы умножается на прибавки — (1 − 5%) × (1 + 30%) − 1
            pen = sum(g['base'])
            total = ((1 + pen / 100.0) * (1 + total / 100.0) - 1) * 100
        if st.get('act_penalty'):
            total -= ctx.get('penalty') or 0
        if sid in ATTRS and attrs().get(sid) is not None:
            total = attrs()[sid]                          # атрибуты — как их считает wearcheck (класс, дерево, награды, вещи)
        elif modelled(cat, sid):
            total = math.floor(total + 0.5)               # окно героя пишет итог целым: 1072,5 — это 1073
        if rec.get('zero') or rec.get('convertAll'):
            total = 0                                     # и вычет (штраф актов) не с чего снимать: сопротивления нет, а не −60
        r = {'total': becomes[sid] if sid in becomes else None if sid in voided else _num(total),
             'flat': _num(flat), 'inc': _num(inc), 'more': round(more, 4), 'mult': round(mult, 4), 'whole': whole,
             'byItem': sum(n for n, _ in gains[sid]),
             'came': round(sum(n for n, _ in came.get(sid) or ()) + sum(v for v, src in base_parts if src in ATTRS), 6),
             'from': {c: _num(v) for c, v in frm.items() if v}, 'fromMore': {c: round(m, 4) for c, m in mores[sid].items() if m != 1}}
        if sid in turns:
            r['turns'] = turns[sid]
        if (sid in nigh or steps) and whole > 0:
            beside = 1 + flat * nigh.get(sid, 0) / 100.0 * more / whole
            r['near'], r['shown'] = (beside * k / steps[0] for k in steps[1:]) if steps else (beside, beside)
        if detail:
            r['parts'] = {'base': base_parts, 'tree': [v for v, s in (rec.get('flat') or ()) if s == 'tree'],
                          'reward': [v for v, s in (rec.get('flat') or ()) if s == 'reward'],
                          'byItem': gains[sid],         # прибавки от чисел на надетых предметах: (сколько, свойство игры)
                          # сколько ушло в другой стат (−) или пришло от другого стата героя (+)
                          'convert': left.get(sid, []) + came.get(sid, [])}
        bound = next((k for k in ('cap', 'most') if st.get(k) is not None), None)
        if bound:
            r[bound] = _num(min(st.get('capMax', math.inf), st[bound] + sum(v for v, _ in rec.get('capUp') or ())
                                + adds[sid].get('capUp', 0) + sum(pure(frm, 'capUp') for frm in rec.get('capGain') or ())))
            if rec.get('capSet'):
                r[bound] = _num(min(v for v, _ in rec['capSet']))
            if bound == 'most' and r['total'] is not None:
                r['total'] = max(0, min(r['total'], r['most']))
        if rec.get('idle'):
            r['idle'] = True
        if sid in (ctx.get('spent') or ()) or sum(x[0] for x in rec.get('spent') or ()) > 0:
            r['spent'] = True
        out[sid] = r
    return {sid: out[sid] for sid in table}
