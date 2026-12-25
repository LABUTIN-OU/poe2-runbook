# -*- coding: utf-8 -*-
"""Данные раздела «Свойства» одной версии игры → src/mods/data-<версия>.json, current.txt и pics-needed.json.
Ничего не качает: всё берётся из файлов проекта.

    python -I -X utf8 work/site/tools/mods/data.py <проект>            собрать
    python -I -X utf8 work/site/tools/mods/data.py <проект> --check    ничего не писать: сказать, чем данные раздела
                                                                       отличаются от того, что собралось бы сейчас

Откуда что:
  классы на сайте, их базы, что падают белыми, рисунки баз — каталог игры (bases.json; правило — classes.py);
  страницы весов (normal с весами, essence, perfect_essence, desecrated) — у самоцветов: каталог (craft.json) как есть; у
      остальных — правилом ведущей (build_pages: набор — таблица игры, веса — poe2db или оценка выжимки) из полей poe2db
      (выжимка каталога у 16 классов «Крафта», выжимка раздела src/mods/poe2db — fetch.py digest — у остальных), собранных
      функцией каталога build_craft (catalog/build.py) с текстами свойств его же функцией stat_texts по источникам
      каталога (mods.json, stat_descriptions.json, dat/stat_descriptions.csd.gz); чья строка poe2db — решает текст игры, а
      id выжимки — подсказка (там же: row_mod). Сначала тем же путём собираются страницы
      самого каталога (с его базами и семействами, как в build): не равны его craft.json — стоп (путь сборки раздела
      другой, чем у каталога); страницы «Крафта» раздела выходят равными craft.json — числа раздела и программы одни;
  сущности и сплавы страниц — таблица игры (правило ведущей 17.12.2026, как набор ступеней сфер): выжимка трёх таблиц
      src/mods/game/essences-<версия>.json (fetch.py game — из work/dat/<версия>, без загрузки), строки — essence_rows;
      у 16 страниц «Крафта» — как в каталоге (его craft.json), их набор только сверяется; сверка с poe2db — в выводе;
  названия на десяти языках — языковые слои и пакеты названий каталога (таблицы игры): классы, базы, сущности и сплавы,
      кости, сферы, владыки («Баланс сил: Аманаму»), «Колодец душ», статы защиты (роды доспехов);
  строки страницы класса — planner/modsref.py (общий расчёт с блоком «Возможные свойства» программы).
Рисунки: pics-needed.json — каждая картинка страниц раздела с путём её рисунка в игре (кладёт их fetch.py shrink)."""
import gzip
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 and not sys.argv[1].startswith('-') else \
    Path(__file__).resolve().parents[4]
SRC = ROOT / 'work' / 'site' / 'src' / 'mods'
GAME = SRC / 'game'                     # выжимка таблиц игры сущностей и сплавов (fetch.py game)
HERE = Path(__file__).resolve().parent
LORDS = (('amanamu', 'Amanamu'), ('kurgal', 'Kurgal'), ('ulaman', 'Ulaman'))     # ключ страницы весов → имя в игре
ORB = 'Exalted Orb'                     # рисунок способа «Сферы»: сфера, что добавляет свойство редкому предмету
SAMPLE_ESSENCE = 'Essence of the Mind'  # рисунок способа «Сущности» (как в макете)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


classes = load('mods_classes', HERE / 'classes.py')


def slug(english):
    return re.sub(r'[^a-z0-9]+', '-', english.lower()).strip('-')


class Catalogue:
    """Каталог игры глазами раздела: сам каталог (planner/gamedata), источники его версии, названия на языках."""

    def __init__(self):
        sys.path.insert(0, str(ROOT / 'planner'))
        import gamedata
        import craftplan
        import herostats
        self.gd, self.cp, self.hs = gamedata, craftplan, herostats
        self.cat = gamedata.load(str(ROOT / 'catalog' / 'data'))
        if not self.cat:
            raise SystemExit('каталог игры не читается: %s' % (ROOT / 'catalog' / 'data'))
        self.version = (ROOT / 'catalog' / 'data' / 'current.txt').read_text(encoding='utf-8').strip()
        # источники каталога; в выгрузке для открытого репозитория их нет — тогда sources = None: страницы весов там не
        # собрать (build_pages скажет), а check.py сверяет то, чему хватает самого каталога
        base = ROOT / 'catalog' / 'sources'
        current = base / 'current.txt'
        self.sources = base / current.read_text(encoding='utf-8').strip() if current.is_file() else None
        self.rules = craftplan.rules(self.cat)
        self.layer = {lang: (self.cat.get('lang') or {}).get(lang) or {} for lang in classes.LANGS}
        self.pack = {lang: ((gamedata.names_pack(self.cat, lang) or {}).get('names') or {}) for lang in classes.LANGS if lang != 'en'}

    def name(self, lang, english):
        """Название предмета игры на языке: слой языка каталога (базы снаряжения), иначе пакет названий (валюта, кости);
        нет ни там, ни там — как пишет английский клиент."""
        if lang == 'en' or not english:
            return english
        return (self.layer[lang].get('bases') or {}).get(english) or self.pack[lang].get(english) or english

    def class_word(self, lang, cls):
        """Класс предмета, как его пишет клиент языка («Класс предмета: Шлемы»); английский — таблица классов игры."""
        if lang == 'en':
            return ((self.layer['en'].get('classNames') or {}).get(cls)) or cls
        for local, cid in (self.layer[lang].get('classes') or {}).items():
            if cid == cls:
                return local
        return (self.layer[lang].get('classNames') or {}).get(cls) or ''

    def lord(self, lang, english):
        """Имя владыки из таблицы игры: «Баланс сил: Аманаму» → «Аманаму»."""
        full = self.name(lang, 'Balance of Power: %s' % english)
        return re.split(r'[:：]\s*', full)[-1].strip() if full and full != 'Balance of Power: %s' % english or lang == 'en' else english

    def stat_short(self, lang, sid):
        names = self.hs._names(self.cat, lang)
        return (names.get(sid) or (sid, sid))[1]


