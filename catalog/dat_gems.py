# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Камни умений и поддержки из таблиц самой игры — skill_gems.json и skills.json в формате выгрузки repoe-fork, но только
с теми полями, которые читают catalog/build.py (build_gems, gem_spirit, gem_reserve), catalog/build_damage.py
(set_labels) и проверка формата источников catalog/refresh.py (SHAPES).

skill_gems.json — {путь камня: запись}: строка таблицы SkillGems, ключ — BaseItemTypes.Id её BaseItemType; ключи по
порядку sorted(), как у repoe-fork (сборщик даёт короткий ключ первому из камней с одним последним словом пути).
  base_item.id, display_name  BaseItemTypes.Id, Name (SkillGems.BaseItemType)
  gem_type                    SkillGems.GemType: 0 — active, 1 — support, 2 — spirit (слова repoe-fork; в схеме — META)
  color                       SkillGems.GemColour: 1 — r, 2 — g, 3 — b, 4 — w (другое число — None)
  crafting_level              SkillGems.CraftingLevel
  requirement_weights         SkillGems.StrengthRequirementPercent, DexterityRequirementPercent,
                              IntelligenceRequirementPercent -> strength, dexterity, intelligence
  tags                        GemTags.Id по GemEffects.GemTags (первый из SkillGems.GemEffects; в 1.0.0.2 он у камня один)
  grants_skills               GrantedEffects.Id по GemEffects.GrantedEffect, затем по GemEffects.AdditionalGrantedEffects
  icon_dds_file               камень поддержки (GemType 1) — SupportGems.Icon (строка SupportGems с SkillGem = этот
                              камень; нет строки — None); остальные — ActiveSkills.Icon_DDSFile умения
                              GemEffects.GrantedEffect -> GrantedEffects.ActiveSkill
  ascendancy_nodes            своё поле (у repoe-fork его нет): узлы восхождений, которые дают это умение, — PassiveSkills.Id
                              строк, где GrantedSkill — этот камень и назван Ascendancy; таких узлов нет — нет и поля. По имени
                              самого камня умение восхождения не узнать: SkillGemAscendancy… зовётся 71 из 97 (1.0.1)
  categories                  своё поле: категории камня поддержки — SupportGemFamily.Id по SupportGems.Family (строка SupportGems с
                              SkillGem = этот камень). Двух камней одной категории игра в одно умение не вставит, и это не одни
                              ступени одного камня: «Scouring Flame» и «Searing Flame I» — одна категория (1.0.1: таких 80 из 453).
                              Категории у камня нет — нет и поля
  weapon_pairs                своё поле: умение, которое герою даёт само оружие в руках, — при каком: [[класс основной руки, класс
                              второй], …] (CharacterMeleeSkills: MainHand и OffHand → WieldableClasses → ItemClasses.Id; «Any» —
                              любой). «Parry» дают щит [«Any», «Buckler»] и пара мечей [«One Hand Sword», «One Hand Sword»], а
                              один меч — нет. Умения в этой таблице нет — нет и поля
  companions                  своё поле у камня приручённого зверя («Companion: {0}» — умение ActiveSkills.Id = BEAST_SKILL): какую долю
                              всего духа героя удерживает зверь, в процентах, — {имя монстра: доля} (companions): «Mighty Silverfist» — 47.4
skills.json — {GrantedEffects.Id: запись}: все строки GrantedEffects (и умения монстров: ярлыки наборов статов умений
приспешников читает build_damage), ключи по sorted().
  active_skill.id, types      ActiveSkills.Id и ActiveSkillType.Id по ActiveSkills.ActiveSkillTypes
  active_skill.weapons        своё поле: классы предметов, с которыми умение бьёт (ActiveSkills.WeaponRequirements →
                              ActiveSkillWeaponRequirement.WieldableClasses → ItemClasses.Id); нет поля — оружия умение не спрашивает
                              (GrantedEffects.ActiveSkill; нет умения — нет active_skill: так у камней поддержки). По id
                              сборщик знает имя умения на языках клиента (build.name_item_skills)
  support_gem                 у поддержки (GrantedEffects.IsSupport) — какие умения она поддерживает: allowed_types и
                              excluded_types — ActiveSkillType.Id по AllowedActiveSkillTypes и ExcludedActiveSkillTypes,
                              как в таблице: выражение в обратной польской записи (AND, OR, NOT — тоже строки
                              ActiveSkillType); пусто — None, как у repoe-fork. По ним сборщик знает, какие камни умений
                              принимают гнёзда мета-умения (build.meta_accepts)
  level_caps                  своё поле (у repoe-fork его нет): предел уровня врагов по уровням камня — свойства CAP_STATS
                              («Проклятие не накладывается на врагов выше N уровня»), какие у умения есть в
                              GrantedEffectStatSetsPerLevel: {свойство: {уровень камня: N}}; 0 — предела нет. Число зависит
                              от уровня камня, поэтому в static.stats его нет
  reserve_mult                своё поле (у repoe-fork его нет): во сколько раз больше удерживает умение с этим камнем поддержки, в
                              процентах — GrantedEffectsPerLevel.ReservationMultiplier (140 — в 1,4 раза), наибольшее по уровням;
                              100 — поля нет. Только у поддержки: у двух умений монстров в столбце 0
  static.reservations.spirit  GrantedEffectsPerLevel.Reservation (строки с GrantedEffect = это умение), когда оно одно на
                              всех уровнях и не 0
  per_level[N].reservations.spirit  то же по уровню Level = N, когда оно по уровням разное: только уровни, где не 0
  stat_sets[]                 GrantedEffectStatSets по GrantedEffects.StatSet, затем по AdditionalStatSets:
    id                        GrantedEffectStatSets.Id
    label                     [GrantedEffectLabels.Id] по GrantedEffectStatSets.Label (нет ярлыка — None)
    static.stats[]            {id: Stats.Id, type, value} — по порядку: ConstantStats и ConstantStatsValues (constant);
                              AdditionalStats и AdditionalStatsValues строк GrantedEffectStatSetsPerLevel этого набора,
                              одинаковые на всех его уровнях (additional); ImplicitStats (implicit, value 1)
  costs                       CostTypes.Id по GrantedEffects.CostTypes — чем умение платит; только у умений с ценой в
                              руническом барьере (WARD_COSTS): остальных сборщик не читает. Цены в таблице нет, а описание умения
                              (ActiveSkills.Description) говорит, что оно тратит барьер (RE_SPENDS_WARD), — «Ward». У repoe-fork
                              этого поля нет
  per_level, static, stats    есть всегда (их ждёт проверка формата refresh.py); stats — {}, как у repoe-fork 0.5.5.10

