# -*- coding: utf-8 -*-
"""Проверка раздела «Уникальные предметы»: собранные страницы всех языков — против источников, из которых раздел собран.

    python -I -X utf8 work/site/tools/uniques/check.py <проект> <сборка>      <сборка> — site/ или папка пробной сборки

Проверка не читает data-<версия>.json: способ получения каждого предмета она выводит сама — из таблицы вики, каталога
игры и файла баз, а строки свойств берёт прямо из poe2db.json. Что сверяется на странице каждого языка:
  каждый предмет вики, который есть в игре, стоит на странице ровно один раз и в своей таблице — под названием, как его
  пишет игра (src/uniques/game-names.json); уникальный игры, которого в вики нет, — в таблице источников;
  предмет босса — не в таблице сферы; предмет на базе, что белой не падает, — не в таблице сферы;
  строки «Даёт» вместе со свойствами базы слева — ровно строки карточки poe2db на этом языке (без служебных);
  название — как пишет игра на этом языке (нет его в файле названий — как на карточке); база — с карточки poe2db, если
  та называет другую, чем вики; имя базы, которую игра зовёт несколькими (basesOther слоя языка), — то, что на карточке poe2db
  этого языка; подпись «уровень предмета от N» — там и только там, где уровень вики выше уровня базы;
  у каждой картинки и у каждой ссылки на босса есть файл в сборке;
  под заголовком стоит одна строка «N предметов · игра X.Y.Z»: число — по источникам, версия игры — та, по данным
  которой раздел собран (src/uniques/current.txt, первые три числа), словами этого языка.
Ключ --plant <имя> портит страницу в памяти (swap — две строки свойств меняются предметами, way — предмет босса
переносится в таблицу сферы, game — из строки под заголовком убирается версия игры, base — база зовётся другим её именем)
и ждёт, что проверка это поймает."""
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
OUT = Path(sys.argv[2]).resolve()
SRC = ROOT / 'work' / 'site' / 'src' / 'uniques'
sys.path.insert(0, str(Path(__file__).resolve().parent))
import data as source  # noqa: E402  читает те же файлы-источники; data-<версия>.json здесь не открывается

LANGS = source.LANGS
JOINS = {}                       # разрывы строк внутри свойства: тот же разбор, что у data.py
BASE_OWN = {}                    # строки самой базы по карточкам poe2db: {база: {язык: строки}}
BASE_NAMES = {}                  # базы, которые игра зовёт несколькими именами: {язык: {база: {имя}}}
SOURCE_GLUE = []                 # склейки слов в самом тексте карточки poe2db: называются в конце, расхождением не считаются
DIRS = {lang: ('' if lang == 'en' else lang + '/') for lang in LANGS}


def text_of(fragment):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', '', fragment))).strip()


def expected():
    """{slug: {en, way, need, page}} — по вики, названиям игры, каталогу и файлу баз; плюс карточки poe2db."""
    game = source.Game()
    BASE_NAMES.update({lang: {en: {layer['bases'][en], *more} for en, more in (layer.get('basesOther') or {}).items()}
                       for lang, layer in game.layer.items()})
    _, wiki = source.read_wiki()
    wiki_bases = source.read_wiki_bases()
    names = source.Names(json.loads((SRC / 'sources.json').read_text(encoding='utf-8')).get('wiki_names') or {})
    fetched = json.loads((SRC / 'poe2db.json').read_text(encoding='utf-8'))
    cards = {lang: {c['page']: c for c in fetched['langs'][lang]} for lang in LANGS}
    page_of = {c['name']: c['page'] for c in fetched['langs']['en']}
    by_plain = {}
    for lang in LANGS:
        for page in cards[lang]:
            by_plain.setdefault(source.plain(page), page)
    pictures = [ROOT / 'planner' / 'static' / 'icons', SRC / 'orig', SRC / 'pics']
    drawn = lambda icon: bool(icon) and any((d / (icon + '.webp')).is_file() for d in pictures)

    def picture(english, card):
        icon = (game.uniques.get(english) or {}).get('icon') or ''
        if not icon and card and card.get('art'):
            icon = 'uniq-' + card['art'].rsplit('/', 1)[-1].lower()
        return drawn(icon)

    want = {}
    for row in wiki:
        english = names.of(row['en']) if row['live'] else None
        if not english or source.slug(english) in want:
            continue                                            # убран, не в игре или уже стоит
        page = page_of.get(english) or page_of.get(row['en']) or by_plain.get(source.plain(english)) or by_plain.get(source.plain(row['en']))
        same = [r for r in wiki if r['live'] and r['en'] == row['en']]
        en_card = cards['en'].get(page) if page else None
        pick = row
        if len({r['tail'] for r in same}) > 1 and en_card:
            pick = next((r for r in same if (game.base(r['tail'], wiki_bases) or {}).get('en') == en_card['base']), row)
        base = game.base(pick['tail'], wiki_bases)
        if base is None and en_card and en_card.get('base'):
            base = game.base('?:' + en_card['base'], wiki_bases)   # базы вики в игре нет — база с карточки
        base = game.said_base(english, wiki_bases) or base         # база, которую называет сама игра, главнее
        known = page is not None and any(page in cards[lang] for lang in LANGS)
        if base is None or (not known and not picture(english, en_card)):
            continue                                            # о предмете известно одно название — на странице его нет
        way = 'source' if pick['restricted'] else 'orb' if base['white'] else 'drop'
        need = pick['level'] if way == 'orb' and pick['level'] and pick['level'] > base['level'] else None
        want[source.slug(english)] = {'en': english, 'way': way, 'need': need, 'page': page, 'base': base['en']}
    # уникальные игры, которых в вики нет ни одной строкой: откуда — неизвестно, место им — в таблице источников
    for english in names.unlisted(wiki):
        page = page_of.get(english) or by_plain.get(source.plain(english)) or by_plain.get(source.plain(names.known[english]['text']))
        known = page is not None and any(page in cards[lang] for lang in LANGS)
        if source.slug(english) in want or (not known and not picture(english, cards['en'].get(page) if page else None)):
            continue
        card = cards['en'].get(page) if page else None
        want[source.slug(english)] = {'en': english, 'way': 'source', 'need': None, 'page': page,
                                      'base': (card or {}).get('base') or game.unique_base(english)}
    return want, cards, names