# --- страницы весов ------------------------------------------------------------------------------------------------
def prior_digest(src):
    """Выжимка прежней версии игры, по которой оценивается вес (строка ВНИМАНИЕ в SOURCE.txt выжимки каталога)."""
    said = (src / 'poe2db' / 'SOURCE.txt').read_text(encoding='utf-8') if (src / 'poe2db' / 'SOURCE.txt').is_file() else ''
    found = re.search(r'из выжимки (catalog/sources/[^ ]+/poe2db)', said)
    return ROOT / found.group(1) if found else None


# --- набор обычных свойств страницы по таблице игры (дополнение 1; им же сверяет check.py — дополнение 4) ---------------
def normal_mods(mods, domain='item'):
    """Обычные свойства таблицы игры (mods.json источников): префиксы и суффиксы раздела domain — вещей (item); у
    самоцветов — misc (так их берёт и каталог: catalog/build.py jewel_families); очернённые свойства — desecrated."""
    return {mid: m for mid, m in mods.items() if isinstance(m, dict) and m.get('domain') == domain
            and m.get('generation_type') in ('prefix', 'suffix')}


def lord_of(m):
    """Владыка очернённого свойства таблицы игры — ключ LORDS (метка <владыка>_mod его списка выпадения); нет её — None."""
    tags = {w.get('tag') for w in m.get('spawn_weights') or ()}
    return next((key for key, _en in LORDS if key + '_mod' in tags), None)


def kind_tagsets(white, p):
    """Метки каждой падающей (белой) базы вида p (класс и род защиты) — по одному набору на базу."""
    return [set(b.get('tags') or ()) for b in white[p['cls']] if b['name'] in p['bases']]


def game_set_of(gd, item_mods, tagsets):
    """Свойства, что выпадают хотя бы на одной базе вида (gamedata.fits — решает первая метка свойства, что есть у базы):
    [id свойства] в порядке таблицы игры."""
    return [mid for mid, m in item_mods.items()
            if any(gd.fits({'on': [(x.get('tag'), x.get('weight') or 0) for x in m.get('spawn_weights') or ()]}, t)
                   for t in tagsets)]


# --- сущности и сплавы страницы по таблице игры (правило ведущей 17.12.2026; им же сверяет check.py) -------------------
def game_tables(version):
    """Выжимка таблиц игры сущностей и сплавов версии каталога version («1.0.0.5-early» → игра 1.0.0.5):
    src/mods/game/essences-<игра>.json (её пишет fetch.py game — из work/dat/<игра>, без загрузки). Нет её — None."""
    game = version.split('-')[0]
    path = GAME / ('essences-%s.json' % game)
    if not path.is_file():
        return None
    table = json.loads(path.read_text(encoding='utf-8'))
    return table if table.get('game') == game else None


def essence_rows(table, mods, cls):
    """Сущности и сплавы класса cls по таблицам игры (выжимка game_tables) — строки того вида, что у выжимки poe2db
    (catalog/poe2db_digest.py digest: essence, id, lvl, side, fams, removes, alloy); страницу из них собирает build_craft:
      строка EssenceMods идёт классу, если его берёт её цель (EssenceTargetItemCategories.ItemClasses); строк страницы —
          по исходу: свойство Mod или каждое из OutcomeMods (у сущности с несколькими исходами вариант базы выбирает расчёт
          строк — craftplan.base_page, как у poe2db на страницах классов: исходы все);
      essence — название предмета (Essences.BaseItemType); lvl, side, fams — свойство в mods.json источников каталога
          (required_level, generation_type, groups); removes — сущность сначала снимает свойство: Essences.Tier > 0
          (совершенные; истерии, бреда, ужаса, безумия; Бездны и Разлома; сплавы); alloy — сплав: у предмета нет метки игры
          essence (у сплавов — verisium_*); оба правила на 1.0.0.5 совпали с флагами poe2db Removes, IsAlloy;
      порядок — как на страницах poe2db (сверено на 48 страницах игры 1.0.0.5): сначала Tier 0, потом остальные; внутри —
          по строке Essences, затем по строке EssenceMods и месту исхода.
    Исход, которого нет в mods.json, — стоп: выжимка таблиц и источники каталога — разных версий игры."""
    found = []
    for n, r in enumerate(table['EssenceMods']):
        if cls not in table['EssenceTargetItemCategories'][r['TargetItemCategory']]['ItemClasses']:
            continue
        ess = table['Essences'][r['Essence']]
        for k, mid in enumerate(([r['Mod']] if r.get('Mod') else []) + list(r.get('OutcomeMods') or ())):
            found.append(((ess.get('Tier') or 0) > 0, r['Essence'], n, k, ess, mid))
    found.sort(key=lambda x: x[:4])
    absent = sorted({mid for *_, mid in found if not isinstance(mods.get(mid), dict)})
    if absent:
        raise SystemExit('сущности класса %s: свойств %s нет в mods.json источников каталога — выжимка таблиц игры не той '
                         'версии, что каталог; данные не записаны' % (cls, ', '.join(absent)))
    rows = []
    for removes, _e, _n, _k, ess, mid in found:
        m = mods[mid]
        kind = m.get('generation_type')
        rows.append({'essence': ess['BaseItemType']['Name'], 'id': mid, 'lvl': m.get('required_level'),
                     'side': 'P' if kind == 'prefix' else 'S' if kind == 'suffix' else None,
                     'fams': [f for f in m.get('groups') or () if isinstance(f, str)], 'removes': removes,
                     'alloy': 'essence' not in (ess['BaseItemType'].get('Tags') or ())})
    return rows


ESSENCE_FIELDS = ('lvl', 'side', 'fams', 'st', 'lines', 'fmt', 'text', 'removes', 'alloy')


