# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Аффиксы из таблиц самой игры — в том виде, в каком их даёт выгрузка repoe-fork (mods.json), но только с полями, которые
читают catalog/build.py (семейства аффиксов, собственные свойства баз, самоцветы, путевые камни, руки, крафт),
catalog/poe2db_digest.py (id свойств страниц poe2db) и проверка формы catalog/refresh.py (SHAPES['mods.json']).

Зачем. repoe-fork выкладывает mods.json через 8–24 ч после патча; до того ранний каталог брал аффиксы прежней версии, и
«Крафт», ответ на копию предмета и проверка билда считали по числам прежней игры. Таблицы игры есть с первой минуты
(catalog/dat_fetch.py): по mods_from_dat ранний каталог берёт числа тиров, уровни и метки новой версии.

Поле mods.json — откуда (таблица.столбец по dat-schema; ссылка на строку другой таблицы в выгрузке — её номер):
  ключ записи      Mods.Id; повтор Id — первая строка (как у repoe-fork); порядок записей — порядок строк таблицы
  domain           Mods.Domain — номер; имя — как у repoe-fork: по записям с тем же Id в прежнем mods.json (names_from_ref).
                   Номер без таких записей имени не получает: пишется сам номер строкой («40»). В 1.0.0.2 игра сдвинула
                   номера доменов с 29-го на +2 (expedition_relic 29 -> 31, tablet 34 -> 36 …) и добавила 29, 30, 40 —
                   поэтому имена берутся по Id, а не из записанной таблицы номеров
  generation_type  Mods.GenerationType — так же, как domain
  type             Mods.ModType -> ModType.Name
  name             Mods.Name
  required_level   Mods.Level
  groups           Mods.Families -> ModFamily.Id
  stats            Mods.Stat1…Stat8 -> Stats.Id и Mods.Stat1Value…Stat8Value (пара «от — до»): [{id, max, min}] по порядку
                   номеров; пустое место (ссылки нет) пропускается
  spawn_weights    Mods.SpawnWeight_Tags -> Tags.Id и Mods.SpawnWeight_Values: [{tag, weight}] в порядке таблицы (порядок
                   решает: gamedata.fits берёт первую метку из списка, что есть у базы)
  implicit_tags    Mods.ImplicitTags -> Tags.Id
  is_essence_only  Mods.IsEssenceOnlyModifier — только если такой столбец есть в выгрузке. В схеме PoE2 (dat-schema,
                   таблица Mods, validFor 2) у него нет имени, и выгрузка его не даёт: тогда поля нет, а сборщик читает его
                   через get — «не только сущность». На 0.5.5.10 это меняло бы одно: EssenceGrantedPassive (префикс вещей) —
                   но у него и так нет веса выпадения больше нуля, в семейства он не идёт
  radius_jewel_type  Mods.RadiusJewelType — поля у repoe-fork нет: какой обёрткой игра пишет свойство утерянного самоцвета
                   (1 — «Small Passive Skills in Radius also grant …», 2 — «Notable …», 3 — без обёртки); только если столбец
                   есть в выгрузке. Читает catalog/build.py (radius_kinds): обёртка — из данных игры, а не из таблицы торговли
                   Exiled Exchange 2, где новых строк версии нет. Сверено 11.12.2026 на 1.0.0.2: у всех 138 свойств
                   утерянных, чью обёртку дала таблица торговли (small = 1, notable = 2), и у всех 56 строк страницы poe2db
                   «Time-Lost Ruby»; 3 — у четырёх свойств со своей строкой (размер радиуса, эффект узлов в радиусе) и у всех
                   свойств не самоцветов
  spawn_level      Mods.SpawnLevel_Override — поля у repoe-fork нет: с какого уровня предмета свойство появляется, когда игра
                   задаёт его не столбцом Level; только если столбец есть в выгрузке и число не 0 (0 — переопределения нет).
                   У монет Просперо Убийцы (домен 40, 1.0.0.5) Level у всех 353 свойств — 1, а вторая ступень всех 71
                   префиксов и 18 суффиксов — с 65, 71, 75, 76, 78 или 79: так в данных записано, что «редкие монеты падают
                   с сильных боссов» (гайды; хотфикс 7 от 13.12.2026 чинил появление этих ступеней), и монеты живых героев
                   (уровни предмета 62–82) этому не противоречат. Читает catalog/build.py только у монет (coin_families);
                   у 8 свойств вещей (перезарядка энергощита, 30) и свойств домена 28 поле есть, но сборщик его там не берёт
