# -*- coding: utf-8 -*-
"""Страницы раздела «Боссы» — для build_site.py: список боссов и страница каждого босса на каждом языке сайта; вид и
слова — принятого автором макета (макет убран, когда раздел встал в site/, 2026-12-02). Страницы «Ролики» больше нет:
слово автора 2026-12-20 «Убрать» (петли делаются из файлов игры, звать игроков снимать не нужно); её прежние файлы
сборка убирает из site/ (retired).

Из чего. Сохранённый расчёт `work/site/src/bosses/calc-<версия>.json` (версию называет `current.txt` рядом; его пишет
calc.py), слова раздела и ручной слой на языках — `words.<код>.json`, имена ударов по общему правилу — `attacks.<код>.json`.
Стили и скрипты раздела — `boss.css`, `boss.js` (переключатель уровня и петли ударов), `bosses.js` (поиск), `maps.js`
(«Карты») там же; сборка кладёт их в assets/ сайта.

Страница босса — форма макета 3 (work/bestiary/hit-clips-site-mock/tools/build3.py; слова автора 2026-12-20: «шикарно!
это то что нужно», «Готова»; каждое решение — work/bestiary/TASK-hit-clips-system-2026-12-20.md). Шапка: имя, место,
строки «Версии» (другие страницы связки — картинка 40 и имя), «Биомы» (у боссов карт), «Сопротивления» босса словами
программы. Раздел «Удары»: уровень боя, под ним строка «Герой» (условия расчёта — герой без брони, сопротивления 0% в
кампании и 75% в конце игры) и сетка карточек в порядке опасности (у боя двух боссов — сетка на каждого, с его именем
над ней); «Другие приёмы» — такая же сетка. Карточка сверху вниз: рамка с петлёй, полоса времени, строка стоек (только
у связки с петлями), имя, строка типа урона и перезарядки, числа с подписью, полоса защит «уклонение · блок · кувырок»,
«✓ …» — что спасает, если это не защита, «Что слышно», пояснение. Места фактов в карточке постоянные: строки сетки общие
у карточек одного ряда (CSS subgrid), длинное имя не сдвигает числа соседей.

Петли ударов — набор work/bestiary/boss-clips/<версия>/ (договор work/bestiary/boss-clips/CONTRACT.md). В раздел его
кладёт `pages.py <проект> --take-clips [<папка набора>]`: `src/bosses/clips/bundles.json` (связки всех страниц — строка
«Версии») и `src/bosses/clips/<связка>/index.json` принятых связок; сами ролики лежат по адресу роликов —
`src/bosses/clips/address.txt` (только https; пусто — рамок нет ни у кого). Ролик: <адрес><версия>/<связка>/<файл>
(clips_base).
Рамки — только у связки с index.json и при заданном адресе; тогда странице нужен ещё источник видео и картинок в
Content-Security-Policy (поле csp страницы; build_site.py дописывает его в политику этой страницы).

Всё видно без скрипта: карточки и числа худшего уровня — в HTML страницы; числа других уровней — в атрибутах
data-v («|» между уровнями), их показывает переключатель. Числа и порядок по алфавиту — по правилам языка страницы.

Картинки боссов (из моделей игры) — `src/bosses/pics/` (делает pics.py из общего набора снимков): в рамке страницы
босса, в строке списка боссов, перед именем босса в строках «Карт» и в строке «Версии»; alt — имя босса на языке
страницы. Нет картинки — в рамке «Кадра пока нет», у строки списка и у имени в строке «Карт» — пустая рамка на
месте картинки. Пока в pics/ ничего нет, страницы и boss.css — прежние байт в байт (стили картинок, pics.css, дописываются к
boss.css только вместе с картинками)."""
import html as htmllib
import json
import re
import shutil
import sys
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

# разделы списка по порядку — те же, что у calc.py; у расчёта версии — только его разделы (в 0.5 — акты 1–4 и
# интерлюдии, в 1.0 — акты 1–6)
SECTIONS = ('act1', 'act2', 'act3', 'act4', 'act5', 'act6', 'interludes', 'pinnacle', 'maps')
TYPES = ('physical', 'fire', 'cold', 'lightning', 'chaos')
END = ('pinnacle', 'maps')      # конец игры: числа — для сопротивлений 75%; кампания и интерлюдии — для 0%
ASSETS = ('boss.css', 'boss.js', 'bosses.js', 'maps.js')
# числа по правилам языка (CLDR): разделитель разрядов, десятичный знак; в испанском четырёхзначные не делятся
GROUP = {'en': ',', 'ru': ' ', 'de': '.', 'es': '.', 'fr': ' ', 'ja': ',', 'ko': ',', 'pt': '.', 'th': ',', 'tr': '.'}
DECIMAL = {'en': '.', 'ru': ',', 'de': ',', 'es': ',', 'fr': ',', 'ja': '.', 'ko': '.', 'pt': ',', 'th': '.', 'tr': ','}
MIN_GROUP = {'es': 2}
THAI_LEAD = 'เแโใไ'
# турецкий алфавит: ç, ğ, ı, ö, ş, ü — свои буквы сразу за c, g, h (ı — перед i), o, s, u; строчные I и İ — ı и i
TURKISH_LOW = str.maketrans({'I': 'ı', 'İ': 'i'})
TURKISH_ORDER = str.maketrans({'ç': 'c\uffff', 'ğ': 'g\uffff', 'ı': 'i', 'i': 'i\uffff', 'ö': 'o\uffff', 'ş': 's\uffff',
                               'ü': 'u\uffff', 'â': 'a', 'î': 'i\uffff', 'û': 'u'})


