# -*- coding: utf-8 -*-
"""Проверка раздела «Боссы» одной командой — по собранным страницам (пробная сборка или site/), без браузера.

    python -X utf8 work/site/tools/bosses/check.py <проект> <папка сборки> [--boss-pics <папка>]
    (--boss-pics — та же папка картинок, что у пробной сборки: build_site.py … --trial … --boss-pics <папка>)

Что проверяется:
  1. все страницы всех языков на месте: список, страница каждого босса со страницей, «Ролики»; у страницы свой язык
     в <html lang>, свой заголовок вкладки и описание, ссылки на ту же страницу на других языках;
  2. нет слов чужого языка: на нерусских страницах — кириллицы, на русской, японской, корейской, тайской — латинских
     слов (кроме английского имени босса, помеченного lang="en", названий из файлов игры, какими их пишет клиент этого
     языка, и PoE2 Runbook, Path of Exile, YouTube, Twitch, тиров карт T1–T16); на неанглийских — английских слов
     раздела там, где у языка свои;
  3. ссылки списка ведут на страницы, и у каждого босса со страницей есть строка-ссылка;
  4. числа страницы равны расчёту: число таблицы (и все уровни в data-v) — наибольший удар из сохранённого расчёта,
     посчитанный здесь заново (сопротивления 0% в кампании и 75% в конце игры, серия — число ударов, урон во времени —
     в секунду), по правилам записи чисел языка;
  5. страница без скрипта не пустая: таблица ударов с числами и карточки — в HTML, список боссов — в HTML;
  6. каждый кусок умений босса с признаком урона — на странице (счёт расчёта, calc.py);
  7. страница «Карты» (если есть maps-<версия>.json): у каждого босса карт расчёта — строка-ссылка; биомы строки —
     биомы её карт в таблице игры (work/bestiary/biomes, если она есть в проекте); на странице биома — столько строк,
     сколько карт этого биома; число под заголовком — число строк страницы; у страницы босса карт одна строка «Биомы»
     — биомы его карт по таблице игры («нет» — у карт без биома, «нет на атласе» — без карты на атласе); ссылки карт
     со страницы босса ведут на строки страницы «Карты», где этот босс есть;
  8. картинки боссов (src/bosses/pics или --boss-pics): у босса с картинкой — она в рамке его страницы (у пары — обе),
     в его строке списка и перед его именем в каждой строке «Карт» и страниц биомов; alt — имя (части) на языке
     страницы; файл в сборке есть и нужного размера (360×360 — рамка, 112×112 — строки). У босса без картинки — рамка
     с приглашением прислать кадр, пустая миниатюра, в строках «Карт» — пустая рамка на месте картинки (нет картинок
     у раздела совсем — имя, как прежде).
Выход: 0 — всё сходится; иначе перечень расхождений (не больше 40 на вид)."""
import html as htmllib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pages as P  # noqa: E402  (правила записи чисел — те же, что у сборки: GROUP, DECIMAL, fmt_int)

