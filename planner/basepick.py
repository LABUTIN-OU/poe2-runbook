# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Какая база названа: одно место, где по названию находят запись базы в каталоге.

Название базы — не её имя: игра зовёт одним словом разные базы. По-немецки «Schmiedehammer» — и одноручный Smithing Hammer
(уровень 4), и двуручный Blacksmith Maul (48); по-русски «Барьерный боевой посох» — и Barrier Quarterstaff, и Warding
Quarterstaff. Бывает это и по-английски, то есть на любом языке: Ornate Buckler падает с 54-го и с 65-го уровня (уклонение
124 и 148), Tournament Mail — трёх видов, с сопротивлением огню, холоду или молнии. Кто берёт первую запись с таким
названием, читает предмет чужой базой: с чужими требованиями, защитой, собственным свойством, а то и классом.

Поэтому:
  - предмет из копии (of_text) — из баз, что так называются (called), та, с которой сходится сам текст предмета;
  - опознанный предмет (of_item) — та же запись: у названия на несколько записей её номер лежит в предмете (base_id —
    itemcopy.identify), у прочих предметов этого поля нет;
  - одно английское название, без предмета (named), — база, которая с ним падает.

В имени предмета название базы ищут целиком (whole): кусок чужого слова — не она. «Ring» есть и в немецком «Geringere Essenz»,
и в английском «Orb of Scouring», а «Olta» (удочка) — в турецком «Yoltaşı» (путевой камень).

Имя волшебного предмета сложено из базы и слов его свойств, и слово вместе с базой даёт чужое название: «Рыцарский Доспех героя» —
Доспех героя (Heroic Armour), а не Рыцарский доспех (Knight Armour). Какие слова — от свойств, говорит сама копия (_around).