Чего здесь нет: сборщик этого не читает или этого нет в таблицах.
  * base_item.release_state — у repoe-fork это их собственный список, а не столбец игры; в выгрузке 0.5.5.10 у всех
    1191 камня 'released'. Поля нет — сборщик не пропускает ни одного камня, как и с выгрузкой 0.5.5.10.
  * Папка 4k/ в пути рисунка: repoe-fork вставляет её перед именем файла (Art/2DArt/SkillIcons/4k/IceNova.dds; пустой путь
    у них — «4k/»), а в таблице игры её нет. Здесь путь — как в столбце.
  * Статы float, статы главного набора, повторённые в дополнительных наборах, и статы, меняющиеся по уровням: gem_reserve
    берёт из static.stats целые числа и первое вхождение id; что ему нужно (first_X_minions_have_0_base_spirit_reservation,
    skill_desired_amount_override, skill_desired_initial_amount), в 0.5.5.10 и 1.0.0.2 — constant.
  * Стоимость числом, перезарядка, время применения, описания, рекомендованные поддержки, is_lineage — сборщик их не читает.

Сверено на 1.0.0.2 с выгрузкой repoe-fork 0.5.5.10 (общих камней 1186, умений 8317): gem_type — 1186 из 1186, color —
1183, requirement_weights — 1182, резерв духа (static / per_level) — 8315 из 8317, наборы статов — 8299, их ярлыки —
8286; отличия — перемены игры 1.0 (work/dat/reports/gems-1.0.md).

Таблицы: папка выгрузки, где <Таблица>.json.gz — список строк (catalog/dat_fetch.py, work/dat/tools/steam_tables.py:
поле _index, ссылка — номер строки), или папка источников каталога, где dat/<Таблица>.json.gz — столбцы
(catalog/dat_pack.py; столбец на языках — берётся английский). pathofexile-dat читает столбцы по схеме и ширину строки с
ней не сверяет: отстала схема — ссылки читаются со сдвигом. Поэтому ссылка вне таблицы или незнакомый тип камня — отказ
(GemsError), а check_gems сверяет то, что у камней игры есть всегда.

Запуск: python -I -X utf8 catalog/dat_gems.py --tables <папка таблиц> --out <папка> [--compare <папка repoe-fork>]
  --compare — папка с skill_gems.json и skills.json выгрузки repoe-fork: сколько отличий по каждому полю, которое читает
  сборщик (diff_gems, diff_skills). Код выхода: 0 — записано; 2 — неверный запуск; 3 — отказ (таблиц нет, ссылка вне
  таблицы, проверка не прошла), ничего не записано.