Остальные поля repoe-fork (adds_tags, text, generation_weights, grants_effects, grants_skill_gems, gold_value) сборщик не
читает — их здесь нет.

Таблицы — в папке --tables: <Таблица>.json.gz или .json (выгрузка pathofexile-dat как есть: список строк с _index —
work/dat/<версия>/, work/bestiary/gamedata/<версия>/) или <папка>/dat/<Таблица>.json.gz (таблица источников каталога,
catalog/dat_pack.py: {"columns": {столбец: значения | {язык: значения}}}). Нужны Mods, ModType, ModFamily, Tags, Stats.

Сверено (work/dat/reports/mods-1.0.md): на 0.5.5.10 статы и пределы из таблицы игры = mods.json repoe-fork во всех 16 911
записях, номера Domain и GenerationType -> имена без единого расхождения; на 1.0.0.2 у 2 367 аффиксов вещей с прежними
статами домен, род, тип, группы и статы = mods.json 0.5.5.10 все, а 7 страниц poe2db (данные 1.0: жезлы, посохи, скипетры,
амулеты, кольца, доспехи на силу, Изумруд) сошлись в обе стороны — ступени, пределы, уровни, сторона.

pathofexile-dat читает столбцы по схеме и ширину строки с ней не сверяет: отстала схема — ссылки читаются со сдвигом.
Поэтому ссылка вне таблицы, пара «от — до» не из двух чисел или меток больше, чем весов, у многих строк — отказ (ModsError),
а check_mods сверяет то, что у аффиксов игры есть всегда.

Запуск: python -I -X utf8 catalog/dat_mods.py --tables <папка таблиц> --out <папка> [--ref <прежний mods.json>]
        [--compare <mods.json для сверки>]
  --ref      прежний mods.json repoe-fork — по нему номера доменов и родов получают имена; без него — последняя полная
             версия в catalog/sources (папка с mods.json и без early.json);
  --compare  сверить итог с другим mods.json (прежней версии или repoe-fork этой же): сколько записей новых, убранных, с
             другими статами, и по полям — у записей с теми же статами.
