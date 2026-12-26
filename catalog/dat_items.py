# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Базы предметов, классы предметов, вставки в гнёзда (руны, ядра душ, идолы …) и уникальные предметы из таблиц самой
игры — base_items.json, item_classes.json, augments.json и uniques.json в формате выгрузки repoe-fork, но только с полями,
которые читают catalog/build.py (build_bases, build_implicits, build_rules, build_gems, build_waystones, build_emotions,
jewel_info, build_jewels, build_augments, craft_icons, craft_drops, craft_limits, build_class_names, build_uniques) и
проверка формата источников catalog/refresh.py (SHAPES). Ссылка на строку другой таблицы в выгрузке — её номер.

base_items.json — {BaseItemTypes.Id: запись}: все строки таблицы, по их порядку (у repoe-fork 0.5.5.10 так же: 5496 строк —
5496 записей, тот же порядок).
  name             BaseItemTypes.Name
  item_class       ItemClasses.Id по BaseItemTypes.ItemClass (нет ссылки — None)
  domain           BaseItemTypes.ModDomain — номер; имя — как у repoe-fork: по записям с тем же Id в прежнем base_items.json
                   (dat_mods.names_from_ref). Номер без таких записей имени не получает: пишется сам номер строкой («40»).
                   Номера те же, что у Mods.Domain (1 item, 6 area, 11 misc, 41 undefined …)
  drop_level       BaseItemTypes.DropLevel
  tags             Tags.Id по BaseItemTypes.Tags, затем метки шаблонов предмета: файл <BaseItemTypes.InheritsFrom>.it (нет
                   его — .ot) и вся цепочка его extends, у каждого строки tag = "…" раздела Base (ближний шаблон раньше;
                   повтор внутри цепочки убран). Своя метка, которую даёт и шаблон, остаётся дважды — так у repoe-fork
                   (SanctumKeyQuest: quest_item, quest_item); сборщику повтор не мешает.
                   Таблица даёт только свои метки базы («int_armour»), а родовые («body_armour», «armour», «weapon»,
                   «onehand», «default») — только шаблоны; так метки собирает и repoe-fork
  implicits        Mods.Id по BaseItemTypes.Implicit_Mods
  requirements     есть строка AttributeRequirements с этой базой — {level: BaseItemTypes.DropLevel, strength: ReqStr,
                   dexterity: ReqDex, intelligence: ReqInt}; нет строки — None (кольца, амулеты, пояса, валюта)
  properties       armour, evasion, energy_shield, ward — {min, max} = ArmourTypes.Armour / Evasion / EnergyShield / Ward (строка
                   ArmourTypes с этой базой; 0 — ключа нет); movement_speed — ArmourTypes.IncreasedMovementSpeed (0 — ключа
                   нет); block — ShieldTypes.Block (числом, как у repoe-fork)
  skills_granted   BaseItemTypes.Id камней, которые база даёт сама: ItemInherentSkills.SkillsGranted -> SkillGems.BaseItemType;
                   у щитов и баклеров 1.0 — по собственному свойству-показу умения (DISPLAY_SKILLS); нет ни того, ни
                   другого — None
  visual_identity  {dds_file: ItemVisualIdentity.DDSFile} по BaseItemTypes.ItemVisualIdentity
  флаконы и обереги (FLASK_TABLES, flask_numbers): в properties — life_per_use / mana_per_use (Flasks.LifePerUse /
                   ManaPerUse), duration (Flasks.RecoveryTime — десятые доли секунды), charges_max / charges_per_use
                   (ComponentCharges); у оберега grants_buff — {id, stats, flags} (UtilityFlaskBuffs, BuffDefinitions)
  оружие (WEAPON_TABLES, weapon_numbers): в properties — physical_damage_min / physical_damage_max (WeaponTypes.DamageMin /
                   DamageMax), attack_time (Speed — миллисекунд на удар), critical_strike_chance (CritChance — сотые доли
                   процента), reload_time (ReloadTime — миллисекунды; 0 — ключа нет). Имена полей — как у repoe-fork
item_classes.json — {ItemClasses.Id: {name: ItemClasses.Name}}, все строки по порядку.
augments.json — {BaseItemTypes.Id: запись} по строкам SoulCores (SoulCores.BaseItemType), по их порядку.
  type_id          SoulCoreTypes.Id по SoulCores.Type
  required_level   SoulCores.RequiredLevel; 0 — ключа нет (так у repoe-fork; сборщик читает его через «or 0»)
  limit            SoulCoreLimits по SoulCores.Limit: Text, где {0} — Limit («1 [Ancient|Ancient Augment]»), а пустой Text —
                   сам Limit («1»); ссылки нет — ключа нет
  categories       строки SoulCoreStats с SoulCore = эта строка и непустыми Stats, по порядку:
                   {SoulCoreStatCategories.Id (StatCategory): {stats: [{id: Stats.Id}] (Stats), stat_text: [строки]}}.
                   stat_text — как игра пишет эти свойства с числами StatsValues: описание свойства из stat_descriptions.csd
                   игры (английское; вариант по условиям на числа, обработчики negate, per_minute_to_per_second … — describe).
                   Сборщик берёт из этого текста числа (vals); описание с незнакомым обработчиком числа — текста нет,
                   чисел у категории нет (vals None), а не неверные
uniques.json — {номер строки UniqueStashLayout строкой: запись}: все строки, по порядку (у repoe-fork 0.5.5.10 так же).
  name             Words.Text по UniqueStashLayout.WordsKey
  item_class       UniqueStashTypes.Id по UniqueStashLayout.UniqueStashTypesKey (так у repoe-fork: «Focii», «Mace»,
                   «Shield» — вид вкладки уникальных, а не класс предмета)
  visual_identity  {dds_file: ItemVisualIdentity.DDSFile} по UniqueStashLayout.ItemVisualIdentityKey
  is_alternate_art UniqueStashLayout.IsAlternateArt
  base             BaseItemTypes.Id базы, на которой он стоит, — по таблице кузницы рун (FORGE_TABLES, unique_bases):
                   OriginalBaseType строки с этим уникальным. Таблица его не знает (бижутерия, самоцветы, флаконы) — ключа
                   нет. У repoe-fork такого поля нет

Чего здесь нет: сборщик этого не читает или этого нет в таблицах.
  * release_state — у repoe-fork это их собственный список (released, unique_only, legacy, unreleased), а не столбец игры.
    Поля нет: сборщик читает его через get, и нет поля — «выпущена». На выгрузке 0.5.5.10 каталог без этого поля тот же:
    из 14 записей не released ни одна не снаряжение с unreleased (test_dat_items). SHAPES['base_items.json'] его ждёт —
    там его надо убрать (work/dat/reports/items-1.0.md).
  * Размер (inventory_width / height), inherits_from, дальность оружия (range), стопка валюты, описания; у вставок
    bonded_stats, target, type_name, local у статов; у уникальных id, размер, renamed_version, base_version — сборщик их
    не читает.

Сверено (work/dat/reports/items-1.0.md): поля, которые читает сборщик, у записей, что есть и в 0.5.5.10, и в 1.0.0.2, — с
выгрузкой repoe-fork 0.5.5.10 (расхождения — перемены игры 1.0), и с poe2db (данные 1.0).

Таблицы: папка выгрузки, где <Таблица>.json.gz — список строк (work/dat/tools/steam_tables.py: поле _index, ссылка — номер
строки), или папка источников каталога, где dat/<Таблица>.json.gz — столбцы (catalog/dat_pack.py; столбец на языках —
английский). Шаблоны предметов — папка, где лежат файлы Metadata/Items/….it или .ot (по умолчанию <таблицы>/it). Описания
свойств —
файл stat_descriptions.csd или .csd.gz (по умолчанию в папке таблиц, её dat/ или dat/ папки, куда пишутся файлы).
pathofexile-dat читает столбцы по схеме и ширину строки с ней не сверяет: отстала схема — ссылки читаются со сдвигом.
Поэтому ссылка вне таблицы — отказ (ItemsError), а check_items сверяет то, что у баз игры есть всегда.

