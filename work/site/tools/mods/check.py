# -*- coding: utf-8 -*-
"""Проверка раздела «Свойства»: собранные страницы всех языков — против каталога игры и общего расчёта программы.

    python -I -X utf8 work/site/tools/mods/check.py <проект> <сборка>     <сборка> — site/ или папка пробной сборки
    python -I -X utf8 work/site/tools/mods/check.py <проект> <сборка> --plant tile|kind|game|places|row|line|english|set|ess|lord

Что ждать, проверка выводит сама, не из data-<версия>.json: классы — правилом classes.plan по каталогу (база, что падает
белой); названия классов, баз, мест игры, имена владык — из языковых слоёв и пакетов названий каталога; места синего и
редкого — правила крафта каталога (у самоцвета — его страница); строки таблиц — функцией программы planner/modsref.py
по страницам весов раздела (когда она есть). Что сверяется на странице каждого языка:
  первая страница: строка «N классов предметов · игра X.Y.Z» (число — по каталогу, версия — по src/mods/current.txt);
  плитки — все классы, в порядке групп, каждая ведёт на страницу своего класса, название — словом игры этого языка,
  английское — серым, у доспехов — «N видов защиты»; у каждой картинки есть файл в сборке;
  страница класса: заголовок — класс словом игры; строка «Свойства предметов · игра X.Y.Z» ведёт на первую страницу;
  кнопки вида защиты — роды белых баз класса в порядке игры, словами её статов защиты (у самоцвета — виды); кнопки
  сторон, три способа с картинками; строки правил: места — числами правил, очернение — кость рода класса и «Колодец
  душ» словом игры этого языка, строка о свойствах владык — там и только там, где они у класса есть; на каждый вид и
  сторону — своя таблица; строка об источниках.
  строки таблиц: каждая строка каждого вида и стороны — против общего расчёта программы (modsref.side_rows по тем же
  страницам весов, без файла данных раздела): тип, ступени сфер с уровнями (лучшая первой), сущности по ступеням,
  владыки с уровнем, очернённые свойства самоцвета, шанс при любом уровне и шаги шанса по уровню предмета.
  строки игры: у каждой строки каждой таблицы на каждом языке тип свойства — строка игры из слоя языка каталога (не текст
  poe2db, не имя свойства); правило ведущей (дополнение 2): пока это не так, проверка красная и раздел не выкладывается.
  Английская строка на неанглийской странице — не ошибка, только если все её ключи названы в gameEnglish слоя этого
  языка: у самой игры строки этого языка нет, клиент пишет английскую (решение ведущей, дополнение 4).
  набор ступеней: ступени сфер всех строк обеих сторон каждого вида — ровно таблица игры для всех падающих баз вида
  (data.py game_set_of — тот же набор, из которого собраны страницы; у самоцветов — свойства раздела misc): ни одной
  ступени меньше и ни одной лишней (дополнение 4: метки side_rows не должны резать страницу класса).
  набор сущностей: сущности и сплавы каждой строки обеих сторон каждого вида — ровно таблица игры (правило ведущей
  17.12.2026: выжимка src/mods/game/essences-<версия>.json, data.py essence_rows — тот же набор, из которого собраны
  страницы; у сущности с несколькими исходами — исход, что бывает на базах вида: craftplan.base_page), названия — словом
  игры языка страницы: ни одной меньше и ни одной лишней. Нет выжимки версии каталога — замечание.
  набор владык: очернённые свойства каждой строки обеих сторон каждого вида — ровно таблица игры (раздел desecrated,
  выпадение хоть на одной падающей базе вида): статы, владыка, уровень — ни одного меньше и ни одного лишнего. Ловит
  строку под id прежнего свойства, которого игра больше не даёт (так было у фокуса, посоха и жезлов до 2026-12-22).
Без источников каталога (catalog/sources; в выгрузке для открытого репозитория их нет) проверка не падает, а сверяет то,
чему хватает самого каталога, и говорит в выводе, что не сверялось:
  страницы и строки правил — как всегда; страница без шанса у вида «Крафта» — по собранной странице каталога (craft.json:
  веса poe2db и пометки est оценок в ней те же, что в выжимке каталога), у остальных — по выжимке раздела;
  строки таблиц и строки игры — у видов, чья страница весов есть в каталоге (страницы «Крафта» и самоцветы: у них
  страница раздела равна странице каталога); страницы весов остальных видов собираются из таблицы игры — не сверяются;
  наборы ступеней, сущностей и владык не сверяются: таблицы игры (mods.json источников) нет.
Ключ --plant <имя> портит страницу в памяти и ждёт, что проверка это поймает: tile — с первой страницы пропадает плитка,
kind — две кнопки вида защиты меняются местами, game — из строки под заголовком уходит версия игры, places — в строке
«Мест» другое число, row — у строки первой сверяемой таблицы шлемов другое значение ступени, line — у русского слоя
пропадает строка «+N к максимуму здоровья», english — из gameEnglish русского слоя уходит «base_chance_to_pierce_%»
(английская строка игры без пометки — ошибка), set — с русской страницы самострелов уходят строки умений гранат (без
источников каталога ловить её нечем: набор ступеней там не сверяется), ess — с русской страницы ловушек уходят сущности
битвы, все три ступени (так было до правки игры 1.0.0c; ловит набор сущностей, без источников каталога — нечем), lord — на
русской странице жезлов строка владыки «больше урона от чар, расходующих здоровье» снова прежняя, «увеличение» (ловит набор
владык, без источников каталога — нечем)."""
import html
import importlib.util
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
OUT = Path(sys.argv[2]).resolve()
HERE = Path(__file__).resolve().parent
SRC = ROOT / 'work' / 'site' / 'src' / 'mods'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


classes = load('mods_classes', HERE / 'classes.py')
LANGS = classes.LANGS
DIRS = {lang: ('' if lang == 'en' else lang + '/') for lang in LANGS}
FORMS = {'slavic': ('one', 'few', 'many'), 'one_other': ('one', 'other'), 'french': ('one', 'other')}
BONE_WORDS = {'rib': 'bone_rib', 'jaw': 'bone_jaw', 'collar': 'bone_collar', 'cranium': 'bone_cranium'}


def text_of(fragment):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', '', fragment))).replace('\xa0', ' ').strip()


def plural(n, rule):
    if rule == 'slavic':
        a, b = n % 10, n % 100
        return 'one' if a == 1 and b != 11 else 'few' if 2 <= a <= 4 and not 12 <= b <= 14 else 'many'
    if rule == 'one_other':
        return 'one' if n == 1 else 'other'
    if rule == 'french':
        return 'one' if n in (0, 1) else 'other'
    return 'other'