def essence_check(built_poe, built_game):
    """Сверка сущностей одной страницы: строки, собранные build_craft из полей poe2db (built_poe) и из таблицы игры
    (built_game); строка — пара (название, свойство). -> {poe2db, game — строк; both — общих; differ: [(название, свойство,
    поле, у poe2db, по таблице)] — у общих строк; only_game, only_poe2db: [(название, свойство)]; order — общие строки в
    том же порядке}."""
    key = lambda r: (r.get('essence'), r.get('id'))           # noqa: E731
    theirs, mine = [key(r) for r in built_poe], [key(r) for r in built_game]
    t_set, m_set = set(theirs), set(mine)
    common = t_set & m_set
    out = {'poe2db': len(theirs), 'game': len(mine), 'both': len(common), 'differ': [],
           'only_game': [k for k in mine if k not in t_set], 'only_poe2db': [k for k in theirs if k not in m_set],
           'order': [k for k in mine if k in common] == [k for k in theirs if k in common]}
    if len(t_set) != len(theirs) or len(m_set) != len(mine):
        out['differ'].append(('—', '—', 'пара (название, свойство) на странице не одна', len(theirs) - len(t_set),
                              len(mine) - len(m_set)))
    by_poe, by_game = {key(r): r for r in built_poe}, {key(r): r for r in built_game}
    for k in [k for k in mine if k in common]:
        a, b = by_poe[k], by_game[k]
        more = sorted((set(a) | set(b)) - set(ESSENCE_FIELDS) - {'essence', 'id'})
        for field in ESSENCE_FIELDS + tuple(more):
            if a.get(field) != b.get(field):
                out['differ'].append((k[0], k[1], field, a.get(field), b.get(field)))
    return out


