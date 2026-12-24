# -*- coding: utf-8 -*-
"""Раздел «Свойства»: что берётся из сети — и только по слову автора (ключ --yes).

    python -I -X utf8 work/site/tools/mods/fetch.py <проект>                   что качать (ничего не качает)
    python -I -X utf8 work/site/tools/mods/fetch.py <проект> pages --yes --cache <папка> [--only A,B] [--as A=B]
                                                                               страницы весов poe2db, которых нет ни в
                                                                               выжимке каталога, ни в выжимке раздела →
                                                                               <папка> (вне проекта); --as: страницу A
                                                                               взять по адресу B (другое имя у poe2db)
    python -I -X utf8 work/site/tools/mods/fetch.py <проект> digest --cache <папка> [--note "согласие автора …"]
                                                                               выжимка страниц папки →
                                                                               src/mods/poe2db/<страница>.json и SOURCE.txt
                                                                               (в сеть не ходит); --note — чьё согласие
                                                                               на эти страницы
    python -I -X utf8 work/site/tools/mods/fetch.py <проект> pics [--yes]      картинки, которых нет ни у раздела, ни у
                                                                               программы → src/mods/orig/
    python -I -X utf8 work/site/tools/mods/fetch.py <проект> shrink            картинки страниц → src/mods/pics/
                                                                               (ничего не качает)
    python -I -X utf8 work/site/tools/mods/fetch.py <проект> game --from work/dat/<версия>
                                                                               таблицы игры сущностей и сплавов →
                                                                               src/mods/game/essences-<версия>.json и
                                                                               строка в SOURCE.txt (в сеть не ходит:
                                                                               таблицы, уже прочитанные из клиента)

Страницы: https://poe2db.tw/us/<страница> (какие — classes.plan: классы, у которых есть база, что падает белой; у доспеха
— страница на род). Страница, которая уже есть в выжимке каталога программы (catalog/sources/<версия>/poe2db), не
качается: её свойства раздел берёт оттуда — те же, что считает «Крафт». Качается по одной, с паузой; каждая записывается
во временную папку (--cache) и в её журнал `downloaded.json` (адрес и байты): сумма журнала — не больше края согласия,
в том числе через несколько запусков. Сами страницы в проект не кладутся — содержимое poe2db CC BY-NC-SA 3.0: в выжимку
(digest) идут только поля свойств, как у каталога (catalog/poe2db_digest.py: digest, estimate).
Выжимка (digest): поля свойств, как их даёт poe2db — вес или флаг 1 (оценки нет); ни «чужих» строк, ни оценки
здесь нет. Набор обычных свойств страницы раздела — по таблице игры, вес без оценки poe2db — оценка выжимки с
пометкой est: это делает data.py (правило ведущей, дополнение 1 к заданию 2).
Таблицы игры (game): набор сущностей и сплавов каждой страницы весов — таблица игры (правило ведущей 17.12.2026: тот же
подход, что у набора ступеней сфер); data.py берёт его из выжимки src/mods/game/essences-<версия>.json — нужные столбцы
трёх таблиц игры (EssenceTargetItemCategories, Essences, EssenceMods), ссылки на другие таблицы — их именами. Источник —
папка таблиц, прочитанных из установленного клиента (work/dat/<версия>: work/dat/tools/steam_tables.py; версия — имя
папки), как у bosses/fetch.py --from; ничего не качается. На новой версии игры выжимка делается раньше data.py.
Картинки: https://cdn.poe2db.tw/image/<путь картинки игры>.webp — только те, которых нет ни в src/mods/orig, ни в
src/mods/pics, ни в planner/static/icons; какие нужны, называет data.py (src/mods/pics-needed.json).
Согласие автора 2026-12-16 (вопрос в окне этой работы): «Да, скачать» — 32 страницы весов poe2db, до 40 МБ на всё (если
страницы под таким именем нет — одна попытка под другим, в той же границе), и до 5 картинок до 0,3 МБ. Новая загрузка
сверх этого — новый вопрос."""
import gzip
import hashlib
import importlib.util
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[4]
SRC = ROOT / 'work' / 'site' / 'src' / 'mods'
DIGEST = SRC / 'poe2db'
GAME = SRC / 'game'
# таблицы игры для набора сущностей и сплавов (game) и столбцы, что из них нужны; первые три идут в выжимку, остальные —
# чтобы назвать то, на что они ссылаются (свойство — Mods.Id, класс — ItemClasses.Id, предмет — BaseItemTypes.Name и его
# метки — Tags.Id)
GAME_COLUMNS = {'EssenceTargetItemCategories': ('Id', 'ItemClasses'), 'Essences': ('BaseItemType', 'Tier'),
                'EssenceMods': ('Essence', 'TargetItemCategory', 'Mod', 'OutcomeMods'), 'BaseItemTypes': ('Name', 'Tags'),
                'ItemClasses': ('Id',), 'Mods': ('Id',), 'Tags': ('Id',)}