class Expect:
    """Что должно стоять на страницах — по каталогу игры, без файла данных раздела."""

    def __init__(self):
        sys.path.insert(0, str(ROOT / 'planner'))
        import gamedata
        import craftplan
        import herostats
        self.cat = gamedata.load(str(ROOT / 'catalog' / 'data'))
        self.rules = craftplan.rules(self.cat)
        self.hs = herostats
        self.plan = classes.plan(self.cat)
        self.white = classes.white(self.cat)
        self.layer = {lang: (self.cat.get('lang') or {}).get(lang) or {} for lang in LANGS}
        self.pack = {lang: ((gamedata.names_pack(self.cat, lang) or {}).get('names') or {}) for lang in LANGS if lang != 'en'}
        self.version = (SRC / 'current.txt').read_text(encoding='utf-8').strip()
        self.game = '.'.join(self.version.split('-')[0].split('.')[:3])
        self.words = {lang: json.loads((SRC / ('words.%s.json' % lang)).read_text(encoding='utf-8'))['words'] for lang in LANGS}
        self.rule = {lang: json.loads((ROOT / 'planner' / 'lang' / ('%s.json' % lang)).read_text(encoding='utf-8')).get('plural')
                     for lang in LANGS}
        self.pages = (self.cat.get('craft') or {}).get('pages') or {}
        own = SRC / 'poe2db'
        self.has_page = set(self.pages) | {p.stem for p in own.glob('*.json')}
        # страница без шанса: poe2db не дал ни одного веса (выжимка каталога или раздела: ни одной строки с весом выше флага
        # и без оценки выжимки) — и самоцветы (веса каталога равные, своя оценка)
        # Источников каталога нет (выгрузка для открытого репозитория) — sources = None: у вида «Крафта» вместо выжимки
        # каталога берётся его собранная страница (craft.json: веса poe2db и пометки est оценок в ней те же)
        base = ROOT / 'catalog' / 'sources'
        current = base / 'current.txt'
        self.sources = base / current.read_text(encoding='utf-8').strip() if current.is_file() else None
        digest = {p.stem: p for p in (self.sources / 'poe2db').glob('*.json')} if self.sources is not None else {}
        digest.update({p.stem: p for p in own.glob('*.json')})
        self.blank = set()
        for p in self.plan:
            if p['cls'] == 'Jewel':
                self.blank.add(p['page'])
                continue
            path = digest.get(p['page'])
            if path:
                rows = json.loads(path.read_text(encoding='utf-8')).get('normal') or []
            else:
                rows = ((self.pages.get(p['page']) or {}).get('normal') or []) if self.sources is None else []
            if not any(isinstance(r.get('w'), (int, float)) and r['w'] > 1 and not r.get('est') for r in rows):
                self.blank.add(p['page'])

    def name(self, lang, english):
        if lang == 'en':
            return english
        return (self.layer[lang].get('bases') or {}).get(english) or self.pack[lang].get(english) or english

    def class_word(self, lang, cls):
        if lang == 'en':
            return (self.layer['en'].get('classNames') or {}).get(cls) or cls
        for local, cid in (self.layer[lang].get('classes') or {}).items():
            if cid == cls:
                return local
        return (self.layer[lang].get('classNames') or {}).get(cls) or ''

    def w(self, lang, key, **kv):
        text = self.words[lang][key]
        for k, v in kv.items():
            text = text.replace('{%s}' % k, str(v))
        return text

    def count(self, lang, family, n):
        return self.w(lang, family + plural(n, self.rule[lang]), n=n)

    def classes(self):
        """[(класс, [род])] в порядке первой страницы."""
        out, at = [], {}
        for p in self.plan:
            if p['cls'] not in at:
                at[p['cls']] = len(out)
                out.append((p['cls'], []))
            out[at[p['cls']]][1].append(p)
        return out

    def kind_label(self, lang, cls, p):
        if cls == 'Jewel':
            return self.name(lang, p['kind'])
        names = self.hs._names(self.cat, lang)
        parts = []
        for part in p['kind'].split('_'):
            for sid in self.hs.defence_stats(self.cat, part + '_armour'):
                word = (names.get(sid) or (sid, sid))[1]
                if word not in parts:
                    parts.append(word)
        low = lambda x: x if lang in ('de', 'ja', 'ko', 'th', 'tr') or x.isupper() else x[0].lower() + x[1:]   # noqa: E731
        if len(parts) == 1:
            return parts[0]
        if len(parts) == 2:
            return self.w(lang, 'two', a=parts[0], b=low(parts[1]))
        return self.w(lang, 'three', a=parts[0], b=low(parts[1]), c=low(parts[2]))

    def slug(self, cls):
        return re.sub(r'[^a-z0-9]+', '-', self.class_word('en', cls).lower()).strip('-')

    def well(self, lang):
        name = ((self.layer[lang].get('ui') or {}).get('well')) or ((self.layer['en'].get('ui') or {}).get('well'))
        first, _, rest = name.partition(' ')
        return first.lower() + ' ' + rest if rest and first in {'The', 'Der', 'Die', 'Das', 'El', 'La', 'Los', 'Las', 'Le', 'Les',
                                                                    'O', 'A', 'Os', 'As'} else name

    def lords(self, kinds):
        lv = [m.get('lvl') or 0 for p in kinds for m in (self.page(p['page']) or {}).get('desecrated') or () if m.get('lord')]
        return min(lv) if lv else None

    def page(self, name):
        if name in self.pages:
            return self.pages[name]
        path = SRC / 'poe2db' / ('%s.json' % name)
        return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else None