def build_pages(game, plan):
    """Страницы весов всех классов плана — правилом ведущей (дополнение 1 к заданию 2):
      набор обычных свойств — по таблице игры: свойство есть на странице, если выпадает хотя бы на одной белой базе этого
          класса и рода защиты (gamedata.fits — решает первая метка свойства, что есть у базы); строки poe2db, которых
          по таблице на классе нет, — чужие;
      вес — оценка poe2db, где она есть; у строки с флагом и у строки, которой на странице poe2db нет, — оценка выжимки
          (catalog/poe2db_digest.py estimate: same / family / typical) с пометкой est; последней — поправка частоты по
          словам GGG (там же: tune, est ggg), и она здесь считается от веса до поправки — как у «Крафта»;
      страница, где poe2db не дал ни одного веса, — без шанса (noweights): доли на ней не считаются;
      сущности и сплавы — таблица игры (правило ведущей 17.12.2026: essence_rows по выжимке src/mods/game); у 16 страниц
          «Крафта» — как в каталоге (craft.json — поля poe2db), их набор только сверяется: расхождение правит каталог;
      очернённые свойства (владыки) — набор по таблице игры, порядок — как у poe2db (catalog/build.py: row_mod — чья строка:
          текст, числа и выпадение на базах страницы, id выжимки — подсказка; lord_set — чужие строки не идут, недостающие
          добавлены); взятое другое, отброшенное и добавленное названо в заметках сборки.
    Поля poe2db — выжимка каталога программы (его 16 страниц) или раздела (src/mods/poe2db). Самоцветы — страницы каталога
    как есть (их собирает catalog/build.py из таблиц игры). Сборка страниц — функцией каталога build_craft; прежде она
    проверяется на самом каталоге: его выжимка, собранная здесь, должна дать его craft.json.
    Сверка сущностей (proof): на каждой странице плана строки, собранные build_craft из таблицы игры и из полей poe2db (у
    самоцветов — их страница каталога), — essence_check.
    -> (страницы, откуда каждая, нет страницы, заметки сборки, рисунки, отчёт по страницам, страницы без шанса, отличия от
    «Крафта», страниц каталога, сверка сущностей)."""
    have = (game.cat.get('craft') or {}).get('pages') or {}
    cb = load('catalog_build', ROOT / 'catalog' / 'build.py')
    pd = load('poe2db_digest', ROOT / 'catalog' / 'poe2db_digest.py')
    src = game.sources
    if src is None:
        raise SystemExit('нет источников каталога (catalog/sources: в выгрузке для открытого репозитория их нет) — страницы '
                         'весов раздела собираются только в рабочей папке')
    for need in ('mods.json', 'stat_descriptions.json', 'base_items.json', 'augments.json'):
        if not (src / need).is_file():
            raise SystemExit('нет %s в папке источников каталога %s — без неё страницы весов не собрать' % (need, src))
    mods = json.loads((src / 'mods.json').read_text(encoding='utf-8'))
    table = game_tables(game.version)
    if table is None:
        raise SystemExit('нет выжимки таблиц игры src/mods/game/essences-%s.json: набор сущностей и сплавов страниц — таблица '
                         'игры; сначала fetch.py . game --from work/dat/%s; данные не записаны' % ((game.version.split('-')[0],) * 2))
    # тексты свойств — как их готовит сборка каталога (одна функция каталога: таблица текстов, описания игры и ключи из
    # части статов описания — у страниц оружия иначе пусты строки «% увеличения физического урона»)
    # descs — описания игры, с ними сверяется текст строк poe2db
    texts, formats, _conds, _zero, said = cb.stat_texts(str(src), mods)
    descs = said['descs']
    items = json.loads((src / 'base_items.json').read_text(encoding='utf-8'))
    names = {b.get('name') for b in items.values() if isinstance(b, dict) and b.get('name')}
    rules = game.rules
    # 1) путь сборки раздела = путь каталога: выжимка каталога, собранная здесь с базами и семействами каталога (как в
    #    build: набор страницы сверяется с таблицей игры), даёт его craft.json
    #    Сборщик отдаёт числа игры; каталог в памяти (и строки modsref) держит у «меньше — лучше» размер уменьшения — turn_pages
    turned = lambda pages: game.gd.turn_pages(game.cat, pages)          # noqa: E731
    # страницы, которые есть в выжимке раздела, — раздела (набор — таблица игры, вес без оценки poe2db — флаг 1, «без
    # шанса»), даже когда они есть и в каталоге: с 22.12.2026 в нём все классы, а у классов без весов poe2db там оценка по
    # другим классам (catalog/build.py, class_weights) — на сайт она не идёт
    own = {path.stem for path in (SRC / 'poe2db').glob('*.json')}
    cat_digest = {name: rec for name, rec in cb.read_digest(str(src)).items() if name not in own}
    again = turned(cb.build_craft(cat_digest, mods, texts, formats, rules, names, game.cat['bases'], game.cat['mods'],
                                  descs)['pages'])
    differ = sorted(p for p in cat_digest if again.get(p) != have.get(p))
    if differ:
        raise SystemExit('страницы каталога, собранные путём раздела, не равны craft.json каталога: %s — путь сборки '
                         'раздела не тот, что у каталога; данные не записаны' % ', '.join(differ))
    # 2) поля poe2db каждой страницы: выжимка каталога или раздела
    poe = dict(cat_digest)
    for path in sorted((SRC / 'poe2db').glob('*.json')):
        rec = json.loads(path.read_text(encoding='utf-8'))
        if isinstance(rec, dict) and isinstance(rec.get('class'), str):
            poe[path.stem] = rec
    prior = prior_digest(src)
    # текст строки poe2db по id игры — для оценки «тот же текст» у ступени, которой на этой странице poe2db нет
    text_of = {}
    for rec in poe.values():
        for r in rec.get('normal') or ():
            if r.get('id') and r.get('text'):
                text_of.setdefault(r['id'], r['text'])
    item_mods = normal_mods(mods)
    fam_order = {}
    for fam in (game.cat.get('mods') or {}).values():
        for m in fam.get('mods') or ():
            fam_order.setdefault(m.get('id'), len(fam_order))

    def line_of(r):
        return r['side'], tuple(r['fams']), tuple(s.get('id') for s in item_mods[r['id']].get('stats') or ())
    white = classes.white(game.cat)
    ruled, report, noweights, lost = {}, {}, [], []
    for p in plan:
        if p['cls'] == 'Jewel':
            continue
        rec = poe.get(p['page'])
        if rec is None:
            lost.append(p['page'])
            continue
        game_set = game_set_of(game.gd, item_mods, kind_tagsets(white, p))
        rated = {r['id']: pd.untuned(r)['w'] for r in rec.get('normal') or () if r.get('id') and pd.rated(r)}
        listed = {r['id'] for r in rec.get('normal') or () if r.get('id')}
        rows = []
        for mid in game_set:
            m = item_mods[mid]
            rows.append({'id': mid, 'name': m.get('name'), 'lvl': m.get('required_level'), 'side': m['generation_type'][0].upper(),
                         'w': rated.get(mid, pd.NO_ESTIMATE), 'fams': [f for f in m.get('groups') or () if isinstance(f, str)],
                         'text': text_of.get(mid, '')})
        # порядок — как на странице poe2db (место строки на странице решает при равных долях — как у «Крафта»); ступени
        # таблицы игры, которых там нет, — как их ставит каталог (catalog/build.py, game_set): за своими ступенями (та же
        # сторона, группы и статы), а нет их — в конец, в порядке семейств каталога
        place = {r['id']: n for n, r in enumerate(rec.get('normal') or ()) if r.get('id')}
        rows, new = (sorted((r for r in rows if r['id'] in place), key=lambda r: place[r['id']]),
                     sorted((r for r in rows if r['id'] not in place), key=lambda r: fam_order.get(r['id'], len(fam_order))))
        for one in new:
            at = [i for i, r in enumerate(rows) if line_of(r) == line_of(one)]
            if at:
                rows.insert(at[-1] + 1, one)
            else:
                rows.append(one)
        info = {'rows': len(rows), 'poe2db': sum(1 for r in rows if r['id'] in rated), 'same': 0, 'family': 0, 'typical': 0,
                'none': 0, 'foreign': len([i for i in listed if i not in set(game_set)]),
                'unlisted': sum(1 for r in rows if r['id'] not in listed), 'source': 'catalogue' if p['page'] in cat_digest else 'section'}
        if not rated:
            noweights.append(p['page'])
        else:
            old = {}
            path = (prior / ('%s.json' % p['page'])) if prior else None
            if path and path.is_file():
                old = json.loads(path.read_text(encoding='utf-8'))
                # флаг прежней версии оценке не помеха: правило ведущей — у каждой строки без веса poe2db оценка выжимки
                old = dict(old, normal=[r for r in old.get('normal') or () if r.get('w') != pd.NO_ESTIMATE])
            got = pd.estimate({p['page']: {'normal': rows}}, {p['page']: old}).get(p['page']) or {}
            for k in ('same', 'family', 'typical'):
                info[k] = got.get(k, 0)
        tuned = sum(x['rows'] for x in pd.tune({p['page']: {'normal': rows}}, game.version))
        if tuned:
            info[pd.TUNED] = tuned
        info['none'] = sum(1 for r in rows if r['w'] == pd.NO_ESTIMATE)
        report[p['page']] = info
        ruled[p['page']] = {'slug': p['page'], 'url': rec.get('url'), 'class': p['cls'], 'attr': pd.attr_of(p['page']),
                            'normal': rows,
                            # сущности и сплавы — таблица игры; у страниц «Крафта» — как в каталоге (набор только сверяется)
                            'essence': (rec.get('essence') or []) if p['page'] in cat_digest else essence_rows(table, mods, p['cls']),
                            'desecrated': rec.get('desecrated') or []}
    # базы даны, семейства — нет: набор очернённых сверяется с таблицей игры, обычные строки уже собраны по ней выше
    built = cb.build_craft(ruled, mods, texts, formats, rules, names, game.cat['bases'], None, descs)
    turned(built['pages'])
    # сверка сущностей на каждой странице плана: строки из таблицы игры против строк из полей poe2db (у самоцветов — их
    # страница каталога), обе собраны build_craft
    from_poe, from_game = {}, {}
    for p in plan:
        if p['cls'] != 'Jewel':
            if p['page'] not in poe:
                continue
            from_poe[p['page']] = {'class': p['cls'], 'essence': poe[p['page']].get('essence') or []}
        elif p['page'] not in have:
            continue
        from_game[p['page']] = {'class': p['cls'], 'essence': essence_rows(table, mods, p['cls'])}
    got_poe = turned(cb.build_craft(from_poe, mods, texts, formats)['pages'])
    got_game = turned(cb.build_craft(from_game, mods, texts, formats)['pages'])
    proof = {}
    for p in plan:
        if p['page'] not in got_game:
            continue
        theirs = have[p['page']] if p['cls'] == 'Jewel' else got_poe[p['page']]
        both = lambda pg: (pg.get('essence') or []) + (pg.get('perfect_essence') or [])      # noqa: E731
        proof[p['page']] = dict(essence_check(both(theirs), both(got_game[p['page']])),
                                catalogue=p['page'] in cat_digest or p['cls'] == 'Jewel', jewel=p['cls'] == 'Jewel')
    out, origin = {}, {}
    for p in plan:
        if p['cls'] == 'Jewel' and p['page'] in have:
            out[p['page']], origin[p['page']] = have[p['page']], 'catalogue'
        elif p['page'] in built['pages']:
            out[p['page']], origin[p['page']] = built['pages'][p['page']], report[p['page']]['source']
    # рисунки сущностей и сплавов всех страниц — той же функцией каталога (имя картинки — как у программы)
    icons = cb.craft_icons({'pages': out, 'rules': rules}, json.loads((src / 'augments.json').read_text(encoding='utf-8')), items)
    # чем страницы раздела отличаются от страниц «Крафта» программы (набор и вес обычных свойств)
    diff = {}
    for name, page in out.items():
        if name not in have or name.startswith('Jewel_'):
            continue
        mine = {m['id']: m.get('w') for m in page.get('normal') or ()}
        theirs = {m['id']: m.get('w') for m in have[name].get('normal') or ()}
        diff[name] = {'more': sorted(set(mine) - set(theirs)), 'less': sorted(set(theirs) - set(mine)),
                      'weight': sorted(i for i in set(mine) & set(theirs) if mine[i] != theirs[i]), 'same': page == have[name]}
    return out, origin, lost, sorted(set(built.get('notes') or ())), icons, report, noweights, diff, len(cat_digest), proof