Из catalog/refresh.py: sources_from_dat(папка таблиц, папка источников) — записать оба файла; или gems_from_dat,
check_gems и write по отдельности.
"""
import argparse
import collections
import gzip
import hashlib
import json
import math
import re
import sys
from pathlib import Path

# таблица игры -> столбцы, которые читаются (имена — dat-schema)
TABLES = {
    'SkillGems': ('BaseItemType', 'StrengthRequirementPercent', 'DexterityRequirementPercent',
                  'IntelligenceRequirementPercent', 'GemType', 'GemColour', 'CraftingLevel', 'GemEffects'),
    'GemEffects': ('GrantedEffect', 'AdditionalGrantedEffects', 'GemTags'),
    'GemTags': ('Id',),
    'BaseItemTypes': ('Id', 'Name'),
    'SupportGems': ('SkillGem', 'Icon', 'Family'),
    'SupportGemFamily': ('Id',),
    'GrantedEffects': ('Id', 'IsSupport', 'AllowedActiveSkillTypes', 'ExcludedActiveSkillTypes', 'ActiveSkill', 'StatSet',
                       'AdditionalStatSets', 'CostTypes'),
    'CostTypes': ('Id',),
    'GrantedEffectsPerLevel': ('GrantedEffect', 'Level', 'Reservation', 'ReservationMultiplier'),
    'GrantedEffectStatSets': ('Id', 'Label', 'ImplicitStats', 'ConstantStats', 'ConstantStatsValues'),
    'GrantedEffectStatSetsPerLevel': ('StatSet', 'GemLevel', 'AdditionalStats', 'AdditionalStatsValues'),
    'GrantedEffectLabels': ('Id',),
    'ActiveSkills': ('Id', 'Icon_DDSFile', 'ActiveSkillTypes', 'Description', 'WeaponRequirements'),
    'ActiveSkillWeaponRequirement': ('WieldableClasses',),
    'ActiveSkillType': ('Id',),
    'Stats': ('Id',),
    'PassiveSkills': ('Id', 'Ascendancy', 'GrantedSkill'),
    'CharacterMeleeSkills': ('MainHand', 'OffHand', 'SkillGems'),
    'WieldableClasses': ('ItemClass',),
    'ItemClasses': ('Id',),
    'MonsterVarieties': ('Name', 'MonsterCategory', 'ExperienceMultiplier', 'NotSpectre'),
    'MonsterCategories': ('Name',),
}
GEM_TYPES = {0: 'active', 1: 'support', 2: 'spirit'}          # SkillGems.GemType -> слово repoe-fork
COLOURS = {1: 'r', 2: 'g', 3: 'b', 4: 'w'}                    # SkillGems.GemColour -> цвет repoe-fork
ATTRS = (('strength', 'StrengthRequirementPercent'), ('dexterity', 'DexterityRequirementPercent'),
         ('intelligence', 'IntelligenceRequirementPercent'))
SUPPORT = 1
BEAST_SKILL = 'summon_beast'                                  # ActiveSkills.Id умения приручённого зверя («Companion: {0}»)
BEAST = 'Beast'                                               # MonsterCategories.Name: приручают только зверей
# поля, которые читает сборщик: по ним сверка с выгрузкой repoe-fork (diff_gems, diff_skills)
GEM_FIELDS = ('name', 'gem_type', 'color', 'crafting_level', 'requirement_weights', 'tags', 'grants_skills',
              'icon_dds_file')
SKILL_FIELDS = ('types', 'spirit', 'stat_sets', 'labels', 'reserve_stats', 'support')
WARD_COSTS = ('Ward', 'WardPercent', 'WardPerMinute')         # CostTypes: цена в руническом барьере
# слова описания о том, что барьер тратит само умение: «Spend [Ward|Runic Ward] to …», «constantly drains your [Ward|…]», «at the cost of …».
# «Sacrifice a portion of your Life to recover [Ward|…]» — не они: барьер такое умение даёт
RE_SPENDS_WARD = re.compile(r'\b(?:spen[dt]|expend|sacrifice|drain|pour|lose|cost)(?:s|ing)?\]?(?: of)?(?: a large amount of)?(?: all)?(?: your)? \[Ward[|\]]',
                            re.I)
# предел уровня врагов, на которых действует умение, — по уровням камня (level_caps): проклятия, восприимчивость
# «Морозной бомбы», Промокание «Грозы»
CAP_STATS = ('skill_curses_cannot_apply_to_targets_above_level', 'frost_bomb_exposure_does_not_apply_to_enemies_of_level_higher_than_X',
             'thunderstorm_wet_debuff_cannot_apply_to_targets_above_level')
RESERVE_STATS = ('first_X_minions_have_0_base_spirit_reservation', 'skill_desired_amount_override',
                 'skill_desired_initial_amount')       # что из static.stats берёт gem_reserve сборщика


class GemsError(ValueError):
    """Таблиц нет, в них нет нужных столбцов или они прочитаны не так."""


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _rows_of(packed, name):
    """Строки из таблицы вида столбцов (catalog/dat_pack.py): {столбец: значение}; столбец на языках — английский."""
    cols = {}
    for col, v in (packed.get('columns') or {}).items():
        cols[col] = v.get('en') if isinstance(v, dict) else v
    n = packed.get('rows')
    if not _int(n):
        n = len(next(iter(cols.values()), []) or [])
    if any(not isinstance(v, list) or len(v) != n for v in cols.values()):
        raise GemsError('таблица %s: столбцы разной длины или без английского' % name)
    return [dict({c: cols[c][i] for c in cols}, _index=i) for i in range(n)]


def read_table(folder, name):
    """Строки таблицы игры name из папки: <папка>/<name>.json.gz (список строк) или <папка>/dat/<name>.json.gz (столбцы);
    берётся та, где есть все нужные столбцы (TABLES). Нет — None; есть, но без столбцов — GemsError."""
    lost = None
    for path in (Path(folder) / (name + '.json.gz'), Path(folder) / 'dat' / (name + '.json.gz')):
        if not path.is_file():
            continue
        data = json.loads(gzip.decompress(path.read_bytes()).decode('utf-8'))
        rows = data if isinstance(data, list) else _rows_of(data, name) if isinstance(data, dict) else None
        if rows is None:
            raise GemsError('%s: не список строк и не таблица столбцов' % path)
        have = set(rows[0]) if rows else set(((data.get('columns') or {}) if isinstance(data, dict) else {}))
        miss = [c for c in TABLES.get(name, ()) if c not in have]
        if rows and not miss:
            return rows
        lost = lost or (path, miss)
    if lost:
        raise GemsError('%s: нет столбцов %s — выгрузить таблицу со всеми столбцами схемы' % (
            lost[0], ', '.join(lost[1]) or '(таблица пуста)'))
    return None


def read_tables(folder):
    """{таблица: строки} для всех TABLES из папки; чего-то нет — GemsError со списком."""
    out, missing = {}, []
    for name in TABLES:
        rows = read_table(folder, name)
        if rows is None:
            missing.append(name)
        else:
            out[name] = rows
    if missing:
        raise GemsError('в %s нет таблиц %s (ни <таблица>.json.gz, ни dat/<таблица>.json.gz)' % (folder, ', '.join(missing)))
    return out


def companions(monsters, categories):
    """Какую долю всего духа удерживает приручённый зверь: {имя монстра: процентов}. Числом её в таблицах нет: игра берёт её от опыта
    монстра (MonsterVarieties.ExperienceMultiplier, 100 — обычный монстр) — 30% × корень из него, корень вниз до сотых. Так считает и
    Path of Building (companionReservation в src/Data/Spectres.lua); 29.12.2026 сошлись все 611 его записей и строка игры «Reservation:
    N% Spirit» у 31 зверя героев poe.ninja — в том числе у восьми, которых у Path of Building нет. Одним именем игра зовёт и нескольких
    («Black Strider» — 42.3 и 51.9): берём большую долю — «хватит» при нехватке хуже лишних единиц. Монстры с меткой NotSpectre — не в
    счёт: приручёнными их у героев не видели."""
    out = {}
    for r in monsters:
        k, x = r['MonsterCategory'], r['ExperienceMultiplier']
        if k is None or r['NotSpectre'] or not r['Name']:
            continue
        if not (_int(k) and 0 <= k < len(categories) and _int(x) and x >= 0):
            raise GemsError('MonsterVarieties, строка %d: вид монстра %r, опыт %r — столбцы прочитаны со сдвигом (схема dat-schema '
                            'отстала от патча)' % (r['_index'], k, x))
        if categories[k]['Name'] == BEAST:
            out[r['Name']] = max(out.get(r['Name'], 0), 3 * math.isqrt(100 * x) / 10)
    return {name: out[name] for name in sorted(out)}


def gems_from_tables(t):
    """(skill_gems, skills) — словари как в выгрузке repoe-fork, из строк таблиц t ({таблица: строки}). Ссылка вне таблицы
    или незнакомый тип камня — GemsError: столбцы прочитаны со сдвигом (схема dat-schema отстала от патча)."""
    def ref(table, k, where):
        if _int(k) and 0 <= k < len(t[table]):
            return t[table][k]
        raise GemsError('%s: ссылка %r вне таблицы %s (строк %d) — столбцы прочитаны со сдвигом (схема dat-schema '
                        'отстала от патча)' % (where, k, table, len(t[table])))

    def refs(table, ks, where):
        if not isinstance(ks, list):
            raise GemsError('%s: не список ссылок (%r) — столбцы прочитаны со сдвигом' % (where, ks))
        return [ref(table, k, where) for k in ks]

    stat_id = lambda k, where: ref('Stats', k, where)['Id']        # noqa: E731
    support_icon, support_kinds = {}, collections.defaultdict(set)
    for r in t['SupportGems']:
        if r['SkillGem'] is not None:
            where = 'SupportGems, строка %d, ' % r['_index']
            ref('SkillGems', r['SkillGem'], where + 'SkillGem')
            support_icon.setdefault(r['SkillGem'], r['Icon'])
            support_kinds[r['SkillGem']].update(x['Id'] for x in refs('SupportGemFamily', r['Family'], where + 'Family'))

    nodes = collections.defaultdict(list)                     # строка SkillGems -> узлы восхождений, которые дают это умение
    for r in t['PassiveSkills']:
        if r['GrantedSkill'] is not None:
            ref('SkillGems', r['GrantedSkill'], 'PassiveSkills, строка %d, GrantedSkill' % r['_index'])
            if r['Ascendancy'] is not None:
                nodes[r['GrantedSkill']].append(r['Id'])

    pairs = collections.defaultdict(list)                     # строка SkillGems -> при каком оружии в руках умение есть само
    for r in t['CharacterMeleeSkills']:
        where = 'CharacterMeleeSkills, строка %d, ' % r['_index']
        two = [ref('ItemClasses', ref('WieldableClasses', r[col], where + col)['ItemClass'], where + col + ', ItemClass')['Id']
               for col in ('MainHand', 'OffHand')]
        refs('SkillGems', r['SkillGems'], where + 'SkillGems')
        for k in r['SkillGems']:
            pairs[k].append(two)

    gems, beasts = {}, companions(t['MonsterVarieties'], t['MonsterCategories'])
    for r in t['SkillGems']:
        where = 'SkillGems, строка %d' % r['_index']
        if r['BaseItemType'] is None:
            continue
        base = ref('BaseItemTypes', r['BaseItemType'], where + ', BaseItemType')
        if r['GemType'] not in GEM_TYPES:
            raise GemsError('%s (%s): тип камня GemType = %r, а знакомы %s — столбцы прочитаны со сдвигом или в игре '
                            'новый тип камня' % (where, base['Id'], r['GemType'], sorted(GEM_TYPES)))
        effects = refs('GemEffects', r['GemEffects'], where + ', GemEffects')
        first = effects[0] if effects else None
        tags, granted, icon, tamed = [], [], None, False
        if first is not None:
            fw = 'GemEffects, строка %d' % first['_index']
            tags = [x['Id'] for x in refs('GemTags', first['GemTags'], fw + ', GemTags')]
            main = ref('GrantedEffects', first['GrantedEffect'], fw + ', GrantedEffect') \
                if first['GrantedEffect'] is not None else None
            granted = ([main['Id']] if main else []) + [
                x['Id'] for x in refs('GrantedEffects', first['AdditionalGrantedEffects'], fw + ', AdditionalGrantedEffects')]
            if r['GemType'] != SUPPORT and main is not None and main['ActiveSkill'] is not None:
                skill = ref('ActiveSkills', main['ActiveSkill'], 'GrantedEffects %s, ActiveSkill' % main['Id'])
                icon, tamed = skill['Icon_DDSFile'], skill['Id'] == BEAST_SKILL
        if r['GemType'] == SUPPORT:
            icon = support_icon.get(r['_index'])
        gems[base['Id']] = {
            'base_item': {'id': base['Id'], 'display_name': base['Name']},
            'gem_type': GEM_TYPES[r['GemType']], 'color': COLOURS.get(r['GemColour']),
            'crafting_level': r['CraftingLevel'],
            'requirement_weights': {name: r[col] for name, col in ATTRS},
            'tags': tags, 'grants_skills': granted, 'icon_dds_file': icon or None}
        if r['_index'] in nodes:
            gems[base['Id']]['ascendancy_nodes'] = sorted(nodes[r['_index']])
        if support_kinds.get(r['_index']):
            gems[base['Id']]['categories'] = sorted(support_kinds[r['_index']])
        if r['_index'] in pairs:
            gems[base['Id']]['weapon_pairs'] = sorted(pairs[r['_index']])
        if tamed:
            gems[base['Id']]['companions'] = beasts

    levels = collections.defaultdict(dict)                    # строка GrantedEffects -> {уровень: резерв}
    times = collections.defaultdict(int)                      # строка GrantedEffects -> наибольший множитель удержания
    for r in t['GrantedEffectsPerLevel']:
        ge = r['GrantedEffect']
        ref('GrantedEffects', ge, 'GrantedEffectsPerLevel, строка %d, GrantedEffect' % r['_index'])
        if _int(r['Level']):
            levels[ge][r['Level']] = r['Reservation'] if _int(r['Reservation']) else 0
        if _int(r['ReservationMultiplier']):
            times[ge] = max(times[ge], r['ReservationMultiplier'])
    set_levels = collections.defaultdict(list)                # строка GrantedEffectStatSets -> строки по уровням
    for r in t['GrantedEffectStatSetsPerLevel']:
        if r['StatSet'] is not None:
            ref('GrantedEffectStatSets', r['StatSet'], 'GrantedEffectStatSetsPerLevel, строка %d, StatSet' % r['_index'])
            set_levels[r['StatSet']].append(r)

    def stat_set(k, where):
        s = ref('GrantedEffectStatSets', k, where)
        sw = 'GrantedEffectStatSets %s' % s['Id']
        if len(s['ConstantStats'] or ()) != len(s['ConstantStatsValues'] or ()):
            raise GemsError('%s: статов %d, а чисел %d — столбцы прочитаны со сдвигом' % (
                sw, len(s['ConstantStats'] or ()), len(s['ConstantStatsValues'] or ())))
        stats = [{'id': stat_id(k2, sw + ', ConstantStats'), 'type': 'constant', 'value': v}
                 for k2, v in zip(s['ConstantStats'] or (), s['ConstantStatsValues'] or ())]
        rows = sorted(set_levels.get(k, ()), key=lambda x: x['GemLevel'] if _int(x['GemLevel']) else 0)
        if rows:
            seen = collections.defaultdict(list)
            for row in rows:
                ids, vals = row['AdditionalStats'] or [], row['AdditionalStatsValues'] or []
                if len(ids) != len(vals):
                    raise GemsError('GrantedEffectStatSetsPerLevel, строка %d: статов %d, а чисел %d — столбцы прочитаны '
                                    'со сдвигом' % (row['_index'], len(ids), len(vals)))
                for k2, v in zip(ids, vals):
                    seen[k2].append(v)
            for k2 in rows[0]['AdditionalStats'] or ():
                vals = seen[k2]
                if len(vals) == len(rows) and len(set(vals)) == 1:
                    stats.append({'id': stat_id(k2, sw + ', AdditionalStats'), 'type': 'additional', 'value': vals[0]})
        stats += [{'id': stat_id(k2, sw + ', ImplicitStats'), 'type': 'implicit', 'value': 1}
                  for k2 in s['ImplicitStats'] or ()]
        label = ref('GrantedEffectLabels', s['Label'], sw + ', Label')['Id'] if s['Label'] is not None else None
        return {'id': s['Id'], 'label': [label] if label else None, 'static': {'stats': stats}}

    skills = {}
    for r in t['GrantedEffects']:
        where = 'GrantedEffects, строка %d (%s)' % (r['_index'], r['Id'])
        rec = {}
        if r['ActiveSkill'] is not None:
            act = ref('ActiveSkills', r['ActiveSkill'], where + ', ActiveSkill')
            rec['active_skill'] = {'id': act['Id'], 'types': [x['Id'] for x in refs(
                'ActiveSkillType', act['ActiveSkillTypes'], 'ActiveSkills, строка %d, ActiveSkillTypes' % act['_index'])]}
            if act['WeaponRequirements'] is not None:
                aw = 'ActiveSkills, строка %d, WeaponRequirements' % act['_index']
                arms = ref('ActiveSkillWeaponRequirement', act['WeaponRequirements'], aw)
                rec['active_skill']['weapons'] = sorted({ref('ItemClasses', w['ItemClass'], aw)['Id'] for w in refs(
                    'WieldableClasses', arms['WieldableClasses'], aw)})
        if r['IsSupport']:
            rec['support_gem'] = {
                name: [x['Id'] for x in refs('ActiveSkillType', r[col] or [], where + ', ' + col)] or None
                for name, col in (('allowed_types', 'AllowedActiveSkillTypes'), ('excluded_types', 'ExcludedActiveSkillTypes'))}
            if times.get(r['_index'], 100) != 100:
                rec['reserve_mult'] = times[r['_index']]
        per = levels.get(r['_index'], {})
        rec['per_level'], rec['static'] = {}, {}
        if per and len(set(per.values())) == 1:
            if next(iter(per.values())):
                rec['static'] = {'reservations': {'spirit': next(iter(per.values()))}}
        else:
            rec['per_level'] = {str(lv): {'reservations': {'spirit': n}} for lv, n in sorted(per.items()) if n}
        sets = ([r['StatSet']] if r['StatSet'] is not None else []) + list(r['AdditionalStatSets'] or [])
        rec['stat_sets'] = [stat_set(k, where + ', StatSet / AdditionalStatSets') for k in sets]
        caps = {}
        for k in sets:
            for row in set_levels.get(k, ()):
                for k2, v in zip(row['AdditionalStats'] or [], row['AdditionalStatsValues'] or []):
                    name = stat_id(k2, where + ', GrantedEffectStatSetsPerLevel')
                    if name in CAP_STATS and _int(row['GemLevel']) and _int(v):
                        caps.setdefault(name, {})[row['GemLevel']] = v
        if caps:
            rec['level_caps'] = {n: {str(lv): caps[n][lv] for lv in sorted(caps[n])} for n in sorted(caps)}
        costs = [x['Id'] for x in refs('CostTypes', r['CostTypes'] or [], where + ', CostTypes')]
        if not any(c in WARD_COSTS for c in costs) and r['ActiveSkill'] is not None and RE_SPENDS_WARD.search(act['Description'] or ''):
            costs.append('Ward')
        if any(c in WARD_COSTS for c in costs):
            rec['costs'] = costs
        rec['stats'] = {}
        skills[r['Id']] = rec
    return ({k: gems[k] for k in sorted(gems)}, {k: skills[k] for k in sorted(skills)})


def gems_from_dat(folder):
    """(skill_gems, skills) из таблиц игры в папке (read_tables). Нет таблиц, столбцов или ссылка вне таблицы — GemsError."""
    return gems_from_tables(read_tables(folder))


def check_gems(gems, skills):
    """Что у камней игры есть всегда (на 0.5.5.10: 1191 камень, умений 8351; 1.0.0.2: 1492 камня, умений 9963): [замечание].
    Пусто — таблицы прочитаны так, как их читает repoe-fork."""
    recs = list((gems or {}).values())
    out = []
    if len(recs) < 200:
        out.append('камней %d — меньше 200' % len(recs))
    if len(skills or {}) < 500:
        out.append('умений %d — меньше 500' % len(skills or {}))
    if not recs or not skills:
        return out
    kinds = collections.Counter(g.get('gem_type') for g in recs)
    if kinds['active'] < 100 or kinds['support'] < 100:
        out.append('камней умений %d, поддержки %d — меньше 100' % (kinds['active'], kinds['support']))
    if sum(1 for g in recs if not g.get('color')) * 20 > len(recs):
        out.append('цвет камня не r / g / b / w у %d из %d' % (sum(1 for g in recs if not g.get('color')), len(recs)))
    names = [g['base_item'].get('display_name') for g in recs]
    if sum(1 for n in names if not isinstance(n, str) or not n) * 20 > len(recs):
        out.append('имя камня не строка или пусто у %d из %d — названия прочитаны не так'
                   % (sum(1 for n in names if not isinstance(n, str) or not n), len(recs)))
    bad_w = sum(1 for g in recs if sum((g.get('requirement_weights') or {}).values()) not in (0, 50, 100))
    if bad_w * 20 > len(recs):
        out.append('доли требований в сумме не 0 / 100 у %d из %d — столбцы прочитаны не так' % (bad_w, len(recs)))
    bad_lvl = sum(1 for g in recs if not _int(g.get('crafting_level')) or not 0 <= g['crafting_level'] <= 40)
    if bad_lvl * 20 > len(recs):
        out.append('уровень огранки не число 0–40 у %d из %d' % (bad_lvl, len(recs)))
    lost = sum(1 for g in recs for s in g.get('grants_skills') or () if s not in skills)
    if lost:
        out.append('умений камней нет среди умений: %d' % lost)
    if sum(1 for g in recs if g.get('grants_skills')) * 10 < len(recs) * 9:
        out.append('камней без умений больше 10%')
    if sum(1 for g in recs if g.get('tags')) * 10 < len(recs) * 9:
        out.append('камней без меток больше 10%')
    has = sum(1 for g in recs if g.get('icon_dds_file') and str(g['icon_dds_file']).lower().endswith('.dds'))
    if has * 10 < len(recs) * 8:
        out.append('рисунок .dds есть у %d из %d камней — меньше 80%%' % (has, len(recs)))
    active = [s for s in skills.values() if s.get('active_skill')]
    if sum(1 for s in active if 'HasReservation' in s['active_skill']['types']) < 20:
        out.append('умений с меткой HasReservation меньше 20 — метки умений прочитаны не так')
    # у поддержки, которая поддерживает не всё подряд, в таблице есть разрешённые метки: их мало — столбец прочитан не так
    if sum(1 for s in skills.values() if (s.get('support_gem') or {}).get('allowed_types')) < 100:
        out.append('поддержек с разрешёнными метками меньше 100 — столбец AllowedActiveSkillTypes прочитан не так')
    spirit = [s for s in skills.values() if (s.get('static') or {}).get('reservations') or s.get('per_level')]
    if len(spirit) < 30:
        out.append('умений с резервом духа %d — меньше 30' % len(spirit))
    big = sum(1 for s in skills.values() for v in [((s.get('static') or {}).get('reservations') or {}).get('spirit')] +
              [(d.get('reservations') or {}).get('spirit') for d in (s.get('per_level') or {}).values()]
              if v is not None and not 0 < v <= 1000)
    if big:
        out.append('резерв духа не 1–1000 у %d записей — столбец Reservation прочитан не так' % big)
    odd = [s['reserve_mult'] for s in skills.values() if 'reserve_mult' in s]
    if any(not 0 < v <= 1000 for v in odd) or len(odd) * 10 > sum('support_gem' in s for s in skills.values()):
        out.append('множитель удержания не 100 у %d поддержек (от %s до %s) — столбец ReservationMultiplier прочитан не так'
                   % (len(odd), min(odd), max(odd)))
    tamed = [g['companions'] for g in recs if 'companions' in g]
    if len(tamed) != 1 or len(tamed[0]) < 100 or not all(0 < x <= 100 for x in tamed[0].values()):
        out.append('приручённые звери: камней %d, имён %s — ждём один камень, больше сотни имён и доли духа от 0 до 100%%'
                   % (len(tamed), [len(x) for x in tamed]))
    sets = [ss for s in skills.values() for ss in s.get('stat_sets') or ()]
    if sum(1 for ss in sets if ss.get('label')) < 50:
        out.append('ярлыков наборов статов меньше 50')
    return out


def reserve_stats(rec):
    """Статы, которые gem_reserve сборщика берёт из static.stats наборов умения: {id: первое целое значение}."""
    out = {}
    for ss in (rec or {}).get('stat_sets') or ():
        for x in ((ss.get('static') or {}).get('stats')) or ():
            v = x.get('value') if isinstance(x, dict) else None
            if isinstance(x, dict) and x.get('id') in RESERVE_STATS and _int(v):
                out.setdefault(x['id'], v)
    return out


def spirit_of(rec):
    """Резерв духа умения так, как его видит gem_spirit сборщика: ('static', n), ('per_level', ((уровень, n), …)) или None."""
    rec = rec or {}
    per = tuple(sorted((int(lv), (v.get('reservations') or {}).get('spirit')) for lv, v in (rec.get('per_level') or {}).items()
                       if str(lv).isdigit() and isinstance(v, dict) and (v.get('reservations') or {}).get('spirit')))
    if per:
        return ('per_level', per)
    flat = ((rec.get('static') or {}).get('reservations') or {}).get('spirit')
    return ('static', flat) if flat else None


def gem_view(g):
    """Запись камня — только то, что читает сборщик: {поле GEM_FIELDS: значение}."""
    g = g or {}
    return {'name': (g.get('base_item') or {}).get('display_name'), 'gem_type': g.get('gem_type'), 'color': g.get('color'),
            'crafting_level': g.get('crafting_level'), 'requirement_weights': g.get('requirement_weights') or {},
            'tags': g.get('tags') or [], 'grants_skills': g.get('grants_skills') or [],
            'icon_dds_file': g.get('icon_dds_file') or None}


def skill_view(s):
    """Запись умения — только то, что читают сборщик и build_damage: {поле SKILL_FIELDS: значение}."""
    s = s or {}
    return {'types': ((s.get('active_skill') or {}).get('types')) or [], 'spirit': spirit_of(s),
            'stat_sets': [ss.get('id') for ss in s.get('stat_sets') or ()],
            'labels': [(ss.get('label') or [None])[0] for ss in s.get('stat_sets') or ()],
            'reserve_stats': reserve_stats(s),
            'support': [(s.get('support_gem') or {}).get(k) or [] for k in ('allowed_types', 'excluded_types')]}


def diff_gems(ours, theirs, fields=GEM_FIELDS):
    """Отличия двух skill_gems.json по полям, которые читает сборщик: [(путь камня, поле, наше, их)]; камень есть только в
    одном — поле «камень»."""
    out = []
    for key in sorted(set(ours) | set(theirs)):
        a, b = ours.get(key), theirs.get(key)
        if a is None or b is None:
            out.append((key, 'камень', a is not None, b is not None))
            continue
        va, vb = gem_view(a), gem_view(b)
        out += [(key, f, va[f], vb[f]) for f in fields if va[f] != vb[f]]
    return out


def diff_skills(ours, theirs, fields=SKILL_FIELDS, keys=None):
    """То же для skills.json (поля SKILL_FIELDS); keys — только эти умения (их нет ни в одном — пропуск)."""
    out = []
    for key in sorted(keys if keys is not None else set(ours) | set(theirs)):
        a, b = ours.get(key), theirs.get(key)
        if a is None and b is None:
            continue
        if a is None or b is None:
            out.append((key, 'умение', a is not None, b is not None))
            continue
        va, vb = skill_view(a), skill_view(b)
        out += [(key, f, va[f], vb[f]) for f in fields if va[f] != vb[f]]
    return out


def dumps(data):
    return json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def write(out, gems, skills):
    """skill_gems.json и skills.json в папку out. -> {файл: (байт, SHA-256)}."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    done = {}
    for name, data in (('skill_gems.json', gems), ('skills.json', skills)):
        body = dumps(data)
        (out / name).write_bytes(body)
        done[name] = (len(body), hashlib.sha256(body).hexdigest())
    return done