BASE_URL = 'https://poe2db.tw/us/'
PAGE_LIMIT, PAGE_COUNT = 40_000_000, 32 + 4          # край согласия: байт на всё; страниц — 32 и запас на попытки
PIC_LIMIT, PIC_COUNT = 300_000, 5
PAUSE = 3.0
AGENT = 'generic-reader/1.0'                       # общее имя клиента: о пользователе запрос ничего не несёт
CONSENT = ('согласие автора 2026-12-16 («Да, скачать»: 32 страницы весов poe2db для раздела сайта «Свойства» — до 40 МБ на '
           'всё, в окне работы «Раздел сайта «Свойства»»)')


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


classes = load('mods_classes', Path(__file__).resolve().parent / 'classes.py')


def arg(flag, default=None):
    return sys.argv[sys.argv.index(flag) + 1] if flag in sys.argv else default


def catalogue():
    sys.path.insert(0, str(ROOT / 'planner'))
    import gamedata
    cat = gamedata.load(str(ROOT / 'catalog' / 'data'))
    if not cat:
        raise SystemExit('каталог игры не читается: %s' % (ROOT / 'catalog' / 'data'))
    return cat


def sources():
    """Папка источников каталога той версии, на которой он собран (catalog/sources/<current.txt>)."""
    base = ROOT / 'catalog' / 'sources'
    return base / (base / 'current.txt').read_text(encoding='utf-8').strip()


def in_catalogue():
    """Имена страниц выжимки каталога программы."""
    return {p.stem for p in (sources() / 'poe2db').glob('*.json')}


def wanted(cat):
    """Страницы раздела, что берутся с poe2db: [имя] — все страницы плана, кроме самоцветов (их собирает каталог)."""
    return [p['page'] for p in classes.plan(cat) if p['cls'] != 'Jewel']


def ledger(cache):
    path = cache / 'downloaded.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}


def read(address, binary=True):
    request = urllib.request.Request(address, headers={'User-Agent': AGENT})
    with urllib.request.urlopen(request, timeout=120) as answer:
        return answer.read()


def overview():
    cat = catalogue()
    own = {p.stem for p in DIGEST.glob('*.json')}
    cat_pages = in_catalogue()
    todo = [p for p in wanted(cat) if p not in cat_pages and p not in own]
    print('страниц весов в плане раздела: %d; у каталога программы: %d; в выжимке раздела: %d; качать: %d'
          % (len(wanted(cat)), len([p for p in wanted(cat) if p in cat_pages]), len([p for p in wanted(cat) if p in own]), len(todo)))
    for p in todo:
        print('  ' + BASE_URL + p)
    if (SRC / 'pics-needed.json').is_file():
        lack = missing_pics()
        print('картинок не хватает: %d%s' % (len(lack), (' — ' + ', '.join(sorted(lack))) if lack else ''))


