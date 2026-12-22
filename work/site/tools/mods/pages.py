# -*- coding: utf-8 -*-
"""Страницы раздела «Свойства» — для build_site.py: первая страница (плитки классов по пяти группам и поиск свойства по
всем классам) и страница каждого класса предметов, на каждом языке сайта. Вид и слова — макетов: страница класса —
Макеты 2Б и 3Б (автор: «Да, годится»), первая страница и поиск — Макеты 4 и 5 (решения ведущей).

Из чего. Данные одной версии игры `work/site/src/mods/data-<версия>.json` (версию называет current.txt рядом; пишет
data.py): классы, роды защиты, строки стороны (общий расчёт planner/modsref.py), названия на языках клиента, тексты
шансов. Слова раздела — words.<код>.json. Картинки — pics/ (кладёт fetch.py shrink); стили и скрипт — mods.css, mods.js
там же; сборка кладёт их в assets/ сайта (картинки — в assets/mods/).

Первая страница: заголовок, строка «N классов предметов · игра X.Y.Z», поле поиска, пять групп плиток. Пока поле пусто —
плитки; набран текст — плитки классов с этим словом в названии и таблица свойств «Свойство · Где бывает»: строка —
свойство, справа классы, где оно бывает, со стороной и способом; ссылка ведёт на страницу класса с выбранными видом
защиты, стороной и этим текстом в поле поиска.
Страница класса: вид защиты (кнопки, у классов с несколькими видами), сторона (кнопки), способы (три «да / нет» с
квадратиком), поля «Найти свойство» и «Уровень предмета», строки правил, таблица стороны «Свойство · Как получить ·
Шанс», строка об источниках. Выбор, поиск и уровень — в адресе страницы. Всё содержимое — в HTML; скрипт только
прячет и меняет текст шанса на заранее посчитанный (уровни предмета, где меняется набор, — в данных строки)."""
import html as htmllib
import json
import re
from pathlib import Path

ASSETS = ('mods.css', 'mods.js')
STYLES = ('boss.css', 'emotions.css', 'uniques.css')        # формы раздела «Уникальные предметы» и их основы
FORMS = {'slavic': ('one', 'few', 'many'), 'one_other': ('one', 'other'), 'french': ('one', 'other')}
FAMILIES = ('classes_', 'kinds_', 'jewel_kinds_')
MEANS = (('orb', 'm_orb'), ('ess', 'm_essence'), ('des', 'm_desecrated'))
SIDES = (('P', 'prefixes'), ('S', 'suffixes'))
GROUP_WORDS = {'weapon': 'g_weapon', 'offhand': 'g_offhand', 'armour': 'g_armour', 'jewellery': 'g_jewellery', 'jewel': 'g_jewel'}
BONE_WORDS = {'rib': 'bone_rib', 'jaw': 'bone_jaw', 'collar': 'bone_collar', 'cranium': 'bone_cranium'}
SHY = '\u00ad'          # мягкий перенос в слове раздела (немецкое «Gegenstands­modifikatoren»)
NUMBER = re.compile(r'([+\-−]?\d[\d.,]*(?:[–-]\d[\d.,]*)?%?)')


def esc(text):
    return htmllib.escape(str(text), quote=True)


ARTICLES = {'The', 'Der', 'Die', 'Das', 'El', 'La', 'Los', 'Las', 'Le', 'Les', 'O', 'A', 'Os', 'As'}


def inside(name):
    """Название места игры внутри фразы: артикль в начале — со строчной («then the Well of Souls», «dann der Brunnen der
    Seelen», «puis le Puits des Âmes»); само название — как пишет игра."""
    first, _, rest = name.partition(' ')
    return first.lower() + ' ' + rest if rest and first in ARTICLES else name


def nb(text):
    """Число строки не рвётся на переносе: «+160–179», «21–26%»."""
    out, at = [], 0
    for m in NUMBER.finditer(text):
        out.append(esc(text[at:m.start()]))
        out.append('<span class="nb">%s</span>' % esc(m.group(0)))
        at = m.end()
    out.append(esc(text[at:]))
    return ''.join(out)