# --- карточка удара: значки (рисунки макета 3), полоса защит, подписи ----------------------------------------------
_S = 'fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"'
_F = 'fill="currentColor"'
TYPE_ICON = {
    'physical': '<path %s d="M13.5 2.5 6 10M10.8 2.5h2.7v2.7M3.9 8.1l4 4M5.9 10.1 2.5 13.5"/>' % _S,
    'fire': '<path %s d="M8.2 1.2c.5 2.4 3.9 4.1 3.9 7.6A4.1 4.1 0 0 1 8 13.9a4.1 4.1 0 0 1-4.1-4.1c0-1.9 1.1-3 2-4 '
            '.1 1.3.7 2.2 1.5 2.5-.2-2.6.1-5 .8-7.1z"/>' % _F,
    'cold': '<path %s d="M8 1.5v13M2.4 4.75l11.2 6.5M2.4 11.25l11.2-6.5M6.3 2.6 8 4.2l1.7-1.6M6.3 13.4 8 11.8l1.7 1.6"/>' % _S,
    'lightning': '<path %s d="M9.6 1 3.4 9.1h4.1L6.4 15l6.2-8.3H8.5z"/>' % _F,
    'chaos': '<path %s d="M8.6 8.3a1.1 1.1 0 1 1-1.4-1.6 2.6 2.6 0 0 1 3.4 3.2 4 4 0 0 1-6.6-1.6 5.3 5.3 0 0 1 8.7-5"/>' % _S,
}
# три защиты полосы карточки — порядок «уклонение · блок · кувырок»; слова — def_<ключ> слов раздела
DEFENCES = (('evade', '<path %s d="M2 12.5c4.5 0 8-2.5 10.5-8M5 14.5c3.8 0 7-1.8 9-5.5M2.5 9.5c2.8-.3 5-1.6 6.6-4"/>' % _S),
            ('block', '<path %s d="M8 1.8 13.3 3.7V8c0 3.1-2.3 5.3-5.3 6.5C5 13.3 2.7 11.1 2.7 8V3.7z"/>' % _S),
            ('roll', '<path %s d="M13.2 8.6A5.3 5.3 0 1 1 11.4 4M11.8 1.6l-.2 2.6-2.6.1"/>' % _S))
SLASH = '<path class="x" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" d="M2.2 13.8 13.8 2.2"/>'
CHECK = '<path %s d="M3 8.6 6.4 12 13 4.4"/>' % _S
STOPWATCH = '<circle %s cx="8" cy="9.3" r="5.2"/><path %s d="M6.3 1.6h3.4M8 1.6v2.5M8 9.3V6.6M12.2 4.7l1.1-1.1"/>' % (_S, _S)
REPEAT = '<path %s d="M3 7.2A5 5 0 0 1 12.4 5M13 8.8A5 5 0 0 1 3.6 11M12.6 2.4v2.8H9.8M3.4 13.6v-2.8h2.8"/>' % _S
SOUND = '<path %s d="M2 6h2.6L8.4 3v10L4.6 10H2zM11 5.6c1 .9 1 3.9 0 4.8M12.9 3.8c2 1.8 2 6.6 0 8.4"/>' % _S
# ответ защиты в расчёте ('def' удара: calc.py, defences) → вид значка и слово состояния: спасает — горит, не работает —
# зачёркнут, в данных игры не найдено — имя с вопросом. Нет ни одного ответа (и у урона во времени) — полосы нет
ANSWERS = {1: ('on', 'r_saves'), 0: ('off', 'r_fails'), None: ('ask', 'r_unknown')}
SAVERS = ('area', 'none', 'beam', 'ground')     # спасает не защита — строка «✓ <что спасает>»
# подпись под числом — подпись строки прежней карточки («Удар», «В центре») со строчной буквы там, где так пишут
# подпись (немецкие существительные — с прописной, у японского, корейского и тайского регистра нет)
LOWER_CAPTION = ('ru', 'en', 'es', 'fr', 'pt', 'tr')
# ролик — два источника (договор, п. 4): AV1, потом H.264 (Safari без AV1 берёт второй)
SOURCES = (('av1', 'video/mp4; codecs="av01.0.05M.08"'), ('h264', 'video/mp4; codecs="avc1.640020"'))


def esc(text):
    return htmllib.escape(str(text), quote=True)


def svg(inner, cls='ic'):
    return '<svg class="%s" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" focusable="false">%s</svg>' % (
        cls, inner)