Запуск: python -I -X utf8 catalog/dat_items.py --tables <папка таблиц> --out <папка> [--compare <папка repoe-fork>]
        [--ref <прежний base_items.json>] [--templates <папка .it>] [--descriptions <stat_descriptions.csd(.gz)>]
  --compare — папка с четырьмя файлами выгрузки repoe-fork: сколько отличий по каждому полю, которое читает сборщик.
  --ref     — по нему номера доменов получают имена; по умолчанию — последняя полная версия в catalog/sources.
Код выхода: 0 — записано; 2 — неверный запуск; 3 — отказ (таблиц, шаблонов или описаний нет, ссылка вне таблицы, проверка
не прошла), ничего не записано.
Из catalog/refresh.py: sources_from_dat(папка таблиц, папка источников, ref=прежний base_items.json) — записать все четыре
файла; или items_from_dat, check_items и write по отдельности.
"""
import argparse
import collections
import gzip
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import dat_mods  # noqa: E402 — имена номеров доменов по прежней выгрузке: то же правило, что у аффиксов

OK, USAGE, REFUSED = 0, 2, 3
FILES = ('base_items.json', 'item_classes.json', 'augments.json', 'uniques.json')
# таблица игры -> столбцы, которые читаются (имена — dat-schema)
TABLES = {
    'BaseItemTypes': ('Id', 'ItemClass', 'Name', 'InheritsFrom', 'DropLevel', 'Implicit_Mods', 'Tags', 'ModDomain',
                      'ItemVisualIdentity'),
    'ItemClasses': ('Id', 'Name'),
    'Tags': ('Id',),
    'Mods': ('Id',),
    'ItemVisualIdentity': ('DDSFile',),
    'AttributeRequirements': ('BaseItemType', 'ReqStr', 'ReqDex', 'ReqInt'),
    'ArmourTypes': ('BaseItemType', 'Armour', 'Evasion', 'EnergyShield', 'IncreasedMovementSpeed', 'Ward'),
    'ShieldTypes': ('BaseItemType', 'Block'),
    'ItemInherentSkills': ('BaseItemType', 'SkillsGranted'),
    'SkillGems': ('BaseItemType',),
    'SoulCores': ('BaseItemType', 'RequiredLevel', 'Limit', 'Type'),
    'SoulCoreTypes': ('Id',),
    'SoulCoreLimits': ('Limit', 'Text'),
    'SoulCoreStats': ('SoulCore', 'StatCategory', 'Stats', 'StatsValues'),
    'SoulCoreStatCategories': ('Id',),
    'Stats': ('Id',),
    'UniqueStashLayout': ('WordsKey', 'ItemVisualIdentityKey', 'UniqueStashTypesKey', 'IsAlternateArt'),
    'UniqueStashTypes': ('Id',),
    # Text — внутреннее слово таблицы, Text2 — название, которое показывает игра: у 12 уникальных 1.0 они разные
    # («Brynabas» / «Byrnabas», «The Immortan» / «The Road Warrior»); так же делает выгрузка repoe-fork
    'Words': ('Text', 'Text2'),
}
# Числа флаконов и оберегов (работа «Флаконы и обереги», задание 1): Flasks — восстановление за глоток и время (в десятых
# долях секунды, как в таблице: RecoveryTime 30 = 3 с), у оберега — длительность; ComponentCharges — зарядов всего и за
# глоток (ссылка на базу — её Id строкой); UtilityFlaskBuffs и BuffDefinitions — что даёт оберег (свойства с числами и
# признаки без числа). Таблицы необязательные: нет их в папке — у баз этих чисел нет, и замечание это говорит.
FLASK_TABLES = {
    'Flasks': ('BaseItemType', 'LifePerUse', 'ManaPerUse', 'RecoveryTime', 'UtilityBuff'),
    'ComponentCharges': ('BaseItemTypesKey', 'MaxCharges', 'PerCharge'),
    'UtilityFlaskBuffs': ('BuffDefinition', 'StatValues'),
    'BuffDefinitions': ('Id', 'Stats', 'GrantedFlags'),
}
# Числа оружия (F2 по ресурсу, 2026-12-22): урон базы от и до, время удара в миллисекундах, шанс критического удара в сотых
# долях процента, время перезарядки самострела. Таблица необязательная: нет её — у баз этих чисел нет, и замечание это
# говорит. Скрытые свойства базы («30% урона базы — огнём») — в её implicits: их прикладывает сборщик (build.weapon_base).
WEAPON_TABLES = {
    'WeaponTypes': ('BaseItemType', 'CritChance', 'Speed', 'DamageMin', 'DamageMax', 'ReloadTime'),
}
# Что выходит на веризиевой наковальне: из какой базы и какого уникального (UniqueName — строка Words; у обычной вещи там
# слово «Void») — в какую. База уникального названа здесь прямо, записью. Таблица необязательная: нет её — баз от игры нет.
FORGE_TABLES = {
    'Expedition2VerisiumCrafts': ('OriginalBaseType', 'UniqueName', 'NewBaseType'),
}
WEAPON_PROPS = ('physical_damage_min', 'physical_damage_max', 'attack_time', 'critical_strike_chance', 'reload_time')
FLASK_DOMAIN = 'flask'        # домен баз и свойств флаконов и оберегов (BaseItemTypes.ModDomain, имя — как у repoe-fork)
FLASK_CLASSES = ('LifeFlask', 'ManaFlask', 'UtilityFlask')       # флакон жизни, флакон маны, оберег (Charms)
FLASK_PROPS = ('charges_max', 'charges_per_use', 'duration', 'life_per_use', 'mana_per_use')
DESCRIPTIONS = 'stat_descriptions.csd'
TEMPLATE_DIR = 'it'
ARMOUR = (('armour', 'Armour'), ('evasion', 'Evasion'), ('energy_shield', 'EnergyShield'), ('ward', 'Ward'))
# свойства базы, которые сборщик берёт числом (catalog/build.py BASE_PROPS) — для сверки
BASE_PROPS = (('armour', 'armour'), ('evasion', 'evasion'), ('energy_shield', 'energy_shield'), ('ward', 'ward'), ('block', 'block'))
# Умение, которое база даёт сама, игра 1.0 у щитов и баклеров показывает собственным свойством-показом (Mods с ModType
# DisplayOnlyCharacterSkill, без статов): строки ItemInherentSkills у них больше нет (в 0.5.5 была — «Поднять щит» у
# щитов, «Парирование» у баклеров). Связи свойства-показа с камнем умения в таблицах игры нет (ModGrantedSkills на него
# не ссылается), поэтому правило ведётся здесь: Mods.Id свойства-показа -> BaseItemTypes.Id камня умения с тем же
# названием (Raise Shield, Parry); обе стороны сверяются с таблицами. Камень идёт в skills_granted базы, как прежде.
# Такие же показы у копий (SpearImplicitDisplaySpearThrow1), одноручных мечей (SwordImplicitDisplayOffHandParry1) и
# ловушек (TrapImplicitDisplayShrapnelTrap1) в правило не внесены: умений этих баз не было и в данных 0.5.5.
DISPLAY_SKILLS = {'ShieldImplicitDisplayRaiseShield1': 'Metadata/Items/Gem/SkillGemShieldBlock',
                  'BucklerImplicitDisplayParry1': 'Metadata/Items/Gem/SkillGemParry'}
# как сборщик достаёт числа вставки из её текста (catalog/build.py build_augments: RE_NUMBER, RE_MARKUP)
RE_NUMBER = re.compile(r'\d+(?:\.\d+)?')
RE_MARKUP = re.compile(r'\[(?:[^\]|]*\|)?([^\]]*)\]')


class ItemsError(ValueError):
    """Таблиц, шаблонов или описаний нет, в них нет нужных столбцов или они прочитаны не так."""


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
        raise ItemsError('таблица %s: столбцы разной длины или без английского' % name)
    return [dict({c: cols[c][i] for c in cols}, _index=i) for i in range(n)]


def read_table(folder, name):
    """Строки таблицы игры name из папки: <папка>/<name>.json.gz (список строк) или <папка>/dat/<name>.json.gz (столбцы);
    берётся та, где есть все нужные столбцы (TABLES). Нет — None; есть, но без столбцов — ItemsError."""
    lost = None
    for path in (Path(folder) / (name + '.json.gz'), Path(folder) / (name + '.json'),
                 Path(folder) / 'dat' / (name + '.json.gz')):
        if not path.is_file():
            continue
        raw = path.read_bytes()
        data = json.loads((gzip.decompress(raw) if path.suffix == '.gz' else raw).decode('utf-8'))
        if isinstance(data, list):
            rows = [r if '_index' in r else dict(r, _index=i) for i, r in enumerate(data) if isinstance(r, dict)]
            if len(rows) != len(data):
                raise ItemsError('%s: не список строк' % path)
        elif isinstance(data, dict):
            rows = _rows_of(data, name)
        else:
            raise ItemsError('%s: не список строк и не таблица столбцов' % path)
        have = set(rows[0]) if rows else set((data.get('columns') or {}) if isinstance(data, dict) else ())
        need = TABLES.get(name) or FLASK_TABLES.get(name) or WEAPON_TABLES.get(name) or FORGE_TABLES.get(name) or ()
        miss = [c for c in need if c not in have]
        if rows and not miss:
            return rows
        lost = lost or (path, miss)
    if lost:
        raise ItemsError('%s: нет столбцов %s — выгрузить таблицу со всеми столбцами схемы' % (
            lost[0], ', '.join(lost[1]) or '(таблица пуста)'))
    return None


def read_tables(folder):
    """{таблица: строки} для всех TABLES из папки; чего-то нет — ItemsError со списком."""
    out, missing = {}, []
    for name in TABLES:
        rows = read_table(folder, name)
        if rows is None:
            missing.append(name)
        else:
            out[name] = rows
    if missing:
        raise ItemsError('в %s нет таблиц %s (ни <таблица>.json.gz, ни dat/<таблица>.json.gz)' % (folder, ', '.join(missing)))
    for name in list(FLASK_TABLES) + list(WEAPON_TABLES) + list(FORGE_TABLES):
        # необязательные: чисел флаконов и оружия и баз уникальных без них нет (замечание это называет), остальное — как было
        rows = read_table(folder, name)
        if rows is not None:
            out[name] = rows
    return out


# --- шаблоны предметов (.it): родовые метки баз ----------------------------------------------------------------------

RE_EXTENDS = re.compile(r'^\s*extends\s+(.*)$')
RE_QUOTED = re.compile(r'"([^"]*)"')
RE_TAG = re.compile(r'^\s*tag\s*=\s*"([^"]+)"')
RE_SECTION = re.compile(r'^\s*([A-Za-z_][A-Za-z0-9_]*)\s*$')


def _text(raw):
    """Текст файла игры: UTF-16 с меткой порядка байт, UTF-8 с ней или без."""
    if raw[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return raw.decode('utf-16')
    if raw[:3] == b'\xef\xbb\xbf':
        return raw[3:].decode('utf-8')
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        return raw.decode('utf-16-le')


def parse_template(text):
    """Шаблон предмета (.it): {extends: [пути родителей], tags: [метки раздела Base по порядку]}. Раздел — слово и блок в
    фигурных скобках (скобка на той же строке или на следующей); строки tag = "…" берутся только из раздела Base."""
    extends, tags = [], []
    depth, section, word = 0, None, None
    for line in (text or '').splitlines():
        s = line.split('//', 1)[0].strip()
        if not s:
            continue
        if depth == 0:
            m = RE_EXTENDS.match(s)
            if m:
                extends += [p for p in RE_QUOTED.findall(m.group(1)) if p and p.lower() != 'nothing']
                continue
        if depth >= 1 and section == 'Base':
            m = RE_TAG.match(s)
            if m and m.group(1) not in tags:
                tags.append(m.group(1))
        bare = RE_QUOTED.sub('""', s)                 # скобки внутри строк в кавычках — не скобки разделов
        head = bare.split('{', 1)[0].strip()
        if depth == 0 and head and RE_SECTION.match(head):
            word = head
        for ch in bare:
            if ch == '{':
                if depth == 0:
                    section = word
                depth += 1
            elif ch == '}':
                depth = max(0, depth - 1)
                if depth == 0:
                    section, word = None, None
    return {'extends': extends, 'tags': tags}


TEMPLATE_KINDS = ('.it', '.ot')          # шаблон предмета игры; .ot — шаблон объекта, если .it по этому пути нет


def read_templates(folder):
    """{путь шаблона без расширения строчными: разбор} — из файлов *.it и *.ot (и их .gz) в папке; путь — от папки
    (Metadata/Items/…); есть оба — берётся .it. Нет папки — None."""
    root = Path(folder)
    if not root.is_dir():
        return None
    found = {}
    for path in root.rglob('*'):
        name = path.name.lower()
        stem = name[:-3] if name.endswith('.gz') else name
        kind = next((k for k in TEMPLATE_KINDS if stem.endswith(k)), None)
        if not path.is_file() or kind is None:
            continue
        rel = path.relative_to(root).as_posix()
        rel = rel[:len(rel) - (len(name) - len(stem)) - len(kind)].lower()
        if rel in found and TEMPLATE_KINDS.index(found[rel][0]) <= TEMPLATE_KINDS.index(kind):
            continue
        found[rel] = (kind, path)
    out = {}
    for rel, (_kind, path) in found.items():
        raw = path.read_bytes()
        if path.name.lower().endswith('.gz'):
            raw = gzip.decompress(raw)
        out[rel] = parse_template(_text(raw))
    return out


def template_tags(path, templates, chain=()):
    """Метки шаблона path и всей цепочки его extends: ближний раньше, повторы убраны. Шаблона нет — ItemsError."""
    key = (path or '').lower()
    if key in chain:
        raise ItemsError('шаблоны предметов: цикл extends %s' % ' -> '.join(chain + (key,)))
    t = templates.get(key)
    if t is None:
        raise ItemsError('нет шаблона предмета %s.it' % path)
    out = list(t['tags'])
    for parent in t['extends']:
        out += template_tags(parent, templates, chain + (key,))
    return list(dict.fromkeys(out))


# --- описания свойств (stat_descriptions.csd): текст вставки с числами -----------------------------------------------

RE_COND = re.compile(r'!?(?:#|-?\d+)(?:\|(?:#|-?\d+))?')
RE_PLACE = re.compile(r'\{(\d*)(?::([^}]*))?\}')
# обработчик описания -> (что делает с числом, сколько знаков после запятой показывать; None — как есть)
HANDLERS = {
    'negate': (lambda v: -v, None),
    'double': (lambda v: v * 2, None),
    'negate_and_double': (lambda v: -v * 2, None),
    'times_twenty': (lambda v: v * 20, None),
    'plus_two_hundred': (lambda v: v + 200, None),
    'add_one': (lambda v: v + 1, None),
    'subtract_one': (lambda v: v - 1, None),
    'canonical_stat': (lambda v: v, None),
    'per_minute_to_per_second': (lambda v: v / 60, 1),
    'per_minute_to_per_second_0dp': (lambda v: v / 60, 0),
    'per_minute_to_per_second_1dp': (lambda v: v / 60, 1),
    'per_minute_to_per_second_2dp': (lambda v: v / 60, 2),
    'per_minute_to_per_second_2dp_if_required': (lambda v: v / 60, 2),
    'milliseconds_to_seconds': (lambda v: v / 1000, 2),
    'milliseconds_to_seconds_0dp': (lambda v: v / 1000, 0),
    'milliseconds_to_seconds_1dp': (lambda v: v / 1000, 1),
    'milliseconds_to_seconds_2dp': (lambda v: v / 1000, 2),
    'milliseconds_to_seconds_2dp_if_required': (lambda v: v / 1000, 2),
    'deciseconds_to_seconds': (lambda v: v / 10, 1),
    'divide_by_two_0dp': (lambda v: v / 2, 0),
    'divide_by_three': (lambda v: v / 3, 2),
    'divide_by_four': (lambda v: v / 4, 2),
    'divide_by_five': (lambda v: v / 5, 2),
    'divide_by_ten_0dp': (lambda v: v / 10, 0),
    'divide_by_ten_1dp': (lambda v: v / 10, 1),
    'divide_by_ten_1dp_if_required': (lambda v: v / 10, 1),
    'divide_by_fifteen_0dp': (lambda v: v / 15, 0),
    'divide_by_fifty': (lambda v: v / 50, 2),
    'divide_by_one_hundred': (lambda v: v / 100, 2),
    'divide_by_one_hundred_1dp': (lambda v: v / 100, 1),
    'divide_by_one_hundred_2dp': (lambda v: v / 100, 2),
    'divide_by_one_hundred_2dp_if_required': (lambda v: v / 100, 2),
    'divide_by_one_hundred_and_negate': (lambda v: -v / 100, 2),
}


def parse_descriptions(text):
    """Описания свойств игры, английские: {код свойства: [(коды описания, [вариант])]}; вариант — {conds — условия на числа
    по свойствам описания, flags — пометки (table_only …), text — шаблон, handlers — [(обработчик, номер свойства с 1 или
    None)]}. Языки клиента (lang "…") пропускаются."""
    out = {}
    lines = (text or '').splitlines()
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if not s.startswith('description') or i + 2 >= len(lines):
            i += 1
            continue
        head = lines[i + 1].split()
        if not head or not head[0].isdigit() or not lines[i + 2].strip().isdigit():
            i += 1
            continue
        n = int(head[0])
        ids = tuple(head[1:1 + n])
        k = int(lines[i + 2].strip())
        variants = []
        for v in lines[i + 3:i + 3 + k]:
            v = v.strip()
            a, b = v.find('"'), v.rfind('"')
            if not 0 <= a < b:
                continue
            toks = v[:a].split()
            conds = [t for t in toks if RE_COND.fullmatch(t)]
            flags = [t for t in toks if not RE_COND.fullmatch(t)]
            tail, handlers, j = v[b + 1:].split(), [], 0
            while j < len(tail):
                if j + 1 < len(tail) and tail[j + 1].isdigit():
                    handlers.append((tail[j], int(tail[j + 1])))
                    j += 2
                else:
                    handlers.append((tail[j], None))
                    j += 1
            variants.append({'conds': (conds + ['#'] * n)[:n], 'flags': flags, 'text': v[a + 1:b], 'handlers': handlers})
        block = (ids, variants)
        for sid in ids:
            out.setdefault(sid, []).append(block)
        i += 3 + k
    return out


def read_descriptions(path):
    """Описания свойств из файла stat_descriptions.csd (или .csd.gz; текст игры — UTF-16) -> parse_descriptions."""
    raw = Path(path).read_bytes()
    if str(path).lower().endswith('.gz'):
        raw = gzip.decompress(raw)
    return parse_descriptions(_text(raw))


def find_descriptions(*folders):
    """Файл описаний свойств в первой из папок (сама папка или её dat/), где он есть; нет нигде — None."""
    for folder in folders:
        if not folder:
            continue
        for sub in (Path(folder), Path(folder) / 'dat'):
            for name in (DESCRIPTIONS + '.gz', DESCRIPTIONS):
                if (sub / name).is_file():
                    return sub / name
    return None


def _cond_ok(tok, v):
    neg = tok.startswith('!')
    t = tok[1:] if neg else tok
    if t == '#':
        ok = True
    elif '|' in t:
        lo, hi = t.split('|', 1)
        ok = (lo == '#' or v >= int(lo)) and (hi == '#' or v <= int(hi))
    else:
        ok = v == int(t)
    return not ok if neg else ok


def _number(v, places):
    if isinstance(v, float):
        if places is not None:
            v = round(v, places)
        if v == int(v):
            return str(int(v))
        return ('%.*f' % (places if places is not None else 2, v)).rstrip('0').rstrip('.')
    return str(v)


def describe(block, values):
    """Строка описания block = (коды, варианты) с числами values (по кодам описания) — как её пишет игра (разметка [..|..]
    остаётся, как у repoe-fork). Ни один вариант не подходит — '' (строки на вещи нет); у подходящего варианта обработчик
    числа незнакомый — None."""
    ids, variants = block
    for var in variants:
        if var['flags'] or not all(_cond_ok(c, v) for c, v in zip(var['conds'], values)):
            continue
        vals, places = list(values), [None] * len(values)
        for name, idx in var['handlers']:
            if idx is None:
                continue                                   # пометка строки (canonical_line …): число не меняет
            if name not in HANDLERS or not 1 <= idx <= len(vals):
                return None
            fn, dp = HANDLERS[name]
            vals[idx - 1] = fn(vals[idx - 1])
            if dp is not None:
                places[idx - 1] = dp
        seq = iter(range(len(vals)))

        def put(m):
            k = int(m.group(1)) if m.group(1) else next(seq, 0)
            if not 0 <= k < len(vals):
                return m.group(0)
            spec, v = m.group(2) or '', vals[k]
            text = _number(abs(v) if spec.startswith('+') and v < 0 else v, places[k])
            if spec.startswith('+'):
                text = ('+' if v >= 0 else '-') + text
            return text
        return RE_PLACE.sub(put, var['text']).replace('\\n', '\n')
    return ''


def stat_text(ids, values, descriptions):
    """Строки текста свойств ids с числами values — как их пишет игра: [строка]. Описание берётся то, где есть свойство и
    все свойства которого есть в ids (из таких — самое полное); чисел нет у свойства описания, которого нет в ids, — 0.
    Свойство без описания строки не даёт. Незнакомый обработчик числа — None (текст не написать верно)."""
    val = {}
    for sid, v in zip(ids, values):
        val.setdefault(sid, v)
    out, done = [], set()
    for sid in ids:
        if sid in done:
            continue
        blocks = descriptions.get(sid) or []
        if not blocks:
            done.add(sid)
            continue
        fit = [b for b in blocks if set(b[0]) <= set(ids)] or blocks
        block = max(fit, key=lambda b: len(b[0]))
        line = describe(block, [val.get(x, 0) for x in block[0]])
        if line is None:
            return None
        done.update(block[0])
        if line:
            out.append(line)
    return out


# --- флаконы и обереги ----------------------------------------------------------------------------------------------

def flask_numbers(t, bases, ref_row, notes):
    """Собственные числа флаконов и оберегов — в записи баз bases (на месте), полями выгрузки repoe-fork:
      properties.life_per_use / mana_per_use — восстановление за глоток (Flasks.LifePerUse / ManaPerUse; 0 — поля нет);
      properties.duration — время восстановления флакона или длительность оберега в десятых долях секунды, как в таблице
                            (Flasks.RecoveryTime 30 = 3 с);
      properties.charges_max / charges_per_use — зарядов всего и расход за глоток (ComponentCharges.MaxCharges / PerCharge);
      grants_buff — у оберега: что он даёт, {id — BuffDefinitions.Id, stats — {свойство: число} (BuffDefinitions.Stats и
                    UtilityFlaskBuffs.StatValues по порядку), flags — свойства-признаки без числа (BuffDefinitions.
                    GrantedFlags: «нельзя заморозить» Тающего оберега)}. Нет одной из таблиц FLASK_TABLES — замечание,
    чисел нет. Строка Flasks с базой, которой нет среди баз, — пропускается; число не целое или вне разумного — ItemsError
    (столбцы прочитаны со сдвигом)."""
    lost = [n for n in FLASK_TABLES if n not in t]
    if lost:
        notes.append('числа флаконов и оберегов не взяты: в папке таблиц нет %s' % ', '.join(lost))
        return
    charges = {}
    for r in t['ComponentCharges']:
        key = r['BaseItemTypesKey']
        if isinstance(key, str) and key and key not in charges:
            charges[key] = r
    stat = lambda k, where: ref_row('Stats', k, where)['Id']        # noqa: E731

    def number(v, where, lo=0, hi=100000):
        if not _int(v) or not lo <= v <= hi:
            raise ItemsError('%s: число %r вне %d–%d — столбцы прочитаны со сдвигом' % (where, v, lo, hi))
        return v
    done = 0
    for r in t['Flasks']:
        where = 'Flasks, строка %d' % r['_index']
        bid = ref_row('BaseItemTypes', r['BaseItemType'], where + ', BaseItemType')['Id']
        b = bases.get(bid)
        if b is None:
            continue
        props = b['properties']
        c = charges.get(bid)
        if c is not None:
            props['charges_max'] = number(c['MaxCharges'], 'ComponentCharges %s, MaxCharges' % bid, 1, 1000)
            props['charges_per_use'] = number(c['PerCharge'], 'ComponentCharges %s, PerCharge' % bid, 0, 1000)
        props['duration'] = number(r['RecoveryTime'], where + ', RecoveryTime', 0, 10000)
        for key, col in (('life_per_use', 'LifePerUse'), ('mana_per_use', 'ManaPerUse')):
            if number(r[col], where + ', ' + col):
                props[key] = r[col]
        buffs = r['UtilityBuff'] or []
        if not isinstance(buffs, list):
            raise ItemsError('%s, UtilityBuff: не список ссылок (%r) — столбцы прочитаны со сдвигом' % (where, buffs))
        for k in buffs[:1]:
            u = ref_row('UtilityFlaskBuffs', k, where + ', UtilityBuff')
            d = ref_row('BuffDefinitions', u['BuffDefinition'], 'UtilityFlaskBuffs, строка %d, BuffDefinition' % u['_index'])
            ids = [stat(s, 'BuffDefinitions %s, Stats' % d['Id']) for s in d['Stats'] or ()]
            vals = u['StatValues'] or []
            if len(vals) != len(ids) or not all(_int(v) for v in vals):
                raise ItemsError('BuffDefinitions %s: статов %d, а чисел %r — столбцы прочитаны со сдвигом' % (
                    d['Id'], len(ids), vals))
            b['grants_buff'] = {'id': d['Id'], 'stats': dict(zip(ids, vals)),
                                'flags': [stat(s, 'BuffDefinitions %s, GrantedFlags' % d['Id']) for s in d['GrantedFlags'] or ()]}
        if len(buffs) > 1:
            notes.append('у %s больше одного действия оберега (UtilityBuff) — взято первое' % bid)
        done += 1
    if not done:
        notes.append('числа флаконов и оберегов не взяты: ни одна строка Flasks не нашла своей базы')


def weapon_numbers(t, bases, ref_row, notes):
    """Числа баз оружия — в properties записей bases (WEAPON_TABLES): physical_damage_min / physical_damage_max — урон базы от
    и до, attack_time — миллисекунд на удар (ударов в секунду — 1000 / attack_time), critical_strike_chance — шанс
    критического удара в сотых долях процента, reload_time — время перезарядки в миллисекундах (0 — поля нет). Таблицы нет —
    замечание, чисел нет. Строка с базой, которой нет среди баз, — пропускается; число не целое или вне разумного —
    ItemsError (столбцы прочитаны со сдвигом)."""
    lost = [n for n in WEAPON_TABLES if n not in t]
    if lost:
        notes.append('урон и скорость атаки баз оружия не взяты: в папке таблиц нет %s' % ', '.join(lost))
        return

    def number(r, col, lo, hi):
        v = r[col]
        if not _int(v) or not lo <= v <= hi:
            raise ItemsError('WeaponTypes, строка %d, %s: число %r вне %d–%d — столбцы прочитаны со сдвигом' % (
                r['_index'], col, v, lo, hi))
        return v
    done, twice = set(), []
    for r in t['WeaponTypes']:
        if r['BaseItemType'] is None:
            continue
        bid = ref_row('BaseItemTypes', r['BaseItemType'], 'WeaponTypes, строка %d, BaseItemType' % r['_index'])['Id']
        b = bases.get(bid)
        if b is None:
            continue
        if bid in done:
            twice.append(bid)
            continue
        lo, hi = number(r, 'DamageMin', 0, 5000), number(r, 'DamageMax', 0, 5000)
        if lo > hi:
            raise ItemsError('WeaponTypes, строка %d: урон от %d до %d — столбцы прочитаны со сдвигом' % (r['_index'], lo, hi))
        b['properties'].update(physical_damage_min=lo, physical_damage_max=hi, attack_time=number(r, 'Speed', 1, 20000),
                               critical_strike_chance=number(r, 'CritChance', 0, 10000))
        if number(r, 'ReloadTime', 0, 60000):
            b['properties']['reload_time'] = r['ReloadTime']
        done.add(bid)
    if twice:
        notes.append('WeaponTypes: у баз %s больше одной строки — взята первая' % ', '.join(twice[:5]))
    if not done:
        notes.append('урон и скорость атаки баз оружия не взяты: ни одна строка WeaponTypes не нашла своей базы')


# --- сборка файлов -------------------------------------------------------------------------------------------------

def unique_bases(t, ref_row, notes):
    """{номер строки Words: BaseItemTypes.Id} — на какой базе стоит уникальный, по таблице кузницы рун (FORGE_TABLES): запись, а не
    название — название бывает у двух баз. Это начало его цепочки: база, которую куют, но которая сама ни из чего не
    выходит (12 уникальных 1.0.1.2 куют в два шага, и второй начинается с кованой). Начала нет — таблица базу не
    называет: у «Geofri's Sanctuary» и «Horror's Flight» в обоих столбцах одна и та же кованая. Начал несколько — не
    взято ни одно, и замечание это говорит. Таблицы нет — пусто и замечание."""
    lost = [n for n in FORGE_TABLES if n not in t]
    if lost:
        notes.append('базы уникальных от самой игры не взяты: в папке таблиц нет ' + ', '.join(lost))
        return {}
    named, was, made = {r['WordsKey'] for r in t['UniqueStashLayout']}, {}, {}
    for r in t['Expedition2VerisiumCrafts']:
        where = 'Expedition2VerisiumCrafts, строка %d' % r['_index']
        ref_row('Words', r['UniqueName'], where + ', UniqueName')
        for col, into in (('OriginalBaseType', was), ('NewBaseType', made)):
            into.setdefault(r['UniqueName'], set()).add(ref_row('BaseItemTypes', r[col], '%s, %s' % (where, col))['Id'])
    said = {k: was[k] - made[k] for k in was if k in named}
    odd = sorted((t['Words'][k]['Text2'] or t['Words'][k]['Text']) for k, ids in said.items() if len(ids) > 1)
    if odd:
        notes.append('Expedition2VerisiumCrafts называет несколько баз у %s — не взяты' % ', '.join(odd))
    return {k: ids.pop() for k, ids in said.items() if len(ids) == 1}


def items_from_tables(t, templates, descriptions, ref=None):
    """({имя файла: содержимое}, замечания) из строк таблиц t ({таблица: строки}), шаблонов предметов (read_templates),
    описаний свойств (parse_descriptions) и прежнего base_items.json ref (имена номеров доменов; None — номера строкой).
    Ссылка вне таблицы, шаблона нет — ItemsError."""
    def ref_row(table, k, where):
        if _int(k) and 0 <= k < len(t[table]):
            return t[table][k]
        raise ItemsError('%s: ссылка %r вне таблицы %s (строк %d) — столбцы прочитаны со сдвигом (схема dat-schema '
                         'отстала от патча)' % (where, k, table, len(t[table])))

    def refs(table, ks, where):
        if not isinstance(ks, list):
            raise ItemsError('%s: не список ссылок (%r) — столбцы прочитаны со сдвигом' % (where, ks))
        return [ref_row(table, k, where) for k in ks]

    def by_base(table, where):
        out, twice = {}, []
        for r in t[table]:
            k = r['BaseItemType']
            if k is None:
                continue
            ref_row('BaseItemTypes', k, '%s, строка %d, BaseItemType' % (table, r['_index']))
            if k in out:
                twice.append(t['BaseItemTypes'][k]['Id'])
                continue
            out[k] = r
        if twice:
            notes.append('%s: у баз %s больше одной строки — взята первая' % (where, ', '.join(twice[:5])))
        return out

    notes = []
    if templates is None:
        raise ItemsError('нет шаблонов предметов (.it): без них у баз нет родовых меток (armour, weapon, onehand, default…)')
    rows = t['BaseItemTypes']
    if not rows:
        raise ItemsError('таблица BaseItemTypes пуста')
    domains, more = dat_mods.names_from_ref(rows, ref or {}, 'ModDomain', 'domain')
    notes += more
    attrs = by_base('AttributeRequirements', 'AttributeRequirements')
    armour = by_base('ArmourTypes', 'ArmourTypes')
    shield = by_base('ShieldTypes', 'ShieldTypes')
    inherent = by_base('ItemInherentSkills', 'ItemInherentSkills')
    base_ids = {r['Id'] for r in rows}
    parent_tags, why = {}, {}
    lost_parents = collections.Counter()
    bases, unnamed = {}, collections.Counter()
    for r in rows:
        where = 'BaseItemTypes, строка %d (%s)' % (r['_index'], r['Id'])
        if not isinstance(r['Id'], str) or not r['Id']:
            raise ItemsError('BaseItemTypes, строка %d: Id %r не строка — столбцы прочитаны со сдвигом' % (r['_index'], r['Id']))
        if r['Id'] in bases:
            notes.append('повтор Id в BaseItemTypes (взята первая строка): %s' % r['Id'])
            continue
        parent = r['InheritsFrom'] or ''
        if parent not in parent_tags:
            try:
                parent_tags[parent] = template_tags(parent, templates) if parent else []
            except ItemsError as e:
                parent_tags[parent], why[parent] = None, str(e)
        if parent_tags[parent] is None:
            lost_parents[parent] += 1
            continue
        own = [x['Id'] for x in refs('Tags', r['Tags'], where + ', Tags')]
        cls = ref_row('ItemClasses', r['ItemClass'], where + ', ItemClass')['Id'] if r['ItemClass'] is not None else None
        vis = ref_row('ItemVisualIdentity', r['ItemVisualIdentity'], where + ', ItemVisualIdentity') \
            if r['ItemVisualIdentity'] is not None else None
        dom = r['ModDomain']
        if dom not in domains:
            unnamed[dom] += 1
        props = {}
        a = armour.get(r['_index'])
        if a is not None:
            for key, col in ARMOUR:
                if _int(a[col]) and a[col]:
                    props[key] = {'max': a[col], 'min': a[col]}
            if _int(a['IncreasedMovementSpeed']) and a['IncreasedMovementSpeed']:
                props['movement_speed'] = a['IncreasedMovementSpeed']
        s = shield.get(r['_index'])
        if s is not None and s['Block'] is not None:
            props['block'] = s['Block']
        req = attrs.get(r['_index'])
        skills = inherent.get(r['_index'])
        implicits = [m['Id'] for m in refs('Mods', r['Implicit_Mods'], where + ', Implicit_Mods')]
        granted = [ref_row('BaseItemTypes', ref_row('SkillGems', k, 'ItemInherentSkills, строка %d, SkillsGranted'
                                                    % skills['_index'])['BaseItemType'],
                           'SkillGems, BaseItemType')['Id'] for k in skills['SkillsGranted'] or ()] if skills is not None else None
        shown = [DISPLAY_SKILLS[m] for m in implicits if m in DISPLAY_SKILLS]
        for gem in shown:
            if gem not in base_ids:
                raise ItemsError('%s: свойство-показ умения есть, а камня %s в BaseItemTypes нет — правило DISPLAY_SKILLS '
                                 'устарело' % (where, gem))
        if shown:
            granted = (granted or []) + [g for g in shown if g not in (granted or [])]
        bases[r['Id']] = {
            'domain': domains.get(dom, str(dom)), 'drop_level': r['DropLevel'],
            'implicits': implicits,
            'item_class': cls, 'name': r['Name'], 'properties': props,
            'requirements': {'dexterity': req['ReqDex'], 'intelligence': req['ReqInt'], 'level': r['DropLevel'],
                             'strength': req['ReqStr']} if req is not None else None,
            'skills_granted': granted,
            'tags': own + parent_tags[parent],
            'visual_identity': {'dds_file': vis['DDSFile']} if vis is not None else None}
    if lost_parents:
        raise ItemsError('нет шаблонов предметов для %d баз (родители: %s; %s) — выгрузить Metadata/Items/**/*.it' % (
            sum(lost_parents.values()), ', '.join('%s (%d)' % kv for kv in lost_parents.most_common(8)),
            '; '.join(sorted(set(why.values()))[:3])))
    for dom, n in sorted(unnamed.items(), key=lambda kv: str(kv[0])):
        ids = [k for k, b in bases.items() if b['domain'] == str(dom)]
        notes.append('ModDomain %s без имени (в прежнем base_items.json баз с этим номером нет): %d баз, например %s' % (
            dom, n, ', '.join(ids[:3])))
    flask_numbers(t, bases, ref_row, notes)
    weapon_numbers(t, bases, ref_row, notes)

    classes = {r['Id']: {'name': r['Name']} for r in t['ItemClasses'] if isinstance(r['Id'], str) and r['Id']}

    by_core = collections.defaultdict(list)
    for r in t['SoulCoreStats']:
        ref_row('SoulCores', r['SoulCore'], 'SoulCoreStats, строка %d, SoulCore' % r['_index'])
        by_core[r['SoulCore']].append(r)
    augments, mute = {}, []
    for r in t['SoulCores']:
        where = 'SoulCores, строка %d' % r['_index']
        key = ref_row('BaseItemTypes', r['BaseItemType'], where + ', BaseItemType')['Id']
        cats = {}
        for s in by_core.get(r['_index'], ()):
            sw = 'SoulCoreStats, строка %d' % s['_index']
            ids = [x['Id'] for x in refs('Stats', s['Stats'], sw + ', Stats')]
            vals = s['StatsValues'] or []
            if not ids:
                continue
            if len(ids) != len(vals) or not all(_int(v) for v in vals):
                raise ItemsError('%s: статов %d, а чисел %r — столбцы прочитаны со сдвигом' % (sw, len(ids), vals))
            cat = ref_row('SoulCoreStatCategories', s['StatCategory'], sw + ', StatCategory')['Id']
            if cat in cats:
                notes.append('вставка %s: категория %s дважды — взята первая строка' % (key, cat))
                continue
            text = stat_text(ids, vals, descriptions)
            if text is None:
                mute.append('%s (%s)' % (key.rsplit('/', 1)[-1], cat))
                text = []
            cats[cat] = {'stat_text': text, 'stats': [{'id': x} for x in ids]}
        rec = {'categories': cats}
        lim = ref_row('SoulCoreLimits', r['Limit'], where + ', Limit') if r['Limit'] is not None else None
        if lim is not None:
            txt = lim['Text'] or ''
            rec['limit'] = txt.replace('{0}', str(lim['Limit'])) if txt else str(lim['Limit'])
        if r['RequiredLevel']:
            rec['required_level'] = r['RequiredLevel']
        rec['type_id'] = ref_row('SoulCoreTypes', r['Type'], where + ', Type')['Id'] if r['Type'] is not None else None
        if key in augments:
            notes.append('повтор вставки %s в SoulCores (взята первая строка)' % key)
            continue
        augments[key] = rec
    if mute:
        notes.append('описание с незнакомым обработчиком числа — текста нет, чисел нет: %s' % ', '.join(mute))

    uniques, stands = {}, unique_bases(t, ref_row, notes)
    for r in t['UniqueStashLayout']:
        where = 'UniqueStashLayout, строка %d' % r['_index']
        word = ref_row('Words', r['WordsKey'], where + ', WordsKey') if r['WordsKey'] is not None else None
        vis = ref_row('ItemVisualIdentity', r['ItemVisualIdentityKey'], where + ', ItemVisualIdentityKey') \
            if r['ItemVisualIdentityKey'] is not None else None
        kind = ref_row('UniqueStashTypes', r['UniqueStashTypesKey'], where + ', UniqueStashTypesKey') \
            if r['UniqueStashTypesKey'] is not None else None
        uniques[str(r['_index'])] = {
            'is_alternate_art': bool(r['IsAlternateArt']), 'item_class': kind['Id'] if kind else None,
            'name': (word['Text2'] or word['Text']) if word else None, 'visual_identity': {'dds_file': vis['DDSFile']} if vis else None}
        # внутреннее слово таблицы, когда игра показывает другое название: им уникальный назван в таблицах Exiled
        # Exchange 2 (refName) — по нему находятся его базы и имена на языках (catalog/build.py, build_uniques)
        if word and word['Text2'] and word['Text'] and word['Text2'] != word['Text']:
            uniques[str(r['_index'])]['ref_name'] = word['Text']
        if r['WordsKey'] in stands:
            uniques[str(r['_index'])]['base'] = stands[r['WordsKey']]
    return {'base_items.json': bases, 'item_classes.json': classes, 'augments.json': augments,
            'uniques.json': uniques}, notes


def default_ref(sources=None):
    """Прежний base_items.json по умолчанию: последняя полная версия в catalog/sources (папка с base_items.json и без
    early.json) -> путь или None."""
    root = Path(sources) if sources else HERE / 'sources'
    key = lambda p: [int(x) if x.isdigit() else -1 for x in re.split(r'[.-]', p.name)]  # noqa: E731
    full = [p for p in (root.iterdir() if root.is_dir() else ()) if p.is_dir() and (p / 'base_items.json').is_file()
            and not (p / 'early.json').is_file()]
    return max(full, key=key) / 'base_items.json' if full else None


def load_ref(ref):
    """Прежний base_items.json: словарь как есть, путь к файлу или None -> словарь (или {})."""
    if isinstance(ref, (str, Path)):
        return json.loads(Path(ref).read_text(encoding='utf-8'))
    return ref or {}


def items_from_dat(tables, templates=None, descriptions=None, ref=None, out=None):
    """({файл: содержимое}, замечания) из таблиц игры в папке tables. templates — папка шаблонов .it (по умолчанию
    <tables>/it), descriptions — файл описаний свойств (по умолчанию ищется в tables, tables/dat и out/dat), ref — прежний
    base_items.json (путь или словарь; по умолчанию — default_ref). Нет таблиц, шаблонов, описаний или ссылка вне таблицы —
    ItemsError."""
    t = read_tables(tables)
    tpl = read_templates(templates if templates else Path(tables) / TEMPLATE_DIR)
    if not tpl:
        raise ItemsError('нет шаблонов предметов (.it) в %s — выгрузить из клиента Metadata/Items/**/*.it: без них у баз нет '
                         'родовых меток (armour, weapon, onehand, default…)' % (templates or Path(tables) / TEMPLATE_DIR))
    path = Path(descriptions) if descriptions else find_descriptions(tables, out)
    if path is None or not path.is_file():
        raise ItemsError('нет описаний свойств %s(.gz) (ни в %s, ни в %s/dat%s) — по ним пишется текст вставок' % (
            DESCRIPTIONS, tables, tables, ', ни в %s/dat' % out if out else ''))
    if ref is None:
        ref = default_ref()
    return items_from_tables(t, tpl, read_descriptions(path), load_ref(ref))


def check_items(files):
    """Что у баз, классов, вставок и уникальных игры есть всегда (0.5.5.10: баз 5496, снаряжения 1888, классов 118,
    вставок 313, уникальных 449; 1.0.0.2: 5921, 1940, 124, 318, 517): [замечание]. Пусто — таблицы и шаблоны прочитаны так,
    как их читает repoe-fork."""
    bases = (files or {}).get('base_items.json') or {}
    classes = (files or {}).get('item_classes.json') or {}
    augments = (files or {}).get('augments.json') or {}
    uniques = (files or {}).get('uniques.json') or {}
    out = []
    if len(bases) < 1000:
        out.append('баз %d — меньше 1000' % len(bases))
    gear = [b for b in bases.values() if b.get('domain') == 'item']
    if len(gear) < 500:
        out.append('баз снаряжения (domain item) %d — меньше 500: номера доменов не получили имён' % len(gear))
    if gear:
        n = sum(1 for b in gear if 'default' not in b['tags'])
        if n * 20 > len(gear):
            out.append('метки default нет у %d из %d баз снаряжения — шаблоны предметов (.it) прочитаны не так' % (n, len(gear)))
        for cls, tag in (('Body Armour', 'body_armour'), ('Helmet', 'helmet'), ('Wand', 'wand'), ('Ring', 'ring')):
            mine = [b for b in gear if b.get('item_class') == cls]
            if mine and sum(1 for b in mine if tag in b['tags']) * 10 < len(mine) * 9:
                out.append('у баз класса %s нет родовой метки %s — шаблоны предметов прочитаны не так' % (cls, tag))
        body = [b for b in gear if b.get('item_class') == 'Body Armour']
        if body and sum(1 for b in body if b['properties']) * 10 < len(body) * 9:
            out.append('у нательных доспехов нет брони, уклонения и энергощита — ArmourTypes прочитана не так')
        bad = sum(1 for b in gear if b.get('requirements') and not all(
            _int(b['requirements'][k]) and 0 <= b['requirements'][k] <= 500 for k in ('strength', 'dexterity', 'intelligence')))
        if bad * 20 > len(gear):
            out.append('требования атрибутов не число 0–500 у %d баз — AttributeRequirements прочитана не так' % bad)
        bad = sum(1 for b in gear if not _int(b.get('drop_level')) or not 0 <= b['drop_level'] <= 100)
        if bad * 20 > len(gear):
            out.append('уровень базы не число 0–100 у %d из %d баз снаряжения' % (bad, len(gear)))
    names = [b.get('name') for b in bases.values()]
    if sum(1 for n in names if not isinstance(n, str)) * 20 > max(1, len(names)):
        out.append('имя базы не строка у многих баз — столбцы прочитаны не так')
    art = sum(1 for b in gear if str((b.get('visual_identity') or {}).get('dds_file') or '').lower().endswith('.dds'))
    if gear and art * 10 < len(gear) * 9:
        out.append('рисунок .dds есть у %d из %d баз снаряжения — ItemVisualIdentity прочитана не так' % (art, len(gear)))
    if len(classes) < 30:
        out.append('классов предметов %d — меньше 30' % len(classes))
    lost = sorted({b.get('item_class') for b in bases.values() if b.get('item_class')} - set(classes))
    if lost:
        out.append('классы баз, которых нет в таблице классов: %s' % ', '.join(lost[:5]))
    if len(augments) < 50:
        out.append('вставок %d — меньше 50' % len(augments))
    elif augments:
        cats = [c for a in augments.values() for c in a['categories'].values()]
        if sum(1 for a in augments.values() if a['categories']) * 10 < len(augments) * 8:
            out.append('у вставок нет свойств (SoulCoreStats) больше чем у 20%')
        if cats and sum(1 for c in cats if c['stat_text']) * 10 < len(cats) * 8:
            out.append('текста свойств нет у %d из %d категорий вставок — описания свойств не прочитаны'
                       % (sum(1 for c in cats if not c['stat_text']), len(cats)))
        if sum(1 for a in augments.values() if a.get('type_id')) * 10 < len(augments) * 9:
            out.append('у вставок нет рода (type_id)')
        missing = [k for k in augments if k not in bases]
        if missing:
            out.append('вставок нет среди баз: %s' % ', '.join(missing[:3]))
    # числа флаконов и оберегов (flask_numbers): есть хоть у одной базы — должны быть у всех и быть похожими на себя
    flasks = [b for b in bases.values() if b.get('domain') == FLASK_DOMAIN and b.get('item_class') in FLASK_CLASSES]
    if any('charges_max' in (b.get('properties') or {}) for b in flasks):
        odd = []
        for b in flasks:
            p = b.get('properties') or {}
            per, top, time = p.get('charges_per_use'), p.get('charges_max'), p.get('duration')
            kind = {'LifeFlask': 'life_per_use', 'ManaFlask': 'mana_per_use'}.get(b['item_class'])
            if not (_int(per) and _int(top) and 0 < per <= top and _int(time) and time > 0) or \
                    (kind and not p.get(kind)) or (b['item_class'] == 'UtilityFlask' and not b.get('grants_buff')):
                odd.append(str(b.get('name')))
        if odd:
            out.append('числа флаконов и оберегов не похожи на себя у %d из %d баз (%s) — Flasks / ComponentCharges / '
                       'UtilityFlaskBuffs прочитаны не так' % (len(odd), len(flasks), ', '.join(odd[:3])))
    # числа оружия (weapon_numbers): есть хоть у одной базы — у оружия с меткой weapon должны быть почти у всех
    arms = [b for b in gear if 'weapon' in (b.get('tags') or ())]
    if any('attack_time' in (b.get('properties') or {}) for b in arms):
        n = sum(1 for b in arms if 'attack_time' in (b.get('properties') or {}))
        real = sum(1 for b in arms if (b.get('properties') or {}).get('physical_damage_max'))
        if real * 2 < n:
            out.append('урона нет у %d из %d баз оружия — WeaponTypes прочитана не так' % (n - real, n))
    if len(uniques) < 100:
        out.append('уникальных %d — меньше 100' % len(uniques))
    elif sum(1 for u in uniques.values() if isinstance(u.get('name'), str) and u['name']
             and str((u.get('visual_identity') or {}).get('dds_file') or '').lower().endswith('.dds')) * 10 < len(uniques) * 9:
        out.append('у уникальных нет имени или рисунка .dds больше чем у 10% — таблицы прочитаны не так')
    return out


def dumps(data):
    return json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def write(out, files):
    """Файлы files ({имя: содержимое}) в папку out. -> {файл: (байт, SHA-256)}."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    bodies = {name: dumps(files[name]) for name in FILES}
    done = {}
    for name, body in bodies.items():
        (out / name).write_bytes(body)
        done[name] = (len(body), hashlib.sha256(body).hexdigest())
    return done


