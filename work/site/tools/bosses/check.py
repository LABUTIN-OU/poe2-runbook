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
  3. ссылки списка ведут на страницы, и у каждого босса со страницей есть карточка-ссылка, у босса без страницы — карточка
     без ссылки;
  4. числа страницы равны расчёту: каждое число карточки (и все уровни в data-v) — под своей подписью (удар, крит, в
     центре, у края, один удар, серия, в секунду, за попадание, за удар серии, части) — из сохранённого расчёта,
     посчитанное здесь заново (сопротивления 0% в кампании и 75% в конце игры, у боя с выбором уровня — 75% с уровня
     первой карты; крит — бонус расчёта, серия — число ударов), по правилам записи чисел языка; значки типов урона у
     чисел — по расчёту, больший первым; число строки на каждом уровне — самого больного из кусков удара, которые читаются
     одинаково; вторая строка (куски другого вида) — только там, где она больнее первой; ни на одном уровне карточка не
     прячет кусок, который герою страницы или герою с 75% сопротивления больше чем на десятую больнее показанного
     (hides; те же типы урона, а число не больше показанного — не спрятан); карточки — по убыванию опасности, у карточки из двух строк — по той, что больнее (у пары боссов и у
     босса с напарником — у каждого своих); у числа «в секунду» сказано, откуда уйти: защиты от него не спасают; «≈» и «Измерено по
     записям боёв» — у каждого измеренного числа (measured) и ни у одного другого, а дали записи границы — на карточке обе;
  5. страница без скрипта не пустая: карточки ударов с числами — в HTML, список боссов — в HTML;
  6. каждый кусок умений босса с признаком урона — на странице (счёт расчёта, calc.py), и каждый удар помощника, которого
     ставит сцена боя (manual.json, scene), и напарника (partners) — на странице каждого своего босса, как и урон, измеренный по
     записям боёв (measured); у каждого запуска ручного слоя (launched) есть босс, у которого он стоит рядом со своим ударом, а
     движение (moves) у каждого своего босса стоит в одной карточке с ударом, который ему отдан;
  7. карточки списка боссов и «Карт»: в каждой все места, по порядку и под своими подписями; типы урона — всех ударов босса,
     сильнейший удар — то же число, что на карточке этого удара на странице босса, и того же цвета (у карты — по всем её
     боссам); сопротивления, уровень, место и слова для поиска — по расчёту; «Герой» у заголовка раздела — тот, для кого
     удары посчитаны. Страница «Карты» (если есть maps-<версия>.json): карточка у каждой карты, у каждого босса карт расчёта —
     ссылка; биомы карточки (рисунок и слово) — биомы её карт в таблице игры (work/bestiary/biomes, если она есть в проекте;
     биом замка — под именем обычного биома, `same` записи maps-<версия>.json; биом карты, которую ставит на атлас задание,
     — из ручного слоя, `placed` → `biomes`), и каждый — ссылка на страницу своего биома,
     в карточке и на странице босса; там он — рисунок с названием в подсказке, слово под рисунком — только в отборе; на
     странице биома — те же карточки (сам он в них ведёт туда же, куда вся карточка), столько, сколько карт этого биома; отбор над картами — все биомы ссылками; число под заголовком — число карточек страницы; у
     страницы босса карт одна строка «Биомы» — биомы его карт по таблице игры («нет» — у карт без биома, «нет на атласе» —
     без карты на атласе); ссылки карт со страницы босса ведут на карточки страницы «Карты», где этот босс есть;
  8. картинки боссов (src/bosses/pics или --boss-pics): у босса с картинкой — она в рамке его страницы (у пары — обе), в
     рамке его карточки в списке и в рамке каждой его карты на «Картах» и страницах биомов, в строке «Версии»; alt — имя
     (части) на языке страницы; файл в сборке есть и нужного размера (360×360 — рамки, 112×112 — «Версии»). У босса без
     картинки — рамка «Кадра пока нет» без ссылки, в строке «Версии» — пустая рамка на месте картинки; у карты без босса —
     слова об этом. Рисунки биомов — файл каждого на месте, 120×120;
  9. страница босса — форма макета 3: строка «Версии» — все страницы этого босса (src/bosses/clips/bundles.json),
     открытая — среди них с отметкой, порядок на всех один, одинаковых строк нет, место под строки имени у всех одно
     (.boss-room — строки остальных версий); версия одна — ни строки, ни места; «Сопротивления» — сопротивления
     босса из расчёта («нет» — их нет); у каждого удара — карточка (с числом —
     в «Ударах», без числа — в «Других приёмах»), в каждой карточке все места; бьют двое — удар стоит под именем того, чей
     он (пара боссов, босс с напарником), приём напарника без числа — тоже под его именем; рамки — только у связки с index.json при
     адресе роликов: у петли — <video> на каждую стойку с двумя источниками (AV1, потом H.264) по адресу набора, длина и
     попадания — из index.json; у удара без своего движения — кадр набора и пояснение; у страницы с рамками в политике —
     источник роликов; без петель — ни рамки, ни источника;
 10. раздел полон (если таблицы игры этой версии есть: work/bestiary/gamedata/<версия> и work/dat/<версия>): каждый босс
     списка calc.py есть в сохранённом расчёте, и каждый монстр с полосой здоровья босса и каждая зона с боссом из файлов
     игры — либо в расчёте, либо названы в ручном слое с причиной (calc.unlisted).