def pages():
    if '--yes' not in sys.argv:
        raise SystemExit('страницы качаются только с ключом --yes — по слову автора')
    if '--cache' not in sys.argv:
        raise SystemExit('нужна --cache <папка> вне проекта: страницы в проект не кладутся')
    cache = Path(arg('--cache')).resolve()
    if ROOT in cache.parents:
        raise SystemExit('--cache внутри проекта: страницы poe2db в проект не кладутся')
    cache.mkdir(parents=True, exist_ok=True)
    cat = catalogue()
    names = dict(x.split('=', 1) for x in (arg('--as') or '').split(',') if '=' in x)
    only = [x for x in (arg('--only') or '').split(',') if x]
    cat_pages, own = in_catalogue(), {p.stem for p in DIGEST.glob('*.json')}
    todo = only or [p for p in wanted(cat) if p not in cat_pages and p not in own and not (cache / (p + '.html')).is_file()]
    book = ledger(cache)
    spent = sum(book.values())
    print('качать: %d страниц; по журналу папки уже скачано %d байт (%.1f МБ) за %d запросов' % (
        len(todo), spent, spent / 1e6, len(book)))
    got, lost = [], []
    for n, page in enumerate(todo):
        if len(book) >= PAGE_COUNT:
            raise SystemExit('стоп: запросов больше %d — край согласия автора' % PAGE_COUNT)
        if n:
            time.sleep(PAUSE)
        address = BASE_URL + names.get(page, page)
        try:
            body = read(address)
        except urllib.error.HTTPError as error:
            book[address] = 0
            lost.append('%s — %s' % (address, error.code))
            print('  %s — нет страницы (%s)' % (address, error.code))
            continue
        except OSError as error:
            lost.append('%s — %s' % (address, error))
            print('  %s — не прочиталась (%s)' % (address, error))
            continue
        book[address] = len(body)
        spent += len(body)
        (cache / 'downloaded.json').write_text(json.dumps(book, indent=1), encoding='utf-8')
        if b'new ModsView(' not in body:
            lost.append('%s — на странице нет ModsView (%d байт)' % (address, len(body)))
            print('  %s — на странице нет списка свойств (%d байт)' % (address, len(body)))
        else:
            (cache / (page + '.html')).write_bytes(body)
            got.append(page)
            print('  %s — %d байт (всего %d байт, %.1f МБ)' % (address, len(body), spent, spent / 1e6))
        if spent > PAGE_LIMIT:
            raise SystemExit('стоп: скачано %.1f МБ — больше %.0f МБ, края согласия автора' % (spent / 1e6, PAGE_LIMIT / 1e6))
    print('скачано страниц: %d; не вышло: %d%s; всего по журналу %d байт (%.1f МБ)' % (
        len(got), len(lost), (' — ' + '; '.join(lost)) if lost else '', spent, spent / 1e6))


def digest():
    """Выжимка скачанных страниц → src/mods/poe2db: поля свойств, как их даёт poe2db (функция каталога digest: вес —
    оценка poe2db, у свойства без оценки — флаг 1), и SOURCE.txt. Ни «чужих» строк, ни оценки здесь нет: набор обычных
    свойств страницы раздел берёт из таблицы игры, вес без оценки poe2db оценивает data.py (правило ведущей,
    дополнение 1 к заданию 2). Страница, которая в выжимке раздела уже есть, обновляется и тогда, когда она есть у
    каталога (с 22.12.2026 у него все классы): data.py берёт её у раздела. Id свойств у сущностей, у которых страница
    его не дала (poe2db с 1.0.1), — по таблице игры (src/mods/game: сначала команда game)."""
    if '--cache' not in sys.argv:
        raise SystemExit('нужна --cache <папка> со страницами <имя>.html')
    cache = Path(arg('--cache')).resolve()
    pd = load('poe2db_digest', ROOT / 'catalog' / 'poe2db_digest.py')
    cat = catalogue()
    src = sources()
    cat_pages = in_catalogue()
    mods = json.loads((src / 'mods.json').read_text(encoding='utf-8'))
    descs = pd.descriptions(src)            # описания игры: чья строка — по её тексту (poe2db_digest.find_id)
    own = {p.stem for p in DIGEST.glob('*.json')}
    tables = GAME / ('essences-%s.json' % re.sub(r'-early$', '', src.name))
    essences = pd.essence_mods(json.loads(tables.read_text(encoding='utf-8'))) if tables.is_file() else {}
    todo = [p for p in wanted(cat) if p not in cat_pages or p in own]
    lost = [p for p in todo if not (cache / (p + '.html')).is_file()]
    if lost:
        print('нет скачанных страниц: %s — их класс стоит на сайте без свойств, пока страницы нет' % ', '.join(lost))
    DIGEST.mkdir(parents=True, exist_ok=True)
    lines, stamp = [], None
    for page in todo:
        path = cache / (page + '.html')
        if not path.is_file():
            continue
        raw = path.read_bytes()
        rec, info = pd.digest(page, raw.decode('utf-8'), mods, descs, essences)
        body = pd.dumps(rec).encode('utf-8')
        (DIGEST / ('%s.json' % page)).write_bytes(body)
        stamp = max(stamp or '', time.strftime('%Y-%m-%d %H:%M', time.localtime(path.stat().st_mtime)))
        rated = sum(1 for r in rec['normal'] if isinstance(r.get('w'), (int, float)) and r['w'] > pd.NO_ESTIMATE)
        flagged = sum(1 for r in rec['normal'] if r.get('w') == pd.NO_ESTIMATE)
        lines.append('%s.json\n    %s — страница %d байт; выжимка %d байт, SHA-256 %s; обычных %d (с весом poe2db %d, с флагом 1 '
                     '%d), сущностей %d, очернённых %d; id игры %d из %d' % (
                         page, rec['url'], len(raw), len(body), hashlib.sha256(body).hexdigest(), info['normal'], rated, flagged,
                         info['essence'], info['desecrated'], info['ids'], info['normal'] + info['desecrated']))
        print('%s: обычных %d (с весом %d, флаг %d), сущностей %d, очернённых %d; id игры %d из %d%s' % (
            page, info['normal'], rated, flagged, info['essence'], info['desecrated'], info['ids'], info['normal'] + info['desecrated'],
            '' if not info['lost'] else ' — без id: ' + '; '.join('%s «%s» %s (кандидатов %d)' % x for x in info['lost'][:6])))
    head = ['Выжимка poe2db.tw для раздела сайта «Свойства» (work/site/tools/mods/fetch.py digest — функция '
            'catalog/poe2db_digest.py digest); страницы от %s.' % (stamp or '?'),
            arg('--note', CONSENT) + '.',
            'Остальные страницы раздела — из выжимки каталога программы (%s, %d); страница, что есть и там и здесь, берётся отсюда.'
            % ((src / 'poe2db').relative_to(ROOT).as_posix(), len(cat_pages)),
            'Поля — как их даёт poe2db: w — оценка poe2db, w = 1 — флаг таблицы игры «бывает на предмете» (poe2db своей оценки '
            'не дал). Ни «чужие» строки, ни оценка веса здесь не применяются: набор обычных свойств страницы раздела — по '
            'таблице игры, вес без оценки poe2db — оценка выжимки (same / family / typical) с пометкой est; это делает '
            'work/site/tools/mods/data.py (правило ведущей, дополнение 1 к заданию 2).',
            'Содержимое poe2db — CC BY-NC-SA 3.0. Веса (w) — оценка poe2db, в файлах игры их нет.',
            'Сохранены только поля свойств из скрипта ModsView страницы; сама страница не сохранялась.', '']
    (DIGEST / 'SOURCE.txt').write_text('\n'.join(head + lines) + '\n', encoding='utf-8', newline='\n')
    print('записано: %s — страниц %d' % (DIGEST.relative_to(ROOT).as_posix(), len(lines)))