def sources_from_dat(tables, out, ref=None, templates=None, descriptions=None):
    """Для catalog/refresh.py: базы, классы, вставки и уникальные из таблиц игры в папке tables -> четыре файла в папку out.
    ref — прежний base_items.json (имена доменов; по умолчанию — default_ref); templates — папка шаблонов .it (по умолчанию
    <tables>/it); описания свойств — в tables, tables/dat или out/dat. -> {bases, classes, augments, uniques, notes,
    files: {файл: (байт, SHA-256)}}. Чего-то нет, ссылка вне таблицы, проверка не прошла — ItemsError, ничего не записано."""
    files, notes = items_from_dat(tables, templates, descriptions, ref, out)
    found = check_items(files)
    if found:
        raise ItemsError('базы и вставки из таблиц %s прочитаны не так:\n  %s' % (tables, '\n  '.join(found)))
    return {'bases': len(files['base_items.json']), 'classes': len(files['item_classes.json']),
            'augments': len(files['augments.json']), 'uniques': len(files['uniques.json']), 'notes': notes,
            'files': write(out, files)}


# --- сверка с выгрузкой repoe-fork ----------------------------------------------------------------------------------

def base_view(b):
    """Запись базы — только то, что берёт сборщик (build_bases и соседи): {поле: значение}."""
    b = b or {}
    p = b.get('properties') or {}
    req = b.get('requirements') or {}
    return {'name': b.get('name'), 'item_class': b.get('item_class'), 'domain': b.get('domain'),
            'drop_level': b.get('drop_level'), 'tags': list(b.get('tags') or ()), 'implicits': list(b.get('implicits') or ()),
            'requirements': {k: v for k, v in (('level', req.get('level')), ('str', req.get('strength')),
                                               ('dex', req.get('dexterity')), ('int', req.get('intelligence'))) if v},
            'props': {name: p[key]['min'] for key, name in BASE_PROPS if isinstance(p.get(key), dict) and p[key].get('min')},
            'block': p.get('block') or None, 'speed': p.get('movement_speed') or None,
            'skills_granted': list(b.get('skills_granted') or ()),
            'art': (b.get('visual_identity') or {}).get('dds_file') or None,
            # числа флакона и оберега (flask_numbers): у прочих баз — None
            'flask': {k: p[k] for k in FLASK_PROPS if p.get(k) is not None} or None,
            # числа оружия (weapon_numbers): у прочих баз — None
            'weapon': {k: p[k] for k in WEAPON_PROPS if p.get(k) is not None} or None}


