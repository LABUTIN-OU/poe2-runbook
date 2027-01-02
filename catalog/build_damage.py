# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Числа урона для счёта времени боя (planner/herodamage.py): сжатый файл каталога
catalog/data/<версия>/damage.json.gz из таблиц игры одной версии.

    python -I -X utf8 catalog/build_damage.py [--tables ПАПКА] [--catalog catalog/data/0.5.5.10] [--out ПАПКА]

Таблицы — выгрузка pathofexile-dat (схема poe-tool-dev), английский: те же, что у расчёта ударов боссов сайта
(work/bestiary/gamedata/<версия>/, их пишет work/site/tools/bosses/fetch.py; без --tables берутся оттуда). Новой
загрузки сборщику не нужно. Камни и их умения — из каталога программы (gems.json, поле skills: id умений игры).
Боссы — из файла ударов каталога (bosses.json.gz, поле ids: последняя часть пути монстра). Файл собирается одинаково
из одних и тех же источников (байт в байт: ключи по порядку, gzip без времени).

Что в файле (format 1):
  game      — версия игры таблиц; у раннего каталога (build_into) части считаются по таблицам разных версий: game —
              версия таблиц умений, levelsGame — таблиц levels и rarity, bossesGame — таблиц монстров боссов (поля
              есть, только когда версия другая);
  levels    — по уровню монстра 1…100 (DefaultMonsterStats): damage (урон монстра), minionDamage (урон приспешника
              игрока), life, armour, evasion, accuracy, ailment (порог недугов), experience (опыт за обычного
              монстра — мерка опыта за убийство у счётчика опыта, planner/core.xp_kill);
  rarity    — прибавки по редкости монстра, «more» в %: {magic|rare|unique: {life, es}} (свойства MonsterMagic2,
              MonsterRare2, MonsterUnique2 таблицы Mods; у босса — unique: здоровье +2800%, то есть ×29);
  skills    — {id умения игры: {name, types, support, cast (мс), per {уровень камня: {cd, uses, aspm, atime, actor}},
              sets [{id, label?, flags, const {стат: число}, eff [база, прирост, прирост урона], lv {уровень: {actor, crit,
              mult, dmg {стат: целое игры}, frac {стат: доля}, stats {стат: число}, flags}}}]}} — умения камней
              каталога и умения их приспешников;
  minions   — {id умения призыва: [id монстра]} — связь призыва с монстром: по имени (имя умения = имя монстра, у
              монстра в id Summoned или Djinn) и ручная из catalog/extra/damage.json (minions);
  monsters  — {id монстра (полный путь): {name, dmg, life (множители в %), aspd (время атаки, мс), crit (%), spread
              (разброс урона, %), armour, evasion, esLife (% от значения таблицы уровня), res {стихия: [обычный,
              волшебный, редкий, уникальный]}, skills [id умений], mods [[стат, число]], rarity — у босса, которого игра
              ставит не уникальным монстром («rare»)}} — приспешники и боссы;
  bosses    — {id босса из bosses.json.gz (последняя часть пути): [полные id монстров]};
  beasts    — {имя зверя, которого герой приручает: {id, name, dmg, life, aspd, crit, spread, armour, evasion, esLife, skills — как у
              monsters; xp (опыт вида, %: по нему игра считает занятый дух), range (на сколько достаёт), hand (класс оружия в руке;
              пусто — поля нет), flat (урон не зависит от времени атаки), res {стихия: [обычный, у спутника]}, mods [[стат, число]]}} —
              чтобы посчитать и зверя, которого нет в списке Path of Building (planner/pobcount.py). Кому по таблицам бить нечем, того
              здесь нет. У таблиц до 1.0.1.2.2 нет нужных столбцов — нет и части;
  spectres  — {имя монстра, которого герой поднимает призраком: то же, что у beasts}; кого так зовут и среди зверей и это один и тот же
              монстр, тот записан только в beasts;
  lines     — {язык клиента: {стат: [строка игры с «#» на месте числа, во сколько раз значение стата больше числа строки]}} —
              статы умений, которые меняет уровень камня (описания игры: dat/active_skill_gem_stat_descriptions.csd.gz и
              dat/skill_stat_descriptions.csd.gz папки источников; файлов нет — части нет). «имя@число» — вид игры «имя, число».

Чисел, которые таблицы не дают (уровень приспешника, множитель здоровья по редкости, правила движка), здесь нет:
они — в planner/herodamage.py с источниками (work/damage/reports/foundation-2026-12-03.md)."""
import argparse
import gzip
import io
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FORMAT = 1
TABLES = ('DefaultMonsterStats', 'GrantedEffects', 'GrantedEffectsPerLevel', 'GrantedEffectStatSets',
          'GrantedEffectStatSetsPerLevel', 'ActiveSkills', 'ActiveSkillType', 'Stats', 'MonsterVarieties',
          'MonsterTypes', 'MonsterResistances', 'Mods')
MORE = ('MonsterCategories', 'SpectreOverrides', 'ItemClasses')         # есть не у всех версий: нет их — нет beasts и spectres
ELEMENTS = ('Fire', 'Cold', 'Lightning', 'Chaos')
RE_SUMMONED = re.compile(r'Summoned|Djinn')
LINE_FILES = ('active_skill_gem_stat_descriptions.csd.gz', 'skill_stat_descriptions.csd.gz')      # вторая уточняет первую
GEM_LEVELS = range(1, 21)


def load_tables(folder):
    """{имя таблицы: строки} — json.gz выгрузки; нет таблицы — ошибка с её именем (таблиц MORE может и не быть)."""
    out = {}
    for name in TABLES + MORE:
        path = Path(folder) / ('%s.json.gz' % name)
        if not path.is_file():
            if name in MORE:
                continue
            raise SystemExit('нет таблицы %s в %s' % (name, folder))
        out[name] = json.loads(gzip.decompress(path.read_bytes()).decode('utf-8'))
    return out


def num(x, nd=4):
    """Число без хвоста float32: 0.800000011920929 -> 0.8, 12.0 -> 12."""
    if x is None:
        return None
    x = round(float(x), nd)
    return int(x) if x == int(x) else x


def first(v):
    """Значение стата мода — список [от, до] или число: берётся «от» (у модов монстров оба равны)."""
    return v[0] if isinstance(v, list) and v else v


class Tables:
    def __init__(self, t):
        self.t = t
        self.stat = [r['Id'] for r in t['Stats']]
        self.ast = [r['Id'] for r in t['ActiveSkillType']]
        self.ge = t['GrantedEffects']
        self.ge_id = {r['Id']: r for r in self.ge}
        self.per = {}
        for r in t['GrantedEffectsPerLevel']:
            self.per.setdefault(r['GrantedEffect'], []).append(r)
        self.sets = t['GrantedEffectStatSets']
        self.set_lv = {}
        for r in t['GrantedEffectStatSetsPerLevel']:
            self.set_lv.setdefault(r['StatSet'], []).append(r)
        self.mv = t['MonsterVarieties']
        self.mv_id = {r['Id']: r for r in self.mv}

    def sid(self, i):
        return self.stat[i] if i is not None and 0 <= i < len(self.stat) else None

    def mod_stats(self, mi):
        m = self.t['Mods'][mi]
        out = []
        for k in range(1, 9):
            s = m.get('Stat%d' % k)
            if s is not None:
                out.append([self.sid(s), num(first(m.get('Stat%dValue' % k)))])
        return m['Id'], out


def levels(T):
    """Таблица уровня монстра: {столбец: [значения уровней 1…100]}."""
    rows = sorted(T.t['DefaultMonsterStats'], key=lambda r: int(r['DisplayLevel']))
    if [int(r['DisplayLevel']) for r in rows] != list(range(1, len(rows) + 1)):
        raise SystemExit('DefaultMonsterStats: уровни не подряд с 1')
    cols = {'damage': 'Damage', 'minionDamage': 'MinionDamage', 'life': 'MonsterLife', 'armour': 'Armour',
            'evasion': 'Evasion', 'accuracy': 'Accuracy', 'ailment': 'AilmentThreshold', 'experience': 'Experience'}
    return {k: [num(r[c]) for r in rows] for k, c in cols.items()}


def stat_set(T, si, labels=None):
    s = T.sets[si]
    lv = {}
    for r in sorted(T.set_lv.get(si, ()), key=lambda r: r['GemLevel']):
        floats = [T.sid(i) for i in r['FloatStats'] or ()]
        fvals = list(r['FloatStatsValues'] or ())
        resolved = list(r['BaseResolvedValues'] or ())
        row = {'actor': num(r['ActorLevel']),
               'crit': num(r['SpellCritChance'] or r['AttackCritChance'] or 0),
               'mult': num(r['BaseMultiplier'] or 0)}
        dmg = {f: num(resolved[i]) for i, f in enumerate(floats) if f and i < len(resolved)}
        frac = {f: num(fvals[i]) for i, f in enumerate(floats) if f and i < len(fvals)}
        stats = {T.sid(i): num(v) for i, v in zip(r['AdditionalStats'] or (), r['AdditionalStatsValues'] or ())
                 if T.sid(i)}
        flags = sorted(f for f in (T.sid(i) for i in r['AdditionalFlags'] or ()) if f)
        for k, v in (('dmg', dmg), ('frac', frac), ('stats', stats), ('flags', flags)):
            if v:
                row[k] = v
        lv[str(r['GemLevel'])] = row
    const = {T.sid(i): num(v) for i, v in zip(s['ConstantStats'] or (), s['ConstantStatsValues'] or ()) if T.sid(i)}
    out = {'id': s['Id'], 'flags': sorted(f for f in (T.sid(i) for i in s['ImplicitStats'] or ()) if f),
            'const': const,
            'eff': [num(s['BaseEffectiveness'], 6), num(s['IncrementalEffectiveness'], 6),
                    num(s['DamageIncrementalEffectiveness'], 6)],
            'lv': lv}
    if (labels or {}).get(s['Id']):
        out['label'] = labels[s['Id']]
    return out


def skill(T, gid, labels=None):
    g = T.ge_id[gid]
    act = T.t['ActiveSkills'][g['ActiveSkill']] if g['ActiveSkill'] is not None else None
    per = {}
    for r in sorted(T.per.get(g['_index'], ()), key=lambda r: r['Level']):
        row = {'actor': num(r['ActorLevel'])}
        for k, c in (('cd', 'Cooldown'), ('uses', 'StoredUses'), ('aspm', 'AttackSpeedMultiplier'),
                     ('atime', 'AttackTime')):
            if r.get(c):
                row[k] = num(r[c])
        per[str(r['Level'])] = row
    sets = [stat_set(T, si, labels) for si in [g['StatSet']] + list(g['AdditionalStatSets'] or ()) if si is not None]
    return {'name': act['DisplayedName'] if act else None,
            'types': [T.ast[i] for i in act['ActiveSkillTypes']] if act else [],
            'support': bool(g['IsSupport']), 'cast': num(g['CastTime'] or 0), 'per': per, 'sets': sets}


def monster(T, mid):
    v = T.mv_id[mid]
    mt = T.t['MonsterTypes'][v['MonsterType']]
    res = {}
    for ri in mt['MonsterResistances'] or ():
        r = T.t['MonsterResistances'][ri]
        for el in ELEMENTS:
            col = list(r.get(el + '4') or [])
            col = (col + [col[-1]] * 4)[:4] if col else [0, 0, 0, 0]
            cur = res.setdefault(el.lower(), [0, 0, 0, 0])
            res[el.lower()] = [a + b for a, b in zip(cur, col)]
    res = {k: v2 for k, v2 in res.items() if any(v2)}
    mods = []
    for key in ('Mods', 'Mods2', 'Special_Mods'):
        for mi in v.get(key) or ():
            mods.extend(st for st in T.mod_stats(mi)[1] if st[0])
    return {'name': v['Name'], 'dmg': num(v['DamageMultiplier']), 'life': num(v['LifeMultiplier']),
            'aspd': num(v['AttackSpeed']), 'crit': num((v['AttackCrit'] or 0) * 100),
            'spread': num(mt['DamageSpread']), 'armour': num(mt['Armour']), 'evasion': num(mt['Evasion']),
            'esLife': num(mt['EnergyShieldFromLife']), 'res': res,
            'skills': [T.ge[i]['Id'] for i in dict.fromkeys(v['GrantedEffects'] or ()) if i is not None],
            'mods': mods}


def bound(T, v):
    """Монстр, которого герой связал, — приручённый зверь или призрак: строка v таблицы MonsterVarieties числами игры, по которым урон
    приспешника считает Path of Building (его запись монстра собирает pobhost.lua, R.tame). Правила сверены с его собственными записями: все
    542 монстра, которых он знает, собранные так, дают призраком то же число, а 164 зверя — и спутником. Сопротивления — первой строки вида,
    у спутника — третий столбец; свойства — Mods и Special_Mods, без Mods2."""
    mt = T.t['MonsterTypes'][v['MonsterType']]
    rows = mt['MonsterResistances'] or ()
    res = T.t['MonsterResistances'][rows[0]] if rows else {}
    out = {'id': v['Id'], 'name': v['Name'], 'dmg': num(v['DamageMultiplier']), 'life': num(v['LifeMultiplier']), 'aspd': num(v['AttackSpeed']),
           'crit': num((v['AttackCrit'] or 0) * 100, 2), 'spread': num(mt['DamageSpread']), 'armour': num(mt['Armour']),
           'evasion': num(mt['Evasion']), 'esLife': num(mt['EnergyShieldFromLife']), 'xp': num(v['ExperienceMultiplier']),
           'range': num(v['MaximumAttackDistance']), 'flat': bool(mt['BaseDamageIgnoresAttackSpeed']),
           'res': {el.lower(): [num(first(res.get(el + n)) or 0) for n in '13'] for el in ELEMENTS},
           'skills': [T.ge[i]['Id'] for i in v['GrantedEffects'] or ()],
           'mods': [st for key in ('Mods', 'Special_Mods') for mi in v[key] or () for st in T.mod_stats(mi)[1] if st[0]]}
    if v['MainHand_ItemClass'] is not None:
        out['hand'] = T.t['ItemClasses'][v['MainHand_ItemClass']]['Id']
    return out


def all_bound(T):
    """Кого герой связывает: (beasts, spectres) — {имя: bound}. Приручают монстров вида Beast — те же имена, что у долей духа камня
    (dat_gems.companions), призраком поднимают любой вид; с меткой NotSpectre нельзя ни того, ни другого. Кого поймали, игра подменяет по
    таблице SpectreOverrides: «Siro, the Tortured Beast» — боец арены, спутником он другая запись. Одним именем зовут и нескольких: берём
    того, кого назначила подмена, потом меньшего по опыту — как у известных Path of Building (pobhost.Names.monster).
    Нет у монстра ни одного умения или времени атаки (0) — нет и записи: бить ему нечем или неизвестно, как часто, а Path of Building за
    такого бил бы обычным ударом и до 30 раз в секунду. Нет таблиц или столбцов — ({}, {})."""
    if not all(T.t.get(name) for name in MORE) or 'MonsterCategory' not in T.mv[0]:
        return {}, {}
    kind = {i for i, r in enumerate(T.t['MonsterCategories']) if r['Name'] == 'Beast'}
    swap = {r['Monster']: r['Spectre'] for r in T.t['SpectreOverrides']}
    tamed, raised = {}, {}
    for i, r in enumerate(T.mv):
        to = swap.get(i, i)
        if r['NotSpectre'] or not r['Name'] or to is None or not (T.mv[to]['GrantedEffects'] and T.mv[to]['AttackSpeed']):
            continue
        row = (i not in swap, T.mv[to]['ExperienceMultiplier'], T.mv[to]['Id'], to)
        for names in (raised, tamed) if r['MonsterCategory'] in kind else (raised,):
            names[r['Name']] = min(row, names.get(r['Name']) or row)
    return ({name: bound(T, T.mv[row[-1]]) for name, row in tamed.items()},
            {name: bound(T, T.mv[row[-1]]) for name, row in raised.items() if tamed.get(name) != row})


RARITY_MODS = {'magic': 'MonsterMagic2', 'rare': 'MonsterRare2', 'unique': 'MonsterUnique2'}
RARITY_STATS = {'life': 'monster_life_+%_final_from_rarity', 'es': 'monster_energy_shield_+%_final_from_rarity'}


def rarity(T):
    """Прибавки по редкости монстра — скрытые свойства игры (таблица Mods): {редкость: {life, es — «more», %}}.
    Связь редкости со свойством — по id свойства (MonsterMagic2, MonsterRare2, MonsterUnique2; так же их группирует
    poe2db, страница Rarity): таблицы, которая связывает их, в выгрузке нет."""
    by_id = {m['Id']: i for i, m in enumerate(T.t['Mods'])}
    out = {}
    for name, mod in RARITY_MODS.items():
        if mod not in by_id:
            raise SystemExit('нет свойства %s в Mods' % mod)
        stats = dict(T.mod_stats(by_id[mod])[1])
        out[name] = {k: stats.get(sid, 0) for k, sid in RARITY_STATS.items()}
    return out


def minion_links(T, skills, hand):
    """{id умения призыва: [id монстра]}: ручные связи (catalog/extra/damage.json) и по имени — имя умения
    (без «Minion»/«Minions» в конце) равно имени монстра, и монстр — призванный (Summoned / Djinn в id), ровно один."""
    by_name = {}
    for r in T.mv:
        if r['Name'] and RE_SUMMONED.search(r['Id']):
            by_name.setdefault(r['Name'], []).append(r['Id'])
    out = {}
    for gid, sk in skills.items():
        if 'CreatesMinion' not in sk['types']:
            continue
        if gid in hand:
            out[gid] = list(hand[gid])
            continue
        name = re.sub(r'\s+Minions?$', '', sk['name'] or '')
        found = by_name.get(name) or []
        if len(found) == 1:
            out[gid] = found
        elif len(found) > 1 and base_variant(found):
            out[gid] = [base_variant(found)]
    return out


def base_variant(ids):
    """Из нескольких призванных монстров с одним именем — базовый: тот, чей id (без «_» в конце) — начало id каждого из
    остальных. 1.0: у скелетов появились варианты восхождений — SkeletonArcherPlayerSummoned и рядом
    …SummonedInfernalist, …SummonedLich, …SummonedExaltedDead; героя с таким восхождением программа от прочих пока не
    отличает и берёт базового. Такого id нет или их два — None (связи нет, как и раньше)."""
    norm = [i.rstrip('_') for i in ids]
    base = [i for i, n in zip(ids, norm) if all(m.startswith(n) for m in norm)]
    return base[0] if len(base) == 1 else None


def set_labels(sources):
    """Ярлык набора статов умения ({id набора: ярлык игры}: Base, ColdInfused, DamageOverTime, Explosion…) — из
    выгрузки repoe-fork skills.json той же версии (catalog/sources/<версия>), её столбец label; нет файла — пусто."""
    path = Path(sources) / 'skills.json' if sources else None
    if not path or not path.is_file():
        return {}
    out = {}
    for s in json.loads(path.read_text(encoding='utf-8')).values():
        for ss in s.get('stat_sets') or ():
            lab = ss.get('label')
            if ss.get('id') and lab:
                out[ss['id']] = lab[0]
    return out


def grown_stats(skills, gems):
    """Статы умений, число которых меняет уровень камня (1…20): множество кодов."""
    out = set()
    for g in gems.values():
        for gid in g.get('skills') or () if g.get('type') != 'support' else ():
            for st in (skills.get(gid) or {}).get('sets') or ():
                rows = [r.get('stats') or {} for lv, r in (st.get('lv') or {}).items() if int(lv) in GEM_LEVELS]
                out.update(sid for sid in set().union(*rows) if len({r.get(sid) for r in rows}) > 1)
    return out


def stat_lines(folder, wanted):
    """{язык: {стат из wanted: [строка игры с «#», делитель]}} по описаниям игры в папке источников folder; {} — файлов нет.
    Берётся вариант, где число одно — этого стата, а остальных статов описания нет (их условие принимает 0): первым — вид
    «имя@число», затем строка без знака «+» (с ним игра пишет прибавку поддержки или качества)."""
    import build as catalog_build
    found, out = {}, {}
    for name in LINE_FILES:
        path = Path(folder or '.') / 'dat' / name
        if not folder or not path.is_file():
            return {}
        every = []
        catalog_build.parse_csd(gzip.decompress(path.read_bytes()).decode('utf-16'), every=every)
        for ids, by_lang in every:
            for n, sid in enumerate(ids):
                if sid in wanted:
                    found[sid] = (n, by_lang)
    for sid, (n, by_lang) in found.items():
        for lang, forms in by_lang.items():
            best = None
            for text, conds, words in forms:
                span = catalog_build.csd_span(conds[n] if n < len(conds) else '#')
                scale = catalog_build.csd_scale(catalog_build.csd_hands(words).get(n, ()))
                marks = re.findall(r'\{(\d*)(:[^}]*)?\}', text)
                others = [c for k, c in enumerate(conds) if k != n]
                if (scale is None or span is None or span[1] != float('inf') or '\\n' in text or len(marks) != 1
                        or int(marks[0][0] or 0) != n or not all(catalog_build.csd_accepts(c, 0) for c in others)):
                    continue
                plus = '+' in marks[0][1] or '+{' in text
                rank = (0 if '@' in text else 1, plus)
                if best is None or rank < best[0]:
                    best = (rank, [re.sub(r'\{\d*(:[^}]*)?\}', '#', text), num(scale)])
            if best and not best[0][1]:
                out.setdefault(lang, {})[sid] = best[1]
    return out


def build(tables, catalog, extra=None, game=None, sources=None, level_tables=None, boss_tables=None, marks=None):
    """Содержимое файла (dict) и счёт для вывода. tables — папка выгрузки, catalog — папка каталога версии
    (gems.json, bosses.json.gz), extra — catalog/extra/damage.json (ручные связи) или None, sources — папка
    исходников каталога версии (skills.json: ярлыки наборов статов) или None.

    Каждая часть файла считается по таблицам той версии игры, откуда её ключи: умения и приспешники — по tables
    (версия камней каталога); levels и rarity ключей не имеют — правило игры «по уровню и редкости монстра» —
    level_tables; монстры боссов — boss_tables (версия расчёта ударов, bosses.json.gz). Нет level_tables или
    boss_tables — те же tables: у каталога одной версии все три — одна папка. marks — {levels, bosses: версия игры}
    для частей, взятых не из tables: пишутся в файл полями levelsGame и bossesGame (у каталога одной версии их нет —
    файл тот же байт в байт)."""
    T = Tables(load_tables(tables))
    own = lambda p: p is None or Path(p).resolve() == Path(tables).resolve()      # noqa: E731
    TL = T if own(level_tables) else Tables(load_tables(level_tables))
    TB = (T if own(boss_tables) else
          TL if level_tables is not None and Path(boss_tables).resolve() == Path(level_tables).resolve() else
          Tables(load_tables(boss_tables)))
    labels = set_labels(sources)
    gems = json.loads((Path(catalog) / 'gems.json').read_text(encoding='utf-8'))
    hand = {}
    if extra and Path(extra).is_file():
        hand = (json.loads(Path(extra).read_text(encoding='utf-8')) or {}).get('minions') or {}
    want = []
    for g in gems.values():
        want.extend(g.get('skills') or ())
    missing = sorted(set(w for w in want if w not in T.ge_id))
    skills = {gid: skill(T, gid, labels) for gid in dict.fromkeys(w for w in want if w in T.ge_id)}
    links = minion_links(T, skills, hand)
    monsters = {}
    for mids in links.values():
        for mid in mids:
            if mid in T.mv_id and mid not in monsters:
                monsters[mid] = monster(T, mid)
    for m in list(monsters.values()):
        for gid in m['skills']:
            if gid not in skills and gid in T.ge_id:
                skills[gid] = skill(T, gid, labels)
    bosses = {}
    bpath = Path(catalog) / 'bosses.json.gz'
    if bpath.is_file():
        bdata = json.loads(gzip.decompress(bpath.read_bytes()).decode('utf-8'))
        tail = {}
        for r in TB.mv:
            tail.setdefault(r['Id'].rsplit('/', 1)[-1], []).append(r['Id'])
        for b in (bdata.get('bosses') or {}).values():
            for short in b.get('ids') or ():
                full = tail.get(short) or []
                if full:
                    bosses[short] = full
                    for mid in full:
                        if mid not in monsters:
                            monsters[mid] = monster(TB, mid)
                        if b.get('rarity'):         # здоровье и сопротивления — по этой редкости (herodamage.boss_pool)
                            monsters[mid]['rarity'] = b['rarity']
    body = {'version': FORMAT, 'game': game, 'levels': levels(TL), 'rarity': rarity(TL), 'skills': skills,
            'minions': links, 'monsters': monsters, 'bosses': bosses}
    lines = stat_lines(sources, grown_stats(skills, gems))
    if lines:
        body['lines'] = lines
    tamed, raised = all_bound(T)
    if tamed:
        body.update(beasts=tamed, spectres=raised)
    for part, key in (('levels', 'levelsGame'), ('bosses', 'bossesGame')):
        if (marks or {}).get(part) and marks[part] != game:
            body[key] = marks[part]
    count = {'skills': len(skills), 'minions': len(links), 'monsters': len(monsters), 'bosses': len(bosses), 'lines': len(lines.get('en') or ()),
             'beasts': len(tamed), 'spectres': len(raised), 'missing': missing}
    return body, count


def pack(body):
    raw = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode='wb', mtime=0, compresslevel=9) as f:
        f.write(raw)
    return buf.getvalue(), raw


def boss_game(folder):
    """Версия игры расчёта ударов в файле боссов каталога (bosses.json.gz, поле game) или None."""
    try:
        data = json.loads(gzip.decompress((Path(folder) / 'bosses.json.gz').read_bytes()).decode('utf-8'))
    except (OSError, ValueError, EOFError):
        return None
    game = data.get('game') if isinstance(data, dict) else None
    return game if isinstance(game, str) and game else None


def gem_game(sources):
    """Ранний каталог: версия игры, от которой его камни, — версия патча, когда камни взяты из таблиц игры
    (catalog/refresh.py, make_early: early.json, поле parts.gems), иначе None (камни — прежней полной версии base)."""
    if not sources:
        return None
    try:
        parts = json.loads((Path(sources) / 'early.json').read_text(encoding='utf-8')).get('parts')
    except (OSError, ValueError, AttributeError):
        return None
    game = parts.get('gems') if isinstance(parts, dict) else None
    return game if isinstance(game, str) and game else None


def build_into(project, version, folder, sources=None):
    """Часть «урон» сборки каталога (catalog/build.py, damage_part): файл damage.json.gz в папку каталога folder — те же
    байты, что у python catalog/build_damage.py с таблицами этой версии. Таблицы игры — выгрузка бестиария
    work/bestiary/gamedata/<версия>. У каталога полной версии все части — по её таблицам. У раннего каталога (в папке
    источников sources есть early.json: зоны и названия — версии патча, камни — прежней полной версии base) каждая
    часть — по таблицам той версии, откуда её ключи (build):
      * умения и приспешники — таблицы версии камней: камни каталога называют умения той версии. Камни от base
        (обычный ранний каталог) — таблицы base: по таблицам патча умения, которых в новой игре нет, пропадают. Камни
        из таблиц патча (early.json, parts.gems — catalog/dat_gems.py) — таблицы патча. Нет таблиц версии камней —
        таблицы патча, и об этом сказано в строке;
      * таблица «по уровню и редкости монстра» (levels: опыт счётчика опыта, урон, жизнь; rarity) — таблицы патча:
        ключей у неё нет, это правило новой игры (1.0: опыт на уровнях 25–66 выше на 3–15%); нет их — как у умений;
      * монстры боссов — таблицы версии расчёта ударов (bosses.json.gz, поле game; сборка каталога пишет его
        раньше); нет их — как у умений.
    Нужны gems.json и bosses.json.gz в folder. Таблиц нет — файла нет, сборка каталога идёт дальше. Строка для вывода."""
    import build_bosses
    project, folder = Path(project), Path(folder)
    root = project / 'work' / 'bestiary' / 'gamedata'
    have = lambda v: bool(v) and (root / v).is_dir()      # noqa: E731
    early = version.endswith('-early')
    tried = [version]
    if early:
        tried.append(version[:-len('-early')])
    base = build_bosses.early_base(sources)
    if base:
        tried.append(base)
    tried = list(dict.fromkeys(tried))
    newest = next((v for v in tried if have(v)), None)
    if newest is None:
        return ('урон: таблиц игры нет (work/bestiary/gamedata/<%s> — выгрузка бестиария) — части об уроне героя не '
                'будет' % ' | '.join(tried))
    gems = gem_game(sources) or base                    # версия, от которой камни раннего каталога
    game = gems if early and have(gems) else newest
    base = gems if early else base
    lvl = newest
    boss = boss_game(folder)
    boss = boss if have(boss) else game
    try:
        body, count = build(root / game, folder, HERE / 'extra' / 'damage.json', game=game,
                            sources=Path(sources) if sources else None, level_tables=root / lvl,
                            boss_tables=root / boss, marks={'levels': lvl, 'bosses': boss})
    except (OSError, ValueError, KeyError, TypeError) as e:
        return 'урон: %s — части об уроне героя не будет' % e
    data, raw = pack(body)
    (folder / 'damage.json.gz').write_bytes(data)
    if game == lvl == boss:
        how = '' if game == version else ' (ранний каталог: таблицы той версии)'
    else:
        how = ' (ранний каталог: умения — по таблицам версии камней; по уровню монстра и опыт — %s; боссы — %s)' % (
            lvl, boss)
    if early and base and game != base:
        how += ' — ТАБЛИЦ ВЕРСИИ КАМНЕЙ %s НЕТ: умения посчитаны по таблицам патча, умения и призывы без пары пропали' % base
    lost = ', умений камней нет в таблицах — %d' % len(count['missing']) if count['missing'] else ''
    return ('урон: таблицы %s%s — умений %d%s, призывов со связью %d, монстров %d, боссов %d, строк о росте умений %d, приручаемых зверей '
            '%d, призраков кроме них %d; %d байт (%d без сжатия)' % (game, how, count['skills'], lost, count['minions'], count['monsters'], count['bosses'],
                                             count.get('lines') or 0, count.get('beasts') or 0, count.get('spectres') or 0, len(data), len(raw)))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    root = HERE.parent
    version = (root / 'catalog' / 'data' / 'current.txt')
    ap.add_argument('--version', default=version.read_text(encoding='utf-8').strip() if version.is_file() else None)
    ap.add_argument('--tables', default=None, help='папка таблиц (по умолчанию work/bestiary/gamedata/<версия>)')
    ap.add_argument('--catalog', default=None, help='папка каталога версии (по умолчанию catalog/data/<версия>)')
    ap.add_argument('--extra', default=str(HERE / 'extra' / 'damage.json'))
    ap.add_argument('--sources', default=None, help='исходники каталога версии (по умолчанию catalog/sources/<версия>)')
    ap.add_argument('--out', default=None, help='куда писать damage.json.gz (по умолчанию — папка каталога)')
    a = ap.parse_args(argv)
    tables = Path(a.tables) if a.tables else root / 'work' / 'bestiary' / 'gamedata' / a.version
    catalog = Path(a.catalog) if a.catalog else root / 'catalog' / 'data' / a.version
    sources = Path(a.sources) if a.sources else root / 'catalog' / 'sources' / a.version
    body, count = build(tables, catalog, a.extra, game=a.version, sources=sources)
    data, raw = pack(body)
    out = Path(a.out) if a.out else catalog
    out.mkdir(parents=True, exist_ok=True)
    (out / 'damage.json.gz').write_bytes(data)
    print('damage.json.gz: %d байт (%d без сжатия); умений %d, призывов со связью %d, монстров %d, боссов %d'
          % (len(data), len(raw), count['skills'], count['minions'], count['monsters'], count['bosses']))
    if count['missing']:
        print('умений камней нет в таблицах: %d (%s)' % (len(count['missing']), ', '.join(count['missing'][:8])))
    return 0


if __name__ == '__main__':
    sys.exit(main())
