# -*- coding: utf-8 -*-
"""Карты атласа для страницы «Карты» раздела «Боссы»: карта → её босс(ы) → биомы, где карта встречается.

    python -X utf8 work/site/tools/bosses/maps.py <проект>            записать work/site/src/bosses/maps-<версия>.json
    python -X utf8 work/site/tools/bosses/maps.py <проект> --check    ничего не писать; сказать, отличается ли записанное
    … --version <версия>                                              версия расчёта (иначе — work/site/src/bosses/current.txt)

Из чего (версия — та же, что у расчёта: work/site/src/bosses/current.txt или --version; нет полного каталога версии —
его файлы у раннего, catalog/<sources|data>/<версия>-early, как у calc.py):
  work/bestiary/biomes/maps-biomes-<версия>.json  карта атласа → биомы (таблицы игры EndgameMapLocations, EndgameMapBiomes,
                                                  EndgameMaps): только карты, у которых есть место на атласе;
  work/bestiary/biomes/names-<версия>.json        названия биомов на языках клиента (EndgameMapBiomes.Name);
  catalog/data/<версия>/areas.json, lang-<код>.json  названия карт на языках клиента (у тайского клиента часть карт — по-английски,
                                                  так и стоит), боссы зоны (WorldAreas.Bosses);
  catalog/sources/<версия>/dat/MonsterVarieties.json.gz  имена боссов, у которых нет страницы;
  catalog/sources/<версия>/world_areas.json       свойства зон уникальных карт (босс, обещанный описанием карты); у раннего
                                                  каталога их там нет — из таблиц игры work/dat/<версия>/ (WorldAreas, Mods);
  work/site/src/bosses/calc-<версия>.json         какие боссы карт есть у сайта (адрес страницы — по зоне из `places`).

Какие карты в списке (правило — здесь, сборка его не меняет):
  на атласе (есть в EndgameMapLocations):
    обычные карты — зоны Map*, кроме уникальных, цитаделей, башен и убежищ (98, с Залами матриарха и патриарха);
    башни Предтеч — пять зон по биомам с одним названием и одними боссами — одна строка, биомы — всех пяти («одно
      название» — на каждом языке клиента: в 1.0 английский пишет у новых карт название старой, а другие языки — своё);
    цитадели и их залы загадок (MapUberBoss_*Citadel*) и «Колония улья» (ChayulaLeague_TowerBoss) — места боссов
      городских биомов; боссы Колонии в расчёте до 1.0.1 без страниц — имена без ссылки;
    места босса карт из расчёта (зона строки раздела maps), какой бы ни была их зона: с 1.0.1 — карты и замки
      завоевателей (Conquerors_*), арены боссов экспедиции (ExpeditionSubArea_*Boss);
    карта, которую ставит на атлас задание («Осаждённая деревня»): в EndgameMapLocations её нет, биом называет ручной слой
      (manual.json, placed → biomes) по окну карты в игре — biomes.with_quests;
    уникальные карты с боссом (MapUnique*): босс назван в файлах игры (WorldAreas.Bosses) — «Изгой», «Башня Предтеч»
      (начальная), Западные и Восточные ворота — или обещан описанием карты (её свойство зоны, PROMISED ниже) —
      «Мегалиты эзомитов», «Безмолвная пещера»: у этих двух строка «босс в данных игры не найден»;
  нет на атласе — карты, которые сайт называет местом босса карт, но которых нет в EndgameMapLocations («Арройо», «Жеода»,
    «Терраса»); вариант карты с тем же названием и теми же боссами (зал задания, башня без биома) — та же строка, не новая;
  не в списке — арены верховных боссов (они в списке боссов, раздел «Верховные боссы»), убежища, экспедиции без босса,
    Делириум, город атласа, монастырь и крепость улья, руины ваал, места на атласе без боя, уникальные карты без босса.
Босс зоны — заглушка файлов игры («[DNT-UNUSED] …»), боссов нет вовсе или босс только обещан описанием карты: строка
карты «босс в данных игры не найден». Босс карт сайта без страницы (в расчёте page false — ударов в данных нет; в 1.0 —
Core of the Blight) — имя без ссылки, как у боссов Колонии.

Порядок биомов — шесть обычных (в порядке таблицы игры), потом океан и остров, потом города; Ориат без карт не показан.
Биомы замков (1.0: KaruiCastle, MarakethCastle, EzomyteCastle) игрок видит под именем обычного биома («Трава», «Пустыня»,
«Лес» — на каждом языке клиента): карта замка — в нём, второй «Травы» в списке нет (biomes.same_biomes); какой в
какой — `same` записи."""
import gzip
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gamedata import catalog_path  # noqa: E402
from biomes import read_source, same_biomes, with_quests  # noqa: E402

