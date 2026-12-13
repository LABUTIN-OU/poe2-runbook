# -*- coding: utf-8 -*-
"""Страницы раздела «Жидкие эмоции» — для build_site.py: рецепты амулета и самоцветы на каждом языке сайта; вид и
слова — принятого автором макета (2026-12-06; макет убран, когда раздел встал в site/).

Из чего. Данные одной версии игры `work/site/src/emotions/data-<версия>.json` (версию называет `current.txt` рядом;
пишет data.py): эмоции, узлы с рецептами и строками, самоцветы — всё уже на языках клиента. Слова раздела —
`words.<код>.json`. Картинки — `pics/` (кладёт fetch.py), стили и скрипт — `emotions.css`, `emotions.js` там же; сборка
кладёт их в assets/ сайта (картинки — в assets/emo/).

Страница рецептов: схема (лестница эмоций) стоит над полем поиска и остаётся на месте, когда что-то ищут; под полем —
строки правил, узлы, которых нет на дереве, и все рецепты амулета. Всё видно без скрипта: рецепты — строками двух
таблиц; скрипт только прячет лишние строки. Порядок строк — по алфавиту языка страницы."""
import html as htmllib
import json
import re
from pathlib import Path

ASSETS = ('emotions.css', 'emotions.js')
PILLS = (4, 8, 12)                 # кнопки карт: «T1–T4», «T5–T8», «T9–T12» — до какого тира падают все эмоции рецепта
KINDS = ('ruby', 'sapphire', 'emerald', 'diamond')
RANGE = re.compile(r'[+−-]?\(\d+(?:[.,]\d+)?—\d+(?:[.,]\d+)?\)%?')
NAMES = {'bench': "Forgemaster's Bench", 'willow': 'The Withered Willow', 'scream': 'Strugglescream',
         'distorted': 'Distorted Amulet', 'twisted': 'Twisted Amulet', 'mire': 'Loathsome Mire',
         'raven': 'Raven-Touched', 'shard': 'Raven-Touched Shard'}
FACTS = ('drop', 'amulet', 'one', 'corrupt', 'taken', 'jewel', 'where', 'four', 'two', 'raven')
FORMS = {'slavic': ('one', 'few', 'many'), 'one_other': ('one', 'other'), 'french': ('one', 'other')}
FAMILIES = ('emotions_', 'recipes_')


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


def cell_width(words):
    """Ширина ячейки рецепта по самому длинному слову эмоции на языке страницы: 92, 100, 108, 116 или 124 px."""
    need = 0
    for word in words:
        wide = sum(1 for c in word if ord(c) > 0x2e7f)                       # иероглифы, кана, хангыль — вдвое шире
        need = max(need, wide * 14.5 + (len(word) - wide) * 8.0 + 12)
    return next((step for step in (92, 100, 108, 116, 124) if need <= step), 124)


