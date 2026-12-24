# -*- coding: utf-8 -*-
"""Раздел «Уникальные предметы»: что берётся из сети — и только по слову автора (ключ --yes).

    python -I -X utf8 work/site/tools/uniques/fetch.py <проект>                     чего не хватает (ничего не качает)
    python -I -X utf8 work/site/tools/uniques/fetch.py <проект> pages --yes         страница всех уникальных poe2db на
                                                                                    десяти языках → src/uniques/poe2db.json
    python -I -X utf8 work/site/tools/uniques/fetch.py <проект> pages --yes --cache <папка> --offline
                                                                                    то же из страниц, уже сохранённых в
                                                                                    папке (Unique_item.<код>.html); в сеть
                                                                                    не ходит, нет страницы — стоп
    python -I -X utf8 work/site/tools/uniques/fetch.py <проект> pages --yes --add tr   страница одного языка (новый язык
                                                                                    сайта) дописывается в poe2db.json;
                                                                                    карточки остальных языков и их дата
                                                                                    чтения не меняются
    python -I -X utf8 work/site/tools/uniques/fetch.py <проект> pics --yes          недостающие картинки → src/uniques/orig/
    python -I -X utf8 work/site/tools/uniques/fetch.py <проект> shrink              картинки страницы → src/uniques/pics/
                                                                                    (ничего не качает)

Страницы: https://poe2db.tw/<язык>/Unique_item — одна на язык, около 1 МБ. На диск ложатся только названия и строки
свойств (poe2db.json); сами страницы не сохраняются (ключ --cache <папка> держит их во временной папке, пока идёт работа
над разбором). Картинки: https://cdn.poe2db.tw/image/<путь картинки игры>.webp — только те, которых нет ни в
src/uniques/orig, ни в planner/static/icons (картинки программы); какие нужны, называет data.py (файл
src/uniques/pics-needed.json).
Картинки страницы (shrink): раздел держит ВСЕ свои картинки у себя, в src/uniques/pics, — в открытом репозитории папки
программы с картинками нет, а сайт должен собираться из своих исходников. Картинка берётся из orig/ или из картинок
программы; крупная уменьшается до 112 точек по большей стороне (на странице рамка 56 точек — вдвое плотнее), мелкая
кладётся как есть; лишние файлы из pics/ убираются.
Согласие автора 2026-12-06: «Да, скачать» — 9 страниц до 12 МБ и до 60 картинок до 1,5 МБ. Новая версия игры — новый вопрос."""
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
SRC = ROOT / 'work' / 'site' / 'src' / 'uniques'
# язык сайта → язык в адресе poe2db
POE2DB = {'en': 'us', 'ru': 'ru', 'de': 'de', 'es': 'sp', 'fr': 'fr', 'ja': 'jp', 'ko': 'kr', 'pt': 'pt', 'th': 'th', 'tr': 'tr'}
PAGE_LIMIT, PIC_LIMIT, PIC_COUNT = 12_000_000, 1_500_000, 60
# --add <язык>: одна страница нового языка; согласие автора 2026-12-19 на турецкую — «Скачать (до 3 МБ)»
ADD_LIMIT = 3_000_000