def index_problems(lang, page, want, plant):
    bad = []
    if plant == 'game' and lang == 'ru':
        page = page.replace(' · ' + want.w(lang, 'game', game=want.game), '')
    if plant == 'tile' and lang == 'ru':
        page = re.sub(r'<a class="md-tile".*?</a>', '', page, count=1, flags=re.S)
    meta = re.search(r'<p class="boss-meta">(.*?)</p>', page, re.S)
    every = want.classes()
    need = ' · '.join([want.count(lang, 'classes_', len(every)), want.w(lang, 'game', game=want.game)])
    if not meta or text_of(meta.group(1)) != need:
        bad.append('%s: строка под заголовком «%s», а нужно «%s»' % (lang, text_of(meta.group(1)) if meta else '—', need))
    tiles = re.findall(r'<a class="md-tile" href="([^"]+)"[^>]*>(.*?)</a>', page, re.S)
    if [href for href, _ in tiles] != ['%s/' % want.slug(cls) for cls, _ in every]:
        bad.append('%s: плитки первой страницы не те или не в том порядке: %d из %d' % (lang, len(tiles), len(every)))
    for (href, body), (cls, kinds) in zip(tiles, every):
        name = re.search(r'<span class="map-name">(.*?)</span>', body)
        if not name or text_of(name.group(1)) != want.class_word(lang, cls):
            bad.append('%s: плитка %s — «%s», а класс в игре «%s»' % (lang, cls, text_of(name.group(1)) if name else '—',
                                                                       want.class_word(lang, cls)))
        note = re.search(r'<span class="md-kinds">(.*?)</span>', body)
        need_note = want.count(lang, 'jewel_kinds_', len(kinds)) if cls == 'Jewel' else \
            want.count(lang, 'kinds_', len(kinds)) if len(kinds) > 1 else ''
        if (text_of(note.group(1)) if note else '') != need_note:
            bad.append('%s: плитка %s — подпись «%s», нужно «%s»' % (lang, cls, text_of(note.group(1)) if note else '', need_note))
        for src in re.findall(r'src="\.\./(?:\.\./)?(assets/mods/[^"]+)"', body):
            if not (OUT / src).is_file():
                bad.append('%s: плитка %s — нет картинки %s' % (lang, cls, src))
        if not (OUT / (DIRS[lang] + 'mods/' + href + 'index.html')).is_file():
            bad.append('%s: плитка %s ведёт на %s — страницы нет' % (lang, cls, href))
    return bad


def class_problems(lang, cls, kinds, page, want, plant):
    bad = []
    if plant == 'kind' and lang == 'ru' and cls == 'Helmet':
        labels = re.findall(r'(<button type="button" class="ls-btn[^"]*" data-k="[^"]+" aria-pressed="[^"]+">)([^<]*)(</button>)', page)
        if len(labels) > 1:
            page = page.replace(labels[0][1] + labels[0][2], '\0', 1).replace(labels[1][1] + labels[1][2], labels[0][1] + labels[1][2], 1)
            page = page.replace('\0', labels[1][1] + labels[0][2], 1)
            page = page.replace(labels[0][0] + labels[1][2], labels[1][0] + labels[1][2], 1)
    if plant == 'places' and lang == 'ru' and cls == 'Helmet':
        page = re.sub(r'(до )(\d)', lambda m: m.group(1) + str(int(m.group(2)) + 1), page, count=1)
    h1 = re.search(r'<h1>(.*?)</h1>', page, re.S)
    if not h1 or text_of(h1.group(1)) != want.class_word(lang, cls):
        bad.append('%s %s: заголовок «%s»' % (lang, cls, text_of(h1.group(1)) if h1 else '—'))
    meta = re.search(r'<p class="boss-meta"><a href="\.\./">(.*?)</a> · (.*?)</p>', page, re.S)
    if not meta or text_of(meta.group(1)) != want.w(lang, 'name') or text_of(meta.group(2)) != want.w(lang, 'game', game=want.game):
        bad.append('%s %s: строка под заголовком — не ссылка на первую страницу с версией игры %s' % (lang, cls, want.game))
    buttons = [(k, text_of(t)) for k, t in re.findall(r'data-k="([^"]+)" aria-pressed="[^"]+">([^<]*)</button>', page)]
    need = [(p['kind'], want.kind_label(lang, cls, p)) for p in kinds] if len(kinds) > 1 else []
    if buttons != need:
        bad.append('%s %s: кнопки вида защиты %s, нужно %s' % (lang, cls, buttons[:3], need[:3]))
    sides = re.findall(r'data-s="([PS])" aria-pressed="[^"]+" data-w="[^"]*">([^<]*)</button>', page)
    if [(s, text_of(t)) for s, t in sides] != [('P', want.w(lang, 'prefixes')), ('S', want.w(lang, 'suffixes'))]:
        bad.append('%s %s: кнопки сторон %s' % (lang, cls, sides))
    ticks = re.findall(r'<button type="button" class="ls-btn md-tk on" data-m="(orb|ess|des)" aria-pressed="true">(.*?)</button>', page, re.S)
    if [m for m, _ in ticks] != ['orb', 'ess', 'des'] or not all('<img' in body for _, body in ticks):
        bad.append('%s %s: три способа с картинками — нет' % (lang, cls))
    facts = re.search(r'<dl class="facts emo-facts md-facts" id="facts">(.*?)</dl>', page, re.S)
    rows = re.findall(r'<dt class="k">(.*?)</dt><dd class="v">(.*?)</dd>', facts.group(1), re.S) if facts else []
    pg = want.page(kinds[0]['page']) or {}
    slots = dict(want.rules.get('slots') or {}, **(pg.get('slots') or {}))
    bone = next((k for k, r in (want.rules.get('bones') or {}).items() if cls in (r.get('classes') or ())), None)
    lord = want.lords(kinds)
    need_rows = [(want.w(lang, 'f_places_k'), want.w(lang, 'f_places', magic=slots.get('magic', 1), rare=slots.get('rare', 3))),
                 (want.w(lang, 'f_orb_k'), want.w(lang, 'f_orb')),
                 (want.w(lang, 'f_ess_k'), want.w(lang, 'f_ess')),
                 (want.w(lang, 'f_des_k'), want.w(lang, 'f_des', bone=want.w(lang, BONE_WORDS.get(bone, 'bone_rib')), well=want.well(lang))
                  + (want.w(lang, 'f_des_lord', n=lord) if lord else ''))]
    blank = [p['kind'] or '' for p in kinds if p['page'] in want.blank]
    if blank:
        need_rows.append((want.w(lang, 'f_chance_k'), want.w(lang, 'f_chance_none')))
    got_rows = [(text_of(k), text_of(v)) for k, v in rows]
    if got_rows != need_rows:
        bad.append('%s %s: строки правил не те: %s' % (lang, cls, [g for g, n in zip(got_rows, need_rows) if g != n][:2] or len(got_rows)))
    for p in kinds:
        for side in 'PS':
            hid = ('%s-%s' % (p['kind'] or 'all', side)).lower()
            sec = re.search(r'<section class="blk rec-sec uq-sec md-sec" id="%s" data-k="%s" data-s="%s".*?</section>' % (
                re.escape(hid), re.escape(p['kind'] or ''), side), page, re.S)
            if not sec:
                bad.append('%s %s: нет таблицы вида %s, сторона %s' % (lang, cls, p['kind'], side))
                continue
            # колонка «Шанс» — там и только там, где у вида есть веса poe2db
            if ('class="c-pct"' in sec.group(0)) == (p['page'] in want.blank):
                bad.append('%s %s: у вида %s, сторона %s, колонка «Шанс» %s' % (
                    lang, cls, p['kind'], side, 'есть, а весов poe2db нет' if p['page'] in want.blank else 'пропала'))
    if text_of((re.search(r'<p class="quiet md-source">(.*?)</p>', page, re.S) or [None, ''])[1] or '') != want.w(lang, 'source'):
        bad.append('%s %s: нет строки об источниках' % (lang, cls))
    for src in set(re.findall(r'src="(?:\.\./)+(assets/mods/[^"]+)"', page)):
        if not (OUT / src).is_file():
            bad.append('%s %s: нет картинки %s' % (lang, cls, src))
    return bad