class Section:
    def __init__(self, project, langs, general, sort_key, plural):
        self.project = Path(project)
        self.src = self.project / 'work' / 'site' / 'src' / 'emotions'
        self.version = (self.src / 'current.txt').read_text(encoding='utf-8').strip()
        self.data = json.loads((self.src / ('data-%s.json' % self.version)).read_text(encoding='utf-8'))
        self.game = self.data['game']
        self.general, self.langs = general, langs
        self.sort_key, self.plural_of = sort_key, plural
        self.quotes, self.plural, self.words = {}, {}, {}
        for lang in langs:
            code = lang['code']
            d = json.loads((self.project / 'planner' / 'lang' / ('%s.json' % code)).read_text(encoding='utf-8'))
            self.quotes[code] = d.get('quotes') or '“”'
            self.plural[code] = d.get('plural') or 'none'
            path = self.src / ('words.%s.json' % code)
            self.words[code] = json.loads(path.read_text(encoding='utf-8')).get('words') if path.is_file() else None
        self.emotions = self.data['emotions']
        self.by_key = {e['key']: e for e in self.emotions}
        self.pics = {p.stem for p in (self.src / 'pics').glob('*.webp')}
        self.plain = [n for n in self.data['nodes'] if not n['hidden']]
        self.hidden = [n for n in self.data['nodes'] if n['hidden']]
        # иконки узлов, которых в pics/ ещё нет: такие строки выходят без картинки, сборка называет их число
        self.no_icon = sorted({n['icon'] for n in self.data['nodes'] if n['icon'] and n['icon'] not in self.pics})

    # --- чего языку не хватает --------------------------------------------------------------------------------------
    def lacks(self, code):
        """[что не так] — пусто, если у языка есть всё."""
        if code not in self.data['langs']:
            return ['emotions/data-%s.json has no language %s (data.py)' % (self.version, code)]
        own = self.words.get(code)
        if own is None:
            return ['emotions/words.%s.json' % code]
        master = self.words.get('ru') or self.words[self.general]
        forms = FORMS.get(self.plural.get(code), ('other',))
        need = {k for k in master if not k.startswith(FAMILIES)} | {f + form for f in FAMILIES for form in forms}
        miss = sorted(k for k in need if not own.get(k))
        out = ['emotions/words.%s.json: %d word(s) (%s)' % (code, len(miss), ', '.join(miss[:6]))] if miss else []
        need_pics = [e['key'] for e in self.emotions] + ['a-' + e['key'] for e in self.emotions] + \
                    [p + k for p in ('j-', 'jl-') for k in KINDS]
        gone = [k for k in need_pics if k not in self.pics]
        if gone:
            out.append('emotions/pics: %d picture(s) (%s) — fetch.py' % (len(gone), ', '.join(gone[:6])))
        return out

    # --- слова -----------------------------------------------------------------------------------------------------
    def w(self, code, key, **kv):
        text = (self.words.get(code) or {}).get(key)
        if text is None:
            text = self.words[self.general][key]                # только пробная сборка: проверено lacks()
        for k, v in kv.items():
            text = text.replace('{%s}' % k, str(v))
        return text

    def terms(self, code):
        return self.data['terms'][code if code in self.data['terms'] else self.general]

    def lang(self, code):
        return code if code in self.data['langs'] else self.general

    def q(self, code, text):
        a, b = self.quotes[code][0], self.quotes[code][-1]
        return '%s %s %s' % (a, text, b) if code == 'fr' else a + text + b

    def pair(self, code, english, quoted=False, local=None):
        """Игровое название в тексте страницы: как в клиенте языка, с английским в скобках, если они разные."""
        local = local or self.terms(code)['names'].get(english) or english
        shown = self.q(code, local) if quoted else local
        return shown if local == english else '%s (%s)' % (shown, english)

    def count(self, code, family, n):
        return self.w(code, family + self.plural_of(n, self.plural[code]), n=n)

    def sentence(self, code, key):
        """Слова раздела с игровыми названиями на местах {bench}, {willow}…"""
        names = {k: self.pair(code, english) for k, english in NAMES.items()}
        names['fears'] = self.pair(code, self.data['terms']['en']['atlas']['fears'], True, self.terms(code)['atlas']['fears'])
        return self.w(code, key, **names)

    # --- страницы ---------------------------------------------------------------------------------------------------
    def pages(self, lang):
        """Страницы раздела одного языка: [{here, page, title, og_title, description, body, assets, alt}]."""
        return [self.recipes_page(lang), self.jewels_page(lang)]

    def pic(self, key, size, cls=''):
        return ('<img%s src="{{root}}assets/emo/%s.webp" width="%d" height="%d" alt="" loading="lazy">'
                % (' class="%s"' % cls if cls else '', key, size, size))

    def ladder(self, code):
        d = self.lang(code)

        def step(e):
            return ('<li class="lemo"><img src="{{root}}assets/emo/%s.webp" width="40" height="40" alt=""><span>%s</span></li>'
                    % (e['key'], esc(e['short'][d])))
        groups = []
        for e in self.emotions:
            if e['potent']:
                continue
            label = self.w(code, 'any_map') if not e['tier'] else self.w(code, 'from_tier', n=e['tier'])
            if groups and groups[-1][0] == label:
                groups[-1][1].append(e)
            else:
                groups.append((label, [e]))
        main = ''.join('<li class="lgrp"><span class="lsrc">%s</span><ol class="lrow">%s</ol></li>'
                       % (esc(label), ''.join(step(e) for e in items)) for label, items in groups)
        potent = ''.join(step(e) for e in self.emotions if e['potent'])
        return ('<ol class="ladder">%s</ol>\n<ol class="ladder potent"><li class="lgrp"><span class="lsrc">%s</span>'
                '<ol class="lrow">%s</ol></li></ol>\n<p class="ladder-rule">%s</p>'
                % (main, esc(self.w(code, 'potent')), potent, esc(self.sentence(code, 'rule'))))

    def recipe(self, code, node):
        # три ячейки одной ширины: картинка (фоном, по классу эмоции — emotions.css), под ней слово; стрелку между
        # ячейками рисует CSS. Под эмоцией, которая падает не на любых картах, — с каких: «с T9», как в лестнице
        d, out = self.lang(code), []
        for key in node['recipe']:
            e = self.by_key[key]
            late = '<i>%s</i>' % esc(self.w(code, 'from_tier', n=e['tier'])) if e['tier'] and not e['potent'] else ''
            out.append('<span class="re e-%s">%s%s</span>' % (key, esc(e['short'][d]), late))
        return '<span class="rec">%s</span>' % ''.join(out)

    def node_rows(self, code, nodes):
        d = self.lang(code)
        nodes = sorted(nodes, key=lambda n: (self.sort_key(n['name'][d], code), n['name']['en']))
        out = []
        for n in nodes:
            name, english = n['name'][d], n['name']['en']
            icon = self.pic(n['icon'], 40, 'ni') if n['icon'] in self.pics else '<span class="ni none"></span>'
            second = '<span class="map-en" lang="en">%s</span>' % esc(english) if name != english else ''
            gives = ''.join('<span class="st">%s</span>' % text_html(ln) for ln in n['lines'][d])
            tier = max(self.by_key[k]['tier'] for k in n['recipe'])
            out.append('<tr id="%s" data-t="%d"><td class="c-node"><span class="nd">%s<span class="nn">'
                       '<span class="map-name">%s</span>%s</span></span></td><td class="c-gives">%s</td>'
                       '<td class="c-rec">%s</td></tr>' % (n['slug'], tier, icon, esc(name), second, gives, self.recipe(code, n)))
        return '\n'.join(out)

    def table(self, code, nodes, tid):
        head = ('<thead><tr><th scope="col" class="c-node">%s</th><th scope="col" class="c-gives">%s</th>'
                '<th scope="col" class="c-rec">%s</th></tr></thead>'
                % (esc(self.w(code, 'th_node')), esc(self.w(code, 'th_gives')), esc(self.w(code, 'th_recipe'))))
        return ('<table class="map-table rec-table" id="%s">\n%s\n<tbody>\n%s\n</tbody>\n</table>'
                % (tid, head, self.node_rows(code, nodes)))

    def fact(self, key, value_html):
        return '<div class="row"><dt class="k">%s</dt><dd class="v">%s</dd></div>' % (esc(key), value_html)

    def recipes_page(self, lang):
        code, d = lang['code'], self.lang(lang['code'])
        t = self.terms(code)
        total = len(self.plain) + len(self.hidden)
        meta = ' · '.join([self.count(code, 'emotions_', len(self.emotions)), self.count(code, 'recipes_', total),
                           self.w(code, 'game', game=self.game)])
        english = self.data['terms']['en']['title']
        facts = []
        for key in FACTS:
            value = esc(self.sentence(code, 'f_' + key).replace('{link}', '\x00'))
            link = '<a href="jewels/">%s</a>' % esc(self.w(code, 'f_jewel_link'))
            facts.append(self.fact(self.w(code, 'f_%s_k' % key), value.replace('\x00', link)))
        pills = ['<button type="button" class="ls-btn on" data-t="" aria-pressed="true">%s</button>' % esc(self.w(code, 'all'))]
        low = 1
        for top in PILLS:
            pills.append('<button type="button" class="ls-btn" data-t="%d" aria-pressed="false">T%d–T%d</button>' % (top, low, top))
            low = top + 1
        width = cell_width(e['short'][d] for e in self.emotions)
        body = '\n'.join([
            '<div class="wrap page boss emo-page rw-%d" id="page">' % width,
            '<section class="boss-index-head emo-head">',
            '<h1>%s</h1>' % esc(t['title']),
            '<p class="boss-en" lang="en">%s</p>' % esc(english) if t['title'] != english else '',
            '<p class="boss-meta">%s</p>' % esc(meta),
            '</section>',
            '<section class="emo-scheme" id="scheme" aria-label="%s">' % esc(self.w(code, 'scheme')),
            self.ladder(code),
            '</section>',
            '<section class="emo-find" id="find">',
            '<input class="boss-search" id="q" type="search" placeholder="%s" aria-label="%s" autocomplete="off" hidden>'
            % (esc(self.w(code, 'search')), esc(self.w(code, 'search'))),
            '<p class="quiet found" id="count" aria-live="polite" data-found="%s" hidden></p>' % esc(self.w(code, 'found')),
            '<p class="quiet found" id="none" hidden>%s</p>' % esc(self.w(code, 'none')),
            '<ul class="toc boss-toc" id="toc"><li><a href="#hidden">%s</a></li><li><a href="#recipes">%s</a></li>'
            '<li><a href="jewels/">%s</a></li></ul>'
            % (esc(self.w(code, 'hidden_h')), esc(self.w(code, 'recipes_h')), esc(t['jewels'])),
            '</section>',
            '<dl class="facts emo-facts" id="facts">', '\n'.join(facts), '</dl>',
            '<section class="blk rec-sec" id="hidden" aria-labelledby="hidden-h">',
            '<h2 id="hidden-h">%s</h2>' % esc(self.w(code, 'hidden_h')),
            self.table(code, self.hidden, 'rec-hidden'),
            '</section>',
            '<section class="blk rec-sec" id="recipes" aria-labelledby="recipes-h">',
            '<h2 id="recipes-h">%s</h2>' % esc(self.w(code, 'recipes_h')),
            '<div class="level-switch tier-switch" id="tiers" role="group" aria-label="%s" hidden>%s</div>'
            % (esc(self.w(code, 'maps')), ''.join(pills)),
            '<p class="quiet found" id="none-rec" hidden>%s</p>' % esc(self.w(code, 'none_tier')),
            self.table(code, self.plain, 'rec'),
            '</section>',
            '</div>'])
        return {'here': lang['dir'] + 'emotions/', 'page': 'emotions', 'alt': 'emotions/',
                'title': self.w(code, 'title', name=t['title']), 'og_title': self.w(code, 'og_title', name=t['title']),
                'description': self.w(code, 'description', n=total, game=self.game),
                'body': '\n'.join(x for x in body.split('\n') if x), 'assets': ['boss.css'] + list(ASSETS),
                'count': (len(self.plain), len(self.hidden))}

    # --- самоцветы --------------------------------------------------------------------------------------------------
    def jewel_pic(self, code, kind, lost, extra=''):
        t = self.terms(code)
        name = (t['lost_kinds'] if lost else t['kinds'])[kind]
        return ('<img class="ji%s" src="{{root}}assets/emo/%s%s.webp" width="24" height="24" alt="%s" title="%s" loading="lazy">'
                % (extra, 'jl-' if lost else 'j-', kind, esc(name), esc(name)))

    def jewel_line(self, code, kinds, mark, pos, text, alt=False):
        # data-j — виды самоцвета, для которых строка; alt — строка только для выбранного «Алмаза» (одно из трёх).
        # У утерянных самоцветов свойство стоит внутри слов игры «…в радиусе также дают: …» — они приглушены
        pre, body, post = text
        html = '<br>'.join(text_html(part) for part in body.split('\n'))        # свойство в две строки — как в игре
        if pre.strip():
            html = '<span class="jlead">%s</span>%s%s' % (esc(pre.strip()), ' ' if pre.endswith(' ') else '', html)
        if post.strip():
            html = '%s%s<span class="jlead">%s</span>' % (html, ' ' if post.startswith(' ') else '', esc(post.strip()))
        word = self.terms(code)[pos]
        return ('<li class="jl%s" data-j="%s"%s><span class="jg">%s</span><span class="pos">%s</span>'
                '<span class="jt">%s</span></li>'
                % (' jalt' if alt else '', kinds, ' hidden' if alt else '', mark, esc(word), html))

    def jewel_list(self, code, part):
        """Список эмоций: слева — картинка и название, справа — что эмоция ставит на самоцвет каждого вида."""
        d, lost = self.lang(code), part == 'lost'
        rows = []
        for item in self.data['jewels'][part]:
            e = self.by_key[item['emotion']]
            cells = {}
            for r in item['rows']:
                cells.setdefault(r['kind'], []).append((r['pos'], r['text'][d]))
            lines = []
            if 'diamond' not in cells and cells.get('ruby') == cells.get('sapphire') == cells.get('emerald'):
                # алмаз без своей строки получает одно из трёх свойств эмоции; три одинаковые (в 1.0 — у страха) — это
                # одно свойство на любом самоцвете
                cells['diamond'] = cells['ruby']
            if all(cells.get(k) == cells.get(KINDS[0]) for k in KINDS):
                # одно и то же на любом самоцвете: при «Все» — все четыре картинки, при выбранном виде — одна (CSS)
                mark = ''.join(self.jewel_pic(code, k, lost, ' ja ja-' + k) for k in KINDS)
                lines += [self.jewel_line(code, ' '.join(KINDS), mark, pos, text) for pos, text in cells[KINDS[0]]]
            else:
                for kind in KINDS[:3]:
                    lines += [self.jewel_line(code, kind, self.jewel_pic(code, kind, lost), pos, text)
                              for pos, text in cells[kind]]
                if 'diamond' in cells:
                    lines += [self.jewel_line(code, 'diamond', self.jewel_pic(code, 'diamond', lost), pos, text)
                              for pos, text in cells['diamond']]
                else:
                    three = [row for kind in KINDS[:3] for row in cells[kind]]
                    for n, (pos, text) in enumerate(three):
                        mark = ('<span class="jword">%s</span>' % esc(self.w(code, 'or')) if n
                                else self.jewel_pic(code, 'diamond', lost))
                        lines.append(self.jewel_line(code, 'diamond', mark, pos, text, True))
            name = (e['ancient'] if lost else e['name'])[d]
            english = ('Ancient ' if lost else '') + e['en']
            second = '<span class="map-en" lang="en">%s</span>' % esc(english) if name != english else ''
            rows.append('<li class="jw-row"><div class="je">%s<span class="jn"><span class="map-name">%s</span>%s</span></div>'
                        '<ul class="jls">%s</ul></li>'
                        % (self.pic(('a-' if lost else '') + e['key'], 56), esc(name), second, ''.join(lines)))
        return '<ul class="jw-list">\n%s\n</ul>' % '\n'.join(rows)

    def jewels_page(self, lang):
        code = lang['code']
        t = self.terms(code)
        meta = ' · '.join([self.count(code, 'emotions_', 2 * len(self.emotions)), self.w(code, 'game', game=self.game)])
        pills = ['<button type="button" class="ls-btn on" data-j="" aria-pressed="true">%s</button>' % esc(self.w(code, 'all_kinds'))]
        pills += ['<button type="button" class="ls-btn" data-j="%s" aria-pressed="false">%s</button>' % (k, esc(t['kinds'][k]))
                  for k in KINDS]
        facts = [self.fact(self.w(code, 'j_emotion_k'), esc(self.w(code, 'j_emotion'))),
                 self.fact(t['kinds']['diamond'], esc(self.w(code, 'j_diamond'))),
                 self.fact(self.w(code, 'j_ancient_k'), esc(self.sentence(code, 'j_ancient')))]
        body = '\n'.join([
            '<div class="wrap page boss emo-page" id="page">',
            '<section class="boss-index-head emo-head">',
            '<p class="eyebrow"><a href="../">%s</a></p>' % esc(t['title']),
            '<h1>%s</h1>' % esc(t['jewels']),
            '<p class="boss-meta">%s</p>' % esc(meta),
            '<div class="level-switch jewel-switch" id="jtypes" role="group" aria-label="%s" hidden>%s</div>'
            % (esc(self.w(code, 'kind')), ''.join(pills)),
            '<ul class="toc boss-toc" id="toc"><li><a href="#basic">%s</a></li><li><a href="#lost">%s</a></li></ul>'
            % (esc(self.w(code, 'basic_h')), esc(self.w(code, 'lost_h'))),
            '<dl class="facts emo-facts">', '\n'.join(facts), '</dl>',
            '</section>',
            '<section class="blk jw-sec" id="basic" aria-labelledby="basic-h">',
            '<h2 id="basic-h">%s</h2>' % esc(self.w(code, 'basic_h')),
            self.jewel_list(code, 'basic'),
            '</section>',
            '<section class="blk jw-sec" id="lost" aria-labelledby="lost-h">',
            '<h2 id="lost-h">%s</h2>' % esc(self.w(code, 'lost_h')),
            self.jewel_list(code, 'lost'),
            '</section>',
            '</div>'])
        return {'here': lang['dir'] + 'emotions/jewels/', 'page': 'emotions', 'alt': 'emotions/jewels/',
                'title': self.w(code, 'jewels_title', jewels=t['jewels'], name=t['title']),
                'og_title': self.w(code, 'jewels_og_title', name=t['title']),
                'description': self.w(code, 'jewels_description', game=self.game), 'body': body, 'assets': ['boss.css'] + list(ASSETS)}

    # --- файлы раздела в assets/ ------------------------------------------------------------------------------------
    def assets(self, langs):
        """{путь: текст или байты}: стили и скрипт раздела, картинки (только те, что стоят на страницах)."""
        out = {}
        for name in ASSETS:
            out['assets/' + name] = (self.src / name).read_text(encoding='utf-8').replace('\r\n', '\n')
        used = {e['key'] for e in self.emotions} | {'a-' + e['key'] for e in self.emotions}
        used |= {p + k for p in ('j-', 'jl-') for k in KINDS} | {n['icon'] for n in self.data['nodes'] if n['icon']}
        for key in sorted(used & self.pics):
            out['assets/emo/%s.webp' % key] = (self.src / 'pics' / (key + '.webp')).read_bytes()
        return out
