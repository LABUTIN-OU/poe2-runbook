# -*- coding: utf-8 -*-
"""Биомы карт атласа из таблиц игры: два файла для страницы «Карты» (maps.py) и части «боссы» каталога программы
(catalog/build_bosses.py: load_biomes, load_powerful).

    python -X utf8 work/site/tools/bosses/biomes.py <проект> --version <версия>            записать оба файла
    python -X utf8 work/site/tools/bosses/biomes.py <проект> --version <версия> --check    ничего не писать; сказать,
                                                                                         отличаются ли записанные

Из чего — work/dat/<версия>/ (таблицы, прочитанные из установленного клиента: work/dat/tools/steam_tables.py; там же
SOURCE.txt — откуда, чем, когда, ширина строк):
  EndgameMapLocations  место на атласе: карта (строка EndgameMaps) и биомы места (строки EndgameMapBiomes);
  EndgameMaps          карта → зона (строка WorldAreas);
  EndgameMapBiomes     биом: Id, название, зона биома и зона его босса (WorldAreas), метки (Tags);
  WorldAreas, Tags     коды зон и меток;
  lang/<язык клиента>/EndgameMapBiomes, EndgameMapContent — названия на языках клиента.
У каждой таблицы ширина строки должна сойтись со схемой (SOURCE.txt, «ширина сошлась»), число строк — как в SOURCE.txt;
иначе — стоп.

Итог — work/bestiary/biomes/:
  maps-biomes-<версия>.json  {game, source, biomes: [{id, name, area, bossArea, areaTag, monsterTag}] в порядке таблицы,
                             maps: {код зоны: [id биома]}}: зона каждого места на атласе; биомы — всех мест этой карты
                             вместе, в порядке таблицы биомов; место без биомов — [];
  names-<версия>.json        {game, source, biomes: {язык: {id: название}}, content: {язык: {id: название}}}: английский —
                             из таблицы, остальные — из lang/; язык, где каждое название совпало с английским, — подстановка
                             программы чтения, а не перевод: его в файле нет.
Не берётся столбец мест AdjacentBiomes (с 1.0; у портов — «вода, океан», у морских берегов — суша рядом): по виду это
соседство места, а не биом карты; в биомы карты он не входит, его места — в выводе."""
import gzip
import json
import re
import sys
from pathlib import Path

TABLES = ('EndgameMapLocations', 'EndgameMaps', 'EndgameMapBiomes', 'WorldAreas', 'Tags')
IN_LANGS = ('EndgameMapBiomes', 'EndgameMapContent')
# папки языков клиента → коды языков программы (порядок — как в catalog/dat_pack.py, LANGS)
LANGS = {'English': 'en', 'Russian': 'ru', 'German': 'de', 'French': 'fr', 'Spanish': 'es',
         'Portuguese': 'pt', 'Japanese': 'ja', 'Korean': 'ko', 'Thai': 'th', 'Traditional Chinese': 'zh-Hant',
         'Turkish': 'tr'}


def read_source(folder):
    """SOURCE.txt: ({таблица: строк} — ширина сошлась, {таблица: строк} — не сошлась, «чем», «когда»)."""
    text = (folder / 'SOURCE.txt').read_text(encoding='utf-8')
    ok, off, part = {}, {}, None
    for line in text.splitlines():
        if not line.strip():
            part = None
        elif not line.startswith(' '):              # заголовок списка
            part = ('off' if line.startswith('ШИРИНА СТРОКИ НЕ СОШЛАСЬ') else
                    'ok' if line.startswith('ТАБЛИЦЫ, ширина сошлась') else None)
        elif part == 'off':                         # «  Имя: строк N, в файле X, по схеме Y»
            m = re.match(r'\s+(\w+): строк (\d+)', line)
            if m:
                off[m.group(1)] = int(m.group(2))
        elif part == 'ok':                          # «  Имя: N, Имя: N, …»
            ok.update((n, int(r)) for n, r in re.findall(r'(\w+): (\d+)', line))
    how = re.search(r'^Чем: (.*?)\.?$', text, re.M)
    when = re.search(r'^Когда: (\d{4}-\d\d-\d\d \d\d:\d\d)', text, re.M)
    return ok, off, how and how.group(1), when and when.group(1)