# --- строки таблиц: против общего расчёта программы ------------------------------------------------------------------
class Shared:
    """modsref.side_rows (planner/modsref.py; пока его не перенесли — из набора правок задания 1) на страницах весов
    раздела — что должно стоять в строках таблиц. Страницы весов — те, из которых собран раздел (data.py: build_pages,
    без файла данных: тот же путь каталога). Нет функции — строки не сверяются (сказано в выводе)."""

    def __init__(self, want):
        self.want = want
        live = ROOT / 'planner' / 'modsref.py'
        staged = ROOT / 'work' / 'mods' / 'reports' / 'Задание 1 — правки' / 'files' / 'modsref.py'
        path = live if live.is_file() else staged
        self.mr = load('modsref_check', path) if path.is_file() else None
        if self.mr is not None and not hasattr(self.mr, 'side_rows'):
            self.mr = None
        self.path = path
        self.pages = None
        # набор ступеней каждой страницы весов по таблице игры: Counter((сторона, статы через пробел, уровень)) — тем же
        # правилом, что собирает страницы data.py (game_set_of по меткам каждой падающей базы вида)
        # Без источников каталога (game.sources — None, выгрузка для открытого репозитория) таблицы игры нет: набор
        # ступеней не сверяется (game_sets — None), а страницы весов есть только у видов каталога
        data = load('mods_data_check', HERE / 'data.py')
        game = data.Catalogue()
        self.game_sets = None
        # набор сущностей и сплавов каждого вида по таблице игры (правило ведущей 17.12.2026): Counter((сторона, статы через
        # пробел, название по-английски)) — исходы таблицы игры на классе (data.essence_rows по выжимке src/mods/game — тот
        # же набор, из которого собраны страницы); у сущности с несколькими исходами — исход, что бывает на базах вида
        # (craftplan.base_page: так их показывает страница). Без источников каталога — не сверяется (ess_sets — None);
        # источники есть, а выжимки версии каталога нет — ess_table — None, проверка красная
        self.ess_sets, self.ess_table, self.ess_game = None, None, game.version.split('-')[0]
        # набор очернённых свойств (строк владык) каждого вида по таблице игры: Counter((сторона, статы через пробел, владыка —
        # ключ data.LORDS, уровень)) — тем же правилом, что набор ступеней; у самоцвета строк владык нет. Без источников
        # каталога — не сверяется (lord_sets — None)
        self.lord_sets = None
        self.lord_names = {lang: {key: ' '.join(str(game.lord(lang, en)).split()) for key, en in data.LORDS} for lang in LANGS}
        if game.sources is not None:
            table = json.loads((game.sources / 'mods.json').read_text(encoding='utf-8'))
            white = classes.white(game.cat)
            self.game_sets = {}
            for p in classes.plan(game.cat):
                mods = data.normal_mods(table, 'misc' if p['cls'] == 'Jewel' else 'item')
                self.game_sets[p['page']] = Counter(
                    ('P' if mods[i]['generation_type'] == 'prefix' else 'S', ' '.join(s['id'] for s in mods[i].get('stats') or ()),
                     mods[i].get('required_level') or 1) for i in data.game_set_of(game.gd, mods, data.kind_tagsets(white, p)))
            lords = data.normal_mods(table, 'desecrated')
            self.lord_sets = {p['page']: Counter() if p['cls'] == 'Jewel' else Counter(
                ('P' if lords[i]['generation_type'] == 'prefix' else 'S', ' '.join(s['id'] for s in lords[i].get('stats') or ()),
                 data.lord_of(lords[i]), lords[i].get('required_level') or 1)
                for i in data.game_set_of(game.gd, lords, data.kind_tagsets(white, p))) for p in classes.plan(game.cat)}
            self.ess_table = data.game_tables(game.version)
            self.ess_sets = {}
            if self.ess_table is not None:
                sys.path.insert(0, str(ROOT / 'planner'))
                import craftplan
                for p in classes.plan(game.cat):
                    recs = [dict(r, st=[[s['id'], s.get('min'), s.get('max')] for s in table[r['id']].get('stats') or ()])
                            for r in data.essence_rows(self.ess_table, table, p['cls'])]
                    view = craftplan.base_page(game.cat, {'class': p['cls'], 'essence': recs}, data.kind_tagsets(white, p))
                    self.ess_sets[p['page']] = Counter((r['side'], ' '.join(s[0] for s in r['st']), r['essence'])
                                                       for r in view.get('essence') or () if r.get('side') in ('P', 'S'))
        self.cat = game.cat
        if self.mr is not None:
            if game.sources is not None:
                got = data.build_pages(game, classes.plan(game.cat))
                self.pages, self.blank = got[0], set(got[6]) | {p['page'] for p in classes.plan(game.cat) if p['cls'] == 'Jewel'}
            else:
                # страницы «Крафта» и самоцветы: у них страница раздела равна странице каталога (в рабочей папке это
                # видно в выводе data.py: «страниц, равных странице «Крафта» программы целиком»)
                have = (game.cat.get('craft') or {}).get('pages') or {}
                self.pages = {p['page']: have[p['page']] for p in classes.plan(game.cat) if p['page'] in have}
                self.blank = set(want.blank)
            sys.path.insert(0, str(ROOT / 'planner'))
            import craftdesk
            import i18n
            self.words = lambda p, lang: str(i18n.to(craftdesk.luck_words(p), lang)) if p else ''   # noqa: E731
        self.memo = {}
        self.by_key = {}

    def records(self, page, key):
        """Записи страницы весов, что дают строку с ключом key (статы через пробел): все части страницы."""
        if page not in self.by_key:
            index = {}
            pg = self.pages[page]
            for part in ('normal', 'essence', 'perfect_essence', 'desecrated', 'reveal', 'crafted'):
                if not isinstance(pg.get(part), list):
                    continue
                for m in pg[part]:
                    if isinstance(m, dict):
                        index.setdefault(' '.join(s[0] for s in m.get('st') or ()), []).append(m)
            self.by_key[page] = index
        return self.by_key[page].get(key) or []

    def has_line(self, lang, rec, cut=None):
        """Есть ли у записи строка игры на языке lang: у каждой строки свойства (lines) — написание в слое языка каталога
        (stats; у свойства с отрицательными числами годится и less). cut — (язык, ключ строки): подложенная ошибка."""
        lines = rec.get('lines') or []
        if not lines:
            return False
        layer = (self.cat.get('lang') or {}).get(lang) or {}
        for key in lines:
            if cut and cut == (lang, key):
                return False
            spell = (layer.get('stats') or {}).get(key) or (layer.get('less') or {}).get(key)
            spell = spell[0] if isinstance(spell, list) and spell else spell
            if not isinstance(spell, str) or not spell:
                return False
        return True

    def rows(self, page, side, tags, lang):
        """[(key, shape, tiers [(значения, уровень)], сущности [(название, значения)], владыки [(имя, значения, уровень)],
        очернённые [(значения, уровень)], шанс при любом уровне, шаги [(уровень, шанс)])] — как их покажет страница."""
        key = (page, side, lang)
        if key in self.memo:
            return self.memo[key]
        mr, pg = self.mr, self.pages[page]
        blank = page in self.blank
        steps, anyp = {}, {}
        if not blank:
            levels = sorted({m['lvl'] for m in pg.get('normal') or () if m.get('side') == side and (m.get('w') or 0) > 0})
            for lvl in levels:
                for r in mr.side_rows(self.cat, pg, side, tags, lang='en', ilvl=lvl)['rows']:
                    if r.get('share'):
                        steps.setdefault(r['key'], []).append((lvl, r['share']))
            anyp = {r['key']: r.get('share') for r in mr.side_rows(self.cat, pg, side, tags, lang='en')['rows']}
        out = []
        for r in mr.side_rows(self.cat, pg, side, tags, lang=lang)['rows']:
            orb = r.get('orb') or {}
            tiers = [(' '.join(v for v in t['v']), t['lvl']) for t in sorted((orb.get('now') or []) + (orb.get('more') or []),
                                                                         key=lambda t: -t['lvl'])]
            ess = [(g['name'], ' · '.join(v for v in g['v'] if v)) for f in r.get('ess') or () for g in f['grades']]
            lords = [(b['lord'] + (' (%s)' % b['omen'] if b.get('omen') else ''), ' · '.join(v for v in b['v'] if v), b['lvl'])
                     for b in r.get('bone') or () if b.get('lord')]
            des = [(' · '.join(v for v in b['v'] if v), b['lvl']) for b in r.get('bone') or () if not b.get('lord')]
            chance, by = '', []
            if not blank and tiers:
                chance = self.words(anyp.get(r['key']), lang)
                last = None
                for lvl, p in steps.get(r['key']) or ():
                    text = self.words(p, lang)
                    if text != last:
                        by.append((lvl, text))
                        last = text
            sp = lambda x: ' '.join(str(x).split())       # noqa: E731 — пробелы как их покажет страница: перевод строки
            #   внутри строки игры, двойной пробел, пробел в начале значения — один пробел или ничего
            out.append((r['key'], [sp(x) for x in r['shape']], [(sp(v), lv) for v, lv in tiers], [(sp(n), sp(v)) for n, v in ess],
                        [(sp(n), sp(v), lv) for n, v, lv in lords], [(sp(v), lv) for v, lv in des], chance, by))
        self.memo[key] = out
        return out


