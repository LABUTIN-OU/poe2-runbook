# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Урон героя и время боя с боссом — ядро счёта (страницы нет).

Вопрос игрока: «сколько мне рисковать — 10 секунд или 2 минуты». Ответ ядра — НИЖНЯЯ граница: бой не короче
здоровье босса / урон в секунду, если всё, что бьёт, бьёт без перерыва в лучшем порядке. Настоящий бой дольше:
фазы и неуязвимость, движение, промахи по бегущему боссу, приказы, которые игрок отдал не вовремя. Правило игры,
которого не знает никто, берётся в сторону МЕНЬШЕГО урона (бой длиннее) — так же, как удары боссов берутся в сторону
большего числа.

Числа игры — из файла каталога damage.json.gz (catalog/build_damage.py: умения по уровням камня, приспешники,
таблицы уровня монстра); правила движка, которых в таблицах нет, — в RULES ниже, каждое с источником.

Счёт:
  1. источники — то, что наносит урон: свои чары героя, обычные умения приспешника (он применяет их сам) и умения
     приспешника по приказу (приказ — камень героя; какое умение он приказывает — стат приказа
     command_minion_skill_index_offset: номер среди умений приспешника с флагом is_commandable_skill);
  2. одно применение: база по уровню (камень героя — целые игры его уровня; приспешник — урон приспешника таблицы
     уровня × множитель разновидности × множитель атаки, чары — формула чар уровня) × (1 + сумма «увеличений») ×
     произведение «more» × (1 + шанс крита × прибавка крита) × (1 − сопротивление босса + пробивание);
  3. сколько раз в секунду: каждый — и герой, и каждый приспешник — делает одно действие за раз; лучший порядок:
     сначала то, что приносит больше урона за секунду действия, не чаще перезарядки; приказ занимает время и героя
     (сотворение приказа), и приспешника;
  4. время боя ≥ здоровье босса / сумма урона в секунду.

Прибавки героя — статы игры с числами ({код стата игры: число}): дерево и Восхождение (treevalues.json), вещи,
поддержки умения (своё у каждого умения). Стат, смысла которого ядро не знает (условный — «пока…», «против…», или не
из таблицы MODS), в счёт не идёт и называется в ответе (unknown): бой выходит длиннее, не короче.

