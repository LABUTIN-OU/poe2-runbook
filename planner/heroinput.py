# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Герой, каким его знает программа, — вход счёта урона (herodamage.py).

Откуда что:
  * умения героя, их поддержки и уровни камней — состояние «Игры» (core.derive: holders — умения плана, которые у
    героя есть, с отмеченными поддержками и ступенями «уровень N»; itemSkills — умения надетых вещей не из плана);
  * умения Восхождения — взятые узлы (лог) и ascGrants плана: узел «Бария Келари» даёт «Келари, Порочные пески»,
    узел «Обман Келари» — приказ к ней; уровень такого умения — по уровню героя (таблица игры «Used for Item Implicit
    and Ascendancy Skill», rules.gemHero каталога: герой 70-го уровня — умение 16-го, как в окне игры);
  * «+N к уровню …» — строки надетых вещей (GEM_LEVEL: какой стат каким умениям);
  * прибавки — взятые узлы дерева и Восхождения (treevalues.json) и строки надетых вещей кодами статов игры (слой
    языка каталога: та же разборка строки, что у паспорта вещи, itemstats); свойства самой вещи (local_*) — нет: они
    уже внутри её чисел и героя не меняют;
  * сколько разных постоянных призывов — для «Сборища» и узлов «за каждый вид» — по тегам камней умений героя;
  * щит в руке (shield_context): есть ли он — для узлов «урон умений атаки, пока вы держите щит»; сколько на нём брони и
    уклонения — «урон от атак за каждые 75 брони и уклонения предмета на надетом щите»; его шанс блока — «урон умений щита за
    каждые 2% шанса заблокировать урон от атак».
Чего программа не знает — список unknown ({what, why, low?, high?}): что у него есть границы, счёт берёт в ширину
диапазона (herodamage: low — меньший урон, high — больший).