INNER = r'((?:<span class="nb">[^<]*</span>|[^<])*)'          # текст с подсветкой чисел внутри (nb), без других меток


def page_rows(section):
    """Строки таблицы со страницы — в том же виде, что Shared.rows."""
    out = []
    for tr in re.findall(r'<tr data-r="([^"]*)"(?: data-c="([^"]*)")?>(.*?)</tr>', section, re.S):
        key, steps, body = html.unescape(tr[0]), html.unescape(tr[1] or ''), tr[2]
        shape = [text_of(x) for x in re.findall(r'<span class="map-name">' + INNER + '</span>', body)]
        tiers = [(text_of(b.replace('<br>', ' ')), int(lv)) for lv, b in re.findall(
            r'<span class="md-t" data-l="(\d+)"><b>((?:<span class="nb">[^<]*</span>|<br>|[^<])*)</b><i>', body)]
        ess = [(text_of(n), text_of(v)) for n, v in re.findall(
            r'<div class="md-way" data-m="ess">.*?<span class="md-wn">([^<]*)</span><span class="md-wv">' + INNER + '</span>', body, re.S)]
        lords = [(text_of(n), text_of(v), int(lv)) for lv, n, v in re.findall(
            r'<div class="md-way" data-m="des" data-l="(\d+)">.*?<span class="md-wn">([^<]*)</span><span class="md-wv">' + INNER + '</span>',
            body, re.S)]
        des = [(text_of(v), int(lv)) for lv, v in re.findall(
            r'<div class="md-way" data-m="des" data-l="(\d+)">(?:(?!md-wn).)*?<span class="md-wv">' + INNER + '</span>', body, re.S)]
        pct = re.search(r'<td class="c-pct">(.*?)</td>', body, re.S)
        by = [(int(x.split(':', 1)[0]), x.split(':', 1)[1]) for x in steps.split('|')] if steps else []
        out.append((key, shape, tiers, ess, lords, des, text_of(pct.group(1)) if pct else '', by))
    return out


def rows_problems(lang, cls, kinds, page, shared, plant, compared):
    """Строки каждой таблицы страницы класса — против общего расчёта: тип, ступени с уровнями, сущности, владыки,
    очернённые свойства самоцвета, шанс при любом уровне и шаги шанса по уровню предмета. Вид, у которого страницы весов
    нет (без источников каталога — все виды не из каталога), не сверяется. compared — [строк страницы] сверенного."""
    bad = []
    # подложенная ошибка row — другое значение ступени в первой сверяемой таблице страницы шлемов (без источников каталога
    # сверяются не все виды: в таблице вида, который не сверяется, её никто бы не искал)
    spoil = plant == 'row' and lang == 'ru' and cls == 'Helmet'
    for p in kinds:
        if p['page'] not in shared.pages:
            continue
        tags = next(k['tags'] for c in shared.want_table if c['cls'] == cls for k in c['kinds'] if k['page'] == p['page'])
        for side in 'PS':
            hid = ('%s-%s' % (p['kind'] or 'all', side)).lower()
            sec = re.search(r'<section class="blk rec-sec uq-sec md-sec" id="%s".*?</section>' % re.escape(hid), page, re.S)
            if not sec:
                continue
            body = sec.group(0)
            if spoil:
                body, hit = re.subn(r'(<span class="md-t" data-l="\d+"><b>(?:<span class="nb">)?)\+(\d)',
                                    lambda m: m.group(1) + '+' + str((int(m.group(2)) + 1) % 10), body, count=1)
                spoil = not hit
            mine = page_rows(body)
            compared[0] += len(mine)
            need = shared.rows(p['page'], side, tags, lang)
            if len(mine) != len(need):
                bad.append('%s %s %s %s: строк %d, а расчёт даёт %d' % (lang, cls, p['kind'], side, len(mine), len(need)))
                continue
            for got, want in zip(mine, need):
                if got != want:
                    field = next(n for n, a, b in zip(('key', 'тип', 'ступени', 'сущности', 'владыки', 'очернение', 'шанс',
                                                         'шаги шанса'), got, want) if a != b)
                    bad.append('%s %s %s %s: строка «%s» — %s не те: %s, нужно %s' % (
                        lang, cls, p['kind'], side, ' / '.join(want[1]), field, str(got[('key', 'тип', 'ступени', 'сущности',
                        'владыки', 'очернение', 'шанс', 'шаги шанса').index(field)])[:120], str(want[('key', 'тип', 'ступени',
                        'сущности', 'владыки', 'очернение', 'шанс', 'шаги шанса').index(field)])[:120]))
                    break
    return bad


