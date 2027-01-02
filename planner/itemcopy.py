# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Вещь из буфера обмена игры: разбор текста и выбор слота, в который она идёт.

Игрок наводит на вещь и жмёт Ctrl+Alt+C — игра кладёт в буфер её текст. Формат сверен с копией из
русского клиента (2026-11-15):

    Класс предмета: Нательные доспехи
    Редкость: Редкий
    Колючий спаситель
    Полные латы
    --------
    Уровень предмета: 47
    --------
    +36% к сопротивлению холоду (rune)
    --------
    { Префикс "Шипованный" (Уровень: 10) — Броня }
    +36(28-56) к броне

Секции разделены строкой дефисов. У каждого аффикса — заголовок в фигурных скобках: префикс или суффикс,
имя и «Уровень: N» — тир (1 — лучший). В строке свойства за выпавшим числом в скобках стоит
диапазон тира. Гибридный аффикс — один заголовок и две строки. Руны и собственные свойства помечены
в конце строки по-английски: (rune), (implicit).

Простая копия (Ctrl+C) заголовков не несёт, а одинаковые свойства разных аффиксов в ней сложены
(здоровье гибрида плюс здоровье чистого префикса) — тир по ней не узнать. Сравнению по статам
(herostats.py) тир и не нужен: там нужна как раз сумма, поэтому годится и такая копия. Свойства её лежат там же, где у
подробной, — в mods (own_mods), только без сторон, ступеней и пределов броска; помощнику крафта этого мало (short).

Где вещь лежит (надета, в сумке, на земле), в тексте нет. Поэтому копия ничего не меняет сама: она
показывает вещь против своего слота, а «надеть» подтверждает игрок.

