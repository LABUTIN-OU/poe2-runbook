# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Куда вложить ресурс: ответ на копию сферы, сущности, руны или неогранённого камня («крафт от обратного»).

Игрок держит ресурс и спрашивает, когда он герою нужен (слова приняты автором 30.12.2026): сейчас — «вложить» и куда (put); позже — и чего он ждёт
(hold: синюю вещь, уровень героя, другую вещь — Invest.timed, elsewhere); в этом забеге не нужен вовсе (needless); или что он даст, программа не
считает (uncounted). Места — только то, что у героя есть:
ресурсу предметов — надетое, ресурсу умений — умения плана. Один ресурс идёт либо в предметы, либо в умения, поэтому
сравнивать предмет с умением не приходится.

Мера прибавки — зона. Монстры следующего уровня зоны крепче и бьют сильнее (таблица уровней игры, damage.json.gz: life и
damage); прибавка меньше этого пропадёт к следующей же зоне:

    зон = ln(урон станет / сейчас) / ln(рост здоровья монстров) + ln(защита станет / сейчас) / ln(рост их урона)

Урон — счёт herodamage по тому же входу, что у времени боя, и атаки оружием (weapondmg), которых время боя не считает.
Защита — во сколько раз меньше герой теряет от ударов боссов плана впереди (bossdanger) и обычных монстров зоны (toughness: тот
же счёт, что у сравнения вещей), поровну; уклонение и отклонение спасают от всех ударов, кроме ударов с красной вспышкой (RED).
Статы плана, которых ни урон, ни защита не знают (дух, скорость, мана), меряются долей лучшего аффикса: BEST зон за целый.

Верный шаг (сущность, руна) стоит ресурса от одной зоны, шаг на удачу (Сфера царей) — когда прибавка в зону и больше
выпадает с шансом от LUCK. Порог — для кампании: на картах валюту можно нагриндить, там верный шаг стоит любой видимой прибавки
(от 1%), а шаг на удачу меряют планкой крафта, как в окне самой вещи: заметная прибавка — от herostats.WON процентов к итогу героя.
Неогранённый камень меряют тем же итогом: на сколько сильнее герой с этим уровнем умения, а не само умение. Порога у камней нет (решено с
автором 22.12.2026): другого применения у камня нет, а старше падает через несколько уровней зоны, и держать младший незачем. Стоит любая
прибавка, хоть десятая процента; не прибавит ничего — не нужен.
Берегут камень для умения, которое план ставит следующим шагом (next_step), и камень, с которым умению не хватит духа. Чего программа не считает
(Божественная сфера, жидкие эмоции), о том она так и говорит. Предзнаменование — часть чужого шага: ответ называет вещь, чьё окно его
просит, и сам шаг (do_omen).
"""
import collections
import itertools
import math
import random
import re

import attrneed
import basepick
import bossdanger
import craftcore
import craftdesk
import craftplan
import flaskplaces
import gamedata
import hands
import herodamage
import heroinput
import heromodel
import herostats
import i18n
import insertwhere
import itemcopy
import itemstats
import jewels
import limits as steplimits
import places
import runeset
import seek
import sockets
import toughness
import wearcheck
import weapondmg
from i18n import tr

LUCK = 0.20             # шаг на удачу: с такого шанса заметной прибавки ресурс стоит тратить (решено с автором 22.12.2026)
ONE = 1.0               # заметная прибавка, зон
SOME = 0.005            # меньше этого — прибавки нет вовсе, зон
LEAST = 0.01            # ради меньшей прибавки вставку в особом месте не ищут (Measure.inserts)
JEWEL = 0.2             # самоцвет: строка даёт около процента итога героя, поэтому его планка крафта впятеро мельче
RIVAL = 1.5             # правило игрока: другое решение берут, когда оно в полтора раза сильнее
BEST = 2.0              # сколько зон стоит целый лучший аффикс стата, которого не знают ни урон, ни защита
WISHED = 10.0           # а строка того, что автор плана ищет на месте (seek.py), — как десять таких: его слово выше расчёта
LOST = 1e-6             # предмет, что теряет искомое, обращает множитель героя в ноль: меньше этого на него не делят (Invest.by_zones)
AHEAD = bossdanger.AHEAD        # боссы плана впереди: уровень боя от уровня зоны − 1 до + 6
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
DEFENCE = toughness.STATS
# числа защиты счёта Path of Building (pobcount.GUARD) — статами героя
GUARDED = {'Life': 'life', 'EnergyShield': 'es', 'Evasion': toughness.EVASION, 'Armour': toughness.ARMOUR, 'Ward': 'ward', 'BlockChance': toughness.BLOCK,
           'FireResistTotal': 'res_fire', 'ColdResistTotal': 'res_cold', 'LightningResistTotal': 'res_lightning', 'ChaosResistTotal': 'res_chaos'}
# ответы Measure.inserts между состояниями: (подпись Desk.memo_sig, есть ли счёт урона, место) -> (шаг, что искать). Ведёт прогрев, окно берёт готовое
_INSERTS = {}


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


# Камень с монстром игра делает из своего камня («…transforming this gem to instead allow you to summon…», описания умений игры):
# уровень и гнёзда остаются, второго неогранённого камня ему не нужно
MADE_OF = {'SkillGemSummonBeast': 'SkillGemTameBeast', 'SkillGemSummonSpectre': 'SkillGemBindSpectre'}
GRANTED = ('fromItem', 'fromNode', 'grantedBy')         # умение даёт предмет или узел: своего камня у него нет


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


def _omens(cat):
    """Английские названия предзнаменований, с которыми «Крафт» делает шаги (его правила: omens и liegeOmens). Среди _known их нет: сами они
    ничего не дают, ответ о них — чей шаг их просит (Invest.do_omen)."""
    rule = ((cat or {}).get('craft') or {}).get('rules') or {}
    out = {x for v in (rule.get('omens') or {}).values() for x in (v.values() if isinstance(v, dict) else [v]) if isinstance(x, str)}
    return out | set((rule.get('liegeOmens') or {}).get('names') or ())


def kind_of(cat, en):
    """(Вид ресурса en, что ещё): каким ответом его судит Invest; other — программа его действия не знает."""
    import catalyst
    return _known(cat).get(en) or ('omen' if en in _omens(cat) else 'emotion' if en in (cat.get('emotions') or {}) else 'catalyst' if en in catalyst.KINDS else 'flask' if en == flaskplaces.BAUBLE else 'other', None)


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
    kind, arg = kind_of(cat, en)
    out = {'en': en, 'name': name, 'kind': kind, 'arg': arg, 'level': None, 'cls': item['cls_id'], 'at': item.get('at')}
    if len(mine) > 1:
        out['both'] = mine
    if item['cls_id'] in UNCUT:
        said = basepick.RE_STEP.findall(en or name)
        out.update(kind='uncut', arg=UNCUT[item['cls_id']], level=int(said[-1]) if said else None)
    return out


# --- герой: что станет, если -----------------------------------------------------------------------------------------

def level_lines(gear):
    """Строки надетого, что дают уровни умений («+N к уровню …»): {код игры: число} — остальных уровень камня не читает."""
    return {sid: v for sid, v in gear.items() if heroinput.RE_LEVEL.search(sid)}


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
        self._src, self._old, self._hands, self._levels = {}, {}, None, None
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
        камня вместо нынешнего; None — такого умения у героя больше нет}, supports — {камень: его камни поддержки вместо нынешних}."""
        out = []
        if self._levels is None:
            self._levels = level_lines(self.hin['gear'])
        then = level_lines(gear)
        for s in self.hin['skills']:
            tags = (self.gems.get(s['gem']) or {}).get('tags')
            add = heroinput.level_bonus(then, tags)[0] - heroinput.level_bonus(self._levels, tags)[0]
            if levels and s['gem'] in levels:
                if levels[s['gem']] is None:
                    continue
                add += levels[s['gem']] - own_level(s)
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

    def unseen(self):
        """Камни, чьих приспешников счёт не видит (herodamage.hero_sources): с ними он не знает, чем герой бьёт больше всего."""
        return herodamage.hero_sources(self.data, self.gems, self.hin['skills'], 'low')[1]['unseen'] if self.data and self.hin else []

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
        mods = {sid: v for sid, v in mods.items() if sid in herodamage.MODS}     # других строк счёт источника не читает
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


def own_level(s):
    """Уровень умения s героя (heroinput.skills_of) без строк «+N к уровню …»: камня, предмета или Восхождения."""
    return (s.get('levels') or {}).get('own') or s['level']


class Totals(dict):
    """Итоги героя с новым предметом: {стат: число}; caps — пределы с ним же: максимум сопротивлений предмет тоже меняет."""

    def __init__(self, tot, caps):
        super().__init__(tot)
        self.caps = caps