Выход: 0 — всё сходится; иначе перечень расхождений (не больше 40 на вид)."""
import html as htmllib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from biomes import with_quests  # noqa: E402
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
    check_scene(project, sec, bad)
    check_launched(project, sec, bad)
    check_moves(project, sec, bad)
    check_measured(project, sec, bad)
    check_whole(project, sec, bad)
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
        told = {}                                           # {босс: что его карточка обязана повторить с его страницы}
        code = lang['code']
        base = out / lang['dir'] / 'bosses'
        expect = ['index.html'] + ['%s/index.html' % s for s, b in sec.bosses.items() if b['page']]
        # страницы «Ролики» нет: ни адреса, ни её скриптов
        for gone in [base / 'clips' / 'index.html', out / 'assets' / 'clips.js', out / 'assets' / ('bosses-%s.js' % code)]:
            if gone.is_file():
                bad('1 pages', '%s: %s — the clips page is taken away, the file is still there' % (code, gone.relative_to(out)))
        if sec.maps:
            expect += ['maps/index.html'] + ['maps/%s/index.html' % bm['slug'] for bm in sec.maps['biomes']]
        # адрес босса, который стал фазой другого, ведёт на страницу того, к этой фазе
        for old, (to, n) in sec.moved().items():
            path = base / old / 'index.html'
            page = path.read_text(encoding='utf-8') if path.is_file() else ''
            url = '../%s/%s' % (to, '#phase-%d' % (n + 1) if n is not None else '')
            target = (base / to / 'index.html').read_text(encoding='utf-8') if (base / to / 'index.html').is_file() else ''
            if '<meta http-equiv="refresh" content="0; url=%s">' % url not in page or '<a href="%s">' % url not in page:
                bad('1 pages', '%s: the former address %s/ does not lead to %s' % (code, old, url))
            elif n is not None and ' id="phase-%d"' % (n + 1) not in target:
                bad('1 pages', '%s: the former address %s/ leads to a phase the page %s/ does not have' % (code, old, to))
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
                if not any(lines for _key, lines in cards):
                    bad('5 no script', '%s: %s — no attack cards with numbers in the HTML' % (code, rel))
                checked_numbers += check_numbers(sec, code, slug, cards, bad)
                told[slug] = worst_of(cards)
                check_page(sec, code, slug, html, bad)
        check_cards(project, sec, code, base, told, bad)
        check_pics(sec, code, base, out, bad)
    for kind in sorted(problems):
        print('%s: %d' % (kind, len(problems[kind])))
        for p in problems[kind][:40]:
            print('  ' + p)
    pages_n = sum(1 for _ in out.glob('**/bosses/**/index.html'))
    print('section «Боссы»: %d pages in %d languages, %d numbers compared with the calculation — %s' % (
        pages_n, len(langs), checked_numbers, 'all right' if not problems else '%d problem(s)' % sum(map(len, problems.values()))))
    return 1 if problems else 0


def check_scene(project, sec, bad):
    """6. Удар помощника, которого ставит сцена боя, и удар напарника есть у каждого босса своей записи. Нет — таблицы новой
    версии его не знают (calc.py пишет LOST): посмотреть бой заново, а не остаться без удара молча."""
    manual = json.loads((project / 'work' / 'site' / 'src' / 'bosses' / 'manual.json').read_text(encoding='utf-8'))
    of = {}
    for slug, b in sec.bosses.items():
        for mid in b['ids']:
            of.setdefault(mid, []).append((slug, b))        # один монстр — и на вершине, и на картах: страниц две
    for kind, x in [(kind, x) for kind in ('scene', 'partners') for x in manual.get(kind) or ()]:
        for mid in x['ids']:
            for slug, b in of.get(mid) or [(mid, {'attacks': [], 'others': []})]:
                for h in x['hits']:
                    if not any(a['name'] == h['name'] and set(h['pieces']) <= set(a.get('pieces') or ())
                               and a.get('mate') == (x['who'] if kind == 'partners' else None) for a in b['attacks'] + b['others']):
                        bad('6 pieces', '%s: the hit %s of %s (manual.json, %s) is on no page — LOST in the output of calc.py' % (
                            slug, h['name'], x['who'], kind))


def check_launched(project, sec, bad):
    """6. Запуск, который ручной слой отдаёт удару (launched), есть хотя бы у одного босса вместе с этим ударом. Нет — игра
    переименовала умения: снаряд без своего урона снова встал бы отдельной карточкой, а перезарядка пропала бы."""
    manual = json.loads((project / 'work' / 'site' / 'src' / 'bosses' / 'manual.json').read_text(encoding='utf-8'))
    have = [{p for a in b['attacks'] + b['others'] for p in a.get('pieces') or ()} for b in sec.bosses.values()]
    for x in manual.get('launched') or ():
        for start in x['by']:
            if not any({x['hit'], start} <= ids for ids in have):
                bad('6 pieces', '%s <- %s (manual.json, launched): no boss has both — LOST in the output of calc.py' % (x['hit'], start))


def check_moves(project, sec, bad):
    """6. Движение, о котором говорит ручной слой (moves), есть у каждого босса своей записи, и удар, который ему отдан, стоит с ним в
    одной карточке. Нет — игра переименовала умения (calc.py пишет LOST): удар снова ушёл бы в чужую карточку, а число движения, чей
    удар не найден, сменилось бы меньшим молча."""
    manual = json.loads((project / 'work' / 'site' / 'src' / 'bosses' / 'manual.json').read_text(encoding='utf-8'))
    for x in manual.get('moves') or ():
        for mid in x['ids']:
            homes = [(s, [set(a.get('pieces') or ()) for a in b['attacks'] + b['others']]) for s, b in sec.bosses.items() if mid in b['ids']]
            for slug, cards in homes or [(mid, [])]:
                for move in x['move']:
                    if not any({move, *(x.get('hits') or ())} <= ids for ids in cards):
                        bad('6 pieces', '%s: the movement %s%s (manual.json, moves) is in no attack — LOST in the output of calc.py' % (
                            slug, move, ' with its hit %s' % ', '.join(x['hits']) if x.get('hits') else ''))


def check_measured(project, sec, bad):
    """6. Урон, измеренный по записям боёв, есть на странице каждого босса своей записи. Нет — уровень боя уже не тот, на котором
    мерили (calc.py пишет NOT MEASURED), или босса в игре зовут иначе: измерить заново, а не остаться без числа молча."""
    manual = json.loads((project / 'work' / 'site' / 'src' / 'bosses' / 'manual.json').read_text(encoding='utf-8'))
    for x in manual.get('measured') or ():
        for mid in x['ids']:
            pages = [(s, {a['key'] for a in b['attacks'] if a.get('measured')}) for s, b in sec.bosses.items() if mid in b['ids']]
            for slug, have in pages or [(mid, set())]:
                for h in x['hits']:
                    if h['key'] not in have:
                        bad('6 pieces', '%s: the damage %s (manual.json, measured) is on no page — NOT MEASURED in the output of '
                                        'calc.py' % (slug, h['key']))


def check_whole(project, sec, bad):
    """10. Каждый босс файлов игры — в расчёте или назван в ручном слое с причиной. Нет таблиц версии — нечем проверять."""
    if not (project / 'work' / 'bestiary' / 'gamedata' / sec.version).is_dir() or \
            not (project / 'work' / 'dat' / sec.version / 'SOURCE.txt').is_file():
        print('10 whole: no game tables of %s in the project — not checked' % sec.version)
        return
    import calc
    T = calc.Tables(sec.version, project, marks=False)
    manual = json.loads((project / 'work' / 'site' / 'src' / 'bosses' / 'manual.json').read_text(encoding='utf-8'))
    rows = calc.boss_list(T, manual, sec.head['langs'], project)
    have = {(b['key'], tuple(b['ids'])) for b in sec.bosses.values()}
    want = {(r['key'], tuple(r['ids'])): r for r in rows}
    for k in sorted(set(want) - have):
        bad('10 whole', '%s — the list has this boss, the saved calculation has not: run calc.py' % k[0])
    for k in sorted(have - set(want)):
        bad('10 whole', '%s — the saved calculation has this boss, the list has not: run calc.py' % k[0])
    bars, zones = calc.unlisted(T, rows, manual)
    for mid in bars:
        bad('10 whole', '%s — a monster with a boss life bar, neither in the section nor explained (manual.json, left)' % mid)
    for zone, ids in zones:
        bad('10 whole', '%s — the zone names a boss, neither in the section nor explained (manual.json, zones): %s' % (
            zone, ', '.join(ids)))
    print('10 whole: %d bosses of the list, %d boss life bars and %d zones not explained' % (len(rows), len(bars), len(zones)))


def boss_cards(html):
    """Карточки боссов и карт страницы по порядку: [{href — куда ведёт вся карточка, cls, at — атрибуты, order — места по
    порядку, pic, id, where, st, bios — HTML мест, cells — ячейки «значение — подпись»: [(классы, HTML значения, подпись)],
    note — слово вместо чисел}]."""
    out = []
    for _tag, cls, at, inner in re.findall(r'^<(a|div) class="(bc(?: [^"]*)?)"([^>]*)>(.*)</\1>$', html, re.M):
        at = {k: htmllib.unescape(v) for k, v in re.findall(r' ([\w-]+)="([^"]*)"', at)}
        cut = list(re.finditer(r'<span class="bc-(pic|id|where|st|bios)[ "]', inner))
        card = {'href': at.get('href'), 'cls': cls.split(), 'at': at, 'order': [m.group(1) for m in cut]}
        card.update((m.group(1), inner[m.start():n.start() if n else None]) for m, n in zip(cut, cut[1:] + [None]))
        st = card.get('st') or ''
        card['cells'] = [(v.split(), h, htmllib.unescape(k)) for v, h, k in re.findall(
            r'<(?:span|a) class="bc-c"[^>]*><span class="bc-v([^"]*)">(.*?)</span><span class="hc-k">([^<]*)</span></(?:span|a)>', st)]
        note = re.search(r'<span class="bc-note">([^<]*)</span>', st)
        card['note'] = note and htmllib.unescape(note.group(1))
        out.append(card)
    return out


def worst_of(cards):
    """Что карточка босса обязана повторить с его страницы (attack_cards): (типы урона всех ударов, сильнейший удар, значки
    строк, где стоит это число). Удар — наибольшее из первых чисел строк; урон в секунду — только если удара нет ни одного."""
    kinds, hit, rest = set(), [], []
    for _key, lines in cards:
        for icons, nums in lines:
            if nums:
                kinds |= set(icons)
                n = int(re.sub(r'\D', '', re.search(r'>([^<]+)</b>', nums[0][1]).group(1)))
                (rest if nums[0][0] == 'r_sec' else hit).append((n, frozenset(icons)))
    top = max((n for n, _ in hit or rest), default=0)
    return kinds, top, {k for n, k in hit or rest if n == top}


def check_cards(project, sec, code, base, told, bad):
    """3, 5, 7. Карточки списка боссов и страниц «Карты» — против страниц боссов, расчёта и таблицы биомов игры. told —
    {адрес: worst_of(карточки ударов его страницы)}."""
    text = lambda h: re.sub(r'\s+', ' ', htmllib.unescape(TAG.sub('', h or ''))).strip()
    hero = lambda res: text('%s · %s' % (sec.w(code, 'cond_armour'), sec.w(code, 'cond_res', n=res)))
    heroes = lambda part: [text(h) for h in re.findall(r'<div class="hero-line"><span class="ls-label">%s</span><span class="hero-v">'
                                                      r'(.*?)</span></div>' % re.escape(htmllib.escape(sec.w(code, 'hero'))), part)]

    def blows(where, card, slugs):
        """Два первых места чисел: чем бьют боссы карточки и их сильнейший удар — то же, что на их страницах."""
        have = [told[s] for s in slugs if s in told]
        cells = card['cells'][:2]
        if not have:
            if card['note'] != sec.w(code, 'nopage') or any(k == sec.caption(code, 'c_top') for _, _, k in card['cells']):
                bad('7 cards', '%s: %s — no page, and the card says «%s»' % (code, where, card['note']))
            return
        kinds, top = set().union(*(x[0] for x in have)), max(x[1] for x in have)
        looks = set().union(*(x[2] for x in have if x[1] == top))
        if [k for _, _, k in cells] != [sec.caption(code, 'c_damage'), sec.caption(code, 'c_top')]:
            bad('7 cards', '%s: %s — the places of the numbers are %s' % (code, where, [k for _, _, k in cells]))
            return
        icons = re.findall(r'<span class="hc-ty t-(\w+)"', cells[0][1])
        if icons != [t for t in P.TYPES if t in kinds]:
            bad('7 cards', '%s: %s — the damage of the card is %s, of the page %s' % (code, where, icons, sorted(kinds)))
        n = re.fullmatch(r'<b class="num">([^<]+)</b>', cells[1][1])
        if not n or n.group(1) != P.fmt_int(top, code):
            bad('7 cards', '%s: %s — the strongest hit of the card is «%s», of the page %s' % (code, where, text(cells[1][1]), P.fmt_int(top, code)))
        # один тип урона — число его цвета
        tone = [c[2:] for c in cells[1][0] if c.startswith('t-')]
        if (frozenset(tone) if tone else None) not in {k if len(k) == 1 else None for k in looks}:
            bad('7 cards', '%s: %s — the number is coloured %s, the hit is of %s' % (code, where, tone, [sorted(k) for k in looks]))
        glow = [c[3:] for c in card['cls'] if c.startswith('el-')]
        if len(glow) != 1 or glow[0] not in kinds | {'physical'}:
            bad('7 cards', '%s: %s — the light of the frame is %s, the damage %s' % (code, where, glow, sorted(kinds)))

    def names(where, card, name, en):
        got = (re.findall(r'<span class="bc-name">([^<]*)</span>', card['id']), re.findall(r'<span class="bc-en" lang="en">([^<]*)</span>', card['id']))
        want = ([name], [en] if en else [])
        if tuple([htmllib.unescape(x) for x in g] for g in got) != want:
            bad('7 cards', '%s: %s — the names of the card %s, expected %s' % (code, where, got, want))

    # список боссов: карточка на каждого, у босса со страницей — ссылка
    index = base / 'index.html'
    if index.is_file():
        html = index.read_text(encoding='utf-8')
        cards = boss_cards(html)
        by_slug = {}
        for c in cards:
            slug = c['href'].strip('/') if c['href'] else next((s for s, b in sec.bosses.items() if not b['page'] and s not in by_slug
                                                                and sec.boss_name(code, b) == c['at'].get('data-name')), None)
            if slug not in sec.bosses:
                bad('3 links', '%s: list — a card «%s» of no boss' % (code, c['at'].get('data-name')))
                continue
            by_slug[slug] = c
            if c['href'] and not (base / slug / 'index.html').is_file():
                bad('3 links', '%s: the list links %s/ — no such page' % (code, slug))
        for s, b in sec.bosses.items():
            if s not in by_slug or bool(by_slug[s]['href']) != bool(b['page']):
                bad('3 links', '%s: the list has no %s %s' % (code, 'link to' if b['page'] else 'card without a link of', s))
        if len(cards) != len(sec.bosses):
            bad('5 no script', '%s: the list has %d cards, %d bosses' % (code, len(cards), len(sec.bosses)))
        for slug, c in by_slug.items():
            b, where = sec.bosses[slug], 'list — ' + slug
            if c['order'] != ['pic', 'id', 'where', 'st']:
                bad('7 cards', '%s: %s — the places of the card are %s' % (code, where, c['order']))
                continue
            name, en = sec.boss_name(code, b), sec.boss_name('en', b)
            names(where, c, name, en if code != 'en' else '')
            places = list(dict.fromkeys(p['name'][code] for p in b['places']))
            want = [sec.w(code, 'list_sep').join(places)] if b['section'] == 'maps' else places
            if [text(x) for x in re.findall(r'<span class="bc-line">(.*?</span>)</span>', c['where'])] != want:
                bad('7 cards', '%s: %s — «%s», the places are %s' % (code, where, text(c['where']), want))
            if [c['at'].get(k) for k in ('data-name', 'data-en', 'data-place')] != [name, en, ' '.join(places)] or \
                    (c['at'].get('data-also') or '') != '|'.join(sec.other_names(code, b)):
                bad('7 cards', '%s: %s — the search words are %s' % (code, where, c['at']))
            blows(where, c, [slug])
            r = b.get('resist') or {}
            res = [(e, text(sec.w(code, 'pct', n=('−' if r[e] < 0 else '') + P.fmt_int(abs(r[e]), code))))
                   for e in ('fire', 'cold', 'lightning', 'chaos') if r.get(e)]
            of = b['levels'].get('tiers') if b['levels']['kind'] == 'tier' else b['levels']['list']
            ends = [('T%d' if b['levels']['kind'] == 'tier' else '%d') % x for x in (min(of), max(of))]
            low = [(k, h) for _, h, k in c['cells'][-2:]]
            if [k for k, _ in low] != [sec.caption(code, 'resist_h'), sec.caption(code, 'level')]:
                bad('7 cards', '%s: %s — the last places are %s' % (code, where, [k for k, _ in low]))
                continue
            got = [(e, text(h)) for e, h in re.findall(
                r'<span class="res-chip t-(\w+)"[^>]*><svg.*?</svg><span class="vh">[^<]*</span>([^<]*)</span>', low[0][1])] or text(low[0][1])
            if got != (res or sec.w(code, 'res_none')):
                bad('7 cards', '%s: %s — resistances %s, the calculation %s' % (code, where, got, res))
            if text(low[1][1]) != (sec.w(code, 'and') if b['levels']['kind'] == 'repeat' else '–').join(dict.fromkeys(ends)):
                bad('7 cards', '%s: %s — level «%s», the calculation %s' % (code, where, text(low[1][1]), ends))
            if c['at'].get('data-res') != str(res_of(b, sec.variants(code, slug, b)[-1][0])):
                bad('7 cards', '%s: %s — found for a hero with %s%%, its numbers are not' % (code, where, c['at'].get('data-res')))
        # «Герой» у заголовка раздела — тот, для кого посчитаны удары его карточек; у найденных — по группе
        for sid, part in re.findall(r'<section class="boss-sec" id="([^"]+)">(.*?)</section>', html, re.S):
            want = {hero(int(c['at']['data-res'])) for c in boss_cards(part)}
            if set(heroes(part)) != want or len(want) > 1:
                bad('7 cards', '%s: list — %s is counted for %s, the line says %s' % (code, sid, sorted(want), heroes(part)))
        for res, part in re.findall(r'<div class="found-sec" data-res="(\d+)" hidden>(.*?)<div class="bc-grid"></div></div>', html):
            if heroes(part) != [hero(int(res))]:
                bad('7 cards', '%s: list — found for %s%%, the line says %s' % (code, res, heroes(part)))
        lost = {str(c['at'].get('data-res')) for c in cards} - set(re.findall(r'<div class="found-sec" data-res="(\d+)" hidden>', html))
        if lost:
            bad('7 cards', '%s: list — no place for the bosses found for %s%%' % (code, sorted(lost)))
    if sec.maps:
        check_maps(project, sec, code, base, blows, names, bad)


def check_maps(project, sec, code, base, blows, names, bad):
    """7. Страница «Карты», страницы биомов и строка «Биомы» на страницах боссов карт — против таблицы игры."""
    table = None
    src = project / 'work' / 'bestiary' / 'biomes' / ('maps-biomes-%s.json' % sec.version)
    if src.is_file():
        castles = sec.maps.get('same') or {}
        # карта, которую ставит на атлас задание, — с биомом из ручного слоя: места в таблице у неё нет
        located = with_quests(json.loads(src.read_text(encoding='utf-8')),
                              json.loads((sec.src / 'manual.json').read_text(encoding='utf-8')))
        table = {z: sorted({castles.get(b, b) for b in ids}) for z, ids in located['maps'].items()}
    ids_of = {(bm['slug'], bm['name'][code]): bm['id'] for bm in sec.maps['biomes']}
    # биомы ссылками на свои страницы — со страницы на два шага ниже списка боссов (…/maps/, …/<босс>/)
    ways = lambda ids: [(bm['id'], '../maps/%s/' % bm['slug']) for i in ids for bm in sec.maps['biomes'] if bm['id'] == i]
    rows_of = {r['slug']: r for r in sec.maps['maps']}

    def tiles(part):
        """Отбор: биомы рисунком и словом — [(id биома по паре «рисунок — слово», адрес ссылки)]."""
        return [(ids_of.get((pic, htmllib.unescape(word)), '%s — «%s»' % (pic, word)), href) for href, pic, word in re.findall(
            r'<a class="bio" href="([^"]*)"[^>]*><img src="[^"]*assets/boss/biome/([\w-]+)\.webp"[^>]*><span>([^<]*)</span></a>', part)]

    def icons(part):
        """Биомы карточки и страницы босса — [(id биома по рисунку и названию, адрес ссылки)]. Название — в подсказке и в alt (имя
        ссылки для программы чтения с экрана), одно и то же; слово под рисунком — тоже в списке: его там быть не должно."""
        out = [(ids_of.get((pic, htmllib.unescape(tip)), '%s — «%s»' % (pic, tip)) if tip == alt else 'title «%s», alt «%s»' % (tip, alt), href)
               for _, href, tip, pic, alt in re.findall(
                   r'<(a|span) class="bio(?: own)?"(?: href="([^"]*)")?(?: tabindex="-1")? title="([^"]*)">'
                   r'<img src="[^"]*assets/boss/biome/([\w-]+)\.webp"[^>]* alt="([^"]*)"[^>]*></\1>', part)]
        word = htmllib.unescape(TAG.sub('', part)).strip()
        return out + [('«%s»' % word, None)] if out and word else out

    def page_cards(path):
        html = path.read_text(encoding='utf-8')
        out = {c['at'].get('id'): c for c in boss_cards(html)}
        # число под заголовком — число карточек страницы (по правилам записи чисел языка)
        total = re.search(r'<p class="boss-meta" id="count"[^>]*data-total="([^"]*)"', html)
        if not total or not re.search(r'(^|\D)%s(\D|$)' % re.escape(P.fmt_int(len(out), code)), htmllib.unescape(total.group(1))):
            bad('7 maps', '%s: %s — the count line «%s» does not say %d cards' % (
                code, path.relative_to(base), total and htmllib.unescape(total.group(1)), len(out)))
        # отбор: «Все» и каждый биом — рисунком и ссылкой; открытая страница — среди них с отметкой
        nav = re.search(r'<nav class="biome-switch"[^>]*>(.*?)</nav>', html, re.S)
        got = tiles(nav.group(1) if nav else '')
        if [i for i, _ in got[1:]] != [bm['id'] for bm in sec.maps['biomes']] or nav.group(1).count(' aria-current="page"') != 1 \
                or any(not (path.parent / h / 'index.html').is_file() for _, h in got):
            bad('7 maps', '%s: %s — the choice of a biome is %s' % (code, path.relative_to(base), got))
        return html, out

    page = base / 'maps' / 'index.html'
    if not page.is_file():
        return
    html, cards = page_cards(page)
    if sorted(cards) != sorted(rows_of):
        bad('7 maps', '%s: maps — cards without data %s, data without a card %s' % (
            code, sorted(set(cards) - set(rows_of)), sorted(set(rows_of) - set(cards))))
    linked = set()
    for rid, c in cards.items():
        r, where = rows_of.get(rid), 'maps — %s' % rid
        if not r:
            continue
        if c['order'] != ['pic', 'id', 'where', 'st', 'bios']:
            bad('7 maps', '%s: %s — the places of the card are %s' % (code, where, c['order']))
            continue
        names(where, c, r['name'][code], r['name']['en'] if r['name']['en'] != r['name'][code] else '')
        who = [x['slug'] for x in r['bosses'] if 'slug' in x]
        # босс один — ссылка с его имени на всю карточку (.all) и та же у значков урона; боссов больше — каждое имя и каждая фигура
        alone = len(who) == len(r['bosses']) == 1
        found = re.findall(r'<a class="bc-boss( all)?" href="([^"]+)"', c['where'])
        links = [h for _, h in found]
        if [h.strip('/').split('/')[-1] for h in links] != who or c['href'] or any(bool(a) != alone for a, _ in found) \
                or re.findall(r'<a class="bc-c" href="([^"]+)"', c['st']) != (links if alone else []):
            bad('7 maps', '%s: %s — links %s, the bosses are %s' % (code, where, found, who))
        for h in links + re.findall(r'<a href="([^"]+)"', c['pic']):
            linked.add(h.strip('/').split('/')[-1])
            if not (page.parent / h / 'index.html').is_file():
                bad('7 maps', '%s: %s links %s, no such page' % (code, where, h))
        shown = [htmllib.unescape(TAG.sub('', x)) for x in re.findall(r'<span class="bc-line"><svg.*?</svg><span>(.*?)</span></span>', c['where'])]
        want = [sec.boss_name(code, sec.bosses[x['slug']]) if x.get('slug') in sec.bosses else x['name'][code] for x in r['bosses']]
        if shown != want:
            bad('7 maps', '%s: %s — the bosses of the card %s, the data %s' % (code, where, shown, want))
        if who or r['bosses']:
            blows(where, c, who)
        if (sec.maps['unique'][code] in TAG.sub('', c['pic'])) != (r['kind'] == 'unique'):
            bad('7 maps', '%s: %s — the mark of a unique map is wrong' % (code, where))
        shown = icons(c['bios'])
        if r['kind'] == 'offatlas' or not r['biomes']:
            word = sec.w(code, 'bio_offatlas' if r['kind'] == 'offatlas' else 'nobiome')
            if shown or htmllib.unescape(TAG.sub('', c['bios'])) != word:
                bad('7 maps', '%s: %s — «%s» in place of the biomes, expected «%s»' % (code, where, TAG.sub('', c['bios']), word))
            continue
        if shown != ways(r['biomes']):
            bad('7 maps', '%s: %s shows biomes %s, the data %s' % (code, where, shown, ways(r['biomes'])))
        if table is not None:
            have = set()
            for z in r['codes']:
                have |= set(table.get(z, []))
            if set(r['biomes']) != have:
                bad('7 maps', '%s: %s biomes %s, the game table %s' % (code, where, r['biomes'], sorted(have)))
    for slug, b in sec.bosses.items():
        if b['section'] == 'maps' and b.get('page', True) and slug not in linked:   # без страницы — имя без ссылки
            bad('7 maps', '%s: maps — no card links the map boss %s' % (code, slug))

    def same_card(c, bm=None):
        """Карточка без того, чем страница биома законно отличается от «Карт»: глубина адресов, а bm — биом открытой страницы:
        его рисунок ведёт туда же, куда вся карточка (боссов у карты несколько или нет — никуда)."""
        flat = {k: re.sub(r'(href|src)="(?:\.\./)+', r'\1="', v) for k, v in c.items() if isinstance(v, str)}
        if bm:
            boss = re.search(r'<a class="bc-boss all" (href="[^"]+")', flat.get('where') or '')
            flat['bios'] = re.sub(r'<a class="bio" href="maps/%s/" tabindex="-1"( title="[^"]*">.*?)</a>' % re.escape(bm['slug']),
                                  r'<a class="bio own" %s tabindex="-1"\1</a>' % boss.group(1) if boss else r'<span class="bio own"\1</span>',
                                  flat.get('bios') or '')
        return flat

    for bm in sec.maps['biomes']:
        path = base / 'maps' / bm['slug'] / 'index.html'
        if not path.is_file():
            continue
        _, brows = page_cards(path)
        want = sum(1 for r in sec.maps['maps'] if bm['id'] in r['biomes'])
        if table is not None:
            # карты биома в таблице игры среди карт страницы. Зоны одной карточки — одна карта: башни (у каждой зоны свой
            # биом) и пары зон, которые клиент назвал одинаково на всех языках (1.0.1: «Lofty Summit», «Sandspit»,
            # «Riverhold»), — maps.py складывает их в одну
            in_table = sum(1 for r in sec.maps['maps'] if r['kind'] != 'offatlas'
                           and any(bm['id'] in table.get(c, []) for c in r['codes']))
            if in_table != want:
                bad('7 maps', '%s: biome %s — %d maps in the data, %d in the game table' % (code, bm['id'], want, in_table))
        if len(brows) != want:
            bad('7 maps', '%s: biome %s — %d cards on the page, %d maps' % (code, bm['id'], len(brows), want))
        for rid, c in brows.items():
            if rid not in rows_of or bm['id'] not in rows_of[rid]['biomes']:
                bad('7 maps', '%s: biome %s — card %s is not of this biome' % (code, bm['id'], rid))
            elif rid in cards and same_card(c) != same_card(cards[rid], bm):
                bad('7 maps', '%s: biome %s — card %s is not the one of the page «Карты»' % (code, bm['id'], rid))
    # список боссов ведёт на страницу каждого биома
    index = base / 'index.html'
    if index.is_file():
        nav = re.search(r'<nav class="biome-switch"[^>]*>(.*?)</nav>', index.read_text(encoding='utf-8'), re.S)
        got = tiles(nav.group(1) if nav else '')
        if got != [(bm['id'], 'maps/%s/' % bm['slug']) for bm in sec.maps['biomes']]:
            bad('7 maps', '%s: list — the links to the biomes are %s' % (code, got))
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
        got = [(htmllib.unescape(k), v) for k, v in re.findall(r'<dt class="k">([^<]*)</dt><dd class="v">(.*?)</dd>', dl.group(1))]
        bio = [v for k, v in got if k == label_bio]
        if len(bio) != 1:
            bad('7 maps', '%s: %s — rows %s, one row «%s» expected' % (code, slug, [k for k, _ in got], label_bio))
            continue
        ids, located = sec.boss_biomes(slug)
        if ids:
            yes = [i for i, _ in icons(bio[0])]
            if icons(bio[0]) != ways(ids):
                bad('7 maps', '%s: %s — «%s» %s, the data %s' % (code, slug, label_bio, icons(bio[0]), ways(ids)))
            if table is not None:
                # биомы карт босса на атласе — прямо из таблицы игры
                have = set()
                for r in sec.map_rows.get(slug, []):
                    if r['kind'] != 'offatlas':
                        for c in r['codes']:
                            have |= set(table.get(c, []))
                if set(yes) != have:
                    bad('7 maps', '%s: %s — «%s» %s, the game table %s' % (code, slug, label_bio, yes, sorted(have)))
        elif htmllib.unescape(bio[0]) != sec.w(code, 'bio_none' if located else 'bio_offatlas'):
            bad('7 maps', '%s: %s — «%s» «%s», expected «%s»' % (
                code, slug, label_bio, bio[0], sec.w(code, 'bio_none' if located else 'bio_offatlas')))
        meta = re.search(r'<p class="boss-meta">(.*?)</p>', html, re.S).group(1)
        for anchor in re.findall(r'href="\.\./maps/#([^"]+)"', meta):
            if anchor not in cards:
                bad('7 maps', '%s: %s — a map link to #%s, no such card' % (code, slug, anchor))
            elif not any(x.get('slug') == slug for x in rows_of[anchor]['bosses']):
                bad('7 maps', '%s: %s — the map link #%s leads to a card without this boss' % (code, slug, anchor))


PIC_SIZES = {}


PHASES = r'<div class="row"><dt class="k">%s</dt><dd class="v">(.*?)</dd></div>'


def phase_rows(sec, code, html):
    """[(класс, внутренность)] строк «Фазы» страницы босса по порядку."""
    m = re.search(PHASES % re.escape(htmllib.escape(sec.w(code, 'phases'))), html, re.S)
    return [(x.group(2), x.group(3)) for x in re.finditer(r'<(a|span) class="(map-boss[^"]*)"[^>]*>(.*?)</\1>(?=<(?:a|span) class="map-boss|$)',
                                                         m.group(1), re.S)] if m else []


def check_pics(sec, code, base, out, bad):
    """8. Картинки боссов: где у босса картинка есть — она на всех своих местах, где нет — слово или пустая рамка. Рисунки
    биомов: файл каждого на месте."""
    def imgs(fragment):
        return re.findall(r'<img class="([^"]+)" src="([^"]+)" width="(\d+)" height="(\d+)" alt="([^"]*)"', fragment)

    def size_of(where, src, side, folder):
        f = (folder / src).resolve()
        if not f.is_file():
            bad('8 pictures', '%s: %s — no file %s' % (code, where, src))
            return
        if f not in PIC_SIZES:
            from PIL import Image
            with Image.open(f) as im:
                PIC_SIZES[f] = im.size
        if PIC_SIZES[f] != (side, side):
            bad('8 pictures', '%s: %s — %s is %s, %d×%d expected' % (code, where, src, PIC_SIZES[f], side, side))

    def same(where, slugs, found, size, folder):
        """Найденные <img> — ровно картинки этих боссов: файлы, их размер, alt — имя части на языке страницы."""
        want = [('%s/%s.webp' % (size, n), p[code]) for s in slugs for n, p in zip(sec.pics_of(s, size), sec.bosses[s]['name']['parts'])]
        got = [(re.sub(r'^.*assets/boss/', '', src), htmllib.unescape(alt)) for _, src, _, _, alt in found]
        if got != want:
            bad('8 pictures', '%s: %s — %s, expected %s' % (code, where, got, want))
            return
        for _, src, _, _, _ in found:
            size_of(where, src, int(size), folder)

    def frame(where, card, slugs, folder, empty):
        """Рамка карточки: картинки её боссов; фигур две или три — рамка это знает; ни одной — слово empty."""
        cls = re.match(r'<span class="bc-pic([^"]*)"', card['pic']).group(1).strip()
        same(where, slugs, imgs(card['pic']), '360', folder)
        n = sum(len(sec.pics_of(s, '360')) for s in slugs)
        if cls != {0: 'none', 1: '', 2: 'two'}.get(n, 'three'):
            bad('8 pictures', '%s: %s — %d figures in a frame «%s»' % (code, where, n, cls))
        if not n and htmllib.unescape(TAG.sub('', re.sub(r'<span class="bc-tag">.*?</span>', '', card['pic']))) != empty:
            bad('8 pictures', '%s: %s — an empty frame does not say «%s»: %s' % (code, where, empty, card['pic']))

    # страница босса: рамка и строка «Версии»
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
            same('page ' + slug, [slug], imgs(shot.group(2)), '360', path.parent)
        elif shot.group(1) or 'class="clip-none"' not in shot.group(2) or '<a ' in shot.group(2):
            bad('8 pictures', '%s: %s — no picture, and the frame is not «%s» alone' % (code, slug, sec.w(code, 'shot_none')))
        for n, ((cls, inner), name) in enumerate(zip(phase_rows(sec, code, html), sec.phase_pics(slug))):
            who = sec.who_name(code, b, n)
            got = [(re.sub(r'^.*assets/boss/', '', src), htmllib.unescape(alt)) for _, src, _, _, alt in imgs(inner)]
            if got != ([('112/%s.webp' % name, who)] if name else []):
                bad('8 pictures', '%s: phases of %s — «%s» has %s, the set %s' % (code, slug, who, got, name))
            for _, src, _, _, _ in imgs(inner):
                size_of('phases of ' + slug, src, 112, path.parent)
        for cls, href, inner in re.findall(r'<(?:a|span) class="map-boss([^"]*)"(?: href="\.\./([^/"]+)/")?(?! href="#)[^>]*>(.*?</span>)</(?:a|span)>',
                                           re.sub(PHASES % re.escape(htmllib.escape(sec.w(code, 'phases'))), '', html, flags=re.S)):
            s = href or slug
            if s not in sec.bosses:
                continue                                      # ссылку без страницы проверяет пункт 9
            if sec.pics_of(s):
                same('versions of ' + slug, [s], imgs(inner), '112', path.parent)
            elif sec.has_pics() != ('<span class="bp none"' in inner) or '<img' in inner or sec.has_pics() != (' pic' in cls):
                bad('8 pictures', '%s: versions of %s — %s has no picture, and its place is not empty' % (code, slug, s))
    # карточки списка боссов (карточки боссов карт — в <template>) и карт
    index = base / 'index.html'
    if index.is_file():
        for c in boss_cards(index.read_text(encoding='utf-8')):
            slug = c['href'].strip('/') if c['href'] else next((s for s, b in sec.bosses.items() if not b['page'] and
                                                                sec.boss_name(code, b) == c['at'].get('data-name')), None)
            if slug in sec.bosses:                            # карточку не того босса называет пункт 3
                frame('list — ' + slug, c, [slug], index.parent, sec.w(code, 'shot_none'))
    if not sec.maps:
        return
    pageless = {sec.boss_name('en', b): s for s, b in sec.bosses.items() if not b['page']}
    rows_of = {r['slug']: r for r in sec.maps['maps']}
    for path in [base / 'maps' / 'index.html'] + [base / 'maps' / bm['slug'] / 'index.html' for bm in sec.maps['biomes']]:
        if not path.is_file():
            continue
        html = path.read_text(encoding='utf-8')
        where = path.parent.relative_to(base).as_posix()
        for c in boss_cards(html):
            r = rows_of.get(c['at'].get('id'))
            if r:
                who = [x.get('slug') or pageless.get(x['name']['en']) for x in r['bosses']]
                frame('%s — %s' % (where, r['slug']), c, [s for s in who if s in sec.bosses], path.parent,
                      sec.w(code, 'shot_none' if r['bosses'] else 'noboss'))
        for src in sorted(set(re.findall(r'<img src="([^"]*assets/boss/biome/[^"]+)"', html))):
            size_of(where, src, 120, path.parent)


def attack_cards(html):
    """[(ключ удара, строки чисел)] — карточки раздела «Удары» по порядку; строка — ([тип урона по значкам], [(ключ подписи,
    HTML числа)]): первая — значки под именем и числа, вторая (.hc-more), если есть, — свои значки и свои числа."""
    sec = re.search(r'<section class="blk atk-sec" id="all".*?</section>', html, re.S)
    out = []
    for key, card in re.findall(r'<article class="hc" id="atk-([^"]+)">(.*?)</article>', sec.group(0) if sec else '', re.S):
        lines = [(re.findall(r'<span class="hc-ty t-(\w+)"', part),
                  re.findall(r'<div class="hc-num[^"]*" data-k="([^"]+)"><span class="hc-v">(.*?)</span>', part))
                 for part in card.split('<div class="hc-more">')]
        out.append((key, lines if lines[0][1] else []))
    return out


def pain(e, res, hits=1):
    """Сколько снимает число e герою с сопротивлениями res ко всему, кроме физического: земля — за 3 с, луч — за 6
    попаданий, серия — вся."""
    n = {'dot': 3, 'beam': 6}.get(e['how']) or (1 if e.get('parts') else hits)
    return n * sum(hi if t == 'physical' else hi * (100 - res) / 100.0 for t, (lo, hi) in e['types'].items())


def face(e):
    """Как кусок удара читается на карточке: чем бьёт и типы урона от большего."""
    return e['how'], tuple(sorted(e['types'], key=lambda t: -e['types'][t][1]))


def hides(held, others, hits):
    """Кусок из others, который больнее герою, чем всё, что в held, больше чем на десятую — по весу (pain) или самим
    числом; нет такого — None. held и others — [(кусок, сопротивления, серия ли)]."""
    for weigh in (lambda p, res, own: pain(p, res, hits if own else 1),
                  lambda p, res, own: pain(dict(p, how='hit'), res, hits if own else 1)):
        most = max(weigh(*x) for x in held)
        for x in others:
            if weigh(*x) > 1.1 * most + 1e-6:
                return x[0]
    return None


def expected(a, e, label, res, crit):
    """Число под подписью label на уровне e — заново по правилам страницы: урон во времени — в секунду, луч — за
    попадание, части — каждая своя, центр и край одного попадания, серия из N ударов — один и все N, серия ударов — удар серии
    и крит, обычный удар — удар и крит. Подписи этого уровня нет (на худшем уровне она была) — наибольшее число уровня."""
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
        rows, top = {'r_centre': one, 'r_edge': taken(e['edge'])}, one * hits
    elif hits > 1:
        rows, top = {'r_one': one, ('r_two' if hits == 2 else 'u_hits_%d' % hits): one * hits}, one * hits
    elif a.get('per') == 'combo':
        rows = {'r_combo': one, 'r_crit': taken(e['types'], crit)}
    else:
        rows = {'r_hit': one, 'r_crit': taken(e['types'], crit)}
    return rows.get(label, top)


def about(e, res, code):
    """Измеренное по записям боёв число уровня e — заново: «≈» и урон в секунду по герою с сопротивлением res; у границ — обе."""
    ends = [sum(v[i] * (100 if t == 'physical' else 100 - res) / 100.0 for t, v in e['types'].items()) for i in (0, 1)]
    return P.ABOUT + '–'.join(dict.fromkeys(P.fmt_int(n, code) for n in ends))


def res_of(b, level):
    """Сопротивления героя в числах страницы: верховные, карты и контент карт — 75%; бой, чей уровень выбирают ключом
    или уровнем героя (range: испытания, храм), — 75% с уровня первой карты (65), ниже и в растущей зоне кампании — 0%."""
    return 75 if b['section'] in ('pinnacle', 'maps', 'content') or (
        b['levels']['kind'] == 'range' and int(level) >= 65) else 0


def check_numbers(sec, code, slug, cards, bad):
    """Каждое число карточек и все его уровни в data-v — против расчёта, посчитанного здесь заново; значки типов урона;
    вторая строка чисел — где она нужна; ни на одном уровне карточка не прячет кусок больнее того, что на ней; порядок
    карточек."""
    b = sec.bosses[slug]
    crit = 1 + sec.head.get('critBonus', 30) / 100.0
    levels = [str(v[0]) for v in sec.variants(code, slug, b)]
    attacks = {a['key']: a for a in b['attacks']}
    before = {}
    n = 0
    for key, lines in cards:
        a = attacks.get(key)
        if not a:
            bad('4 numbers', '%s: %s — a card «%s» the calculation does not have' % (code, slug, key))
            continue
        hits = a.get('hits') or 1
        at = [[a['levels'][L]] + a['levels'][L].get('more', []) for L in levels]       # первым — число самого уровня
        who = lambda p: (p.get('from'), p['how'])
        look = {who(p): face(p) for p in at[-1]}               # вид куска — каким он читается на худшем уровне
        own = who(at[-1][0])
        # вид строки — как написано на карточке: подпись числа говорит, чем бьёт, значки — типы урона
        said = [({'r_sec': 'dot', 'r_perhit': 'beam'}.get(nums[0][0], 'hit') if nums else None, tuple(icons)) for icons, nums in lines]
        if said[:1] != [look[own]] or len(said) > 2 or len(set(said)) != len(said) or not set(said) <= set(look.values()):
            bad('4 numbers', '%s: %s %s — the lines read %s, the calculation %s' % (code, slug, key, said, sorted(set(look.values()))))
            continue
        weight, needed, hidden = 0, len(said) == 1, {}
        for i, L in enumerate(levels):
            res = res_of(b, L)
            # куски каждой строки на этом уровне; строка одна — в ней и число самого уровня, чей бы кусок его ни дал
            rows = [[p for j, p in enumerate(at[i]) if look.get(who(p)) == f or len(said) == 1 and not j] for f in said]
            series = lambda p: p is at[i][0] and len(said) == 1 or who(p) == own
            for r, (row, (_icons, nums)) in enumerate(zip(rows, lines)):
                best = max(row, key=lambda p: pain(p, res, hits if series(p) else 1))
                if i == len(levels) - 1:
                    weight = max(weight, pain(best, res, hits if series(best) else 1))
                for label, cell in nums:
                    shown = re.search(r'<b class="num"(?: data-v="([^"]+)")?>([^<]+)</b>', cell)
                    values = shown.group(1).split('|') if shown.group(1) else [shown.group(2)] * len(levels)
                    want = about(best, res, code) if a.get('measured') else P.fmt_int(
                        expected(a if series(best) else {}, best, label, res, crit), code)
                    if len(values) != len(levels) or values[i] != want:
                        bad('4 numbers', '%s: %s %s line %d «%s» level %s — page %s, calculation %s' % (
                            code, slug, key, r + 1, label, L, values[i:i + 1], want))
                    if not i and shown.group(2) != values[-1]:
                        bad('4 numbers', '%s: %s %s «%s» — shown %s is not the worst level %s' % (
                            code, slug, key, label, shown.group(2), values[-1]))
                    n += 1
            # герою страницы ни один кусок не больнее показанного; герою с 75% — ни один, чьих значков на карточке нет
            # (те же типы в другом порядке, а число не больше стоящего рядом с ними, — карточка его уже назвала)
            told = [p for row in rows for p in row]
            named = lambda p: any(q['how'] == p['how'] and set(q['types']) == set(p['types']) and pain(p, res) <= pain(q, res) for q in told)
            for hero in {res, 75} if len(said) > 1 else ():
                needed |= bool(hides([(p, hero, series(p)) for p in rows[0]], [(p, hero, False) for p in rows[1]], hits))
            for hero, rest in {75: [p for p in at[i] if look.get(who(p)) not in said and not named(p)], res: at[i]}.items():
                p = hides([(p, hero, series(p)) for p in told], [(p, hero, False) for p in rest if not any(p is q for q in told)], hits)
                if p:
                    hidden.setdefault((who(p), hero), []).append(L)
        for (p, hero), at_levels in hidden.items():
            bad('4 numbers', '%s: %s %s level %s — the card hides %s, worse for a hero with %d%% than its numbers' % (
                code, slug, key, ', '.join(at_levels), p, hero))
        if not needed:
            bad('4 numbers', '%s: %s %s — the second line is nowhere worse than the first' % (code, slug, key))
        whose = sec.owner(a)
        if weight > before.get(whose, weight) + 0.01:
            bad('4 numbers', '%s: %s %s — the card stands after a less dangerous one' % (code, slug, key))
        before[whose] = weight
    return n


def check_page(sec, code, slug, html, bad):
    """9. Шапка и карточки формы макета 3, рамки петель — по набору раздела и адресу роликов."""
    b = sec.bosses[slug]
    text = lambda h: re.sub(r'\s+', ' ', htmllib.unescape(re.sub(r'<[^>]+>', '', h))).strip()

    def row(key):
        m = re.search(r'<div class="row"><dt class="k">%s</dt><dd class="v">(.*?)</dd></div>' % re.escape(
            htmllib.escape(sec.w(code, key))), html, re.S)
        return m.group(1) if m else None
    # «Версии»: все страницы связки и связок того же тела с другим видом, открытая — одна с отметкой и не ссылка; на всех
    # этих страницах порядок один, иначе список прыгает при переходе
    model = sec.bundles['models'].get(sec.bundles['pages'].get(slug)) or {}
    same = set(model.get('pages') or ()) | {s for n in model.get('kin') or () for s in sec.bundles['models'][n]['pages']}
    want = {s for s in same if sec.bosses.get(s, {}).get('page')}
    want = want if len(want) > 1 else set()
    got = row('versions') or ''
    shown = [m.group(1) or slug for m in re.finditer(
        r'<(?:a class="map-boss[^"]*" href="\.\./([^/"]+)/"|span class="map-boss[^"]* on" aria-current="page")>', got)]
    if sorted(shown) != sorted(want) or got.count('aria-current="page"') != (1 if want else 0):
        bad('9 page', '%s: %s — «Версии» %s, the bundle %s' % (code, slug, shown, sorted(want)))
    first = vars(sec).setdefault('version_rows', {}).setdefault((code, frozenset(want)), (slug, shown))
    if want and shown != first[1]:
        bad('9 page', '%s: %s — «Версии» stand in another order than on the page %s: %s, %s' % (code, slug, first[0], shown, first[1]))
    rows = [text('<a class="' + r) for r in re.split(r'<(?:a|span) class="(?=map-boss)', got)[1:]]
    if len(set(rows)) != len(rows):
        bad('9 page', '%s: %s — «Версии» have equal rows: %s' % (code, slug, rows))
    rooms = re.findall(r'<div class="boss-room" aria-hidden="true">(.*?)</div>', html, re.S)
    names = sorted(htmllib.unescape(n) for r in rooms for n in re.findall(r'<p class="boss-h" data-t="([^"]+)"></p>', r))
    if names != sorted(sec.boss_name(code, sec.bosses[s]) for s in want if s != slug):
        bad('9 page', '%s: %s — the room of the head is kept for %s, the versions %s' % (code, slug, names, sorted(want)))
    # «Фазы»: у босса, что меняет тело в бою, — все по порядку боя, каждая — ссылкой на свои удары; у прочих строки нет
    stages, got = b.get('phases') or [], row('phases')
    links = re.findall(r'<a class="map-boss[^"]*" href="#phase-(\d+)">', got or '')
    if [text(x) for _, x in phase_rows(sec, code, html)] != [sec.who_name(code, b, n) for n in range(len(stages))] or (got is None) != (not stages):
        bad('9 page', '%s: %s — «Фазы» %s, the calculation %s' % (code, slug, got and text(got), [p['name'] for p in stages]))
    if [int(x) - 1 for x in links] != sorted({a['phase'] for a in b['attacks'] + b['others'] if 'phase' in a}) or \
            any(html.count(' id="phase-%s"' % x) != 1 for x in links):
        bad('9 page', '%s: %s — «Фазы» lead to %s, the hits are of the phases %s' % (code, slug, links, sorted(
            {a['phase'] + 1 for a in b['attacks'] + b['others'] if 'phase' in a})))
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
    # под чьим именем карточка: бьют двое — удар стоит под именем того, чей он; без числа — под именем только приём напарника
    whose = {'atk-' + a['key']: sec.owner(a) if len(sec.whos(b)) > 1 else '' for a in b['attacks'] if a not in held}
    whose.update({('atk-' if 'levels' in x or x.get('held') else 'move-') + x['key']: '' if sec.apart(x) is None else sec.apart(x)
                  for x in held + b['others']})
    under = ''
    for section, head, cid in re.findall(r'<(section) |<h3 class="hc-who"(?: id="phase-\d+")?>(.*?)</h3>|<article class="hc" id="([^"]+)">', html):
        if not cid:
            under = '' if section else htmllib.unescape(head)
        elif cid in whose:
            want = '' if whose[cid] == '' else sec.who_name(code, b, whose[cid])
            if under != want:
                bad('9 page', '%s: %s — card %s stands under the name «%s», the hit is of «%s»' % (code, slug, cid, under, want))
    ix = sec.frames_of(slug)
    slots = 10 if ix else 7
    said, measured = htmllib.escape(sec.w(code, 'measured')), {'atk-' + a['key'] for a in b['attacks'] if a.get('measured')}
    for cid, card in cards:
        if (said in card) != (cid in measured):
            bad('9 page', '%s: %s — card %s: «%s» %s' % (code, slug, cid, said, 'is missing' if cid in measured else 'at a number of the game files'))
        n = len(re.findall(r'<(?:div|p|h3|h4|ul) class="(?:hc-frame|hc-line|hc-cap|hc-name|hc-top|hc-nums|hc-def|hc-yes|'
                           r'hc-hear|hc-lead|hc-x)[" ]', card))
        if n != slots:
            bad('9 page', '%s: %s — card %s has %d places, %d expected' % (code, slug, cid, n, slots))
        # ни одна защита от урона в секунду не спасает
        if ' data-k="r_sec"' in card and '<p class="hc-yes">' not in card:
            bad('9 page', '%s: %s — card %s: damage per second and no word where to leave' % (code, slug, cid))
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