def lines_problems(lang, cls, kinds, shared, plant, missing, english_ok):
    """У каждой строки каждой таблицы — строка игры на языке страницы (тип свойства из слоя языка каталога, не текст poe2db и
    не имя свойства). Строка без неё копится в missing {ключ: {(язык, страница весов, сторона)}}; замечание — одно на
    тип. Правило ведущей (дополнение 2 к заданию 2): пока каталог эти строки не знает, проверка красная, и раздел в таком
    виде не выкладывается. Сверка — по каждой строке типа (у свойства их бывает две: «больше урона чар» и мана жезла):
    строка, совпавшая с английской на том же месте, — не ошибка, только если её ключ (lines записей на том же месте)
    назван в gameEnglish слоя этого языка: у самой игры строки этого языка нет, клиент пишет английскую (решение ведущей,
    дополнение 4); такие копятся в english_ok {ключ строки: {язык}}."""
    cut = ('ru', 'base_maximum_life') if plant == 'line' else None
    told = set((shared.cat.get('lang') or {}).get(lang, {}).get('gameEnglish') or ())
    if plant == 'english' and lang == 'ru':
        told.discard('base_chance_to_pierce_%')
    bad = []
    for p in kinds:
        if p['page'] not in shared.pages:         # вид без страницы весов (нет источников каталога) — как в rows_problems
            continue
        tags = next(k['tags'] for c in shared.want_table if c['cls'] == cls for k in c['kinds'] if k['page'] == p['page'])
        for side in 'PS':
            english = {row[0]: row[1] for row in shared.rows(p['page'], side, tags, 'en')} if lang != 'en' else {}
            for row in shared.rows(p['page'], side, tags, lang):
                recs = shared.records(p['page'], row[0])
                ok = bool(recs) and all(shared.has_line(lang, r, cut) for r in recs)
                # строка есть, но английская (у слоя языка бывает строка, взятая по-английски): годится только та, у
                # которой у игры нет строки этого языка (gameEnglish)
                en = english.get(row[0]) or []
                for i, line in enumerate(row[1]):
                    if lang == 'en' or i >= len(en) or line != en[i] or not any(ch.isalpha() for ch in line):
                        continue
                    keys = {r['lines'][i] if len(r.get('lines') or ()) == len(row[1]) else None for r in recs}
                    if keys and None not in keys and keys <= told:
                        for key in keys:
                            english_ok.setdefault(key, set()).add(lang)
                    else:
                        ok = False
                if not ok:
                    missing.setdefault(row[0], set()).add((lang, p['page'], side))
    return bad


def set_problems(lang, cls, kinds, page, shared, plant, counted):
    """Набор обычных свойств каждого вида страницы класса — ступени сфер всех строк обеих сторон — против таблицы игры
    для всех падающих баз вида (Shared.game_sets: data.py game_set_of): ни одной ступени меньше и ни одной лишней.
    Ловит потерю, когда расчёт строк режет страницу класса метками одной базы (дополнение 4: у самострелов ушли бы
    ступени умений гранат — метка их базы есть не у всех баз). counted — [страниц весов, ступеней] сверенного."""
    bad = []
    if plant == 'set' and lang == 'ru' and cls == 'Crossbow':
        page = re.sub(r'<tr data-r="[^"]*grenade[^"]*"[^>]*>.*?</tr>', '', page, flags=re.S)
    for p in kinds:
        want = shared.game_sets.get(p['page'])
        if want is None:
            bad.append('набор ступеней: %s %s %s — страницы весов %s нет в плане классов' % (lang, cls, p['kind'], p['page']))
            continue
        got = Counter()
        for side in 'PS':
            hid = ('%s-%s' % (p['kind'] or 'all', side)).lower()
            sec = re.search(r'<section class="blk rec-sec uq-sec md-sec" id="%s".*?</section>' % re.escape(hid), page, re.S)
            for row in page_rows(sec.group(0)) if sec else ():
                for _vals, lvl in row[2]:
                    got[(side, row[0], lvl)] += 1
        counted[0] += 1
        counted[1] += sum(got.values())
        lost, extra = want - got, got - want
        if lost or extra:
            def few(c):
                keys = sorted(c)
                return ', '.join('%s %s ур. %d%s' % (s, k, lv, ' ×%d' % c[(s, k, lv)] if c[(s, k, lv)] > 1 else '')
                                 for s, k, lv in keys[:4]) + (' и ещё %d' % (len(keys) - 4) if len(keys) > 4 else '')
            bad.append('набор ступеней: %s %s %s (%s) — по таблице игры %d, на странице %d; нет %d%s; лишних %d%s' % (
                lang, cls, p['kind'] or '—', p['page'], sum(want.values()), sum(got.values()), sum(lost.values()),
                ' (%s)' % few(lost) if lost else '', sum(extra.values()), ' (%s)' % few(extra) if extra else ''))
    return bad


# сущность в ячейке «Как получить»: картинка, название, значения (pages.py Pages.row)
ESS_WAY = (r'<div class="md-way" data-m="ess"><img[^>]*><div class="md-wt"><span class="md-wn">([^<]*)</span>'
           r'<span class="md-wv">' + INNER + r'</span></div></div>')