def rows_of(page):
    """Строки страницы: {slug: {table, name, english, base, lines, base_own, notes}} и повторы. base — имя базы: у таблиц белых
    предметов — в клетке слева, у таблицы источников — подписью под предметом."""
    found, twice = {}, []
    for table, way in (('t-orb', 'orb'), ('t-drop', 'drop'), ('t-src', 'source')):
        m = re.search(r'<table[^>]*id="%s">(.*?)</table>' % table, page, re.S)
        if not m:
            raise SystemExit('на странице нет таблицы %s' % table)
        for body in re.findall(r'<tbody[^>]*>(.*?)</tbody>', m.group(1), re.S):
            own = [text_of(x) for x in re.findall(r'<span class="uq-own">(.*?)</span>(?=<span class="uq-own">|</span>)', body, re.S)]
            white = re.search(r'<span class="uq-bn"><span class="map-name">(.*?)</span>', body, re.S)
            for slug, row in re.findall(r'<tr data-u="([^"]+)"[^>]*>(.*?)</tr>', body, re.S):
                item = re.search(r'<td class="c-item">(.*?)</td>', row, re.S).group(1)
                gives = re.search(r'<td class="c-gives">(.*?)</td>', row, re.S).group(1)
                name = re.search(r'<span class="map-name">(.*?)</span>', item, re.S)
                english = re.search(r'<span class="map-en"[^>]*>(.*?)</span>', item, re.S)
                base = white or re.search(r'<span class="uq-note">(.*?)</span>', item, re.S)
                lines = [(text_of(x), 'uq-gap' in cls) for cls, x in re.findall(r'<span class="(st[^"]*)">(.*?)</span>(?=<span class="st|$)', gives, re.S)]
                if slug in found:
                    twice.append(slug)
                found[slug] = {'way': way, 'name': text_of(name.group(1)), 'english': text_of(english.group(1)) if english else '',
                               'base': text_of(base.group(1)) if base else '',
                               'lines': [t for t, gap in lines if not gap], 'states': [t for t, gap in lines if gap], 'own': own,
                               'need': re.findall(r'<span class="uq-need">(.*?)</span>', item, re.S)}
    return found, twice


