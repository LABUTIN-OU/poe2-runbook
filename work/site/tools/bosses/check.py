# -*- coding: utf-8 -*-
"""Проверка раздела «Боссы» одной командой — по собранным страницам (пробная сборка или site/), без браузера.

    python -X utf8 work/site/tools/bosses/check.py <проект> <папка сборки> [--boss-pics <папка>] [--clips-address <адрес>]
    (--boss-pics и --clips-address — те же, что у пробной сборки: build_site.py … --trial … --boss-pics <папка>
    --clips-address <адрес>)

Что проверяется:
  1. все страницы всех языков на месте: список, страница каждого босса со страницей; у страницы свой язык в <html lang>,
     свой заголовок вкладки и описание, ссылки на ту же страницу на других языках; страницы «Ролики» нет (убрана словом
     автора 2026-12-20): ни её адреса, ни её скриптов (assets/clips.js, assets/bosses-<код>.js), ни ссылки на неё;
  2. нет слов чужого языка: на нерусских страницах — кириллицы, на русской, японской, корейской, тайской — латинских
     слов (кроме английского имени босса, помеченного lang="en", названий из файлов игры, какими их пишет клиент этого
     языка, и PoE2 Runbook, Path of Exile, тиров карт T1–T16); на неанглийских — английских слов
     раздела там, где у языка свои;
  3. ссылки списка ведут на страницы, и у каждого босса со страницей есть строка-ссылка;
  4. числа страницы равны расчёту: каждое число карточки (и все уровни в data-v) — под своей подписью (удар, крит, в
     центре, у края, один удар, серия, в секунду, за попадание, за удар серии, части) — из сохранённого расчёта,
     посчитанное здесь заново (сопротивления 0% в кампании и 75% в конце игры, крит — бонус расчёта, серия — число
     ударов), по правилам записи чисел языка;
  5. страница без скрипта не пустая: карточки ударов с числами — в HTML, список боссов — в HTML;
  6. каждый кусок умений босса с признаком урона — на странице (счёт расчёта, calc.py);
  7. страница «Карты» (если есть maps-<версия>.json): у каждого босса карт расчёта — строка-ссылка; биомы строки —
     биомы её карт в таблице игры (work/bestiary/biomes, если она есть в проекте); на странице биома — столько строк,
     сколько карт этого биома; число под заголовком — число строк страницы; у страницы босса карт одна строка «Биомы»
     — биомы его карт по таблице игры («нет» — у карт без биома, «нет на атласе» — без карты на атласе); ссылки карт
     со страницы босса ведут на строки страницы «Карты», где этот босс есть;
  8. картинки боссов (src/bosses/pics или --boss-pics): у босса с картинкой — она в рамке его страницы (у пары — обе),
     в его строке списка и перед его именем в каждой строке «Карт» и страниц биомов; alt — имя (части) на языке
     страницы; файл в сборке есть и нужного размера (360×360 — рамка, 112×112 — строки). У босса без картинки — рамка
     «Кадра пока нет» без ссылки, пустая миниатюра, в строках «Карт» — пустая рамка на месте картинки (нет картинок
     у раздела совсем — имя, как прежде);
  9. страница босса — форма макета 3: строка «Версии» — другие страницы связки (src/bosses/clips/bundles.json) по
     порядку, «Сопротивления» — сопротивления босса из расчёта («нет» — их нет); у каждого удара — карточка (с числом —
     в «Ударах», без числа — в «Других приёмах»), в каждой карточке все места; рамки — только у связки с index.json при
     адресе роликов: у петли — <video> на каждую стойку с двумя источниками (AV1, потом H.264) по адресу набора, длина и
     попадания — из index.json; у удара без своего движения — кадр набора и пояснение; у страницы с рамками в политике —
     источник роликов; без петель — ни рамки, ни источника.
Выход: 0 — всё сходится; иначе перечень расхождений (не больше 40 на вид)."""
import html as htmllib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pages as P  # noqa: E402  (правила записи чисел — те же, что у сборки: GROUP, DECIMAL, fmt_int)

ALLOWED_LATIN = {'poe2', 'runbook', 'path', 'of', 'exile', 'grinding', 'gear', 'games'}
TAG = re.compile(r'<[^>]+>')