class Hero(Damage):
    """Герой глазами вопроса «что станет, если»: урон, защита и зоны при другом предмете на месте или другом уровне камня.

    Урон с другим предметом меряет тот же счёт, что строку «Урон героя» окна сравнения (meter: geardmg.Meter у Desk, считает
    Path of Building); героя он не открыл или о месте не судит — прежний (Damage). Уровни камней меряет прежний.

    desk — «Верстак» на нынешнее состояние (craftdesk.Desk: надетое, итоги героя, ядро), hin — вход счёта урона
    (heroinput.hero_input; None — урона не считаем), ahead — боссы плана впереди [(ключ, уровень боя, имя)], ci — взят ли
    «Иммунитет к хаосу»."""

    def __init__(self, desk, hin=None, ahead=(), ci=False):
        self.d, self.ci = desk, ci
        self._lent, self._ways = None, {}       # что дают надетые предметы ({место: {умение: уровень}}, given) и ответы lifts
        self.now, self.caps = desk.totals()
        self.now = Totals(self.now, self.caps)
        self.maps = (desk.ilvl or 0) >= craftplan.MAPS_FROM         # кампания пройдена: порога зоны нет
        super().__init__(desk.cat, hin, desk.worn, desk.keys, desk.ilvl, self.now.get('dex'))
        table = self.levels
        self.grow = {k: table[col][self.zone] / table[col][self.zone - 1] if table.get(col) else None
                     for k, col in (('damage', 'life'), ('defence', 'damage'))}
        self.bosses = bossdanger.load(self.cat)
        self.ahead = [(key, level, name) for key, level, name in ahead or ()
                      if self.bosses is not None and self.zone + AHEAD[0] <= level <= self.zone + AHEAD[1]]
        self.strikes = self._strikes()
        # живучесть против монстра зоны и боссов впереди — тот же счёт, что у сравнения вещей: и удары боссов те же (server: _foes)
        armour, foes = self.d.table.get(toughness.ARMOUR), (desk.hero or {}).get('foes')
        if foes is None and self.strikes:
            foes = toughness.Foes(self.bosses.crit, bossdanger.felt(self.bosses, self.strikes, bossdanger.hero_of(self.now, self.caps, ci=ci)))
        zone = self.zone        # не self.zone: функция держала бы самого героя, а он — её
        self.firm = toughness.Toughness(table['accuracy'][zone - 1], lambda v: (
            herostats.hit_reduction(armour, v, zone) or 0) / 100.0, zone, foes) if table.get('accuracy') else None
        self.at0 = self._at(self.now)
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
        meter = (desk.hero or {}).get('meter')
        self.meter = meter if meter is not None and meter.dmg.whole and meter.dmg.damage0 > 0 else None
        self._rest = {}
        self.counted = self._counted()
        self.rolled = {}        # исходы случайных свойств (Invest.rolled): {предмет и свойство: (зон, прибавка)}
        self.idle = {}          # герой без предмета (Invest.off_hero): {место: (зон, прибавка)}
        self._known = None      # какую долю урона героя у счёта окна дают умения, что считает и прежний (raised_before)

    # --- итоги ---

    def totals(self, key, new):
        """Итоги героя с предметом new на месте key (Desk.totals): с ним и атрибуты, и то, что они дают, — здоровье от силы, мана от
        интеллекта."""
        return Totals(*self.d.totals({key: new}))

    # --- урон ---

    @property
    def hurts(self):
        """Знает ли программа урон этого героя — тем или другим счётом."""
        return self.meter is not None or self.damage0 > 0

    @property
    def priced(self):
        """Посчитан ли урон героя тем счётом, каким судит окно вещи (Desk.weighs). Прежний счёт (hurts) видит не всех: урон приручённых зверей —
        нет, а хуже ли станет вещь без строки урона, по нему не сказать."""
        return self.d.weighs()

    def judges(self, slot, key, new):
        """Меряет ли урон с предметом new на месте key счёт окна сравнения (geardmg.Meter.judges); нет — прежний."""
        if self.meter is None:
            return False
        return self.meter.judges(key, *((x or {}).get('cls_id') for x in (self.item_at(key), new)), self.d.core._awaited(slot, None) if slot else ())

    def beside(self, key):
        """Что на прочих местах надето не то, что у счёта окна (geardmg.Meter.rest)."""
        if key not in self._rest:
            self._rest[key] = self.meter.rest(key, self.d.worn, self.d.keys.values())[0]
        return self._rest[key]

    def times(self, slot, key, new, tot, quick=True):
        """Во сколько раз другой урон у героя с предметом new на месте key; tot — итоги героя с ним, quick — хватит таблицы цен."""
        if self.judges(slot, key, new):
            pair = [self.meter.dps(key, x, rest=self.beside(key), quick=quick) for x in (self.item_at(key), new)]
            if None not in pair:
                sure = self.meter.sure(*pair)       # None — решает, как часто сработают чары предметов: ни прибавки, ни потери
                return self.meter.times(*sure[:2]) if sure else 1.0
        if not self.damage0 > 0 or (self._stats(key, new) == self._stats(key, self.item_at(key), True) and tot.get('dex') == self.now.get('dex')
                                    and key not in (self.d.keys.get('weapon'), self.d.keys.get('offhand')) and not self.given({key: new})):
            return 1.0
        return self.damage({key: new}, dex=tot.get('dex') or 0) / self.damage0

    def damage(self, swap=None, levels=None, **more):
        """Урон в секунду прежним счётом (Damage.damage); с предметами swap — и с уровнями умений, которые они дают (given)."""
        given = self.given(swap) if swap else None
        return super().damage(swap, dict(given, **(levels or {})) if given else levels, **more)

    def given(self, swap):
        """Умения самих предметов, когда на местах swap — другие: {камень: уровень умения без строк «+N к уровню …»; None — такого
        умения у героя больше нет}; пусто — уровни прежние. Умения, какого у героя нет, замена не добавляет: чем он с ним бьёт,
        прежний счёт не скажет."""
        return self._given({key: self._lends(new) for key, new in swap.items()}) if any(self._lent_skills()) else {}

    def _lent_skills(self):
        """Умения героя, которые ему дают надетые предметы."""
        return (s for s in (self.hin['skills'] if self.hin else ()) if s.get('how') == 'item')

    def _given(self, boxes):
        """given по готовым уровням: boxes — {место: что даёт предмет на нём (_lends)}."""
        if self._lent is None:
            self._lent = {key: self._lends((e or {}).get('item')) for key, e in self.worn.items()}
        then, out = dict(self._lent, **boxes), {}
        for s in self._lent_skills():
            name = (self.gems.get(s['gem']) or {}).get('name')
            was, new = (max((x[name] for x in box.values() if name in x), default=None) for box in (self._lent, then))
            if was is not None and new != was:
                out[s['gem']] = None if new is None else max(1, own_level(s) + new - was)
        return out

    def _lends(self, item):
        """Умения, которые даёт предмет, с уровнем у этого героя: {английское имя камня: уровень}. Уровень — самого предмета (у новой
        базы — по уровню предмета), но не выше, чем игра держит у героя такого уровня. Число в тексте предмета — на день, когда его
        скопировали: герой с тех пор мог вырасти."""
        rows = gamedata.grants_now(self.cat, item)
        own = gamedata.grant_level(self.cat, item) if len(rows) == 1 else None
        most = heroinput.asc_level(self.cat, self.hin.get('heroLevel'))
        return {name: min(own or n, most or own or n) for name, n in rows}

    def lifts(self, key, new):
        """Меняет ли урон героя уровень умений, которые даёт предмет места key: тогда «Уровень дарованного умения» — уже внутри
        урона. Как у окна сравнения (geardmg.Meter._lifts), меряют тот же предмет с уровнем другого, а у другого умения с уровнем
        нет — без умения: чужое умение нового предмета урону этого героя не прибавит, и в плюс его уровень не идёт."""
        if not any(self._lent_skills()) or not self.damage0 > 0:
            return False
        mine, other = self._lends(self.item_at(key)), self._lends(new)
        top = max(other.values(), default=None)
        sign = (key, tuple(sorted(mine.items())), tuple(sorted(other.items())))
        if sign not in self._ways:
            near = {name: other.get(name, top) for name in mine} if other else {}
            self._ways[sign] = any(abs(self.damage(levels=given) - self.damage0) > 1e-6 * self.damage0
                                   for given in (self._given({key: near}), self._given({key: other})) if given)
        return self._ways[sign]

    def raised(self, asks):
        """Герой, чей камень умения стал другого уровня: asks — [(умение (Invest.skills), уровень камня)]; ответ тем же порядком —
        {damage — во сколько раз другой урон героя (наименьший, наибольший), defence — его защита} или None: счёт перемены не видит.
        Считает Path of Building — и урон, и защиту; героя он не открыл или умения не знает — прежний счёт (raised_before)."""
        nos = [self.skill_no(s) if self.meter is not None else None for s, _n in asks]
        got = iter(self.meter.dmg.raised([(no, n) for no, (_s, n) in zip(nos, asks) if no is not None]) if set(nos) - {None} else ())
        out = [next(got) if no is not None else None for no in nos]
        return [{'damage': (x[0], x[0]), 'defence': self.guarded(x[1])} if x else self.raised_before(s, n) for x, (s, n) in zip(out, asks)]

    def raised_before(self, s, n):
        """То же прежним счётом: один урон, осколков на герое — от половины до предела («Зазубренная кромка» усиливает атаки, а Path of
        Building её не знает). Прибавка — только тем умениям, которые он считает: на их долю урона героя у счёта окна."""
        if self.hin is None or not self.data or not self.damage0 > 0:
            return None
        ks = [self.damage(levels={s['key']: n}, share=x) / was for x, was in ((x, self.damage(share=x)) for x in (0.5, 1.0)) if was > 0]
        if not ks or max(ks) <= 1.0005:
            return None
        if self.meter is not None:
            if self._known is None:
                self._known = min(1.0, sum(self.meter.dmg.part(no) or 0.0 for no, x in enumerate(self.hin['skills']) if self.damage(gem=x['gem']) > 0))
            ks = [1 + (k - 1) * self._known for k in ks]
            if max(ks) <= 1.0005:
                return None
        return {'damage': (min(ks), max(ks)), 'defence': 1.0}

    def skill_no(self, s):
        """Номер умения s (Invest.skills) у счёта окна: по цели плана — двух «Компаньонов» делают из одного камня. None — у счёта его нет."""
        goal, mine = ((s['row'].get('base') or {}).get('have') or {}).get('id'), self.meter.dmg.hero['skills']
        return next((n for n, x in enumerate(self.hin['skills'] if self.hin else ()) if x.get('goal') == goal and n < len(mine)
                     and mine[n]['gem'] == x['gem'] == s['key']), None)

    def guarded(self, moved):
        """Защита героя, у которого числа счёта (pobcount.GUARD) стали другими: moved — {число: (было, стало)}. Итоги героя свои, перемена —
        долей, у сопротивлений — разницей."""
        return self.defence(self.shifted(moved)) if moved else 1.0

    def shifted(self, moved):
        """Итоги героя, у которого числа счёта стали другими (guarded)."""
        tot = dict(self.now)
        for name, (was, now) in moved.items():
            sid, have = GUARDED[name], tot.get(GUARDED[name]) or 0
            tot[sid] = have * now / was if was > 0 and have and not sid.startswith('res_') else have + now - was
        return Totals(tot, self.caps)

    # --- удача ---

    def bar(self, slot):
        """С какой прибавки к итогу героя, в процентах, шаг на удачу на картах удался: ради неё стоит тратить сферы крафта (herostats.WON)."""
        return herostats.WON * (JEWEL if str(slot).startswith(jewels.ID) else 1)

    def noticed(self, slot, zones, gain):
        """Удался ли исход шага на удачу: в кампании — прибавка от зоны, на картах — от планки крафта (bar), как в окне самой вещи: иначе
        кость без предзнаменования обещала бы больше, чем с ним."""
        return whole(100 * gain) >= self.bar(slot) if self.maps else zones >= ONE

    # --- защита ---

    def _strikes(self):
        """Удары боссов впереди, по которым меряют защиту (bossdanger.strongest), — по нынешнему герою."""
        hero = bossdanger.hero_of(self.now, self.caps, ci=self.ci)
        return bossdanger.strongest(self.bosses, [(key, level) for key, level, _name in self.ahead], hero) if hero and self.ahead else {}

    def blows(self, tot):
        """Сколько здоровья снимает удар каждого босса впереди: {ключ: средний процент по его сильнейшим ударам}."""
        hero = bossdanger.hero_of(tot, getattr(tot, 'caps', self.caps), ci=self.ci)
        if not hero:
            return {}
        return {key: 100.0 * sum(bossdanger.heaviest(self.bosses, pieces, hero) for pieces in rows)
                / len(rows) / hero['pool'] for key, rows in self.strikes.items()}

    def _at(self, tot):
        """Числа защиты героя с итогами tot (toughness.at) или None — запаса или счёта нет."""
        hero = bossdanger.hero_of(tot, getattr(tot, 'caps', self.caps), ci=self.ci)
        return self.firm.at(hero, *(tot.get(s) or 0 for s in (toughness.EVASION, toughness.DEFLECT, toughness.BLOCK))) if hero and self.firm else None

    def danger(self, tot):
        """Какую долю запаса герой теряет в среднем: (на сильный удар боссов впереди, None — их нет; на удар обычного монстра зоны)."""
        at = self._at(tot)
        return (None, None) if at is None else (self.firm.dread(at), self.firm.missed(at) / self.firm.blows(at))

    def defence(self, tot):
        """Защита героя с итогами tot против нынешней: во сколько раз больше ударов он выдержит — обычных монстров и боссов впереди,
        поровну (toughness.worth; боссов нет — одни монстры)."""
        at = self._at(tot)
        return math.exp(self.firm.worth(at) - self.firm.worth(self.at0)) if at and self.at0 else 1.0

    # --- зоны ---

    def touches(self, rec, cls=None):
        """Меняет ли свойство (запись страницы весов) предмета класса cls хоть что-то в счёте: статы плана и героя, урон, меткость."""
        codes = {x[0] for x in rec.get('st') or ()}
        if codes & self.d.core.reach or codes & self.known:
            return True
        return (any(RE_FLAT.match(c) or heroinput.RE_LEVEL.search(c) or added(c) for c in codes)
                or self.meter is not None and self.meter.deals(codes, cls))

    def told(self, sid):
        """Знает ли программа свойство игры sid: стат её таблицы или то, что входит в урон."""
        return (sid in self.known or sid in itemstats.layer_index(self.cat)
                or bool(RE_FLAT.match(sid) or heroinput.RE_LEVEL.search(sid) or added(sid))
                or self.meter is not None and self.meter.deals((sid,)))

    def _counted(self):
        """Статы таблицы, которые уже в уроне или в защите: их прибавка меряется числами, а не долей аффикса. Атрибут — тоже:
        он стоит того, что даёт (здоровье, меткость), и нехватки, которую закрывает."""
        out = {s for s in DEFENCE + heromodel.ATTRS if s in self.d.table}
        if self.hurts:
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
        """Прочие статы плана на этом слоте — долей лучшего аффикса (мера сравнения: herostats.compare, поле d; что уже внутри урона
        своего счёта, оно убирает само)."""
        core = self.d.core
        want = [s for s in core.want_of(slot) if s not in self.counted]
        moved = [s for s in want if (tot.get(s) or 0) != (self.now.get(s) or 0)]
        if any(self.d.table[s].get('granted') for s in moved) and not self.judges(slot, key, new) and self.lifts(key, new):
            moved = [s for s in moved if not self.d.table[s].get('granted')]
        if not moved:
            return 0.0
        got = core.gain(slot, key, new, ref)
        lines = ((craftcore.full_of(got) or {}).get('lines')) or ()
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
        dmg = self.times(slot, key, new, tot)
        # traits и idle итогов — не числа, а то, как герой принимает удар (Desk.totals): защиту они меняют тоже
        dfn = (self.defence(tot) if tot.caps != self.caps or any(tot.get(s) != self.now.get(s) for s in DEFENCE + ('traits', 'idle'))
               else 1.0)
        ref = ref if ref is not None else self.item_at(key)
        oth = self.other(slot, key, new, ref, tot) if slot and ref is not None else 0.0
        wish = self.d.core.wished(slot, new, ref) if slot and ref is not None else 0.0
        if wish:
            oth += WISHED * wish
        # нужда закрыта, если число дошло до предела, а не предел — до числа
        closed = [s for s, lack in self.need.items() if (tot.get(s) or 0) - (self.now.get(s) or 0) >= lack
                  and (tot.caps.get(s) or 0) >= (self.caps.get(s) or 0)]
        return self.zoned({'damage': dmg, 'defence': dfn, 'other': oth, 'closed': closed, 'broke': self.broke(key, new, tot), 'tot': tot, 'new': new})

    def zoned(self, eff):
        """Исход с его зонами."""
        z = self.zones(eff['damage'], eff['defence'], eff['other'])
        return dict(eff, zones=min(z, -ONE) if eff['broke'] else max(z, ONE) if eff['closed'] and z > 0 else z)

    def exact(self, slot, key, eff):
        """Тот же исход с уроном, посчитанным целиком, а не по таблице цен."""
        dmg = eff['damage'] if eff['damage'] == 1.0 else self.times(slot, key, eff['new'], eff['tot'], False)
        return eff if dmg == eff['damage'] else self.zoned(dict(eff, damage=dmg))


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
DRAWS = 300                 # Сфера алхимии: сколько раз разыграть четыре свойства
MORE = 2                    # строк «или» под лучшим местом
SPARE = 0.1                 # зон: прибавка больше только на столько — всё равно что равная: раньше место, где не нужна сфера на гнездо


