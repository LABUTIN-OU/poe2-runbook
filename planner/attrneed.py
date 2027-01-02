# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Хватит ли герою атрибутов на то, что билд называет: камни умений и вещи.

Требование возникает там, где автор билда что-то называет: «Морозная бомба, камень 9-го уровня к такому-то
шагу», «Ростовой щит с такого-то шага». Там о нехватке и сказано — у самого камня и у самой вещи на странице
«Билд» — и ещё раз общим списком в проверке билда (вкладка «Билд»). Этап билда об этом не знает ничего: он называет
дерево и то, какие атрибуты считать на вещах, а кто потом этим пользуется — не его дело.

Что требуется (данные игры):

  камень умения — по уровню камня (правила каталога gemAttr: требование по доле атрибута у камня). Уровень —
                  стартовый у самого умения (gemFrom) и названный у ступени «уровень N к шагу». Умение, которое
                  даёт вещь, требует столько же, сколько вещь;
  камень        — своих требований нет, но вставленными герой держит один камень поддержки на каждые 5 очков
  поддержки       его атрибута, по всем умениям вместе («Вместимость камней поддержки»). В гнезде умения один
                  камень: камень, который в гнезде сменили («Второе дыхание I» → «II»), вынут — и место
                  освободил. Камень без срока (план камней по порядку: ladders) в проверке не в счёт: его
                  ставят, когда можно и когда атрибута хватит; в пределах этапов (limits) он вставлен с шага,
                  с которого его можно вставить (support_soonest);
  вещь          — требование названной базы или уникального предмета: его базы и своё («+200 к требованию интеллекта» у
                  «Мьёльнира (Mjölner)»). В слоте одна вещь: сменённая вещь периода больше ничего не требует.
                  «Кровь гиганта (Giant's Blood)» утраивает требования боевого оружия, а с «Вертексом (The Vertex)»
                  ничего не требуют снаряжение или камни умений (правила needs таблицы рук: WeaponRules).

Что есть у героя на шаге — по плану, не по забегу:

  класс  — атрибуты класса, названного билдом (раздел hero); класс не назван — класса узла старта, от
           которого растёт дерево;
  дерево — версия дерева этапа, действующего на шаге, ЦЕЛИКОМ — какой она станет к концу этапа: узлы
           «Характеристика» с назначенным атрибутом, «+N к силе», «+N ко всем атрибутам», «N% повышение»;
           узел «на N% меньше требований» уменьшает само требование;
  вещи   — атрибуты, запланированные на вещах: цели по стату-атрибуту («Сила от 40» на поясе) со сроком
           не позже шага — на вещи, которая на этом шаге в ходу. Узлы дерева и сами предметы, что усиливают
           бонусы надетого или отдают их не герою (hands.shares), меняют и это число; уникальный предмет с «-1 ко
           всем характеристикам за уровень» даёт и забирает своё с шага, где он по плану на герое (unique_gives);
  награды — «+5 к силе» татуировки акта 4: цель маршрута с наградой-атрибутом (gives) со сроком не позже шага.

Всё это складывается, повышается на процент дерева и округляется, как в окне героя (heromodel.attr_total).

Когда проверяется: на шаге, с которого требование действует (срок цели или шаг, с которого её вещь или
камень в ходу, — что позже), и на первом шаге каждого следующего этапа, пока цель в ходу: со сменой дерева
и вещей атрибут может уйти (на картах сила с дерева уходит, а сапоги с требованием силы остались). Говорится
о первом месте, где не хватило.
"""
import math
import re

import buildplan
import ascendancy
import basepick
import buildstage
import core
import gamedata
import hands
import heromodel
import herostats
import i18n
import places
import slotwear
import treeplan
from i18n import tr
import i18n

ATTRS = treeplan.ATTRS
ATTR_WORDS = treeplan.ATTR_WORDS
RE_ANY = re.compile(r'\+(\d+) to any Attribute')
RE_FLAT = re.compile(r'\+(\d+) to (Strength|Dexterity|Intelligence)(?: and (Strength|Dexterity|Intelligence))?')
RE_ALL = re.compile(r'\+(\d+) to all Attributes')
RE_INC = re.compile(r'(Body Armour grants )?(\d+)% increased (Strength|Dexterity|Intelligence|Attributes)')
BODY = 'Body Armour'      # класс предмета, без которого строка «Body Armour grants …» ничего не даёт
RE_LESS = re.compile(r'(\d+)% less Attributes')
RE_SMALL = re.compile(r'(\d+)% increased effect of Small Passive Skills')
RE_EASE = re.compile(r'Equipment and Skill Gems have (\d+)% reduced Attribute Requirements')
RE_ARMS = re.compile(r'Martial Weapons have (\d+)% reduced Attribute Requirements')
# строки, которые меняют атрибуты или требования, но расчёту не по силам: о них страница скажет словами
RE_ODD = re.compile(r'[Aa]ttribute [Rr]equirements|Requirements of|less Attributes|increased (?:Strength|Dexterity|Intelligence|Attributes)'
                    r'|Attribute Passive Skills')
RE_ENGLISH = re.compile(r'\(([^()]*)\)')


def attr_id(word):
    """Атрибут, как бы он ни был записан: «int», «Intelligence», «инт» -> 'int'. Не атрибут — None."""
    return treeplan.attr_id(word)


def english(title):
    """Английское имя из названия цели: «Гремящий скипетр (Rattling Sceptre): жёлтый» -> «Rattling Sceptre»."""
    found = RE_ENGLISH.findall(title or '')
    return (found[-1] if found else title or '').strip()


# --- что даёт дерево ---------------------------------------------------------------------------------

def node_name(cat, geo, nid, stored=None):
    """Название узла дерева, которое помнит id (i18n.NodeName): в расчёте и по-русски — таблицы игры языка кода
    (names-ru), на странице на другом языке — по id на её языке, английское — из данных дерева (geo: treeplan.load_geo);
    чего там нет — как записано в плане (stored), а нет и его — id."""
    en = ((geo or {}).get('en') or {}).get(nid) or ((geo or {}).get('faces') or {}).get(nid)
    return gamedata.node_name(cat, nid, stored, core.clean_markup(en) if en else None)


def tree_gives(nodes, lines, default=None, cat=None, geo=None, armour=True, effects=None):
    """Что даёт версия дерева. nodes — её узлы ([{id, name?, attr?}]), lines — строки узлов из данных GGG
    ({id: [строка]}), default — атрибут по умолчанию для узлов «Характеристика», armour — надет ли нательный доспех: без него
    строка «Body Armour grants …» ничего не даёт. «50% increased effect of Small Passive Skills» — числа малых узлов дерева
    больше на столько (целым вниз; узлы «Характеристика» и Восхождения — нет: сверено с окном героя сайта лестницы), какой
    узел малый, говорит geo; effects — на сколько процентов числа узла меняют вставленные самоцветы ({узел: %},
    jewelradius.node_effects). Возвращает:
      flat — {атрибут: сколько прибавлено числом};
      inc  — {атрибут: на сколько процентов повышен};
      less — на сколько процентов меньше все атрибуты («20% less Attributes»); такой строки нет — нет и поля;
      ease — на сколько процентов снижены требования вещей и камней;
      arms — на сколько ещё — требования боевого оружия (проценты складываются);
      free — сколько узлов «Характеристика» без выбранного атрибута (ничего не дали);
      odd  — [(узел, строка)]: строки об атрибутах и требованиях, которых расчёт не понимает (строку правил рук — утроение
             требований «Кровью гиганта» — он понимает, если правило есть в каталоге cat: WeaponRules). Узел — его название
             по id (node_name; cat и geo — откуда взять русское и английское), строка — i18n.NodeLine: на странице и то, и
             другое — на её языке, а не так, как записал план, и не строкой GGG по-английски."""
    flat, inc = {a: 0 for a in ATTRS}, {a: 0 for a in ATTRS}
    ease, arms, free, less, odd = 0, 0, 0, 0, []
    kinds = (geo or {}).get('kind') or {}
    small = {n.get('id') for n in nodes or [] if kinds.get(n.get('id')) == treeplan.SMALL}
    k = 100 + sum(int(m.group(1)) for n in nodes or [] for ln in (lines or {}).get(n.get('id')) or []
                  for m in [RE_SMALL.fullmatch(ln)] if m) if small else 100
    for n in nodes or []:
        own = (lines or {}).get(n.get('id')) or []
        own_k = (k if n.get('id') in small else 100) + (effects or {}).get(n.get('id'), 0)
        num = (lambda s: int(s) * own_k // 100) if own_k != 100 else int
        for at, ln in enumerate(own):
            m = RE_ANY.fullmatch(ln)
            if m:
                a = attr_id(n.get('attr')) or attr_id(default)
                if a:
                    flat[a] += int(m.group(1))
                else:
                    free += 1
                continue
            m = RE_FLAT.fullmatch(ln)
            if m:
                for word in (m.group(2), m.group(3)):
                    if word:
                        flat[attr_id(word)] += num(m.group(1))
                continue
            m = RE_ALL.fullmatch(ln)
            if m:
                for a in flat:
                    flat[a] += num(m.group(1))
                continue
            m = RE_INC.fullmatch(ln)
            if m:
                for a in ([attr_id(m.group(3))] if attr_id(m.group(3)) else list(inc)) if armour or not m.group(1) else ():
                    inc[a] += num(m.group(2))
                continue
            m = RE_LESS.fullmatch(ln)
            if m:
                less += num(m.group(1))
                continue
            m = RE_EASE.fullmatch(ln)
            if m:
                ease += num(m.group(1))
                continue
            m = RE_ARMS.fullmatch(ln)
            if m:
                arms += int(m.group(1))
                continue
            if RE_ODD.search(ln) and not hands.counts(cat, ln):
                # узел, который у класса героя другой (lines — treeplan.Faced): строка и название — его замены
                nid = (getattr(lines, 'face', None) or {}).get(n.get('id'), n.get('id'))
                stored = n.get('name') if nid == n.get('id') else None
                odd.append((node_name(cat, geo, nid, stored), i18n.NodeLine(ln, nid, at, len(own))))
    return dict({'flat': flat, 'inc': inc, 'ease': ease, 'arms': arms, 'free': free, 'odd': odd}, **({'less': less} if less else {}))


def eased(need, pct):
    """Требование need, сниженное на pct процентов, — вверх до целого."""
    return int(math.ceil(need * (100 - min(pct, 100)) / 100.0))


def class_start(nodes, geo):
    """Узел старта класса, от которого растёт версия дерева: старт, с которым соседствует её узел (версия
    идёт от старта). None — версия пуста или в данных дерева стартов нет."""
    starts, near = (geo or {}).get('starts') or {}, (geo or {}).get('near') or {}
    for n in nodes or []:
        for s in sorted(near.get(n.get('id')) or ()):
            if s in starts:
                return s
    return None


def class_base(plan, geo, nodes=None):
    """Атрибуты класса героя: ({атрибут: число}, откуда они). Откуда: 'hero' — класс назван билдом (раздел
    hero) и есть в данных дерева; 'tree' — билд класса не назвал, взят класс узла старта, от которого растёт
    версия дерева (nodes — её узлы); None — узнать не из чего, атрибуты класса — нули."""
    classes = (geo or {}).get('classes') or {}
    cls = (plan.get('hero') or {}).get('class')
    if cls in classes:
        return dict(zip(ATTRS, classes[cls]['base'])), 'hero'
    base = ((geo or {}).get('starts') or {}).get(class_start(nodes, geo))
    if base:
        return dict(zip(ATTRS, base)), 'tree'
    return {a: 0 for a in ATTRS}, None


# --- что требуется -----------------------------------------------------------------------------------

def gem_weights(cat, title):
    """Доли атрибутов в требованиях камня умения по названию цели («Русское (English)»): {атрибут: доля}.
    {} — у умения требований нет; None — такого камня в данных игры нет. Имя камня с местом для слова
    («Spectre: {0}») подходит к любому такому названию."""
    name, found = english(title), None
    for g in ((cat or {}).get('gems') or {}).values():
        if g.get('type') == 'support':
            continue
        own = g.get('name') or ''
        same = own == name or ('{0}' in own and re.fullmatch(re.escape(own).replace(r'\{0\}', '.+'), name))
        if same:
            found = found or {}
            for a, share in (g.get('req') or {}).items():
                found[a] = max(found.get(a, 0), share)
    return found


def gem_need(rules, weights, level):
    """Требования камня умения такого уровня: {атрибут: число}. None — для такой доли атрибута таблицы нет.
    Выше последнего уровня таблицы требования не растут."""
    table, out = rules.get('gemAttr') or {}, {}
    for a, share in (weights or {}).items():
        row = table.get(str(share))
        if not row or level < 1:
            return None
        out[a] = row[min(level, len(row)) - 1]
    return out


def support_attr(cat, title):
    """Атрибут камня поддержки по названию цели («Русское (English)»): 'str' / 'dex' / 'int' — к нему камень относится в
    данных игры (requirement_weights); за него он занимает место во «Вместимости камней поддержки» героя. None — камня в
    данных нет или он ни к какому атрибуту не относится (калгууранский: у него свой лимит по уровню героя)."""
    gems = (cat or {}).get('gems')
    if not gems:
        return None
    hit = cat.get('_support_attr')
    if hit is None or hit[0] is not gems:
        table = {}
        for g in gems.values():
            if g.get('type') == 'support':
                req = {a: s for a, s in (g.get('req') or {}).items() if a in ATTRS and s}
                table.setdefault(g.get('name'), max(req, key=req.get) if req else None)
        hit = cat['_support_attr'] = (gems, table)
    return hit[1].get(english(title))


def support_need(rules, count):
    """Сколько атрибута нужно, чтобы держать вставленными count камней поддержки этого атрибута: правило игры — один
    камень на каждые supportEach очков (rules, по всем умениям героя вместе). 0 — нечего держать или правила нет."""
    each = (rules or {}).get('supportEach')
    return each * count if isinstance(each, int) and not isinstance(each, bool) and count > 0 else 0


def item_skill_level(rules, ilvl):
    """Уровень умения, которое даёт предмет такого уровня — gamedata.item_skill_level (одно знание: им же меряет и стат
    «Уровень дарованного умения»)."""
    return gamedata.item_skill_level(rules, ilvl)


def zone_reach(cat, steps):
    """Уровень зон к каждому шагу: [старший уровень из пройденных боевых зон и карт к шагу i] (города не в счёт: их
    уровень в данных игры выше окрестных; у шага карт уровень записан в нём самом). None — ни одной зоны с уровнем ещё
    не было."""
    areas, top, out = (cat or {}).get('areas') or {}, None, []
    for s in steps or ():
        if isinstance(s, dict):
            a = areas.get(s['zone']) if isinstance(s.get('zone'), str) else None
            if isinstance(a, dict) and not a.get('town') and core.is_int(a.get('level')):
                top = max(top or 0, a['level'])
            elif core.is_int(s.get('level')):
                top = max(top or 0, s['level'])
        out.append(top)
    return out


def support_soonest(cat, plan):
    """Камни поддержки без срока: с какого шага (номер в маршруте) их можно считать вставленными, {id цели: номер};
    None — на этом маршруте его не вставить. План камней по порядку (ladders) не говорит, когда камень встанет: его
    ставят, как только можно, — не раньше, чем падает неогранённый камень поддержки его уровня (правило uncut каталога:
    камень поддержки годится на любую поддержку не выше своего уровня; supLevel — gamedata.with_facts), и не раньше,
    чем у умения есть его гнездо (socket — gamedata.with_facts): 3-е, 4-е и 5-е делают сферы златокузнеца (gemSockets
    .drops — с какого уровня зоны сфера падает), у умения восхождения гнездо открывает уровень героя (по плану — уровень
    зон к шагу). Камень со сроком (need) сюда не входит: его шаг назвал автор. Камень умения в гнезде мета-умения
    (skillGem — gamedata.with_facts) — так же, только по неогранённым камням умения: «Путы времени» в «Богохульстве»."""
    rules = (cat or {}).get('rules') or {}
    uncut = (rules.get('uncut') or {}).get('support') or {}
    uncut_skill = (rules.get('uncut') or {}).get('skill') or {}
    drops = (rules.get('gemSockets') or {}).get('drops') or {}
    steps = plan.get('steps') or []
    reach = zone_reach(cat, steps)

    def first_at(level):
        if not core.is_int(level) or level <= 1:
            return 0
        return next((i for i, z in enumerate(reach) if z is not None and z >= level), None)

    out = {}
    for g in plan.get('goals') or ():
        if not isinstance(g, dict) or g.get('kind') != 'support' or g.get('need') or not g.get('id'):
            continue
        at = 0
        lv, table = (g.get('skillGem'), uncut_skill) if core.is_int(g.get('skillGem')) else (g.get('supLevel'), uncut)
        if core.is_int(lv):
            zones = [z for k, z in table.items() if str(k).isdigit() and int(k) >= lv and core.is_int(z)]
            at = first_at(min(zones)) if zones else at
        sock = g.get('socket') if isinstance(g.get('socket'), dict) else {}
        if at is not None and core.is_int(sock.get('hero')):
            k = first_at(sock['hero'])
            at = None if k is None else max(at, k)
        elif at is not None and core.is_int(sock.get('n')) and sock.get('orb'):
            k = first_at(drops.get(str(sock['n'])))
            at = None if k is None else max(at, k)
        out[g['id']] = at
    return out


def _heard(lo, hi, still):
    """Шаги lo…hi без тех, на которых умение выключает предмет плана (still — places.silent): [(первый, последний)]."""
    on = [k for k in range(lo, hi + 1) if k not in (still or ())]
    ends = [k for k in on if k + 1 not in on]
    return list(zip([k for k in on if k - 1 not in on], ends))


def supports_in_use(cat, plan, idx=None):
    """Камни поддержки плана и шаги, на которых они вставлены: [(цель, атрибут, первый, последний)] — у каждого то, что
    вставлено и пока в ходу его умение (оба срока: «вставить» и «Снять» камня, «Надеть» и «Снять» умения). В гнезде умения
    один камень: камни одного гнезда (part, как в ladders: «Второе дыхание I» → «Второе дыхание II») сменяют друг друга —
    прежний вынимают на шаге, где вставляют следующий (_turns), и место во вместимости он освобождает. Камни без атрибута
    (калгууранские) и камни без своего умения в плане — не в счёт; камень без атрибута прежний камень из гнезда тоже
    вынимает."""
    steps = plan.get('steps') or []
    idx = idx if idx is not None else {s['id']: i for i, s in enumerate(steps)}
    by_id = {g['id']: g for g in plan.get('goals') or [] if isinstance(g, dict) and g.get('id')}
    # камень без срока — как вставленный на шаге, с которого его можно вставить (support_soonest); нельзя на этом
    # маршруте — не в счёт
    soon = support_soonest(cat, plan)
    sockets = {}
    for g in by_id.values():
        if g.get('kind') == 'support' and g.get('for') in by_id:
            at = soon.get(g['id'], 0)
            if at is None:
                continue
            if at and at < len(steps):
                g = dict(g, need=steps[at]['id'])
            sockets.setdefault((g['for'], g.get('part') or '#' + g['id']), []).append(g)
    turns, still = {}, places.silent(cat, plan)
    for chain in sockets.values():
        turns.update(_turns(chain, idx))
    out = []
    for g in by_id.values():
        if g['id'] not in turns:
            continue
        a = support_attr(cat, g.get('title'))
        if a is None:
            continue
        first, last = turns[g['id']]
        sf, sl = _span(by_id[g['for']], idx)
        lo, hi = max(first, sf), min(last, sl)
        out += [(g, a, x, y) for x, y in _heard(lo, hi, still.get(g['for']))]
    return out


def view_sockets(cat, view):
    """Камни поддержки, которые у героя вставлены (вид страницы «Игра»): {атрибут: сколько} — отмеченные вставленными
    камни поддержки умений, которые у героя есть, и камни, которые игрок вставил в умение от предмета не из плана
    (itemSkills). Камни без атрибута не в счёт."""
    out = {}
    for r in (view or {}).get('holders') or []:
        if r.get('slot') or not (r.get('base') or {}).get('have'):
            continue
        for p in r.get('parts') or []:
            h = p.get('have') or {}
            if h.get('part') == 'level' or not h.get('title'):
                continue
            a = support_attr(cat, h['title'])
            if a:
                out[a] = out.get(a, 0) + 1
    for x in (view or {}).get('itemSkills') or []:
        for s in x.get('supports') or ():
            a = support_attr(cat, s)
            if a:
                out[a] = out.get(a, 0) + 1
    return out


def view_granted(view):
    """Умения, которые дают надетые предметы, с уровнем от предмета (вид страницы «Игра»): [(название, уровень)] —
    умения плана, которые даёт только предмет (fromItem), и умения надетых предметов не из плана (itemSkills)."""
    out = []
    for r in (view or {}).get('holders') or []:
        h = (r.get('base') or {}).get('have') or {}
        if not r.get('slot') and h.get('fromItem') and isinstance(h.get('itemLevel'), int):
            out.append((h.get('title'), h['itemLevel']))
    for x in (view or {}).get('itemSkills') or []:
        if isinstance(x.get('level'), int):
            out.append((x.get('title'), x['level']))
    return out


def view_fitted(view):
    """Камни поддержки, вставленные в умения надетых предметов (вид страницы «Игра»; какие умения — как в view_granted):
    {английское имя умения: (его название, сколько камней)}. Снимут предмет — умения нет, и камни из него игра вынет."""
    out = {}
    for r in (view or {}).get('holders') or []:
        h = (r.get('base') or {}).get('have') or {}
        n = sum(1 for p in r.get('parts') or [] if (p.get('have') or {}).get('title') and p['have'].get('part') != 'level')
        if not r.get('slot') and h.get('fromItem') and n:
            out[core.english_name(h.get('title'))] = (h['title'], n)
    for x in (view or {}).get('itemSkills') or []:
        if x.get('slot') and x.get('supports'):
            out[str(x['skill'])] = (x['title'], len(x['supports']))
    return out


def named_bases(cat, title, classes):
    """Базы с названием из цели, которые падают, среди классов слота (без описания классов — любые)."""
    return basepick.falling([b for _i, b in basepick.rows(cat, gamedata.item_base(cat, title)) if (not classes or b.get('class') in classes)
                             and 'demigods' not in (b.get('tags') or ())])


def base_need(cat, title, classes):
    """Требования названной базы вещи: {атрибут: число} (у нескольких падающих баз с одним названием — наибольшее).
    None — базы с таким названием среди классов слота в данных игры нет."""
    out = None
    for b in named_bases(cat, title, classes):
        out = out or {}
        for a, n in (b.get('req') or {}).items():
            if a != 'level' and n:
                out[a] = max(out.get(a, 0), n)
    return out


def item_need(cat, title, classes):
    """Чего требует предмет, названный целью: (его класс, {атрибут: число}) — база (base_need) или уникальный предмет: требование его
    базы и своё (каталог: uniques[…].needs — «+200 к требованию интеллекта», «Требования к характеристикам повышены на 50%»,
    «Отсутствуют требования к характеристикам»). Какое число выпадет, план не знает — берём большее. None — такого предмета среди
    классов слота в данных игры нет."""
    need = base_need(cat, title, classes)
    if need is not None:
        return named_bases(cat, title, classes)[0].get('class'), need
    unique = gamedata.unique_named(cat, title)
    base = gamedata.unique_base(cat, unique[0]) if unique else None
    if not base or classes and base.get('class') not in classes:
        return None
    own, out = unique[1].get('needs') or {}, {}
    for a in ATTRS if not own.get('none') else ():
        n = ((base.get('req') or {}).get(a) or 0) + ((own.get('add') or {}).get(a) or (0, 0))[1]
        n = n * (100 + ((own.get('inc') or {}).get(a) or (0, 0))[1]) // 100         # сперва прибавка, потом процент — вниз до целого
        if n > 0:
            out[a] = n
    return base.get('class'), out


def _span(g, idx):
    """Шаги, на которых требование цели действует: (первый, последний). Первый — срок цели (need) или шаг,
    с которого её вещь или камень в ходу (use), — что позже; не названо ни то, ни другое — начало забега.
    Последний — шаг until; не назван — конец маршрута."""
    first = max(idx.get(g.get('need'), 0) if g.get('need') else 0, idx.get(g.get('use'), 0) if g.get('use') else 0)
    last = idx.get(g.get('until'), len(idx) - 1) if g.get('until') else len(idx) - 1
    return first, last


def _turns(chain, idx):
    """Ступени одной лесенки замен — камни одного гнезда умения («Второе дыхание I» → «Второе дыхание II») или вещи
    одного периода слота: {id цели: (первый, последний)} — шаги, на которых ступень в ходу. В гнезде один камень, в слоте
    одна вещь: ступень в ходу со своего шага (_span) до своего «Снять» или до шага перед тем, с которого в ходу следующая,
    — что раньше. Ступени — по шагу начала, при одном шаге — в порядке замен (chain уже в нём: ladders.order); ступень,
    которую на том же шаге сменила следующая, не в ходу вовсе (последний шаг раньше первого)."""
    spans = sorted(((_span(g, idx), n, g) for n, g in enumerate(chain)), key=lambda x: (x[0][0], x[1]))
    out = {}
    for k, ((first, last), _, g) in enumerate(spans):
        if k + 1 < len(spans):
            last = min(last, spans[k + 1][0][0] - 1)
        out[g['id']] = (first, last)
    return out


def sources(cat, plan):
    """Что в плане требует атрибутов: (строки, чего не знаем). Строка — {goal — id цели, tab — вкладка
    страницы «Билд» (gems / items), what — что это, at и until — номера шагов, на которых требование
    действует, need — {атрибут: число}, flat — «снижение требований» дерева его не уменьшает, atStep — у
    вместимости камней поддержки: {номер шага: {need, what}} там, где требование не то, что на шаге at (часть
    камней к нему вынули), held — для правил требований (WeaponRules): у предмета — (его класс, в основной ли он руке), у камня
    умения — (hands.GEMS, False)}.
    «Не знаем» — [{goal, tab, what}]: камни умений с уровнем, которых в данных игры нет."""
    steps = plan.get('steps') or []
    idx = {s['id']: i for i, s in enumerate(steps)}
    rules = (cat or {}).get('rules') or {}
    goals = plan.get('goals') or []
    by_id = {g['id']: g for g in goals}
    slots = {s['id']: s for s in plan.get('slots') or []}
    roles = plan.get('hands') or {}
    rows, unknown, weights = [], [], {}
    if not steps:
        return rows, unknown

    still = places.silent(cat, plan)        # умение, которое выключил предмет плана, ничего не требует

    def put(g, tab, what, need, held=(hands.GEMS, False), span=None):
        for at, until in _heard(*(span or _span(g, idx)), still.get(g.get('for') or g['id'])) if need else ():
            rows.append({'goal': g['id'], 'tab': tab, 'what': what, 'at': at, 'until': until, 'need': need, 'held': held})

    # В слоте одна вещь: вещи периода слота сменяют друг друга в порядке замен (ladders) — требование прежней базы
    # действует до шага перед тем, с которого в ходу следующая вещь периода (_turns; «любая» — тоже вещь: прежнюю сменяет)
    chains = {}
    for g in goals:
        if g.get('slot') in slots and not g.get('part') and g.get('kind') is None:
            chains.setdefault((g['slot'], g.get('use') if g.get('use') in idx else None), []).append(g)
    worn = {}
    for chain in chains.values():
        worn.update(_turns(chain, idx))

    # Вместимость камней поддержки: один камень на каждые supportEach очков его атрибута — по всем умениям героя вместе
    # (правило игры). Требование — у камня, который на шаге занимает k-е место своего атрибута: k × supportEach, где k —
    # сколько камней этого атрибута на шаге вставлено, из тех, что вставлены не позже него. Вынутый камень (сменили в
    # гнезде, «Снять» камня или его умения) своё место освобождает: тем, кто остался, на следующих этапах нужно меньше
    # (atStep — шаги, где k не то, что на шаге «вставить»); тем, кого на этом же шаге вставляют, — сразу: старое умение
    # вынимают со всеми его камнями, а новое встаёт на его место. «Снижение требований» дерева вместимость не трогает: это не
    # требование камня, а запас атрибута (flat).
    # Камень без срока (план камней по порядку) здесь не в счёт: его ставят, как только можно, — и когда атрибута хватит;
    # «не хватает» к шагу бывает только у камня со сроком (в пределах этапов — limits — камни без срока считаются).
    used = [u for u in supports_in_use(cat, plan, idx) if u[0].get('need')]
    for g, a, lo, hi in used:
        sk = by_id[g['for']]
        gone = sum(1 for s, b, x, y in used if b == a and x < lo == y and lo in (idx.get(s.get('until')), idx.get(by_id[s['for']].get('until'))))
        place = {p: sum(1 for _, b, x, y in used if b == a and x <= lo and x <= p <= y) - gone * (p == lo) for p in range(lo, hi + 1)}

        def said(k, g=g, sk=sk, a=a):
            return {'need': {a: support_need(rules, k)},
                    'what': tr('%s → %s · камней поддержки этого атрибута в ходу: %d') % (
                        g.get('title') or g['id'], sk.get('title') or sk['id'], k)}
        if support_need(rules, place[lo]):
            rows.append(dict(said(place[lo]), goal=g['id'], tab='gems', at=lo, until=hi, flat=True,
                             atStep={p: said(k) for p, k in place.items() if k != place[lo]}))
    # Умение, которое даёт только предмет (fromItem — gamedata.with_facts): у него свои требования по его уровню, а уровень —
    # от уровня предмета; по плану предмет того уровня, какие зоны герой видел к шагу. Не хватает — в игре уровень умения
    # сам опустится; «снижение требований» дерева к нему не применяется (неизвестно — берём большее: flat).
    reach = gamedata._step_reach(cat, steps) if cat else {}
    for g in goals:
        if g.get('kind') != 'skill' or not g.get('fromItem'):
            continue
        w = gem_weights(cat, g.get('title'))
        first, _ = _span(g, idx)
        ilvl = reach.get(steps[first]['id']) if 0 <= first < len(steps) else None
        lv = item_skill_level(rules, ilvl)
        need = gem_need(rules, w, lv) if w and lv else None
        for first, last in _heard(first, _span(g, idx)[1], still.get(g['id'])) if need else ():
            rows.append({'goal': g['id'], 'tab': 'gems', 'at': first, 'until': last, 'need': need, 'flat': True,
                         'what': tr('%s · %d ур. от предмета %d уровня') % (g.get('title') or g['id'], lv, ilvl)})
    for g in goals:
        if g.get('kind') != 'skill':
            continue
        # умение, которое даёт вещь (скипетр — приспешника), камнем не вставляют: требует вещь, а не оно
        if (by_id.get(g.get('grantedBy')) or {}).get('slot') or g.get('fromItem'):
            continue
        title = g.get('title') or g['id']
        w = gem_weights(cat, title)
        if w is None:
            # умение без уровня камня и без камня в данных игры — не камень вовсе (умение восхождения):
            # требований у него нет. Камень с уровнем, которого данные не знают, — «не знаем».
            if g.get('gemFrom') is not None:
                unknown.append({'goal': g['id'], 'tab': 'gems', 'what': title})
            continue
        if not w:
            continue
        weights[g['id']] = w
        if core.is_int(g.get('gemFrom')):
            need = gem_need(rules, w, g['gemFrom'])
            if need is None:
                unknown.append({'goal': g['id'], 'tab': 'gems', 'what': title})
            else:
                put(g, 'gems', tr('%s · камень %d ур.') % (title, g['gemFrom']), need)
    # Камень умения в гнезде мета-умения (skillGem — gamedata.with_facts: «Путы времени» в «Богохульстве») требует, как
    # камень умения, на уровне, с которого его огранивают. Камень без срока здесь не в счёт, как камень поддержки без срока:
    # его ставят, как только можно, — и когда атрибута хватит; со сроком — с этого шага до «Снять» мета-умения.
    for g in goals:
        if g.get('kind') != 'support' or not core.is_int(g.get('skillGem')) or not g.get('need') or g.get('for') not in by_id:
            continue
        w = gem_weights(cat, g.get('title'))
        need = gem_need(rules, w, g['skillGem']) if w else None
        if need:
            sk = by_id[g['for']]
            put(dict(g, until=g.get('until') or sk.get('until')), 'gems', tr('%s · камень %d ур.') % (
                i18n.join(' → ', [g.get('title') or g['id'], sk.get('title') or sk['id']]), g['skillGem']), need)
    for g in goals:
        if g.get('kind') == 'gem' and g.get('part') == 'level' and g.get('for') in weights:
            # ступень «уровень N к шагу»: без срока её достроила программа — это не требование автора
            if not (g.get('need') in idx and str(g.get('title')).isdigit()):
                continue
            need = gem_need(rules, weights[g['for']], int(g['title']))
            if need is not None:
                put(g, 'gems', tr('%s · камень %s ур.') % (by_id[g['for']].get('title') or g['for'], g['title']), need)
        elif g.get('slot') in slots and not g.get('part') and not g.get('any') and g.get('kind') is None:
            got = item_need(cat, g.get('title'), slots[g['slot']].get('classes'))
            if got:
                put(g, 'items', g.get('title') or g['id'], got[1], (got[0], g['slot'] == roles.get(hands.MAIN)), worn.get(g['id']))
    return rows, unknown


def rule_nodes(plan, given):
    """Правила игры, которые план берёт узлами дерева и восхождения, по шагам: [({id правила: узел} — точно взяты, {id} — могут быть
    взяты)]. given(узлы) -> {id правила: узел}. Когда на этапе возьмут узел, план не говорит: версия дерева — то, каким оно станет
    к концу этапа, поэтому узел взят точно, когда он был уже в дереве прежнего этапа или шаг на этапе последний."""
    steps, out = plan.get('steps') or [], []
    stage, asc, before, now, turn, by_asc = buildstage.per_step(plan), ascendancy.ascensions(plan), {}, None, None, {}
    for pos in range(len(steps)):
        if not pos or stage[pos] != stage[pos - 1]:
            ph = buildstage.version(plan, 'tree', pos) or {}
            before, now = now or {}, given([n.get('id') for n in (ph.get('nodes') or []) + with_items(ph)])
        if turn != (stage[pos], sum(p <= pos for p in asc)):      # узлы восхождения меняет только этап или само восхождение
            turn = stage[pos], sum(p <= pos for p in asc)
            by_asc = given(ascendancy.taken_at(plan, pos, plan.get('ascPoints') or ascendancy.POINTS, asc))
        last = pos + 1 == len(steps) or stage[pos + 1] != stage[pos]
        out.append((dict(by_asc, **{e: n for e, n in now.items() if last or e in before}), {*now, *by_asc}))
    return out


class WeaponRules:
    """Правила игры о требованиях снаряжения и камней умений к характеристикам (needs таблицы рук) по шагам плана: «Кровь гиганта
    (Giant's Blood)» утраивает их у боевого оружия, с «Древохватами (Treefingers)» оружие в основной руке не требует силы, а с «Вертексом
    (The Vertex)» — ничего всё снаряжение или все камни умений. Даёт правило узел версии дерева или восхождения либо уникальный предмет
    плана.

    Правило, с которым требуется больше, в счёте тогда, когда оно на герое точно есть: узел — rule_nodes, предмет —
    places.surely. Правило, с которым требуется меньше, — с начала этапа и периода предмета."""

    def __init__(self, cat, plan, tree_lines):
        steps = plan.get('steps') or []
        self.cat = cat
        # по шагам: ({id правила: узел}, {id}) и ({id правила: название предмета}, {id}) — точно есть, может быть
        self.nodes, self.items = [({}, set()) for _ in steps], [({}, set()) for _ in steps]
        self._made, self._turns = {}, {}
        self.rules = hands.saying(cat, 'needs')
        self.nodes_of = hands.exception_nodes(cat, tree_lines) if self.rules else {}
        if not self.rules or not steps:
            return
        self.nodes = rule_nodes(plan, self.given)
        for _pid, lo, hi, g, e in places.surely(cat, plan, self.rules):
            for pos in range(lo, hi + 1):
                self.items[pos][0].setdefault(e['id'], g['title'])
        for lo, hi, ids in places.item_exceptions(cat, plan):
            for pos in range(lo, hi + 1):
                self.items[pos][1].update(ids)

    def given(self, ids):
        """Правила, которые дают узлы ids: {id правила: узел}."""
        return {e['id']: nid for e in self.rules for nid in ids if nid in (self.nodes_of.get(e['id']) or ())}

    def at(self, held, pos, taken=None, sure=False):
        """Правила для вещи held (класс, в основной ли руке; камень умения — hands.GEMS) на шаге pos: (во сколько раз больше она
        требует, {чего не требует}). taken — правила, которые герою уже дают его узлы и предметы ({id}): тогда дерево плана не в счёт. Без sure
        в «не требует» идёт и то, чего план не обещает (проверка билда лишнего красного не ставит), с sure — только то, что
        точно есть (предел стата: пока предмет не найден, характеристика вещи нужна)."""
        if taken is None:
            made = self._made.get((held, sure))
            if made is None:
                made = self._made[held, sure] = []
                for n, row in enumerate(self.nodes):          # соседние шаги почти всегда одинаковы
                    same = n and row == self.nodes[n - 1] and self.items[n] == self.items[n - 1]
                    made.append(made[-1] if same else self._at(held, n, row, sure))
            return made[pos] if 0 <= pos < len(made) else (1, set())
        return self._at(held, pos, (taken, taken), sure)

    def _at(self, held, pos, nodes, sure):
        items, maybe = self.items[pos] if 0 <= pos < len(self.items) else ((), ())
        on = {*nodes[0], *items}
        return hands.needs(self.cat, on, *held)[0], hands.needs(self.cat, on if sure else {*nodes[1], *maybe}, *held)[1]

    def turns(self, held, first, last):
        """Шаги после first до last, с которых вещь held требует больше, чем шагом раньше."""
        if held not in self._turns:
            rows = [self.at(held, p) for p in range(len(self.nodes))]
            self._turns[held] = [p for p in range(1, len(rows)) if rows[p][0] > rows[p - 1][0] or rows[p - 1][1] - rows[p][1]]
        return [p for p in self._turns[held] if first < p <= last]

    def who(self, held, pos, geo=None, swap=None):
        """Чем дано правило, с которым вещь held на шаге pos требует больше: название узла или предмета. swap — узлы, которые у
        класса героя другие (treeplan.face)."""
        nodes, items = self.nodes[pos][0], self.items[pos][0]
        eid = next((e for e in (*nodes, *items) if hands.needs(self.cat, {e}, *held)[0] > 1), None)
        return hands.node_words(self.cat, geo, {eid: [nodes[eid]]}, swap)[eid] if eid in nodes else str(items.get(eid) or '')


# --- что есть у героя по плану -------------------------------------------------------------------------

def planned(plan, idx, lines, pos):
    """Цели по числу стата на вещах, которые на шаге pos в слоте в ходу (линия слота, см. herostats.slot_lines) и ещё не сняты
    (until): [(цель, подошёл ли к шагу её срок)]."""
    for g in plan.get('goals') or []:
        if not g.get('stat') or not g.get('slot') or not g.get('part') or isinstance(g.get('min'), bool) \
                or not isinstance(g.get('min'), (int, float)):
            continue
        if g.get('until') in idx and idx[g['until']] < pos:
            continue
        if herostats.line_at(lines.get(g['slot']), pos)[0] != (g['use'] if g.get('use') in idx else None):
            continue
        due = idx.get(g.get('need'))
        yield g, due is not None and due <= pos


def item_boosts(cat, plan, idx, lines, pos):
    """Свойства, которыми сами предметы плана на шаге pos меняют бонусы надетого, — тем же видом, что у узлов (hands.boosts):
    {свойство игры: [(число, слот)]}. Строка, запланированная на предмете («20% увеличение бонусов, полученных от надетого колчана» на
    луке), — со своего срока, как атрибуты (gear_plan); строка уникального предмета — places.boosting. На одном предмете это одна
    строка: в счёт большее."""
    rules, stats, best, by = hands.bonus_rules(cat), ((cat or {}).get('stats') or {}).get('stats') or {}, {}, {}
    for g, now in planned(plan, idx, lines, pos) if rules else ():
        ids = (stats.get(g['stat']) or {}).get('ids') or ()
        if now and len(ids) == 1 and ids[0] in rules:
            key = (ids[0], g['slot'], g['part'])
            best[key] = max(best.get(key, 0), g['min'])
    for (gid, slot, _part), n in best.items():
        by[gid, slot] = by.get((gid, slot), 0) + n
    for slot, lo, hi, gid, n in places.boosting(cat, plan) if rules else ():
        if lo <= pos <= hi:
            by[gid, slot] = max(by.get((gid, slot), 0), n)
    out = {}
    for (gid, slot), n in by.items():
        out.setdefault(gid, []).append((n, slot))
    return out


def item_shares(cat, plan, idx, lines, pos, boosts):
    """Доля бонусов, с которой герой получает предметы плана на шаге pos: {слот: доля} — только у слотов, чьи бонусы узлы
    дерева (boosts — hands.boosts: «25% усиление бонусов, полученных от надетых колец и амулетов») и другие предметы
    (item_boosts) усиливают или отдают не герою или делит правило рук (фокус при посохе — половина). Слот, где в этот период
    носят предметы с разной долей, — без неё: какой наденут, план не говорит."""
    out, pairs = {}, {off for _main, off, *_rest in hands.effects(cat)}
    given = item_boosts(cat, plan, idx, lines, pos)
    if given:
        boosts = {gid: [*((boosts or {}).get(gid) or ()), *(given.get(gid) or ())] for gid in {**(boosts or {}), **given}}

    def worn(s):
        own = [g for g in plan.get('goals') or [] if g.get('slot') == s['id']]
        period = slotwear.period_of(s, own, idx, herostats.line_at(lines.get(s['id']), pos)[0])
        return (period or {}).get('classes') or slotwear.classes_of(s)

    slots = {s['id']: s for s in plan.get('slots') or []}
    main = slots.get((plan.get('hands') or {}).get(hands.MAIN))
    for s in slots.values() if boosts or pairs else ():
        classes = worn(s)
        with_main = (worn(main) or [None]) if main is not None and s is not main and pairs & set(classes) else [None]
        got = {hands.shares(cat, [m, hands.held(cat, c, s['id'])], {'boosts': boosts})[1] for c in classes for m in with_main}
        if len(got) == 1 and None not in got:
            out[s['id']] = got.pop()[0]
    return out


def gear_plan(plan, idx, lines, pos, shares=None, uniques=None):
    """Атрибуты, запланированные на вещах к шагу pos: ({атрибут: сумма}, {атрибут: сколько целей не в счёт}).
    В счёт идут цели по стату-атрибуту (slot, part, stat, min) со сроком не позже шага — на вещи, которая
    на этом шаге в слоте в ходу и ещё не снята (planned); у ступеней одной части берётся наибольшая. Цель без срока или со сроком позже шага в счёт не идёт: будет ли она
    к этому шагу, план не говорит, — такие сосчитаны отдельно, чтобы о них можно было сказать. shares — доля бонусов
    слота (item_shares): атрибут предмета герой получает с ней, целым числом. uniques — что уникальные предметы шага дают сами
    ({слот: …}, unique_gives): цель плана по атрибуту в том же слоте — о том же предмете, поэтому в счёт идёт большее из двух."""
    best, late = {}, {a: 0 for a in ATTRS}
    for g, now in planned(plan, idx, lines, pos):
        a = attr_id(g['stat'])
        if not a:
            continue
        if not now:
            late[a] += 1
            continue
        key = (g['slot'], g['part'], a)
        best[key] = max(best.get(key, 0), g['min'])
    on = {}
    for (slot, _, a), n in best.items():
        on[slot, a] = on.get((slot, a), 0) + n
    for slot, (least, _by_level) in (uniques or {}).items():
        on.update({(slot, a): max(on.get((slot, a), 0), least) for a in ATTRS})
    out = {a: sum(by_level for _least, by_level in (uniques or {}).values()) for a in ATTRS}
    for (slot, a), n in on.items():
        out[a] += int(math.floor(n * shares[slot] + 1e-9)) if slot in (shares or {}) else n
    return out, late


def unique_gives(cat, plan):
    """Что уникальные предметы плана сами дают каждому атрибуту на каждом шаге: [{слот: (наименьший бросок строк «+N к силе», сколько
    за уровень героя)}] по шагам (правило uniqueAttributes каталога; «Серый мрак (Greymake)» — +30 и -1 за уровень: на 64-м (30, -64)).
    Предмет — тот, что на герое по плану точно есть (places.surely), уровень героя по плану — уровень зон к шагу (zone_reach)."""
    steps, rule = plan.get('steps') or [], ((cat or {}).get('rules') or {}).get('uniqueAttributes') or {}
    if not rule:
        return []
    out = [{} for _ in steps]

    def of(g):
        return {u[0] for u in [None if g.get('any') else gamedata.unique_named(cat, g.get('title'))] if u}
    worn = places.surely(cat, plan, [{'id': name} for name in rule], of)
    zone = zone_reach(cat, steps) if worn else ()
    for _pid, lo, hi, g, e in worn:
        for pos in range(lo, hi + 1):
            out[pos][g['slot']] = rule[e['id']]['least'], rule[e['id']]['perLevel'] * (zone[pos] or 1)
    return out


def rewards_plan(plan, idx, pos):
    """Атрибуты, которые к шагу pos дают награды маршрута: {атрибут: сумма} — цели с наградой (gives: «+5 к силе»
    татуировки акта 4) со сроком не позже шага."""
    out = {a: 0 for a in ATTRS}
    for g in plan.get('goals') or []:
        due = idx.get(g.get('need'))
        if due is None or due > pos or not isinstance(g.get('gives'), dict):
            continue
        for a in ATTRS:
            n = g['gives'].get(a)
            if isinstance(n, (int, float)) and not isinstance(n, bool):
                out[a] += n
    return out


def percents(gives):
    """Процент дерева к каждому атрибуту целиком — повышение и «20% less Attributes» вместе (gives — tree_gives): {атрибут: %}."""
    return {a: heromodel.attr_inc(gives['inc'][a], 1 - (gives.get('less') or 0) / 100.0) for a in ATTRS}


def totals(base, flat, inc, gear=None, rewards=None):
    """Итог по каждому атрибуту: класс + прибавки дерева числом + вещи + награды маршрута, всё вместе повышено на процент
    дерева и округлено, как в окне героя (heromodel.attr_total)."""
    return {a: heromodel.attr_total(base[a] + flat[a] + (gear or {}).get(a, 0) + (rewards or {}).get(a, 0), inc[a]) for a in ATTRS}


def with_items(version):
    """Узлы, которые версия дерева берёт с предметов (зачарование амулета, поле items), — записями узлов для
    tree_gives: что они дают, считается так же, как у взятых очком."""
    return [{'id': x['id']} for x in (version or {}).get('items') or [] if isinstance(x, dict) and x.get('id')]


def versions_attrs(plan, tree_lines, geo, cat=None):
    """Атрибуты героя с каждой версией дерева героя, БЕЗ вещей — для вкладки «Дерево» страницы «Билд»:
    {id версии: {base — атрибуты класса, classFrom — откуда они (class_base: 'hero', 'tree' или None —
    класс узнать не из чего), tree — что дерево прибавляет числом (узлы «Характеристика» по выбранному
    атрибуту, «+N к силе», «+N ко всем атрибутам»), inc — проценты повышения, ease — процент снижения
    требований, arms — на сколько ещё они снижены у боевого оружия, times — во сколько раз его требования больше («Кровь
    гиганта»), total — итог (тот же счёт, что у hero_at, только без вещей), free — сколько узлов
    «Характеристика» без атрибута, odd — [[узел, строка]]: чего расчёт не понял (tree_gives: на языке страницы;
    cat — каталог, по нему узел назван по-русски)}}. Версия считается целиком — какой она станет, когда все её
    узлы взяты."""
    tree = plan.get('tree') or {}
    out, rules = {}, {e['id'] for e in hands.saying(cat, 'needs')}
    nodes_of = {eid: set(ids) for eid, ids in hands.exception_nodes(cat, tree_lines).items() if eid in rules} if rules else {}
    for ph in tree.get('phases') or []:
        nodes = ph.get('nodes') or []
        # узлы, которые версия берёт с амулета (items), дают то же, что взятые очком
        taken = nodes + with_items(ph)
        gives = tree_gives(taken, tree_lines, tree.get('attr'), cat, geo)
        on = {eid for eid, ids in nodes_of.items() if ids & {n.get('id') for n in taken}}
        base, src = class_base(plan, geo, nodes)
        inc = percents(gives)
        out[ph['id']] = {'base': base, 'classFrom': src, 'tree': gives['flat'], 'inc': inc, 'ease': gives['ease'],
                         'arms': gives['arms'], 'times': hands.needs(cat, on)[0], 'total': totals(base, gives['flat'], inc),
                         'free': gives['free'], 'odd': [list(x) for x in gives['odd']]}
    return out


def hero_at(plan, tree_lines, geo, pos, lines=None, idx=None, cat=None, values=None, uniques=None):
    """Герой по плану на шаге pos: {stage — название этапа, version — название версии дерева (None — этап
    дерева не назвал), base — атрибуты класса, classFrom — откуда они (class_base), tree — прибавки дерева
    числом, gear — запланировано на вещах, gearLate — сколько целей по атрибуту на вещах в счёт не пошло
    (нет срока или он позже шага), rewards — награды маршрута, inc — проценты повышения, ease — процент снижения
    требований, arms — на сколько ещё они снижены у боевого оружия, total — итог по каждому атрибуту, free и odd — чего
    расчёт в дереве не учёл (tree_gives)}. cat и values (treevalues.json) — по ним видно узлы, что меняют бонусы надетых
    предметов (item_shares); нет их — предметы целиком. uniques — unique_gives плана, когда шагов спрашивают много."""
    idx = idx if idx is not None else {s['id']: i for i, s in enumerate(plan.get('steps') or [])}
    lines = lines if lines is not None else herostats.slot_lines(plan)
    st = buildstage.at(plan, pos)
    ph = buildstage.version(plan, 'tree', pos) or {}
    nodes = ph.get('nodes') or []
    # и узлы восхождения, которые план к этому шагу берёт (по 2 за каждое восхождение плана — ascendancy.taken_at)
    asc = [{'id': nid} for nid in ascendancy.taken_at(plan, pos, plan.get('ascPoints') or ascendancy.POINTS)]
    taken = nodes + with_items(ph) + asc
    gives = tree_gives(taken, tree_lines, (plan.get('tree') or {}).get('attr'), cat, geo)
    base, src = class_base(plan, geo, nodes)
    boosts = hands.boosts(cat, values, [n.get('id') for n in taken])
    uniques = unique_gives(cat, plan) if uniques is None else uniques
    gear, late = gear_plan(plan, idx, lines, pos, item_shares(cat, plan, idx, lines, pos, boosts), uniques[pos] if uniques else None)
    rewards = rewards_plan(plan, idx, pos)
    inc = percents(gives)
    total = totals(base, gives['flat'], inc, gear, rewards)
    return {'stage': (st or {}).get('name'), 'version': (ph.get('name') or ph.get('id')) if ph else None,
            'base': base, 'classFrom': src, 'tree': gives['flat'], 'gear': gear, 'gearLate': late, 'rewards': rewards,
            'inc': inc, 'ease': gives['ease'], 'arms': gives['arms'], 'total': total, 'free': gives['free'],
            'odd': gives['odd']}


def _num(x):
    return int(x) if x == int(x) else x


def check(cat, plan, tree_lines, geo, lang='ru', values=None):
    """Нехватка атрибутов по целям билда: (замечания, чего не знаем). Замечание — одно на цель и атрибут,
    о первом шаге, где не хватило: {kind 'attr', goal, tab, what, step — id шага, stepName, later — название
    этапа, если не хватило не сразу, а с его началом (иначе None), since — название шага, если не сразу, а с шага, на
    котором оружие стало требовать больше или атрибутов стало меньше (иначе None), attr, attrName, need, have, short, text —
    одной строкой («Интеллект: нужно 92, есть 60 — не хватает 32»), detail — из чего сложилось «есть»}. Не хватало и
    до этого шага — замечаний два: с большим требованием не хватает большего. values —
    числа узлов дерева (hero_at)."""
    steps = plan.get('steps') or []
    idx = {s['id']: i for i, s in enumerate(steps)}
    rows, unknown = sources(cat, plan)
    names = {a['id']: a['name'] for a in buildplan.attributes(cat, lang)}
    lines = herostats.slot_lines(plan)
    by_step = buildstage.per_step(plan)
    starts = sorted({i for i in range(1, len(steps)) if by_step[i] != by_step[i - 1]})   # первые шаги этапов
    memo, out, weapons = {}, [], WeaponRules(cat, plan, tree_lines) if any(r.get('held') for r in rows) else None
    uniques = unique_gives(cat, plan)
    sums = [sum(map(sum, x.values())) for x in uniques]
    falls = [i for i in range(1, len(sums)) if sums[i] < sums[i - 1]]     # шаги, где предмет забрал больше: надет, уровень вырос

    def hero(pos):
        if pos not in memo:
            memo[pos] = hero_at(plan, tree_lines, geo, pos, lines, idx, cat, values, uniques)
        return memo[pos]

    for r in rows:
        held = r.get('held')
        turns = weapons.turns(held, r['at'], r['until']) if held else ()
        points = [r['at']] + sorted({p for p in starts + falls if r['at'] < p <= r['until']} | set(turns))
        for a in ATTRS:
            if not r['need'].get(a):
                continue
            said = 0        # во сколько раз больше требовала вещь там, где нехватка уже названа
            for k, pos in enumerate(points):
                h = hero(pos)
                # на этом шаге требование бывает другим: камень поддержки, который вынули раньше, место освободил (atStep)
                here = (r.get('atStep') or {}).get(pos) or r
                times, none = weapons.at(held, pos) if held else (1, ())
                own = here['need'][a] * times
                ease = 0 if r.get('flat') else h['ease'] + (h['arms'] if held and hands.tagged(cat, held[0]) else 0)
                need = 0 if a in none else eased(own, ease)
                have = h['total'][a]
                if have >= need or times <= said:
                    continue
                said = times
                name = names.get(a) or a
                parts = [tr('класс %d') % h['base'][a],
                         tr('дерево «%s» %d') % (h['version'], h['tree'][a]) if h['version'] else tr('дерево не названо'),
                         tr('предметы по плану %s') % _num(h['gear'][a])]
                if h['rewards'][a]:
                    parts.append(tr('награды %s') % _num(h['rewards'][a]))
                detail = i18n.join(' + ', parts)
                if h['gearLate'][a]:
                    detail += tr(' (целей по атрибуту на предметах без срока или со сроком позже шага: %d — не в счёт)') % h['gearLate'][a]
                if h['inc'][a]:
                    detail += (tr(' · повышение %d%%') if h['inc'][a] > 0 else tr(' · снижение %d%%')) % round(abs(h['inc'][a]))
                if times > 1:
                    detail += tr(' · «%s»: требования боевого оружия ×%d (было %d)') % (
                        weapons.who(held, pos, geo, treeplan.face(geo, plan.get('hero'))), times, here['need'][a])
                if ease:
                    detail += tr(' · требования снижены на %d%% (было %d)') % (ease, own)
                out.append({'kind': 'attr', 'goal': r['goal'], 'tab': r['tab'], 'what': here['what'],
                            'step': steps[pos]['id'], 'stepName': steps[pos].get('name') or steps[pos]['id'],
                            'later': h['stage'] if k and pos in starts else None,
                            'since': (steps[pos].get('name') or steps[pos]['id']) if k and pos not in starts else None,
                            'attr': a, 'attrName': name,
                            'need': need, 'have': have, 'short': need - have,
                            'text': tr('%s: нужно %d, есть %d — не хватает %d') % (name, need, have, need - have),
                            'detail': detail})
                if not turns:
                    break
    out.sort(key=lambda f: (idx[f['step']], f['what']))
    return out, unknown