# уникальные карты, чей босс обещан описанием карты, а не назван в файлах: зона → её свойство зоны (WorldAreas.AreaMods,
# каталог catalog/sources/<версия>/world_areas.json; статы display_map_megalith_contains_bossrush,
# display_map_selenite_contains_essences); текст клиента, сверенный на poe2db 2026-12-03: «Contains a Powerful Boss
# Encounter» (Мегалиты эзомитов), «Contains an Imprisoned Boss that absorbs Essences from Rare Monsters» (Безмолвная
# пещера). Пропало свойство в новой версии игры — инструмент останавливается: строку надо пересмотреть.
PROMISED = {'MapUniqueMegalith': 'MapUniqueMegalith', 'MapUniqueSelenite': 'MapUniqueSelenite'}
MAIN = ('Water', 'Mountain', 'Grass', 'Forest', 'Swamp', 'Desert')            # шесть обычных биомов
ORDER = MAIN + ('Ocean', 'Island', 'EzomyteCity', 'FaridunCity', 'VaalCity', 'BreachCity', 'OriathCity')
SKIP = ('MapHideout', 'PlayerAtlasHideout', 'Expedition', 'Delirium_', 'G_Endgame_Town', 'ChayulaLeague', 'IncursionHub',
        'EndgameDoodad_', 'Map_HildaCampsite', 'Abyss_Pinnacle')
CITY_BOSS = ('ChayulaLeague_TowerBoss',)                                       # место босса биома «Крепость Разлома»


def slug_of(en):
    head = re.sub(r'^the\s+', '', en.strip(), flags=re.I).replace("'", '').replace('’', '')
    return re.sub(r'[^a-z0-9]+', '-', head.lower()).strip('-')


def table_area_mods(root, version, codes):
    """Свойства зон codes (WorldAreas.AreaMods → Mods.Id) из таблиц игры work/dat/<версия>/ — когда их нет в каталоге
    версии (у раннего каталога world_areas.json без area_mods). Таблиц нет или ширина строки не сошлась — {}."""
    folder = root / 'work' / 'dat' / version
    if not (folder / 'SOURCE.txt').is_file():
        return {}
    ok, off, _, _ = read_source(folder)
    if any(t in off or t not in ok for t in ('WorldAreas', 'Mods')):
        return {}
    with gzip.open(folder / 'WorldAreas.json.gz', 'rt', encoding='utf-8') as f:
        world = json.load(f)
    with gzip.open(folder / 'Mods.json.gz', 'rt', encoding='utf-8') as f:
        mods = json.load(f)
    return {r['Id']: [mods[i]['Id'] for i in r.get('AreaMods') or ()] for r in world if r['Id'] in codes}


def site_languages(root):
    codes = [p.stem for p in sorted((root / 'planner' / 'lang').glob('*.json'))
             if p.stem != 'raw' and re.fullmatch(r'[a-z]{2,3}(-[A-Za-z]{2,4})?', p.stem)]
    return sorted(codes, key=lambda c: ({'en': 0, 'ru': 1}.get(c, 2), c))