def text_of(html):
    """Видимый текст <main> без помеченного lang="en" (английское имя босса)."""
    m = re.search(r'<main id="top">(.*)</main>', html, re.S)
    body = m.group(1) if m else ''
    body = re.sub(r'<(\w+)[^>]*\slang="en"[^>]*>.*?</\1>', ' ', body, flags=re.S)
    return htmllib.unescape(re.sub(r'\s+', ' ', TAG.sub(' ', body)))


def main(argv):
    project, out = Path(argv[0]).resolve(), Path(argv[1]).resolve()
    pics = argv[argv.index('--boss-pics') + 1] if '--boss-pics' in argv else None
    clips = argv[argv.index('--clips-address') + 1] if '--clips-address' in argv else None
    langs = [{'code': c, 'dir': '' if c == 'en' else c + '/'} for c in
             sorted((p.stem for p in (project / 'planner' / 'lang').glob('*.json') if p.stem != 'raw'),
                    key=lambda c: ({'en': 0, 'ru': 1}.get(c, 2), c))]
    sec = P.Section(project, [dict(l, name=l['code']) for l in langs], pics=pics, clips=clips)
    problems = {}

    def bad(kind, text):
        problems.setdefault(kind, []).append(text)

    # 6. каждый кусок босса с признаком урона — на странице (calc.py считает куски; здесь — его счёт)
    for slug, b in sec.bosses.items():
        lost = (b.get('pieces') or {}).get('unplaced') or []
        if lost:
            bad('6 pieces', '%s: pieces with a sign of damage on no page: %s' % (slug, ', '.join(lost)))
    en_words = sec.words['en']['words']
    # названия из файлов игры на языке страницы (имена боссов, зоны и карты, названия умений игрока): какими их пишет
    # клиент, такими они и стоят — у тайского клиента многие карты по-английски
    game_names = {}
    for lang in langs:
        code = lang['code']
        names = set()
        for b in sec.bosses.values():
            names.update(p[code] for p in b['name']['parts'])
            names.update(p['name'][code] for p in b['places'])
            names.update(a['gameNames'][code] for a in b['attacks'] if a.get('gameNames'))
        if sec.maps:
            # страница «Карты»: названия карт, биомов, боссов без страницы и «Уникальная карта» — из файлов игры
            names.update(r['name'][code] for r in sec.maps['maps'])
            names.update(x['name'][code] for r in sec.maps['maps'] for x in r['bosses'] if 'name' in x)
            names.update(bm['name'][code] for bm in sec.maps['biomes'])
            names.add(sec.maps['unique'][code])
        game_names[code] = sorted((n for n in names if n), key=len, reverse=True)
    checked_numbers = 0
    for lang in langs:
        code = lang['code']
        base = out / lang['dir'] / 'bosses'
        expect = ['index.html'] + ['%s/index.html' % s for s, b in sec.bosses.items() if b['page']]
        # страницы «Ролики» нет: ни адреса, ни её скриптов
        for gone in [base / 'clips' / 'index.html', out / 'assets' / 'clips.js', out / 'assets' / ('bosses-%s.js' % code)]:
            if gone.is_file():
                bad('1 pages', '%s: %s — the clips page is taken away, the file is still there' % (code, gone.relative_to(out)))
        if sec.maps:
            expect += ['maps/index.html'] + ['maps/%s/index.html' % bm['slug'] for bm in sec.maps['biomes']]
        own_words = (sec.words.get(code) or {}).get('words') or {}
        for rel in expect:
            path = base / rel
            if not path.is_file():
                bad('1 pages', '%s: no %s' % (code, path.relative_to(out)))
                continue
            html = path.read_text(encoding='utf-8')
            if re.search(r'href="(?:\.\./)*clips/', html):
                bad('1 pages', '%s: %s — a link to the clips page, which is taken away' % (code, rel))
            tag = re.search(r'<html lang="([^"]+)"', html)
            if not tag or tag.group(1).split('-')[0] != code:
                bad('1 pages', '%s: %s — <html lang> is %s' % (code, rel, tag and tag.group(1)))
            if not re.search(r'<title>[^<]{5,}</title>', html) or not re.search(r'<meta name="description" content="[^"]{20,}"', html):
                bad('1 pages', '%s: %s — no title or description' % (code, rel))
            alts = re.findall(r'<link rel="alternate" hreflang="([^"]+)"', html)
            if len(alts) != len(langs) + 1:
                bad('1 pages', '%s: %s — %d hreflang links, %d expected' % (code, rel, len(alts), len(langs) + 1))
            text = text_of(html)
            # 2. чужой язык
            if code != 'ru' and re.search('[А-Яа-яЁё]', text):
                bad('2 language', '%s: %s — Cyrillic: «%s»' % (code, rel, re.search('.{0,30}[А-Яа-яЁё]+.{0,30}', text).group(0)))
            if code in ('ru', 'ja', 'ko', 'th'):
                bare = text
                for n in game_names[code]:
                    bare = bare.replace(n, ' ')
                for word in re.findall(r'[A-Za-z][A-Za-z\']+', bare):
                    if word.lower() not in ALLOWED_LATIN and not re.fullmatch(r'T\d+', word):
                        bad('2 language', '%s: %s — Latin word «%s»' % (code, rel, word))
                        break
            if code != 'en':
                for k, v in en_words.items():
                    if k in own_words and own_words[k] != v and len(v) > 6 and '{' not in v and v in text:
                        bad('2 language', '%s: %s — English «%s»' % (code, rel, v))
                        break
                # имя удара, оставшееся английским там, где у языка своё
                own_names = sec.attack_names.get(code) or {}
                for k, v in (sec.attack_names.get('en') or {}).items():
                    if own_names.get(k) and own_names[k] != v and len(v) > 6 and ('>%s<' % v) in html:
                        bad('2 language', '%s: %s — English attack name «%s»' % (code, rel, v))
                        break
            # 5. без скрипта не пусто; 4. числа; 9. форма страницы босса
            if rel.endswith('index.html') and '/' in rel and not rel.startswith(('clips', 'maps/', 'maps\\')):
                slug = rel.split('/')[0]
                cards = attack_cards(html)
                if not any(nums for _key, nums in cards):
                    bad('5 no script', '%s: %s — no attack cards with numbers in the HTML' % (code, rel))
                checked_numbers += check_numbers(sec, code, slug, cards, bad)
                check_page(sec, code, slug, html, bad)
        index = base / 'index.html'
        if index.is_file():
            html = index.read_text(encoding='utf-8')
            links = set(re.findall(r'<a class="boss-row" href="([^"]+)/"', html))
            for s, b in sec.bosses.items():
                if b['page'] and s not in links:
                    bad('3 links', '%s: the list has no link to %s' % (code, s))
            for s in links:
                if not (base / s / 'index.html').is_file():
                    bad('3 links', '%s: the list links %s/ — no such page' % (code, s))
            if len(re.findall(r'class="boss-row', html)) != len(sec.bosses):
                bad('5 no script', '%s: the list has %d rows, %d bosses' % (code, len(re.findall(r'class="boss-row', html)),
                                                                           len(sec.bosses)))
        if sec.maps:
            check_maps(project, sec, code, base, bad)
        check_pics(sec, code, base, out, bad)
    for kind in sorted(problems):
        print('%s: %d' % (kind, len(problems[kind])))
        for p in problems[kind][:40]:
            print('  ' + p)
    pages_n = sum(1 for _ in out.glob('**/bosses/**/index.html'))
    print('section «Боссы»: %d pages in %d languages, %d numbers compared with the calculation — %s' % (
        pages_n, len(langs), checked_numbers, 'all right' if not problems else '%d problem(s)' % sum(map(len, problems.values()))))
    return 1 if problems else 0


