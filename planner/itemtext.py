# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Предмет текстом клиента игры — каким его кладёт в буфер Ctrl+Alt+C клиент любого из языков. Для проверок: слова и фразы
берутся из слоя языка каталога, числа — из записей баз и свойств. Поэтому на всех языках это один и тот же предмет, и новые
данные игры его не старят. Чего в каталоге нет, о том говорит LookupError. Тот же предмет простой копией (Ctrl+C) — short."""
import math

import basepick
import gamedata
import itemcopy
import itemstats
import weapondmg

ATTRS = 'local_attribute_requirements_+%'
RAISE = {'armour': 'local_physical_damage_reduction_rating_+%', 'evasion': 'local_evasion_rating_+%',
         'energy_shield': 'local_energy_shield_+%', 'ward': 'local_ward_+%'}
SEP = '\n--------\n'
MARKED = ('implicit', 'enchant', 'rune')       # вид свойства, который простая копия помечает в самой строке


def short(text):
    """Подробная копия (Ctrl+Alt+C) text — простой копией того же предмета (Ctrl+C): без заголовков свойств и пределов броска,
    вид, кроме обычного, — пометкой в конце строки, одинаковые строки разных аффиксов — одной, с суммой."""
    spec, out = itemcopy.copy_lang(text.split('\n')[0].strip()), []
    for sec in text.rstrip('\n').split(SEP):
        rows, mod = [], None
        for ln in sec.split('\n'):
            head = itemcopy.RE_HEAD.match(ln.strip())
            if head:
                mod = itemcopy._mod_head(head.group(1), spec)
                continue
            if mod is not None:
                said = itemcopy.stat_line(ln)
                mark = said['mark'] or (mod['kind'] if mod['kind'] in MARKED else mod.get('how'))
                bare = itemcopy.bare_line(said['text'])
                if mod.get('up') and not said['fixed']:       # усиленное свойство: простая копия пишет число уже усиленным
                    bare = itemcopy.RE_NUM.sub(lambda m: _grown(m.group(0), mod['up']), bare)
                ln = bare + (' (%s)' % mark if mark else '')
                ln = _added(rows, ln) if mod['kind'] not in MARKED else ln
            if ln is not None:
                rows.append(ln)
        out.append('\n'.join(rows))
    return SEP.join(out) + '\n'


def _grown(num, up):
    """Число строки num, усиленное на up процентов: дробь отброшена у последней его цифры."""
    part = num.replace(',', '.').partition('.')[2]
    k = 10 ** len(part)
    return '%s%g' % ('+' if num[0] == '+' else '', math.trunc(float(num.replace(',', '.')) * k * (1 + up / 100.0) + 1e-6) / k)


def _added(rows, line):
    """Строка line, чьё свойство уже есть среди rows, — числом к нему (None: своей строки у неё нет); иначе — она сама."""
    new = itemcopy.stat_line(line)
    for i, had in enumerate(rows):
        old = itemcopy.stat_line(had)
        if new['values'] and (old['shape'], old['mark']) == (new['shape'], new['mark']):
            sums = iter(['%g' % (a + b) for a, b in zip(old['values'], new['values'])])
            rows[i] = itemcopy.RE_NUM.sub(lambda _m: next(sums), old['text']) + (' (%s)' % old['mark'] if old['mark'] else '')
            return None
    return line


class Client:
    """Копия предмета, какой её пишет клиент языка lang, — по записи базы: слова и фразы — слой языка каталога."""

    def __init__(self, cat, lang):
        self.cat, self.lang, self.pack = cat, lang, cat['lang'][lang]
        self.say, self.words = self.pack['copy'], self.pack['words']
        self.classes = {cid: w for w, cid in self.pack['classes'].items()}
        self.rarities = {k: w for w, k in self.say['rarities'].items()}
        self.props = {k: w for w, k in self.pack['props'].items()}

    def line(self, key, *vals):
        """Фразы свойства строками игры: [строка, …]."""
        show = lambda _n, lo, hi: '%g(%g-%g)' % (min(lo, hi, key=abs), lo, hi) if lo != hi else '%g' % lo    # noqa: E731
        return itemstats.write_line(self.cat, key, list(vals), self.lang, own=True, say=show)[0].split('\n')

    def lines(self, rec, vals):
        """Все строки записи каталога (lines, stats) с числами vals её свойств."""
        at = dict(zip(rec['stats'], vals))
        return [x for key in rec['lines'] for x in self.line(key, *(at.get(s) for s in key.split()))]

    def needs(self, base, level, less):
        need = base.get('req') or {}
        out = ['%s %d' % (self.words['level'][0], level)] if level > 1 else []
        for a in ('str', 'dex', 'int'):
            n = (need.get(a) or 0) * (100 - less) // 100
            out += ['%d %s' % (n, self.words[a][0])] if n >= basepick.LEAST_ATTR else []
        return ['%s: %s' % (self.words['requires'], ', '.join(out))] if out else []

    def numbers(self, base, more):
        """Свои числа предмета: защита, дух, урон; у флакона и оберега — строки подсказки."""
        have, say = base.get('props') or {}, self.say.get('flask') or {}
        out = ['%s: %s' % (self.props[p], itemstats.prop_text(self.cat, p, v * (100 + more) // 100 if p in RAISE else v))
               for p, v in have.items() if v and p in self.props]
        if weapondmg.white_of(base):
            out += weapondmg.lines(self.pack['props'], weapondmg.count(weapondmg.white_of(base), dict(weapondmg.nothing(), pct=more)))
        for field, nums in (('life', ('flask_life', 'flask_secs')), ('mana', ('flask_mana', 'flask_secs')), ('lasts', ('charm_secs',)),
                            ('consumes', ('flask_uses', 'flask_charges')), ('has', ('flask_charges',))):
            if say.get(field) and all(have.get(x) for x in nums):
                out.append(say[field][-1].format(*('%g' % have[x] for x in nums)))
        return out

    def skills(self, base):
        gems = gamedata.fact_index(self.cat)['gems']
        names = [en for t in base.get('grants') or () for en, g in gems.items() if t in g['keys']][:1]
        return ['%s: %s 11' % (self.name('Grants Skill'), (self.pack.get('gems') or {}).get(en) or en) for en in names]

    def own(self, base):
        out = []
        for mid in base.get('implicits') or ():
            rec = self.cat['implicits'].get(mid) or {}
            vals = dict(zip(rec.get('stats') or (), rec.get('vals') or ()))
            for key in rec.get('lines') or ():
                spans = [vals.get(s) or (0, 0) for s in key.split()]
                if any(tuple(x) != (0, 0) for x in spans):          # свойство, чьё число — ноль, клиент не пишет
                    out += ['{ %s }' % self.say['implicit']] + self.line(key, *spans)
        return out

    def copy(self, base, rarity='normal', name=None, level=0, less=0, more=0, mods=()):
        """less — «снижение требований к характеристикам», more — «увеличение» защиты и урона, mods — [(ключ, число)] суффиксов."""
        mods = list(mods) + ([(ATTRS, less)] if less else [])       # уменьшение — своим размером (gamedata.way)
        if more:
            mods += [(RAISE[p], more) for p in base.get('props') or () if p in RAISE] + (
                [('local_physical_damage_+%', more)] if weapondmg.white_of(base) else [])
        lines = [x for key, v in mods for x in ['{ %s }' % self.say['suffix'].replace('{0}', 'Zz')] + self.line(key, v)]
        return self.text(base, rarity, name, [self.skills(base), self.own(base), lines], level=level, less=less, more=more)

    def text(self, base, rarity, name, parts, level=0, less=0, more=0, sockets=0, ilvl=75):
        """Копия целиком: шапка, числа, требования, гнёзда, уровень предмета и свои части parts — [[строка, …], …]."""
        local, need = basepick.own_name(self.cat, self.lang, base), (base.get('req') or {}).get('level') or 1
        head = [name or 'Zzyzx', local] if rarity in ('rare', 'unique') else [name or local]
        rows = [self.head(base['class'], rarity) + head, self.numbers(base, more), self.needs(base, max(need, level), less),
                ['%s: %s' % (self.words['sockets'], ' '.join('S' * sockets))] if sockets else [],
                ['%s: %d' % (self.say['ilvl'], max(base.get('level') or 1, ilvl))]]
        return SEP.join('\n'.join(r) for r in rows + list(parts) if r) + '\n'

    # --- предмет с настоящими свойствами игры ---------------------------------------------------------------------

    def head(self, cls, rarity):
        return ['%s: %s' % (self.say['class'], self.classes[cls]), '%s: %s' % (self.say['rarity'], self.rarities[rarity])]

    def name(self, en):
        """Название из таблиц игры на языке клиента."""
        return gamedata.client_name(self.cat, self.lang, en)

    def affix(self, base, kind, how=None, level=75):
        """Свойство вида kind (type семейства игры) на базе — заголовок и строки: лучшая ступень предмета уровня level. how —
        чем дано: crafted (сущность), desecrated (очернение), fractured (расколото)."""
        for fid, fam in self.cat['mods'].items():
            tiers = [t for t in gamedata.tiers(fam, base['tags']) if t['level'] <= level] if fam['type'] == kind else ()
            if tiers:
                named = (((self.cat.get('coins') or {}).get('names') or {}).get(fid) or {}).get(self.lang)
                head = self.say[fam['gen']].replace('{0}', '- ' + named if named else tiers[-1]['name'])
                head = self.say[how].replace('{0}', head) if how else head
                return ['{ %s %s }' % (head, self.say['tier'].replace('{0}', '%d' % tiers[-1]['tier']))] + self.lines(fam, tiers[-1]['vals'])
        raise LookupError('в каталоге нет свойства %s для базы %s' % (kind, base['name']))

    def item(self, en, rarity, *kinds, sockets=0, above=(), below=(), ilvl=75):
        """Предмет на базе en. kinds — его свойства по очереди: вид (type семейства игры), пара (вид, чем дано) или
        prefix | suffix — очернённое, ещё не раскрытое. above — строки над собственным свойством базы: вставки, зачарование;
        below — под свойствами: осквернён. Волшебный зовётся по базе, своего имени у него нет. ilvl — уровень предмета."""
        base, lines = basepick.named(self.cat, en), []
        for k in kinds:
            lines += self.veiled(k) if k in ('prefix', 'suffix') else self.affix(base, *([k] if isinstance(k, str) else k), level=ilvl)
        name = '%s %s' % (self.rarities[rarity], basepick.own_name(self.cat, self.lang, base)) if rarity == 'magic' else None
        return self.text(base, rarity, name, [list(above), self.skills(base), self.own(base), lines, list(below)], sockets=sockets, ilvl=ilvl)

    def rune(self, en, on):
        """Строки вставки en на предмете вида on (Armour, Martial Weapon …)."""
        rec = next((a['on'][on] for a in self.cat['augments'].values() if a['name'] == en and on in a['on']), None)
        if rec is None:
            raise LookupError('в каталоге нет вставки %s для %s' % (en, on))
        return [x + ' (rune)' for x in self.lines(rec, rec['vals'])]

    def veiled(self, gen):
        """Очернённое свойство, которое ещё не раскрыто: gen — prefix | suffix."""
        return ['{ %s }' % self.say['desecrated'].replace('{0}', self.say[gen].replace('{0}', 'Zz')),
                self.say['veiled' + gen.capitalize()]]

    def anoint(self, node):
        """Зачарование амулета: узел дерева node (номер в таблице зачарований каталога)."""
        said = self.pack['anoint']
        return [said['line'].replace('{0}', said['nodes'][node]) + ' (enchant)']

    def unique(self, en, *props):
        """Уникальный предмет en с его именем в клиенте; props — его свойства: (ключ строки, число или (от, до))."""
        base = basepick.named(self.cat, self.cat['uniques'][en]['bases'][0])
        name = next((x for x, ens in (self.pack.get('uniques') or {}).items() if en in ([ens] if isinstance(ens, str) else ens)), en)
        return self.text(base, 'unique', name, [self.own(base), [x for key, v in props for x in ['{ %s }' % self.say['uniqueMod']]
                                                                 + self.line(key, v)]])

    def stone(self, tier, *kinds, rarity='rare', name='{0}', odd=()):
        """Путевой камень тира tier со свойствами kinds (waystones.mods каталога): редкий, а rarity magic — волшебный, у которого слова
        свойств стоят вокруг названия камня (name: «Qq {0} zz»). odd — строки игры, которых среди свойств камней нет: [(ключ, число)]."""
        way = self.cat['waystones']
        rec, lines = way['tiers'][str(tier)], []
        for m in (way['mods'][k] for k in kinds):
            lines += ['{ %s }' % self.say[m['gen']].replace('{0}', 'Zz')] + self.lines(m, m['bands'][rec['band']])
        for key, v in odd:
            lines += ['{ %s }' % self.say['suffix'].replace('{0}', 'Zz')] + self.line(key, v)
        head = ['Zzyzx'] * (rarity == 'rare') + [name.replace('{0}', self.name(rec['name']))]
        return SEP.join('\n'.join(r) for r in (self.head('Map', rarity) + head, ['%s: %d' % (self.say['ilvl'], rec['area'])], lines) if r) + '\n'

    def thing(self, cls, en):
        """Ресурс en класса cls: сфера, сущность, руна, неогранённый камень. У вставки — и строки «на чём: что даст» (те, чьи числа
        каталог называет по свойствам: vals)."""
        on = next((a.get('on') or {} for a in self.cat['augments'].values() if a['name'] == en), {}) if cls == 'SoulCore' else {}
        does = ['%s: %s' % (self.name(at), x) for at, rec in on.items() if rec.get('vals') for x in self.lines(rec, rec['vals'])]
        return SEP.join('\n'.join(r) for r in (self.head(cls, 'currency') + [self.name(en)],
                                               ['%s: 3/20' % self.name('Stack Size')], does) if r) + '\n'