def ess_problems(lang, cls, kinds, page, shared, want, plant, counted):
    """Набор сущностей и сплавов каждого вида страницы класса — против таблицы игры (Shared.ess_sets: data.essence_rows по
    выжимке src/mods/game; у сущности с несколькими исходами — исход, что бывает на базах вида): на каждой стороне каждая
    строка несёт ровно те сущности, что по таблице игры на классе дают её свойство, — ни одной меньше, ни одной лишней.
    Название — словом игры языка страницы (слой языка и пакет названий каталога). Ловит страницу, собранную не по таблице
    игры (у «Ловушек» поля poe2db от 16.12 — до правки игры 1.0.0c — не знали 12 сущностей и сплавов). counted — [таблиц
    видов, сущностей на страницах] сверенного."""
    bad = []
    if plant == 'ess' and lang == 'ru' and cls == 'TrapTool':
        # с русской страницы ловушек уходят сущности битвы, все три ступени (так было до правки игры 1.0.0c)
        gone = {want.name('ru', n) for n in ('Lesser Essence of Battle', 'Essence of Battle', 'Greater Essence of Battle')}
        page = re.sub(ESS_WAY, lambda m: '' if html.unescape(m.group(1)) in gone else m.group(0), page)
    for p in kinds:
        table = shared.ess_sets.get(p['page'])
        if table is None:
            bad.append('набор сущностей: %s %s %s — страницы весов %s нет в плане классов' % (lang, cls, p['kind'], p['page']))
            continue
        need = Counter()
        for (side, key, en), n in table.items():
            need[(side, key, want.name(lang, en))] += n
        got = Counter()
        for side in 'PS':
            hid = ('%s-%s' % (p['kind'] or 'all', side)).lower()
            sec = re.search(r'<section class="blk rec-sec uq-sec md-sec" id="%s".*?</section>' % re.escape(hid), page, re.S)
            for row in page_rows(sec.group(0)) if sec else ():
                for name, _vals in row[3]:
                    got[(side, row[0], name)] += 1
        counted[0] += 1
        counted[1] += sum(got.values())
        lost, extra = need - got, got - need
        if lost or extra:
            def few(c):
                keys = sorted(c)
                return ', '.join('%s «%s» (%s)' % (n, k, s) for s, k, n in keys[:5]) + (
                    ' и ещё %d' % (len(keys) - 5) if len(keys) > 5 else '')
            bad.append('набор сущностей: %s %s %s (%s) — по таблице игры %d, на странице %d; нет %d%s; лишних %d%s' % (
                lang, cls, p['kind'] or '—', p['page'], sum(need.values()), sum(got.values()), sum(lost.values()),
                ' (%s)' % few(lost) if lost else '', sum(extra.values()), ' (%s)' % few(extra) if extra else ''))
    return bad