def check_maps(project, sec, code, base, bad):
    """7. Страница «Карты» и две строки биомов на страницах боссов карт — против таблицы игры."""
    table = None
    src = project / 'work' / 'bestiary' / 'biomes' / ('maps-biomes-%s.json' % sec.version)
    if src.is_file():
        table = json.loads(src.read_text(encoding='utf-8'))['maps']
    by_name = {bm['name'][code]: bm['id'] for bm in sec.maps['biomes']}
    sep = sec.w(code, 'list_sep')
    rows_of = {r['slug']: r for r in sec.maps['maps']}

    def page_rows(path):
        html = path.read_text(encoding='utf-8')
        out = {}
        for rid, cells in re.findall(r'<tr id="([^"]+)"[^>]*>(.*?)</tr>', html, re.S):
            bio = re.search(r'<td class="c-bio">(.*?)</td>', cells, re.S).group(1)
            links = re.findall(r'<a class="map-boss(?: pic)?" href="([^"]+)"', cells)
            out[rid] = (bio, links)
        # число под заголовком — число строк страницы (по правилам записи чисел языка)
        total = re.search(r'<p class="boss-meta" id="count"[^>]*data-total="([^"]*)"', html)
        if not total or not re.search(r'(^|\D)%s(\D|$)' % re.escape(P.fmt_int(len(out), code)), htmllib.unescape(total.group(1))):
            bad('7 maps', '%s: %s — the count line «%s» does not say %d rows' % (
                code, path.relative_to(base), total and htmllib.unescape(total.group(1)), len(out)))
        return html, out

    page = base / 'maps' / 'index.html'
    if not page.is_file():
        return
    html, rows = page_rows(page)
    linked = set()
    for rid, (bio, links) in rows.items():
        r = rows_of.get(rid)
        if not r:
            bad('7 maps', '%s: maps — a row «%s» the data does not have' % (code, rid))
            continue
        for href in links:
            slug = href.strip('/').split('/')[-1]
            linked.add(slug)
            if not (base / slug / 'index.html').is_file():
                bad('7 maps', '%s: maps — %s links %s, no such page' % (code, rid, href))
        if r['kind'] == 'offatlas' or not r['biomes']:
            continue
        shown = [by_name.get(n.strip().replace('\u00a0', ' ')) for n in htmllib.unescape(bio).split(sep)]
        if shown != r['biomes']:
            bad('7 maps', '%s: maps — %s shows biomes %s, the data %s' % (code, rid, shown, r['biomes']))
        if table is not None:
            want = [b for b in r['biomes']]
            have = set()
            for c in r['codes']:
                have |= set(table.get(c, []))
            if set(want) != have:
                bad('7 maps', '%s: maps — %s biomes %s, the game table %s' % (code, rid, want, sorted(have)))
    for slug, b in sec.bosses.items():
        if b['section'] == 'maps' and b.get('page', True) and slug not in linked:   # без страницы — имя без ссылки
            bad('7 maps', '%s: maps — no row links the map boss %s' % (code, slug))
    for bm in sec.maps['biomes']:
        path = base / 'maps' / bm['slug'] / 'index.html'
        if not path.is_file():
            continue
        _, brows = page_rows(path)
        want = sum(1 for r in sec.maps['maps'] if bm['id'] in r['biomes'])
        if table is not None:
            # карты биома в таблице игры среди карт страницы. Зоны одной строки — одна карта: башни (у каждой зоны свой
            # биом) и пары зон, которые клиент назвал одинаково на всех языках (1.0.1: «Lofty Summit», «Sandspit»,
            # «Riverhold»), — maps.py складывает их в одну строку
            in_table = sum(1 for r in sec.maps['maps'] if r['kind'] != 'offatlas'
                           and any(bm['id'] in table.get(c, []) for c in r['codes']))
            if in_table != want:
                bad('7 maps', '%s: biome %s — %d rows in the data, %d maps in the game table' % (code, bm['id'], want, in_table))
        if len(brows) != want:
            bad('7 maps', '%s: biome %s — %d rows on the page, %d maps' % (code, bm['id'], len(brows), want))
        for rid in brows:
            if rid not in rows_of or bm['id'] not in rows_of[rid]['biomes']:
                bad('7 maps', '%s: biome %s — row %s is not of this biome' % (code, bm['id'], rid))
    # страницы боссов карт: строка «Биомы» и ссылки карт
    label_bio = sec.w(code, 'r_biomes')
    for slug, b in sec.bosses.items():
        if b['section'] != 'maps' or not b['page']:
            continue
        path = base / slug / 'index.html'
        if not path.is_file():
            continue
        html = path.read_text(encoding='utf-8')
        links = [htmllib.unescape(x) for x in re.findall(r'<a href="\.\./maps/#[^"]*">([^<]*)</a>', html)]
        twice = sorted({x for x in links if links.count(x) > 1})
        if twice:                                   # одноимённые карты в строке «Карты» — одним словом
            bad('7 maps', '%s: %s — a map named twice: %s' % (code, slug, twice))
        dl = re.search(r'<dl class="facts boss-bio">(.*?)</dl>', html, re.S)
        if not dl:
            bad('7 maps', '%s: %s — no row «%s»' % (code, slug, label_bio))
            continue
        # среди сведений шапки («Версии», «Биомы», «Сопротивления» — пункт 9) строка «Биомы» одна
        got = [(htmllib.unescape(k), htmllib.unescape(v)) for k, v in
               re.findall(r'<dt class="k">([^<]*)</dt><dd class="v">(.*?)</dd>', dl.group(1))]
        bio = [v for k, v in got if k == label_bio]
        if len(bio) != 1 or '<' in bio[0]:
            bad('7 maps', '%s: %s — rows %s, one row «%s» expected' % (code, slug, [k for k, _ in got], label_bio))
            continue
        value = bio[0]
        ids, located = sec.boss_biomes(slug)
        if ids:
            yes = [by_name.get(n.strip().replace('\u00a0', ' ')) for n in value.split(sep)]
            if yes != ids:
                bad('7 maps', '%s: %s — «%s» %s, the data %s' % (code, slug, label_bio, yes, ids))
            if table is not None:
                # биомы карт босса на атласе — прямо из таблицы игры
                have = set()
                for r in sec.map_rows.get(slug, []):
                    if r['kind'] != 'offatlas':
                        for c in r['codes']:
                            have |= set(table.get(c, []))
                if set(yes) != have:
                    bad('7 maps', '%s: %s — «%s» %s, the game table %s' % (code, slug, label_bio, yes, sorted(have)))
        elif value != sec.w(code, 'bio_none' if located else 'bio_offatlas'):
            bad('7 maps', '%s: %s — «%s» «%s», expected «%s»' % (
                code, slug, label_bio, value, sec.w(code, 'bio_none' if located else 'bio_offatlas')))
        meta = re.search(r'<p class="boss-meta">(.*?)</p>', html, re.S).group(1)
        for anchor in re.findall(r'href="\.\./maps/#([^"]+)"', meta):
            if anchor not in rows:
                bad('7 maps', '%s: %s — a map link to #%s, no such row' % (code, slug, anchor))
            elif not any(x.get('slug') == slug for x in rows_of[anchor]['bosses']):
                bad('7 maps', '%s: %s — the map link #%s leads to a row without this boss' % (code, slug, anchor))