# причина «некуда», что судит по местам предмета, — у предмета какой редкости
SIDED = {'magic': 'magic', 'rare': 'rare', 'full': 'rare', 'bone': 'rare'}
# Слово окна говорит, когда ресурс нужен герою (принято автором 30.12.2026, work/damage/f2-exam/next/boxes, «Слова — одной системой»): put — сейчас,
# hold — позже, и строка начинается с того, чего он ждёт, needless — в этом забеге нет, uncounted — программа не знает. Умениям плана ресурс
# уже ничего не прибавит — по этим причинам нет:
NEEDLESS = frozenset(('levels', 'vain'))
LATER = frozenset(('none', 'supports', 'links'))      # сейчас некуда, а план впереди может и попросить (Invest.wanted_at)
NAMED = 3               # столько мест называет «ждёт другую вещь»: свойство, что годится почти всюду, места не выбирает
GUARD = ('armour', 'evasion', 'energy_shield', 'ward')      # что растёт от качества доспеха


def quality_line(cat, item, q):
    """Качество q — строкой подсказки предмета: из неё его знает и Path of Building. Строка есть — в ней новое число, нет — встаёт первой."""
    if craftdesk._props_line(cat, item, 'quality', q):
        return
    names, plain = ((cat.get('lang') or {}).get(item.get('lang')) or {}).get('props') or {}, item.get('plain') or []
    name = next((word for word, what in names.items() if what == 'quality'), None)
    if name and plain:
        item['plain'] = [dict(itemcopy.stat_line('%s: +%d%%' % (name, q)), **({'sec': plain[0]['sec']} if 'sec' in plain[0] else {})), *plain]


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
        weapondmg.write(names, new, weapondmg.changed(dict(rec, q=1 + q / 100.0)))
    elif not any([craftdesk._props_line(cat, new, prop, int(round(props[prop] * (100.0 + q) / (100.0 + have)))) for prop in GUARD if props.get(prop)]):
        return None
    quality_line(cat, new, q)
    return new