И наоборот, одну английскую базу клиент зовёт по-разному: Shrine Sceptre падает «Храмовым скипетром», а уникальная «Длань
Спящего» стоит на «Скипетре святыни». Слой языка каталога держит имя падающей записи (bases) и имена остальных (basesOther:
{English: {имя: [записи]}}; catalog/build.py, base_names). Узнают базу по любому из них (names), план зовёт её именем падающей, а
запись и предмет в руках — их собственным (own_name, name_in, name_on).
"""
import re
import unicodedata

import itemstats
import weapondmg

# признак каталога drop (catalog/build.py): падает, только особым путём, источники базы не знают («-», и без признака — тоже),
# не получить вовсе
FALLS = {'n': 0, 'r': 1, '-': 2, 'd': 3}
PICTURE = ('art', 'icon')
ATTRS = ('str', 'dex', 'int')
MADE = ('Runeforged ', 'Runemastered ', "Runefather's ")    # как игра зовёт базу, сделанную рунами из другой, — по ступеням
RE_FORGED = re.compile(r'Verisium[^/]*$')   # путь такой базы — путь той, из которой её куют, и этот хвост
LEAST_ATTR = 8                          # меньшее требование к характеристике подсказка не пишет
ATTR_PCT = 'local_attribute_requirements_+%'
CRIT, CRIT_PCT = 'local_critical_strike_chance', 'local_critical_strike_chance_+%'
# число ступени в названии («Путевой камень (Ур. 4)»): слово клиента — по любую сторону («(4등급)»), скобки бывают и широкие («（階級 4）»)
RE_STEP = re.compile(r'[(（][^()（）\d]*(\d+)[^()（）\d]*[)）]')

_ROWS = {}      # записи по названию: раз на таблицу баз — в модуле: словарь каталога выгружают, лишнего в нём не держат
_LOCAL = {}     # названия языка клиента: раз на слой языка
_FORGED = {}    # что из чего сделано рунами: раз на таблицу баз


def _memo(store, table, make):
    got = store.get(id(table))
    if got is None or got[0] is not table:
        if len(store) > 32:
            store.clear()
        got = store[id(table)] = (table, make())
    return got[1]


def rows(cat, en):
    """Записи баз с английским названием en: [(номер в каталоге, запись)] — по порядку каталога. Пусто — такой нет."""
    table = (cat or {}).get('bases')
    if not table or not en:
        return []

    def make():
        out = {}
        for rid, b in table.items():
            if isinstance(b, dict) and b.get('name'):
                out.setdefault(b['name'], []).append((rid, b))
        return out
    return _memo(_ROWS, table, make).get(en) or []


def rank(base):
    """Насколько легко базу найти: место её признака drop в FALLS, меньше — легче."""
    return FALLS.get(base.get('drop'), FALLS['-'])


def real(base):
    """Можно ли базу получить. Нельзя — о которой это известно (d): её в игре нет или она только у уникального предмета.
    Такую программа не предлагает и не считает; но если игрок держит её в руках или её назвал план — узнаёт."""
    return rank(base) < FALLS['d']


def made(base):
    """Сделана ли база рунами из другой (MADE): сама она не падает."""
    return 'runeforged' in (base.get('tags') or ()) or str(base.get('name') or '').startswith(MADE)


def _forged(cat):
    """Базы, сделанные рунами (made), и те, из которых их куют: ({id записи кованой: запись её базы}, {название базы: названия кованых, какие
    из неё можно получить}). Путь кованой — путь её базы и «Verisium…» (RE_FORGED); названию верить нельзя: «Runeforged Attuned Focus»
    куют из Radiant Focus."""
    table = (cat or {}).get('bases') or {}

    def make():
        origin, made_of = {}, {}
        for rid, b in table.items():
            own = table.get(RE_FORGED.sub('', rid)) if isinstance(b, dict) and made(b) else None
            if own is not None and own is not b:
                origin[id(b)] = own
                if real(b):
                    made_of.setdefault(own.get('name'), {})[b['name']] = None
        return origin, {name: list(names) for name, names in made_of.items()}
    return _memo(_FORGED, table, make)


def plain(cat, base):
    """Какую базу находят, чтобы получить base: сделанную рунами на земле не найти — находят ту, из которой её куют. Обычная — она сама;
    кованая, чьей базы в каталоге нет, — тоже."""
    return _forged(cat)[0].get(id(base)) or base


def forged(cat, en):
    """Названия баз, которые можно сковать из базы с английским названием en, — по порядку каталога."""
    return _forged(cat)[1].get(en) or []


def obtainable(recs):
    """Из баз — те, какие можно получить (real); нет ни одной (класс ещё не вышел) — все."""
    return [b for b in recs if real(b)] or list(recs)


def choice(recs):
    """Из баз, которые подходят одинаково (группа игры, общее название), — те, что найдёт игрок: какие можно получить (obtainable)
    и не сделанные рунами; есть только сделанные — они."""
    return obtainable([b for b in recs if not made(b)] or recs)


def falling(recs):
    """Из записей с одним названием — те, что с ним находят: падающие, а нет таких — падающие особым путём, дальше — о каких
    источники молчат, и последними — которых не получить. Каталог без признака drop — все."""
    if len(recs) < 2:
        return recs
    best = min(rank(b) for b in recs)
    return [b for b in recs if rank(b) == best]


def named(cat, en, rid=None):
    """Запись базы по английскому названию: с номером rid — она сама, без него — та, что падает (falling: из нескольких —
    первая). None — базы нет."""
    found = rows(cat, en)
    hit = next((b for i, b in found if i == rid), None) if rid is not None else None
    if hit is None and found:
        hit = falling([b for _i, b in found])[0]
    return hit


def alike(a, b):
    """Одна ли это база: записи разнятся самое большее рисунком (две «Монеты Просперо»)."""
    return {k: v for k, v in a.items() if k not in PICTURE} == {k: v for k, v in b.items() if k not in PICTURE}


def tag(cat, base):
    """{base_id: номер записи} — когда английским названием базы зовут и другую; иначе пусто: хватает названия."""
    found = rows(cat, (base or {}).get('name'))
    rid = next((i for i, b in found if b is base), None) if len(found) > 1 else None
    return {'base_id': rid} if rid is not None and not all(alike(b, base) for _i, b in found) else {}


def key(cat, base):
    """Имя записи для памяти счёта: (английское название, номер — когда так зовут не её одну)."""
    return base['name'], tag(cat, base).get('base_id')


def same(a, b):
    """На одной ли базе два опознанных предмета."""
    return (a or {}).get('base_en') == (b or {}).get('base_en') and (a or {}).get('base_id') == (b or {}).get('base_id')


def of_item(cat, item):
    """Запись базы опознанного предмета (itemcopy.identify): по номеру, а без него (предмет собран не из текста) — по
    названию, классу и меткам. None — базы нет."""
    name, cls = (item or {}).get('base_en'), (item or {}).get('cls_id')
    found = [(i, b) for i, b in rows(cat, name) if cls is None or b.get('class') == cls]
    if len(found) > 1 and item.get('base_id') is not None:
        hit = next((b for i, b in found if i == item['base_id']), None)
        if hit is not None:
            return hit
    recs = [b for _i, b in found]
    return next((b for b in recs if b.get('tags') == item.get('tags')), falling(recs)[0] if recs else None)


def own_need(cat, item):
    """Сколько характеристик требует сам предмет: числа его базы с его же процентом требований — {характеристика: число}. Подсказка
    пишет их; то, что меняет требования у героя, сюда не идёт. None — базы не узнать или числа меняет другое свойство предмета."""
    base = of_item(cat, item)
    if not base or item.get('lang') not in ((cat or {}).get('lang') or {}):
        return None
    text = _Text(cat, item, [base])
    k = 100 + text.sums.get(ATTR_PCT, 0)
    return None if text.free else {a: int(n * k / 100.0 + 1e-6) for a, n in (base.get('req') or {}).items() if a in ATTRS and n}


def names(pack, en):
    """Все имена базы en в слое языка pack: первым — имя падающей, за ним — остальных её записей. Пусто — на этом языке базы не
    знают."""
    main = (pack.get('bases') or {}).get(en)
    return ([main] if main else []) + list((pack.get('basesOther') or {}).get(en) or ())


def own_name(cat, lang, base):
    """Имя записи base на языке lang — её собственное, когда клиент зовёт её не как падающую. None — на этом языке его нет."""
    pack, en = ((cat or {}).get('lang') or {}).get(lang) or {}, (base or {}).get('name')
    for name, ids in ((pack.get('basesOther') or {}).get(en) or {}).items():
        if any(i in ids for i, b in rows(cat, en) if b is base):
            return name
    return (pack.get('bases') or {}).get(en)


def name_on(cat, lang, item):
    """Имя базы, что стоит на самом предмете (опознан: itemcopy.identify), на языке lang: копия с клиента этого же языка — какое в ней
    написано (name_in), с другого — имя записи предмета (own_name). None — на этом языке базы не знают."""
    pack, en = ((cat or {}).get('lang') or {}).get(lang) or {}, (item or {}).get('base_en')
    base = of_item(cat, item) if (pack.get('basesOther') or {}).get(en) else None
    own = name_in(cat, item, base) if base and item.get('lang') == lang else own_name(cat, lang, base)
    return own or (pack.get('bases') or {}).get(en)


def spaced(text):
    """Название с простыми пробелами, как в каталоге: клиент пишет и двойной («Pürüzlü  Uzun Kılıç»), и неразрывный."""
    return ' '.join((text or '').split())


def _joined(a, b):
    """Одно ли слово знаки a и b, что стоят рядом: буквы, знаки над ними и цифры. Иероглифы пишут без пробелов, и слово
    свойства китайский клиент ставит к базе вплотную, своё («健壯之戒指») и оставленное английским («of Blood戒指»), — рядом с
    иероглифом слово всегда кончается."""
    return all(unicodedata.category(x)[0] in 'LMN' and 'IDEOGRAPH' not in unicodedata.name(x, '') for x in (a, b))


def whole(text, name):
    """Стоит ли в строке text название name целиком, а не куском чужого слова."""
    at = text.find(name) if name else -1
    while at >= 0:
        end = at + len(name)
        if not (at and _joined(text[at - 1], name[0])) and not (end < len(text) and _joined(name[-1], text[end])):
            return True
        at = text.find(name, at + 1)
    return False


def called(cat, lang, name, cls=None, words=None):
    """Базы, которыми названа строка name на языке клиента lang: записи всех баз с названием, что стоит в ней целиком (whole).
    У волшебного предмета база стоит внутри имени («Усиленные Грубые поножи тритона»); турецкий клиент в составном имени пишет
    её притяжательной формой («Balina Yüzüğü» при «Yüzük») — слой языка, basesPossessive. words — слова свойств в этой строке,
    None — неизвестны (_around). Нашлось несколько названий — верное из них первое по порядку:
      - кроме него, в строке ровно слова words;
      - стоит буква в букву: слово свойства со своей базой складываются в «Рыцарский Доспех», а база зовётся «Рыцарский доспех»;
      - самое длинное.
    cls — класс из строки «Класс предмета», и он важнее похожего названия: базы — только этого класса. «Sanguine Iron Ring» —
    кольцо Iron Ring, а не валюта Sanguine Iron; «Heavy Crown Mace» — булава Crown Mace, а не шлем Heavy Crown, а камень умения
    «Кольцо льда» — вовсе не кольцо. Базы этого класса в строке нет — пусто: класс предмета уже известен (itemcopy.on_base).
    Класс не узнан (None) — верное из всех названий; не база (валюта) — пусто."""
    pack = ((cat or {}).get('lang') or {}).get(lang) or {}
    said = spaced(name)
    text, hits = said.lower(), []
    if not text or not pack.get('bases'):
        return []
    for local, (ens, spelt) in _words(cat, lang).items():
        if local in text and whole(text, local):
            found = [b for en in ens for _i, b in rows(cat, en)]
            if cls is None or any(b.get('class') == cls for b in found):
                hits.append((_order(said, spelt, words), found))
    return min(hits, key=lambda x: x[0])[1] if hits else []


def _order(said, name, words):
    """Порядок названий name, что стоят в строке said, — чем меньше, тем вернее (called): кроме него, в ней ровно слова свойств words
    (None — неизвестны); стоит буква в букву; самое длинное."""
    return words is None or _letters(said) != _letters(name, *words), not whole(said, name), -len(name.lower())


def _letters(*parts):
    """Буквы строк parts, без порядка и пробелов: слова свойств каждый клиент ставит по-своему — до базы, после, вплотную."""
    return sorted(''.join(''.join(parts).lower().split()))


def _words(cat, lang):
    """{название строчными: ([английские названия], как оно пишется)} одного языка клиента, самые длинные — первыми: имена падающих
    баз, остальных записей (basesOther) и притяжательные (basesPossessive)."""
    pack = cat['lang'][lang]

    def make():
        out, other = {}, pack.get('basesOther') or {}
        for en, local in [*pack['bases'].items(), *((en, x) for en in other for x in other[en]),
                          *(pack.get('basesPossessive') or {}).items()]:
            if local:
                ens, _spelt = out.setdefault(spaced(local).lower(), ([], spaced(local)))
                if en not in ens:
                    ens.append(en)
        return dict(sorted(out.items(), key=lambda x: -len(x[0])))
    return _memo(_LOCAL, pack['bases'], make)


def _class(cat, item):
    """Класс предмета по строке «Класс предмета» — как его зовут данные игры; слово не узнано — None."""
    return ((((cat.get('lang') or {}).get(item.get('lang')) or {}).get('classes')) or {}).get(item.get('cls'))


def _around(item):
    """Слова свойств вокруг названия базы: они стоят в имени волшебного предмета, и подробная копия называет каждое («Префикс
    "Рыцарский"»). У белого, редкого и уникального их нет — база названа своей строкой. None — неизвестны: копия волшебного
    предмета простая (Ctrl+C), о словах молчит."""
    if item.get('rarity') != 'magic':
        return []
    return [m.get('name') or '' for m in item.get('mods') or () if m.get('gen')] or None


def of_text(cat, item):
    """База предмета из копии (itemcopy.parse) — запись каталога или None. Названием зовут несколько баз — та, которой не
    противоречит текст предмета (_Text.against); не различить — та, что падает, потом — первая по каталогу."""
    found = called(cat, item.get('lang'), item.get('base'), _class(cat, item), _around(item))
    if len(found) < 2:
        return found[0] if found else None
    text = _Text(cat, item, found)
    return min(found, key=text.against)


def name_in(cat, item, base):
    """Имя базы base на самом предмете item — на языке его клиента и без слов свойств: из имён базы — то, что в его строке стоит, а
    стоят несколько — верное по тому же порядку, что в called. Ни одного (турецкая притяжательная форма) — имя записи base."""
    import gamedata
    lang, said, words = item['lang'], spaced(item.get('base')), _around(item)
    pack, en = cat['lang'].get(lang) or {}, base['name']
    own = [(pack.get('bases') or {}).get(en), *(x for x, ids in ((pack.get('basesOther') or {}).get(en) or {}).items() if ids)]
    here = [x for x in own if x and whole(said.lower(), x.lower())]
    return min(here, key=lambda x: _order(said, x, words)) if here else own_name(cat, lang, base) or gamedata.client_name(cat, lang, en)


def _form(line):
    """Строка свойства без чисел и их знаков: по ней видно, что свойство на предмете есть."""
    return itemstats.norm(itemstats.search_form(line))


def _gap(a, b):
    """На какую долю расходятся два числа: 0 — равны, 1 — одного нет вовсе."""
    a, b = a or 0, b or 0
    return abs(a - b) / float(max(a, b)) if max(a, b) > 0 else 0.0


class _Text:
    """Что текст предмета говорит о его базе — чтобы выбрать из баз found с одним названием."""

    def __init__(self, cat, item, found):
        import gamedata
        import herostats
        self.cat, self.item, self.lang = cat, item, item.get('lang')
        self.pack = cat['lang'][self.lang]
        self.cls = _class(cat, item)
        self.unique = item.get('rarity') == 'unique'
        # числа подсказки — те же, что прочтёт сравнение: паспорт по одному классу, базы у предмета ещё нет
        bare = dict({k: v for k, v in item.items() if k not in ('base_en', 'base_id')}, cls_id=self.cls)
        p = itemstats.passport(cat, bare) or {}
        self.req = p.get('req') or {}
        self.sums = self._sums()
        self.free = any('requirement' in gid and gid != ATTR_PCT for gid in self.sums)
        # защита базы — обратным счётом: число подсказки без процентов, чисел и качества самого предмета
        table = ((cat.get('stats') or {}).get('stats')) or {}
        self.guard = {table[sid]['prop']: herostats.base_value(cat, sid, bare, p=p)
                      for sid in herostats.guard_stats(cat) if (table.get(sid) or {}).get('prop')} if p else {}
        self.arm = (p.get(weapondmg.KEY) or {}).get('white')
        self.crit = self._crit()
        # собственные свойства и умения, которыми эти базы разнятся: какие из них в тексте есть
        lines = {_form(sh) for m in item.get('mods') or () if m.get('kind') == 'implicit'
                 for sh, vs in zip(m.get('shapes') or (), m.get('values') or ()) if not vs or any(vs)}
        self.own = {id(b): self._own(b) for b in found}
        self.seen = {x for own in self.own.values() for x in own if x & lines}
        keys = {t: en for en, g in gamedata.fact_index(cat)['gems'].items() for t in g['keys']} \
            if any(b.get('grants') for b in found) else {}
        self.gives = {id(b): {keys[t] for t in b.get('grants') or () if t in keys} for b in found}
        every = {x for got in self.gives.values() for x in got}
        self.given = {g['skill'] for _i, g in gamedata.grant_lines(cat, item)} & every if every else set()
        self.every = set().union(*self.own.values()) if self.own else set()

    def _crit(self):
        """Шанс критического удара базы — обратным счётом из строки подсказки; None — строки нет."""
        names = self.pack.get('props') or {}
        for x in self.item.get('plain') or ():
            cut = itemstats.RE_COLON.split(x.get('text') or '', maxsplit=1)
            if len(cut) == 2 and names.get(cut[0].strip()) == weapondmg.CRIT_LINE and x.get('values'):
                return x['values'][0] / max(0.01, 1 + self.sums.get(CRIT_PCT, 0) / 100.0) - self.sums.get(CRIT, 0)
        return None

    def _sums(self):
        """Числа свойств игры на предмете: {свойство: сумма} — чем он меняет свои требования и шанс критического удара."""
        out, arm = {}, self.cls in weapondmg.classes(self.cat)
        for m in self.item.get('mods') or ():
            for shape, values in zip(m.get('shapes') or (), m.get('values') or ()):
                got = itemstats.read_line(self.cat, self.lang, shape, values, arm=arm)
                for gid, v in zip(got[0].split(), got[1]) if got else ():
                    out[gid] = out.get(gid, 0) + (v or 0)
        return out

    def _own(self, base):
        """Собственные свойства базы — какими строками клиента каждое может быть написано: {набор форм}; свойство в две строки —
        и целиком, и любой из них. Свойство, чьё число всегда ноль, клиент не пишет."""
        out = set()
        for mid in base.get('implicits') or ():
            rec = (self.cat.get('implicits') or {}).get(mid) or {}
            vals = dict(zip(rec.get('stats') or (), rec.get('vals') or ()))
            for key in rec.get('lines') or ():
                if any(tuple(vals.get(gid) or (1, 1)) != (0, 0) for gid in key.split()):
                    out.add(frozenset(_form(x) for sh in (self.pack.get('stats') or {}).get(key) or () for x in [sh, *sh.split('\n')]))
        return out

    def _needs(self, base):
        """Сколько требований подсказки — не этой базы. Уровень бывает выше базового (из-за свойств), но не ниже; числа
        характеристик — базовые, с процентом самого предмета."""
        need = base.get('req') or {}
        level = need.get('level') or 1
        if not self.req:
            return int(level > 1)       # строки «Требуется» нет — базе ничего не нужно
        odd = int((self.req.get('level') or 1) < level)
        if self.free:
            return odd          # предмет меняет характеристики числом, переводит одну в другую или снимает: сверять нечего
        k = 100 + self.sums.get(ATTR_PCT, 0)
        want = {a: int((need.get(a) or 0) * k / 100.0 + 1e-6) for a in ATTRS}
        return odd + sum(abs((v if v >= LEAST_ATTR else 0) - (self.req.get(a) or 0)) > 1 for a, v in want.items())

    def _far(self, base):
        """Насколько защита и числа оружия далеки от чисел этой базы."""
        far = sum(_gap((base.get('props') or {}).get(prop), v) for prop, v in self.guard.items())
        white = weapondmg.white_of(base)
        if white and self.arm:
            far += sum(_gap(sum(white['dmg'].get(t) or (0,)), sum(self.arm['dmg'].get(t) or (0,)))
                       for t in set(white['dmg']) | set(self.arm['dmg'])) + _gap(white['aps'], self.arm['aps'])
            if self.crit is not None:
                far += _gap(base['weapon'].get('crit'), self.crit)
        return round(far, 6)

    def against(self, base):
        """Что говорит против этой базы — чем меньше, тем вернее она (сравнивается по порядку):
        класс — другой, чем в строке «Класс предмета»; уникальный с этим именем на ней не бывает; сколько собственных свойств,
        умений и требований не сошлось; насколько далеки защита и урон; уровень предмета ниже уровня базы; падает ли она
        (уникальный бывает и на той, что сама не падает)."""
        import gamedata
        found = gamedata.find_unique(self.cat, self.lang, self.item.get('name'), base['name']) if self.unique else None
        odd = (sum((x in self.seen) != (x in self.own[id(base)]) for x in self.every)
               + len(self.given ^ self.gives[id(base)]) + self._needs(base))
        return (self.cls is not None and base.get('class') != self.cls,
                self.unique and base['name'] not in ((found or (None, {}))[1].get('bases') or ()),
                odd, self._far(base),
                (self.item.get('ilvl') or 100) < (base.get('level') or 1),
                0 if self.unique else rank(base))