def missing_pics():
    path = SRC / 'pics-needed.json'
    if not path.is_file():
        raise SystemExit('нет %s — сначала data.py' % path)
    need = json.loads(path.read_text(encoding='utf-8'))
    icons, own, page = ROOT / 'planner' / 'static' / 'icons', SRC / 'orig', SRC / 'pics'
    return {name: art for name, art in need.items() if not any((d / (name + '.webp')).is_file() for d in (own, icons, page))}


def pics():
    lack = missing_pics()
    if '--yes' not in sys.argv:
        print('картинок не хватает: %d%s' % (len(lack), (' — ' + ', '.join(sorted(lack))) if lack else ''))
        return
    if len(lack) > PIC_COUNT:
        raise SystemExit('стоп: нужно %d картинок — больше %d, на которые автор дал согласие' % (len(lack), PIC_COUNT))
    (SRC / 'orig').mkdir(parents=True, exist_ok=True)
    total, lost = 0, []
    for name, art in sorted(lack.items()):
        if not art:
            lost.append('%s (путь картинки игры неизвестен)' % name)
            continue
        try:
            body = read('https://cdn.poe2db.tw/image/%s.webp' % urllib.parse.quote(art))
        except Exception as error:      # noqa: BLE001 — какая бы ни была ошибка сети, картинка просто не скачалась
            lost.append('%s (%s)' % (name, error))
            continue
        if body[:4] != b'RIFF' or body[8:12] != b'WEBP':
            lost.append('%s (не WebP)' % name)
            continue
        total += len(body)
        if total > PIC_LIMIT:
            raise SystemExit('стоп: скачано больше %.1f МБ — это край согласия автора' % (PIC_LIMIT / 1e6))
        (SRC / 'orig' / (name + '.webp')).write_bytes(body)
        time.sleep(0.3)
    print('скачано %d картинок, %d байт; не вышло: %s' % (len(lack) - len(lost), total, lost or 'нет'))


BOX = 112                    # наибольшая сторона картинки страницы: плитка класса 56 точек — вдвое плотнее