def say_essences(proof, version):
    """Вывод сверки сущностей (build_pages: proof) — каждое отличие названо."""
    game = version.split('-')[0]
    total = lambda k: sum(v[k] for v in proof.values())        # noqa: E731
    differ = [(page, d) for page, v in proof.items() for d in v['differ']]
    order = [page for page, v in proof.items() if not v['order']]
    print('сущности и сплавы — по таблице игры (src/mods/game/essences-%s.json); сверка с poe2db на %d страницах (самоцветы — '
          'с их страницей каталога): строк у poe2db %d, по таблице игры %d, общих %d (название + свойство)' % (
              game, len(proof), total('poe2db'), total('game'), total('both')))
    print('  общие строки: %s' % ('равны все — уровень, сторона, группы, свойства игры с числами, строки игры и вид чисел, '
                                  '«снимает свойство», «сплав»' if not differ else 'отличий %d:' % len(differ)))
    for page, (name, mid, field, a, b) in differ:
        print('    %s: %s (%s) — %s: у poe2db %s, по таблице игры %s' % (page, name, mid, field, a, b))
    print('  порядок общих строк — %s' % ('как у poe2db на всех страницах' if not order else 'не как у poe2db: ' + ', '.join(order)))
    for label, k, tail in (('по таблице игры сверх poe2db', 'only_game', 'идут на страницу'),
                           ('у poe2db сверх таблицы игры', 'only_poe2db', 'на страницу не идут')):
        hit = {page: v[k] for page, v in proof.items() if v[k]}
        print('  %s: %d строк на %d страницах%s' % (label, sum(len(x) for x in hit.values()), len(hit), (' — ' + tail) if hit else ''))
        for page, keys in hit.items():
            print('    %s (%d): %s' % (page, len(keys), '; '.join('%s — %s' % x for x in keys)))
    cat = [page for page, v in proof.items() if v['catalogue']]
    off = [page for page in cat if proof[page]['differ'] or proof[page]['only_game'] or proof[page]['only_poe2db']
           or not proof[page]['order']]
    jewels = [page for page in cat if proof[page]['jewel']]
    print('  страницы из каталога как есть (%d: «Крафт» %d, самоцветы %d — сущностей нет ни там, ни по таблице игры: %s): %s' % (
        len(cat), len(cat) - len(jewels), len(jewels),
        'да' if not any(proof[p]['poe2db'] or proof[p]['game'] for p in jewels) else 'НЕТ',
        'набор = таблица игры на всех' if not off else 'НЕ равен таблице игры: %s — в отчёт ведущей, правит каталог, раздел '
        'не трогает' % ', '.join(off)))


# --- классы и названия -------------------------------------------------------------------------------------------
def class_table(game, plan):
    """[{cls, slug, en, group, icon, art, name {язык}, kinds [{key, page, bases, tags — метки каждой падающей базы вида
    (для side_rows), name {язык}}], bone}]."""
    by = classes.white(game.cat)
    out = {}
    for p in plan:
        cls = p['cls']
        rec = out.get(cls)
        if rec is None:
            bases = by[cls]
            top = max(bases, key=lambda b: (b.get('level') or 0, b.get('name') or ''))
            en = game.class_word('en', cls)
            bone = next((k for k, r in (game.rules.get('bones') or {}).items() if cls in (r.get('classes') or ())), None)
            rec = out[cls] = {'cls': cls, 'slug': slug(en), 'en': en, 'group': classes.group_of(cls), 'icon': top.get('icon'),
                              'art': top.get('art'), 'name': {lang: game.class_word(lang, cls) for lang in classes.LANGS},
                              'kinds': [], 'bone': bone}
        bases = [b for b in by[cls] if b['name'] in p['bases']]
        # метки каждой падающей базы вида — для side_rows (дополнение 4): строка остаётся, если бывает хоть на одной базе
        # (страница класса — все её базы вместе); с метками, общими для всех баз, ушло бы свойство одной базы — гранаты
        # самострела «Trarthan Cannon». В файл данных не идут: страницам они не нужны
        kind = {'key': p['kind'], 'page': p['page'], 'bases': p['bases'], 'tags': [list(b.get('tags') or ()) for b in bases]}
        if cls == 'Jewel':
            kind['name'] = {lang: game.name(lang, p['kind']) for lang in classes.LANGS}
            kind['icon'] = bases[0].get('icon')
        elif p['kind']:
            # стат защиты каждой части рода в порядке атрибутов, как в игре (сила — броня, ловкость — уклонение,
            # интеллект — энергощит): «Броня и энергощит»; у рода трёх атрибутов в таблице статов своей записи нет
            stats = []
            for part in p['kind'].split('_'):
                stats += [s for s in game.hs.defence_stats(game.cat, part + '_armour') if s not in stats]
            kind['stats'] = {lang: [game.stat_short(lang, s) for s in stats] for lang in classes.LANGS}
        rec['kinds'].append(kind)
    return list(out.values())


