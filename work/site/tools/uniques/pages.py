# -*- coding: utf-8 -*-
"""Страница раздела «Уникальные предметы» — для build_site.py: одна страница на каждом языке сайта; вид и слова —
принятого автором макета (2026-12-06: «Да, собирать»).

Из чего. Данные одной версии игры `work/site/src/uniques/data-<версия>.json` (версию называет `current.txt` рядом;
пишет data.py): предметы, белые предметы, источники — всё уже на языках клиента. Слова раздела — `words.<код>.json`.
Картинки — `pics/`: все картинки страницы, уменьшенные до её размера (кладёт `fetch.py shrink`); стили и скрипт —
`uniques.css`, `uniques.js` там же; сборка кладёт их в assets/ сайта (картинки — в assets/uniq/).

Страница: схема Сферы удачи стоит над полем поиска и остаётся на месте, когда что-то ищут; под полем — кнопки вида
предмета, строки правил и три таблицы с одной сеткой колонок «откуда · предмет · что даёт»: сферой удачи (строка —
белый предмет со всеми уникальными, которые из него выходят, через «или»), падают только готовыми (белым предмет не
падает), с боссов и из механик (строка — источник). Всё видно без скрипта; скрипт только прячет лишние строки."""
import html as htmllib
import json
import re
from pathlib import Path

ASSETS = ('uniques.css', 'uniques.js')
RANGE = re.compile(r'[+−-]?\(-?\d+(?:[.,]\d+)?—-?\d+(?:[.,]\d+)?\)%?')
FACTS = ('level', 'chance', 'self', 'boss', 'omens')
FORMS = {'slavic': ('one', 'few', 'many'), 'one_other': ('one', 'other'), 'french': ('one', 'other')}
FAMILIES = ('uniques_',)
# кнопки вида предмета: слово раздела или слово класса из игры (как пишет клиент)
PILLS = (('weapon', 'k_weapon', None), ('offhand', 'k_offhand', None), ('armour', 'k_armour', None), ('amulet', None, 'Amulet'),
         ('ring', None, 'Ring'), ('belt', None, 'Belt'), ('flask', 'k_flask', None), ('jewel', None, 'Jewel'), ('other', 'k_other', None))


def esc(text):
    return htmllib.escape(str(text), quote=True)


def text_html(text):
    """Строка игры для страницы: диапазон «(10—20)%» не рвётся на переносе строки."""
    out, at = [], 0
    for m in RANGE.finditer(text):
        out.append(esc(text[at:m.start()]))
        out.append('<span class="nb">%s</span>' % esc(m.group(0)))
        at = m.end()
    out.append(esc(text[at:]))
    return ''.join(out)