def load(path):
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        return json.load(f)


def build(root, version):
    root = Path(root).resolve()
    folder = root / 'work' / 'dat' / version
    if not (folder / 'SOURCE.txt').is_file():
        raise SystemExit('нет work/dat/%s/SOURCE.txt: таблиц игры этой версии нет (их читает из клиента '
                         'work/dat/tools/steam_tables.py)' % version)
    ok, off, how, when = read_source(folder)
    tables = {}
    for name in TABLES + tuple(t for t in IN_LANGS if t not in TABLES):
        if name in off:
            raise SystemExit('%s: ширина строки не сошлась со схемой (SOURCE.txt) — столбцы читаются неверно: стоп' % name)
        if name not in ok:
            raise SystemExit('%s: в SOURCE.txt нет среди таблиц, у которых ширина сошлась: стоп' % name)
        rows = load(folder / (name + '.json.gz'))
        if len(rows) != ok[name]:
            raise SystemExit('%s: в файле строк %d, в SOURCE.txt — %d: стоп' % (name, len(rows), ok[name]))
        if any(r.get('_index') != i for i, r in enumerate(rows)):
            raise SystemExit('%s: номера строк (_index) идут не по порядку: стоп' % name)
        tables[name] = rows
    world, tags, biome_rows = tables['WorldAreas'], tables['Tags'], tables['EndgameMapBiomes']

    def area(i):
        return None if i is None else world[i]['Id']

    def tag(i):
        return None if i is None else tags[i]['Id']

    biomes = [{'id': b['Id'], 'name': b['Name'], 'area': area(b['WorldArea']), 'bossArea': area(b['BossWorldArea']),
               'areaTag': tag(b['AreaTag']), 'monsterTag': tag(b['MonsterTag'])} for b in biome_rows]
    ids = [b['Id'] for b in biome_rows]
    if len(set(ids)) != len(ids):
        raise SystemExit('EndgameMapBiomes: Id повторяется: стоп')
    maps, adjacent = {}, {}
    for loc in tables['EndgameMapLocations']:
        if loc['Map'] is None:
            raise SystemExit('EndgameMapLocations, строка %d: место без карты: стоп' % loc['_index'])
        zone = area(tables['EndgameMaps'][loc['Map']]['WorldArea'])
        if zone is None:
            raise SystemExit('EndgameMaps, строка %d: карта без зоны: стоп' % loc['Map'])
        maps.setdefault(zone, set()).update(loc['Biomes'] or ())
        if loc.get('AdjacentBiomes'):
            adjacent.setdefault(zone, set()).update(loc['AdjacentBiomes'])
    maps = {z: [ids[i] for i in sorted(v)] for z, v in sorted(maps.items())}
    adjacent = {z: [ids[i] for i in sorted(v)] for z, v in sorted(adjacent.items())}
    stamp = 'установленный клиент игры, прочитаны %s инструментом %s; ширина строк сошлась' % (when or '?', how or '?')
    located = {'game': version,
               'source': 'таблицы игры EndgameMapBiomes, EndgameMapLocations, EndgameMaps, WorldAreas, Tags (%s). Биомы '
                         'карты — столбец Biomes её мест; столбец AdjacentBiomes (соседство места) не взят.' % stamp,
               'biomes': biomes, 'maps': maps}
    # названия на языках клиента
    names = {'game': version, 'source': 'таблицы игры EndgameMapBiomes, EndgameMapContent на языках клиента (%s)' % stamp,
             'biomes': {}, 'content': {}}
    dropped = []
    english = {t: tables[t] for t in IN_LANGS}
    for lang_dir, code in LANGS.items():
        for table, key in (('EndgameMapBiomes', 'biomes'), ('EndgameMapContent', 'content')):
            if code == 'en':
                rows = english[table]
            else:
                path = folder / 'lang' / lang_dir / (table + '.json.gz')
                if not path.is_file():
                    continue
                rows = load(path)
                if len(rows) != len(english[table]):
                    raise SystemExit('%s на языке %s: строк %d, на английском %d: стоп'
                                     % (table, lang_dir, len(rows), len(english[table])))
                if [r.get('Id') for r in rows] != [r.get('Id') for r in english[table]]:
                    raise SystemExit('%s на языке %s: Id строк не те, что на английском: стоп' % (table, lang_dir))
                texts = [(r.get('Name'), e.get('Name')) for r, e in zip(rows, english[table]) if e.get('Name')]
                if texts and all(a == b for a, b in texts):
                    dropped.append('%s %s' % (code, table))
                    continue
            names[key][code] = {r['Id']: r['Name'] for r in rows if r.get('Id') and r.get('Name')}
    return located, names, adjacent, dropped


