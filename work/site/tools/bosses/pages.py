# -*- coding: utf-8 -*-
"""Страницы раздела «Боссы» — для build_site.py: список боссов, страница каждого босса, страница «Ролики» на каждом языке
сайта; вид и слова — принятого автором макета (макет убран, когда раздел встал в site/, 2026-12-02).

Из чего. Сохранённый расчёт `work/site/src/bosses/calc-<версия>.json` (версию называет `current.txt` рядом; его пишет
calc.py), слова раздела и ручной слой на языках — `words.<код>.json`, имена ударов по общему правилу — `attacks.<код>.json`.
Стили и скрипты раздела — `boss.css`, `boss.js` (переключатель уровня), `bosses.js` (поиск), `clips.js` (письмо на
странице «Ролики») там же; сборка кладёт их в assets/ сайта вместе с `bosses-<код>.js` — именами боссов и ударов для
письма.

Всё видно без скрипта: таблица, карточки и числа худшего уровня — в HTML страницы; числа других уровней — в атрибутах
data-v («|» между уровнями), их показывает переключатель. Числа и порядок по алфавиту — по правилам языка страницы.

Картинки боссов (из моделей игры) — `src/bosses/pics/` (делает pics.py из общего набора снимков): в рамке страницы
босса, в строке списка боссов и перед именем босса в строках «Карт»; alt — имя босса на языке страницы. Нет картинки —
рамка зовёт прислать кадр, у строки списка и у имени в строке «Карт» — пустая рамка на месте картинки. Пока в pics/
ничего нет, страницы и boss.css — прежние байт в байт (стили картинок, pics.css, дописываются к boss.css только вместе
с картинками)."""
import html as htmllib
import json
import re
import unicodedata
from pathlib import Path

# разделы списка по порядку — те же, что у calc.py; у расчёта версии — только его разделы (в 0.5 — акты 1–4 и
# интерлюдии, в 1.0 — акты 1–6)
SECTIONS = ('act1', 'act2', 'act3', 'act4', 'act5', 'act6', 'interludes', 'pinnacle', 'maps')
TYPES = ('physical', 'fire', 'cold', 'lightning', 'chaos')
END = ('pinnacle', 'maps')      # конец игры: числа — для сопротивлений 75%; кампания и интерлюдии — для 0%
ASSETS = ('boss.css', 'boss.js', 'bosses.js', 'clips.js', 'maps.js')
# числа по правилам языка (CLDR): разделитель разрядов, десятичный знак; в испанском четырёхзначные не делятся
GROUP = {'en': ',', 'ru': ' ', 'de': '.', 'es': '.', 'fr': ' ', 'ja': ',', 'ko': ',', 'pt': '.', 'th': ','}
DECIMAL = {'en': '.', 'ru': ',', 'de': ',', 'es': ',', 'fr': ',', 'ja': '.', 'ko': '.', 'pt': ',', 'th': '.'}
MIN_GROUP = {'es': 2}
THAI_LEAD = 'เแโใไ'


def esc(text):
    return htmllib.escape(str(text), quote=True)


def cap(text):
    return text[:1].upper() + text[1:]


def fmt_int(n, code):
    s = str(int(round(n)))
    if len(s) < 4 + MIN_GROUP.get(code, 1) - 1:
        return s
    out = []
    while len(s) > 3:
        out.insert(0, s[-3:])
        s = s[:-3]
    out.insert(0, s)
    return GROUP.get(code, ',').join(out)


def fmt_dec(x, code):
    s = ('%.1f' % x).rstrip('0').rstrip('.')
    return s.replace('.', DECIMAL.get(code, '.'))


def sort_key(name, code):
    """Порядок по алфавиту языка страницы: «ё» как «е»; умлауты и знаки над буквами — как буква без них, испанская
    «ñ» — после «n»; японское — катакана и хирагана вместе; тайское — гласная, что пишется впереди, идёт после
    согласной (так тайские словари)."""
    s = name.lower()
    if code == 'ru':
        s = s.replace('ё', 'е')
    if code == 'de':
        s = s.replace('ß', 'ss')
    if code == 'es':
        s = s.replace('ñ', 'n͠')
    if code in ('de', 'es', 'fr', 'pt', 'en'):
        s = ''.join(c for c in unicodedata.normalize('NFD', s) if not unicodedata.combining(c) or c == '͠')
        s = s.replace('͠', '￿')
    if code == 'ja':
        s = ''.join(chr(ord(c) + 0x60) if 'ぁ' <= c <= 'ゖ' else c for c in s)
    if code == 'th':
        s = re.sub('([%s])(.)' % THAI_LEAD, r'\2\1', s)
    return s


class Missing(Exception):
    """Языку не хватает слов раздела: что именно — в тексте."""


