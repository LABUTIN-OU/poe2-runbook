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
"""
import itemstats
import weapondmg

FALLS = {'n': 0, 'r': 1, 'd': 2}        # признак каталога drop: падает, только особым путём, не падает; нет записи — последним
PICTURE = ('art', 'icon')
ATTRS = ('str', 'dex', 'int')
MADE = ('Runeforged ', 'Runemastered ')   # как игра зовёт базу, сделанную из другой
LEAST_ATTR = 8                          # меньшее требование к характеристике подсказка не пишет
ATTR_PCT = 'local_attribute_requirements_+%'
CRIT, CRIT_PCT = 'local_critical_strike_chance', 'local_critical_strike_chance_+%'

_ROWS = {}      # записи по названию: раз на таблицу баз — в модуле: словарь каталога выгружают, лишнего в нём не держат
_LOCAL = {}     # названия языка клиента: раз на слой языка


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


def falling(recs):
    """Из записей с одним названием — те, что с ним находят: падающие, а нет таких — падающие особым путём, а нет и их —
    все. Каталог без признака drop — все."""
    if len(recs) < 2:
        return recs
    best = min(FALLS.get(b.get('drop'), 3) for b in recs)
    return [b for b in recs if FALLS.get(b.get('drop'), 3) == best]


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


def called(cat, lang, name, cls=None):
    """Базы, которыми названа строка name на языке клиента lang: записи всех баз с самым длинным названием, что в неё
    входит. У волшебного предмета база стоит внутри имени («Усиленные Грубые поножи тритона»); турецкий клиент в составном
    имени пишет её притяжательной формой («Balina Yüzüğü» при «Yüzük») — слой языка, basesPossessive.
    cls — класс из строки «Класс предмета»: слово свойства вместе с базой складывается и в чужое название («Sanguine Iron
    Ring» — кольцо Iron Ring, а не валюта Sanguine Iron; «Heavy Crown Mace» — булава Crown Mace, а не шлем Heavy Crown),
    поэтому самое длинное — из названий баз этого класса. Нет такого или класс не известен — самое длинное из всех: не база
    (валюта) — пусто."""
    pack = ((cat or {}).get('lang') or {}).get(lang) or {}
    text = (name or '').lower()
    if not text or not pack.get('bases'):
        return []
    longest = None
    for local, ens in _words(pack).items():
        if local in text:
            found = [b for en in ens for _i, b in rows(cat, en)]
            if cls is None or any(b.get('class') == cls for b in found):
                return found
            longest = found if longest is None else longest
    return longest or []


def _words(pack):
    """{название строчными: [английские названия]} одного языка клиента, самые длинные — первыми."""
    def make():
        out = {}
        for names in (pack['bases'], pack.get('basesPossessive') or {}):
            for en, local in names.items():
                if local:
                    ens = out.setdefault(local.lower(), [])
                    if en not in ens:
                        ens.append(en)
        return dict(sorted(out.items(), key=lambda x: -len(x[0])))
    return _memo(_LOCAL, pack['bases'], make)


def namesakes(cat, en, local):
    """Другие базы, которые клиент зовёт тем же словом local (строчными), что и базу en, — на том языке, где оно ей
    название, — и сделанные из них: английские названия. План называет базу этим словом, а предмет — на другой."""
    out = []
    for pack in ((cat or {}).get('lang') or {}).values():
        if isinstance(pack, dict) and (((pack.get('bases') or {}).get(en)) or '').lower() == (local or '').lower() != '':
            out += [x for x in _words(pack).get(local.lower(), ()) if x != en and x not in out and rows(cat, x)]
    return out + [made + x for x in out for made in MADE if rows(cat, made + x)]


def _class(cat, item):
    """Класс предмета по строке «Класс предмета» — как его зовут данные игры; слово не узнано — None."""
    return ((((cat.get('lang') or {}).get(item.get('lang')) or {}).get('classes')) or {}).get(item.get('cls'))


def of_text(cat, item):
    """База предмета из копии (itemcopy.parse) — запись каталога или None. Названием зовут несколько баз — та, которой не
    противоречит текст предмета (_Text.against); не различить — та, что падает, потом — первая по каталогу."""
    found = called(cat, item.get('lang'), item.get('base'), _class(cat, item))
    if len(found) < 2:
        return found[0] if found else None
    text = _Text(cat, item, found)
    return min(found, key=text.against)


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
        out = {}
        for m in self.item.get('mods') or ():
            for shape, values in zip(m.get('shapes') or (), m.get('values') or ()):
                got = itemstats.read_line(self.cat, self.lang, shape, values)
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
                0 if self.unique else FALLS.get(base.get('drop'), 3))
