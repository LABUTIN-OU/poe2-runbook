# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Куда вложить ресурс: ответ на копию сферы, сущности, руны или неогранённого камня («крафт от обратного»).

Игрок держит ресурс и спрашивает, на что его потратить — или не тратить совсем. Места — только то, что у героя есть:
ресурсу предметов — надетое, ресурсу умений — умения плана. Один ресурс идёт либо в предметы, либо в умения, поэтому
сравнивать предмет с умением не приходится.

Мера прибавки — зона. Монстры следующего уровня зоны крепче и бьют сильнее (таблица уровней игры, damage.json.gz: life и
damage); прибавка меньше этого пропадёт к следующей же зоне:

    зон = ln(урон станет / сейчас) / ln(рост здоровья монстров) + ln(защита станет / сейчас) / ln(рост их урона)

Урон — счёт herodamage по тому же входу, что у времени боя, и атаки оружием (weapondmg), которых время боя не считает.
Защита — во сколько раз слабее бьют боссы плана впереди (bossdanger) и обычные монстры зоны, поровну; уклонение — во
сколько раз реже попадают. Статы плана, которых ни урон, ни защита не знают (дух, скорость, мана), меряются долей лучшего
аффикса: BEST зон за целый.

Верный шаг (сущность, руна) стоит ресурса от одной зоны, шаг на удачу (Сфера царей) — когда прибавка в зону и больше
выпадает с шансом от LUCK. Порог — для кампании: на картах валюту можно нагриндить, там ресурс стоит любой видимой прибавки
(от 1%). У неогранённых камней порога нет: камень старше падает через несколько уровней зоны, и держать младший незачем. Чего программа не считает (Божественная сфера, предзнаменования), о том она так и говорит.
"""
import math
import random
import re

import attrneed
import basepick
import bossdanger
import craftcore
import craftdesk
import craftplan
import gamedata
import hands
import herodamage
import heroinput
import heromodel
import herostats
import i18n
import itemcopy
import itemstats
import limits as steplimits
import sockets
import weapondmg
from i18n import tr

LUCK = 0.20             # шаг на удачу: с такого шанса заметной прибавки ресурс стоит тратить (решено с автором 22.12.2026)
ONE = 1.0               # заметная прибавка, зон
SOME = 0.005            # меньше этого — прибавки нет вовсе, зон
RIVAL = 1.5             # правило игрока: другое решение берут, когда оно в полтора раза сильнее
BEST = 2.0              # сколько зон стоит целый лучший аффикс стата, которого не знают ни урон, ни защита
AHEAD = (-1, 6)         # боссы плана впереди: уровень боя от уровня зоны − 1 до + 6
TOP = 5                 # защита от босса — по стольким его сильнейшим ударам
# удар обычного монстра: половина урона физическая, остальное поровну стихиями (допущение: состава их урона в данных нет)
COMMON = (('physical', 1 / 2.0), ('fire', 1 / 6.0), ('cold', 1 / 6.0), ('lightning', 1 / 6.0))
TYPE = {'phys': 'physical', 'elem': 'fire'}     # виды урона weapondmg словами herodamage («урон стихий» одной строкой)

RESOURCES = frozenset(('StackableCurrency', 'SoulCore', 'Omen', 'UncutSkillGemStackable', 'UncutSupportGemStackable',
                       'UncutReservationGemStackable'))
UNCUT = {'UncutSkillGemStackable': 'skill', 'UncutSupportGemStackable': 'support', 'UncutReservationGemStackable': 'spirit'}
# качество: чему его прибавляет (классы предметов — по меткам баз). Источник: описания poe2db (Improves the quality of …)
QUALITY = {"Blacksmith's Whetstone": 'weapon', "Armourer's Scrap": 'armour', "Arcanist's Etcher": 'caster'}
MAX_QUALITY = 20
RE_FLAT = re.compile(r'^attack_(minimum|maximum)_added_(physical|fire|cold|lightning|chaos)_damage$')
RE_BUFF_FLAT = re.compile(r'^skill_buff_grants_(?:\w+?_)??(melee_)?attack_(minimum|maximum)_added_'
                          r'(physical|fire|cold|lightning|chaos)_damage$')
RE_BUFF_MAX = re.compile(r'^skill_buff_grants_maximum_\w+_\+$')
BOTH_HANDS = 'display_skill_hits_with_both_weapons_when_dual_wielding'
NO_HIT = frozenset(('base_deal_no_damage', 'display_statset_no_hit_damage'))
CRIT, CRIT_BONUS = 'local_critical_strike_chance_+%', 'local_critical_strike_multiplier_+'
LOCAL_CRIT = {CRIT: 'crit', CRIT_BONUS: 'bonus'}
ATTACK_BONUS = 'attack_critical_strike_multiplier_+'        # прибавка урона крита атак словом herodamage
ACCURACY, ACCURACY_PCT, OWN_ACCURACY = 'accuracy_rating', 'accuracy_rating_+%', 'local_accuracy_rating'
# строки своих умений героя, которых нет в таблице herodamage (она — время боя), а смысл прямой: «На #% больше урона от чар»
# жезла, посоха и фокуса; «#% от урона в виде дополнительного урона от …»; увеличения урона атак — по классу оружия в руках
MORE_SPELL, GAIN = '_mod_all_spell_damage_+%_final', 'non_skill_base_all_damage_%_to_gain_as_'
MELEE, ELEMENTAL_ATTACK = 'melee_damage_+%', 'elemental_damage_with_attack_skills_+%'
ARMED = {'dagger_damage_+%': {'Dagger'}, 'claw_damage_+%': {'Claw'}, 'bow_damage_+%': {'Bow'},
         'damage_+%_with_bow_skills': {'Bow'}, 'crossbow_damage_+%': {'Crossbow'}, 'spear_damage_+%': {'Spear'},
         'quarterstaff_damage_+%': {'Warstaff'}, 'flail_damage_+%': {'Flail'},
         'mace_damage_+%': {'One Hand Mace', 'Two Hand Mace'}, 'sword_damage_+%': {'One Hand Sword', 'Two Hand Sword'},
         'axe_damage_+%': {'One Hand Axe', 'Two Hand Axe'}}
# «Союзники в вашем присутствии …» скипетра — приспешникам героя: они держатся рядом. Прибавку их атакам числом счёт не знает:
# какую её долю берёт умение приспешника, в данных нет
ALLIES = {'allies_in_presence_damage_+%': 'minion_damage_+%',
          'allies_in_presence_attack_speed_+%': 'minion_attack_speed_+%',
          'allies_in_presence_cast_speed_+%': 'minion_cast_speed_+%',
          'allies_in_presence_critical_strike_chance_+%': 'minion_critical_strike_chance_+%',
          'allies_in_presence_critical_strike_multiplier_+': 'minion_critical_strike_multiplier_+'}
BASE_ACCURACY = 6       # меткости даёт уровень героя и единица ловкости (poe2wiki, Dexterity; mobalytics, Accuracy)
DEFENCE = ('life', 'es', 'ward', 'armour', 'evasion', 'res_fire', 'res_cold', 'res_lightning', 'res_chaos')


# --- что за ресурс ---------------------------------------------------------------------------------------------------

def _back(cat, lang):
    """{название на языке клиента: [английские]} — обратный ход таблицы названий игры; раз на каталог и язык. Название, которое
    игра на этом языке оставила английским, в таблице не стоит (в тайском клиенте — «Exalted Orb») — оно значит само себя:
    английские названия — ресурсы, чьё действие программа знает, и всё, что игра называет на другом языке (русском)."""
    memo = cat.setdefault('_names_back', {})
    if lang not in memo:
        names = lambda x: (gamedata.names_pack(cat, x) or {}).get('names') or {}        # noqa: E731
        mine, out = names(lang), {}
        for en, local in mine.items():
            out.setdefault(basepick.spaced(local), []).append(en)
        for en in {**_known(cat), **names(i18n.SOURCE)}:
            if en not in mine:
                out.setdefault(en, []).append(en)
        memo[lang] = out
    return memo[lang]


def _titles(cat, lang):
    """Как плитки «Игры» пишут название из плана на языке lang (i18n.Names); раз на каталог и язык."""
    memo = cat.setdefault('_plan_titles', {})
    if lang not in memo:
        memo[lang] = i18n.Names(lang, cat, None, gamedata.names_pack(cat, lang))
    return memo[lang]


def with_monster(gem):
    """Камень, в котором сидит монстр. Каталог даёт ему только шаблон игры («Spectre: {0}», «Companion: {0}», «Soul Crystal:
    {0}») и уровень 0: кто внутри и с какого уровня такой камень огранивают, знает план."""
    return '{0}' in (gem.get('name') or '')


def _known(cat):
    """{английское название: (вид, что ещё)} — ресурсы, чьё действие программа знает: из правил крафта и данных гнёзд
    каталога, а не списком здесь."""
    got = cat.get('_invest_kinds')
    if got is not None:
        return got
    craft = cat.get('craft') or {}
    rule = craft.get('rules') or {}
    out = {}
    for page in (craft.get('pages') or {}).values():
        for r in page.get('essence') or ():
            out.setdefault(r['essence'], ('essence', bool(r.get('removes'))))
    for a in (cat.get('augments') or {}).values():
        if a.get('name'):
            out.setdefault(a['name'], ('rune', a.get('type')))
    for bone in (rule.get('bones') or {}).values():
        for grade in ('gnawed', 'preserved', 'ancient'):
            if bone.get(grade):
                out[bone[grade]] = ('bone', grade)
    for act, grades in (rule.get('grades') or {}).items():
        for name, low in grades:
            out[name] = (act, low)
    items = rule.get('items') or {}
    for act in ('alchemy', 'annul', 'socket'):
        if items.get(act):
            out[items[act]] = (act, 0)
    for n, name in (((cat.get('rules') or {}).get('gemSockets') or {}).get('orbs') or {}).items():
        out[name] = ('links', int(n))
    for name, what in QUALITY.items():
        out[name] = ('quality', what)
    cat['_invest_kinds'] = out
    return out


def _told(cat, item, ens):
    """Какие из вставок ens, что клиент зовёт одним словом, описывает копия: те, чьих строк действия в ней больше, а не хватает
    меньше (по-корейски «분해의 수호하는 룬» — и руна атак, и руна приспешников). Ни одной строки нет — все: копия не говорит."""
    form = lambda x: itemstats.norm(itemstats.search_form(x))        # noqa: E731
    said = [form(ln) for p in item.get('plain') or () if isinstance(p, dict) for ln in str(p.get('text') or '').split('\n')]
    shapes = ((cat.get('lang') or {}).get(item.get('lang')) or {}).get('stats') or {}
    seen = dict.fromkeys(ens, (0, 0))
    for a in (cat.get('augments') or {}).values():
        if a.get('name') in seen:
            keys = {key for on in (a.get('on') or {}).values() for key in on.get('lines') or ()}
            here = sum(any(basepick.whole(row, form(ln)) for sh in shapes.get(key) or () for ln in sh.split('\n') for row in said) for key in keys)
            seen[a['name']] = (here, here - len(keys)) if here else (0, 0)
    return [en for en in ens if seen[en] == max(seen.values())]


def read(cat, item):
    """Ресурс из разобранной копии (itemcopy.parse и identify): {en, name, kind, arg, level, cls, at}; None — копия не
    ресурс (вещь, монета Просперо, путевой камень). kind 'other' — ресурс, действия которого программа не знает; arg —
    уточнение вида: наименьший уровень свойства сферы, сколько гнёзд у сферы златокузнеца, чему качество. both — названия
    нескольких ресурсов, что клиент зовёт одним словом, когда копия не говорит, который из них это (en тогда None)."""
    if not cat or not item or item.get('cls_id') not in RESOURCES:
        return None
    name = basepick.spaced(item.get('name') or item.get('base'))
    ens = [name] if item.get('lang') == 'en' else _back(cat, item.get('lang')).get(name) or []
    known = _known(cat)
    mine = [x for x in ens if x in known]
    if len(mine) > 1:
        mine = _told(cat, item, mine)
    # названо и то, чего программа не считает: из нескольких его английских имён — первое
    en = None if len(mine) > 1 else (mine or ens or [None])[0]
    kind, arg = known.get(en) or ('other', None)
    out = {'en': en, 'name': name, 'kind': kind, 'arg': arg, 'level': None, 'cls': item['cls_id'], 'at': item.get('at')}
    if len(mine) > 1:
        out['both'] = mine
    if item['cls_id'] in UNCUT:
        said = basepick.RE_STEP.findall(en or name)
        out.update(kind='uncut', arg=UNCUT[item['cls_id']], level=int(said[-1]) if said else None)
    return out


# --- герой: что станет, если -----------------------------------------------------------------------------------------

class Damage:
    """Урон героя в секунду с другими вещами и другими уровнями умений: свои чары и приспешники (herodamage) и атаки оружием
    (weapondmg).

    hin — вход счёта урона (heroinput.hero_input), worn — надетое ({место: {item}}), keys — места слотов ({слот: место}),
    zone — уровень зоны, dex — ловкость героя."""

    def __init__(self, cat, hin, worn, keys, zone, dex=0):
        self.cat, self.hin, self.worn, self.keys, self.dex = cat, hin, worn or {}, keys or {}, dex or 0
        self.data = herodamage.load_cat(cat)
        self.gems = cat.get('gems') or {}
        self.table = (cat.get('stats') or {}).get('stats') or {}
        self.levels = (self.data or {}).get('levels') or {}
        self.zone = min(max(1, int(zone or 1)), 99)
        self.evasion = self.levels['evasion'][self.zone - 1] if self.levels.get('evasion') else None
        self.types = self._types()
        self._src, self._old, self._hands = {}, {}, None
        self.damage0 = self.damage() if self.data and hin else 0.0

    def _types(self):
        """Виды урона оружия, что идут в счёт: названные планом (weapondmg.measured), а не назвал — все."""
        got = {t for st in self.table.values() for t in st.get(weapondmg.KEY) or ()}
        return frozenset(got or weapondmg.TYPES)

    def item_at(self, key, swap=None):
        return swap[key] if swap and key in swap else (self.worn.get(key) or {}).get('item')

    def _stats(self, key, item, old=False):
        """Строки предмета кодами игры (свойства самой вещи — нет); надетое — раз на место."""
        if old:
            if key not in self._old:
                self._old[key] = heroinput.item_stats(self.cat, item)[0]
            return self._old[key]
        return heroinput.item_stats(self.cat, item)[0]

    def gear(self, swap=None):
        """Строки надетого кодами игры, когда на местах swap — другие предметы."""
        out = dict(self.hin['gear'])
        rows = self.hin.get('rows')
        then = dict(rows or {})
        for key, new in (swap or {}).items():
            for item, sign in ((self.item_at(key), -1), (new, 1)):
                st = self._stats(key, item, sign < 0)
                for sid, v in st.items():
                    out[sid] = out.get(sid, 0) + sign * v
            then[key] = ((new or {}).get('cls_id'), st)
        if swap and rows is not None:
            # доли бонусов колчана, колец и амулета: новый предмет меняет их и другим (лук, пояс, самоцвет)
            hero = {'boosts': self.hin.get('boosts')}
            for box, sign in ((rows, -1), (then, 1)):
                for sid, v in heroinput.shared_more(self.cat, box, hero).items():
                    out[sid] = out.get(sid, 0) + sign * v
        return out

    def context(self, swap=None):
        """Обстановка счёта урона (herodamage.MODS: per), когда на местах swap — другие предметы: щит в руке — новый."""
        ctx, key = self.hin['context'], self.keys.get('offhand')
        if key is None or key not in (swap or ()):
            return ctx
        return dict(ctx, **heroinput.shield_context(self.cat, [swap[key]]))

    def hands(self, swap=None, arm=None):
        """Оружие в руках: [{hit — {вид: [мин, макс]}, aps, crit %}] — видами урона, что идут в счёт. arm — (слот, {hit — на какую
        долю больше урон его оружия, crit — и увеличение шанса крита, bonus — и прибавка урона крита, в процентах})."""
        if arm:
            return self._arms(swap, arm)
        if not {self.keys.get(slot) for slot in ('weapon', 'offhand')} & set(swap or ()):
            if self._hands is None:
                self._hands = self._arms()
            return self._hands
        return self._arms(swap)

    def _arms(self, swap=None, arm=None):
        out = []
        for slot in ('weapon', 'offhand'):
            key, more = self.keys.get(slot), arm[1] if arm and arm[0] == slot else {}
            item = self.item_at(key, swap) if key else None
            rec = (itemstats.passport(self.cat, item) or {}).get(weapondmg.KEY) if item else None
            if not rec or rec.get('dmg') is None or not rec.get('aps'):
                continue
            hit = {}
            for t, (lo, hi) in rec['dmg'].items():
                if t in self.types or t == 'elem' and self.types & set(weapondmg.ELEMENTS):
                    cur = hit.setdefault(TYPE.get(t, t), [0.0, 0.0])
                    cur[0] += lo * (1 + more.get('hit', 0))
                    cur[1] += hi * (1 + more.get('hit', 0))
            base = (herostats.item_base(self.cat, item) or {}).get('weapon') or {}
            own = own_stats(self.cat, item)
            out.append({'hit': hit, 'aps': rec['aps'], 'accuracy': own.get(OWN_ACCURACY, 0), 'cls': item.get('cls_id'),
                        'crit': (base.get('crit') or 0) * (1 + (own.get(CRIT, 0) + more.get('crit', 0)) / 100.0),
                        'bonus': own.get(CRIT_BONUS, 0) + more.get('bonus', 0)})
        return out

    def lands(self, mods, dex, hands):
        """Доля ударов оружием, что попадают по монстрам зоны: 1,25 × меткость / (меткость + 0,3 × уклонение), от 5 до 100%;
        меткость — уровень, ловкость и строки вещей и дерева. Дальность (издалека меткость ниже) не в счёте."""
        if not self.evasion or not hands:
            return 1.0
        own = BASE_ACCURACY * ((self.hin.get('heroLevel') or 1) + (dex or 0)) + mods.get(ACCURACY, 0)
        out = 0.0
        for h in hands:
            acc = max(1.0, (own + h['accuracy']) * (1 + mods.get(ACCURACY_PCT, 0) / 100.0))
            out += min(1.0, max(0.05, 1.25 * acc / (acc + 0.3 * self.evasion))) / len(hands)
        return out

    def flat(self, mods, skills, share=1.0):
        """Прибавки к урону атак числом: [(только ближний бой, {вид: [мин, макс]})] — от вещей и дерева и от постоянных
        умений-усилений (осколки «Зазубренной кромки»: share — какая доля их предела на герое)."""
        wanted = {TYPE.get(t, t) for t in self.types}
        out = {False: {}, True: {}}
        for sid, v in mods.items():
            m = RE_FLAT.match(sid)
            if m and m.group(2) in wanted:
                out[False].setdefault(m.group(2), [0.0, 0.0])[m.group(1) == 'maximum'] += v
        for s in skills:
            for st in self._sets(s['gem']):
                stats = dict(st.get('const') or {}, **((herodamage.level_row(st['lv'], s['level']) or {}).get('stats') or {}))
                stacks = next((v for sid, v in stats.items() if RE_BUFF_MAX.match(sid)), None)
                for sid, v in stats.items():
                    m = RE_BUFF_FLAT.match(sid)
                    if m and m.group(3) in wanted:
                        add = v * (max(1.0, stacks * share) if stacks else 1.0)
                        out[bool(m.group(1))].setdefault(m.group(3), [0.0, 0.0])[m.group(2) == 'maximum'] += add
        return out

    def _sets(self, gem):
        """Наборы статов умений камня по его ключу."""
        return self._sets_of(self.gems.get(gem) or {})

    def _sets_of(self, gem):
        return [st for gid in gem.get('skills') or () for st in ((self.data.get('skills') or {}).get(gid) or {}).get('sets') or ()]

    def skills(self, gear, levels=None, supports=None):
        """Умения героя с уровнями при строках надетого gear: «+N к уровню …» вещей — заново, levels — {камень: уровень
        камня вместо нынешнего}, supports — {камень: его камни поддержки вместо нынешних}."""
        out = []
        for s in self.hin['skills']:
            tags = (self.gems.get(s['gem']) or {}).get('tags')
            add = heroinput.level_bonus(gear, tags)[0] - heroinput.level_bonus(self.hin['gear'], tags)[0]
            if levels and s['gem'] in levels:
                add += levels[s['gem']] - ((s.get('levels') or {}).get('own') or s['level'])
            if supports and s['gem'] in supports:
                s = dict(s, supports=supports[s['gem']])
            out.append(dict(s, level=s['level'] + int(add), levelHigh=(s.get('levelHigh') or s['level']) + int(add)) if add else s)
        return out

    def attack(self, gid, s, hands, flat, mods):
        """Атака героя оружием — источником herodamage: урон рук с прибавками числом × множитель умения. Бьёт обоими
        оружиями (флаг игры) — урон рук складывается, иначе они бьют по очереди. None — это не атака оружием."""
        sk = (self.data.get('skills') or {}).get(gid) or {}
        types = set(sk.get('types') or ())
        if not hands or sk.get('support') or 'Attack' not in types or 'Triggered' in types:
            return None
        st = next((x for x in sk.get('sets') or () if not NO_HIT & set(x.get('flags') or ())), None)
        row = herodamage.level_row(st['lv'], s['level']) if st else None
        if row is None or any(herodamage._set_hit(st, row)):
            return None         # урон умения задан не оружием (щит, без оружия): его считает herodamage
        k = max(0.0, 1 + (row.get('mult') or 0) / 10000.0)
        both = len(hands) if BOTH_HANDS in (st.get('flags') or ()) else 1
        adds = [flat[False]] + ([flat[True]] if 'Melee' in types else [])
        hit = {}
        for h in hands:
            for part in [h['hit']] + adds:
                for t, (lo, hi) in part.items():
                    cur = hit.setdefault(t, [0.0, 0.0])
                    cur[0] += lo * k * both / len(hands)
                    cur[1] += hi * k * both / len(hands)
        per = herodamage.level_row(sk.get('per') or {}, s['level']) or {}
        aps = sum(h['aps'] for h in hands) / len(hands) * max(0.05, 1 + (per.get('aspm') or 0) / 100.0)
        stats = herodamage.skill_stats(st)
        stats[ATTACK_BONUS] = stats.get(ATTACK_BONUS, 0) + sum(h['bonus'] for h in hands) / len(hands)
        armed = {h['cls'] for h in hands}
        inc = sum(mods.get(sid) or 0 for sid, classes in ARMED.items() if armed <= classes)
        for sid, v in (('attack_damage_+%', inc + ((mods.get(MELEE) or 0) if 'Melee' in types else 0)),
                       ('elemental_damage_+%', mods.get(ELEMENTAL_ATTACK) or 0)):
            stats[sid] = stats.get(sid, 0) + v
        return {'skill': gid, 'name': sk.get('name'), 'gem': s['gem'], 'holder': 'hero', 'mode': 'cast', 'actor': 'hero',
                'level': s['level'], 'tags': herodamage.part_tags(sk, st), 'dot': {},
                'hit': herodamage._convert(hit, herodamage._conv_of(st)),
                'crit': sum(h['crit'] for h in hands) / len(hands), 'cap': herodamage.limit_cap(sk, st),
                'stats': stats, 'own': herodamage.support_mods(self.data, self.gems, s['supports']),
                'weapon': True, 'time': 1.0 / aps, 'cd': (per.get('cd') or 0) / 1000.0, 'uses': per.get('uses') or 0, 'count': 1}

    def sources(self, skills, hands, flat, mods):
        """Источники урона героя: свои чары и приспешники (herodamage.hero_sources) и атаки оружием."""
        key = tuple((s['gem'], s['level'], tuple(s['supports'])) for s in skills)
        if key not in self._src:
            self._src[key] = herodamage.hero_sources(self.data, self.gems, skills, 'low')[0]
        out = list(self._src[key])
        for s in skills:
            for gid in (self.gems.get(s['gem']) or {}).get('skills') or ():
                src = self.attack(gid, s, hands, flat, mods)
                if src:
                    out.append(src)
        return out

    def use(self, s, mods, more, gains, ctx=None):
        """Одно применение источника: (удар, урон в секунду, запись herodamage.scaled). more и gains — строки _beyond: у приспешников
        их нет, они о своих умениях героя. ctx — обстановка (context); None — нынешняя."""
        def scaled(src, lines):
            return herodamage.scaled(src, lines, self.hin['context'] if ctx is None else ctx, 'low', grow=False)
        x = scaled(s, mods)
        if herodamage.doubt_of(s):
            return 0.0, 0.0, x
        hit, dot = herodamage.use_damage(x, {}, 0.0)
        if s['holder'] == 'hero':
            if gains and s.get('hit'):          # урон в придачу — от базы, со своими увеличениями; сам он придачи не даёт
                rest = {sid: v for sid, v in mods.items() if (herodamage.MODS.get(sid) or ('',))[0] != 'gain'}
                lo, hi = (sum(r[n] for r in s['hit'].values()) for n in (0, 1))
                hit += sum(herodamage.use_damage(scaled(dict(s, hit={t: [lo * k, hi * k]}, dot={}), rest), {}, 0.0)[0]
                           for t, k in gains)
            if 'spell' in s['tags']:
                hit, dot = hit * more, dot * more
        return hit, dot, x

    def damage(self, swap=None, levels=None, share=1.0, gem=None, dex=None, supports=None, plus=None, arm=None):
        """Урон героя в секунду без сопротивлений цели (у каждого дела — своё время: herodamage.schedule); gem — урон
        одного этого камня, будто герой бьёт только им; dex — ловкость героя с предметами swap; plus — ещё строки надетого
        ({код игры: число}), arm — ещё у оружия руки (hands)."""
        gear = self.gear(swap)
        for sid, v in (plus or {}).items():
            gear[sid] = gear.get(sid, 0) + v
        mods = herodamage.merge(self.hin['tree'], gear)
        for sid, own in ALLIES.items():
            if mods.get(sid):
                mods[own] = mods.get(own, 0) + mods[sid]
        skills, hands = self.skills(gear, levels, supports), self.hands(swap, arm)
        lands = self.lands(mods, self.dex if dex is None else dex, hands)
        srcs = self.sources(skills, hands, self.flat(mods, skills, share), mods)
        if gem is not None:
            srcs = [s for s in srcs if s.get('gem') == gem]
        uses, dots, (more, gains), ctx = [], [], beyond(mods), self.context(swap)
        for s in srcs:
            hit, dot, x = self.use(s, mods, more, gains, ctx)
            uses.append((hit * (lands if s.get('weapon') else 1.0), x['time'], x['cd']))
            dots.append(dot * (s.get('count') or 1))
        if gem is not None:
            return max([u[0] * herodamage.alone(s, u[1], u[2]) + d for s, u, d in zip(srcs, uses, dots)] or [0.0])
        return sum(u[0] * r + d for u, r, d in zip(uses, herodamage.schedule(srcs, uses), dots))

    def worth(self, slot, stats):
        """Сколько урона герою прибавляет единица каждого стата на оружии слота: {стат: доля нынешнего урона}. Мера одна
        у числа «Урон оружия», у «+1 к уровню умений» и у крита: иначе уровень (5–6% урона) стоил бы целого лучшего аффикса
        (у кинжала — треть урона героя). Стата, которого счёт урона не знает, и меткости (дальность не в счёте) здесь нет."""
        item = self.item_at(self.keys.get(slot))
        now = ((itemstats.passport(self.cat, item) or {}).get('stats') or {}) if item else {}
        out = {}
        for sid in stats if self.damage0 > 0 else ():
            st = self.table.get(sid) or {}
            codes = list(st.get('ids') or ()) + list(st.get('local') or ())
            if st.get(weapondmg.KEY):
                if (now.get(sid) or 0) > 0:
                    out[sid] = self._share(arm=(slot, {'hit': 0.1})) / (0.1 * now[sid])
            elif len(codes) != 1 or codes[0] in (ACCURACY, ACCURACY_PCT, OWN_ACCURACY):
                continue
            elif codes[0] in LOCAL_CRIT:
                out[sid] = self._share(arm=(slot, {LOCAL_CRIT[codes[0]]: 10.0})) / 10.0
            elif codes[0] in heroinput.GEM_LEVEL or codes[0] == heroinput.ELEMENTAL_LEVEL:
                out[sid] = self._share({codes[0]: 1})
            elif codes[0] in herodamage.MODS:
                out[sid] = self._share({codes[0]: 10.0}) / 10.0
        return out

    def _share(self, plus=None, arm=None):
        return self.damage(plus=plus, arm=arm) / self.damage0 - 1.0


class Totals(dict):
    """Итоги героя с новым предметом: {стат: число}; caps — пределы с ним же: максимум сопротивлений предмет тоже меняет."""

    def __init__(self, tot, caps):
        super().__init__(tot)
        self.caps = caps


class Hero(Damage):
    """Герой глазами вопроса «что станет, если»: урон, защита и зоны при другом предмете на месте или другом уровне камня.

    desk — «Верстак» на нынешнее состояние (craftdesk.Desk: надетое, итоги героя, ядро), hin — вход счёта урона
    (heroinput.hero_input; None — урона не считаем), ahead — боссы плана впереди [(ключ, уровень боя, имя)], ci — взят ли
    «Иммунитет к хаосу»."""

    def __init__(self, desk, hin=None, ahead=(), ci=False):
        self.d, self.ci = desk, ci
        self.now, self.caps = desk.totals()
        self.now = Totals(self.now, self.caps)
        self.maps = (desk.ilvl or 0) >= craftplan.MAPS_FROM         # кампания пройдена: порога зоны нет
        # во сколько раз «увеличения» героя множат плоскую прибавку к его стату
        worn = desk.hero_totals(desk.pairs()) if desk.hero else {}
        self.mult = {sid: t['mult'] for sid, t in worn.items() if t.get('mult') is not None}
        self.bent = heromodel.bent(desk.cat, desk.hero, desk.pairs()) if desk.hero else False
        super().__init__(desk.cat, hin, desk.worn, desk.keys, desk.ilvl, self.now.get('dex'))
        table = self.levels
        self.grow = {k: table[col][self.zone] / table[col][self.zone - 1] if table.get(col) else None
                     for k, col in (('damage', 'life'), ('defence', 'damage'))}
        self.accuracy, self.blow = (table[col][self.zone - 1] if table.get(col) else None for col in ('accuracy', 'damage'))
        self.bosses = bossdanger.load(self.cat)
        self.ahead = [(key, level, name) for key, level, name in ahead or ()
                      if self.bosses is not None and self.zone + AHEAD[0] <= level <= self.zone + AHEAD[1]]
        self.strikes = self._strikes()
        self.danger0 = self.danger(self.now)
        # открытые нужды: стат с пределом, которому не хватает (Desk.needs — тот же счёт, но со средствами: дольше)
        skip = set(desk.moot()) | set(desk.late())
        self.need = {s: cap - (self.now.get(s) or 0) for s, cap in self.caps.items()
                     if s in desk.table and s not in skip and (self.now.get(s) or 0) < cap}
        # атрибут, которого не хватает тому, что уже в ходу на шаге (камням, предметам): {атрибут: сколько нужно}
        asked = {a: steplimits.value(desk.at.get('limitsNow'), a) for a in heromodel.ATTRS}
        self.asked = {a: n for a, n in asked.items() if n is not None and self.now.get(a) is not None and self.now[a] < n}
        self.need.update({a: n - self.now[a] for a, n in self.asked.items()})
        # чего просят камни, вставки и надетое: {атрибут, чей счёт есть: [(сколько, название — у надетого)]}
        self.held = {a: [(p['need'], p.get('what') if p.get('by') == 'worn' else None)
                         for p in ((desk.at.get('limitsNow') or {}).get(a) or {}).get('parts') or ()
                         if p.get('by') != 'item' and p.get('need')] for a in heromodel.ATTRS if self.now.get(a) is not None}
        # счёту атрибута верят, пока надетое не требует больше: оно на герое, значит, на деле атрибута больше
        self.trust = {a for a, asks in self.held.items() if not any(what is not None and n > self.now[a] for n, what in asks)}
        self.known = (set(herodamage.MODS) | set(heroinput.GEM_LEVEL) | set(weapondmg.CHANNELS)
                      | {heroinput.ELEMENTAL_LEVEL, CRIT, CRIT_BONUS, ACCURACY, ACCURACY_PCT, OWN_ACCURACY})
        for st in self.d.table.values():
            self.known |= set(st.get('ids') or ()) | set(st.get('local') or ())
        self.counted = self._counted()
        self.rolled = {}        # исходы случайных свойств (Invest.rolled): {предмет и свойство: (зон, прибавка)}
        self.idle = {}          # герой без предмета (Invest.off_hero): {место: (зон, прибавка)}

    # --- итоги ---

    def totals(self, key, new):
        """Итоги героя с предметом new на месте key: Desk.totals, где атрибуты — тоже с новым предметом (модель героя держит их
        нынешними), а с ними и то, что игра даёт за единицу: сила — здоровье, интеллект — ману (раздел hero таблицы статов).
        Строка узла или предмета, что меняет этот счёт («Кровь гиганта» — вдвое меньше здоровья от силы: heromodel.bent), —
        итоги героя с новыми атрибутами заново."""
        tot, hero = Totals(*self.d.totals({key: new})), self.d.hero or {}
        (had, was), (has, will) = (self._attrs(x) for x in (None, {key: new}))
        moved = {}
        for a in heromodel.ATTRS:
            now, then = herostats.hero_attr(hero, a), herostats.hero_attr(hero, a, had.get(a) or 0, has.get(a) or 0, will[a] - was[a])
            if now is not None and now != then:
                tot[a] = moved[a] = then
        if moved and (self.bent or heromodel.bent(self.cat, None, [(self.d.passport(new), None)] if new else ())):
            full = heromodel.totals(self.cat, dict(hero, attrs=dict(hero.get('attrs') or {}, **moved)), self.d.pairs({key: new}),
                                    detail=False)
            tot.update({sid: t['total'] for sid, t in full.items() if sid not in heromodel.ATTRS})
            return tot
        for a, then in moved.items():
            now = herostats.hero_attr(hero, a)
            for sid, rule in ((self.cat.get('stats') or {}).get('hero') or {}).items():
                k = (rule.get('per') or {}).get(a)
                if k and tot.get(sid) is not None and sid not in (hero.get('becomes') or {}):
                    tot[sid] += int(round(k * (then - now) * self.mult.get(sid, 1.0)))
        return tot

    def _attrs(self, swap=None):
        """Сколько каждого атрибута герою даёт всё надетое (swap — предмет на месте: новый) — с долями бонусов (hands.handed):
        ({атрибут: числом}, {атрибут: на сколько процентов повышает — heromodel.attr_pct})."""
        out, items = dict.fromkeys(heromodel.ATTRS, 0), hands.handed(self.cat, self.d.pairs(swap), self.d.hero)
        for p, _c in items:
            for a in out:
                out[a] += (p.get('stats') or {}).get(a, 0)
        return out, heromodel.attr_pct(self.cat, items)

    # --- защита ---

    def _strikes(self):
        """Удары боссов впереди, по которым меряют защиту: {ключ: [куски удара (bossdanger.threats)]} — TOP сильнейших по
        нынешнему герою. Удара, что убьёт и при пределе сопротивлений, здесь нет: вещи от него не спасут, от него уходят.
        Набор один на все исходы, иначе прибавка здоровья сменила бы его."""
        hero = bossdanger.hero_of(self.now, self.caps, ci=self.ci)
        full = dict(hero, res=dict(hero['cap'])) if hero else None
        out = {}
        for key, level, _name in self.ahead if hero else ():
            boss = self.bosses.bosses.get(key)
            rows = [r['pieces'] for r in bossdanger.rows_of(self.bosses, boss, level, hero)
                    if bossdanger.heaviest(self.bosses, r['pieces'], full) < hero['pool']] if boss else []
            rows.sort(key=lambda pieces: -bossdanger.heaviest(self.bosses, pieces, hero))
            if rows:
                out[key] = rows[:TOP]
        return out

    def blows(self, tot):
        """Сколько здоровья снимает удар каждого босса впереди: {ключ: средний процент по его сильнейшим ударам}."""
        hero = bossdanger.hero_of(tot, getattr(tot, 'caps', self.caps), ci=self.ci)
        if not hero:
            return {}
        return {key: 100.0 * sum(bossdanger.heaviest(self.bosses, pieces, hero) for pieces in rows)
                / len(rows) / hero['pool'] for key, rows in self.strikes.items()}

    def danger(self, tot):
        """Сколько здоровья снимают удары: (боссов впереди, None — их нет или чисел нет; обычного монстра зоны — COMMON). У
        боссов — среднее квадратичное: забег кончает тот, кто бьёт сильнее, он и весит больше."""
        hero = bossdanger.hero_of(tot, getattr(tot, 'caps', self.caps), ci=self.ci)
        got = self.blows(tot)
        common = None
        if hero and self.blow:
            common = 100.0 * bossdanger.taken([(t, k * self.blow) for t, k in COMMON], hero) / hero['pool']
        return math.sqrt(sum(x * x for x in got.values()) / len(got)) if got else None, common

    def defence(self, tot):
        """Защита героя с итогами tot против нынешней: во сколько раз слабее бьют боссы впереди и обычные монстры (поровну;
        боссов нет — одни монстры) и реже попадают (уклонение; половину ударов оно не касается: у каких ударов игры его нет,
        данные не говорят)."""
        old, new = self.danger0, self.danger(tot)
        parts = [n / o for o, n in zip(old, new) if o and n is not None]
        return self.dodge(tot) / self.dodge(self.now) * len(parts) / sum(parts) if parts and sum(parts) > 0 else 1.0

    def dodge(self, tot):
        """Во сколько раз реже попадают по герою: шанс попасть = 1,25 × меткость / (меткость + 0,3 × уклонение), от 5 до
        100% (mobalytics, руководства Evasion и Accuracy)."""
        if not self.accuracy:
            return 1.0
        hit = 1.25 * self.accuracy / (self.accuracy + 0.3 * (tot.get('evasion') or 0))
        return 1 / (0.5 + 0.5 * min(1.0, max(0.05, hit)))

    # --- зоны ---

    def touches(self, rec):
        """Меняет ли свойство (запись страницы весов) хоть что-то в счёте: статы плана и героя, урон, меткость."""
        codes = {x[0] for x in rec.get('st') or ()}
        if codes & self.d.core.reach or codes & self.known:
            return True
        return any(RE_FLAT.match(c) or heroinput.RE_LEVEL.search(c) or added(c) for c in codes)

    def told(self, sid):
        """Знает ли программа свойство игры sid: стат её таблицы или то, что входит в урон."""
        return (sid in self.known or sid in itemstats.layer_index(self.cat)
                or bool(RE_FLAT.match(sid) or heroinput.RE_LEVEL.search(sid) or added(sid)))

    def _counted(self):
        """Статы таблицы, которые уже в уроне или в защите: их прибавка меряется числами, а не долей аффикса. Атрибут — тоже:
        он стоит того, что даёт (здоровье, меткость), и нехватки, которую закрывает."""
        out = {s for s in DEFENCE + heromodel.ATTRS if s in self.d.table}
        if self.damage0 > 0:
            out |= {s for s, st in self.d.table.items() if st.get(weapondmg.KEY)}
            known = (set(herodamage.MODS) | set(heroinput.GEM_LEVEL)
                     | {heroinput.ELEMENTAL_LEVEL, CRIT, CRIT_BONUS, ACCURACY, ACCURACY_PCT, OWN_ACCURACY})
            known |= {sid for sid, ch in weapondmg.CHANNELS.items() if ch[0] != 'flat' or ch[1] in self.types}
            for s, st in self.d.table.items():
                codes = set(st.get('ids') or ()) | set(st.get('local') or ())
                if codes and all(c in known or RE_FLAT.match(c) or added(c) for c in codes):
                    out.add(s)
        return out

    def zones(self, damage, defence, other=0.0):
        """Прибавка в зонах: множители урона и защиты и доля лучшего аффикса у прочих статов плана."""
        out = BEST * other
        for x, g in ((damage, self.grow['damage']), (defence, self.grow['defence'])):
            if g and g > 1:
                out += math.log(max(x, 1e-6)) / math.log(g)
        return out

    def other(self, slot, key, new, ref, tot):
        """Прочие статы плана на этом слоте — долей лучшего аффикса (мера сравнения: herostats.compare, поле d)."""
        core = self.d.core
        want = [s for s in core.want_of(slot) if s not in self.counted]
        moved = [s for s in want if (tot.get(s) or 0) != (self.now.get(s) or 0)]
        if not moved:
            return 0.0
        got = core.gain(slot, key, new, ref)
        lines = ((got.get('res') or {}).get('lines')) or ()
        return sum(ln.get('d') or 0.0 for ln in lines if ln.get('id') in moved)

    def broke(self, key, new, tot):
        """Чьи требования атрибутов лишатся своего с предметом new на месте key: {атрибут: сколько нужно} — камень, вставка или другой
        предмет перестанут работать. Другой базе требования прежней вещи не помеха."""
        old, out = self.item_at(key), {}
        # тем же именем, что у требований надетого (wearcheck.hero_state)
        gone = (gamedata.base_word(self.cat, old) or old.get('base') or old.get('name')) if old and not basepick.same(new, old) else None
        for a, asks in self.held.items():
            if tot[a] < self.now[a]:
                need = max([n for n, what in asks if tot[a] < n <= self.now[a] and (what is None or what != gone)] or [0])
                out.update({a: need} if need else {})
        return out

    def effect(self, slot, key, new, ref=None):
        """Что даёт предмет new на месте key: {damage, defence — множители, other — доля лучшего аффикса у прочих статов плана,
        zones, closed — нужды, что он закрывает целиком (это не меньше одной зоны), broke — требования, которым с ним не хватит
        атрибута (это не меньше зоны потери), tot — итоги героя с ним}."""
        tot = self.totals(key, new)
        same = (self._stats(key, new) == self._stats(key, self.item_at(key), True) and tot.get('dex') == self.now.get('dex')
                and key not in (self.d.keys.get('weapon'), self.d.keys.get('offhand')))
        dmg = self.damage({key: new}, dex=tot.get('dex') or 0) / self.damage0 if self.damage0 > 0 and not same else 1.0
        # traits и idle итогов — не числа, а то, как герой принимает удар (Desk.totals): защиту они меняют тоже
        dfn = (self.defence(tot) if tot.caps != self.caps or any(tot.get(s) != self.now.get(s) for s in DEFENCE + ('traits', 'idle'))
               else 1.0)
        ref = ref if ref is not None else self.item_at(key)
        oth = self.other(slot, key, new, ref, tot) if slot and ref is not None else 0.0
        z = self.zones(dmg, dfn, oth)
        # нужда закрыта, если число дошло до предела, а не предел — до числа
        closed = [s for s, lack in self.need.items() if (tot.get(s) or 0) - (self.now.get(s) or 0) >= lack
                  and (tot.caps.get(s) or 0) >= (self.caps.get(s) or 0)]
        broke = self.broke(key, new, tot)
        return {'damage': dmg, 'defence': dfn, 'other': oth, 'closed': closed, 'broke': broke, 'tot': tot, 'new': new,
                'zones': min(z, -ONE) if broke else max(z, ONE) if closed and z > 0 else z}


def gained(sid):
    """Вид урона, что строка даёт в придачу («#% от урона в виде дополнительного урона от огня»); None — строка не о том."""
    t = sid[len(GAIN):] if sid.startswith(GAIN) else None
    return t if t in herodamage.TYPES else None


def added(sid):
    """Строка, которой нет в таблице herodamage, а здесь она в уроне героя."""
    return sid in ARMED or sid in ALLIES or sid in (MELEE, ELEMENTAL_ATTACK) or sid.endswith(MORE_SPELL) or bool(gained(sid))


def beyond(mods):
    """Из прибавок героя — то, чего таблица herodamage не знает: (множитель урона чар, [(вид, доля урона в придачу)])."""
    more, gains = 1.0, []
    for sid, v in mods.items():
        if sid.endswith(MORE_SPELL):
            more *= 1 + v / 100.0
        elif v and gained(sid):
            gains.append((gained(sid), v / 100.0))
    return more, gains


def own_stats(cat, item):
    """Свойства самой вещи кодами игры (local_*): {код: сумма} — то, что heroinput.item_stats пропускает."""
    out = {}
    by_id, layers, own = itemstats.stat_index(cat), itemstats.layer_index(cat), itemstats.whose(cat, item)
    for m in item.get('mods') or ():
        fam = (cat.get('mods') or {}).get(m.get('fam')) if m.get('fam') else None
        allowed = set(fam['lines']) if fam and fam.get('lines') else None
        for shape, values in zip(m.get('shapes') or (), m.get('values') or ()):
            got = itemstats.read_line(cat, item.get('lang'), shape, values, allowed, by_id, layers=layers, **own)
            for sid, v in zip(got[0].split(), got[1]) if got else ():
                if sid.startswith('local_') and v is not None:
                    out[sid] = out.get(sid, 0) + v
    return out


# --- куда вложить ----------------------------------------------------------------------------------------------------

KEPT = {'rare': 0, 'unique': 1, 'magic': 2, 'normal': 3}     # равная польза — тому, что дольше останется на герое
SPIRIT_TIERS = (4, 8, 14)   # ступени камней духа; у камней умений — 1, 3, 5, 7, 9, 11, 13 (данные игры: камни с резервом духа)
SIDES = ('P', 'S')
WEAK = 0.1                  # умение бьёт слабее десятой урона героя — оно не для урона: называют то, что у него растёт
DRAWS = 300                 # Сфера алхимии: сколько раз разыграть четыре свойства
MORE = 2                    # строк «или» под лучшим местом
SPARE = 0.1                 # зон: прибавка больше только на столько — всё равно что равная: раньше место, где не нужна сфера на гнездо


# причина «некуда», что судит по местам предмета, — у предмета какой редкости
SIDED = {'magic': 'magic', 'rare': 'rare', 'full': 'rare', 'bone': 'rare'}
GUARD = ('armour', 'evasion', 'energy_shield', 'ward')      # что растёт от качества доспеха


def with_quality(cat, item, q=MAX_QUALITY):
    """Предмет с качеством q: урон оружия и броня, уклонение, энергощит и рунический барьер доспеха растут на q% (множителем). None — качество
    уже не ниже или расти нечему."""
    p = itemstats.passport(cat, item) or {}
    props = p.get('props') or {}
    have = props.get('quality') or 0
    if have >= q:
        return None
    new, rec = craftdesk.dup(item), p.get(weapondmg.KEY)
    if rec and rec.get('dmg') is not None:
        names = ((cat.get('lang') or {}).get(item.get('lang')) or {}).get('props') or {}
        return weapondmg.write(names, new, weapondmg.changed(dict(rec, q=1 + q / 100.0)))
    done = [craftdesk._props_line(cat, new, prop, int(round(props[prop] * (100.0 + q) / (100.0 + have))))
            for prop in GUARD if props.get(prop)]
    return new if any(done) else None


class Invest:
    """Ответ «куда вложить» ресурс res (read) герою h (Hero); view — состояние «Игры»: умения плана с уровнями и гнёздами.

    Место — запись {slot, key, item — предмет до, sure — наверняка ли, lo, mid, hi — исходы (Hero.effect) при худшем, среднем
    и лучшем числе, p и mean — у шага на удачу шанс заметной прибавки и средняя прибавка, add — что ещё нужно (руна в новое
    гнездо), z — чем места сравнивают}."""

    def __init__(self, h, res, view=None, only=None, then=None):
        self.h, self.d, self.res, self.view = h, h.d, res, view or {}
        self.only = only        # место, о котором спрашивают (Measure); None — обо всех
        self.then = then        # сущность, с которой судить Сферу превращения (Measure.small); None — с лучшим из того, что падает
        self.cat, self.core, self.rule = h.cat, h.d.core, craftplan.rules(h.cat)
        self.scarce = craftcore.price_of(self.rule, res['kind']) != 'cheap'
        self.level = int(self.d.level or 1)
        self.lack = None        # почему ставить некуда (ключ причины), когда мест нет

    def answer(self):
        """Куда вложить: {verdict — put | hold, reason — почему, opts — места, лучшее первым}; None — программа этого не
        считает."""
        do = getattr(self, 'do_%s' % self.res['kind'], None)
        ans = do() if do else None
        if ans and ans['verdict'] == 'hold' and not ans['opts'] and ans['reason'] == self.lack:
            if not self.seen():
                return {'verdict': 'uncounted', 'reason': 'unseen', 'opts': []}
            if self.lack in SIDED and any(itemcopy.short(item) and not item.get('corrupted')
                                          and item['rarity'] == SIDED[self.lack] for _key, item in self.items()):
                return dict(ans, reason='short')        # подходит ли надетое, по его простой копии не сказать
        return ans

    def seen(self):
        """Запомнена ли хоть одна надетая вещь, о которой ресурс спрашивает. Нет — судить не о чем: «не тратить» и «качество надетого
        уже полное» были бы неправдой (новый герой, чьих вещей программа ещё не видела). Точильный камень спрашивает об оружии: посох
        и жезл в основной руке — тоже ответ; и вещь слота, где план ничего не ищет, — тоже запомнена."""
        kind, items = self.res['kind'], [(key, item) for key, item in self.d.items() if self.only in (None, key)]
        if kind == 'quality':
            return any(self.polished(item) or self.res['arg'] == 'weapon' and key.split('/')[0] == 'weapon' for key, item in items)
        return any(sockets.limit(self.cat, item) for _key, item in items) if kind in ('rune', 'socket') else bool(items)

    def polished(self, item):
        """Действует ли качество этого ресурса на предмет: точильный камень — на урон оружия (у посоха его нет), деталь доспеха — на
        броню, уклонение, энергощит и рунический барьер."""
        p = itemstats.passport(self.cat, item) or {}
        arm = bool((p.get(weapondmg.KEY) or {}).get('dmg'))
        if self.res['arg'] == 'weapon':
            return arm
        return not arm and any((p.get('props') or {}).get(x) for x in GUARD)

    def items(self):
        """Надетое, о котором спрашивают: [(место, предмет)]. Слот, где план ничего не ищет, ресурсу не место, как и «Крафту»."""
        return [(key, item) for key, item in self.d.items() if self.only in (None, key)
                and not self.d.nothing_sought(self.d.slot_of_key(key))]

    def places(self, *rarities):
        """Надетое этих редкостей, на что действует валюта крафта: [(слот, место, предмет, thing, страница весов, state)]."""
        out = []
        for key, item in self.items():
            slot = self.d.slot_of_key(key)
            if not slot or item.get('corrupted') or item.get('rarity') not in rarities:
                continue
            p = self.core.parts(item)
            if p:
                out.append((slot, key, item) + p)
        return out

    def sure(self, slot, key, item, news, ref=None, **more):
        """Верное место: news — предметы после шага при худшем, среднем и лучшем числе (или один); ref — против чего мерить, когда не
        против самого предмета (новая белая база — против надетого)."""
        effs = [self.h.effect(slot, key, x, ref if ref is not None else item) for x in news]
        return dict({'slot': slot, 'key': key, 'item': item, 'sure': True, 'lo': effs[0], 'mid': effs[len(effs) // 2],
                     'hi': effs[-1], 'z': effs[len(effs) // 2]['zones']}, **more)

    def gain_of(self, eff):
        """Прибавка исхода одним числом: во сколько раз герой сильнее (урон × защита; прочие статы плана — ростом монстров
        за их зоны; нарушенное требование — зоной меньше)."""
        return eff['damage'] * eff['defence'] * (self.h.grow['damage'] or 1.0) ** (BEST * eff['other'] - bool(eff['broke'])) - 1

    def gain(self, o):
        """Прибавка места одним числом: верного — при среднем числе, шага на удачу — средняя."""
        return self.gain_of(o['mid']) if o['sure'] else o['mean']

    def lucky(self, slot, key, item, outs, **more):
        """Место шага на удачу: outs — [(доля, зон, прибавка)] всех исходов. Новую вещь, что вышла не лучше надетой, герой не наденет:
        ни прибавки, ни потери."""
        if more.get('new'):
            outs = [(w, z, g) if z > 0 else (w, 0.0, 0.0) for w, z, g in outs]
        total = sum(o[0] for o in outs)
        if total <= 0:
            return None
        p = sum(w for w, z, _g in outs if z >= ONE) / total
        mean = sum(w * g for w, _z, g in outs) / total
        return dict({'slot': slot, 'key': key, 'item': item, 'sure': False, 'p': p, 'mean': mean, 'z': p,
                     'some': any(w and z > SOME for w, z, _g in outs)}, **more)

    def rolls(self, slot, key, item, recs, rare=True, ref=None, new=False):
        """Исходы одного случайного свойства из recs на предмете: [(вес, зон, прибавка)]; число — середина ступени. new — предмет
        новый, ref — надетый."""
        out, plain = [], None
        for r in recs:
            if not self.fits_level(r):
                out.append((r['w'],) + self.off_hero(slot, key, new))
                continue
            if not self.h.touches(r):
                # свойство ни на что не влияет: исход — сам предмет (белая база — против надетого)
                if plain is None:
                    plain = (0.0, 0.0)
                    if ref is not None:
                        eff = self.h.effect(slot, key, item, ref)
                        plain = (eff['zones'], self.gain_of(eff))
                out.append((r['w'],) + plain)
                continue
            got = self.rolled(slot, key, item, r, rare, ref if ref is not None else item)
            if got:
                out.append((r['w'],) + got)
        return out

    def rolled(self, slot, key, item, r, rare, ref):
        """Исход свойства r на предмете item против ref: (зон, прибавка) — раз на состояние: старшая сфера кладёт те же свойства,
        что младшая. None — строку не написать."""
        at = (slot, key, craftcore.sig(item), r['id'], rare, craftcore.sig(ref))
        if at not in self.h.rolled:
            new = craftdesk.with_rec(self.cat, item, r)
            if new is not None and rare:
                new['rarity'] = 'rare'
            eff = self.h.effect(slot, key, new, ref) if new is not None else None
            self.h.rolled[at] = eff and (eff['zones'], self.gain_of(eff))
        return self.h.rolled[at]

    def off_hero(self, slot, key, new=False):
        """Исход, с которым предмет герою ещё не надеть: с уровнем свойства растёт и уровень, которого требует предмет (fits_level).
        Надетый перестаёт действовать, будто его сняли; новая база ждёт, а герой — при своём. (зон, прибавка)."""
        if new:
            return 0.0, 0.0
        if key not in self.h.idle:
            eff = self.h.effect(slot, key, None)
            self.h.idle[key] = eff['zones'], self.gain_of(eff)
        return self.h.idle[key]

    def open_pool(self, thing, page, st, rarity, low=0):
        """Свойства, что могут лечь на предмет случайно: стороны со свободным местом у редкости rarity."""
        free = craftplan.free_of(self.cat, page, rarity, st)
        return [r for r in craftplan.pool(page, self.core.ilvl_of(thing), None, st['taken'], low) if free[r['side']] > 0]

    # --- сущности ---

    def fits_level(self, rec):
        """Наденет ли герой предмет с этим свойством: предмет требует уровня в heroLevel от уровня свойства."""
        return int(rec['lvl'] * (self.rule.get('heroLevel') or 0.8)) <= self.level

    def do_essence(self):
        """Сущность: синий предмет — станет жёлтым с её свойством; совершенная и сплав — жёлтый: снимут случайное свойство и
        положат своё."""
        out, name = [], self.res['en']
        self.lack = 'rare' if self.res['arg'] else 'magic'
        for slot, key, item, thing, page, st in self.places('rare' if self.res['arg'] else 'magic'):
            recs = [r for r in page.get('essence') or () if r['essence'] == name and not st['taken'] & set(r.get('fams') or ())]
            if not recs or st['crafted']:
                continue
            if not all(self.fits_level(r) for r in recs):
                self.lack = 'level'
                continue
            if self.res['arg']:
                got = self.swapped(slot, key, item, thing, page, st, recs)
            else:
                free = craftplan.free_of(self.cat, page, 'rare', st)
                recs = [r for r in recs if free[r['side']] > 0]
                got = self.laid(slot, key, item, recs) if recs else None
            if got:
                out.append(got)
        return self.best(out)

    def laid(self, slot, key, item, recs, ref=None, **more):
        """Верное свойство сущности на предмете; строк у неё на этом классе несколько — встанет одна из них. ref — как у sure."""
        if len(recs) > 1:
            return self.lucky(slot, key, item, self.rolls(slot, key, item, [dict(r, w=1) for r in recs]))
        r, news = recs[0], []
        top = dict(r, st=[[s, hi, hi] if abs(lo) <= abs(hi) else [s, lo, lo] for s, lo, hi in r.get('st') or ()])
        for rec, low in ((r, True), (r, False), (top, False)):
            new = craftdesk.with_rec(self.cat, item, rec, 'crafted', low=low)
            if new is None:
                return None
            new['rarity'] = 'rare'
            news.append(new)
        return self.sure(slot, key, item, news, ref, rec=r, **more)

    def swapped(self, slot, key, item, thing, page, st, recs):
        """Свойство сущности вместо случайного: уходит любое нерасколотое, а полна сторона — свойство этой стороны."""
        outs = []
        free = craftplan.free_of(self.cat, page, 'rare', st)
        for r in recs:
            idx = [n for n, m in self.mods_at(item, st) if m['how'] != 'fractured' and (free[r['side']] > 0 or m['side'] == r['side'])]
            for n in idx:
                new = craftdesk.with_rec(self.cat, craftdesk.without(self.cat, item, n), r, 'crafted')
                if new is None:
                    return None
                eff = self.h.effect(slot, key, new, item)
                outs.append((1.0 / len(idx) / len(recs), eff['zones'], self.gain_of(eff)))
        return self.lucky(slot, key, item, outs)

    @staticmethod
    def mods_at(item, st):
        """Свойства предмета с местом в его списке: [(номер в mods, запись state)] — state идёт по явным свойствам подряд."""
        at = [n for n, m in enumerate(item.get('mods') or ()) if m.get('kind') == 'explicit']
        return list(zip(at, st['mods']))

    # --- сферы ---

    def do_augment(self):
        return self.one('magic', 'magic')

    def do_regal(self):
        return self.one('magic', 'rare')

    def do_exalt(self):
        return self.one('rare', 'rare')

    def one(self, rarity, then):
        """Сфера, что кладёт одно случайное свойство: Сфера усиления, Сфера царей, Сфера возвышения."""
        out = []
        self.lack = 'full' if rarity == 'rare' else 'magic'
        for slot, key, item, thing, page, st in self.places(rarity):
            recs = self.open_pool(thing, page, st, then, self.res['arg'] or 0)
            got = self.lucky(slot, key, item, self.rolls(slot, key, item, recs, then == 'rare')) if recs else None
            if got:
                out.append(dict(got, est=craftplan.guessed(page)))
        return self.best(out)

    def do_chaos(self):
        """Сфера хаоса: случайное свойство уходит, вместо него — новое случайное."""
        out = []
        self.lack = 'rare'
        for slot, key, item, thing, page, st in self.places('rare'):
            free = craftplan.free_of(self.cat, page, 'rare', st)
            pool = craftplan.pool(page, self.core.ilvl_of(thing), None, frozenset(), self.res['arg'] or 0)
            memo, outs = {}, []
            loose = [(n, m) for n, m in self.mods_at(item, st) if m['how'] != 'fractured']
            for n, m in loose:
                bare = craftdesk.without(self.cat, item, n)
                taken = frozenset(f for k, x in self.mods_at(item, st) if k != n for f in x['fams'])
                recs = [r for r in pool if not taken & set(r['fams']) and free[r['side']] + (r['side'] == m['side']) > 0]
                total = sum(r['w'] for r in recs)
                gone = self.h.effect(slot, key, bare, item)
                if gone['broke']:           # снятое держало чужое требование: что бы ни легло взамен — потеря
                    outs.append((1.0 / len(loose), gone['zones'], self.gain_of(gone)))
                    continue
                for r in recs:
                    if not self.fits_level(r):
                        outs.append((r['w'] / total / len(loose),) + self.off_hero(slot, key))
                        continue
                    if r['id'] not in memo:         # свойство меряют раз: на предмете без снятого с той же стороны
                        new = self.rolled(slot, key, bare, r, True, item)
                        memo[r['id']] = (new[0] - gone['zones'], (1 + new[1]) / (1 + self.gain_of(gone))) if new else (0.0, 1.0)
                    z, k = memo[r['id']]
                    outs.append((r['w'] / total / len(loose), gone['zones'] + z, (1 + self.gain_of(gone)) * k - 1))
            got = self.lucky(slot, key, item, outs) if outs else None
            if got:
                out.append(dict(got, est=craftplan.guessed(page)))
        return self.best(out)

    def do_annul(self):
        """Сфера отмены одна вещь не усиливает: снимет случайное свойство, а взамен ничего."""
        return {'verdict': 'hold', 'reason': 'annul', 'opts': []}

    def whites(self):
        """Белые вещи по слотам: надетая, если она сама белая, и новая база, что падает сейчас, — против надетой: [(слот, место,
        белая, надетая, новая ли, thing, страница, state)]. О месте (only) спрашивают — новой базы нет."""
        out = []
        for slot, key in self.d.keys.items():
            worn = self.h.item_at(key) if self.only in (None, key) else None
            if not worn or self.d.slot_places.get(slot) or self.d.nothing_sought(slot) or slot in self.d.plain:
                continue            # plain — носят только обычный предмет: волшебным его не делают
            own = worn if worn.get('rarity') == 'normal' and not worn.get('corrupted') else None
            new = self.new_white(slot, key, worn) if self.only is None and self.core.parts(worn) else None
            for white in (own, new if new and not (own and basepick.same(new, own)) else None):
                p = self.core.parts(white) if white else None
                if p:
                    out.append((slot, key, white, worn, white is not own) + p)
        return out

    def wearable(self, white, eff, key=None):
        """Наденет ли герой новую белую базу white (eff — её Hero.effect) на место key: хватит ли ей уровня и атрибутов (тех, чьему
        счёту верят: Hero.trust) и не лишит ли она своего то, что уже работает."""
        req = self.d.asked(key, white, (basepick.of_item(self.d.cat, white) or {}).get('req') or {})
        return (req.get('level') or 0) <= self.level and not eff['broke'] and all(
            eff['tot'][a] >= n for a, n in req.items() if a in self.h.trust)

    def new_white(self, slot, key, worn):
        """Новая белая база слота: у доспеха и у слота, чью базу назвал план, — та, что ищет «Крафт» (Core.slot_white); у прочих он
        берёт ту же, что надета, а здесь — та, что сама по себе даёт герою больше других падающих (кинжал — уроном, кольцо —
        своим свойством). Базу, которую герою не надеть (wearable), не зовут: вместо неё — самая сильная из тех, что ему годятся.
        None — базы нет."""
        best, sb, top = self.core.slot_white(slot, key), self.d.slot_base(slot) or {}, None
        if best is not None:
            eff = self.h.effect(slot, key, best, worn)
            if not self.wearable(best, eff, key):
                best = None
            elif sb.get('fact') or sb.get('named'):
                return best
            else:
                top = eff['zones']
        for base in self.d.drops_at(sb.get('bases'), min(self.d.ilvl, self.level)):
            white = self.d.white_of(base)
            eff = self.h.effect(slot, key, white, worn) if white else None
            if eff and self.wearable(white, eff, key) and (top is None or eff['zones'] > top + SOME):
                best, top = white, eff['zones']
        return best

    def each(self, slot, key, white, worn, pool, rare):
        """Исход каждого свойства набора pool на белой вещи против надетой: {id: (вес, зон, прибавка)}; {} — строку не написать."""
        got = self.rolls(slot, key, white, pool, rare, ref=worn, new=white is not worn)
        return {r['id']: x for r, x in zip(pool, got)} if len(got) == len(pool) else {}

    def do_transmute(self):
        """Сфера превращения: белая вещь станет синей. Одной ею не кончают, поэтому мерят вместе со следующим шагом: сущность,
        которую «Крафт» положит на эту вещь (Core.essence), — верный; своего не стоит или вещь ждёт замены — Сфера усиления на
        другую сторону."""
        out = []
        aug = next((x for x in reversed((self.rule.get('grades') or {}).get('augment') or ()) if self.d.falls(x[0])), None)
        for slot, key, white, worn, new, thing, page, st in self.whites():
            rec = (self.core.essence(slot, key, white) or (None,))[0] if self.then is None else next(
                (r for r in self.core.essences(white, page, st) if r['essence'] == self.then), None)
            got = self.laid(slot, key, white, [rec], worn, add=rec['essence'], new=new) if rec else None
            if self.then is None and (not got or self.off(got) or not self.passes(got)):
                outs = self.blue(slot, key, white, worn, thing, page, st, aug[1] if aug else None)
                luck = self.lucky(slot, key, white, outs, new=new, est=craftplan.guessed(page), add=aug and aug[0]) if outs else None
                got = luck or got
            if got:
                out.append(got)
        return self.best(out)

    def blue(self, slot, key, white, worn, thing, page, st, low):
        """Исходы Сферы превращения и Сферы усиления за нею (low — её наименьший уровень свойства; None — её нет): [(доля, зон,
        прибавка)]; прибавки двух свойств складываются зонами."""
        first = self.open_pool(thing, page, st, 'magic', self.res['arg'] or 0)
        then = self.open_pool(thing, page, st, 'magic', low) if low is not None else []
        rolls = self.each(slot, key, white, worn, list({r['id']: r for r in first + then}.values()), False)
        base = self.h.effect(slot, key, white, worn)
        z0, k0, total, out = base['zones'], 1 + self.gain_of(base), sum(r['w'] for r in first), []
        for r in first if rolls else ():
            _w, z, g = rolls[r['id']]
            # предмет, который со свойством уже не надеть, второе не спасёт, а подходящий второе может и отнять
            more = [x for x in then if x['side'] != r['side'] and not set(x['fams']) & set(r['fams'])] if self.fits_level(r) else []
            share = sum(x['w'] for x in more)
            out += [(r['w'] / total * x['w'] / share,)
                    + ((z + rolls[x['id']][1] - z0, (1 + g) * (1 + rolls[x['id']][2]) / k0 - 1) if self.fits_level(x) else rolls[x['id']][1:])
                    for x in more] or [(r['w'] / total, z, g)]
        return out

    def do_alchemy(self):
        """Сфера алхимии: белая база станет жёлтой с четырьмя свойствами — против надетого. Четыре разом — розыгрышем
        (DRAWS раз, с одного и того же начала); прибавки свойств складываются зонами."""
        out = []
        rule = self.rule.get('alchemy') or {}
        for slot, key, white, worn, new, thing, page, st in self.whites():
            pool = craftplan.pool(page, self.core.ilvl_of(thing), None, frozenset(), 0)
            base = self.h.effect(slot, key, white, worn)
            rolls = self.each(slot, key, white, worn, pool, True)
            if not rolls:
                continue
            outs, luck = [], random.Random(41)
            for _ in range(DRAWS):
                taken, used, z, g, off = set(), {s: 0 for s in SIDES}, base['zones'], 1 + self.gain_of(base), None
                for _n in range(rule.get('mods') or 4):
                    recs = [r for r in pool if not taken & set(r['fams']) and used[r['side']] < (rule.get('perSide') or 3)]
                    if not recs:
                        break
                    r = luck.choices(recs, [x['w'] for x in recs])[0]
                    taken |= set(r['fams'])
                    used[r['side']] += 1
                    if not self.fits_level(r):
                        off = rolls[r['id']][1:]        # одного такого свойства хватит: предмет герою не надеть
                        break
                    z += rolls[r['id']][1] - base['zones']
                    g *= (1 + rolls[r['id']][2]) / (1 + self.gain_of(base))
                outs.append((1.0,) + (off or (z, g - 1)))
            got = self.lucky(slot, key, white, outs, new=new, est=craftplan.guessed(page))
            if got:
                out.append(got)
        return self.best(out)

    # --- кости ---

    def do_bone(self):
        """Кость: жёлтому предмету без очернённого свойства — одно из трёх на выбор; сторону выбирает случай."""
        out, name = [], self.res['en']
        limits = self.rule.get('boneLimits') or {}
        low = limits.get('ancientMinMod') or 0 if self.res['arg'] == 'ancient' else 0
        self.lack = 'bone'
        for slot, key, item, thing, page, st in self.places('rare'):
            _kind, bone = self.core.bone_of(thing)
            ilvl = self.core.ilvl_of(thing)
            if not bone or bone.get(self.res['arg']) != name or st['desecrated'] or (
                    self.res['arg'] == 'gnawed' and limits.get('gnawedMaxItem') and ilvl > limits['gnawedMaxItem']):
                continue
            free = craftplan.free_of(self.cat, page, 'rare', st)
            sides = [s for s in SIDES if free[s] > 0]
            p, mean, some = 0.0, 0.0, False
            for s in sides:
                recs = craftplan.pool(page, ilvl, s, st['taken'], low, craftplan.reveal_part(page))
                k = craftplan.side_share(page, ilvl, s, st['taken'], low, sides)
                outs = self.rolls(slot, key, item, recs)
                if not outs or len(outs) != len(recs):
                    continue
                good = {r['id'] for r, o in zip(recs, outs) if o[1] >= ONE}
                p += k * craftplan.reveal(self.cat, page, ilvl, s, st['taken'], lambda m, good=good: m['id'] in good, low, 0)
                mean += k * best_of(outs, craftplan.reveal_draws(self.cat, page, ilvl, s)[0])
                some = some or any(w and z > SOME for w, z, _g in outs)
            if sides:
                out.append({'slot': slot, 'key': key, 'item': item, 'sure': False, 'p': p, 'mean': mean, 'z': p, 'some': some,
                            'est': craftplan.guessed(page)})
        return self.best(out)

    # --- гнёзда ---

    def rune_on(self, slot, key, item, host, names, part=None):
        """Лучшая вставка из names в предмет host (item с новым гнездом или как есть): место с нею; part — на место какой."""
        best = None
        for name in names:
            body = self.d._rune_body(name, item)
            if body and any(x < 0 for x in self.dark(name, item)):
                continue            # чего программа не знает, то снижено: прибавку без потери не назвать
            new = craftdesk.rune_swap(self.cat, host, part, body) if body else None
            if new is None:
                continue
            got = self.sure(slot, key, item, [new], add=name)
            if best is None or got['z'] > best['z'] + 1e-9:
                best = got
        return best

    def dark(self, name, item):
        """Числа строк вставки name на этом предмете, которых программа не знает ни статом героя, ни уроном («+1 отравление на
        цели», «Идолы … получают …»); у вставки без чисел в данных — [0]. None — вставка в такой предмет не идёт."""
        for a in (self.cat.get('augments') or {}).values():
            for category, body in (a.get('on') or {}).items() if a.get('name') == name else ():
                if gamedata.augment_fits(category, item.get('cls_id'), item.get('tags'), a.get('on')):
                    ids, vals = body.get('stats') or (), body.get('vals') or ()
                    return [x for sid, x in zip(ids, vals) if not self.h.told(sid)] if vals else [0]
        return None

    def runes(self):
        """Вставки, что падают герою сейчас и по уровню ему годятся."""
        return [a['name'] for a in (self.cat.get('augments') or {}).values()
                if a.get('name') and self.d.insert_falls(a['name']) and not self.above(a['name'])]

    def above(self, name):
        """Уровень, которого вставка name требует, а герой ещё не набрал; 0 — по уровню."""
        need = next((a.get('level') or 0 for a in (self.cat.get('augments') or {}).values() if a.get('name') == name), 0)
        return need if self.d.level is not None and need > self.d.level else 0

    def do_socket(self):
        """Сфера астромантии: гнездо надетому и лучшая вставка в него из тех, что падают сейчас."""
        out, names = [], self.runes()
        self.lack = 'socket'
        for key, item in self.items():
            slot = self.d.slot_of_key(key)
            if slot and sockets.can_add(self.cat, item) > 0:
                host = sockets.with_socket(self.cat, item)
                got = self.rune_on(slot, key, item, host, names) if host else None
                if got:
                    out.append(got)
        ans = self.best(out)
        return dict(ans, opts=[self.agreed(o) for o in ans['opts']]) if ans['verdict'] == 'put' and self.only is None else ans

    def agreed(self, o):
        """Место новому гнезду — с той вставкой, что называет окно самой вещи, если она своего стоит."""
        name = next((x[1] for x in self.d.calls(o['key']) if len(x) == 2 and x[0] == self.res['en']), None)
        if name in (None, o['add']):
            return o
        got = self.rune_on(o['slot'], o['key'], o['item'], sockets.with_socket(self.cat, o['item']), [name])
        return got if got and self.passes(got) else o

    def do_rune(self):
        """Руна и другая вставка: в пустое гнездо, в новое (Сфера астромантии) или на место той, что слабее."""
        out, name, odd = [], self.res['en'], False
        self.lack = 'rune'
        for key, item in self.items():
            slot = self.d.slot_of_key(key)
            dark = self.dark(name, item) if slot else None
            if dark is None:
                continue
            total, free = sockets.count(self.cat, item)
            odd = odd or bool(dark) and bool(free or sockets.can_add(self.cat, item) > 0 or self.d._rune_parts(item))
            got = None
            if free:
                got = self.rune_on(slot, key, item, item, [name])
            elif sockets.can_add(self.cat, item) > 0:
                host = sockets.with_socket(self.cat, item)
                got = self.rune_on(slot, key, item, host, [name]) if host else None
                if got:
                    got['orb'] = True
            for part in () if free else self.d._rune_parts(item):
                # какие именно две руны игра сложила одной строкой, не узнать: такую зовут обычной руной того же рода
                out_ = part.get('name') if part.get('exact') and not item['mods'][part['mod']].get('vague') else part.get('kin')
                swap = self.rune_on(slot, key, item, item, [name], part) if out_ else None
                if swap and (got is None or swap['z'] >= got['z']):
                    got = dict(swap, instead=out_)
            if got:
                got.pop('add', None)
                out.append(got)
        ans, need = self.best(out), self.above(name)
        # пользы не видно, а действия вставки программа не знает: сказать «ничего нужного» — неправда
        odd = odd and ans['reason'] in ('useless', self.lack)
        if need and (odd or ans['verdict'] == 'put'):
            return {'verdict': 'hold', 'reason': 'hero', 'need': need, 'opts': ans['opts'][:1]}
        return None if odd else ans

    # --- качество ---

    def do_quality(self):
        """Качество до полных 20%: точильный камень — оружию, деталь доспеха — броне. Чему качество прибавляет у жезлов и
        посохов, данные каталога не говорят."""
        if self.res['arg'] == 'caster':
            return None
        out, full = [], []
        for key, item in self.items():
            slot = self.d.slot_of_key(key)
            if not slot or not self.polished(item):
                continue
            have = ((itemstats.passport(self.cat, item) or {}).get('props') or {}).get('quality') or 0
            full.append(have >= MAX_QUALITY)
            new = None if item.get('corrupted') else with_quality(self.cat, item)
            if new is not None:
                out.append(self.sure(slot, key, item, [new], quality=have))
        # «уже полное» — только о вещах, на которые оно действует: посоху точильный камень ни к чему, осквернённому качества не добавить
        self.lack = 'quality' if full and all(full) else 'misfit'
        return self.best(out)

    # --- камни умений ---

    def skills(self):
        """Умения плана, которым камень даёт уровень или гнездо: порядком плана [{row — держатель «Игры», have — стоит ли у
        героя, title — название из плана, key, gem — камень каталога, level, first — с какого уровня камень огранивают (0 —
        неизвестно; у камня с монстром это начальная ступень плитки), own — уровень даёт камень, а не предмет и не
        Восхождение}]."""
        index, out = heroinput.gem_index(self.h.gems), []
        for r in self.view.get('holders') or ():
            base = r.get('base') or {}
            goal = base.get('have') or base.get('next') or {}
            if r.get('slot') or str(r.get('id') or '').startswith('slot:') or r.get('drop') or not goal.get('title'):
                continue
            key = heroinput.gem_key(index, heroinput.english(goal['title']))
            gem = self.h.gems.get(key) or {}
            if not gem:
                continue
            parts, first = r.get('parts') or (), gem.get('level') or 0
            level = [int(p['have']['title']) for p in parts if (p.get('have') or {}).get('part') == 'level'
                     and str(p['have'].get('title')).isdigit()]
            if with_monster(gem):
                first = next((int(x['title']) for p in parts for x in p.get('rungs') or ()
                              if x.get('start') and str(x.get('title')).isdecimal()), 0)
            out.append({'row': r, 'have': bool(base.get('have')), 'title': goal['title'], 'key': key, 'gem': gem,
                        'level': max(level + [first or 1]), 'first': first,
                        'own': bool(first) and not any(goal.get(f) for f in ('fromItem', 'fromNode', 'grantedBy'))})
        return out

    def only_one(self, mine):
        """Камни поддержки, которые у героя уже стоят, а второй такой игра не вставит ни в одно умение (gamedata.single_supports): ключи.
        mine — умения (skills); в счёт и умения предметов не из плана. Династические неогранённым камнем не делают, а сколько их копий
        можно, говорит надетое — о них молчим."""
        one, index = {n for n, lineage in gamedata.single_supports(self.cat).items() if not lineage}, heroinput.gem_index(self.h.gems)
        keys = [p['have'] for s in mine if s['have'] for p in self.supports_of(s)]
        keys += [heroinput.gem_key(index, heroinput.english(t)) for x in self.view.get('itemSkills') or () for t in x.get('supports') or ()]
        return {k for k in keys if (self.h.gems.get(k) or {}).get('name') in one}

    def supports_of(self, s, shut=()):
        """Камни поддержки умения порядком плана: [{have, next — ключи камней, стоит и следующий по плану}]. shut — камни, которых
        второй раз не вставить (only_one): ждать их здесь нечего."""
        index, out = heroinput.gem_index(self.h.gems), []
        for p in s['row'].get('parts') or ():
            if (p.get('have') or p.get('next') or p.get('top') or {}).get('part') == 'level':
                continue
            have, then = (heroinput.gem_key(index, heroinput.english((p.get(f) or {}).get('title') or '')) for f in ('have', 'next'))
            then = None if then in shut else then
            if have or then:
                out.append({'have': have, 'next': then})
        return out

    def do_uncut(self):
        """Неогранённый камень умения или духа: сначала умение плана, которого ещё нет (старшая ступень — раньше: младшую
        сделает и младший камень), потом уровень умениям — порядком плана."""
        n, kind = self.res.get('level'), self.res['arg']
        if not n:
            return None
        if kind == 'support':
            return self.cut_support(n)
        rules, news, ups, mine = self.cat.get('rules') or {}, [], [], self.skills()
        fit = [s for s in mine if s['own'] and (s['gem']['level'] in SPIRIT_TIERS) == (kind == 'spirit')]
        if self.d.spirit is None and not all(s['have'] for s in fit):
            return None         # сколько духа занимают умения, не посчиталось: встанет ли новое, сказать нельзя
        for s in fit:
            if s['first'] > n or s['have'] and s['level'] >= n:
                continue
            need = attrneed.gem_need(rules, s['gem'].get('req'), n) or {}
            lack = {a: v for a, v in need.items() if (self.h.now.get(a) or 0) < v}
            o = {'skill': s, 'to': n, 'sure': True, 'lack': lack}
            if not s['have']:
                news.append(dict(o, spirit=self.short(s, n)))
            else:
                ups.append(dict(o, **self.level_up(s, n)))
        # атрибута может не хватить лишь по счёту программы: что дают узлы дерева на выбор, она знает не всегда — ответа это не
        # меняет, строка называет, сколько нужно. Умение, на которое нет духа, не заработает: оно — после уровней стоящих
        news.sort(key=lambda o: -o['skill']['first'])
        late = [o for o in news if o['spirit']]
        hero, opts = (rules.get('gemHero') or [])[n - 1:n], ([o for o in news if not o['spirit']] + ups + late)[:1 + MORE]
        if not opts:
            return {'verdict': 'hold', 'reason': 'levels' if any(s['have'] for s in fit) else 'none', 'opts': []}
        if opts[0].get('spirit'):
            return {'verdict': 'hold', 'reason': 'spirit', 'need': opts[0]['spirit'], 'opts': opts[:1]}
        if hero and hero[0] > self.level:
            return {'verdict': 'hold', 'reason': 'hero', 'need': hero[0], 'opts': opts}
        return {'verdict': 'put', 'reason': 'next', 'opts': opts}

    def level_up(self, s, n):
        """Что даст умению уровень камня n: {damage — (наименьшая, наибольшая) прибавка урона} — его собственного, а у
        усиления — всего урона героя (осколков на герое от половины до предела); без урона — {grows — растущий стат игры}."""
        h, key = self.h, s['key']
        if h.hin is None or not h.data:
            return {}
        own, got = h.damage(gem=key), self.grown(s['gem'], s['level'], n)
        k = h.damage(levels={key: n}, gem=key) / own - 1 if own > 0 else 0.0
        if k > 0.0005 and (own >= WEAK * h.damage0 or not got):
            return {'damage': (k, k)}
        if h.damage0 > 0 and not own:
            ks = [h.damage(levels={key: n}, share=x) / h.damage(share=x) - 1 for x in (0.5, 1.0)]
            if max(ks) > 0.0005:
                return {'damage': (min(ks), max(ks))}
        return {'grows': got} if got else {}

    def grown(self, gem, a, b):
        """Стат умения, который уровень меняет сильнее всего: (строка игры с «#», было, стало) — из тех, что игра называет
        строкой с одним числом (данные урона, lines)."""
        every = self.h.data.get('lines') or {}
        lines = dict(every.get('en') or {}, **(every.get(self.d.lang) or {}))
        best = None
        for st in self.h._sets_of(gem):
            was, now = ((herodamage.level_row(st['lv'], x) or {}).get('stats') or {} for x in (a, b))
            for sid, (text, scale) in lines.items():
                x, y = ((v.get(sid) or 0) / scale for v in (was, now))
                if x and y and round(x, 1) != round(y, 1) and (best is None or abs(y / x - 1) > abs(best[2] / best[1] - 1)):
                    best = (text, x, y)
        return best

    def short(self, s, n):
        """Сколько духа займёт умение s, которого у героя ещё нет, камнем уровня n — когда духа на него не хватит; хватит, или духа оно
        не занимает, или его цены не знает никто — 0. Счёт — тот же, что у предела духа шага (limits.Prep.joins): с камнями поддержки
        умений, что уже стоят, и с узлами героя."""
        return self.d.spirit(self.view, s['row'], n, self.h.now.get('spirit') or 0)

    def with_support(self, s, new, old=None):
        """Прибавка урона умения, когда к нему встаёт камень поддержки new (на место old): доля или None — счёт её не знает."""
        now = next((x['supports'] for x in (self.h.hin or {}).get('skills') or () if x['gem'] == s['key']), None)
        base = self.h.damage(gem=s['key']) if now is not None and self.h.data else 0
        if not base:
            return None
        then = [k for k in now if k != old] + [new]
        k = self.h.damage(gem=s['key'], supports={s['key']: then}) / base - 1
        return k if abs(k) > 0.005 else None

    def cut_support(self, n):
        """Неогранённый камень поддержки: камень плана старшей ступени, что из него выйдет, — в свободное гнездо или на место
        младшей ступени того же камня; при равной ступени — порядком плана."""
        opts, full, mine = [], False, self.skills()
        shut = self.only_one(mine)
        for s in mine:
            if not s['have']:
                continue
            parts = self.supports_of(s, shut)
            free = ((s['row'].get('socks') or {}).get('n') or 0) - sum(1 for p in parts if p['have'])
            for p in parts:
                gem = self.h.gems.get(p['next']) or {}
                if gem.get('type') != 'support' or not gem.get('level') or gem['level'] > n:
                    continue
                if not p['have'] and free <= 0:
                    full = True
                    continue
                k = self.with_support(s, p['next'], p['have'])
                opts.append({'skill': s, 'support': gem, 'sure': True, 'tier': gem['level'], **({'damage': (k, k)} if k else {})})
        opts.sort(key=lambda o: -o['tier'])
        if opts:
            return {'verdict': 'put', 'reason': None, 'opts': opts[:1 + MORE]}
        return {'verdict': 'hold', 'reason': 'sockets' if full else 'supports', 'opts': []}

    def do_links(self):
        """Сфера златокузнеца: гнездо умению плана, которому есть что в него вставить; первыми — те, где свободных гнёзд нет."""
        n, opts, mine = self.res['arg'], [], self.skills()
        shut = self.only_one(mine)
        for s in mine:
            socks = s['row'].get('socks') or {}
            if not s['have'] or socks.get('by') != 'orb' or (socks.get('n') or 0) >= n:
                continue
            parts = self.supports_of(s, shut)
            wait = [p['next'] for p in parts if not p['have'] and p['next']]
            free = max(0, (socks.get('n') or 0) - sum(1 for p in parts if p['have']))
            if len(wait) <= free:
                continue            # вставить и в нынешние гнёзда нечего
            k = self.with_support(s, wait[free]) if not free else None
            opts.append({'skill': s, 'sure': True, 'free': free, 'orb': n, 'support': self.h.gems.get(wait[free]) or {},
                         **({'damage': (k, k)} if k else {})})
        opts.sort(key=lambda o: o['free'] > 0)
        if opts:
            return {'verdict': 'put', 'reason': None, 'opts': opts[:1 + MORE]}
        return {'verdict': 'hold', 'reason': 'links', 'opts': []}

    # --- выбор ---

    def passes(self, o):
        """Стоит ли место ресурса: верному нужна прибавка от зоны, шагу на удачу — шанс такой прибавки от LUCK и средняя выше
        нуля; на картах — любая прибавка, что видна целым процентом, или закрытая нужда. Урон и шанс сравниваются целыми процентами, как на экране: иначе «+8%» против «крепче на 8%» вышло бы «мало»."""
        if o['sure'] and o['mid']['broke']:
            return False
        if self.h.maps:
            return whole(100 * self.gain(o)) > 0 or bool(o['sure'] and o['mid']['closed'] and o['z'] >= ONE)
        if not o['sure']:
            return whole(100 * o['p']) >= whole(100 * LUCK) and whole(100 * o['mean']) > 0
        z, mid, grow = o['z'], o['mid'], self.h.grow['damage'] or 1.0
        by, need = whole(100 * (mid['damage'] - 1)), whole(100 * (grow - 1))
        if by > 0 and need > 0:
            z = max(z, self.h.zones(1.0, mid['defence'], mid['other']) + math.log(1 + by / 100.0) / math.log(1 + need / 100.0))
        return z >= ONE - 1e-9

    def rank(self, o, luck):
        """Порядок мест, больше — раньше: сначала те, что стоят ресурса. Среди них верные — по зонам; а есть шаг на удачу (luck) —
        по прибавке целыми процентами, какой её видит игрок (у шага на удачу она средняя), при равной — по шансу. Не стоит
        ни одно — первым то, что ближе к порогу."""
        z = round(o['z'] - (SPARE if o.get('orb') else 0), 3)
        if not self.passes(o):
            return 0, z, round(o.get('mean') or 0, 4)
        return (1, whole(100 * self.gain(o)), 1.0 if o['sure'] else round(o['p'], 3)) if luck else (1, z, 0)

    def off(self, o):
        """Ждёт ли предмет замены, а средство редкое (цена правил крафта; сущность за Сферой превращения — тоже): на нём его не тратят.
        Дешёвую сферу дают и такому — как «Крафт» (Desk.over_step); на картах — всё, что зовёт окно самой вещи."""
        rare = self.scarce or _known(self.cat).get(o.get('add'), ('',))[0] == 'essence'
        return rare and not o.get('new') and o['key'] in self.d.orb_off() and not self.called(o)

    def called(self, o):
        """Зовёт ли этот ресурс окно самой вещи — на картах: порога там нет, советы вещи прежние, и последнее слово за ними."""
        return self.h.maps and not o.get('new') and any(self.res['en'] in x for x in self.d.calls(o['key']))

    def rival(self, o):
        """Сущность, которую зовёт окно синей вещи и которая даёт ей в RIVAL раз больше этого ресурса: жёлтой вещь станет один раз,
        а на картах сущности гриндятся. None — такой нет."""
        if not self.h.maps or self.res['kind'] not in ('essence', 'regal') or o['item'].get('rarity') != 'magic':
            return None
        name = next((x[0] for x in self.d.calls(o['key']) if _known(self.cat).get(x[0], ('',))[0] == 'essence'), None)
        _thing, page, st = self.core.parts(o['item'])
        rec = next((r for r in self.core.essences(o['item'], page, st) if r['essence'] == name != self.res['en']), None)
        got = self.laid(o['slot'], o['key'], o['item'], [rec]) if rec else None
        return name if got and self.gain(got) >= RIVAL * self.gain(o) else None

    def best(self, opts):
        """Места по убыванию пользы (rank) и вывод: {verdict, reason, opts}. Предмет, который «Крафт» советует заменить, — не место
        (off, а дешёвой сфере — когда «на замену» говорит окно самой вещи, going): вложенное уйдёт вместе с ним."""
        luck = any(not o['sure'] for o in opts)
        opts = one_base(sorted(opts, key=lambda o: self.rank(o, luck) + (-KEPT.get(o['item'].get('rarity'), 3),), reverse=True))
        keep, off = [o for o in opts if not self.off(o)], [o for o in opts if self.off(o)]
        good, gone, weak = [], [o for o in off if self.passes(o)], []
        for o in keep:
            if len(good) > MORE or not self.passes(o):
                break
            # окно самой вещи дольше считать — спрашивают только о местах, что назовут; о своём месте мера не спрашивает
            ask = self.only is None and not o.get('new')
            if ask and self.d.going(o['key']):
                gone.append(o)
                continue
            rival = self.rival(o) if ask else None
            (weak if rival else good).append(dict(o, rival=rival) if rival else o)
        if good:
            return {'verdict': 'put', 'reason': None, 'opts': good}
        if gone or weak:
            o = (weak or gone)[0]
            if not weak and self.h.maps:            # окно самой вещи зовёт другое — его и называют
                o = dict(o, rival=next((x[-1] for x in self.d.calls(o['key'])), None))
            return {'verdict': 'hold', 'reason': 'rival' if o.get('rival') else 'off', 'opts': [o]}
        good = [o for o in keep if self.called(o)] if self.only is None else []
        if good:
            return {'verdict': 'put', 'reason': None, 'opts': good[:1 + MORE]}
        # что-то надетое или камень останется без своего атрибута: прибавка есть, а сказать надо о нём
        broke = [o for o in keep if o['sure'] and o['mid']['broke'] and self.gain_of(o['mid']) > 0]
        if broke:
            return {'verdict': 'hold', 'reason': 'lack', 'opts': [dict(broke[0], lack=broke[0]['mid']['broke'])]}
        # верная прибавка меньше процента на картах — всё равно что никакой
        some = [o for o in keep + off if (o['z'] > SOME and not self.h.maps if o['sure'] else o['some'])]
        worse = [o for o in some if not o['sure'] and whole(100 * o['mean']) < 0]      # в среднем только ухудшит
        if some:
            return {'verdict': 'hold', 'reason': 'small', 'opts': [o for o in some if o not in worse][:2] or worse[:1]}
        return {'verdict': 'hold', 'reason': 'useless' if opts else self.lack, 'opts': []}


def one_base(opts):
    """Места opts (лучшие первыми), где новая белая база названа раз: она одна, какое бы из двух колец ни сменила."""
    out, seen = [], set()
    for o in opts:
        base = o['item'].get('base_en') if o.get('new') else None
        if base is None or base not in seen:
            out.append(o)
        seen.add(base)
    return out


def best_of(outs, draws):
    """Средняя прибавка лучшего из draws случайных исходов [(вес, зон, прибавка)] — лучший по зонам."""
    total, below, mean = sum(o[0] for o in outs), 0.0, 0.0
    for w, _z, g in sorted(outs, key=lambda o: o[1]):
        upto = below + w / total
        mean += g * (upto ** draws - below ** draws)
        below = upto
    return mean


# --- слова ответа ----------------------------------------------------------------------------------------------------

def whole(x):
    """Число целым, как его видит игрок: половина — от нуля."""
    return int(math.floor(abs(x) + 0.5)) * (-1 if x < 0 else 1)


def span(lo, hi, unit='%'):
    """Прибавка диапазоном: «+15–23%», «+6%», «−3%», «0%»."""
    lo, hi = (whole(x) for x in sorted((lo, hi)))
    text = '%+d' % lo if lo or lo != hi else '0'
    return (text if lo == hi else '%s–%d' % (text, hi)).replace('-', '−') + unit


class Words:
    """Ответ Invest словами окна: {verdict, why, rows: [{icon, title, sub, add, value, note, sure}]} — тексты программы (tr),
    названия — из игры, на языке страницы."""

    def __init__(self, inv):
        self.i, self.h, self.d = inv, inv.h, inv.d
        self.lang, self.game, self.cat = inv.d.lang, inv.d.game, inv.cat

    def page(self, ans):
        """Окно ответа ans (Invest.answer); первая строка — лучшее место, остальные — «или»."""
        if uncounted(self.h, ans):
            both = [self.game.name(en) for en in self.i.res.get('both') or ()]
            return {'verdict': 'uncounted', 'rows': [],
                    'why': tr('так называются несколько ресурсов: %s — какой это, по копии не видно') % i18n.join(', ', both) if both
                    else tr('что даст этот ресурс, программа не считает')}
        rows = [self.skill_row(o) if o.get('skill') else self.item_row(o) for o in ans['opts']]
        if self.i.res['kind'] == 'rune' and any(r['add'] for r in rows):
            # строку «или» без добавки читают «и там то же, что в первой»: где ни сферы, ни замены не нужно, так и сказано
            for r in rows[1:]:
                r['sub'] = r['sub'] if r['add'] else i18n.join(' · ', [r['sub'], tr('гнездо пусто##предмета')])
        return {'verdict': ans['verdict'], 'why': self.why(ans), 'rows': rows}

    # --- места ---

    def item_row(self, o):
        item, slot = o['item'], self.d.place_name(o['slot'], o['key'])
        base = basepick.name_on(self.cat, self.lang, item) or item.get('base_en') or item.get('base')
        own = item.get('rarity') in ('rare', 'unique') and not o.get('new') and item.get('name')
        sub, twin = tr('%s · новая белая база') % slot if o.get('new') else slot, self.twin(o)
        row = {'icon': self.d.base_icon(basepick.of_item(self.cat, item)), 'title': i18n.Raw(item['name']) if own else base,
               'sub': i18n.join(' · ', [sub, twin]) if twin else sub, 'add': None, 'sure': o['sure']}
        adds = [o['add']] if o.get('add') else [self.i.rule['items']['socket']] if o.get('orb') else []
        if adds:
            row['add'] = {'icon': self.d.res_icon(adds[0]), 'name': '+ ' + self.game.name(adds[0])}
        elif o.get('instead'):
            row['add'] = {'icon': self.d.res_icon(o['instead']), 'name': i18n.join(' ', [tr('вместо'), self.game.name(o['instead'])])}
        row['value'] = self.worth(o) if o['sure'] else craftdesk.estimated(craftdesk.pct_words(o['p']) or '0%', o.get('est'))
        row['note'] = self.note(o) or tr('наверняка')
        row['mean'] = None if o['sure'] else span(100 * o['mean'], 100 * o['mean'])        # строке «или»: чем места сравнили
        return row

    def twin(self, o):
        """Чем новая белая база места o отличается от одноимённых, что дали бы герою другое («+20–25% к сопротивлению холоду»,
        Desk.twin_words). None — таких нет."""
        base = basepick.of_item(self.d.cat, o['item']) if o.get('new') else None
        if base is None:
            return None
        zones = lambda white: self.h.effect(o['slot'], o['key'], white, self.h.item_at(o['key']))['zones']         # noqa: E731
        rest = [b for b in self.d.drops_at((self.d.slot_base(o['slot']) or {}).get('bases'), self.d.ilvl) if b['name'] == base['name']
                and b is not base and abs(zones(self.d.white_of(b)) - zones(o['item'])) > SOME]
        return (self.d.twin_words([base], rest) or (None, None))[1] if rest else None

    def note(self, o):
        """Под прибавкой: у качества — от какого до какого она (сколько даёт один камень, игра не пишет), у шага на удачу —
        средняя. None — сказать нечего: прибавка верная."""
        if 'quality' in o:
            return tr('качество %d → %d%%') % (o['quality'], MAX_QUALITY)
        return None if o['sure'] else tr('в среднем %s') % span(100 * o['mean'], 100 * o['mean'])

    def parts(self, eff):
        """Из чего прибавка исхода, в зонах: {damage, defence, other}."""
        z = self.h.zones
        return {'damage': z(eff['damage'], 1.0), 'defence': z(1.0, eff['defence']), 'other': z(1.0, 1.0, eff['other'])}

    def worth(self, o):
        """Прибавка верного места: «урон +15–23%», а защите и прочему — перемена своего числа героя («молния +14%»); первой — нужда,
        которую шаг закрывает: стоит он своего из-за неё («сила +6 · здоровье +12»)."""
        got, closed = self.parts(o['mid']), o['mid']['closed']
        if got['damage'] >= max(got['defence'], got['other']) and got['damage'] > 0:
            return tr('урон %s') % span(100 * (o['lo']['damage'] - 1), 100 * (o['hi']['damage'] - 1))
        rows, now = [], self.h.now
        have = lambda t, sid: min(t.get(sid) or 0, t.caps[sid]) if t.caps.get(sid) is not None else t.get(sid) or 0        # noqa: E731
        for sid, st in self.d.table.items():
            lo, mid, hi = (have(e['tot'], sid) - have(now, sid) for e in (o['lo'], o['mid'], o['hi']))
            if mid > 0 and (sid in DEFENCE or sid in closed or sid in self.d.core.want_of(o['slot'])):
                rows.append(((sid in closed, self.weight(sid, mid)), sid, lo, hi, '%' if st.get('unit') == '%' else ''))
        rows.sort(key=lambda r: r[0], reverse=True)
        return i18n.join(' · ', [i18n.beside(self.d.say(sid, True), span(lo, hi, unit)) for _w, sid, lo, hi, unit in rows[:2]])

    def weight(self, sid, by):
        """Сколько зон даёт одна эта прибавка числа героя — порядок названных статов."""
        if sid in DEFENCE:
            tot = dict(self.h.now)
            tot[sid] = (tot.get(sid) or 0) + by
            return self.h.zones(1.0, self.h.defence(tot))
        return 0.5

    def skill_name(self, s):
        """Имя умения на языке страницы — из данных игры; у камня с монстром — название из плана, как на его плитке: «Призрак:
        Заряженный подвижник (Spectre: Powered Zealot)»."""
        if not with_monster(s['gem']):
            return self.game.name(s['gem']['name'])
        return i18n.Raw(s['title'] if self.lang == i18n.SOURCE else _titles(self.cat, self.lang).of(s['title']))

    def skill_icon(self, s):
        """Картинка умения — та же, что на его плитке. О камне с монстром каталог знает общую картинку шаблона («Spectre:
        {0}»), а плитка берёт картинку самого монстра — файл по его английскому названию; такого файла нет — остаётся общая."""
        icon = s['gem'].get('icon')
        if with_monster(s['gem']):
            own = 'skill-' + re.sub(r'[^a-z0-9]+', '-', heroinput.english(s['title']).lower()).strip('-')
            icon = own if own in self.d.icons else icon
        return icon if icon in self.d.icons else None

    def skill_row(self, o):
        s = o['skill']
        name = self.skill_name(s)
        local, en = split_name(name)
        step = '' if not o.get('to') else '%d\u00a0→\u00a0%d' % (s['level'], o['to']) if s['have'] else tr('новое · %d уровень') % o['to']
        row = {'icon': self.skill_icon(s), 'title': local, 'name': name, 'add': None, 'sure': True,
               'sub': i18n.join(' · ', [x for x in (en, step) if x]), 'step': step, 'line': None, 'value': '', 'note': ''}
        sup = o.get('support')
        if sup:
            icon = sup.get('icon')
            row['add'] = {'icon': icon if icon in self.d.icons else None, 'name': '+ ' + self.game.name(sup['name'])}
        if o.get('damage'):
            row.update(value=tr('урон %s') % span(*[100 * x for x in o['damage']]), note=tr('наверняка'))
        elif o.get('grows'):
            text, a, b = o['grows']
            row['line'] = i18n.Raw(text.replace('@', ' ').replace('#', '%s → %s' % (self.number(a), self.number(b)), 1))
            if '#%' not in text and min(a, b) >= 10:
                row.update(value=span(100 * (b / a - 1), 100 * (b / a - 1)), note=tr('наверняка'))
        return row

    @staticmethod
    def number(x):
        """Число строки игры: целое или с одним знаком — на языке страницы («2,6»)."""
        whole, frac = ('%.1f' % x).split('.')
        return whole if frac == '0' else tr('{0},{1}##д').format(whole, frac)

    # --- почему ---

    def why(self, ans):
        """Строка причины под именем ресурса; None — и без неё всё видно."""
        reason, opts = ans['reason'], ans['opts']
        fixed = {'annul': tr('снимет случайное свойство, взамен ничего не даст'), 'unseen': tr('надетое не запомнено'),
                 'misfit': tr('ничего нужного надетому не даст'),
                 'magic': tr('нужен синий предмет: из надетых не подходит ни один'),
                 'rare': tr('нужен жёлтый предмет: из надетых не подходит ни один'),
                 'full': tr('нужен жёлтый предмет со свободным местом: из надетых такого нет'),
                 'bone': tr('нужен жёлтый предмет со свободным местом и без очернённого свойства: из надетых такого нет'),
                 'short': craftdesk.unseen(worn=True),
                 'level': tr('предмет с этим свойством герою ещё не по уровню'),
                 'socket': tr('гнёзд у надетого уже предел'), 'rune': tr('в надетое не вставить'),
                 'quality': tr('качество надетого уже полное'), 'useless': tr('ничего нужного надетому не даст'),
                 'levels': tr('умения плана уже такого уровня или выше'),
                 'none': tr('в плане сейчас нет умения под такой камень'), 'supports': tr('камни поддержки плана этого уровня уже стоят'),
                 'sockets': tr('у умений плана нет свободного гнезда'), 'links': tr('умениям плана гнёзд хватает')}
        if reason in fixed:
            return fixed[reason]
        if reason == 'off':
            return tr('%s лучше заменить: вложенное уйдёт вместе с ним') % self.item_row(opts[0])['title']
        if reason == 'rival':
            return tr('%s: лучше %s') % (self.item_row(opts[0])['title'], self.game.name(opts[0]['rival']))
        if reason == 'hero':
            return tr('герою нужен %d уровень') % ans['need']
        if reason == 'spirit':
            return tr('не хватает духа: умению нужно %d') % ans['need']
        if reason in ('next', 'lack'):
            return self.gem_why(opts)
        if ans['verdict'] == 'put':
            return self.loss(opts[0]) or self.put_why(opts[0]) if not opts[0].get('skill') else None
        return self.small_why(opts[0]) if opts else None

    def gem_why(self, opts):
        """Камню порога нет: старший начнёт падать скоро. А уровню, которому мало атрибута героя, — сколько его нужно."""
        lack = opts[0].get('lack')
        if lack:
            return tr('может не хватить: %s') % i18n.join(', ', [i18n.beside(self.d.say(a, True), '%d' % v) for a, v in lack.items()])
        table = ((self.cat.get('rules') or {}).get('uncut') or {}).get(self.i.res['arg']) or {}
        n = self.i.res['level']
        zone = table.get(str(n + 1))
        if zone and zone > self.h.zone:
            return tr('камень %d уровня падает с зоны %d — держать незачем') % (n + 1, zone)
        return None

    def loss(self, o):
        """Что вставка снижает — строкой игры («-10% к максимуму сопротивлений всем стихиям»); None — ничего."""
        body = self.d._rune_body(self.i.res['en'], o['item']) if self.i.res['kind'] == 'rune' else None
        vals, pos, out = (body or {}).get('vals') or (), 0, []
        for key in body.get('lines') or () if vals else ():
            got = vals[pos:pos + len(key.split())]
            pos += len(got)
            if len(got) == 1 and got[0] < 0:
                out.append(itemstats.game_line(self.cat, key, got[0], self.lang))
        return i18n.Raw(' · '.join(x for x in out if x)) if any(out) else None

    def put_why(self, o):
        """У защиты — босс впереди, чьи удары ослабнут сильнее всего; у закрытой нужды — предел, до которого она дошла."""
        if not o['sure']:
            return None
        got = self.parts(o['mid'])
        if got['defence'] <= got['damage']:
            return None
        was, now = self.h.blows(self.h.now), self.h.blows(o['mid']['tot'])
        cuts = sorted(((1 - now[k] / was[k], k) for k in now if was.get(k)), reverse=True)
        if cuts and cuts[0][0] >= 0.05 and (len(cuts) == 1 or cuts[0][0] - cuts[-1][0] > 0.02):
            name = next(n for k, _level, n in self.h.ahead if k == cuts[0][1])
            return tr('впереди %s: его удары станут слабее на %d%%') % (name, whole(100 * cuts[0][0]))
        if o['mid']['closed']:
            sid = o['mid']['closed'][0]
            if sid in self.h.asked:
                return tr('%s: нужно %d, у героя %s') % (self.d.say(sid, True), self.h.asked[sid], self.number(self.h.now[sid]))
            return tr('%s — до предела') % i18n.beside(self.d.say(sid, True), '%d%%' % self.h.caps[sid])
        return None

    def small_why(self, o):
        """Почему не тратить: прибавка меньше одной зоны."""
        if not o['sure']:
            if self.h.maps or whole(100 * o['p']) >= whole(100 * LUCK):
                return tr('мало: в среднем прибавки нет')
            return tr('мало: заметно усилит с шансом %s, стоит от %s') % (craftdesk.pct_words(o['p']) or '0%', '%d%%' % whole(100 * LUCK))
        got = self.parts(o['mid'])
        if got['damage'] >= max(got['defence'], got['other']):
            return tr('мало: монстры следующей зоны крепче на %d%%') % whole(100 * (self.h.grow['damage'] - 1))
        if got['defence'] >= got['other']:
            sid = self.unbitten(o['mid']['tot'])
            if sid:
                return tr('мало: боссы впереди почти не бьют этим: %s') % self.d.say(sid, True)
            return tr('мало: монстры следующей зоны бьют сильнее на %d%%') % whole(100 * (self.h.grow['defence'] - 1))
        return tr('мало: меньше половины лучшего свойства')

    def unbitten(self, tot):
        """Сопротивление, которое выросло, а удары боссов впереди от него почти не слабеют; None — такого нет."""
        up = [s for s in DEFENCE if s.startswith('res_') and (tot.get(s) or 0) > (self.h.now.get(s) or 0)]
        was, now = self.h.blows(self.h.now), self.h.blows(tot)
        if len(up) != 1 or not was or any(1 - now[k] / was[k] > 0.02 for k in was if was[k]):
            return None
        return up[0]


def split_name(name):
    """«Удар гадюки (Viper Strike)» -> (Удар гадюки, Viper Strike); без скобок — (название, '')."""
    text = str(name)
    if text.endswith(')') and ' (' in text:
        local, en = text[:-1].rsplit(' (', 1)
        return i18n.Raw(local), i18n.Raw(en)
    return name, ''


def title_of(game, res):
    """Название ресурса в шапке окна: «Сфера царей (Regal Orb)», у неогранённого камня — уровень сразу за словом:
    «Неогранённый камень умения 9 (Uncut Skill Gem)»."""
    if not res['en']:
        return i18n.Raw(res['name'])
    name = game.name(res['en'])
    if not res.get('level') or game.lang == 'en':
        return name
    local, _en = str(name)[:-len(' (%s)' % res['en'])] if str(name).endswith(' (%s)' % res['en']) else str(name), res['en']
    bare = lambda x: basepick.spaced(basepick.RE_STEP.sub('', x))        # noqa: E731
    return i18n.Raw('%s %d (%s)' % (bare(local), res['level'], bare(res['en'])))


def light(game, icons, res):
    """Ответ без счёта — шапкой: название и картинка (страница показывает её, пока ответ считается)."""
    return {'at': res.get('at'), 'name': title_of(game, res), 'icon': icon_of(game.cat, icons, res)}


def icon_of(cat, icons, res):
    """Картинка ресурса из каталога (craft.icons; сферы златокузнеца — rules.gemSockets.icons); None — файла нет."""
    rec = ((cat.get('craft') or {}).get('icons') or {}).get(res.get('en'))
    if not rec and res['kind'] == 'links':
        rec = (((cat.get('rules') or {}).get('gemSockets') or {}).get('icons') or {}).get(str(res['arg']))
    icon = (rec or {}).get('icon')
    return icon if icon in icons else None


def uncounted(h, ans):
    """Не посчитать ли, что даст ресурс: так не считаем вовсе, или прибавки не видно, а урона героя программа не знает."""
    return ans is None or ans['reason'] == 'useless' and h.damage0 <= 0


class Measure:
    """Мера ответа F2 о ресурсе — для советов «Крафта» надетому (Desk.weighed): одна клавиша не должна звать вложить то, на что
    сама же отвечает «не тратить», и говорить «не вкладывать» о вещи, в которую сама зовёт ресурс. Живёт состояние."""

    # чем улучшают надетое, по очереди: верное — первым (шаг на удачу зоны наверняка не даст), качество — когда крафту дать
    # нечего, Сфера хаоса — последней: она может и ухудшить
    ORDER = (('rune', 'essence'), ('quality',), ('transmute', 'alchemy', 'augment', 'regal', 'exalt', 'bone'), ('chaos',))

    def __init__(self, h):
        self.h, self.known, self.memo = h, _known(h.cat), {}

    def ask(self, key, name, then=None):
        """Ответ о ресурсе name (английское название) на одном месте key: (Invest, что он ответил); then — как у Invest."""
        kind, arg = self.known[name]
        inv = Invest(self.h, {'en': name, 'name': name, 'kind': kind, 'arg': arg, 'level': None}, only=key, then=then)
        return inv, inv.answer()

    def small(self, key, *names, then=None):
        """Почему средство шага (names — английские названия) не стоит тратить на надетое места key: причина словами ответа о самом
        ресурсе; None — стоит, или программа этого не считает (предзнаменование, эмоция; прибавки не видно, а урона героя
        программа не знает). then — сущность, которую ядро зовёт за Сферой превращения: судят эту пару."""
        at = (key,) + names + (then,)
        if at not in self.memo:
            self.memo[at] = None
            if names and all(n in self.known for n in names):
                # Сфера астромантии с руной: что даст, решает руна
                inv, got = self.ask(key, names[-1 if self.known[names[-1]][0] == 'rune' else 0], then)
                if got and got['reason'] in ('small', 'useless', 'off', 'lack') and not uncounted(self.h, got):
                    self.memo[at] = Words(inv).why(got)
        return self.memo[at]

    def best(self, key):
        """Лучшее для надетого места key из того, что падает герою сейчас: (шаг «Крафта», None) — оно стоит своего; (шаг, почему
        мало) — не стоит ничего, это — самое сильное; None — ничто ничего не даст."""
        if key not in self.memo:
            self.memo[key] = self._best(key)
        return self.memo[key]

    def _best(self, key):
        weak = None
        for kinds in self.ORDER:
            top = None
            for name, (kind, _arg) in self.known.items():
                if kind not in kinds or not (self.h.d.insert_falls if kind == 'rune' else self.h.d.falls)(name):
                    continue
                inv, got = self.ask(key, name)
                if not got or not got['opts'] or got['reason'] not in (None, 'small'):
                    continue
                o = got['opts'][0]
                x = ((o['sure'],) + inv.rank(o, not o['sure']), inv, got)
                if got['verdict'] == 'put':
                    top = x if top is None or x[0] > top[0] else top
                elif (o['sure'] or whole(100 * o['mean']) > 0) and (weak is None or x[0] > weak[0]):
                    weak = x            # что в среднем только ухудшит, самым сильным не называют
            if top:
                return self.step(*top[1:]), None
        return (self.step(*weak[1:]), Words(weak[1]).why(weak[2])) if weak else None

    def step(self, inv, got):
        """Первое место ответа got — шагом «Крафта» (Desk.step_row, pre_answer), теми же словами: средство, что оно даст, шанс."""
        o, w, sure = got['opts'][0], Words(inv), got['opts'][0]['sure']
        out = {'act': inv.res['kind'], 'side': None, 'sure': sure, 'p': 1.0 if sure else o['p'], 'est': o.get('est'),
               'uses': ([inv.rule['items']['socket']] if o.get('orb') else []) + [inv.res['en']]
               + ([o['add']] if inv.res['kind'] == 'transmute' and o.get('add') else []), 'mod': o.get('rec'), 'how': 'crafted',
               'label': (w.worth(o) if sure else '') or tr('заметно усилит'),
               'note': w.note(o) or (w.put_why(o) if got['verdict'] == 'put' else None)}
        if o.get('instead'):
            out.update(over=o['instead'], price=self.price(w, o))
        return out

    def price(self, w, o):
        """Что герой потеряет, когда вставка встанет на место другой: урон и статы плана — «было → станет». None — ничего."""
        h, tot = self.h, o['mid']['tot']
        have = lambda s, t: min(t.get(s) or 0, t.caps[s]) if t.caps.get(s) is not None else t.get(s) or 0        # noqa: E731
        by = 100 * (o['mid']['damage'] - 1)
        lost = [(s, have(s, h.now), have(s, tot)) for s in dict.fromkeys(DEFENCE + tuple(h.d.core.want_of(o['slot'])))]
        words = [tr('урон %s') % span(by, by) if whole(by) < 0 else None, h.d.price_words([x for x in lost if x[2] < x[1]])]
        return i18n.join(' · ', [x for x in words if x]) or None


def measure(desk, hin=None, ahead=(), ci=False):
    """Мера советов «Крафта» надетому (Measure) или None — порога нет и советы прежние: на картах валюту можно нагриндить, а без
    таблицы роста монстров мерить нечем."""
    if (desk.ilvl or 0) >= craftplan.MAPS_FROM:
        return None
    h = Hero(desk, hin, ahead, ci)
    return Measure(h) if h.grow['damage'] and h.grow['defence'] else None


def answer(desk, res, view=None, hin=None, ahead=(), ci=False):
    """Ответ F2 на ресурс для страницы: light и слова (Words.page). Герой, чьего уровня или итогов программа не знает, — без
    ответа (verdict uncounted)."""
    out = light(desk.game, desk.icons, res)
    inv = Invest(Hero(desk, hin, ahead, ci), res, view)
    out.update(Words(inv).page(inv.answer()))
    return out