def same_biomes(located, names):
    """{биом: биом выше по таблице, который игрок видит под тем же именем} — на каждом языке клиента (names-<версия>.json).
    С 1.0 это биомы замков: KaruiCastle — «Трава», MarakethCastle — «Пустыня», EzomyteCastle — «Лес». Кто пишет биомы
    игроку (maps.py, catalog/build_bosses.py), кладёт карту замка в обычный биом: второй «Травы» в списке нет."""
    langs, first, same = sorted(names.get('biomes') or ()), {}, {}
    for b in located['biomes']:
        called = tuple(names['biomes'][c].get(b['id']) for c in langs)
        if called and None not in called:
            if first.setdefault(called, b['id']) != b['id']:
                same[b['id']] = first[called]
    return same


def with_quests(located, manual):
    """located, и в его `maps` — карты, которые ставит на атлас задание: в таблице мест их нет, а в игре они на атласе, и окно карты
    называет биом. Называет их ручной слой сайта (manual.json: placed → biomes, запись боя — в его why). Кто пишет биомы игроку,
    берёт карты отсюда (maps.py, catalog/build_bosses.py)."""
    known, maps = {b['id'] for b in located['biomes']}, dict(located['maps'])
    for x in manual.get('placed') or ():
        for zone in x.get('zones') or () if x.get('biomes') else ():
            if zone not in maps:                    # появилось место в таблице — верна она
                if set(x['biomes']) - known:
                    raise SystemExit('manual.json, placed: у %s биомы %s, а в таблице игры их нет' % (zone, x['biomes']))
                maps[zone] = list(x['biomes'])
    return dict(located, maps=maps)


def main(argv):
    if '--version' not in argv:
        print(__doc__)
        return 2
    root = Path(argv[0]).resolve()
    version = argv[argv.index('--version') + 1]
    located, names, adjacent, dropped = build(root, version)
    out = root / 'work' / 'bestiary' / 'biomes'
    files = {out / ('maps-biomes-%s.json' % version): located, out / ('names-%s.json' % version): names}
    zones = located['maps']
    print('%s: мест на атласе — зон %d (без биома %d); биомов %d: %s' % (
        version, len(zones), sum(1 for v in zones.values() if not v), len(located['biomes']),
        ', '.join('%s %d' % (b['id'], sum(1 for v in zones.values() if b['id'] in v)) for b in located['biomes'])))
    print('  названия: языков %d (%s); «мощный босс карты» (PowerfulMapBoss) — на %d'
          % (len(names['biomes']), ', '.join(names['biomes']),
             sum(1 for c in names['content'].values() if c.get('PowerfulMapBoss'))))
    if dropped:
        print('  не перевод (все названия = английским), в файле нет: %s' % ', '.join(dropped))
    if adjacent:
        print('  AdjacentBiomes, не взято (%d зон): %s' % (len(adjacent), '; '.join(
            '%s %s' % (z, '/'.join(v)) for z, v in adjacent.items())))
    differs = 0
    for path, body in files.items():
        text = json.dumps(body, ensure_ascii=False, indent=1) + '\n'
        if '--check' in argv:
            same = path.is_file() and path.read_text(encoding='utf-8') == text
            differs += not same
            print('%s: %s' % (path.name, 'the same' if same else 'DIFFERS — run biomes.py'))
            continue
        path.write_text(text, encoding='utf-8', newline='\n')
        print('-> %s' % path)
    return 1 if differs else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
