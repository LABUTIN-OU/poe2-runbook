# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Польза оберега для этого героя: что из его действия у героя работает, а что нет и почему.

Оберег действует секунды, и одной меры у оберегов разных баз нет: «+25% к сопротивлению огню» и «Дарует иммунитет к поджогу»
числами не сравнить. Видно другое — даёт ли он этому герою хоть что-то. Сопротивление, что и без оберега на пределе, он не поднимет;
иммунитет, который у героя есть всегда, второй раз не нужен; свирепость усиливает только атаки самого героя. Слова автора 01.01.2027 об
«Избраннике Нгамаху (Ngamahu's Chosen)» при огне 83% из 75: «программу то нужно научить не говорить что этот лучше оберега скажем
дающего иммунитет к поджогу... сравнение в F2 вводит в заблуждение».

  Held(cat, hero, worn, key, item, away) -> надетые обереги у героя с новой вещью: хватит ли ячеек нужным (herostats.cells_told);
  facts(cat, hero, worn, nodes, values) -> что у героя есть без оберегов (None — модели героя нет: судить не о чём);
  of(cat, item, have, lang)             -> Use: действие оберега по частям.
  measured(cat, have)                   -> паспорт оберега для сравнения: доля восстановления флакона — числом здоровья и маны.
Чистые функции: каталог, герой и надетое — аргументы. Свойства игры — по именам, у любого оберега, обычного и уникального."""
import math

import flaskplaces
import flasks
import gamedata
import heromodel
import herostats
import i18n
import itemcopy
import itemstats
import toughness
from i18n import tr

RESIST = {'base_fire_damage_resistance_%': 'res_fire', 'base_cold_damage_resistance_%': 'res_cold',
          'base_lightning_damage_resistance_%': 'res_lightning', 'base_chaos_damage_resistance_%': 'res_chaos'}
# признак базы оберега -> строки узлов и надетого, с которыми он у героя есть всегда
IMMUNE = {
    'base_immune_to_freeze': ('base_immune_to_freeze', 'base_cannot_be_frozen', 'base_cannot_be_chilled_or_frozen'),
    'immune_to_bleeding': ('immune_to_bleeding', 'base_unaffected_by_bleeding'),
    'immune_to_poison': ('immune_to_poison', 'cannot_be_poisoned', 'base_unaffected_by_poison'),
    'base_immune_to_ignite': ('base_immune_to_ignite', 'base_cannot_be_ignited', 'unaffected_by_ignite'),
    'base_immune_to_shock': ('base_immune_to_shock', 'base_cannot_be_shocked'),
    'base_cannot_be_stunned': ('base_cannot_be_stunned', 'cannot_be_light_stunned'),     # сильное оглушение игроку почти не грозит
    'slows_have_no_potency_on_you': ('slows_have_no_potency_on_you',),
    'immune_to_curses': ('immune_to_curses', 'unaffected_by_curses'),
}
ALWAYS = frozenset(gid for gids in IMMUNE.values() for gid in gids)
ASKED = (*RESIST.values(), 'es', 'armour')          # от каких чисел героя зависит, работает ли оберег (facts: stats)
# свойства уникальных оберегов, что дают любому герою; «Дарует заряд энергии» здесь нет: сами заряды не дают ничего, их тратят умения
SURE = ('charm_gain_onslaught_during_effect', 'charm_create_consecrated_ground_when_used', 'charm_possesed_by_',
        'charm_enemies_extra_damage_rolls_with_lightning_damage_during_effect', 'charm_ignite_ground_as_though_dealing_fire_damage_equal_to_',
        'charm_x%_of_chaos_damage_from_hits_prevented_recouped_as_life_and_mana_during_effect')
# доля восстановления флакона: какого и чем она становится — тем же числом, что у обычного оберега «Здоровье при использовании»
FLASK = {'charm_recover_life_equal_to_x%_of_mana_flask_recovery_amount': (flaskplaces.MANA, 'charm_life'),
         'charm_recover_mana_equal_to_x%_of_life_flask_recovery_amount': (flaskplaces.LIFE, 'charm_mana')}
# свойство уникального оберега -> без чего оно герою ничего не даёт: атаки — он сам бьёт атаками, остальное — стат героя
NEEDS = {'charm_grants_up_to_your_maximum_rage_when_used': 'attacks',
         'charm_energy_shield_recharge_starts_when_used': 'es',
         'charm_defend_with_double_armour_during_effect': 'armour'}
LACK = {'attacks': tr('свирепость усиливает только ваши атаки, а урон у вас не от них'), 'es': tr('у вас нет энергощита'),
        'armour': tr('у вас нет брони')}


# числа, что значат одно и то же у оберегов любых баз; длительность и запас использований — о разном действии
GAIN = ('charm_guard', 'charm_life', 'charm_mana')


class Use:
    """Действие оберега: parts — [(ключ, строка предмета или None, работает ли: True, False, None — программа не знает, почему нет)], on —
    та же строка на языке страницы (itemcopy.lines_on). Ключ — свойство игры: у оберегов одной базы он один и тот же."""
    __slots__ = ('parts', 'on')

    def __init__(self, parts, on=str):
        self.parts, self.on = list(parts), on

    @property
    def idle(self):
        """Не работает ни одна часть: такой оберег герою ничего не даёт."""
        return bool(self.parts) and all(acts is False for _k, _t, acts, _w in self.parts)

    @property
    def doubt(self):
        """Действие базы не работает, а свойства уникального программа не знает («Дарует заряд энергии»: заряды тратят умения)."""
        return not self.idle and any(acts is False for _k, _t, acts, _w in self.parts) and not any(acts for _k, _t, acts, _w in self.parts)

    def why(self):
        """Почему не даёт — одной строкой."""
        out = []
        for _k, _t, acts, why in self.parts:
            if acts is False and why and why not in out:
                out.append(why)
        return i18n.join(' · ', out)


def standing(nodes, values):
    """Иммунитеты взятых узлов, что у героя есть всегда (ALWAYS), по алфавиту: поле immune героя — для сравнения вещей, которое узлов не знает (Held)."""
    return tuple(sorted({gid for n in nodes or () for gid, v in (values or {}).get(n) or () if v and gid in ALWAYS}))


def _own(cat, worn, nodes, values):
    """Строки узлов и надетого, что дают герою иммунитет всегда (ALWAYS)."""
    got = set(standing(nodes, values))
    for item in worn:
        for key in flasks.item_stats(cat, item)[1]:
            got.update(ALWAYS.intersection(key.split()))
    return got


def attacks(hero):
    """Бьёт ли герой сам и атаками — по счёту урона (pobcount.Model.own): True, False; счёта нет — None."""
    model = getattr(getattr((hero or {}).get('meter'), 'dmg', None), 'model', None)
    return getattr(model, 'own', None) == 'attack' if model is not None else None


def facts(cat, hero, worn, nodes=(), values=None):
    """Что у героя есть без оберегов: stats — {стат: (число, предел или None)}, own — иммунитеты, attacks — attacks(hero), flasks — {место
    флакона: сколько он восстанавливает за глоток}. worn — память надетого."""
    if hero is None:
        return None
    items = [e['item'] for k, e in (worn or {}).items() if flaskplaces.cell_of(k) is None and (e or {}).get('item')]
    pairs = [(itemstats.passport(cat, it) or herostats.EMPTY, it.get('cls_id')) for it in items]
    want = set(RESIST.values()) | {'es', 'armour'}
    tot = heromodel.totals(cat, hero, pairs, detail=False, only=want)
    return {'stats': {sid: (tot[sid].get('total'), tot[sid].get('cap')) for sid in want if sid in tot},
            'own': _own(cat, items, nodes, values), 'attacks': attacks(hero), 'flasks': {at: _gulp(cat, it) for at, it in ((flaskplaces.place_of(it), it) for it in items) if at}}


def _gulp(cat, item):
    """Сколько флакон восстанавливает за глоток: число, что написала сама игра, а нет его — посчитанное."""
    n = flasks.numbers(cat, item) or {}
    return (n.get('shown') or {}).get(n.get('kind')) or n.get('recover') or 0


def measured(cat, have):
    """Паспорт оберега, каким его меряет сравнение: «восстанавливает здоровье в размере 59% от объёма восстановления флакона маны» — 377 здоровья при
    надетом флаконе на 640, рядом со «Здоровьем при использовании» обычного оберега. Без этого два «Дара Аракаали (Arakaali's Gift)» были
    одинаковы: 01.01.2027 окно назвало новый, 59% и 20%, хуже надетого, 50% и 15%."""
    def passport(item):
        p = itemstats.passport(cat, item)
        if p is None or not have or not flaskplaces.is_charm(item):
            return p
        said, stats, parts = flasks.item_stats(cat, item)[0], dict(p.get('stats') or {}), dict(p.get('parts') or {})
        for gid, (at, sid) in FLASK.items():
            n = math.floor((said.get(gid) or 0) * (have['flasks'].get(at) or 0) / 100.0)
            if n:       # и число, и его слагаемое: сравнение складывает числа из слагаемых (itemstats.bare)
                stats[sid], parts[sid] = (stats.get(sid) or 0) + n, [*(parts.get(sid) or ()), {'v': n, 'src': 'unique', 'text': None}]
        return dict(p, stats=stats, parts=parts)
    return passport


def _line(item):
    """Строка действия базы на предмете («Дарует иммунитет к поджогу»): в его первом блоке, без слова с двоеточием («Качество: …»)."""
    return next((p['text'] for p in item.get('plain') or () if p.get('sec') == 0 and len(itemstats.cut_line(p['text'])) < 2), None)


def of(cat, item, have, lang=i18n.SOURCE):
    """Действие оберега item у героя have (facts) — Use; не оберег, базы нет в данных или судить не о чём — None."""
    n = flasks.numbers(cat, item) if have and flaskplaces.is_charm(item) else None
    if n is None:
        return None
    gives, out, text = n.get('gives') or {}, [], _line(item)
    num = lambda x: '%s%%' % herostats._num(x)                                                                         # noqa: E731
    for gid in gives.get('stats') or ():
        sid = RESIST.get(gid)
        total, cap = have['stats'].get(sid) or (None, None)
        full = None not in (total, cap) and total >= cap
        name = i18n.low(str((herostats._names(cat, lang).get(sid) or (sid, sid))[0]), lang) if sid else None
        out.append((gid, text, not full, tr('{0} уже {1} из {2}').format(name, num(total), num(cap)) if full else None))
    for gid in gives.get('flags') or ():
        twice = bool(have['own'].intersection(IMMUNE.get(gid) or ()))
        out.append((gid, text, not twice, tr('такой иммунитет у вас уже есть') if twice else None))
    # оборона, здоровье и мана при использовании: строка — свойства предмета, число — в строках сравнения
    out += [(name, None, True, None) for name in ('guard', 'life', 'mana') if n.get(name)]
    said = {key: t for m in item.get('mods') or () for key, t in _keys(cat, item, m)}
    for key in n.get('unknown') or ():
        need = NEEDS.get(key)
        if need is None:
            known = key in FLASK and bool(have['flasks'].get(FLASK[key][0]))
            out.append((key, said.get(key), True if known or key.startswith(SURE) else None, None))
            continue
        has = have['attacks'] if need == 'attacks' else _has(have, need)
        out.append((key, said.get(key), has, LACK[need] if has is False else None))
    return Use(out, itemcopy.lines_on(cat, item, lang))


def _has(have, sid):
    """Есть ли у героя стат sid; программа его не знает — None."""
    total = (have['stats'].get(sid) or (None,))[0]
    return None if total is None else total > 0


def _keys(cat, item, mod):
    """Строки свойства mod их ключами каталога: [(ключ, строка предмета без пределов броска)]."""
    for shape, values, text in zip(mod.get('shapes') or (), mod.get('values') or (), mod.get('lines') or ()):
        got = itemstats.read_line(cat, item.get('lang'), shape, values)
        if got is not None:
            yield got[0], ' '.join(itemcopy.RE_RANGE.sub('', text).split())


def lines(st, new, old, twin):
    """Строки сравнения st двух оберегов: сначала действие — что новый даёт (▲) и что уйдёт с надетым (▼), потом их числа. У одной базы
    (twin) действие общее — только числа. У разных баз сколько длится и сколько раз сработает — о разном: эти строки тихие, а рядом с
    оберегом без пользы их нет вовсе. Сопротивление героя строкой не идёт: оберег держит его секунды."""
    rows = [ln for ln in st['lines'] if ln.get('id') in flaskplaces.READY_IDS]
    if not twin:
        bare = any(u is not None and u.idle for u in (new, old))
        rows = [ln if ln['id'] in GAIN else dict(ln, minor=True) for ln in rows if ln['id'] in GAIN or not bare]
    mine, theirs = ({} if twin or u is None else {k: u.on(t) for k, t, acts, _w in u.parts if acts and t and k not in FLASK} for u in (new, old))
    said = [{'id': k, 'short': t, 'name': t, 'flag': True, 'now': now, 'new': 1 - now, 'delta': 1 - 2 * now, 'd': 0.0, 'group': 'sum', 'cls': None}
            for now, side, other in ((0, mine, theirs), (1, theirs, mine)) for k, t in side.items() if k not in other]
    st['lines'] = said + rows
    return st


def offs(rows, new, old, twin):
    """Строки «не в счёт» и «уйдёт» оберегов: к той, что у героя не работает, — почему; действие базы, что не работает, — своей строкой; та, что
    работает, уже в строках сравнения (lines), сопротивление названо действием, а заряды — «Запасом использований»; сколько длился и сколько
    раз сработал бы оберег без пользы, не названо вовсе."""
    bare = not twin and any(u is not None and u.idle for u in (new, old))
    told = {*RESIST.values(), 'flask_charges', *(set(flaskplaces.READY_IDS) - set(GAIN) if bare else ())}
    out = [o for o in rows if not (o.get('kind') == 'stat' and o.get('id') in told)]
    for use, kind, word in ((new, 'text', tr('не в счёт: %s')), (old, 'gone', tr('уйдёт: %s'))):
        # доля флакона уже в числах здоровья и маны (measured) — и у оберегов одной базы
        for _key, text, acts, why in [x for x in use.parts if not twin or x[0] in FLASK] if use is not None else ():
            said = ' '.join((text or '').split())
            at = next((o for o in out if o.get('kind') == kind and o.get('line') == said), None)
            if acts and at is not None:
                out.remove(at)
            if acts is not False or not text:
                continue
            if at is None:
                at = {'kind': kind, 'line': said, 'text': word % use.on(said)}
                out.append(at)
            at['text'] = i18n.join(' · ', [at['text'], why])
    return out


class Held:
    """Надетые обереги, когда с новой вещью item на месте key ячеек у героя станет меньше: нужен ли каждый из них ЭТОМУ герою — с новой вещью, а не с
    нынешней: пояс мог забрать огонь, и «+25% к сопротивлению огню» снова работает (слово автора 01.01.2027 о потере ячейки: «Да, взвешивать»).
    Нужен всякий, кого of не зовёт бесполезным, — и тот, чьё свойство программа не знает. worn — память надетого, away — места, чьи вещи уходят
    вместе с прежней; иммунитеты узлов — immune героя (standing)."""

    def __init__(self, cat, hero, worn, key, item, away=()):
        self.cat, self.hero, self.known, self.names, self.have = cat, hero, {}, {}, None
        self.charms = [(n, e['item']) for n, e in flaskplaces.worn_cells(worn).items()]
        self.worn = dict({k: e for k, e in (worn or {}).items() if k not in away}, **{key: {'item': item}})

    def idle(self, tot):
        """Ячейки оберегов, которые герою с итогами tot (heromodel.totals) ничего не дают. Ответ зависит только от того, что на пределе и чего у
        героя нет, — раз на такой набор: счёт пути крафта спрашивает о тысячах вещей."""
        if self.have is None:
            self.have = facts(self.cat, self.hero, self.worn)
            self.have['own'] = self.have['own'] | set(self.hero.get('immune') or ())
        have = dict(self.have, stats={sid: (tot[sid].get('total'), tot[sid].get('cap')) for sid in ASKED if sid in tot})
        full = lambda total, cap: None not in (total, cap) and total >= cap         # noqa: E731
        k = tuple(full(*have['stats'].get(s, (None, None))) if s in toughness.RES else _has(have, s) for s in ASKED)
        if k not in self.known:
            uses = [(n, of(self.cat, it, have)) for n, it in self.charms]
            self.known[k] = tuple(n for n, use in uses if use is not None and use.idle)
        return self.known[k]

    def spare(self, left, tot):
        """Обереги без пользы, которые придётся снять, чтобы в left ячейках остались все нужные: [(ячейка, название)] по порядку ячеек; снимать нечего —
        []. Из лишних — те, что дальше: последние ячейки игра освобождает сама (server._cells_after). None — нужному оберегу места не хватит."""
        over = len(self.charms) - left
        if over <= 0:
            return []
        idle = self.idle(tot)
        if len(idle) < over:
            return None
        if not self.names:
            self.names = {n: gamedata.item_title(self.cat, it) for n, it in self.charms}
        return [(n, self.names[n]) for n in idle[-over:]]