def secs(x):
    """Секунды петли для data-атрибутов: 2.5, 1.306."""
    return ('%.3f' % x).rstrip('0').rstrip('.')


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
    согласной (так тайские словари); турецкое — по турецкому алфавиту (c < ç < d, h < ı < i, s < ş < t)."""
    if code == 'tr':
        return name.translate(TURKISH_LOW).lower().translate(TURKISH_ORDER)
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
    def __init__(self, project, langs, general='en', pics=None, clips=None):
        self.project = Path(project)
        self.src = self.project / 'work' / 'site' / 'src' / 'bosses'
        # картинки боссов (pics.py): свои у раздела — src/bosses/pics; пробная сборка может дать другую папку той же формы
        self.pics_dir = Path(pics).resolve() if pics else self.src / 'pics'
        pi = self.pics_dir / 'index.json'
        self.pics = json.loads(pi.read_text(encoding='utf-8')) if pi.is_file() else None
        # петли ударов: связки всех страниц (строка «Версии»), index.json принятых связок (рамки) и адрес роликов —
        # src/bosses/clips (кладёт --take-clips); пробная сборка может дать свой адрес (clips), site/ — только https
        self.clips_dir = self.src / 'clips'
        bp = self.clips_dir / 'bundles.json'
        self.bundles = json.loads(bp.read_text(encoding='utf-8')) if bp.is_file() else {'models': {}, 'pages': {}}
        self.loops = {}
        for ip in sorted(self.clips_dir.glob('*/index.json')):
            ix = json.loads(ip.read_text(encoding='utf-8'))
            self.loops[ix['bundle']] = ix
        if clips is None:
            ap = self.clips_dir / 'address.txt'
            clips = ap.read_text(encoding='utf-8').strip() if ap.is_file() else ''
            if clips and not re.fullmatch(r'https://[^\s"\'<>]+', clips):
                raise SystemExit('src/bosses/clips/address.txt: «%s» — the clips address of site/ is an https address '
                                 '(or nothing: no frames)' % clips)
        elif not re.fullmatch(r'https?://[^\s"\'<>]+', clips):
            raise SystemExit('the clips address «%s» is not an http(s) address' % clips)
        self.clips = clips + ('/' if clips and not clips.endswith('/') else '')
        version = (self.src / 'current.txt').read_text(encoding='utf-8').strip()
        data = json.loads((self.src / ('calc-%s.json' % version)).read_text(encoding='utf-8'))
        self.version, self.head, self.bosses = version, data['head'], data['bosses']
        if any('avoid' in a and 'def' not in a for b in self.bosses.values() for a in b['attacks'] + b['others']):
            raise SystemExit('calc-%s.json is of the old form, without the answers of the three defences: run calc.py '
                             'once more' % version)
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

    # --- уровни -----------------------------------------------------------------------------------------------------
    def variants(self, code, slug, b):
        """[(уровень, подпись кнопки)] — по порядку; худший — последний (кнопка уровня горит на нём сразу)."""
        lv = b['levels']
        kind, levels = lv['kind'], lv['list']
        if kind == 'tier':
            return [(L, '<b>T%d</b>' % t) for L, t in zip(levels, lv['tiers'])]
        if len(b['places']) > 1:
            return [(L, '<b>%d</b> — %s' % (L, esc(p['name'][code]))) for p in b['places'] for L in p['levels']]
        if kind == 'pair':
            return [(L, '<b>%d</b> — %s' % (L, esc(self.m(code, 'pair.%s.%d' % (slug, i + 1)))))
                    for i, L in enumerate(levels)]
        if kind == 'interlude':
            return [(L, '<b>%d</b> — %s' % (L, esc(self.w(code, 'interlude_%d' % (i + 1))))) for i, L in enumerate(levels)]
        return [(L, None) for L in levels]

    # --- страницы ---------------------------------------------------------------------------------------------------
    def pages(self, lang):
        """Страницы раздела одного языка: [{here, page, title, og_title, description, body, assets, alt}]."""
        out = [self.index_page(lang)]
        for slug, b in self.bosses.items():
            if b['page']:
                out.append(self.boss_page(lang, slug, b))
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
        странице нет, — просто названием. Две карты, названные клиентом на этом языке одинаково («Пустошь» 1.0.1),
        — одно слово: босс у них один, а повтор в строке читается как ошибка."""
        out, seen = [], set()
        for p in b['places']:
            r = self.zone_row.get(p['zone'])
            key = r['slug'] if r else p['zone']
            name = esc(r['name'][code] if r else p['name'][code])
            if key in seen or name in seen:
                continue
            seen |= {key, name}
            out.append('<a href="../maps/#%s">%s</a>' % (r['slug'], name) if r else name)
        return esc(self.w(code, 'list_sep')).join(out)

    def boss_biomes(self, slug):
        """(биомы карт босса на атласе, есть ли у босса карта на атласе)."""
        rows = [r for r in self.map_rows.get(slug, []) if r['kind'] != 'offatlas']
        ids = {i for r in rows for i in r['biomes']}
        return [bm['id'] for bm in self.maps['biomes'] if bm['id'] in ids], bool(rows)

    def biome_row(self, code, slug):
        """Строка «Биомы» сведений шапки (биомы карт босса на атласе); без биома — «Биомы — нет», без карты на атласе —
        «Биомы — нет на атласе». Строки «Не встречается» нет — слово автора 2026-12-03."""
        ids, located = self.boss_biomes(slug)
        if not located:
            value = esc(self.w(code, 'bio_offatlas'))
        elif not ids:
            value = esc(self.w(code, 'bio_none'))
        else:
            value = esc(self.w(code, 'list_sep').join(self.biome_names(code, ids)))
        return self.row(code, 'r_biomes', value)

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

    def eyebrow(self, code, b):
        """Строка над именем: «акт 1», «интерлюдия», «верховный босс», «карты» (или своя — из ручного слоя)."""
        if b.get('eyebrow'):
            return self.m(code, b['eyebrow'])
        if b['section'].startswith('act'):
            return self.w(code, 'eyebrow_act', n=b['section'][3:])
        return self.w(code, 'eyebrow_' + b['section'])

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
        eyebrow = self.eyebrow(code, b)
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
            # биома — та же карта)
            places = self.boss_map_links(code, b)
            meta = esc(self.w(code, 'meta_maps', places='\x00')).replace('\x00', places)
            head.append('<p class="boss-meta">%s · %s</p>' % (meta, esc(self.w(code, 'meta_game', game=self.game))))
        else:
            meta = self.places_line(code, b, row=False) + [self.w(code, 'meta_game', game=self.game)]
            head.append('<p class="boss-meta">%s</p>' % esc(' · '.join(meta)))
        # сведения о боссе строками «подпись — значение» (форма строк «Карт»): другие страницы его связки, биомы его
        # карт, его сопротивления — отдельного блока сопротивлений над ударами больше нет
        rows = [self.versions_row(code, slug)]
        if on_maps:
            rows.append(self.biome_row(code, slug))
        rows.append(self.resist_row(code, b))
        head.append('<dl class="facts boss-bio">%s</dl>' % ''.join(rows))
        # кадр: картинка босса во всю высоту рамки (у пары — обе фигуры рядом); нет картинки — «Кадра пока нет»
        shot = self.pic(code, slug, b, '360', 180, 'bs', lazy=False)
        if shot:
            head += ['</div>', '<div class="boss-shot pic%s">%s</div>' % (
                ' two' if len(b['name']['parts']) > 1 else '', shot), '</section>']
        else:
            head += ['</div>', '<div class="boss-shot">', '<p class="clip-none">%s</p>' % esc(self.w(code, 'shot_none')),
                     '</div>', '</section>']
        parts = ['\n'.join(head)]
        # удары: уровень боя, под ним «Герой» (условия расчёта), сетка карточек
        loops = self.frames_of(slug)
        sec = ['<section class="blk atk-sec" id="all" aria-labelledby="all-h">',
               '<h2 id="all-h">%s</h2>' % esc(self.w(code, 'attacks_h'))]
        idx = [str(v[0]) for v in variants]
        lv = []
        if len(variants) > 1:
            tier = ' tier' if b['levels']['kind'] == 'tier' else ''
            buttons = ''.join('<button type="button" class="ls-btn%s%s" aria-pressed="%s">%s</button>'
                              % (tier, ' on' if i == len(variants) - 1 else '', 'true' if i == len(variants) - 1 else 'false',
                                 label) for i, (_, label) in enumerate(variants))
            lv.append('<div class="level-switch" id="level-switch" role="group" aria-label="%s" hidden>'
                      '<span class="ls-label">%s</span><span class="ls-btns">%s</span></div>' % (
                          esc(self.w(code, 'level_aria')), esc(self.w(code, 'level')), buttons))
        elif b.get('cond'):
            # ручное условие боя («бой 1 из 4») — на месте уровня: числа страницы — для этого боя
            lv.append(self.lv_row(code, 'level', esc(self.m(code, b['cond']))))
        # герой расчёта (не босс): без брони, сопротивления 0% в кампании и 75% в конце игры
        lv.append(self.lv_row(code, 'hero', esc('%s · %s' % (self.w(code, 'cond_armour'), self.w(code, 'cond_res', n=res)))))
        sec.append('<div class="lvl">%s</div>' % ''.join(lv))

        def num(a, pick):
            """Число со всеми уровнями: показан худший, остальные — в data-v."""
            vals = [fmt_int(pick(a, a['levels'][L]), code) for L in idx]
            if len(set(vals)) > 1:
                return '<b class="num" data-v="%s">%s</b>' % ('|'.join(vals), vals[-1])
            return '<b class="num">%s</b>' % vals[-1]

        def numbers(a, d):
            out = []
            for label, _ in d['rows']:
                # числа карточки — как на худшем уровне; на другом уровне наибольший кусок удара может быть другим
                # (без центра или частей): тогда под подписью — число этого уровня целиком
                def pick(a, e, label=label):
                    rows = dict(self.danger(a, e, res, code)['rows'])
                    return rows.get(label, self.danger(a, e, res, code)['top'])
                out.append((label, num(a, pick)))
            return out

        grouped = len(whos) > 1
        h = 4 if grouped else 3
        cards, cur_who = [], None
        for a, d in ranked:
            if grouped and a.get('monster') != cur_who:
                if cards:
                    sec.append(self.grid(cards, loops))
                    cards = []
                cur_who = a.get('monster')
                # бой двух боссов: удары каждого — сеткой под его именем
                sec.append('<h3 class="hc-who">%s</h3>' % esc(self.who_name(code, b, cur_who)))
            cards.append(self.card(code, b, a, 'atk-' + a['key'], a['levels'][str(worst)]['types'], numbers(a, d),
                                   a['avoid'], loops, h))
        if cards:
            sec.append(self.grid(cards, loops))
        sec.append('</section>')
        parts.append('\n'.join(sec))
        # другие приёмы: число под сомнением или урона в данных нет — та же карточка, без чисел
        other = []
        for a in held:
            other.append(self.card(code, b, a, 'atk-' + a['key'], a['levels'][str(worst)]['types'], [], a['avoid'],
                                   loops, 3))
        for o in b['others']:
            # удар без числа (под сомнением или числа в данных нет): тип урона, если он известен, и что спасает;
            # приём ручного слоя без урона: «Урон: в данных игры не найден»
            other.append(self.card(code, b, o, ('atk-' if o.get('held') else 'move-') + o['key'], o.get('types'), None,
                                   (o.get('avoid') or 'unknown') if o.get('held') else None, loops, 3))
        if other:
            parts.append('<section class="blk" id="others" aria-labelledby="others-h">\n<h2 id="others-h">%s</h2>\n%s\n'
                         '</section>' % (esc(self.w(code, 'others_h')), self.grid(other, loops)))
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
        page = {'here': lang['dir'] + 'bosses/%s/' % slug, 'page': 'boss', 'alt': 'bosses/%s/' % slug,
                'title': self.w(code, 'boss_title', name=title_name), 'og_title': self.w(code, 'boss_og_title', name=name),
                'description': description,
                'body': body, 'assets': ['boss.css', 'boss.js'],
                'count': (len(ranked), len(held) + len(b['others']))}
        if loops:
            # петли и кадры — с адреса роликов: странице нужен этот источник видео и картинок (build_site.py)
            origin = '{0.scheme}://{0.netloc}'.format(urlsplit(self.clips))
            page['csp'] = {'media-src': origin, 'img-src': origin}
            page['loops'] = loops['bundle']
        return page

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

    def lv_row(self, code, key, value_html):
        """Строка под уровнем боя — подпись в колонке «Уровень», значение — по вертикали первой кнопки уровня."""
        return '<div class="hero-line"><span class="ls-label">%s</span><span class="hero-v">%s</span></div>' % (
            esc(self.w(code, key)), value_html)

    # --- шапка: связка, биомы, сопротивления ---------------------------------------------------------------------
    def versions_row(self, code, slug):
        """Строка «Версии»: картинка 40 и имя каждой другой страницы связки (одна модель и один вид — bundles.json
        набора петель), в порядке связки, за ними — страницы связок того же тела и тех же ударов с другим видом
        (kin: Гориан и Пожиратель), форма строк «Карт». У версии с тем же именем на этом языке («Граф Жеонор» акта
        и карт) — где она («карты»): иначе ссылка читалась бы как ссылка на эту же страницу. Нет других — строки нет."""
        others = [s for s in versions(self.bundles, slug) if (self.bosses.get(s) or {}).get('page')]
        if not others:
            return ''
        names = {s: self.boss_name(code, self.bosses[s]) for s in [slug] + others}
        empty = '<span class="bp none" aria-hidden="true"></span>' if self.has_pics() else ''
        links = []
        for s in others:
            ob = self.bosses[s]
            tag = ('<span class="bp-tag">%s</span>' % esc(self.eyebrow(code, ob))
                   if list(names.values()).count(names[s]) > 1 else '')
            pic = self.pic(code, s, ob, '112', 40, 'bp') or empty
            if pic:
                links.append('<a class="map-boss pic" href="../%s/">%s<span class="bp-name">%s%s</span></a>' % (
                    s, pic, esc(names[s]), tag))
            else:
                links.append('<a class="map-boss" href="../%s/">%s%s</a>' % (s, esc(names[s]), tag))
        return self.row(code, 'versions', ''.join(links))

    def resist_row(self, code, b):
        """«Сопротивления» босса словами программы: «огонь 90% · холод −30% · молния 45%» — стихии цветом и значком,
        по порядку огонь, холод, молния, хаос; нет сопротивлений — «нет»."""
        r = b.get('resist') or {}
        els = [e for e in ('fire', 'cold', 'lightning', 'chaos') if r.get(e)]
        value = ' · '.join('<span class="res-chip t-%s">%s%s %s</span>' % (
            e, svg(TYPE_ICON[e]), esc(self.w(code, 't_' + e)),
            esc(self.w(code, 'pct', n=('−' if r[e] < 0 else '') + fmt_int(abs(r[e]), code)))) for e in els)
        return self.row(code, 'resist_h', value or esc(self.w(code, 'res_none')))

    # --- карточки ударов -------------------------------------------------------------------------------------------
    def frames_of(self, slug):
        """index.json связки страницы, когда её петли есть в разделе и задан адрес роликов; иначе None — карточки без
        рамки, полосы времени и строки стоек."""
        if not self.clips:
            return None
        ix = self.loops.get((self.bundles.get('pages') or {}).get(slug))
        return ix if ix and slug in ix.get('pages', ()) else None

    def grid(self, cards, loops):
        kind = ' loops' + (' one' if unnamed(loops) else '') if loops else ''
        return '<div class="hc-grid%s">\n%s\n</div>' % (kind, '\n'.join(cards))

    def caption(self, code, key):
        """Подпись под числом: «удар», «крит», «в центре», «за три удара»."""
        text = self.w(code, key)
        if key.startswith(('part_', 'u_hits_')) or code not in LOWER_CAPTION:
            return text
        return (text[:1].translate(TURKISH_LOW) if code == 'tr' else text[:1]).lower() + text[1:]

    def seconds(self, code, n):
        """«7,5 с» — перезарядка в строке под именем; число и единица не расходятся."""
        return self.w(code, 'sec', n=n).replace(' ', ' ')

    def frame(self, code, b, key, ix):
        """Три места карточки над именем на странице с петлями: рамка, полоса времени, строка стоек (стойка одна и без
        имени — строка пуста у всех карточек). Петли удара — стойки по очереди (первая видна сразу); удар без своего движения — притушенный кадр и пояснение в рамке; удара
        нет в index.json (договор требует каждый) — пустая рамка: место держится."""
        hit = (ix.get('hits') or {}).get(key) or {}
        base = clips_base(self.clips, ix)
        side = (ix.get('frame') or {}).get('side', 480)
        bar = '<div class="hc-line"><div class="mv-bar"></div></div>'
        if hit.get('loops'):
            names = {s['key']: s['names'].get(code) or s['names'].get(self.general) or '' for s in ix['stances']}
            vids = ''.join('<video%s muted playsinline preload="none" data-len="%s" data-hits="%s">%s</video>' % (
                ' class="on"' if i == 0 else '', secs(lp['len']), ' '.join(secs(t) for t in lp['hits']),
                ''.join('<source src="%s" type="%s">' % (esc(base + ix['files'][kind].replace('{file}', lp['file'])), esc(t))
                        for kind, t in SOURCES)) for i, lp in enumerate(hit['loops']))
            cap = ' · '.join('<span%s>%s</span>' % (' class="mv-cur"' if i == 0 else '', esc(names[lp['stance']]))
                             for i, lp in enumerate(hit['loops'])) if not unnamed(ix) else ''
            return ['<div class="hc-frame">%s</div>' % vids, bar, '<p class="hc-cap">%s</p>' % cap]
        silent = hit.get('silent')
        if silent:
            img, why = '', self.w(code, 'silent_server')
            if silent.get('reason') == 'name':
                part = next((x for x in b['attacks'] + b['others'] if x['key'] == silent.get('part_of')), None)
                why = self.w(code, 'silent_name', name=self.q(code, self.name_of(code, part))) if part else ''
                if silent.get('still'):
                    img = '<img src="%s" width="%d" height="%d" alt="" loading="lazy" decoding="async">' % (
                        esc(base + silent['still']), side, side)
            note = esc(self.w(code, 'silent')) + ('<br>' + esc(why) if why else '')
            return ['<div class="hc-frame still">%s<p class="hc-why">%s</p></div>' % (img, note), bar,
                    '<p class="hc-cap"></p>']
        return ['<div class="hc-frame none"><p class="hc-why">%s</p></div>' % esc(self.w(code, 'clip_none')), bar,
                '<p class="hc-cap"></p>']

    def card(self, code, b, a, anchor, types, nums, avoid, loops, h):
        """Карточка удара. Места фактов постоянные — каждое место есть в каждой карточке (пустое — пустым элементом), и
        строки сетки общие у карточек одного ряда (CSS subgrid): имя, числа и защиты стоят на одной высоте. nums — [(ключ
        подписи, число)], [] — числа нет (под сомнением), None — урона в данных нет; avoid — вид удара (строка «✓ <что
        спасает>») или None (приём ручного слоя: ни полосы, ни «✓»)."""
        empty = '<div class="hc-x"></div>'
        out = ['<article class="hc" id="%s">' % anchor]
        if loops:
            out += self.frame(code, b, a['key'], loops)
        out.append('<h%d class="hc-name">%s</h%d>' % (h, esc(self.name_of(code, a)), h))
        # строка под именем — есть всегда: значки типа урона слева (слово — при наведении), перезарядка справа
        order = sorted(types, key=lambda t: -types[t][1]) if types else []
        icons = ''.join('<span class="hc-ty t-%s" title="%s" role="img" aria-label="%s">%s</span>' % (
            t, esc(self.w(code, 't_' + t)), esc(self.w(code, 't_' + t)), svg(TYPE_ICON[t])) for t in order)
        timers = ''
        if a.get('rate'):
            n = fmt_dec(a['rate'], code)
            timers += '<span class="hc-cd" title="%s">%s<span aria-hidden="true">≈ %s</span><span class="vh">%s</span></span>' % (
                esc(self.w(code, 'rate', n=n)), svg(REPEAT), esc(self.seconds(code, n)), esc(self.w(code, 'rate', n=n)))
        if a.get('cd'):
            n = fmt_dec(a['cd'], code)
            timers += '<span class="hc-cd" title="%s">%s<span aria-hidden="true">%s</span><span class="vh">%s</span></span>' % (
                esc(self.w(code, 'cd', n=n)), svg(STOPWATCH), esc(self.seconds(code, n)), esc(self.w(code, 'cd', n=n)))
        out.append('<div class="hc-top"><span class="hc-tys">%s</span>%s</div>' % (icons, timers))
        # числа: точные, крупно, подпись под числом; один тип урона — цвет числа
        tone = ' t-' + order[0] if len(order) == 1 else ''
        if nums:
            out.append('<div class="hc-nums">%s</div>' % ''.join(
                '<div class="hc-num%s" data-k="%s"><span class="hc-v">%s</span><span class="hc-k">%s</span></div>' % (
                    tone, k, v, esc(self.caption(code, k))) for k, v in nums))
        elif nums is None and not types:
            out.append('<div class="hc-nums"><p class="hc-none">%s</p></div>' % esc(self.w(code, 'dmg_unknown')))
        else:
            out.append(empty)
        # три защиты значком и словом — всегда все три, на своих местах; ответ у каждой свой
        answers = a.get('def') or ()
        known = any(x is not None for x in answers)
        if known:
            lis = []
            for (k, icon), x in zip(DEFENCES, answers):
                cls, said = ANSWERS[x]
                word = self.w(code, 'def_' + k)
                state = '%s — %s' % (self.w(code, said), word)
                lis.append('<li class="%s" title="%s">%s<span aria-hidden="true">%s</span><span class="vh">%s</span></li>' % (
                    cls, esc(state), svg(icon if x is None else icon + SLASH),
                    esc(self.w(code, 'def_ask', name=word) if x is None else word), esc(state)))
            out.append('<ul class="hc-def">%s</ul>' % ''.join(lis))
        else:
            out.append(empty)
        # что спасает, если это не защита; не найдено в данных — так и сказано
        if avoid in SAVERS:
            out.append('<p class="hc-yes">%s<span class="vh">%s — </span><span>%s</span></p>' % (
                svg(CHECK), esc(self.w(code, 'r_saves')), esc(self.w(code, 'avoid_%s_yes' % avoid))))
        elif avoid == 'unknown' and not known:
            out.append('<p class="hc-yes unknown">%s</p>' % esc(self.w(code, 'saves_unknown')))
        else:
            out.append(empty)
        if a.get('hear'):
            out.append('<p class="hc-hear">%s<span class="vh">%s — </span><span>%s</span></p>' % (
                svg(SOUND), esc(self.w(code, 'r_hear')), esc(self.m(code, a['hear']))))
        else:
            out.append(empty)
        out.append('<p class="hc-lead">%s</p>' % esc(self.m(code, a['note'])) if a.get('note') else empty)
        out.append('</article>')
        return ''.join(out)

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
        return out

    def retired(self, langs):
        """Файлы, которые раздел больше не собирает, — сборка убирает их из site/, чтобы хостинг не отдавал старое:
        страница «Ролики» на каждом языке, её скрипт и имена боссов для её письма (слово автора 2026-12-20 «Убрать»)."""
        out = ['assets/clips.js']
        for lang in langs:
            out += [lang['dir'] + 'bosses/clips/index.html', 'assets/bosses-%s.js' % lang['code']]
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