Чистые функции: на входе данные и числа, на выходе числа и оговорки."""
import gzip
import json
import math
import re
from pathlib import Path

import datafile

TYPES = ('physical', 'fire', 'cold', 'lightning', 'chaos')
ELEMENTAL = ('fire', 'cold', 'lightning')

# Правила движка, которых нет в таблицах игры: число и откуда оно.
RULES = {
    'minionLevelPerGem': {
        'value': 2,
        'source': 'poe2db.tw, таблица «Level Effect» камней Skeletal Sniper, Skeletal Frost Mage и Kelari, the Tainted '
                  'Sands: «Minion Level» = 2 × уровень камня (1 → 2, 20 → 40, 40 → 80); прочитано 2026-12-03'},
    'spellConst': {
        'value': 3.885209,
        'source': 'урон чар монстров: доля × 3,885209 × эффективность по уровню — сверено до 0,1 с poe2db (Ice Shard '
                  'скелета-мага льда, уровень 68: 562,1–843,2) и до единицы у 13 боссов (work/site/tools/bosses/'
                  'RULES.md)'},
    'dotPerMinute': {
        'value': 0.06,
        'source': 'таблица EffectivenessCostConstants, DamageValuePerMinute = 0,06; урон во времени монстров в секунду '
                  '= доля × (база чар) / 0,06 / 60 (RULES.md сайта)'},
    'minionSpellMultiplier': {
        'value': 'range',
        'source': 'множитель урона разновидности (DamageMultiplier) на чарах приспешника — не известно: на чары боссов он не '
                  'действует, у них одна сила 0,67 (записи боёв 1.0, RULES.md сайта, правило 1), Path of Building на чары '
                  'приспешников его не ставит; окна игры не решают (у Келари 100%). В ширину диапазона: low — меньшее из '
                  '1 и множителя (скелет-маг льда ×0,6), high — большее; решит число окна «Скелета-мага льда»'},
    'critBonus': {
        'value': {'hero': 100.0, 'minion': 100.0},
        'source': 'прибавка урона крита без прибавок, %: герой +100 (Path of Building PoE2, CalcSetup.lua L970); '
                  'приспешник игрока — +30 монстра и +70 своего приспешника игрока = +100 (Path of Building PoE2, '
                  'CalcPerform.lua L1078, Misc.lua L254, L286; poe2db у самого монстра пишет +30)'},
    'minionTable': {
        'value': 'integer',
        'source': 'урон атаки приспешника: база = целая часть (целая часть числа таблицы уровня × множитель '
                  'разновидности), разброс = целая часть (база × разброс), мин = база − разброс, макс = база + '
                  'разброс — окно игры 2026-12-04: скелет-снайпер, камень 17 (приспешник 34): 139 × 115% → 159, '
                  '± 47 → 112–206, с +164% урона — 296–544, как в окне. Path of Building PoE2 (CalcActiveSkill.lua '
                  'L983–989: мин и макс — целые вниз от базы с дробью) даёт 111–207; на уровнях 20 и 40 обе формулы '
                  'равны; poe2db не округляет'},
    'minionAttackTime': {
        'value': ('Metadata/Monsters/Skeletons/PlayerSummoned/SkeletonArcherPlayerSummoned',
                  'Metadata/Monsters/Skeletons/PlayerSummoned/SkeletonFrostMagePlayerSummoned'),
        'source': 'урон атаки множится на время атаки, если у вида монстра нет флага «урон не зависит от скорости» '
                  '(MonsterTypes.BaseDamageIgnoresAttackSpeed; Path of Building PoE2, CalcActiveSkill.lua L983–989). '
                  'Столбца в нашей выгрузке нет (будет с выгрузкой дня 1.0): у монстров value флаг известен — у '
                  'скелета-снайпера окно игры (2026-12-04: середина удара 159 — без ×1,5) и Path of Building '
                  '(Minions.lua), у мага льда — Path of Building; у прочих — в ширину диапазона: low — меньшее из 1 и '
                  'времени атаки, high — большее'},
    'partCount': {
        'value': r'number_of_.*_created$',
        'source': 'сколько раз за применение бьёт вторая часть умения — стат главного набора «… created»: «Жестокость '
                  'Келари» — 12 клинков «Извержения» (окно игры: «Создает взрывных клинков: 12»); сколько из них попадает '
                  'по боссу — зависит от его размера (размеров в выгрузке нет): low — ни одного, high — все'},
    'partAddsMain': {
        'value': ('ExplosiveTeleportCloneSandDjinn',),
        'source': 'взрыв копии «Обмана Келари» («повторное использование, пока копия жива, взрывает её, нанося ещё больше '
                  'урона», окно игры): по таблицам у копии своя база 3–5 на 1-м уровне, выгрузка skills.json пишет 19–28 '
                  '= 16–23 главного + 3–5 своей; high — с базой главного, low — без взрыва'},
    'growthPerUse': {
        'value': {'djinn_damage_+%_final_per_teleport_in_sequence': 300},
        'source': 'рост урона по применениям подряд: стат умения — прибавка «more» за каждое прошлое применение, значение — '
                  'предел, %: «Обман Келари» — +50% за каждое прошлое применение, всего до 300% (описание стата, '
                  'catalog/sources/0.5.5.10/skills.json); в бою одной атакой применения идут подряд по определению — рост '
                  'в обеих границах, по шагам (сверено автором: «Обман» зажат — около 8 с, счёт 7,9 с)'},
    'partFromSecond': {
        'value': ('ExplosiveTeleportCloneSandDjinn',),
        'source': 'часть умения, которая бьёт со второго применения подряд: взрыв копии прошлого применения («повторное его '
                  'использование, пока копия от предыдущего ещё существует, взрывает эту копию», окно игры, «Обман Келари»)'},
    'growthHigh': {
        'value': {'djinn_damage_+%_final_per_teleport_in_sequence': 300, 'attack_speed_+%_per_rage': 30},
        'source': 'рост по ходу боя — в high на пределе: «Обман Келари» — +50% «more» за каждое прошлое применение подряд, '
                  'всего до 300% (описание стата, catalog/sources/0.5.5.10/skills.json; в окне игры — «Множитель урона за '
                  'каждое последовательное использование, вплоть до 300%»); скорость за каждую ярость — ярости до 30 '
                  '(окно приспешника: «Максимум свирепости 30»); «против горящего врага» — враг горит'},
    'minionHit': {
        'value': 1.0,
        'source': 'атаки приспешников попадают всегда (poe2wiki «Minion», «Accuracy»; Path of Building PoE2, '
                  'CalcPerform.lua L1072–1077 — CannotBeEvaded); чары попадают всегда'},
    'armour': {
        'value': {'ratio': 10, 'cap': 75},
        'source': 'физический удар по монстру: снижение = броня / (броня + 10 × удар), не больше 75% (poe2wiki '
                  '«Armour»; poe2db GameConstants maximum_physical_damage_reduction_% 75; Path of Building PoE2, '
                  'CalcDefence.lua L57–65); броня монстра = броня таблицы уровня × (1 + броня вида / 100) — так '
                  'считает poe2db (скелет-снайпер, уровень 68: 2 413)'},
    'igniteOnly': {
        'value': 0.2,
        'source': 'чары, чей тип — урон во времени (DamageOverTime), а в таблице есть и удар огнём, и горение: удара у них нет, его '
                  'числа — сила поджога («Стена пламени», окно игры: «Ignites as though dealing 16 to 24 Fire Damage», '
                  'https://poe2db.tw/us/Flame_Wall; Path of Building PoE2 — fakeHit). Поджог — 20% этой силы в секунду (GameConstants '
                  'IgniteHitDamagePercentPerMinute 1200), горит, пока босса поджигают снова, и рядом с горением умения'},
    'serverTick': {
        'value': 0.033,
        'source': 'перезарядка округляется вверх до шага сервера 33 мс, если запасённых применений не больше одного '
                  '(Path of Building PoE2, CalcOffence.lua L410–433)'},
    'commandOnce': {
        'value': True,
        'source': 'один приказ — одно применение одним приспешником (сколько приспешников отзывается на приказ, '
                  'в данных нет; так урон не больше)'},
    'partInherits': {
        'value': True,
        'source': 'часть умения (дополнительный набор статов) берёт у главного набора шанс крита и флаги, своих нет: '
                  'окно игры, «Жестокость Келари» — у «Извержения» в таблице крит 0, в окне 30%, как у «Снаряда» '
                  '(15% × 2); «урон по области» — только у части с флагом is_area_damage (у «Снаряда» его нет — '
                  '«Средоточие» ему не прибавляет)'},
}

# Смысл статов игры для счёта: код -> (что, к чему). Что: inc — «увеличение» урона, more — множитель, moreMax —
# множитель верхней границы физического урона, gain — урон «в придачу» (тип из, тип в), speed — скорость действия,
# cdr — скорость перезарядки, crit — увеличение шанса крита, critBonus — прибавка урона крита, pen — пробивание
# (сколько процентов сопротивления не действует), ignore — сопротивление не действует совсем. К чему: holder — hero
# (свои умения героя) или minion; tag — ярлык умения (spell, attack, area, projectile, command, shield); type — типы урона;
# per — множится на число из обстановки (persistentTypes — сколько разных постоянных приспешников у героя; о щите в руке —
# heroinput.shield_context: shield — держит ли его герой, shieldGuard — сколько на нём раз по 75 брони и уклонения, blockTwos —
# сколько раз по 2% шанса блока).
# Только безусловные статы; условные («пока…», «против…») — нет: их нельзя считать всегда.
MODS = {
    # свои умения героя
    'damage_+%': ('inc', {'holder': 'hero'}),
    'spell_damage_+%': ('inc', {'holder': 'hero', 'tag': 'spell'}),
    'attack_damage_+%': ('inc', {'holder': 'hero', 'tag': 'attack'}),
    'attack_damage_+%_per_75_armour_or_evasion_on_shield': ('inc', {'holder': 'hero', 'tag': 'attack', 'per': 'shieldGuard'}),
    'attack_skills_damage_+%_while_holding_shield': ('inc', {'holder': 'hero', 'tag': 'attack', 'per': 'shield'}),
    'attack_speed_+%_while_holding_shield': ('speed', {'holder': 'hero', 'tag': 'attack', 'per': 'shield'}),
    'damage_+%_with_shield_skills': ('inc', {'holder': 'hero', 'tag': 'shield'}),
    'damage_+%_with_shield_skills_per_2%_attack_block': ('inc', {'holder': 'hero', 'tag': 'shield', 'per': 'blockTwos'}),
    'area_damage_+%': ('inc', {'holder': 'hero', 'tag': 'area'}),
    'projectile_damage_+%': ('inc', {'holder': 'hero', 'tag': 'projectile'}),
    'physical_damage_+%': ('inc', {'holder': 'hero', 'type': ('physical',)}),
    'fire_damage_+%': ('inc', {'holder': 'hero', 'type': ('fire',)}),
    'cold_damage_+%': ('inc', {'holder': 'hero', 'type': ('cold',)}),
    'lightning_damage_+%': ('inc', {'holder': 'hero', 'type': ('lightning',)}),
    'chaos_damage_+%': ('inc', {'holder': 'hero', 'type': ('chaos',)}),
    'elemental_damage_+%': ('inc', {'holder': 'hero', 'type': ELEMENTAL}),
    'base_cast_speed_+%': ('speed', {'holder': 'hero', 'tag': 'spell'}),
    'attack_speed_+%': ('speed', {'holder': 'hero', 'tag': 'attack'}),
    'skill_speed_+%': ('speed', {'holder': 'hero'}),
    'critical_strike_chance_+%': ('crit', {'holder': 'hero'}),
    'spell_critical_strike_chance_+%': ('crit', {'holder': 'hero', 'tag': 'spell'}),
    'attack_critical_strike_chance_+%': ('crit', {'holder': 'hero', 'tag': 'attack'}),
    'base_critical_strike_multiplier_+': ('critBonus', {'holder': 'hero'}),
    'base_spell_critical_strike_multiplier_+': ('critBonus', {'holder': 'hero', 'tag': 'spell'}),
    'attack_critical_strike_multiplier_+': ('critBonus', {'holder': 'hero', 'tag': 'attack'}),
    'base_cooldown_speed_+%': ('cdr', {'holder': 'hero'}),
    'non_skill_base_all_damage_%_to_gain_as_chaos_with_spells': ('gain', {'holder': 'hero', 'tag': 'spell',
                                                                          'from': TYPES, 'to': 'chaos'}),
    # приспешники
    'minion_damage_+%': ('inc', {'holder': 'minion'}),
    'minion_commanded_skill_damage_+%': ('inc', {'holder': 'minion', 'tag': 'command'}),
    'minion_commanded_skill_damage_+%_per_different_persistent_minion_in_presence': (
        'inc', {'holder': 'minion', 'tag': 'command', 'per': 'persistentTypes'}),
    'minion_attack_speed_+%': ('speed', {'holder': 'minion', 'tag': 'attack'}),
    'minion_cast_speed_+%': ('speed', {'holder': 'minion', 'tag': 'spell'}),
    'minion_attack_and_cast_speed_+%': ('speed', {'holder': 'minion'}),
    'minion_critical_strike_chance_+%': ('crit', {'holder': 'minion'}),
    'minion_critical_strike_multiplier_+': ('critBonus', {'holder': 'minion'}),
    'minion_command_skill_cooldown_speed_+%': ('cdr', {'holder': 'minion', 'tag': 'command'}),
    'minion_cooldown_recovery_+%': ('cdr', {'holder': 'minion'}),
    'active_skill_minion_damage_+%_final': ('more', {'holder': 'minion'}),
    'minions_deal_%_of_physical_damage_as_additional_chaos_damage': ('gain', {'holder': 'minion',
                                                                              'from': ('physical',), 'to': 'chaos'}),
    # множители поддержек и самого умения (свои у каждого умения — их даёт поддержка или умение, к которому они)
    'support_command_skill_damage_+%_final': ('more', {'tag': 'command'}),
    'support_varied_troops_damage_+%_final_per_different_persistent_ominion': (
        'more', {'holder': 'minion', 'per': 'persistentTypes'}),
    'support_heft_maximum_physical_damage_+%_final': ('moreMax', {'type': ('physical',)}),
    'active_skill_damage_+%_final': ('more', {}),
    'support_increased_area_damage_+%_final': ('more', {'tag': 'area'}),
    'support_area_concentrate_area_damage_+%_final': ('more', {'tag': 'area'}),
    # пробивание и «сопротивление не действует»
    'base_reduce_enemy_fire_resistance_%': ('pen', {'type': ('fire',)}),
    'base_reduce_enemy_cold_resistance_%': ('pen', {'type': ('cold',)}),
    'base_reduce_enemy_lightning_resistance_%': ('pen', {'type': ('lightning',)}),
    'base_penetrate_elemental_resistances_%': ('pen', {'type': ELEMENTAL}),
    'hits_ignore_enemy_fire_resistance': ('ignore', {'type': ('fire',)}),
    'hits_ignore_enemy_cold_resistance': ('ignore', {'type': ('cold',)}),
    'hits_ignore_enemy_lightning_resistance': ('ignore', {'type': ('lightning',)}),
}

# статы, по слову которых видно, что они про урон по здоровью, скорость или крит, — для списка «не посчитано»;
# накопление оглушения, заморозки, пролома брони и прочих состояний урона по здоровью не прибавляет
RE_OFFENCE = re.compile(r'damage|critical|attack_speed|cast_speed|skill_speed|cooldown_speed|penetrat|'
                        r'reduce_enemy_.*resistance|ignore_enemy|_final')
RE_NOT_LIFE = re.compile(r'stun|freeze|_pin|pin_|electrocute|armour_break|immobil|knockback|daze|chill|shock|'
                         r'damage_taken|reduction|leech|recoup|_to_life|_to_mana|thorns|reflect|totem|trap|mine|'
                         r'_on_self|ailment_threshold|buildup|area_of_effect|damage_resistance|energy_shield|'
                         r'recharge|maximum_life|maximum_mana|_rating|block_chance|damage_taken')
RE_SPELL_HIT = re.compile(r'^(?:spell|secondary)_(minimum|maximum)_base_(physical|fire|cold|lightning|chaos)_damage$')
RE_WEAPON_HIT = re.compile(r'^main_hand_weapon_(minimum|maximum)_(physical|fire|cold|lightning|chaos)_damage$')
RE_DOT = re.compile(r'^base_(physical|fire|cold|lightning|chaos)_damage_to_deal_per_minute$')
RE_CONVERT = re.compile(r'^active_skill_base_(physical|fire|cold|lightning)_damage_%_to_convert_to_'
                        r'(fire|cold|lightning|chaos)$')
RE_LIMIT = re.compile(r'number_of_.*_allowed$')
# урон умения задан не базой уровня, а чем-то ещё (долей здоровья приспешника, накопленным уроном): числа базы для
# такого умения нет — источник под сомнением, в счёт не идёт (бой не короче)
RE_DOUBT = re.compile(r'%_of_.*_as_.*damage|_as_.*damage.*%_of_|stored_.*damage|damage.*per_stage')
RE_STRUCT = re.compile(r'_to_convert_to_|^active_skill_base_|_radius$|_variation$|hit_effect|_ms$')
DOT_PART = 'DamageOverTime'          # ярлык набора статов игры: урон во времени — часть того же действия
COMMANDABLE = 'is_commandable_skill'
COMMAND_INDEX = 'command_minion_skill_index_offset'


# --- данные ------------------------------------------------------------------------------------------------------
def load(where):
    """Данные урона каталога: путь к damage.json.gz или к папке каталога версии."""
    p = Path(where)
    if p.is_dir():
        p = p / 'damage.json.gz'
    return json.loads(gzip.decompress(p.read_bytes()).decode('utf-8'))


_FILES = {}


def load_cat(cat):
    """Данные урона каталога героя (damage.json.gz в папке версии каталога: cat['dir']) или None — файла нет. Читается
    один раз, заново — если файл сменился, а занятый другой программой — при следующем обращении (как bossdanger.load)."""
    if not cat or not cat.get('dir'):
        return None
    return datafile.load(_FILES, Path(cat['dir']) / 'damage.json.gz', datafile.packed)


def level_value(data, col, level):
    """Число таблицы уровня монстра (DefaultMonsterStats): столбец col на уровне level (1…100, целым)."""
    row = data['levels'][col]
    lv = max(1, min(len(row), int(level)))
    return row[lv - 1]


def minion_level(gem_level):
    """Уровень приспешника по уровню камня призыва (RULES minionLevelPerGem), не выше 100."""
    return max(1, min(100, int(gem_level) * RULES['minionLevelPerGem']['value']))


def spell_factor(eff, level):
    """База урона чар монстра (и приспешника) на уровне level: 3,885209 × эффективность по уровню."""
    base, inc, dmg = eff
    return RULES['spellConst']['value'] * base * (1 + inc * (level - 1)) * (1 + dmg) ** (level - 1)


def level_row(rows, level):
    """Строка уровня: у камня — его уровень; у умения монстра (одна строка, ActorLevel 1) — она же."""
    if not rows:
        return None
    key = str(int(level))
    if key in rows:
        return rows[key]
    keys = sorted(rows, key=lambda k: int(k))
    fit = [k for k in keys if int(k) <= int(level)]
    return rows[(fit or keys)[-1]]


def tags_of(skill):
    """Ярлыки умения для прибавок: spell, attack, area, projectile, shield, dot, command — из типов и флагов умения игры."""
    t = set(skill.get('types') or ())
    out = set()
    for typ, tag in (('Spell', 'spell'), ('Attack', 'attack'), ('Area', 'area'), ('Projectile', 'projectile'),
                     ('ShieldSkill', 'shield'), ('DamageOverTime', 'dot')):
        if typ in t:
            out.add(tag)
    if any(COMMANDABLE in (st.get('flags') or ()) for st in skill.get('sets') or ()):
        out.add('command')
    return out


def part_tags(skill, st):
    """Ярлыки части умения (набора статов st): как у умения, но «область» и «снаряд» — по флагам самой части и
    главного набора, от которого часть наследует (RULES partInherits): у «Жестокости Келари» «Снаряд» — не урон по
    области, «Извержение» — по области."""
    out = tags_of(skill) - {'area', 'projectile'}
    flags = set(st.get('flags') or ())
    main = (skill.get('sets') or [None])[0]
    if main is not None and main is not st:
        flags |= set(main.get('flags') or ())
    if 'is_area_damage' in flags:
        out.add('area')
    if 'base_is_projectile' in flags:
        out.add('projectile')
    return out


def part_crit(skill, st, row, level):
    """Шанс крита части, % (0 — своего нет): свой у набора, иначе у главного набора на том же уровне."""
    if row.get('crit'):
        return row['crit'] / 100.0
    main = (skill.get('sets') or [None])[0]
    if main is not None and main is not st:
        mrow = level_row(main['lv'], level) or {}
        if mrow.get('crit'):
            return mrow['crit'] / 100.0
    return 0.0


# --- урон одного применения ----------------------------------------------------------------------------------------
def _convert(types, conv):
    """Перевод урона умения: {(из, в): %} — доля «из» уходит в «в» (сумма больше 100 — по долям); стихии → хаос
    позже физического, как в расчёте ударов боссов."""
    out = {t: list(v) for t, v in types.items()}
    for src in ('physical', 'lightning', 'cold', 'fire'):
        share = {dst: v for (s, dst), v in conv.items() if s == src and v}
        if src not in out or not share:
            continue
        total = sum(share.values())
        if total > 100:
            share = {k: v * 100.0 / total for k, v in share.items()}
        lo, hi = out.pop(src)
        kept = 100 - sum(share.values())
        if kept > 0:
            out[src] = [lo * kept / 100.0, hi * kept / 100.0]
        for dst, v in share.items():
            cur = out.setdefault(dst, [0.0, 0.0])
            cur[0] += lo * v / 100.0
            cur[1] += hi * v / 100.0
    return out


def _conv_of(st):
    conv = {}
    for sid, v in (st.get('const') or {}).items():
        m = RE_CONVERT.match(sid)
        if m:
            conv[(m.group(1), m.group(2))] = v
    return conv


def _set_hit(st, row, level=None, minion=None, bound='low', eff=None):
    """Урон одного набора статов: ({тип: [мин, макс]}, {тип: в секунду}). Камень героя — целые игры на его уровне
    (dmg); умение монстра — доли (frac) по формуле чар на уровне приспешника, × множитель разновидности: low — меньшее
    из 1 и множителя, high — большее (RULES minionSpellMultiplier). eff — эффективность вместо своей (partAddsMain)."""
    hit, dot = {}, {}
    vals = row.get('dmg') or {}
    if minion is not None:
        vals = {}
        k = spell_factor(eff or st['eff'], level)
        m = minion['dmg'] / 100.0
        mult = max(1.0, m) if bound == 'high' else min(1.0, m)
        for sid, frac in (row.get('frac') or {}).items():
            if RE_SPELL_HIT.match(sid):
                vals[sid] = round(frac * k) * mult            # целое игры по уровню (Path of Building: round)
            elif RE_DOT.match(sid):
                vals[sid] = frac * k * mult / RULES['dotPerMinute']['value']
    for sid, v in vals.items():
        m = RE_SPELL_HIT.match(sid) or RE_WEAPON_HIT.match(sid)
        if m:
            hit.setdefault(m.group(2), [0.0, 0.0])[0 if m.group(1) == 'minimum' else 1] += v
            continue
        m = RE_DOT.match(sid)
        if m:
            dot[m.group(1)] = dot.get(m.group(1), 0.0) + v / 60.0
    return hit, dot


def _attack_hit(data, minion, level, row, bound='low', mid=None):
    """Удар атаки приспешника (RULES minionTable): база — целая часть (целая часть урона приспешника таблицы уровня ×
    множитель разновидности × время атаки — RULES minionAttackTime: у видов с известным флагом без него, у прочих low —
    не больше 1, high — не меньше 1), разброс — целая часть (база × разброс), мин и макс — база ∓ разброс; × множитель
    атаки умения (BaseMultiplier в десятитысячных: −2000 — 80%)."""
    base = math.floor(level_value(data, 'minionDamage', level)) * minion['dmg'] / 100.0
    t = (minion.get('aspd') or 1000) / 1000.0
    k_time = 1.0 if mid in RULES['minionAttackTime']['value'] else (max(1.0, t) if bound == 'high' else min(1.0, t))
    base = math.floor(base * k_time + 1e-9)
    spread = math.floor(base * minion['spread'] / 100.0 + 1e-9)
    k = 1 + (row.get('mult') or 0) / 10000.0
    return {'physical': [(base - spread) * k, (base + spread) * k]}


def damaging_set(sets, level, minion=None, data=None, attack=False, part=None, bound='low', mid=None):
    """Набор статов, чей урон считается: главный (первый), если в нём есть урон; иначе — первый дополнительный с
    уроном (запуск без урона, урон — у части). К нему — урон во времени набора с ярлыком игры DamageOverTime (часть
    того же действия: «Похищение сущности»). Прочие наборы — варианты при условии (Cold-Infused, Explosion подрыва
    облака) или вторая часть, которая попадает не всегда («Извержение» ножей Келари — до 12 на применение, сколько
    из них по боссу — неизвестно): в счёт не идут (бой не короче). part — ярлык игры набора: посчитать эту часть
    (сверка с окном игры). -> (набор, строка, hit, dot) или None."""
    got = None
    for st in sets:
        if part is not None and st.get('label') != part:
            continue
        row = level_row(st['lv'], level if minion is None else 1)
        if not row:
            continue
        if attack and minion is not None and not {'base_deal_no_damage', 'display_statset_no_hit_damage'} & set(st['flags']):
            got = (st, row, _convert(_attack_hit(data, minion, level, row, bound, mid), _conv_of(st)), {})
            break
        eff = None
        if bound == 'high' and st.get('id') in RULES['partAddsMain']['value'] and sets[0] is not st:
            # взрыв копии «Обмана» в high — с базой главного набора (RULES partAddsMain)
            eff = [a + b for a, b in zip(sets[0]['eff'], [st['eff'][0], 0, 0])]
        h, d = _set_hit(st, row, level=level, minion=minion, bound=bound, eff=eff)
        if h or d:
            got = (st, row, _convert(h, _conv_of(st)), dict(d))
            break
        if attack:
            return None
    if not got:
        return None
    for st in sets:
        if st is got[0] or st.get('label') != DOT_PART:
            continue
        row = level_row(st['lv'], level if minion is None else 1)
        if row:
            _h, d = _set_hit(st, row, level=level, minion=minion, bound=bound)
            for t, v in d.items():
                got[3][t] = got[3].get(t, 0.0) + v
    return got


def limit_cap(sk, st):
    """Предел применений в секунду у умения с пределом (тип игры Limit): сколько его штук может быть сразу
    (стат …number_of_…_allowed) за время до срабатывания или конца (base_skill_detonation_time, иначе
    base_skill_effect_duration): «Клеймо Ружана» — 3 бомбы, взрыв через 3 с: не чаще 1 в секунду. None — предела нет."""
    if 'Limit' not in (sk.get('types') or ()):
        return None
    const = st.get('const') or {}
    n = next((v for k, v in sorted(const.items()) if RE_LIMIT.search(k)), None)
    t = const.get('base_skill_detonation_time') or const.get('base_skill_effect_duration')
    return (n / (t / 1000.0)) if n and t else None


def skill_stats(st):
    """Свои статы набора умения, которые могут менять урон ({код: число}): «more» умения и условия при нём (…vs
    burning enemies — их ядро не знает, они пойдут в «не в счёте»). Перевод урона, радиусы, вид снаряда — нет."""
    return {k: v for k, v in (st.get('const') or {}).items() if RE_OFFENCE.search(k) and not RE_STRUCT.search(k)}


def summon_stats(skill, level):
    """Свои статы умения призыва, которые получает его приспешник ({код: число}): постоянные статы наборов и статы
    уровня камня — «Келари, Порочные пески»: base_critical_strike_multiplier_+ 50 (окно игры: прибавка крита +190% =
    100 приспешника + 50 Келари + 40 дерева)."""
    out = {}
    for st in skill.get('sets') or ():
        row = level_row(st['lv'], level) or {}
        for sid, v in list((st.get('const') or {}).items()) + list((row.get('stats') or {}).items()):
            if RE_OFFENCE.search(sid) and not RE_STRUCT.search(sid):
                out[sid] = out.get(sid, 0) + v
    return out


def _left_out(sets, used):
    """Наборы статов умения, которые в счёт не вошли: их ярлыки игры (или id)."""
    return [s.get('label') or s['id'] for s in sets if s is not used and s.get('label') != DOT_PART]


def skill_source(data, gid, level, part=None, bound='low'):
    """Своё умение героя (чары, урон во времени) на уровне камня: {skill, name, holder hero, mode cast, level, tags,
    hit {тип: [мин, макс]}, dot {тип: в секунду}, crit %, time с, cd с, notes} или None (урона нет). Атака героя —
    от оружия: базы оружия в копии вещи программа пока не разбирает — такой источник не считается (notes у вызова).
    part — ярлык части умения (damaging_set)."""
    sk = data['skills'][gid]
    per = level_row(sk.get('per') or {}, level) or {}
    got = damaging_set(sk['sets'], level, part=part, bound=bound)
    if not got:
        return None
    st, row, hit, dot = got
    if 'DamageOverTime' in sk.get('types', ()) and 'fire' in hit and 'fire' in dot:         # удара нет: только поджигает (RULES igniteOnly)
        hit, dot = {}, dict(dot, fire=dot['fire'] + sum(hit['fire']) / 2.0 * RULES['igniteOnly']['value'])
    left = _left_out(sk['sets'], st)
    return {'skill': gid, 'name': sk.get('name'), 'holder': 'hero', 'mode': 'cast', 'actor': 'hero', 'level': level,
            'part': st.get('label'), 'set': st.get('id'), 'tags': part_tags(sk, st), 'hit': hit, 'dot': dot,
            'crit': part_crit(sk, st, row, level), 'cap': limit_cap(sk, st), 'stats': skill_stats(st),
            'time': (sk.get('cast') or 0) / 1000.0, 'cd': (per.get('cd') or 0) / 1000.0, 'uses': per.get('uses') or 0,
            'count': 1,
            'notes': ['не в счёте: %s' % ', '.join(left)] if left else []}


def minion_skill_source(data, mid, gid, level, part=None, bound='low'):
    """Умение приспешника mid на его уровне: атака — урон приспешника таблицы уровня, чары — формула чар уровня.
    part — ярлык части умения (damaging_set), bound — low / high (правила, которых никто не знает, — в ширину)."""
    mon = data['monsters'][mid]
    sk = data['skills'].get(gid)
    if not sk:
        return None
    per = level_row(sk.get('per') or {}, 1) or {}
    attack = 'attack' in tags_of(sk)
    got = damaging_set(sk['sets'], level, minion=mon, data=data, attack=attack, part=part, bound=bound, mid=mid)
    if not got:
        return None
    st, row, hit, dot = got
    left = _left_out(sk['sets'], st)
    if attack:
        time = (mon.get('aspd') or 1000) / 1000.0 / (1 + (per.get('aspm') or 0) / 100.0)
    else:
        time = (sk.get('cast') or 1000) / 1000.0
    return {'skill': gid, 'name': sk.get('name'), 'holder': 'minion', 'minion': mid, 'minionName': mon.get('name'),
            'level': level, 'part': st.get('label'), 'set': st.get('id'), 'tags': part_tags(sk, st), 'hit': hit,
            'dot': dot,
            'cap': limit_cap(sk, st), 'stats': skill_stats(st),
            'crit': part_crit(sk, st, row, 1) or (mon.get('crit') or 0),
            'time': time, 'cd': (per.get('cd') or 0) / 1000.0, 'uses': per.get('uses') or 0,
            'notes': ['не в счёте: %s' % ', '.join(left)] if left else []}


def extra_parts(data, gid, used, level, mid=None, bound='high'):
    """Части умения сверх той, что в low, — для high: [источник части + count, alt]. Вторая часть бьёт за применение
    столько раз, сколько говорит стат главного набора «… created» (RULES partCount: 12 клинков «Извержения»), иначе раз;
    вариант при условии (ярлык с Infused) — alt: вместо главной части, если сильнее. Урона нет — части нет."""
    sk = data['skills'].get(gid) or {}
    sets = sk.get('sets') or []
    count = 1
    for k, v in sorted(((sets[0] if sets else {}).get('const') or {}).items()):
        if re.search(RULES['partCount']['value'], k) and isinstance(v, (int, float)) and v > 0:
            count = v
    out = []
    for st in sets:
        label = st.get('label')
        if st.get('id') == used or label == DOT_PART or label is None:
            continue
        src = (minion_skill_source(data, mid, gid, level, part=label, bound=bound) if mid
               else skill_source(data, gid, level, part=label, bound=bound))
        if src is None or src.get('set') != st.get('id'):
            continue
        alt = 'Infused' in str(label)
        # часть берёт статы главного набора (RULES partInherits; выгрузка skills.json пишет их и у частей: рост
        # «Обмана» — и у взрыва копии)
        src.update(count=1 if alt else count, alt=alt, stats=merge(skill_stats(sets[0]), src.get('stats')))
        out.append(src)
    return out


def commandables(data, mid):
    """Умения приспешника, которые выполняются только по приказу, по порядку (их номер — у стата приказа)."""
    out = []
    for gid in data['monsters'][mid].get('skills') or ():
        sk = data['skills'].get(gid) or {}
        if any(COMMANDABLE in (st.get('flags') or ()) for st in sk.get('sets') or ()):
            out.append(gid)
    return out


def calls(data, gems, keys):
    """Приказы камней героя keys: {ключ камня: (id умения приспешника, секунд героя на приказ)}. Приказ — свойство камня призыва («Келари»
    сама) или отдельного камня («Kelari's Deception»): номер умения говорит стат приказа, а чьё оно — камень призыва или имя умения."""
    out, minions = {}, data.get('minions') or {}
    whose = {key: [mid for gid in (gems.get(key) or {}).get('skills') or () for mid in minions.get(gid) or ()] for key in keys}
    for key in keys:
        gem = gems.get(key) or {}
        for gid in gem.get('skills') or ():
            sk = data['skills'].get(gid) or {}
            if not any('skill_is_command' in (st.get('flags') or ()) for st in sk.get('sets') or ()):
                continue
            idx = int((sk['sets'][0].get('const') or {}).get(COMMAND_INDEX, 0))
            for owner, mids in whose.items():
                for mid in mids:
                    ask = commandables(data, mid)
                    if idx < len(ask) and (owner == key or (data['skills'].get(ask[idx]) or {}).get('name') == gem.get('name')):
                        out.setdefault(key, (ask[idx], (sk.get('cast') or 0) / 1000.0))
    return out


# --- источники героя ---------------------------------------------------------------------------------------------
def hero_sources(data, gems, skills, bound='low'):
    """Все источники урона героя и обстановка счёта. skills — [{gem — ключ камня каталога, level — уровень камня,
    levelHigh — уровень для high (heroinput: чего не знает никто), supports — ключи камней поддержки в его гнёздах,
    count — сколько приспешников (по умолчанию 1)}]. bound — low (только то, что попадает наверняка) или high (у
    источника extra — прочие части умения, extra_parts; правила, которых не знает никто, — в большую сторону).
    -> (источники, {persistentTypes — сколько разных постоянных призывов, notes — что не посчитано и почему, unseen — камни, чей
    приспешник бьёт, а кто он — данные умения не говорят: приручённый зверь, призрак; подношение не бьёт}).
    Источник: {skill, name, holder hero|minion, mode cast|auto|command, actor, level, tags, hit, dot, crit, time, cd,
    count, own — прибавки самого умения (поддержки камня; приспешнику — и свои статы умения призыва), heroTime — у
    приказа: сотворение приказа героем, notes}."""
    out, notes, summons, commands, persistent, unseen = [], [], {}, [], set(), []
    minions = data.get('minions') or {}
    for entry in skills or ():
        gem = gems.get(entry.get('gem')) or {}
        level = (entry.get('levelHigh') if bound == 'high' else None) or entry.get('level') or 1
        own = support_mods(data, gems, entry.get('supports') or ())
        count = entry.get('count') or 1
        for gid in gem.get('skills') or ():
            sk = data['skills'].get(gid)
            if not sk or sk.get('support'):
                continue
            if gid in minions:
                if 'Persistent' in sk.get('types', ()):
                    persistent.add(gid)
                # приспешнику — поддержки камня и свои статы умения призыва
                mown = merge(own, summon_stats(sk, level))
                for mid in minions[gid]:
                    lv = minion_level(level)
                    summons.setdefault(mid, (entry.get('gem'), lv, mown, count))
                    actor = 'minion:%s' % mid
                    for mg in data['monsters'][mid].get('skills') or ():
                        if mg in commandables(data, mid):
                            continue
                        src = minion_skill_source(data, mid, mg, lv, bound=bound)
                        if src:
                            src.update(mode='auto', actor=actor, count=count, own=dict(mown), gem=entry.get('gem'))
                            if bound == 'high':
                                src['extra'] = extra_parts(data, mg, src['set'], lv, mid, bound)
                            out.append(src)
            elif any('skill_is_command' in (st.get('flags') or ()) for st in sk['sets']):
                commands.append((entry.get('gem'), gem.get('name'), gid, sk, own))
            elif {'Minion', 'CreatesMinion'} & set(sk.get('types') or ()):
                notes.append('%s — призыв без связи с монстром в данных (монстра выбирает игрок или связи нет): урон '
                             'не в счёте' % (entry.get('title') or gem.get('name') or gid))
                if 'CreatesMinion' in sk['types'] and 'Offering' not in sk['types']:
                    unseen.append(entry.get('gem'))
            else:
                src = skill_source(data, gid, level, bound=bound)
                if src:
                    src.update(own=dict(own), gem=entry.get('gem'))
                    if bound == 'high':
                        src['extra'] = extra_parts(data, gid, src['set'], level, None, bound)
                    out.append(src)
                elif 'Attack' in sk.get('types', ()):
                    notes.append('%s: атака героя — урон оружия программа пока не разбирает' % (sk.get('name') or gid))
    for key, gname, gid, sk, own in commands:
        idx = int((sk['sets'][0].get('const') or {}).get(COMMAND_INDEX, 0))
        target = None
        for mid, (skey, lv, sown, count) in summons.items():
            cms = commandables(data, mid)
            if idx >= len(cms):
                continue
            # приказ своего камня призыва — его приспешнику; приказ отдельного камня — приспешнику, чьё умение под
            # этим номером называется как камень («Kelari's Deception»)
            if skey == key or (data['skills'].get(cms[idx]) or {}).get('name') == gname:
                target = (mid, cms[idx], lv, sown)
                break
        if not target:
            notes.append('%s: приказ без приспешника у героя' % (gname or gid))
            continue
        mid, mg, lv, sown = target
        src = minion_skill_source(data, mid, mg, lv, bound=bound)
        if src:
            if bound == 'high':
                src['extra'] = extra_parts(data, mg, src['set'], lv, mid, bound)
            # поддержки камня призыва действуют на приспешника и его умения; поддержки отдельного камня приказа —
            # правило неизвестно: не в счёте (бой не короче), названы
            if own and summons[mid][0] != key:
                src['notes'] = src['notes'] + ['поддержки камня приказа «%s» не в счёте' % (gname or gid)]
            src.update(mode='command', actor='minion:%s' % mid, count=1, own=dict(sown), gem=key,
                       summonGem=summons[mid][0], heroTime=(sk.get('cast') or 0) / 1000.0)
            out.append(src)
    return out, {'persistentTypes': len(persistent), 'notes': notes, 'unseen': unseen}


# --- прибавки --------------------------------------------------------------------------------------------------------
def tree_mods(values, nodes):
    """Статы игры взятых узлов дерева и Восхождения: {код: сумма} (values — treevalues.json)."""
    out = {}
    for nid in nodes or ():
        for sid, v in (values or {}).get(nid) or ():
            out[sid] = out.get(sid, 0) + v
    return out


def support_mods(data, gems, keys):
    """Статы поддержек (постоянные статы и флаги их наборов, уровень 1): {код: сумма}. keys — ключи камней
    поддержки каталога."""
    out = {}
    for key in keys or ():
        for gid in (gems.get(key) or {}).get('skills') or ():
            sk = data['skills'].get(gid)
            if not sk or not sk.get('support'):
                continue
            for st in sk['sets']:
                for sid, v in (st.get('const') or {}).items():
                    out[sid] = out.get(sid, 0) + v
                for sid in st.get('flags') or ():
                    out[sid] = out.get(sid, 0) or 1
                row = level_row(st['lv'], 1) or {}
                for sid, v in (row.get('stats') or {}).items():
                    out[sid] = out.get(sid, 0) + v
    return out


def merge(*many):
    out = {}
    for m in many:
        for sid, v in (m or {}).items():
            out[sid] = out.get(sid, 0) + v
    return out


def _applies(rule, src, dtype=None, own=False):
    """Действует ли стат на источник. own — свой стат умения (поддержка камня, стат самого умения или призыва): стат
    героя в нём действует на того, кто применяет умение («Тяжесть», +50% крита Келари — приспешнику)."""
    holder = rule.get('holder')
    if holder and holder != src['holder'] and not (own and holder == 'hero'):
        return False
    if rule.get('tag') and rule['tag'] not in src['tags']:
        return False
    if rule.get('type') and dtype is not None and dtype not in rule['type']:
        return False
    return True


def _grown(sid, v):
    """Свой стат умения, который растёт по ходу боя или действует при условии, — на пределе (high, RULES growthHigh):
    (что, к чему, число) или None."""
    if sid in RULES['growthPerUse']['value']:
        return 'more', {}, RULES['growthPerUse']['value'][sid]
    cap = RULES['growthHigh']['value']
    if sid.endswith('_per_rage') and sid in cap:
        return 'speed', {'tag': 'attack'}, v * cap[sid]
    if sid.endswith('_final_vs_burning_enemies'):
        return 'more', {}, v
    return None


def scaled(src, mods, context=None, bound='low', grow=True):
    """Одно применение источника с прибавками: {hit {тип: среднее}, range {тип: [мин, макс]}, dot {тип: в секунду},
    crit (доля), critBonus (доля), time (с), cd (с), pen {тип: %}, ignore [типы], used [коды статов], unknown [коды]}.
    mods — прибавки героя (дерево, вещи); свои статы умения (own — поддержки камня и статы призыва, stats — статы
    самого умения) источник несёт сам. Окно игры показывает мин и макс целыми и средний удар — от целых; ядро не
    округляет (разница меньше 0,5 на тип). bound high — свои статы роста и условия на пределе (_grown); grow False —
    рост по применениям (RULES growthPerUse) не считается здесь: его считает бой по шагам (one_attack)."""
    context = context or {}
    used, unknown = set(), set()
    inc_t, more_t = {t: 0.0 for t in TYPES}, {t: 1.0 for t in TYPES}
    more_max = 1.0
    gains = []
    speed = cdr = crit_inc = crit_bonus = 0.0
    pen, ignore = {t: 0.0 for t in TYPES}, set()
    stats = [(sid, v, False) for sid, v in (mods or {}).items()]
    stats += [(sid, v, True) for sid, v in merge(src.get('own'), src.get('stats')).items()]
    present = set(src.get('hit') or ()) | set(src.get('dot') or ())    # типы урона источника
    for sid, v, own in stats:                                            # урон «в придачу» даёт свои типы
        rule = MODS.get(sid)
        if rule and rule[0] == 'gain' and _applies(rule[1], src, own=own) and present & set(rule[1]['from']):
            present.add(rule[1]['to'])
    for sid, v, own in stats:
        rule = MODS.get(sid)
        if not grow and sid in RULES['growthPerUse']['value']:
            continue
        if rule is None and bound == 'high' and own and _grown(sid, v):
            what, scope, v = _grown(sid, v)
            rule = (what, scope)
        if rule is None:
            if RE_OFFENCE.search(sid) and not RE_NOT_LIFE.search(sid):
                unknown.add(sid)
            continue
        what, scope = rule
        if scope.get('per'):
            v = v * (context.get(scope['per']) or 0)
            if not v:
                continue
        if not _applies(scope, src, own=own):
            continue
        hit_any = False
        if what in ('inc', 'more', 'pen', 'ignore'):
            for t in TYPES:
                if t not in present or (scope.get('type') and t not in scope['type']):
                    continue
                hit_any = True
                if what == 'inc':
                    inc_t[t] += v
                elif what == 'more':
                    more_t[t] *= 1 + v / 100.0
                elif what == 'pen':
                    pen[t] += v
                elif v:
                    ignore.add(t)
        elif what == 'moreMax':
            if 'physical' in (src.get('hit') or {}):
                more_max *= 1 + v / 100.0
                hit_any = True
        elif what == 'gain':
            if set(src.get('hit') or ()) & set(scope['from']):
                gains.append((scope['from'], scope['to'], v))
                hit_any = True
        elif what == 'speed':
            speed += v
            hit_any = True
        elif what == 'cdr':
            cdr += v
            hit_any = True
        elif what == 'crit':
            crit_inc += v
            hit_any = True
        elif what == 'critBonus':
            crit_bonus += v
            hit_any = True
        if hit_any:
            used.add(sid)
    raw = {t: [lo, hi] for t, (lo, hi) in (src.get('hit') or {}).items()}
    base = {t: [lo, hi * (more_max if t == 'physical' else 1.0)] for t, (lo, hi) in raw.items()}
    # урон «в придачу» — от базы (до «увеличений» и до «Тяжести»: окно игры — хаос 197–295 при физическом
    # 1968–3832, у хаоса разброс базы), его тип получает «увеличения» своего типа (так урон не больше)
    extra = {}
    for frm, to, v in gains:
        for t in frm:
            if t in raw:
                lo, hi = raw[t]
                cur = extra.setdefault(to, [0.0, 0.0])
                cur[0] += lo * v / 100.0
                cur[1] += hi * v / 100.0
    rng = {}
    for part in (base, extra):
        for t, (lo, hi) in part.items():
            k = (1 + inc_t[t] / 100.0) * more_t[t]
            cur = rng.setdefault(t, [0.0, 0.0])
            cur[0] += lo * k
            cur[1] += hi * k
    hit = {t: (lo + hi) / 2.0 for t, (lo, hi) in rng.items()}
    dot = {t: v * (1 + inc_t[t] / 100.0) * more_t[t] for t, v in (src.get('dot') or {}).items()}
    crit = min(1.0, (src.get('crit') or 0) / 100.0 * (1 + crit_inc / 100.0))
    bonus = (RULES['critBonus']['value'][src['holder']] + crit_bonus) / 100.0
    time = (src.get('time') or 0) / (1 + speed / 100.0) if src.get('time') else 0.0
    cd = (src.get('cd') or 0) / (1 + cdr / 100.0) if src.get('cd') else 0.0
    if cd and (src.get('uses') or 0) <= 1:
        tick = RULES['serverTick']['value']
        cd = math.ceil(cd / tick - 1e-9) * tick
    return {'hit': hit, 'range': rng, 'dot': dot, 'crit': crit, 'critBonus': bonus, 'time': time, 'cd': cd,
            'pen': pen, 'ignore': sorted(ignore), 'used': sorted(used), 'unknown': sorted(unknown)}


def rate_of(src, speed=0.0, cdr=0.0):
    """Применений в секунду одного источника без соседей: 1 / (время действия / (1 + скорость)), не чаще одного за
    перезарядку (/ (1 + скорость перезарядки)); запасённые применения длинный бой не ускоряют — восстанавливаются по
    одному."""
    t = src.get('time') or 0
    r = (1 + speed / 100.0) / t if t > 0 else 0.0
    cd = src.get('cd') or 0
    if cd > 0:
        r_cd = (1 + cdr / 100.0) / cd
        r = min(r, r_cd) if r else r_cd
    return r


# --- босс ------------------------------------------------------------------------------------------------------------
RARITIES = ('normal', 'magic', 'rare', 'unique')


def boss_rarity(data, mid, rarity=None):
    """Редкость босса: названная, а нет её — своя: игра ставит его редким монстром (командиры лиги: поле rarity), иначе он
    уникальный."""
    return rarity or (data['monsters'].get(mid) or {}).get('rarity') or 'unique'


def boss_resist(data, mid, rarity=None):
    """Сопротивления монстра {тип: %} по его редкости (boss_rarity)."""
    i = RARITIES.index(boss_rarity(data, mid, rarity))
    return {t: v[i] for t, v in ((data['monsters'].get(mid) or {}).get('res') or {}).items()}


def boss_pool(data, mid, level, rarity=None, life_more=0.0):
    """Запас монстра: {life, es, armour, evasion}. Здоровье = здоровье таблицы уровня × множитель разновидности
    (LifeMultiplier, %) × (1 + «more» редкости / 100: у уникального +2800%) × (1 + «more» здоровья путевого камня /
    100). Энергощит = здоровье таблицы × множитель × энергощит вида (% от здоровья) × (1 + «more» редкости: +400%).
    Броня и уклонение = таблица уровня × (1 + своё вида / 100). Сверено с poe2db (здоровье без редкости — до единицы)
    и с опубликованными: Ксешт уровня 82 — 13,76 млн против «~14,5 млн» руководства timesaver.gg к 0.5.4c."""
    mon = data['monsters'][mid]
    base = level_value(data, 'life', level) * mon['life'] / 100.0
    rr = (data.get('rarity') or {}).get(boss_rarity(data, mid, rarity)) or {}
    life = base * (1 + rr.get('life', 0) / 100.0) * (1 + life_more / 100.0)
    es = base * (mon.get('esLife') or 0) / 100.0 * (1 + rr.get('es', 0) / 100.0)
    return {'life': life, 'es': es,
            'armour': level_value(data, 'armour', level) * (1 + (mon.get('armour') or 0) / 100.0),
            'evasion': level_value(data, 'evasion', level) * (1 + (mon.get('evasion') or 0) / 100.0)}


def boss_life(data, mid, level, rarity=None, life_more=0.0):
    """Здоровье и энергощит монстра вместе (boss_pool)."""
    p = boss_pool(data, mid, level, rarity, life_more)
    return p['life'] + p['es']


def use_damage(s, resist, armour=0.0, scale=1.0):
    """Урон одного применения по боссу (с критом, сопротивлениями и бронёй против физического удара) и урон во
    времени в секунду. Снижение бронёй — по среднему удару без крита (с критом удар больше и снижение меньше: так урон
    не больше). scale — множитель удара до брони (рост по применениям: броня режет удар по его величине)."""
    def taken(t):
        if t in s['ignore']:
            return 1.0
        return 1 - (resist.get(t, 0) - s['pen'].get(t, 0)) / 100.0
    hit = 0.0
    for t, v in s['hit'].items():
        v = v * scale
        k = taken(t)
        if t == 'physical' and armour > 0 and v > 0:
            a = RULES['armour']['value']
            k *= 1 - min(a['cap'] / 100.0, armour / (armour + a['ratio'] * v))
        hit += v * k
    hit *= 1 + s['crit'] * s['critBonus']
    dot = sum(v * taken(t) for t, v in s['dot'].items())
    return hit, dot


def schedule(srcs, uses):
    """Сколько раз в секунду применяется каждый источник, если каждый делает одно действие за раз и в лучшем порядке.
    uses — [(урон применения, время действия, перезарядка)] по srcs. Порядок: больше урона за секунду действия —
    раньше (у приказа — за секунду времени героя); не чаще перезарядки и предела (cap); приказ занимает и героя
    (heroTime), и приспешника. Обычные умения приспешника — у
    каждого из count приспешников своё время; приказ выполняет один из них. -> [применений в секунду]."""
    free = {}

    def worth(i):
        # урон за секунду того времени, которого мало: у приказа — времени героя (оно одно на все приказы)
        dmg, t, _cd = uses[i]
        busy = srcs[i].get('heroTime') if srcs[i].get('mode') == 'command' and srcs[i].get('heroTime') else t
        return dmg / busy if busy else 0.0
    order = sorted(range(len(srcs)), key=lambda i: -worth(i))
    rates = [0.0] * len(srcs)
    # сначала приказы (у героя и у приспешника), потом своё у каждого
    for phase in ('command', 'rest'):
        for i in order:
            s = srcs[i]
            is_cmd = s.get('mode') == 'command'
            if (phase == 'command') != is_cmd:
                continue
            dmg, t, cd = uses[i]
            if t <= 0 or dmg <= 0:
                continue
            actor = s['actor']
            left = free.setdefault(actor, 1.0)
            r = left / t
            if cd > 0:
                r = min(r, 1.0 / cd)
            if s.get('cap'):
                r = min(r, s['cap'])
            if is_cmd and s.get('heroTime'):
                hero_left = free.setdefault('hero', 1.0)
                r = min(r, hero_left / s['heroTime'])
                free['hero'] = hero_left - r * s['heroTime']
            free[actor] = left - r * t
            if s.get('mode') == 'auto' and (s.get('count') or 1) > 1:
                # остальные приспешники того же вида — своё время целиком (без приказов)
                r = r + (s['count'] - 1) * (min(1.0 / t, 1.0 / cd) if cd > 0 else 1.0 / t)
            rates[i] = r
    return rates


def doubt_of(src):
    """Статы умения, из-за которых его число под сомнением (RE_DOUBT): урон задан не базой уровня."""
    return sorted(k for k in (src.get('stats') or {}) if RE_DOUBT.search(k))


def alone(src, time, cd):
    """Применений в секунду, если бьёт только этот источник: не чаще времени действия и перезарядки; приказ — ещё и
    не чаще сотворения приказа героем; обычное умение — у каждого из count приспешников."""
    if time <= 0:
        return 0.0
    r = 1.0 / time
    if cd > 0:
        r = min(r, 1.0 / cd)
    if src.get('cap'):
        r = min(r, src['cap'])
    if src.get('mode') == 'command' and src.get('heroTime'):
        r = min(r, 1.0 / src['heroTime'])
    if src.get('mode') == 'auto':
        r *= src.get('count') or 1
    return r


def scale_all(srcs, mods, context=None, bound='low', grow=True):
    """Прибавки источников героя — раз на героя (от босса они не зависят): [(scaled источника, [(часть, scaled части)])].
    Части — только у high (extra_parts); свои статы умения у части — те же, что у главной (поддержки, призыв)."""
    out = []
    for s in srcs:
        parts = []
        if bound == 'high':
            for p in s.get('extra') or ():
                parts.append((p, scaled(dict(p, own=s.get('own'), holder=s['holder']), mods, context, bound, grow)))
        out.append((scaled(s, mods, context, bound, grow), parts))
    return out


def _per_use(x, parts, res, armour):
    """Урон одного применения источника по боссу и урон во времени в секунду; у high — с прочими частями умения
    (вторая часть × сколько раз за применение; вариант alt — вместо главной части, если сильнее).
    -> (удар, в секунду, части [{part, count, hit, alt}])."""
    hit, dot = use_damage(x, res, armour)
    best, add, out = hit, 0.0, []
    for p, px in parts:
        ph, pd = use_damage(px, res, armour)
        if p.get('alt'):
            best = max(best, ph)
        else:
            add += (p.get('count') or 1) * ph
        dot += pd
        out.append({'part': p.get('part'), 'count': p.get('count') or 1, 'hit': ph, 'alt': bool(p.get('alt'))})
    return best + add, dot, out


def fight(data, srcs, mods, boss, level, context=None, rarity=None, life_more=0.0, bound='low', pre=None):
    """Время боя: {life, es, pool, dps, seconds, hits — сколько применений, rows [по источникам: hit, dot, rate, dps;
    aloneRate, aloneSeconds, aloneHits — если бьёт только оно; parts — части high; used, unknown, notes], unknown,
    resist, armour}. boss — полный id монстра, level — уровень боя, mods — прибавки героя (дерево, вещи); свои прибавки
    умений — в источниках (own); context — обстановка (hero_sources); life_more — «more» здоровья монстров путевого
    камня, %; bound — low / high (источники hero_sources того же bound); pre — scale_all тех же источников (чтобы не
    считать прибавки заново для каждого босса)."""
    res = boss_resist(data, boss, rarity)
    pool = boss_pool(data, boss, level, rarity, life_more)
    pre = pre if pre is not None else scale_all(srcs, mods, context, bound)
    uses, per = [], []
    for s, (x, parts) in zip(srcs, pre):
        hit, dot, got = _per_use(x, parts, res, pool['armour'])
        if doubt_of(s):
            hit, dot = 0.0, 0.0                       # число под сомнением — не в счёте
        uses.append((hit, x['time'], x['cd']))
        per.append((dot, got))
    rates = schedule(srcs, uses)
    rows = []
    whole = pool['life'] + pool['es']
    for s, (x, _p), (hit, t, cd), r, (dot, parts) in zip(srcs, pre, uses, rates, per):
        n = s.get('count') or 1
        total = hit * r + dot * n
        # это умение одно (остальные молчат): применений в секунду — без соседей по времени героя и приспешника
        alone_rate = alone(s, t, cd)
        alone_dps = hit * alone_rate + dot * n
        rows.append({'skill': s['skill'], 'name': s.get('name'), 'holder': s['holder'], 'mode': s.get('mode'),
                     'minion': s.get('minionName'), 'level': s.get('level'), 'count': n, 'hit': hit, 'dot': dot,
                     'rate': r, 'dps': total, 'aloneRate': alone_rate, 'parts': parts,
                     'aloneSeconds': (whole / alone_dps) if alone_dps > 0 else math.inf,
                     'aloneHits': (whole / alone_dps * alone_rate) if alone_dps > 0 else math.inf,
                     'used': x['used'], 'unknown': x['unknown'], 'doubt': doubt_of(s),
                     'notes': (s.get('notes') or []) + (['урон задан не базой (%s): не в счёте'
                                                         % ', '.join(doubt_of(s))] if doubt_of(s) else [])})
    total = sum(r['dps'] for r in rows)
    hits = sum(r['rate'] for r in rows)
    seconds = (whole / total) if total > 0 else math.inf
    return {'life': pool['life'], 'es': pool['es'], 'pool': whole, 'dps': total, 'seconds': seconds,
            'hits': hits * seconds if total > 0 else math.inf, 'rows': rows,
            'unknown': sorted(set(u for r in rows for u in r['unknown'])), 'resist': res, 'armour': pool['armour']}


def fight_range(data, low, high, mods, boss, level, context=None, rarity=None, life_more=0.0, notes=(), pre=None):
    """Диапазон времени боя: {life, es, pool, low: {dps, seconds, hits}, high: {…}, rows — по умениям: {skill, name,
    minion, mode, level, low: {hit, rate, dps, seconds}, high: {hit, rate, dps, seconds, parts}}, uncounted — что не в
    счёте и в high («не знаю» без границ, урон не базой), unknown — коды статов, которых ядро не знает, highOnly — рост
    и условия, которые в счёте только на пределе (в high), resist, armour}.
    low / high — источники hero_sources(…, 'low') и (…, 'high'). low — только то, что попадает наверняка: урон меньше,
    бой дольше; high — всё попадает и всё выросло; правило, которого не знает никто, — в ширину (меньшее в low).
    notes — что hero_sources не посчитал и почему (они же — в uncounted); pre — (scale_all low, scale_all high): раз на
    героя, а не на каждого босса."""
    pre = pre or (None, None)
    a = fight(data, low, mods, boss, level, context, rarity, life_more, 'low', pre[0])
    b = fight(data, high, mods, boss, level, context, rarity, life_more, 'high', pre[1])
    hb = {(r['skill'], r['minion'], r['mode']): r for r in b['rows']}
    rows, uncounted = [], []
    for ra in a['rows']:
        rb = hb.get((ra['skill'], ra['minion'], ra['mode'])) or {}

        def side(r):
            return {'hit': r.get('hit', 0.0), 'rate': r.get('rate', 0.0), 'dps': r.get('dps', 0.0),
                    'seconds': r.get('aloneSeconds', math.inf), 'parts': r.get('parts') or []}
        rows.append({'skill': ra['skill'], 'name': ra['name'], 'minion': ra['minion'], 'mode': ra['mode'],
                     'level': ra['level'], 'levelHigh': rb.get('level'), 'low': side(ra), 'high': side(rb),
                     'notes': ra['notes']})
        if ra['doubt']:
            uncounted.append({'what': ra['name'] or ra['skill'], 'why': 'урон задан не базой (%s)' % ', '.join(ra['doubt'])})
    for n in notes or ():
        uncounted.append({'what': n, 'why': ''})

    def total(f):
        return {'dps': f['dps'], 'seconds': f['seconds'], 'hits': f['hits']}
    # коды, которых не понял ни один счёт; рост и условия, которые счёт понял только на пределе (high)
    return {'life': a['life'], 'es': a['es'], 'pool': a['pool'], 'low': total(a), 'high': total(b), 'rows': rows,
            'uncounted': uncounted, 'unknown': sorted(b['unknown']),
            'highOnly': sorted(set(a['unknown']) - set(b['unknown'])), 'resist': a['resist'], 'armour': a['armour']}


# --- бой одной атакой по шагам ---------------------------------------------------------------------------------------
# Слова автора: «число к каждому типу атаки, если драться только ей… и брать лучший»; «валидно считать что я не
# промахнусь и буду бить не останавливаясь». Бой одной атакой — только она, без промахов и остановок, по шагам: заряды,
# перезарядка, время действия, рост по применениям подряд (атака одна — применения подряд по определению), части умения.
# Быстрая граница — всё, что может попасть, попало (источники high с частями); медленная — только то, что попадает
# наверняка (источники low, без частей).
SLOW_FROM = 1.1          # медленная граница дольше быстрой больше чем на 10% — время со словом «от»


def per_use_growth(src):
    """Рост урона по применениям подряд (RULES growthPerUse): (прибавка «more» за каждое прошлое применение, %, предел, %)
    или None — по своим статам умения (у части — и по статам главного набора, extra_parts)."""
    caps = RULES['growthPerUse']['value']
    for sid, v in sorted(merge(src.get('own'), src.get('stats')).items()):
        if sid in caps and v:
            return float(v), float(caps[sid])
    return None


def _grow(g, k):
    """Множитель k-го применения подряд (k с 1)."""
    return 1.0 + min(g[0] * (k - 1), g[1]) / 100.0 if g else 1.0


def one_attack(s, x, parts, res, armour, whole, keep=12):
    """Бой одной атакой по шагам: {seconds, uses, left — запас босса после каждого из первых keep применений}; урона
    нет — seconds = inf.

    s — источник (hero_sources), x — его прибавки (scaled с grow=False), parts — [(часть, её прибавки)]: у быстрой
    границы — прочие части умения (extra_parts: вторая часть — count раз за применение, alt — вместо главной, если
    сильнее; часть из RULES partFromSecond — со второго применения), у медленной — пусто. Время: приказ героя (heroTime)
    — только перед первым применением, дальше герой отдаёт приказ, пока приспешник занят; применение — время действия
    (time); заряды (uses) и перезарядка (cd): заряд восстанавливается по одному, отсчёт — с первого потраченного; предел
    (cap) — не чаще; приспешников count — каждый бьёт сам. Удар — в конце действия. Урон во времени — с первого удара,
    одна штука (не складывается). Рост по применениям подряд — у каждого применения свой множитель (RULES
    growthPerUse)."""
    hit, dot = use_damage(x, res, armour)
    g = per_use_growth(s)
    n = s.get('count') or 1
    split = []                                  # (part, её прибавки, рост, со второго)
    for p, px in parts:
        dot += use_damage(px, res, armour)[1]
        split.append((p, px, per_use_growth(p) or g, p.get('set') in RULES['partFromSecond']['value']))
    memo = {}

    def damage(k):
        # броня режет физический удар по его величине — удар k-го применения уже выросший (scale)
        if k in memo:
            return memo[k]
        main = use_damage(x, res, armour, _grow(g, k))[0] if g else hit
        add = 0.0
        for p, px, pg, second in split:
            if second and k < 2:
                continue
            ph = use_damage(px, res, armour, _grow(pg, k))[0]
            if p.get('alt'):
                main = max(main, ph)
            else:
                add += (p.get('count') or 1) * ph
        memo[k] = (main + add) * n
        return memo[k]
    r = dot * n
    a = x.get('time') or 0.0
    if s.get('cap'):
        a = max(a, 1.0 / s['cap'])
    if a <= 0 or (damage(1) <= 0 and r <= 0) or not whole or whole <= 0:
        return {'seconds': math.inf, 'uses': 0, 'left': []}
    cd = x.get('cd') or 0.0
    cmax = max(1, int(s.get('uses') or 0))
    free = (s.get('heroTime') or 0.0) if s.get('mode') == 'command' else 0.0
    charges, back = cmax, None
    hp, k, last, left = float(whole), 0, None, []
    # шагов по одному — пока растёт урон и пока не кончатся заряды, дальше — равный шаг (ниже)
    grown = math.ceil(g[1] / g[0]) + 1 if g and g[0] > 0 else 1
    steady = max(grown, 2 if split else 1, cmax + 2)
    while True:
        if cd > 0:
            while back is not None and back <= free + 1e-9:
                charges += 1
                back = back + cd if charges < cmax else None
            if charges == 0:
                free = back
                continue
            charges -= 1
            if back is None:
                back = free + cd
        k += 1
        end = free + a
        if last is not None and r > 0 and hp <= r * (end - last):
            return {'seconds': last + hp / r, 'uses': k - 1, 'left': left}
        if last is not None:
            hp -= r * (end - last)
        hp -= damage(k)
        if len(left) < keep:
            left.append(max(0.0, hp))
        last, free = end, end
        if hp <= 0:
            return {'seconds': end, 'uses': k, 'left': left}
        if k >= steady:
            break
    # равный шаг: урон применения больше не меняется; шаг — время действия или перезарядка (что дольше)
    d = damage(k + 1)
    step = a if cd <= 0 or cd < a else cd
    nxt = (max(free, back) if (cd > 0 and charges == 0 and back is not None) else free) + a
    R0 = hp - r * (nxt - last)
    if R0 <= 0:
        return {'seconds': last + hp / r, 'uses': k, 'left': left}
    if R0 - d <= 0:
        return {'seconds': nxt, 'uses': k + 1, 'left': left}
    per = d + r * step
    i = 1 + math.ceil((R0 - d) / per - 1e-12)
    before = R0 - d - (i - 2) * per             # остаток после удара i − 1
    land = nxt + (i - 1) * step
    if r > 0 and before - r * step <= 0:
        return {'seconds': land - step + before / r, 'uses': k + i - 1, 'left': left}
    return {'seconds': land, 'uses': k + i, 'left': left}


def attack_times(data, low, high, boss, level, pre_low, pre_high, rarity=None, life_more=0.0):
    """Время боя одной атакой у каждого источника героя: [{skill, gem, mode, minion, name — английское имя умения
    приспешника или своего, fast — быстрая граница, slow — медленная: {seconds, uses, left}}], по возрастанию быстрой.
    low / high — источники hero_sources того же героя, pre_low / pre_high — scale_all с grow=False. Источник, урон
    которого задан не базой (doubt_of), — нет."""
    res = boss_resist(data, boss, rarity)
    pool = boss_pool(data, boss, level, rarity, life_more)
    whole = pool['life'] + pool['es']
    hb = {(s['skill'], s.get('minion'), s.get('mode')): (s, x) for s, x in zip(high, pre_high)}
    out = []
    for s, (xl, _p) in zip(low, pre_low):
        if doubt_of(s):
            continue
        sh, (xh, parts) = hb.get((s['skill'], s.get('minion'), s.get('mode'))) or (s, (xl, []))
        fast = one_attack(sh, xh, parts, res, pool['armour'], whole)
        slow = one_attack(s, xl, [], res, pool['armour'], whole)
        if math.isinf(fast['seconds']) and math.isinf(slow['seconds']):
            continue
        out.append({'skill': s['skill'], 'gem': s.get('gem'), 'summonGem': s.get('summonGem'), 'mode': s.get('mode'),
                    'minion': s.get('minion'), 'name': s.get('name'), 'fast': fast, 'slow': slow})
    out.sort(key=lambda a: a['fast']['seconds'])
    return out


def zone_slots(records, here, placed, name_of=None):
    """Кто бьётся в бою, по монстрам зоны: records — id монстров каждой записи боя (по порядку боссов боя), here — id
    монстров зоны (areas.json, bosses), placed — id, что стоят хоть в одной зоне каталога. У записи в бою — её id, что
    стоят в зоне, и id, что не стоят ни в одной зоне: форма, в которую босс переходит в бою (у Тавакая «Павший» и
    «Поглощённый», у Короля в тумане — вторая фаза; poe2wiki), или босс пары, которого игра ставит сама; id, что стоят
    только в других зонах, — вариант того же босса для другой карты (у Тецкатля — VaalStatueBossMAP и …MAP2), не этот
    бой. Несколько id записи в зоне с одним именем монстра (name_of) — варианты одного босса: место одно, бой — с тем,
    что дольше (сторона риска); с разными именами — разные боссы (пара одной записи: Изольда и Хельдра). [[id-варианты
    одного места]] по порядку — места боя подряд; None — у какой-то записи в зоне нет ни одного её монстра."""
    here = set(here or ())
    out = []
    for ids in records:
        got = [i for i in ids if i in here]
        loose = [i for i in ids if i not in placed]
        if not got and not loose:
            return None
        same = {}
        for i in got:
            same.setdefault(name_of(i) if name_of else i, []).append(i)
        out.extend(same.values())
        out.extend([i] for i in loose)
    return out


def combine(lists, how='sum'):
    """Атаки (attack_times) против нескольких монстров одним списком: how 'sum' — бой подряд (время каждой атаки —
    сумма), 'max' — один из вариантов, тот, что дольше (быстрая и медленная граница — каждая дольшая). Атака, которой
    нет против одного из них (урона по нему нет), — не атака этого боя. По возрастанию быстрой границы."""
    if len(lists) == 1:
        return lists[0]
    out, seen = {}, {}
    for attacks in lists:
        for a in attacks:
            k = (a['skill'], a.get('minion'), a.get('mode'))
            seen[k] = seen.get(k, 0) + 1
            cur = out.get(k)
            if cur is None:
                out[k] = dict(a, fast=dict(a['fast']), slow=dict(a['slow']))
                continue
            for b in ('fast', 'slow'):
                if how == 'sum':
                    cur[b]['seconds'] += a[b]['seconds']
                elif a[b]['seconds'] > cur[b]['seconds']:
                    cur[b] = dict(a[b])
    return sorted((a for k, a in out.items() if seen[k] == len(lists)), key=lambda a: a['fast']['seconds'])


WHOLE = 'whole'         # вместо умения атаки: бой всем уроном героя сразу (bossfight.Counted)


def fight_time(attacks, name_of, top=3):
    """Время боя для страницы: {best: {name, seconds, from}, top: [до top лучших атак с разными именами]} или None —
    урона нет. name_of(атака) — имя атаки на языке страницы (у одноимённых — лучшая); from — медленная граница дольше
    быстрой больше чем на 10% (SLOW_FROM): время со словом «от». best всем уроном сразу (WHOLE) — без имени: name —
    None; среди top его нет."""
    rows, seen, best = [], set(), None
    for a in attacks:
        if math.isinf(a['fast']['seconds']):
            continue
        whole = a['skill'] == WHOLE
        row = {'name': None if whole else name_of(a), 'seconds': a['fast']['seconds'],
               'from': bool(a['slow']['seconds'] > a['fast']['seconds'] * SLOW_FROM)}
        best = best or row
        if not whole and row['name'] not in seen and len(rows) < top:
            seen.add(row['name'])
            rows.append(row)
    return {'best': best, 'top': rows} if best else None