def terms(game, pages, icons):
    """Игровые слова и названия на языках: {язык: {names: {английское: местное}, lords, well}}; имена — то, что стоит на
    страницах раздела: сущности и сплавы страниц, кости, сфера способа «Сферы»."""
    wanted = {ORB, SAMPLE_ESSENCE}
    for page in pages.values():
        for part in ('essence', 'perfect_essence'):
            wanted.update(r['essence'] for r in page.get(part) or () if r.get('essence'))
    for rec in (game.rules.get('bones') or {}).values():
        wanted.update(rec.get(g) for g in ('gnawed', 'preserved', 'ancient') if rec.get(g))
    out, unnamed = {}, {}
    for lang in classes.LANGS:
        names = {en: game.name(lang, en) for en in sorted(wanted)}
        if lang != 'en':
            unnamed[lang] = sorted(en for en, local in names.items() if local == en)
        well = game.cat.get('lang', {}).get(lang, {}).get('ui', {}).get('well') or \
            game.cat.get('lang', {}).get('en', {}).get('ui', {}).get('well')
        out[lang] = {'names': names, 'lords': {key: game.lord(lang, en) for key, en in LORDS}, 'well': well}
    return out, unnamed


def pictures(table, icons, game):
    """{имя картинки: путь рисунка в игре} — всё, что стоит на страницах раздела."""
    out = {}
    for c in table:
        out[c['icon']] = c['art']
        for k in c['kinds']:
            if k.get('icon'):
                b = next((b for b in classes.white(game.cat)[c['cls']] if b.get('icon') == k['icon']), {})
                out[k['icon']] = b.get('art')
    for en, rec in icons.items():
        out[rec['icon']] = rec['art']
    return out


# --- строки страниц: общий расчёт программы ------------------------------------------------------------------------
STAGED = ROOT / 'work' / 'mods' / 'reports' / 'Задание 1 — правки' / 'files' / 'modsref.py'


def modsref():
    """planner/modsref.py живой папки; пока его туда не перенесли — из набора правок задания 1 (слово ведущей). Нет в
    нём функции side_rows — (None, путь): строк в данных не будет."""
    live = ROOT / 'planner' / 'modsref.py'
    path = live if live.is_file() else STAGED
    if not path.is_file():
        return None, None
    module = load('modsref_shared', path)
    return (module if hasattr(module, 'side_rows') else None), path


def side_levels(page, side):
    """Уровни предмета, на которых меняется набор стороны: уровни ступеней обычных свойств с весом."""
    return sorted({m['lvl'] for m in page.get('normal') or () if m.get('side') == side and (m.get('w') or 0) > 0})


def build_rows(game, table, pages, noweights, mr):
    """Строки страниц классов — функцией программы modsref.side_rows (один расчёт с блоком «Верстака»; дополнение 2 к
    заданию 1): {страница: {сторона: {язык: [строка]}}}; строка — {key, shape, orb: {tiers: [{lvl, vals}]} или None
    (ступени лучшая первой), ess: [{removes, alloy, rows: [{en, name, vals, lvl}]}] (ступени старшая первой), lords: [{name,
    omen, lvl, vals}], des: [{lvl, vals}] (очернённые свойства самоцвета), chance: {any, by: [[уровень, шанс]]}}. Доля —
    share функции (своя сторона), при любом уровне предмета и на каждом уровне, где набор стороны меняется; словами —
    craftdesk.luck_words на языке страницы, как шанс «Крафта». Страница без шанса (noweights) — без долей. Названия и числа
    игры — те, что даёт функция на языке страницы."""
    import craftdesk
    import i18n
    out = {}
    for c in table:
        for kind in c['kinds']:
            page = pages[kind['page']]
            tags = kind['tags']
            blank = kind['page'] in noweights
            for side in ('P', 'S'):
                shares, anyp = {}, {}
                if not blank:
                    for lvl in side_levels(page, side):
                        for r in mr.side_rows(game.cat, page, side, tags, lang='en', ilvl=lvl)['rows']:
                            if r.get('share'):
                                shares.setdefault(r['key'], []).append((lvl, r['share']))
                    anyp = {r['key']: r.get('share') for r in mr.side_rows(game.cat, page, side, tags, lang='en')['rows']}
                for lang in classes.LANGS:
                    got = mr.side_rows(game.cat, page, side, tags, lang=lang)
                    words = lambda p: str(i18n.to(craftdesk.luck_words(p), lang)) if p else ''   # noqa: E731
                    rows = []
                    for r in got['rows']:
                        orb = r.get('orb') or {}
                        tiers = sorted((orb.get('now') or []) + (orb.get('more') or []), key=lambda t: -(t.get('lvl') or 0))
                        ess = [{'removes': bool(f.get('removes')), 'alloy': bool(f.get('alloy')),
                                'rows': [{'en': g.get('en'), 'name': g.get('name') or g.get('en'), 'lvl': g.get('lvl') or 0,
                                          'vals': [v for v in g.get('v') or () if v]} for g in f.get('grades') or ()]}
                               for f in r.get('ess') or ()]
                        lords = [{'name': b.get('lord'), 'omen': b.get('omen'), 'lvl': b.get('lvl') or 0,
                                  'vals': [v for v in b.get('v') or () if v]} for b in r.get('bone') or () if b.get('lord')]
                        des = [{'lvl': b.get('lvl') or 0, 'vals': [v for v in b.get('v') or () if v]}
                               for b in r.get('bone') or () if not b.get('lord')]
                        chance = {}
                        if not blank and tiers:
                            by, last = [], None
                            for lvl, p in shares.get(r['key']) or ():
                                text = words(p)
                                if text != last:
                                    by.append([lvl, text])
                                    last = text
                            chance = {'any': words(anyp.get(r['key'])), 'by': by}
                        rows.append({'key': r['key'], 'shape': list(r.get('shape') or ()),
                                     'orb': {'tiers': [{'lvl': t.get('lvl') or 0, 'vals': list(t.get('v') or ())} for t in tiers]}
                                     if tiers else None, 'ess': ess, 'lords': lords, 'des': des, 'chance': chance})
                    out.setdefault(kind['page'], {}).setdefault(side, {})[lang] = rows
    return out