def augment_vals(body):
    """Числа категории вставки так, как их берёт сборщик (build_augments): из stat_text, если чисел столько же, сколько
    свойств; иначе None."""
    ids = [s['id'] for s in body.get('stats') or ()]
    nums = [float(n) for n in RE_NUMBER.findall(RE_MARKUP.sub(r'\1', ' '.join(body.get('stat_text') or [])))]
    return [int(n) if n == int(n) else n for n in nums] if len(nums) == len(ids) else None


def augment_view(a):
    """Запись вставки — только то, что берёт сборщик: {поле: значение}; категории — только со свойствами."""
    a = a or {}
    cats = {c: b for c, b in (a.get('categories') or {}).items() if b.get('stats')}
    return {'type_id': a.get('type_id'), 'required_level': a.get('required_level') or 0, 'limit': a.get('limit'),
            'categories': sorted(cats), 'stats': {c: [s['id'] for s in b['stats']] for c, b in cats.items()},
            'vals': {c: augment_vals(b) for c, b in cats.items()}}


def unique_view(u):
    u = u or {}
    return {'name': u.get('name'), 'item_class': u.get('item_class'),
            'art': (u.get('visual_identity') or {}).get('dds_file') or None, 'is_alternate_art': bool(u.get('is_alternate_art'))}