class Invest:
    """Ответ «куда вложить» ресурс res (read) герою h (Hero); view — состояние «Игры»: умения плана с уровнями и гнёздами.

    Место — запись {slot, key, item — предмет до, sure — наверняка ли, lo, mid, hi — исходы (Hero.effect) при худшем, среднем
    и лучшем числе, p и mean — у шага на удачу шанс заметной прибавки и средняя прибавка, add — что ещё нужно (руна в новое
    гнездо), z — чем места сравнивают}."""

    def __init__(self, h, res, view=None, only=None, then=None, quick=False):
        self.h, self.d, self.res, self.view = h, h.d, res, view or {}
        self.only = only        # место, о котором спрашивают (Measure); None — обо всех
        self.quick = quick      # урона по таблице цен довольно: спрашивают о каждом ресурсе, чтобы выбрать один (Measure)
        self.then = then        # сущность, с которой судить Сферу превращения (Measure.small); None — с лучшим из того, что падает
        self.cat, self.core, self.rule = h.cat, h.d.core, craftplan.rules(h.cat)
        self.scarce = craftcore.price_of(self.rule, res['kind']) != 'cheap'
        self.level = int(self.d.level or 1)
        self.lack = None        # почему ставить некуда (ключ причины), когда мест нет
        self.need = None        # с какого уровня героя место найдётся (lack level)
        # умения плана, которые выключил надетый предмет: {id цели: почему — словами} (core: barred); камня им не предлагают
        self.barred = self.view.get('barred') or {}
        self.muted = None       # слова о таком умении, когда камень годился бы только ему (mute)

    def answer(self):
        """Куда вложить: {verdict — put | hold | needless | uncounted, reason — почему, opts — места, лучшее первым}; None — программа
        этого не считает. Своему месту (only) — только put и hold: слово там говорит сама вещь."""
        do = getattr(self, 'do_%s' % self.res['kind'], None)
        ans = do() if do else None
        if self.res['kind'] in ('emotion', 'flask'):
            return ans
        if ans and ans['verdict'] == 'hold' and not ans['opts'] and ans['reason'] == self.lack:
            if not self.seen():
                return {'verdict': 'uncounted', 'reason': 'unseen', 'opts': []}
            if self.lack in SIDED and any(itemcopy.short(item) and not item.get('corrupted')
                                          and item['rarity'] == SIDED[self.lack] for _key, item in self.items()):
                ans = dict(ans, reason='short')         # подходит ли надетое, по его простой копии не сказать
        # о своём месте спрашивает «Крафт» (Measure): там слово говорит сама вещь
        return self.timed(ans) if ans and self.only is None else ans

    def timed(self, ans):
        """Когда ресурс, который сейчас вкладывать некуда, пригодится герою: позже (hold), в этом забеге нет (needless)."""
        reason, kind = ans['reason'], self.res['kind']
        if ans['verdict'] != 'hold':
            return ans
        if reason == 'short':
            return dict(ans, verdict='uncounted')
        if reason in NEEDLESS:
            return dict(ans, verdict='needless')
        if reason == 'level':           # уровень подождать стоит, если свойство герою что-то даст
            then = self.elsewhere(ans)
            return then if then['verdict'] == 'needless' else dict(ans, need=self.need)
        if reason in LATER:
            step = self.wanted_at()
            return dict(ans, reason='soon', step=step) if step else dict(ans, verdict='needless')
        # шаг на удачу («предмет может стать хуже») свою вещь и шанс уже назвал: на другой вещи риск тот же
        if kind in ('essence', 'rune') and (reason in ('useless', 'rune', 'magic', 'rare', 'unknown') or reason == 'small' and ans['opts'][0]['sure']):
            return self.elsewhere(ans)
        # точильный камень тому, кто бьёт не оружием или держит посох, ни к чему; осквернённому качества не добавить, а новой вещи — можно
        if reason == 'misfit' and not any(self.polished(item) for _key, item in self.items()) or (
                reason == 'useless' and self.h.hurts and self.res['arg'] == 'weapon'):
            return dict(ans, verdict='needless', reason='useless')
        return dict(ans, reason='small') if reason == 'misfit' or reason == 'useless' and self.h.hurts else ans

    def elsewhere(self, ans):
        """Надетому сущность или вставка сейчас не поможет — а другой вещи: стоила бы своего там (passes) — её и ждёт (reason other: spots —
        места [(слот, место)], eff — что даст); упёрлась в предел сопротивления — capped (stat); мало и там — small; итога героя не трогает
        ни на одной вещи — needless; а строки её программа не знает — uncounted, как и вставку, чьей строки она не знает на самом надетом
        (reason unknown): «почти не поможет» о ней не скажешь. Редкость (magic, rare) остаётся причиной сама: ждут вещь, а не место."""
        reason, spots, fits, felt, dark, capped = ans['reason'], [], False, False, False, None
        for slot, key in self.d.keys.items():
            sought = set(self.core.want_of(slot))           # скорость, дух и ячейки итог героя не видит — за него говорит план
            for eff, known in self.on_another(slot, key):
                fits, dark = True, dark or not known
                if eff is None:
                    felt = felt or known            # строка знакома, а посчитать её не вышло: «не нужно» сказать нечем
                    continue
                was, tot, held = eff.get('was') or self.h.now, eff['tot'], None
                rose = {s: ((was.get(s) or 0), tot[s]) for s in {*DEFENCE, *heromodel.ATTRS, *sought} if (tot.get(s) or 0) > (was.get(s) or 0)}
                for s, (a, b) in rose.items():
                    cap = self.h.caps.get(s)        # предел героя, а не тот, до которого его опускает сама вставка
                    if s.startswith('res_') and cap is not None and min(b, cap) - min(a, cap) < (b - a) / 2:
                        held = s
                capped, firm = capped or held, abs(eff['defence'] - 1) > 1e-6
                # число защиты выросло, а выживаемость нет, и дело не в пределе. Другое упало — прибавка съедена обменом («здоровье становится
                # барьером»), не упало — это барьер, который герой тратит: что он даст, программа не знает
                idle, swap = not firm and not held and any(s in DEFENCE for s in rose), any((tot.get(s) or 0) < (was.get(s) or 0) for s in DEFENCE)
                dark = dark or idle and not swap
                felt = (felt or firm or bool(held) or idle and swap or abs(eff['damage'] - 1) > 1e-4 or eff['other'] > 0
                        or any(s not in DEFENCE for s in rose))
                there = {'sure': True, 'mid': eff, 'z': eff['zones'], 'slot': slot}
                # дух сверх того, что занимают умения, герою ни к чему
                apart = [s for s in sought.intersection(herostats.APART, rose) if self.h.caps.get(s) is None or rose[s][0] < self.h.caps[s]]
                if (self.passes(there) or apart) and not held:
                    spots.append((self.gain_of(eff), slot, key, eff))
        for known in () if fits else self.planned():        # сейчас ни во что не идёт — а план дальше сменит саму вещь
            fits, felt, dark = True, felt or known, dark or not known
        if reason in ('magic', 'rare') and felt:
            return ans
        need = self.above(self.res['en']) if spots and self.res['kind'] == 'rune' else 0
        if need:                # герою она ещё не по уровню: этого ждать раньше, чем вещи
            return dict(ans, reason='hero', need=need, opts=[])
        if spots:
            top = max(x[0] for x in spots)
            best = [x for x in spots if x[0] >= 0.8 * top]
            return dict(ans, reason='other', opts=[], spots=[x[1:3] for x in best], eff=max(best, key=lambda x: x[0])[3], slot=best[0][1])
        if reason == 'unknown':
            return dict(ans, verdict='uncounted')
        if capped:
            return dict(ans, reason='capped', stat=capped)
        if felt:
            return ans if reason == 'small' else dict(ans, reason='small', opts=[])
        if dark or fits and not self.h.hurts:
            return dict(ans, verdict='uncounted', reason='unknown', opts=[])
        return dict(ans, verdict='needless', reason='rune' if reason == 'rune' and not fits else 'useless', opts=[])

    def on_another(self, slot, key):
        """Что ресурс дал бы герою на другой вещи этого места: [(исход — Hero.effect, знает ли программа его строку)] — будто строка стоит на
        надетой сверх всего, что там есть. Надетого программа не видела — на белой базе плана, против неё самой: was — итоги героя с ней.
        Исход None — строки на вещи не написать."""
        item = self.h.item_at(key)
        host = item or next(filter(None, map(self.d.white_of, self.d.drops_at((self.d.slot_base(slot) or {}).get('bases'), self.d.ilvl))), None)
        bare = self.h.effect(slot, key, host, host) if host and not item else None
        for new, known in self.written(host) if host else ():
            eff = self.h.effect(slot, key, new, host) if new is not None else None
            if eff and bare:
                eff = self.h.zoned(dict(eff, damage=eff['damage'] / (bare['damage'] or 1.0), defence=eff['defence'] / (bare['defence'] or 1.0),
                                        other=eff['other'] - bare['other'], closed=[], broke={}, was=bare['tot']))
            yield eff, known

    def written(self, host):
        """Строка сущности или вставки на вещи host: [(предмет с ней, знает ли программа строку)]; пусто — на такую вещь она не идёт."""
        name = self.res['en']
        if self.res['kind'] == 'rune':
            body, dark = self.d._rune_body(name, host), self.dark(name, host)
            more = sockets.with_socket(self.cat, host) if body and not any(x < 0 for x in dark) else None        # снижает незнакомое — как rune_on
            return [(craftdesk.rune_swap(self.cat, more, None, body) if more else None, not dark)] if dark is not None else []
        base = basepick.of_item(self.cat, host)
        page = craftplan.page_of(self.cat, base) if base else None
        return [(craftdesk.with_rec(self.cat, host, r, 'crafted'), all(self.h.told(x[0]) for x in r.get('st') or ()))
                for r in (page or {}).get('essence') or () if r['essence'] == name]

    def steps(self):
        """Шаги плана и цели: ([шаг], номер нынешнего, {шаг: номер}, [цель]); места забега программа не знает — номер None."""
        steps, pos = self.d.plan.get('steps') or [], self.d.pos
        return (steps, pos if isinstance(pos, int) and 0 <= pos < len(steps) else None, {s['id']: n for n, s in enumerate(steps)},
                [g for g in self.d.plan.get('goals') or () if isinstance(g, dict)])

    def planned(self):
        """Идёт ли ресурс на вещи других классов, что план носит на этом шаге или наденет дальше (вместо скипетра — копьё): [знает ли программа его
        строку] — по одной вещи на класс."""
        steps, pos, at, goals = self.steps()
        seen = {(self.h.item_at(key) or {}).get('cls_id') for key in self.d.keys.values()}
        for g in goals if pos is not None else ():
            if not g.get('slot') or g.get('part') or g.get('stat') or at.get(g.get('until'), len(steps)) <= pos:
                continue
            for base in gamedata.named_bases(self.cat, g.get('title'))[1]:
                white = self.d.white_of(base) if base.get('class') not in seen else None
                seen.add(base.get('class'))
                yield from (known for _new, known in self.written(white)) if white else ()

    def wanted_at(self):
        """Название шага плана, на котором этот ресурс понадобится: неогранённому камню — умение или камень поддержки, что из него выйдет, сфере
        златокузнеца — умение, чьим камням поддержки станет тесно. None — в плане такого нет."""
        (steps, pos, at, goals), kind, n = self.steps(), self.res['kind'], self.res.get('level') or 0
        if pos is None:
            return None
        index, ahead = heroinput.gem_index(self.h.gems), []          # ahead — номера шагов, где он понадобится
        key = lambda g: heroinput.gem_key(index, heroinput.english(g.get('title') or ''))            # noqa: E731
        gem = lambda g: self.h.gems.get(key(g)) or {}                                                # noqa: E731
        mine = {s['row'].get('id'): s for s in self.skills() if s['have']}
        shut = self.only_one(mine.values())
        for g in goals:
            if g.get('kind') != 'skill' or g.get('slot'):
                continue
            row, start, end = mine.get('skill:%s' % g.get('id')), at.get(g.get('use'), 0), at.get(g.get('until'), len(steps))
            first = max(start, pos + bool(row))         # у стоящего умения нынешний шаг уже разобран
            if first >= end:
                continue
            if kind == 'uncut' and self.res['arg'] != 'support':
                x = gem(g)
                takes = (g.get('gemFrom') if with_monster(x) else x.get('level')) or 0
                if start > pos and 0 < takes <= n and (x.get('level') in SPIRIT_TIERS) == (self.res['arg'] == 'spirit') and not any(map(g.get, GRANTED)):
                    ahead.append(start)
                continue
            own = [(c, max(at.get(c.get('use'), 0), 0 if row else first), min(at.get(c.get('until'), end), end))
                   for c in goals if c.get('kind') == 'support' and c.get('for') == g.get('id')]           # поддержка: с какого шага, до какого
            if kind == 'uncut':
                ahead += [a for c, a, b in own if first <= a < b and 0 < (gem(c).get('level') or 0) <= n and key(c) not in shut]
                continue
            socks = (row['row'].get('socks') if row else g.get('sockets')) or {}
            have = row and socks.get('n') or 2
            if socks.get('by') != 'hero' and have < self.res['arg']:
                ahead += [k for k in range(first, end) if len({c.get('part') or c.get('id') for c, a, b in own if a <= k < b}) > have][:1]
        step = steps[min(ahead)] if ahead else None
        return step and (step.get('name') or step['id'])

    def seen(self):
        """Запомнена ли хоть одна надетая вещь, о которой ресурс спрашивает. Нет — судить не о чем: «позже» и «качество надетого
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

    def exact(self, o):
        """Место o с уроном, посчитанным целиком: его число назовут игроку, а перебирают места по таблице цен (Hero.exact)."""
        if not o['sure'] or self.h.meter is None:
            return o
        near = {id(e): self.h.exact(o['slot'], o['key'], e) for e in (o['lo'], o['mid'], o['hi'])}
        lo, mid, hi = (near[id(o[f])] for f in ('lo', 'mid', 'hi'))
        return dict(o, lo=lo, mid=mid, hi=hi, z=mid['zones'])

    def gain_of(self, eff):
        """Прибавка исхода одним числом: во сколько раз герой сильнее (урон × защита; прочие статы плана — ростом монстров
        за их зоны; нарушенное требование — зоной меньше)."""
        return eff['damage'] * eff['defence'] * (self.h.grow['damage'] or 1.0) ** (BEST * eff['other'] - bool(eff['broke'])) - 1

    def by_zones(self, zones):
        """Прибавка одним числом из одних зон — там, где множитель голого предмета — ноль (LOST) и поверх него прибавок не сложить."""
        return (self.h.grow['damage'] or 1.0) ** zones - 1

    def gain(self, o):
        """Прибавка места одним числом: верного — при среднем числе, шага на удачу — средняя."""
        return self.gain_of(o['mid']) if o['sure'] else o['mean']

    def lucky(self, slot, key, item, outs, takes=False, **more):
        """Место шага на удачу: outs — [(доля, зон, прибавка)] всех исходов. Новую вещь, что вышла не лучше надетой, герой не наденет:
        ни прибавки, ни потери; лучше ли она, на картах говорит итог героя, как и всё там, — а не зоны. takes — ресурс снимает у вещи свойство:
        она может стать и хуже, и тогда он стоит своего только по общему правилу таких шагов (craftcore.worth_risk; risky — не стоит). Урон героя
        не посчитан — хуже ли станет, не видно: такой не зовут, как и «Крафт» (craftcore.TAKES)."""
        if more.get('new'):
            outs = [(w, z, g) if (g if self.h.maps else z) > 0 else (w, 0.0, 0.0) for w, z, g in outs]
        total = sum(o[0] for o in outs)
        if total <= 0:
            return None
        p = sum(w for w, z, g in outs if self.h.noticed(slot, z, g)) / total
        mean, every = sum(w * g for w, _z, g in outs) / total, [whole(100 * g) for w, _z, g in outs if w]
        # на картах верный шаг стоит и одного процента: лучше стало при любом исходе — это не удача
        return dict({'slot': slot, 'key': key, 'item': item, 'sure': False, 'p': p, 'mean': mean, 'z': p,
                     'always': (min(every), max(every)) if self.h.maps and min(every) > 0 else None,
                     'some': any(w and z > SOME for w, z, _g in outs),
                     'risky': takes and not (self.h.priced and craftcore.worth_risk([(w, 100 * g, whole(100 * g) < 0) for w, _z, g in outs]))}, **more)

    def rolls(self, slot, key, item, recs, rare=True, ref=None, new=False):
        """Исходы одного случайного свойства из recs на предмете: [(вес, зон, прибавка)]; число — середина ступени. new — предмет
        новый, ref — надетый."""
        out, plain = [], None
        for r in recs:
            if not self.fits_level(r):
                out.append((r['w'],) + self.off_hero(slot, key, new))
                continue
            if not self.h.touches(r, item.get('cls_id')):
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
        """Наденет ли герой предмет с этим свойством."""
        return self.level_of(rec) <= self.level

    def level_of(self, rec):
        """С какого уровня герой наденет предмет с этим свойством: предмет требует heroLevel от уровня свойства."""
        return int(rec['lvl'] * (self.rule.get('heroLevel') or 0.8))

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
                need = max(self.level_of(r) for r in recs)
                self.need = min(need, self.need or need)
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
        return self.lucky(slot, key, item, outs, takes=True)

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
                k0 = 1 + self.gain_of(gone)
                if gone['broke']:           # снятое держало чужое требование: что бы ни легло взамен — потеря
                    outs.append((1.0 / len(loose), gone['zones'], self.gain_of(gone)))
                    continue
                for r in recs:
                    if not self.fits_level(r):
                        outs.append((r['w'] / total / len(loose),) + self.off_hero(slot, key))
                        continue
                    if r['id'] not in memo:         # свойство меряют раз: на предмете без снятого с той же стороны
                        new = self.rolled(slot, key, bare, r, True, item)
                        memo[r['id']] = (new[0] - gone['zones'], (1 + new[1]) / k0 if k0 > LOST else None) if new else (0.0, 1.0)
                    z, k = memo[r['id']]
                    outs.append((r['w'] / total / len(loose), gone['zones'] + z, k0 * k - 1 if k is not None else self.by_zones(gone['zones'] + z)))
            got = self.lucky(slot, key, item, outs, takes=True) if outs else None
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
        if best is not None and not self.d.comes_plain(best):
            best = None             # её куют (Desk.forged): ресурс вкладывают в ту, что можно поднять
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
            both = lambda x, z=z, g=g: (x[1] + z - z0, (1 + g) * (1 + x[2]) / k0 - 1 if k0 > LOST else self.by_zones(x[1] + z - z0))       # noqa: E731
            out += [(r['w'] / total * x['w'] / share,) + (both(rolls[x['id']]) if self.fits_level(x) else rolls[x['id']][1:])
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
            k0 = 1 + self.gain_of(base)
            rolls = self.each(slot, key, white, worn, pool, True)
            if not rolls:
                continue
            outs, luck = [], random.Random(41)
            for _ in range(DRAWS):
                taken, used, z, g, off = set(), {s: 0 for s in SIDES}, base['zones'], k0, None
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
                    g *= (1 + rolls[r['id']][2]) / k0 if k0 > LOST else 1.0
                outs.append((1.0,) + (off or (z, g - 1 if k0 > LOST else self.by_zones(z))))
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
                good = {r['id'] for r, o in zip(recs, outs) if self.h.noticed(slot, o[1], o[2])}
                p += k * craftplan.reveal(self.cat, page, ilvl, s, st['taken'], lambda m, good=good: m['id'] in good, low, 0)
                mean += k * best_of(outs, craftplan.reveal_draws(self.cat, page, ilvl, s)[0])
                some = some or any(w and z > SOME for w, z, _g in outs)
            if sides:
                out.append({'slot': slot, 'key': key, 'item': item, 'sure': False, 'p': p, 'mean': mean, 'z': p, 'some': some,
                            'est': craftplan.guessed(page)})
        return self.best(out)

    # --- предзнаменования ---

    def do_omen(self):
        """Предзнаменование само ничего не даёт: оно решает, куда попадёт сфера или кость. Поэтому место — вещь, чьё окно просит его для
        своего шага: с тем же средством и тем же шансом, что стоят в окне вещи. Не просит ни одна — позже."""
        self.lack = 'idle'
        out = []
        for slot, key, item, _thing, page, st in self.places('rare', 'magic'):
            x = self.asked_by(key, item) if self.may_ask(item, page, st) else None
            if x:
                out.append(dict(x, slot=slot, key=key, item=item, sure=False))
        out.sort(key=lambda o: o['later'])
        return {'verdict': 'put', 'reason': None, 'opts': out[:1 + MORE]} if out else {'verdict': 'hold', 'reason': self.lack, 'opts': []}

    def may_ask(self, item, page, st):
        """Может ли вещь вообще просить это предзнаменование — по редкости, свободным местам и очернённому свойству. Окно вещи считается до
        нескольких секунд, а надето их шестнадцать: спрашивать стоит только тех, чей шаг оно меняет."""
        name, omens = self.res['en'], self.rule.get('omens') or {}
        act = next((a for a, v in omens.items() if v == name or isinstance(v, dict) and name in v.values()), 'bone')       # владыки — при кости
        if act in ('light', 'regal'):
            return bool(st['desecrated']) if act == 'light' else item['rarity'] == 'magic'
        # возвышению и кости нужно место: свободное — или то, что освободит снятое очернённое свойство
        return act == 'annul' or bool(st['desecrated']) or any(x > 0 for x in craftplan.free_of(self.cat, page, 'rare', st).values())

    def asked_by(self, key, item):
        """Шаг, для которого окно надетого места key просит это предзнаменование: {omen — {uses — остальные средства шага, odds — его шанс словами
        окна, side, aim — что снимет верный шаг}, later — это шаг «потом»}; None — не просит."""
        d, slot, name = self.d, self.d.slot_of_key(key), self.res['en']
        a = d.answer(slot, key, item, 'worn') if slot else None
        step = (a or {}).get('step') or {}
        if not step.get('uses'):
            return None
        rest = lambda s: {'uses': [x for x in s['uses'] if x != name], 'odds': s.get('odds'), 'side': s.get('side'),        # noqa: E731
                          'aim': s.get('aim') if s.get('act') == 'clear' else None}
        if name in step['uses']:
            return {'omen': rest(step), 'later': False}
        said = str(self.d.game.name(name))
        for row in a.get('rows') or ():         # отголоски Бездны — строкой «＋» с шансом того же шага
            if row.get('label') == '＋' and str(row.get('text')) == said:
                return {'omen': dict(rest(step), odds=row.get('odds'), side=None), 'later': False}
        then = (d.worn_order(slot, key, item) or (None, None))[1]
        then = d.step_row(then) if then else {}
        return {'omen': rest(then), 'later': True} if name in (then.get('uses') or ()) else None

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

    def plain_loss(self, name, item):
        """Видно ли без урона героя, что отнимет вставка name, уходящая из предмета: все её строки — защита и атрибуты."""
        body, index = self.d._rune_body(name, item) or {}, itemstats.stat_index(self.cat)
        rows = [index.get(sid) or () for sid in body.get('stats') or ()]
        return bool(rows) and all(r and all(s in DEFENCE + heromodel.ATTRS for s, _field in r) for r in rows)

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
                # урон героя не посчитан — уступает место только та, чья потеря видна и без него
                swap = self.rune_on(slot, key, item, item, [name], part) if out_ and (self.h.priced or self.plain_loss(out_, item)) else None
                if swap and (got is None or swap['z'] >= got['z']):
                    got = dict(swap, instead=out_)
            if got:
                got.pop('add', None)
                out.append(got)
        ans, need = self.best(out), self.above(name)
        if ans['verdict'] == 'put' and self.only is None:
            ans = dict(ans, opts=self.awaited_by(name, out) or ans['opts'])
        # пользы не видно, а действия вставки программа не знает: сказать «ничего нужного» — неправда
        odd = odd and ans['reason'] in ('useless', self.lack)
        if need and (odd or ans['verdict'] == 'put'):
            return {'verdict': 'hold', 'reason': 'hero', 'need': need, 'opts': ans['opts'][:1]}
        # «Крафту» о своём месте сказать нечего, а окну ресурса ещё есть что: на другой вещи та же вставка даёт другое
        return ({'verdict': 'hold', 'reason': 'unknown', 'opts': []} if self.only is None else None) if odd else ans

    def awaited_by(self, name, out):
        """Места out, куда руну name зовут окна самих вещей (Desk.rune_set): расстановка у всех рун одна, и ресурс говорит то же, что вещь. Иначе «Большая
        руна пустыни», которую ждёт шлем, звала бы себя в сапоги — на место «Большой руны шторма». Гнёзда оружия расстановка не делит: они — по своей
        пользе. [] — не зовёт никто: решает польза одной этой руны."""
        keys = {s['key'] for s in self.d.rune_set() or () if s['tool'] == name}
        return sorted((o for o in out if (o['key'] in keys or not craftdesk.runeset.takes(self.cat, o['item'])) and self.passes(o)), key=self.gain, reverse=True) if keys else []

    def do_flask(self):
        """«Стекольная масса»: надетые флаконы жизни и маны, чьё качество не полное (flaskplaces.polish), — тем же словом, что окно флакона."""
        out = []
        for key, e in ((self.d.window or {}).get('worn') or {}).items():
            item = (e or {}).get('item')
            got = flaskplaces.polish(self.cat, item, self.d.lang) if item and str(key).split('/')[0] in flaskplaces.FLASKS else None
            if got:
                out.append({'slot': str(key).split('/')[0], 'key': key, 'item': item, 'sure': True, 'polish': got})
        return {'verdict': 'put', 'reason': None, 'opts': out} if out else {'verdict': 'needless', 'reason': 'useless', 'opts': []}

    def do_catalyst(self):
        """Катализатор: кольцо, амулет или доспех, чьи свойства он усилит, — с полным качеством. Надетому он ничего не поднимет — «ничего нужного»."""
        import catalyst         # catalyst сам импортирует invest: ссылка — здесь
        out = []
        for key, item in self.items():
            new = catalyst.grown(self.cat, item, self.res['en']) if catalyst.takes(self.cat, item) else None
            got = self.sure(self.d.slot_of_key(key), key, item, [new]) if new is not None else None
            if got:
                out.append(got)
        return self.best(out) if out else {'verdict': 'needless', 'reason': 'useless', 'opts': []}

    def do_emotion(self):
        """Жидкая эмоция: надетый амулет, чьё окно зовёт зачаровать его и ею (Desk.anoint_step), — ресурс говорит то же, что вещь. Не ждёт её никто —
        None: программа о ней не судит."""
        for key, item in self.items():
            s = self.d.anoint_step(key, item)
            if s and self.res['en'] in s['uses']:
                return {'verdict': 'put', 'reason': None, 'opts': [{'slot': self.d.slot_of_key(key), 'key': key, 'item': item, 'sure': True, 'anoint': s}]}
        return None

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

    def skills(self, turns=False):
        """Умения плана, которым камень даёт уровень или гнездо: порядком плана [{row — держатель «Игры», have — стоит ли у
        героя, title — название из плана, key, gem — камень каталога, level, first — с какого уровня камень огранивают (0 —
        неизвестно; у камня с монстром это начальная ступень плитки), own — уровень даёт камень, а не предмет и не
        Восхождение}]. turns — камень, из которого игра сделает другой (MADE_OF), — один на оба умения: пока второго нет, в счёте
        только он, и тогда, когда план его на этом шаге уже снимает."""
        index, out = heroinput.gem_index(self.h.gems), []
        for r in self.view.get('holders') or ():
            base = r.get('base') or {}
            goal = base.get('have') or base.get('next') or {}
            if r.get('slot') or str(r.get('id') or '').startswith('slot:') or r.get('drop') and not turns or not goal.get('title') \
                    or str(r.get('id')).split(':', 1)[-1] in self.barred:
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
                        'own': bool(first) and not any(goal.get(f) for f in GRANTED)})
        if turns:
            keys, ahead = {s['key'] for s in out}, {MADE_OF.get(s['key']) for s in out if not s['have']}
            out = [s for s in out if (s['key'] in ahead if s['row'].get('drop') else s['have'] or MADE_OF.get(s['key']) not in keys)]
        return out

    def next_step(self, mine):
        """Что в умениях меняет следующий шаг плана: ([умения, которые он ставит, — как в skills, soon — название шага], {плитки умений,
        которые он снимает}); mine — умения героя (skills). На картах — ничего: шаг там длится часами, а камни падают всё время.
        Камень, который переходит из умения в умение (тот же самый или MADE_OF), не снимают и нового не ждут."""
        steps, pos = self.d.plan.get('steps') or [], self.d.pos
        if self.h.maps or not isinstance(pos, int) or not 0 <= pos < len(steps) - 1:
            return [], set()
        step, index, come, gone = steps[pos + 1], heroinput.gem_index(self.h.gems), [], {}
        still = places.silent(self.cat, self.d.plan)        # выключит предмет, который план наденет к тому шагу
        for g in self.d.plan.get('goals') or ():
            if not isinstance(g, dict) or g.get('kind') != 'skill' or any(g.get(f) for f in ('slot', *GRANTED)):
                continue
            row, key = 'skill:%s' % g.get('id'), heroinput.gem_key(index, heroinput.english(g.get('title') or ''))
            gem = self.h.gems.get(key) or {}
            if g.get('until') == step['id']:
                gone[row] = key
            elif gem and g.get('use') == step['id'] and pos + 1 not in still.get(g.get('id'), ()):
                first = (g.get('gemFrom') if with_monster(gem) else gem.get('level')) or 0
                come.append({'row': {'id': row, 'base': {'have': None, 'next': g}, 'parts': []}, 'have': False, 'title': g['title'], 'key': key,
                             'gem': gem, 'level': first or 1, 'first': first, 'own': bool(first), 'soon': step.get('name') or step['id']})
        source = lambda s: MADE_OF.get(s['key'], s['key'])      # noqa: E731
        rows, have, then = {s['row'].get('id') for s in mine}, {s['key'] for s in mine}, {s['key'] for s in come}
        new = [s for s in come if s['row']['id'] not in rows and source(s) not in have and MADE_OF.get(s['key']) not in then]
        return new, {row for row, key in gone.items() if key not in map(source, come)}

    def rewards(self):
        """Сколько духа герою ещё дадут задания: (на нынешнем шаге плана, на нём и на следующем вместе) — цели маршрута с духом
        (gives), ещё не закрытые; закрытые уже в счёте героя."""
        gives = {g.get('id'): g['gives'].get('spirit') or 0 for g in self.d.plan.get('goals') or ()
                 if isinstance(g, dict) and isinstance(g.get('gives'), dict)}
        cards, pos, got = self.view.get('cards') or (), self.d.pos, []
        for card in cards[pos:pos + 2] if isinstance(pos, int) and pos >= 0 else ():
            left = (x.get('id') for x in (*(card.get('bosses') or ()), *(card.get('goals') or ())) if x.get('status') != 2)
            got.append(sum(gives.get(n, 0) for n in left))
        return sum(got[:1]), sum(got)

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
                out.append({'have': have, 'next': then, 'cells': (p.get('next'), p.get('have'))})
        return out

    def stone(self, s, p):
        """Сколько духа нужно умению s, которое у героя стоит, вместе с его следующим камнем поддержки p (supports_of) — когда духа на них
        не хватит: умение с этим камнем не включится. Хватит, или камень своего духа не берёт — 0. Счёт — тот же, что у short."""
        return self.d.spirit(self.view, s['row'], None, self.h.now.get('spirit') or 0, p['cells']) if self.d.spirit else 0

    def do_uncut(self):
        """Неогранённый камень умения или духа: сначала умение плана, которого ещё нет (старшая ступень — раньше: младшую
        сделает и младший камень), за ним — умение следующего шага: камень для него берегут, и когда дух на умение ещё только
        дадут задания этих шагов (rewards); потом уровень умениям — порядком плана, и последним — тем, что следующий шаг снимет."""
        n, kind = self.res.get('level'), self.res['arg']
        if not n:
            return None
        if kind == 'support':
            return self.cut_support(n)
        rules, news, ups, mine = self.cat.get('rules') or {}, [], [], self.skills(turns=True)
        hero, (soon, off) = (rules.get('gemHero') or [])[n - 1:n], self.next_step(mine)
        # уровень героя к следующему шагу — уровень зон к нему, как в пределах шага (limits.Prep.reachable)
        zone = (attrneed.zone_reach(self.cat, self.d.plan['steps'])[self.d.pos + 1] or 0) if soon else 0
        if self.d.spirit is None or hero and hero[0] > max(self.level, zone):
            soon = []
        fit, more = [s for s in mine + soon if s['own'] and (s['gem']['level'] in SPIRIT_TIERS) == (kind == 'spirit')], self.rewards()
        if self.d.spirit is None and not all(s['have'] for s in fit):
            return None         # сколько духа занимают умения, не посчиталось: встанет ли новое, сказать нельзя
        for s in fit:
            if s['first'] > n or s['have'] and s['level'] >= n:
                continue
            need = attrneed.gem_need(rules, s['gem'].get('req'), n) or {}
            lack = {a: v for a, v in need.items() if (self.h.now.get(a) or 0) < v}
            o = {'skill': s, 'to': n, 'sure': True, 'lack': lack}
            if not s['have']:
                then = off if s.get('soon') else ()
                takes = self.short(s, n, then)
                news.append(dict(o, spirit=takes, wait=bool(takes) and not self.short(s, n, then, more[bool(s.get('soon'))])))
            else:
                ups.append(o)
        for o, up in zip(ups, self.h.raised([(o['skill'], n) for o in ups]) if ups else ()):
            o.update(self.level_up(o['skill'], n, up))
        # атрибута может не хватить лишь по счёту программы: что дают узлы дерева на выбор, она знает не всегда, и после 14 из 41 поднятого автором
        # камня насчитала на 2–10 меньше, чем тот просит (забег 26.12.2026). Ответа это не меняет, строка называет, сколько нужно. Умение, на
        # которое нет духа, не заработает: оно — после уровней стоящих
        news.sort(key=lambda o: (bool(o['skill'].get('soon')), o['wait'], -o['skill']['first']))
        ups.sort(key=lambda o: (o['skill']['row'].get('id') in off,) + self.gem_rank(o))
        late = [o for o in news if o['spirit'] and not o['wait']]
        opts = [o for o in news if not o['spirit'] or o['wait']] + ups + late
        # что герою ничего не даст, — не выбор: в «или» ему не место, пока есть другое
        opts = ([o for o in opts if self.gem_rank(o)[0] < 2] or opts)[:1 + MORE]
        if not opts:
            return {'verdict': 'hold', 'reason': 'levels' if any(s['have'] for s in fit) else self.mute(n, kind) or 'none', 'opts': []}
        if self.gem_rank(opts[0])[0] > 1:
            return {'verdict': 'hold', 'reason': 'vain', 'opts': opts}
        lacks, wait = opts[0].get('spirit'), opts[0].get('wait')
        if hero and hero[0] > self.level and (wait or not lacks):
            return {'verdict': 'hold', 'reason': 'hero', 'need': hero[0], 'opts': opts}
        if lacks:
            return {'verdict': 'hold', 'reason': 'spirit', 'need': lacks, 'opts': opts if wait else opts[:1]}
        if opts[0]['skill'].get('soon'):
            return {'verdict': 'hold', 'reason': 'soon', 'opts': opts}
        return {'verdict': 'put', 'reason': 'next', 'opts': opts}

    def level_up(self, s, n, *known):
        """Что даст герою уровень камня n у умения s: {damage — (наименьшая, наибольшая) прибавка его урона, guard — его выживаемости, gain —
        обе вместе}; known — уже готовый ответ Hero.raised. Счёт перемены не видит — {grows — растущий стат игры} или {}."""
        up, = known or self.h.raised([(s, n)])
        if up:
            lo, hi = up['damage']
            return {'damage': (lo - 1, hi - 1), 'guard': up['defence'] - 1, 'gain': (lo + hi) / 2 * up['defence'] - 1}
        got = self.grown(s['gem'], s['level'], n) if self.h.hin is not None and self.h.data else None
        return {'grows': got} if got else {}

    @staticmethod
    def gem_rank(o):
        """(Разряд, порядок в нём) уровня умения: 0 — усилит героя, сильнейший первым; 1 — пользу счёт не видит, порядком плана; 2 — не усилит: не
        прибавит и десятой процента, что видна в окне (Words.stronger). Новое умение плана — среди первых: его место решает план."""
        gain = o.get('gain')
        return (0 if not o['skill']['have'] else 1, 0.0) if gain is None else (0, -gain) if whole(1000 * gain) > 0 else (2, -gain)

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

    def short(self, s, n, off=(), more=0):
        """Сколько духа займёт умение s, которого у героя ещё нет, камнем уровня n — когда духа на него не хватит; хватит, или духа оно
        не занимает, или его цены не знает никто — 0. Счёт — тот же, что у предела духа шага (limits.Prep.joins): с камнями поддержки
        умений, что уже стоят, и с узлами героя. off — плитки умений, которые к тому времени снимут, more — дух, который дадут."""
        rows = [dict(r, drop=True) if r.get('id') in off else r for r in self.view.get('holders') or ()]
        return self.d.spirit(dict(self.view, holders=rows), s['row'], n, (self.h.now.get('spirit') or 0) + more)

    def with_support(self, s, new, old=None):
        """Прибавка урона героя, когда к умению s встаёт камень поддержки new (на место old): доля или None — счёт её не знает. Самому
        умению её меряет прежний счёт, а какую часть урона героя оно даёт, знает счёт окна (pobcount.Count.part)."""
        now = next((x['supports'] for x in (self.h.hin or {}).get('skills') or () if x['gem'] == s['key']), None)
        base = self.h.damage(gem=s['key']) if now is not None and self.h.data else 0
        if not base:
            return None
        then = [k for k in now if k != old] + [new]
        part = base / self.h.damage0
        if self.h.meter is not None:
            no = self.h.skill_no(s)
            part = self.h.meter.dmg.part(no) if no is not None else None
        if not part:
            return None
        k = (self.h.damage(gem=s['key'], supports={s['key']: then}) / base - 1) * min(1.0, part)
        return k if abs(k) > 0.005 else None

    def cut_support(self, n):
        """Неогранённый камень поддержки: камень плана старшей ступени, что из него выйдет, — в свободное гнездо или на место
        младшей ступени того же камня; при равной ступени — тот, что даст герою больше, за ним — порядком плана. Камень, на который
        не хватит духа, — после остальных."""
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
                opts.append({'skill': s, 'support': gem, 'sure': True, 'tier': gem['level'], 'spirit': self.stone(s, p),
                             **({'damage': (k, k)} if k else {})})
        opts.sort(key=lambda o: (o['spirit'] > 0, -o['tier'], -o.get('damage', (0,))[0]))
        if opts:
            return self.insert(opts)
        mute = None if any(s['have'] for s in mine) else self.mute(n)
        return {'verdict': 'hold', 'reason': 'sockets' if full else mute or 'supports', 'opts': []}

    def mute(self, n, kind=None):
        """Причина «barred», когда камень уровня n годился бы умению плана, а его выключил надетый предмет; kind — 'skill' или 'spirit' у
        камня умения, None — у камня поддержки. Иначе None. Слова — в self.muted."""
        index = heroinput.gem_index(self.h.gems)
        for g in self.d.plan.get('goals') or () if self.barred else ():
            if not isinstance(g, dict) or g.get('id') not in self.barred or any(g.get(f) for f in GRANTED):
                continue
            gem = self.h.gems.get(heroinput.gem_key(index, heroinput.english(g.get('title') or ''))) or {}
            first = gem.get('level') or 0
            if first and (kind is None or first <= n and (first in SPIRIT_TIERS) == (kind == 'spirit')):
                self.muted = self.barred[g['id']]
                return 'barred'
        return None

    @staticmethod
    def insert(opts):
        """Ответ о камне поддержки и о гнезде под него: вставить — или ждать духа, когда его не хватает и лучшему из мест opts."""
        if opts[0]['spirit']:
            return {'verdict': 'hold', 'reason': 'spirit', 'need': opts[0]['spirit'], 'opts': opts[:1]}
        return {'verdict': 'put', 'reason': None, 'opts': opts[:1 + MORE]}

    def do_links(self):
        """Сфера златокузнеца: гнездо умению плана, которому есть что в него вставить; первыми — те, где свободных гнёзд нет."""
        n, opts, mine = self.res['arg'], [], self.skills()
        shut = self.only_one(mine)
        for s in mine:
            socks = s['row'].get('socks') or {}
            if not s['have'] or socks.get('by') != 'orb' or (socks.get('n') or 0) >= n:
                continue
            parts = self.supports_of(s, shut)
            wait = sorted((p for p in parts if not p['have'] and p['next']), key=lambda p: self.stone(s, p) > 0)
            free = max(0, (socks.get('n') or 0) - sum(1 for p in parts if p['have']))
            if len(wait) <= free:
                continue            # вставить и в нынешние гнёзда нечего
            p = wait[free]
            k = self.with_support(s, p['next']) if not free else None
            opts.append({'skill': s, 'sure': True, 'free': free, 'orb': n, 'support': self.h.gems.get(p['next']) or {},
                         'spirit': self.stone(s, p), **({'damage': (k, k)} if k else {})})
        opts.sort(key=lambda o: (o['spirit'] > 0, o['free'] > 0, -o.get('damage', (0,))[0]))
        if opts:
            return self.insert(opts)
        return {'verdict': 'hold', 'reason': 'links', 'opts': []}

    # --- выбор ---

    def passes(self, o):
        """Стоит ли место ресурса. В кампании верному нужна прибавка от зоны, шагу на удачу — шанс такой прибавки от LUCK и средняя выше нуля.
        На картах верному — любая прибавка, что видна целым процентом, или закрытая нужда; удаче — тот же шанс, но прибавки от планки крафта
        (Hero.bar). Ресурс, что может сделать вещь хуже, — только когда он того стоит (risky: lucky). Урон и шанс сравниваются целыми процентами,
        как на экране: иначе «+8%» против «крепче на 8%» вышло бы «мало»."""
        if o['sure'] and o['mid']['broke'] or o.get('risky'):
            return False
        if self.h.maps and (o['sure'] or o.get('always')):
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
        return (1, whole(100 * self.gain(o)), 1.0 if o['sure'] or o.get('always') else round(o['p'], 3)) if luck else (1, z, 0)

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
        order = lambda opts: one_base(sorted(opts, key=lambda o: self.rank(o, luck) + (-KEPT.get(o['item'].get('rarity'), 3),), reverse=True))    # noqa: E731
        opts = order(opts)
        if not self.quick:
            opts = order([self.exact(o) for o in opts[:MORE + 2]] + opts[MORE + 2:])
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
        some = [o for o in keep + off if (o['z'] > SOME if o['sure'] else o['some'])]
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
        rows = [self.skill_row(o, n > 0) if o.get('skill') else self.item_row(o) for n, o in enumerate(ans['opts'])]
        if self.i.res['kind'] == 'rune' and any(r['add'] for r in rows):
            # строку «или» без добавки читают «и там то же, что в первой»: где ни сферы, ни замены не нужно, так и сказано
            for r in rows[1:]:
                r['sub'] = r['sub'] if r['add'] else i18n.join(' · ', [r['sub'], tr('гнездо пусто##предмета')])
        return {'verdict': ans['verdict'], 'why': self.line(ans), 'rows': rows}

    def line(self, ans):
        """Строка под словом окна."""
        return self.why(ans) if ans['verdict'] in ('put', 'uncounted') else self.waits(ans)

    # --- места ---

    def item_row(self, o):
        item, slot = o['item'], self.d.place_name(o['slot'], o['key'])
        base = basepick.name_on(self.cat, self.lang, item) or item.get('base_en') or item.get('base')
        own = item.get('rarity') in ('rare', 'unique') and not o.get('new') and item.get('name')
        sub, twin = tr('%s · новая белая база') % slot if o.get('new') else slot, self.twin(o)
        row = {'icon': self.d.base_icon(basepick.of_item(self.cat, item)), 'title': i18n.Raw(item['name']) if own else base,
               'sub': i18n.join(' · ', [sub, twin]) if twin else sub, 'add': None, 'sure': o['sure']}
        if o.get('omen'):
            return self.omen_row(o, row)
        if o.get('anoint'):
            return self.anoint_row(o, row)
        if o.get('polish'):
            return dict(row, sub=herostats.class_word(self.cat, flaskplaces.CLASS[o['slot']], self.lang), value=o['polish']['said'], note=tr('наверняка'), line=tr('качество %d → %d%%') % (o['polish']['was'], o['polish']['top']), mean=None)
        adds = [o['add']] if o.get('add') else [self.i.rule['items']['socket']] if o.get('orb') else []
        if adds:
            row['add'] = {'icon': self.d.res_icon(adds[0]), 'name': '+ ' + self.game.name(adds[0])}
        elif o.get('instead'):
            row['add'] = {'icon': self.d.res_icon(o['instead']), 'name': i18n.join(' ', [tr('вместо'), self.game.name(o['instead'])])}
        whole_hero = self.total(o) if o['sure'] else None
        row['value'] = (whole_hero or self.worth(o)) if o['sure'] else craftdesk.estimated(craftdesk.pct_words(o['p']) or '0%', o.get('est'))
        if o['sure'] and not o.get('new') and o.get('mid'):
            lo, mid, hi = (self.d.guard_parts((o[k]['tot'], o[k]['tot'].caps), was=(self.h.now, self.h.caps)) for k in ('lo', 'mid', 'hi'))
            if whole_hero or any(x['delta'] < 0 for x in mid):          # итог не сдвинулся и терять нечего — хватит слов о самом свойстве
                row['line'] = craftdesk.part_words(self.d, mid, (lo, hi)) or None
        row['note'] = self.note(o) or tr('наверняка')
        wish = bool(self.d.core.wish_of(o['slot']))         # удача там — и то, что ищет автор плана: процентов у неё нет
        row['mean'] = None if o['sure'] or wish else span(100 * o['mean'], 100 * o['mean'])        # строке «или»: чем места сравнили
        if o.get('always') and not wish:         # лучше при любом исходе: шансу взяться неоткуда, не ясно только, на сколько
            row.update(value=span(*o['always']), note=tr('наверняка'), mean=None, sure=True)
        x = self.i.asked_by(o['key'], item) if not o['sure'] and not o.get('new') and self.i.only is None else None
        if x and not x['later'] and x['omen']['uses'] and set(x['omen']['uses']) <= _omens(self.cat):
            # окно вещи зовёт это же средство с предзнаменованием: шанс там другой, и строка называет его тоже
            row['line'] = i18n.join(' · ', [i18n.join(' ', ['＋', i18n.join(' + ', [self.game.name(n) for n in x['omen']['uses']])]), x['omen']['odds']])
        return row

    def anoint_row(self, o, row):
        """Строка амулета, который зачаруют эмоцией: с какими ещё, какой узел она даст, что станет с героем."""
        s, rest = o['anoint'], list(o['anoint']['uses'])
        rest.remove(self.i.res['en'])
        node, more = i18n.join(' · ', [tr('на амулет'), s['node']]), craftdesk.part_words(self.d, s['gain'])
        return dict(row, add={'icon': self.d.res_icon(rest[0]), 'name': '+ ' + i18n.join(' + ', [self.game.name(n) for n in rest])}, value=craftdesk.gain_words(s['gain']) or '',
                    note=tr('наверняка'), line=i18n.join(' · ', [node, more]) if more else node, mean=None)

    def omen_row(self, o, row):
        """Строка вещи, чей шаг просит предзнаменование: чем ещё его делают, шанс — словами окна самой вещи, под ним — сторона; у верного
        шага — что он снимет."""
        x = o['omen']
        if x['uses']:
            row['add'] = {'icon': self.d.res_icon(x['uses'][0]), 'name': '+ ' + i18n.join(' + ', [self.game.name(n) for n in x['uses']])}
        side = {'P': tr('только префикс'), 'S': tr('только суффикс')}.get(x['side']) if not x['aim'] else None
        return dict(row, value=x['odds'] or '', note=tr('потом') if o['later'] else side or '', line=x['aim'], mean=None)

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
        if not o['sure'] and self.d.core.wish_of(o['slot']):
            return tr('ищем {0}##место').format(seek.WHERE.get(o['slot'] if seek.stats_of(self.d.at, o['slot'])[1] else seek.HERO) or o['slot'])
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
        rows, wish, now = [], self.d.core.wish_of(o['slot']), o['mid'].get('was') or self.h.now          # строке на белой базе мера — герой с самой базой (Invest.on_another)
        # искомое автором плана — первым и всем числом: ради избытка сверх предела он его на место и ставит
        have = lambda t, sid: self.has(t, sid, sid in wish)        # noqa: E731
        for sid, st in self.d.table.items():
            lo, mid, hi = (have(e['tot'], sid) - have(now, sid) for e in (o['lo'], o['mid'], o['hi']))
            if mid > 0 and (sid in DEFENCE or sid in closed or sid in self.d.core.want_of(o['slot'])):
                rows.append(((sid in wish, sid in closed, self.weight(sid, mid)), sid, lo, hi, '%' if st.get('unit') == '%' else ''))
        rows.sort(key=lambda r: r[0], reverse=True)
        return i18n.join(' · ', [i18n.beside(self.d.say(sid, True), span(lo, hi, unit)) for _w, sid, lo, hi, unit in rows[:2]])

    @staticmethod
    def has(tot, sid, whole=False):
        """Число героя — не выше его предела; whole — как есть."""
        cap = None if whole else tot.caps.get(sid)
        return min(tot.get(sid) or 0, cap) if cap is not None else craftdesk.seen_in(tot, sid)

    def total(self, o):
        """Прибавка верного места итогом героя: «урон +15–23%», «выживаемость +5% · урон −2%», большее — первым; целыми процентами. None — итог прежний:
        дело в том, чего он не видит (скорость, дух, ячейки), — о нём скажет worth. Слова автора 31.12.2026: «уклонение мне ничто не говорит»."""
        if any(s in heromodel.ATTRS for s in o['mid']['closed']):
            return None             # руна вернёт атрибут, без которого не работает умение: о нём и говорит worth, а не о цене в выживаемости
        was = self.d.alive() if self.d.firm() is not None else None

        def safe(e):
            # той же мерой, что число «Выживаемость героя» в окне вещи (Desk.after_step): о боссах впереди говорит своя строка (put_why)
            then = self.d.alive({o['key']: e['new']}) if was is not None and e.get('new') is not None and o.get('key') else None
            return math.exp(then - was) if then is not None else e['defence']
        ends = [{'defence': safe(e), 'damage': e['damage']} for e in ((o['lo'], o['mid'], o['hi']) if o['lo'] is not o['hi'] else (o['mid'],) * 3)]
        rows = [(100 * (ends[1][k] - 1), said % span(*sorted((100 * (ends[0][k] - 1), 100 * (ends[2][k] - 1))))) for k, said in (('defence', tr('выживаемость %s')), ('damage', tr('урон %s')))]
        return i18n.join(' · ', [text for by, text in sorted(rows, key=lambda x: -x[0]) if whole(by)]) or None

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
            icon = gamedata.monster_icon(heroinput.english(s['title']), icon, self.d.icons)
        return icon if icon in self.d.icons else None

    def skill_row(self, o, other=False):
        """Строка умения; other — она среди «или»: последним — чего ждать, если сразу его не поставить (у первой это говорит why)."""
        s, sup = o['skill'], o.get('support')
        name = self.skill_name(s)
        local, en = split_name(name)
        step = '' if not o.get('to') else '%d\u00a0→\u00a0%d' % (s['level'], o['to']) if s['have'] else tr('новое · %d уровень') % o['to']
        wait = [x for x in (tr('шаг «%s»') % s['soon'] if s.get('soon') else '', tr('нужно %s духа') % o['spirit'] if o.get('spirit') else '')
                if x and other]
        if not sup:
            step = i18n.join(' · ', [x for x in (step, *wait) if x]) if wait else step
        row = {'icon': self.skill_icon(s), 'title': local, 'name': name, 'add': None, 'sure': True,
               'sub': i18n.join(' · ', [x for x in (en, step) if x]), 'step': step, 'line': None, 'value': '', 'note': ''}
        if sup:
            icon, title = sup.get('icon'), '+ ' + self.game.name(sup['name'])
            row['add'] = {'icon': icon if icon in self.d.icons else None, 'name': i18n.join(' · ', [title, *wait]) if wait else title}
        if o.get('damage'):
            row.update(value=self.stronger(o), note=tr('наверняка'))
        elif o.get('grows'):        # на сколько сильнее станет герой, счёт не видит: число — только в строке игры
            text, a, b = o['grows']
            row['line'] = i18n.Raw(text.replace('@', ' ').replace('#', '%s → %s' % (self.number(a), self.number(b)), 1))
        return row

    def stronger(self, o):
        """На сколько уровень или камень поддержки усилит героя: «урон +2%», «выживаемость +3%» или обе. Меньше процента — с десятой: «урон
        +0,3%», чтобы ноль не читался как ошибка."""
        hits, guard = [100 * x for x in o['damage']], 100 * (o.get('guard') or 0.0)
        said = [tr('урон %s') % span(*hits)] if any(map(whole, hits)) else []
        said += [tr('выживаемость %s') % span(guard, guard)] if whole(guard) else []
        if said:
            return i18n.join(' · ', said)
        by, word = (guard, tr('выживаемость %s')) if abs(guard) > max(map(abs, hits)) else (max(hits, key=abs), tr('урон %s'))
        tenth = whole(10 * abs(by)) / 10.0
        return word % (i18n.join('', ['−' if by < 0 else '+', self.number(tenth), '%']) if tenth else '0%')

    @staticmethod
    def number(x):
        """Число строки игры: целое или с одним знаком — на языке страницы («2,6»)."""
        whole, frac = ('%.1f' % x).split('.')
        return whole if frac == '0' else tr('{0},{1}##д').format(whole, frac)

    # --- чего ждёт ---

    def waits(self, ans):
        """Строка под словом окна: чего ресурс ждёт (hold — «позже», начинается с этого) или почему герою он ни к чему (needless)."""
        reason, opts = ans['reason'], ans['opts']
        fixed = {'magic': tr('ждёт синюю вещь'), 'rare': tr('ждёт жёлтую вещь'), 'full': tr('ждёт жёлтую вещь со свободным местом'),
                 'bone': tr('ждёт жёлтую вещь со свободным местом и без очернённого свойства'),
                 'annul': tr('ждёт вещь с лишним свойством: снимает случайное'), 'socket': tr('ждёт новую вещь: гнёзд у надетого уже предел'),
                 'quality': tr('ждёт новую вещь: качество надетого уже полное'), 'off': tr('ждёт новую вещь: эту лучше заменить'),
                 'idle': tr('надетому сейчас не нужно'), 'sockets': tr('ждёт свободное гнездо у умений плана'),
                 # а у needless — почему не нужен вовсе
                 'levels': tr('умения плана уже такого уровня или выше'), 'vain': tr('герой сильнее не станет'),
                 'supports': tr('камни поддержки плана этого уровня уже стоят'), 'links': tr('умениям плана гнёзд хватает'),
                 'none': tr('в плане нет умения под такой камень'), 'rune': tr('в надетое не вставить'), 'useless': tr('герою ничего не даёт')}
        if reason in fixed:
            return fixed[reason]
        if reason == 'barred':          # умение под такой камень выключил надетый предмет
            return self.i.muted
        if reason in ('hero', 'level', 'spirit', 'soon'):
            soon = ans.get('step') or next((o['skill'].get('soon') for o in opts[:1] if o.get('skill')), None)
            return i18n.join(' · ', [x for x in (tr('с {0} уровня героя').format(ans['need']) if reason in ('hero', 'level') else '',
                                                 tr('ждёт свободный дух: умению нужно %d') % ans['need'] if reason == 'spirit' else '',
                                                 tr('понадобится на шаге «%s»') % soon if soon else '') if x])
        if reason == 'other':
            places = [self.d.place_name(slot, key) for slot, key in ans['spots']]
            firm = 100 * (ans['eff']['defence'] - 1)        # перемена самого удара («урон принимается как …») своего числа героя не имеет
            what = self.worth(dict(dict.fromkeys(('lo', 'mid', 'hi'), ans['eff']), slot=ans['slot'])) or whole(firm) and tr('выживаемость %s') % span(firm, firm)
            return tr('ждёт другую вещь: %s') % i18n.join(' · ', ([i18n.join(', ', places)] if len(places) <= NAMED or not what else [])
                                                          + [x for x in (what,) if x])
        if reason == 'capped':
            return tr('%s уже %d%% из %d%%') % (self.d.say(ans['stat'], True), whole(self.h.now.get(ans['stat']) or 0), self.h.caps[ans['stat']])
        if reason == 'rival':
            return tr('ждёт другую вещь: этой лучше %s') % self.game.name(opts[0]['rival'])
        if reason == 'lack':            # что-то надетое или камень останется без своего атрибута
            tot = opts[0]['mid']['tot']
            return tr('ждёт {0} на другой вещи').format(i18n.join(', ', [
                wearcheck.LACK[a].format(math.ceil(n - (tot.get(a) or 0))) for a, n in opts[0]['lack'].items()]))
        return self.little(opts[0], 1) if reason == 'small' and opts else tr('надетому почти не поможет')

    # --- почему ---

    def why(self, ans):
        """Строка причины у «вложить» и «не считаю», а для советов «Крафта» (Measure) — и почему не тратить. None — и без неё всё видно."""
        reason, opts = ans['reason'], ans['opts']
        fixed = {'unseen': tr('надетое не запомнено'), 'short': craftdesk.unseen(worn=True), 'useless': tr('ничего нужного надетому не даст')}
        if reason in fixed:
            return fixed[reason]
        if reason == 'off':
            return tr('%s лучше заменить: вложенное уйдёт вместе с ним') % self.item_row(opts[0])['title']
        if reason in ('next', 'lack'):
            return self.gem_why(opts)
        if ans['verdict'] == 'put':
            return self.loss(opts[0]) or self.put_why(opts[0]) if not (opts[0].get('skill') or opts[0].get('anoint') or opts[0].get('polish')) else None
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
        """Почему не тратить — для советов «Крафта» (Measure): прибавка меньше одной зоны."""
        return self.little(o, 0)

    def little(self, o, window):
        """Почему прибавки места o мало: window 0 — словами советов «Крафта», 1 — окна о самом ресурсе."""
        if not o['sure']:
            if o.get('risky') and whole(100 * o['mean']) > 0:
                return (tr('мало: предмет может стать хуже'), tr('надетому почти не поможет: предмет может стать хуже'))[window]
            if whole(100 * o['p']) >= whole(100 * LUCK) or self.h.maps and whole(100 * o['mean']) <= 0:
                return (tr('мало: в среднем прибавки нет'), tr('надетому почти не поможет: в среднем прибавки нет'))[window]
            return (tr('мало: заметно усилит с шансом %s, стоит от %s'), tr('надетому почти не поможет: заметно усилит с шансом %s, стоит от %s'))[
                window] % (craftdesk.pct_words(o['p']) or '0%', '%d%%' % whole(100 * LUCK))
        if window and self.h.maps:          # порога зоны на картах нет: место, что прибавит меньше процента, говорит само
            return tr('надетому почти не поможет')
        got = self.parts(o['mid'])
        if got['damage'] >= max(got['defence'], got['other']):
            return (tr('мало: монстры следующей зоны крепче на %d%%'), tr('надетому почти не поможет: монстры следующей зоны крепче на %d%%'))[
                window] % whole(100 * (self.h.grow['damage'] - 1))
        if got['defence'] >= got['other']:
            sid = self.unbitten(o['mid']['tot'])
            if sid:
                return (tr('мало: боссы впереди почти не бьют этим: %s'), tr('надетому почти не поможет: боссы впереди почти не бьют этим: %s'))[
                    window] % self.d.say(sid, True)
            return (tr('мало: монстры следующей зоны бьют сильнее на %d%%'), tr('надетому почти не поможет: монстры следующей зоны бьют сильнее на %d%%'))[
                window] % whole(100 * (self.h.grow['defence'] - 1))
        return (tr('мало: меньше половины лучшего свойства'), tr('надетому почти не поможет: меньше половины лучшего свойства'))[window]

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
    """Не посчитать ли, что даст ресурс: так не считаем вовсе, его строки программа не знает, или прибавки не видно, а урона героя она не знает."""
    return ans is None or ans['reason'] == 'unknown' or (ans['verdict'], ans['reason']) == ('hold', 'useless') and not h.hurts


class Measure:
    """Мера ответа F2 о ресурсе — для советов «Крафта» надетому (Desk.weighed): одна клавиша не должна звать вложить то, на что
    сама же отвечает «позже», и говорить «не вкладывать» о вещи, в которую сама зовёт ресурс. Живёт состояние."""

    # чем улучшают надетое, по очереди: верное — первым (шаг на удачу зоны наверняка не даст), качество — когда крафту дать
    # нечего, Сфера хаоса — последней: она может и ухудшить
    ORDER = (('rune', 'essence'), ('quality',), ('transmute', 'alchemy', 'augment', 'regal', 'exalt', 'bone'), ('chaos',))

    def __init__(self, h, maps=False):
        self.h, self.known, self.memo = h, _known(h.cat), {}
        self.maps = maps        # на картах порога нет: мерят только вставки (inserts), прочие советы прежние

    def ask(self, key, name, then=None, quick=False):
        """Ответ о ресурсе name (английское название) на одном месте key: (Invest, что он ответил); then и quick — как у Invest."""
        kind, arg = self.known[name]
        inv = Invest(self.h, {'en': name, 'name': name, 'kind': kind, 'arg': arg, 'level': None}, only=key, then=then, quick=quick)
        return inv, inv.answer()

    def small(self, key, *names, then=None):
        """Почему средство шага (names — английские названия) не стоит тратить на надетое места key: причина словами ответа о самом
        ресурсе; None — стоит, или программа этого не считает (предзнаменование, эмоция; прибавки не видно, а урона героя
        программа не знает). then — сущность, которую ядро зовёт за Сферой превращения: судят эту пару."""
        at = (key,) + names + (then,)
        if self.maps:
            return None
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
        if self.maps:
            return None
        if key not in self.memo:
            self.memo[key] = self._best(key)
        return self.memo[key]

    def _best(self, key):
        weak = []
        for kinds in self.ORDER:
            good = []
            for name, (kind, _arg) in self.known.items():
                if kind not in kinds or not (self.h.d.insert_falls if kind == 'rune' else self.h.d.falls)(name):
                    continue
                inv, got = self.ask(key, name, quick=True)
                if not self.names(got):
                    continue
                o = got['opts'][0]
                x = ((o['sure'],) + inv.rank(o, not o['sure']), inv, got)
                if got['verdict'] == 'put':
                    good.append(x)
                elif o['sure'] or whole(100 * o['mean']) > 0:
                    weak.append(x)      # что в среднем только ухудшит, самым сильным не называют
            for inv, got in self.exact(key, good):
                if got['verdict'] == 'put':
                    return self.step(inv, got), None
            weak += good                # по таблице цен стоило своего, а на деле — нет
        for inv, got in self.exact(key, weak):
            if self.names(got):
                return self.step(inv, got), None if got['verdict'] == 'put' else Words(inv).why(got)
        return None

    def inserts(self, key):
        """Гнёзда надетого места key глазами итога героя: (шаг «Крафта», что искать). Шаг — лучшая из вставок, что падают герою вокруг, если с ней
        он сильнее хоть на процент; у брони её называет расстановка рун (Desk.rune_set) — там None. Искать — вставка, с которой герой сильнее ещё
        хоть на процент, а берут её в особом месте (insertwhere): {name, value, where}. Шагом она не бывает, пока её нет на руках: место в
        ответе остаётся за тем, что игрок может сделать сейчас (слова автора 31.12.2026)."""
        k = 'inserts', key
        return self.kept(k, lambda: self._inserts(key))

    def kept(self, k, count):
        """Ответ count о надетом — раз на героя (_INSERTS): ведёт прогрев, окно берёт готовое. k — (о чём, место)."""
        if k not in self.memo:
            self.memo[k] = None, None           # счёт спрашивает ответы о самих вещах, а те — вставки: круга нет
            at = self.h.d.memo_sig(), self.h.meter is not None, k
            try:
                got = _INSERTS.get(at) or count()
            except BaseException:               # прогрев уступил окну (PathYield) или счёта не стало: недосчитанное не остаётся
                del self.memo[k]
                raise
            if len(_INSERTS) > 99:
                _INSERTS.clear()
            self.memo[k] = _INSERTS[at] = got
        return self.memo[k]

    def _inserts(self, key):
        d = self.h.d
        item = (d.worn.get(key) or {}).get('item')
        if not item or not (sockets.count(self.h.cat, item)[0] or sockets.can_add(self.h.cat, item)):
            return None, None
        worn = collections.Counter(p['name'] for _k, x in d.items() for p in d._rune_parts(x) if p.get('name'))
        found = {True: [], False: []}           # падает вокруг | берут в особом месте
        for name, (kind, _arg) in self.known.items():
            if kind != 'rune' or not d._rune_body(name, item):
                continue
            craftdesk.breathe()
            near = d.insert_falls(name)
            if not near and not insertwhere.where(d.game, name):
                continue
            inv, got = self.ask(key, name, quick=True)
            if self.names(got) and got['verdict'] == 'put' and not sockets.spent(self.h.cat, name, worn, got['opts'][0].get('instead')):
                found[near].append(((inv.gain(got['opts'][0]),), inv, got))
        top = {}
        for near, rows in found.items():
            best = [(inv.gain(got['opts'][0]), inv, got) for inv, got in itertools.islice(self.exact(key, rows), 3) if got['verdict'] == 'put']
            top[near] = max(best, key=lambda x: x[0], default=None)
        step, far = top[True], top[False]
        if far and far[0] < (step[0] if step else 0) + LEAST:
            far = None
        return (self.step(*step[1:]) if step and not runeset.takes(self.h.cat, item) else None), far and self.sought(d, *far[1:])

    @staticmethod
    def sought(d, inv, got):
        """Что искать: вставка первого места ответа got — {name, value — что станет с героем, where}."""
        o, w = got['opts'][0], Words(inv)
        return {'name': inv.res['en'], 'value': w.total(o) or w.worth(o), 'where': insertwhere.where(d.game, inv.res['en'])}

    def noded(self, key, nid):
        """Герой с ещё одним узлом дерева — им зачаруют амулет места key: «Урон героя», «Выживаемость героя» и её части, строками Desk.after_step. Всё
        считает Path of Building: узел у него — такой же, как взятый очком. [] — перемены счёт не видит или его нет."""
        k = 'node', nid
        if k not in self.memo:
            self.memo[k] = self._noded(key, nid)
        return self.memo[k]

    def _noded(self, key, nid):
        h, out = self.h, []
        got = h.meter.dmg.grown([(nid,)])[0] if h.meter is not None else None
        if not got:
            return out
        now, was = h.meter.dps(key, h.item_at(key), rest=h.beside(key)), h.d.alive()
        hits = h.meter.line(now, now * got[0], math.e) if now else None
        if hits and hits['rel']:
            out.append(dict(hits, d=0, cls='grow', minor=False))
        if got[1] and was is not None:
            tot = h.shifted(got[1])
            line = herostats.total_line(was, was + math.log(h.defence(tot)))
            if line['rel']:
                out += [line] + h.d.guard_parts((tot, tot.caps))
        return out

    def dealt(self, key, new):
        """Строка «Урон героя» с предметом new на месте key против надетого — та же, что в окне сравнения (geardmg.Meter.line). None — урон прежний
        или счёт о месте не судит."""
        h = self.h
        if not h.judges(h.d.slot_of_key(key), key, new):
            return None
        now, then = (h.meter.dps(key, x, rest=h.beside(key)) for x in (h.item_at(key), new))
        line = h.meter.line(now, then, math.e) if None not in (now, then) else None
        return dict(line, d=0, cls='grow', minor=False) if line and line['rel'] else None

    @staticmethod
    def names(got):
        """Назвал ли ответ got место: стоит оно ресурса или мало."""
        return bool(got and got['opts'] and got['reason'] in (None, 'small'))

    def exact(self, key, found):
        """Ответы found (порядок, Invest, что он ответил) от лучшего: верное место — с уроном, посчитанным целиком, как у окна."""
        for _rank, inv, got in sorted(found, key=lambda x: x[0], reverse=True):
            yield self.ask(key, inv.res['en']) if got['opts'][0]['sure'] and self.h.meter is not None else (inv, got)

    def step(self, inv, got):
        """Первое место ответа got — шагом «Крафта» (Desk.step_row, pre_answer), теми же словами: средство, что оно даст, шанс."""
        o, w, sure = got['opts'][0], Words(inv), got['opts'][0]['sure']
        out = {'act': inv.res['kind'], 'side': None, 'sure': sure, 'p': 1.0 if sure else o['p'], 'est': o.get('est'),
               'uses': ([inv.rule['items']['socket']] if o.get('orb') else []) + [inv.res['en']]
               + ([o['add']] if inv.res['kind'] == 'transmute' and o.get('add') else []), 'mod': o.get('rec'), 'how': 'crafted',
               'after': o['mid']['new'] if sure and inv.res['kind'] in ('rune', 'quality') else None,
               'label': (w.worth(o) if sure else '') or tr('заметно усилит'),
               'note': w.note(o) or (w.put_why(o) if got['verdict'] == 'put' else None)}
        if o.get('instead'):
            out.update(over=o['instead'], price=self.price(w, o))
        return out

    def price(self, w, o):
        """Что герой потеряет, когда вставка встанет на место другой: урон и статы плана — «было → станет». None — ничего."""
        h, tot = self.h, o['mid']['tot']
        have = lambda s, t: min(t.get(s) or 0, t.caps[s]) if t.caps.get(s) is not None else craftdesk.seen_in(t, s)        # noqa: E731
        by = 100 * (o['mid']['damage'] - 1)
        lost = [(s, have(s, h.now), have(s, tot)) for s in dict.fromkeys(DEFENCE + tuple(h.d.core.want_of(o['slot'])))]
        words = [tr('урон %s') % span(by, by) if whole(by) < 0 else None, h.d.price_words([x for x in lost if x[2] < x[1]])]
        return i18n.join(' · ', [x for x in words if x]) or None


def measure(desk, hin=None, ahead=(), ci=False):
    """Мера советов «Крафта» надетому (Measure). На картах валюту можно нагриндить: порога нет, и мерят одни вставки (maps). None — мерить нечем:
    в кампании нет таблицы роста монстров."""
    h, maps = Hero(desk, hin, ahead, ci), (desk.ilvl or 0) >= craftplan.MAPS_FROM
    return Measure(h, maps) if maps or h.grow['damage'] and h.grow['defence'] else None


def answer(desk, res, view=None, hin=None, ahead=(), ci=False):
    """Ответ F2 на ресурс для страницы: light и слова (Words.page). Герой, чьего уровня или итогов программа не знает, — без
    ответа (verdict uncounted)."""
    out = light(desk.game, desk.icons, res)
    inv = Invest(Hero(desk, hin, ahead, ci), res, view)
    out.update(Words(inv).page(inv.answer()))
    return out