def craftplan_sides():
    return ('P', 'S')


def pack_rows(rows):
    """Строки всех языков → остов один раз и таблицы языков (файл данных в разы меньше, страницы — те же):
    rows: {страница: {сторона: [остов]}} — остов строки: {key, orb: [{lvl, v}] или None, ess: [{removes, alloy, grades:
        [{en, lvl, v}]}], lords: [{lord, omen, lvl, v}], des: [{lvl, v}], chance: {any, by}}; значения, имена владык,
        предзнаменований и слова шанса — английские (как их дала функция на английском);
    text: {язык: {shape: {key: строки типа}, at: {«страница|сторона|место»: строки типа} — где тип у той же строки иной,
        v: {«страница|сторона|место»: {orb, ess, lords, des}} — значения, что пишутся не как по-английски (слова между
        числами), names: {английское: на языке} — сущности, владыки, предзнаменования, pct: {шанс по-английски: на языке}}.
    Порядок строк у всех языков один (доля и место на странице от языка не зависят) — это проверяется."""
    skel, text = {}, {}
    for page, sides in rows.items():
        for side, langs in sides.items():
            en = langs['en']
            skel.setdefault(page, {})[side] = [{
                'key': r['key'],
                'orb': [{'lvl': t['lvl'], 'v': t['vals']} for t in r['orb']['tiers']] if r.get('orb') else None,
                'ess': [{'removes': f['removes'], 'alloy': f['alloy'],
                         'grades': [{'en': g['en'], 'lvl': g['lvl'], 'v': g['vals']} for g in f['rows']]} for f in r['ess']],
                'lords': [{'lord': x['name'], 'omen': x.get('omen'), 'lvl': x['lvl'], 'v': x['vals']} for x in r['lords']],
                'des': [{'lvl': x['lvl'], 'v': x['vals']} for x in r['des']],
                'chance': r['chance']} for r in en]
            for lang, mine in langs.items():
                t = text.setdefault(lang, {'shape': {}, 'at': {}, 'v': {}, 'names': {}, 'pct': {}})
                if [r['key'] for r in mine] != [r['key'] for r in en]:
                    raise SystemExit('%s %s: порядок строк на языке %s не тот, что на английском — упаковка невозможна' % (page, side, lang))
                for i, (r, e) in enumerate(zip(mine, en)):
                    at = '%s|%s|%d' % (page, side, i)
                    if t['shape'].setdefault(r['key'], r['shape']) != r['shape']:
                        t['at'][at] = r['shape']
                    over = {}
                    if r.get('orb') and [x['vals'] for x in r['orb']['tiers']] != [x['vals'] for x in e['orb']['tiers']]:
                        over['orb'] = [x['vals'] for x in r['orb']['tiers']]
                    if [[g['vals'] for g in f['rows']] for f in r['ess']] != [[g['vals'] for g in f['rows']] for f in e['ess']]:
                        over['ess'] = [[g['vals'] for g in f['rows']] for f in r['ess']]
                    if [x['vals'] for x in r['lords']] != [x['vals'] for x in e['lords']]:
                        over['lords'] = [x['vals'] for x in r['lords']]
                    if [x['vals'] for x in r['des']] != [x['vals'] for x in e['des']]:
                        over['des'] = [x['vals'] for x in r['des']]
                    if over:
                        t['v'][at] = over
                    for f, fe in zip(r['ess'], e['ess']):
                        for g, ge in zip(f['rows'], fe['rows']):
                            t['names'][ge['en']] = g['name']
                    for x, xe in zip(r['lords'], e['lords']):
                        t['names'][xe['name']] = x['name']
                        if xe.get('omen'):
                            t['names'][xe['omen']] = x.get('omen')
                    for a, b in [(r['chance'].get('any'), e['chance'].get('any'))] + [
                            (x[1], y[1]) for x, y in zip(r['chance'].get('by') or (), e['chance'].get('by') or ())]:
                        if b:
                            t['pct'][b] = a
    return skel, text


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    check = '--check' in sys.argv
    game = Catalogue()
    plan = classes.plan(game.cat)
    pages, origin, lost, notes, icons, report, noweights, diff, n_cat, proof = build_pages(game, plan)
    # самоцветы: веса страниц каталога — равные (своя оценка каталога, не poe2db): шанс по ним не показывается, как и на
    # страницах, где poe2db не дал ни одного веса (правило ведущей, дополнение 1: «Шанс | для этого класса пока не оценён»)
    noweights = sorted(set(noweights) | {p['page'] for p in plan if p['cls'] == 'Jewel'})
    table = class_table(game, plan)
    words, unnamed = terms(game, pages, icons)
    used_icons = {en: icons[en] for en in sorted(icons) if any(
        en == r.get('essence') for p in pages.values() for part in ('essence', 'perfect_essence') for r in p.get(part) or ())
        or en == ORB or en == SAMPLE_ESSENCE or any(en == (b.get(g)) for b in (game.rules.get('bones') or {}).values()
                                                     for g in ('gnawed', 'preserved', 'ancient'))}
    pics = pictures(table, used_icons, game)
    mr, mr_path = modsref()
    rows, text, find = {}, {}, {}
    if mr is None:
        print('строк нет: в %s нет функции side_rows (общий расчёт программы, дополнение 2 к заданию 1)' % (
            mr_path.relative_to(ROOT).as_posix() if mr_path else 'planner/modsref.py'))
    else:
        full = build_rows(game, table, pages, set(noweights), mr)
        rows, text = pack_rows(full)
        find = {'rows': sum(len(x) for sides in rows.values() for x in sides.values())}
        print('строки — %s: %d страниц, строк %d (на каждом языке)' % (mr_path.relative_to(ROOT).as_posix(), len(rows), find['rows']))
    game_version = '.'.join(game.version.split('-')[0].split('.')[:3])
    data = {'version': game.version, 'game': game_version, 'langs': classes.LANGS,
            'groups': [[g, [c for c in cs if any(t['cls'] == c for t in table)]] for g, cs in classes.GROUPS],
            'classes': [dict(c, kinds=[{k: v for k, v in kind.items() if k != 'tags'} for kind in c['kinds']]) for c in table],
            'origin': origin, 'noweights': noweights, 'weights': report, 'rows': rows, 'text': text,
            'shared': mr_path.relative_to(ROOT).as_posix() if mr_path and mr else None,
            # из страниц весов страницам нужно немногое: с какого уровня предмета свойства владык на стороне и места у
            # страницы со своим правилом (самоцвет: синий 1 + 1, жёлтый 2 + 2)
            'lords': {name: {s: min(m.get('lvl') or 0 for m in page.get('desecrated') or () if m.get('lord') and m.get('side') == s)
                             for s in ('P', 'S') if any(m.get('lord') and m.get('side') == s for m in page.get('desecrated') or ())}
                      for name, page in pages.items()},
            'pageSlots': {name: page['slots'] for name, page in pages.items() if page.get('slots')},
            'icons': {en: rec['icon'] for en, rec in used_icons.items()}, 'means': {'orb': ORB, 'ess': SAMPLE_ESSENCE},
            'terms': words, 'slots': {k: v for k, v in (game.rules.get('slots') or {}).items()},
            'bones': game.rules.get('bones') or {}, 'boneLimits': game.rules.get('boneLimits') or {}}
    text = json.dumps(data, ensure_ascii=False, separators=(',', ':'), sort_keys=False)
    path = SRC / ('data-%s.json' % game.version)
    print('страниц весов: %d (из каталога %d, свои раздела %d); нет страницы: %s' % (
        len(pages), sum(1 for v in origin.values() if v == 'catalogue'), sum(1 for v in origin.values() if v == 'section'),
        ', '.join(lost) or 'нет'))
    print('сборка страниц каталога путём раздела: %d из %d равны craft.json' % (n_cat, n_cat))
    print('набор обычных свойств — по таблице игры; вес: poe2db %d ступеней, оценка выжимки %d (тот же текст %d, та же группа '
          '%d, типичная ступень %d), без оценки %d; из них с частотой по словам GGG %d; строк poe2db не по таблице игры (чужих) '
          '%d, ступеней таблицы игры, которых на странице poe2db нет, %d' % (
              sum(r['poe2db'] for r in report.values()), sum(r['same'] + r['family'] + r['typical'] for r in report.values()),
              sum(r['same'] for r in report.values()), sum(r['family'] for r in report.values()),
              sum(r['typical'] for r in report.values()), sum(r['none'] for r in report.values()),
              sum(r.get('ggg', 0) for r in report.values()), sum(r['foreign'] for r in report.values()),
              sum(r['unlisted'] for r in report.values())))
    say_essences(proof, game.version)
    print('страницы без шанса (%d): %s' % (len(noweights), ', '.join(noweights)))
    print('страниц, равных странице «Крафта» программы целиком: %d из %d' % (sum(1 for d in diff.values() if d['same']), len(diff)))
    for name, d in sorted(diff.items()):
        if not d['same'] and not (d['more'] or d['less'] or d['weight']):
            print('  %s — набор и вес как у «Крафта», но страница не равна ей целиком' % name)
        if d['more'] or d['less'] or d['weight']:
            print('  %s — не как у «Крафта» программы: ступеней больше %d%s, меньше %d, вес другой у %d%s' % (
                name, len(d['more']), (' (' + ', '.join(d['more'][:6]) + (' …' if len(d['more']) > 6 else '') + ')') if d['more'] else '',
                len(d['less']), len(d['weight']), (' (' + ', '.join(d['weight'][:4]) + (' …' if len(d['weight']) > 4 else '') + ')') if d['weight'] else ''))
    print('классов: %d, родов и видов: %d; картинок страниц: %d' % (len(table), sum(len(c['kinds']) for c in table), len(pics)))
    for lang, names in unnamed.items():
        if names:
            print('  %s: названий нет в таблицах игры языка, стоят по-английски: %s' % (lang, ', '.join(names)))
    for n in notes:
        print('  сборка страниц: ' + n)
    if check:
        old = SRC / ('data-%s.json' % game.version)
        same = old.is_file() and old.read_text(encoding='utf-8') == text
        print('данные раздела %s' % ('совпадают с тем, что собралось бы сейчас' if same else 'отличаются от того, что собралось бы сейчас'))
        return 0 if same else 1
    SRC.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8', newline='\n')
    (SRC / 'current.txt').write_text(game.version + '\n', encoding='utf-8', newline='\n')
    (SRC / 'pics-needed.json').write_text(json.dumps(dict(sorted(pics.items())), ensure_ascii=False, indent=1),
                                          encoding='utf-8', newline='\n')
    print('записано: %s (%d байт), current.txt, pics-needed.json' % (path.relative_to(ROOT).as_posix(), len(text.encode('utf-8'))))
    return 0


if __name__ == '__main__':
    sys.exit(main())