# --- набор петель ударов → раздел ----------------------------------------------------------------------------------
def clips_base(address, ix):
    """Где лежат ролики связки: <адрес><версия>/<связка>/. Версия — folder из index.json (договор, п. 2: после патча те же файлы
    остаются в папке версии, с которой их выложили), а нет его — версия набора."""
    return '%s%s/%s/' % (address, ix.get('folder') or ix['game'], ix['bundle'])


def versions(bundles, slug):
    """Другие страницы того же босса: своей связки по порядку, потом связок того же тела с другим видом (kin)."""
    models = bundles.get('models') or {}
    name = (bundles.get('pages') or {}).get(slug)
    out = []
    for n in [name] + list((models.get(name) or {}).get('kin') or ()):
        out += [s for s in (models.get(n) or {}).get('pages') or () if s != slug and s not in out]
    return out


def unnamed(ix):
    """Стойка у связки одна, и имени у неё нет (договор: пусто на всех языках) — строки стоек карточкам не нужно."""
    st = ix.get('stances') or []
    return len(st) == 1 and not any((st[0].get('names') or {}).values())


def check_set(folder, version, calc, codes):
    """Связки набора, которые раздел может взять: {связка: index.json} и {связка: [почему нет]} — по договору
    (work/bestiary/boss-clips/CONTRACT.md): формат 1, страницы — как в bundles.json, версия — версия раздела, каждый
    удар страниц связки записан ровно одним видом, файлы петель и кадров лежат в наборе, у стоек — имена на языках
    сайта (единственная стойка может быть без имени — тогда пусто на всех языках). Приём без числа («Другие приёмы»), которого в index.json нет, — не отказ: его рамка остаётся пустой."""
    bundles = json.loads((folder / 'bundles.json').read_text(encoding='utf-8'))
    taken, refused = {}, {}
    for ip in sorted(folder.glob('*/index.json')):
        name, why = ip.parent.name, []
        ix = json.loads(ip.read_text(encoding='utf-8'))
        model = (bundles.get('models') or {}).get(name)
        if ix.get('format') != 1:
            why.append('format %r, not 1' % ix.get('format'))
        if ix.get('bundle') != name:
            why.append('bundle «%s» in the folder «%s»' % (ix.get('bundle'), name))
        if not model:
            why.append('no bundle «%s» in bundles.json' % name)
        elif list(ix.get('pages') or ()) != list(model.get('pages') or ()):
            why.append('pages %s, bundles.json %s' % (ix.get('pages'), model.get('pages')))
        if ix.get('game') != version:
            why.append('game %s, the section shows %s' % (ix.get('game'), version))
        if 'folder' in ix and not re.fullmatch(r'\d+(?:\.\d+)+', str(ix['folder'])):
            why.append('folder %r is not a version' % ix['folder'])
        stances = {s.get('key'): s.get('names') or {} for s in ix.get('stances') or ()}
        for key, names in stances.items():
            lost = [c for c in codes if not names.get(c)]
            if lost and not unnamed(ix):
                why.append('stance «%s» has no name in %s' % (key, ', '.join(lost)))
        hits, files = ix.get('hits') or {}, ix.get('files') or {}
        if sorted(files) != ['av1', 'h264'] or not all('{file}' in f for f in files.values()):
            why.append('files %s' % files)
        for s in ix.get('pages') or ():
            b = calc.get(s)
            if not b:
                why.append('page %s is not in the calculation' % s)
                continue
            lost = [a['key'] for a in b['attacks'] if a['key'] not in hits]
            if lost:
                why.append('%s: %d hit(s) not in hits (%s)' % (s, len(lost), ', '.join(lost[:5])))
        for key, h in sorted(hits.items()):
            kinds = [k for k in ('loops', 'silent') if k in h]
            if len(kinds) != 1:
                why.append('%s: %s' % (key, 'both loops and silent' if kinds else 'neither loops nor silent'))
                continue
            for lp in h.get('loops') or ():
                if lp.get('stance') not in stances:
                    why.append('%s: stance «%s» is not in stances' % (key, lp.get('stance')))
                if not lp.get('len') or any(not 0 <= t <= lp['len'] for t in lp.get('hits') or ()):
                    why.append('%s: len %s, hits %s' % (key, lp.get('len'), lp.get('hits')))
                for kind, pattern in files.items():
                    if not (ip.parent / pattern.replace('{file}', str(lp.get('file')))).is_file():
                        why.append('%s: no file %s' % (key, pattern.replace('{file}', str(lp.get('file')))))
            silent = h.get('silent') or {}
            if silent.get('reason') == 'name':
                if not (hits.get(silent.get('part_of')) or {}).get('loops'):
                    why.append('%s: part of «%s», which has no loops' % (key, silent.get('part_of')))
                if not silent.get('still') or not (ip.parent / silent['still']).is_file():
                    why.append('%s: no still %s' % (key, silent.get('still')))
            elif 'silent' in h and silent.get('reason') != 'server':
                why.append('%s: silent for the reason %r' % (key, silent.get('reason')))
        if why:
            refused[name] = why
        else:
            taken[name] = ix
    return bundles, taken, refused