def build(root, version=None):
    root = Path(root).resolve()
    src = root / 'work' / 'site' / 'src' / 'bosses'
    version = version or (src / 'current.txt').read_text(encoding='utf-8').strip()
    langs = site_languages(root)
    biomes_dir = root / 'work' / 'bestiary' / 'biomes'
    lacking = [n for n in ('maps-biomes-%s.json' % version, 'names-%s.json' % version) if not (biomes_dir / n).is_file()]
    if lacking:
        raise SystemExit('нет %s в work/bestiary/biomes: их пишет biomes.py --version %s из таблиц игры этой версии '
                         '(work/dat/<версия>/: EndgameMapLocations, EndgameMapBiomes, EndgameMaps и названия на языках '
                         'клиента); без них страницы «Карты» этой версии нет' % (' и '.join(lacking), version))
    located = json.loads((biomes_dir / ('maps-biomes-%s.json' % version)).read_text(encoding='utf-8'))
    names = json.loads((biomes_dir / ('names-%s.json' % version)).read_text(encoding='utf-8'))
    if located.get('game') != version or names.get('game') != version:
        raise SystemExit('биомы — версии %s / %s, расчёт сайта — %s: стоп' % (located.get('game'), names.get('game'), version))
    located = with_quests(located, json.loads((src / 'manual.json').read_text(encoding='utf-8')))
    areas = json.loads(catalog_path(root, 'data', version, 'areas.json').read_text(encoding='utf-8'))
    area_names = {c: json.loads(catalog_path(root, 'data', version, 'lang-%s.json' % c).read_text(encoding='utf-8'))
                  .get('areas') or {} for c in langs if c != 'en'}
    with gzip.open(catalog_path(root, 'sources', version, 'dat/MonsterVarieties.json.gz'), 'rt', encoding='utf-8') as f:
        mv = json.load(f)['columns']
    world = json.loads(catalog_path(root, 'sources', version, 'world_areas.json').read_text(encoding='utf-8'))
    world = world if isinstance(world, dict) else {a['id']: a for a in world}
    mods_of = {code: (world.get(code) or {}).get('area_mods') for code in PROMISED}
    if any(v is None for v in mods_of.values()):       # у раннего каталога свойств зон нет — из таблиц игры версии
        mods_of = table_area_mods(root, version, PROMISED)
    for code, mod in PROMISED.items():
        if mod not in (mods_of.get(code) or []):
            raise SystemExit('у %s нет свойства зоны %s, которое обещает босса: правило PROMISED устарело' % (code, mod))
    monsters = {mid.rsplit('/', 1)[-1]: i for i, mid in enumerate(mv['Id'])}
    calc = json.loads((src / ('calc-%s.json' % version)).read_text(encoding='utf-8'))
    on_site = {}                                       # зона → адреса страниц боссов карт (порядок — как в зоне)
    for slug, b in calc['bosses'].items():
        if b['section'] != 'maps':
            continue
        for p in b['places']:
            on_site.setdefault(p['zone'], []).append(slug)

    def name_of(code):
        en = (areas.get(code) or {}).get('name') or code
        out = {'en': en}
        for c in langs:
            if c != 'en':
                out[c] = area_names[c].get(code) or en
        return out

    def monster_name(short):
        i = monsters.get(short)
        if i is None:
            return None
        n = {c: mv['Name'][c][i] for c in langs}
        return None if n['en'].startswith('[') or 'DNT' in n['en'] else n

    def site_boss(slug):
        """Босс карт сайта: со страницей — {slug} (ссылка); без страницы (расчёт: page false — ударов в данных нет) —
        имена без ссылки, по одному на часть имени, как боссы Колонии улья: [{name}]."""
        b = calc['bosses'][slug]
        if b.get('page', True):
            return [{'slug': slug}]
        return [{'name': {c: p.get(c) or p['en'] for c in langs}} for p in b['name']['parts']]

    def bosses_of(code):
        """([{slug} | {name}], нет босса: None | 'placeholder' | 'empty')."""
        ids = (areas.get(code) or {}).get('bosses') or []
        if code in on_site:
            return [x for s in on_site[code] for x in site_boss(s)], None
        found = [monster_name(i) for i in ids]
        named = [{'name': n} for n in found if n]
        if named:
            return named, None
        return [], ('placeholder' if ids else 'empty')

    castles = same_biomes(located, names)
    biome_ids = [b['id'] for b in located['biomes']]
    lacking = [b for b in ORDER if b not in biome_ids]
    if lacking:
        raise SystemExit('в таблице биомов нет %s: порядок биомов устарел' % lacking)

    def ordered(ids):
        ids = {castles.get(b, b) for b in ids}
        return [b for b in ORDER if b in ids]

    rows, left = [], {}
    by_key = {}
    for code, biomes in located['maps'].items():
        own = code in on_site or code in CITY_BOSS        # место босса карт — по расчёту или по правилу города
        if code.startswith(SKIP) and not own:
            left.setdefault('not a map with a boss of its own', []).append(code)
            continue
        if not code.startswith('Map') and not own:
            left.setdefault('other', []).append(code)
            continue
        bosses, none = bosses_of(code)
        if code.startswith('MapUberBoss_') and not any(code.startswith('MapUberBoss_' + c) for c in
                                                        ('IronCitadel', 'CopperCitadel', 'StoneCitadel', 'JadeCitadel')):
            left.setdefault('pinnacle arena (list of bosses, «Верховные боссы»)', []).append(code)
            continue
        kind = 'unique' if code.startswith('MapUnique') else 'map'
        if kind == 'unique' and not bosses:
            if code not in PROMISED:
                left.setdefault('unique map without a boss', []).append(code)
                continue
            none = 'promised'                          # босс обещан описанием карты, имени в файлах нет
        name = name_of(code)
        # одна строка на одно название с теми же боссами (пять башен Предтеч по биомам); название — то же на каждом языке:
        # в 1.0 у новых карт английский клиент пишет название старой карты, а другие языки — своё (Cloister — «Hidden
        # Grotto», по-русски «Обитель», у «Тайного грота» — «Тайный грот»): это разные строки
        key = (kind, json.dumps(name, sort_keys=True), tuple(sorted(json.dumps(x, sort_keys=True) for x in bosses)))
        if key in by_key:
            row = by_key[key]
            row['codes'].append(code)
            row['biomes'] = ordered(set(row['biomes']) | set(biomes))
            continue
        row = {'codes': [code], 'kind': kind, 'name': name, 'biomes': ordered(biomes), 'bosses': bosses, 'noboss': none}
        by_key[key] = row
        rows.append(row)
    # места боссов карт сайта, которых нет на атласе: вариант с тем же названием и теми же боссами — та же строка
    listed = {}
    for row in rows:
        for x in row['bosses']:
            if 'slug' in x:
                listed.setdefault(x['slug'], []).append(row)
    for code in sorted(on_site):
        if code in located['maps']:
            continue
        name = name_of(code)
        here = [x for s in on_site[code] for x in site_boss(s)]
        same = {json.dumps(x, sort_keys=True) for x in here}
        twins = [r for r in rows if r['name'] == name and {json.dumps(x, sort_keys=True) for x in r['bosses']} == same]
        if twins:
            twins[0].setdefault('variants', []).append(code)
            continue
        rows.append({'codes': [code], 'kind': 'offatlas', 'name': name, 'biomes': [], 'bosses': here, 'noboss': None})
    # адрес строки (якорь): английское название; второе такое же — с номером
    seen = {}
    for row in rows:
        s = slug_of(row['name']['en'])
        seen[s] = seen.get(s, 0) + 1
        row['slug'] = s if seen[s] == 1 else '%s-%d' % (s, seen[s])
    # каждый босс карт сайта — хотя бы в одной строке
    shown = {x['slug'] for r in rows for x in r['bosses'] if 'slug' in x}
    zones = {c for r in rows for c in r['codes'] + r.get('variants', [])}
    lost = sorted(s for s, b in calc['bosses'].items() if b['section'] == 'maps' and (
        s not in shown if b.get('page', True) else not any(p['zone'] in zones for p in b['places'])))
    if lost:
        raise SystemExit('боссы карт без строки на странице «Карты»: %s' % ', '.join(lost))
    biomes = []
    for bid in ORDER:
        count = sum(1 for r in rows if bid in r['biomes'])
        if not count:
            continue
        en = names['biomes']['en'][bid]
        biomes.append({'id': bid, 'slug': slug_of(en), 'main': bid in MAIN, 'count': count,
                       'name': {c: names['biomes'].get(c, {}).get(bid) or en for c in langs}})
    # «Уникальная карта» — слово клиента (EndgameMapContent.Name, UniqueMap)
    unique = {c: (names.get('content', {}).get(c) or {}).get('UniqueMap') or names['content']['en']['UniqueMap'] for c in langs}
    return {'game': version,
            'source': 'карта → биомы: %s; названия биомов: %s; названия карт и боссы зон — каталог программы %s; '
                      'боссы со страницей — расчёт сайта calc-%s.json'
                      % (located.get('source', '?'), names.get('source', '?'), version, version),
            'unique': unique, 'biomes': biomes, 'same': castles, 'maps': rows,
            'left': {k: sorted(v) for k, v in sorted(left.items())}}