PIC_SIZES = {}


def check_pics(sec, code, base, out, bad):
    """8. Картинки боссов: где у босса картинка есть — она на всех трёх местах, где нет — прежние пустые места."""
    def imgs(fragment):
        return re.findall(r'<img class="([^"]+)" src="([^"]+)" width="(\d+)" height="(\d+)" alt="([^"]*)"', fragment)

    def same(where, slug, found, size, folder):
        """Найденные <img> — ровно картинки босса: файлы, их размер, alt — имя части на языке страницы."""
        b = sec.bosses[slug]
        names = sec.pics_of(slug, size)
        want = [('%s/%s.webp' % (size, n), p[code]) for n, p in zip(names, b['name']['parts'])]
        got = [(re.sub(r'^.*assets/boss/', '', src), htmllib.unescape(alt)) for _, src, _, _, alt in found]
        if got != want:
            bad('8 pictures', '%s: %s — %s: %s, expected %s' % (code, where, slug, got, want))
            return
        for _, src, _, _, _ in found:
            f = (folder / src).resolve()
            if not f.is_file():
                bad('8 pictures', '%s: %s — %s: no file %s' % (code, where, slug, src))
                continue
            if f not in PIC_SIZES:
                from PIL import Image
                with Image.open(f) as im:
                    PIC_SIZES[f] = im.size
            if PIC_SIZES[f] != (int(size), int(size)):
                bad('8 pictures', '%s: %s — %s: %s is %s, %s×%s expected' % (code, where, slug, src, PIC_SIZES[f], size, size))

    # страница босса: рамка
    for slug, b in sec.bosses.items():
        path = base / slug / 'index.html'
        if not b['page'] or not path.is_file():
            continue
        html = path.read_text(encoding='utf-8')
        shot = re.search(r'<div class="boss-shot( pic(?: two)?)?">(.*?)</div>', html, re.S)
        if not shot:
            bad('8 pictures', '%s: %s — no frame' % (code, slug))
            continue
        if sec.pics_of(slug, '360'):
            if not shot.group(1) or 'clip-none' in shot.group(2):
                bad('8 pictures', '%s: %s — the frame has no picture' % (code, slug))
            same('page', slug, imgs(shot.group(2)), '360', path.parent)
        elif shot.group(1) or 'class="clip-none"' not in shot.group(2) or '<a ' in shot.group(2):
            bad('8 pictures', '%s: %s — no picture, and the frame is not «%s» alone' % (code, slug, sec.w(code, 'shot_none')))
    # список боссов: миниатюра каждой строки (строки боссов карт — в <template>)
    index = base / 'index.html'
    if index.is_file():
        html = index.read_text(encoding='utf-8')
        for row in re.findall(r'<(?:a|div) class="boss-row[^"]*"[^>]*>.*?</(?:a|div)>\n', html):
            slug = re.search(r'href="([^"]+)/"', row)
            name = htmllib.unescape(re.search(r'data-name="([^"]*)"', row).group(1))
            slug = slug.group(1) if slug else next((s for s, b in sec.bosses.items()
                                                    if not b['page'] and sec.boss_name(code, b) == name), None)
            if slug not in sec.bosses:
                bad('8 pictures', '%s: list — a row «%s» of no boss' % (code, name))
                continue
            thumb = re.search(r'<span class="boss-thumb( pic(?: two)?)?" aria-hidden="true">(.*?)</span>', row)
            if not thumb:
                bad('8 pictures', '%s: list — %s: no thumbnail' % (code, slug))
            elif sec.pics_of(slug):
                same('list', slug, imgs(thumb.group(2)), '112', index.parent)
            elif thumb.group(1) or thumb.group(2):
                bad('8 pictures', '%s: list — %s: no picture, the thumbnail is not empty' % (code, slug))
    # «Карты» и страницы биомов: картинка перед именем каждого босса со страницей
    if not sec.maps:
        return
    for path in [base / 'maps' / 'index.html'] + [base / 'maps' / bm['slug'] / 'index.html' for bm in sec.maps['biomes']]:
        if not path.is_file():
            continue
        html = path.read_text(encoding='utf-8')
        where = path.parent.relative_to(base).as_posix()
        for cls, href, inner in re.findall(r'<a class="map-boss( pic)?" href="([^"]+)">(.*?)</a>', html):
            slug = href.strip('/').split('/')[-1]
            if slug not in sec.bosses:
                continue                                      # ссылку без страницы проверяет пункт 7
            if sec.pics_of(slug):
                if not cls:
                    bad('8 pictures', '%s: %s — %s: no picture before the name' % (code, where, slug))
                same(where, slug, imgs(inner), '112', path.parent)
                name = re.search(r'<span class="bp-name">([^<]*)</span>', inner)
                if not name or htmllib.unescape(name.group(1)) != sec.boss_name(code, sec.bosses[slug]):
                    bad('8 pictures', '%s: %s — %s: the name after the picture is not the boss name' % (code, where, slug))
            elif '<img' in inner:
                bad('8 pictures', '%s: %s — %s: a picture the boss has not' % (code, where, slug))
            elif sec.has_pics() and (not cls or '<span class="bp none"' not in inner):
                # у раздела есть картинки: у имени без картинки на её месте пустая рамка
                bad('8 pictures', '%s: %s — %s: no empty frame in place of the picture' % (code, where, slug))
            elif not sec.has_pics() and (cls or 'class="bp' in inner):
                bad('8 pictures', '%s: %s — %s: a picture place, and the section has no pictures' % (code, where, slug))


