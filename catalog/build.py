# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Каталог данных игры: из открытых выгрузок — в компактные файлы на идентификаторах игры.

Зачем. План, редактор, сравнение вещей и будущие помощники (крафт) должны брать факты игры из одного
места, а не из строк, записанных руками. Ключи в каталоге — идентификаторы самой игры (код зоны
`G1_4`, семейство аффикса `IncreasedLife`, свойство `base_maximum_life`), слова на языке игрока лежат
отдельным слоем. После патча каталог пересобирается этим же скриптом.

Откуда данные:
  * repoe-fork/poe2 — выгрузка таблиц игры (английская): зоны, базы предметов, аффиксы, уникальные предметы;
  * Exiled Exchange 2 — названия баз и тексты свойств на языках игры (ru, en, …), имена уникальных предметов;
  * таблицы самой игры на всех 10 языках клиента (папка dat/ в источниках; как их получить — catalog/dat_pack.py):
    реплики NPC и боссов, системные строки лога, названия зон.

Что получается (каждая часть — обычный словарь, сохраняется как JSON):
  areas   — зоны: код -> название, акт, уровень, город, точка перехода, соседние зоны, боссы;
  bases   — базы снаряжения: id -> название, класс, метки, уровень, требования;
  uniques — уникальные предметы: английское имя -> класс, свой рисунок, базы (имя на языке клиента — в слое языка);
  mods    — аффиксы по семействам: префикс или суффикс, свойства, ступени (уровень предмета, числа,
            на каких метках баз бывает);
  waystones — путевые камни: тир -> уровень зоны и сила аффиксов; аффиксы камней по семействам, с тем,
            чем игра платит за каждый;
  craft   — крафт: веса свойств по классам предметов (их в файлах игры нет — выжимка страниц poe2db,
            которую в папку источников кладут отдельно и с разрешения пользователя; какие свойства на странице — решает
            таблица игры, build_craft), правила валюты и icons — рисунки того, что крафт советует потратить (сферы,
            сущности, руны, предзнаменования, кости);
  lang    — слой языка: название базы, названия зон (areas) и текст свойства: # — на месте числа свойства, число самого
            текста («раз в 6 секунд») — текстом (settle_phrases), «+» перед числом — у ключей plus;
  log     — что игра пишет в лог, по языкам клиента (log-<язык>.json.gz): реплики по кодам строк, имена NPC,
            системные строки (уровень героя, смерть, награда, очки умений) и тексты свойств (stat: коды свойств ->
            шаблоны) — по ним строка награды находит, какое свойство дала игра;
  names   — названия из игры на её языках по английскому названию (names-<язык>.json.gz): предметы, монстры,
            NPC, задания, зоны, узлы дерева, метки карты мира, механики — так страница на этом языке показывает пары
            «Русское (English)» плана, а русская страница — узлы деревьев и названия, которые план записал не по-русски.

Запуск: python -I catalog/build.py [--fetch] [--sources ПАПКА] [--out ПАПКА] [--lang ru en]
  --fetch    скачать исходные файлы в ПАПКА/<версия данных игры>/ (рядом ложится SOURCE.txt: откуда,
             размер, контрольная сумма) и запомнить эту версию в ПАПКА/current.txt;
  --sources  откуда читать исходные файлы; без неё они читаются из сети в память и на диск не кладутся;
  --out      куда записать каталог: ПАПКА/<версия>/ и ПАПКА/current.txt; без неё печатается только сводка.
После патча игры: python -I catalog/build.py --fetch --sources catalog/sources --out catalog/data
В папке источников лежат только скачанные файлы: скрипты туда не кладутся и оттуда не запускаются.
"""
import argparse
import collections
import hashlib
import json
import os
import re
import statistics
import sys
import time
import urllib.request
from pathlib import Path

# вопросы к готовому каталогу (бывает ли аффикс на базе, его ступени) — те же, что у плеера
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'planner'))
import basepick  # noqa: E402
from gamedata import ARMOUR_KINDS, AUGMENT_ON, augment_fits, fits, phrase_for, tiers  # noqa: E402,F401
from itemstats import unmark  # noqa: E402 — разметка игры снимается одним правилом и здесь, и в копии предмета

REPOE ='https://raw.githubusercontent.com/repoe-fork/poe2/master/'
REPOE_SITE = 'https://repoe-fork.github.io/poe2/'     # та же выгрузка, как она выложена сайтом
EE2 = 'https://raw.githubusercontent.com/Kvan7/Exiled-Exchange-2/master/renderer/public/data/'
# имя файла в папке источников -> откуда он берётся
SOURCES = {
    'version.txt': REPOE + 'version.txt',
    'world_areas.json': REPOE + 'data/world_areas.json',
    'base_items.json': REPOE + 'data/base_items.json',
    'mods.json': REPOE + 'data/mods.json',
    'stat_descriptions.json': REPOE + 'data/stat_translations/stat_descriptions.json',
    'skill_gems.json': REPOE + 'data/skill_gems.json',
    # умения камней: резерв духа по уровням камня (у камня — spirit; на странице забега — «нужно N духа»)
    'skills.json': REPOE + 'data/skills.json',
    'augments.json': REPOE + 'data/augments.json',
    # таблица классов предметов: как игра называет класс («Shield» -> «Shields») — так его пишут фильтры
    'item_classes.json': REPOE + 'data/item_classes.json',
    # дерево атласа (основное и по механикам): из него planner/atlasgeo.py собирает карту для страницы.
    # Сжатый файл лежит только на сайте выгрузки, в самом хранилище его нет.
    'Atlas.min.json': REPOE_SITE + 'passive_skill_trees/Atlas.min.json',
    # уникальные предметы игры: английское имя, класс и рисунок (у каждого свой, не рисунок базы)
    'uniques.json': REPOE + 'data/uniques.json',
}
LANG_FILES = ('items.ndjson', 'stats.ndjson')
# Имена уникальных предметов на языках клиента — таблицы предметов Exiled Exchange 2 (у ru и en они и так берутся
# с LANG_FILES): язык каталога -> папка этого языка у Exiled Exchange 2. Тайского там нет — тайский клиент пишет
# имена уникальных по-английски (сверено по poe2db th).
UNIQUE_LANGS = {'de': 'de', 'fr': 'fr', 'es': 'es', 'pt': 'pt', 'ja': 'ja', 'ko': 'ko', 'zh-Hant': 'cmn-Hant'}
# Снаряжение в данных игры — всё из раздела item; служебные заготовки в каталог не идут.
# (По меткам его не отобрать: у скипетров, жезлов и посохов нет общей метки «оружие».)
SKIP_CLASSES = {'HiddenItem'}
# Самоцветы (Jewels) — тоже снаряжение, но их базы и свойства игра держит в разделе misc, а не item. В каталог они идут
# теми же записями, что вещи: базы — в bases, свойства — семействами в mods (build_mods).
JEWEL_CLASSES = ('Jewel',)
# Флаконы и обереги (работа «Флаконы и обереги», задание 1): флакон жизни, флакон маны и оберег (класс игры UtilityFlask,
# «Charms») — раздел игры flask. В каталог они идут теми же записями, что вещи: базы — в bases (свои числа — полем flask),
# свойства — семействами в mods (build_mods, flask_families); чего в общих частях нет — часть flasks (build_flasks).
FLASK_CLASSES = ('LifeFlask', 'ManaFlask', 'UtilityFlask')
FLASK_DOMAIN = 'flask'
# Монеты Просперо Убийцы (Assassin, 1.0; работа «Монеты Просперо»): база «Prospero's Coin» (класс AssassinCoin) и её
# свойства — раздел игры 40 (BaseItemTypes.ModDomain = Mods.Domain; имени у раздела нет — пишется номером). У базы монеты
# одна метка — default, а вес её свойств — на default, который носит всё снаряжение. Поэтому раздел записан меткой
# «domain:<номер>» (coin_tag): её получают базы монеты (build_bases), её ждут ступени их семейств полем need (coin_families;
# gamedata.fits — как у флаконов). Свойства снаряжения веса на default не дают: на монету они не садятся.
COIN_CLASSES = ('AssassinCoin',)


def coin_tag(domain):
    """Метка раздела игры монеты: у её баз и в need её свойств («domain:40»)."""
    return 'domain:%s' % domain


def download(url):
    """Содержимое файла из сети. Запрос несёт только общее имя программы."""
    req = urllib.request.Request(url, headers={'User-Agent': 'generic-reader/1.0'})
    with urllib.request.urlopen(req, timeout=180) as r:
        return r.read()


def read_source(name, url, folder=None):
    """Текст исходного файла: из папки, если он там есть, иначе из сети (в память)."""
    if folder:
        path = Path(folder) / name
        if path.is_file():
            return path.read_text(encoding='utf-8')
    return download(url).decode('utf-8')


def source_files(langs):
    """Все исходные файлы: имя в папке источников -> адрес."""
    files = dict(SOURCES)
    for lang in langs:
        for name in LANG_FILES:
            files['%s-%s' % (lang, name)] = EE2 + lang + '/' + name
    for lang, folder in UNIQUE_LANGS.items():
        files.setdefault('%s-items.ndjson' % lang, EE2 + folder + '/items.ndjson')
    return files


def current(root):
    """Папка текущей версии внутри общей папки (её имя записано в current.txt); если такой записи нет —
    сама папка: значит, файлы лежат прямо в ней."""
    root = Path(root)
    try:
        name = (root / 'current.txt').read_text(encoding='utf-8').strip()
    except OSError:
        return root
    return root / name if name and (root / name).is_dir() else root


def fetch(root, langs):
    """Скачивает исходные файлы в root/<версия данных игры>/ и записывает рядом, что откуда взято."""
    files = source_files(langs)
    version = download(files['version.txt']).decode('utf-8').strip()
    if not re.fullmatch(r'[0-9A-Za-z._-]{1,40}', version):
        raise ValueError('странная версия данных: %r' % version[:60])
    dest = Path(root) / version
    dest.mkdir(parents=True, exist_ok=True)
    rows = ['Исходные данные игры для каталога (catalog/build.py). Версия %s, скачано %s.' % (
        version, time.strftime('%Y-%m-%d %H:%M')), '']
    for name, url in files.items():
        data = download(url)
        (dest / name).write_bytes(data)
        rows.append('%s\n    %s\n    %d байт, SHA-256 %s' % (name, url, len(data), hashlib.sha256(data).hexdigest()))
        print('скачано: %-26s %9d байт' % (name, len(data)), flush=True)
    (dest / 'SOURCE.txt').write_text('\n'.join(rows) + '\n', encoding='utf-8')
    (Path(root) / 'current.txt').write_text(version + '\n', encoding='utf-8')
    return dest


def fetch_missing(root, langs):
    """Докачивает в папку текущей версии исходные файлы, которых в ней ещё нет: так добавляют новый
    источник, не скачивая заново остальные. Версия данных в сети должна совпадать с версией папки —
    иначе новый файл оказался бы от другого патча; тогда нужна полная загрузка (--fetch)."""
    folder = current(root)
    files = source_files(langs)
    have = (folder / 'version.txt').read_text(encoding='utf-8').strip()
    remote = download(files['version.txt']).decode('utf-8').strip()
    if remote != have:
        raise ValueError('в сети данные версии %s, в папке — %s: докачивать по одному файлу нельзя' % (remote[:40], have))
    rows = []
    for name, url in files.items():
        if (folder / name).is_file():
            continue
        data = download(url)
        (folder / name).write_bytes(data)
        rows.append('%s\n    %s\n    %d байт, SHA-256 %s' % (name, url, len(data), hashlib.sha256(data).hexdigest()))
        print('скачано: %-26s %9d байт' % (name, len(data)), flush=True)
    if rows:
        with open(folder / 'SOURCE.txt', 'a', encoding='utf-8') as f:
            f.write('\nДокачано %s (та же версия %s):\n\n%s\n' % (time.strftime('%Y-%m-%d %H:%M'), have, '\n'.join(rows)))
    else:
        print('докачивать нечего: все исходные файлы на месте', flush=True)
    return folder


def build_areas(world, flags=None):
    """Зоны по коду — тому же, что в логе игры («Generating level 4 area "G1_4"»). flags — уровни зон по прохождению
    (area_flags): у зоны с флагами — raise и enter, в конце записи."""
    out = {}
    for code, a in world.items():
        if not a.get('name') or a.get('name') == 'NULL':
            continue
        out[code] = {
            'name': a['name'], 'act': a.get('act'), 'level': a.get('area_level'),
            'town': bool(a.get('is_town')), 'waypoint': bool(a.get('has_waypoint')),
            'parent': a.get('parent_town'),
            'links': [c for c in a.get('connections') or [] if c in world],
            # босс — последним словом пути его описания в данных игры
            'bosses': [b.rsplit('/', 1)[-1] for b in a.get('bosses') or []],
        }
        for key in ('raise', 'enter'):
            if ((flags or {}).get(code) or {}).get(key):
                out[code][key] = flags[code][key]
    return out


ZONE_FLAG_COLUMNS = ('FlagOnEntered', 'QuestFlags')


def area_flags(folder, spec=None):
    """Уровни зон по прохождению — правило игры из её таблицы зон (dat/WorldAreas, мягкие столбцы catalog/extra/dat-export.json):
    у зоны список флагов (QuestFlags), каждый поставленный — +1 к младшему уровню (AreaLevel); флаг ставит вход в зону
    (её FlagOnEntered) или смерть босса. Флаг — номер строки таблицы флагов игры, как его выгружает pathofexile-dat.

    -> ({код: {'raise': [флаги], 'enter': [флаги]}}, состояние). raise — у зон с непустым списком; enter — только флаги,
    что стоят в чьём-то списке. Состояние: 'ok'; 'off' — в dat-export.json у WorldAreas нет ключа soft с этими столбцами
    (выключено); 'none' — в таблице их нет; 'one' — есть один из двух; 'bad' — значения не списки номеров. Не 'ok' —
    флагов нет, и программа считает уровень зоны впереди по младшему (planner/gamedata.zone_rule). spec — описание
    выгрузки (по умолчанию catalog/extra/dat-export.json)."""
    if spec is None:
        spec = json.loads((Path(__file__).resolve().parent / 'extra' / 'dat-export.json').read_text(encoding='utf-8'))
    soft = {c for t in spec['tables'] if t['name'] == 'WorldAreas' for c in t.get('soft') or ()}
    if not set(ZONE_FLAG_COLUMNS) <= soft:
        return {}, 'off'
    tab = read_dat(folder, 'WorldAreas')
    have = [c for c in ZONE_FLAG_COLUMNS if c in ((tab or {}).get('columns') or {})]
    if len(have) < len(ZONE_FLAG_COLUMNS):
        return {}, 'one' if have else 'none'
    ids, enter, lists = (dat_column(tab, c, 'en') for c in ('Id',) + ZONE_FLAG_COLUMNS)
    if not all(isinstance(v, list) and len(v) == len(ids) for v in (ids, enter, lists)):
        return {}, 'bad'

    def numbers(v):
        if v is None:
            return []
        if not isinstance(v, list) or not all(x is None or (isinstance(x, int) and not isinstance(x, bool) and x >= 0)
                                              for x in v):
            raise ValueError
        return list(dict.fromkeys(x for x in v if x is not None))
    try:
        rows = [(code, numbers(e), numbers(r)) for code, e, r in zip(ids, enter, lists)]
    except ValueError:
        return {}, 'bad'
    used = {f for _, _, r in rows for f in r}
    out = {}
    for code, e, r in rows:
        f = {'raise': r, 'enter': [x for x in e if x in used]}
        f = {k: v for k, v in f.items() if v}
        if f:
            out[code] = f
    return out, 'ok'



# свойства базы, которые печатаются на вещи числом: имя в данных игры -> имя в каталоге
BASE_PROPS = (('armour', 'armour'), ('evasion', 'evasion'), ('energy_shield', 'energy_shield'), ('ward', 'ward'), ('block', 'block'))


def gear_base(b):
    """База снаряжения, которая идёт в каталог (из раздела item, выпущена, не служебная заготовка; самоцвет — из
    раздела misc; флакон и оберег — из раздела flask; монета Просперо — из своего раздела, COIN_CLASSES)."""
    return ((b.get('domain') == 'item' or (b.get('domain') == 'misc' and b.get('item_class') in JEWEL_CLASSES)
             or (b.get('domain') == FLASK_DOMAIN and b.get('item_class') in FLASK_CLASSES)
             or b.get('item_class') in COIN_CLASSES)
            and b.get('release_state') != 'unreleased' and b.get('item_class') not in SKIP_CLASSES)


RE_SLUG = re.compile(r'[^a-z0-9]+')


def art_names(items):
    """Рисунок базы (путь в данных игры без расширения) -> имя файла её картинки: «art-» и последнее
    слово пути строчными (Art/2DItems/Armours/Helmets/Basetypes/HelmetInt08 -> art-helmetint08).
    Одинаковое последнее слово у разных рисунков — тогда вместе с папкой."""
    slug = lambda s: RE_SLUG.sub('-', s.lower()).strip('-')
    stems = sorted({((b.get('visual_identity') or {}).get('dds_file') or '').rsplit('.', 1)[0]
                    for b in items.values() if gear_base(b)} - {''})
    short = {}
    for stem in stems:
        short.setdefault(slug(stem.rsplit('/', 1)[-1]), []).append(stem)
    out = {}
    for name, same in short.items():
        for stem in same:
            out[stem] = 'art-' + (name if len(same) == 1 else slug('-'.join(stem.split('/')[-2:])))
    return out


RE_HIDDEN_PART = re.compile(r'local_weapon_implicit_hidden_%_base_damage_is_(fire|cold|lightning|chaos)')
RE_HIDDEN_ADD = re.compile(r'local_weapon_implicit_hidden_added_(minimum|maximum)_(fire|cold|lightning|chaos)_damage')


def weapon_base(b, mods=None):
    """Свои числа базы оружия из записи base_items.json (properties, catalog/dat_items.py): {dmg — урон белой базы по видам
    {phys | fire | cold | lightning | chaos: [от, до]}, aps — ударов в секунду, crit — шанс критического удара в процентах,
    reload — перезарядка самострела в секундах}. Не оружие или чисел нет (выгрузка без них) — None.

    mods — свойства источника (mods.json): скрытые свойства базы меняют её урон до всех прибавок. «N% урона базы — холодом»
    делит его (каждая часть — вниз до целого: Нож карги 6–13 и 25% — в копии предмета 4–9 физического и 1–3 холодом),
    «скрытая прибавка» добавляет свой вид. Вид с нулём в запись не идёт."""
    p = b.get('properties') or {}
    lo, hi, time = p.get('physical_damage_min'), p.get('physical_damage_max'), p.get('attack_time')
    if not time or lo is None or hi is None:
        return None
    dmg, moved = {}, 0
    for mid in b.get('implicits') or ():
        for s in ((mods or {}).get(mid) or {}).get('stats') or ():
            part, add = RE_HIDDEN_PART.fullmatch(s['id']), RE_HIDDEN_ADD.fullmatch(s['id'])
            if part:
                pct = int(s['min'])
                moved += pct
                have = dmg.setdefault(part.group(1), [0, 0])
                have[0] += lo * pct // 100
                have[1] += hi * pct // 100
            elif add:
                dmg.setdefault(add.group(2), [0, 0])[add.group(1) == 'maximum'] += int(s['min'])
    left = max(0, 100 - moved)
    dmg['phys'] = [lo * left // 100, hi * left // 100]
    out = {'dmg': {t: dmg[t] for t in ('phys', 'fire', 'cold', 'lightning', 'chaos') if dmg.get(t) and dmg[t][1] > 0},
           'aps': round(1000.0 / time, 4)}
    if p.get('critical_strike_chance'):
        out['crit'] = p['critical_strike_chance'] / 100
    if p.get('reload_time'):
        out['reload'] = p['reload_time'] / 1000
    return out


def build_bases(items, drops=None, mods=None):
    """Базы снаряжения. id — путь базы в данных игры без общего начала.

    Кроме названия, класса, меток и требований: props — свойства базы числом (броня, уклонение,
    энергощит, блок; у базы с разбросом берётся нижнее значение), speed — штраф скорости передвижения
    в процентах (тяжёлый доспех), implicits — id собственных свойств (сами свойства — часть implicits),
    art — рисунок базы (путь в данных игры) и icon — имя файла её картинки (см. catalog/fetch_icons.py),
    grants — ключи камней умений, которые база даёт сама; flask — свои числа флакона или оберега (flask_base); weapon —
    урон и скорость атаки базы оружия (weapon_base; mods — свойства источника, ради скрытых свойств баз).
    Этих полей нет у базы, у которой нет самих свойств.
    drops — правило «падает ли база обычным предметом» (catalog/extra/drops.json: flags по пути базы, src, date): есть —
    у каждой базы поле drop: n — падает, r — только особым путём, d — не падает, «-» — источники базы не знают. Чего не
    получить самого по себе, говорит и сама игра (lone_marks). Помощник ищет только базы с n (planner/craftdesk.py,
    Desk.searchable), а базы с d программа не предлагает (planner/basepick.py, real).
    """
    out = {}
    icons = art_names(items)
    flags = dict((drops or {}).get('flags') or {})
    for block in (drops or {}).get('more') or ():
        # признаки баз, которых в таблице вики нет, — из другого источника (свой src): признак вики не перекрывают
        for key, flag in ((block or {}).get('flags') or {}).items():
            flags.setdefault(key, flag)
    for path, b in items.items():
        tags = b.get('tags') or []
        if not gear_base(b):
            continue
        if b.get('item_class') in COIN_CLASSES:
            tags = list(tags) + [coin_tag(b.get('domain'))]     # раздел игры монеты — меткой (coin_tag)
        req = b.get('requirements') or {}
        base = {
            'name': b.get('name'), 'class': b.get('item_class'), 'tags': tags, 'level': b.get('drop_level'),
            'req': {k: v for k, v in (('level', req.get('level')), ('str', req.get('strength')),
                                      ('dex', req.get('dexterity')), ('int', req.get('intelligence'))) if v},
        }
        raw = b.get('properties') or {}
        # у свойства с разбросом в источнике два числа, у шанса блока — одно
        least = {name: v.get('min') if isinstance(v, dict) else v for key, name in BASE_PROPS for v in [raw.get(key)]}
        props = {name: v for name, v in least.items() if v}
        if props:
            base['props'] = props
        if raw.get('movement_speed'):
            # Штраф скорости базы, в процентах базовой скорости героя: в данных −500 = −5% (poe2db пишет
            # то же числом «Base Movement Speed: -0.05»). Есть у нательных доспехов (сила −5, гибрид
            # с силой −4, прочие −3) и щитов (сила −3, гибрид −1,5; у баклеров и фокусов нет). На самой
            # вещи не написан. Умножается на прибавки скорости, а не складывается с ними.
            base['speed'] = raw['movement_speed'] / 100
        if b.get('implicits'):
            base['implicits'] = list(b['implicits'])
        if b.get('skills_granted'):
            # умения, которые база даёт сама (скипетр — приспешника, щит — «Поднять щит»): ключи камней —
            # последнее слово пути, как камень назван в gems
            base['grants'] = [str(s).rsplit('/', 1)[-1] for s in b['skills_granted']]
        flask = flask_base(b)
        if flask:
            base['flask'] = flask
        weapon = weapon_base(b, mods)
        if weapon:
            base['weapon'] = weapon
        art = ((b.get('visual_identity') or {}).get('dds_file') or '').rsplit('.', 1)[0]
        if art:
            base['art'], base['icon'] = art, icons[art]
        key = path.replace('Metadata/Items/', '', 1)
        if drops:
            base['drop'] = flags.get(key) or '-'
        out[key] = base
    if drops:
        lone_marks(out)
    return out


RE_FOR_UNIQUE = re.compile(r'Unique\d*$')          # путь базы, заведённой для уникального предмета
RE_PRIZE = re.compile(r'Demigods?\d*$')            # путь базы-награды; у прежних есть и метка demigods


def lone_marks(bases):
    """Признаки, которые говорит сама игра, что бы ни говорил источник.

    d — базу не получить саму по себе: заготовка (название «[DNT] …», «не переводить»); награда гонки (метка demigods, путь
    «…Demigod»); база, заведённая для уникального предмета (путь «…Unique<N>»: пост GGG называет и такие — фильтр пишут и для
    уникальных).
    Сделанная рунами (basepick.made) сама не падает: её куют на веризиевой наковальне из базы, которую нашли. Из неуникальных куют
    только доспехи, щиты и фокусы (метка armour) — r, пока ту базу можно получить, иначе d. Оружие, пояс и амулет на такой базе
    бывают только уникальными — d. Так говорит окно наковальни (ClientStrings: VerisiumSmithingWindowInfo — «Reforges any
    non-Unique Armour…», VerisiumSmithingWindowInfoAct3 — «Upgrades Unique Armour and Weapon Base Types»), так же — рецепты
    poe2db.tw/us/Runeforging (прочитаны 2026-12-24). База, из которой куют, — по пути (basepick.RE_FORGED), нет такой — по названию."""
    lone, marks = set(), collections.defaultdict(set)
    for key, b in bases.items():
        if str(b['name']).startswith('[DNT') or 'demigods' in b['tags'] or RE_PRIZE.search(key) or RE_FOR_UNIQUE.search(key):
            b['drop'] = 'd'
            lone.add(key)
        marks[b['name']].add(b['drop'])
    for key, b in bases.items():
        if key in lone or not basepick.made(b):
            continue
        own = bases.get(basepick.RE_FORGED.sub('', key), b)
        name = next((b['name'][len(word):] for word in basepick.MADE if b['name'].startswith(word)), None)
        have = {own['drop']} if own is not b else marks.get(name) or {'d'}
        b['drop'] = 'r' if 'armour' in b['tags'] and have != {'d'} else 'd'


RE_ICON_ART = re.compile(r'/gen/image/([A-Za-z0-9_=-]+)/')


def ee2_art(icon):
    """Рисунок предмета из адреса картинки Exiled Exchange 2: в адресе — base64 с путём рисунка
    («2DItems/Belts/Uniques/MeginordsGirdle») -> путь, как в данных игры («Art/2DItems/…»). Нет — None."""
    m = RE_ICON_ART.search(icon or '')
    if not m:
        return None
    raw = m.group(1) + '=' * (-len(m.group(1)) % 4)
    try:
        import base64
        spec = json.loads(base64.urlsafe_b64decode(raw).decode('utf-8'))
        f = spec[2]['f'] if isinstance(spec, list) and len(spec) > 2 and isinstance(spec[2], dict) else None
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        return None
    return ('Art/' + f) if isinstance(f, str) and f else None


def add_unique_name(names, local, en):
    """Имя уникального на языке клиента -> его английское имя. Одно имя у двух уникальных на этом языке (по-немецки
    «Atziris Verachtung» — и Atziri's Disdain, и Atziri's Contempt) — список: различает их база из копии."""
    have = names.get(local)
    if have is None:
        names[local] = en
    elif en not in ([have] if isinstance(have, str) else have):
        names[local] = ([have] if isinstance(have, str) else have) + [en]


def add_card_uniques(uniques, langs, digest, bases, words):
    """Уникальное снаряжение, которого игра не внесла в свой список (UniqueStashLayout — вкладка уникальных тайника), а
    карточка poe2db и название у игры есть: «The Master's Reach» (1.0) и «Goldshaper» — по заметкам GGG к 1.0.1 он начал
    падать, а строки списка у него нет. Без этого его не назвать в плане и не узнать по копии.

    Берётся карточка, которой в uniques нет ни по имени, ни по рисунку, если её база — база каталога (bases) класса, у
    которого в списке игры уникальные уже есть (плитки и реликвии игра держит на своих вкладках — сюда они не идут), а
    название есть в таблице названий игры (words — Words: Text2). class — как у других уникальных на базах этого класса;
    названия на языках клиента — той же строки Words (langs — ответ build_uniques, меняется на месте, как и uniques).
    Ответ — добавленные названия."""
    cards = (digest or {}).get('cards') or {}
    cols = (words or {}).get('columns') or {}
    shown = cols.get('Text2') if isinstance(cols.get('Text2'), dict) else {}
    class_of = {b['name']: b['class'] for b in bases.values() if b.get('name') and b.get('class')}
    kinds = {}
    for u in uniques.values():
        for base in u.get('bases') or ():
            if base in class_of:
                kinds.setdefault(class_of[base], []).append(u.get('class'))
    arts = {(u.get('art') or '').lower() for u in uniques.values()}
    icons = {u.get('icon') for u in uniques.values()}
    slug = lambda s: RE_SLUG.sub('-', s.lower()).strip('-')             # noqa: E731
    added = []
    for name, card in sorted(cards.items()):
        art, base = (card or {}).get('art') or '', (card or {}).get('base')
        kind = kinds.get(class_of.get(base))
        row = next((i for i, w in enumerate(shown.get('en') or ()) if plain_name(w or '') == name), None)
        if name in uniques or not art or art.lower() in arts or not kind or row is None:
            continue
        icon = 'uniq-' + slug(art.rsplit('/', 1)[-1])
        uniques[name] = {'class': max(sorted(set(kind)), key=kind.count), 'art': art, 'bases': [base],
                         'icon': icon if icon not in icons else 'uniq-' + slug('-'.join(art.split('/')[2:]))}
        for lang in sorted(shown):
            local = plain_name(shown[lang][row] or '') if lang != 'en' and row < len(shown[lang] or ()) else ''
            if local and local != name:
                add_unique_name(langs.setdefault(lang, {}), local, name)
        added.append(name)
    return added


def unique_finder(uniques, digest):
    """Каким уникальным каталога (uniques) будет карточка poe2db: функция от её имени — имя в каталоге; poe2db зовёт предмет иначе, чем
    игра, — по рисунку; не нашёлся — None."""
    cards = (digest or {}).get('cards') or {}
    by_art = {(u.get('art') or '').lower(): name for name, u in uniques.items() if u.get('art')}

    def find(name):
        if name in uniques:
            return name
        art = ((cards.get(name) or {}).get('art') or '').lower()
        return by_art.get(art) if art else None
    return find


def pair_skills(gems, bases):
    """Умения, которых один предмет в руке не даёт, хотя карточка их называет: {класс предмета: {английское имя умения}} (gems — skill_gems.json:
    weapon_pairs, таблица игры CharacterMeleeSkills). Умение есть у пары («Any» — любая вещь во второй руке): баклер даёт «Parry» с чем
    угодно, а меч — только вместе с другим мечом. Умения, о котором таблица молчит или класса у него не называет, здесь нет: его даёт
    сам предмет."""
    pairs, out = {}, {}
    for g in (gems or {}).values():
        pairs.setdefault((g.get('base_item') or {}).get('display_name'), []).extend(g.get('weapon_pairs') or ())
    for cls in {b.get('class') for b in (bases or {}).values()}:
        out[cls] = {name for name, two in pairs.items() if any(cls in x for x in two) and not any({cls, 'Any'} == set(x) for x in two)}
    return out


def add_unique_grants(uniques, digest, bases=None, gems=None):
    """Умения, которые даёт уникальный предмет (выжимка карточек poe2db — catalog/unique_grants.py): uniques[имя].grants =
    [{skill — английское имя умения, level — уровень, если его пишет карточка, иначе None}]. Карточка находит уникальный
    по имени, а poe2db зовёт его иначе, чем игра, — по рисунку (unique_finder). Базы уникального, которой не знает таблица Exiled
    Exchange 2 (bases пусто: новые в версии игры), — из карточки. Умение без уровня — умение самой базы, и у оружия карточка называет и
    то, что герою даёт только пара таких вещей («Parry» у меча): его здесь нет (pair_skills — по базам bases и камням gems).
    Ответ — карточки с умениями, чей уникальный не нашёлся. Таблица меняется на месте."""
    cards, find = (digest or {}).get('cards') or {}, unique_finder(uniques, digest)
    for name, card in sorted(cards.items()):
        own = find(name)
        if own and not uniques[own].get('bases') and isinstance(card, dict) and isinstance(card.get('base'), str):
            uniques[own]['bases'] = [card['base']]
    lost, pairs, class_of = [], pair_skills(gems, bases), {b.get('name'): b.get('class') for b in (bases or {}).values()}
    for name, rows in sorted(((digest or {}).get('grants') or {}).items()):
        own = find(name)
        if own is None:
            lost.append(name)
            continue
        never = set().union(*(pairs.get(class_of.get(base), ()) for base in uniques[own].get('bases') or ()))
        rows = [{'skill': r['skill'], 'level': r.get('level')} for r in rows if isinstance(r, dict) and isinstance(r.get('skill'), str)
                and (r.get('level') is not None or r['skill'] not in never)]
        if rows:
            uniques[own]['grants'] = rows
    return lost


def add_unique_needs(uniques, digest):
    """Требования к характеристикам, которые уникальный меняет своими строками (выжимка карточек poe2db — catalog/unique_grants.py, needs):
    uniques[имя].needs = {add: {str, dex, int: [от, до]}, inc: проценты так же, none: true} — «+200 Intelligence Requirement» у
    «Мьёльнира (Mjölner)». Ответ — карточки, чей уникальный не нашёлся. Таблица меняется на месте."""
    lost, find = [], unique_finder(uniques, digest)
    for name, needs in sorted(((digest or {}).get('needs') or {}).items()):
        own = find(name)
        if own is None:
            lost.append(name)
        else:
            uniques[own]['needs'] = {k: needs[k] for k in ('add', 'inc', 'none') if needs.get(k)}
    return lost


def add_unique_boosts(uniques, digest, rules, folder):
    """Чьи бонусы усиливает уникальный (выжимка карточек poe2db — catalog/unique_grants.py, boosts): uniques[имя].boosts = [[свойство игры,
    от, до]] — «(150—250)% increased bonuses gained from Equipped Quiver». Свойства — из раздела bonuses таблицы статов (rules:
    planner/hands.py, bonus_rules), узнаются по своему описанию в игре (hand_lines). Ответ — строки, которых так не узнать, и карточки, чей уникальный
    не нашёлся. Таблица меняется на месте."""
    lost, find = [], unique_finder(uniques, digest)
    said = {line: sid for sid, line in sorted(hand_lines(folder, set(rules or ())).items())}
    for name, rows in sorted(((digest or {}).get('boosts') or {}).items()):
        own = find(name)
        lost += [name] if own is None else ['%s («%s»)' % (name, line) for line, _lo, _hi in rows if line not in said]
        got = [[said[line], lo, hi] for line, lo, hi in rows if line in said]
        if own is not None and got:
            uniques[own]['boosts'] = got
    return lost


def add_game_bases(uniques, bases):
    """База, которую у уникального называет сама игра (base — путь записи: catalog/dat_items.py, unique_bases), — главная: её название
    первое в bases, а base — запись каталога (bases): название бывает у двух баз. Остальные базы источника стоят после
    неё: на прежней базе или на перекованной вещь тоже бывает. Таблица меняется на месте. Ответ — замечания: где игра называет не ту базу, что
    источник поставил первой, и базы, которых в каталоге нет."""
    key_of, notes = {base_key(k): k for k in bases}, []
    for name, unique in sorted(uniques.items()):
        path = unique.pop('base', None)
        if not path:
            continue
        key = key_of.get(base_key(path))
        if key is None:
            notes.append('«%s»: игра называет базу %s — в каталоге её нет' % (name, path))
            continue
        own, was = bases[key]['name'], list(unique.get('bases') or ())
        if was and was[0] != own:
            notes.append('«%s»: по таблице игры база — «%s», источник первой ставил «%s»' % (name, own, was[0]))
        unique['base'], unique['bases'] = key, [own] + [x for x in was if x != own]
    return notes


def add_known_bases(uniques, hand, bases):
    """Базы уникальных, которых не назвал ни один источник сборки (bases пусто), — из ручной таблицы (hand —
    catalog/extra/uniques.json: bases — {уникальный: {base, src}}, none — {уникальный: почему базы нет}; bases — базы каталога).
    Источник сборки главнее: назвал базу он — запись не берётся. Таблица уникальных меняется на месте. Ответ — (кому база
    дана, замечания: запись, которая не взята, и уникальный без базы, о котором таблица молчит)."""
    hand = hand if isinstance(hand, dict) else {}
    known = {b.get('name') for b in bases.values()}
    given, notes = [], []
    for name, row in sorted((hand.get('bases') or {}).items()):
        unique, base = uniques.get(name), row.get('base')
        if unique is None:
            notes.append('«%s»: такого уникального в каталоге нет — запись не нужна' % name)
        elif unique.get('bases'):
            notes.append('«%s»: базу уже называет источник (%s), в таблице — %s: запись пора убрать' % (
                name, ', '.join(unique['bases']), base))
        elif not row.get('src') or base not in known:
            why = 'такой базы в каталоге нет' if row.get('src') else 'нет источника (src)'
            notes.append('«%s»: база «%s» не взята — %s' % (name, base, why))
        else:
            unique['bases'] = [base]
            given.append(name)
    for name, unique in sorted(uniques.items()):
        silent = name in (hand.get('none') or {})
        if silent and unique.get('bases'):
            notes.append('«%s»: база нашлась (%s) — из none его пора убрать' % (name, ', '.join(unique['bases'])))
        elif not silent and not unique.get('bases'):
            notes.append('«%s»: базу не называет ни один источник — найти её или записать в none' % name)
    return given, notes


def add_unique_cells(uniques, digest):
    """Ячейки оберегов уникального предмета (выжимка карточек poe2db — catalog/unique_grants.py, cells): uniques[имя].charmSlots
    = {implicit, local, global — [от, до], top — верх} — только числа. Уникальный — тем же правилом, что умения
    (add_unique_grants: по имени, иначе по рисунку). Ответ — карточки с ячейками, чей уникальный не нашёлся. Таблица
    меняется на месте."""
    cards = (digest or {}).get('cards') or {}
    by_art = {(u.get('art') or '').lower(): name for name, u in uniques.items() if u.get('art')}
    lost = []
    for name, cells in sorted(((digest or {}).get('cells') or {}).items()):
        own = name if name in uniques else by_art.get(((cards.get(name) or {}).get('art') or '').lower())
        if own is None or not isinstance(cells, dict):
            lost.append(name)
            continue
        uniques[own]['charmSlots'] = {k: (list(v) if isinstance(v, list) else v) for k, v in cells.items()
                                      if k in ('implicit', 'local', 'global', 'top')}
    return lost


def build_uniques(table, items_by_lang, words=None):
    """Уникальные предметы и их имена на языках клиента: (uniques, {язык: {имя на языке: английское имя или список
    английских имён, когда на этом языке их у двух уникальных одно}}).

    uniques — по английскому имени (как его пишет игра сейчас — таблица repoe-fork): class — класс предмета,
    art — рисунок (путь в данных игры), icon — имя файла картинки (uniq-… — catalog/fetch_icons.py), bases —
    английские названия баз, на которых он бывает (Exiled Exchange 2). У нескольких вариантов одного имени
    (самоцвет на трёх камнях, скипетр трёх стихий) рисунок берётся первого: какой вариант в руках, по копии не узнать.
    Имена на языках — из таблиц предметов Exiled Exchange 2; их английское имя бывает старым (уникальный переименован
    в игре) — тогда запись находится по внутреннему слову таблицы игры (ref_name), а нет его — по одному рисунку с
    таблицей игры.
    words — таблица названий самой игры (dat/Words из источников: Text — внутреннее слово, одно на всех языках;
    Text2 — название, как его показывает клиент на своём языке). Уникальных, новых в версии игры, в таблицах Exiled
    Exchange 2 нет неделями — их имя на языке клиента есть только здесь. Строка берётся по внутреннему слову и только
    та, чьё английское название — имя этого уникального (таблицы могут быть разных версий игры). Где источника два,
    они совпадают (1.0.0.2: 435 из 435 на каждом языке). Название, равное английскому (тайский клиент), слоя не даёт.
    Источники разошлись — клиент новее: 1.0.1 перевела «Pale Sovereign's Demand», а в Exiled Exchange 2 он ещё по-английски.
    Программа называет уникальный первым из его имён, поэтому прежнее имя уходит в конец: по нему узнаётся старая копия.
    Прежнее английское имя в слой не идёт: копию с ним узнают и так (gamedata.find_unique), а рядом с местным оно
    значило бы, что клиент сам пишет эту вещь по-английски, — и проверка языка страниц (lang_pages) его бы пропускала."""
    slug = lambda s: RE_SLUG.sub('-', s.lower()).strip('-')
    out, by_art, by_word, word_of = {}, {}, {}, {}
    for key in sorted(table, key=lambda k: int(k) if str(k).isdigit() else 0):
        u = table[key]
        name = u.get('name')
        art = ((u.get('visual_identity') or {}).get('dds_file') or '').rsplit('.', 1)[0]
        if not name or not art or name in out or u.get('is_alternate_art'):
            continue
        out[name] = {'class': u.get('item_class'), 'art': art, 'bases': []}
        if u.get('base'):
            out[name]['base'] = u['base']       # путь базы в игре; запись каталога из него делает add_game_bases
        word_of[name] = u.get('ref_name') or name
        by_art.setdefault(art.lower(), name)
        # внутреннее слово таблицы игры (ref_name — catalog/dat_items.py): так уникальный назван в Exiled Exchange 2,
        # когда игра показывает другое название («Splinter of Loratta» — в игре «Splinter of Lorrata»)
        if u.get('ref_name'):
            by_word.setdefault(u['ref_name'], name)
    # имя файла картинки: «uniq-» и последнее слово пути рисунка; одинаковое слово у разных рисунков — весь путь после
    # Art/2DItems (папка рисунка уникального всегда «Uniques» — по ней не различить); один и тот же рисунок у двух имён —
    # одна картинка
    short = {}
    for name, u in out.items():
        short.setdefault(slug(u['art'].rsplit('/', 1)[-1]), set()).add(u['art'])
    for name, u in out.items():
        word = slug(u['art'].rsplit('/', 1)[-1])
        u['icon'] = 'uniq-' + (word if len(short[word]) == 1 else slug('-'.join(u['art'].split('/')[2:])))
    langs = {}
    for lang, text in items_by_lang.items():
        names = {}
        for line in (text or '').split('\n'):
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get('namespace') != 'UNIQUE' or not row.get('refName') or not row.get('name'):
                continue
            en = (row['refName'] if row['refName'] in out else
                  by_word.get(row['refName']) or by_art.get((ee2_art(row.get('icon')) or '').lower()))
            if not en:
                continue                     # предмета нет в данных игры этой версии (убран или не выпущен)
            base = (row.get('unique') or {}).get('base')
            if lang == 'en' and base and base not in out[en]['bases']:
                out[en]['bases'].append(base)
            add_unique_name(names, plain_name(row['name']), en)
        if lang != 'en':
            langs[lang] = names
    cols = (words or {}).get('columns') or {}
    text, shown = cols.get('Text'), cols.get('Text2')
    if isinstance(text, list) and isinstance(shown, dict) and shown.get('en'):
        rows_of = {}
        for i, word in enumerate(text):
            if isinstance(word, str):
                rows_of.setdefault(word, []).append(i)
        for lang in sorted(shown):
            if lang == 'en' or not shown[lang]:
                continue
            names, now = langs.get(lang) or {}, {}
            for en, word in word_of.items():
                i = next((r for r in rows_of.get(word) or () if plain_name(shown['en'][r] or '') == en), None)
                local = plain_name(shown[lang][i] or '') if i is not None else ''
                if local and local != en:
                    add_unique_name(names, local, en)
                    now[en] = local
            for old in [x for x, ens in names.items() if any(now.get(en, x) != x for en in ([ens] if isinstance(ens, str) else ens))]:
                ens = names.pop(old)
                if ens != old:
                    names[old] = ens
            if names:
                langs[lang] = names
    return out, langs


def stat_index(texts):
    """Свойство игры -> ключи строк текста, в которые оно входит."""
    by_stat = {}
    for key in texts:
        for s in key.split():
            by_stat.setdefault(s, []).append(key)
    return by_stat


def build_implicits(items, mods, texts):
    """Собственные свойства баз снаряжения: id свойства -> stats, vals (по паре «от — до» на свойство)
    и lines — ключи строк слоя языка (None — у свойства нет текста). Скрытый стат строк остальных не прячет (shown_lines):
    у оружия со стихийным уроном скрыта его доля, а строка есть («Накладываемые вами поджоги наносят урон на #% быстрее»), у
    обмоток для рук скрыты уровень героя и требование уровня."""
    by_stat = stat_index(texts)
    out = {}
    for b in items.values():
        if not gear_base(b):
            continue
        for mid in b.get('implicits') or []:
            m = mods.get(mid)
            if m and mid not in out:
                ids = [s['id'] for s in m.get('stats') or []]
                out[mid] = {'stats': ids, 'vals': [said_span(s) for s in m.get('stats') or []],
                            'lines': shown_lines(ids, texts, by_stat) if ids else []}
    return out


RE_NUMBER = re.compile(r'\d+(?:\.\d+)?')


def build_augments(augments, items, texts):
    """Руны, ядра душ и прочее, что вставляют в гнёзда. id — последнее слово пути в данных игры.

    name — английское имя, type — род (Rune, SoulCore, Idol …), level — с какого уровня героя можно
    вставить, on — что вставка даёт на вещи каждой категории (категории — как в игре: Armour, Martial
    Weapon, Wand or Staff, Sceptre, Helmet …; какая вещь к какой относится — gamedata.augment_fits):
    stats — свойства, vals — их числа из текста (None, если чисел в тексте не столько же, сколько
    свойств), lines — ключи строк слоя языка. Категория, где вставка ничего не даёт, не записывается.
    Числа каждой строки (nums), вид числа (fmt) и знак чисел vals дописывает augment_numbers — после разбора описаний
    игры: здесь у «25% reduced …» известно только 25.
    """
    by_stat = stat_index(texts)
    out = {}
    for path, a in augments.items():
        on = {}
        for cat_name, body in (a.get('categories') or {}).items():
            ids = [s['id'] for s in body.get('stats') or []]
            if not ids:
                continue
            nums = [float(n) for n in RE_NUMBER.findall(unmark(' '.join(body.get('stat_text') or [])))]
            # vals у вставки со скрытым статом (shown_lines) нет: чисел в тексте меньше, чем статов
            lines = (shown_lines if body.get('stat_text') else text_lines)(ids, texts, by_stat)
            on[cat_name] = {'stats': ids, 'vals': [int(n) if n == int(n) else n for n in nums] if len(nums) == len(ids) else None,
                            'lines': lines}
        if on:
            out[path.rsplit('/', 1)[-1]] = {'name': (items.get(path) or {}).get('name'), 'type': a.get('type_id'),
                                           'level': a.get('required_level') or 0, 'on': on}
    return out


RE_CSD_NUMBER = re.compile(r'\{(\d*)(?::[^}]*)?\}|\d+(?:[.,]\d+)?')     # место числа шаблона или число в самом тексте
CSD_NEGATE = ('negate', 'negate_and_double')      # обработчики описания, с которыми игра пишет число вариантом «наоборот»


def csd_text(text):
    """Строка игры для сверки с шаблоном описания: без разметки [Ключ|слово], «\\n» шаблона — перенос, пробелы по одному."""
    return ' '.join(unmark(text).replace('\\n', '\n').split())


def csd_matcher(template):
    """Английский шаблон описания игры -> (выражение всей строки текста игры: места чисел ({0}, {1:+d}) — числа со знаком,
    остальное, и числа самого текста, — как есть; [на каждое число шаблона по порядку — номер кода описания у места числа
    или None у числа самого текста]; [числа самого текста по порядку]). Числа по порядку — те же, что «#» написания,
    которое из шаблона делает placeholders_to_shape."""
    t = csd_text(template)
    parts, order, fixed, pos, auto = [], [], [], 0, 0
    for m in RE_CSD_NUMBER.finditer(t):
        if m.group(0).startswith('{'):
            parts.append(re.escape(t[pos:m.start()]))
            parts.append(r'([+-]?\d+(?:\.\d+)?)')
            order.append(int(m.group(1)) if m.group(1) else auto)
            auto += 1
            pos = m.end()
        else:
            order.append(None)
            fixed.append(csd_number(m.group(0)))
    parts.append(re.escape(t[pos:]))
    return re.compile(''.join(parts)), order, fixed


def augment_numbers(out, augments, handlers, formats=None, facts=None):
    """Задание 7А работы «Возможные свойства», К1: числа каждой строки вставки — из текста игры (stat_text таблицы вставок),
    сверенного с вариантами английского описания игры (handlers — parse_csd): у каждой категории записи вставки (out —
    build_augments) с lines — nums: по строке lines список её чисел по порядку текста игры — число стата и число,
    вписанное в сам текст («25% chance for Spell Skills to fire 2 additional Projectiles» — [25, 2]): каждое из них «#»
    написания из описания игры (placeholders_to_shape); число — как его пишет игра (проценты, а не доли десяти тысяч; в
    секунду), со знаком: минус — игра пишет строку вариантом «наоборот» (обработчик negate; «30% reduced maximum Mana» —
    [-30]) или сам текст с минусом («-20% to all Elemental Resistances»); строка без чисел — пустой список; строка,
    которую игра для этого значения пишет словами (вариант ровно для одного значения: «Bow Attacks fire an additional
    Arrow»), — числом варианта ([1]). fmt — вид числа каждой строки, как у семейств («+#», «#%»), и «+», если его пишет сам
    текст игры (fmt_by_text). text — у КАЖДОЙ категории строки текста игры по-английски дословно (разметка [Ключ|слово]
    снята, переносы — как у игры): по строкам lines, а у категории без lines или со строкой, которую не сверить, — все
    строки текста игры по порядку таблицы; последний запасной вид строки (Дополнение 2 задания 7). vals получают знак: до
    22.12.2026 «25% reduced Effect of Non-Damaging Ailments on you» было в них двадцатью пятью — прибавкой, а не ценой.
    Прежние stats и lines не меняются. В facts (если дан список) — по каждой строке с числами {key, nums, vals — {стат:
    число игры со знаком, как его пишет английский текст}, codes — коды описания игры, en — его английский вариант (шаблон,
    условия, обработчики),
    have — статы вставки, fmt — вид числа строки, name, cat} — для augment_fill. Меняет out на месте; -> [(вставка,
    категория, текст игры, почему чисел нет)] — где их взять неоткуда (тогда у категории nums и fmt нет, text — есть)."""
    by_stat = {}
    for codes, vs in handlers or ():
        for s in codes:
            by_stat.setdefault(s, []).append((codes, vs))
    rx = {}

    def numbers(key, texts):
        """(числа строки key, строка текста игры, {стат: число}) по первой строке текста игры texts ([(как у игры, для
        сверки)]), которую целиком пишет вариант описания со всеми статами ключа; None — такой нет."""
        need = set(key.split())
        for raw, line in texts:
            for codes, vs in by_stat.get(key.split()[0], ()):
                if not need <= set(codes):
                    continue
                for t, conds, hs in vs:
                    if t not in rx:
                        rx[t] = csd_matcher(t)
                    r, order, fixed = rx[t]
                    m = r.fullmatch(line)
                    if not m or None in fixed:
                        continue            # число самого текста не прочесть однозначно (csd_number) — не сверять
                    neg = {int(hs[k + 1]) - 1 for k, w in enumerate(hs[:-1]) if w in CSD_NEGATE and hs[k + 1].isdigit()}
                    got, vals, place, lit = [], {}, 0, iter(fixed)
                    for n in order:
                        if n is None:
                            got.append(next(lit))
                            continue
                        v = float(m.group(place + 1))
                        place += 1
                        got.append(-v if n in neg else v)
                        if n < len(codes):
                            vals[codes[n]] = got[-1]
                    # стат, который вариант пишет без числа, а условие варианта — ровно одно значение: его число
                    for n, c in enumerate(conds):
                        lo, hi = csd_range(c)
                        if codes[n] not in vals and lo is not None and lo == hi:
                            vals[codes[n]] = float(lo)
                    if not got and all(s in vals for s in key.split()):
                        # строка словами для ровно одного значения статов ключа («an additional Arrow») — его числа
                        got = [vals[s] for s in key.split()]
                    return [int(v) if v == int(v) else v for v in got], raw, vals, codes, (t, conds, hs)
        return None
    lost = []
    for path, a in (augments or {}).items():
        rec = out.get(path.rsplit('/', 1)[-1])
        for cat_name, body in (a.get('categories') or {}).items():
            row = ((rec or {}).get('on') or {}).get(cat_name)
            if row is None:
                continue
            raws = [unmark(t) for t in body.get('stat_text') or []]
            texts = [(r, csd_text(r)) for r in raws]
            shown = ' / '.join(line for _r, line in texts) or '—'
            got = [numbers(key, texts) for key in row.get('lines') or ()]
            if not row.get('lines'):
                lost.append((rec['name'], cat_name, shown, 'у свойства нет строки текста (lines)'))
            elif any(g is None for g in got):
                lost.append((rec['name'], cat_name, shown, 'строку «%s» не сверить с описанием игры' %
                             ' / '.join(k for k, g in zip(row['lines'], got) if g is None)))
            else:
                row['nums'] = [g[0] for g in got]
                below = {s for g in got for s, v in g[2].items() if v < 0}
                if row['vals']:
                    row['vals'] = [-abs(v) if s in below else v for s, v in zip(row['stats'], row['vals'])]
                row['fmt'] = [fmt_by_text((formats or {}).get(k, '#'), g[1]) for k, g in zip(row['lines'], got)]
                if facts is not None:
                    facts.extend({'key': key, 'nums': g[0], 'vals': g[2], 'codes': g[3], 'en': g[4], 'have': tuple(row['stats']),
                                  'fmt': fm, 'name': rec['name'], 'cat': cat_name}
                                 for key, g, fm in zip(row['lines'], got, row['fmt']))
            row['text'] = [g[1] for g in got] if got and all(got) else raws
    return lost


RE_TEXT_SIGN = re.compile(r'([+-]?)\d')


def fmt_by_text(fmt, line):
    """Вид числа строки (fmt) со знаком «+», если его пишет сам текст игры перед первым числом строки: у «Наследия
    Мордобоев» (Legacy of Facebreaker) игра пишет «+1 to Armour per Strength» — «+» стоит в самом шаблоне, а не в виде числа
    стата (задание 7А, дополнение)."""
    m = RE_TEXT_SIGN.search(line or '')
    return '+' + fmt if m and m.group(1) == '+' and not fmt.startswith('+') else fmt


# Пересчёт числа описанием игры: обработчик -> во сколько раз значение стата больше числа строки (per_minute_to_per_second:
# стат — в минуту, строка — в секунду). Окончание точности («_2dp», «_if_required») пересчёта не меняет.
CSD_SCALE = {'divide_by_one_hundred': 100, 'divide_by_fifty': 50, 'divide_by_fifteen': 15, 'divide_by_ten': 10,
             'divide_by_five': 5, 'divide_by_four': 4, 'divide_by_three': 3, 'divide_by_two': 2,
             'per_minute_to_per_second': 60, 'milliseconds_to_seconds': 1000, 'deciseconds_to_seconds': 10,
             'double': 0.5, 'times_twenty': 0.05}
# Обработчик, что пишет на месте {n} не число, а имя по его номеру: «Legacy of {0}» — «Наследие - Рубин». Незнакомый обработчик новой
# версии игры назовёт тест каталога: число — в dat_items.HANDLERS, имя — сюда.
CSD_NAMES = ('passive_hash', 'passive_keystone_index', 'mages_legacy_index', 'lesser_affinity', 'medium_affinity', 'greater_affinity',
             'headhunter_indexable_monster_mod_name', 'soul_entrapment_soul_name', 'display_indexable_support', 'specific_skill',
             'affliction_reward_type', 'mod_value_to_item_class', 'tree_expansion_jewel_passive', 'ultimatum_wager_type_hash',
             'conquerors_reforge_currency_hash_index')
CSD_NAME = '\ue000'          # место имени во фразе, пока её собирают; в каталоге там «…»: # — только место числа
INF = float('inf')


def csd_hands(words):
    """Слова обработчиков варианта описания игры -> {номер стата описания (с нуля): [обработчики]}; negate_and_double — это
    negate и double. Обработчики без номера стата (canonical_line, reminderstring …) числа не меняют."""
    out = {}
    for k, w in enumerate(words[:-1]):
        if words[k + 1].isdigit() and not w.isdigit():
            out.setdefault(int(words[k + 1]) - 1, []).extend(('negate', 'double') if w == 'negate_and_double' else (w,))
    return out


def csd_scale(words):
    """Во сколько раз значение стата больше его числа в строке игры при обработчиках words (знак — не здесь: negate);
    None — обработчик, чей пересчёт сборщику не известен."""
    k = 1
    for w in words:
        if w in ('negate', 'canonical_stat'):
            continue
        base = re.sub(r'(_\ddp)?(_if_required)?$', '', w)
        if base not in CSD_SCALE:
            return None
        k *= CSD_SCALE[base]
    return k


# --- числа свойств: как их пишет игра -------------------------------------------------------------------------------
# Таблицы игры держат число стата в своих единицах: похищение — в десятитысячных долях (500), восстановление — в минуту
# (126), время — в миллисекундах (300); строка предмета показывает 5%, 2.1 в секунду, 0.3 секунды. Каталог хранит ЧИСЛО
# СТРОКИ: с ним сверяются копия предмета и цели плана, его пишут пороги «от N» и страницы сайта, — и второго пересчёта нет
# ни у кого из читателей. Пересчитывает только сборщик и один раз: stat_texts (этим же путём идёт раздел сайта «Свойства»)
# кладёт числа строки рядом с числами игры (said_numbers), а всякое место, что пишет число в каталог, берёт said_span.
# Числа игры (min, max) остаются сборщику: по ним игра выбирает вариант строки (shown_lines, mod_texts). Единицы статов
# каталога — часть stats, units: игра бросает целое СВОИХ единиц (500–590 — 91 бросок: 5, 5.01 … 5.9%), и шаги броска
# программа считает по ним (planner/gamedata.rolls). Вставки (augments) берут числа прямо из текста игры и сюда не идут.

def item_tools():
    """catalog/dat_items.py — обработчики чисел описаний игры (HANDLERS): сколько знаков после запятой пишет игра."""
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import dat_items
    return dat_items


def table_hands(table):
    """Английские варианты таблицы текстов источников (stat_descriptions.json) видом parse_csd(handlers=…) — у сборки без
    описаний самой игры (dat/stat_descriptions.csd.gz) обработчики чисел называет она (index_handlers)."""
    return [(tuple(e.get('ids') or ()), [
        (v.get('string') or '', [], [w for i, hs in enumerate(v.get('index_handlers') or ()) for h in hs or ()
                                     for w in (h, str(i + 1))]) for v in e.get('English') or ()]) for e in table or ()]


def stat_units(descs):
    """Единицы статов по описаниям игры (descs — parse_csd(handlers=…): коды и английские варианты с обработчиками):
    ({стат: (во сколько раз число игры больше числа строки, сколько знаков после запятой пишет игра)}, {стат: почему
    единиц не назвать}). Стат, чьё число строка не показывает («шанс критического удара чар равен 15%» — число в самом
    тексте) или пишет как есть, в таблицу не идёт. Знак (negate) — не единицы: каталог хранит число со знаком игры."""
    hands_of, seen, odd = item_tools().HANDLERS, {}, {}
    for codes, variants in descs or ():
        for template, _conds, words in variants:
            hands, auto = csd_hands(words), 0
            for m in RE_CSD_NUMBER.finditer(template):
                if not m.group(0).startswith('{'):
                    continue
                n = int(m.group(1)) if m.group(1) else auto
                auto += 1
                if n >= len(codes):
                    continue
                mine = hands.get(n, ())
                scale = csd_scale(mine)
                if scale is None:
                    odd[codes[n]] = 'пересчёт сборщику не известен: %s' % ' '.join(mine)
                    continue
                places = [hands_of[w][1] for w in mine if w in hands_of and hands_of[w][1] is not None]
                seen.setdefault(codes[n], set()).add((scale, places[-1] if places else None) if scale != 1 else (1, None))
    for sid, units in seen.items():
        if len(units) > 1:
            odd[sid] = 'игра пишет число по-разному: %s' % ', '.join('÷%g' % k for k, _p in sorted(units, key=str))
    return {sid: next(iter(units)) for sid, units in seen.items() if sid not in odd and units != {(1, None)}}, odd


def said_number(v, unit):
    """Число игры v — числом строки (unit — stat_units): 500 -> 5, 126 -> 2.1; целое — целым."""
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return v
    x = v / unit[0]
    x = round(x, unit[1]) if unit[1] is not None else x
    return int(x) if x == int(x) else x


def said_numbers(mods, units, odd=()):
    """Числа строки — рядом с числами игры: каждому стату свойства (mods — mods.json), чьё число строка пересчитывает, —
    said: [от, до]. -> {свойство: [замечание]} — где число строки не назвать (стат из odd, число не 0) или границы ступени
    по числу строки не вернуть (шаги броска по ним — приближённо); пишет их сборка у свойств, что есть в каталоге."""
    notes = {}
    for mid, m in mods.items():
        for s in m.get('stats') or ():
            sid, lo, hi = s.get('id'), s.get('min'), s.get('max')
            if sid in units:
                unit = units[sid]
                s['said'] = [said_number(lo, unit), said_number(hi, unit)]
                if lo != hi and any(round(x * unit[0]) != v for x, v in zip(s['said'], (lo, hi))):
                    notes.setdefault(mid, []).append('%s: границы %s–%s по числам строки %g–%g не вернуть' % (
                        sid, lo, hi, s['said'][0], s['said'][1]))
            elif sid in odd and (lo or hi):
                notes.setdefault(mid, []).append('%s: %s' % (sid, odd[sid]))
    return notes


def said_span(s):
    """[от, до] стата свойства (запись stats свойства mods.json) числами строки игры (said_numbers); стат, чьё число
    строка пишет как есть, — его min и max."""
    return list(s['said']) if s.get('said') else [s.get('min'), s.get('max')]


def catalogue_props(cat):
    """Свойства игры, чьи числа стоят в каталоге: ([(id свойства, его статы)] — семейства, собственные свойства баз,
    страницы весов, зачарования порчи, самоцветы, флаконы, путевые камни. Стат утерянного с обёрткой — своим ключом
    (radius_key)."""
    out = [(m['id'], fam['stats']) for fam in (cat.get('mods') or {}).values() for m in fam['mods']]
    out += [(mid, r['stats']) for mid, r in (cat.get('implicits') or {}).items()]
    rows = [r for page in ((cat.get('craft') or {}).get('pages') or {}).values() for part in page.values()
            if isinstance(part, list) for r in part]
    rows += (cat.get('craft') or {}).get('corrupted') or []
    rows += [r for part in (cat.get('jewels') or {}).values() if isinstance(part, list) for r in part]
    out += [(r['id'], [x[0] for x in r['st']]) for r in rows if isinstance(r, dict) and r.get('st')]
    for part in ('unique', 'legacy'):
        out += [(mid, r['stats']) for mid, r in ((cat.get('flasks') or {}).get(part) or {}).items()]
    out += [(None, fam['stats']) for fam in ((cat.get('waystones') or {}).get('mods') or {}).values()]
    return out


def catalogue_units(cat, units):
    """Единицы статов, что есть в каталоге (stats.units): {стат: [во сколько раз число игры больше, знаков после запятой]}."""
    used = {sid for _mid, stats in catalogue_props(cat) for sid in stats}
    return {sid: list(units[radius_inner(sid)[1]]) for sid in sorted(used) if radius_inner(sid)[1] in units}


def csd_span(cond):
    """Условие варианта описания игры на один стат -> (от, до), без границы — бесконечность; «#» и «!N» — любое; None —
    условие не понять."""
    c = (cond or '').strip()
    try:
        if c.startswith('!'):
            int(c[1:])
        if c == '#' or c.startswith('!'):
            return -INF, INF
        if '|' in c:
            lo, hi = c.split('|', 1)
            return -INF if lo == '#' else int(lo), INF if hi == '#' else int(hi)
        return int(c), int(c)
    except ValueError:
        return None


def csd_judge(cond, lo, hi):
    """Принимает ли условие варианта описания игры (cond: «#», «N», «N|M», «!N») каждое значение стата от lo до hi: True;
    ни одно — False; одни да, другие нет, или условие не понять — None."""
    c = (cond or '').strip()
    if c.startswith('!'):
        try:
            n = int(c[1:])
        except ValueError:
            return None
        return False if lo == hi == n else True if not lo <= n <= hi else None
    span = csd_span(c)
    if span is None:
        return None
    a, b = span
    return True if a <= lo and hi <= b else False if hi < a or b < lo else None


def csd_number(text):
    """Число, вписанное в сам текст шаблона игры: «0.5» и «0,5» (fr, pt) — дробь; «2.000» — две тысячи (pt пишет разряды
    точкой: «um total de 2.000 de mana»); «1.250» — не понять, дробь это или тысячи, — None."""
    m = re.fullmatch(r'(\d+)[.,](\d+)', text)
    if not m:
        return float(text)
    if len(m.group(2)) == 3:
        return float(m.group(1) + m.group(2)) if set(m.group(2)) == {'0'} else None
    return float(m.group(1) + '.' + m.group(2))


def augment_fill(layers, facts, every):
    """Задание 7А работы «Возможные свойства», Дополнение 5 и «Уточнение 2» к нему (правило К1): как записать строку вставки
    на языке каждого слоя (layers — {язык: слой}). Часть Б пишет строку так: написание — первое less[ключ], если в nums
    строки есть отрицательное число и less у ключа есть (числа из nums тогда — без знака), иначе первое stats[ключ], а где слова
    зависят от числа (when) — из того же списка написание для чисел вставки (gamedata.phrase_for); i-й «#»
    — элемент augmentFill[ключ][i]: целое — число стата nums[элемент], строка — число самого текста, как его пишет шаблон
    игры этого языка («10», «0,5», «+1»), текстом; нет ключа в augmentFill — nums[i]; «+» из fmt — у «#», что берёт
    nums[0]; написание без «#» — как есть; ключ из augmentOff на этом языке не пишется. В слой — augmentFill {ключ: элементы
    для «#» по порядку} у ключей, где хоть один «#» — число самого текста или порядок чисел стата не тот, что в nums, и
    augmentOff — отсортированные ключи, которые на этом языке верно не записать.

    Верно — то, что пишет сама игра: вариант описания игры этого языка (every — parse_csd; блока языка нет — английский, как
    у клиента), который игра берёт для значения вставки по условиям вариантов. Значения статов — из английского текста игры
    (facts — augment_numbers), пересчитанные к значению стата (CSD_SCALE: в секунду -> в минуту); стат вставки без числа в
    тексте — в пределах условия английского варианта; стат описания, которого у вставки нет, — ноль. На «#» числа стата —
    номер nums, где стоит это число стата (со знаком варианта: negate — без минуса); у варианта, который игра пишет словами
    для одного значения («an additional Arrow»), — номер этого значения; на «#» числа самого текста — оно строкой из
    шаблона, со знаком «+», если его ставит шаблон. Номер у ключа — один на все его вставки. Знак «+»: лишнего быть не
    должно — «+» из fmt у числа, у которого игра его не пишет, неверен; без «+», который игра пишет, — можно (дополнение 3:
    «1 к броне за единицу силы», у игры «+1»). Первое написание — соседний вариант игры — годится, только если это та же
    строка другой формой слова (те же места чисел, пересчёты и знак условия: «für 4 Sekunde» вместо «Sekunden»);
    написание, что числа стата не пишет, — только сам вариант игры (у «Наследия Альким Эира» (Legacy of Alkem Eira) в de
    первым идёт вариант «весь блокированный урон», а у вставки 30%). -> {язык: {ключ augmentOff: [почему]}}."""
    by_codes = {}
    for codes, by in every or ():
        by_codes.setdefault(tuple(codes), []).append(by)
    seen = {}

    def norm(text):
        return ' '.join(re.sub(r'\+(?=[\d#])', '', text.replace('\\n', '\n')).split())

    def parts(template):
        """(форма поиска написания из шаблона — все числа «#»; места чисел по порядку: ('p', номер стата, «+» у числа) или
        ('l', число, как его пишет шаблон — со знаком «+», если он есть))."""
        if template not in seen:
            t = unmark(template.replace('\\n', '\n'))
            order, auto = [], 0
            for m in RE_CSD_NUMBER.finditer(t):
                plus = m.start() > 0 and t[m.start() - 1] == '+'
                if m.group(0).startswith('{'):
                    order.append(('p', int(m.group(1)) if m.group(1) else auto, plus or ':+' in m.group(0)))
                    auto += 1
                else:
                    order.append(('l', csd_number(m.group(0)), ('+' if plus else '') + m.group(0)))
            seen[template] = (norm(placeholders_to_shape(t)), order)
        return seen[template]

    def variants(codes, lang):
        bys = by_codes.get(tuple(codes)) or [{}]
        return next((by[lang] for by in bys if by.get(lang)), None) or bys[0].get('en') or []

    def bones(var):
        """Места чисел варианта по порядку: (номер стата, его обработчики, «+») или ('l', число как в шаблоне)."""
        hands = csd_hands(var[2])
        return [(n, tuple(hands.get(n, ())), x) if kind == 'p' else ('l', x) for kind, n, x in parts(var[0])[1]]

    def alike(var, codes, span):
        """Принимает ли условие варианта var на каждый стат хоть одно значение того же знака, что у вставки."""
        for n, c in enumerate(codes):
            lo, hi = span[c]
            lo, hi = (1, INF) if lo >= 1 else (-INF, -1) if hi <= -1 else (lo, hi)
            got = csd_span(var[1][n] if n < len(var[1]) else '#')
            if got is None or got[1] < lo or hi < got[0]:
                return False
        return True

    def same_number(token, place):
        """Число самого написания token — то же, что число самого текста шаблона place ('l', число, как в шаблоне)."""
        if place[1] is None or csd_number(token) is None:
            return token == place[2].lstrip('+')
        return abs(csd_number(token) - place[1]) < 1e-9

    def place(f, lang, stats, less):
        """[{годные элементы augmentFill} на каждый «#» написания] — строку f на языке lang можно записать верно; иначе —
        почему нельзя (строка)."""
        key, nums, codes = f['key'], f['nums'], f['codes']
        t_en, c_en, h_en = f['en']
        lessp = any(n < 0 for n in nums) and bool(less.get(key))
        spells = (less.get(key) if lessp else stats.get(key)) or [None]
        said = phrase_for({'lang': layers}, lang, key, [f['vals'].get(s) for s in key.split()])
        spell = said if said in spells else spells[0]
        if not isinstance(spell, str) or not spell:
            return 'написания нет'
        hands_en, en_order = csd_hands(h_en), parts(t_en)[1]
        at = {n for kind, n, _x in en_order if kind == 'p'}
        # номера nums, где числа стата (не числа самого текста), — по местам чисел английского варианта; у варианта словами
        # для одного значения в nums — его значения, все — числа стата
        stat_at = {i for i, x in enumerate(en_order) if x[0] == 'p'} if len(en_order) == len(nums) else set(range(len(nums)))
        span, shown = {}, {}
        for n, c in enumerate(codes):
            if c not in f['have']:
                span[c] = (0, 0)
            elif c in f['vals'] and n in at:
                v, k = f['vals'][c], csd_scale(hands_en.get(n, ()))
                shown[c] = (v, [w for w in hands_en.get(n, ()) if w != 'negate'])
                span[c] = (round(v * k),) * 2 if k is not None else (1, INF) if v > 0 else (-INF, -1) if v < 0 else (0, 0)
            elif c in f['vals']:
                span[c] = (f['vals'][c],) * 2
            else:
                span[c] = csd_span(c_en[n] if n < len(c_en) else '#') or (-INF, INF)
        found = variants(codes, lang)
        chosen = None
        for var in found:
            verdict = [csd_judge(var[1][n] if n < len(var[1]) else '#', *span[c]) for n, c in enumerate(codes)]
            if all(verdict):
                chosen = var
                break
            if False not in verdict:
                return 'вариант игры для значения вставки не определить'
        if chosen is None:
            return 'ни один вариант игры не подходит значению вставки'
        t, cs, hs = chosen
        hands = csd_hands(hs)
        full, order = parts(t)
        want = []
        for kind, n, _x in order:
            if kind == 'l':
                want.append(n)
                continue
            c = codes[n] if n < len(codes) else None
            if c not in shown:
                return 'на месте числа игры — стат без числа в английском тексте'
            v, words = shown[c]
            if [w for w in hands.get(n, ()) if w != 'negate'] != words:
                return 'игра пересчитывает число на этом языке иначе'
            want.append(-v if 'negate' in hands.get(n, ()) else v)
        implied = None
        if not want:
            exact = {c: csd_span(cs[n] if n < len(cs) else '#') for n, c in enumerate(codes)}
            one = [float(exact[s][0]) for s in key.split() if exact.get(s) and exact[s][0] == exact[s][1]]
            implied = one if len(one) == len(key.split()) else None
        # фраза каталога держит числа текста текстом (settle_phrases): с вариантом игры её сверяет форма, где всякое число — «#»
        said, raw = norm(RE_TEXT_NUMBER.sub('#', spell)), spell.replace('\\n', '\n')
        slots = [(m.group(0), m.start() > 0 and raw[m.start() - 1] == '+') for m in re.finditer(r'#|\d+(?:[.,]\d+)?', raw)]
        holes = any(s == '#' for s, _p in slots)
        if holes and not want and implied is None:
            return 'у «#» нет числа в строке игры'
        if said != full:
            # написание — другой вариант игры: годится только та же строка другой формой слова («for 4 second» вместо
            # «seconds»): те же места чисел по порядку с теми же обработчиками и «+» и условие того же знака значения; у
            # варианта словами для одного значения («an additional Arrow») — вариант с местом числа каждого стата ключа
            other = next((x for x in found if said == parts(x[0])[0]), None)
            if other is None:
                return 'написания нет среди вариантов игры на этом языке — не сверить'
            mine, theirs = bones(other), bones(chosen)
            word = (not theirs and implied is not None and all(x[0] != 'l' for x in mine) and
                    [x[:2] for x in mine] == [(codes.index(s), ()) for s in key.split()])
            if not (mine and mine == theirs or word) or not alike(other, codes, span):
                return ('написание — другой вариант игры, не тот, что игра берёт для значения вставки' if holes else
                        'написание без числа стата — не тот вариант, что игра берёт для значения вставки')
        goal = want if want or not holes else (implied or [])
        if len(slots) != len(goal):
            return 'у «#» нет числа в строке игры' if not goal else 'чисел в написании не столько, сколько в строке игры'
        fmt_plus = (f.get('fmt') or '#').startswith('+')
        out = []
        for p, ((s, s_plus), w) in enumerate(zip(slots, goal)):
            spot = order[p] if want else None          # место числа в шаблоне игры (у варианта словами его нет)
            if spot is not None and spot[0] == 'l':
                game_plus = spot[2].startswith('+')
            else:
                game_plus = spot is not None and spot[2] and w is not None and w >= 0
            if s != '#':
                # число самого написания (Exiled Exchange 2 пишет числа текста текстом): то же, что у игры; «+», которого у игры
                # нет, — неверно, а без «+», который игра пишет, — можно (дополнение 3: «1 to Armour per Strength», у игры «+1»)
                if spot is None or spot[0] != 'l' or not same_number(s, spot):
                    return 'число самого написания не то, что пишет игра'
                if s_plus and not game_plus:
                    return 'лишний знак «+»: игра у этого числа его не пишет'
                continue
            if spot is not None and spot[0] == 'l':
                out.append({spot[2]})          # число самого текста — строкой, как в шаблоне (со знаком «+», если он есть)
                continue
            fit = {i for i in stat_at if abs((abs(nums[i]) if lessp else nums[i]) - w) < 1e-9}
            if not fit:
                return 'числа места нет в строке игры по-английски'
            if spot is not None:
                # «+» из fmt блок ставит у «#», что берёт nums[0]: у числа, у которого игра «+» не пишет, — неверно; без «+»,
                # который игра пишет, — можно (дополнение 3: «10%» при «+10%» у шаблона pt); из годных номеров — тот, с
                # которым «+» как у игры
                plus = {i: not lessp and i == 0 and fmt_plus and nums[0] > 0 for i in fit}
                fit = {i for i in fit if game_plus or not plus[i]}
                if not fit:
                    return 'знак «+» из fmt встал бы не у того числа: игра у этого числа его не пишет'
                fit = {i for i in fit if plus[i] == bool(game_plus)} or fit
            out.append(fit)
        return out
    why = {}
    for lang, layer in layers.items():
        stats, less = layer.get('stats') or {}, layer.get('less') or {}
        ways_of = {}
        for f in facts or ():
            ways_of.setdefault(f['key'], []).append(place(f, lang, stats, less))
        fill, off = {}, {}
        for key, ways in ways_of.items():
            bad = sorted({w for w in ways if isinstance(w, str)})
            if bad:
                off[key] = bad
                continue
            pos = [set.intersection(*[w[p] for w in ways if p < len(w)]) for p in range(max(len(w) for w in ways))]
            if not all(pos):
                off[key] = ['разным вставкам нужны разные расстановки']
            elif not all(p in s for p, s in enumerate(pos)):
                fill[key] = [p if p in s else next(x for x in s if isinstance(x, str)) if any(isinstance(x, str) for x in s)
                             else min(s) for p, s in enumerate(pos)]
        layer['augmentFill'] = {k: fill[k] for k in sorted(fill)}
        layer['augmentOff'] = sorted(off)
        why[lang] = off
    return why


def build_stats(table, texts, ways=None, scale=1):
    """Статы героя, из которых складывается билд (здоровье, сопротивления, дух …): своя таблица
    catalog/extra/stats.json, сверенная с данными игры.

    У стата: ids — свойства игры, которые в него складываются со всего снаряжения; local — свойства,
    которые меняют саму вещь (броня доспеха, дух скипетра): на вещи они уже учтены в её свойстве prop
    («Броня: 358»), поэтому в сумму идёт prop, а не они; cap — предел, выше которого стат бесполезен.
    Свойство, которого в данных игры нет (переименовано патчем), из стата убирается и попадает
    в список missing — сборка о нём сообщает. Слои модели героя (planner/itemstats.py: LAYERS и KEYED) и раздел hero
    (герой без снаряжения) переходят как есть: их свойства — и из описаний дерева умений, которых в таблице
    текстов предметов нет; сверяет их planner/test_heromodel.py по описаниям игры. Так же — разделы bonuses (что
    усиливает бонусы надетого предмета целиком: planner/hands.py, shares), passives (что меняет числа других узлов:
    planner/heromodel.py, hero_values) и taken (как удар ложится на героя: там же, traits); радиус вневременного самоцвета
    (conquered: within) — в единицах дерева (scale — reach_scale).
    propIds — закрепления id свойств игры ({id: ключ строки}: строка, сменившая ключ в новой версии игры, сохраняет
    id, на который ссылаются планы, — planner/gamedata.prop_ids) — переходят как есть.
    units — единицы статов, чьё число строка игры пересчитывает ({стат: [во сколько раз число игры больше числа строки,
    знаков после запятой]}), — добавляет сборка: catalogue_units.
    lessBetter — свойства, у которых герою лучше меньшее число («#% уменьшение используемого количества зарядов флакона»), —
    из catalog/extra/stat-ways.json (ways: less), те, что в этой версии игры есть. Что с ними делает программа —
    planner/gamedata.less_better.
    """
    known = set(stat_index(texts))
    stats, missing = {}, []
    for sid, s in (table.get('stats') or {}).items():
        clean = dict(s)
        for field in ('ids', 'local'):
            good = [i for i in s.get(field) or [] if i in known]
            missing += ['%s: %s' % (sid, i) for i in s.get(field) or [] if i not in known]
            clean[field] = good
        stats[sid] = clean
    out = {'stats': stats, 'order': [s for s in table.get('order') or [] if s in stats], 'missing': missing}
    if table.get('hero'):
        out['hero'] = table['hero']
    for part in ('bonuses', 'passives', 'conquered', 'taken'):
        if table.get(part):
            out[part] = table[part]
    if out.get('conquered'):            # радиус вневременного — в единицах дерева (reach_scale)
        out['conquered'] = {who: dict(r, within=on_tree(r['within'], scale)) for who, r in out['conquered'].items()}
    if isinstance(table.get('propIds'), dict):
        out['propIds'] = dict(table['propIds'])
    less = sorted(i for i in (ways or {}).get('less') or () if i in known)
    if less:
        out['lessBetter'] = less
    return out


ATTRS = (('str', 'strength'), ('dex', 'dexterity'), ('int', 'intelligence'))
RE_RANK = re.compile(r'\s+[IVX]+$')      # ранг камня поддержки в конце имени: «Heft II»


def gem_icon(name, kind):
    """Имя файла картинки камня: у умения — «skill-» и английское имя строчными через дефисы (skill-frost-bomb),
    у камня поддержки — «sup-» и имя без ранга (sup-heft): у рангов одного камня картинка общая. По этому же
    правилу страница забега ищет картинку по названию умения или камня поддержки в плане."""
    stem = RE_SLUG.sub('-', (RE_RANK.sub('', name) if kind == 'support' else name).lower()).strip('-')
    return ('sup-' if kind == 'support' else 'skill-') + stem if stem else None


SERVICE_GEMS = ('Removed Skill', 'Coming Soon')      # заготовки без настоящего камня (и всё, что начинается с «[»)


def gem_spirit(names, skills):
    """Резерв духа камня по уровням: [на 1-м уровне, на 2-м, …] — у первого из его умений (names), которое
    резервирует дух (skills — skills.json). Резерв без уровней — список из одного числа: он один на всех
    уровнях. Дух камень не резервирует — None."""
    for name in names or ():
        rec = (skills or {}).get(name) or {}
        per = {}
        for lv, v in (rec.get('per_level') or {}).items():
            n = ((v or {}).get('reservations') or {}).get('spirit') if isinstance(v, dict) else None
            if str(lv).isdigit() and isinstance(n, (int, float)) and not isinstance(n, bool):
                per[int(lv)] = n
        if per:
            out, last = [], per[min(per)]
            for lv in range(1, max(per) + 1):
                last = per.get(lv, last)
                out.append(last)
            return out
        flat = (((rec.get('static') or {}).get('reservations')) or {}).get('spirit')
        if isinstance(flat, (int, float)) and not isinstance(flat, bool) and flat:
            return [flat]
    return None


# что умение или камень поддержки тратит у героя, кроме маны, — свойствами игры: цена в руническом барьере. Своя цена умения —
# costs в skills.json (таблица игры CostTypes)
SPENDS = {'ward': ('base_ward_cost_+', 'base_ward_cost_+_%_of_maximum_ward', 'base_skill_ward_cost_as_%_of_life_and_mana_cost',
                   'support_slam_spend_%_supported_skill_cost_as_ward_for_runic_boost',
                   'support_healing_runes_maximum_ward_spent_per_pulse_%')}
COSTS = {'Ward': 'ward', 'WardPercent': 'ward', 'WardPerMinute': 'ward'}


def gem_spends(names, skills):
    """Что герой тратит, пользуясь камнем: ['ward'] — рунический барьер. У любого из умений камня (names) своя цена в барьере
    (costs — skills.json) или свойство, что её добавляет (SPENDS). Не тратит — []."""
    out = set()
    for name in names or ():
        rec = (skills or {}).get(name) or {}
        out.update(COSTS[c] for c in rec.get('costs') or () if c in COSTS)
        ids = {x.get('id') for ss in rec.get('stat_sets') or () for x in (ss.get('static') or {}).get('stats') or ()}
        out.update(sid for sid, asks in SPENDS.items() if ids & set(asks))
    return sorted(out)


# свойство камня поддержки «Supports Persistent Skills, making them Reserve Life instead of Spirit»: сколько сотых долей процента
# здоровья удерживает умение за каждую единицу духа, которую заняло бы
LIFE_FOR_SPIRIT = 'skill_reserves_X_life_permyriad_per_spirit_instead_of_spirit'


def gem_life(names, skills):
    """Число свойства LIFE_FOR_SPIRIT у умений камня (names; skills — skills.json): с этим камнем поддержки умение удерживает
    здоровье вместо духа. Такого свойства нет — None."""
    for name in names or ():
        for ss in ((skills or {}).get(name) or {}).get('stat_sets') or ():
            for x in (ss.get('static') or {}).get('stats') or ():
                if x.get('id') == LIFE_FOR_SPIRIT and x.get('value'):
                    return x['value']
    return None


def gem_reserve_mult(names, skills):
    """Во сколько раз больше духа удерживает умение с этим камнем поддержки, в процентах игры: 140 — в 1,4 раза (reserve_mult первого из
    умений камня names, у которого он есть; skills — skills.json: catalog/dat_gems.py). Множителя нет — None."""
    return next((skills[n]['reserve_mult'] for n in names or () if ((skills or {}).get(n) or {}).get('reserve_mult')), None)


def gem_reserve(names, skills):
    """Что игра знает о том, как камень занимает дух, — кроме самого числа (его даёт gem_spirit): умение камня, которое
    занимает дух, — первое из его умений с меткой игры HasReservation (skills — skills.json). Ответ — {types — метки
    этого умения (по ним действует «эффективность резерва» дерева: Minion, Herald, Companion, Meta, Persistent и Buff),
    free — сколько первых приспешников не занимают духа (first_X_minions_have_0_base_spirit_reservation: два бесплатных
    скелета-воина скипетра), count — сколько приспешников умение призывает, пока игрок не выбрал в меню умения другое
    (skill_desired_amount_override, skill_desired_initial_amount: у джинна — один, у скелетов-воинов скипетра — два),
    perCurse — сколько духа занимает каждое проклятие в гнёздах умения (blasphemy_base_spirit_reservation_per_socketed_curse:
    «Богохульство» — «Reserves 60 Spirit per socketed Curse»), unknown — умение дух занимает, а числа в данных нет (джинны
    восхождения)}. Дух не занимает — None."""
    for name in names or ():
        rec = (skills or {}).get(name) or {}
        types = ((rec.get('active_skill') or {}).get('types')) or []
        if 'HasReservation' not in types:
            continue
        stats = {}
        for ss in rec.get('stat_sets') or []:
            for x in ((ss.get('static') or {}).get('stats')) or []:
                v = x.get('value') if isinstance(x, dict) else None
                if x.get('id') and isinstance(v, int) and not isinstance(v, bool):
                    stats.setdefault(x['id'], v)
        out = {'types': list(types)}
        if stats.get('first_X_minions_have_0_base_spirit_reservation'):
            out['free'] = stats['first_X_minions_have_0_base_spirit_reservation']
        count = stats.get('skill_desired_amount_override') or stats.get('skill_desired_initial_amount')
        if count:
            out['count'] = count
        per = stats.get('blasphemy_base_spirit_reservation_per_socketed_curse')
        if per:
            out['perCurse'] = per
        elif gem_spirit([name], skills) is None:
            out['unknown'] = True
        return out
    return None


# свойство предела уровня врагов (skills.json: level_caps) -> что именно не накладывается: слова игры у камня —
# «Проклятие не накладывается на врагов выше N уровня», «Не может накладывать восприимчивость…», «…Промокание…»
CAP_KINDS = {'skill_curses_cannot_apply_to_targets_above_level': 'curse',
             'frost_bomb_exposure_does_not_apply_to_enemies_of_level_higher_than_X': 'exposure',
             'thunderstorm_wet_debuff_cannot_apply_to_targets_above_level': 'wet'}


def gem_cap(names, skills):
    """Предел уровня врагов, на которых действует умение камня, по уровням камня: {kind — curse / exposure / wet (CAP_KINDS),
    levels — [на 1-м уровне камня, на 2-м, …]: выше этого уровня враги не затронуты; 0 — предела нет (в данных 0 или 100 и
    выше)}. Берётся у первого умения камня, у которого предел есть (skills.json: level_caps). Нет — None."""
    for name in names or ():
        caps = ((skills or {}).get(name) or {}).get('level_caps') or {}
        for stat, kind in CAP_KINDS.items():
            row = caps.get(stat)
            if not row:
                continue
            top = max(int(k) for k in row if str(k).isdigit())
            levels = []
            for lv in range(1, top + 1):
                v = row.get(str(lv))
                levels.append(v if isinstance(v, int) and not isinstance(v, bool) and 0 < v < 100 else 0)
            return {'kind': kind, 'levels': levels}
    return None


def type_match(expr, types):
    """Подходит ли умение с метками игры types под выражение меток поддержки expr (support_gem.allowed_types или
    excluded_types в skills.json): запись игры в обратной польской записи, AND, OR и NOT — операции над тем, что выше на
    стеке; что осталось на стеке, — через «или», как в Path of Building (calcLib.doesTypeExpressionMatch). Выражение
    не по форме — False."""
    stack = []
    for t in expr or ():
        if t in ('AND', 'OR'):
            if len(stack) < 2:
                return False
            b = stack.pop()
            stack[-1] = (stack[-1] and b) if t == 'AND' else (stack[-1] or b)
        elif t == 'NOT':
            if not stack:
                return False
            stack[-1] = not stack[-1]
        else:
            stack.append(t in types)
    return any(stack)


def meta_accepts(gems, skills):
    """Какие камни умений игра даёт вставить в гнёзда мета-умения — {ключ мета-камня: [ключи камней]}. Мета-умение —
    камень с меткой meta, у которого одно из умений — поддержка (support_gem в skills.json: у «Богохульства» —
    SupportBlasphemyPlayer, «AppliesCurse»): в гнездо идёт камень, главное умение которого эта поддержка поддерживает —
    его метки подходят под allowed_types и не подходят под excluded_types (type_match). Камни — те, что огранивают (уровень
    от 1), не поддержки и не сами мета-умения, по уровню огранки, потом по имени. Меток поддержки в источниках нет
    (выгрузка без support_gem) — мета-умения в ответе нет."""
    def main_types(g):
        for sid in g.get('skills') or ():
            rec = (skills or {}).get(sid) or {}
            types = (rec.get('active_skill') or {}).get('types')
            if types is not None and not rec.get('support_gem'):
                return set(types)
        return None
    pool = []
    for key, g in gems.items():
        lvl = g.get('level')
        if g.get('type') in ('active', 'spirit') and isinstance(lvl, int) and not isinstance(lvl, bool) and lvl >= 1 \
                and 'meta' not in (g.get('tags') or ()) and not g.get('ascendancy'):
            types = main_types(g)
            if types is not None:
                pool.append((key, g, types))
    out = {}
    for key, g in gems.items():
        if g.get('type') == 'support' or 'meta' not in (g.get('tags') or ()):
            continue
        sup = next((((skills or {}).get(sid) or {}).get('support_gem') for sid in g.get('skills') or ()
                    if ((skills or {}).get(sid) or {}).get('support_gem')), None)
        if not sup:
            continue
        ok = [k for k, c, types in pool
              if (not sup.get('allowed_types') or type_match(sup['allowed_types'], types))
              and not (sup.get('excluded_types') and type_match(sup['excluded_types'], types))]
        out[key] = sorted(ok, key=lambda k: (gems[k]['level'], gems[k]['name'], k))
    return out


def from_ascendancy(key, g):
    """Умение, которое даёт восхождение: его не огранивают (crafting_level 0), а дают узлы восхождений (ascendancy_nodes в
    skill_gems.json — таблица игры PassiveSkills: catalog/dat_gems.py). По имени камня его не узнать: у 26 из 97 умений восхождений
    1.0.1 («Обескровливание», «Метка убийцы», штандарты Рыцаря) имя обычное, и до 25.12.2026 программа советовала им сферы златокузнеца
    вместо уровня героя. Имя SkillGemAscendancy… — тоже они: выгрузка repoe-fork узлов не называет, а у шести записей, которых игра не
    даёт (Unleash, [DNT-UNUSED] …), узла нет."""
    return key.startswith('SkillGemAscendancy') or bool(g.get('ascendancy_nodes') and not g.get('crafting_level'))


def build_gems(gems, items=None, skills=None):
    """Камни умений и поддержки. id — последнее слово пути камня в данных игры (SkillGemSkeletalSniper).

    У камня: name — английское имя, type — active / support (и редкие другие), level — с какого уровня
    неогранённого камня его можно огранить, req — доли требований по характеристикам (100 — целиком
    интеллект), tags — метки игры, skills — умения, которые он даёт; art — рисунок камня (путь в данных игры
    без расширения) и icon — имя файла его картинки (gem_icon). Рисунок — значок умения; у камня без него
    (камни поддержки происхождения) — рисунок самого камня-предмета из items (base_items.json). Картинки нет
    у камня без всякого рисунка в данных игры и у служебных записей («[DNT] …», «Removed Skill», «Coming Soon»).
    spirit — резерв духа по уровням камня (gem_spirit, из skills — skills.json); ascendancy — камень восхождения:
    его не огранить, умение даёт восхождение, гнёзда поддержки у него открываются с уровнем героя (from_ascendancy). reserve — что ещё
    игра знает о том, как умение камня занимает дух (gem_reserve: метки умения, бесплатные приспешники, сколько их по
    умолчанию; perCurse — дух за каждое проклятие в гнёздах; unknown — числа в данных нет). enemyCap — предел уровня
    врагов, на которых действует умение, по уровням камня (gem_cap: проклятия, «Морозная бомба», «Гроза»). accepts — у мета-умения:
    какие камни умений игра даёт вставить в его гнёзда (meta_accepts). spends — что герой тратит, пользуясь камнем, кроме маны
    (gem_spends: рунический барьер). lifeForSpirit — с этим камнем поддержки умение удерживает здоровье вместо духа: сотых долей
    процента за единицу духа (gem_life). reserveMult — с этим камнем поддержки умение удерживает духа больше обычного, в
    процентах (gem_reserve_mult: 140 у «Heightened Curse»). categories — категории камня поддержки (таблица игры
    SupportGems.Family: catalog/dat_gems.py): двух камней одной категории игра в одно умение не вставит. У камня-заготовки
    («Spectre: {0}»: камень призрака, связанный с монстром)
    число в данных — заготовки, а дух занимает монстр, какого связали (poe2wiki, Bind Spectre: «a spirit reservation
    that varies depending on the power of the monster»), — у него reserve.unknown, spirit остаётся как в данных. Приручённый зверь
    («Companion: {0}») занимает не число, а долю всего духа героя: reserve.share — {имя монстра: процентов} (companions в
    skill_gems.json: catalog/dat_gems.py); у выгрузки repoe-fork этого поля нет — нет и долей.
    """
    out = {}
    for path, g in gems.items():
        base = g.get('base_item') or {}
        if not base.get('display_name') or base.get('release_state') == 'unreleased':
            continue
        key = path.rsplit('/', 1)[-1]
        if key in out:
            key = path.replace('Metadata/Items/', '', 1)     # одно слово у двух камней: тогда путь целиком
        weights = g.get('requirement_weights') or {}
        out[key] = {'name': base['display_name'], 'type': g.get('gem_type'), 'color': g.get('color'),
                    'level': g.get('crafting_level'),
                    'req': {short: weights[full] for short, full in ATTRS if weights.get(full)},
                    'tags': g.get('tags') or [], 'skills': g.get('grants_skills') or []}
        spirit = gem_spirit(g.get('grants_skills'), skills)
        if spirit:
            out[key]['spirit'] = spirit
        cap = gem_cap(g.get('grants_skills'), skills) if g.get('gem_type') != 'support' else None
        if cap:
            out[key]['enemyCap'] = cap
        reserve = gem_reserve(g.get('grants_skills'), skills) if g.get('gem_type') != 'support' else None
        if reserve:
            if '{0}' in base['display_name']:
                reserve['unknown'] = True
            if g.get('companions'):
                reserve['share'] = g['companions']
            out[key]['reserve'] = reserve
        spends = gem_spends(g.get('grants_skills'), skills)
        if spends:
            out[key]['spends'] = spends
        life = gem_life(g.get('grants_skills'), skills)
        if life:
            out[key]['lifeForSpirit'] = life
        times = gem_reserve_mult(g.get('grants_skills'), skills) if g.get('gem_type') == 'support' else None
        if times:
            out[key]['reserveMult'] = times
        if g.get('categories'):
            out[key]['categories'] = list(g['categories'])
        if from_ascendancy(key, g):
            out[key]['ascendancy'] = True
        service = base['display_name'].startswith('[') or base['display_name'] in SERVICE_GEMS
        icon = gem_icon(base['display_name'], g.get('gem_type'))
        # значок умения, а нет его — рисунок самого камня-предмета
        own = (((items or {}).get(path) or {}).get('visual_identity') or {}).get('dds_file')
        for dds in (g.get('icon_dds_file'), own):
            art, _, ext = (dds or '').rpartition('.')
            if ext.lower() == 'dds' and art.rsplit('/', 1)[-1] and icon and not service:
                out[key]['art'], out[key]['icon'] = art, icon
                break
    # гнёзда мета-умений: какие камни умений в них вставляют (по меткам поддержки мета-умения)
    for key, keys in meta_accepts(out, skills).items():
        out[key]['accepts'] = keys
    return out


RE_UNCUT = re.compile(r'^Uncut (Skill|Support|Spirit) Gem \(Level (\d+)\)$')


def build_rules(items, extra=None):
    """Правила игры, которые не список вещей. Сейчас — неогранённые камни.

    uncut: род камня (skill / support / spirit) -> уровень камня -> уровень зоны, с которого он падает.
    Камень умения, выпавший в зоне, — всегда самого высокого уровня из тех, что в ней уже падают: в зоне
    40 это 10-й (с 37), а 9-й там уже не найти. Камень поддержки годится на любую поддержку не выше
    своего уровня. Остальное (extra — catalog/extra/game.json) ведётся руками, с указанием источника:
    уровень героя и характеристики для камня уровня N, уровни камней на картах.
    """
    uncut = {}
    for path, b in items.items():
        m = RE_UNCUT.match(b.get('name') or '')
        if m and 'Quest' not in path:
            uncut.setdefault(m.group(1).lower(), {})[m.group(2)] = b.get('drop_level')
    out = {'uncut': uncut}
    out.update(extra or {})
    # Сферы, которые делают 3-е, 4-е и 5-е гнездо камня умения (gemSockets.orbs, ручное правило): их рисунки — из таблицы
    # предметов игры, имя картинки — как у ресурсов крафта (currency_icon). Над закрытым гнездом страница «Игра» показывает
    # сферу, которая его делает; качает картинки catalog/fetch_icons.py (вид currency). drops — с какого уровня зоны
    # сфера падает (та же таблица): с него камень поддержки в этом гнезде можно вставить (attrneed.support_soonest).
    sock = out.get('gemSockets')
    if isinstance(sock, dict) and isinstance(sock.get('orbs'), dict):
        names = set(v for v in sock['orbs'].values() if isinstance(v, str))
        art, drop = item_art(items, names), item_drop(items, names)
        icons = {n: {'art': art[name], 'icon': currency_icon(art[name])}
                 for n, name in sock['orbs'].items() if isinstance(name, str) and name in art}
        drops = {n: drop[name] for n, name in sock['orbs'].items() if isinstance(name, str) and name in drop}
        if icons or drops:
            out['gemSockets'] = dict(sock, **{k: v for k, v in (('icons', icons), ('drops', drops)) if v})
    return out


def item_art(items, names):
    """Рисунки предметов игры по названиям: английское название -> путь рисунка в данных игры без расширения. Предмет,
    которого в игре ещё нет (release_state unreleased), и название, которого в таблице нет, сюда не попадают; у двух
    записей одного названия — первая."""
    out = {}
    for b in items.values():
        if isinstance(b, dict) and b.get('name') in names and b.get('release_state') != 'unreleased':
            art = ((b.get('visual_identity') or {}).get('dds_file') or '').rsplit('.', 1)[0]
            if art:
                out.setdefault(b['name'], art)
    return out


def item_drop(items, names):
    """С какого уровня зоны падают предметы игры по названиям: английское название -> drop_level. Предмет, которого
    в игре ещё нет (release_state unreleased), и запись без уровня сюда не попадают; у двух записей одного названия —
    первая."""
    out = {}
    for b in items.values():
        if isinstance(b, dict) and b.get('name') in names and b.get('release_state') != 'unreleased' \
                and isinstance(b.get('drop_level'), int) and not isinstance(b.get('drop_level'), bool):
            out.setdefault(b['name'], b['drop_level'])
    return out


def currency_icon(art):
    """Имя картинки ресурса по его рисунку: «cur-» и последнее слово пути строчными (Art/2DItems/Currency/
    CurrencyRerollSocketNumbers01 -> cur-currencyrerollsocketnumbers01) — как у craft_icons, когда слово не делят
    несколько рисунков."""
    return 'cur-' + RE_SLUG.sub('-', art.rsplit('/', 1)[-1].lower()).strip('-')


def shape(text):
    """Текст свойства в общем виде: числа — знаком #, без разметки игры ([Fire|Fire] -> Fire) и без
    плюса перед числом: «+# к максимуму здоровья» и «# к максимуму здоровья» — одно и то же. «#}» — число, от места которого в
    Exiled Exchange 2 осталась скобка («-#} к порогу оглушения …»)."""
    return unmark(text).replace('+#', '#').replace('#}', '#').strip()


RE_FMT = re.compile(r'\+?#%?')


def build_stat_texts(table, formats=None, conds=None):
    """Тексты свойств из таблицы игры: «id id2» (свойства одной строки текста) -> её написания
    по-английски. Одна строка может нести два свойства («Adds # to # Fire Damage» — минимум и максимум),
    и один и тот же текст бывает у разных свойств (броня на поясе и броня на доспехе).
    В formats (если дан словарь) кладётся вид первого числа строки: «+#», «#%», «+#%» или «#» — по нему
    ступень подписывают так же, как она написана на вещи. В conds (если дан словарь) — написания с условиями на числа
    свойств: [(написание, [(от, до) на каждое свойство])] — какое написание игра берёт при каком числе («Upgrades Radius
    to Medium» при 1, «… to Large» при 2; «increased» при числе от 1, «reduced» — до −1)."""
    out = {}
    for e in table:
        ids = e.get('ids') or []
        shapes, first, variants = [], None, []
        for v in e.get('English') or []:
            s = v.get('string') or ''
            for i, fmt in enumerate(v.get('format') or []):
                s = s.replace('{%d}' % i, fmt if '#' in fmt else '#')
            s = unmark(s).strip()
            if first is None:
                m = RE_FMT.search(s)
                first = m.group(0) if m else '#'
            s = shape(s)
            if s and s not in shapes:
                shapes.append(s)
            if s:
                variants.append((s, [((c or {}).get('min'), (c or {}).get('max')) for c in v.get('condition') or []]))
        if ids and shapes:
            out[' '.join(ids)] = shapes
            if formats is not None:
                formats[' '.join(ids)] = first or '#'
            if conds is not None:
                conds[' '.join(ids)] = variants
    return out


def add_csd_texts(texts, formats, folder, grown=None):
    """Тексты свойств из описаний самой игры (dat/stat_descriptions.csd.gz папки источников) — в таблицу текстов источников:
    ключ «id id2» -> английские написания, в formats — вид первого числа. -> сколько ключей добавлено.

    Зачем: у раннего каталога таблица текстов (stat_descriptions.json) — прежней полной версии, а аффиксы уже из таблиц
    игры патча (catalog/dat_mods.py). Свойства, которые появились в новой версии («#% more Spell Damage» на жезле,
    «# to Maximum Darkness»), остались бы без строки: семейство в каталог не попадает, копия предмета строку не читает.
    Ключа в таблице нет — он добавляется целиком; условий на числа (conds) у добавленного нет: его написания равноправны.
    Ключ в таблице есть — написания новой игры, которых там нет, дописываются В КОНЕЦ (grown — список таких ключей, если
    дан): строка, переписанная в новой версии («Inflicts Bleeding on Hit» вместо «Causes Bleeding on Hit»), иначе не
    узнаётся ни в копии предмета, ни в таблице торговли. Прежние написания, их порядок и условия на числа не трогаются;
    вид числа берётся новой игры, только когда ни одного её написания в таблице не было (строку переписали целиком:
    «# to Trap Limit» — «+#»). Число прямо в тексте шаблона — тоже #, как у копии предмета (placeholders_to_shape).
    12.12.2026: в полной выгрузке 1.0.0.2.4 таблица текстов пуста у всех 11 369 ключей — основой остаётся прежняя."""
    import gzip
    path = Path(folder) / 'dat' / 'stat_descriptions.csd.gz' if folder else None
    if not path or not path.is_file():
        return 0
    added = 0
    for ids, by_lang in parse_csd(gzip.decompress(path.read_bytes()).decode('utf-16')):
        key = ' '.join(ids)
        if not ids:
            continue
        shapes, first = [], None
        for t in by_lang.get('en') or ():
            t = t.replace('\\n', '\n')
            if first is None:
                m = RE_FMT.search(re.sub(r'\{(\d*)(?::([^}]*))?\}',
                                         lambda g: '+#' if (g.group(2) or '').startswith('+') else '#', t))
                first = m.group(0) if m else '#'
            s = placeholders_to_shape(t)
            if s and s not in shapes:
                shapes.append(s)
        if not shapes:
            continue
        if key in texts:
            have = {' '.join(x.split()) for x in texts[key]}
            fresh = [s for s in shapes if ' '.join(s.split()) not in have]
            if fresh:
                if len(fresh) == len(shapes) and formats is not None:
                    formats[key] = first or '#'
                texts[key] = list(texts[key]) + fresh
                if grown is not None:
                    grown.append(key)
            continue
        texts[key] = shapes
        if formats is not None:
            formats[key] = first or '#'
        added += 1
    return added


def mod_texts(ids, vals, lines, texts, conds=None):
    """Строки свойства по-английски, как их пишет игра: [[написания строки]] по порядку строк (lines). У строки с
    несколькими написаниями — те, чьи условия на числа подходят числам свойства (conds — build_stat_texts): у свойства со
    значением 2 «Upgrades Radius to Large», а не «… to Medium». Условий нет или ни одно не подошло — все написания."""
    val = dict(zip(ids, vals or ()))

    def ok(cond, nums):
        for (lo, hi), v in zip(cond, nums):
            if not isinstance(v, (list, tuple)) or len(v) != 2 or v[0] is None or v[1] is None:
                continue
            if (lo is not None and v[0] < lo) or (hi is not None and v[1] > hi):
                return False
        return True
    out = []
    for key in lines or ():
        nums = [val.get(s) for s in key.split()]
        pick = [s for s, cond in (conds or {}).get(key, ()) if ok(cond, nums)]
        out.append(list(dict.fromkeys(pick)) or list(texts.get(key) or ()))
    return out


def text_lines(stats, texts, by_stat):
    """На какие строки текста ложатся свойства аффикса: список ключей таблицы текстов. Гибрид — две
    строки, пара «минимум и максимум» — одна."""
    lines, done = [], set()
    for s in stats:
        if s in done:
            continue
        # строка, в которую входит это свойство и все свойства которой есть у аффикса; из таких — самая полная
        fit = [k for k in by_stat.get(s, []) if set(k.split()) <= set(stats)]
        if not fit:
            return None                   # у свойства нет текста: аффикс на вещи не показывается строкой
        key = max(fit, key=lambda k: len(k.split()))
        lines.append(key)
        done.update(key.split())
    return lines


def build_mods(mods, texts, formats=None, jewels=None, flasks=None, coins=None):
    """Аффиксы вещей по семействам. Семейство — аффиксы одного рода разной силы («здоровье»).

    У семейства: gen — префикс или суффикс, stats — свойства, lines — на какие строки текста они ложатся
    (ключи слоя языка), fmt — вид числа каждой строки («+#», «#%»). У ступени: id аффикса в игре, его имя, уровень предмета, с которого он бывает,
    числа свойств (по одной паре «от — до» на свойство) и on — метки баз с весом: аффикс бывает на базе,
    если у первой из этих меток, которая есть у базы, вес больше нуля.
    jewels — что сборщик знает о самоцветах (jewel_info): их семейства идут следом за семействами вещей
    (jewel_families), записи вещей от них не меняются.
    flasks — что сборщик знает о флаконах и оберегах (flask_info): их семейства — в самом конце (flask_families; ключ
    «…|flask», у ступени — need), записи вещей и самоцветов от них не меняются.
    coins — что сборщик знает о монетах Просперо (coin_info): их семейства — после флаконов (coin_families; ключ «…|40» —
    номер раздела игры, у ступени — need и уровень появления), прежние записи от них не меняются.
    """
    by_stat = {}
    for key in texts:
        for s in key.split():
            by_stat.setdefault(s, []).append(key)
    fams = {}
    for mid, m in mods.items():
        if m.get('domain') != 'item' or m.get('generation_type') not in ('prefix', 'suffix') or m.get('is_essence_only'):
            continue
        on = [[w['tag'], w['weight']] for w in m.get('spawn_weights') or []]
        if not any(w for _, w in on):
            continue                      # сам по себе не выпадает нигде
        stats = [s['id'] for s in m.get('stats') or []]
        # одно имя семейства игра даёт и разным наборам свойств (на оружии и на украшениях):
        # ключ — имя, место и свойства вместе
        key = '%s|%s|%s' % (m.get('type'), m['generation_type'], ' '.join(stats))
        if key not in fams:
            lines = text_lines(stats, texts, by_stat)
            fams[key] = {'type': m.get('type'), 'gen': m['generation_type'], 'stats': stats, 'lines': lines,
                         'fmt': [(formats or {}).get(k, '#') for k in lines or []], 'mods': []}
        fam = fams[key]
        fam['mods'].append({'id': mid, 'name': m.get('name'), 'level': m.get('required_level'),
                            'vals': [said_span(s) for s in m.get('stats') or []], 'on': on})
    for fam in fams.values():
        fam['mods'].sort(key=lambda x: (x['level'], x['vals']))
    if jewels:
        fams.update(jewel_families(mods, texts, formats, jewels))
    if flasks and flasks.get('need'):
        fams.update(flask_families(mods, texts, formats, flasks))
    if coins and coins.get('need'):
        fams.update(coin_families(mods, texts, formats, coins))
    return fams


# --- самоцветы ----------------------------------------------------------------------------------------------------
# Что бывает на самоцвете, решают метки его базы: Рубин strjewel, Изумруд dexjewel, Сапфир intjewel, Алмаз — все три,
# утерянные (Time-Lost) — свои (str_radius_jewel …, radius_jewel). Ступень у свойства одна (у размера радиуса утерянного
# две: средний и большой). Ключ семейства самоцвета — с доменом игры в конце («…|misc»): у вещей и самоцветов бывают
# семейства одного рода с одними свойствами («ColdDamagePercentage»), а сливаться им незачем — записи вещей остаются как были.
RADIUS_STAT = 'local_jewel_effect_base_radius'      # собственное свойство утерянного: радиус, в котором он действует
# Свойства утерянного действуют на узлы дерева в его радиусе: игра пишет их строкой свойства в обёртке — «Малые пассивные
# умения в радиусе также дают: {0}» или «Значимые …» (строки ClientStrings ниже). Какая обёртка у какого свойства, говорит
# сама игра — столбец RadiusJewelType таблицы Mods: catalog/dat_mods.py кладёт его в запись mods.json полем
# radius_jewel_type (RADIUS_JEWEL_TYPE). Выгрузка repoe-fork этого поля не даёт (в ней — голое свойство героя:
# cold_damage_+%): тогда обёртку называет таблица свойств торговли (Exiled Exchange 2, en-stats.ndjson) — у строки с
# обёрткой там свой код: вида explicit у обычного свойства, desecrated у очернённого, crafted у ремесленного (TRADE_KIND).
# Новых строк версии в таблице торговли нет, пока Exiled Exchange 2 её не обновит: на 1.0.0.2 у 16 свойств утерянных
# обёртки не нашлось, и 15 из них слились в одно семейство с простым свойством того же рода.
RADIUS_STRINGS = {'small': 'ModStatJewelAddToSmall', 'notable': 'ModStatJewelAddToNotable'}
RADIUS_KEY = 'radius_%s:%s'       # ключ строки радиуса: «radius_small:cold_damage_+%» — свойство игры за обёрткой
RE_RADIUS_KEY = re.compile(r'^radius_(small|notable):(\S+)$')
TRADE_KIND = {'misc': 'explicit', 'desecrated': 'desecrated', 'crafted': 'crafted'}
# поле radius_jewel_type (Mods.RadiusJewelType) -> обёртка; None — своя строка, без обёртки (размер радиуса, эффект узлов в
# радиусе). Сверено 11.12.2026 на 1.0.0.2: у всех 138 свойств утерянных, чью обёртку назвала таблица торговли (small — 1,
# notable — 2), и у всех 56 строк страницы poe2db «Time-Lost Ruby» (слова Small / Notable).
RADIUS_JEWEL_TYPE = {1: 'small', 2: 'notable', 3: None}


def game_wrap(m):
    """Обёртка свойства (запись mods.json) по данным игры — поле radius_jewel_type (RADIUS_JEWEL_TYPE): (есть ли поле со
    знакомым значением, 'small' | 'notable' | None). Поля нет или значение незнакомое — (False, None): обёртку тогда называет
    таблица торговли (wrap_kinds)."""
    v = (m or {}).get('radius_jewel_type')
    if isinstance(v, int) and not isinstance(v, bool) and v in RADIUS_JEWEL_TYPE:
        return True, RADIUS_JEWEL_TYPE[v]
    return False, None


def radius_key(kind, key):
    """Ключ строки радиуса по ключу строки свойства: каждое свойство строки — с обёрткой («radius_small:…»). Это не код
    игры: строка радиуса в герое напрямую не считается (её даёт каждый узел в радиусе), поэтому и ключ у неё свой."""
    return ' '.join(RADIUS_KEY % (kind, s) for s in key.split())


def radius_inner(key):
    """Ключ строки радиуса -> (обёртка, ключ строки свойства без неё); не строка радиуса — (None, key)."""
    parts = [RE_RADIUS_KEY.match(s) for s in (key or '').split()]
    if not parts or not all(parts) or len({p.group(1) for p in parts}) != 1:
        return None, key
    return parts[0].group(1), ' '.join(p.group(2) for p in parts)


def spawns_on(m, tags):
    """Бывает ли свойство игры (запись mods.json) хоть на одной из меток tags: вес у метки больше нуля."""
    return any(w.get('weight') and w.get('tag') in tags for w in m.get('spawn_weights') or ())


def jewel_info(items, mods):
    """Метки самоцветов из данных игры: {tags — метки, по которым свойства бывают на самоцветах (метки баз самоцветов,
    которых нет у баз прочего снаряжения), radius — из них метки утерянных (база с собственным свойством радиуса,
    RADIUS_STAT), kinds — обёртка строки у свойств утерянных (radius_kinds; заполняет сборка)}."""
    gear, plain, radius = set(), set(), set()
    for b in items.values():
        if not gear_base(b):
            continue
        tags = set(b.get('tags') or ())
        if b.get('item_class') not in JEWEL_CLASSES:
            gear |= tags
            continue
        own = {s.get('id') for mid in b.get('implicits') or () for s in (mods.get(mid) or {}).get('stats') or ()}
        (radius if RADIUS_STAT in own else plain).update(tags)
    return {'tags': (plain | radius) - gear, 'radius': radius - plain - gear, 'kinds': {}}


def shown_lines(stats, texts, by_stat, vals=None):
    """Строки свойства, какие показывает игра: как text_lines, но свойство без текста строку не отменяет, а в неё просто не
    идёт (у размера радиуса утерянного видна одна строка — «Улучшает радиус до среднего», сам радиус числом скрыт), и
    свойство с числом 0 (vals — пары «от — до») не показывается: у «+1 допустимых свойств-суффиксов» второе свойство,
    префиксы, — ноль. None — не видно ни одной строки."""
    zero = {s for s, v in zip(stats, vals or ()) if isinstance(v, (list, tuple)) and len(v) == 2 and v[0] == 0 and v[1] == 0}
    shown = [s for s in stats if by_stat.get(s) and s not in zero]
    return text_lines(shown, texts, by_stat) if shown else None


def radius_wraps(folder, lang='en'):
    """Обёртки строк радиуса (RADIUS_STRINGS) на языке lang из таблицы строк игры: {'small': «Small Passive Skills in
    Radius also grant {0}», 'notable': …}. Таблицы нет — {}: строк радиуса тогда нет (свойства утерянных — без обёртки)."""
    tab = read_dat(folder, 'ClientStrings')
    if not tab:
        return {}
    texts = dat_column(tab, 'Text', lang) or dat_column(tab, 'Text', 'en')
    ui = dict(zip(tab['columns']['Id'], texts or ()))
    out = {k: ui_text(ui.get(sid)) for k, sid in RADIUS_STRINGS.items()}
    return {k: v for k, v in out.items() if '{0}' in v}


def ee2_stats(text):
    """Записи таблицы свойств Exiled Exchange 2 (stats.ndjson) — по одной на свойство. В файлах под игру 1.0 свойства с
    одной и той же английской строкой (ref) собраны в общую запись {resolve: как выбрать свойство по предмету, stats:
    [записи свойств]}; здесь они идут по отдельности, как в файлах прежних версий. 12.12.2026: без этого 94 свойства из
    2519 оставались без написаний Exiled Exchange 2 и кодов торговли («Кровь гиганта», энергощит, уклонение, дух, ячейки
    оберегов) — их строки шли только из описаний игры, в другом порядке («# ячейка для оберегов» первой)."""
    for line in (text or '').split('\n'):
        if not line.strip():
            continue
        row = json.loads(line)
        inner = row.get('stats') if isinstance(row, dict) else None
        if isinstance(inner, list) and not row.get('ref'):
            for r in inner:
                if isinstance(r, dict):
                    yield r
        else:
            yield row


def trade_refs(text):
    """Таблица свойств торговли Exiled Exchange 2 (stats.ndjson): {вид строки по-английски (shape): {коды торговли — explicit,
    desecrated, crafted …}}. Нет таблицы — {}."""
    out = {}
    for row in ee2_stats(text):
        if row.get('ref'):
            out.setdefault(shape(row['ref']), set()).update(((row.get('trade') or {}).get('ids')) or {})
    return out


def wrap_kinds(lines, texts, refs, wraps, trade):
    """Какие обёртки радиуса (RADIUS_STRINGS) знает таблица свойств торговли у этих строк: множество 'small' / 'notable'.
    Обёртка считается, если строка с ней есть в таблице (refs — trade_refs) с кодом торговли вида trade (explicit,
    desecrated, crafted)."""
    found = set()
    for key in lines or ():
        for en in texts.get(key) or ():
            for kind, wrap in (wraps or {}).items():
                if trade in (refs.get(shape(wrap.replace('{0}', en))) or ()):
                    found.add(kind)
    return found


def radius_kinds(mods, texts, refs, wraps, radius):
    """Обёртка строки у свойств утерянных самоцветов: ({id свойства: 'small' | 'notable'}, замечания). Свойство — обычное
    (раздел misc) или очернённое (desecrated) и бывает на метках утерянных (radius). Обёртку называет сама игра (поле
    radius_jewel_type — game_wrap); поля нет — таблица торговли (wrap_kinds). Свойство со своей строкой (размер радиуса,
    эффект малых узлов в радиусе) обёртки не имеет — его в ответе нет; две обёртки сразу по таблице торговли — замечание."""
    by_stat = stat_index(texts)
    out, notes = {}, []
    for mid, m in mods.items():
        dom = m.get('domain')
        if dom not in ('misc', 'desecrated') or m.get('generation_type') not in ('prefix', 'suffix') or not spawns_on(m, radius):
            continue
        known, kind = game_wrap(m)
        if known:
            if kind:
                out[mid] = kind
            continue
        ids = [s['id'] for s in m.get('stats') or ()]
        lines = shown_lines(ids, texts, by_stat, [[s.get('min'), s.get('max')] for s in m.get('stats') or ()])
        found = wrap_kinds(lines, texts, refs, wraps, TRADE_KIND[dom])
        if len(found) == 1:
            out[mid] = found.pop()
        elif found:
            notes.append('у свойства утерянного %s в таблице торговли обе обёртки радиуса — какая, не известно' % mid)
    return out, notes


def jewel_families(mods, texts, formats, info):
    """Семейства свойств самоцветов — того же вида, что у вещей (build_mods): обычные свойства раздела misc, которые бывают
    на метках самоцветов (info.tags). Ключ — род, место, свойства и домен («…|misc»). Строки — те, что показывает игра
    (shown_lines). У свойства утерянного с обёрткой (info.kinds) свойства и строки — ключами радиуса (radius_key): в стат
    героя напрямую они не идут (герой получает их с каждого узла в радиусе); rad — обёртка, inner — строки того же
    свойства без обёртки (что получает каждый узел)."""
    by_stat = stat_index(texts)
    fams = {}
    for mid, m in mods.items():
        if (m.get('domain') != 'misc' or m.get('generation_type') not in ('prefix', 'suffix') or m.get('is_essence_only')
                or not spawns_on(m, info['tags'])):
            continue
        on = [[w['tag'], w['weight']] for w in m.get('spawn_weights') or []]
        ids = [s['id'] for s in m.get('stats') or []]
        vals = [[s.get('min'), s.get('max')] for s in m.get('stats') or []]
        kind = info['kinds'].get(mid)
        stats = [RADIUS_KEY % (kind, s) for s in ids] if kind else ids
        key = '%s|%s|%s|misc' % (m.get('type'), m['generation_type'], ' '.join(stats))
        if key not in fams:
            inner = shown_lines(ids, texts, by_stat, vals)
            lines = [radius_key(kind, k) for k in inner] if kind and inner else inner
            fams[key] = {'type': m.get('type'), 'gen': m['generation_type'], 'stats': stats, 'lines': lines,
                         'fmt': [(formats or {}).get(k, '#') for k in lines or []]}
            if kind:
                fams[key]['rad'], fams[key]['inner'] = kind, inner
            fams[key]['mods'] = []
        fams[key]['mods'].append({'id': mid, 'name': m.get('name'), 'level': m.get('required_level'),
                                  'vals': [said_span(s) for s in m.get('stats') or []], 'on': on})
    for fam in fams.values():
        fam['mods'].sort(key=lambda x: (x['level'], x['vals']))
    return fams


def add_radius_texts(texts, formats, wraps, keys):
    """Строки радиуса — в таблицу текстов (по-английски: обёртка и строка свойства): по ним слой Exiled Exchange 2 находит
    их написания на языках клиента, а семейство — вид числа (formats: как у строки без обёртки)."""
    for key in keys:
        kind, inner = radius_inner(key)
        if kind and kind in (wraps or {}) and texts.get(inner) and key not in texts:
            texts[key] = [shape(wraps[kind].replace('{0}', en)) for en in texts[inner]]
            if formats is not None:
                formats[key] = formats.get(inner, '#')


RE_ROW_NUM = re.compile(r'\(\s*-?\d+(?:\.\d+)?\s*[—–-]\s*-?\d+(?:\.\d+)?\s*\)|-?\d+(?:\.\d+)?')


def row_numbers(line):
    """Числа строки свойства, как её пишет poe2db: «(10—20)% increased Armour» -> [(10, 20)], «+1% to …» -> [(1, 1)]."""
    out = []
    for m in RE_ROW_NUM.finditer(line or ''):
        nums = [float(x) for x in re.findall(r'-?\d+(?:\.\d+)?', m.group(0))]
        lo, hi = (nums[0], nums[-1])
        out.append((int(lo) if lo == int(lo) else lo, int(hi) if hi == int(hi) else hi))
    return out


def row_shape(line):
    """Строка свойства, как её пишет poe2db, в общем виде каталога: числа и диапазоны — #, пробелы — один."""
    return ' '.join(shape(RE_ROW_NUM.sub('#', line or '')).split())


def jewel_row(m, mid, texts, formats, by_stat, kind=None):
    """Свойство самоцвета строкой того же вида, что свойство страницы крафта (build_craft): id, side (P / S), lvl, type,
    name, st [[свойство, от, до]], lines и fmt (строки, что показывает игра); у свойства утерянного с обёрткой (kind) —
    строки радиуса, rad и inner. У зачарования (не префикс и не суффикс) side нет."""
    ids = [s['id'] for s in m.get('stats') or []]
    vals = [[s.get('min'), s.get('max')] for s in m.get('stats') or []]
    inner = shown_lines(ids, texts, by_stat, vals) or []
    lines = [radius_key(kind, k) for k in inner] if kind else inner
    row = {'id': mid}
    if m.get('generation_type') in ('prefix', 'suffix'):
        row['side'] = 'P' if m['generation_type'] == 'prefix' else 'S'
    row.update({'lvl': m.get('required_level'), 'type': m.get('type'), 'name': m.get('name') or None,
                'st': [[s['id']] + said_span(s) for s in m.get('stats') or []],
                'lines': lines, 'fmt': [(formats or {}).get(k, '#') for k in lines]})
    if kind:
        row['rad'], row['inner'] = kind, inner
    return row


def bind_emotions(rows, bases, mods, texts, info, refs, wraps, conds=None):
    """Ремесленные свойства жидких эмоций — к свойствам игры. rows — ручная таблица (catalog/extra/jewels.json, emotions.rows):
    [эмоция, база (английское название), сторона, строка свойства по-английски, как её пишет poe2db]. Строка ищется среди
    свойств раздела misc этой стороны: сначала обычный набор базы (свойство бывает на её метках), потом свойства, которые
    сами не выпадают нигде (CraftedJewel…, превращения урона в радиусе), потом обычные свойства самоцвета другого вида
    («Жидкое отвращение» даёт Изумруду свойство набора Сапфира): совпали строка (как её пишет игра при числах свойства —
    mod_texts; числа — #) и числа. У строки утерянного с обёрткой («Notable Passive Skills in Radius also grant …») обёртка
    должна совпасть с той, что у свойства (radius_kinds), а у свойства, что само не выпадает, — с той, что называет игра
    (game_wrap), а нет поля — быть в таблице торговли с кодом crafted. Свойство в несколько строк (1.0: древняя густая
    меланхолия — «Upgrades Radius to Large» и «25% reduced Effect of Small Passive Skills in Radius») пишется в таблице
    строками через \n, как в карточке предмета: оно находит свойство игры с тем же числом строк, каждая — на своём месте;
    числа сверяются по строке, без знака (игра пишет −25 словом reduced и числом 25). ([{emotion, base, side, mod, set — normal | crafted | other, rad?}], замечания); строка без свойства или
    с двумя — замечание, не молчание."""
    by_stat = stat_index(texts)
    base_tags = {b.get('name'): b.get('tags') or [] for b in bases.values()}
    words = {kind: shape(w.replace('{0}', '')).strip() for kind, w in (wraps or {}).items()}
    cands = {}
    for mid, m in mods.items():
        if m.get('domain') == 'misc' and m.get('generation_type') in ('prefix', 'suffix') and not m.get('is_essence_only'):
            ids = [s['id'] for s in m.get('stats') or []]
            vals = [[s.get('min'), s.get('max')] for s in m.get('stats') or []]
            lines = shown_lines(ids, texts, by_stat, vals)
            if lines and (spawns_on(m, info['tags']) or not any(w.get('weight') for w in m.get('spawn_weights') or ())):
                told = [said_span(s) for s in m.get('stats') or []]
                shown = [[v for s, v in zip(ids, told) if s in k.split()] for k in lines]      # числа каждой строки
                said = [[' '.join(x.split()) for x in sh] for sh in mod_texts(ids, vals, lines, texts, conds)]
                cands[mid] = (m, lines, shown, said)
    out, notes = [], []
    for row in rows or ():
        if not (isinstance(row, list) and len(row) == 4 and all(isinstance(x, str) for x in row)):
            notes.append('строка таблицы эмоций не по форме: %s' % json.dumps(row, ensure_ascii=False)[:80])
            continue
        emotion, base, side, line = row
        tags = base_tags.get(base)
        if tags is None:
            notes.append('в таблице эмоций база «%s», которой нет среди баз каталога' % base)
            continue
        parts = [' '.join(p.split()) for p in line.split('\n') if p.strip()]     # строки свойства, как в карточке
        if not parts:
            notes.append('эмоция «%s» на «%s»: пустая строка свойства' % (emotion, base))
            continue
        kind = next((k for k, w in words.items() if w and parts[0].startswith(w)), None)
        inner = [p[len(words[kind]):].strip() if kind and p.startswith(words[kind]) else p for p in parts]
        wants, nums = [row_shape(p) for p in inner], [row_numbers(p) for p in inner]
        found = {'normal': [], 'crafted': [], 'other': []}
        for mid, (m, lines, shown, said) in cands.items():
            if m['generation_type'] != side or len(lines) != len(wants) or any(w not in s for w, s in zip(wants, said)):
                continue
            natural = any(w.get('weight') for w in m.get('spawn_weights') or ())
            if kind and natural and info['kinds'].get(mid) != kind:
                continue
            if kind and not natural:
                known, own = game_wrap(m)
                if own != kind if known else kind not in wrap_kinds(lines, texts, refs, wraps, TRADE_KIND['crafted']):
                    continue
            if not kind and natural and info['kinds'].get(mid):
                continue
            # числа сверяются по строке и только если строка их показывает («Upgrades Radius to Large» — без чисел: её
            # выбрало условие); без знака: «25% reduced …» — это −25 игры
            same = all(plain_ranges(vs) == plain_ranges(ns) if '#' in w else not ns for w, vs, ns in zip(wants, shown, nums))
            found['normal' if natural and build_fits(m, tags) else 'other' if natural else 'crafted'].append((mid, same))
        pick = None
        for part in ('normal', 'crafted', 'other'):
            exact = [mid for mid, same in found[part] if same] or [mid for mid, _ in found[part]]
            if len(exact) == 1:
                pick = (exact[0], part, any(same for mid, same in found[part] if mid == exact[0]))
                break
            if exact:
                notes.append('эмоция «%s» на «%s»: строке «%s» отвечают несколько свойств игры: %s' % (
                    emotion, base, line, ', '.join(sorted(exact))))
                break
        if not pick:
            if not any(found.values()):
                notes.append('эмоция «%s» на «%s»: строки «%s» среди свойств игры нет' % (emotion, base, line))
            continue
        mid, part, same = pick
        if not same:
            notes.append('эмоция «%s» на «%s»: числа строки «%s» не те, что у свойства игры %s' % (
                emotion, base, line, mid))
        rec = {'emotion': emotion, 'base': base, 'side': side, 'mod': mid, 'set': part}
        if kind:
            rec['rad'] = kind
        out.append(rec)
    return out, notes


def plain_ranges(ranges):
    """Диапазоны чисел без знака, меньшее первым: [(-25, -25)] -> [(25, 25)], [(-15, -5)] -> [(5, 15)]."""
    return [tuple(sorted((abs(lo), abs(hi)))) for lo, hi in ranges or ()]


def build_fits(m, tags):
    """Бывает ли свойство игры (запись mods.json) на базе с такими метками — правило gamedata.fits по весам свойства."""
    return fits({'on': [[w['tag'], w['weight']] for w in m.get('spawn_weights') or []]}, tags)


UPGRADED = 'CorruptionUpgradeJewel'     # усиленное зачарование осквернения (сфера Югула): связки «сфера -> свойство» нет


def radius_line_keys(mods, texts, kinds, bound=()):
    """Ключи строк радиуса, что понадобятся каталогу: у свойств утерянных с обёрткой (kinds) и у ремесленных свойств
    эмоций с обёрткой (bound — bind_emotions)."""
    by_stat = stat_index(texts)
    pairs = list(kinds.items()) + [(r['mod'], r['rad']) for r in bound if r.get('rad')]
    keys = set()
    for mid, kind in pairs:
        m = mods.get(mid) or {}
        ids = [s['id'] for s in m.get('stats') or []]
        vals = [[s.get('min'), s.get('max')] for s in m.get('stats') or []]
        keys.update(radius_key(kind, k) for k in shown_lines(ids, texts, by_stat, vals) or ())
    return sorted(keys)


# Узлы дерева без пути от старта: свойство самоцвета — вокруг чего он их даёт, и строка узла Восхождения. Строку узла правило
# узнаёт целиком: перефразирует игра — это замечание сборщика, а не молча прежний радиус.
LOOSE_AT = {'local_unique_jewel_disconnected_passives_can_be_allocated_around_keystone_hash': 'keystone',
            'local_unique_jewel_nearby_disconnected_passives_can_be_allocated': 'socket'}
RING_STAT = 'local_jewel_variable_ring_radius_value'        # размер кольца самоцвета: 1–8 — номер строки таблицы радиусов
RE_LOOSE_NODE = re.compile(r'Non-Keystone Passive Skills in (.+) Radius of allocated Keystone Passive Skills can be allocated '
                           r'without being connected to your tree')


REACH = 'PassiveTreeJewelDistanceMultiplier'


def reach_scale(folder):
    """Во сколько раз радиус самоцвета на дереве отличается от числа его свойства — константа игры (таблица GameConstants, 1.0:
    84 / 100): «Малый» с числом 1000 достаёт на 840 единиц дерева. Все радиусы каталога — уже в единицах дерева. (Сколько,
    замечание сборщика — таблицы или строки нет: число свойства как есть)."""
    tab = (read_dat(folder, 'GameConstants') or {}).get('columns') or {}
    got = {i: (v, by) for i, v, by in zip(tab.get('Id') or (), tab.get('Value') or (), tab.get('Divisor') or ())}.get(REACH)
    if not got or not got[0] or not got[1]:
        return 1, ['радиусы самоцветов: константы игры %s в источниках нет, взяты числа свойств' % REACH]
    return got[0] / got[1], []


def on_tree(number, scale):
    """Радиус самоцвета в единицах дерева (reach_scale) — целым, когда он целый."""
    v = round(number * scale, 6)
    return int(v) if v == int(v) else v


def loose_rules(hand, mods, folder, scale=1):
    """Откуда у героя узлы дерева без пути от старта — ручное правило (catalog/extra/jewels.json, loose) с числами игры:
    ({from: [правило], src}, [замечание]). Правило — уникальный самоцвет (unique) или узел Восхождения (lines — его строка: по ней
    программа узнаёт узел); by — вокруг чего узлы берут: keystone — одного ключевого узла, любого (radius); socket — гнезда, в
    котором самоцвет стоит (rings — [номер размера, внутренний, внешний радиус] для каждого размера кольца, какой у свойства
    бывает; номер 0 — не кольцо, а круг); taken — каждого взятого ключевого узла, сами ключевые так не берут (radius). Радиус
    самоцвета — число его свойства, кольца и размер из строки узла — таблица игры PassiveJewelRadii, все — в единицах дерева (scale —
    reach_scale). Что с данными игры не сошлось, в правила не идёт — оно в замечаниях."""
    table = (read_dat(folder, 'PassiveJewelRadii') or {}).get('columns') or {}
    sizes = dict(zip(table.get('ID') or (), table.get('Radius') or ()))
    bands = list(zip(table.get('RingInnerRadius') or (), table.get('RingOuterRadius') or ()))
    out, notes = [], []
    for r in (hand or {}).get('from') or ():
        rec = None
        if r.get('stat'):
            line = hand_lines(folder, [r['stat']]).get(r['stat']) or ''
            m = RE_LOOSE_NODE.fullmatch(line)
            radius = sizes.get(re.sub('[ -]', '', m.group(1))) if m else None
            if radius:
                rec = {'lines': [line], 'by': 'taken', 'radius': on_tree(radius, scale)}
        else:
            stats = {s['id']: s for mid in (r.get('mod'), r.get('ring')) for s in (mods.get(mid) or {}).get('stats') or ()}
            by = next((LOOSE_AT[sid] for sid in stats if sid in LOOSE_AT), None)
            radius, ring = (stats.get(RADIUS_STAT) or {}).get('min'), stats.get(RING_STAT)
            rings = [[n, *bands[n - 1]] for n in range(ring['min'], ring['max'] + 1) if 0 < n <= len(bands)] if ring else (
                [[0, 0, radius]] if radius and not r.get('ring') else [])
            if by == 'keystone' and radius:
                rec = {'unique': r['unique'], 'by': by, 'radius': on_tree(radius, scale)}
            elif by == 'socket' and rings:
                rec = {'unique': r['unique'], 'by': by, 'rings': [[n, on_tree(a, scale), on_tree(b, scale)] for n, a, b in rings]}
        if rec:
            out.append(rec)
        else:
            notes.append('узлы без пути: %s — с данными игры не сошлось, источника нет' % (r.get('unique') or r.get('stat')))
    return dict(hand or {}, **{'from': out}), notes


def ring_lines(every):
    """Строка каждого размера кольца самоцвета словами игры: {язык: [строка размера 1, 2, …]} — «Влияет только на пассивные умения
    внутри средне-большого кольца». every — описания игры на всех языках (parse_csd)."""
    for codes, by in every:
        if codes == (RING_STAT,):
            return {lang: [t for t, conds, _w in sorted((v for v in variants if v[1][0].isdigit()), key=lambda v: int(v[1][0]))]
                    for lang, variants in by.items()}
    return {}


def build_jewels(hand, items, mods, texts, formats, info, bound, notes=(), scale=1):
    """Самоцветы — то, что не помещается в общие части (базы и обычные свойства — в bases и mods):
      classes — классы предметов, к которым относятся строки части (Jewel);
      desecrated — очернённые свойства (раздел desecrated, на метках самоцветов): строки jewel_row и on — метки с весом;
      crafted — ремесленные свойства жидких эмоций (bind_emotions): строки jewel_row и emotion, base, set (normal — из
        обычного набора базы, crafted — само не выпадает нигде);
      corruption — зачарования осквернения (раздел misc, вид corrupted); upgraded — они же, усиленные сферой Югула
        (UPGRADED…: связки «сфера -> свойство» в выгрузке нет, свойство находится по имени), from — какое усилено (тот
        же род);
      radius — радиус утерянного в единицах дерева (scale — reach_scale): base — собственное свойство базы (RADIUS_STAT), sizes —
        свойства, что его увеличивают: [{mod, add — на сколько, step — строка «Улучшает радиус до …» (1 средний, 2 большой, 3 очень
        большой), set}];
      tools — средства из ручных правил: роль -> {name, drop — уровень зоны, с которого падает (таблица предметов игры)};
      catalysts — катализатор -> {tag — метка свойства, которую он усиливает (ручное правило), drop, mods — id свойств
        самоцветов с этой меткой: обычные и очернённые};
      rules — ручные правила (catalog/extra/jewels.json) как записаны, у каждого src (loose — уже с числами игры: loose_rules);
        notes — что не сошлось с данными игры.
    hand — ручные правила; info — jewel_info с обёртками (kinds); bound — bind_emotions; notes — замечания, найденные раньше."""
    by_stat = stat_index(texts)
    notes = list(notes)
    names = {b.get('name'): b for b in items.values() if isinstance(b, dict) and b.get('name') and b.get('release_state') != 'unreleased'}
    # classes — классы предметов, к которым относятся строки этой части (по ним копия предмета узнаёт свойство игры)
    out = {'classes': list(JEWEL_CLASSES), 'desecrated': [], 'crafted': [], 'corruption': [], 'upgraded': []}
    for mid, m in mods.items():
        gen, dom = m.get('generation_type'), m.get('domain')
        if dom == 'desecrated' and gen in ('prefix', 'suffix') and spawns_on(m, info['tags']):
            row = jewel_row(m, mid, texts, formats, by_stat, info['kinds'].get(mid))
            row['on'] = [[w['tag'], w['weight']] for w in m.get('spawn_weights') or [] if w.get('weight')]
            out['desecrated'].append(row)
        elif dom == 'misc' and gen == 'corrupted':
            out['corruption'].append(jewel_row(m, mid, texts, formats, by_stat))
    by_type = {r['type']: r['id'] for r in out['corruption']}
    for mid, m in mods.items():
        if mid.startswith(UPGRADED):
            row = jewel_row(m, mid, texts, formats, by_stat)
            row['from'] = by_type.get(m.get('type'))
            if not row['from']:
                notes.append('у усиленного зачарования %s нет зачарования осквернения того же рода' % mid)
            out['upgraded'].append(row)
    for r in bound:
        row = jewel_row(mods[r['mod']], r['mod'], texts, formats, by_stat, r.get('rad'))
        out['crafted'].append(dict({'emotion': r['emotion'], 'base': r['base'], 'set': r['set']}, **row))
        if r['emotion'] not in names:
            notes.append('эмоции «%s» нет в таблице предметов игры' % r['emotion'])
    for part in ('desecrated', 'crafted', 'corruption', 'upgraded'):
        for row in out[part]:
            if not row.get('lines'):
                notes.append('у свойства %s нет строки текста в данных игры' % row['id'])
    # радиус утерянного: собственное свойство базы и свойства, что его увеличивают (одна строка по ступени описания игры)
    base = sorted({s.get('min') for b in items.values() if gear_base(b) and b.get('item_class') in JEWEL_CLASSES
                   for mid in b.get('implicits') or () for s in (mods.get(mid) or {}).get('stats') or ()
                   if s.get('id') == RADIUS_STAT})
    sizes = []
    for mid, m in mods.items():
        st = {s['id']: s for s in m.get('stats') or ()}
        if m.get('domain') == 'misc' and m.get('generation_type') == 'prefix' and RADIUS_STAT in st:
            step = next((s.get('min') for sid, s in st.items() if sid != RADIUS_STAT), None)
            sizes.append({'mod': mid, 'add': on_tree(st[RADIUS_STAT].get('min') or 0, scale), 'step': step,
                          'set': 'normal' if spawns_on(m, info['radius']) else 'crafted'})
    out['radius'] = {'base': on_tree(base[0], scale) if len(base) == 1 else None, 'sizes': sorted(sizes, key=lambda s: (s['step'] or 0, s['mod']))}
    if len(base) != 1:
        notes.append('собственный радиус утерянных в данных игры не один: %s' % base)
    rules = dict(hand or {})
    if isinstance(rules.get('emotions'), dict):
        rules['emotions'] = {k: v for k, v in rules['emotions'].items() if k != 'rows'}      # строки — в crafted
    tools = {}
    for role, name in ((rules.get('tools') or {}).get('names') or {}).items():
        if name in names:
            tools[role] = {'name': name, 'drop': names[name].get('drop_level') or 1}
        else:
            notes.append('в правилах средство «%s», которого нет в таблице предметов игры' % name)
    out['tools'] = tools
    tagged = {}
    for mid, m in mods.items():
        if m.get('generation_type') in ('prefix', 'suffix') and m.get('domain') in ('misc', 'desecrated') and spawns_on(m, info['tags']):
            for t in m.get('implicit_tags') or ():
                tagged.setdefault(t, []).append(mid)
    cats = {}
    for name, tag in ((rules.get('catalysts') or {}).get('tags') or {}).items():
        if name not in names:
            notes.append('в правилах катализатор «%s», которого нет в таблице предметов игры' % name)
            continue
        if not tagged.get(tag):
            notes.append('метки «%s» (катализатор «%s») нет ни у одного свойства самоцветов' % (tag, name))
        cats[name] = {'tag': tag, 'drop': names[name].get('drop_level') or 1, 'mods': sorted(tagged.get(tag) or ())}
    out['catalysts'] = cats
    for key, rule in rules.items():
        if isinstance(rule, dict) and not rule.get('src') and key not in ('about',):
            notes.append('у правила «%s» нет src' % key)
    out['rules'] = rules
    out['notes'] = sorted(set(notes))
    return out


def weight_on(on, tags):
    """Вес свойства на базе с метками tags — как решает игра: первая метка из списка свойства (on — [[метка, вес]]),
    что есть у базы (то же правило, что planner/gamedata.fits); ни одной — 0."""
    have = set(tags or ())
    return next((w for t, w in on or () if t in have), 0)


def jewel_pages(bases, mods, catmods, jewels):
    """Страницы весов самоцветов для режима «Крафт» (кусок 3 работы «Самоцветы») — того же вида, что страницы классов
    poe2db (build_craft), по одной на базу самоцвета — простую (Рубин, Изумруд, Сапфир, Алмаз) и утерянную (Утерянный рубин …):
    ключ «Jewel_<база>», class Jewel, bases — для какой базы страница (craftplan.class_page).
      normal — обычные свойства семейств самоцветов («…|misc» части mods), что бывают на метках базы (weight_on); fams —
        группы свойства в данных игры; w — вес из данных игры. Весов poe2db у самоцветов нет (у всех 1 — отчёт куска 1),
        в выгрузке игры — 0 и 1: свойства вида равновероятны — допущение, решение автора 2026-12-07 («Да, с пометкой»):
        страница несёт equal — каждый шанс по её весам — «оценка»;
      desecrated — очернённые свойства самоцветов (часть jewels.desecrated) на метках базы, равными весами; fams — род
        свойства (у всех очернённых самоцветов одна группа игры: «одно очернённое на предмет» — правило места, а варианты
        раскрытия — разные свойства); reveal — 'desecrated': три варианта очернения («Сохранившийся череп») — из этой части,
        свойств «владык» у самоцветов нет;
      crafted — ремесленные свойства жидких эмоций на этой базе (jewels.crafted): emotion — эмоция, set; у Алмаза — свои
        строки эмоции, а у эмоции без своей строки — строки Рубина, Изумруда и Сапфира (правило jewels.rules.emotions.diamond:
        одна из трёх — случай); у Утерянного алмаза так же — строки утерянных;
      essence, perfect_essence — пусто: сущностей у самоцветов нет;
      slots — мест на сторону по редкости (jewels.rules.slots: синий 1 + 1, жёлтый 2 + 2 — правило класса вместо общего
        правила крафта slots; редкости, которой правило не называет, здесь нет).
    Свойство в обёртке радиуса («Малые пассивные умения в радиусе также дают…») несёт rad (small или notable), а его статы (st) — с
    той же обёрткой, что строки (radius_key): герою оно даёт число × узлы вокруг гнезда. Базы, которых обычным предметом не бывает
    (признак drop d — вневременной: только уникальные), страниц не получают. ({ключ: страница}, замечания)."""
    rules = (jewels or {}).get('rules') or {}
    raw = rules.get('slots') or {}
    slots, notes = {}, []
    for rarity in ('magic', 'rare'):
        sides = raw.get(rarity)
        if not isinstance(sides, dict):
            continue                    # редкости правило не называет — у страницы общее правило крафта (slots)
        if sides.get('prefix') != sides.get('suffix'):
            notes.append('у самоцвета мест префиксов и суффиксов %s разное число — страница его не держит' % rarity)
        slots[rarity] = min(sides.get('prefix') or 0, sides.get('suffix') or 0)
    def radius(b):
        # утерянный — база с собственным свойством радиуса (как jewel_info)
        return any(s.get('id') == RADIUS_STAT for mid in b.get('implicits') or () for s in (mods.get(mid) or {}).get('stats') or ())

    def row(r, fams, **more):
        # запись страницы из записи части jewels (очернённое, ремесленное)
        kind = r.get('rad')
        return dict({'id': r['id'], 'lvl': r.get('lvl') or 1, 'side': r['side'], 'fams': list(fams),
                     'st': [[radius_key(kind, x[0]) if kind else x[0], *x[1:]] for x in r.get('st') or ()],
                     'lines': list(r.get('lines') or ()), 'fmt': list(r.get('fmt') or ())}, **more, **({'rad': kind} if kind else {}))
    by_kind = {}
    for r in (jewels or {}).get('crafted') or ():
        by_kind.setdefault(r.get('base'), []).append(r)
    # метки вида: те, по которым свойства самоцветов бывают (вес больше нуля)
    carry = {t for fkey, fam in catmods.items() if fkey.endswith('|misc') for m in fam.get('mods') or ()
             for t, w in m.get('on') or () if w}
    out = {}
    for lost in (False, True):
        same = [b for b in bases.values() if b.get('class') in JEWEL_CLASSES and radius(b) == lost and b.get('drop') != 'd']
        # общие метки — у всех баз (у утерянных radius_jewel), своя — одна у простого вида, у Алмаза — все
        marks = [set(b.get('tags') or ()) & carry for b in same]
        shared = set.intersection(*marks) if len(marks) > 1 else set()
        kinds = [b['name'] for b, t in zip(same, marks) if len(t - shared) == 1]
        for b, own_tags in zip(same, marks):
            tags = b.get('tags') or ()
            normal = []
            for fkey, fam in catmods.items():
                if not fkey.endswith('|misc'):
                    continue
                for m in fam.get('mods') or ():
                    w = weight_on(m.get('on'), tags)
                    if w <= 0:
                        continue
                    src = mods.get(m['id']) or {}
                    normal.append(dict({'id': m['id'], 'lvl': m.get('level') or 1, 'side': 'P' if fam['gen'] == 'prefix' else 'S',
                                        'fams': list(src.get('groups') or [fam.get('type')]),
                                        'st': [[s, v[0], v[1]] for s, v in zip(fam['stats'], m.get('vals') or ())],
                                        'lines': list(fam.get('lines') or ()), 'fmt': list(fam.get('fmt') or ()), 'w': w},
                                       **({'rad': fam['rad']} if fam.get('rad') else {})))
            des = [row(r, [r.get('type') or r['id']], w=weight_on(r.get('on'), tags), name=r.get('name'))
                   for r in (jewels or {}).get('desecrated') or () if weight_on(r.get('on'), tags) > 0 and r.get('side') in ('P', 'S')]
            rows = list(by_kind.get(b['name']) or ())
            if len(own_tags - shared) > 1:
                # Алмаз: эмоция без своей строки — строка одного из трёх видов (правило jewels.rules.emotions.diamond)
                own = {r['emotion'] for r in rows}
                rows += [r for k in kinds for r in by_kind.get(k) or () if r['emotion'] not in own]
            crafted = [row(r, (mods.get(r['id']) or {}).get('groups') or [r.get('type') or r['id']], emotion=r['emotion'],
                           set=r.get('set'), kind=r.get('base')) for r in rows if r.get('side') in ('P', 'S')]
            out['Jewel_%s' % b['name'].replace(' ', '_')] = {
                'class': b['class'], 'attr': None, 'bases': [b['name']], 'equal': True, 'reveal': 'desecrated',
                'slots': dict(slots), 'normal': normal, 'essence': [], 'perfect_essence': [], 'desecrated': des,
                'crafted': crafted}
    return out, notes


# --- флаконы и обереги ---------------------------------------------------------------------------------------------
# Свои числа базы (восстановление, время, заряды, что даёт оберег) — из таблиц игры Flasks, ComponentCharges,
# UtilityFlaskBuffs, BuffDefinitions (catalog/dat_items.py кладёт их в base_items.json полями выгрузки repoe-fork); когда
# оберег срабатывает — его собственное свойство (CharmImplicit…, часть implicits). Свойства раздела flask игра даёт только
# базам этого раздела, а вес у суффиксов флаконов стоит на метке default — её носит всё снаряжение. Поэтому у каждой ступени
# семейства флакона поле need — метки, без которых база её не получает (gamedata.fits): метки, общие всем базам флаконов и
# оберегов и чужие всем прочим базам каталога (в 1.0 — flask). Свойства без веса появления (устаревшие суффиксы-
# иммунитеты) в семейства не идут — они в части flasks (legacy): по ним копию старого предмета ещё можно прочитать.
FLASK_PROPS = (('life_per_use', 'life'), ('mana_per_use', 'mana'), ('charges_max', 'charges'), ('charges_per_use', 'use'))
CHARM_SLOT_STATS = ('local_charm_slots', 'num_charm_slots', 'local_additional_charm_slots')


def flask_base(b):
    """Свои числа флакона или оберега из записи base_items.json (properties и grants_buff, catalog/dat_items.py): {life —
    восстановление здоровья за глоток или mana — маны, secs — за сколько секунд флакон восстанавливает (у оберега — сколько
    секунд длится; в таблице игры — десятые доли секунды), charges — зарядов всего, use — расход за глоток; у оберега buff —
    что он даёт: {id — действие игры, stats — {свойство игры: число}, flags — свойства-признаки без числа}}. Не флакон или
    чисел нет (выгрузка без них) — None."""
    p = b.get('properties') or {}
    if b.get('item_class') not in FLASK_CLASSES or p.get('charges_max') is None:
        return None
    rec = {name: p[key] for key, name in FLASK_PROPS if p.get(key)}
    if isinstance(p.get('duration'), (int, float)) and p['duration']:
        secs = p['duration'] / 10
        rec['secs'] = int(secs) if secs == int(secs) else secs
    buff = b.get('grants_buff')
    if isinstance(buff, dict) and buff.get('id'):
        rec['buff'] = {'id': buff['id'], 'stats': dict(buff.get('stats') or {}), 'flags': list(buff.get('flags') or ())}
    return rec


def flask_info(items):
    """Что сборщик знает о флаконах и оберегах из данных игры: {need — метки, которые есть у каждой базы флаконов и
    оберегов и нет ни у одной другой базы каталога (свойство раздела flask на прочих базах не бывает), bases — сколько баз,
    notes}. Таких меток нет — need пуст: семейства флаконов тогда в mods не идут (их суффиксы с весом на default легли бы на
    любое снаряжение), а замечание это говорит."""
    mine, other, n = None, set(), 0
    for b in items.values():
        if not gear_base(b):
            continue
        tags = set(b.get('tags') or ())
        if b.get('domain') == FLASK_DOMAIN and b.get('item_class') in FLASK_CLASSES:
            mine = tags if mine is None else mine & tags
            n += 1
        else:
            other |= tags
    need = sorted((mine or set()) - other)
    notes = [] if need or not n else [
        'у баз флаконов и оберегов нет общей метки, которой нет у прочих баз: свойства флаконов в семейства не взяты']
    return {'need': need, 'bases': n, 'notes': notes}


def flask_families(mods, texts, formats, info):
    """Семейства свойств флаконов и оберегов — того же вида, что у вещей (build_mods): префиксы и суффиксы раздела flask с
    весом появления. Ключ — род, место, свойства и раздел («…|flask»); у каждой ступени need — метки базы (flask_info), без
    которых ступени на базе нет (gamedata.fits); у семейства local — его строки меняют сам предмет (gamedata.affix_lines)."""
    by_stat = stat_index(texts)
    fams = {}
    for mid, m in mods.items():
        if m.get('domain') != FLASK_DOMAIN or m.get('generation_type') not in ('prefix', 'suffix') or m.get('is_essence_only'):
            continue
        on = [[w['tag'], w['weight']] for w in m.get('spawn_weights') or []]
        if not any(w for _, w in on):
            continue                      # сам по себе не выпадает нигде (устаревшие суффиксы — часть flasks, legacy)
        stats = [s['id'] for s in m.get('stats') or []]
        key = '%s|%s|%s|%s' % (m.get('type'), m['generation_type'], ' '.join(stats), FLASK_DOMAIN)
        if key not in fams:
            lines = text_lines(stats, texts, by_stat)
            # local — строки меняют сам флакон (восстановление, время, заряды, оборона оберега): их числа — числа предмета
            # (planner/flasks.py), а не стат героя; в «свойства игры» редактора (gamedata.affix_lines) они не идут
            fams[key] = {'type': m.get('type'), 'gen': m['generation_type'], 'stats': stats, 'lines': lines,
                         'fmt': [(formats or {}).get(k, '#') for k in lines or []], 'local': True, 'mods': []}
        fams[key]['mods'].append({'id': mid, 'name': m.get('name'), 'level': m.get('required_level'),
                                  'vals': [said_span(s) for s in m.get('stats') or []], 'on': on,
                                  'need': list(info['need'])})
    for fam in fams.values():
        fam['mods'].sort(key=lambda x: (x['level'], x['vals']))
    return fams


def coin_info(items):
    """Что сборщик знает о монетах Просперо из данных игры: {domain — номер раздела игры у баз монеты, need — [метка раздела]
    (coin_tag), bases — сколько баз, notes}. Баз нет (данные 0.5) — None; у баз разные разделы — need пуст, семейства монет
    в mods не идут, замечание это говорит."""
    doms = sorted({str(b.get('domain')) for b in items.values() if gear_base(b) and b.get('item_class') in COIN_CLASSES})
    if not doms:
        return None
    if len(doms) > 1:
        return {'domain': None, 'need': [], 'bases': 0,
                'notes': ['у баз монет Просперо разные разделы игры (%s): свойства монет в семейства не взяты' % ', '.join(doms)]}
    n = sum(1 for b in items.values() if gear_base(b) and b.get('item_class') in COIN_CLASSES)
    return {'domain': doms[0], 'need': [coin_tag(doms[0])], 'bases': n, 'notes': []}


def coin_families(mods, texts, formats, info):
    """Семейства свойств монет Просперо — того же вида, что у вещей (build_mods): префиксы и суффиксы раздела игры монеты с
    весом появления. Ключ — род, место, свойства и раздел («…|40»); у ступени need — метка раздела (её носят только базы
    монеты: gamedata.fits) и level — уровень предмета, с которого ступень бывает: spawn_level (Mods.SpawnLevel_Override,
    catalog/dat_mods.py), когда он есть, иначе required_level (у монет он 1 у всех: так игра 1.0.0.5 держит вторую ступень
    всех префиксов и 18 суффиксов не ниже 65–79). Свойство без веса появления (32 у 1.0.0.5: 28 «пустых»
    dummy_stat_display_nothing и 4 других) — не выпадает и не идёт."""
    by_stat = stat_index(texts)
    dom = info['domain']
    fams = {}
    for mid, m in mods.items():
        if str(m.get('domain')) != dom or m.get('generation_type') not in ('prefix', 'suffix'):
            continue
        on = [[w['tag'], w['weight']] for w in m.get('spawn_weights') or []]
        if not any(w for _, w in on):
            continue
        stats = [s['id'] for s in m.get('stats') or []]
        key = '%s|%s|%s|%s' % (m.get('type'), m['generation_type'], ' '.join(stats), dom)
        if key not in fams:
            lines = text_lines(stats, texts, by_stat)
            fams[key] = {'type': m.get('type'), 'gen': m['generation_type'], 'stats': stats, 'lines': lines,
                         'fmt': [(formats or {}).get(k, '#') for k in lines or []], 'mods': []}
        level = max(m.get('required_level') or 0, m.get('spawn_level') or 0)
        fams[key]['mods'].append({'id': mid, 'name': m.get('name'), 'level': level,
                                  'vals': [said_span(s) for s in m.get('stats') or []], 'on': on,
                                  'need': list(info['need'])})
    for fam in fams.values():
        fam['mods'].sort(key=lambda x: (x['level'], x['vals']))
    return fams


RE_COIN_NAME = re.compile(r'^\s*-\s*')


def build_coins(folder, fams, info):
    """Часть coins — монеты Просперо Убийцы (узел восхождения, с которым их надевают, и сколько ячеек он даёт, — правило
    coinCells в rules: catalog/extra/game.json, с источником):
      names  — {ключ семейства суффикса: {язык: имя}}: имя монеты в игре — имя её суффикса («Prospero's Coin - Harmony
               Within»; dat/Mods.Name, «- » в начале снят); языка нет в таблице — английское (клиент пишет английское);
      bosses — [{id — последнее слово MonsterVarieties.Id (как боссы в areas), flag — номер флага задания}] по порядку
               dat/AssassinCoinQuests: с какого босса падает монета (флаг у каждого свой, у Экбаба и Иктаба — общий).
    С какого уровня предмета бывает ступень — в семействах mods (level). Нет баз монет — None. Нет таблиц — без имён на
    языках (английские из mods) и без боссов, замечание это говорит."""
    if not info or not info.get('domain'):
        return None
    dom = info['domain']
    mine = {k: f for k, f in (fams or {}).items() if k.endswith('|' + dom)}
    notes = list(info.get('notes') or ())
    names = {}
    tab = read_dat(folder, 'Mods')
    ids = dat_column(tab, 'Id', 'en') if tab and 'Id' in tab['columns'] and 'Name' in tab['columns'] else None
    col = tab['columns']['Name'] if ids else None
    # языки, у которых имена свои (у остальных клиент пишет английские: catalog/dat_pack.py такие языки отбрасывает)
    langs = sorted(set(col) | {'en'}) if isinstance(col, dict) else ['en']
    row = {mid: i for i, mid in enumerate(ids or ())}
    for key, fam in mine.items():
        if fam['gen'] != 'suffix':
            continue
        first = fam['mods'][0]
        en = RE_COIN_NAME.sub('', first.get('name') or '').strip()
        if not en:
            continue
        by = {'en': en}
        if ids and first['id'] in row:
            i = row[first['id']]
            for lang in langs:
                col = dat_column(tab, 'Name', lang)
                v = col[i] if col and i < len(col) else None
                v = RE_COIN_NAME.sub('', v).strip() if isinstance(v, str) else ''
                by[lang] = v or en
        names[key] = by
    if not ids:
        notes.append('таблицы dat/Mods (Id, Name) нет: имена монет — английские')
    bosses = []
    quests, varieties = read_dat(folder, 'AssassinCoinQuests'), read_dat(folder, 'MonsterVarieties')
    if quests and varieties and 'MonsterVariety' in quests['columns'] and 'Id' in varieties['columns']:
        mv = dat_column(varieties, 'Id', 'en')
        flags = dat_column(quests, 'QuestFlag', 'en') if 'QuestFlag' in quests['columns'] else None
        for i, r in enumerate(dat_column(quests, 'MonsterVariety', 'en') or ()):
            if isinstance(r, int) and not isinstance(r, bool) and 0 <= r < len(mv) and isinstance(mv[r], str):
                bosses.append({'id': mv[r].rsplit('/', 1)[-1], 'flag': flags[i] if flags and i < len(flags) else None})
    else:
        notes.append('таблицы dat/AssassinCoinQuests нет: с каких боссов падает монета — не известно')
    return {'domain': dom, 'names': names, 'bosses': bosses, 'notes': notes}


def charm_slots(mods, augments, nodes, folder=None):
    """Откуда у героя ячейки оберегов — таблица ИСТОЧНИКОВ (считает их число задание 2): (таблица, замечания).
    mods — свойства игры (mods.json, все разделы) со статами ячеек (CHARM_SLOT_STATS): {id: {stat, domain, gen, level,
           vals, on — метки с весом появления (пусто — сами не выпадают), type}}: неявное пояса (local_charm_slots),
           суффикс пояса (local_additional_charm_slots), свойства уникальных, суффикс пояса лиги, свойство монеты
           (num_charm_slots — ячейки героя, не предмета);
    augments — вставки (часть augments каталога): {вставка: {category — куда вставляют, vals}} — руна в оружие, идол в
           доспех;
    nodes — узлы дерева из ручной таблицы (catalog/extra/flasks.json, slotNodes; в таблицах источников каталога статов
           узлов нет): как есть, и есть ли такой узел в таблице игры (dat/PassiveSkills: Id и PassiveSkillGraphId) —
           нет — замечание."""
    notes = []
    out = {'stats': list(CHARM_SLOT_STATS), 'mods': {}, 'augments': {}, 'nodes': []}
    for mid, m in mods.items():
        ids = [s.get('id') for s in m.get('stats') or ()]
        hit = [s for s in ids if s in CHARM_SLOT_STATS]
        if not hit:
            continue
        j = ids.index(hit[0])
        st = (m.get('stats') or [])[j]
        out['mods'][mid] = {'stat': hit[0], 'domain': m.get('domain'), 'gen': m.get('generation_type'),
                            'level': m.get('required_level'), 'vals': [st.get('min'), st.get('max')],
                            'on': [[w['tag'], w['weight']] for w in m.get('spawn_weights') or [] if w.get('weight')],
                            'type': m.get('type')}
    for aid, a in sorted((augments or {}).items()):
        for category, body in (a.get('on') or {}).items():
            stats = body.get('stats') or []
            if any(s in CHARM_SLOT_STATS for s in stats):
                j = next(i for i, s in enumerate(stats) if s in CHARM_SLOT_STATS)
                vals = body.get('vals')
                out['augments'][aid] = {'name': a.get('name'), 'category': category, 'stat': stats[j],
                                        'vals': vals[j] if isinstance(vals, list) and len(vals) == len(stats) else None}
    tab = read_dat(folder, 'PassiveSkills') if folder else None
    known = {}
    if tab:
        known = dict(zip(dat_column(tab, 'Id', 'en'), dat_column(tab, 'PassiveSkillGraphId', 'en')))
    for n in nodes or ():
        if not isinstance(n, dict) or not n.get('id'):
            continue
        rec = dict(n)
        if tab and known.get(n['id']) != n.get('graph'):
            notes.append('узла дерева %s (%s) с номером %s в таблице игры PassiveSkills нет — ячейки оберегов от узлов сверить '
                         'заново (catalog/extra/flasks.json, slotNodes)' % (n['id'], n.get('name'), n.get('graph')))
        out['nodes'].append(rec)
    return out, notes


FLASK_RULE_KEYS = ('rarities', 'affixes', 'quality', 'qualityFlask', 'qualityCharm', 'charmSlotsMax', 'sameCharm',
                   'corrupt', 'weights')


def build_flasks(hand, items, mods, texts, info, augments, folder=None):
    """Часть flasks — то о флаконах и оберегах, чего нет в общих частях (bases, mods, implicits):
      classes — классы игры (FLASK_CLASSES), need — метки базы, без которых свойства раздела flask не бывают (flask_info);
      unique  — свойства уникальных флаконов и оберегов (раздел flask, вид unique): {id: {stats, vals, lines}} — по ним
                строки уникального читаются на любом языке клиента (какому уникальному какое свойство — в данных нет);
      legacy  — префиксы и суффиксы раздела flask без веса появления (сами не выпадают): {id: {gen, type, name, level, stats,
                vals, lines}} — в крафт не идут;
      mute    — id тех из них, у кого строки текста нет (на предмете не видны: служебный стат, число 0) — справка;
      slots   — откуда ячейки оберегов (charm_slots);
      rules   — ручные правила класса с источником у каждого (catalog/extra/flasks.json: rules) — как есть;
      notes   — замечания сборки (правило без источника, узел дерева, которого нет в игре, …).
    Нет баз флаконов — {}."""
    if not info.get('bases'):
        return {}
    by_stat = stat_index(texts)
    notes = list(info.get('notes') or ())
    unique, legacy = {}, {}
    # собственные свойства баз (когда срабатывает оберег) в данных игры — того же вида unique, но они — часть implicits
    own = {mid for b in items.values() if gear_base(b) and b.get('domain') == FLASK_DOMAIN for mid in b.get('implicits') or ()}
    for mid, m in mods.items():
        if m.get('domain') != FLASK_DOMAIN or mid in own:
            continue
        ids = [s['id'] for s in m.get('stats') or []]
        vals = [[s.get('min'), s.get('max')] for s in m.get('stats') or []]
        told = [said_span(s) for s in m.get('stats') or []]
        if m.get('generation_type') == 'unique':
            unique[mid] = {'stats': ids, 'vals': told, 'lines': shown_lines(ids, texts, by_stat, vals)}
        elif m.get('generation_type') in ('prefix', 'suffix') and not any(
                w.get('weight') for w in m.get('spawn_weights') or ()):
            legacy[mid] = {'gen': m['generation_type'], 'type': m.get('type'), 'name': m.get('name'),
                           'level': m.get('required_level'), 'stats': ids, 'vals': told,
                           'lines': shown_lines(ids, texts, by_stat, vals)}
    # свойства без строки текста (на предмете их не видно: служебные dummy_stat_display_nothing, число 0) — справка, не
    # замечание: так их пишет сама игра
    mute = sorted(k for k, r in list(unique.items()) + list(legacy.items()) if not r['lines'])
    rules = dict((hand or {}).get('rules') or {})
    for key in FLASK_RULE_KEYS:
        rule = rules.get(key)
        if not isinstance(rule, dict) or not rule.get('src'):
            notes.append('ручное правило флаконов «%s» без источника (src) или его нет — catalog/extra/flasks.json' % key)
    slots, more = charm_slots(mods, augments, (hand or {}).get('slotNodes'), folder)
    return {'classes': list(FLASK_CLASSES), 'need': list(info.get('need') or ()), 'unique': unique, 'legacy': legacy,
            'mute': mute, 'slots': slots, 'rules': rules, 'notes': sorted(set(notes + more))}


RE_WAYSTONE = re.compile(r'^Waystone \(Tier (\d+)\)$')
MAP_AREA = 64                 # уровень зоны карты — 64 + тир путевого камня (тир 1 — зона 65, тир 16 — 80)
# Чем игра платит за аффикс путевого камня: свойства без текста, их сумма печатается над аффиксами.
WAY_PAY = {
    'map_map_item_drop_chance_+%_final_from_map': 'drop',            # шанс выпадения путевого камня
    'map_item_drop_rarity_+%_final_from_map': 'rarity',              # редкость предметов
    'map_pack_size_+%_final_from_map': 'pack',                       # размер групп монстров
    'map_number_of_magic_and_rare_packs_+%_final_and_rare_monster_modifiers_chance_+%_final_from_map': 'monsters',
    'map_monster_potency_+%_final_from_map': 'power',                # эффективность монстров
}


def build_waystones(items, mods, texts, formats=None):
    """Путевые камни: тиры и аффиксы по семействам.

    tiers: тир -> name (английское имя базы), area (уровень зоны карты) и band — метка силы аффиксов:
    у камня тира 1–5 они слабые (map_key_low), дальше map_key_medium, map_key_high, map_key_highest.
    mods: семейство (имя в игре: MapPlayerMaximumResists) -> gen, stats — свойства, видимые строкой,
    lines — ключи их строк в слое языка, fmt — вид числа, pay — чем игра платит за аффикс (drop — шанс
    путевого камня — и одно из rarity, pack, monsters, power), bands — числа видимых свойств для каждой
    метки силы; у аффикса одной силы на все тиры (проклятие) метка — any.
    """
    by_stat = {}
    for key in texts:
        for s in key.split():
            by_stat.setdefault(s, []).append(key)
    tiers = {}
    for b in items.values():
        m = RE_WAYSTONE.match(b.get('name') or '')
        band = next((t for t in b.get('tags') or [] if t.startswith('map_key_')), None)
        if m and band and b.get('domain') == 'area':
            tiers[m.group(1)] = {'name': b['name'], 'area': MAP_AREA + int(m.group(1)), 'band': band}
    fams = {}
    for m in mods.values():
        if m.get('domain') != 'area' or m.get('generation_type') not in ('prefix', 'suffix'):
            continue
        on = [w['tag'] for w in m.get('spawn_weights') or [] if w['weight']]
        if not on:
            continue                      # сам по себе на камне не появляется
        ids = [s['id'] for s in m.get('stats') or []]
        # видимые свойства — те, у которых есть строка текста; остальные — плата или служебные
        lines, seen = [], []
        for s in ids:
            if s in seen:
                continue
            fit = [k for k in by_stat.get(s, []) if set(k.split()) <= set(ids)]
            if fit:
                key = max(fit, key=lambda k: len(k.split()))
                lines.append(key)
                seen.extend(key.split())
        fam = fams.setdefault(m.get('type'), {
            'gen': m['generation_type'], 'stats': seen, 'lines': lines,
            'fmt': [(formats or {}).get(k, '#') for k in lines],
            'pay': {WAY_PAY[s['id']]: s.get('min') for s in m.get('stats') or [] if s['id'] in WAY_PAY},
            'bands': {}})
        vals = {s['id']: said_span(s) for s in m.get('stats') or []}
        band = next((t for t in on if t.startswith('map_key_')), 'any')
        fam['bands'][band] = [vals[s] for s in fam['stats'] if s in vals]
    return {'tiers': tiers, 'mods': fams}


def build_lang(items_text, stats_text, texts):
    """Слой языка: название базы по её английскому имени и написания строки свойства (с # вместо чисел)
    по ключу таблицы текстов. Таблицы Exiled Exchange 2 связывают язык с английским написанием, а
    английское написание со свойствами игры связывает таблица текстов самой игры (texts)."""
    bases, gems, local, negated, granted, own = {}, {}, {}, set(), [], {}
    for line in items_text.split('\n'):
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get('refName') and row.get('name'):
            if row.get('namespace') == 'ITEM':
                bases[row['refName']] = row['name']
            elif row.get('namespace') == 'GEM':
                gems[row['refName']] = row['name']
    for row in ee2_stats(stats_text):
        ref = shape(row.get('ref'))
        if row.get('ref') == ANOINT_REF:
            granted = row.get('matchers') or []
        for m in row.get('matchers') or []:
            if m.get('string') and shape(m['string']) not in local.setdefault(ref, []):
                local[ref].append(shape(m['string']))
            if m.get('string') and row.get('id') and shape(m['string']) not in own.setdefault((ref, row['id']), []):
                own[(ref, row['id'])].append(shape(m['string']))
            if m.get('string') and m.get('negate'):
                negated.add(shape(m['string']))
    stats, less = {}, {}
    for key, shapes in texts.items():
        found = [s for en in shapes for s in local.get(en, [])]
        if found:
            # У двух свойств бывает одна английская строка и разные строки на другом языке: в 1.0 «Has # Charm Slot» —
            # и свойство пояса («Имеет # ячейки для оберегов»), и прибавка ячеек («# к ячейкам для оберегов»). Написания
            # записи самого свойства (id записи — свойство ключа) идут первыми: первым написанием программа пишет строку.
            mine = []
            for en in shapes:
                for part in key.split():
                    mine += [s for s in own.get((en, part), []) if s not in mine]
            if mine:
                found = mine + [s for s in found if s not in mine]
            stats[key] = found
            # написания «наоборот» («#% снижение скорости…»): число в такой строке идёт со знаком минус
            minus = [s for s in found if s in negated]
            if minus:
                less[key] = minus
    return {'bases': bases, 'gems': gems, 'stats': stats, 'less': less, 'anoint': build_anoint(granted)}


# Строка предмета, которая даёт узел дерева (зачарование амулета жидкими эмоциями, «Allocates Dominion»):
# в таблице Exiled Exchange 2 у неё по написанию на каждый узел, число — номер узла в данных игры (skill).
ANOINT_REF = 'Allocates #'


def build_anoint(matchers):
    """Узел дерева по строке предмета на этом языке: {line: «Активирует {0}», nodes: {номер узла: название}}.
    Начало и конец строки — общие у всех написаний (по-русски «Активирует »); между ними — название узла."""
    rows = [(m['value'], m['string']) for m in matchers
            if isinstance(m, dict) and isinstance(m.get('value'), int) and isinstance(m.get('string'), str)]
    if not rows:
        return {}
    texts = [s for _, s in rows]
    head = os.path.commonprefix(texts)
    head = head[:head.rfind(' ') + 1] if ' ' in head else ''
    tail = os.path.commonprefix([s[::-1] for s in texts])[::-1]
    tail = tail[tail.find(' '):] if ' ' in tail else ''
    cut = lambda s: s[len(head):len(s) - len(tail)].strip()
    return {'line': head + '{0}' + tail, 'nodes': {str(v): cut(s) for v, s in rows if cut(s)}}


RE_EMOTION = re.compile(r'/(?:Endgame)?DistilledEmotion\d+$')


def build_emotions(items):
    """Жидкие эмоции (Liquid Emotions, ими зачаровывают амулет): английское название -> уровень зоны, с которого
    эмоция падает (drop_level данных игры). Узнаются по id предмета: …/DistilledEmotionN, …/EndgameDistilledEmotionN."""
    return {b['name']: b.get('drop_level') or 1 for k, b in items.items()
            if isinstance(b, dict) and b.get('name') and RE_EMOTION.search(k)}


def build_class_names(classes, bases):
    """Класс предмета -> его название в таблице классов игры («Shield» -> «Shields»): так класс пишут фильтры
    предметов (условие Class) и так его называет английский клиент. Только классы, базы которых есть в каталоге."""
    mine = {b.get('class') for b in bases.values()}
    return {cid: rec['name'].strip() for cid, rec in sorted(classes.items())
            if cid in mine and isinstance(rec, dict) and isinstance(rec.get('name'), str) and rec['name'].strip()}


HAND_TAGS = ('onehand', 'twohand', 'shield', 'focus', 'quiver')       # метки баз: предмет держат в руках
HAND_CSD = ('passive_skill_stat_descriptions.csd.gz', 'stat_descriptions.csd.gz')


def hand_texts(folder, stats, files=HAND_CSD):
    """Описание свойства по-английски, без разметки, по строкам: {код свойства: [строка, …]} — сначала описание узла дерева
    (passive_skill_stat_descriptions), потом общее. files — откуда брать: одно общее (HAND_CSD[1:]) — как свойство пишет
    предмет: ключевой узел там — одно название («Giant's Blood»)."""
    import gzip
    out = {}
    for name in files:
        path = Path(folder) / 'dat' / name if folder else None
        if not path or not path.is_file():
            continue
        text = gzip.decompress(path.read_bytes()).decode('utf-16')
        for sid in stats:
            if sid in out:
                continue
            m = re.search(r'description\r?\n\t1 ' + re.escape(sid) + r'\r?\n\t\d+\r?\n\t\t[^"\r\n]*"([^"\r\n]*)"', text)
            if m:
                out[sid] = [' '.join(unmark(line).split()) for line in m.group(1).split('\\n')]
    return out


def hand_lines(folder, stats, files=HAND_CSD):
    """Первая строка описания свойства (hand_texts): {код свойства: строка}. По ней узнаётся узел дерева, который даёт
    исключение рук («You can equip a Focus while wielding a Staff»)."""
    return {sid: said[0] for sid, said in hand_texts(folder, stats, files).items()}


def banned_skills(ban, gems, skills):
    """Умения, которые выключает строка предмета (правило bans исключения таблицы рук: «Не может использовать атаки снарядами»):
    {английское имя: [классы оружия, с которым оно бьёт]} — пусто: оружия не спрашивает. ban.types — метки игры, которые у такого умения есть
    все (ActiveSkillTypes; меток камня мало: у «Клича предков» есть и «снаряд»). Судят главное умение камня, а у патронов арбалета — выстрел, который
    они заряжают. Умение, что срабатывает само (Triggered), герой и так не «использует»: действует ли на него запрет, данные не говорят."""
    out, want = {}, set(ban.get('types') or ())
    for g in (gems or {}).values():
        if not want or g.get('type') == 'support':
            continue
        acts = [((skills or {}).get(sid) or {}).get('active_skill') or {} for sid in g.get('skills') or ()]
        if acts and 'CrossbowAmmoSkill' in (acts[0].get('types') or ()):
            acts = acts[1:]
        types = set(acts[0].get('types') or ()) if acts else set()
        if want <= types and 'Triggered' not in types:
            out[g['name']] = sorted({*out.get(g['name'], ()), *(acts[0].get('weapons') or ())})
    return {name: out[name] for name in sorted(out)}


def build_hands(rules, bases, mods=None, folder=None, gems=None, skills=None):
    """Правила рук (catalog/extra/hands.json) вместе с тем, что игра знает сама (planner/hands.py их читает).
    У класса — его запись из правил и two: двуручный (метка twohand у всех баз класса). held — классы, которые держат в
    руках (у всех баз класса метка руки: onehand, twohand, shield, focus, quiver); missing — такие классы без правила
    (новый класс игры: проверка каталога его называет); у исключения — mods (моды игры с его свойствами) и lines (строка
    описания его свойств по-английски, по которой узнаётся узел дерева, который его даёт: первая, а у исключения с полем
    says — названная им: «Triple Attribute requirements of Martial Weapons»), у запрета умений (bans) — skills: какие умения он
    выключает (banned_skills); notes — что в правилах не сошлось с данными игры. Правил нет — {}."""
    if not rules or not rules.get('classes'):
        return {}
    by = {}
    for b in (bases or {}).values():
        if isinstance(b, dict) and b.get('class'):
            by.setdefault(b['class'], []).append(set(b.get('tags') or ()))
    held = sorted(c for c, sets in by.items() if all(s & set(HAND_TAGS) for s in sets))
    known = rules['classes']
    notes, classes = [], {}
    for cls, r in known.items():
        rec = dict(r)
        sets = by.get(cls)
        if not sets:
            notes.append('класса «%s» нет в данных игры' % cls)
        else:
            rec['two'] = all('twohand' in s for s in sets)
            if r.get('pair') and not all(r['pair'] in s for s in sets):
                notes.append('у класса «%s» не у всех баз метка вида «%s»' % (cls, r['pair']))
        for c in r.get('with') or ():
            if c not in known:
                notes.append('у класса «%s» во второй руке класс без правила «%s»' % (cls, c))
        if not r.get('src'):
            notes.append('у правила класса «%s» нет src' % cls)
        classes[cls] = rec
    stats = {s for e in rules.get('exceptions') or () for s in e.get('stats') or ()}
    texts = hand_texts(folder, stats)
    tags = {t for sets in by.values() for s in sets for t in s}
    exceptions = []
    for e in rules.get('exceptions') or ():
        rec = dict(e)
        mine = set(e.get('stats') or ())
        rec['mods'] = sorted(k for k, m in (mods or {}).items()
                             if isinstance(m, dict) and mine & {s.get('id') for s in m.get('stats') or ()})
        says = e.get('says')
        rec['lines'] = sorted({says} & {x for s in mine for x in texts.get(s) or ()} if says
                              else {texts[s][0] for s in mine if texts.get(s)})
        for c in list(e.get('classes') or ()) + [e.get('main'), e.get('off')]:
            if c and c not in known:
                notes.append('исключение «%s»: класса «%s» нет в правилах' % (e.get('id'), c))
        # правило о другом месте: его классы — среди баз игры, метка — у какой-нибудь из них
        for c in [e.get('closes')] + list(e.get('mixes') or ()):
            if c and c not in by:
                notes.append('исключение «%s»: класса «%s» нет в данных игры' % (e.get('id'), c))
        tag = (e.get('needs') or {}).get('tag')
        if tag and tag not in tags:
            notes.append('исключение «%s»: метки «%s» нет ни у одной базы' % (e.get('id'), tag))
        if e.get('bans'):
            rec['bans'] = dict(e['bans'], skills=banned_skills(e['bans'], gems, skills))
            if not rec['bans']['skills']:
                notes.append('исключение «%s»: умений с метками %s нет в данных игры' % (e.get('id'), ', '.join(e['bans'].get('types') or ())))
        if not rec['lines']:
            notes.append('исключение «%s»: %s нет в данных игры' % (e.get('id'), 'строки «%s»' % says if says else 'описания свойств'))
        exceptions.append(rec)
    return dict(rules, classes=classes, exceptions=exceptions, held=held,
                missing=[c for c in held if c not in known], notes=sorted(set(notes)))


def add_unique_hands(uniques, digest, hands, folder=None):
    """Уникальные, которые сами меняют правило рук («Несущий дождь», «Древохваты» — «Кровь гиганта»): uniques[имя].hands =
    [id исключений] — по строке карточки, какой игра пишет свойство исключения на предмете (выжимка: rules), и те, что
    исключение назвало само (may: свойство у предмета бывает, а карточка показывает другое; has: оно у него всегда, а в карточке его нет).
    Уникальный — тем же правилом,
    что умения (add_unique_grants: по имени, иначе по рисунку). Ответ — карточки с таким свойством, чей уникальный не
    нашёлся. Таблица меняется на месте."""
    exs = (hands or {}).get('exceptions') or ()
    said = hand_lines(folder, {s for e in exs for s in e.get('stats') or ()}, HAND_CSD[1:])
    ids = {}
    for e in exs:
        for line in {*(e.get('lines') or ()), *(said[s] for s in e.get('stats') or () if s in said)}:
            ids.setdefault(line, set()).add(e['id'])
    cards = (digest or {}).get('cards') or {}
    by_art = {(u.get('art') or '').lower(): name for name, u in uniques.items() if u.get('art')}
    lost, may = [], {}
    for e in exs:
        for name in (*(e.get('may') or ()), *(e.get('has') or ())):
            may.setdefault(name, set()).add(e['id'])
    for name, lines in sorted({**dict.fromkeys(may), **((digest or {}).get('rules') or {})}.items()):
        got = sorted({eid for line in lines or () for eid in ids.get(line, ())} | may.get(name, set()))
        if not got:
            continue
        own = name if name in uniques else by_art.get(((cards.get(name) or {}).get('art') or '').lower())
        if own is None:
            lost.append(name)
        else:
            uniques[own]['hands'] = got
    return lost


CRAFT_DIR = 'poe2db'      # выжимка страниц классов poe2db в папке источников
CRAFT_PARTS = ('normal', 'essence', 'perfect_essence', 'desecrated')
WAS = ('was', 'wasEst')   # вес строки выжимки до поправки частоты по словам GGG и его пометка (poe2db_digest.tune)
RE_HASH = re.compile(r'[0-9a-f]{32,}')


def read_digest(folder):
    """Выжимка страниц классов poe2db из папки источников: {имя страницы: запись}. Этот скрипт её не качает:
    страницы сохраняют отдельно и только с разрешения пользователя (рядом лежит SOURCE.txt с адресами и
    лицензией). Папки нет — пусто: части каталога о крафте тогда не будет."""
    out = {}
    root = Path(folder) / CRAFT_DIR if folder else None
    if root is not None and root.is_dir():
        for path in sorted(root.glob('*.json')):
            try:
                page = json.loads(path.read_text(encoding='utf-8'))
            except ValueError:
                continue
            if isinstance(page, dict) and isinstance(page.get('class'), str):
                out[path.stem] = page
    return out


def build_craft(pages, mods, texts, formats=None, rules=None, names=(), bases=None, fams=None, descs=None):
    """Крафт: что и с каким весом выпадает на предмете класса, и правила валюты.

    pages — имя страницы -> class (класс предмета в данных игры), attr (род доспеха страницы: «int»,
    «str_int»; у класса с одной страницей — None) и списки свойств:
      normal — обычные: id свойства в игре, lvl — уровень свойства (с такого уровня предмета оно бывает),
               side — P (префикс) или S (суффикс), w — вес (оценка poe2db), fams — группы: два свойства
               одной группы на предмете вместе не бывают; est — вес оценён выжимкой (same / family / typical): poe2db
               своей оценки свойству ещё не дал (новое в версии игры); class — по другим классам (class_weights): poe2db
               не дал весов всему классу, у такой страницы est и у неё самой; ggg — прежний вес, умноженный по словам
               GGG: частоту свойства сменила игра, а poe2db её ещё не показывает (catalog/poe2db_digest.py, tune). Прежний
               вес (was, wasEst) нужен только самой сборке — оценкам других строк, — в страницу он не идёт;
      essence, perfect_essence — свойства сущностей: то же без веса и essence (название сущности),
               removes (сущность сначала убирает свойство), alloy (сплав);
      desecrated — очернённые свойства «владык»: то же без веса и lord, name.
    У каждого свойства st — его свойства в игре с числами [[id, от, до]], lines и fmt — на какие строки
    текста они ложатся и вид числа (как у семейств части mods); text — текст poe2db там, где строк нет.
    Свойство, у которого poe2db дал хэш вместо id игры, находится по имени, уровню и стороне.
    descs — описания игры (stat_texts: descs). Даны — id строки выжимки только подсказка (страница poe2db его не даёт, его
    подобрала выжимка): строка принадлежит свойству, о котором игра пишет то же самое теми же числами и которое на базах
    страницы выпадает (row_mod); взято другое или текст с игрой не сошёлся — замечание по странице (row_notes), молча не
    подменяется ничего. У сущностей id даёт сама страница, а слова у неё общие на все исходы — сверяются числа; их вес 0 не
    ошибка: сами они не выпадают. Описаний нет ({}) — замечание, что строки с текстом игры не сверены.
    bases и fams — базы и семейства свойств каталога (build_bases, build_mods). Даны — набор свойств страницы сверяется с
    таблицей игры, обычных — с fams (game_set), очернённых — по одним bases (lord_set): чего в выжимке нет, а на базах
    страницы оно выпадает, — добавляется (обычное — с оценкой веса), чего на базах страницы нет — не берётся; сколько и
    что — замечанием по странице. Не даны — страницы как в выжимке. Класс, которому poe2db не дал ни одного веса, получает
    оценку по другим классам (class_weights), только когда даны и bases, и fams.
    rules — правила валюты (catalog/extra/craft.json), как записаны. notes — что не сошлось с данными игры.
    names — английские названия предметов игры: по ним сверяются названия валюты и сущностей."""
    by_stat, by_name = {}, {}
    for key in texts:
        for s in key.split():
            by_stat.setdefault(s, []).append(key)
    for mid, m in mods.items():
        if m.get('domain') in ('item', 'desecrated') and m.get('generation_type') in ('prefix', 'suffix'):
            by_name.setdefault((m.get('name'), m.get('required_level'), m['generation_type'][0].upper()), []).append(mid)
    names, notes, out = set(names), [], {}
    lost = moved = 0
    game = digest_tools().GameText(mods, descs) if descs else None
    if descs is not None and not descs and pages:
        notes.append('строки страниц весов с текстом игры не сверены: описаний игры (dat/stat_descriptions.csd.gz) нет')
    for slug, page in sorted(pages.items()):
        rec = {'class': page['class'], 'attr': (page.get('attr') or '').lower() or None}
        mine = page_bases(rec, bases) if bases is not None else []
        other, odd = [], []                 # строки с id чужого свойства; строки, чей текст с игрой не сошёлся
        for part in CRAFT_PARTS:
            rows = []
            for r in page.get(part) or []:
                if not isinstance(r, dict) or r.get('side') not in ('P', 'S') or not isinstance(r.get('lvl'), int):
                    continue
                mid = r.get('id')
                if mid not in mods:
                    cands = by_name.get((r.get('name'), r['lvl'], r['side'])) or []
                    fams_of = set(r.get('fams') or ())
                    near = [c for c in cands if not fams_of or fams_of & set(mods[c].get('groups') or ())]
                    cands = near or cands
                    if len(cands) == 1:
                        mid, moved = cands[0], moved + 1
                    else:
                        lost += 1
                        if not isinstance(mid, str) or RE_HASH.fullmatch(mid):
                            mid = 'poe2db:%s' % str(mid)[:12]
                if game is not None and r.get('text') and mid in mods:
                    if part in ('normal', 'desecrated'):
                        hint = mid
                        mid = row_mod(r, hint, by_name.get((r.get('name'), r['lvl'], r['side'])) or (), game, mine)
                        if mid != hint:
                            other.append((r['text'], hint, mid))
                        elif not game.says(mid, r['text']):
                            odd.append((r['text'], mid))
                    elif game.counts(mid, r['text']) is False:
                        odd.append((r['text'], mid))
                one = craft_row(mid, r['lvl'], r['side'], [f for f in r.get('fams') or [] if isinstance(f, str)],
                                mods.get(mid) or {}, texts, by_stat, formats)
                lines = one['lines']
                if not lines and r.get('text'):
                    one['text'] = r['text']
                if r.get('est'):
                    one['est'] = r['est']       # вес — оценка выжимки, не poe2db (catalog/poe2db_digest.py, --estimate)
                if part == 'normal':
                    one['w'] = r['w'] if isinstance(r.get('w'), (int, float)) and r['w'] > 0 else 0
                    one.update({k: r[k] for k in WAS if k in r})
                elif part == 'desecrated':
                    one['lord'], one['name'] = r.get('lord'), r.get('name')
                else:
                    one['essence'] = r.get('essence')
                    one['removes'], one['alloy'] = bool(r.get('removes')), bool(r.get('alloy'))
                    if names and r.get('essence') not in names:
                        notes.append('сущности «%s» нет в таблице предметов игры' % r.get('essence'))
                rows.append(one)
            rec[part] = rows
        notes += row_notes(slug, other, odd, game, mine)
        if mine:
            lost -= lord_set(rec, slug, mine, mods, texts, by_stat, formats, notes)
        if bases is not None and fams is not None:
            # обычные свойства страницы — ровно таблица игры: строки без id игры, что не сошлись, тоже уходят
            lost -= game_set(rec, slug, bases, fams, mods, texts, by_stat, formats, notes)
        out[slug] = rec
    if lost:
        notes.append('свойств, которых нет в данных игры: %d (их вес учтён, что они дают — неизвестно)' % lost)
    if bases is not None and fams is not None:
        # без баз и семейств каталога страницы — как в выжимке: раздел сайта «Свойства» даёт одни базы, и класс без весов
        # poe2db у него — без шанса
        class_weights(out, notes)
    mark = digest_tools().TUNED
    for slug, rec in out.items():
        tuned = [r for r in rec['normal'] if r.get('est') == mark]
        for r in tuned:
            for k in WAS:
                r.pop(k, None)
        if tuned:
            notes.append('страница весов %s: у %d свойств частоту сменила GGG, а poe2db её ещё не показывает — вес прежний, '
                         'умноженный по словам GGG (catalog/poe2db_digest.py, CHANGES)' % (slug, len(tuned)))
    rules = dict(rules or {})

    def check(x):
        if isinstance(x, str):
            if names and x not in names:
                notes.append('в правилах крафта предмет «%s», которого нет в таблице предметов игры' % x)
        elif isinstance(x, dict):
            for k, v in x.items():
                if k not in ('classes',):
                    check(v)
        elif isinstance(x, list):
            for v in x:
                check(v)
    for key in ('grades', 'bones', 'omens', 'items'):
        check(rules.get(key))
    check(list(rules.get('dropFloor') or {}))
    check(list(rules.get('dropCeiling') or {}))
    check(rules.get('dropAtlas') or {})
    # чем делают безупречную руну (sockets.made, задание 7А работы «Возможные свойства»)
    made = (rules.get('sockets') or {}).get('made') if isinstance(rules.get('sockets'), dict) else None
    if isinstance(made, dict):
        check(made.get('by'))
    # чем портят снаряжение и чем ещё поднимают его числа (corrupt, raise)
    check(finishers(rules))
    return {'pages': out, 'rules': rules, 'notes': sorted(set(notes)), 'matched': moved}


def craft_row(mid, lvl, side, groups, game, texts, by_stat, formats=None):
    """Строка страницы весов: id свойства игры, уровень, сторона, группы (groups), его свойства в игре с числами строки
    (st — из game, записи свойства в mods.json: said_span; {} — свойства в данных игры нет) и строки текста (lines, fmt —
    как у семейств части mods). Вес и прочее кладёт тот, кто строку собирает."""
    st = [[s['id']] + said_span(s) for s in game.get('stats') or []]
    lines = text_lines([s[0] for s in st], texts, by_stat) or []
    return {'id': mid, 'lvl': lvl, 'side': side, 'fams': groups, 'st': st, 'lines': lines,
            'fmt': [(formats or {}).get(k, '#') for k in lines]}


def row_drops(m, mine):
    """Выпадает ли свойство m (запись mods.json): хоть на одной из баз страницы mine (page_bases), а баз нет — где-нибудь."""
    return any(build_fits(m, b.get('tags') or ()) for b in mine) if mine else \
        any(w.get('weight') for w in m.get('spawn_weights') or ())


def row_mod(r, hint, same, game, mine):
    """Чья строка r выжимки: id свойства игры. hint — id выжимки, same — свойства игры с тем же именем, уровнем и стороной.
    Строка принадлежит тому, о котором игра пишет то же самое теми же числами (game — poe2db_digest.GameText) и которое на
    базах страницы mine выпадает (row_drops): имя, уровень, сторона и группы у прежнего свойства, оставленного в таблице
    игры с весом 0, и у нового — одни. Подсказка прошла — она; прошло одно другое (из нескольких — одно с группами
    строки) — оно; иначе остаётся подсказка: не доказано ничего, а что не сошлось — скажет row_notes."""
    fit = lambda c: game.says(c, r['text']) and row_drops(game.mods[c], mine)      # noqa: E731
    if fit(hint):
        return hint
    own = [c for c in same if fit(c)]
    if len(own) > 1:
        own = [c for c in own if set(game.mods[c].get('groups') or ()) == set(r.get('fams') or ())]
    return own[0] if len(own) == 1 else hint


def row_notes(slug, other, odd, game, mine):
    """Замечания сверки строк страницы slug с игрой (build_craft): other — [(текст строки, id выжимки, id взятого
    свойства)], odd — [(текст строки, id)], где текст с игрой не сошёлся, а другого свойства с таким текстом нет."""
    def few(rows):
        return '; '.join(rows[:9]) + ('; и ещё %d' % (len(rows) - 9) if len(rows) > 9 else '')
    out = []
    if other:
        out.append('страница весов %s: у %d строк id выжимки — не того свойства, взято то, о котором игра пишет то же и '
                   'которое на странице выпадает: %s' % (slug, len(other), few([
                       '«%s» — %s, а не %s («%s»%s)' % (text, mid, hint, game.said(hint),
                                                         '' if row_drops(game.mods[hint], mine) else ', не выпадает')
                       for text, hint, mid in other])))
    if odd:
        out.append('страница весов %s: у %d строк текст выжимки — не тот, что в игре, id оставлен: %s' % (slug, len(odd), few([
            '«%s» — %s, а игра пишет «%s»' % (text, mid, game.said(mid)) for text, mid in odd])))
    return out


def lord_set(rec, slug, mine, mods, texts, by_stat, formats=None, notes=None):
    """Набор очернённых свойств страницы весов = таблица игры — то же правило, что у обычных (game_set). rec — страница, как
    её собрал build_craft; правится на месте (desecrated). Строка выжимки, что ни на одной базе страницы (mine — page_bases)
    не выпадает, и вторая строка того же свойства не берутся: на странице щита poe2db показывает и строки других щитов («сила
    ослабления» от парирования — у башенных, которые не парируют). Свойство раздела игры desecrated, что на базах страницы
    выпадает, а в выжимке его нет, добавляется из данных игры — за последней строкой своей стороны и своего владыки, а нет
    их — в конец; владыка — метка <владыка>_mod его списка выпадения. Сколько и что — замечанием (notes). Раздела desecrated
    в таблице игры нет вовсе — судить не по чему: страница остаётся как в выжимке, тоже замечанием. -> сколько отброшено
    строк без id игры (их счёт ведёт build_craft)."""
    lord_of = digest_tools().RE_LORD
    every = {mid: m for mid, m in mods.items() if m.get('domain') == 'desecrated' and m.get('generation_type') in ('prefix', 'suffix')}
    if not every:
        if rec.get('desecrated') and notes is not None:
            notes.append('страница весов %s: раздела desecrated в таблице игры нет — набор очернённых свойств не сверен' % slug)
        return 0
    own = {mid: m for mid, m in every.items() if row_drops(m, mine)}
    keep, dropped, have = [], [], set()
    for r in rec.get('desecrated') or ():
        (keep if r['id'] in own and r['id'] not in have else dropped).append(r)
        have.add(r['id'])
    new = []
    for mid, m in own.items():
        if mid in have:
            continue
        one = craft_row(mid, m.get('required_level') or 1, 'P' if m['generation_type'] == 'prefix' else 'S',
                        [g for g in m.get('groups') or () if isinstance(g, str)], m, texts, by_stat, formats)
        one['lord'] = next((x.group(1) for x in (lord_of.match(w.get('tag') or '') for w in m.get('spawn_weights') or ()) if x), None)
        one['name'] = m.get('name')
        new.append(one)
        at = [i for i, r in enumerate(keep) if (r['side'], r.get('lord')) == (one['side'], one['lord'])]
        keep.insert(at[-1] + 1 if at else len(keep), one)
    rec['desecrated'] = keep
    if (new or dropped) and notes is not None:
        ids = lambda rs: ', '.join(str(r['id']) for r in rs[:9]) + (' и ещё %d' % (len(rs) - 9) if len(rs) > 9 else '')  # noqa: E731
        notes.append('страница весов %s, очернённые свойства, сверка с таблицей игры: добавлено %d, отброшено %d%s%s' % (
            slug, len(new), len(dropped),
            '; добавлены (на базах страницы выпадают, в выжимке poe2db их нет): %s' % ids(new) if new else '',
            '; отброшены (на базах страницы не выпадают или уже есть): %s' % ids(dropped) if dropped else ''))
    return sum(1 for r in dropped if r['id'] not in mods)


def page_bases(page, bases):
    """Базы страницы весов «Крафта», что падают обычным предметом: класс страницы, у доспеха — и род (attr страницы «int»,
    «strint» — метка базы «int_armour», «str_int_armour»), у страницы с bases (самоцветы) — только эти базы. Правило —
    planner/craftplan.class_page (страница класса; page_of с задания 4 «Возможных свойств» отдаёт её же, отобранную по
    базе); базу без признака n (не падает, только особым путём, вики её не знает) не ищет и помощник
    (Desk.searchable), и в набор страницы она не идёт. Не падает ни одна (доспех «сила, ловкость и интеллект») — в счёт те,
    что получают особым путём (r): свойства у предмета на них такие же обычные. У баз каталога нет признака вовсе (нет
    catalog/extra/drops.json) — в счёт все. [база]."""
    out, special = [], []
    for b in (bases or {}).values():
        if b.get('class') != page.get('class') or b.get('drop', 'n') not in ('n', 'r'):
            continue
        if page.get('attr') is not None:
            kind = next((t[:-len('_armour')] for t in b.get('tags') or () if t in ARMOUR_KINDS), None)
            if kind is None or kind.replace('_', '') != str(page['attr']).replace('_', ''):
                continue
        if page.get('bases') and b.get('name') not in page['bases']:
            continue
        (special if b.get('drop') == 'r' else out).append(b)
    return out or special


def digest_tools():
    """catalog/poe2db_digest.py — выжимка poe2db: сборщику нужны её оценка веса («типичная ступень», game_set) и сверка строки
    страницы с текстом игры (GameText, row_mod)."""
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import poe2db_digest
    return poe2db_digest


def game_set(rec, slug, bases, fams, mods, texts, by_stat, formats=None, notes=None):
    """Набор обычных свойств страницы весов = таблица игры (задание 3 работы «База знаний модификаций крафта», 16.12.2026).
    rec — страница, как её собрал build_craft; правится на месте (normal).
      * Ступень, что по таблице игры выпадает хотя бы на одной базе страницы (page_bases; fits — первая метка свойства, что
        есть у базы), а в выжимке poe2db её нет, — добавляется из данных игры: id, уровень, сторона, группы, свойства и строки
        текста — как у строк выжимки (craft_row); вес — оценка «типичная ступень», est typical: медиана весов poe2db той же
        ступени (место по уровню в своей строке свойства на странице) той же стороны страницы — та же оценка, что даёт
        выжимка свойству без оценки poe2db (catalog/poe2db_digest.py, typical_table). Оценить не по чему (на странице нет
        весов poe2db) — вес 1, флаг таблицы игры, без est. Встаёт за своими ступенями на странице, а нет их — в конец.
      * Своя строка выжимки с флагом 1 вместо веса и без оценки (poe2db не оценил, выжимка не оценила: флаг стоял и в
        прежней выжимке) получает ту же оценку «типичная ступень» с пометкой est — правило ведущей 16.12.2026 (дополнение
        1 к заданию 3): с весом 1 свойство на странице есть, а выпасть почти не может («скорость сотворения чар» кольца —
        0,006% вместо ~5,4%).
      * Строка выжимки, которой по таблице игры на базах страницы нет (и строка без id игры), в страницу не идёт.
    Так страница не теряет своё, когда poe2db его не показал (самострел: свойства гранат базы «Trarthan Cannon» — на
    странице poe2db их нет) или выжимка убрала (правило «чужих строк» до 16.12.2026: шанс критического удара у перчаток,
    перезарядка энергетического щита у нательных доспехов). Страница — все её базы вместе: свойство одной базы
    (гранаты «Trarthan Cannon») стоит на странице всего класса, как у poe2db.
    Сколько добавлено, отброшено и оценено и что — замечанием (notes) по странице, где что-то поменялось; у страницы без
    падающих баз набор не сверяется — тоже замечанием. -> сколько отброшено строк без id игры (их счёт ведёт build_craft)."""
    mine = page_bases(rec, bases)
    if not mine:
        if notes is not None:
            notes.append('страница весов %s: падающих баз нет — набор свойств с таблицей игры не сверен' % slug)
        return 0
    own = {}
    for fam in (fams or {}).values():
        for m in fam.get('mods') or ():
            if m.get('id') not in own and any(fits(m, b.get('tags') or ()) for b in mine):
                own[m['id']] = (fam, m)
    rows = rec.get('normal') or []
    keep = [r for r in rows if r.get('id') in own]
    dropped = [r for r in rows if r.get('id') not in own]
    have = {r['id'] for r in keep}
    pd = digest_tools()
    line = lambda r: (r['side'], tuple(r.get('fams') or ()), tuple(s[0] for s in r.get('st') or ()))  # noqa: E731
    typical = pd.typical_table(keep, key=lambda r: line(r)[1:])
    new = []
    for mid, (fam, m) in own.items():
        if mid in have:
            continue
        game = mods.get(mid) or {}
        groups = [g for g in game.get('groups') or [fam.get('type')] if isinstance(g, str)]
        new.append(craft_row(mid, m.get('level') or 1, 'P' if fam.get('gen') == 'prefix' else 'S', groups, game, texts,
                             by_stat, formats))
    kin = {}
    for r in keep + new:
        kin.setdefault(line(r), []).append(r)
    # своя строка выжимки с флагом 1 и без оценки — оценивается так же, как добавленная
    flagged = [r for r in keep if r.get('w') == pd.NO_ESTIMATE and not r.get('est')]
    marked, flags = [], 0
    for one in new + flagged:
        tiers = sorted(kin[line(one)], key=lambda r: r['lvl'] or 0)
        w = typical(one['side'], next(i for i, r in enumerate(tiers) if r is one))
        if w:
            one.pop('w', None)
            one['est'], one['w'] = 'typical', w       # est перед w — как у строк, что оценила выжимка
            if not any(one is r for r in new):
                marked.append(one)
        elif any(one is r for r in new):
            one['w'], flags = pd.NO_ESTIMATE, flags + 1
    out = list(keep)
    for one in new:
        at = [i for i, r in enumerate(out) if line(r) == line(one)]
        if at:
            out.insert(at[-1] + 1, one)
        else:
            out.append(one)
    rec['normal'] = out
    if (new or dropped or marked) and notes is not None:
        def ids(rs):
            return ', '.join(str(r.get('id')) for r in rs[:9]) + (' и ещё %d' % (len(rs) - 9) if len(rs) > 9 else '')
        notes.append('страница весов %s, сверка с таблицей игры: добавлено %d, отброшено %d, флагов оценено %d%s%s%s%s' % (
            slug, len(new), len(dropped), len(marked),
            '; добавлены (по таблице игры выпадают, в выжимке poe2db их нет; вес — оценка «типичная ступень»): %s' % ids(new)
            if new else '',
            '; оценить не по чему (на странице нет весов poe2db) у %d — вес 1' % flags if flags else '',
            '; флаг 1 вместо веса у своих строк — оценка «типичная ступень»: %s' % ids(marked) if marked else '',
            '; отброшены (по таблице игры на базах страницы их нет): %s' % ids(dropped) if dropped else ''))
    return sum(1 for r in dropped if r.get('id') not in mods)


def class_weights(pages, notes=None):
    """Веса класса, которому poe2db не дал ни одного (в 1.0 — кинжалы, мечи, ловушки, башенные щиты, тарчи, гербовые щиты,
    нательные доспехи трёх атрибутов): у всех его строк флаг 1, и шанс по флагам неверен — старшая ступень падала бы так же
    часто, как младшая. Вес — оценка по другим классам: медиана весов poe2db того же свойства игры (id) на остальных
    страницах, est «class»; свойства нет нигде — типичный вес той же ступени по этой же странице (typical_table), est
    «typical». Страница помечена est: каждый шанс по ней — «оценка» (planner/craftcore.py).
    Насколько она верна — 22.12.2026, 1.0.0.5: так же предсказаны веса 40 страниц, у которых веса poe2db есть; доля одного
    набора строк, ушедшая не к тем строкам, — от 0 до 12%, у оружия в среднем 5–8%.
    pages — собранные страницы (build_craft), правятся на месте; страницы с весами не меняются."""
    pd = digest_tools()
    known, bare = {}, []
    for slug, page in pages.items():
        rows = page.get('normal') or ()
        real = [r for r in rows if pd.rated(r)]
        for r in real:
            # вес до поправки частоты (untuned): GGG сменила её на кольцах и амулетах, а не у класса без весов
            known.setdefault(r['id'], []).append(pd.untuned(r)['w'])
        if rows and not real and not any(r.get('est') for r in rows):
            bare.append((slug, page))
    if not known:
        return
    for slug, page in bare:
        rows = page['normal']
        line = lambda r: (r['side'], tuple(r.get('fams') or ()), tuple(s[0] for s in r.get('st') or ()))  # noqa: E731

        def put(r, est, w):
            r.pop('w', None)
            r['est'], r['w'] = est, w       # est перед w — как у строк, что оценила выжимка
        mine = [r for r in rows if r['id'] in known]
        for r in mine:
            put(r, 'class', statistics.median(known[r['id']]))
        # строки с пометкой est typical_table не считает — ей копии без пометки
        typical, kin = pd.typical_table([{k: v for k, v in r.items() if k != 'est'} for r in mine], key=lambda r: line(r)[1:]), {}
        for r in rows:
            kin.setdefault(line(r), []).append(r)
        rest = [r for r in rows if r['id'] not in known]
        for r in rest:
            tiers = sorted(kin[line(r)], key=lambda x: x['lvl'] or 0)
            w = typical(r['side'], next(i for i, x in enumerate(tiers) if x is r))
            if w:
                put(r, 'typical', w)
        page['est'] = 'class'
        if notes is not None:
            notes.append('страница весов %s: poe2db не дал ни одного веса — вес оценён по другим классам у %d свойств, по '
                         'типичной ступени — у %d' % (slug, len(mine), len(rest)))


UNCUT_CLASSES = ('UncutSkillGemStackable', 'UncutSupportGemStackable', 'UncutReservationGemStackable')
RESOURCES = ("Blacksmith's Whetstone", "Armourer's Scrap", "Arcanist's Etcher", "Glassblower's Bauble", "Gemcutter's Prism",
             'Vaal Orb', 'Divine Orb', 'Orb of Chance')


def resource_names(items):
    """Ресурсы окна «куда вложить» (planner/invest.py), которых режим «Крафт» к трате не называет: качество, сферы, чей итог
    программа не считает, и неогранённые камни всех уровней — их рисунки нужны шапке окна; и катализаторы колец и амулетов — шагу
    надетому (planner/catalyst.py)."""
    more = {b.get('name') for b in items.values() if isinstance(b, dict) and (b.get('item_class') in UNCUT_CLASSES or 'catalyst' in (b.get('tags') or ()))}
    return list(RESOURCES) + sorted(n for n in more if n)


def craft_icons(craft, augments, items, extra=()):
    """Рисунки того, что режим «Крафт» советует потратить: сферы, кости и предзнаменования (правила крафта), сущности
    (страницы весов) и вставки — руны, ядра душ и прочие (augments), — и того, что назовёт другая часть программы (extra:
    жидкие эмоции — рецепт узла с амулета на «Игре»). Английское название -> {art — рисунок (путь в данных
    игры без расширения), icon — имя файла картинки: «cur-» и последнее слово пути строчными (Art/2DItems/Currency/
    CurrencyAddModToMagic -> cur-currencyaddmodtomagic); одно последнее слово у разных рисунков — вместе с папкой}. Сорта
    одной сферы (обычная, Большая, Совершенная) в данных игры с одним рисунком — одна картинка. Предзнаменования владык
    (rules.liegeOmens.names) — тоже: кость с ними называет их к трате, как и craft_drops (задание 42). Названия, которого в
    таблице предметов игры нет, здесь нет. Качает картинки catalog/fetch_icons.py (вид currency)."""
    names = set()

    def walk(x):
        if isinstance(x, str):
            names.add(x)
        elif isinstance(x, dict):
            for k, v in x.items():
                if k != 'classes':
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    rules = (craft or {}).get('rules') or {}
    for key in ('grades', 'bones', 'omens', 'items'):
        walk(rules.get(key))
    walk((rules.get('liegeOmens') or {}).get('names'))
    for page in ((craft or {}).get('pages') or {}).values():
        for part in ('essence', 'perfect_essence'):
            names.update(r['essence'] for r in page.get(part) or () if r.get('essence'))
    names.update(a['name'] for a in (augments or {}).values() if a.get('name'))
    names.update(x for x in extra if isinstance(x, str))
    art_of = {}
    for b in items.values():
        if isinstance(b, dict) and b.get('name') in names and b.get('release_state') != 'unreleased':
            art = ((b.get('visual_identity') or {}).get('dds_file') or '').rsplit('.', 1)[0]
            if art:
                art_of.setdefault(b['name'], art)
    slug = lambda s: RE_SLUG.sub('-', s.lower()).strip('-')      # noqa: E731
    short = {}
    for art in sorted(set(art_of.values())):
        short.setdefault(slug(art.rsplit('/', 1)[-1]), []).append(art)
    icon = {}
    for word, same in short.items():
        for art in same:
            icon[art] = 'cur-' + (word if len(same) == 1 else slug('-'.join(art.split('/')[-2:])))
    return {name: {'art': art, 'icon': icon[art]} for name, art in sorted(art_of.items())}


def finishers(rules):
    """Чем доводят готовый предмет — средства правил corrupt и raise (craftplan.too_early): английские названия."""
    rows = [rules.get('corrupt')] + list(rules.get('raise') or ())
    return [r['by'] for r in rows if isinstance(r, dict) and isinstance(r.get('by'), str)]


def craft_drops(craft, augments, items):
    """С какого уровня зоны падает то, что режим «Крафт» называет к трате: английское название -> уровень. Названия —
    те же, что у рисунков (craft_icons: сферы, кости, предзнаменования правил, сущности страниц весов, вставки), и
    предзнаменования владык, и то, чем доводят готовый предмет (finishers);
    уровень — drop_level таблицы игры, не ниже ручного пола правил (dropFloor: где таблица пишет
    1, а игра ограничивает иначе — предзнаменования Бездны падают с 65-го). Названия, которого в таблице нет, здесь нет."""
    rules = (craft or {}).get('rules') or {}
    floor = {k: v for k, v in (rules.get('dropFloor') or {}).items() if isinstance(v, int)}
    names = set(floor) | set(((rules.get('liegeOmens') or {}).get('names')) or ()) | set(finishers(rules))

    def walk(x):
        if isinstance(x, str):
            names.add(x)
        elif isinstance(x, dict):
            for k, v in x.items():
                if k != 'classes':
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    for key in ('grades', 'bones', 'omens', 'items'):
        walk(rules.get(key))
    for page in ((craft or {}).get('pages') or {}).values():
        for part in ('essence', 'perfect_essence'):
            names.update(r['essence'] for r in page.get(part) or () if r.get('essence'))
        names.update(r['emotion'] for r in page.get('crafted') or () if r.get('emotion'))     # эмоции самоцветов
    names.update(a['name'] for a in (augments or {}).values() if a.get('name'))
    out = {}
    for b in items.values():
        if isinstance(b, dict) and b.get('name') in names and b.get('release_state') != 'unreleased':
            lv = b.get('drop_level') if isinstance(b.get('drop_level'), int) else 1
            out[b['name']] = max(min(out.get(b['name'], lv), lv), floor.get(b['name'], 1))
    return dict(sorted(out.items()))


def craft_corrupted(mods):
    """Зачарования порчи — свойства, которые Сфера ваал добавляет снаряжению сверх строк (таблица свойств игры: раздел
    item, вид corrupted), и они же, усиленные Сферой жертвоприношения (up: Corruption… → CorruptionUpgrade…):
    [{id, on: [[метка, вес]], st: [[стат, от, до]][, up]}] по алфавиту; числа — как в строке игры (said_span), на какой
    базе бывает — planner/gamedata.fits. Без веса — не здесь: таких игра не даёт."""
    out = []
    for mid, m in sorted(mods.items()):
        if m.get('domain') != 'item' or m.get('generation_type') != 'corrupted':
            continue
        for key, up in ((mid, False), (mid.replace('Corruption', 'CorruptionUpgrade', 1), True)):
            on = [[w['tag'], w['weight']] for w in (mods.get(key) or {}).get('spawn_weights') or ()]
            if any(w for _tag, w in on):
                row = {'id': key, 'on': on, 'st': [[s['id']] + said_span(s) for s in mods[key].get('stats') or []]}
                out.append(dict(row, up=True) if up else row)
    return out


def craft_sockets(craft, bases, hands):
    """Гнёзда под вставку, которые добавляет Сфера астромантии (Artificer's Orb): у каждого класса баз каталога — сколько
    гнёзд бывает с ней (предел); 0 — сфера к классу не применяется. Правило ручное, с источником (catalog/extra/craft.json:
    items.socket — сфера, sockets — правило): on — на что сфера действует (категории вставок, как у gamedata.augment_fits;
    класс подходит, если подходит каждая его база), limit — предел класса (class), двуручного (twoHand: правила рук
    каталога, hands.classes.two) и прочего (other), not — классы, на которые сфера не действует, хоть категория их и
    называет. ({orb, max: {класс: предел}}, notes); правила нет — ({}, [])."""
    rules = (craft or {}).get('rules') or {}
    rule, orb = rules.get('sockets'), (rules.get('items') or {}).get('socket')
    if not isinstance(rule, dict) or not isinstance(orb, str):
        return {}, []
    on = [c for c in rule.get('on') or () if isinstance(c, str)]
    limit = rule.get('limit') if isinstance(rule.get('limit'), dict) else {}
    by_class = limit.get('class') if isinstance(limit.get('class'), dict) else {}
    never = {c for c in rule.get('not') or () if isinstance(c, str)}
    two = {c for c, r in ((hands or {}).get('classes') or {}).items() if isinstance(r, dict) and r.get('two')}
    tags = {}
    for b in (bases or {}).values():
        if isinstance(b, dict) and b.get('class'):
            tags.setdefault(b['class'], []).append(tuple(b.get('tags') or ()))
    notes = []

    def say(msg):
        if msg not in notes:
            notes.append(msg)

    def number(x, where):
        if isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 6:
            return x
        say('в правиле гнёзд предел «%s» — не число 0–6' % where)
        return 0
    out = {}
    for cls in sorted(tags):
        fit = {any(augment_fits(c, cls, t) for c in on) for t in tags[cls]}
        if len(fit) > 1:
            say('у класса «%s» сфера подходит не всем базам — класс не взят' % cls)
        if fit != {True} or cls in never:
            out[cls] = 0
        elif cls in by_class:
            out[cls] = number(by_class[cls], cls)
        elif cls in two:
            out[cls] = number(limit.get('twoHand'), 'twoHand')
        else:
            out[cls] = number(limit.get('other'), 'other')
    for cls in sorted(set(by_class) | never):
        if cls not in tags:
            say('в правиле гнёзд класс «%s», которого нет среди баз каталога' % cls)
    for c in on:
        if c not in AUGMENT_ON and c not in tags:
            say('в правиле гнёзд категория «%s», которой нет ни у вставок, ни среди классов' % c)
    return {'orb': orb, 'max': out}, notes


def craft_zone(craft, augments):
    """Вставки, что падают в зонах обычным предметом по уровню зоны (задание 46): английские имена из ручного правила
    sockets.zone (catalog/extra/craft.json; источник — poe2wiki, таблица Cargo «items», сверено со страницами вики и
    poe2db, — src.socketZone). Имя, которого нет среди вставок каталога, в список не входит — заметкой. Режим «Крафт»
    советует вставку в гнездо, только если она здесь есть (с какого уровня падает — craft.drops, выше какого не падает —
    правило dropCeiling). (список по алфавиту, заметки); правила нет — (None, []): ключа в craft.json нет."""
    rule = ((craft or {}).get('rules') or {}).get('sockets')
    names = rule.get('zone') if isinstance(rule, dict) else None
    if not isinstance(names, list):
        return None, []
    known = {a.get('name') for a in (augments or {}).values() if a.get('name')}
    zone, notes = set(), []
    for n in names:
        if isinstance(n, str) and n in known:
            zone.add(n)
        else:
            notes.append('в правиле вставок из зон (sockets.zone) имя «%s», которого нет среди вставок каталога' % n)
    return sorted(zone), notes


RE_LIMIT = re.compile(r'\s*(\d+)\s*(?:\[([^\]|]+)(?:\|([^\]]+))?\])?\s*')


def craft_limits(augments, items):
    """Сколько одинаковых вставок можно носить («Limited to: N»; задание 46; у всех вставок — задание 7А работы «Возможные
    свойства»): из поля limit таблицы вставок игры (augments) — ({английское имя: N} у каждой вставки, у которой предел
    есть; {имя: род} у вставок с общим пределом рода; {род: название}; заметки). «1» — предел самой вставки; «1
    [AldursLegacy|Aldur's Legacy]», «1 [Ancient|Ancient Augment]» — общий предел рода: N вставок этого рода на всём, что
    надето, вместе (игра пишет «Limited to: 1 Aldur's Legacy»); род — ключ ссылки в строке игры, название — её текст,
    по-английски (таблиц игры на языках клиента с ним в источниках каталога нет). Источник и сверка с poe2wiki (Rune:
    столбец «Item Limit») и poe2db — src.socketLimit правила. Режим «Крафт» вставку с пределом не советует (сколько таких
    уже стоит у героя, правило пока не считает; planner/craftdesk.insert_falls смотрит предел после списка зон). Вставки
    без предела здесь нет."""
    limit, shared, names, notes = {}, {}, {}, []
    for path, a in (augments or {}).items():
        text, name = a.get('limit'), (items.get(path) or {}).get('name')
        if not isinstance(text, str) or not text.strip() or not name:
            continue
        m = RE_LIMIT.fullmatch(text)
        if not m:
            notes.append('у вставки «%s» в таблице игры предел «%s» — не число' % (name, text))
            continue
        limit[name] = int(m.group(1))
        if m.group(2):
            shared[name] = m.group(2)
            names.setdefault(m.group(2), m.group(3) or m.group(2))
    return dict(sorted(limit.items())), dict(sorted(shared.items())), dict(sorted(names.items())), notes


# Системные строки лога из таблицы игры BackendErrors: по ним разбирается лог клиента на любом языке.
LOG_MSG = ('LevelUp', 'PlayerSlain', 'ReceivedStatBonusWithName', 'ReceivedStatBonus', 'ReceivedPassivePoint1',
           'ReceivedPassivePointN', 'ReceivedWeaponSpecialisationPoint1', 'ReceivedWeaponSpecialisationPointN')


def read_dat(folder, table):
    """Таблица игры из источников (catalog/dat_pack.py): {"rows", "columns"}; нет файла — None."""
    if not folder:
        return None
    path = Path(folder) / 'dat' / (table + '.json.gz')
    if not path.is_file():
        return None
    import gzip
    return json.loads(gzip.decompress(path.read_bytes()).decode('utf-8'))


def dat_column(tab, col, lang):
    """Столбец таблицы на языке: общий для всех языков — как есть; языка нет — None."""
    v = tab['columns'][col]
    return v.get(lang) if isinstance(v, dict) else v


# «Исторические самоцветы» — база Timeless Jewel: справка игры (KeywordPopups, Historic) — «You can only have one Historic Jewel
# socketed», какой бы из них это ни был. В UniqueJewelLimits их нет: предел не у имени, а у всех вместе.
HISTORIC = {'Timeless Jewel': 1}


def build_jewel_limits(folder):
    """Сколько таких самоцветов игра пускает на героя («Limited to: 1»): {английское имя уникального — таблица игры UniqueJewelLimits,
    имена — Words, — или база: число}. Таблиц нет — пусто."""
    rows, words = read_dat(folder, 'UniqueJewelLimits'), read_dat(folder, 'Words')
    if not (rows and words):
        return {}
    names, col = dat_column(words, 'Text2', 'en'), rows['columns']
    return dict({names[n]: most for n, most in zip(col['JewelName'], col['Limit'])}, **HISTORIC)


# Строка уникального самоцвета «Pale Sovereign's Demand»: «Grants Lesser Elusion Affinity» — свойства по ступеням родства
# (AffinityTier: малое, среднее, великое); на месте «…» фразы — название (CSD_NAMES).
AFFINITY_LINES = tuple('unique_jewel_conquerors_demand_%s_affinity_selection' % x for x in ('lesser', 'medium', 'greater'))
AFFINITY_WORN = ('item', 'desecrated')       # разделы свойств, какие бывают на надетых предметах


def build_affinities(folder, mods, units):
    """Родство — бонусы, которые самоцвет даёт за надетые предметы со свойством нужной метки (таблицы игры Affinities,
    AffinityTypes, Tags, Stats; справка игры AffinityModifier: предмет считается один раз, флаконы, обереги и самоцветы —
    не надетые): {lines — свойства строки «Grants …» по ступеням, kinds — {название: {tier, tag, gives: [[свойство, число
    строки]] — n-й бонус открывают n предметов}}, tags — {свойство: [метки]} свойств, что бывают на надетом: у простой копии
    (Ctrl+C) меток нет, а подробная называет их сама}. Таблиц нет — пусто."""
    kinds, types, tags, stats = (read_dat(folder, x) for x in ('Affinities', 'AffinityTypes', 'Tags', 'Stats'))
    if not (kinds and types and tags and stats):
        return {}
    name = tags['columns']['Id']
    of, ids = [name[n] for n in types['columns']['Tag']], stats['columns']['Id']
    col, out = kinds['columns'], {}
    for n, said in enumerate(col['Id']['en']):
        gives = [(col['Stat%d' % i][n], col['Value%d' % i][n]) for i in range(1, 8)]
        out[said] = {'tier': col['AffinityTier'][n], 'tag': of[col['AffinityType'][n]],
                     'gives': [[ids[sid], said_number(v, units[ids[sid]]) if ids[sid] in units else v]
                               for sid, v in gives if sid is not None]}
    # метки свойства — самые частые среди свойств игры с одним этим статом, а нет таких — среди тех, где он не один
    seen, wanted = ({}, {}), set(of)
    for m in mods.values():
        row = {s['id'] for s in m.get('stats') or ()} if m.get('domain') in AFFINITY_WORN else ()
        for sid in row:
            votes = seen[len(row) > 1].setdefault(sid, {})
            mine = tuple(sorted(wanted.intersection(m.get('implicit_tags') or ())))
            votes[mine] = votes.get(mine, 0) + 1
    best = {sid: min(votes, key=lambda x: (-votes[x], x)) for part in reversed(seen) for sid, votes in part.items()}
    return {'lines': list(AFFINITY_LINES), 'kinds': out,
            'tags': {sid: list(x) for sid, x in sorted(best.items()) if x and not sid.startswith('dummy_')}}


def affinity_names(folder, lang, part):
    """Родство словами клиента языка lang: {names — {английское название: название}, tags — {слово метки в заголовке свойства
    подробной копии: метка}}; part — build_affinities. Названия клиент не перевёл — names нет: он пишет английские."""
    kinds, tags = (read_dat(folder, x) if part else None for x in ('Affinities', 'Tags'))
    if not (kinds and tags):
        return {}
    wanted, names = {k['tag'] for k in part['kinds'].values()}, dat_column(kinds, 'Id', lang)
    words = dat_column(tags, 'DisplayString', lang) or ()
    return dict({'tags': {w: t for t, w in zip(tags['columns']['Id'], words) if w and t in wanted}},
                **({'names': dict(zip(kinds['columns']['Id']['en'], names))} if names and lang != 'en' else {}))


def build_log_text(folder):
    """Тексты, которые игра пишет в лог, по языкам клиента: {язык: {npc, say, msg}}.

    npc — имя NPC по номеру строки таблицы NPCs (так говорящий подписан в логе);
    say — реплики: код строки -> [текст, номера NPC, которые её говорят] (только строки с текстом);
    msg — системные строки лога (LOG_MSG): код -> шаблон с {0}, {1}…
    Код строки один на всех языках: по нему план ждёт реплику, на каком бы языке ни шёл клиент."""
    audio, npcs, backend = read_dat(folder, 'NPCTextAudio'), read_dat(folder, 'NPCs'), read_dat(folder, 'BackendErrors')
    if not (audio and npcs and backend):
        return {}
    langs = sorted(set(audio['columns']['Text']) & set(npcs['columns']['Name']) & set(backend['columns']['Text']))
    ids, who = audio['columns']['Id'], audio['columns']['NPCs']
    out = {}
    for lang in langs:
        texts, names = audio['columns']['Text'][lang], npcs['columns']['Name'][lang]
        say = {}
        for lid, text, rows in zip(ids, texts, who):
            if lid and text:
                say[lid] = [text] + list(rows or [])
        msg = {k: t for k, t in zip(backend['columns']['Id'], backend['columns']['Text'][lang]) if k in LOG_MSG and t}
        out[lang] = {'npc': [n or '' for n in names], 'say': say, 'msg': msg}
    return out


# Языки в файле описаний свойств игры -> коды языков каталога (английский — без пометки lang; упрощённого
# китайского у клиента, который читает программа, нет). Турецкий блок у игры 1.0 есть не у всех описаний (4994 из
# 11 396): где его нет, клиент пишет английскую строку — так же, как у других языков (build_client_layers, gameEnglish).
CSD_LANGS = {'Russian': 'ru', 'German': 'de', 'French': 'fr', 'Spanish': 'es', 'Portuguese': 'pt', 'Japanese': 'ja',
             'Korean': 'ko', 'Thai': 'th', 'Traditional Chinese': 'zh-Hant', 'Turkish': 'tr'}


# пометка варианта описания после условий: эту фразу игра пишет не на предмете — в строке качества камня, в таблице умения
CSD_ASIDE = ('gem_quality', 'table_only')


def parse_csd(text, negated=None, variants=None, handlers=None, every=None):
    """Описания свойств игры (stat_descriptions.csd): [(коды свойств, {язык: [шаблоны]})]. В negated (если дан
    словарь) кладётся {язык: {коды: [шаблоны с обработчиком negate]}} — «#% уменьшение …»: число в такой строке
    идёт со знаком минус. В variants (если дан список) — каждое описание с вариантами по порядку игры: (коды, {язык:
    [(шаблон, [условие на каждый код — как в файле: «#», «0», «1|#», «#|-1», «-99|-1», «!0»], negate)]}). В handlers
    (если дан список) — английские варианты каждого описания с обработчиками: (коды, [(шаблон, [условие на каждый код],
    [слова обработчиков после шаблона — «negate», «1», «canonical_line» …])]). В every (если дан список) — то же на каждом
    языке: (коды, {язык: [(шаблон, [условие на каждый код], [слова обработчиков, последней — пометка CSD_ASIDE])]}).

    Блок: строка description, строка «N код1 … кодN», число вариантов и сами варианты — условия на значения,
    шаблон в кавычках ({0:+d}% к сопротивлению [Resistances|холоду]) и обработчики; дальше то же для каждого
    lang "…". Разметка [Ключ|слово] снимается до слова — так текст видно в игре и в логе. Первый блок (без lang) —
    основной, английский: его клиент пишет и на языке, у которого своего блока нет."""
    out, cur, lang, var, hand, each = [], None, None, None, None, None
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith('description') and i + 1 < len(lines):
            head = lines[i + 1].split()
            n = int(head[0]) if head and head[0].isdigit() else 0
            cur, lang = (tuple(head[1:1 + n]), {}), 'en'
            out.append(cur)
            if variants is not None:
                var = (cur[0], {})
                variants.append(var)
            if handlers is not None:
                hand = (cur[0], [])
                handlers.append(hand)
            if every is not None:
                each = (cur[0], {})
                every.append(each)
            i += 2
            continue
        if cur is not None and line.startswith('lang '):
            lang = CSD_LANGS.get(line[5:].strip().strip('"'))
            i += 1
            continue
        if cur is not None and line.isdigit():
            count = int(line)
            for v in lines[i + 1:i + 1 + count]:
                a, b = v.find('"'), v.rfind('"')
                if lang and 0 <= a < b:
                    t = unmark(v[a + 1:b])
                    if t not in cur[1].setdefault(lang, []):
                        cur[1][lang].append(t)
                    if negated is not None and 'negate' in v[b + 1:].split():
                        neg = negated.setdefault(lang, {}).setdefault(' '.join(cur[0]), [])
                        if t not in neg:
                            neg.append(t)
                    if var is not None:
                        var[1].setdefault(lang, []).append((t, v[:a].split()[:len(cur[0])], 'negate' in v[b + 1:].split()))
                    if hand is not None and lang == 'en':
                        hand[1].append((t, v[:a].split()[:len(cur[0])], v[b + 1:].split()))
                    if each is not None:
                        conds = v[:a].split()
                        each[1].setdefault(lang, []).append((t, conds[:len(cur[0])], v[b + 1:].split() + [
                            w for w in conds[len(cur[0]):] if w in CSD_ASIDE]))
            i += 1 + count
            continue
        i += 1
    return out


def csd_accepts(cond, value):
    """Подходит ли значение value условию варианта описания игры на один стат: «#» — любое, «N» — ровно N, «N|#» — от N,
    «#|N» — до N, «N|M» — от N до M, «!N» — не N. Непонятное условие — нет."""
    c = (cond or '').strip()
    try:
        if c == '#':
            return True
        if c.startswith('!'):
            return value != int(c[1:])
        if '|' in c:
            lo, hi = c.split('|', 1)
            return (lo == '#' or int(lo) <= value) and (hi == '#' or value <= int(hi))
        return value == int(c)
    except ValueError:
        return False


def csd_range(cond):
    """Условие варианта как (от, до) — вид условий таблицы текстов (build_stat_texts, conds); «любое» и «не N» — (None,
    None)."""
    c = (cond or '').strip()
    try:
        if '|' in c:
            lo, hi = c.split('|', 1)
            return (None if lo == '#' else int(lo), None if hi == '#' else int(hi))
        if c not in ('#',) and not c.startswith('!'):
            return int(c), int(c)
    except ValueError:
        pass
    return None, None


# домены свойств предметов: вещи и сущности, очернённые, самоцветы, флаконы и обереги
ZERO_PROPS = ('item', 'desecrated', 'misc', FLASK_DOMAIN)


def item_props(mods):
    """Свойства предметов из mods.json: префиксы и суффиксы вещей и сущностей (домен item), очернённые (desecrated),
    самоцветов (misc), флаконов и оберегов (flask). -> [список кодов статов свойства]."""
    return [[s['id'] for s in m.get('stats') or () if isinstance(s, dict) and s.get('id')]
            for m in (mods or {}).values() if isinstance(m, dict) and m.get('domain') in ZERO_PROPS
            and m.get('generation_type') in ('prefix', 'suffix')]


def add_zero_texts(texts, formats, conds, variants, mods):
    """Строки свойств, чей стат игра описывает ключом из нескольких статов, а свойство несёт часть из них (задание 3,
    вторая часть, 16.12.2026). Так описание игры и работает: стата, которого у предмета нет, нет и в числах — он ноль, и
    игра пишет вариант строки, чьи условия этот ноль принимают. «% увеличения физического урона» — ключ
    «local_physical_damage_+% local_weapon_no_physical_damage»: у свойства только первый стат, второй — ноль, вариант
    «1|# 0» — «{0}% increased [Physical] Damage»; без этого правила у трёх семейств вещей (оружие: физ. урон %, он же с
    меткостью; болты самострела) не было строк — ни на странице, ни в копии предмета. Правило общее, не список.

    Для свойств предметов (item_props), у стата которых в таблице текстов нет ключа из одних их статов: описание игры с
    этим статом (variants — parse_csd; стат игра держит в одном описании), его варианты, у которых условие каждого
    недостающего стата принимает 0 (csd_accepts) и шаблон не зовёт число недостающего ({N}), — ключ из тех статов
    описания, что свойство несёт (в порядке описания). В texts — английские написания (сначала то, где есть место числа:
    строка свойства пишется с числом), в formats — вид первого числа, в conds — условия на числа статов ключа.
    -> {ключ: {'by': {язык: [шаблоны]}, 'neg': {язык: [шаблоны negate]}}} — для слоёв языка (build_client_layers)."""
    by_stat = {}
    for key in texts:
        for s in key.split():
            by_stat.setdefault(s, []).append(key)
    desc_of = {}
    for ids, by in variants or ():
        for s in ids:
            desc_of.setdefault(s, (ids, by))        # стат — в первом описании, где он есть (повторы описания — те же)
    out = {}
    for stats in item_props(mods):
        have = set(stats)
        for s in stats:
            if any(set(k.split()) <= have for k in by_stat.get(s, ())):
                continue                        # есть ключ из одних статов свойства
            ids, by = desc_of.get(s) or ((), {})
            missing = [n for n, x in enumerate(ids) if x not in have]
            if not missing or not by.get('en'):
                continue
            key = ' '.join(x for x in ids if x in have)
            if key in out or key in texts:
                continue

            def zero(var):
                t, cond, _neg = var
                return (len(cond) == len(ids) and all(csd_accepts(cond[n], 0) for n in missing)
                        and not any('{%d' % n in t for n in missing))

            def first_number(rows):
                at = next((i for i, r in enumerate(rows) if '{' in r[0]), 0)
                return rows[at:at + 1] + rows[:at] + rows[at + 1:]
            picked = {lang: first_number([v for v in vs if zero(v)]) for lang, vs in by.items()}
            picked = {lang: vs for lang, vs in picked.items() if vs}
            if not picked.get('en'):
                continue
            shapes = []
            for t, _c, _n in picked['en']:
                sh = placeholders_to_shape(t.replace('\\n', '\n'))
                if sh and sh not in shapes:
                    shapes.append(sh)
            if not shapes:
                continue
            texts[key] = shapes
            by_stat.setdefault(s, []).append(key)
            for x in key.split():
                if x != s:
                    by_stat.setdefault(x, []).append(key)
            if formats is not None:
                t = next((t for t, _c, _n in picked['en'] if '{' in t), picked['en'][0][0])
                m = RE_FMT.search(re.sub(r'\{(\d*)(?::([^}]*))?\}',
                                         lambda g: '+#' if (g.group(2) or '').startswith('+') else '#', t))
                formats[key] = m.group(0) if m else '#'
            if conds is not None:
                keep_at = [n for n, x in enumerate(ids) if x in have]
                conds[key] = [(placeholders_to_shape(t.replace('\\n', '\n')), [csd_range(c[n]) for n in keep_at])
                              for t, c, _n in picked['en']]
            out[key] = {'by': {lang: [t for t, _c, _n in vs] for lang, vs in picked.items()},
                        'neg': {lang: [t for t, _c, neg in vs if neg] for lang, vs in picked.items()
                                if any(neg for _t, _c, neg in vs)}}
    return out


def item_prop_keys(mods, texts):
    """Ключи строк свойств предметов (item_props) — по одному на каждый стат свойства: самый полный ключ таблицы текстов
    из одних статов свойства (как text_lines, только без «нет текста у одного стата — нет строк у всего свойства»). Их
    строки нужны в слоях языка каталога на всех языках клиента, даже если свойство не стоит ни на одной странице весов
    каталога (раздел сайта «Свойства» показывает все классы)."""
    by_stat = {}
    for key in texts:
        for s in key.split():
            by_stat.setdefault(s, []).append(key)
    out = set()
    for stats in item_props(mods):
        have = set(stats)
        for s in stats:
            fit = [k for k in by_stat.get(s, ()) if set(k.split()) <= have]
            if fit:
                out.add(max(fit, key=lambda k: len(k.split())))
    return out


# Свойства уникальных предметов этой игры — по имени записи Mods. В той же таблице лежат и свойства уникальных первой части
# («…Unique__1», «…UniqueRing16»): ещё 1100 строк, которых во второй нет ни на одной вещи. Своим игра даёт имя с «Unique» в
# начале, а свойствам, в которые обмотки для рук превращают уникальные перчатки, — с «HandWrapsUnique»; «…UNUSED» — её же
# пометка: на предметах такого нет (25.12.2026).
RE_UNIQUE_MOD = re.compile(r'(?:HandWraps)?Unique(?!.*UNUSED)')
# Перешли из первой части вместе с предметом, под прежним именем: «Контролируемая метаморфоза (Controlled Metamorphosis)».
# Остальные такие знает Exiled Exchange 2. Чьей-то строки в каталоге нет — скажет проверка по списку уникальных сайта
# (test_build.py, UniqueLinesRealTest).
OLD_UNIQUE_MODS = ('JewelRingRadiusValuesUnique__1', 'JewelRingRadiusValuesUnique__2')


def unique_props(mods):
    """Свойства уникальных предметов этой игры: [список кодов статов свойства]."""
    return [[s['id'] for s in m.get('stats') or () if isinstance(s, dict) and s.get('id')]
            for mid, m in (mods or {}).items() if isinstance(m, dict) and m.get('generation_type') == 'unique'
            and m.get('domain') in ZERO_PROPS and (RE_UNIQUE_MOD.match(mid) or mid in OLD_UNIQUE_MODS)]


def unique_prop_keys(mods, texts):
    """Ключи строк уникальных предметов (unique_props) — по одному на каждый стат свойства: самый полный ключ из одних его
    статов, а нет такого — описание игры целиком: «Не наносит физический урон» у предмета с одним
    local_weapon_no_physical_damage пишет описание «local_physical_damage_+% local_weapon_no_physical_damage». Второго ключа
    с теми же словами (add_zero_texts) здесь не заводят: он спорил бы с первым. Стат без текста игра не пишет."""
    by_stat, out = {}, set()
    for key in texts:
        for s in key.split():
            by_stat.setdefault(s, []).append(key)
    for stats in unique_props(mods):
        have = set(stats)
        for s in stats:
            keys = by_stat.get(s) or ()
            fit = [k for k in keys if set(k.split()) <= have]
            if keys:
                out.add(max(fit, key=lambda k: len(k.split())) if fit else keys[0])
    return out


def build_stat_lines(folder):
    """Шаблоны текстов свойств по языкам: {язык: {коды свойств через пробел: [шаблоны]}} из описаний свойств игры
    (dat/stat_descriptions.csd.gz). По ним строка награды в логе («+10% к сопротивлению холоду») находит коды
    свойств на любом языке клиента; нет файла — {}."""
    if not folder:
        return {}
    path = Path(folder) / 'dat' / 'stat_descriptions.csd.gz'
    if not path.is_file():
        return {}
    import gzip
    out = {}
    for ids, by_lang in parse_csd(gzip.decompress(path.read_bytes()).decode('utf-16')):
        if not ids:
            continue
        key = ' '.join(ids)
        for lang, temps in by_lang.items():
            out.setdefault(lang, {})[key] = temps
    return out


# Подписи копии предмета (Ctrl+C) в таблице строк игры ClientStrings: поле слоя -> код строки
COPY_STRINGS = {
    'class': 'ItemDisplayStringClass', 'rarity': 'ItemDisplayStringRarity', 'ilvl': 'ItemDisplayStringItemLevel',
    'unidentified': 'ItemPopupUnidentified', 'corrupted': 'ItemPopupCorrupted', 'twice': 'ItemPopupDoubleCorrupted',
    'cannot': 'ItemPopupCannotUseItem', 'unscalable': 'DescriptionLabelFixedValueStat',
    'prefix': 'ModDescriptionLinePrefix', 'suffix': 'ModDescriptionLineSuffix', 'implicit': 'ModDescriptionLineImplicit',
    'enchant': 'ModDescriptionLineEnchantmentImplicit', 'corruptionEnchant': 'ModDescriptionLineCorruptedImplicit',
    'uniqueMod': 'ModDescriptionLineUnique', 'crafted': 'ModDescriptionLineCrafted', 'fractured': 'ModDescriptionLineFractured',
    'desecrated': 'ModDescriptionLineDesecrated', 'tier': 'ModDescriptionLineTier', 'rank': 'ModDescriptionLineRank',
    # нераскрытое очернённое свойство (кость брошена, свойство не раскрыто): строка без чисел вместо строки свойства
    'veiledPrefix': 'ItemDisplayVeiledPrefix', 'veiledSuffix': 'ItemDisplayVeiledSuffix',
    # радиус утерянного самоцвета: «Радиус: Средний»
    'radius': 'JewelRadiusLabel'}
# Строки подсказки флакона и оберега в копии (Ctrl+C) — в слое языка copy.flask: поле -> коды строк ClientStrings (у
# многих — форма для одной и для многих единиц: «… за {1} сек.»). Места чисел — {0}, {1}, как в таблице игры.
#   life / mana — «Восстанавливает {0} здоровья за {1} сек.»; lifeEvery / manaEvery — «… каждые {1} сек.»;
#   lasts — «Длится {0} сек.» (оберег); consumes — «Расходует {0} из {1} зарядов при использовании»;
#   has — «Содержит зарядов: {0}»; hasOf — «Содержит {0} из {1} зарядов»; guard — «Предотвращает получение {0} урона от
#   ударов»; drink / charm — описание флакона и оберега (секция-подсказка в конце копии); slots — «Ячейки оберегов»
#   (подпись числа ячеек пояса).
FLASK_STRINGS = {
    'life': ('ItemDisplayFlaskLifeRecovery1Second', 'ItemDisplayFlaskLifeRecoveryNSeconds'),
    'lifeEvery': ('ItemDisplayFlaskLifeRecoveryPer1Second', 'ItemDisplayFlaskLifeRecoveryPerNSeconds'),
    'mana': ('ItemDisplayFlaskManaRecovery1Second', 'ItemDisplayFlaskManaRecoveryNSeconds'),
    'manaEvery': ('ItemDisplayFlaskManaRecoveryPer1Second', 'ItemDisplayFlaskManaRecoveryPerNSeconds'),
    'lasts': ('ItemDisplayFlaskBuffDuration1Second', 'ItemDisplayFlaskBuffDurationNSeconds'),
    'consumes': ('ItemDisplayChargesConsumptionOnUse1Charge', 'ItemDisplayChargesConsumptionOnUseNCharges'),
    'has': ('ItemDisplayCharges1Charge', 'ItemDisplayChargesNCharges'),
    'hasOf': ('ItemDisplayChargesCurrentOfMax1', 'ItemDisplayChargesCurrentOfMaxN'),
    'guard': ('ItemDisplayFlaskGuardAmount',),
    'drink': ('ItemDescriptionFlask',),
    'charm': ('ItemDescriptionFlaskUtility1',),
    'slots': ('ItemDisplayBeltCharmSlots',)}
# Слова размера радиуса самоцвета («Радиус: Средний»): код в каталоге -> строка ClientStrings
RADIUS_SIZES = {'verySmall': 'JewelRadiusVerySmall', 'small': 'JewelRadiusSmall', 'mediumSmall': 'JewelRadiusMediumSmall',
                'medium': 'JewelRadiusMedium', 'mediumLarge': 'JewelRadiusMediumLarge', 'large': 'JewelRadiusLarge',
                'veryLarge': 'JewelRadiusVeryLarge', 'massive': 'JewelRadiusMassive', 'variable': 'JewelRadiusVariable'}
RARITY_STRINGS = {'normal': 'ItemDisplayStringNormal', 'magic': 'ItemDisplayStringMagic', 'rare': 'ItemDisplayStringRare',
                  'unique': 'ItemDisplayStringUnique', 'gem': 'ItemDisplayStringGem', 'currency': 'ItemDisplayStringCurrency'}
# Свойства предмета в копии («Броня: 358») и слова требований («Требуется: Уровень 36, 54 Сила»)
PROP_STRINGS = {'ItemDisplayArmourArmour': 'armour', 'ItemDisplayArmourEvasionRating': 'evasion',
                'ItemDisplayArmourEnergyShield': 'energy_shield', 'ItemDisplayArmourWard': 'ward',
                'ItemDisplayShieldBlockChance': 'block',
                'ItemDisplaySpiritValue': 'spirit', 'Quality': 'quality',
                # оружие: «Физический урон: 15-38», «Атак в секунду: 1.84» (planner/weapondmg.py)
                'ItemDisplayWeaponPhysicalDamage': 'phys_damage', 'ItemDisplayWeaponElementalDamage': 'elem_damage',
                'ItemDisplayWeaponFireDamage': 'fire_damage', 'ItemDisplayWeaponColdDamage': 'cold_damage',
                'ItemDisplayWeaponLightningDamage': 'lightning_damage', 'ItemDisplayWeaponChaosDamage': 'chaos_damage',
                'ItemDisplayWeaponCriticalStrikeChance': 'crit_chance',
                'ItemDisplayWeaponAttacksPerSecond': 'attacks_per_second'}
WORD_STRINGS = {'sockets': 'ItemDisplayStringSockets', 'requires': 'ItemRequirementsLabel', 'level': 'Level',
                'str': 'SupportGemCountShortStrength', 'dex': 'SupportGemCountShortDexterity',
                'int': 'SupportGemCountShortIntelligence'}
# Слова интерфейса игры, которыми помощник крафта называет место и кнопку игры: раскрытие очернённого свойства — окно
# «Колодец душ» и его кнопка «Раскрыть» (поле слоя -> коды строк ClientStrings с одним английским текстом). Берётся
# первая строка, которую клиент языка перевёл: турецкий клиент игры 1.0 пишет окно по-английски «The Well of Souls»,
# а сам колодец в мире, место на карте и задание — «Ruhlar Çukuru»; у остальных языков обе строки одинаковы
UI_STRINGS = {'well': ('UnveilingUITitle', 'AbyssWellInteractableText'), 'reveal': ('UnveilingWindowUnveilButton',)}
RE_UI_TAG = re.compile(r'<[^<>]*>')


def ui_text(text):
    """Строка таблицы ClientStrings без разметки: [Corrupted|Осквернено] -> Осквернено, <italic>{…} -> …
    Места для подстановки ({0}, {1}) остаются."""
    t = re.sub(r'\{(\d+)\}', lambda m: '\x00%s\x01' % m.group(1), unmark(text))
    t = RE_UI_TAG.sub('', t).replace('{', '').replace('}', '')
    t = t.replace('\x00', '{').replace('\x01', '}')
    return ' '.join(t.split()) if t.strip() else ''


def ui_word(ui, ui_en, ids):
    """Слово интерфейса языка из строк ids: первая, которую клиент перевёл (текст не тот, что у английского клиента);
    не перевёл ни одной — первая, как она есть (её клиент и пишет)."""
    texts = [ui_text(ui.get(sid)) for sid in ids]
    for sid, got in zip(ids, texts):
        if got and got != ui_text(ui_en.get(sid)):
            return got
    return texts[0] if texts else ''


RE_NAME_TAG = re.compile(r'<[^<>{}]*>\{([^{}]*)\}')
# Турецкий клиент пишет у названия предмета две формы (у игры 1.0 — 1480 названий BaseItemTypes): притяжательную — её игра
# ставит в составное имя («Balina Yüzüğü»), и обычную: «<if:possessive>{Yüzüğü}<else>{Yüzük}». Название — обычная форма;
# притяжательная — possessive_name (по ней F2 узнаёт базу в имени волшебного предмета). Без этого правила обе формы
# склеивались: «YüzüğüYüzük».
RE_POSSESSIVE = re.compile(r'<if:possessive>\{([^{}]*)\}<else>\{([^{}]*)\}')


def plain_name(text):
    """Название из таблицы игры без разметки клиента: «<size:37>{ระเบิดน้ำแข็ง}» -> «ระเบิดน้ำแข็ง»;
    «<if:possessive>{Yüzüğü}<else>{Yüzük}» -> «Yüzük» (обычная форма)."""
    t = RE_POSSESSIVE.sub(r'\2', text or '')
    while True:
        u = RE_NAME_TAG.sub(r'\1', t)
        if u == t:
            break
        t = u
    return ' '.join(RE_UI_TAG.sub('', t).split())


def possessive_name(text):
    """Притяжательная форма названия из таблицы игры («<if:possessive>{Yüzüğü}<else>{Yüzük}» -> «Yüzüğü»); у названия её
    нет — None."""
    if not text or '<if:possessive>' not in text:
        return None
    return plain_name(RE_POSSESSIVE.sub(r'\1', text)) or None


def plain_link(text):
    """Название без ссылок клиента на понятия игры: «Гнездо для [Jewel|самоцвета]» -> «Гнездо для самоцвета» —
    так его показывает игра (узел дерева, строка интерфейса)."""
    return ' '.join(unmark(text).split())


def placeholders_to_shape(template):
    """Шаблон описания свойства -> написание каталога: места для чисел — # (знак + у «{0:+d}»), без разметки."""
    t = re.sub(r'\{(\d*)(?::([^}]*))?\}', lambda m: '+#' if (m.group(2) or '').startswith('+') else '#', template)
    # число прямо в тексте шаблона («倒した敵1体ごとに…») — тоже #: копия предмета заменяет так все числа
    t = re.sub(r'\d+(?:[.,]\d+)?', '#', t)
    return shape(t)


def item_text_keys(cat):
    """Ключи строк свойств, которые бывают на предметах: строки аффиксов, собственных свойств, рун, путевых
    камней и всё, что знает слой Exiled Exchange 2. Остальные описания игры (умения, атлас, механики) копии не
    нужны — в слой языка клиента они не идут."""
    keep = set()
    for pack in (cat.get('lang') or {}).values():
        keep |= set(pack.get('stats') or {})

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ('lines', 'line', 'keys', 'key'):
                    keep.update(x for x in ([v] if isinstance(v, str) else v if isinstance(v, list) else []) if isinstance(x, str))
                walk(v)
        elif isinstance(o, list):
            for x in o:
                walk(x)
    # craft — страницы весов «Крафта»: строки очернённых свойств (их нет среди семейств аффиксов); у файлов Exiled
    # Exchange 2 под 1.0 английская строка части из них другая, и без описаний игры они оставались без текста — в
    # «Крафте» вместо строки стоял бы ключ (12.12.2026: 5 строк арбалета и новая строка фокуса)
    # flasks — строки свойств уникальных флаконов и оберегов и устаревших суффиксов (build_flasks): их нет в семействах
    for part in ('mods', 'implicits', 'augments', 'waystones', 'jewels', 'craft', 'flasks'):
        walk(cat.get(part))
    # свойства исключений правил рук («Кровь гиганта» — узел дерева и строка уникального предмета): копия такого
    # предмета должна включать исключение и без записи Exiled Exchange 2 (у файлов под 1.0 её отдельной записи нет —
    # 12.12.2026 строка ушла из слоя языка, копия Treefingers исключение не включала)
    for e in (cat.get('hands') or {}).get('exceptions') or ():
        keep.update(s for s in e.get('stats') or () if isinstance(s, str))
    return keep


def base_key(path):
    """Путь базы без общей приставки и без регистра: в каталоге «Rings/RingDemigods1», в таблице игры
    «Metadata/Items/Rings/RingDemigods1»."""
    low = (path or '').lower()
    return low[len('metadata/items/'):] if low.startswith('metadata/items/') else low


def recipe_nodes(folder):
    """Номера узлов дерева (PassiveSkillGraphId, строкой), которые даёт зачарование амулета, — из рецептов самой игры:
    dat/BlightCraftingResults.PassiveSkill — номер строки PassiveSkills у итога рецепта. В 1.0.0.2 это ровно те 960
    узлов, у которых выгрузка дерева GGG называет рецепт. Нет одной из таблиц — пусто."""
    results, skills = read_dat(folder, 'BlightCraftingResults'), read_dat(folder, 'PassiveSkills')
    if not results or not skills:
        return []
    graph = dat_column(skills, 'PassiveSkillGraphId', 'en') if 'PassiveSkillGraphId' in skills['columns'] else None
    rows = dat_column(results, 'PassiveSkill', 'en') if 'PassiveSkill' in results['columns'] else None
    if not graph or not rows:
        return []
    return sorted({str(graph[r]) for r in rows
                   if isinstance(r, int) and not isinstance(r, bool) and 0 <= r < len(graph) and graph[r]})


def gem_names(gems, names, granted=()):
    """Названия камней на одном языке клиента: ({English: местное}, {English: [другие местные]}). gems — камни каталога
    {код: запись}, names — {путь предмета игры: название на этом языке}, granted — коды умений, которые дают базы предметов.

    Имя в игре — у кода камня, а план и страницы знают камень по английскому названию, и одно английское бывает у нескольких
    записей: у камня поддержки «Кратер (Crater)» и у умения, которое он вызывает (его игра не перевела); у камня поддержки и умения
    посоха «Unleash». Имя даёт запись, которую видит игрок: камень, который огранивают (level), за ним — умение восхождения или
    предмета; из таких — переведённая; из равных — последняя. Раньше побеждала просто последняя, и «Кратер» был «Crater (Crater)»
    (23.12.2026). Имена остальных записей — вторым словарём (gemsOther слоя языка): клиент пишет их в строке «Дарует умение»
    предмета, и по ним умение только узнают (planner/gamedata.py, grant_lines)."""
    best, every = {}, {}
    for path, local in names.items():
        gid = path.rsplit('/', 1)[-1]
        gem, local = gems.get(gid) or {}, plain_name(local)
        en = gem.get('name')
        if not en or not local:
            continue
        rank = (bool(gem.get('level')), bool(gem.get('ascendancy')) or gid in granted, local != en)
        if en not in best or rank >= best[en][0]:
            best[en] = (rank, local)
        every.setdefault(en, set()).add(local)
    main = {en: local for en, (_rank, local) in best.items()}
    return main, {en: sorted(got - {main[en], en}) for en, got in sorted(every.items()) if got - {main[en], en}}


def base_names(bases, names):
    """Названия баз на одном языке клиента: ({English: местное}, {English: притяжательная форма}, {English: {другое местное: [записи]}}).
    bases — базы каталога {путь: запись}, names — {путь предмета игры: название на этом языке}.

    Имя в игре — у записи, а план и страницы знают базу по английскому названию, и записей с ним бывает несколько, с разными местными
    именами: Shrine Sceptre падает «Храмовым скипетром», а «Скипетр святыни» — запись под один уникальный предмет, её не находят. Имя
    даёт запись, что падает (basepick.falling); у базы, сделанной из другой («Runeforged …», сама она не падает), — сделанная из
    падающей: её путь — путь той базы и «Verisium». Имён всё ещё несколько — самое частое, из равных — первой записи: её уровень и
    картинку показывает плитка (basepick.named). До 24.12.2026 побеждала просто последняя запись.
    Притяжательная форма (турецкий: «… Yüzüğü» в имени волшебного предмета) — где она другая. Имена остальных записей — третьим
    словарём (basesOther слоя языка), каждое — со своими записями: по имени предмет узнают, по записи зовут его самого
    (planner/basepick.py: names, own_name). Своя притяжательная форма у такой записи — там же, с пустым списком: одна она не имя."""
    by_key, ids = {base_key(p): n for p, n in names.items()}, {}
    local = {rid: plain_name(by_key.get(base_key(rid))) for rid in bases}
    for rid, b in bases.items():
        if local[rid]:
            ids.setdefault(b['name'], []).append(rid)

    def shown(en):
        """Записи, чьим именем зовут базу en."""
        own = [b['id'] for b in basepick.falling([dict(bases[rid], id=rid) for rid in ids.get(en) or ()])]
        plain = next((en[len(m):] for m in basepick.MADE if en.startswith(m)), None)
        if plain and len(own) > 1:
            made = tuple(rid + 'Verisium' for rid in shown(plain))
            own = [rid for rid in own if rid.startswith(made)] or own
        return own

    main, forms, other = {}, {}, {}
    for en, recs in ids.items():
        main[en] = collections.Counter(local[rid] for rid in shown(en)).most_common(1)[0][0]
        said = {rid: possessive_name(by_key[base_key(rid)]) for rid in recs}
        form = next((said[rid] for rid in recs if local[rid] == main[en] and said[rid] not in (None, main[en])), None)
        if form:
            forms[en] = form
        rest = {}
        for rid in recs:
            if local[rid] != main[en]:
                rest.setdefault(local[rid], []).append(rid)
        for word in said.values():
            if word not in (None, main[en], form):
                rest.setdefault(word, [])
        if rest:
            other[en] = rest
    return main, forms, other


def one_base_name(names, layers):
    """Таблица названий (build_names) зовёт базу тем же именем, что слой языка: у базы с несколькими именами таблица считает голоса
    записей и падающую от прочих не отличает, а страница и сайт читают то слой, то таблицу. names — {язык: {names, nodes}}, layers —
    {язык: слой}. Другую вещь с тем же английским названием не трогает: её имени среди имён базы нет."""
    for lang, pack in names.items():
        layer = layers.get(lang) or {}
        for en, other in (layer.get('basesOther') or {}).items():
            if pack['names'].get(en) in other:
                pack['names'][en] = layer['bases'][en]


def name_item_skills(cat, folder, skills):
    """Умения, которые дают предметы, — именами, какими их пишет клиент на самом предмете. У умения в игре два имени: камня
    (BaseItemTypes) и самого умения (ActiveSkills), и на части языков они разные: «Lightless Stalker» и «Бессветный охотник». В строке узла
    дерева клиент пишет имя камня, а в строке предмета «Дарует умение» — имя умения (23.12.2026: 14 строк дерева GGG из 14 и 15 строк
    предметов сайта торговли из 15, где эти имена разные). До этой правки каталог знал только имена камней, и такую строку в копии
    предмета программа не узнавала: по-французски у 55 умений из 214.

    Умение, которое игрок видит только на предмете (его не огранивают, его не даёт восхождение), зовётся в слое языка (gems) именем
    умения, если клиент его перевёл. Слово, занятое камнем поддержки или уникальным предметом («Requiem»), остаётся за ними, а имя
    умения — в gemsOther: по нему умение узнают и зовут там, где известно, что это умение (planner/gamedata.py: grant_lines, skill_twins).
    По-русски уникальный предмет слова не занимает: план пишет русское имя каждого. Прежнее имя и имена остальных умений предметов —
    тоже в gemsOther. Связь — по коду: active_skill.id первого умения камня (skills.json). Возвращает, сколько камней умений предметов
    с кодом; нет таблицы ActiveSkills или кодов в источниках — 0, имена остаются, как были."""
    tab, gems = read_dat(folder, 'ActiveSkills'), cat['gems']
    at = {str(x): n for n, x in enumerate(tab['columns']['Id'])} if tab else {}
    bases = {str(t) for b in cat['bases'].values() for t in b.get('grants') or ()}
    uniques = {x.get('skill') for u in cat['uniques'].values() for x in u.get('grants') or () if isinstance(x, dict)}
    rows = {}                                   # английское название -> строки ActiveSkills его записей
    for gid, g in gems.items():
        if g.get('type') != 'support' and (gid in bases or g.get('name') in uniques):
            rec = (skills or {}).get(next(iter(g.get('skills') or ()), None)) or {}
            n = at.get((rec.get('active_skill') or {}).get('id'))
            if n is not None:
                rows.setdefault(g['name'], []).append(n)
    taken = {g.get('name') for g in gems.values() if g.get('level') or g.get('ascendancy') or g.get('type') == 'support'}
    english = dat_column(tab, 'DisplayedName', 'en') if rows else None
    for lang, layer in cat['lang'].items() if rows else ():
        local, names = dat_column(tab, 'DisplayedName', lang), layer.get('gems')
        if not local or not names:
            continue
        other = dict(layer.get('gemsOther') or {})
        for en in sorted(rows):
            said = [(plain_name(local[n]), plain_name(english[n])) for n in rows[en]]
            said = [(x, x != word) for x, word in said if x and '{' not in x]
            free = en not in taken and (lang == 'ru' or en not in cat['uniques'])
            new = [x for x, translated in said if translated and free]
            was, now = names.get(en), max(new, key=new.count) if new else names.get(en)
            if now:
                names[en] = now
            more = ({x for x, _t in said} | {was} | set(other.get(en) or ())) - {now, en, None}
            if more:
                other[en] = sorted(more)
        if other:
            layer['gemsOther'] = {en: other[en] for en in sorted(other)}
    return sum(len(x) for x in rows.values())


def build_client_layers(folder, cat, descs, negated, anoint_nodes, extra_keys=(), last_keys=()):
    """Слой языка клиента из таблиц самой игры — для каждого из её языков: {язык: слой}.

    bases / gems — английское название -> на языке клиента (BaseItemTypes; у одноимённых записей — base_names и gem_names,
    имена остальных — basesOther и gemsOther: по ним предмет узнают); stats / less — написания строк свойств
    по ключу каталога (описания свойств игры); classes — класс предмета словом клиента -> класс игры (ItemClasses);
    heroClasses — класс и вознесение героя: имя из данных дерева -> слово клиента (Characters, Ascendancy);
    anoint — строка «Активирует {0}» и названия узлов (PassiveSkills) для тех узлов, что зачаровываются;
    props, words, copy — подписи копии предмета (ClientStrings). Так копия предмета читается на любом языке клиента.
    ui — слова интерфейса игры (ClientStrings), которыми помощник крафта называет место и кнопку игры.
    Строки свойств — по ключам того, что бывает на предметах (item_text_keys), и extra_keys (ключи всех свойств
    предметов — item_prop_keys), а за ними — last_keys (строки уникальных — unique_prop_keys): на одни и те же слова у двух
    строк первой остаётся обычная. У описания нет блока этого языка — написания основного блока, английские: так пишет
    строку и клиент на этом языке (16.12.2026 в описаниях игры 1.0 у «увеличения бонусов форм» нет русского, французского,
    испанского и португальского блока, у «больше урона от чар» жезла, посоха и фокуса — французского; в русских данных
    торговли GGG та же строка «Surpassing chance to Pierce» — английская, и внутри русской обёртки радиуса). Такие ключи —
    в gameEnglish слоя этого языка (по алфавиту): у игры строки этого языка нет — не пропуск каталога."""
    tabs = {n: read_dat(folder, n) for n in ('ClientStrings', 'BaseItemTypes', 'ItemClasses', 'Characters', 'Ascendancy',
                                             'PassiveSkills')}
    if not all(tabs.values()):
        return {}
    col = lambda t, c, lang: dat_column(tabs[t], c, lang) or dat_column(tabs[t], c, 'en')
    langs = sorted(set(tabs['ClientStrings']['columns']['Text']))
    first = item_text_keys(cat) | set(extra_keys or ())
    keep = first | set(last_keys or ())
    by_desc = {' '.join(ids): by for ids, by in descs}       # описание свойства игры по ключу строки
    rows = [(' '.join(ids), by) for ids, by in descs]
    rows = [x for x in rows if x[0] in first] + [x for x in rows if x[0] in keep and x[0] not in first]
    granted = {str(t) for b in cat['bases'].values() for t in b.get('grants') or ()}     # умения, которые дают базы предметов
    out = {}
    ui_en = dict(zip(tabs['ClientStrings']['columns']['Id'], col('ClientStrings', 'Text', 'en')))
    for lang in langs:
        ui = dict(zip(tabs['ClientStrings']['columns']['Id'], col('ClientStrings', 'Text', lang)))
        names = dict(zip(tabs['BaseItemTypes']['columns']['Id'], col('BaseItemTypes', 'Name', lang)))
        bases, possessive, bases_other = base_names(cat['bases'], names)
        gems, gems_other = gem_names(cat['gems'], names, granted)
        stats, less, english = {}, {}, set()
        for key, by in rows:
            # нет блока этого языка — основной (английский): его пишет клиент; у повтора описания (в файле игры их 21) — не
            # поверх написаний, уже взятых из блока этого языка
            own = lang if by.get(lang) else 'en'
            if own != lang and key in stats:
                continue
            shapes = []
            for t in by.get(own, []):
                sh = placeholders_to_shape(t)
                if sh and sh not in shapes:
                    shapes.append(sh)
            if shapes:
                stats[key] = shapes
                if own != lang:
                    english.add(key)
                else:
                    english.discard(key)
            neg = [placeholders_to_shape(t) for t in (negated.get(own) or {}).get(key, [])]
            if neg:
                less[key] = sorted(set(neg))
        # строки радиуса утерянного самоцвета (radius_key): обёртка игры на этом языке («Малые пассивные умения в радиусе
        # также дают: {0}») вокруг написаний строки свойства
        for key in sorted(k for k in keep if radius_inner(k)[0]):
            kind, inner = radius_inner(key)
            wrap = ui_text(ui.get(RADIUS_STRINGS[kind]))
            if '{0}' not in wrap:
                continue
            own = lang if by_desc.get(inner, {}).get(lang) else 'en'
            shapes = []
            for t in by_desc.get(inner, {}).get(own, []):
                sh = placeholders_to_shape(wrap.replace('{0}', t))
                if sh and sh not in shapes:
                    shapes.append(sh)
            if shapes:
                stats[key] = shapes
            neg = [placeholders_to_shape(wrap.replace('{0}', t)) for t in (negated.get(own) or {}).get(inner, [])]
            if neg:
                less[key] = sorted(set(neg))
        classes = {plain_name(n): cid for cid, n in zip(tabs['ItemClasses']['columns']['Id'], col('ItemClasses', 'Name', lang))
                   if plain_name(n)}
        hero = {}
        for t in ('Characters', 'Ascendancy'):
            for en, local in zip(col(t, 'Name', 'en'), col(t, 'Name', lang)):
                if en and plain_name(local):
                    hero[en] = plain_name(local)
        skills = dict(zip([str(x) for x in tabs['PassiveSkills']['columns']['PassiveSkillGraphId']],
                          col('PassiveSkills', 'Name', lang)))
        line = next((t for ids, by in descs if ids == ('mod_granted_passive_hash',) for t in by.get(lang, [])), None)
        anoint = {'line': line, 'nodes': {n: skills[n] for n in anoint_nodes if skills.get(n)}} if line else {}
        copy = {k: ui_text(ui.get(sid)) for k, sid in COPY_STRINGS.items() if ui_text(ui.get(sid))}
        copy['unscalable'] = ' ' + copy['unscalable'] if copy.get('unscalable') else None
        copy['rarities'] = {ui_text(ui.get(sid)): k for k, sid in RARITY_STRINGS.items() if ui_text(ui.get(sid))}
        copy['radii'] = {ui_text(ui.get(sid)): k for k, sid in RADIUS_SIZES.items() if ui_text(ui.get(sid))}
        # строки подсказки флакона и оберега (FLASK_STRINGS): у поля — все его формы, без повторов
        flask = {}
        for k, sids in FLASK_STRINGS.items():
            forms = list(dict.fromkeys(ui_text(ui.get(sid)) for sid in sids if ui_text(ui.get(sid))))
            if forms:
                flask[k] = forms
        copy['flask'] = flask
        props = {ui_text(ui.get(sid)): k for sid, k in PROP_STRINGS.items() if ui_text(ui.get(sid))}
        words = {}
        for k, sid in WORD_STRINGS.items():
            w = ui_text(ui.get(sid)).rstrip(':： .').strip()
            if w:
                words[k] = w if k in ('sockets', 'requires') else [w]
        ui_words = {k: w for k, ids in UI_STRINGS.items() for w in [ui_word(ui, ui_en, ids)] if w}
        out[lang] = {'bases': bases, 'gems': gems, 'stats': stats, 'less': less, 'classes': classes,
                     'heroClasses': hero, 'anoint': anoint, 'props': props, 'words': words,
                     'copy': {k: v for k, v in copy.items() if v}, 'ui': ui_words}
        if english:
            out[lang]['gameEnglish'] = sorted(english)
        if possessive:
            out[lang]['basesPossessive'] = possessive
        if bases_other:
            out[lang]['basesOther'] = bases_other
        if gems_other:
            out[lang]['gemsOther'] = gems_other
    return out


def words_behind(mine, theirs, mine_en, theirs_en):
    """Отстали ли слова Exiled Exchange 2 от клиента: mine — его написания строки свойства, theirs — клиента этой версии игры,
    mine_en и theirs_en — английские того же ключа. Да — когда английскую строку оба пишут одинаково (описание одно и то
    же), а первого написания mine клиент на этом языке не пишет. Английские разные — описания разные («Players have …» у
    строки карты), и сравнивать нечего. Числа текста и скобки разметки игры («Критические удары]») словами не считаются."""
    said = lambda forms: {search_form(re.sub(r'[\[\]]', '', x)) for x in forms or ()}      # noqa: E731
    return bool(mine and theirs) and not said(mine[:1]) & said(theirs) and bool(said((mine_en or ())[:1]) & said(theirs_en))


def merge_layer(game, ee2, extra, english=None):
    """Слой языка: таблицы игры, поверх — Exiled Exchange 2 (написания свойств складываются, названия — игры: их
    пишет сам клиент), поверх — слова, которые ведём сами (catalog/extra/lang-<язык>.json; словари дополняют).

    Порядок написаний важен: первым программа пишет строку. Первым стоит Exiled Exchange 2, а где его слова отстали от клиента
    (words_behind) — клиент: игра 1.0.1 перевела 32 строки, которые русский клиент 1.0 писал по-английски, и поправила ещё
    9, а выгрузка Exiled Exchange 2 тогда была от 1.0. Прежнее написание остаётся последним — по нему узнаётся старая копия.
    У клиента своей строки этого языка нет (gameEnglish) — перевод Exiled Exchange 2 остаётся первым. english — английские
    слои (игры, Exiled Exchange 2) до слияния; без них порядок прежний."""
    out = dict(game or {})
    bare = set(out.get('gameEnglish') or ())
    for k, v in (ee2 or {}).items():
        if k in ('stats', 'less') and isinstance(out.get(k), dict):
            merged = {key: list(sh) for key, sh in v.items()}
            theirs_en, mine_en = ((layer or {}).get(k) or {} for layer in english or ({}, {}))
            for key, sh in out[k].items():
                mine = merged.get(key, [])
                if key not in bare and words_behind(mine, sh, mine_en.get(key), theirs_en.get(key)):
                    merged[key] = list(sh) + [x for x in mine if x not in sh]
                else:
                    merged[key] = mine + [x for x in sh if x not in mine]
            out[k] = merged
        elif k in ('bases', 'gems') and isinstance(out.get(k), dict):
            out[k] = dict(v, **out[k])
        elif k == 'anoint' and out.get(k):
            continue
        else:
            out[k] = v
    for k, v in (extra or {}).items():
        out[k] = dict(out[k], **v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def way_tools():
    """catalog/statways.py — направления свойств: у каких герою лучше меньшее число (catalog/extra/stat-ways.json). Готовый
    модуль."""
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import statways
    return statways


# --- фразы игры: число свойства и число самого текста ----------------------------------------------------------------
# Копия предмета приходит одними числами: «раз в 6 секунд», «+1% … за каждые 3 камня», — и строка ищется по форме, где
# каждое число — #. В самой фразе каталога # — ТОЛЬКО место числа свойства, а число, которое игра пишет в тексте, стоит
# текстом: «раз в 6 секунд», «+1% к максимуму сопротивления огню за каждые # …». Иначе программа берёт первое число строки
# вместо числа свойства, а в своих строках ставит на место числа текста число свойства («раз в 1 секунд»). Знает это только
# сборщик — у него описание игры с условиями и всеми языками, — и раскладывает один раз, здесь (settle_phrases): читатели
# берут # как число свойства, форму поиска из фразы делают сами (planner/itemstats.py: search_form, own_line).
#
# Знак — здесь же и по той же причине. «Наоборот» (less) — фраза отрицательного числа, в которой минуса у числа нет. Решает
# описание игры: вариант с negate или слова, что игра пишет только отрицательному числу («Chance to Block is Unlucky»).
# Exiled Exchange 2 отмечает минус против СВОЕЙ английской строки, а не против стата игры: «медленнее активация проклятия» у
# него — минус, у стата curse_delay_+% — плюс. Фразу, которой язык пишет и увеличение, и уменьшение («Вызывает увеличенное
# на #% накопление оглушения»), текст не различает — различают числа свойств: минус она значит, только если плюса у стата не
# бывает ни у одного свойства.

NEGATE_WORDS = ('negate', 'divide_by_one_hundred_and_negate')      # как их раскладывает csd_hands
RE_TEXT_NUMBER = re.compile(r'\d+(?:[.,]\d+)?')
RE_COND_NUMBER = re.compile(r'-?\d+')


def search_form(text):
    """Форма поиска фразы: все числа — #, без плюса перед числом, пробелы — один. Ею же копия находит строку (по форме, где
    каждое число — #)."""
    return ' '.join(RE_TEXT_NUMBER.sub('#', (text or '').replace('\\n', '\n')).replace('+#', '#').split())


def flat(text):
    """Фраза одной строкой, чтобы сравнить: перенос описание игры пишет двумя знаками «\\n», а слой языка — настоящим."""
    return ' '.join(text.replace('\\n', '\n').split())


def csd_phrases(codes, variants):
    """Варианты описания игры на одном языке (variants — parse_csd(every=…)) — фразами, по порядку игры: [(фраза, [на каждый
    стат описания: номер его # во фразе — целым; число, которое эта фраза говорит без #, — строкой; None — фраза о стате
    молчит], знак — 'negate': число написано без минуса стата; 'words': слова, что игра пишет только отрицательному числу;
    None — число стоит со своим знаком, при каких числах статов игра пишет эту фразу — условия её файла через пробел, но
    числами строки: у секунд «1», а не «1000» миллисекунд; '' — на предмете не пишет, CSD_ASIDE)].

    # — место числа стата; число самого текста — текстом. Кроме одного случая: вариант ровно для одного значения игра пишет
    словами, и число стата в них — уже текст: «на 1 секунду позже» при «на {0} секунд позже», «Has 1 Socket». Это число
    стата, если у общего варианта с тем же порядком чисел на этом месте стоит число этого стата; общего варианта с числом
    нет — если так же, каждый своим числом, пишут стат хотя бы два таких варианта. Прочие числа — слова игры: «Дарует боевой
    раж на 4 секунды» при шансе 100."""
    rows = []
    for template, conds, words in variants or ():
        hands, tokens, auto = csd_hands(words), [], 0
        for m in RE_CSD_NUMBER.finditer(template):
            if m.group(0).startswith('{'):
                tokens.append((m.span(), int(m.group(1)) if m.group(1) else auto))
                auto += 1
            else:
                tokens.append((m.span(), m.group(0)))
        exact = {}
        for n in range(len(codes)):
            lo, hi = csd_range(conds[n] if n < len(conds) else '#')
            if (lo, hi) in ((100, None), (None, -100)):     # «от 100»: шанс, выше которого некуда, — «всегда», «нет»
                lo = hi = lo or hi
            if lo is not None and lo == hi and not any(x == n for _s, x in tokens):
                exact[n] = lo
        rows.append((template, tokens, hands, exact, conds, any(w in CSD_ASIDE for w in words)))
    # во сколько раз значение стата больше его числа в строке — пересчётом первого варианта, где это число стоит
    scale = {}
    for _t, tokens, hands, *_rest in rows:
        for x in {x for _s, x in tokens if isinstance(x, int)}:
            scale.setdefault(x, csd_scale([w for w in hands.get(x, ()) if w not in NEGATE_WORDS]))

    def told(n, value):
        """Число, которым игра пишет значение value стата n, — без знака."""
        x = abs(value) / (scale.get(n) or 1)
        return int(x) if x == int(x) else round(x, 2)

    def when(conds):
        return ' '.join(RE_COND_NUMBER.sub(lambda m: '%g' % (int(m.group(0)) / (scale.get(n) or 1)),            # noqa: B023
                                           conds[n] if n < len(conds) else '#') for n in range(len(codes)))

    def own(n, value, place, tokens):
        """Число текста на месте place — число стата n, у которого вариант принимает ровно value."""
        if not value or csd_number(tokens[place][1]) != told(n, value):
            return False
        shown = [other for _t, other, *_rest in rows if any(x == n for _s, x in other)]
        if shown:
            return any(len(other) == len(tokens) and other[place][1] == n for other in shown)
        return len({e[n] for _t, other, _h, e, *_rest in rows if e.get(n) and len(other) == len(tokens)
                    and isinstance(other[place][1], str) and csd_number(other[place][1]) == abs(e[n])}) > 1
    out = []
    for template, tokens, hands, exact, conds, aside in rows:
        text, at, places, signs, holes = '', 0, {}, set(), 0
        spans = [csd_range(conds[n] if n < len(conds) else '#') for n in range(len(codes))]
        for place, ((a, b), x) in enumerate(tokens):
            stat = x if isinstance(x, int) else next((n for n, v in exact.items() if own(n, v, place, tokens)), None)
            name = stat is not None and any(w in CSD_NAMES for w in hands.get(stat, ()))
            text += template[at:a] + (template[a:b] if stat is None else CSD_NAME if name else
                                      '+#' if isinstance(x, int) and ':+' in template[a:b] else '#')
            at = b
            if stat is not None and not name:
                places.setdefault(stat, holes)
                holes += 1
                if any(w in NEGATE_WORDS for w in hands.get(stat, ())) if isinstance(x, int) else exact[stat] < 0:
                    signs.add('negate')
                elif stat < len(spans) and (spans[stat][1] or 0) < 0 and isinstance(x, int) and ':' not in template[a:b]:
                    signs.add('words')          # «{0}% reduced …» без negate: минус — словами (у «{0:+d}» — у самого числа)
        if not holes and (None, -1) in spans:
            signs.add('words')                  # «… is Unlucky» — любому отрицательному; «No …» от -100 — нет: у прочих слова другие
        for n, (lo, _hi) in enumerate(spans):
            # одно число о двух статах сразу: «убитые вами или союзниками … с {0}% шансом» — у каждого из них есть и свой
            # вариант с числом, где остальных статов нет
            if n not in places and n not in exact and (lo or 0) > 0 and holes == 1 and any(
                    any(isinstance(x, int) for _s, x in other) and len(when) == len(codes)
                    and all((csd_range(c) == (0, 0)) == (m != n) for m, c in enumerate(when)) for _t, other, _h, _e, when, _a in rows):
                places[n] = 0
        spots = [places[n] if n in places else '%s%g' % ('-' if exact[n] < 0 else '', told(n, exact[n])) if n in exact else None
                 for n in range(len(codes))]
        phrase = shape(text + template[at:])
        if phrase:
            out.append((phrase, spots, 'negate' if 'negate' in signs else 'words' if signs else None, '' if aside else when(conds)))
    return out


def plus_stats(variants):
    """Числа каких статов описания игра на одном языке пишет со знаком «+» («{0:+d}% к …»; variants — как у csd_phrases): {номер стата}.
    Фраза убыли (negate) пишет число без знака, и не о предмете фраза (CSD_ASIDE) не в счёт."""
    out = set()
    for template, _conds, words in variants or ():
        hands, auto = csd_hands(words), 0
        for m in RE_CSD_NUMBER.finditer(template):
            if m.group(0).startswith('{'):
                stat, auto = int(m.group(1)) if m.group(1) else auto, auto + 1
                if (':+' in m.group(0) or template[:m.start()].endswith('+')) and not any(w in CSD_ASIDE for w in words) \
                        and not any(w in NEGATE_WORDS for w in hands.get(stat, ())):
                    out.add(stat)
    return out


def stat_signs(mods, facts=None):
    """Какого знака бывает число стата у свойств игры (mods — mods.json) и вставок (facts — augment_numbers: числа со знаком, как
    их пишет английский текст): {стат: {1, -1}}."""
    out = {}
    rows = [(s.get('id'), v) for m in (mods or {}).values() for s in m.get('stats') or () for v in (s.get('min'), s.get('max'))]
    rows += [(s, v) for f in facts or () for s, v in f['vals'].items()]
    for sid, v in rows:
        if isinstance(v, (int, float)) and v:
            out.setdefault(sid, set()).add(1 if v > 0 else -1)
    return out


def key_blocks(key, every, of_stat):
    """Описания игры, которыми пишется строка каталога key: (статы описания, [{язык: варианты}], номера статов ключа среди них — None:
    все). Ключ из части статов описания (add_zero_texts; of_stat — {стат: описание}) — вариантами, чьи условия принимают ноль у
    недостающих и чисел их не зовут. Описания нет — ([], [], None)."""
    stats = radius_inner(key)[1].split()
    found = every.get(' '.join(stats))
    if found:
        return stats, found, None
    codes, by = of_stat.get(stats[0], ((), {})) if stats else ((), {})
    keep = [n for n, c in enumerate(codes) if c in stats]
    if [codes[n] for n in keep] != stats:
        return [], [], None
    gone = [n for n in range(len(codes)) if n not in keep]
    return codes, [{code: [v for v in vs if len(v[1]) == len(codes) and all(csd_accepts(v[1][n], 0) for n in gone)
                           and not any('{%d' % n in v[0] for n in gone)] for code, vs in by.items()}], keep


def key_plus(key, every, of_stat, lang):
    """Числа каких статов строки каталога key игра на языке lang пишет со знаком «+» (plus_stats): [номер стата в ключе]."""
    stats, found, keep = key_blocks(key, every, of_stat)
    got = {n for by in found for n in plus_stats(by.get(lang) or by.get('en'))}
    return [n for n, at in enumerate(range(len(stats)) if keep is None else keep) if at in got]


def key_phrases(key, every, of_stat, lang, wraps=None):
    """Фразы строки каталога key на языке lang (csd_phrases) — вариантами описаний игры every ({ключ: [{язык: варианты}]}); места —
    по статам ключа (key_blocks). Блока этого языка нет — основной, английский: его пишет и клиент. Строка радиуса утерянного
    самоцвета — обёртка языка (wraps — radius_wraps) вокруг фраз самой строки."""
    kind, _inner = radius_inner(key)
    if kind and kind not in (wraps or {}):
        return []
    stats, found, keep = key_blocks(key, every, of_stat)
    out = []
    for by in found:
        out += csd_phrases(stats, by.get(lang) or by.get('en'))
    if keep is not None:
        out = [(phrase, [spots[n] for n in keep], sign, ' '.join(when.split()[n] for n in keep)) for phrase, spots, sign, when in out]
    return [(shape(wraps[kind].replace('{0}', phrase)), *rest) for phrase, *rest in out] if kind else out


def plain_spots(spots, phrase):
    """Места чисел фразы — такие, какими читатель берёт их сам: i-й стат — i-й #, у строки одного стата без # — единица (стат,
    который фраза описывает при нуле, — его на предмете нет, — читателю не нужен)."""
    holes = phrase.count('#')
    if not holes and len(spots) == 1:
        return spots[0] in ('1', None)
    return all(x == n if n < holes else x in (None, '0') for n, x in enumerate(spots))


def by_number(rows, spells):
    """Какими словами какие числа пишет игра — у строки, где слова зависят от числа: у фраз rows (key_phrases) одни места чисел
    и один знак, а слова разные — «Имеет # ячейку для оберегов» и «Имеет # ячейки …». [[написание из spells, условие — csd_phrases,
    '' — на предмете не пишет]] по порядку игры. У прочих строк — []: их фразу узнают по знаку и по числу, что она говорит словами."""
    lots = {}
    for phrase, spots, sign, _when in rows:
        lots.setdefault((tuple(spots), sign), set()).add(flat(phrase))
    if all(len(x) < 2 for x in lots.values()):
        return []
    mine = {flat(s): s for s in reversed(spells)}
    return [[mine[flat(phrase)], when] for phrase, _spots, _sign, when in rows if flat(phrase) in mine]


def by_silence(rows, spells):
    """То же для строк, где слова выбирает число, о котором сама строка молчит: «Умения ветра … считаются подпитанными замёрзшей
    землёй», «… заряженной землёй» — у каждой земли свой стат, а числа в строке нет ни у одной. По местам чисел (places) такие
    фразы не различить: где у одной число сказано словом («1» — «урона от огня»), другая о нём молчит. [] — прочие строки."""
    alike = lambda x: None if x == '0' else x       # noqa: E731
    if not any(sign == other and flat(phrase) != flat(text) and all(a == b or None in (a, b) for a, b in zip(map(alike, spots), map(alike, at)))
               for n, (phrase, spots, sign, _w) in enumerate(rows) for text, at, other, _v in rows[n + 1:]):
        return []
    mine = {flat(s): s for s in reversed(spells)}
    return [[mine[flat(phrase)], when] for phrase, _spots, _sign, when in rows if flat(phrase) in mine]


def own_words(rows, english):
    """Фразы строки (rows — key_phrases) там, где игра перевела не все: по-турецки у «Has # Sockets» своя фраза есть только для одного гнезда,
    а для двух в файле игры стоит английская (english — фразы строки по-английски). На её месте — переведённая с теми же местами чисел
    и тем же знаком: слова на странице — языка игрока. Клиент пишет английскую, и читают её по-прежнему: из написаний она не уходит."""
    plain = lambda text: search_form(text).rstrip('.').lower()       # noqa: E731
    theirs = {plain(phrase) for phrase, *_rest in english}
    mine = sorted((r for r in rows if plain(r[0]) not in theirs), key=lambda r: not r[3])
    twin = lambda row: next((r[0] for r in mine if r[1:3] == row[1:3]), row[0]) if plain(row[0]) in theirs else row[0]     # noqa: E731
    return [(twin(row), *row[1:]) for row in rows]


def general_first(spells, said, minus=()):
    """Написания строки, чьи слова зависят от числа (said — by_number), — первым общее: фраза ровно одного числа («Имеет #
    ячейку») и та, что на предмете не пишется, уступают место фразе прочих чисел. Фразе убыли (minus) — только другая фраза убыли, если
    прибавки у строки нет: в португальском файле у «Spirit Reservation Efficiency of Skills» обе фразы — убыль."""
    def narrow(s):
        return min((sum(not re.search(r'[#|!]', x) for x in when.split()) if when else 99 for p, when in said if p == s), default=0)
    real = {p for p, when in said if when and p.count('#') == spells[0].count('#')}
    real = real - set(minus) or (real if spells[0] in minus else set())
    best = min((s for s in spells if s in real), key=narrow, default=spells[0])
    return spells if narrow(best) >= narrow(spells[0]) else [best] + [s for s in spells if s != best]


def settle_phrases(layers, every, signs, wraps=None):
    """Написания строк свойств в слоях языка (layers — {язык: слой}) — фразами игры: число самого текста — текстом, # — только
    место числа свойства, знак — по описанию игры и числам свойств (signs — stat_signs). Меняет stats и less слоя на месте.

    Написание — то же, если совпала форма поиска (search_form) с вариантом описания игры этого языка (every —
    parse_csd(every=…)): на его месте встаёт фраза игры — и вместо написания из описаний, где всякое число — #, и вместо
    написания Exiled Exchange 2 с числом прежней версии. Порядок написаний не меняется, повторы уходят. Форма у фраз ключа
    одна, а числа разные — встают все, сначала та, чьи числа стоят в написании. Написания, которого у игры нет (прежняя
    версия, строка торговли), правило не трогает: числа и знак у него — как были.

    places слоя — {ключ: {фраза: места чисел по статам ключа (csd_phrases)}} — у фраз, где числа статов не по порядку («Gain # …
    for # seconds», когда первым написан второй стат) или число сказано словами («Gain Onslaught for 4 seconds on Hit» — это
    100%): сам читатель этого не увидит.

    when слоя — {ключ: [[фраза, при каких числах статов её пишут («1», «2|#» — csd_phrases)]]} по порядку игры — у строк, где
    слова зависят от числа (by_number): пишут первой фразой, чьё условие число принимает (planner/gamedata.phrase_for). Первым
    написанием, которым строку зовут без числа, у них стоит общее: не «Hat # Phiolen-Platz», а «Hat # Phiolen-Plätze». И у строк,
    где слова выбирает число, о котором сама строка молчит (by_silence); порядок написаний у них прежний.

    plus слоя — {ключ: [номера статов, чьё число этот язык пишет со знаком «+» (key_plus)]}: в самих фразах знака нет (shape), а у
    каждого языка он свой: «+20% к бонусу критического урона» — «20% increased Critical Damage Bonus».

    Имя на месте числа (CSD_NAMES, «Legacy of {0}») — «…»: «Legacy of …», «# to Level of all … Skills». Номера имени программа не пишет.
    -> {язык: у скольких ключей написания изменились}."""
    by_key, of_stat = {}, {}
    for codes, by in every or ():
        by_key.setdefault(' '.join(codes), []).append(by)
        for c in codes:
            of_stat.setdefault(c, (codes, by))
    changed, worded, plus = {}, set(), set()
    for lang, layer in sorted(layers.items(), key=lambda x: x[0] != 'en'):
        stats, less, places, whens = layer.get('stats') or {}, layer.get('less') or {}, {}, {}
        changed[lang] = 0
        for key in list(stats):
            rows = key_phrases(key, by_key, of_stat, lang, (wraps or {}).get(lang))
            if not rows:
                continue
            forms, senses = {}, {}
            for phrase, spots, sign, _when in rows:
                mine = forms.setdefault(search_form(phrase.replace(CSD_NAME, '#')), {})
                # фраза и одного значения, и прочих («при 1000» и «от 1») о числе молчит
                mine[phrase] = [x if x == y else None for x, y in zip(mine.get(phrase, spots), spots)]
                senses.setdefault(phrase, set()).add(sign)
            # фраза и увеличения, и уменьшения: минус — если плюса у числа стата не бывает
            ways = {s for x in radius_inner(key)[1].split() for s in signs.get(x, ())}
            minus = {p for p, has in senses.items() if 'negate' in has and (None not in has or ways == {-1})
                     or has == {'words'} and (lang == 'en' or key in worded)}
            if lang == 'en' and minus:
                worded.add(key)         # слова отрицательного числа у строки есть: на прочих языках — тоже они, а не опечатка

            def written(p, s):
                """Фраза p на месте написания s: перенос строки — как в нём; отличаются только пробелы — остаётся оно."""
                p = (p.replace('\\n', '\n') if '\n' in s else p).replace(CSD_NAME, '…')
                return s if p.split() == s.split() else p

            def settle(spells, was_less):
                out = []
                for s in spells:
                    mine = forms.get(search_form(s))
                    if mine is None:
                        out.append((s, was_less(s)))
                        continue
                    numbers = RE_TEXT_NUMBER.findall(s)
                    ranked = sorted(mine, key=lambda p: not numbers or RE_TEXT_NUMBER.findall(p) != numbers)
                    out += [(written(p, s), p in minus) for p in ranked]
                return list(dict.fromkeys(out))
            back = set(less.get(key) or ())
            new = settle(stats[key], lambda s: s in back)
            # порядок less — прежний (первым программа пишет отрицательное число), дальше — новое по порядку написаний
            turned = settle(less.get(key) or (), lambda s: True)
            minus_new = list(dict.fromkeys([s for s, neg in turned if neg] + [s for s, neg in new if neg]))
            spells = list(dict.fromkeys(s for s, _neg in new))
            if any(CSD_NAME in p for p, *_rest in rows):
                # первой — фраза игры, а не имя, что первым перечисляет сайт торговли: порядок у языка свой, и «Legacy of Gold» на
                # русской странице становилось «Наследие - Сера»
                rows = [(p.replace(CSD_NAME, '…'), *rest) for p, *rest in rows]
                game = {flat(p) for p, *_rest in rows}
                spells.sort(key=lambda s: flat(s) not in game)
            if lang != 'en':
                told = own_words(rows, key_phrases(key, by_key, of_stat, 'en', (wraps or {}).get('en')))
                theirs = {flat(p) for p, *_rest in rows} - {flat(p) for p, *_rest in told}
                spells.sort(key=lambda s: flat(s) in theirs)
                rows = told
            if key in plus and 1 in ways:
                # число бывает прибавкой, и по-английски строку зовут ею — здесь тоже, а не убылью, что стояла первой в файле языка:
                # по-японски, по-корейски и по-тайски «ещё одно проклятие» звалось «на одно меньше»
                spells.sort(key=minus_new.__contains__)
            # описаний у ключа два — какими словами пишет клиент, по файлу не сказать
            said = by_number(rows, spells + minus_new) if len(by_key.get(radius_inner(key)[1]) or (1,)) == 1 else []
            if said:
                spells, whens[key] = general_first(spells, said, minus_new), [x for x in said if x[1]]
            elif len(by_key.get(radius_inner(key)[1]) or (1,)) == 1 and (hush := by_silence(rows, spells + minus_new)):
                whens[key] = [x for x in hush if x[1]]
            if lang == 'en' and spells[0] not in minus_new:
                plus.add(key)
            changed[lang] += spells != stats[key] or minus_new != (less.get(key) or [])
            stats[key] = spells
            if minus_new:
                less[key] = minus_new
            else:
                less.pop(key, None)
            odd = {}
            for s in spells:
                spots = next((at for p, at in (forms.get(search_form(s.replace('…', '#'))) or forms.get(search_form(s)) or {}).items()
                              if written(p, s) == s), None)
                if spots and not plain_spots(spots, s):
                    odd[s] = spots
            if odd:
                places[key] = odd
        signed = {key: key_plus(key, by_key, of_stat, lang) for key in stats}
        for part, got in (('places', places), ('when', whens), ('plus', {key: at for key, at in signed.items() if at})):
            if got:
                layer[part] = got
    return changed


def one_break(layers):
    """Перенос строки внутри фраз (layers — {язык: слой}) — один, настоящий: описание игры пишет его двумя знаками «\\n», и так
    их видел бы игрок на странице. Фразы, что отличались только этим, — одна. Меняет stats, less, places и when слоя на месте."""
    def plain(text):
        return text.replace('\\n', '\n')
    for layer in layers.values():
        for part in (layer.get('stats') or {}, layer.get('less') or {}):
            for key, spells in part.items():
                part[key] = list(dict.fromkeys(plain(s) for s in spells))
        for key, spots in (layer.get('places') or {}).items():
            layer['places'][key] = {plain(s): at for s, at in spots.items()}
        for key, said in (layer.get('when') or {}).items():
            layer['when'][key] = [[plain(s), when] for s, when in said]


def number_first(stats, keys):
    """Строка аффикса — всегда с числом: первым в её написаниях должно стоять то, где есть место числа («#»): программа
    пишет строку первым написанием (gamedata.line_text) и по нему же решает, процентная ли она. В файлах Exiled Exchange 2
    под игру 1.0 у «…вызвать остаточную волну» первым стоит прежнее написание без числа («…вызывают дополнительную
    остаточную волну» — случай 100%), которого в описаниях игры 1.0 уже нет (12.12.2026). Порядок остальных написаний не
    меняется. Строк не из аффиксов (keys — строки семейств аффиксов) правило не трогает: у уникальных и собственных
    свойств написание без числа бывает самим текстом игры («Dazes on Hit»). -> ключи, у которых порядок изменён."""
    moved = []
    for key in keys:
        forms = (stats or {}).get(key)
        if forms and '#' not in forms[0]:
            at = next((i for i, f in enumerate(forms) if '#' in f), None)
            if at:
                stats[key] = [forms[at]] + forms[:at] + forms[at + 1:]
                moved.append(key)
    return sorted(moved)


def ranged_lines(craft):
    """Строки страниц «Крафта», у которых число бывает разным («(21—27)% …»): у сущностей и владык свойства в семейства
    аффиксов (mods.json) не входят, а строка с диапазоном пишется с числом так же (number_first). В игре 1.0.1 у
    «Критические удары этим оружием оскверняют» первым стоит случай 100%, а сущность даёт 21—27%. Строка с одним
    постоянным числом сюда не идёт: её написание без числа — сам текст игры."""
    out = set()
    for page in ((craft or {}).get('pages') or {}).values():
        for rows in page.values():
            for r in rows if isinstance(rows, list) else ():
                if isinstance(r, dict):
                    ranged = {gid for gid, lo, hi in r.get('st') or () if lo is not None and hi is not None and lo != hi}
                    out.update(key for key in r.get('lines') or () if ranged & set(key.split()))
    return out


def build_area_names(folder):
    """Названия зон по языкам из таблицы игры WorldAreas: {язык: {код зоны: название}}."""
    tab = read_dat(folder, 'WorldAreas')
    if not tab:
        return {}
    ids, names = tab['columns']['Id'], tab['columns']['Name']
    langs = names if isinstance(names, dict) else {'en': names}
    return {lang: {code: plain_name(name) for code, name in zip(ids, vals) if code and plain_name(name)}
            for lang, vals in langs.items()}


# Таблицы игры, в которых названо то, что план называет парой «Русское (English)»: предметы, монстры и боссы,
# NPC, задания, зоны, узлы деревьев, классы; короткие строки интерфейса игры — механики.
NAME_TABLES = (('BaseItemTypes', 'Name'), ('MonsterVarieties', 'Name'), ('NPCs', 'Name'), ('NPCs', 'ShortName'),
               ('Quest', 'Name'), ('WorldAreas', 'Name'), ('PassiveSkills', 'Name'), ('Characters', 'Name'),
               ('Ascendancy', 'Name'), ('ItemClasses', 'Name'), ('ClientStrings', 'Text'))
# Метки карты мира (MapPins) — после них: только названия, которых таблицы выше на этом языке не дали («Dread Crab»,
# «Golden Tomb»). Метка бывает названа не так, как сама зона, босс или предмет («Abyss»: по-французски «Les Abysses», а метка —
# «Abysse»), и её голос менял бы их названия на всех страницах.
PIN_TABLES = (('MapPins', 'Name'),)
# Механики и Восхождение: этих названий нет ни в таблицах выше, ни у меток. Игра держит их строками там, где рядом лежат «Test»,
# «Power», «Maximum» и товары магазина, поэтому берутся не таблицы целиком, а строки по Id — последними, после меток: прежнего
# названия они не меняют. Ларец — по имени самого сундука: у термина Strongbox по-португальски множественное число
# («Caixas-forte»). Восхождение по-турецки — по метке магазина: раздел окна персонажа клиент там не перевёл, а в остальных
# окнах пишет «Yükseliş».
NAME_ROWS = {('Chests', 'Name'): ('Metadata/Chests/StrongBoxes/BasicStrongbox',),
             ('KeywordPopups', 'Term'): ('ContainsBreach', 'ContainsDelirium', 'ContainsExpedition', 'RogueExile'),
             ('PassiveSkillStatCategories', 'Name'): ('Ascendancy',),
             ('ShopTag', 'Name'): ('AscendancyTheme',)}
RE_UI_NAME = re.compile(r"[A-Z][A-Za-z '’,:-]*")
# Механика справочника маршрута, которой на карте мира нет, — словом словаря игры: «Алтарь (Shrine)», как во всех строках свойств.
# Общий список называет её надписью над самим предметом («Святыня», «Sanctuaire»).
MARK_ROWS = {('KeywordPopups', 'Term'): ('Shrine',)}


def mark_words(tabs, lang):
    """Слова карты мира на языке lang — {English: слово метки} (MapPins), и механики, которой на карте нет (MARK_ROWS). Метку клиент
    переводит отдельно от босса, зоны и предмета с тем же английским словом («Abyss» по-французски — «Les Abysses», а на карте «Abysse»),
    поэтому список свой, рядом с общим (names). Слово, которое на карте осталось английским, — тоже её слово («The Beast»
    по-французски). У нескольких меток с одним английским словом — самое частое, а поровну — переведённое."""
    out = {}
    for t, c in tuple(MARK_ROWS) + PIN_TABLES:
        tab, ids = tabs.get(t), MARK_ROWS.get((t, c))
        en_col, loc_col = (dat_column(tab, c, 'en'), dat_column(tab, c, lang)) if tab else (None, None)
        said = {}
        for rid, en, loc in zip(tab['columns']['Id'], en_col, loc_col) if en_col and loc_col else ():
            if isinstance(en, str) and isinstance(loc, str) and '[' not in en and '{' not in en and (not ids or rid in ids):
                en, loc = plain_name(en), plain_link(plain_name(loc))
                if en and loc:
                    said.setdefault(en, collections.Counter())[loc] += 1
        out.update((en, max(n, key=lambda loc: (n[loc], loc != en))) for en, n in said.items())     # noqa: B023
    return dict(sorted(out.items()))


def build_names(folder):
    """Названия из игры на её языках по английскому названию — для страницы на этом языке: {язык: {names:
    {English: местное}, nodes: {id узла дерева: местное}, marks: {English: слово карты мира} — mark_words}}. Английского нет:
    английское — само название. Русский
    есть: план записывает название так, как его назвал автор (узел дерева он мог взять на карте английским),
    а русская страница показывает название игры — по id узла и по английскому названию. Одно английское название
    у нескольких записей с разным переводом — берётся самый частый перевод. Из строк интерфейса — только короткие,
    похожие на названия. Метки карты мира (PIN_TABLES) дополняют: их голоса — только там, где у остальных таблиц на
    этом языке названия нет, а строки механик (NAME_ROWS) — где нет и у меток. nodes — по id узла (PassiveSkills.Id: так узлы
    названы в данных деревьев героя и атласа)."""
    tables = NAME_TABLES + PIN_TABLES + tuple(NAME_ROWS)
    tabs = {t: read_dat(folder, t) for t, _ in tables}
    langs = set()
    for t, c in NAME_TABLES:
        if tabs.get(t) and isinstance(tabs[t]['columns'].get(c), dict):
            langs |= set(tabs[t]['columns'][c])
    out = {}
    for lang in sorted(langs - {'en'}):
        votes, pins, rows = {}, {}, {}
        for t, c in tables:
            tab, ids = tabs.get(t), NAME_ROWS.get((t, c))
            en_col, loc_col = (dat_column(tab, c, 'en'), dat_column(tab, c, lang)) if tab else (None, None)
            if not en_col or not loc_col:
                continue
            if ids:
                at = [k for k, rid in enumerate(tab['columns']['Id']) if rid in ids]
                en_col, loc_col = [en_col[k] for k in at], [loc_col[k] for k in at]
            for en, loc in zip(en_col, loc_col):
                if not isinstance(en, str) or not isinstance(loc, str) or '[' in en or '{' in en:
                    continue
                en, loc = plain_name(en), plain_link(plain_name(loc))
                if not en or not loc or en == loc or len(en) > 60:
                    continue
                if t == 'ClientStrings' and (len(en) > 40 or not RE_UI_NAME.fullmatch(en)):
                    continue
                (rows if ids else pins if (t, c) in PIN_TABLES else votes).setdefault(en, collections.Counter())[loc] += 1
        votes = {**rows, **pins, **votes}
        nodes = {}
        ps = tabs.get('PassiveSkills')
        if ps and dat_column(ps, 'Name', lang):
            for nid, loc in zip(ps['columns']['Id'], dat_column(ps, 'Name', lang)):
                if nid and plain_link(plain_name(loc)):
                    nodes[nid] = plain_link(plain_name(loc))
        out[lang] = {'names': {en: c.most_common(1)[0][0] for en, c in sorted(votes.items())}, 'nodes': nodes,
                     'marks': mark_words(tabs, lang)}
    return out


def stat_texts(folder, mods):
    """Тексты свойств, как их готовит сборка каталога (build): таблица текстов источников (stat_descriptions.json —
    build_stat_texts), строки описаний самой игры (dat/stat_descriptions.csd.gz — add_csd_texts) и ключи из части статов
    описания для свойств предметов (add_zero_texts; mods — mods.json той же папки). Тот же путь нужен всякому, кто
    собирает страницы весов так же, как каталог (раздел сайта «Свойства», work/site/tools/mods/data.py): иначе строки
    свойств у него — другие. Числа — тоже здесь: каждому стату свойств mods, чьё число игра в строке пересчитывает, пишется
    said — числа строки (said_numbers); их и берут места, что пишут число в каталог (said_span).
    -> (texts, formats, conds, zero — {ключ: строки на языках для слоя языка}, {grown — ключи с дописанными написаниями
    игры, more — сколько ключей взято из описаний игры, units — единицы статов (stat_units), loose — замечания о числах
    по свойствам (said_numbers), descs — описания игры для сверки строк страниц весов (build_craft); нет их — {}})."""
    formats, conds = {}, {}
    table = json.loads(read_source('stat_descriptions.json', SOURCES['stat_descriptions.json'], folder))
    texts = build_stat_texts(table, formats, conds)
    grown = []
    more = add_csd_texts(texts, formats, folder, grown)
    # ключ описания игры из нескольких статов — и свойству, что несёт часть из них: недостающие — нули (add_zero_texts)
    variants, hands = [], []
    csd_file = Path(folder) / 'dat' / 'stat_descriptions.csd.gz' if folder else None
    if csd_file and csd_file.is_file():
        import gzip
        parse_csd(gzip.decompress(csd_file.read_bytes()).decode('utf-16'), variants=variants, handlers=hands)
    zero = add_zero_texts(texts, formats, conds, variants, mods)
    units, odd = stat_units(hands or table_hands(table))
    loose = said_numbers(mods, units, odd)
    return texts, formats, conds, zero, {'grown': grown, 'more': more, 'units': units, 'loose': loose,
                                         'descs': digest_tools().descriptions(folder)}


def build(folder=None, langs=('ru', 'en')):
    """Весь каталог одним словарём."""
    world = json.loads(read_source('world_areas.json', SOURCES['world_areas.json'], folder))
    items = json.loads(read_source('base_items.json', SOURCES['base_items.json'], folder))
    mods = json.loads(read_source('mods.json', SOURCES['mods.json'], folder))
    texts, formats, conds, zero_texts, said = stat_texts(folder, mods)
    if said['grown']:
        print('тексты свойств: у %d ключей таблицы текстов источников дописаны написания из описаний игры '
              '(dat/stat_descriptions.csd.gz)' % len(said['grown']))
    if said['more']:
        print('тексты свойств: %d ключей, которых нет в таблице текстов источников, взяты из описаний игры '
              '(dat/stat_descriptions.csd.gz)' % said['more'])
    if zero_texts:
        print('тексты свойств: %d ключей — свойствам, что несут часть статов описания игры (недостающие — нули): %s' % (
            len(zero_texts), ', '.join(sorted(zero_texts))))
    gems = json.loads(read_source('skill_gems.json', SOURCES['skill_gems.json'], folder))
    skills = json.loads(read_source('skills.json', SOURCES['skills.json'], folder))
    augments = json.loads(read_source('augments.json', SOURCES['augments.json'], folder))
    classes = json.loads(read_source('item_classes.json', SOURCES['item_classes.json'], folder))
    here = Path(__file__).resolve().parent / 'extra'
    game = here / 'game.json'
    extra = json.loads(game.read_text(encoding='utf-8')) if game.is_file() else {}
    table = here / 'stats.json'
    stat_table = json.loads(table.read_text(encoding='utf-8')) if table.is_file() else {}
    ways = way_tools().read(here)       # направление свойств: у каких герою лучше меньшее число (stat-ways.json)
    craft = here / 'craft.json'
    craft_rules = json.loads(craft.read_text(encoding='utf-8')) if craft.is_file() else {}
    hands = here / 'hands.json'
    hand_rules = json.loads(hands.read_text(encoding='utf-8')) if hands.is_file() else {}
    # падает ли база обычным предметом — правило с источником (poe2wiki, Cargo «items»): что помощник ищет
    drop_file = here / 'drops.json'
    drops = json.loads(drop_file.read_text(encoding='utf-8')) if drop_file.is_file() else {}
    bases = build_bases(items, drops, mods)
    # Самоцветы: метки баз, обёртки строк утерянных (таблица строк игры и таблица торговли Exiled Exchange 2), ручные
    # правила с источниками (catalog/extra/jewels.json). Строки радиуса идут в таблицу текстов до семейств и слоёв языка.
    jewel_file = here / 'jewels.json'
    jewel_hand = json.loads(jewel_file.read_text(encoding='utf-8')) if jewel_file.is_file() else {}
    info = jewel_info(items, mods)
    wraps = radius_wraps(folder)
    refs = trade_refs(optional_source('en-stats.ndjson', EE2 + 'en/stats.ndjson', folder))
    info['kinds'], jewel_notes = radius_kinds(mods, texts, refs, wraps, info['radius'])
    bound, more = bind_emotions(((jewel_hand.get('emotions') or {}).get('rows')), bases, mods, texts, info, refs, wraps, conds)
    add_radius_texts(texts, formats, wraps, radius_line_keys(mods, texts, info['kinds'], bound))
    # Флаконы и обереги: метки, без которых свойства раздела flask не бывают (flask_info); ручные правила класса с
    # источниками и узлы дерева, что дают ячейки оберегов (catalog/extra/flasks.json)
    flask_file = here / 'flasks.json'
    flask_hand = json.loads(flask_file.read_text(encoding='utf-8')) if flask_file.is_file() else {}
    flask = flask_info(items)
    # Монеты Просперо (Убийца): раздел игры их баз и свойств (coin_info) — метка раздела и семейства «…|<раздел>»
    coin = coin_info(items)
    scale, small = reach_scale(folder)
    cat = {'version': read_source('version.txt', SOURCES['version.txt'], folder).strip(),
           'areas': build_areas(world, area_flags(folder)[0]), 'bases': bases,
           'mods': build_mods(mods, texts, formats, info, flask, coin),
           'gems': build_gems(gems, items, skills), 'rules': build_rules(items, extra),
           'waystones': build_waystones(items, mods, texts, formats),
           'implicits': build_implicits(items, mods, texts), 'augments': build_augments(augments, items, texts),
           'stats': build_stats(stat_table, texts, ways, scale), 'emotions': build_emotions(items), 'lang': {}}
    # самоцветы: очернённые, ремесленные свойства эмоций, зачарования осквернения, радиус, средства и правила (build_jewels);
    # нет в данных баз самоцветов — части нет
    jewel_hand = dict(jewel_hand)
    if jewel_hand.get('loose'):
        jewel_hand['loose'], lost = loose_rules(jewel_hand['loose'], mods, folder, scale)
        jewel_notes = jewel_notes + lost
    cat['jewels'] = build_jewels(jewel_hand, items, mods, texts, formats, info, bound, jewel_notes + more + small, scale) if info['tags'] else {}
    most = build_jewel_limits(folder) if cat['jewels'] else {}
    if most:
        cat['jewels']['limits'] = most
    kin = build_affinities(folder, mods, said['units']) if cat['jewels'] else {}
    if kin:
        cat['jewels']['affinity'] = kin
        print('родство: видов %d, меток %d, свойств с метками %d' % (
            len(kin['kinds']), len({k['tag'] for k in kin['kinds'].values()}), len(kin['tags'])))
    # флаконы и обереги: свойства уникальных, устаревшие суффиксы, источники ячеек оберегов, правила класса (build_flasks)
    cat['flasks'] = build_flasks(flask_hand, items, mods, texts, flask, cat['augments'], folder)
    # монеты Просперо: имена суффиксов на языках клиента и боссы, с которых монета падает (build_coins); баз монет нет — нет
    cat['coins'] = build_coins(folder, cat['mods'], coin) or {}
    # Веса свойств — выжимка страниц poe2db в папке источников (этот скрипт её не качает); без неё части нет. Какие свойства
    # на странице — решает таблица игры (базы и семейства каталога): чего poe2db не показал — с оценкой веса, чужого — нет;
    # чья строка — текст игры (descs), id выжимки — подсказка.
    digest = read_digest(folder)
    item_names = {b.get('name') for b in items.values() if isinstance(b, dict) and b.get('name')}
    cat['craft'] = build_craft(digest, mods, texts, formats, craft_rules, item_names, cat['bases'], cat['mods'], said['descs']) \
        if digest else {}
    if cat['craft'] and cat['jewels']:
        # страницы весов самоцветов (кусок 3): свойства вида — из данных игры, веса равные (оценка), очернённые и эмоции
        pages, jewel_page_notes = jewel_pages(cat['bases'], mods, cat['mods'], cat['jewels'])
        cat['craft']['pages'].update(pages)
        cat['craft']['notes'] = sorted(set(cat['craft']['notes']) | set(jewel_page_notes))
    if cat['craft']:
        # рисунки ресурсов, которые режим «Крафт» называет к трате (значок перед названием)
        cat['craft']['icons'] = craft_icons(cat['craft'], cat['augments'], items,
                                            list(cat.get('emotions') or {}) + resource_names(items))
        # с какого уровня зоны падает каждое средство: режим «Крафт» не называет то, что герою ещё не падает
        cat['craft']['drops'] = craft_drops(cat['craft'], cat['augments'], items)
        # зачарования порчи: что Сфера ваал может добавить снаряжению (planner/craftplan.Total)
        cat['craft']['corrupted'] = craft_corrupted(mods)
    # Правила рук: какой класс в какую руку встаёт и с чем он в паре (catalog/extra/hands.json + метки баз)
    cat['hands'] = build_hands(hand_rules, cat['bases'], mods, folder, cat['gems'], skills)
    # гнёзда, что добавляет Сфера астромантии: предел по классам — из ручного правила, меток баз и правил рук
    if cat['craft']:
        part, notes = craft_sockets(cat['craft'], cat['bases'], cat['hands'])
        if part:
            cat['craft']['sockets'] = part
        # вставки, что падают в зонах по уровню зоны (задание 46): что режиму «Крафт» можно советовать в гнездо
        zone, zone_notes = craft_zone(cat['craft'], cat['augments'])
        if zone is not None:
            cat['craft'].setdefault('sockets', {})['zone'] = zone
        # сколько одинаковых вставок можно носить («Limited to: N») — у каждой вставки с пределом, из таблицы вставок игры;
        # общий предел рода («Limited to: 1 Aldur's Legacy») — family (вставка → род) и familyName (род → название)
        limits, family, family_names, limit_notes = craft_limits(augments, items)
        if limits:
            cat['craft'].setdefault('sockets', {})['limit'] = limits
        if family:
            cat['craft'].setdefault('sockets', {}).update(family=family, familyName=family_names)
        cat['craft']['notes'] = sorted(set(cat['craft']['notes']) | set(notes) | set(zone_notes) | set(limit_notes))
    # единицы статов, чьё число игра в строке пересчитывает: шаги броска программа считает по ним (planner/gamedata.rolls)
    cat['stats']['units'] = catalogue_units(cat, said['units'])
    print('числа свойств: у %d статов каталога игра пишет в строке не своё число — в каталоге число строки: %s' % (
        len(cat['stats']['units']), ', '.join('%s ÷%g' % (sid, u[0]) for sid, u in cat['stats']['units'].items()) or '—'))
    for mid in sorted({mid for mid, _stats in catalogue_props(cat) if mid in said['loose']}):
        print('ЧИСЛА: свойство %s — %s' % (mid, '; '.join(said['loose'][mid])))
    # Тексты лога на всех языках клиента и названия зон — из таблиц игры (catalog/dat_pack.py); без них частей нет.
    cat['log'] = build_log_text(folder)
    # тексты свойств — по ним строка награды в логе находит коды свойств на языке клиента
    stat_lines = build_stat_lines(folder)
    for lang, pack in cat['log'].items():
        pack['stat'] = stat_lines.get(lang, {})
    area_names = build_area_names(folder)
    # названия из игры на её языках — для страниц на этих языках (пары «Русское (English)» плана)
    cat['names'] = build_names(folder) if folder else {}
    # слой языка клиента из таблиц игры: на нём копия предмета читается на любом из её языков
    import gzip
    csd_path = Path(folder) / 'dat' / 'stat_descriptions.csd.gz' if folder else None
    negated, descs, hands, every = {}, [], [], []
    if csd_path and csd_path.is_file():
        descs = parse_csd(gzip.decompress(csd_path.read_bytes()).decode('utf-16'), negated, handlers=hands, every=every)
    # числа каждой строки вставок (nums, fmt) и их текст игры (text): текст таблицы вставок, сверенный с вариантами описаний
    facts = []
    if hands:
        lost = augment_numbers(cat['augments'], augments, hands, formats, facts)
        print('вставки: числа строк у %d категорий из %d; без чисел — %d: %s' % (
            sum(1 for a in cat['augments'].values() for r in a['on'].values() if 'nums' in r),
            sum(len(a['on']) for a in cat['augments'].values()), len(lost),
            '; '.join('%s (%s): «%s» — %s' % x for x in lost) or '—'))
    # строки из части статов описания (add_zero_texts) — в слой языка теми же вариантами игры, на каждом языке
    for key, z in sorted(zero_texts.items()):
        descs.append((tuple(key.split()), z['by']))
        for lang, temps in z['neg'].items():
            negated.setdefault(lang, {})[key] = temps
    anoint_nodes = []
    game_layers = {}
    items_by_lang = {}           # таблицы предметов Exiled Exchange 2 по языкам: из них — имена уникальных
    for lang in langs:
        files = [read_source('%s-%s' % (lang, name), EE2 + lang + '/' + name, folder) for name in LANG_FILES]
        items_by_lang[lang] = files[0]
        cat['lang'][lang] = build_lang(files[0], files[1], texts)
        if lang == 'en':
            # таблица классов игры — английская: classNames этого языка — её названия для всех классов снаряжения
            cat['lang'][lang]['classNames'] = build_class_names(classes, cat['bases'])
        # Слова, которых нет в источниках, ведём сами: catalog/extra/lang-<язык>.json. Это classes —
        # как клиент пишет класс предмета («Класс предмета: Сапоги») -> класс в данных игры: запасной путь,
        # когда базу вещи не удалось найти по названию; слова проверены по тексту вещей из клиента.
        # И classNames — класс в данных игры -> как его называет таблица классов игры (взято с poe2db):
        # подпись класса на странице «Билд» там, где слова клиента нет. Это не одно и то же: сапоги клиент
        # пишет «Сапоги», а таблица классов — «Обувь», поэтому classNames в разбор вещей не идёт.
        # И heroClasses — класс героя и вознесение (имена из данных дерева GGG) -> как их называет игра
        # на этом языке (взято с poe2db; «Ученица Варашты» сверена с логом игры).
        extra =Path(__file__).resolve().parent / 'extra' / ('lang-%s.json' % lang)
        if extra.is_file():
            cat['lang'][lang].update(json.loads(extra.read_text(encoding='utf-8')))
        anoint_nodes = sorted(set(anoint_nodes) | set(((cat['lang'][lang].get('anoint') or {}).get('nodes') or {})))
    # Узлы, что зачаровываются, — из рецептов самой игры (dat/BlightCraftingResults) и из слоя Exiled Exchange 2
    # (номера узлов одни на всех языках); названия — игры. Одного слоя мало: узлов новой версии игры в нём нет неделями
    # (1.0: 865 из 960) — амулет с таким узлом копия предмета не узнавала.
    anoint_nodes = sorted(set(anoint_nodes) | set(recipe_nodes(folder)))
    # строки всех свойств предметов — на всех языках клиента, даже без страницы весов в каталоге (item_prop_keys,
    # unique_prop_keys)
    game_layers = build_client_layers(folder, cat, descs, negated, anoint_nodes, item_prop_keys(mods, texts),
                                      unique_prop_keys(mods, texts) | {gid for k in (kin.get('kinds') or {}).values() for gid, _v in k['gives'] if gid in texts}
                                      ) if descs else {}
    english = (game_layers.get('en'), cat['lang'].get('en'))        # до слияния: по ним видно, где слова EE2 отстали
    for lang in sorted(set(cat['lang']) | set(game_layers)):
        extra = Path(__file__).resolve().parent / 'extra' / ('lang-%s.json' % lang)
        hand = json.loads(extra.read_text(encoding='utf-8')) if extra.is_file() else {}
        ee2 = {k: v for k, v in (cat['lang'].get(lang) or {}).items() if k not in hand}
        cat['lang'][lang] = merge_layer(game_layers.get(lang), ee2, hand, english)
    one_base_name(cat['names'], cat['lang'])
    # написания строк — фразами игры: число самого текста — текстом, # — только место числа свойства, знак — по описанию
    # игры (settle_phrases); нет описаний игры — написания остаются, как их дают таблицы
    if every:
        turned = settle_phrases(cat['lang'], every, stat_signs(mods, facts),
                                {lang: radius_wraps(folder, lang) for lang in cat['lang']})
        print('фразы игры: написаний со своими числами и знаком — ключей по языкам: %s; числа не по порядку или словами: %s' % (
            ', '.join('%s %d' % x for x in sorted(turned.items())),
            ', '.join('%s %d' % (lang, len(cat['lang'][lang].get('places') or ())) for lang in sorted(turned))))
    one_break(cat['lang'])
    affixes = {key for fam in (cat.get('mods') or {}).values() for key in fam.get('lines') or []} | ranged_lines(cat.get('craft'))
    rings = ring_lines(every)
    for lang in sorted(cat['lang']):
        # размеры колец самоцвета, с которым узлы берут без пути, — строками игры (нет своих — клиент пишет английские)
        if rings:
            cat['lang'][lang]['rings'] = rings.get(lang) or rings['en']
        words = affinity_names(folder, lang, kin)
        if words:
            cat['lang'][lang]['affinity'] = words
        number_first(cat['lang'][lang].get('stats'), affixes)
        # названия зон на этом языке — из таблицы игры: шаг маршрута по зоне называется словами клиента
        if area_names.get(lang):
            cat['lang'][lang]['areas'] = {c: n for c, n in area_names[lang].items() if c in cat['areas']}
    # запрет на умения — строкой игры на её языках: «Игра» называет им причину, не читая слоёв всех языков (planner/hands.ban_line)
    for e in (cat['hands'] or {}).get('exceptions') or ():
        if e.get('bans'):
            said = {lang: ((cat['lang'][lang].get('stats') or {}).get(e['stats'][0]) or [None])[0] for lang in sorted(cat['lang'])}
            e['bans']['said'] = {lang: line for lang, line in said.items() if line}
    # gameEnglish: у игры строки этого языка нет, клиент пишет английскую — после слияния слоёв остаются ключи, у которых и
    # в слое все написания английские (у русского слоя Exiled Exchange 2 бывает и перевод)
    en_stats = ((cat['lang'].get('en') or {}).get('stats')) or {}
    for lang, layer in cat['lang'].items():
        if 'gameEnglish' in layer:
            keep_en = [k for k in layer['gameEnglish']
                       if all(s in (en_stats.get(k) or ()) for s in (layer.get('stats') or {}).get(k) or ())]
            if keep_en:
                layer['gameEnglish'] = keep_en
            else:
                layer.pop('gameEnglish')
    # как записать строку вставки на языке слоя (задание 7А, Дополнение 5 — правило К1): augmentFill — номера nums для «#»,
    # где «по очереди» неверно; augmentOff — ключи, которые на этом языке верно не записать
    if facts:
        augment_fill(cat['lang'], facts, every)
        print('вставки: ключей с расстановкой чисел (augmentFill) / не записать на языке (augmentOff) — %s' % ', '.join(
            '%s %d/%d' % (lang, len(layer['augmentFill']), len(layer['augmentOff'])) for lang, layer in sorted(cat['lang'].items())))
    # Уникальные предметы: свой рисунок и имя на языке клиента — по нему копия уникального находит его картинку.
    # Нет таблицы уникальных в папке источников (папка старше) — части нет: картинкой остаётся рисунок базы.
    table = optional_source('uniques.json', SOURCES['uniques.json'], folder)
    cat['uniques'] = {}
    if table:
        for lang, sub in UNIQUE_LANGS.items():
            if lang not in items_by_lang:
                text = optional_source('%s-items.ndjson' % lang, EE2 + sub + '/items.ndjson', folder)
                if text:
                    items_by_lang[lang] = text
        words = read_dat(folder, 'Words')
        cat['uniques'], unique_names = build_uniques(json.loads(table), items_by_lang, words)
        notes = add_game_bases(cat['uniques'], cat['bases'])
        print('базы уникальных по таблице самой игры: у %d предметов%s' % (
            sum(1 for u in cat['uniques'].values() if u.get('base')), ('; ' + '; '.join(notes)) if notes else ''))
        # какие умения даёт уникальный предмет: выжимка карточек poe2db в папке источников (catalog/unique_grants.py)
        grants_file = Path(folder) / 'uniques-grants.json' if folder else None
        if grants_file and grants_file.is_file():
            digest = json.loads(grants_file.read_text(encoding='utf-8'))
            added = add_card_uniques(cat['uniques'], unique_names, digest, cat['bases'], words)
            if added:
                print('уникальные, которых нет в списке игры, — по карточкам poe2db: %s' % ', '.join(added))
            lost = add_unique_grants(cat['uniques'], digest, cat['bases'], gems)
            print('умения уникальных: у %d предметов%s' % (sum(1 for u in cat['uniques'].values() if u.get('grants')),
                  ('; нет в каталоге: ' + ', '.join(lost)) if lost else ''))
            # ячейки оберегов уникальных (флаконы и обереги, задание 2, дополнение 1) — из той же выжимки
            lost = add_unique_cells(cat['uniques'], digest)
            print('ячейки оберегов уникальных: у %d предметов%s' % (
                sum(1 for u in cat['uniques'].values() if u.get('charmSlots')), ('; нет в каталоге: ' + ', '.join(lost)) if lost else ''))
            # требования, что меняет сам предмет, и усиление бонусов других мест — из той же выжимки
            lost = add_unique_needs(cat['uniques'], digest) + add_unique_boosts(cat['uniques'], digest, cat['stats'].get('bonuses'), folder)
            print('свои требования уникальных: у %d предметов; усиливают бонусы других мест: %s%s' % (
                sum(1 for u in cat['uniques'].values() if u.get('needs')),
                ', '.join(sorted(n for n, u in cat['uniques'].items() if u.get('boosts'))) or '—',
                ('; не узнать: ' + ', '.join(lost)) if lost else ''))
            # уникальные, которые меняют правило рук, — из той же выжимки
            lost = add_unique_hands(cat['uniques'], digest, cat['hands'], folder)
            print('правило рук меняют уникальные: %s%s' % (
                ', '.join('%s — %s' % (n, ', '.join(u['hands'])) for n, u in sorted(cat['uniques'].items()) if u.get('hands')) or '—',
                ('; нет в каталоге: ' + ', '.join(lost)) if lost else ''))
        # базы, которых источники не знают, — ручная таблица с источником у каждой (catalog/extra/uniques.json)
        unique_file = here / 'uniques.json'
        given, unique_notes = add_known_bases(
            cat['uniques'], json.loads(unique_file.read_text(encoding='utf-8')) if unique_file.is_file() else {}, cat['bases'])
        print('базы уникальных из ручной таблицы: %s' % (
            ', '.join('%s — %s' % (name, cat['uniques'][name]['bases'][0]) for name in given) or '—'))
        for note in unique_notes:
            print('УНИКАЛЬНЫЕ (catalog/extra/uniques.json): %s' % note)
        for lang, names in unique_names.items():
            if lang in cat['lang'] and names:
                cat['lang'][lang]['uniques'] = names
    named = name_item_skills(cat, folder, skills)
    print('умения предметов: имена из таблицы умений игры — у %d камней' % named)
    return cat


def optional_source(name, url, folder=None):
    """Как read_source, но источник, добавленный в каталог позже: в папке источников его может не быть — тогда None
    (без папки — читается из сети, как и остальные). Так пересборка из старой папки ничего не качает молча."""
    if folder:
        path = Path(folder) / name
        return path.read_text(encoding='utf-8') if path.is_file() else None
    return read_source(name, url)


def boss_part(out, version, sources=None):
    """Часть «боссы» каталога: удары боссов (catalog/build_bosses.py — из сохранённого расчёта раздела «Боссы» сайта
    work/site/src/bosses/calc-<версия>.json) в папку версии out. Расчёт — этой версии; у раннего каталога (early.json
    в папке источников sources) — версии патча, а нет его — полной версии, от которой взято остальное. Расчёта нет —
    части нет, сборка идёт дальше; строка для вывода говорит, что вышло."""
    here = Path(__file__).resolve().parent
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    import build_bosses
    return build_bosses.build_into(here.parent, version, out, sources)



def damage_part(out, version, sources=None):
    """Часть «урон» каталога: числа умений, приспешников и боссов для счёта урона героя (catalog/build_damage.py — из
    таблиц игры выгрузки бестиария work/bestiary/gamedata/<версия>) в папку версии out — после части «боссы» (она
    нужна сборщику урона). Таблиц нет — части нет, сборка идёт дальше; строка для вывода говорит, что вышло."""
    here = Path(__file__).resolve().parent
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    import build_damage
    return build_damage.build_into(here.parent, version, out, sources)


def main():
    ap = argparse.ArgumentParser(description='Каталог данных игры')
    ap.add_argument('--fetch', action='store_true', help='скачать исходные файлы в папку --sources')
    ap.add_argument('--fetch-missing', action='store_true',
                    help='докачать в текущую версию папки --sources только те исходные файлы, которых в ней нет')
    ap.add_argument('--sources', help='папка с исходными файлами (иначе читаются из сети в память)')
    ap.add_argument('--out', help='куда записать каталог (иначе только сводка)')
    ap.add_argument('--lang', nargs='*', default=['ru', 'en'])
    args = ap.parse_args()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    if args.fetch:
        if not args.sources:
            ap.error('--fetch нужна папка --sources')
        folder = fetch(args.sources, args.lang)
    elif args.fetch_missing:
        if not args.sources:
            ap.error('--fetch-missing нужна папка --sources')
        folder = fetch_missing(args.sources, args.lang)
    else:
        folder = current(args.sources) if args.sources else None
    cat = build(folder, args.lang)
    print('версия данных игры: %s' % cat['version'])
    print('зон: %d | баз снаряжения: %d | семейств аффиксов: %d (ступеней %d) | камней: %d' % (
        len(cat['areas']), len(cat['bases']), len(cat['mods']), sum(len(f['mods']) for f in cat['mods'].values()),
        len(cat['gems'])))
    print('путевые камни: тиров %d, семейств аффиксов %d' % (
        len(cat['waystones']['tiers']), len(cat['waystones']['mods'])))
    print('собственных свойств баз: %d | вставок в гнёзда: %d | статов героя: %d' % (
        len(cat['implicits']), len(cat['augments']), len(cat['stats']['stats'])))
    flags = [b.get('drop') for b in cat['bases'].values() if b.get('name') and 'drop' in b]
    if flags:
        print('базы обычным предметом: падают %d, особым путём %d, не падают %d, вики не знает %d' % tuple(
            flags.count(x) for x in ('n', 'r', 'd', '-')))
    if cat['stats']['missing']:
        print('В ТАБЛИЦЕ СТАТОВ свойства, которых нет в данных игры: %s' % '; '.join(cat['stats']['missing']))
    for note in way_tools().lost(cat, way_tools().read()):
        print('НАПРАВЛЕНИЕ СВОЙСТВА (catalog/extra/stat-ways.json): %s' % note)
    if cat['craft']:
        pages = cat['craft']['pages']
        print('крафт: страниц классов %d, свойств с весом %d, свойств сущностей %d, очернённых %d; по имени найдено %d' % (
            len(pages), sum(len(p['normal']) for p in pages.values()),
            sum(len(p['essence']) + len(p['perfect_essence']) for p in pages.values()),
            sum(len(p['desecrated']) for p in pages.values()), cat['craft']['matched']))
        for note in cat['craft']['notes']:
            print('КРАФТ: %s' % note)
    else:
        print('крафт: выжимки poe2db в папке источников нет — части о крафте не будет')
    for lang, pack in cat['lang'].items():
        print('язык %s: названий баз %d, камней %d, текстов свойств %d, узлов зачарования %d, зон %d, уникальных %d' % (
            lang, len(pack['bases']), len(pack['gems']), len(pack['stats']), len((pack.get('anoint') or {}).get('nodes') or {}),
            len(pack.get('areas') or {}), len(pack.get('uniques') or {})))
    print('уникальных предметов: %d (с базами %d)' % (
        len(cat.get('uniques') or {}), sum(1 for u in (cat.get('uniques') or {}).values() if u['bases'])))
    jw = cat.get('jewels') or {}
    if jw:
        fams = [f for k, f in cat['mods'].items() if k.endswith('|misc')]
        print('самоцветы: баз %d, семейств свойств %d (свойств %d, из них утерянных с обёрткой %d), очернённых %d, '
              'ремесленных свойств эмоций %d, зачарований осквернения %d (+%d усиленных), катализаторов %d' % (
                  sum(1 for b in cat['bases'].values() if b.get('class') in JEWEL_CLASSES), len(fams),
                  sum(len(f['mods']) for f in fams), sum(len(f['mods']) for f in fams if f.get('rad')),
                  len(jw['desecrated']), len(jw['crafted']), len(jw['corruption']), len(jw['upgraded']), len(jw['catalysts'])))
        for note in jw.get('notes') or ():
            print('САМОЦВЕТЫ: %s' % note)
    else:
        print('самоцветы: баз самоцветов в данных нет — части нет')
    fl = cat.get('flasks') or {}
    if fl:
        fams = [f for k, f in cat['mods'].items() if k.endswith('|' + FLASK_DOMAIN)]
        mine = [b for b in cat['bases'].values() if b.get('class') in FLASK_CLASSES]
        print('флаконы и обереги: баз %d (с числами %d), семейств свойств %d (ступеней %d; префиксов %d, суффиксов %d), '
              'свойств уникальных %d, без веса появления %d (без строки текста — %d); источников ячеек оберегов: свойств %d, '
              'вставок %d, узлов %d' % (
                  len(mine), sum(1 for b in mine if b.get('flask')), len(fams), sum(len(f['mods']) for f in fams),
                  sum(len(f['mods']) for f in fams if f['gen'] == 'prefix'),
                  sum(len(f['mods']) for f in fams if f['gen'] == 'suffix'), len(fl['unique']), len(fl['legacy']),
                  len(fl.get('mute') or ()), len(fl['slots']['mods']), len(fl['slots']['augments']),
                  len(fl['slots']['nodes'])))
        for note in fl.get('notes') or ():
            print('ФЛАКОНЫ: %s' % note)
    else:
        print('флаконы и обереги: баз флаконов в данных нет — части нет')
    co = cat.get('coins') or {}
    if co:
        fams = [f for k, f in cat['mods'].items() if k.endswith('|' + co['domain'])]
        print('монеты Просперо: баз %d, семейств свойств %d (ступеней %d; префиксов %d, суффиксов %d; ступеней с уровнем '
              'появления выше 1 — %d), имён суффиксов %d (языков у имён %d), боссов с монетой %d' % (
                  sum(1 for b in cat['bases'].values() if b.get('class') in COIN_CLASSES), len(fams),
                  sum(len(f['mods']) for f in fams), sum(len(f['mods']) for f in fams if f['gen'] == 'prefix'),
                  sum(len(f['mods']) for f in fams if f['gen'] == 'suffix'),
                  sum(1 for f in fams for m in f['mods'] if (m.get('level') or 1) > 1), len(co['names']),
                  len({lang for v in co['names'].values() for lang in v}), len(co['bosses'])))
        for note in co.get('notes') or ():
            print('МОНЕТЫ: %s' % note)
    else:
        print('монеты Просперо: баз монет в данных нет — части нет')
    if cat['log']:
        first = next(iter(cat['log'].values()))
        print('тексты лога: %s — реплик %d, системных строк %d, текстов свойств %d' % (
            ', '.join(sorted(cat['log'])), len(first['say']), len(first['msg']), len(first.get('stat') or {})))
    else:
        print('тексты лога: таблиц игры (dat/) в папке источников нет — части не будет')
    if cat['names']:
        print('названия из игры для страниц: %s' % ', '.join(
            '%s %d (+%d узлов)' % (lang, len(p['names']), len(p['nodes'])) for lang, p in sorted(cat['names'].items())))
    if args.out:
        if not re.fullmatch(r'[0-9A-Za-z._-]{1,40}', cat['version']):
            raise ValueError('странная версия данных: %r' % cat['version'][:60])
        out = Path(args.out) / cat['version']
        out.mkdir(parents=True, exist_ok=True)
        (Path(args.out) / 'current.txt').write_text(cat['version'] + '\n', encoding='utf-8')
        dump = lambda name, data: (out / name).write_text(
            json.dumps(data, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        dump('meta.json', {'version': cat['version'], 'languages': list(cat['lang']), 'log': sorted(cat['log']),
                           'names': sorted(cat['names'])})
        for part in ('areas', 'bases', 'mods', 'gems', 'rules', 'waystones', 'implicits', 'augments', 'stats', 'emotions'):
            dump(part + '.json', cat[part])
        if cat.get('uniques'):
            dump('uniques.json', cat['uniques'])
        if cat.get('jewels'):
            dump('jewels.json', cat['jewels'])
        if cat.get('flasks'):
            dump('flasks.json', cat['flasks'])
        if cat.get('coins'):
            dump('coins.json', cat['coins'])
        if cat['craft']:
            dump('craft.json', cat['craft'])
        if cat.get('hands'):
            dump('hands.json', cat['hands'])
        for lang, pack in cat['lang'].items():
            dump('lang-%s.json' % lang, pack)
        import gzip
        if cat['log']:
            # системные строки всех языков — маленький файл: по нему плеер узнаёт язык клиента по самому логу
            dump('log-msg.json', {lang: pack['msg'] for lang, pack in sorted(cat['log'].items())})
        for lang, pack in cat['names'].items():
            # названия из игры на языке страницы — сжаты; программа читает только язык открытой страницы
            (out / ('names-%s.json.gz' % lang)).write_bytes(gzip.compress(
                json.dumps(pack, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), mtime=0))
        for lang, pack in cat['log'].items():
            # реплики всех NPC игры — большой файл: сжат; плеер читает только язык клиента и языки страниц
            (out / ('log-%s.json.gz' % lang)).write_bytes(gzip.compress(
                json.dumps(pack, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), mtime=0))
        # удары боссов — этой же сборкой: каждый файл каталога выходит из catalog/build.py (catalog/refresh.py и его
        # проверки собирают каталог только им)
        print(boss_part(out, cat['version'], folder))
        # числа урона героя — той же сборкой, после ударов боссов (сборщику урона нужен их файл)
        print(damage_part(out, cat['version'], folder))
        print('записано в %s' % out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