def main(argv):
    root = Path(argv[0]).resolve()
    out = build(root, argv[argv.index('--version') + 1] if '--version' in argv else None)
    text = json.dumps(out, ensure_ascii=False, indent=1) + '\n'
    path = root / 'work' / 'site' / 'src' / 'bosses' / ('maps-%s.json' % out['game'])
    kinds = {}
    for r in out['maps']:
        kinds[r['kind']] = kinds.get(r['kind'], 0) + 1
    print('maps %s: %d rows (%s); biomes: %s' % (out['game'], len(out['maps']),
                                               ', '.join('%s %d' % kv for kv in sorted(kinds.items())),
                                               ', '.join('%s %d' % (b['id'], b['count']) for b in out['biomes'])))
    print('  without a boss in the game files: %s' % ', '.join(
        '%s (%s)' % (r['codes'][0], r['noboss']) for r in out['maps'] if r['noboss']))
    for k, v in out['left'].items():
        print('  not listed — %s: %d' % (k, len(v)))
    if '--check' in argv:
        same = path.is_file() and path.read_text(encoding='utf-8') == text
        print('%s: %s' % (path.name, 'the same' if same else 'DIFFERS — run maps.py'))
        return 0 if same else 1
    path.write_text(text, encoding='utf-8', newline='\n')
    print('-> %s' % path)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