class Section:
    def __init__(self, project, langs, general, sort_key, plural):
        self.project = Path(project)
        self.src = self.project / 'work' / 'site' / 'src' / 'mods'
        self.version = (self.src / 'current.txt').read_text(encoding='utf-8').strip()
        self.data = json.loads((self.src / ('data-%s.json' % self.version)).read_text(encoding='utf-8'))
        self.game = self.data['game']
        self.general, self.langs = general, langs
        self.sort_key, self.plural_of = sort_key, plural
        self.plural, self.words = {}, {}
        for lang in langs:
            code = lang['code']
            d = json.loads((self.project / 'planner' / 'lang' / ('%s.json' % code)).read_text(encoding='utf-8'))
            self.plural[code] = d.get('plural') or 'none'
            path = self.src / ('words.%s.json' % code)
            self.words[code] = json.loads(path.read_text(encoding='utf-8')).get('words') if path.is_file() else None
        self.classes = self.data['classes']
        self.by_cls = {c['cls']: c for c in self.classes}
        self.rows = self.data.get('rows') or {}
        self.text = self.data.get('text') or {}
        self._find = {}
        # все картинки раздела лежат у него самого: в открытом репозитории папки программы с картинками нет
        own = self.src / 'pics'
        self.pic_file = {}
        for name in self.wanted_pics():
            path = own / (name + '.webp')
            if name and path.is_file():
                self.pic_file[name] = path
        self.no_pic = sorted(n for n in self.wanted_pics() if n and n not in self.pic_file)

    def wanted_pics(self):
        path = self.src / 'pics-needed.json'
        return set(json.loads(path.read_text(encoding='utf-8'))) if path.is_file() else set()

    # --- чего языку не хватает --------------------------------------------------------------------------------------
    def lacks(self, code):
        """[что не так] — пусто, если у языка есть всё."""
        if code not in self.data['langs']:
            return ['mods/data-%s.json has no language %s (data.py)' % (self.version, code)]
        own = self.words.get(code)
        if own is None:
            return ['mods/words.%s.json' % code]
        master = self.words.get('ru') or self.words[self.general]
        forms = FORMS.get(self.plural.get(code), ('other',))
        need = {k for k in master if not k.startswith(FAMILIES)} | {f + form for f in FAMILIES for form in forms}
        miss = sorted(k for k in need if not own.get(k))
        return ['mods/words.%s.json: %d word(s) (%s)' % (code, len(miss), ', '.join(miss[:6]))] if miss else []

    # --- слова -----------------------------------------------------------------------------------------------------
    def w(self, code, key, **kv):
        text = (self.words.get(code) or {}).get(key)
        if text is None:
            text = self.words[self.general][key]                # только пробная сборка: проверено lacks()
        for k, v in kv.items():
            text = text.replace('{%s}' % k, str(v))
        return text

    def lang(self, code):
        return code if code in self.data['langs'] else self.general

    def count(self, code, family, n):
        return self.w(code, family + self.plural_of(n, self.plural[code]), n=n)

    def term(self, code, english):
        return self.data['terms'][self.lang(code)]['names'].get(english) or english

    def pic(self, name, size, cls, alt=''):
        if name not in self.pic_file:
            return '<span class="%s none"></span>' % cls
        return ('<img class="%s" src="{{root}}assets/mods/%s.webp" width="%d" height="%d" alt="%s" loading="lazy">'
                % (cls, name, size, size, esc(alt)))

    def icon_of(self, english):
        return (self.data.get('icons') or {}).get(english)

    def kind_label(self, code, cls, kind):
        """Вид защиты словами игры: «Энергощит», «Броня и уклонение»; у самоцвета — вид («Рубин»)."""
        d = self.lang(code)
        if cls['cls'] == 'Jewel':
            return kind['name'][d]
        parts = kind['stats'][d]
        if len(parts) == 1:
            return parts[0]
        if len(parts) == 2:
            return self.w(code, 'two', a=parts[0], b=self.low(code, parts[1]))
        return self.w(code, 'three', a=parts[0], b=self.low(code, parts[1]), c=self.low(code, parts[2]))

    def low(self, code, word):
        """Второе название внутри «Броня и уклонение» — со строчной там, где язык так пишет (как правило программы)."""
        if code in ('de', 'ja', 'ko', 'th', 'tr') or not word or word.isupper():
            return word
        return word[0].lower() + word[1:]

    # --- первая страница --------------------------------------------------------------------------------------------
    def tile(self, code, c):
        d = self.lang(code)
        if c['cls'] == 'Jewel':
            note = self.count(code, 'jewel_kinds_', len(c['kinds']))
        elif len(c['kinds']) > 1:
            note = self.count(code, 'kinds_', len(c['kinds']))
        else:
            note = ''
        second = '<span class="map-en" lang="en">%s</span>' % esc(c['en']) if c['name'][d] != c['en'] else ''
        words = ' '.join(dict.fromkeys([c['name'][d], c['en']]))     # порядок слов постоянный: сборка повторяема
        return ('<a class="md-tile" href="%s/" data-s="%s">%s<span class="md-tn"><span class="map-name">%s</span>%s%s</span></a>'
                % (c['slug'], esc(words), self.pic(c['icon'], 56, 'md-ti'), esc(c['name'][d]), second,
                   '<span class="md-kinds">%s</span>' % esc(note) if note else ''))

    def find_table(self, code):
        """Таблица поиска первой страницы: строка — свойство, справа классы, где оно бывает (данные — data.py, find)."""
        d = self.lang(code)
        found = self.find(code)
        out = []
        for n, rec in enumerate(found):
            where = []
            for at in rec['where']:
                c = self.by_cls[at['cls']]
                notes = []
                if at.get('kinds'):
                    notes.append(', '.join(self.low(code, self.kind_label(code, c, k)) if i else self.kind_label(code, c, k)
                                           for i, k in enumerate(x for x in c['kinds'] if x['key'] in at['kinds'])))
                notes.append(self.w(code, 'w_prefix' if at['side'] == 'P' else 'w_suffix'))
                notes.append(', '.join(self.w(code, 'w_' + m) for m in at['means']))
                # страница класса с выбранными видом защиты и стороной; набранный текст поиска скрипт дописывает сам
                href = '%s/?%ss=%s' % (c['slug'], 'k=%s&amp;' % esc(at['kind']) if at.get('kind') else '', at['side'])
                where.append('<div class="md-where">%s<a href="%s">%s</a><span>%s</span></div>'
                             % (self.pic(c['icon'], 36, 'md-ci'), href, esc(c['name'][d]), esc(' · '.join(notes))))
            out.append('<tr data-s="%s"><td class="c-prop">%s</td><td class="c-where">%s</td></tr>'
                       % (esc(rec['q'] + ' ' + rec.get('more', '')), ''.join('<span class="map-name">%s</span>' % nb(s) for s in rec['shape']),
                          ''.join(where)))
        return ('<table class="map-table md-table md-find" id="t-find" hidden><thead><tr><th scope="col" class="c-prop">%s</th>'
                '<th scope="col">%s</th></tr></thead><tbody>\n%s\n</tbody></table>'
                % (esc(self.w(code, 'th_prop')), esc(self.w(code, 'th_where')), '\n'.join(out)))

    def index(self, lang):
        code = lang['code']
        name, english = self.w(code, 'name'), (self.words.get('en') or {}).get('name') or 'Item Modifiers'
        meta = ' · '.join([self.count(code, 'classes_', len(self.classes)), self.w(code, 'game', game=self.game)])
        groups = []
        for group, members in self.data['groups']:
            tiles = [self.tile(code, self.by_cls[cls]) for cls in members]
            if tiles:
                groups.append('<section class="blk rec-sec md-group" id="g-%s" aria-labelledby="g-%s-h"><h2 id="g-%s-h">%s</h2>'
                              '<div class="md-idx">%s</div></section>'
                              % (group, group, group, esc(self.w(code, GROUP_WORDS[group])), ''.join(tiles)))
        body = '\n'.join([
            '<div class="wrap page boss emo-page uq-page md-page md-index" id="page">',
            '<section class="boss-index-head emo-head">',
            '<h1>%s</h1>' % esc(name),
            '<p class="boss-en" lang="en">%s</p>' % esc(english) if name != english else '',
            '<p class="boss-meta">%s</p>' % esc(meta),
            '</section>',
            '<section class="emo-find" id="find">',
            '<input class="boss-search" id="q" type="search" placeholder="%s" aria-label="%s" autocomplete="off" hidden>'
            % (esc(self.w(code, 'search_all')), esc(self.w(code, 'search_all'))),
            '<p class="quiet found" id="count" aria-live="polite" data-found="%s" hidden></p>' % esc(self.w(code, 'found')),
            '<p class="quiet found" id="none" hidden>%s</p>' % esc(self.w(code, 'none')),
            '</section>',
            self.find_table(code),
            '\n'.join(groups),
            '</div>'])
        plain = name.replace(SHY, '')            # мягкий перенос — только в заголовке страницы, не во вкладке и ссылках
        return {'here': lang['dir'] + 'mods/', 'page': 'mods', 'alt': 'mods/',
                'title': self.w(code, 'title', name=plain), 'og_title': self.w(code, 'og_title', name=plain),
                'description': self.w(code, 'description', game=self.game),
                'body': '\n'.join(x for x in body.split('\n') if x), 'assets': list(STYLES) + list(ASSETS)}

    # --- страница класса --------------------------------------------------------------------------------------------
    def fact(self, key, value_html, cls='', attrs=''):
        return '<div class="row%s"%s><dt class="k">%s</dt><dd class="v">%s</dd></div>' % (cls, attrs, esc(key), value_html)

    def facts(self, code, c):
        d = self.lang(code)
        terms = self.data['terms'][d]
        slots = dict(self.data['slots'], **((self.data.get('pageSlots') or {}).get(c['kinds'][0]['page']) or {}))
        bone = c['bone']
        lords = sorted({lvl for k in c['kinds'] for lvl in ((self.data.get('lords') or {}).get(k['page']) or {}).values()})
        lord_sides = {}
        for k in c['kinds']:
            for side in ((self.data.get('lords') or {}).get(k['page']) or {}):
                lord_sides.setdefault(side, set()).add(k['key'] or '')
        des = esc(self.w(code, 'f_des', bone=self.w(code, BONE_WORDS.get(bone, 'bone_rib')), well=inside(terms['well'])))
        if lords:
            # «на предмете от ур. 65 один из трёх — свойство владыки» — там, где у стороны есть свойства владык (скрипт
            # показывает строку по выбранным виду и стороне; без скрипта видна всегда)
            des += '<span class="md-lordnote" data-at="%s">%s</span>' % (
                esc(' '.join('%s:%s' % (k, s) for s, ks in sorted(lord_sides.items()) for k in sorted(ks))),
                esc(self.w(code, 'f_des_lord', n=lords[0])))
        rows = [self.fact(self.w(code, 'f_places_k'), esc(self.w(code, 'f_places', magic=slots.get('magic', 1), rare=slots.get('rare', 3)))),
                self.fact(self.w(code, 'f_orb_k'), esc(self.w(code, 'f_orb'))),
                self.fact(self.w(code, 'f_ess_k'), esc(self.w(code, 'f_ess'))),
                self.fact(self.w(code, 'f_des_k'), des)]
        # вид, у страницы весов которого нет ни одного веса poe2db (у самоцветов веса каталога равные — своя оценка): шанса
        # нет, строка правил говорит это (скрипт показывает её только при таком виде; без скрипта видна всегда)
        blank = [k['key'] or '' for k in c['kinds'] if self.no_chance(k)]
        if blank:
            rows.append(self.fact(self.w(code, 'f_chance_k'), esc(self.w(code, 'f_chance_none')), ' md-blank',
                                  ' data-k="%s"' % esc(' '.join(blank))))
        return '<dl class="facts emo-facts md-facts" id="facts">\n%s\n</dl>' % '\n'.join(rows)

    def no_chance(self, kind):
        return kind['page'] in set(self.data.get('noweights') or ())

    def controls(self, code, c):
        d = self.lang(code)
        out = []
        if len(c['kinds']) > 1:
            label = self.w(code, 'jewel_kind' if c['cls'] == 'Jewel' else 'kind')
            out.append('<div class="level-switch uq-kinds md-pills" id="kinds" role="group" aria-label="%s" hidden>%s</div>' % (
                esc(label), ''.join('<button type="button" class="ls-btn%s" data-k="%s" aria-pressed="%s">%s</button>'
                                    % (' on' if not i else '', esc(k['key']), 'true' if not i else 'false',
                                       esc(self.kind_label(code, c, k))) for i, k in enumerate(c['kinds']))))
        sides = ''.join('<button type="button" class="ls-btn%s" data-s="%s" aria-pressed="%s" data-w="%s">%s</button>'
                        % (' on' if s == 'P' else '', s, 'true' if s == 'P' else 'false', esc(self.w(code, word)), esc(self.w(code, word)))
                        for s, word in SIDES)
        icons = {'orb': self.icon_of(self.data['means']['orb']), 'ess': self.icon_of(self.data['means']['ess']),
                 'des': self.icon_of((self.data['bones'].get(c['bone']) or {}).get('preserved'))}
        ticks = ''.join('<button type="button" class="ls-btn md-tk on" data-m="%s" aria-pressed="true">%s%s</button>'
                        % (m, self.pic(icons[m], 20, 'md-tki'), esc(self.w(code, word))) for m, word in MEANS)
        out.append('<div class="md-row">'
                   '<div class="level-switch uq-kinds md-pills" id="sides" role="group" aria-label="%s" data-found="%s" hidden>%s</div>'
                   '<div class="level-switch uq-kinds md-pills md-ticks" id="means" role="group" aria-label="%s" hidden>%s</div></div>'
                   % (esc(self.w(code, 'side')), esc(self.w(code, 'side_found')), sides, esc(self.w(code, 'means')), ticks))
        # поле уровня предмета: подпись — в самом поле слева от числа и видна и с введённым числом («Уровень предмета: 44»);
        # пусто — «Уровень предмета: любой» (дополнение 3 к заданию 2)
        out.append('<div class="md-in" id="fields" hidden>'
                   '<input class="boss-search" id="q" type="search" placeholder="%s" aria-label="%s" autocomplete="off">'
                   '<label class="boss-search md-lvl" for="lvl"><span class="md-lvlk">%s</span>'
                   '<input id="lvl" type="text" inputmode="numeric" maxlength="3" placeholder="%s" autocomplete="off"></label></div>'
                   % (esc(self.w(code, 'search')), esc(self.w(code, 'search')), esc(self.w(code, 'level_k')),
                      esc(self.w(code, 'level_none'))))
        return '\n'.join(out)

    def rows_of(self, page, side, code):
        """Строки стороны на языке страницы: остов (data.py: pack_rows) и таблицы языка — тип, значения, что пишутся не
        как по-английски, названия, слова шанса. [{key, shape, orb, ess, lords, des, chance}] — вид, что рисует row()."""
        d = self.lang(code)
        t = self.text.get(d) or {}
        names, pct = t.get('names') or {}, t.get('pct') or {}
        out = []
        for i, s in enumerate((self.rows.get(page) or {}).get(side) or ()):
            at = '%s|%s|%d' % (page, side, i)
            over = (t.get('v') or {}).get(at) or {}
            orb = None
            if s.get('orb'):
                vals = over.get('orb') or [x['v'] for x in s['orb']]
                orb = {'tiers': [{'lvl': x['lvl'], 'vals': v} for x, v in zip(s['orb'], vals)]}
            ess = []
            for n, f in enumerate(s.get('ess') or ()):
                vals = (over.get('ess') or [None] * len(s['ess']))[n] or [g['v'] for g in f['grades']]
                ess.append({'removes': f['removes'], 'alloy': f['alloy'],
                            'rows': [{'en': g['en'], 'name': names.get(g['en'], g['en']), 'lvl': g['lvl'], 'vals': v}
                                     for g, v in zip(f['grades'], vals)]})
            lv = over.get('lords') or [x['v'] for x in s.get('lords') or ()]
            lords = [{'name': names.get(x['lord'], x['lord']), 'omen': names.get(x['omen'], x['omen']) if x.get('omen') else None,
                      'lvl': x['lvl'], 'vals': v} for x, v in zip(s.get('lords') or (), lv)]
            dv = over.get('des') or [x['v'] for x in s.get('des') or ()]
            des = [{'lvl': x['lvl'], 'vals': v} for x, v in zip(s.get('des') or (), dv)]
            ch = s.get('chance') or {}
            chance = {'any': pct.get(ch.get('any'), ch.get('any')) if ch.get('any') else '',
                      'by': [[lvl, pct.get(text, text)] for lvl, text in ch.get('by') or ()]} if ch else {}
            out.append({'key': s['key'], 'shape': (t.get('at') or {}).get(at) or (t.get('shape') or {}).get(s['key']) or [],
                        'orb': orb, 'ess': ess, 'lords': lords, 'des': des, 'chance': chance})
        return out

    def find(self, code):
        """Поиск первой страницы: [{q, shape, more, key, where: [{cls, kinds, kind, side, means}]}] — свойство и классы,
        где оно бывает (из тех же строк, что на страницах классов); виды защиты — только если не у всех видов класса;
        способ — сферы, сущность, сплав, очернение."""
        d = self.lang(code)
        if d in self._find:
            return self._find[d]
        found, order = {}, []
        for c in self.classes:
            for kind in c['kinds']:
                for side in ('P', 'S'):
                    for r in self.rows_of(kind['page'], side, d):
                        means = (['orb'] if r.get('orb') else []) + \
                            (['essence'] if any(not f['alloy'] for f in r['ess']) else []) + \
                            (['alloy'] if any(f['alloy'] for f in r['ess']) else []) + \
                            (['desecrated'] if r['lords'] or r['des'] else [])
                        q = ' / '.join(r['shape'])
                        if q not in found:
                            found[q] = {'q': q, 'shape': r['shape'], 'key': r['key'], 'more': set(), 'where': {}}
                            order.append(q)
                        rec = found[q]
                        rec['more'] |= {e['name'] for f in r['ess'] for e in f['rows']} | {x['name'] for x in r['lords']}
                        rec['where'].setdefault((c['cls'], side, tuple(means)), []).append(kind['key'])
        out = []
        for q in sorted(order, key=lambda x: (len(x), x)):
            rec = found[q]
            where = []
            for (cls, side, means), kinds in rec['where'].items():
                every = [k['key'] for k in self.by_cls[cls]['kinds']]
                have = [k for k in every if k in kinds]
                where.append({'cls': cls, 'side': side, 'means': list(means), 'kind': have[0] if have and len(every) > 1 else None,
                              'kinds': have if len(every) > 1 and len(have) < len(every) else []})
            out.append({'q': q, 'shape': rec['shape'], 'key': rec['key'], 'more': ' '.join(sorted(n for n in rec['more'] if n)),
                        'where': where})
        self._find[d] = out
        return out

    def table(self, code, c, kind, side):
        """Таблица стороны одного вида: строки — из данных (data.py, общий расчёт planner/modsref.py)."""
        d = self.lang(code)
        rows = self.rows_of(kind['page'], side, code)
        blank = self.no_chance(kind)
        body = '\n'.join(self.row(code, c, r, blank) for r in rows)
        head = ('<thead><tr><th scope="col" class="c-prop">%s</th><th scope="col" class="c-how">%s</th>%s</tr></thead>'
                % (esc(self.w(code, 'th_prop')), esc(self.w(code, 'th_how')),
                   '' if blank else '<th scope="col" class="c-pct">%s</th>' % esc(self.w(code, 'th_chance'))))
        return '<table class="map-table md-table%s">%s<tbody>\n%s\n</tbody></table>' % (' md-blank' if blank else '', head, body)

    def row(self, code, c, r, blank=False):
        """Строка таблицы — свойство и все способы его получить. Вид записи — data.py (rows)."""
        bone = (self.data['bones'].get(c['bone']) or {}).get('preserved')
        ways = []
        if r.get('orb'):
            cells = ''.join('<span class="md-t" data-l="%d"><b>%s</b><i>%s</i></span>'
                            % (t['lvl'], '<br>'.join(nb(v) for v in t['vals']), esc(self.w(code, 'tier_level', n=t['lvl'])))
                            for t in r['orb']['tiers'])
            ways.append('<div class="md-way top" data-m="orb">%s<div class="md-ts">%s</div></div>'
                        % (self.pic(self.icon_of(self.data['means']['orb']), 36, 'md-wi'), cells))
        for f in r.get('ess') or ():
            for e in f['rows']:
                ways.append('<div class="md-way" data-m="ess">%s<div class="md-wt"><span class="md-wn">%s</span>'
                            '<span class="md-wv">%s</span></div></div>'
                            % (self.pic(self.icon_of(e['en']), 36, 'md-wi'), esc(e['name']), nb(' · '.join(v for v in e['vals'] if v))))
            ways.append('<div class="md-note" data-m="ess">%s</div>' % esc(self.w(code, 'replaces' if f['removes'] else 'to_rare')))
        for lord in r.get('lords') or ():
            ways.append('<div class="md-way" data-m="des" data-l="%d">%s<div class="md-wt"><span class="md-wn">%s</span>'
                        '<span class="md-wv">%s</span><span class="md-wm">%s</span></div></div>'
                        % (lord['lvl'], self.pic(self.icon_of(bone), 36, 'md-wi'),
                           # предзнаменование владыки — рядом с ним, где оно действует (челюсть, ключица), как в блоке
                           # «Возможные свойства» программы: «Аманаму (Предзнаменование властителя)»
                           esc(lord['name'] + (' (%s)' % lord['omen'] if lord.get('omen') else '')),
                           nb(' · '.join(v for v in lord['vals'] if v)), esc(self.w(code, 'lord_level', n=lord['lvl']))))
        for own in r.get('des') or ():
            # очернённые свойства самоцвета (не владык): кость — череп; уровень — только если он выше первого
            ways.append('<div class="md-way" data-m="des" data-l="%d">%s<div class="md-wt"><span class="md-wv">%s</span>%s</div></div>'
                        % (own['lvl'], self.pic(self.icon_of(bone), 36, 'md-wi'), nb(' · '.join(v for v in own['vals'] if v)),
                           '<span class="md-wm">%s</span>' % esc(self.w(code, 'lord_level', n=own['lvl'])) if own['lvl'] > 1 else ''))
        chance = {} if blank else (r.get('chance') or {})
        steps = '|'.join('%d:%s' % (lvl, text) for lvl, text in chance.get('by') or ())
        return ('<tr data-r="%s"%s><td class="c-prop">%s</td><td class="c-how"><div class="md-how">%s</div></td>%s</tr>'
                % (esc(r['key']), ' data-c="%s"' % esc(steps) if steps else '',
                   ''.join('<span class="map-name">%s</span>' % nb(s) for s in r['shape']), ''.join(ways),
                   '' if blank else '<td class="c-pct">%s</td>' % esc(chance.get('any') or '')))

    def class_page(self, lang, c):
        code = lang['code']
        d = self.lang(code)
        name, english = c['name'][d], c['en']
        section_name = self.w(code, 'name')
        sections = []
        for kind in c['kinds']:
            label = self.kind_label(code, c, kind) if len(c['kinds']) > 1 else ''
            for side, word in SIDES:
                hid = '%s-%s' % (kind['key'] or 'all', side)
                sections.append('<section class="blk rec-sec uq-sec md-sec" id="%s" data-k="%s" data-s="%s" aria-labelledby="%s-h">'
                                '<h2 id="%s-h">%s%s</h2>%s</section>'
                                % (esc(hid.lower()), esc(kind['key'] or ''), side, esc(hid.lower()), esc(hid.lower()),
                                   '<span class="md-hk">%s · </span>' % esc(label) if label else '', esc(self.w(code, word)),
                                   self.table(code, c, kind, side)))
        body = '\n'.join([
            '<div class="wrap page boss emo-page uq-page md-page md-class" id="page">',
            '<section class="boss-index-head emo-head">',
            '<h1>%s</h1>' % esc(name),
            '<p class="boss-en" lang="en">%s</p>' % esc(english) if name != english else '',
            '<p class="boss-meta"><a href="../">%s</a> · %s</p>' % (esc(section_name), esc(self.w(code, 'game', game=self.game))),
            '</section>',
            '<section class="emo-find md-controls" id="find">',
            self.controls(code, c),
            '</section>',
            self.facts(code, c),
            '\n'.join(sections),
            '<p class="quiet found md-none" id="none" hidden>%s</p>' % esc(self.w(code, 'none')),
            '<p class="quiet md-source">%s</p>' % esc(self.w(code, 'source')),
            '</div>'])
        plain = section_name.replace(SHY, '')
        return {'here': lang['dir'] + 'mods/%s/' % c['slug'], 'page': 'mods', 'alt': 'mods/%s/' % c['slug'],
                'title': self.w(code, 'class_title', cls=name, name=plain),
                'og_title': self.w(code, 'class_og', cls=name, name=plain),
                'description': self.w(code, 'class_description', cls=name, game=self.game),
                'body': '\n'.join(x for x in body.split('\n') if x), 'assets': list(STYLES) + list(ASSETS)}

    def pages(self, lang):
        """Страницы раздела одного языка: [{here, page, title, og_title, description, body, assets, alt}]."""
        return [self.index(lang)] + [self.class_page(lang, c) for c in self.classes]

    # --- файлы раздела в assets/ ------------------------------------------------------------------------------------
    def assets(self, langs):
        """{путь: текст или байты}: стили и скрипт раздела, картинки (только те, что стоят на страницах)."""
        out = {}
        for name in ASSETS:
            out['assets/' + name] = (self.src / name).read_text(encoding='utf-8').replace('\r\n', '\n')
        for name, path in sorted(self.pic_file.items()):
            out['assets/mods/%s.webp' % name] = path.read_bytes()
        return out