def take_clips(project, folder=None):
    """Набор петель → src/bosses/clips: bundles.json всех страниц (строка «Версии») и index.json каждой связки, которую
    раздел может взять (check_set); прежние связки раздела, которых нет в наборе, убираются; адрес роликов
    (address.txt) остаётся прежним — нет файла, он заводится пустым. Сами ролики в раздел не идут: их отдаёт адрес
    роликов, там лежат папки набора как есть (<адрес><версия>/<связка>/<файл>)."""
    project = Path(project).resolve()
    src = project / 'work' / 'site' / 'src' / 'bosses'
    version = (src / 'current.txt').read_text(encoding='utf-8').strip()
    folder = Path(folder).resolve() if folder else project / 'work' / 'bestiary' / 'boss-clips' / version
    if not (folder / 'bundles.json').is_file():
        raise SystemExit('no bundles.json in %s' % folder)
    calc = json.loads((src / ('calc-%s.json' % version)).read_text(encoding='utf-8'))['bosses']
    codes = sorted(p.stem for p in (project / 'planner' / 'lang').glob('*.json') if p.stem != 'raw')
    bundles, taken, refused = check_set(folder, version, calc, codes)
    pages = {s for s, b in calc.items() if b['page']}
    out = src / 'clips'
    out.mkdir(exist_ok=True)
    for old in sorted(out.iterdir()):
        if old.is_dir() and old.name not in taken:
            shutil.rmtree(old)
            print('removed: clips/%s (no longer in the set)' % old.name)

    def put(path, data):
        data = data.replace(b'\r\n', b'\n')
        if not path.is_file() or path.read_bytes() != data:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            print('written: %s' % path.relative_to(src).as_posix())

    put(out / 'bundles.json', (folder / 'bundles.json').read_bytes())
    for name in taken:
        put(out / name / 'index.json', (folder / name / 'index.json').read_bytes())
    if not (out / 'address.txt').is_file():
        put(out / 'address.txt', b'')
    if bundles.get('game') != version:
        print('note: bundles.json names the game %r, the section shows %s (the contract: the version of the set)' % (
            bundles.get('game'), version))
    no_bundle = sorted(pages - set(bundles.get('pages') or {}))
    shared = [m for m in (bundles.get('models') or {}).values() if len(m.get('pages') or ()) > 1]
    print('set %s: %d bundles of %d pages (%d bundles shared by %d pages — the row «Версии»)%s' % (
        folder, len(bundles.get('models') or {}), len(bundles.get('pages') or {}), len(shared),
        sum(len(m['pages']) for m in shared), '; pages without a bundle: %s' % ', '.join(no_bundle) if no_bundle else ''))
    print('bundles with loops taken: %s' % (', '.join('%s (%s)' % (n, ', '.join(ix['pages'])) for n, ix in taken.items())
                                           or 'none'))
    for name, why in refused.items():
        print('NOT taken: %s — %s' % (name, '; '.join(why[:8])))
    address = (out / 'address.txt').read_text(encoding='utf-8').strip()
    print('clips address: %s' % (address or 'none — the pages stand without frames (src/bosses/clips/address.txt)'))
    return 1 if refused else 0


if __name__ == '__main__':
    if len(sys.argv) >= 3 and sys.argv[2] == '--take-clips':
        sys.exit(take_clips(sys.argv[1], sys.argv[3] if len(sys.argv) > 3 else None))
    raise SystemExit('python -X utf8 work/site/tools/bosses/pages.py <project> --take-clips [<set folder>]\n'
                     '(the pages themselves are built by work/site/tools/build_site.py)')