def attack_cards(html):
    """[(ключ удара, [(ключ подписи, HTML числа)])] — карточки раздела «Удары» по порядку."""
    sec = re.search(r'<section class="blk atk-sec" id="all".*?</section>', html, re.S)
    out = []
    for key, card in re.findall(r'<article class="hc" id="atk-([^"]+)">(.*?)</article>', sec.group(0) if sec else '', re.S):
        out.append((key, re.findall(r'<div class="hc-num[^"]*" data-k="([^"]+)"><span class="hc-v">(.*?)</span>', card)))
    return out


def expected(a, e, label, res, crit):
    """Число под подписью label на уровне e — заново по правилам страницы: урон во времени — в секунду, луч — за
    попадание, части — каждая своя, центр и край, серия из N ударов — один и все N, серия ударов — удар серии и крит,
    обычный удар — удар и крит. Подписи этого уровня нет (на худшем уровне она была) — наибольшее число уровня."""
    def taken(types, k=1.0):
        return sum(hi * k * (1 if t == 'physical' else 1 - res / 100.0) for t, (lo, hi) in types.items())
    one, hits = taken(e['types']), a.get('hits') or 1
    top = one
    if e['how'] == 'dot':
        rows = {'r_sec': one}
    elif e['how'] == 'beam':
        rows = {'r_perhit': one}
    elif e.get('parts'):
        rows = {'part_' + p['label']: taken(p['types']) for p in e['parts']}
    elif e.get('edge'):
        rows = {'r_centre': one, 'r_edge': taken(e['edge'])}
    elif hits > 1:
        rows, top = {'r_one': one, ('r_two' if hits == 2 else 'u_hits_%d' % hits): one * hits}, one * hits
    elif a.get('per') == 'combo':
        rows = {'r_combo': one, 'r_crit': taken(e['types'], crit)}
    else:
        rows = {'r_hit': one, 'r_crit': taken(e['types'], crit)}
    return rows.get(label, top)