ALLOWED_LATIN = {'poe2', 'runbook', 'path', 'of', 'exile', 'youtube', 'twitch', 'grinding', 'gear', 'games'}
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
    langs = [{'code': c, 'dir': '' if c == 'en' else c + '/'} for c in
             sorted((p.stem for p in (project / 'planner' / 'lang').glob('*.json') if p.stem != 'raw'),
                    key=lambda c: ({'en': 0, 'ru': 1}.get(c, 2), c))]
    sec = P.Section(project, [dict(l, name=l['code']) for l in langs], pics=pics)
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
        expect = ['index.html', 'clips/index.html'] + ['%s/index.html' % s for s, b in sec.bosses.items() if b['page']]
        if sec.maps:
            expect += ['maps/index.html'] + ['maps/%s/index.html' % bm['slug'] for bm in sec.maps['biomes']]
        own_words = (sec.words.get(code) or {}).get('words') or {}
        for rel in expect:
            path = base / rel
            if not path.is_file():
                bad('1 pages', '%s: no %s' % (code, path.relative_to(out)))
                continue
            html = path.read_text(encoding='utf-8')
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
            # 5. без скрипта не пусто; 4. числа
            if rel.endswith('index.html') and '/' in rel and not rel.startswith(('clips', 'maps/', 'maps\\')):
                slug = rel.split('/')[0]
                rows = re.findall(r'<tr><td class="c-name"><a href="#atk-([^"]+)">.*?<td class="c-num">(.*?)</td>', html, re.S)
                if not rows:
                    bad('5 no script', '%s: %s — no attack rows in the HTML' % (code, rel))
                if '<article class="atk"' not in html:
                    bad('5 no script', '%s: %s — no attack cards in the HTML' % (code, rel))
                checked_numbers += check_numbers(sec, code, slug, rows, bad)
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
            # карты биома в таблице игры среди карт страницы (башни по биомам — одна строка: у каждой зоны свой биом)
            codes = {c for r in sec.maps['maps'] if r['kind'] != 'offatlas' for c in r['codes']}
            in_table = sum(1 for c in codes if bm['id'] in table.get(c, []))
            if in_table != want:
                bad('7 maps', '%s: biome %s — %d rows in the data, %d maps in the game table' % (code, bm['id'], want, in_table))
        if len(brows) != want:
            bad('7 maps', '%s: biome %s — %d rows on the page, %d maps' % (code, bm['id'], len(brows), want))
        for rid in brows:
            if rid not in rows_of or bm['id'] not in rows_of[rid]['biomes']:
                bad('7 maps', '%s: biome %s — row %s is not of this biome' % (code, bm['id'], rid))
    # страницы боссов карт: две строки биомов и ссылки карт
    label_bio = sec.w(code, 'r_biomes')
    for slug, b in sec.bosses.items():
        if b['section'] != 'maps' or not b['page']:
            continue
        path = base / slug / 'index.html'
        if not path.is_file():
            continue
        html = path.read_text(encoding='utf-8')
        dl = re.search(r'<dl class="facts boss-bio">(.*?)</dl>', html, re.S)
        if not dl:
            bad('7 maps', '%s: %s — no row «%s»' % (code, slug, label_bio))
            continue
        got = [(htmllib.unescape(k), htmllib.unescape(v)) for k, v in
               re.findall(r'<dt class="k">([^<]*)</dt><dd class="v">([^<]*)</dd>', dl.group(1))]
        if [k for k, _ in got] != [label_bio]:
            bad('7 maps', '%s: %s — rows %s, one row «%s» expected' % (code, slug, [k for k, _ in got], label_bio))
            continue
        value = got[0][1]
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
        elif shot.group(1) or 'class="clip-none"' not in shot.group(2) or 'class="clip-send"' not in shot.group(2):
            bad('8 pictures', '%s: %s — no picture, and the frame does not invite a shot' % (code, slug))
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


def check_numbers(sec, code, slug, rows, bad):
    """Число таблицы и все уровни в data-v — против расчёта, посчитанного здесь заново."""
    b = sec.bosses[slug]
    res = 75 if b['section'] in ('pinnacle', 'maps') else 0
    levels = [str(v[0]) for v in sec.variants(code, slug, b)]
    attacks = {a['key']: a for a in b['attacks']}
    n = 0
    for key, cell in rows:
        a = attacks.get(key)
        if not a:
            bad('4 numbers', '%s: %s — a row «%s» the calculation does not have' % (code, slug, key))
            continue
        shown = re.search(r'<b class="num"(?: data-v="([^"]+)")?>([^<]+)</b>', cell)
        values = shown.group(1).split('|') if shown.group(1) else [shown.group(2)] * len(levels)
        for L, got in zip(levels, values):
            e = a['levels'][L]
            one = sum(hi * (1 if t == 'physical' else 1 - res / 100.0) for t, (lo, hi) in e['types'].items())
            if e['how'] == 'dot' or e['how'] == 'beam':
                want = one
            elif a.get('hits', 1) > 1:
                want = one * a['hits']
            else:
                want = one
            if got != P.fmt_int(want, code):
                bad('4 numbers', '%s: %s %s level %s — page %s, calculation %s' % (code, slug, key, L, got, P.fmt_int(want, code)))
            n += 1
        if shown.group(2) != values[-1]:
            bad('4 numbers', '%s: %s %s — shown %s is not the worst level %s' % (code, slug, key, shown.group(2), values[-1]))
    return n


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