Коды выхода: 0 — записано; 2 — неверный вызов; 3 — отказ (таблиц нет, прочитаны со сдвигом, check_mods нашла неладное):
ничего не записано.
"""
import argparse
import collections
import gzip
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OK, USAGE, REFUSED = 0, 2, 3

TABLES = ('Mods', 'ModType', 'ModFamily', 'Tags', 'Stats')
STAT_SLOTS = 8
# столбцы Mods, без которых записи не собрать
NEED = ('Id', 'ModType', 'Level', 'Domain', 'Name', 'GenerationType', 'Families', 'SpawnWeight_Tags', 'SpawnWeight_Values',
        'ImplicitTags', 'Stat1', 'Stat1Value')
ESSENCE = 'IsEssenceOnlyModifier'
RADIUS = 'RadiusJewelType'
SPAWN = 'SpawnLevel_Override'
# поля записи, которые пишет модуль (и читает сборщик), — в порядке repoe-fork (по алфавиту)
FIELDS = ('domain', 'generation_type', 'groups', 'implicit_tags', 'is_essence_only', 'name', 'radius_jewel_type',
          'required_level', 'spawn_level', 'spawn_weights', 'stats', 'type')
# меток больше или меньше, чем весов, у такой доли строк — столбцы прочитаны со сдвигом
SHIFT_SHARE = 0.01


class ModsError(ValueError):
    """Таблиц нет или они прочитаны не так."""


def read_table(folder, name):
    """Таблица игры из папки -> список строк {столбец: значение}; файла нет — None. Вид файла — любой из двух (см. описание
    модуля): выгрузка pathofexile-dat как есть или таблица источников каталога (catalog/dat_pack.py)."""
    folder = Path(folder)
    for path in (folder / (name + '.json.gz'), folder / (name + '.json'), folder / 'dat' / (name + '.json.gz')):
        if path.is_file():
            raw = path.read_bytes()
            if path.suffix == '.gz':
                raw = gzip.decompress(raw)
            return table_rows(json.loads(raw.decode('utf-8')), path)
    return None


def table_rows(data, where='таблица'):
    """Содержимое файла таблицы -> список строк. Столбец на языках ({язык: значения}) — английский."""
    if isinstance(data, list) and all(isinstance(r, dict) for r in data):
        return data
    if isinstance(data, dict) and isinstance(data.get('columns'), dict):
        cols = {c: (v.get('en') if isinstance(v, dict) else v) for c, v in data['columns'].items()}
        cols = {c: v for c, v in cols.items() if isinstance(v, list)}
        n = data.get('rows')
        if not isinstance(n, int) or any(len(v) != n for v in cols.values()):
            raise ModsError('%s: столбцы разной длины' % where)
        return [{c: v[i] for c, v in cols.items()} for i in range(n)]
    raise ModsError('%s: не таблица игры' % where)


def is_num(v):
    return isinstance(v, int) and not isinstance(v, bool)


def names_from_ref(rows, ref, column, field):
    """Имена номеров столбца Mods.<column> (Domain, GenerationType) так, как их пишет repoe-fork в поле <field>:
    ({номер: имя}, замечания). Имя номера — то, что у записей с тем же Id в ref (прежний mods.json) чаще всего. Номер без
    таких записей имени не получает (в ответе его нет). Одно имя у двух номеров — его получает номер с большим числом
    записей, другой остаётся без имени (новый домен игры, куда перешли прежние записи). Записи, у которых имя не то, что
    у большинства их номера, — перемена игры (замечание с примерами)."""
    votes, odd = {}, {}
    for r in rows:
        old = (ref or {}).get(r.get('Id'))
        if isinstance(old, dict) and isinstance(old.get(field), str):
            votes.setdefault(r.get(column), collections.Counter())[old[field]] += 1
    best = {}
    for num, c in votes.items():
        name, n = c.most_common(1)[0]
        best[num] = (name, n)
        for other, k in c.items():
            if other != name:
                odd.setdefault(num, []).append((other, k))
    owner = {}
    for num, (name, n) in best.items():
        if name not in owner or n > best[owner[name]][1]:
            owner[name] = num
    names, notes = {}, []
    for num, (name, n) in sorted(best.items(), key=lambda kv: str(kv[0])):
        if owner[name] == num:
            names[num] = name
        else:
            notes.append('%s %s: по прежним записям — «%s» (%d), но это имя у номера %s (%d записей) — номер оставлен без '
                         'имени' % (column, num, name, n, owner[name], best[owner[name]][1]))
        for other, k in odd.get(num, ()):
            ids = [r.get('Id') for r in rows if r.get(column) == num and ((ref or {}).get(r.get('Id')) or {}).get(field) == other]
            notes.append('%s %s = «%s», но у %d записей прежде было «%s» (перемена игры): %s' % (
                column, num, name, k, other, ', '.join(ids[:5]) + (' …' if len(ids) > 5 else '')))
    return names, notes


def default_ref(sources=None):
    """Прежний mods.json по умолчанию: последняя полная версия в catalog/sources (папка с mods.json и без early.json) ->
    путь или None."""
    root = Path(sources) if sources else HERE / 'sources'
    key = lambda p: [int(x) if x.isdigit() else -1 for x in re.split(r'[.-]', p.name)]  # noqa: E731
    full = [p for p in (root.iterdir() if root.is_dir() else ()) if p.is_dir() and (p / 'mods.json').is_file()
            and not (p / 'early.json').is_file()]
    return max(full, key=key) / 'mods.json' if full else None


def stat_slots(row):
    """Номера мест статов (1…8), что есть в строке таблицы Mods; Stat<N> без Stat<N>Value — ModsError."""
    slots = [k for k in range(1, STAT_SLOTS + 1) if 'Stat%d' % k in row]
    half = [k for k in slots if 'Stat%dValue' % k not in row]
    if half:
        raise ModsError('в таблице Mods есть Stat%d, но нет Stat%dValue' % (half[0], half[0]))
    return slots


def stats_of(row, slots, stat_ids, i=0):
    """Статы строки таблицы Mods: [{id, max, min}] по порядку мест; пустое место (ссылки нет) пропускается. stat_ids —
    Stats.Id по номерам строк. Ссылка вне таблицы или пара «от — до» не из двух чисел — ModsError."""
    out = []
    for k in slots:
        s, v = row.get('Stat%d' % k), row.get('Stat%dValue' % k)
        if s is None:
            continue
        if not (is_num(s) and 0 <= s < len(stat_ids)):
            raise ModsError('Mods, строка %d (%s), столбец Stat%d: ссылка %r вне таблицы Stats — столбцы прочитаны со '
                            'сдвигом (схема dat-schema отстала от патча)' % (i, row.get('Id'), k, s))
        if not (isinstance(v, list) and len(v) == 2 and all(is_num(x) for x in v)):
            raise ModsError('Mods, строка %d (%s), столбец Stat%dValue: %r — не пара чисел «от — до»' % (i, row.get('Id'), k, v))
        out.append({'id': stat_ids[s], 'max': v[1], 'min': v[0]})
    return out


def load_ref(ref):
    """Прежний mods.json: словарь как есть или путь к файлу -> словарь."""
    if isinstance(ref, (str, Path)):
        ref = json.loads(Path(ref).read_text(encoding='utf-8'))
    return ref


def mods_from_dat(folder, ref):
    """({id: запись как в mods.json}, замечания) из таблиц игры в папке folder (TABLES). ref — прежний mods.json repoe-fork
    (словарь или путь): по нему номера Domain и GenerationType получают имена repoe-fork. Нет таблиц или столбцов,
    ссылка вне таблицы, значения не того вида — ModsError."""
    tabs = {t: read_table(folder, t) for t in TABLES}
    lost = [t for t, rows in tabs.items() if rows is None]
    if lost:
        raise ModsError('в %s нет таблиц игры %s' % (folder, ', '.join(lost)))
    return mods_from_tables(tabs, ref)


def mods_from_tables(tabs, ref):
    """Как mods_from_dat, но таблицы уже прочитаны: {имя таблицы: список строк}."""
    ref = load_ref(ref)
    if not isinstance(ref, dict) or not ref:
        raise ModsError('нужен прежний mods.json repoe-fork: по нему номера доменов и родов аффиксов получают имена')
    lost = [t for t in TABLES if not isinstance(tabs.get(t), list)]
    if lost:
        raise ModsError('нет таблиц игры %s' % ', '.join(lost))
    rows = tabs['Mods']
    if not rows:
        raise ModsError('таблица Mods пуста')
    have = set(rows[0])
    gone = [c for c in NEED if c not in have]
    if gone:
        raise ModsError('в таблице Mods нет столбцов %s — выгрузить их (catalog/dat_fetch.py, список столбцов — '
                        'catalog/dat_mods.py NEED)' % ', '.join(gone))
    for t, col in (('ModType', 'Name'), ('ModFamily', 'Id'), ('Tags', 'Id'), ('Stats', 'Id')):
        if tabs[t] and col not in tabs[t][0]:
            raise ModsError('в таблице %s нет столбца %s' % (t, col))
    keys = {t: [r.get(col) for r in tabs[t]] for t, col in (('ModType', 'Name'), ('ModFamily', 'Id'), ('Tags', 'Id'),
                                                              ('Stats', 'Id'))}
    slots = stat_slots(rows[0])
    domains, notes = names_from_ref(rows, ref, 'Domain', 'domain')
    gens, more = names_from_ref(rows, ref, 'GenerationType', 'generation_type')
    notes += more

    def one(table, i, mid, col, k):
        if is_num(k) and 0 <= k < len(keys[table]):
            return keys[table][k]
        raise ModsError('Mods, строка %d (%s), столбец %s: ссылка %r вне таблицы %s — столбцы прочитаны со сдвигом (схема '
                        'dat-schema отстала от патча)' % (i, mid, col, k, table))

    def many(table, i, mid, col, ks):
        if not isinstance(ks, list):
            raise ModsError('Mods, строка %d (%s), столбец %s: не список — столбцы прочитаны со сдвигом' % (i, mid, col))
        return [one(table, i, mid, col, k) for k in ks]

    out, dups, uneven, unnamed = {}, [], [], collections.Counter()
    for i, r in enumerate(rows):
        mid = r.get('Id')
        if not isinstance(mid, str) or not mid:
            raise ModsError('Mods, строка %d: Id %r не строка — столбцы прочитаны со сдвигом' % (i, mid))
        if mid in out:
            dups.append(mid)
            continue
        stats = stats_of(r, slots, keys['Stats'], i)
        tags = many('Tags', i, mid, 'SpawnWeight_Tags', r.get('SpawnWeight_Tags'))
        weights = r.get('SpawnWeight_Values')
        if not isinstance(weights, list) or not all(is_num(w) for w in weights):
            raise ModsError('Mods, строка %d (%s), столбец SpawnWeight_Values: %r — не список чисел' % (i, mid, weights))
        if len(tags) != len(weights):
            uneven.append(mid)
        mod_type = r.get('ModType')
        dom, gen = r.get('Domain'), r.get('GenerationType')
        for col, num, names in (('Domain', dom, domains), ('GenerationType', gen, gens)):
            if num not in names:
                unnamed[(col, num)] += 1
        rec = {'domain': domains.get(dom, str(dom)), 'generation_type': gens.get(gen, str(gen)),
               'groups': many('ModFamily', i, mid, 'Families', r.get('Families')),
               'implicit_tags': many('Tags', i, mid, 'ImplicitTags', r.get('ImplicitTags'))}
        if ESSENCE in r:
            rec['is_essence_only'] = bool(r[ESSENCE])
        level = r.get('Level')
        if not is_num(level):
            raise ModsError('Mods, строка %d (%s), столбец Level: %r — не число' % (i, mid, level))
        rec['name'] = r.get('Name') if isinstance(r.get('Name'), str) else ''
        if RADIUS in r:
            if not is_num(r[RADIUS]):
                raise ModsError('Mods, строка %d (%s), столбец %s: %r — не число' % (i, mid, RADIUS, r[RADIUS]))
            rec['radius_jewel_type'] = r[RADIUS]
        rec['required_level'] = level
        spawn = r.get(SPAWN)
        if spawn:
            if not is_num(spawn):
                raise ModsError('Mods, строка %d (%s), столбец %s: %r — не число' % (i, mid, SPAWN, spawn))
            rec['spawn_level'] = spawn
        rec.update({'spawn_weights': [{'tag': t, 'weight': w} for t, w in zip(tags, weights)], 'stats': stats,
                    'type': None if mod_type is None else one('ModType', i, mid, 'ModType', mod_type)})
        out[mid] = rec
    if len(uneven) > max(5, SHIFT_SHARE * len(rows)):
        raise ModsError('Mods: у %d строк меток выпадения не столько же, сколько весов (%s …) — столбцы прочитаны со сдвигом'
                        % (len(uneven), ', '.join(uneven[:3])))
    if uneven:
        notes.append('меток выпадения не столько же, сколько весов (лишнее отброшено, как у repoe-fork): %s' % ', '.join(uneven))
    if dups:
        notes.append('повтор Id в таблице Mods (взята первая строка, как у repoe-fork): %s' % ', '.join(dups))
    for (col, num), n in sorted(unnamed.items(), key=lambda kv: (kv[0][0], str(kv[0][1]))):
        ids = [m for m, rec in out.items() if rec['domain' if col == 'Domain' else 'generation_type'] == str(num)]
        notes.append('%s %s без имени (в прежнем mods.json записей с этим номером нет): %d записей, например %s' % (
            col, num, n, ', '.join(ids[:3])))
    if ESSENCE not in have:
        notes.append('столбца %s в выгрузке нет (в схеме PoE2 он без имени): поля is_essence_only нет' % ESSENCE)
    if RADIUS not in have:
        notes.append('столбца %s в выгрузке нет: поля radius_jewel_type нет — обёртку радиуса сборщик возьмёт из таблицы '
                     'торговли' % RADIUS)
    return out, notes


def check_mods(mods):
    """Что у аффиксов игры есть всегда (на 0.5.5.10: 2 586 префиксов и суффиксов вещей, у всех — род, группы, статы, метка
    default в весах, уровень 1–83, «от» не больше «до»): [замечание]. Пусто — таблица прочитана так, как её читает
    repoe-fork."""
    recs = list((mods or {}).values())
    if not recs:
        return ['аффиксов нет']
    out = []
    item = [m for m in recs if m.get('domain') == 'item' and m.get('generation_type') in ('prefix', 'suffix')]
    if len(item) < 1000:
        out.append('префиксов и суффиксов вещей (domain item) %d — меньше 1000' % len(item))
        return out
    life = (mods or {}).get('IncreasedLife1') or {}
    if (life.get('domain'), life.get('generation_type'), [s.get('id') for s in life.get('stats') or ()]) != (
            'item', 'prefix', ['base_maximum_life']):
        out.append('нет аффикса IncreasedLife1 (префикс вещей, свойство base_maximum_life)')
    checks = (
        ('уровень не число 0–100', lambda m: not is_num(m.get('required_level')) or not 0 <= m['required_level'] <= 100),
        ('нет рода (type)', lambda m: not m.get('type')),
        ('нет групп', lambda m: not m.get('groups')),
        ('нет статов', lambda m: not m.get('stats')),
        ('нет метки default в весах', lambda m: not any(w.get('tag') == 'default' for w in m.get('spawn_weights') or ())),
        ('«от» больше «до»', lambda m: any(not (is_num(s.get('min')) and is_num(s.get('max')) and s['min'] <= s['max'])
                                           for s in m.get('stats') or ())),
        ('вес не число 0 и больше', lambda m: any(not is_num(w.get('weight')) or w['weight'] < 0
                                                  for w in m.get('spawn_weights') or ())))
    for what, bad in checks:
        n = sum(1 for m in item if bad(m))
        if n * 20 > len(item):
            out.append('префиксы и суффиксы вещей: %s у %d из %d' % (what, n, len(item)))
    if sum(1 for m in item if any(w.get('weight') for w in m.get('spawn_weights') or ())) * 2 < len(item):
        out.append('у большинства префиксов и суффиксов вещей нет веса выпадения больше нуля')
    wraps = [m['radius_jewel_type'] for m in recs if 'radius_jewel_type' in m]
    odd = sum(1 for v in wraps if v not in (1, 2, 3))
    if odd * 20 > len(wraps):
        out.append('тип обёртки радиуса (radius_jewel_type) не 1–3 у %d из %d' % (odd, len(wraps)))
    spawns = [m['spawn_level'] for m in recs if 'spawn_level' in m]
    odd = sum(1 for v in spawns if not is_num(v) or not 0 < v <= 100)
    if odd * 20 > len(spawns):
        out.append('уровень появления (spawn_level) не 1–100 у %d из %d' % (odd, len(spawns)))
    return out


def same_stats(a, b):
    """Статы и пределы двух записей одни и те же."""
    pick = lambda m: [(s.get('id'), s.get('min'), s.get('max')) for s in (m or {}).get('stats') or ()]  # noqa: E731
    return pick(a) == pick(b)


def diff_mods(ours, theirs, fields=FIELDS):
    """Отличия двух mods.json по полям: [(id, поле, наше, их)]; поле, которого нет у одной из записей, не сверяется (так
    is_essence_only без столбца в выгрузке). Запись есть только в одном — поле «запись»."""
    out = []
    for mid in sorted(set(ours) | set(theirs)):
        a, b = ours.get(mid), theirs.get(mid)
        if a is None or b is None:
            out.append((mid, 'запись', a is not None, b is not None))
            continue
        out += [(mid, f, a.get(f), b.get(f)) for f in fields if f in a and f in b and a.get(f) != b.get(f)]
    return out


def compare(ours, theirs, scope=None):
    """Сверка двух mods.json: {new, gone — id только в ours / только в theirs; restat — id с другими статами или пределами;
    same — id с теми же статами; fields — {поле: [id с другим значением]} у записей с теми же статами}. scope — отбор записей
    (функция записи ours, по умолчанию все)."""
    keep = scope or (lambda m: True)
    mine = {k: v for k, v in ours.items() if keep(v)}
    theirs_in = {k: v for k, v in theirs.items() if k in mine or keep(v)}
    both = [k for k in mine if k in theirs_in]
    same = [k for k in both if same_stats(mine[k], theirs_in[k])]
    fields = {}
    for mid, f, _a, _b in diff_mods({k: mine[k] for k in same}, {k: theirs_in[k] for k in same}):
        fields.setdefault(f, []).append(mid)
    return {'new': [k for k in mine if k not in theirs_in], 'gone': [k for k in theirs_in if k not in mine],
            'restat': [k for k in both if not same_stats(mine[k], theirs_in[k])], 'same': same, 'fields': fields}


def item_affix(m):
    """Префикс или суффикс вещей (domain item) — то, из чего сборщик собирает семейства аффиксов."""
    return m.get('domain') == 'item' and m.get('generation_type') in ('prefix', 'suffix')


def write_mods(mods, path):
    """mods.json одной строкой (UTF-8) -> байты записанного."""
    body = json.dumps(mods, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(body)
    return body


def main(argv=None):
    ap = argparse.ArgumentParser(description='Аффиксы из таблиц игры в виде mods.json repoe-fork')
    ap.add_argument('--tables', required=True, help='папка таблиц игры (Mods, ModType, ModFamily, Tags, Stats)')
    ap.add_argument('--out', required=True, help='куда положить mods.json')
    ap.add_argument('--ref', help='прежний mods.json repoe-fork (имена доменов и родов); по умолчанию — последняя полная '
                                  'версия в catalog/sources')
    ap.add_argument('--compare', help='сверить итог с этим mods.json')
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    ref = Path(args.ref) if args.ref else default_ref()
    if not ref or not ref.is_file():
        print('нет прежнего mods.json (--ref): по нему номера доменов получают имена')
        return USAGE
    try:
        mods, notes = mods_from_dat(args.tables, ref)
    except ModsError as e:
        print('ОТКАЗ: %s' % e)
        return REFUSED
    found = check_mods(mods)
    if found:
        print('ОТКАЗ: таблица аффиксов прочитана не так:\n  %s' % '\n  '.join(found))
        return REFUSED
    body = write_mods(mods, Path(args.out) / 'mods.json')
    item = [m for m in mods.values() if item_affix(m)]
    print('записано %s: записей %d, %d байт; префиксов и суффиксов вещей %d (семейств по роду, месту и статам %d); имена '
          'доменов и родов — по %s' % (Path(args.out) / 'mods.json', len(mods), len(body), len(item),
                                       len({(m['type'], m['generation_type'], tuple(s['id'] for s in m['stats']))
                                            for m in item if any(w['weight'] for w in m['spawn_weights'])}), ref))
    for note in notes:
        print('  замечание: %s' % note)
    if args.compare:
        theirs = json.loads(Path(args.compare).read_text(encoding='utf-8'))
        for title, scope in (('все записи', None), ('префиксы и суффиксы вещей', item_affix)):
            c = compare(mods, theirs, scope)
            print('сверка с %s — %s: новых %d, убранных %d, другие статы %d, те же статы %d; у тех же статов другое поле: %s'
                  % (args.compare, title, len(c['new']), len(c['gone']), len(c['restat']), len(c['same']),
                     ', '.join('%s %d' % (f, len(ids)) for f, ids in sorted(c['fields'].items())) or 'нет'))
    return OK


if __name__ == '__main__':
    sys.exit(main())