def check_numbers(sec, code, slug, cards, bad):
    """Каждое число карточек и все его уровни в data-v — против расчёта, посчитанного здесь заново."""
    b = sec.bosses[slug]
    res = 75 if b['section'] in ('pinnacle', 'maps') else 0
    crit = 1 + sec.head.get('critBonus', 30) / 100.0
    levels = [str(v[0]) for v in sec.variants(code, slug, b)]
    attacks = {a['key']: a for a in b['attacks']}
    n = 0
    for key, nums in cards:
        a = attacks.get(key)
        if not a:
            bad('4 numbers', '%s: %s — a card «%s» the calculation does not have' % (code, slug, key))
            continue
        for label, cell in nums:
            shown = re.search(r'<b class="num"(?: data-v="([^"]+)")?>([^<]+)</b>', cell)
            values = shown.group(1).split('|') if shown.group(1) else [shown.group(2)] * len(levels)
            for L, got in zip(levels, values):
                want = expected(a, a['levels'][L], label, res, crit)
                if got != P.fmt_int(want, code):
                    bad('4 numbers', '%s: %s %s «%s» level %s — page %s, calculation %s' % (
                        code, slug, key, label, L, got, P.fmt_int(want, code)))
                n += 1
            if shown.group(2) != values[-1]:
                bad('4 numbers', '%s: %s %s «%s» — shown %s is not the worst level %s' % (
                    code, slug, key, label, shown.group(2), values[-1]))
    return n