def sources_from_dat(tables, out):
    """Для catalog/refresh.py: камни и умения из таблиц игры в папке tables -> skill_gems.json и skills.json в папку out.
    -> {gems, skills, files: {файл: (байт, SHA-256)}}. Таблиц нет, ссылка вне таблицы, проверка не прошла — GemsError,
    ничего не записано."""
    gems, skills = gems_from_dat(tables)
    found = check_gems(gems, skills)
    if found:
        raise GemsError('камни из таблиц %s прочитаны не так:\n  %s' % (tables, '\n  '.join(found)))
    return {'gems': len(gems), 'skills': len(skills), 'files': write(out, gems, skills)}


def compare(gems, skills, folder):
    """Сводка сверки с выгрузкой repoe-fork в папке folder: {gems: {поле: число}, skills: {поле: число}, only: …}.
    Умения сверяются только те, что дают камни обеих выгрузок (их читает сборщик)."""
    theirs_g = json.loads((Path(folder) / 'skill_gems.json').read_text(encoding='utf-8'))
    theirs_s = json.loads((Path(folder) / 'skills.json').read_text(encoding='utf-8'))
    dg = diff_gems(gems, theirs_g)
    keys = {s for g in list(gems.values()) + list(theirs_g.values()) for s in g.get('grants_skills') or ()}
    ds = diff_skills(skills, theirs_s, keys=keys & set(skills) & set(theirs_s))
    return {'gems': dict(collections.Counter(f for _, f, _, _ in dg)), 'skills': dict(collections.Counter(f for _, f, _, _ in ds)),
            'common_gems': len(set(gems) & set(theirs_g)), 'only_ours': sum(1 for d in dg if d[1] == 'камень' and d[2]),
            'only_theirs': sum(1 for d in dg if d[1] == 'камень' and d[3]), 'gem_diffs': dg, 'skill_diffs': ds}