def check_lang(lang, want, cards, words, plant, game, names):
    path = OUT / DIRS[lang] / 'uniques' / 'index.html'
    if not path.is_file():
        return ['%s: нет страницы %s' % (lang, path)], 0
    page = path.read_text(encoding='utf-8')
    if plant == 'game':
        page = re.sub(r'(<p class="boss-meta">[^<]*?) · [^<·]*(</p>)', r'\1\2', page, count=1)
    if plant == 'swap':
        cells = re.findall(r'<td class="c-gives">(?:<span class="st">[^<]*</span>)+</td>', page)
        a, b = cells[0], next(c for c in cells if c != cells[0])
        page = page.replace(a, '\x00', 1).replace(b, a, 1).replace('\x00', b, 1)
    if plant == 'way':
        row = re.search(r'<tbody id="s-[^"]+">\s*(<tr data-u="[^"]+".*?</tr>)', page, re.S).group(1)
        moved = re.sub(r'<td class="c-from"[^>]*>.*?</td>', '', row, flags=re.S)
        page = page.replace(row, '', 1)
        page = re.sub(r'(<table[^>]*id="t-orb">.*?<tbody[^>]*>)(.*?)(</tbody>)', lambda m: m.group(1) + m.group(2) + moved + m.group(3), page, count=1, flags=re.S)
    several = BASE_NAMES.get(lang) or {}
    if plant == 'base':
        for names_ in several.values():
            a, b = sorted(names_)[:2]
            page = page.replace('>%s<' % html.escape(a), '>\x00<').replace('>%s<' % html.escape(b), '>%s<' % html.escape(a)).replace('\x00', html.escape(b))
    found, twice = rows_of(page)
    bad = ['%s: «%s» стоит на странице дважды' % (lang, s) for s in twice]
    bad += ['%s: нет на странице: %s' % (lang, want[s]['en']) for s in sorted(set(want) - set(found))]
    bad += ['%s: лишний на странице: %s' % (lang, s) for s in sorted(set(found) - set(want))]
    # строка под заголовком: сколько предметов на странице и по данным какой версии игры она собрана — читатель после
    # новой версии игры должен видеть, что данные прежние (так же стоит в «Боссах» и «Жидких эмоциях»)
    metas = [text_of(m) for m in re.findall(r'<p class="boss-meta">(.*?)</p>', page, re.S)]
    said = words['game'].replace('{game}', game)
    if len(metas) != 1:
        bad.append('%s: строк под заголовком %d, а должна быть одна' % (lang, len(metas)))
    else:
        if said not in metas[0]:
            bad.append('%s: в строке под заголовком нет версии игры «%s»: «%s»' % (lang, said, metas[0]))
        if re.sub(r'\D', '', metas[0].replace(said, '')) != str(len(want)):
            bad.append('%s: в строке под заголовком не число предметов по источникам (%d): «%s»' % (lang, len(want), metas[0]))
    need_word = words['need_level'].split('{n}')[0].strip()
    lines_checked = 0
    in_source = SOURCE_GLUE
    for slug, row in found.items():
        exp = want.get(slug)
        if not exp:
            continue
        if row['way'] != exp['way']:
            bad.append('%s: «%s» в таблице %s, а по источникам — %s' % (lang, exp['en'], row['way'], exp['way']))
        card = cards[lang].get(exp['page']) if exp['page'] else None
        if card:
            said = text_of(names.local(lang, exp['en']) or card['name'])      # пробелы — как их читает text_of
            if lang != 'en' and row['name'] != said:
                bad.append('%s: «%s» назван «%s», а в игре — «%s»' % (lang, exp['en'], row['name'], said))
            # база с несколькими именами: какое стоит на самом предмете, говорит его карточка
            if card.get('base') in several.get(exp['base'], ()) and row['base'] != text_of(card['base']):
                bad.append('%s: «%s»: база названа «%s», а на предмете — «%s»' % (lang, exp['en'], row['base'], card['base']))
            # строки карточки — тем же разбором, что и у data.py: служебные не берутся, повтор показан один раз,
            # свойство в две строки делится по английской карточке, отметка «Осквернено» — последняя строка
            en_card = cards['en'].get(exp['page'])
            base_own, own_lines, _ = source.split_lines(card, en_card, '' if lang in ('ja', 'th') else ' ', JOINS.get(exp['page'], ()))
            if exp['base'] and en_card.get('base') != exp['base']:
                # карточка называет другую базу, чем вики: строки базы — с карточки предмета на базе вики
                base_own = (BASE_OWN.get(exp['base']) or {}).get(lang, [])
            real = base_own + own_lines
            shown = (row['own'] if row['way'] == 'orb' else []) + row['lines']
            # строчная буква, за ней сразу заглавная и снова строчная: две строки карточки склеились в одну. Если же
            # строка слово в слово равна строке карточки, склейка — в самом тексте источника (poe2db ставит слово-подсказку
            # без пробела: «свирепости<span>Rage</span>»): браузер покажет её так же, разбор ни при чём — она называется
            # отдельно и расхождением не считается
            raw = {text_of(x) for x in card['lines']} | {text_of(x) for x, _ in card['implicit']}
            glued = [x for x in shown if re.search(r'[a-zа-яё][A-ZА-ЯЁ][a-zа-яё]', x)]
            if lang in ('ru', 'en', 'de', 'es', 'fr', 'pt'):
                for x in glued:
                    if x in raw:
                        in_source.append('%s: «%s»: %s' % (lang, exp['en'], x[:80]))
                    else:
                        bad.append('%s: «%s»: слова склеены: %s' % (lang, exp['en'], x[:80]))
                        break
            if sorted(shown) != sorted(real):
                bad.append('%s: «%s»: строки страницы не равны карточке (%d против %d): %s' % (
                    lang, exp['en'], len(shown), len(real), sorted(set(shown) ^ set(real))[:2]))
            lines_checked += len(real)
            if not real and not row['states']:
                bad.append('%s: «%s»: строк нет и состояние не названо' % (lang, exp['en']))
        elif lang != 'en' and names.local(lang, exp['en']) and row['name'] != names.local(lang, exp['en']):
            bad.append('%s: «%s» назван «%s», а в игре — «%s»' % (lang, exp['en'], row['name'], names.local(lang, exp['en'])))
        if not card and (row['lines'] or not row['states']):
            bad.append('%s: «%s»: карточки нет, а на странице %d строк свойств' % (lang, exp['en'], len(row['lines'])))
        if row['english'] and row['english'] != exp['en']:
            bad.append('%s: «%s»: английское название на странице — «%s»' % (lang, exp['en'], row['english']))
        has_need = any(need_word and need_word in text_of(n) for n in row['need']) if row['way'] == 'orb' else False
        if exp['need'] and not any(str(exp['need']) in text_of(n) for n in row['need']):
            bad.append('%s: «%s»: нет подписи «уровень предмета от %d»' % (lang, exp['en'], exp['need']))
        if not exp['need'] and has_need:
            bad.append('%s: «%s»: лишняя подпись про уровень предмета' % (lang, exp['en']))
    for name in set(re.findall(r'assets/uniq/([^"]+\.webp)', page)):
        if not (OUT / 'assets' / 'uniq' / name).is_file():
            bad.append('%s: нет картинки assets/uniq/%s' % (lang, name))
    for boss in set(re.findall(r'href="\.\./bosses/([^"/]+)/"', page)):
        if not (OUT / DIRS[lang] / 'bosses' / boss / 'index.html').is_file() and not (ROOT / 'site' / DIRS[lang] / 'bosses' / boss / 'index.html').is_file():
            bad.append('%s: ссылка на страницу босса %s ведёт в никуда' % (lang, boss))
    if re.search(r'\{[a-z_]+\}', re.sub(r'<script.*?</script>', '', page, flags=re.S).replace('{n}', '')):
        bad.append('%s: на странице осталось незаполненное место {…}' % lang)
    return bad, lines_checked