def shrink():
    """Картинки страниц → src/mods/pics: все, что стоят на страницах раздела, и ничего лишнего."""
    import io
    from PIL import Image
    names = set(json.loads((SRC / 'pics-needed.json').read_text(encoding='utf-8')))
    icons, own, out = ROOT / 'planner' / 'static' / 'icons', SRC / 'orig', SRC / 'pics'
    out.mkdir(parents=True, exist_ok=True)
    made = kept = same = 0
    before = after = 0
    lost = []
    for name in sorted(names):
        source = next((f for f in (own / (name + '.webp'), icons / (name + '.webp')) if f.is_file()), None)
        if source is None and (out / (name + '.webp')).is_file():
            kept += 1                                    # исходника нет (открытый репозиторий), картинка страницы уже есть
            after += (out / (name + '.webp')).stat().st_size
            same += 1
            continue
        if source is None:
            lost.append(name)
            continue
        raw = source.read_bytes()
        before += len(raw)
        with Image.open(io.BytesIO(raw)) as image:
            image.load()
            width, height = image.size
            if max(width, height) > BOX:
                scale = BOX / max(width, height)
                small = image.convert('RGBA').resize((max(1, round(width * scale)), max(1, round(height * scale))), Image.LANCZOS)
                buffer = io.BytesIO()
                small.save(buffer, 'WEBP', quality=90, method=6)
                body = buffer.getvalue()
                made += 1
            else:
                body = raw
                kept += 1
        after += len(body)
        target = out / (name + '.webp')
        if target.is_file() and target.read_bytes() == body:
            same += 1
        else:
            target.write_bytes(body)
    gone = [f for f in out.glob('*.webp') if f.stem not in names]
    for f in gone:
        f.unlink()
    print('картинок страниц %d: уменьшено %d, как есть %d; %.1f МБ → %.1f МБ; без изменений на диске %d, убрано лишних %d; '
          'нет источника: %s' % (len(names) - len(lost), made, kept, before / 1e6, after / 1e6, same, len(gone), lost or 'нет'))


