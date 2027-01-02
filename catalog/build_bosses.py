# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Удары боссов для программы: сжатый файл каталога catalog/data/<версия>/bosses.json.gz из сохранённого расчёта сайта.

Источник чисел один — расчёт раздела «Боссы» сайта (work/site/src/bosses/calc-<версия>.json, его пишет
work/site/tools/bosses/calc.py из таблиц игры; правила — work/site/tools/bosses/RULES.md). Второго расчёта здесь нет:
файл программы — те же числа, только то, что нужно программе (planner/bossdanger.py), и имена на десяти языках сайта.

    python -I -X utf8 catalog/build_bosses.py [--project ПАПКА] [--version 0.5.5.10] [--out catalog/data]

Версию называет work/site/src/bosses/current.txt (или --version); папка каталога этой версии должна быть. Файл
собирается одинаково из одних и тех же источников (байт в байт). В день новой версии игры — после calc.py сайта и
после установки нового каталога (catalog/refresh.py --install): иначе у программы нового каталога ударов нет, и блок
боссов говорит «данных об ударах нет».

Что в файле: {version — формат, game — версия расчёта, crit — прибавка крита монстра в процентах, langs — языки по
порядку, and — слово «и» каждого языка, units — единицы числа удара сайта {u_sec, u_hit, u_combo, u_hits_N: [по
языкам]}, names — имена ударов [по языкам], bosses — {слаг страницы: {key — ключ
расчёта (id записи справочника у боссов кампании, id монстра у прочих), ids — id монстров игры (последняя часть
пути, как в areas.json), section (act1…act6, trials, temple, pinnacle, maps, content — боссы контента карт: Разлом, маяки
ваал…), kind (fixed | pair | interlude | tier | range — уровень боя выбирают ключом или уровнем героя (испытания, храм)
либо его поднимает ход сюжета (растущая зона кампании: levels — каждый возможный) | repeat — вершинный босс: levels — [первый
бой, повторный]),
levels, tiers (карты и контент карт), also — как ещё игра зовёт этого босса: имена тел других его фаз по языкам («Жеонор, порочный
волк» у графа; других имён нет — ключа нет), rarity («rare» — игра ставит босса редким монстром; уникальный — ключа нет), places — [{zone, levels, name — по языкам}] (у контента карт zone — «content:<id
EndgameMapContent>», зоны игры у него нет), name — имя босса по языкам, cond — оговорка боя по языкам или null, lead — записка сайта
о бое по языкам или null, page — есть ли страница на сайте, resist — сопротивления босса {стихия: %} из таблиц игры
(пусто — сопротивлений нет; ключа нет — неизвестно: у монстров боя они разные), attacks — [{key, n — номер имени, hits,
per, lv — {уровень: [how, {тип: верх разброса}, {тип: низ разброса}, куски]}}]}} (how — hit: удар; beam: луч, числа за
попадание; dot: урон в секунду; often: луч, что бьёт чаще OFTEN раз в секунду, — числа за секунду; куски — [[how, верх, низ]]: части того же
удара, которые какому-то герою больнее числа страницы, — calc.py, hidden; таких нет — нет и четвёртого места; удар
напарника босса назван вместе с его именем), biomes — [{id, name — по языкам}],
mapBiomes — {код зоны карты: [id биома]}, powerful
— название значка «мощный босс карты» по языкам} (биомов нет, пока нет work/bestiary/biomes/maps-biomes-<версия>.json;
названия биомов и значка на языках — из work/bestiary/biomes/names-<версия>.json, выгрузки таблиц EndgameMapBiomes и
EndgameMapContent; значка нет, пока его названия нет на каждом языке). Биом замка (1.0: KaruiCastle…) игрок видит под
именем обычного биома («Трава») — в файле его карты в нём (same_biomes в work/site/tools/bosses/biomes.py, как на сайте).
Удар, чьё число на каком-то уровне под сомнением (doubt, rules), в файл не идёт — его нет и в таблице сайта."""
import argparse
import gzip
import io
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# 2 — у числа удара и низ разброса (вид удара: «убьёт» — и слабейшим попаданием), у босса — сопротивления
FORMAT = 2
# Луч, что бьёт чаще этого в секунду (rate расчёта — раз в сколько секунд), в файле — за секунду: у ограды Яманры десять
# попаданий в секунду, и «5% за попадание» читалось как безобидное, а стоять в ней — смерть за три секунды. Число — то же, за сколько
# попаданий программа считает луч смертельным (planner/bossdanger.py, ONE_HITS): реже — его ещё считают попаданиями
OFTEN = 3


def build(project, version=None):
    """Содержимое файла (dict) и счёт для вывода. Слова и имена раздела — тем же кодом, что строит страницы сайта
    (work/site/tools/bosses/pages.py): имя удара и босса в программе то же, что на его странице."""
    src = project / 'work' / 'site' / 'src' / 'bosses'
    version = version or (src / 'current.txt').read_text(encoding='utf-8').strip()
    data = json.loads((src / ('calc-%s.json' % version)).read_text(encoding='utf-8'))
    sys.path.insert(0, str(project / 'work' / 'site' / 'tools' / 'bosses'))
    import pages
    langs = [{'code': c} for c in data['head']['langs']]
    sec = pages.Section(project, langs)
    # Section берёт версию из current.txt; другая версия — тот же код на её файле
    sec.version, sec.head, sec.bosses = version, data['head'], data['bosses']
    codes = [x['code'] for x in langs]
    missing = {c: sec.lacks(c) for c in codes}
    missing = {c: m for c, m in missing.items() if m}
    if missing:
        raise SystemExit('у языков сайта не хватает слов раздела: %s' % missing)
    names, name_at = [], {}

    def name_index(texts):
        key = tuple(texts)
        if key not in name_at:
            name_at[key] = len(names)
            names.append(list(key))
        return name_at[key]

    def called(code, b, a):
        """Имя удара. Напарник босса подписан и здесь («Эсси: Отложенные взрывы»): на сайте его имя стоит над карточками, а
        в программе у удара одна строка."""
        name = sec.name_of(code, a)
        return sec.w(code, 'mate_hit', who=sec.mate_name(code, b, a['mate'], True), hit=name) if a.get('mate') else name

    def number(e, rate=None):
        ts, how = sorted(e['types'].items()), e.get('how') or 'hit'
        if how == 'beam' and rate and 1 / rate > OFTEN:
            how, ts = 'often', [(t, (round(lo / rate, 1), round(hi / rate, 1))) for t, (lo, hi) in ts]
        return [how, {t: hi for t, (_lo, hi) in ts}, {t: lo for t, (lo, _hi) in ts}]

    out = {}
    held = attacks = 0
    for slug, b in sec.bosses.items():
        rows = []
        for a in b['attacks']:
            if any(e.get('rules') or e.get('doubt') for e in a['levels'].values()):
                held += 1
                continue
            lv = {}
            for level, e in a['levels'].items():
                lv[level] = number(e, a.get('rate'))
                if e.get('more'):
                    lv[level].append([number(p, a.get('rate')) for p in e['more']])
            row = {'key': a['key'], 'n': name_index(called(c, b, a) for c in codes), 'lv': lv}
            if a.get('hits'):
                row['hits'] = a['hits']
            if a.get('per'):
                row['per'] = a['per']
            rows.append(row)
            attacks += 1
        lev = b['levels']
        rec = {'key': b['key'], 'ids': sorted({i.split('/')[-1] for i in b['ids']}), 'section': b['section'],
               'kind': lev['kind'], 'levels': lev['list'],
               'places': [{'zone': p['zone'], 'levels': p.get('levels') or lev['list'],
                           'name': [p['name'].get(c) or p['name'].get('en') or p['zone'] for c in codes]}
                          for p in b['places']],
               'name': [sec.boss_name(c, b) for c in codes],
               'cond': [sec.m(c, b['cond']) for c in codes] if b.get('cond') else None,
               # записка сайта о бое («Четыре боя подряд, и с каждым он сильнее.») — строкой под уровнем боя
               'lead': [sec.m(c, b['lead']) for c in codes] if b.get('lead') else None,
               'page': bool(b.get('page')), 'attacks': rows}
        if lev.get('tiers'):
            rec['tiers'] = lev['tiers']
        # босс, который в бою меняет тело, а с ним имя (фазы расчёта сайта): по этим именам его тоже ищут
        also = [p['called'] for p in b.get('phases') or () if p.get('called')]
        if also:
            rec['also'] = [[x[c] for c in codes] for x in also]
        if b.get('rarity'):             # редкий монстр на арене босса (командиры лиги): здоровье — редкого (build_damage.py)
            rec['rarity'] = b['rarity']
        # сопротивления босса (расчёт сайта, gamedata.resists: нули не пишутся — пусто значит «сопротивлений нет»); у
        # монстров одного боя разные — расчёт пишет null: неизвестно, ключа нет
        if isinstance(b.get('resist'), dict):
            rec['resist'] = {t: v for t, v in sorted(b['resist'].items())}
        out[slug] = rec
    # единицы числа удара — слова сайта («в секунду», «за попадание», «за два удара», «за удар серии»)
    units = sorted(k for k in sec.words[sec.general]['words'] if k.startswith('u_'))
    body = {'version': FORMAT, 'game': version, 'crit': sec.head.get('critBonus', 30), 'langs': codes,
            'and': [sec.w(c, 'and') for c in codes], 'units': {k: [sec.w(c, k) for c in codes] for k in units},
            'names': names, 'bosses': out}
    biomes = load_biomes(project, version, codes)
    if biomes:
        body['biomes'], body['mapBiomes'] = biomes
    powerful = load_powerful(project, version, codes)
    if powerful:
        body['powerful'] = powerful
    return body, {'bosses': len(out), 'attacks': attacks, 'held': held, 'names': len(names),
                  'biomes': len(body.get('biomes') or ())}


def load_biomes(project, version, codes):
    """Биомы карт: ([{id, name — по языкам}] в порядке таблицы игры, {код зоны: [id биома]}) или None — файла нет.

    Карта → биомы — итог таблиц игры EndgameMapLocations, EndgameMapBiomes, EndgameMaps
    (work/bestiary/biomes/maps-biomes-<версия>.json). Названия — из файлов игры: у шести биомов природы — варианты узла
    атласа «Океан и острова также считаются другим биомом» на языке страницы (planner/static/atlasstats.<код>.json:
    узел, чьи английские варианты — эти названия); у остальных — название таблицы EndgameMapBiomes: на языке, если
    выгрузка этого языка лежит рядом (names в файле биомов), иначе английское."""
    path = project / 'work' / 'bestiary' / 'biomes' / ('maps-biomes-%s.json' % version)
    if not path.is_file():
        return None
    src = json.loads(path.read_text(encoding='utf-8'))
    sys.path.insert(0, str(project / 'work' / 'site' / 'tools' / 'bosses'))
    from biomes import same_biomes, with_quests
    manual = project / 'work' / 'site' / 'src' / 'bosses' / 'manual.json'
    if manual.is_file():                # карты, которые ставит на атлас задание: в таблице мест их нет
        src = with_quests(src, json.loads(manual.read_text(encoding='utf-8')))
    en = {b['id']: b['name'] for b in src['biomes']}
    local = {c: {} for c in codes}
    # названия таблицы EndgameMapBiomes на языках (names-<версия>.json рядом — выгрузка таблиц игры) — первыми
    names = load_names(project, version)
    for c in codes:
        local[c].update((names.get('biomes') or {}).get(c) or {})
    # варианты узла атласа на языках (порядок вариантов один на всех языках)
    static = project / 'planner' / 'static'
    stats = {c: json.loads((static / ('atlasstats.%s.json' % c)).read_text(encoding='utf-8'))
             for c in codes if (static / ('atlasstats.%s.json' % c)).is_file()}
    want = set(en.values())
    node = next((k for k, v in (stats.get('en') or {}).items()
                 if isinstance(v, dict) and len(v.get('opts') or ()) > 2 and set(v['opts']) <= want), None)
    if node:
        opts_en = stats['en'][node]['opts']
        by_name = {name: i for i, name in enumerate(opts_en)}
        for bid, name in en.items():
            if name in by_name:
                for c in codes:
                    opts = ((stats.get(c) or {}).get(node) or {}).get('opts') or []
                    if len(opts) == len(opts_en):
                        local[c].setdefault(bid, opts[by_name[name]])
    # биомы под именем обычного биома (замки) — в нём: второй «Травы» в списке нет
    same = same_biomes(src, names)
    biomes = [{'id': b['id'], 'name': [local[c].get(b['id']) or en[b['id']] for c in codes]} for b in src['biomes']
              if b['id'] not in same]
    order = {b['id']: i for i, b in enumerate(biomes)}
    return biomes, {z: sorted({same.get(i, i) for i in ids}, key=order.get) for z, ids in sorted(src['maps'].items()) if ids}


def load_names(project, version):
    """Названия из таблиц игры EndgameMapBiomes и EndgameMapContent на языках ({biomes: {язык: {id: название}},
    content: {…}}; work/bestiary/biomes/names-<версия>.json) или {} — выгрузки нет."""
    path = project / 'work' / 'bestiary' / 'biomes' / ('names-%s.json' % version)
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}


def load_powerful(project, version, codes):
    """Название значка узла атласа «мощный босс карты» (EndgameMapContent.Name, id PowerfulMapBoss) по языкам — только
    когда оно есть на каждом языке страницы; иначе None (строки условий о нём нет)."""
    content = load_names(project, version).get('content') or {}
    got = [(content.get(c) or {}).get('PowerfulMapBoss') for c in codes]
    return got if all(got) else None


def build_into(project, version, folder, sources=None):
    """Часть «боссы» сборки каталога (catalog/build.py, boss_part): файл ударов в папку каталога folder — те же байты,
    что у python catalog/build_bosses.py --version <расчёт>. Расчёт — версии каталога version; у раннего каталога
    (в папке источников sources есть early.json: таблицы — новой версии, остальное — от полной версии base) — версии
    патча, а нет его — версии base. Сохранённого расчёта сайта (или кода страниц раздела) нет — файла нет, сборка
    каталога идёт дальше. Строка для вывода сборки."""
    project, folder = Path(project), Path(folder)
    site = project / 'work' / 'site'
    tried = [version]
    if version.endswith('-early'):
        tried.append(version[:-len('-early')])
    base = early_base(sources)
    if base:
        tried.append(base)
    tried = list(dict.fromkeys(tried))
    calc = next((v for v in tried if (site / 'src' / 'bosses' / ('calc-%s.json' % v)).is_file()), None)
    if calc is None or not (site / 'tools' / 'bosses' / 'pages.py').is_file():
        return ('боссы: расчёта сайта нет (work/site/src/bosses/calc-<%s>.json пишет work/site/tools/bosses/calc.py)'
                ' — части о боссах не будет' % ' | '.join(tried))
    try:
        body, count = build(project, calc)
    except SystemExit as e:
        return 'боссы: %s — части о боссах не будет' % e
    data, raw = pack(body)
    (folder / 'bosses.json.gz').write_bytes(data)
    return ('боссы: расчёт сайта %s%s — %d боссов, %d ударов (%d под сомнением — не в файле), %d имён, биомов %d%s; '
            '%d байт (%d без сжатия)' % (
                calc, '' if calc == version else ' (ранний каталог: числа той версии)', count['bosses'],
                count['attacks'], count['held'], count['names'], count['biomes'],
                '' if body.get('powerful') else ', названия значка «мощный босс карты» нет', len(data), raw))


def early_base(sources):
    """Ранний каталог: полная версия, от которой взято всё, что не из таблиц новой версии (early.json в папке
    источников, его пишет catalog/refresh.py --early), или None."""
    if not sources:
        return None
    try:
        base = json.loads((Path(sources) / 'early.json').read_text(encoding='utf-8')).get('base')
    except (OSError, ValueError, AttributeError):
        return None
    return base if isinstance(base, str) and base else None


def pack(body):
    """Байты файла: тот же JSON — те же байты (gzip без времени и имени)."""
    raw = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    buf = io.BytesIO()
    with gzip.GzipFile(filename='', mode='wb', fileobj=buf, mtime=0, compresslevel=9) as f:
        f.write(raw)
    return buf.getvalue(), len(raw)


def main(argv=None):
    ap = argparse.ArgumentParser(description='Удары боссов для программы — из сохранённого расчёта сайта')
    ap.add_argument('--project', default=str(HERE.parent), help='папка проекта')
    ap.add_argument('--version', help='версия расчёта (по умолчанию — work/site/src/bosses/current.txt)')
    ap.add_argument('--out', help='папка каталога данных (по умолчанию <проект>/catalog/data)')
    args = ap.parse_args(argv)
    project = Path(args.project).resolve()
    body, count = build(project, args.version)
    folder = Path(args.out or project / 'catalog' / 'data') / body['game']
    if not folder.is_dir():
        raise SystemExit('нет папки каталога этой версии: %s — сначала каталог (catalog/build.py или refresh.py --install)'
                         % folder)
    data, raw = pack(body)
    (folder / 'bosses.json.gz').write_bytes(data)
    print('bosses.json.gz: %d боссов, %d ударов (%d под сомнением — не в файле), %d имён, биомов %d; %d байт (%d без сжатия)'
          ' -> %s' % (count['bosses'], count['attacks'], count['held'], count['names'], count['biomes'], len(data), raw,
                      folder))


if __name__ == '__main__':
    main()