def main():
    plant = sys.argv[sys.argv.index('--plant') + 1] if '--plant' in sys.argv else ''
    want, cards, names = expected()
    JOINS.update(source.continuations(cards))
    BASE_OWN.update(source.own_lines_of_bases(cards, JOINS))
    # версия игры, по данным которой собран раздел: первые три числа версии данных (0.5.5.10 → 0.5.5)
    game = '.'.join((SRC / 'current.txt').read_text(encoding='utf-8').strip().split('.')[:3])
    bad, total = [], 0
    for lang in LANGS:
        words_path = SRC / ('words.%s.json' % lang)
        words = json.loads((words_path if words_path.is_file() else SRC / 'words.en.json').read_text(encoding='utf-8'))['words']
        problems, n = check_lang(lang, want, cards, words, plant, game, names)
        bad += problems
        total += n
    ways = {w: sum(v['way'] == w for v in want.values()) for w in ('orb', 'drop', 'source')}
    print('предметов по источникам %d: сферой %d, только готовыми %d, с боссов и из механик %d; языков %d; сверено строк свойств %d'
          % (len(want), ways['orb'], ways['drop'], ways['source'], len(LANGS), total))
    if plant:
        if bad:
            print('подложенная ошибка «%s» поймана: %d замечаний, первое — %s' % (plant, len(bad), bad[0]))
            return
        raise SystemExit('подложенная ошибка «%s» НЕ поймана' % plant)
    for line in bad[:40]:
        print('  ! ' + line)
    for line in sorted(set(SOURCE_GLUE)):
        print('  · в тексте источника слова без пробела (так показывает и poe2db): ' + line)
    if bad:
        raise SystemExit('%d расхождений' % len(bad))
    print('раздел сходится с источниками')


if __name__ == '__main__':
    main()