Чистые функции: на входе каталог, камни, данные урона, состояние «Игры» и забег, на выходе числа и оговорки."""
import copy
import re

import core
import gamedata
import hands
import heromodel
import itemstats

# «+N к уровню …» вещей: стат игры -> теги камня, которые нужны все (пусто — любой камень)
GEM_LEVEL = {
    'all_skill_gem_level_+': (),
    'minion_skill_gem_level_+': ('minion',),
    'spell_skill_gem_level_+': ('spell',),
    'attack_skill_gem_level_+': ('attack',),
    'melee_skill_gem_level_+': ('melee',),
    'projectile_skill_gem_level_+': ('projectile',),
    'physical_spell_skill_gem_level_+': ('physical', 'spell'),
    'fire_skill_gem_level_+': ('fire',),
    'cold_skill_gem_level_+': ('cold',),
    'lightning_skill_gem_level_+': ('lightning',),
    'chaos_skill_gem_level_+': ('chaos',),
    'fire_spell_skill_gem_level_+': ('fire', 'spell'),
    'cold_spell_skill_gem_level_+': ('cold', 'spell'),
    'lightning_spell_skill_gem_level_+': ('lightning', 'spell'),
    'chaos_spell_skill_gem_level_+': ('chaos', 'spell'),
    'curse_skill_gem_level_+': ('curse',),
    'herald_skill_gem_level_+': ('herald',),
    'totem_skill_gem_level_+': ('totem',),
    'trap_skill_gem_level_+': ('trap',),
    'grenade_skill_gem_level_+': ('grenade',),
    'warcry_skill_gem_level_+': ('warcry',),
    'nova_skill_gem_level_+': ('nova',),
    'slam_skill_gem_level_+': ('slam',),
    'strike_skill_gem_level_+': ('strike',),
    'storm_skill_gem_level_+': ('storm',),
    'wind_skill_gem_level_+': ('wind',),
    'plant_skill_gem_level_+': ('plant',),
    'hazard_skill_gem_level_+': ('hazard',),
    'mark_skill_gem_level_+': ('mark',),
}
ELEMENTAL_LEVEL = 'elemental_skill_gem_level_+'      # любой из огня, холода, молнии
RE_LEVEL = re.compile(r'gem_level_\+$|skill_level_\+')


def english(title):
    """«Скелет-снайпер (Skeletal Sniper)» -> Skeletal Sniper (как называет программа: core.english_name)."""
    return core.english_name(title or '')


def gem_index(gems):
    """Название камня по-английски -> ключи каталога (у одноимённых сначала обычный камень, потом уникальный и
    заготовки «Unknown»); «Spectre: {0}» — по началу «Spectre: »."""
    exact, prefix = {}, []
    for key, g in (gems or {}).items():
        name = g.get('name') or ''
        if '{0}' in name:
            prefix.append((name.split('{0}')[0], key))
        else:
            exact.setdefault(name, []).append(key)
    for keys in exact.values():
        keys.sort(key=lambda k: 'Unique' in k or 'Unknown' in k)
    return exact, prefix


def chosen(gem, name):
    """Монстр, которого игрок выбрал для камня: «Companion: {0}» и «Companion: Plague Harvester» -> Plague Harvester; не выбрал — ''. Камень
    без выбора — None."""
    head, hole, _rest = ((gem or {}).get('name') or '').partition('{0}')
    return None if not hole else name[len(head):].strip() if name.startswith(head) else ''


def summons(goal, gem):
    """Сколько приспешников у умения, где каждый занимает свою цену: сколько назвал автор плана (minions), иначе — как ставит игра; у
    остальных — один вызов (limits.Prep.count — то же правило для духа)."""
    res = (gem or {}).get('reserve') or {}
    own = (goal or {}).get('minions') if 'MultipleReservation' in (res.get('types') or ()) else None
    return own if core.is_int(own) and own >= 1 else res.get('count') or 1


def gem_key(index, name, prefer=None):
    """Ключ камня по английскому названию (у одноимённых — тот, в чьём ключе есть prefer, иначе первый)."""
    exact, prefix = index
    keys = exact.get(name) or []
    if keys:
        return next((k for k in keys if prefer and prefer in k), keys[0])
    return next((k for p, k in prefix if p and name.startswith(p)), None)


# --- вещи -----------------------------------------------------------------------------------------------------------
def item_stats(cat, item, own=False):
    """Строки одной надетой вещи кодами статов игры: ({код: сумма}, [строки, которых каталог не знает]). Свойства самой
    вещи (local_*) — нет: они уже внутри её чисел (own — вместе с ними). Свойства лежат в mods, у простой копии тоже
    (itemcopy.own_mods); прочие строки предмета — числа блока, подсказки, легенда — не свойства. Разбор строки — тот же, что
    у паспорта вещи (itemstats): форма строки
    на языке клиента -> ключ слоя языка каталога (у семейства аффикса — его строки; у фразы с двумя свойствами — по тому, что у
    предмета своё: itemstats.whose) -> коды статов и знак."""
    out, lost = {}, []
    if not item:
        return out, lost
    by_id, layers, nums = itemstats.stat_index(cat), itemstats.layer_index(cat), itemstats.whose(cat, item)
    opens = (item.get('around') or {}).get('opens') or {}

    def line(shape, text, values, allowed=None):
        for sid, v in opens.get(text) or ():        # родство: бонусы, что открыли надетые предметы (affinity)
            out[sid] = out.get(sid, 0) + v
        if text in opens:
            return
        got = itemstats.read_line(cat, item.get('lang'), shape, values, allowed, by_id, layers=layers, **nums)
        if got is None:
            lost.append(text)
            return
        # строка утерянного самоцвета — столько раз, сколько узлов у него в радиусе (itemstats.in_radius)
        key, values = itemstats.in_radius(cat, item, got[0], got[1]) or ('', ())
        for sid, v in zip(key.split(), values):
            if (sid.startswith('local_') and not own) or v is None:
                continue
            out[sid] = out.get(sid, 0) + v

    for m in item.get('mods') or []:
        fam = (cat.get('mods') or {}).get(m.get('fam')) if m.get('fam') else None
        allowed = set(fam['lines']) if fam and fam.get('lines') else None
        for shape, text, values in zip(m.get('shapes') or (), m.get('lines') or (), m.get('values') or ()):
            line(shape, text, values, allowed)
    # сколько самоцвет в гнезде прибавляет самим узлам вокруг него сверх посчитанного у героя (jewelradius.seated)
    for sid, v in (item.get('around') or {}).get('nodes') or ():
        out[sid] = out.get(sid, 0) + v
    return out, lost


def gear_stats(cat, worn, hero=None):
    """Надетое целиком: ({код стата игры: сумма}, [{slot, text} — строки, которых каталог не знает], строки предметов по
    местам — {место: (класс, {код: сумма})}). hero — узлы, что меняют доли бонусов (hands.boosts): суммы — с долями."""
    out, lost, rows = {}, [], {}
    for spot, e in sorted((worn or {}).items()):
        item = (e or {}).get('item')
        st, miss = item_stats(cat, item)
        rows[spot] = ((item or {}).get('cls_id'), st)
        for sid, v in st.items():
            out[sid] = out.get(sid, 0) + v
        lost += [{'slot': spot.split('/', 1)[0], 'text': t} for t in miss]
    for sid, v in shared_more(cat, rows, hero).items():
        out[sid] = out.get(sid, 0) + v
    return out, lost, rows


def shared_more(cat, rows, hero=None):
    """Сколько к строкам предметов прибавляют доли бонусов: {код стата игры: число, со знаком}. rows — {место: (класс, {код:
    сумма})}, hero — узлы героя, что меняют доли (hands.boosts). Колчан, кольца и амулет — с их усилением (hands.shares),
    каждое свойство целым числом (itemstats.share_line); амулет, чьи бонусы достаются приспешникам, — без строк; правило рук
    (фокус при посохе, жезл при луке) — долей числа, как в паспорте предмета (itemstats.share_part)."""
    rules, out = hands.bonus_rules(cat), {}
    spots = [k for k, (cls, _st) in rows.items() if cls]
    boosts = [{'boosts': [{'gid': sid, 'v': v} for sid, v in rows[k][1].items() if sid in rules]} for k in spots]
    for k, s in zip(spots, hands.shares(cat, [hands.held(cat, rows[k][0], k) for k in spots], hero, boosts)):
        for sid, v in rows[k][1].items() if s else ():
            got = itemstats.share_line(cat, sid, v, s[0]) if s[2] is None else itemstats.share_part((sid,), v, s[0], s[1])
            out[sid] = out.get(sid, 0) + got - v
    return out


GUARD_STEP = 75     # «#% увеличение урона от атак за каждые 75 брони и уклонения предмета на надетом щите»


def shield_guard(cat, items):
    """Сколько раз по 75 брони и уклонения набирается на щите в руке (items — предметы героя). Правило строки игры: числа
    предмета, как они написаны на нём («Броня: 243» — с качеством и вставками, без процентов героя), сначала складываются, неполные
    75 не в счёт (так же считает Path of Building: PerStat по сумме, целое вниз). Щита нет — 0."""
    n = 0
    for it in items or ():
        if (it or {}).get('cls_id') in gamedata.SHIELDS:
            p = itemstats.passport(cat, it)
            n += sum(heromodel.item_number(p, sid) for sid in ('armour', 'evasion'))
    return int(n // GUARD_STEP)


BLOCK_STEP = 2      # «#% увеличение урона умений щита за каждые 2% вероятности заблокировать урон от атак»


def shield_context(cat, items):
    """Что о щите в руке спрашивают строки узлов (herodamage.MODS: per): shield — держит ли герой щит (1 или 0), shieldGuard
    — сколько на нём раз по 75 брони и уклонения (shield_guard), blockTwos — сколько раз по 2% шанса блока. Шанс блока — число
    самого щита: увеличения с узлов программа к нему не прибавляет, поэтому урон не больше настоящего. items — предметы героя."""
    held = [it for it in items or () if (it or {}).get('cls_id') in gamedata.SHIELDS]
    block = sum(heromodel.item_number(itemstats.passport(cat, it), 'block') for it in held)
    return {'shield': int(bool(held)), 'shieldGuard': shield_guard(cat, held), 'blockTwos': int(block // BLOCK_STEP)}


def level_bonus(stats, tags):
    """Сколько уровней камню с такими тегами дают строки вещей «+N к уровню …»: (число, [коды]) и строки этого рода,
    которые программа к камню отнести не умеет (уровень «осквернённых» камней, умения по названию)."""
    tags = set(tags or ())
    n, used, other = 0, [], []
    for sid, v in (stats or {}).items():
        if not RE_LEVEL.search(sid):
            continue
        need = GEM_LEVEL.get(sid)
        if need is not None:
            if set(need) <= tags:
                n += v
                used.append(sid)
        elif sid == ELEMENTAL_LEVEL:
            if tags & {'fire', 'cold', 'lightning'}:
                n += v
                used.append(sid)
        else:
            other.append(sid)
    return n, used, other


def asc_level(cat, hero_level):
    """Уровень умения Восхождения и неявного умения вещи по уровню героя: старший, чей порог (rules.gemHero, таблица
    игры «Used for Item Implicit and Ascendancy Skill», poe2db) не выше уровня героя. None — нет таблицы или уровня."""
    table = ((cat or {}).get('rules') or {}).get('gemHero') or []
    if not table or not isinstance(hero_level, int):
        return None
    got = [n for n, lo in enumerate(table, 1) if isinstance(lo, int) and lo <= hero_level]
    return got[-1] if got else None


# --- умения ---------------------------------------------------------------------------------------------------------
def _skill_rows(view):
    """Умения героя из состояния «Игры»: [(цель плана, поддержки — названия, ступень уровня или None)]."""
    out = []
    for r in (view or {}).get('holders') or []:
        if r.get('slot') or str(r.get('id') or '').startswith('slot:'):
            continue
        have = (r.get('base') or {}).get('have')
        if not have:
            if r.get('had'):        # выключено надетым предметом: сейчас его урон — ноль, а без предмета — нет
                out.append((r['had']['have'], r['had']['supports'], r['had']['level']))
            continue
        sups, level = [], None
        for p in r.get('parts') or []:
            h = p.get('have') or {}
            if not h.get('title'):
                continue
            if h.get('part') == 'level':
                if str(h['title']).isdigit():
                    level = max(level or 0, int(h['title']))
            else:
                sups.append(h['title'])
        out.append((have, sups, level))
    return out


def skills_of(cat, gems, view, plan, asc_nodes, hero_level, gear, planned=None):
    """Умения героя для herodamage.hero_sources: ([{gem, level, supports, count, title, how, levels}], unknown).
    levels — из чего уровень: own (камень, предмет или уровень героя), items (строки вещей), how — откуда own; planned(цель) —
    уровень камня по плану: им идёт камень, чей уровень игрок не отметил (levels.plan). У камня, чьего монстра выбирает игрок, —
    ещё и monster (chosen)."""
    index = gem_index(gems)
    goals = {g.get('id'): g for g in (plan or {}).get('goals') or [] if isinstance(g, dict)}
    grants = (plan or {}).get('ascGrants') or {}
    out, unknown, seen = [], [], set()

    def add(key, title, own, how, sups, count=1, goal=None):
        """Умение в список. own — уровень без вещей (None — не знает никто: от 1 до того, что позволяет уровень
        героя); level — для low, levelHigh — для high."""
        gem = gems.get(key) or {}
        bonus, used, other = level_bonus(gear, gem.get('tags'))
        for sid in other:
            unknown.append({'what': title, 'why': 'строка вещи «%s» — к какому умению, программа не знает' % sid})
        lo = own if own is not None else 1
        hi = own if own is not None else (asc_level(cat, hero_level) or 1)
        if own is None:
            unknown.append({'what': title, 'why': 'уровень камня не отмечен', 'low': lo, 'high': hi})
        row = {'gem': key, 'title': title, 'how': how, 'supports': sups, 'count': count, 'goal': goal,
               'levels': {'own': own, 'items': bonus, 'used': used}}
        whom = chosen(gem, english(title))
        if whom is not None:
            row['monster'] = whom
        if own is None and planned and goals.get(goal):
            row['levels']['plan'] = planned(goals[goal])
        if how == 'item' and bonus:
            # «+N к уровню …» вещей на умение самого предмета: в окнах игры подтверждено у Восхождения (Келари) и у камня
            # (снайпер), у умения предмета — нет; в ширину диапазона
            unknown.append({'what': title, 'why': 'действует ли «+%d к уровню» вещей на умение предмета — не проверено'
                                                  % bonus, 'low': lo, 'high': hi + bonus})
            row['level'], row['levelHigh'] = lo, hi + bonus
        else:
            row['level'], row['levelHigh'] = lo + bonus, hi + bonus
        out.append(row)
        seen.add(key)

    for have, sup_titles, level in _skill_rows(view):
        goal = goals.get(have.get('id')) or {}
        name = english(have.get('title'))
        sups = []
        for t in sup_titles:
            sk = gem_key(index, english(t))
            if sk:
                sups.append(sk)
            else:
                unknown.append({'what': have.get('title'), 'why': 'поддержки «%s» в каталоге нет' % t})
        if goal.get('fromNode') and (grants.get(goal['fromNode']) or {}).get('skill'):
            key = gem_key(index, grants[goal['fromNode']]['skill'])
            own, how = asc_level(cat, hero_level), 'ascendancy'
        elif have.get('fromItem'):
            key = gem_key(index, name, prefer='WeaponSkill') or gem_key(index, name)
            own, how = have.get('itemLevel'), 'item'
        else:
            key = gem_key(index, name)
            own, how = level, 'gem'
        if not key:
            unknown.append({'what': have.get('title'), 'why': 'камня в каталоге нет — урон не в счёте'})
            continue
        add(key, have.get('title'), own, how, sups, summons(goal, gems.get(key)), goal=have.get('id'))
    # умения не из плана: поддержки — что вставил игрок (run.sockets)
    extra = [(gem_key(index, english(x.get('title'))), x, [k for k in (gem_key(index, english(s)) for s in x.get('supports') or ()) if k])
             for x in (view or {}).get('itemSkills') or []]
    put = {key: sups for key, _x, sups in extra if sups}
    # умения взятых узлов Восхождения, которых нет среди целей плана (приказ «Обман Келари»): уровень — по герою
    for nid in asc_nodes or ():
        g = grants.get(nid) or {}
        key = gem_key(index, g.get('skill') or '')
        if key and key not in seen:
            add(key, g.get('title') or g.get('skill'), asc_level(cat, hero_level), 'ascendancy', put.get(key, []))
    # умения надетых вещей не из плана (itemSkills): уровень — от предмета; поддержки — что вставил игрок (run.sockets)
    for x in (view or {}).get('itemSkills') or []:
        key = gem_key(index, english(x.get('title')))
        if not key or key in seen:
            continue
        sups = [k for k in (gem_key(index, english(s)) for s in x.get('supports') or ()) if k]
        add(key, x.get('title'), x.get('level'), 'item', sups, summons(None, gems.get(key)))
    return out, unknown


def spent(cat, gems, view, plan, nodes):
    """Статы, которые герой тратит своими умениями: {'ward'} — среди его умений и вставленных в них камней поддержки есть с ценой
    в руническом барьере (spends камня в каталоге: catalog/build.py, gem_spends). К удару босса такого барьера может не быть."""
    if not any(g.get('spends') for g in (gems or {}).values()):
        return set()
    rows, _unknown = skills_of(cat, gems, view, plan, nodes, None, {})
    return {sid for s in rows for key in [s['gem']] + s['supports'] for sid in (gems.get(key) or {}).get('spends') or ()}


def companion(cat, gems, view, plan, nodes):
    """Есть ли у героя компаньон: среди его умений одно держит его при герое (CreatesCompanion в reserve камня: «Компаньон: {0}», «Стая
    волков»)."""
    keeps = {key for key, g in (gems or {}).items() if 'CreatesCompanion' in ((g.get('reserve') or {}).get('types') or ())}
    return bool(keeps) and any(s['gem'] in keeps for s in skills_of(cat, gems, view, plan, nodes, None, {})[0])


def stages(cat, gems, view, plan, nodes):
    """Ступени защиты, которые копят постоянные умения героя (itemstats.STAGES: «Танцующий с ветром»): [(стат, на сколько процентов «больше»
    за ступень, сколько ступеней, за сколько секунд ступень)]. Уровень камня не отмечен — счёт по первому."""
    known = itemstats.stages(cat)
    keeps = {key for key, g in (gems or {}).items() if known.keys() & set(g.get('skills') or ())}
    out = []
    for s in skills_of(cat, gems, view, plan, nodes, None, {})[0] if keeps else ():
        for skill in gems[s['gem']].get('skills') or () if s['gem'] in keeps else ():
            for sid, pct, most, every in known.get(skill) or ():
                out.append((sid, pct, most, every[max([n for n in every if n <= (s['level'] or 1)], default=min(every))]))
    return out


def life_held(cat, gems, view, plan, nodes, tree_values=None):
    """Сколько процентов здоровья удерживают умения героя вместо духа: с камнем поддержки «… making them Reserve Life instead of
    Spirit» (lifeForSpirit камня в каталоге: catalog/build.py, gem_life). Считаем столько духа, сколько умение и его камни поддержки
    заняли бы без этого камня (limits.held); цена умения на разных уровнях разная — берём наибольшую. Меньшая эффективность
    удержания (nodes, tree_values) долю увеличивает; большую не берём: действует ли она на здоровье, не известно, а запас лучше
    показать меньше, чем больше."""
    per = {key: g['lifeForSpirit'] for key, g in (gems or {}).items() if g.get('lifeForSpirit')}
    if not per:
        return 0
    import limits
    rows, _unknown = skills_of(cat, gems, view, plan, nodes, None, {})
    rule, total = ((cat or {}).get('rules') or {}).get('reservation') or {}, 0
    for s in rows:
        share = max([per[key] for key in s['supports'] if key in per], default=0)
        if not share:
            continue
        gem, own = gems[s['gem']], [gems[key] for key in s['supports']]
        res, spirit = gem.get('reserve') or {}, max(gem.get('spirit') or [0])
        if res.get('perCurse'):         # «Богохульство» занимает дух за каждое проклятие в гнёздах
            spirit = res['perCurse'] * sum(g.get('type') != 'support' for g in own)
        k = limits.dearer(*limits.efficiency(rule, tree_values, set(res.get('types') or ()), nodes))
        total += share * sum(limits.held(spirit, [limits.stone(g) for g in own if g.get('type') == 'support'], k, k))
    return round(float(total) / 100, 2)


def persistent_types(gems, skills):
    """Сколько разных постоянных призывов у героя (теги камня minion и persistent) — для «Сборища» и узлов «за каждый
    вид»: призрак тоже считается, даже если его урона программа не знает."""
    return len({s['gem'] for s in skills if {'minion', 'persistent'} <= set((gems.get(s['gem']) or {}).get('tags') or ())})


def hero_input(cat, gems, view, plan, events, worn, tree_values, anoint=(), planned=None):
    """Вход счёта урона: {skills, mods, context, unknown, gear, nodes, heroLevel} — и строки предметов по местам (rows) с
    узлами, что меняют доли их бонусов (boosts): по ним invest меряет замену предмета. view — состояние «Игры» (core.derive),
    plan — план героя (ascGrants, цели), events — события лога забега, worn — надетое (run.worn), tree_values —
    treevalues.json, anoint — узлы зачарования амулета, planned — уровень камня по плану (skills_of)."""
    import wearcheck
    main, asc = wearcheck.taken(events or [])
    nodes = list(main) + list(asc) + [n for n in anoint or () if n and n not in main]
    tree = {}
    for nid in nodes:
        for sid, v in (tree_values or {}).get(nid) or ():
            tree[sid] = tree.get(sid, 0) + v
    hero = {'boosts': hands.boosts(cat, tree_values, nodes)}
    gear, lost, rows = gear_stats(cat, worn, hero)
    mods = dict(tree)
    for sid, v in gear.items():
        mods[sid] = mods.get(sid, 0) + v
    hero_level = ((view or {}).get('hero') or {}).get('level')
    skills, unknown = skills_of(cat, gems, view, plan, asc, hero_level, gear, planned)
    unknown += [{'what': x['slot'], 'why': 'строку вещи «%s» каталог не знает — не в счёте' % x['text']} for x in lost]
    unknown.append({'what': 'сколько приспешников у призыва', 'why': 'игрок выбирает в окне умений; взято число плана, а без него — '
                                                                     'как ставит игра'})
    # самоцветы во взятых гнёздах — в надетом (server._worn_counted): их строки в счёте, как у вещей
    unknown.append({'what': 'качество камней', 'why': 'программа их не знает — не в счёте'})
    context = {'persistentTypes': persistent_types(gems, skills),
               **shield_context(cat, [(e or {}).get('item') for e in (worn or {}).values()])}
    return {'skills': skills, 'mods': mods, 'context': context,
            'unknown': unknown, 'gear': gear, 'rows': rows, 'boosts': hero['boosts'], 'tree': tree, 'nodes': nodes,
            'heroLevel': hero_level}


# --- для страницы: имена атак, неизвестные слоты, герой через два уровня -------------------------------------------------
SLOTS = 10      # сколько слотов надетого у героя (оружие, вторая рука, шлем, доспех, перчатки, сапоги, пояс, амулет, кольца)


def gem_label(cat, en, lang):
    """Название камня на языке страницы — данными игры (слой языка каталога); по-английски — как есть; в слое его нет —
    None (своих переводов нет)."""
    if lang == 'en':
        return en
    return ((((cat or {}).get('lang') or {}).get(lang) or {}).get('gems') or {}).get(en)


def attack_name(cat, gems, attack, lang):
    """Имя атаки на языке страницы, как его знает каталог: у приказа — его название, если оно есть среди камней («Обман
    Келари»), иначе — камень, который даёт приказ (у «Kelari's Brutality» своего названия среди камней нет —
    «Келари, Порочные пески», и по-английски тоже «Kelari, the Tainted Sands»); у обычного умения приспешника — камень
    призыва («Скелет-маг молний»); у своего умения героя — его камень. Камня нет в слое языка — английское название."""
    gem_en = (gems.get(attack.get('gem')) or {}).get('name') or attack.get('name') or attack.get('skill') or ''
    if attack.get('mode') == 'command' and attack.get('name') in _gem_names(gems):
        own = gem_label(cat, attack['name'], lang)
        if own:
            return own
    return gem_label(cat, gem_en, lang) or gem_en


_NAMES = {}


def _gem_names(gems):
    """Английские названия камней каталога (одно правило имени на всех языках: своё имя у приказа — только если оно
    есть среди камней)."""
    key = id(gems)
    if key not in _NAMES:
        _NAMES.clear()
        _NAMES[key] = {g.get('name') for g in (gems or {}).values()}
    return _NAMES[key]


def unknown_slots(worn, shut=()):
    """В скольких слотах из десяти надетое программе неизвестно (копии вещи нет). Двуручное оружие занимает и вторую
    руку — она известна; известно и место, которое закрыл уникальный предмет (shut): в нём пусто."""
    known = {str(k).split('/', 1)[0] for k in (worn or {})} | set(shut)
    weapon = ((worn or {}).get('weapon/') or {}).get('item') or {}
    if 'twohand' in (weapon.get('tags') or ()):
        known.add('offhand')
    return max(0, SLOTS - len(known & {'weapon', 'offhand', 'helmet', 'body', 'gloves', 'boots', 'belt', 'amulet',
                                         'ring1', 'ring2'}))


def ahead_input(cat, gems, view, plan, hin, tree_values, levels=2):
    """Герой через levels уровней — по плану: (вход как hero_input, что добавится [{kind: 'node', id, name} | {kind:
    'gem', name — английское название камня, level — до какого вырастет}], почему ничего) — ответ на вопрос автора
    «стоит ли взять ещё 2 уровня». Узлы — следующие по порядку плана (состояние «Игры»: tree.next) на свободные очки и
    очки этих уровней (по одному за уровень); камни — ступени «уровень N» плана у умений героя, чей срок уже наступил
    (шаг цели — нынешний или раньше) и чей порог (rules.gemHero) не выше уровня героя + levels; умение Восхождения — по
    уровню героя + levels (та же таблица). Чего план не говорит, то не меняется: «камни +1» не подставляются."""
    level = (hin or {}).get('heroLevel')
    if not isinstance(level, int):
        return None, [], 'уровень героя не известен'
    table = ((cat or {}).get('rules') or {}).get('gemHero') or []
    out = {'skills': copy.deepcopy(hin['skills']), 'mods': dict(hin['mods']), 'context': dict(hin['context']),
           'heroLevel': level + levels, 'unknown': list(hin.get('unknown') or ())}
    what = []
    tree = (view or {}).get('tree') or {}
    take = (tree.get('next') or [])[:max(0, int(tree.get('free') or 0)) + levels]
    for n in take:
        for sid, v in (tree_values or {}).get(n.get('id')) or ():
            out['mods'][sid] = out['mods'].get(sid, 0) + v
        what.append({'kind': 'node', 'id': n.get('id'), 'name': n.get('name')})
    # узел, что усиливает бонусы надетого предмета («20% увеличение бонусов, полученных от надетого колчана»), — строками предмета
    now = hin.get('boosts') or {}
    then = hands.boosts(cat, tree_values, list(hin.get('nodes') or ()) + [n.get('id') for n in take])
    if then != now:
        for boosts, sign in ((now, -1), (then, 1)):
            for sid, v in shared_more(cat, hin.get('rows') or {}, {'boosts': boosts}).items():
                out['mods'][sid] = out['mods'].get(sid, 0) + sign * v
    # ступени «уровень N» плана, срок которых уже наступил (шаг цели — нынешний шаг героя или раньше): ступени поздних
    # шагов план назначает не на эти два уровня (камень ещё не выпал), их не берём
    order = {st.get('id'): i for i, st in enumerate((plan or {}).get('steps') or ())}
    pos = (view or {}).get('pos')
    steps = {}
    for g in (plan or {}).get('goals') or ():
        if (isinstance(g, dict) and g.get('kind') == 'gem' and g.get('part') == 'level' and g.get('for')
                and str(g.get('title')).isdigit()):
            due = not isinstance(pos, int) or not g.get('need') or order.get(g['need'], 0) <= pos
            if due:
                steps.setdefault(g['for'], set()).add(int(g['title']))

    def ok(n):
        return 1 <= n <= len(table) and isinstance(table[n - 1], int) and table[n - 1] <= level + levels
    for s in out['skills']:
        own = s['levels'].get('own')
        if s.get('how') == 'gem' and s.get('goal') and isinstance(own, int):
            new = max([n for n in steps.get(s['goal'], ()) if n > own and ok(n)], default=None)
        elif s.get('how') == 'ascendancy' and isinstance(own, int):
            new = asc_level(cat, level + levels)
            new = new if new and new > own else None
        else:
            new = None
        if new:
            s['level'] += new - own
            s['levelHigh'] += new - own
            s['levels'] = dict(s['levels'], own=new)
            what.append({'kind': 'gem', 'name': (gems.get(s['gem']) or {}).get('name'), 'gem': s['gem'],
                         'title': s.get('title'), 'level': new})
    if not what:
        return None, [], 'плану нечего добавить за %d уровня' % levels
    return out, what, None