def main(argv=None):
    ap = argparse.ArgumentParser(description='Камни и умения из таблиц игры -> skill_gems.json и skills.json (как repoe-fork)')
    ap.add_argument('--tables', required=True, help='папка таблиц игры (<Таблица>.json.gz или dat/<Таблица>.json.gz)')
    ap.add_argument('--out', required=True, help='куда записать skill_gems.json и skills.json')
    ap.add_argument('--compare', help='папка выгрузки repoe-fork (skill_gems.json, skills.json): сверить поля')
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    try:
        gems, skills = gems_from_dat(args.tables)
    except GemsError as e:
        print('ОТКАЗ: %s' % e)
        return 3
    found = check_gems(gems, skills)
    kinds = collections.Counter(g['gem_type'] for g in gems.values())
    print('камней: %d (умений %d, поддержки %d, spirit %d) | умений: %d, с резервом духа %d' % (
        len(gems), kinds['active'], kinds['support'], kinds['spirit'], len(skills),
        sum(1 for s in skills.values() if spirit_of(s))))
    if found:
        print('ОТКАЗ: таблицы прочитаны не так:\n  ' + '\n  '.join(found))
        return 3
    for name, (size, sha) in write(args.out, gems, skills).items():
        print('%s: %d байт, SHA-256 %s' % (Path(args.out) / name, size, sha))
    if args.compare:
        c = compare(gems, skills, args.compare)
        print('сверка с %s: общих камней %d, только здесь %d, только там %d' % (
            args.compare, c['common_gems'], c['only_ours'], c['only_theirs']))
        print('  отличия камней по полям: %s' % (', '.join('%s %d' % kv for kv in sorted(c['gems'].items())) or 'нет'))
        print('  отличия умений по полям: %s' % (', '.join('%s %d' % kv for kv in sorted(c['skills'].items())) or 'нет'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