Слова клиента — строки таблицы игры ClientStrings на языке клиента (каталог, слой языка: copy): копия читается
на любом из десяти языков игры. Встроенные русские и английские — на случай, когда каталога нет.
"""
import itertools
import re
import basepick
import coins
import itemstats
import modeffect
import slotwear
import i18n

from i18n import tr

SEP = '--------'
MAX_CHARS = 20000          # текст вещи — пара тысяч знаков; длиннее — в буфере не вещь
# Подписи копии на языке клиента — строки таблицы игры ClientStrings (каталог: слой языка, поле copy; сборщик —
# catalog/build.py). Язык узнаётся по первой строке копии («Item Class: …» на любом из языков игры). Пока каталог
# подписи не назвал (проверки, старый каталог), действуют встроенные русские и английские — те же строки игры.
BUILTIN = {
    'ru': {'class': 'Класс предмета', 'rarity': 'Редкость', 'ilvl': 'Уровень предмета',
           'rarities': {'Обычный': 'normal', 'Волшебный': 'magic', 'Редкий': 'rare', 'Уникальный': 'unique'},
           'unidentified': 'Неопознано', 'corrupted': 'Осквернено', 'twice': 'Дважды осквернено',
           'cannot': 'Вы не можете использовать этот предмет, его параметры не будут учтены',
           'unscalable': ' — Неизменяемое значение', 'prefix': 'Префикс "{0}"', 'suffix': 'Суффикс "{0}"',
           'implicit': 'Собственное свойство', 'enchant': 'Улучшение', 'crafted': 'Ремесленное {0}',
           'fractured': 'Расколотое {0}', 'desecrated': 'Очернённое {0}', 'tier': '(Уровень: {0})', 'rank': '(Ранг: {0})',
           'uniqueMod': 'Уникальное свойство', 'veiledPrefix': 'Очернённый префикс', 'veiledSuffix': 'Очернённый суффикс',
           'radius': 'Радиус', 'radii': {'Очень маленький': 'verySmall', 'Маленький': 'small', 'Средне-маленький': 'mediumSmall',
                                         'Средний': 'medium', 'Средне-большой': 'mediumLarge', 'Большой': 'large',
                                         'Очень большой': 'veryLarge', 'Огромный': 'massive', 'Меняющийся': 'variable'},
           'flask': {'life': ['Восстанавливает {0} здоровья за {1} сек.'],
                     'lifeEvery': ['Восстанавливает {0} здоровья каждую {1} сек.', 'Восстанавливает {0} здоровья каждые {1} сек.'],
                     'mana': ['Восстанавливает {0} маны за {1} сек.'],
                     'manaEvery': ['Восстанавливает {0} маны каждую {1} сек.', 'Восстанавливает {0} маны каждые {1} сек.'],
                     'lasts': ['Длится {0} сек.'], 'consumes': ['Расходует {0} из {1} зарядов при использовании'],
                     'has': ['Содержит зарядов: {0}'], 'hasOf': ['Содержит {0} из {1} зарядов'],
                     'guard': ['Предотвращает получение {0} урона от ударов']},
           'flaskClasses': ['Флаконы жизни', 'Флаконы маны', 'Обереги']},
    'en': {'class': 'Item Class', 'rarity': 'Rarity', 'ilvl': 'Item Level',
           'rarities': {'Normal': 'normal', 'Magic': 'magic', 'Rare': 'rare', 'Unique': 'unique'},
           'unidentified': 'Unidentified', 'corrupted': 'Corrupted', 'twice': 'Twice Corrupted',
           'cannot': 'You cannot use this item. Its stats will be ignored',
           'unscalable': ' — Unscalable Value', 'prefix': 'Prefix Modifier "{0}"', 'suffix': 'Suffix Modifier "{0}"',
           'implicit': 'Implicit Modifier', 'enchant': 'Enhancement', 'crafted': 'Crafted {0}',
           'fractured': 'Fractured {0}', 'desecrated': 'Desecrated {0}', 'tier': '(Tier: {0})', 'rank': '(Rank: {0})',
           'uniqueMod': 'Unique Modifier', 'veiledPrefix': 'Desecrated Prefix', 'veiledSuffix': 'Desecrated Suffix',
           'radius': 'Radius', 'radii': {'Very Small': 'verySmall', 'Small': 'small', 'Medium-Small': 'mediumSmall', 'Medium': 'medium',
                                         'Medium-Large': 'mediumLarge', 'Large': 'large', 'Very Large': 'veryLarge',
                                         'Massive': 'massive', 'Variable': 'variable'},
           'flask': {'life': ['Recovers {0} Life over {1} Second', 'Recovers {0} Life over {1} Seconds'],
                     'lifeEvery': ['Recovers {0} Life every {1} Second', 'Recovers {0} Life every {1} Seconds'],
                     'mana': ['Recovers {0} Mana over {1} Second', 'Recovers {0} Mana over {1} Seconds'],
                     'manaEvery': ['Recovers {0} Mana every {1} Second', 'Recovers {0} Mana every {1} Seconds'],
                     'lasts': ['Lasts {0} Second', 'Lasts {0} Seconds'],
                     'consumes': ['Consumes {0} of {1} Charge on use', 'Consumes {0} of {1} Charges on use'],
                     'has': ['Currently has {0} Charge', 'Currently has {0} Charges'],
                     'hasOf': ['Currently has {0} of {1} Charge', 'Currently has {0} of {1} Charges'],
                     'guard': ['Protects you from {0} Damage from Hits']},
           'flaskClasses': ['Life Flasks', 'Mana Flasks', 'Charms']},
}
# Строки подсказки флакона и оберега (слой языка, copy.flask; сборщик — catalog/build.py, FLASK_STRINGS): поле -> что
# в нём числа {0}, {1}. По ним разбор кладёт числа, которые пишет игра, в item['flask'] (FLASK_FIELDS) — сами строки в
# plain не идут: «Содержит зарядов: 40» меняется с каждым глотком, а копия того же флакона — тот же предмет (same_item).
FLASK_CLASS_IDS = ('LifeFlask', 'ManaFlask', 'UtilityFlask')      # классы игры флакона жизни, маны и оберега
FLASK_FIELDS = {'life': ('life', 'secs'), 'lifeEvery': ('life', 'every'), 'mana': ('mana', 'secs'),
                'manaEvery': ('mana', 'every'), 'lasts': ('lasts',), 'consumes': ('use', 'charges'), 'has': ('now',),
                'hasOf': ('now', 'charges'), 'guard': ('guard',)}
RE_MID_MARK = re.compile(r'\s*\((?:augmented|[a-z]+(?: [a-z]+)?)\)')     # «1104 (augmented)» внутри строки свойства
FLASK_NUM = r'([+-]?\d+(?:[.,]\d+)?)'


def _flask_rx(template):
    """Шаблон строки подсказки («Восстанавливает {0} здоровья за {1} сек.») -> (regex строки, порядок мест {N} в ней)."""
    parts = re.split(r'\{(\d+)\}', template or '')
    order = [int(p) for i, p in enumerate(parts) if i % 2]
    return re.compile(r'^\s*' + _spaced(parts) + r'\s*$', re.I), order


def _spaced(parts):
    """Части шаблона и места чисел -> regex: пробелы шаблона — любые пробелы (в том числе неразрывные)."""
    out = ''
    for i, part in enumerate(parts):
        if i % 2:
            out += FLASK_NUM
            continue
        words = re.split(r'(\s+)', part)
        for w in words:
            out += r'\s+' if w.isspace() else re.escape(w)
    return out
# Пометка в конце строки свойства — чем оно дано; у обычного аффикса пометки нет. Во всех клиентах — по-английски.
MARKS = {'implicit': 'implicit', 'rune': 'rune', 'added rune': 'rune', 'enchant': 'enchant',
         'crafted': 'explicit', 'fractured': 'explicit', 'desecrated': 'explicit'}
# Чем аффикс дан помимо обычного выпадения: сущностью (ремесленный), очернением, расколом. Сравнению это всё тот же
# аффикс (kind — explicit), а помощнику крафта нужна сама пометка: она хранится у свойства полем how. Клиент
# ставит её словом в заголовке аффикса: «{ Ремесленное Суффикс "саламандры" (Уровень: 7) — … }», «{ Очернённое
# Префикс "Баронский" (Уровень: 7) }» (сверено с копиями игрока 2026-11-20); пометка в конце строки по-английски —
# (crafted), (desecrated), (fractured) — тоже читается.
HOWS = ('crafted', 'fractured', 'desecrated')
# Основы слов, которыми копию читали до таблицы строк игры: остаются вдобавок к ней (род и падеж слова в
# заголовке бывают разные — «Очернённое», «Очернённый»).
STEMS = {'ru': {'desecrated': ('очернён', 'очернен'), 'crafted': ('ремесл',), 'fractured': ('раскол',),
                'enchant': ('улучшение',), 'implicit': ('собственное',), 'unique': ('уникальн',)},
         'en': {'desecrated': ('desecrated',), 'crafted': ('crafted',), 'fractured': ('fractured',),
                'enchant': ('enchant', 'enhancement'), 'implicit': ('implicit',), 'unique': ('unique',)}}
RE_QUOTED = re.compile(r'"([^"]*)"|「([^」]*)」|“([^”]*)”|«\s*([^»]*?)\s*»')


def _norm(text):
    """Для сравнения слов: без регистра, «ё» как «е»."""
    return (text or '').casefold().replace('ё', 'е')


def _num(s):
    """«1104» -> 1104, «2,5» и «2.5» -> 2.5: число строки подсказки (целое — целым)."""
    x = float(s.replace(',', '.'))
    return int(x) if x == int(x) else x


def _word(template):
    """Слово шаблона без места для имени и кавычек: «Префикс "{0}"» -> «префикс», «Crafted {0}» -> «crafted»."""
    return _norm(' '.join(re.sub(r'\{0\}|["「」“”«»:：]', ' ', template or '').split()))


def _paren(template, group):
    """Шаблон «(Tier: {0})» -> regex числа в скобках: и обычные, и широкие скобки и двоеточие («(階層：7)»)."""
    m = re.match(r'^\s*[(（]\s*(.*?)\s*[:：]\s*\{0\}\s*[)）]\s*$', template or '')
    if not m:
        return None
    return re.compile(r'[(（]\s*%s\s*[:：]\s*(?P<%s>\d+)\s*[)）]' % (re.escape(m.group(1)), group), re.I)


class CopyLang:
    """Подписи копии одного языка клиента и как по ним читать строки."""

    def __init__(self, lang, labels, classes=None):
        self.lang = lang
        # «Item Class: », по-французски «Classe d'objet : », по-китайски «物品種類：»
        heads = lambda w: tuple(w + sep for sep in (': ', ' : ', '：', ' ：', ':')) if w else ()
        self.cls, self.rarity, self.ilvl = (heads(labels.get(k)) for k in ('class', 'rarity', 'ilvl'))
        self.rarities = dict(labels.get('rarities') or {})
        self.unidentified = labels.get('unidentified') or None
        self.corrupted = labels.get('corrupted') or None
        self.twice = labels.get('twice') or None
        # у китайского клиента слово внутри «Дважды осквернено» в таблице игры — ссылкой («雙重 [Corrupted]»): в строке
        # предмета она — английским словом или словом клиента
        self.marks = frozenset(x for x in (self.corrupted, self.twice, self.corrupted and self.twice and self.twice.replace(
            BUILTIN['en']['corrupted'], self.corrupted)) if x)
        # «Вы не можете использовать этот предмет, …» — строка начинается с первой части фразы
        cannot = re.split(r'[.,，。、]', labels.get('cannot') or '', maxsplit=1)[0].strip()
        self.cannot = cannot or None
        self.unscalable = labels.get('unscalable') or None
        self.prefix, self.suffix = _word(labels.get('prefix')), _word(labels.get('suffix'))
        stems = STEMS.get(lang) or {}
        self.implicit = [w for w in (_word(labels.get('implicit')),) + stems.get('implicit', ()) if w]
        self.enchant = [w for w in (_word(labels.get('enchant')), _word(labels.get('corruptionEnchant')))
                        + stems.get('enchant', ()) if w]
        # «{ Уникальное свойство — Характеристика }»: свойство уникального предмета — не аффикс, места префикса или
        # суффикса у него нет
        self.unique = [w for w in (_word(labels.get('uniqueMod')),) + stems.get('unique', ()) if w]
        self.how = [(h, w) for h in HOWS for w in (_word(labels.get(h)),) + stems.get(h, ()) if w]
        self.tier, self.rank = _paren(labels.get('tier'), 'tier'), _paren(labels.get('rank'), 'rank')
        # строка нераскрытого очернённого свойства («Очернённый префикс», «Desecrated Suffix») -> его сторона
        self.veiled = {w: gen for gen, w in (('prefix', _norm(labels.get('veiledPrefix'))),
                                             ('suffix', _norm(labels.get('veiledSuffix')))) if w}
        # радиус утерянного самоцвета: «Радиус: Средний» -> размер (код каталога: small, medium, large, veryLarge …)
        self.radius = heads(labels.get('radius'))
        self.radii = {_norm(w): k for w, k in (labels.get('radii') or {}).items() if w}
        # строки подсказки флакона и оберега (copy.flask): [(поле, regex строки, порядок мест {N})] — только у копии класса
        # флакона или оберега (слова класса — classes слоя языка, по классу игры): у прочих предметов разбор как был
        self.flask_classes = set(labels.get('flaskClasses') or ()) | {
            w for w, cid in (classes or {}).items() if cid in FLASK_CLASS_IDS}
        self.flask = []
        for field, forms in (labels.get('flask') or {}).items():
            if field not in FLASK_FIELDS:
                continue
            for t in (forms if isinstance(forms, list) else [forms]):
                if isinstance(t, str) and '{0}' in t:
                    rx, order = _flask_rx(t)
                    self.flask.append((field, rx, order))

    def flask_line(self, line):
        """Строка подсказки флакона или оберега («Восстанавливает 1104 здоровья за 3 сек.», «Расходует 10 из 75 зарядов при
        использовании») -> (поле, {число по FLASK_FIELDS: значение}); пометка «(augmented)» у числа не мешает. Не такая —
        None."""
        if not self.flask:
            return None
        text = RE_MID_MARK.sub('', line or '').strip()
        for field, rx, order in self.flask:
            m = rx.match(text)
            if m:
                by_place = dict(zip(order, (_num(g) for g in m.groups())))
                return field, {name: by_place.get(i) for i, name in enumerate(FLASK_FIELDS[field])}
        return None

    def is_corrupted(self, line):
        """Строка — пометка игры «Осквернено» или «Дважды осквернено»: целиком. Само слово бывает и в короткой строке свойства
        («타락한 상태에서 개조 가능» — «Можно изменять, несмотря на осквернение»): она — не пометка, а свойство предмета."""
        return line in self.marks


_LANGS = [CopyLang(k, v) for k, v in BUILTIN.items()]
_CAT = None         # каталог данных игры (use_catalog): им same_item узнаёт строку, которую клиент перевёл заново


def use_catalog(cat):
    """Подписи копии всех языков клиента из каталога (слой языка, поле copy). Нет их — встроенные ru и en."""
    global _LANGS, _CAT
    _CAT = cat
    packs = (cat or {}).get('lang') or {}
    specs = [CopyLang(lang, p['copy'], p.get('classes')) for lang, p in packs.items() if (p.get('copy') or {}).get('class')]
    _LANGS = specs or [CopyLang(k, v) for k, v in BUILTIN.items()]


def copy_lang(first):
    """Язык копии по её первой строке («Item Class: …»); не копия предмета — None."""
    return next((spec for spec in _LANGS if _after(first, spec.cls) is not None), None)


def veiled(mod, lang=None):
    """Нераскрытое очернённое свойство (задание 27): кость брошена, свойство ещё не раскрыто — у аффикса одна строка без
    чисел, и это строка игры «Очернённый префикс» / «Очернённый суффикс» (таблица строк игры ClientStrings:
    ItemDisplayVeiledPrefix / ItemDisplayVeiledSuffix; каталог — слой языка, copy) на языке клиента lang (у языка этих
    строк нет или язык не известен — на любом). Сторона — 'prefix' | 'suffix'; не оно — None. Пока свойство не раскрыто,
    его нет: у строки нет статов, мера сравнения её не считает; помощник крафта ведёт её к раскрытию."""
    if not mod or mod.get('kind') != 'explicit' or len(mod.get('lines') or ()) != 1 or any(mod.get('values') or ()):
        return None
    text = _norm(' '.join(str(mod['lines'][0]).split()))
    specs = [spec for spec in _LANGS if spec.lang == lang and spec.veiled] or _LANGS
    return next((spec.veiled[text] for spec in specs if text in spec.veiled), None)


RE_HEAD = re.compile(r'^\{\s*(.*?)\s*\}$')
RE_RANGE = re.compile(r'\(\s*-?\d+(?:[.,]\d+)?\s*[-–—]\s*-?\d+(?:[.,]\d+)?\s*\)')
RE_NUM = re.compile(r'\d+(?:[.,]\d+)?')
# число строки копии и предел его броска; первой — скобка с пределом, перед которой числа нет
RE_COUNT = re.compile(RE_RANGE.pattern + r'|([-+]?)(\d+(?:[.,]\d+)?)(?:\(\s*(-?\d+(?:[.,]\d+)?)\s*[-–—]\s*(-?\d+(?:[.,]\d+)?)\s*\))?')
RE_PERCENT = re.compile(r'#\s*%|%\s*#')
RE_MORE = re.compile(r'#% (?:more|increased)\b')         # английская фраза игры
# пометка игры — одно-два английских слова: «(rune)», «(added rune)»; «Repoussé(e)» и «(exceto para corrida)» — слова свойства
RE_MARK = re.compile(r'\s*\(([a-z]{3,}(?: [a-z]+)?)\)$')


def _after(line, prefixes):
    """Остаток строки после одного из начал («Класс предмета: »), иначе None."""
    for p in prefixes:
        if line.startswith(p):
            return line[len(p):].strip()
    return None


def is_item(text):
    """Похоже ли содержимое буфера на текст вещи. Всё остальное программа не разбирает и не хранит."""
    if not isinstance(text, str) or not text or len(text) > MAX_CHARS:
        return False
    first = text.lstrip().split('\n', 1)[0].strip()
    return copy_lang(first) is not None


def stat_line(line):
    """Строка свойства: текст без пометки и без разметки игры (где та сломана в переводе самой игры, клиент может написать её как
    есть — itemstats.unmark), её форма (каждое число заменено на #), выпавшие числа
    и диапазоны тира. «+95(85-99) к максимуму здоровья» -> форма «+# к максимуму здоровья», число 95. fixed — строка с пометкой
    « — Неизменяемое значение»: усиление свойств предмета её не меняет (modeffect)."""
    text = itemstats.unmark(line).strip()
    mark, fixed = None, False
    m = RE_MARK.search(text)
    if m:
        mark = m.group(1)
        text = text[:m.start()].rstrip()
    for tail in {spec.unscalable for spec in _LANGS if spec.unscalable}:
        if text.endswith(tail):
            text, fixed = text[:-len(tail)].rstrip(), True
    bare = RE_RANGE.sub('', text)
    num = lambda s: float(s.replace(',', '.'))
    ranges = []
    for r in RE_RANGE.findall(text):
        lo, hi = RE_NUM.findall(r)[:2]
        ranges.append((num(lo), num(hi)))
    return {'text': text, 'mark': mark, 'shape': RE_NUM.sub('#', bare),
            'values': [num(n) for n in RE_NUM.findall(bare)], 'ranges': ranges, 'fixed': fixed}


def line_on(cat, said, text, lang, keys=(), here=()):
    """Строка свойства text, как её написал клиент языка said, — на странице языка lang: строкой игры с теми же числами и
    пределами броска (itemstats.read_line, write_line). Не свойства, но строки игры: нераскрытое очернённое («Очернённый
    суффикс», veiled) и зачарование амулета («Активирует <узел>») — её же словами на lang. Язык тот же, каталог такой строки
    не знает или её не написать — она сама.

    Одними словами клиент пишет и разные свойства, а другой язык зовёт их по-разному. Чья строка, решают по порядку: строки
    игры (ключи каталога) этого самого свойства — keys, и тогда только они; «+» у числа («+30 к духу» предмета и «30 к духу»
    узла); строки, какие бывают на этом предмете, — here (своего числа, local_…, на другом быть не может); какие бывают на
    предметах вообще (itemstats.item_lines)."""
    if not said or said == lang:
        return text
    theirs, ours = ((cat.get('lang') or {}).get(x) or {} for x in (said, lang))
    words = theirs.get('copy') or {}
    hidden = next((k for k in ('veiledPrefix', 'veiledSuffix') if words.get(k) and _norm(words[k]) == _norm(text)), None)
    if hidden:
        return (ours.get('copy') or {}).get(hidden) or text
    a, b = theirs.get('anoint') or {}, ours.get('anoint') or {}
    head, _, tail = (a.get('line') or '').partition('{0}')
    if (head or tail) and b.get('line') and text.startswith(head) and text.endswith(tail):
        name = text[len(head):len(text) - len(tail)].strip()
        names = {(b.get('nodes') or {}).get(k) for k, v in (a.get('nodes') or {}).items() if v.strip() == name}
        if len(names) == 1 and None not in names:           # узлы одного имени на lang зовутся по-разному: который это, строка не говорит
            return b['line'].replace('{0}', names.pop().strip())
    import affinity
    kin = affinity.line_on(cat, said, text, lang)
    if kin:
        return kin
    import itemstats
    line = stat_line(text)
    marks, signs, worn = _marks(line['text']), itemstats.line_signs(cat, said), itemstats.item_lines(cat)
    like = {}                                               # ключ строки -> какие числа копии — слова её фразы («каждую 1 секунду»)
    for key, told in itemstats.fitting(cat, said, line['shape'], line['values'])[0]:
        if key not in like or len(told) < len(like[key]):
            like[key] = told
    plus = any(own for own, _roll in marks)
    like = sorted(({k: v for k, v in like.items() if k in keys} or like).items(), key=lambda x: (
        x[0] in signs and bool(signs[x[0]]) != plus, x[0] not in here, bool(here) and x[0].startswith('local_'), x[0] not in worn))
    words = lambda key, code: {itemstats.search_form(x) for x in (((cat.get('lang') or {}).get(code) or {}).get('stats') or {}).get(key) or ()}    # noqa: E731
    spare = None                            # строка есть, но своих слов у языка lang для неё нет: клиент пишет её по-английски
    for one in (False, True):               # «дополнительный снаряд» — один: другой язык пишет его числом
        for key, told in like:
            got = _line_of(cat, said, line, lang, key, told, marks, one)
            english = words(key, 'en') if got else ()
            if got and (lang == 'en' or not words(key, lang) <= english) and (not spare or english & spare[1]):
                return got                  # или её двойник: те же слова игры и по-английски, а перевод есть
            spare = spare or (got and (got, english))
        if spare:
            return spare[0]
    twin = itemstats.seconds(cat, said).get(itemstats.search_form(line['shape'])) if '#' not in line['shape'] else None
    pair = next((x for x in (ours.get('stats') or {}).get(twin) or () if x.count('\n') == 1 and '#' not in x.split('\n')[1]), None)
    return ' '.join(pair.split('\n')[1].split()) if pair else text


def _line_of(cat, said, line, lang, key, told, marks, one=False):
    """Строка копии line (stat_line) клиента said как строка игры key — на языке lang, или None: такой её не написать. told —
    какие числа копии стоят в самой фразе (itemstats.fitting), marks — «+» и пределы броска чисел (_marks). one — у фразы без
    числа число — единица."""
    import gamedata
    import itemstats
    if any(abs(line['values'][n] - float(x.replace(',', '.'))) > 1e-9 for n, x in told.items()):
        return None                         # игра сменила число самой фразы раньше каталога: на lang стояло бы прежнее
    got = itemstats.read_line(cat, said, line['shape'], line['values'], allowed=(key,))
    if not got or got[0] != key:
        return None
    # число игры -> число стата, как в паспорте предмета: у «меньше — лучше» — размер уменьшения
    nums = [None if v is None else gamedata.way(cat, gid) * v for gid, v in zip(key.split(), got[1])]
    if one:
        if nums != [None]:
            return None
        nums = [got[2]]
    form = itemstats.own_line(cat, said, line['shape'], line['values'], (key,))[0]
    if None in nums:                        # слова выбирает число, о котором строка молчит, — его называет сама фраза
        ways = [gamedata.way(cat, gid) for gid in key.split()]
        full = gamedata.unsaid(cat, said, key, [x if x is None else w * x for x, w in zip(nums, ways)], form)
        nums = [w * x for x, w in zip(full, ways)] if full else nums
    if one or None in nums:
        # числа, что решает, какой фразой писать строку, клиент не назвал: годится, если этой самой её с такими числами и пишут
        back = itemstats.write_line(cat, key, nums, said, own=True)
        again = stat_line(back[0]) if back else None
        if not again or itemstats.norm(again['shape']) != itemstats.norm(line['shape']) or again['values'] != line['values']:
            return None
    theirs, ours, english = ((((cat.get('lang') or {}).get(x) or {}).get('stats') or {}).get(key) or () for x in (said, lang, 'en'))
    if {itemstats.norm(form)} <= set(map(itemstats.norm, ours or english)) <= set(map(itemstats.norm, theirs)):
        return ' '.join(line['text'].split())       # своих слов у языка lang нет: они те же
    mine, spots = [x for n, x in enumerate(marks) if n not in told], itemstats.places(cat, said, key, form)
    more = any(map(RE_MORE.search, english))
    signs = next((s[key] for s in (itemstats.line_signs(cat, x) for x in (lang, 'en')) if key in s), None)

    def say(n, lo, _hi):
        """Число n-го свойства — как в копии: с пределом его броска («62(62-85)», знак предела — как у числа) и с «+»: у нуля
        игра пишет его тоже («+0(0-30)»), а есть ли он у строки, о которой каталог молчит, говорит сама копия. Но не у «#%
        more» и «#% increased»: у них «+» — слово языка копии («+10% de dano» — «на 10% больше»)."""
        spot = spots[n] if n < len(spots) else None
        own, roll = mine[spot] if isinstance(spot, int) and spot < len(mine) else (False, None)
        turn = -1 if lo < 0 else 1
        plus = lo == 0 and n in signs if signs is not None else own and lo >= 0 and not more
        return ('+' if plus else '') + '%g' % lo + ('(%g-%g)' % tuple(turn * x + 0.0 for x in roll) if roll else '')
    here = itemstats.write_line(cat, key, nums, lang, say=say)
    if not here or one and RE_PERCENT.search(here[1]):      # «на 1% больше» клиент не говорил
        return None
    return ' '.join(here[0].split())        # фраза каталога держит и перенос строки, у предмета она одной строкой


def _marks(text):
    """Числа строки копии по порядку (они же values у stat_line): [(стоит ли у числа «+», предел его броска (от, до) или None)].
    Предел — того же знака, что число без минуса: «-30(-30--20)» — (30, 20); минус при пределах без него — слово самой фразы:
    «ㅤ-5(5-4)%» у португальского клиента."""
    out = []
    for sign, num, lo, hi in RE_COUNT.findall(text):
        if num:                             # иначе — предел, перед которым числа нет: stat_line его тоже не считает
            lo, hi = (float(x.replace(',', '.')) if x else None for x in (lo, hi))
            turn = -1 if sign == '-' and lo is not None and min(lo, hi) < 0 else 1
            out.append((sign == '+', None if lo is None else (turn * lo, turn * hi)))
    return out


def lines_on(cat, item, lang):
    """Строки свойств предмета item (itemcopy.parse и identify) — на языке страницы lang: функция от строки его копии, с пределами
    броска или без них (line_on). Чья строка, говорит сам предмет: семейство её свойства, а нет его — что на таком предмете бывает."""
    said = (item or {}).get('lang')
    if not said or said == lang:
        return lambda text: text
    import itemstats
    bare = lambda text: ' '.join(RE_RANGE.sub('', text).split())                                                       # noqa: E731
    fams = {bare(text): m.get('fam') for m in item.get('mods') or () for text in m.get('lines') or ()}

    def on(text):
        fam = (cat.get('mods') or {}).get(fams.get(bare(text))) or {}
        return line_on(cat, said, text, lang, fam.get('lines') or (), itemstats.lines_here(cat, item))
    return on


RE_NUM = re.compile(r'\d+(?:[.,]\d+)?')


def was_now(text, then=None):
    """Строка свойства, что есть на двух предметах, — одной: «+3 к уровню…» и «+2 к уровню…» — «+3 → 2 к уровню…». Второй нет — она
    сама; слова у них разные («увеличение» и «уменьшение») — обе через стрелку."""
    if then is None:
        return text
    if RE_NUM.sub('#', text) != RE_NUM.sub('#', then):
        return '%s \u2192 %s' % (text, then)
    new = iter(RE_NUM.findall(then))
    pair = lambda a, b: a if a == b else '%s \u2192 %s' % (a, b)                                                        # noqa: E731
    return RE_NUM.sub(lambda m: pair(m.group(), next(new)), text)


def _mod_head(inner, spec=None):
    """Заголовок аффикса без скобок: «Префикс "Массивный" (Уровень: 7) — Здоровье» — по шаблонам языка клиента
    (таблица строк игры): префикс или суффикс, имя в кавычках, ступень (тир) и ранг в скобках, метки после тире, последним — на
    сколько процентов свойство усилено (up: modeffect)."""
    spec = spec or _LANGS[0]
    inner, up = modeffect.head(inner)
    parts = [p.strip() for p in inner.split('—')]
    head = parts[0]
    tier = rank = None
    for rx, what in ((spec.tier, 'tier'), (spec.rank, 'rank')):
        m = rx.search(head) if rx else None
        if m:
            if what == 'tier':
                tier = int(m.group('tier'))
            else:
                rank = int(m.group('rank'))
            head = head[:m.start()] + head[m.end():]
    q = RE_QUOTED.search(head)
    name = next((g for g in q.groups() if g is not None), None) if q else None
    kind_text = _norm(' '.join(re.sub(r'[:：]', ' ', RE_QUOTED.sub(' ', head)).split()))
    gen = 'prefix' if spec.prefix and spec.prefix in kind_text else \
        'suffix' if spec.suffix and spec.suffix in kind_text else None
    if any(w in kind_text for w in spec.implicit):
        kind = 'implicit'
    elif any(w in kind_text for w in spec.enchant):
        kind = 'enchant'
    elif not gen and any(w in kind_text for w in spec.unique):
        kind = 'unique'
    else:
        kind = 'explicit' if gen else 'other'
    mod = {'kind': kind, 'gen': gen, 'name': name or None, 'tier': tier,
           'tags': [t.strip() for t in parts[1].split(',') if t.strip()] if len(parts) > 1 else [],
           'lines': [], 'shapes': [], 'values': [], 'ranges': []}
    how = next((h for h, w in spec.how if w in kind_text), None)
    if how:
        mod['how'] = how          # у обычного аффикса поля нет: записи надетых предметов остаются как были
    if up:
        mod['up'] = up            # и у неусиленного: числа копии — броски, усиливает их identify
    return mod


def _radius(line, spec):
    """«Радиус: Средний» (утерянный самоцвет) -> размер радиуса кодом каталога (medium) или None."""
    rest = _after(line, spec.radius) if spec.radius else None
    return spec.radii.get(_norm(' '.join(rest.split()))) if rest else None


def _add_line(mod, line):
    s = stat_line(line)
    mod['lines'].append(s['text'])
    mod['shapes'].append(s['shape'])
    mod['values'].append(s['values'])
    mod['ranges'].append(s['ranges'])
    if s['fixed']:
        mod.setdefault('fixed', []).append(s['text'])
    return s


def parse(text):
    """Разбирает текст вещи. Возвращает словарь или None, если это не вещь.

    mods — свойства по порядку: kind (explicit — аффикс, implicit, rune, enchant, unique — свойство уникального
    предмета), gen (prefix / suffix),
    name, tier, tags и строки (lines — как в игре, shapes — с # вместо чисел). advanced — в копии были
    заголовки аффиксов, то есть тиры известны. loose — сколько строк осталось неразобранными; сами эти
    строки — в plain (sec — номер секции, text, shape, values, mark): в простой копии (Ctrl+C) это и
    строки аффиксов без заголовков — в mods их кладёт identify (own_mods), а у путевого камня читает его разбор
    (waystone.py). radius — размер радиуса утерянного
    самоцвета из строки «Радиус: Средний» (small, medium, large, veryLarge …); у прочих предметов поля нет.
    flask — числа подсказки флакона или оберега, как их пишет игра (FLASK_FIELDS): life / mana — восстановление за глоток,
    secs — за сколько секунд (every — «каждые N сек.»), lasts — сколько длится оберег, use и charges — «Расходует {use} из
    {charges} зарядов», now — сколько зарядов сейчас, guard — оборона; у прочих предметов поля нет.
    """
    if not is_item(text):
        return None
    sections = [[]]
    for raw in text.replace('\r\n', '\n').replace('\r', '\n').split('\n'):
        line = raw.strip()
        if line == SEP:
            sections.append([])
        elif line:
            sections[-1].append(line)
    sections = [s for s in sections if s]
    head = sections[0]
    spec = copy_lang(head[0])
    item = {'cls': _after(head[0], spec.cls), 'rarity': None, 'name': None, 'base': None, 'ilvl': None,
            'identified': True, 'corrupted': False, 'advanced': False, 'mods': [], 'loose': 0, 'plain': [],
            # язык клиента виден по первой строке: по нему берётся слой языка в каталоге данных игры
            'lang': spec.lang}
    names = head[1:]
    if names and _after(names[0], spec.rarity) is not None:
        item['rarity'] = spec.rarities.get(_after(names[0], spec.rarity))
        names = names[1:]
    body = sections[1:]
    if names and spec.cannot and names[0].startswith(spec.cannot):
        # игра сама сказала, что герой вещью пользоваться не может (требования или не тот класс оружия)
        item['unusable'] = True
        names, body = (body[0] if body else []), body[1:]
    if names:
        # у редкой и уникальной вещи две строки — имя и база; у обычной и волшебной одна: в ней и база
        item['name'] = names[0]
        item['base'] = names[1] if len(names) > 1 else names[0]
    def loose(no, s):
        item['loose'] += 1
        item['plain'].append({'sec': no, 'text': s['text'], 'shape': s['shape'], 'values': s['values'],
                              'mark': s['mark']})

    for no, sec in enumerate(body):
        if any(RE_HEAD.match(ln) for ln in sec):
            item['advanced'] = True
            cur = None
            for ln in sec:
                h = RE_HEAD.match(ln)
                if h:
                    cur = _mod_head(h.group(1), spec)
                    item['mods'].append(cur)
                elif cur is not None:
                    s = _add_line(cur, ln)
                    # пометка в строке сильнее заголовка: руна остаётся руной, что бы ни стояло выше
                    if MARKS.get(s['mark']) and MARKS[s['mark']] != 'explicit':
                        cur['kind'] = MARKS[s['mark']]
                    elif s['mark'] in HOWS:
                        cur['how'] = s['mark']
                else:
                    loose(no, stat_line(ln))
            continue
        level = _after(sec[0], spec.ilvl)
        if level is not None:
            digits = RE_NUM.search(level)
            item['ilvl'] = int(float(digits.group(0).replace(',', '.'))) if digits else None
            continue
        if spec.unidentified and sec[0].startswith(spec.unidentified):
            item['identified'] = False
            continue
        if spec.is_corrupted(sec[0]):
            item['corrupted'] = True
            continue
        for ln in sec:
            size = _radius(ln, spec)
            if size:
                item['radius'] = size     # строка «Радиус: Средний» есть только у утерянного самоцвета: поля у прочих нет
                continue
            got = spec.flask_line(ln) if item['cls'] in spec.flask_classes else None
            if got:
                # строка подсказки флакона или оберега: числа, как их пишет игра, — в item['flask'] (у прочих поля нет)
                item.setdefault('flask', {}).update({k: v for k, v in got[1].items() if v is not None})
                continue
            s = stat_line(ln)
            kind = MARKS.get(s['mark'])
            if kind and kind != 'explicit':
                # руна или собственное свойство: своя строка без заголовка, в аффиксы не идёт
                mod = {'kind': kind, 'gen': None, 'name': None, 'tier': None, 'tags': [],
                       'lines': [], 'shapes': [], 'values': [], 'ranges': []}
                _add_line(mod, ln)
                item['mods'].append(mod)
            else:
                loose(no, s)
    return item


# --- вещь в каталоге данных игры ------------------------------------------------------------------
# Вещь узнаётся по идентификаторам игры, а не по словам: её база ищется в каталоге по названию на языке
# клиента (слой языка), от базы известны класс и метки; за каждой строкой аффикса находится его
# семейство в игре. План ссылается на те же семейства, поэтому сравнение не зависит от языка.

def family_of(cat, lang, mod, tags):
    """Семейство аффикса по его строкам на вещи: то же место (префикс / суффикс), столько же строк,
    каждая строка — одно из написаний своей строки семейства (itemstats.fitting: с теми же числами самого текста), и на базе
    с такими метками оно бывает (так различаются «к броне» на доспехе и на поясе). None — такого семейства в каталоге нет.

    Строки игра пишет в своём порядке, не в порядке семейства: у тройного аффикса «Верный» на доспехе — сначала броня
    и энергощит числом, потом их процент. Поэтому годится любой порядок строк."""
    import gamedata
    import itemstats
    vals = mod.get('values') or [()] * len(mod['shapes'])
    fits = [{k for k, _told in itemstats.fitting(cat, lang, sh, vs)[0]} for sh, vs in zip(mod['shapes'], vals)]
    if not all(fits):
        return None
    for key, fam in cat['mods'].items():
        lines = fam.get('lines')
        if not lines or len(lines) != len(fits) or (mod.get('gen') and fam['gen'] != mod['gen']):
            continue
        for order in itertools.permutations(lines):
            if all(k in keys for keys, k in zip(fits, order)) and gamedata.tiers(fam, tags):
                return key
    return None


# поля строк свойства (itemcopy.parse): по записи на каждую строку
LINE_FIELDS = {'shapes': str, 'lines': str, 'values': list, 'ranges': list}


def join_lines(cat, item):
    """Свойство, которое игра пишет не одной строкой, — одной строкой предмета. Копия отдаёт «Накладываемые поджоги
    распространяются» и «на других врагов, находящихся в радиусе 1.5 м …» двумя строками, а это одно свойство: порознь его
    не узнают ни семейство аффикса, ни статы. Какие строки вместе, говорит каталог (itemstats.broken: фразы игры с
    переносом); в тексте и форме между ними остаётся перенос, как во фразе. Соседние строки двух разных свойств остаются
    двумя: такой фразы в игре нет.

    Строки одного свойства стоят рядом: у аффикса — под одним заголовком; у руны и зачарования заголовка нет, и каждая
    строка с пометкой лежит отдельным свойством (стоит пометка только в конце — начало свойства лежит в plain); в простой
    копии — в одной секции plain. Второй раз — то же самое: запись надетого узнаётся так же, как новая копия."""
    import itemstats
    lang, heads = item['lang'], itemstats.broken(cat, item['lang'])
    mods, plain = item.get('mods') or [], item.get('plain') or []

    def size(rows):
        """Сколько строк rows [(форма, числа, место)] от первой — одно свойство игры. 1 — первая сама по себе."""
        for form, n in heads.get(itemstats.search_form(rows[0][0]), ()):
            shape = '\n'.join(sh for sh, _vs, _at in rows[:n])
            if len({at for _sh, _vs, at in rows[:n]}) == 1 and itemstats.search_form(shape) == form \
                    and itemstats.fitting(cat, lang, shape, [v for _sh, vs, _at in rows[:n] for v in vs])[0]:
                return n
        return 1

    def spans(rows):
        """Какие строки rows собрать: [(с какой, по какую)] — с конца, чтобы номера прочих не сбились."""
        out, i = [], 0
        while i < len(rows):
            n = size(rows[i:])
            if n > 1:
                out.insert(0, (i, i + n))
            i += n
        return out

    def glued(parts):
        return '\n'.join(parts) if isinstance(parts[0], str) else [x for xs in parts for x in xs]

    def sound(m):
        return isinstance(m, dict) and all(
            isinstance(m.get(f), list) and len(m[f]) == len(m['shapes']) and all(isinstance(x, kind) for x in m[f])
            for f, kind in LINE_FIELDS.items())

    def bare(m):
        """Строка с пометкой, без заголовка: отдельное свойство из одной строки."""
        return sound(m) and m.get('kind') != 'explicit' and not m.get('name') and len(m['shapes']) == 1

    def told(n, p):
        """Строка plain: (форма, числа, секция); кривая запись — сама по себе."""
        good = isinstance(p, dict) and all(isinstance(p.get(f), kind) for f, kind in (('text', str), ('shape', str), ('values', list)))
        return (p['shape'], p['values'], p.get('sec')) if good else ('', [], (n,))

    for m in filter(sound, mods):
        for a, b in spans([(sh, vs, None) for sh, vs in zip(m['shapes'], m['values'])]):
            for f in LINE_FIELDS:
                m[f][a:b] = [glued(m[f][a:b])]
    for a, b in spans([(m['shapes'][0], m['values'][0], m['kind']) if bare(m) else ('', [], (n,)) for n, m in enumerate(mods)]):
        for f in LINE_FIELDS:
            mods[a][f] = [glued([m[f][0] for m in mods[a:b]])]
        del mods[a + 1:b]
    for m in filter(bare, mods):
        rows = [told(n, p) for n, p in enumerate(plain)]
        for a, (shape, _vs, at) in enumerate(rows):
            n = next((n for _form, n in heads.get(itemstats.search_form(shape), ())
                      if size(rows[a:a + n - 1] + [(m['shapes'][0], m['values'][0], at)]) == n), 0)
            if n:
                up = plain[a:a + n - 1]
                m['lines'] = [glued([p['text'] for p in up] + m['lines'])]
                m['shapes'] = [glued([p['shape'] for p in up] + m['shapes'])]
                m['values'] = [glued([p['values'] for p in up] + m['values'])]
                del plain[a:a + n - 1]
                break
    for a, b in spans([told(n, p) for n, p in enumerate(plain)]):
        plain[a].update(text=glued([p['text'] for p in plain[a:b]]), shape=glued([p['shape'] for p in plain[a:b]]),
                        values=glued([p['values'] for p in plain[a:b]]),
                        mark=next((p['mark'] for p in plain[a:b] if p.get('mark')), None))
        del plain[a + 1:b]


def own_mods(cat, item):
    """Обычные свойства простой копии (Ctrl+C) — в mods, где их держит подробная. Заголовков в такой копии нет, и разбор
    кладёт их строки к прочим (plain), а строки с пометкой — собственное свойство, руну, зачарование — сразу в mods: кто
    читает свойства предмета, видел у него одни эти строки. Чего в простой копии нет, того нет и здесь: стороны, имени,
    ступени и пределов броска.

    Свойства игра пишет одной секцией после уровня предмета, раньше легенды и подсказок. Их секция — первая, где каталог
    узнал хоть одно свойство игры; тогда свойство — каждая её строка, и незнакомая тоже (то же правило у путевого камня:
    waystone.read). Легенда и подсказка остаются в plain. Секции до уровня предмета — числа самой вещи, даже когда строка
    в них — свойство игры («На вашу скорость не влияют замедления» у оберега); «Дарует умение» от базы стоит своей секцией.
    Уровень предмета от разбора строки не оставляет: его секция — первая из тех, которых в plain нет.

    У уникального самоцвета свойства — первая же секция после уровня: собственных строк у баз самоцветов нет, а каталог бывает не знает ни одного
    его свойства («Наказ Бледного владыки» дарует родство по названию).

    Предметы, баз которых в каталоге нет (путевой камень, реликвия, ресурс), читают свои строки сами. Второй раз — то же
    самое: запись надетого узнаётся так же, как новая копия. -> переложены ли строки."""
    import gamedata
    import itemstats
    mods, plain = item.get('mods'), item.get('plain')
    if (item.get('advanced') or item.get('rarity') not in ('magic', 'rare', 'unique') or not isinstance(mods, list)
            or not isinstance(plain, list)
            or any(isinstance(m, dict) and m.get('kind') in ('explicit', 'unique') for m in mods)):
        return False
    lang = item['lang']
    cls = (cat['lang'][lang].get('classes') or {}).get(item.get('cls'))
    if cls is None:             # слова класса каталог не знает — запись прежней версии игры («Щиты»): судит название базы
        gear = basepick.called(cat, lang, item.get('base')) or basepick.of_item(cat, item)
    else:
        gear = gamedata.gear_tags(cat, cls) is not None
    if not gear:
        return False
    rows = {}
    for p in plain:
        if isinstance(p, dict) and all(isinstance(p.get(f), kind) for f, kind in (('sec', int), ('text', str), ('shape', str),
                                                                                 ('values', list))):
            rows.setdefault(p['sec'], []).append(p)
    level = next(n for n in itertools.count() if n not in rows)
    first = min((x for x in rows if x > level), default=None) if (cls, item['rarity']) == ('Jewel', 'unique') and item.get('identified', True) else None
    for n in sorted(x for x in rows if x > level):
        mine = rows[n]
        if n != first and not any(itemstats.read_line(cat, lang, p['shape'], p['values']) for p in mine if not p.get('grant')):
            continue
        for p in mine:
            mod = {'kind': 'unique' if item['rarity'] == 'unique' else 'explicit', 'gen': None, 'name': None, 'tier': None,
                   'tags': [], 'lines': [p['text']], 'shapes': [p['shape']], 'values': [p['values']], 'ranges': [[]]}
            if p.get('mark') in HOWS:
                mod['how'] = p['mark']
            mods.append(mod)
        item['plain'] = [p for p in plain if not any(p is x for x in mine)]
        return True
    return False


def short(item):
    """Предмет из простой копии (Ctrl+C): его свойства известны, а префикс из них каждое или суффикс и сколько их — нет
    (own_mods). Помощнику крафта нужна подробная копия."""
    return any(isinstance(m, dict) and m.get('kind') == 'explicit' and not m.get('gen') for m in (item or {}).get('mods') or ())


def identify(cat, item):
    """Дополняет разобранную вещь сведениями из каталога: cls_id и tags — класс и метки её базы,
    у каждого аффикса fam — его семейство, а каждая строка — фразой игры (itemstats.own_line): числа самого текста («… в радиусе
    3 метров») — текстом, в числах строки остаются числа свойства. Без каталога (или без слоя языка клиента) вещь остаётся
    как есть: слот ей найдётся по слову «Класс предмета», а сравнить её по статам будет нечем. Одним названием игра зовёт
    разные базы: какая из них — решает текст вещи (basepick.of_text)."""
    if not cat or not item or item.get('lang') not in (cat.get('lang') or {}):
        return item
    import gamedata
    # раньше прочего разбора: дальше свойство — одна строка, сколько бы строк ни занимал его текст в игре
    join_lines(cat, item)
    # строка «Дарует умение» — с умением, которое она даёт (grant; признак «тот же предмет» берёт его вместо текста строки —
    # same_lines); раньше прочего разбора: запись надетого, у которой что-то дальше не разберётся, узнаётся так же
    lines = gamedata.grant_lines(cat, item)
    found = dict(lines)
    for i, p in enumerate(item.get('plain') or ()):
        if not isinstance(p, dict):
            continue
        if i in found:
            p['grant'] = {'skill': found[i]['skill'], 'off': found[i]['off']}
        else:
            p.pop('grant', None)
    if own_mods(cat, item):
        lines = None                # номера строк plain стали другими
    # запись надетого, чью базу клиент с тех пор назвал иначе: английское имя базы лежит в ней самой
    return on_base(cat, item, basepick.of_text(cat, item) or basepick.of_item(cat, item), lines)


def on_base(cat, item, base, lines=None):
    """Разобранный предмет — на базе base (запись каталога; None — базы в каталоге нет): base_en — её английское название,
    base_id — номер записи, когда так зовут и другую (basepick.tag), cls_id и tags, семейства свойств (fam), умения (grants).
    base_local — как базу волшебного предмета зовёт клиент: строка base у него — имя вместе со словами свойств.
    lines — строки «Дарует умение» (gamedata.grant_lines), если уже найдены."""
    import gamedata
    for k in ('base_id', 'base_local'):
        item.pop(k, None)
    if base:
        item['cls_id'], item['tags'] = base['class'], base['tags']
        item['base_en'] = base['name']
        if item.get('rarity') == 'magic':
            item['base_local'] = basepick.name_in(cat, item, base)
        item.update(basepick.tag(cat, base))
        # свойства базы, которых на самой вещи не написано (штраф скорости доспеха и щита)
        item['own'] = {k: base[k] for k in ('speed',) if base.get(k)}
    else:
        # Названия базы в каталоге нет (новая база, иное написание): класс берём из строки «Класс
        # предмета» по словам слоя языка, метки — с любой базы этого класса. Слот найдётся, а род доспеха
        # может не совпасть — тогда часть строк просто не сопоставится.
        cls = ((cat['lang'][item['lang']].get('classes') or {}).get(item.get('cls')))
        item['cls_id'] = cls
        item['tags'] = gamedata.gear_tags(cat, cls) if cls else None
    if coins.is_coin(item) and short(item):
        coins.sides(cat, item)
    for m in item.get('mods') or []:
        was = m.get('fam')
        m['fam'] = (family_of(cat, item['lang'], m, item['tags'])
                    if item['tags'] and m.get('kind') == 'explicit' else None)
        if m['fam'] is None and was and m.get('kind') == 'explicit':
            # запись, сделанная до обновления игры: её строку нынешний каталог не узнал, а семейство в ней названо; anew —
            # у свойства теперь другие числа, и с числами копии её строку не сверить (_same_line)
            m['fam'] = gamedata.family_now(cat, was)
            if m['fam'] and m['fam'] != was:
                m['anew'] = True
    game_lines(cat, item)
    game_mods(cat, item)
    modeffect.settle(cat, item)
    # умения, которые даёт предмет, и их уровень — из строки «Дарует умение» (core: умение есть, пока предмет надет)
    grants = gamedata.item_grants(cat, item, lines)
    if grants:
        item['grants'] = grants
    else:
        item.pop('grants', None)
    return item


def game_lines(cat, item):
    """Строки предмета — фразами игры (itemstats.own_line; у опознанного аффикса — фразами его семейства): shape и values
    каждой строки, у строк простой копии — тоже. Текст строк не меняется: по нему узнают тот же предмет."""
    import itemstats
    for m in item.get('mods') or ():
        shapes, values = m.get('shapes') or [], m.get('values') or []
        if len(shapes) != len(values):
            continue
        fam = (cat.get('mods') or {}).get(m.get('fam')) if m.get('fam') else None
        own = [itemstats.own_line(cat, item['lang'], sh, vs, (fam or {}).get('lines')) for sh, vs in zip(shapes, values)]
        m['shapes'], m['values'] = [sh for sh, _vs in own], [vs for _sh, vs in own]
    for p in item.get('plain') or ():
        if isinstance(p, dict) and isinstance(p.get('shape'), str):
            p['shape'], p['values'] = itemstats.own_line(cat, item['lang'], p['shape'], p.get('values') or ())


ROW_PARTS = {'crafted': ('crafted',), 'desecrated': ('desecrated',), 'enchant': ('corruption', 'upgraded')}


def game_mods(cat, item):
    """Предмет класса, о котором в каталоге есть часть jewels (самоцветы: jewels.classes), — у каждой строки свойства id
    свойства игры: mod. Обычное свойство (fam) — ступень семейства на этой базе (у самоцвета она одна; у размера радиуса
    утерянного две — какая, говорит «Уровень: N»); ремесленное (how crafted), очернённое (desecrated) и зачарование
    (kind enchant) — строка части jewels с теми же строками и стороной: у ремесленного — той же базы, у очернённого — на
    метках базы, у зачарования осквернения — по числу (обычное или усиленное сферой Югула). Не нашлось или нашлось два —
    поля нет. У предметов других классов ничего не меняется."""
    jw = (cat or {}).get('jewels') or {}
    if not item or item.get('cls_id') not in (jw.get('classes') or ()):
        return
    import gamedata
    import itemstats
    idx = itemstats.line_index(cat, item.get('lang'))
    tags = item.get('tags') or []
    for m in item.get('mods') or []:
        m.pop('mod', None)
        fam = (cat.get('mods') or {}).get(m.get('fam')) if m.get('fam') else None
        if fam:
            tiers = gamedata.tiers(fam, tags)
            pick = tiers if len(tiers) == 1 else [t for t in tiers if m.get('tier') and t.get('tier') == m['tier']]
            if len(pick) == 1:
                m['mod'] = pick[0]['id']
            continue
        part = 'enchant' if m.get('kind') == 'enchant' else m.get('how') if m.get('kind') == 'explicit' else None
        keys = [{k for k, _sign in idx.get(itemstats.norm(sh)) or ()} for sh in m.get('shapes') or ()]
        side = {'prefix': 'P', 'suffix': 'S'}.get(m.get('gen'))
        found = []
        for name in ROW_PARTS.get(part, ()):
            for row in jw.get(name) or ():
                lines = row.get('lines') or []
                if not keys or len(lines) != len(keys) or row.get('side') != side:
                    continue
                if name == 'crafted' and row.get('base') != item.get('base_en'):
                    continue
                if name == 'desecrated' and not gamedata.fits(row, tags):
                    continue
                if not any(all(k in ks for k, ks in zip(order, keys)) for order in itertools.permutations(lines)):
                    continue
                found.append(row)
        if len(found) > 1:
            # одни строки у двух свойств (зачарование и оно же усиленное): решают числа строки
            vals = [v for vs in m.get('raw') or m.get('values') or () for v in vs]
            found = [r for r in found
                     if len(r.get('st') or ()) == len(vals) and all(lo <= v <= hi for v, (_s, lo, hi) in zip(vals, r['st']))]
        if len(found) == 1:
            m['mod'] = found[0]['id']


# --- вещь и слот ------------------------------------------------------------------------------------

def _sign(n):
    return (n > 0) - (n < 0)


def _classes(owner):
    """Классы предметов слота: у места игры — всё, что игра в него пускает (places: takes; посох вне плана тоже идёт
    в «Оружие»), у слота, записанного автором, — поле classes плана; кривое поле — как пустое."""
    cl = (owner or {}).get('takes') if isinstance((owner or {}).get('takes'), list) else (owner or {}).get('classes')
    return [c for c in cl if isinstance(c, str)] if isinstance(cl, list) else []


def same_lines(item):
    """Строки plain предмета в признаке «тот же предмет» — одно правило у same_item и herostats.signature (задание 8):
    текст игры, а строка дарованного умения (identify: grant) — тем, какое умение она даёт и в какой форме подписи
    (обычной или «в левой руке»). Число в ней — ТЕКУЩИЙ уровень умения, а «(Макс. уровень M)» игра дописывает, пока он ниже
    предела предмета: то и другое она пишет по герою, и тот же предмет после роста героя другим не становится."""
    out = []
    for p in item.get('plain') or ():
        if isinstance(p, dict):
            g = p.get('grant')
            out.append(('grant', g.get('skill'), bool(g.get('off'))) if isinstance(g, dict) else p.get('text'))
    return out


def bare_line(line):
    """Строка свойства без границ ступени: «+12(8-12)% к сопротивлению огню» — «+12% к сопротивлению огню»."""
    return ' '.join(RE_RANGE.sub('', line or '').split())


def _numbers(line):
    """Числа строки без границ ступени, по возрастанию: в строке, переведённой заново, порядок слов бывает другой."""
    return sorted(float(n.replace(',', '.')) for n in RE_NUM.findall(RE_RANGE.sub('', line or '')))


def _phrase(item, m, i):
    """Какие свойства игры говорит i-я строка свойства m: ключи её фразы в слое языка предмета, у строки родства — его название
    (affinity). Пусто — фразы каталог не знает."""
    import affinity
    import itemstats
    if not _CAT:
        return set()
    try:
        name = affinity.named(_CAT, item.get('lang'), m['lines'][i])
        if name:
            return {name}
        return {k for k, _told in itemstats.fitting(_CAT, item.get('lang'), m['shapes'][i], m['values'][i])[0]}
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        return set()


def _same_line(a, m, i, b, n, j):
    """Одно ли говорят i-я строка свойства m предмета a и j-я строка свойства n предмета b: True — одно (границы
    ступени не в счёт), False — разное, None — по словам не видно: числа те же, а фразы одного из них каталог не знает,
    или обновление игры дало этому свойству другие числа."""
    x, y = m['lines'][i], n['lines'][j]
    if bare_line(x) == bare_line(y):
        return True
    if i == j and (m.get('anew') or n.get('anew')) and m.get('fam') == n.get('fam'):
        return None
    if _numbers(x) != _numbers(y):
        # запись, сделанная до того, как программа стала читать усиление свойства в заголовке (modeffect): броски — те же
        old, new = ((q.get('raw') or q.get('values') or [None] * (k + 1))[k] for q, k in ((m, i), (n, j)))
        if old != new or bool(m.get('raw')) == bool(n.get('raw')):
            return False
    if i == j and m.get('fam') and n.get('fam'):
        return m['fam'] == n['fam']
    u, v = _phrase(a, m, i), _phrase(b, n, j)
    if u and v:
        return bool(u & v)
    # обеих фраз каталог не знает, и слова разные: в них стоит имя (узел «Из ничего», «Мании величия») — предметы разные
    return None if u or v or not _CAT else False


def _same_base(a, b):
    """Одна ли база у двух предметов: по каталогу (название базы клиент переводит заново), без него — по словам."""
    return bool(a.get('base_en')) and basepick.same(a, b) or a.get('base') == b.get('base')


def _own_facts(item):
    """Что копия говорит о самом предмете вне свойств: дарованное умение (same_lines), качество, гнёзда, числа прочих
    строк. Того, что игра считает по нынешней базе, здесь нет: «Требуется», броня, урон оружия, шанс блока; слов без
    чисел (легенда, подсказка) — тоже."""
    import itemstats
    pack = ((_CAT or {}).get('lang') or {}).get(item.get('lang')) or {}
    words, props = pack.get('words') or {}, pack.get('props') or {}
    out = []
    for p in same_lines(item):
        if not isinstance(p, str):
            out.append(p)
            continue
        name, rest = (itemstats.RE_COLON.split(p, maxsplit=1) + [''])[:2]
        if name.strip() == words.get('requires') or props.get(name.strip(), 'quality') != 'quality':
            continue
        if name.strip() == words.get('sockets'):
            out.append(len(rest.split()))
        elif _numbers(p):
            out.append(_numbers(p))
    return out


def _renewed(a, b):
    """b — копия того же предмета, что a, у обновлённого клиента. В самом предмете игра хранит базу, уровень, свойства и
    их числа, прочее клиент берёт из своих нынешних таблиц: границы ступеней, названия, слова строк, числа базы
    (обновление 1.0.1 сдвинуло границы 94 ступеней, перевело заново 60 строк русского клиента и 90 имён монет, понизило
    требования 28 нагрудников). Поэтому сверяются редкость, уровень предмета, база, осквернение, дарованное умение,
    качество, гнёзда и свойства по порядку — без границ. Строку, чьих прежних слов каталог не знает, принимают, когда предмет
    узнан по остальному: у редкого и уникального — по имени, у волшебного — по другому его свойству (его имя составлено из
    имён свойств, поэтому не в счёт, зато в счёт номер ступени). Имя редкого клиент тоже переводит заново: иное имя — тот
    же предмет, когда совпали три аффикса."""
    if (any(a.get(k) != b.get(k) for k in ('lang', 'rarity', 'ilvl')) or bool(a.get('corrupted')) != bool(b.get('corrupted'))
            or not (a.get('identified', True) and b.get('identified', True)) or not _same_base(a, b)):
        return False
    old, new = ([m for m in x.get('mods') or () if isinstance(m, dict)] for x in (a, b))
    if len(old) != len(new) or any(len(m.get('lines') or ()) != len(n.get('lines') or ()) for m, n in zip(old, new)):
        return False
    if _own_facts(a) != _own_facts(b):
        return False
    said = [[_same_line(a, m, i, b, n, i) for i in range(len(m.get('lines') or ()))] for m, n in zip(old, new)]
    if any(False in x for x in said):
        return False
    sure = sum(m.get('kind') == 'explicit' and None not in x for m, x in zip(old, said))
    doubt = any(None in x for x in said)
    if a.get('rarity') in ('rare', 'unique'):
        return a.get('name') == b.get('name') or (a['rarity'] == 'rare' and sure >= 3)
    if a.get('rarity') == 'magic':
        return bool(a.get('base_en')) and sure >= 1 and all(m.get('tier') == n.get('tier') for m, n in zip(old, new))
    return bool(a.get('base_en')) and not doubt


def _sums(item):
    """Свойства предмета, как их пишет простая копия: {(вид, строка без чисел): (числа, из скольких строк)} — одинаковые
    строки разных аффиксов сложены, пределов броска нет, и уникальное ли свойство, не видно."""
    out = {}
    for m in item.get('mods') or ():
        for text in (m.get('lines') or ()) if isinstance(m, dict) else ():
            s = stat_line(bare_line(text))
            key = 'explicit' if m.get('kind') == 'unique' else m.get('kind'), s['shape']
            was, n = out.get(key) or ([0] * len(s['values']), 0)
            out[key] = [x + y for x, y in zip(was, s['values'])], n + 1
    return out


def _two_ways(a, b):
    """b — тот же предмет, что a, скопированный другим способом: один — Ctrl+Alt+C, другой — Ctrl+C. Заголовков и пределов
    броска у простой копии нет, а одинаковые свойства в ней сложены, поэтому сверяются суммы свойств (_sums); имя, база,
    редкость, уровень предмета, осквернение и прочие числа (_own_facts) у обеих одни. Дробные числа игра складывает до
    округления («1.3» и «1.3» — «2.7»): сумма строк сходится до половины последнего знака каждой."""
    if (bool(a.get('advanced')) == bool(b.get('advanced')) or not a.get('identified', True) or not b.get('identified', True)
            or any(a.get(k) != b.get(k) for k in ('lang', 'name', 'base', 'rarity', 'ilvl'))
            or bool(a.get('corrupted')) != bool(b.get('corrupted')) or _own_facts(a) != _own_facts(b)):
        return False
    x, y = _sums(a), _sums(b)
    return set(x) == set(y) and all(
        len(x[k][0]) == len(y[k][0]) and all(abs(v - w) < 1e-6 + (0.05 * (x[k][1] + y[k][1]) if x[k][1] != y[k][1] else 0)
                                             for v, w in zip(x[k][0], y[k][0])) for k in x)


def same_item(a, b):
    """Один и тот же предмет: совпал текст из игры — имя, база, редкость, уровень предмета и все строки свойств; строка
    дарованного умения — без уровня и приписки предела (same_lines). Как программа разобрала текст (вид свойства, пометки,
    числа после записи в файл), не в счёт: запись в памяти надетого могла быть сделана прежней версией разбора (свойство
    уникального до 2026-11-23 читалось «прочим»); строку умения в записи разбор узнаёт заново, когда забег читается
    (server.attach_run: identify). Обновлённый клиент пишет тот же предмет иначе — его узнаёт _renewed, а запись берёт
    новую копию (server.fresh_grants). Простая копия (Ctrl+C) и подробная одного предмета — тоже он (_two_ways)."""
    def text(x):
        return [x.get('name'), x.get('base'), x.get('rarity'), x.get('ilvl'), bool(x.get('corrupted')),
                x.get('identified', True), [list(m.get('lines') or ()) for m in x.get('mods') or [] if isinstance(m, dict)],
                same_lines(x)]
    return isinstance(a, dict) and isinstance(b, dict) and (text(a) == text(b) or _renewed(a, b) or _two_ways(a, b))


def improved(a, b):
    """b — тот же предмет, что a, только улучшенный сферами (его не снимали: время, когда его надели, остаётся —
    server.wear). Та же база и тот же уровень предмета, и:
      * редкий или уникальный — с тем же именем: имя редкого сферы не меняют (возвышение, хаос, руна);
      * волшебный, ставший волшебным или редким, — все его свойства остались на месте: усиление, царская сфера,
        сущность их только добавляют, а имя волшебного меняется с каждым свойством (у редкого оно новое). База
        волшебного — по каталогу (basepick.same): в его названии стоят и слова свойств.
    Белый — нет: без свойств его не отличить от другого белого той же базы и уровня (2026-12-02: синий скипетр с
    «+2», улучшенный царской сферой, программа считала новым — и надетым позже, чем на деле)."""
    if not (isinstance(a, dict) and isinstance(b, dict)) or a.get('ilvl') != b.get('ilvl'):
        return False
    if a.get('rarity') in ('rare', 'unique'):
        return a.get('rarity') == b.get('rarity') and a.get('name') == b.get('name') and _same_base(a, b)
    if a.get('rarity') != 'magic' or b.get('rarity') not in ('magic', 'rare') or not b.get('identified', True) \
            or not a.get('base_en') or not basepick.same(a, b):
        return False

    def lines(x):
        return [(m, i) for m in x.get('mods') or [] if isinstance(m, dict) and m.get('kind') == 'explicit'
                for i in range(len(m.get('lines') or ()))]
    old, rest = lines(a), lines(b)
    if not old:
        return False
    for m, i in old:
        at = next((k for k, (n, j) in enumerate(rest) if _same_line(a, m, i, b, n, j)), None)
        if at is None:
            return False
        del rest[at]
    return True


KIND = {'rare': 'explicit', 'unique': 'unique'}        # чем в копии помечены собственные свойства предмета этой редкости (reworked)


def reworked(a, b):
    """b — тот же самый предмет, что a, каким он стал в игре: качество, руна, гнездо, сферы, осквернение. Прежнего больше нет, поэтому
    запись надетого берёт новую копию (server.fresh_grants): без неё окно звало «НЕ НУЖНО» собственный шлем игрока, которому он только
    что поднял качество (31.12.2026). Имя редкого случайно, и сферы его не меняют: та же база, тот же уровень предмета, то же имя, и больше
    половины его свойств на месте, — это он. Уникальных с одним именем бывает несколько: он тот же, когда сошлись все броски его свойств, а бросается хоть одно. У волшебного
    и белого своего имени нет: другой такой же от улучшенного не отличить. Другое дарованное умение — другой предмет: сферы его не
    меняют. Простая копия (Ctrl+C) подробную запись не сменит."""
    if not (isinstance(a, dict) and isinstance(b, dict)) or a.get('rarity') not in ('rare', 'unique') or a.get('advanced') and not b.get('advanced') \
            or any(a.get(k) != b.get(k) for k in ('lang', 'rarity', 'ilvl', 'name')) or not a.get('name') or not b.get('identified', True) \
            or not _same_base(a, b) or not {x for x in same_lines(a) if isinstance(x, tuple)} <= {x for x in same_lines(b) if isinstance(x, tuple)}:
        return False
    old, new = ([list(m.get('lines') or ()) for m in x.get('mods') or () if isinstance(m, dict) and m.get('kind') == KIND[a['rarity']]] for x in (a, b))
    if a['rarity'] == 'rare':
        return bool(old) and 2 * sum(x in new for x in old) > len(old)
    return old == new and any(lo != hi for m in a['mods'] if m.get('kind') == 'unique' for ranges in m.get('ranges') or () for lo, hi in ranges)


def slot_rows(view):
    """Строки слотов из состояния забега: в каждом слоте — то, что в нём носят сейчас (рюкзака нет)."""
    return [r for r in view.get('holders') or [] if r.get('slot')]


def base_row(lad, goals, item):
    """Что план говорит о базе предмета item слоту с лесенкой баз lad (строка слота «Игры»: chain, have, bag): now — ступень,
    на которой герой, new — какая база у предмета, to — её цель, delta — выше она надетой (1), ниже (-1) или 0. goals — цели
    плана списком или по id. None — лесенки у слота нет. Одно место для окна (compare) и строки «под крафт» (Desk.for_white).
    wish — между предметами только ступени с уникальным предметом или «любым»: ни базы, ни класса, которые нужны билду, там нет, и
    такая ступень решает, пока итог героя не говорит обратного (herostats.outdone). Уникальный, чьё умение план развивает (у цели
    умения есть что-то от автора: granted), билду нужен сам — другого такого умения не дадут."""
    if not lad or not lad.get('chain'):
        return None
    import gamedata
    goal_by_id = goals if isinstance(goals, dict) else {g['id']: g for g in goals or ()}
    chain = lad['chain']
    held = lad.get('have') or lad.get('bag')
    now_i = chain.index(held['id']) if held and held['id'] in chain else -1

    def by_name(gid):
        # ступень называет базу предмета: её именем, базой, одинаковой с ней по данным игры, или группой игры, в
        # которую база входит («Скипетры (Sceptre)»), — то же правило, что у «надето» (slotwear.fits)
        g = goal_by_id.get(gid) or {}
        return not g.get('any') and slotwear.fits(g, item)
    named = [i for i, gid in enumerate(chain) if by_name(gid)]
    anys = [i for i, gid in enumerate(chain) if (goal_by_id.get(gid) or {}).get('any')]
    new_i = named[-1] if named else (anys[-1] if anys else None)
    ahead = [goal_by_id.get(gid) or {} for gid in chain[max(now_i, -1 if new_i is None else new_i) + 1:]]
    made = [g for g in ahead if slotwear.forges(g, item)]
    lo, hi = sorted((now_i, now_i if new_i is None else new_i))
    steps = [goal_by_id.get(gid) or {} for gid in chain[lo + 1:hi + 1]]
    vital = {en for g in goal_by_id.values() if g.get('grantUniques') and not g.get('grantBases') and not (g.get('given') or {}).get('auto')
             for en in g['grantUniques']} if any(g.get('unique') for g in steps) else ()
    return {'chain': chain, 'now': held['title'] if held else None,
            'new': goal_by_id[chain[new_i]].get('title') if new_i is not None else gamedata.item_words(_CAT, item)[1],
            'to': chain[new_i] if new_i is not None else None,
            'delta': _sign(new_i - now_i) if new_i is not None and now_i >= 0 else 0,
            'wish': all(g.get('any') or g.get('unique') and g['unique'] not in vital for g in steps),
            # базы в плане названы (самострелы по именам), а не «любая вещь»: тогда о базе есть
            # что сказать — она лучше, хуже или её в плане нет вовсе (to пусто)
            'named': any(not (goal_by_id.get(gid) or {}).get('any') for gid in chain),
            # план называет в этой строке именно базу предмета (а не «любое»)
            'byName': bool(named),
            'forge': slotwear.forge_words(made[-1], item) if made else None,
            'forgeFrom': made[-1]['forgeFrom'] if made else None}


def compare(plan, view, item, fit=None):
    """Куда идёт вещь из буфера: по строке на каждый слот-кандидат (у кольца их два). Чистая функция.

    В строке — слот, его линия (шаг, с которого в слоте носят то, что сейчас) и что план говорит о базе вещи (base):
    что лежит в слоте сейчас (now), какая база у вещи (new), знак разницы (delta), цель, которую отметит «надеть» (to),
    и названы ли базы в плане по именам (named: самострелы — да, «любой шлем» — нет). held — база слота отмечена
    надетой. forge — словами: из этой вещи рунами куют базу плана, до которой герой ещё не дошёл (slotwear.forges), forgeFrom — базы, из
    которых её куют. Чем вещь лучше надетой, здесь не решается: это считает herostats.compare по статам билда, и программа
    добавляет ответ к строке (server._stats_view).

    Вещь идёт в слот, если её класс носят в нём в любом из периодов: надеть её можно всегда, даже раньше периода по
    плану (щит во вторую руку до вознесения) — статы героя считаются по тому, что надето на деле. Рюкзака нет.

    fit — правило рук (слот -> ответ hands.Rules.fit или None): у строки руки он в hand. Строка руки, куда предмет с
    тем, что в другой руке, не встанет (no), остаётся на своём месте, но по умолчанию не выбирается.

    Имя, база и класс — словами языка страницы, а не клиента (gamedata.item_words, item_class).
    """
    if not item:
        return None
    import gamedata
    (own_name, own_base), cls = gamedata.item_words(_CAT, item), gamedata.item_class(_CAT, item)
    out = {'at': item.get('at'), 'name': own_name, 'base': own_base, 'cls': cls,
           'rarity': item.get('rarity'), 'ilvl': item.get('ilvl'), 'rows': [], 'pick': None, 'note': None}
    # Вещь опознана по каталогу (identify): класс — идентификатор игры. Без каталога — слово клиента.
    by_id = 'tags' in item
    if by_id and not item.get('tags'):
        # баз этого класса в каталоге нет: класс — не экипировка (огранённые камни, реликвии, плитки) или его не знает и игра;
        # путевой камень, до которого дошло сюда, — такой, чьего уровня программа не узнала
        cid = item.get('cls_id')
        if cid == 'Active Skill Gem':
            out['note'] = tr('камень умения: с надетым не сравнивается')
        elif cid == 'Support Skill Gem':
            out['note'] = tr('камень поддержки: с надетым не сравнивается')
        elif cid and cid != 'Map':
            out['note'] = tr('класс «%s» не из плана') % cls
        else:
            out['note'] = tr('база «%s» не найдена в данных игры') % item.get('base')
        return out
    # класс вещи: идентификатор игры (из каталога) и слово клиента — план может называть любой из них
    names = {item.get('cls_id'), item.get('cls')} - {None} if by_id else {item.get('cls')}
    slots = [s for s in plan.get('slots') or [] if names & set(_classes(s))]
    if not slots:
        out.update(note=tr('класс «%s» не из плана') % cls, alien=True)         # план такого не носит — предмет не нужен
        return out
    if not item.get('identified', True):
        out['note'] = tr('предмет не опознан')
    goal_by_id = {g['id']: g for g in plan.get('goals') or []}
    slot_ids = [s['id'] for s in slots]
    slot_name = {s['id']: s.get('name') or s['id'] for s in slots}
    for r in slot_rows(view):
        if r['slot'] not in slot_ids:
            continue
        lad = r.get('base')
        base = base_row(lad, goal_by_id, item)
        out['rows'].append({'row': r['id'], 'slot': r['slot'], 'slotName': slot_name[r['slot']], 'line': r.get('line'),
                            'base': base, 'held': base is not None and bool(lad.get('have') or lad.get('bag')),
                            'hand': fit(r['slot']) if fit else None})
    if not out['rows']:
        out['note'] = tr('в плане сейчас нет слота под «%s»') % cls
        return out
    out['pick'] = next((r['row'] for r in out['rows'] if (r['hand'] or {}).get('state') != 'no'), out['rows'][0]['row'])
    return out


def forge_answers(cp, worn):
    """Ответ окна о базе для рунной ковки (forge строки — compare). Продать её окно не советует: из неё куют базу плана — «ОСТАВИТЬ ·
    база для рунной ковки · хуже на 8%» (почему её не поправить сферами — причина продать, и при «оставить» её нет). Надетое
    само на такой базе — куют его, вторая не лучше его не нужна: ответ прежний. «Надеть», «оставить», «попробовать» остаются, их
    причина начинается с того же: кто этот предмет для плана. worn — память надетого (_copy_rows)."""
    for row in cp.get('rows') or ():
        base, ans = row.get('base') or {}, row.get('answer') or {}
        if not base.get('forge') or ans.get('kind') not in ('wear', 'keep', 'try', 'sell'):
            continue
        why = [ans['why']] if ans.get('why') else []
        if ans['kind'] == 'sell':
            if slotwear.forges(base, (worn.get(row.get('key')) or {}).get('item') or {}):
                continue
            # «на этом слоте ничего не ищем» — о свойствах, а базу план здесь ищет
            why = [ans['said']] if ans.get('said') and ans.get('why') != tr('на этом слоте ничего не ищем') else []
            ans['kind'] = 'keep'
        ans['why'] = i18n.join(' · ', [base['forge']] + why)


def wear_marks(cmp_view, row_id):
    """Отметки плана, которые ставит «надеть» для строки слота: список (цель, статус) по порядку.

    В плане у слота остались только базы: вещь встаёт на свою базу в лесенке слота, отметки баз
    повыше снимаются. База не из плана ничего не отмечает (пустой список). Цели по стату и цели будущих
    периодов отмечаются сами — по запомненной вещи. None — такой строки нет.
    """
    row = next((x for x in (cmp_view or {}).get('rows') or [] if x['row'] == row_id), None)
    if row is None:
        return None
    puts = []
    b = row.get('base')
    if b and b.get('to'):
        i = b['chain'].index(b['to'])
        puts += [(gid, 0) for gid in b['chain'][i + 1:]]
        puts.append((b['to'], 2))
    return puts