class Section:
    def __init__(self, project, langs, general='en', pics=None):
        self.project = Path(project)
        self.src = self.project / 'work' / 'site' / 'src' / 'bosses'
        # картинки боссов (pics.py): свои у раздела — src/bosses/pics; пробная сборка может дать другую папку той же формы
        self.pics_dir = Path(pics).resolve() if pics else self.src / 'pics'
        pi = self.pics_dir / 'index.json'
        self.pics = json.loads(pi.read_text(encoding='utf-8')) if pi.is_file() else None
        version = (self.src / 'current.txt').read_text(encoding='utf-8').strip()
        data = json.loads((self.src / ('calc-%s.json' % version)).read_text(encoding='utf-8'))
        self.version, self.head, self.bosses = version, data['head'], data['bosses']
        self.game = '.'.join(version.split('.')[:3])            # «игра 0.5.5» — из версии данных
        self.crit = 1 + self.head.get('critBonus', 30) / 100.0
        self.general = general
        self.langs = langs
        self.quotes, self.plural = {}, {}
        for lang in langs:
            d = json.loads((self.project / 'planner' / 'lang' / ('%s.json' % lang['code'])).read_text(encoding='utf-8'))
            self.quotes[lang['code']] = d.get('quotes') or '“”'
            self.plural[lang['code']] = d.get('plural') or 'none'
        self.words, self.attack_names = {}, {}
        for lang in langs:
            code = lang['code']
            wp, ap = self.src / ('words.%s.json' % code), self.src / ('attacks.%s.json' % code)
            self.words[code] = json.loads(wp.read_text(encoding='utf-8')) if wp.is_file() else None
            self.attack_names[code] = json.loads(ap.read_text(encoding='utf-8')) if ap.is_file() else None
        self.by_monster = {}
        for slug, b in self.bosses.items():
            for mid in b['ids']:
                self.by_monster.setdefault(mid, slug)
        # страница «Карты»: карта → босс(ы) → биомы (maps.py пишет maps-<версия>.json); нет файла — нет страницы, и
        # список боссов остаётся прежним, с разделом «Карты»
        mp = self.src / ('maps-%s.json' % version)
        self.maps = json.loads(mp.read_text(encoding='utf-8')) if mp.is_file() else None
        self.map_rows = {}                              # адрес босса карт → строки страницы «Карты», где он есть
        if self.maps:
            self.biome_by_id = {bm['id']: bm for bm in self.maps['biomes']}
            for r in self.maps['maps']:
                for x in r['bosses']:
                    if 'slug' in x:
                        self.map_rows.setdefault(x['slug'], []).append(r)
            self.zone_row = {}                          # зона (и её варианты) → строка страницы «Карты»
            for r in self.maps['maps']:
                for z in r['codes'] + r.get('variants', []):
                    self.zone_row[z] = r

    # --- картинки боссов -------------------------------------------------------------------------------------------
    def has_pics(self):
        """Есть ли у раздела картинки (тогда у каждого имени в строках «Карт» — место картинки)."""
        if not hasattr(self, '_has_pics'):
            self._has_pics = any(self.pics_of(s) for s in self.bosses)
        return self._has_pics

    def pics_of(self, slug, size='112'):
        """Имена картинок босса (у пары — обе) или [] — картинки нет: босса нет в pics/index.json, у части имени нет
        своей, или файла нужного размера нет."""
        names = ((self.pics or {}).get('bosses') or {}).get(slug) or []
        b = self.bosses.get(slug)
        if not b or len(names) != len(b['name']['parts']):
            return []
        if not all((self.pics_dir / size / (n + '.webp')).is_file() for n in names):
            return []
        return names

    def pic(self, code, slug, b, size, show, cls, lazy=True):
        """<img> босса (у пары — оба, каждый с именем своей части) или '' — картинки нет. size — файл (360 или 112),
        show — размер на странице в атрибутах (пропорции до стилей; сам размер задают стили)."""
        names = self.pics_of(slug, size)
        return ''.join('<img class="%s" src="{{root}}assets/boss/%s/%s.webp" width="%d" height="%d" alt="%s"%s>' % (
            cls, size, n, show, show, esc(p[code]), ' loading="lazy"' if lazy else '')
            for n, p in zip(names, b['name']['parts']))

    def pic_files(self):
        """{путь в assets: байты}: картинки, что стоят на страницах — 360 у боссов со страницей, 112 у всех."""
        out = {}
        for slug, b in self.bosses.items():
            for size in ('360', '112'):
                if size == '360' and not b['page']:
                    continue
                for n in self.pics_of(slug, size):
                    out['assets/boss/%s/%s.webp' % (size, n)] = (self.pics_dir / size / (n + '.webp')).read_bytes()
        return out

    # --- чего языку не хватает --------------------------------------------------------------------------------------
    def needs(self):
        """Ключи, которые нужны страницам: слова раздела, ручной слой, имена ударов."""
        words = set(self.words[self.general]['words']) if self.words.get(self.general) else set()
        manual, stems = set(), set()
        for b in self.bosses.values():
            for a in b['attacks'] + b['others']:
                if '.' in a['name']:
                    manual.add(a['name'])
                elif not a.get('gameNames'):
                    stems.add(a['name'])
                for k in ('note', 'hear'):
                    if a.get(k):
                        manual.add(a[k])
            for k in ('cond', 'lead', 'eyebrow'):
                if b.get(k):
                    manual.add(b[k])
        manual |= {k for k in (self.words.get('ru') or {}).get('manual', {})}
        return words, manual, stems

    def lacks(self, code):
        """[что не так] — пусто, если у языка есть всё."""
        words, manual, stems = self.needs()
        own = self.words.get(code)
        names = self.attack_names.get(code)
        out = []
        if own is None:
            return ['bosses/words.%s.json' % code]
        # формы числа «N боссов», «N карт» — свои у каждого языка (правило plural его языкового файла программы)
        forms = {'slavic': ('one', 'few', 'many'), 'one_other': ('one', 'other'), 'french': ('one', 'other')}.get(
            self.plural.get(code), ('other',))
        # «N карт» нужны только странице «Карты»: нет её (нет maps-<версия>.json) — не нужны и формы mcount_ (иначе
        # английские формы стояли бы в требованиях русского, у которого свои)
        families = ('count_', 'mcount_') if self.maps else ('count_',)
        words = {k for k in words if not k.startswith(('count_', 'mcount_'))} | {p + f for p in families for f in forms}
        miss = sorted(k for k in words if not (own.get('words') or {}).get(k))
        if miss:
            out.append('words.%s.json: %d word(s) (%s)' % (code, len(miss), ', '.join(miss[:6])))
        miss = sorted(k for k in manual if not (own.get('manual') or {}).get(k))
        if miss:
            out.append('words.%s.json, manual: %d (%s)' % (code, len(miss), ', '.join(miss[:6])))
        if names is None:
            out.append('bosses/attacks.%s.json' % code)
        else:
            miss = sorted(k for k in stems if not names.get(k))
            if miss:
                out.append('attacks.%s.json: %d name(s) (%s)' % (code, len(miss), ', '.join(miss[:6])))
        return out

    # --- слова -----------------------------------------------------------------------------------------------------
    def w(self, code, key, **kv):
        own = (self.words.get(code) or {}).get('words') or {}
        text = own.get(key)
        if text is None:
            text = self.words[self.general]['words'][key]       # только пробная сборка: проверено lacks()
        for k, v in kv.items():
            text = text.replace('{%s}' % k, str(v))
        return text

    def m(self, code, key, **kv):
        own = (self.words.get(code) or {}).get('manual') or {}
        text = own.get(key)
        if text is None:
            text = self.words[self.general]['manual'][key]
        for k, v in kv.items():
            text = text.replace('{%s}' % k, str(v))
        return text

    def q(self, code, text):
        a, b = self.quotes[code][0], self.quotes[code][-1]
        if code == 'fr':
            return '%s %s %s' % (a, text, b)
        return a + text + b

    def name_of(self, code, a):
        n = a['name']
        if '.' in n:
            return self.m(code, n)
        if a.get('gameNames') and a['gameNames'].get(code):
            return a['gameNames'][code]
        names = self.attack_names.get(code) or {}
        return names.get(n) or (self.attack_names.get(self.general) or {}).get(n) or n

    def boss_name(self, code, b):
        parts = [p[code] for p in b['name']['parts']]
        if len(set(parts)) == 1:
            # клиент этого языка зовёт обоих одним именем (испанский: Магманор и Сульфирокс — «Rompesuelos, el
            # Terremoto»): имя одно, а кто есть кто — в строках пары с английским именем
            return parts[0]
        joint = self.w(code, 'and')
        if code == 'ko':
            # 와 после слога без последней согласной, 과 — после слога с ней
            last = parts[0][-1]
            joint = ' 와 ' if '가' <= last <= '힣' and (ord(last) - 0xac00) % 28 == 0 else ' 과 '
            return parts[0] + joint.strip() + ' ' + parts[1]
        return joint.join(parts) if len(parts) == 2 else ', '.join(parts[:-1]) + joint + parts[-1]

    def en_name(self, b):
        return self.boss_name('en', b)

    # --- числа ------------------------------------------------------------------------------------------------------
    def res(self, b):
        return 75 if b['section'] in END else 0

    def taken(self, types, res, k=1.0):
        return sum(hi * k * (1 if t == 'physical' else 1 - res / 100.0) for t, (lo, hi) in types.items())

    def danger(self, a, e, res, code):
        """Строки карточки, число таблицы с единицей и вес для порядка (как в макете: земля — за 3 с, луч — за 6
        попаданий, серия из N ударов — N ударов)."""
        one = self.taken(e['types'], res)
        hits = a.get('hits') or 1
        how = e['how']
        if how == 'dot':
            return {'rows': [('r_sec', one)], 'score': one * 3, 'top': one, 'unit': 'u_sec'}
        if how == 'beam':
            return {'rows': [('r_perhit', one)], 'score': one * 6, 'top': one, 'unit': 'u_hit'}
        if e.get('parts'):
            parts = sorted(e['parts'], key=lambda p: -self.taken(p['types'], res))
            return {'rows': [('part_' + p['label'], self.taken(p['types'], res)) for p in parts], 'score': one,
                    'top': one, 'unit': None}
        if e.get('edge'):
            return {'rows': [('r_centre', one), ('r_edge', self.taken(e['edge'], res))], 'score': one, 'top': one,
                    'unit': None}
        if hits > 1:
            # «Два подряд» — только у двух ударов; у серии длиннее подпись — сама единица («За три удара»)
            return {'rows': [('r_one', one), ('r_two' if hits == 2 else 'u_hits_%d' % hits, one * hits)],
                    'score': one * hits, 'top': one * hits, 'unit': 'u_hits_%d' % hits}
        crit = self.taken(e['types'], res, self.crit)
        if a.get('per') == 'combo':
            return {'rows': [('r_combo', one), ('r_crit', crit)], 'score': one, 'top': one, 'unit': 'u_combo'}
        return {'rows': [('r_hit', one), ('r_crit', crit)], 'score': one, 'top': one, 'unit': None}

    def types_html(self, code, types):
        order = sorted(types, key=lambda t: -types[t][1])
        return self.w(code, 'and').join('<span class="t-%s">%s</span>' % (t, esc(self.w(code, 't_' + t))) for t in order)

    # --- уровни -----------------------------------------------------------------------------------------------------
    def variants(self, code, slug, b):
        """[(уровень, подпись кнопки, слово условий)] — по порядку; худший — последний."""
        lv = b['levels']
        kind, levels = lv['kind'], lv['list']
        if kind == 'tier':
            return [(L, '<b>T%d</b>' % t, 'T%d' % t) for L, t in zip(levels, lv['tiers'])]
        if len(b['places']) > 1:
            out = []
            for p in b['places']:
                for L in p['levels']:
                    out.append((L, '<b>%d</b> — %s' % (L, esc(p['name'][code])), self.w(code, 'cond_level', level=L)))
            return out
        if kind == 'pair':
            return [(L, '<b>%d</b> — %s' % (L, esc(self.m(code, 'pair.%s.%d' % (slug, i + 1)))),
                     self.w(code, 'cond_level', level=L)) for i, L in enumerate(levels)]
        if kind == 'interlude':
            return [(L, '<b>%d</b> — %s' % (L, esc(self.w(code, 'interlude_%d' % (i + 1)))),
                     self.w(code, 'cond_level', level=L)) for i, L in enumerate(levels)]
        return [(L, None, None) for L in levels]

    def cond(self, code, b, word):
        bits = [self.w(code, 'cond_top')]
        if word:
            bits.append(word)
        elif b.get('cond'):
            bits.append(self.m(code, b['cond']))
        bits += [self.w(code, 'cond_armour'), self.w(code, 'cond_res', n=self.res(b))]
        return ' · '.join(bits)

    # --- страницы ---------------------------------------------------------------------------------------------------
    def pages(self, lang):
        """Страницы раздела одного языка: [{here, page, title, og_title, description, body, assets, alt}]."""
        out = [self.index_page(lang)]
        for slug, b in self.bosses.items():
            if b['page']:
                out.append(self.boss_page(lang, slug, b))
        out.append(self.clips_page(lang))
        if self.maps:
            out.append(self.maps_page(lang, None))
            out += [self.maps_page(lang, bm) for bm in self.maps['biomes']]
        return out

    def places_line(self, code, b, row=True):
        if b['section'] == 'maps':
            names = self.w(code, 'list_sep').join(p['name'][code] for p in b['places'])
            return [self.w(code, 'row_maps' if row else 'meta_maps', places=names)]
        out = []
        for p in b['places']:
            lv = p.get('levels') or []
            level = '%d–%d' % (min(lv), max(lv)) if len(set(lv)) > 1 else (str(lv[0]) if lv else '')
            name = p['name'][code]
            if row:
                out.append(self.w(code, 'row_level', place=name, level=level))
            elif b['section'] == 'pinnacle':
                out.append(self.w(code, 'meta_arena', place=self.q(code, name), level=level))
            else:
                out.append(self.w(code, 'meta_zone', place=name, level=level))
        return out

    # --- карты и биомы ---------------------------------------------------------------------------------------------
    def biome_names(self, code, ids):
        """Названия биомов для строки «А, Б, В»: название из двух слов («Город эзомитов») не рвётся между строками."""
        return [self.biome_by_id[i]['name'][code].replace(' ', '\u00a0') for i in ids if i in self.biome_by_id]

    def boss_map_links(self, code, b):
        """«Кораллы», «Горный хребет»… — ссылки на строки страницы «Карты», по одной на строку; места босса, которых на
        странице нет, — просто названием."""
        out, seen = [], set()
        for p in b['places']:
            r = self.zone_row.get(p['zone'])
            key = r['slug'] if r else p['zone']
            if key in seen:
                continue
            seen.add(key)
            name = esc(r['name'][code] if r else p['name'][code])
            out.append('<a href="../maps/#%s">%s</a>' % (r['slug'], name) if r else name)
        return esc(self.w(code, 'list_sep')).join(out)

    def boss_biomes(self, slug):
        """(биомы карт босса на атласе, есть ли у босса карта на атласе)."""
        rows = [r for r in self.map_rows.get(slug, []) if r['kind'] != 'offatlas']
        ids = {i for r in rows for i in r['biomes']}
        return [bm['id'] for bm in self.maps['biomes'] if bm['id'] in ids], bool(rows)

    def biome_rows(self, code, slug):
        """Строка в форме «Спасает / Не работает»: «Биомы — Вода, Океан» (биомы карт босса на атласе); без биома —
        «Биомы — нет», без карты на атласе — «Биомы — нет на атласе». Строки «Не встречается» нет — слово автора
        2026-12-03."""
        ids, located = self.boss_biomes(slug)
        if not located:
            value = esc(self.w(code, 'bio_offatlas'))
        elif not ids:
            value = esc(self.w(code, 'bio_none'))
        else:
            value = esc(self.w(code, 'list_sep').join(self.biome_names(code, ids)))
        return '<dl class="facts boss-bio">%s</dl>' % self.row(code, 'r_biomes', value)

    def map_row(self, code, r, up):
        """Строка страницы «Карты»: карта (и её английское название), босс(ы) ссылками — каждый своей строкой, биомы."""
        name = r['name'][code]
        cell = '<span class="map-name">%s</span>' % esc(name)
        if code != 'en' and name != r['name']['en']:
            # английское название — только если клиент языка пишет карту по-своему (у тайского многие — по-английски)
            cell += '<span class="map-en" lang="en">%s</span>' % esc(r['name']['en'])
        if r['kind'] == 'unique':
            cell += '<span class="map-tag">%s</span>' % esc(self.maps['unique'][code])
        bosses, search = [], []
        # картинка босса — прямо перед именем, внутри ссылки (как в программе); имя переносится в своей колонке. Когда
        # у раздела есть картинки, место картинки есть у каждого имени: у босса без картинки — пустая рамка, как пустая
        # миниатюра списка боссов (пробел виден, имена колонки — в одну линию)
        empty = '<span class="bp none" aria-hidden="true"></span>' if self.has_pics() else ''
        for x in r['bosses']:
            if 'slug' in x:
                ob = self.bosses[x['slug']]
                bn = self.boss_name(code, ob)
                pic = self.pic(code, x['slug'], ob, '112', 40, 'bp') or empty
                if pic:
                    bosses.append('<a class="map-boss pic" href="%s%s/">%s<span class="bp-name">%s</span></a>' % (
                        up, x['slug'], pic, esc(bn)))
                else:
                    bosses.append('<a class="map-boss" href="%s%s/">%s</a>' % (up, x['slug'], esc(bn)))
                search += [bn, self.en_name(ob)]
            elif empty:
                bosses.append('<span class="map-boss off pic">%s<span class="bp-name">%s</span></span>' % (
                    empty, esc(x['name'][code])))
                search += [x['name'][code], x['name']['en']]
            else:
                bosses.append('<span class="map-boss off">%s</span>' % esc(x['name'][code]))
                search += [x['name'][code], x['name']['en']]
        if r['bosses'] and not any('slug' in x for x in r['bosses']):
            bosses.append('<span class="map-note">%s</span>' % esc(self.w(code, 'nopage')))
        if not r['bosses']:
            bosses.append('<span class="map-note">%s</span>' % esc(self.w(code, 'noboss')))
        if r['kind'] == 'offatlas':
            bio = '<span class="map-note">%s</span>' % esc(self.w(code, 'bio_offatlas'))
        elif r['biomes']:
            bio = esc(self.w(code, 'list_sep').join(self.biome_names(code, r['biomes'])))
        else:
            bio = '<span class="map-note">%s</span>' % esc(self.w(code, 'nobiome'))
        return ('<tr id="%s" data-name="%s" data-en="%s" data-boss="%s"><td class="c-map">%s</td>'
                '<td class="c-boss">%s</td><td class="c-bio">%s</td></tr>' % (
                    r['slug'], esc(name), esc(r['name']['en']), esc('|'.join(search)), cell, ''.join(bosses), bio))

    def map_table(self, code, rows, up, tid):
        head = '<thead><tr><th scope="col" class="c-map">%s</th><th scope="col" class="c-boss">%s</th>' \
               '<th scope="col" class="c-bio">%s</th></tr></thead>' % (
                   esc(self.w(code, 'th_map')), esc(self.w(code, 'th_boss')), esc(self.w(code, 'th_biomes')))
        rows = sorted(rows, key=lambda r: (sort_key(r['name'][code], code), r['name']['en']))
        return '<table class="map-table" id="%s">\n%s\n<tbody>\n%s\n</tbody>\n</table>' % (
            tid, head, '\n'.join(self.map_row(code, r, up) for r in rows))

    def maps_page(self, lang, bm):
        """Страница «Карты» (bm — None) или та же страница одного биома (свой адрес: ею делятся, её находит поиск)."""
        code = lang['code']
        up = '../../' if bm else '../'                       # отсюда до списка боссов
        rows = [r for r in self.maps['maps'] if r['kind'] != 'offatlas' and (bm is None or bm['id'] in r['biomes'])]
        off = [r for r in self.maps['maps'] if r['kind'] == 'offatlas'] if bm is None else []
        n = len(rows) + len(off)                             # число под заголовком = числу строк страницы
        count = self.w(code, 'mcount_' + plural(n, self.plural[code]), n=fmt_int(n, code), game=self.game)
        if bm:
            count = '%s · %s' % (bm['name'][code], count)
        pills = ['<a class="ls-btn%s" href="%s"%s>%s</a>' % (
            '' if bm else ' on', '../' if bm else './', '' if bm else ' aria-current="page"', esc(self.w(code, 'biome_all')))]
        for x in self.maps['biomes']:
            cur = bm is not None and x['id'] == bm['id']
            href = ('../%s/' if bm else '%s/') % x['slug']
            pills.append('<a class="ls-btn%s" href="%s"%s>%s</a>' % (
                ' on' if cur else '', './' if cur else href, ' aria-current="page"' if cur else '', esc(x['name'][code])))
        body = ['<div class="wrap page boss maps">',
                '<section class="boss-index-head">',
                '<p class="eyebrow"><a href="%s">%s</a></p>' % (up, esc(self.w(code, 'bosses'))),
                '<h1>%s</h1>' % esc(self.w(code, 'sec_maps')),
                '<p class="boss-meta" id="count" aria-live="polite" data-total="%s" data-found="%s">%s</p>'
                % (esc(count), esc(self.w(code, 'mfound')), esc(count)),
                '<input class="boss-search" id="q" type="search" placeholder="%s" aria-label="%s" autocomplete="off" hidden>'
                % (esc(self.w(code, 'maps_search')), esc(self.w(code, 'maps_search'))),
                '<nav class="level-switch biome-switch" aria-label="%s"><span class="ls-label">%s</span>%s</nav>'
                % (esc(self.w(code, 'biome')), esc(self.w(code, 'biome')), ''.join(pills)),
                '</section>',
                '<section class="map-sec" id="list">', self.map_table(code, rows, up, 'maps'), '</section>']
        if off:
            body += ['<section class="map-sec" id="offatlas" aria-labelledby="offatlas-h">',
                     '<h2 id="offatlas-h">%s</h2>' % esc(self.w(code, 'offatlas_h')),
                     self.map_table(code, off, up, 'maps-off'), '</section>']
        body += ['<p class="quiet found" id="none" hidden>%s</p>' % esc(self.w(code, 'none')), '</div>']
        if bm:
            biome = self.q(code, bm['name'][code])
            title, og = self.w(code, 'biome_title', biome=biome), self.w(code, 'biome_og_title', biome=biome)
            description = self.w(code, 'biome_description', biome=biome, game=self.game)
            here, alt = lang['dir'] + 'bosses/maps/%s/' % bm['slug'], 'bosses/maps/%s/' % bm['slug']
        else:
            title, og = self.w(code, 'maps_title'), self.w(code, 'maps_og_title')
            description = self.w(code, 'maps_description', game=self.game)
            here, alt = lang['dir'] + 'bosses/maps/', 'bosses/maps/'
        return {'here': here, 'page': 'maps', 'alt': alt, 'title': title, 'og_title': og, 'description': description,
                'body': '\n'.join(body), 'assets': ['boss.css', 'maps.js']}

    def index_page(self, lang):
        code = lang['code']
        total = len(self.bosses)
        form = plural(total, self.plural[code])
        toc, secs, more = [], [], []
        for sid in SECTIONS:
            slugs = list(self.head_sections().get(sid, ()))
            if not slugs:
                continue
            title = self.w(code, 'sec_act', n=sid[3:]) if sid.startswith('act') else self.w(code, 'sec_' + sid)
            if sid == 'maps':
                slugs.sort(key=lambda s: sort_key(self.boss_name(code, self.bosses[s]), code))
            rows = [self.index_row(code, s, self.bosses[s]) for s in slugs]
            if sid == 'maps' and self.maps:
                # боссы карт — на странице «Карты» (строка — карта); здесь их находит только поиск: строки — в <template>
                toc.append('<li><a href="maps/">%s</a></li>' % esc(title))
                more = rows
                continue
            toc.append('<li><a href="#%s">%s</a></li>' % (sid, esc(title)))
            secs.append('<section class="boss-sec" id="%s">\n<h2>%s</h2>\n<div class="boss-list">\n%s\n</div>\n</section>'
                        % (sid, esc(title), '\n'.join(rows)))
        if more:
            # на месте прежнего раздела — куда он переехал
            link = '<a href="maps/">%s</a>' % esc(self.q(code, self.w(code, 'sec_maps')))
            secs.append('<section class="boss-sec" id="maps">\n<h2>%s</h2>\n<p class="maps-moved">%s</p>\n</section>' % (
                esc(self.w(code, 'sec_maps')), esc(self.w(code, 'maps_moved', link='\x00')).replace('\x00', link)))
            secs.append('<template id="more">\n%s\n</template>' % '\n'.join(more))
        count = self.w(code, 'count_' + form, n=fmt_int(total, code), game=self.game)
        body = '\n'.join([
            '<div class="wrap page boss">',
            '<section class="boss-index-head">',
            '<h1>%s</h1>' % esc(self.w(code, 'bosses')),
            '<p class="boss-meta" id="count" aria-live="polite" data-total="%s" data-found="%s">%s</p>'
            % (esc(count), esc(self.w(code, 'found')), esc(count)),
            '<input class="boss-search" id="q" type="search" placeholder="%s" aria-label="%s" autocomplete="off" hidden>'
            % (esc(self.w(code, 'search')), esc(self.w(code, 'search'))),
            '<ul class="toc boss-toc" id="toc">%s</ul>' % ''.join(toc),
            '</section>',
            '<div id="sections">\n%s\n</div>' % '\n'.join(secs),
            '<div class="boss-list found-list" id="results" hidden></div>',
            '<p class="quiet found" id="none" hidden>%s</p>' % esc(self.w(code, 'none')),
            '</div>'])
        return {'here': lang['dir'] + 'bosses/', 'page': 'bosses', 'alt': 'bosses/',
                'title': self.w(code, 'index_title'), 'og_title': self.w(code, 'index_og_title'),
                'description': self.w(code, 'index_description', game=self.game), 'body': body,
                'assets': ['boss.css', 'bosses.js']}

    def head_sections(self):
        if not hasattr(self, '_sections'):
            self._sections = {s['id']: list(s['bosses']) for s in self.head['sections']}
        return self._sections

    def index_row(self, code, slug, b):
        name = self.boss_name(code, b)
        en = self.en_name(b)
        places = self.places_line(code, b)
        sub = ''
        if code != 'en':
            sub += '<span class="boss-en-s" lang="en">%s</span>' % esc(en)
        if not b['page']:
            sub += '<span class="boss-nopage">%s</span>' % esc(self.w(code, 'nopage'))
        # миниатюра: картинка босса (у пары — обе) в той же рамке; нет картинки — рамка пустая, как была
        pic = self.pic(code, slug, b, '112', 48, 'bt')
        thumb = '<span class="boss-thumb%s" aria-hidden="true">%s</span>' % (
            (' pic two' if len(b['name']['parts']) > 1 else ' pic') if pic else '', pic)
        inner = ('%s<span class="boss-txt">'
                 '<span class="boss-name">%s</span>%s%s</span>' % (
                     thumb, esc(name), '<span class="boss-sub">%s</span>' % sub if sub else '',
                     ''.join('<span class="boss-place">%s</span>' % esc(p) for p in places)))
        data = 'data-name="%s" data-en="%s" data-place="%s"' % (esc(name), esc(en), esc(' '.join(
            p['name'][code] for p in b['places'])))
        if b['page']:
            return '<a class="boss-row" href="%s/" %s>%s</a>' % (slug, data, inner)
        return '<div class="boss-row nopage" %s>%s</div>' % (data, inner)

    def boss_page(self, lang, slug, b):
        code = lang['code']
        name = self.boss_name(code, b)
        res = self.res(b)
        variants = self.variants(code, slug, b)
        worst = variants[-1][0]
        # удары: число — у тех, у кого оно не под сомнением; прочие — в «Другие приёмы» с типом урона, без числа
        shown, held = [], []
        for a in b['attacks']:
            if any(e.get('rules') or e.get('doubt') for e in a['levels'].values()):
                held.append(a)
            else:
                shown.append(a)
        ranked = []
        for a in shown:
            d = self.danger(a, a['levels'][str(worst)], res, code)
            ranked.append((a, d))
        ranked.sort(key=lambda x: -x[1]['score'])
        whos = self.whos(b)
        if len(whos) > 1:
            ranked.sort(key=lambda x: whos.index(x[0].get('monster')) if x[0].get('monster') in whos else 0)
        # шапка
        eyebrow = self.m(code, b['eyebrow']) if b.get('eyebrow') else (
            self.w(code, 'eyebrow_act', n=b['section'][3:]) if b['section'].startswith('act')
            else self.w(code, 'eyebrow_' + b['section']))
        on_maps = self.maps and b['section'] == 'maps'
        # у босса карт «карты» в строке над именем ведут на страницу «Карты»
        crumb = '<a href="../maps/">%s</a>' % esc(eyebrow) if on_maps and not b.get('eyebrow') else esc(eyebrow)
        head = ['<section class="boss-head">', '<div class="boss-id">',
                '<p class="eyebrow"><a href="../">%s</a> · %s</p>' % (esc(self.w(code, 'bosses')), crumb),
                '<h1>%s</h1>' % esc(name)]
        if code != 'en':
            head.append('<p class="boss-en" lang="en">%s</p>' % esc(self.en_name(b)))
        if b.get('lead'):
            head.append('<p class="lead">%s</p>' % esc(self.m(code, b['lead'])))
        if on_maps:
            # карты босса — ссылками на свои строки страницы «Карты» (одна ссылка на строку: зал задания и башня без
            # биома — та же карта), под ними — строка «Биомы»: биомы, где они встречаются
            places = self.boss_map_links(code, b)
            meta = esc(self.w(code, 'meta_maps', places='\x00')).replace('\x00', places)
            head.append('<p class="boss-meta">%s · %s</p>' % (meta, esc(self.w(code, 'meta_game', game=self.game))))
            head.append(self.biome_rows(code, slug))
        else:
            meta = self.places_line(code, b, row=False) + [self.w(code, 'meta_game', game=self.game)]
            head.append('<p class="boss-meta">%s</p>' % esc(' · '.join(meta)))
        # кадр: картинка босса во всю высоту рамки (у пары — обе фигуры рядом); нет картинки — рамка зовёт прислать кадр
        shot = self.pic(code, slug, b, '360', 180, 'bs', lazy=False)
        if shot:
            head += ['</div>', '<div class="boss-shot pic%s">%s</div>' % (
                ' two' if len(b['name']['parts']) > 1 else '', shot), '</section>']
        else:
            head += ['</div>', '<div class="boss-shot">', '<p class="clip-none">%s</p>' % esc(self.w(code, 'shot_none')),
                     '<a class="clip-send" href="../clips/?boss=%s">%s</a>' % (slug, esc(self.w(code, 'send'))),
                     '</div>', '</section>']
        parts = ['\n'.join(head)]
        if b.get('resist'):
            g = 'them' if len(b['name']['parts']) > 1 else ('her' if b.get('her') else 'him')
            rows = []
            for t in TYPES:
                v = b['resist'].get(t)
                if not v:
                    continue
                rows.append('<div class="row"><dt class="k"><span class="t-%s">%s</span></dt><dd class="v">%s</dd></div>'
                            % (t, esc(cap(self.w(code, 't_' + t))),
                               esc(self.w(code, ('resist_less_' if v > 0 else 'resist_more_') + g, n=abs(v)))))
            parts.append('<section class="boss-res" id="boss" aria-labelledby="boss-h">\n<h2 id="boss-h">%s</h2>\n'
                         '<dl class="res-list">%s</dl>\n</section>' % (esc(self.w(code, 'resist_h')), ''.join(rows)))
        # удары
        cards = len(ranked) + len(held) + len(b['others'])
        sec = ['<section class="blk atk-sec" id="all" aria-labelledby="all-h">',
               '<div class="sec-head"><h2 id="all-h">%s</h2><p class="clip-count">%s</p></div>'
               % (esc(self.w(code, 'attacks_h')), esc(self.w(code, 'clips_count', n=0, m=cards)))]
        idx = [str(v[0]) for v in variants]
        if len(variants) > 1:
            tier = ' tier' if b['levels']['kind'] == 'tier' else ''
            buttons = ''.join('<button type="button" class="ls-btn%s%s" aria-pressed="%s">%s</button>'
                              % (tier, ' on' if i == len(variants) - 1 else '', 'true' if i == len(variants) - 1 else 'false',
                                 label) for i, (_, label, _) in enumerate(variants))
            sec.append('<div class="level-switch" id="level-switch" role="group" aria-label="%s" hidden>'
                       '<span class="ls-label">%s</span>%s</div>' % (esc(self.w(code, 'level_aria')),
                                                                    esc(self.w(code, 'level')), buttons))
            conds = [self.cond(code, b, v[2]) for v in variants]
            sec.append('<p class="atk-cond" data-v="%s">%s</p>' % (esc('|'.join(conds)), esc(conds[-1])))
        else:
            sec.append('<p class="atk-cond">%s</p>' % esc(self.cond(code, b, variants[0][2])))

        def num(a, pick):
            """Число со всеми уровнями: показан худший, остальные — в data-v."""
            vals = [fmt_int(pick(a, a['levels'][L]), code) for L in idx]
            if len(set(vals)) > 1:
                return '<b class="num" data-v="%s">%s</b>' % ('|'.join(vals), vals[-1])
            return '<b class="num">%s</b>' % vals[-1]

        rows = []
        cur_who = None
        for a, d in ranked:
            if len(whos) > 1 and a.get('monster') != cur_who:
                cur_who = a.get('monster')
                rows.append('<tr class="who"><th colspan="4" scope="rowgroup">%s</th></tr>' % esc(self.who_name(code, b, cur_who)))
            unit = ('<span class="unit"> %s</span>' % esc(self.w(code, d['unit']))) if d['unit'] else ''
            rows.append('<tr><td class="c-name"><a href="#atk-%s">%s</a></td><td class="c-type">%s</td>'
                        '<td class="c-num">%s%s</td><td class="c-av">%s</td></tr>' % (
                            a['key'], esc(self.name_of(code, a)), self.types_html(code, a['levels'][str(worst)]['types']),
                            num(a, lambda a, e: self.danger(a, e, res, code)['top']), unit,
                            esc(self.w(code, 'avoid_%s_yes' % a['avoid']))))
        sec.append('<table class="atk-table" id="atk-table">\n<thead><tr><th scope="col" class="c-name">%s</th>'
                   '<th scope="col" class="c-type">%s</th><th scope="col" class="c-num">%s</th>'
                   '<th scope="col" class="c-av">%s</th></tr></thead>\n<tbody>\n%s\n</tbody>\n</table>' % (
                       esc(self.w(code, 'th_name')), esc(self.w(code, 'th_type')), esc(self.w(code, 'th_num')),
                       esc(self.w(code, 'th_av')), '\n'.join(rows)))
        card_html = []
        for a, d in ranked:
            facts = [self.row(code, 'r_damage', self.types_html(code, a['levels'][str(worst)]['types']))]
            for label, _ in d['rows']:
                # строки карточки — как на худшем уровне; на другом уровне наибольший кусок удара может быть другим
                # (без центра или частей): тогда в строке — число этого уровня целиком
                def pick(a, e, label=label):
                    rows = dict(self.danger(a, e, res, code)['rows'])
                    return rows.get(label, self.danger(a, e, res, code)['top'])
                facts.append(self.row(code, label, num(a, pick)))
            if a.get('rate'):
                facts.append(self.row(code, 'r_rate', esc(self.w(code, 'rate', n=fmt_dec(a['rate'], code)))))
            facts += self.avoid_rows(code, a['avoid'])
            if a.get('cd'):
                facts.append(self.row(code, 'r_cd', esc(self.w(code, 'cd', n=fmt_dec(a['cd'], code)))))
            if a.get('hear'):
                facts.append(self.row(code, 'r_hear', esc(self.m(code, a['hear'])), long=True))
            card_html.append(self.card(code, slug, b, a, 'atk-' + a['key'], facts))
        sec.append('<div id="atk-list">\n%s\n</div>' % '\n'.join(card_html))
        sec.append('</section>')
        parts.append('\n'.join(sec))
        # другие приёмы: число под сомнением или урона в данных нет
        other_html = []
        for a in held:
            e = a['levels'][str(worst)]
            facts = [self.row(code, 'r_damage', self.types_html(code, e['types']))] + self.avoid_rows(code, a['avoid'])
            if a.get('cd'):
                facts.append(self.row(code, 'r_cd', esc(self.w(code, 'cd', n=fmt_dec(a['cd'], code)))))
            other_html.append(self.card(code, slug, b, a, 'atk-' + a['key'], facts))
        for o in b['others']:
            # удар без числа (под сомнением или числа в данных нет): тип урона, если он известен, и что спасает;
            # приём ручного слоя без урона: «Урон — в данных игры не найден»
            if o.get('types'):
                facts = [self.row(code, 'r_damage', self.types_html(code, o['types']))]
            else:
                facts = [self.row(code, 'r_damage', esc(self.w(code, 'notfound')))]
            if o.get('held'):
                facts += self.avoid_rows(code, o.get('avoid') or 'unknown')
            if o.get('cd'):
                facts.append(self.row(code, 'r_cd', esc(self.w(code, 'cd', n=fmt_dec(o['cd'], code)))))
            other_html.append(self.card(code, slug, b, o, ('atk-' if o.get('held') else 'move-') + o['key'], facts))
        if other_html:
            parts.append('<section class="blk" id="others" aria-labelledby="others-h">\n<h2 id="others-h">%s</h2>\n'
                         '<div id="other-list">\n%s\n</div>\n</section>' % (esc(self.w(code, 'others_h')), '\n'.join(other_html)))
        parts += self.manual_blocks(code, slug, b)
        body = '<div class="wrap page boss">\n%s\n</div>' % '\n\n'.join(parts)
        # место в описании страницы — названия зон или карт через разделитель языка (без «Карты:» — иначе два двоеточия);
        # описание — не длиннее 200 знаков: длинный список карт укорачивается до первых, потом до одной
        names = list(dict.fromkeys(p['name'][code] for p in b['places']))
        description = None
        for n in (len(names), 2, 1, 0):
            place = self.w(code, 'list_sep').join(names[:n]) + ('…' if 0 < n < len(names) else '')
            description = self.w(code, 'boss_description', name=name, place=place, game=self.game)
            if len(description) <= 200:
                break
        # у одноимённых страниц (босс акта и он же на картах) заголовок вкладки — с разделом
        title_name = name
        if self.shared_name(code, slug, name):
            title_name = '%s · %s' % (name, eyebrow)
        return {'here': lang['dir'] + 'bosses/%s/' % slug, 'page': 'boss', 'alt': 'bosses/%s/' % slug,
                'title': self.w(code, 'boss_title', name=title_name), 'og_title': self.w(code, 'boss_og_title', name=name),
                'description': description,
                'body': body, 'assets': ['boss.css', 'boss.js'],
                'count': (len(ranked), len(held) + len(b['others']))}

    def shared_name(self, code, slug, name):
        """Есть ли у другой страницы раздела то же имя босса на этом языке."""
        key = 'names:' + code
        if not hasattr(self, '_names_by_lang'):
            self._names_by_lang = {}
        if key not in self._names_by_lang:
            seen = {}
            for s, b in self.bosses.items():
                if b['page']:
                    seen.setdefault(self.boss_name(code, b), []).append(s)
            self._names_by_lang[key] = seen
        return len(self._names_by_lang[key].get(name, [])) > 1

    def whos(self, b):
        """Монстры пары, чьи удары на странице, — в порядке имени босса («Золин и Зелина»: сначала Золин)."""
        ids = []
        for a in b['attacks']:
            if a.get('who') is not None and a.get('monster') not in ids:
                ids.append(a.get('monster'))
        order = [p.get('id') for p in b['name']['parts']]
        return sorted(ids, key=lambda i: order.index(i) if i in order else len(order))

    def who_name(self, code, b, mid):
        same = len({p[code] for p in b['name']['parts']}) < len(b['name']['parts'])
        for p in b['name']['parts']:
            if p.get('id') == mid:
                return p[code] + (' (%s)' % p['en'] if same and code != 'en' else '')
        return b['name']['parts'][0][code]

    def row(self, code, key, value_html, long=False):
        label = self.w(code, key) if not key.startswith(('part_', 'u_hits_')) else cap(self.w(code, key))
        return '<div class="row%s"><dt class="k">%s</dt><dd class="v">%s</dd></div>' % (
            ' long' if long else '', esc(label), value_html)

    def avoid_rows(self, code, kind):
        out = [self.row(code, 'r_saves', esc(self.w(code, 'avoid_%s_yes' % kind)))]
        no = (self.words.get(code) or {}).get('words', {}).get('avoid_%s_no' % kind) or \
            self.words[self.general]['words'].get('avoid_%s_no' % kind)
        if no:
            out.append(self.row(code, 'r_fails', esc(no)))
        return out

    def card(self, code, slug, b, a, anchor, facts):
        who = ''
        if a.get('who') is not None and len(self.whos(b)) > 1:
            who = '<span class="atk-who">%s</span>' % esc(self.who_name(code, b, a.get('monster')))
        body = ''
        if a.get('note'):
            body += '<p class="atk-lead">%s</p>' % esc(self.m(code, a['note']))
        body += '<dl class="facts">%s</dl>' % ''.join(facts)
        return ('<article class="atk" id="%s">\n<h3 class="atk-name">%s%s</h3>\n'
                '<div class="clip-wrap"><div class="atk-clip empty"><p class="clip-none">%s</p>'
                '<a class="clip-send" href="../clips/?boss=%s&amp;atk=%s">%s</a></div></div>\n'
                '<div class="atk-body">%s</div>\n</article>' % (
                    anchor, who, esc(self.name_of(code, a)), esc(self.w(code, 'clip_none')), slug, a['key'],
                    esc(self.w(code, 'send')), body))

    def manual_blocks(self, code, slug, b):
        out = []
        if b.get('stages'):
            key = b['stages']
            base = key.rsplit('.', 1)[0]
            items = []
            for n in range(1, 5):
                if n > 1:
                    items.append('<li class="pick">%s</li>' % esc(self.m(code, base + '.pick')))
                items.append('<li class="fight">%s</li>' % esc(self.m(code, base + '.fight', n=n)))
            out.append('<section class="blk" id="stages" aria-labelledby="stages-h">\n<h2 id="stages-h">%s</h2>\n'
                       '<ol class="stages">%s</ol>\n<p>%s</p>\n</section>' % (
                           esc(self.m(code, base + '.stages_h')), ''.join(items), esc(self.m(code, key))))
        if b.get('maps'):
            other = self.by_monster.get(b['maps'])
            if other and self.bosses[other]['page']:
                ob = self.bosses[other]
                base = slug
                maps = [self.q(code, p['name'][code]) for p in ob['places']]
                joined = self.w(code, 'and').join(maps) if len(maps) == 2 else self.w(code, 'list_sep').join(maps)
                link = '<a href="../%s/">%s</a>' % (other, esc(self.q(code, self.boss_name(code, ob))))
                text = esc(self.m(code, base + '.maps', maps='\x00M', name='\x00N'))
                text = text.replace('\x00M', esc(joined)).replace('\x00N', link)
                out.append('<section class="blk" id="maps" aria-labelledby="maps-h">\n<h2 id="maps-h">%s</h2>\n'
                           '<p>%s</p>\n</section>' % (esc(self.m(code, base + '.maps_h')), text))
        return out

    def clips_page(self, lang):
        code = lang['code']
        body = '\n'.join([
            '<div class="wrap page boss clips">',
            '<section class="boss-head">',
            '<p class="eyebrow"><a href="../">%s</a> · %s</p>' % (esc(self.w(code, 'bosses')), esc(self.w(code, 'clips_eyebrow'))),
            '<h1 id="clip-for" data-frame="%s">%s</h1>' % (esc(self.w(code, 'clips_frame')), esc(self.w(code, 'clips_h'))),
            '</section>',
            '<dl class="facts clip-steps">',
            '<div class="row"><dt class="k">%s</dt><dd class="v" id="what-shoot" data-frame="%s">%s</dd></div>' % (
                esc(self.w(code, 'clips_shoot_k')), esc(self.w(code, 'clips_shoot_frame')), esc(self.w(code, 'clips_shoot'))),
            '<div class="row"><dt class="k">%s</dt><dd class="v">%s</dd></div>' % (
                esc(self.w(code, 'clips_how_k')), esc(self.w(code, 'clips_how'))),
            '<div class="row"><dt class="k">%s</dt><dd class="v" id="what-next" data-frame="%s">%s</dd></div>' % (
                esc(self.w(code, 'clips_next_k')), esc(self.w(code, 'clips_next_frame')), esc(self.w(code, 'clips_next'))),
            '</dl>',
            '<p class="clip-act"><a class="btn" id="mail" href="{{about}}#contact" data-subject="%s" data-body="%s">%s</a></p>' % (
                esc(self.w(code, 'clips_subject')),
                esc('|'.join(self.w(code, k) for k in ('clips_body_link', 'clips_body_name', 'clips_body_game'))),
                esc(self.w(code, 'clips_mail'))),
            '<p class="clip-addr" id="addr-line" hidden>%s <b id="addr"></b></p>' % esc(self.w(code, 'clips_addr')),
            '<p class="quiet">%s</p>' % esc(self.w(code, 'clips_consent')),
            '</div>'])
        return {'here': lang['dir'] + 'bosses/clips/', 'page': 'clips', 'alt': 'bosses/clips/',
                'title': self.w(code, 'clips_title'), 'og_title': self.w(code, 'clips_og_title'),
                'description': self.w(code, 'clips_description'), 'body': body,
                'assets': ['boss.css', 'bosses-%s.js' % code, 'clips.js']}

    # --- файлы раздела в assets/ ------------------------------------------------------------------------------------
    def assets(self, langs):
        out = {}
        for name in ASSETS:
            out['assets/' + name] = (self.src / name).read_text(encoding='utf-8').replace('\r\n', '\n')
        # картинки боссов — байтами (assets/boss/360, assets/boss/112) и их стили в конце boss.css; без картинок — ничего
        pics = self.pic_files()
        if pics:
            out['assets/boss.css'] += '\n' + (self.src / 'pics.css').read_text(encoding='utf-8').replace('\r\n', '\n')
            out.update(pics)
        for lang in langs:
            code = lang['code']
            names = {}
            for slug, b in self.bosses.items():
                if not b['page']:
                    continue
                items = {a['key']: self.name_of(code, a) for a in b['attacks'] + b['others']}
                names[slug] = [self.boss_name(code, b), self.en_name(b), items]
            out['assets/bosses-%s.js' % code] = (
                '// Имена боссов и ударов (%s) для письма на странице «Ролики»: [имя, английское имя, {ключ удара: имя}].\n'
                '// Файл собран (work/site/tools/build_site.py) из расчёта раздела; правится там.\n'
                'window.BOSS_NAMES = %s;\n' % (code, json.dumps(names, ensure_ascii=False, separators=(',', ':'))))
        return out


def plural(n, rule):
    if rule == 'slavic':
        a, b = n % 10, n % 100
        if a == 1 and b != 11:
            return 'one'
        if 2 <= a <= 4 and not 12 <= b <= 14:
            return 'few'
        return 'many'
    if rule == 'one_other':
        return 'one' if n == 1 else 'other'
    if rule == 'french':
        return 'one' if n in (0, 1) else 'other'
    return 'other'