def class_view(c):
    return {'name': (c or {}).get('name')}


VIEWS = {'base_items.json': base_view, 'item_classes.json': class_view, 'augments.json': augment_view,
         'uniques.json': unique_view}


def diff(name, ours, theirs):
    """Отличия двух выгрузок одного файла по полям, которые читает сборщик: [(ключ, поле, наше, их)]; ключ есть только в
    одной — поле «запись»."""
    view = VIEWS[name]
    out = []
    for key in list(ours) + [k for k in theirs if k not in ours]:
        a, b = ours.get(key), theirs.get(key)
        if a is None or b is None:
            out.append((key, 'запись', a is not None, b is not None))
            continue
        va, vb = view(a), view(b)
        out += [(key, f, va[f], vb[f]) for f in va if va[f] != vb[f]]
    return out


def compare(files, folder):
    """Сводка сверки с выгрузкой repoe-fork в папке folder: {файл: {common, only_ours, only_theirs, fields: {поле: число},
    diffs}}; файла там нет — его нет и в сводке."""
    out = {}
    for name in FILES:
        path = Path(folder) / name
        if not path.is_file():
            continue
        theirs = json.loads(path.read_text(encoding='utf-8'))
        d = diff(name, files[name], theirs)
        out[name] = {'common': len(set(files[name]) & set(theirs)),
                     'only_ours': sum(1 for x in d if x[1] == 'запись' and x[2]),
                     'only_theirs': sum(1 for x in d if x[1] == 'запись' and x[3]),
                     'fields': dict(collections.Counter(f for _, f, _, _ in d if f != 'запись')), 'diffs': d}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description='Базы, классы, вставки и уникальные из таблиц игры -> base_items.json, '
                                             'item_classes.json, augments.json, uniques.json (как repoe-fork)')
    ap.add_argument('--tables', required=True, help='папка таблиц игры (<Таблица>.json.gz или dat/<Таблица>.json.gz)')
    ap.add_argument('--out', required=True, help='куда записать четыре файла')
    ap.add_argument('--compare', help='папка выгрузки repoe-fork (те же четыре файла): сверить поля')
    ap.add_argument('--ref', help='прежний base_items.json (имена доменов); по умолчанию — последняя полная версия в '
                                  'catalog/sources')
    ap.add_argument('--templates', help='папка шаблонов предметов Metadata/Items/….it (по умолчанию <tables>/it)')
    ap.add_argument('--descriptions', help='файл stat_descriptions.csd(.gz) (по умолчанию — в папке таблиц или её dat/)')
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    ref = Path(args.ref) if args.ref else default_ref()
    if not ref or not ref.is_file():
        print('нет прежнего base_items.json (--ref): по нему номера доменов получают имена')
        return USAGE
    try:
        files, notes = items_from_dat(args.tables, args.templates, args.descriptions, ref, args.out)
    except ItemsError as e:
        print('ОТКАЗ: %s' % e)
        return REFUSED
    found = check_items(files)
    bases = files['base_items.json']
    print('баз: %d (снаряжения %d, классов %d) | вставок: %d | уникальных: %d | имена доменов — по %s' % (
        len(bases), sum(1 for b in bases.values() if b['domain'] == 'item'), len(files['item_classes.json']),
        len(files['augments.json']), len(files['uniques.json']), ref))
    for note in notes:
        print('  замечание: %s' % note)
    if found:
        print('ОТКАЗ: таблицы прочитаны не так:\n  ' + '\n  '.join(found))
        return REFUSED
    for name, (size, sha) in write(args.out, files).items():
        print('%s: %d байт, SHA-256 %s' % (Path(args.out) / name, size, sha))
    if args.compare:
        for name, c in compare(files, args.compare).items():
            print('сверка %s с %s: общих %d, только здесь %d, только там %d; отличия по полям: %s' % (
                name, args.compare, c['common'], c['only_ours'], c['only_theirs'],
                ', '.join('%s %d' % kv for kv in sorted(c['fields'].items())) or 'нет'))
    return OK


if __name__ == '__main__':
    sys.exit(main())