class Section:
    def __init__(self, project, langs, general, sort_key, plural):
        self.project = Path(project)
        self.src = self.project / 'work' / 'site' / 'src' / 'uniques'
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
        self.uniques = self.data['uniques']
        self.bases = self.data['bases']
        self.sources = self.data['sources']
        self.order = {kind: n for n, kind in enumerate(self.data['kinds'])}
        # таблицы: белый предмет → его уникальные; только готовыми; источник → его предметы
        groups = {}
        for u in self.uniques:
            if u['way'] == 'orb':
                groups.setdefault(u['base'], []).append(u)
        self.orb = sorted(groups.items(), key=lambda kv: (self.order[self.bases[kv[0]]['kind']], kv[1][0]['rank'],
                                                         self.bases[kv[0]]['level'], self.bases[kv[0]]['en'].lower()))
        self.drop = sorted((u for u in self.uniques if u['way'] == 'drop'),
                           key=lambda u: (self.order[u['kind']], u['rank'], self.bases[u['base']]['level'], u['en'].lower()))
        self.boss = [(s, [u for u in self.uniques if u['source'] == s['key']]) for s in self.sources]
        # все картинки раздела лежат у него самого: в открытом репозитории папки программы с картинками нет
        own = self.src / 'pics'
        self.pic_file = {}
        for name in {u['icon'] for u in self.uniques} | {b['icon'] for b in self.bases.values()} | {'orb-of-chance', 'omen-of-chance',
                                                                                                'omen-of-the-ancients'}:
            path = own / (name + '.webp')
            if name and path.is_file():
                self.pic_file[name] = path
        self.no_pic = sorted(n for n in {u['icon'] for u in self.uniques} | {b['icon'] for b in self.bases.values()}
                             if n not in self.pic_file)
        # картинки схемы: белый предмет и уникальный из него — первая пара таблицы, у которой обе картинки есть
        self.sample = next(((self.bases[key]['icon'], rows[0]['icon']) for key, rows in self.orb
                            if self.bases[key]['en'] == 'Stellar Amulet'), None) or \
            next(((self.bases[key]['icon'], rows[0]['icon']) for key, rows in self.orb
                  if self.bases[key]['icon'] in self.pic_file and rows[0]['icon'] in self.pic_file), ('', ''))

    # --- чего языку не хватает --------------------------------------------------------------------------------------
    def lacks(self, code):
        """[что не так] — пусто, если у языка есть всё."""
        if code not in self.data['langs']:
            return ['uniques/data-%s.json has no language %s (data.py)' % (self.version, code)]
        own = self.words.get(code)
        if own is None:
            return ['uniques/words.%s.json' % code]
        master = self.words.get('ru') or self.words[self.general]
        forms = FORMS.get(self.plural.get(code), ('other',))
        need = {k for k in master if not k.startswith(FAMILIES)} | {f + form for f in FAMILIES for form in forms}
        miss = sorted(k for k in need if not own.get(k))
        out = ['uniques/words.%s.json: %d word(s) (%s)' % (code, len(miss), ', '.join(miss[:6]))] if miss else []
        gone = [k for k in ('orb-of-chance', 'omen-of-chance', 'omen-of-the-ancients') if k not in self.pic_file]
        if gone:
            out.append('uniques/pics: %d picture(s) (%s) — fetch.py' % (len(gone), ', '.join(gone)))
        return out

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

    def pic(self, name, size, cls):
        if name not in self.pic_file:
            return '<span class="%s none"></span>' % cls
        return ('<img class="%s" src="{{root}}assets/uniq/%s.webp" width="%d" height="%d" alt="" loading="lazy">'
                % (cls, name, size, size))

    def names(self, local, english, extra=''):
        second = '<span class="map-en" lang="en">%s</span>' % esc(english) if english and local != english else ''
        return '<span class="map-name">%s</span>%s%s' % (esc(local), second, extra)

    def level_words(self, code, level, area, tier):
        """С какого места падает: в кампании — уровень области, на картах — тир."""
        if not level or level <= 1:
            return ''
        return self.w(code, tier, n=level - 64) if level >= 65 else self.w(code, area, n=level)

    def gives(self, code, u):
        d = self.lang(code)
        lines = u['lines'][d]
        if lines is None:
            return '<span class="st uq-gap">%s</span>' % esc(self.w(code, 'gap'))
        out = ''.join('<span class="st">%s</span>' % text_html(line) for line in lines)
        if u['random']:
            out += '<span class="st uq-gap">%s</span>' % esc(self.w(code, 'random_more' if lines else 'random_only'))
        return out

    def item_cell(self, code, u, note=''):
        d = self.lang(code)
        return ('<td class="c-item"><span class="uq-u">%s<span class="uq-un">%s</span></span></td>'
                % (self.pic(u['icon'], 56, 'uq-ui'), self.names(u['name'][d], u['en'], note)))

    def search_words(self, code, u_or_base):
        """Слова для поиска, которых нет в строке: класс предмета на языке страницы и по-английски."""
        d = self.lang(code)
        cls = u_or_base['cls']
        return esc(' '.join(x for x in (self.data['terms'][d]['classes'].get(cls), self.data['terms']['en']['classes'].get(cls)) if x))

    # --- таблицы ----------------------------------------------------------------------------------------------------
    def head(self, code, first, second):
        return ('<thead><tr><th scope="col" class="c-from">%s</th><th scope="col" class="c-item">%s</th>'
                '<th scope="col" class="c-gives">%s</th></tr></thead>'
                % (esc(self.w(code, first)), esc(self.w(code, second)), esc(self.w(code, 'th_gives'))))

    def table_orb(self, code):
        d, out = self.lang(code), []
        for key, rows in self.orb:
            base = self.bases[key]
            rows = sorted(rows, key=lambda u: (self.sort_key(u['name'][d], code), u['en']))
            note = self.level_words(code, base['level'], 'from_area', 'from_tier')
            extra = ('<span class="uq-note">%s</span>' % esc(note) if note else '') + \
                ''.join('<span class="uq-own">%s</span>' % text_html(line) for line in base['own'][d])
            left = ('<td class="c-from" rowspan="%d"><span class="uq-b">%s<span class="uq-bn">%s</span></span></td>'
                    % (2 * len(rows) - 1, self.pic(base['icon'], 56, 'uq-bi'), self.names(base['name'][d], base['en'], extra)))
            body = []
            for i, u in enumerate(rows):
                need = ''
                if u['level'] and u['level'] > base['level']:
                    need = '<span class="uq-need">%s</span>' % esc(self.w(code, 'need_level', n=u['level']))
                if i:
                    body.append('<tr class="uq-or"><td colspan="2">%s</td></tr>' % esc(self.w(code, 'or')))
                body.append('<tr data-u="%s">%s%s<td class="c-gives">%s</td></tr>'
                            % (u['slug'], left if not i else '', self.item_cell(code, u, need), self.gives(code, u)))
            out.append('<tbody id="%s" data-k="%s" data-s="%s">\n%s\n</tbody>'
                       % ('w-' + re.sub(r'[^a-z0-9]+', '-', key.lower()).strip('-'), base['kind'], self.search_words(code, base),
                          '\n'.join(body)))
        return '<table class="map-table uq-table" id="t-orb">\n%s\n%s\n</table>' % (self.head(code, 'th_white', 'th_becomes'), '\n'.join(out))

    def table_drop(self, code):
        d, out = self.lang(code), []
        for u in self.drop:
            base = self.bases[u['base']]
            left = ('<td class="c-from uq-off"><span class="uq-b">%s<span class="uq-bn">%s</span></span></td>'
                    % (self.pic(base['icon'], 56, 'uq-bi'),
                       self.names(base['name'][d], base['en'], '<span class="uq-note">%s</span>' % esc(self.w(code, 'no_white')))))
            where = self.level_words(code, u['level'], 'drops_area', 'drops_tier')
            need = '<span class="uq-need">%s</span>' % esc(where) if where else ''
            out.append('<tbody id="%s" data-k="%s" data-s="%s">\n<tr data-u="%s">%s%s<td class="c-gives">%s</td></tr>\n</tbody>'
                       % (u['slug'], u['kind'], self.search_words(code, u), u['slug'], left, self.item_cell(code, u, need),
                          self.gives(code, u)))
        return '<table class="map-table uq-table" id="t-drop">\n%s\n%s\n</table>' % (self.head(code, 'th_white', 'th_item'), '\n'.join(out))

    def source_cell(self, code, s, span):
        d = self.lang(code)
        if s['name_key']:
            local, english = self.w(code, s['name_key']), ''
        else:
            local, english = s['name'][d], s['en']
            if s['also']:
                local = '%s %s %s' % (local, self.w(code, 'and'), s['also'][d])
                english = '%s, %s' % (english, s['also_en'])
        title = '<span class="map-name">%s</span>' % esc(local)
        if s['page']:
            title = '<a class="uq-link" href="../bosses/%s/">%s</a>' % (s['page'], title)
        second = '<span class="map-en" lang="en">%s</span>' % esc(english) if english and english != local else ''
        notes = []
        if s['place']:
            notes.append(s['place'][d])
        if s['note']:
            notes.append(s['note'][d])
        if s['how']:
            # игровое название внутри фразы: как в клиенте языка, с английским в скобках, если они разные; место
            # ({place}) — без английского, как строка места у соседних источников
            filled = {k: (v[d] if v[d] == s['with_en'][k] or k == 'place' else '%s (%s)' % (v[d], s['with_en'][k]))
                      for k, v in s['with'].items()}
            notes.append(self.w(code, s['how'], **filled))
        how = ''.join('<span class="uq-note">%s</span>' % esc(n) for n in notes)
        return '<td class="c-from" rowspan="%d"><span class="uq-src">%s%s%s</span></td>' % (span, title, second, how)

    def table_boss(self, code):
        d, out = self.lang(code), []
        for s, rows in self.boss:
            rows = sorted(rows, key=lambda u: (self.order[u['kind']], u['rank'], self.sort_key(u['name'][d], code), u['en']))
            body = []
            for i, u in enumerate(rows):
                # база неизвестна (уникальный есть в игре, а ни вики, ни poe2db её не называют) — подписи нет
                base = '<span class="uq-note">%s</span>' % esc(u['base_name'][d]) if u['base_name'][d] else ''
                body.append('<tr data-u="%s" data-k="%s" data-s="%s">%s%s<td class="c-gives">%s</td></tr>'
                            % (u['slug'], u['kind'], self.search_words(code, u), self.source_cell(code, s, len(rows)) if not i else '',
                               self.item_cell(code, u, base), self.gives(code, u)))
            out.append('<tbody id="s-%s">\n%s\n</tbody>' % (s['key'], '\n'.join(body)))
        return ('<table class="map-table uq-table by-src" id="t-src">\n%s\n%s\n</table>'
                % (self.head(code, 'th_from', 'th_item'), '\n'.join(out)))

    # --- страница ---------------------------------------------------------------------------------------------------
    def fact(self, key, value):
        return '<div class="row"><dt class="k">%s</dt><dd class="v">%s</dd></div>' % (esc(key), esc(value))

    def scheme(self, code):
        t = self.data['terms'][self.lang(code)]
        en = self.data['terms']['en']
        white, unique = self.sample
        cell = '<li class="uq-cell">%s<span>%s</span></li>'
        flow = [cell % (self.pic(white, 40, 'uq-si'), esc(self.w(code, 's_white'))),
                '<li class="uq-sign" aria-hidden="true">+</li>',
                cell % (self.pic('orb-of-chance', 40, 'uq-si'), esc(t['orb'])),
                '<li class="uq-sign" aria-hidden="true">→</li>',
                cell % (self.pic(unique, 40, 'uq-si'), esc(self.w(code, 's_unique'))),
                # «или» и пустая рамка — одна пара: в узком окне они переносятся вместе
                '<li class="uq-pair"><span class="uq-sign uq-word">%s</span><span class="uq-cell"><span class="uq-gone"></span>'
                '<span>%s</span></span></li>' % (esc(self.w(code, 'or')), esc(self.w(code, 's_gone')))]
        omen = '<li class="uq-omen">%s<span class="uq-on">%s</span><span class="uq-ov">%s</span></li>'
        omens = [omen % (self.pic('omen-of-chance', 40, 'uq-oi'), self.names(t['omen_chance'], en['omen_chance']),
                         esc(self.w(code, 'omen_chance'))),
                 omen % (self.pic('omen-of-the-ancients', 40, 'uq-oi'), self.names(t['omen_ancients'], en['omen_ancients']),
                         esc(self.w(code, 'omen_ancients')))]
        return ('<ol class="uq-flow">\n%s\n</ol>\n<p class="ladder-rule">%s</p>\n<ul class="uq-omens">\n%s\n</ul>'
                % ('\n'.join(flow), esc(self.w(code, 'rule')), '\n'.join(omens)))

    def pills(self, code):
        t = self.data['terms'][self.lang(code)]
        out = ['<button type="button" class="ls-btn on" data-k="" aria-pressed="true">%s</button>' % esc(self.w(code, 'all'))]
        present = {u['kind'] for u in self.uniques}
        for kind, word, cls in PILLS:
            if kind in present:
                label = self.w(code, word) if word else t['classes'].get(cls) or cls
                out.append('<button type="button" class="ls-btn" data-k="%s" aria-pressed="false">%s</button>' % (kind, esc(label)))
        return ''.join(out)

    def page(self, lang):
        code = lang['code']
        name, english = self.w(code, 'name'), (self.words.get('en') or {}).get('name') or 'Unique Items'
        total = len(self.uniques)
        meta = ' · '.join([self.count(code, 'uniques_', total), self.w(code, 'game', game=self.game)])
        facts = [self.fact(self.w(code, 'f_%s_k' % key), self.w(code, 'f_' + key)) for key in FACTS]
        toc = ''.join('<li><a href="#%s">%s</a></li>' % (anchor, esc(self.w(code, 'h_' + anchor))) for anchor in ('orb', 'drop', 'boss'))
        body = '\n'.join([
            '<div class="wrap page boss emo-page uq-page" id="page">',
            '<section class="boss-index-head emo-head">',
            '<h1>%s</h1>' % esc(name),
            '<p class="boss-en" lang="en">%s</p>' % esc(english) if name != english else '',
            '<p class="boss-meta">%s</p>' % esc(meta),
            '</section>',
            '<section class="emo-scheme uq-scheme" id="scheme" aria-label="%s">' % esc(self.data['terms'][self.lang(code)]['orb']),
            self.scheme(code),
            '</section>',
            '<section class="emo-find" id="find">',
            '<input class="boss-search" id="q" type="search" placeholder="%s" aria-label="%s" autocomplete="off" hidden>'
            % (esc(self.w(code, 'search')), esc(self.w(code, 'search'))),
            '<div class="level-switch tier-switch uq-kinds" id="kinds" role="group" aria-label="%s" hidden>%s</div>'
            % (esc(self.w(code, 'kind')), self.pills(code)),
            '<p class="quiet found" id="count" aria-live="polite" data-found="%s" hidden></p>' % esc(self.w(code, 'found')),
            '<p class="quiet found" id="none" hidden>%s</p>' % esc(self.w(code, 'none')),
            '<ul class="toc boss-toc" id="toc">%s</ul>' % toc,
            '</section>',
            '<dl class="facts emo-facts" id="facts">', '\n'.join(facts), '</dl>',
            '<section class="blk rec-sec uq-sec" id="orb" aria-labelledby="orb-h">',
            '<h2 id="orb-h">%s</h2>' % esc(self.w(code, 'h_orb')),
            self.table_orb(code),
            '</section>',
            '<section class="blk rec-sec uq-sec" id="drop" aria-labelledby="drop-h">',
            '<h2 id="drop-h">%s</h2>' % esc(self.w(code, 'h_drop')),
            self.table_drop(code),
            '</section>',
            '<section class="blk rec-sec uq-sec" id="boss" aria-labelledby="boss-h">',
            '<h2 id="boss-h">%s</h2>' % esc(self.w(code, 'h_boss')),
            self.table_boss(code),
            '</section>',
            '</div>'])
        return {'here': lang['dir'] + 'uniques/', 'page': 'uniques', 'alt': 'uniques/',
                'title': self.w(code, 'title', name=name), 'og_title': self.w(code, 'og_title', name=name),
                'description': self.w(code, 'description', n=total, game=self.game),
                'body': '\n'.join(x for x in body.split('\n') if x), 'assets': ['boss.css', 'emotions.css'] + list(ASSETS),
                'count': (len(self.orb), len(self.drop), len(self.boss))}

    def pages(self, lang):
        """Страницы раздела одного языка: [{here, page, title, og_title, description, body, assets, alt}]."""
        return [self.page(lang)]

    # --- файлы раздела в assets/ ------------------------------------------------------------------------------------
    def assets(self, langs):
        """{путь: текст или байты}: стили и скрипт раздела, картинки (только те, что стоят на страницах)."""
        out = {}
        for name in ASSETS:
            out['assets/' + name] = (self.src / name).read_text(encoding='utf-8').replace('\r\n', '\n')
        for name, path in sorted(self.pic_file.items()):
            out['assets/uniq/%s.webp' % name] = path.read_bytes()
        return out