def read(address, binary=False):
    request = urllib.request.Request(address, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(request, timeout=90) as answer:
        body = answer.read()
    return body if binary else body.decode('utf-8', 'replace')


SPAN = re.compile(r'\((-?\d+(?:[.,]\d+)?)—(-?\d+(?:[.,]\d+)?)\)')


def in_order(text):
    """Промежутки чисел строки — от меньшего к большему: «(10—20)% reduced», «(-300—-200) to Accuracy Rating». Так poe2db
    писал их до 1.0.1; с 1.0.1 (24.12.2026) строка с отрицательным числом игры стоит на странице наоборот — «(20—10)%
    reduced». То же правило у страниц весов — catalog/poe2db_digest.py, in_order."""
    return SPAN.sub(lambda m: '(%s—%s)' % tuple(sorted(m.groups(), key=lambda v: float(v.replace(',', '.')))), text)


def text_of(fragment):
    """Текст куска разметки. Разрыв строки внутри одного свойства (<br>) остаётся разрывом: одно свойство игры бывает
    в две строки — как их показать, решает data.py."""
    fragment = re.sub(r'<span class="ndash">[^<]*</span>', '—', fragment)
    fragment = re.sub(r'<br\s*/?>', '\n', fragment)
    plain = in_order(html.unescape(re.sub(r'<[^>]+>', '', fragment)))
    return '\n'.join(part for part in (re.sub(r'\s+', ' ', x).strip() for x in plain.split('\n')) if part)


MOD = re.compile(r'<div class="(implicitMod|explicitMod)">(.*?)</div>(?=\s*(?:<div class="|</div>))', re.S)


def cards(page):
    """Карточки уникальных со страницы: [{page, name, base, art, tab, implicit: [[текст, адрес умения]], lines: [текст],
    corrupted: слово отметки или ''}]."""
    out = []
    # вкладки страницы: оружие, броня, остальное, выращенные — у карточки запоминается её вкладка
    marks = [(m.start(), m.group(1)) for m in re.finditer(r'<div id="([^"]+)" class="tab-pane', page)]
    for block in re.finditer(r'<div class="col">(.*?)(?=<div class="col">|<div id="[^"]+" class="tab-pane|</main>)', page, re.S):
        body = block.group(1)
        name = re.search(r'<span class="uniqueName">(.*?)</span>', body, re.S)
        link = re.search(r'<a class="UniqueItem"[^>]*href="(?:/[a-z]+/)?([^"]+)"', body)
        if not name or not link:
            continue
        base = re.search(r'<span class="uniqueTypeLine">(.*?)</span>', body, re.S)
        art = re.search(r'src="https://cdn\.poe2db\.tw/image/(Art/[^"]+?)\.webp"', body)
        implicit, lines = [], []
        for kind, inner in MOD.findall(body):
            if kind == 'implicitMod':
                skill = re.search(r'class="grantsSkill".*?href="(?:/[a-z]+/)?([^"]+)"', inner, re.S)
                implicit.append([text_of(inner), urllib.parse.unquote(skill.group(1)) if skill else
                                 ('?' if 'grantsSkill' in inner else '')])
            elif 'class="secondary"' not in inner:
                lines.append(text_of(inner))
        tab = ''
        for at, mark in marks:
            if at < block.start():
                tab = mark
        # отметка «Осквернено» стоит на карточке отдельно от свойств: предмет падает уже осквернённым
        mark = re.search(r'<div class="corrupted">(.*?)</div>', body, re.S)
        out.append({'page': urllib.parse.unquote(link.group(1)), 'name': text_of(name.group(1)),
                    'base': text_of(base.group(1)) if base else '', 'art': art.group(1) if art else '', 'tab': tab,
                    'implicit': implicit, 'lines': lines, 'corrupted': text_of(mark.group(1)) if mark else ''})
    return out


def pages():
    if '--yes' not in sys.argv:
        raise SystemExit('страницы читаются только с ключом --yes — по слову автора')
    cache = Path(sys.argv[sys.argv.index('--cache') + 1]) if '--cache' in sys.argv else None
    # --add <язык>: только страница этого языка — в уже прочитанный poe2db.json (новый язык сайта: турецкий 2026-12-19);
    # карточки остальных языков и дата их чтения остаются как были
    add = sys.argv[sys.argv.index('--add') + 1] if '--add' in sys.argv else None
    if add and add not in POE2DB:
        raise SystemExit('--add: язык %s сайту не известен (POE2DB)' % add)
    want = {add: POE2DB[add]} if add else POE2DB
    if '--offline' in sys.argv:
        # только сохранённые страницы: их скачал кто-то другой (или раньше), сеть здесь не нужна
        lost = [code for code in want.values() if not (cache and (cache / ('Unique_item.%s.html' % code)).is_file())]
        if lost:
            raise SystemExit('--offline: в папке --cache нет страниц %s — в сеть не хожу' % ', '.join(lost))
    result, total = {}, 0
    for lang, code in want.items():
        kept = cache / ('Unique_item.%s.html' % code) if cache else None
        if kept and kept.is_file():
            page = kept.read_text(encoding='utf-8')
            print('%s: из временной папки' % lang)
        else:
            page = read('https://poe2db.tw/%s/Unique_item' % code)
            total += len(page.encode('utf-8'))
            limit = ADD_LIMIT if add else PAGE_LIMIT
            if total > limit:
                raise SystemExit('стоп: прочитано больше %.0f МБ — это край согласия автора' % (limit / 1e6))
            if kept:
                cache.mkdir(parents=True, exist_ok=True)
                kept.write_text(page, encoding='utf-8', newline='\n')
            time.sleep(1.0)
        found = cards(page)
        result[lang] = found
        print('%s (%s): карточек %d, строк свойств %d, без картинки %d' % (
            lang, code, len(found), sum(len(c['lines']) + len(c['implicit']) for c in found), sum(not c['art'] for c in found)))
    SRC.mkdir(parents=True, exist_ok=True)
    if add:
        have = json.loads((SRC / 'poe2db.json').read_text(encoding='utf-8'))
        have['langs'][add] = result[add]
        have.setdefault('added', {})[add] = time.strftime('%Y-%m-%d')
        out = have
    else:
        out = {'read': time.strftime('%Y-%m-%d'), 'address': 'https://poe2db.tw/<язык>/Unique_item', 'langs': result}
    (SRC / 'poe2db.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8', newline='\n')
    print('прочитано из сети %.1f МБ → %s' % (total / 1e6, SRC / 'poe2db.json'))


def needed():
    path = SRC / 'pics-needed.json'
    if not path.is_file():
        raise SystemExit('нет %s — сначала data.py' % path)
    wanted = json.loads(path.read_text(encoding='utf-8'))
    icons, own, page = ROOT / 'planner' / 'static' / 'icons', SRC / 'orig', SRC / 'pics'
    # картинка есть, если она скачана, есть у программы или уже уменьшена для страницы (в открытом репозитории есть
    # только последнее — качать её снова не нужно)
    return {name: art for name, art in wanted.items() if not any((d / (name + '.webp')).is_file() for d in (own, icons, page))}


def pics():
    lack = needed()
    if '--yes' not in sys.argv:
        print('картинок не хватает: %d%s' % (len(lack), (' — ' + ', '.join(sorted(lack)[:12])) if lack else ''))
        return
    if len(lack) > PIC_COUNT:
        raise SystemExit('стоп: нужно %d картинок — больше %d, на которые автор дал согласие' % (len(lack), PIC_COUNT))
    (SRC / 'orig').mkdir(parents=True, exist_ok=True)
    total, lost = 0, []
    for name, art in sorted(lack.items()):
        try:
            body = read('https://cdn.poe2db.tw/image/%s.webp' % urllib.parse.quote(art), binary=True)
        except Exception as error:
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


SCHEME = ('orb-of-chance', 'omen-of-chance', 'omen-of-the-ancients')
BOX = 112                    # наибольшая сторона картинки страницы: рамка 56 точек, вдвое плотнее


def shrink():
    """Картинки страницы → src/uniques/pics: все, что стоят на странице, и ничего лишнего."""
    import io
    from PIL import Image
    version = (SRC / 'current.txt').read_text(encoding='utf-8').strip()
    data = json.loads((SRC / ('data-%s.json' % version)).read_text(encoding='utf-8'))
    names = {u['icon'] for u in data['uniques'] if u['icon']} | {b['icon'] for b in data['bases'].values() if b['icon']} | set(SCHEME)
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
    print('картинок страницы %d: уменьшено %d, как есть %d; %.1f МБ → %.1f МБ; без изменений на диске %d, убрано лишних %d; нет источника: %s'
          % (len(names) - len(lost), made, kept, before / 1e6, after / 1e6, same, len(gone), lost or 'нет'))


if __name__ == '__main__':
    what = sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].startswith('-') else ''
    {'pages': pages, 'pics': pics, 'shrink': shrink, '': pics}[what]()