def lord_problems(lang, cls, kinds, page, shared, plant, counted):
    """Набор очернённых свойств (строк владык) каждого вида страницы класса — против таблицы игры (Shared.lord_sets): на каждой
    стороне ровно те свойства раздела desecrated, что выпадают на падающих базах вида, — статы, владыка (имя — словом игры
    языка страницы), уровень. Ловит строку под id другого свойства: у фокуса, посоха и жезлов до 2026-12-22 стояли прежние
    «увеличение» с весом 0 вместо новых «больше», у щитов — лишняя «сила» вместо «длительности» ослабления. counted —
    [таблиц видов, строк владык] сверенного."""
    bad = []
    if plant == 'lord' and lang == 'ru' and cls == 'Wand':
        # новое свойство владыки Аманаму — снова под статом прежнего (так было до 2026-12-22)
        page = page.replace('data-r="abyss_mod_spell_damage_+%_final_with_spells_that_cost_life"',
                            'data-r="spell_damage_+%_with_spells_that_cost_life"')
    names = shared.lord_names[lang]
    for p in kinds:
        need = shared.lord_sets.get(p['page'])
        if need is None:
            bad.append('набор владык: %s %s %s — страницы весов %s нет в плане классов' % (lang, cls, p['kind'], p['page']))
            continue
        got = Counter()
        for side in 'PS':
            hid = ('%s-%s' % (p['kind'] or 'all', side)).lower()
            sec = re.search(r'<section class="blk rec-sec uq-sec md-sec" id="%s".*?</section>' % re.escape(hid), page, re.S)
            for row in page_rows(sec.group(0)) if sec else ():
                for name, _vals, lvl in row[4]:
                    # подпись строки — имя владыки, а там, где предзнаменование действует, — и оно: «Аманаму (Предзнаменование…)»
                    lord = next((k for k, n in names.items() if name == n or name.startswith(n + ' (')), name)
                    got[(side, row[0], lord, lvl)] += 1
        counted[0] += 1
        counted[1] += sum(got.values())
        lost, extra = need - got, got - need
        if lost or extra:
            def few(c):
                keys = sorted(c, key=str)
                return ', '.join('%s %s (%s, ур. %d)%s' % (s, k, lord, lv, ' ×%d' % c[(s, k, lord, lv)] if c[(s, k, lord, lv)] > 1 else '')
                                 for s, k, lord, lv in keys[:4]) + (' и ещё %d' % (len(keys) - 4) if len(keys) > 4 else '')
            bad.append('набор владык: %s %s %s (%s) — по таблице игры %d, на странице %d; нет %d%s; лишних %d%s' % (
                lang, cls, p['kind'] or '—', p['page'], sum(need.values()), sum(got.values()), sum(lost.values()),
                ' (%s)' % few(lost) if lost else '', sum(extra.values()), ' (%s)' % few(extra) if extra else ''))
    return bad


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    plant = sys.argv[sys.argv.index('--plant') + 1] if '--plant' in sys.argv else ''
    want = Expect()
    every = want.classes()
    shared = Shared(want)
    if shared.mr is not None:
        data = load('mods_data_table', HERE / 'data.py')
        game = data.Catalogue()
        shared.want_table = data.class_table(game, classes.plan(game.cat))
    bad, pages, compared, missing, english_ok, counted = [], 0, [0], {}, {}, [0, 0]
    ess_counted, lord_counted = [0, 0], [0, 0]
    for lang in LANGS:
        path = OUT / (DIRS[lang] + 'mods/index.html')
        if not path.is_file():
            bad.append('%s: нет первой страницы раздела (%s)' % (lang, path))
            continue
        pages += 1
        bad += index_problems(lang, path.read_text(encoding='utf-8'), want, plant)
        for cls, kinds in every:
            path = OUT / (DIRS[lang] + 'mods/%s/index.html' % want.slug(cls))
            if not path.is_file():
                bad.append('%s %s: нет страницы класса' % (lang, cls))
                continue
            pages += 1
            text = path.read_text(encoding='utf-8')
            bad += class_problems(lang, cls, kinds, text, want, plant)
            if shared.game_sets is not None:
                bad += set_problems(lang, cls, kinds, text, shared, plant, counted)
            if shared.ess_sets is not None and shared.ess_table is not None:
                bad += ess_problems(lang, cls, kinds, text, shared, want, plant, ess_counted)
            if shared.lord_sets is not None:
                bad += lord_problems(lang, cls, kinds, text, shared, plant, lord_counted)
            if shared.mr is not None:
                bad += rows_problems(lang, cls, kinds, text, shared, plant, compared)
                lines_problems(lang, cls, kinds, shared, plant, missing, english_ok)
    print('раздел «Свойства»: %d классов, %d видов, %d языков, страниц %d; игра %s' % (
        len(every), sum(len(k) for _, k in every), len(LANGS), pages, want.game))
    # виды, у которых есть страница весов: без источников каталога — только виды каталога; строки остальных не сверялись
    kinds_all = [p for _, kinds in every for p in kinds]
    kinds_got = [p for p in kinds_all if shared.pages is not None and p['page'] in shared.pages]
    part = shared.mr is not None and len(kinds_got) < len(kinds_all)
    some = ''
    if part:
        some = ' — у %d видов из %d: %s' % (len(kinds_got), len(kinds_all), (
            'их страница весов есть в каталоге; у остальных она собирается из таблицы игры, её здесь нет'
            if want.sources is None else 'у остальных страницы весов нет'))
    print('строки таблиц: %s' % ('сверено %d строк с общим расчётом (%s)%s' % (
        compared[0], shared.path.relative_to(ROOT).as_posix(), some)
        if shared.mr is not None else 'не сверены — нет функции side_rows в %s' % shared.path))
    if shared.game_sets is None:
        print('набор ступеней: не сверялся — таблицы игры здесь нет')
    else:
        sets_bad = sum(1 for b in bad if b.startswith('набор ступеней:'))
        print('набор ступеней: %d таблиц видов на %d языках, ступеней сфер %d — %s' % (
            counted[0], len(LANGS), counted[1], 'у каждой ровно набор таблицы игры для всех падающих баз вида' if not sets_bad
            else 'не равен таблице игры: %d замечаний' % sets_bad))
    if shared.ess_sets is None:
        print('набор сущностей: не сверялся — таблицы игры здесь нет')
    elif shared.ess_table is None:
        bad.append('набор сущностей: нет выжимки таблиц игры src/mods/game/essences-%s.json (fetch.py game --from '
                   'work/dat/%s) — сверить не с чем' % (shared.ess_game, shared.ess_game))
        print('набор сущностей: не сверялся — нет выжимки таблиц игры src/mods/game/essences-%s.json' % shared.ess_game)
    else:
        ess_bad = sum(1 for b in bad if b.startswith('набор сущностей:'))
        print('набор сущностей: %d таблиц видов на %d языках, сущностей и сплавов на страницах %d — %s' % (
            ess_counted[0], len(LANGS), ess_counted[1], 'у каждой ровно набор таблицы игры (src/mods/game/essences-%s.json)'
            % shared.ess_game if not ess_bad else 'не равен таблице игры: %d замечаний' % ess_bad))
    if shared.lord_sets is None:
        print('набор владык: не сверялся — таблицы игры здесь нет')
    else:
        lord_bad = sum(1 for b in bad if b.startswith('набор владык:'))
        print('набор владык: %d таблиц видов на %d языках, очернённых свойств на страницах %d — %s' % (
            lord_counted[0], len(LANGS), lord_counted[1], 'у каждой ровно набор таблицы игры для всех падающих баз вида'
            if not lord_bad else 'не равен таблице игры: %d замечаний' % lord_bad))
    if shared.mr is not None:
        if missing:
            langs_hit = sorted({lang for v in missing.values() for lang, _p, _s in v})
            print('строки игры: у %d типов свойств нет строки игры на языке страницы (%s) — %d таблиц на языке; правило '
                  'ведущей: раздел в таком виде не выкладывается, чинит каталог' % (
                      len(missing), ', '.join(langs_hit), len({(pg, sd) for v in missing.values() for _l, pg, sd in v})))
            for key in sorted(missing):
                where = sorted({'%s %s' % (pg, sd) for _l, pg, sd in missing[key]})
                print('  %s — %s' % (key, ', '.join(where)))
                bad.append('строка игры: у типа «%s» нет строки игры (%d языков, %s)' % (
                    key, len({lang for lang, _p, _s in missing[key]}), ', '.join(where)))
        else:
            print('строки игры: у каждой строки %s — строка игры на языке страницы' % (
                'сверенных видов' if part else 'каждой страницы'))
        if english_ok:
            print('  английская строка игры (у игры нет строки этого языка, ключ в gameEnglish слоя; решение ведущей): '
                  '%d пар «строка — язык», %d строк игры' % (sum(len(v) for v in english_ok.values()), len(english_ok)))
            for key in sorted(english_ok):
                print('    %s — %s' % (key, ', '.join(sorted(english_ok[key]))))
    no_page = [p['page'] for _, kinds in every for p in kinds if p['page'] not in want.has_page]
    if no_page:
        print('  страниц весов нет: %s — их таблицы пусты' % ', '.join(no_page))
    if plant:
        # подложенное должно поймать своё: строку игры — проверка строк игры, потерю строк гранат — проверка набора
        # ступеней (сверка строк с расчётом её тоже видит, но та ловит другое); прочее — любым замечанием
        if plant == 'set' and shared.game_sets is None:
            print('подложенная ошибка «set»: ловить нечем — набор ступеней здесь не сверяется (нет catalog/sources)')
            return 1
        if plant == 'ess' and (shared.ess_sets is None or shared.ess_table is None):
            print('подложенная ошибка «ess»: ловить нечем — набор сущностей здесь не сверяется (нет catalog/sources или '
                  'выжимки таблиц игры)')
            return 1
        if plant == 'lord' and shared.lord_sets is None:
            print('подложенная ошибка «lord»: ловить нечем — набор владык здесь не сверяется (нет catalog/sources)')
            return 1
        caught = [b for b in bad if '«base_maximum_life»' in b] if plant == 'line' else \
            [b for b in bad if '«base_chance_to_pierce_%»' in b] if plant == 'english' else \
            [b for b in bad if b.startswith('набор ступеней:')] if plant == 'set' else \
            [b for b in bad if b.startswith('набор сущностей:')] if plant == 'ess' else \
            [b for b in bad if b.startswith('набор владык:')] if plant == 'lord' else bad
        if caught:
            print('подложенная ошибка «%s» поймана: %d замечаний, первое — %s' % (plant, len(caught), caught[0]))
            return 0
        print('подложенная ошибка «%s» НЕ поймана%s' % (
            plant, ' (нет catalog/sources: сверяется не всё, см. строки выше)' if want.sources is None else ''))
        return 1
    for b in bad[:60]:
        print('  ' + b)
    if len(bad) > 60:
        print('  … и ещё %d' % (len(bad) - 60))
    if want.sources is None:
        print('нет catalog/sources (выгрузка для открытого репозитория): сверено то, чему хватает каталога; полная проверка — '
              'в рабочей папке')
    print('замечаний: %d' % len(bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