def check_page(sec, code, slug, html, bad):
    """9. Шапка и карточки формы макета 3, рамки петель — по набору раздела и адресу роликов."""
    b = sec.bosses[slug]
    text = lambda h: re.sub(r'\s+', ' ', htmllib.unescape(re.sub(r'<[^>]+>', '', h))).strip()

    def row(key):
        m = re.search(r'<div class="row"><dt class="k">%s</dt><dd class="v">(.*?)</dd></div>' % re.escape(
            htmllib.escape(sec.w(code, key))), html, re.S)
        return m.group(1) if m else None
    # «Версии»: другие страницы связки по её порядку, потом связок того же тела с другим видом
    model = sec.bundles['models'].get(sec.bundles['pages'].get(slug)) or {}
    same = list(model.get('pages') or ()) + [s for n in model.get('kin') or () for s in sec.bundles['models'][n]['pages']]
    want = [s for s in same if s != slug and sec.bosses.get(s, {}).get('page')]
    got = row('versions')
    links = re.findall(r'<a class="map-boss[^"]*" href="\.\./([^/"]+)/">', got or '')
    if links != want:
        bad('9 page', '%s: %s — «Версии» %s, the bundle %s' % (code, slug, links, want))
    # «Сопротивления»: словами программы, по порядку огонь, холод, молния, хаос
    r = b.get('resist') or {}
    want = ' · '.join('%s %s' % (sec.w(code, 't_' + e), sec.w(code, 'pct', n=('−' if r[e] < 0 else '') + P.fmt_int(abs(r[e]), code)))
                      for e in ('fire', 'cold', 'lightning', 'chaos') if r.get(e)) or sec.w(code, 'res_none')
    got = row('resist_h')
    if got is None or text(got) != text(htmllib.escape(want)):
        bad('9 page', '%s: %s — «Сопротивления» «%s», expected «%s»' % (code, slug, got and text(got), want))
    # карточки: каждый удар — своя карточка, в каждой — все места
    held = [a for a in b['attacks'] if any(e.get('rules') or e.get('doubt') for e in a['levels'].values())]
    want_ids = ['atk-' + a['key'] for a in b['attacks'] if a not in held]
    want_ids += ['atk-' + a['key'] for a in held] + [('atk-' if o.get('held') else 'move-') + o['key'] for o in b['others']]
    cards = re.findall(r'<article class="hc" id="([^"]+)">(.*?)</article>', html, re.S)
    if sorted(i for i, _ in cards) != sorted(want_ids):
        bad('9 page', '%s: %s — cards %d, the calculation %d' % (code, slug, len(cards), len(want_ids)))
    ix = sec.frames_of(slug)
    slots = 10 if ix else 7
    for cid, card in cards:
        n = len(re.findall(r'<(?:div|p|h3|h4|ul) class="(?:hc-frame|hc-line|hc-cap|hc-name|hc-top|hc-nums|hc-def|hc-yes|'
                           r'hc-hear|hc-lead|hc-x)[" ]', card))
        if n != slots:
            bad('9 page', '%s: %s — card %s has %d places, %d expected' % (code, slug, cid, n, slots))
    # рамки — только у связки с петлями при адресе роликов
    csp = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]*)"', html).group(1)
    if not ix:
        if 'hc-frame' in html or 'media-src' in csp:
            bad('9 page', '%s: %s — frames or a media source, and the page has no loops' % (code, slug))
        return
    base = P.clips_base(sec.clips, ix)
    origin = re.match(r'https?://[^/]+', sec.clips).group(0)
    if 'media-src %s' % origin not in csp or origin not in re.search(r'img-src ([^;]*)', csp).group(1):
        bad('9 page', '%s: %s — the policy does not allow %s: %s' % (code, slug, origin, csp))
    if '<div class="hc-grid loops%s">' % (' one' if P.unnamed(ix) else '') not in html:
        bad('9 page', '%s: %s — the grid of a page with loops is not marked «loops»%s' % (
            code, slug, ' «one»' if P.unnamed(ix) else ''))
    if P.unnamed(ix) and re.search(r'<p class="hc-cap">[^<]', html.replace('<p class="hc-cap"></p>', '')):
        bad('9 page', '%s: %s — the only stance has no name, and a card names it' % (code, slug))
    for cid, card in cards:
        key = cid.split('-', 1)[1]
        hit = ix['hits'].get(key) or {}
        frame = re.search(r'<div class="hc-frame([^"]*)">(.*?)</div><div class="hc-line">', card, re.S)
        if not frame:
            bad('9 page', '%s: %s — card %s has no frame' % (code, slug, cid))
            continue
        vids = re.findall(r'<video[^>]* data-len="([^"]+)" data-hits="([^"]*)">(.*?)</video>', frame.group(2), re.S)
        if hit.get('loops'):
            want = [(P.secs(lp['len']), ' '.join(P.secs(x) for x in lp['hits']),
                     [(base + ix['files'][k].replace('{file}', lp['file']), t) for k, t in P.SOURCES]) for lp in hit['loops']]
            got = [(ln, hs, [(s, htmllib.unescape(t)) for s, t in re.findall(r'<source src="([^"]+)" type="([^"]+)">', srcs)])
                   for ln, hs, srcs in vids]
            if got != want:
                bad('9 page', '%s: %s — %s: loops %s, the set %s' % (code, slug, cid, got, want))
        elif hit.get('silent'):
            s = hit['silent']
            still = re.search(r'<img src="([^"]+)"', frame.group(2))
            if vids or (s.get('still') and (not still or still.group(1) != base + s['still'])) or \
                    htmllib.escape(sec.w(code, 'silent')) not in frame.group(2):
                bad('9 page', '%s: %s — %s: no motion of its own, and the frame is not the still with the note' % (code, slug, cid))
        elif vids or 'none' not in frame.group(1):
            bad('9 page', '%s: %s — %s is not in the set, and its frame is not empty' % (code, slug, cid))


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