def game():
    """Таблицы игры сущностей и сплавов → src/mods/game/essences-<версия>.json и строка о нём в src/mods/game/SOURCE.txt.
    Без загрузки: папка --from — таблицы, прочитанные из установленного клиента (work/dat/<версия>, её пишет
    work/dat/tools/steam_tables.py; версия — имя папки), как bosses/fetch.py --from. Таблица, у которой ширина строки не
    сошлась со схемой (SOURCE.txt папки), число строк не то, нет нужного столбца, номера строк идут не подряд или ссылка
    ведёт мимо строк, — стоп, ничего не пишется.
    Выжимка: {game — версия, EssenceTargetItemCategories: [{Id, ItemClasses — Id классов игры}], Essences: [{BaseItemType:
    {Name, Tags — Id меток}, Tier}], EssenceMods: [{Essence, TargetItemCategory — номера строк двух таблиц выше, Mod — Id
    свойства или null, OutcomeMods — [Id свойства]}]}; строки — в порядке таблиц игры (номер строки = место в списке)."""
    if '--from' not in sys.argv:
        raise SystemExit('нужна --from work/dat/<версия>: таблицы, прочитанные из установленного клиента')
    folder = Path(arg('--from'))
    folder = (folder if folder.is_absolute() else ROOT / folder).resolve()
    if not (folder / 'SOURCE.txt').is_file():
        raise SystemExit('нет %s: это не папка таблиц из клиента' % (folder / 'SOURCE.txt'))
    # тот же разбор SOURCE.txt папки таблиц, что у раздела боссов (ширина строк, число строк, чем и когда прочитано)
    ok, off, how, when = load('bosses_biomes', ROOT / 'work' / 'site' / 'tools' / 'bosses' / 'biomes.py').read_source(folder)
    tables = {}
    for name, columns in GAME_COLUMNS.items():
        if name in off or name not in ok:
            raise SystemExit('%s: %s — стоп, ничего не записано' % (name, 'ширина строки не сошлась со схемой' if name in off
                                                                 else 'нет среди таблиц, у которых ширина сошлась'))
        with gzip.open(folder / (name + '.json.gz'), 'rt', encoding='utf-8') as f:
            rows = json.load(f)
        missing = [c for c in ('_index',) + columns if rows and c not in rows[0]]
        if len(rows) != ok[name] or missing:
            raise SystemExit('%s: %s — стоп, ничего не записано' % (name, 'строк %d, в SOURCE.txt %d' % (len(rows), ok[name])
                                                                 if len(rows) != ok[name] else 'нет столбцов ' + ', '.join(missing)))
        if [r['_index'] for r in rows] != list(range(len(rows))):
            raise SystemExit('%s: номера строк идут не подряд — стоп, ничего не записано' % name)
        tables[name] = rows

    def ref(table, i, column):
        if not isinstance(i, int) or not 0 <= i < len(tables[table]):
            raise SystemExit('ссылка на строку %r таблицы %s — такой строки нет; стоп, ничего не записано' % (i, table))
        return tables[table][i][column]
    out = {'game': folder.name,
           'EssenceTargetItemCategories': [{'Id': r['Id'], 'ItemClasses': [ref('ItemClasses', i, 'Id') for i in r['ItemClasses'] or ()]}
                                           for r in tables['EssenceTargetItemCategories']],
           'Essences': [{'BaseItemType': {'Name': ref('BaseItemTypes', r['BaseItemType'], 'Name'),
                                          'Tags': [ref('Tags', t, 'Id') for t in ref('BaseItemTypes', r['BaseItemType'], 'Tags') or ()]},
                         'Tier': r['Tier']} for r in tables['Essences']],
           'EssenceMods': [{'Essence': r['Essence'], 'TargetItemCategory': r['TargetItemCategory'],
                            'Mod': ref('Mods', r['Mod'], 'Id') if r['Mod'] is not None else None,
                            'OutcomeMods': [ref('Mods', m, 'Id') for m in r['OutcomeMods'] or ()]} for r in tables['EssenceMods']]}
    for r in out['EssenceMods']:
        ref('Essences', r['Essence'], 'Tier')
        ref('EssenceTargetItemCategories', r['TargetItemCategory'], 'Id')
    body = (json.dumps(out, ensure_ascii=False, indent=1) + '\n').encode('utf-8')
    GAME.mkdir(parents=True, exist_ok=True)
    path = GAME / ('essences-%s.json' % folder.name)
    path.write_bytes(body)
    try:
        where = folder.relative_to(ROOT).as_posix()
    except ValueError:
        where = str(folder)
    entry = ('%s\n    из %s без загрузки, %s (там — таблицы из установленного клиента: %s; %s); строк: %s; %d байт, SHA-256 %s'
             % (path.name, where, time.strftime('%Y-%m-%d %H:%M'), how, when,
                ', '.join('%s %d' % (t, len(out[t])) for t in ('EssenceTargetItemCategories', 'Essences', 'EssenceMods')),
                len(body), hashlib.sha256(body).hexdigest()))
    head = ['Таблицы игры для раздела сайта «Свойства»: из них — набор сущностей и сплавов каждой страницы весов (правило '
            'ведущей 17.12.2026; work/site/tools/mods/data.py essence_rows). Пишет work/site/tools/mods/fetch.py game --from '
            'work/dat/<версия> — без загрузки, из таблиц, прочитанных из установленного клиента (work/dat/tools/steam_tables.py).',
            'Столбцы: %s. Ссылки на другие таблицы — их именами: ItemClasses → ItemClasses.Id; BaseItemType → '
            'BaseItemTypes.Name и Tags → Tags.Id; Mod, OutcomeMods → Mods.Id; Essence и TargetItemCategory — номера строк '
            'двух таблиц выше. Строки — в порядке таблиц игры.' % '; '.join(
                '%s: %s' % (t, ', '.join(GAME_COLUMNS[t])) for t in ('EssenceTargetItemCategories', 'Essences', 'EssenceMods')), '']
    # по записи на файл выжимки: запись этой версии заменяется, остальные остаются
    old = (GAME / 'SOURCE.txt').read_text(encoding='utf-8') if (GAME / 'SOURCE.txt').is_file() else ''
    entries = {m.group(1): m.group(0).rstrip('\n') for m in re.finditer(r'^(essences-[^\n]+\.json)\n(?:    [^\n]*\n?)+', old, re.M)}
    entries[path.name] = entry
    (GAME / 'SOURCE.txt').write_text('\n'.join(head + [entries[k] for k in sorted(entries)]) + '\n', encoding='utf-8', newline='\n')
    print('записано: %s (%d байт; %s) и строка в %s — из %s, без загрузки' % (
        path.relative_to(ROOT).as_posix(), len(body),
        ', '.join('%s %d' % (t, len(out[t])) for t in ('EssenceTargetItemCategories', 'Essences', 'EssenceMods')),
        (GAME / 'SOURCE.txt').relative_to(ROOT).as_posix(), where))


if __name__ == '__main__':
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    what = sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].startswith('-') else ''
    {'pages': pages, 'digest': digest, 'pics': pics, 'shrink': shrink, 'game': game, '': overview}[what]()
