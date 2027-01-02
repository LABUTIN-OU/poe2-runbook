# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Слой языка: тексты программы на языке пользователя.

Как это устроено.
  * Текст программы записан в коде по-русски (SOURCE) и обёрнут вызовом tr('…'). Вызов возвращает Text —
    обычную строку с русским текстом, которая помнит свой шаблон и то, что в него подставили. Весь расчёт
    идёт как раньше, с русскими строками: сравнения, ключи словарей, записи в файлы не меняются.
  * Язык появляется только на выходе: сервер отдаёт странице состояние через render(данные, язык). Для
    русского это те же данные без единой перемены; для другого языка каждый Text собирается заново по
    шаблону из файла перевода planner/lang/<язык>.json (ключ — русский текст из кода).
  * Языком управляет запрос страницы (параметр lang): сервер о языке ничего не помнит, поэтому две вкладки
    на разных языках друг другу не мешают.
  * Новый язык — новый файл planner/lang/<код>.json; кода править не нужно (test_lang.py проверит, что
    в файле есть все ключи).

Что переводится, а что нет.
  * Текст программы — переводится (Text).
  * Название из игры — по правилу языка: по-русски «Гремящий скипетр (Rattling Sceptre)», по-английски
    «Rattling Sceptre», на другом языке игры — названием из её данных на этом языке и английским в скобках:
    «Rasselndes Zepter (Rattling Sceptre)» (Names: пара из плана показывается по своей английской части).
  * Слово, которое в файл плана записала сама программа («любой», «от 120», название слота), — переводится
    по точному совпадению (Names).
  * Название внутри строки со строчной буквы («энергетический щит: от 200», «сейчас: вторая рука») — со строчной по
    правилу языка, которое называет его файл (поле case, low): по-английски «energy shield», по-немецки
    существительное с прописной — «Energieschild».
  * Текст автора плана (заметка, своё название) — показывается как записан.
  * Текст клиента игры (строки лога, текст скопированного предмета) разбирается по языку клиента и к языку
    страницы отношения не имеет: здесь его нет.

В коде:
    from i18n import tr           tr('с шага «%s»') % name       tr('Шаг {0} из {1}').format(a, b)
    i18n.plural(n, 'шаг|шага|шагов')                              i18n.join(', ', названия)
    raise ValueError(tr('это не файл плана')) … except (OSError, ValueError) as e: tr('план не добавлен: %s') % faults.why(e, 'plan not
    added') — что бы ни сломалось, странице об этом говорят слова программы (faults.py), а не Windows и не Python.
Один и тот же русский текст с разным переводом различают пометкой после «##»: tr('цель##время') по-русски
даёт «цель», а ключ перевода у него свой. (Имя tr, а не привычное _: в модулях _ — переменная «не нужно».)
"""
import json
import re
from pathlib import Path

import datafile
import logtext

SOURCE = 'ru'      # на этом языке тексты записаны в коде
DEFAULT = 'en'     # язык страницы, пока пользователь не выбрал свой
LANG_DIR = Path(__file__).resolve().parent / 'lang'
CYR = re.compile('[А-Яа-яЁё]')
CTX = '##'         # за этим знаком в ключе — пометка, а не текст
_SPEC = re.compile(r'%(?:\(\w+\))?[-+ #0]*\d*(?:\.\d+)?[sdirfx%]')     # подстановка вида %s, %d
_FIELD = re.compile(r'\{(\w*)\}')                                        # место вида {0}


def bare(key):
    """Ключ без пометки: «цель##время» -> «цель»."""
    return key.split(CTX, 1)[0] if CTX in key else key


class Raw(str):
    """Строка, которую не переводят: название, которое дал не план и не программа, а человек на сайте игры
    (название фильтра). Совпади оно со словом программы («Карты»), оно всё равно осталось бы как есть."""
    __slots__ = ()


class Fault(str):
    """Исключение, подставленное в строку журнала (tr('Крафт не посчитан: %s') % e): строка — его слова на языке журнала (said), а на
    месте %r — запись самого исключения, как и по-русски. Странице об исключении говорит faults.why."""
    __slots__ = ('fault',)

    def __new__(cls, words, fault):
        self = str.__new__(cls, words)
        self.fault = fault
        return self

    def __repr__(self):
        return repr(self.fault)


def said(e):
    """Слова исключения e — те же, что str(e), но с ключом перевода, если это текст программы (raise ValueError(tr('…'))). Слова
    Windows и Python, как и исключение, которое говорит о себе не своим текстом (KeyError), — как есть."""
    own = e.args[0] if e.args else None
    return own if isinstance(own, Text) and str(e) == str.__str__(own) else Raw(e)


def logged(e):
    """Слова исключения e для строки журнала, которая написана по-английски: «plan … not added: this is not a plan file»."""
    return str.__str__(to(said(e), 'en'))


class Thing(str):
    """Название, о котором программа знает, что это: kind — 'skill' (умение), 'node' (узел дерева), 'coin' (монета Просперо:
    «Far Shot» французский клиент оставил английским, а узел с этим словом перевёл) или 'mark' (запись справочника маршрута: её слово
    стоит на карте мира, а умение и узел с тем же словом клиент переводит сам — landmarks). Одним английским словом игра зовёт и
    камень поддержки, и умение предмета, и узел, а на языке страницы их имена бывают разными: «Unleash» — камень тайский клиент не
    перевёл, а умение посоха перевёл. Без пометки слово принадлежит камню (Names.game)."""
    __slots__ = ('kind',)

    def __new__(cls, value, kind):
        self = str.__new__(cls, value)
        self.kind = kind
        return self

    def __reduce__(self):
        return (Thing, (str.__str__(self), self.kind))


class NodeName(str):
    """Название узла дерева (героя, атласа, Восхождения), которое помнит, какой это узел: nid — id узла, en — его
    английское название из данных дерева. Расчёт идёт с ним как с обычной строкой — это название на языке кода (таблицы
    игры этого языка). На страницу на другом языке оно выходит по id: названием из таблиц игры языка страницы
    (names-<язык>, поле nodes — Names.node), а где у языка своего нет — английским. Так название, которое программа
    сложила один раз, при чтении плана (ascendancy.mark), не остаётся на странице на языке кода: по самой строке
    узел не узнать — по-русски у разных узлов бывает одно название."""
    __slots__ = ('nid', 'en')

    def __new__(cls, value, nid, en=None):
        self = str.__new__(cls, value)
        self.nid, self.en = nid, en or str.__str__(self)
        return self

    def __reduce__(self):
        return (NodeName, (str.__str__(self), self.nid, self.en))


class ItemName(str):
    """Короткое имя предмета — «Рука Чёрного Плача» — в строке, где предметы стоят без пары («даёт предмет: …»: core.goal_fact,
    buildcheck.item_skill_findings) или где он из копии (gamedata.item_words). en — его английское имя: по одному русскому слову вещь
    не узнать — «Бездна» и шлем Abyssus, и сама Бездна (Abyss). rec — номер записи базы, когда этим именем зовут не её одну
    (basepick.tag). own — (язык клиента, строка): предмет, который клиент назвал одной строкой со словами свойств («Скипетр стоика
    деспота»), — на странице этого языка он так и зовётся. gem — это огранённый камень: его слово бывает и именем другой вещи. На
    страницу на другом языке выходит именем предмета в игре на нём: Names.item."""
    __slots__ = ('en', 'rec', 'own', 'gem')

    def __new__(cls, value, en=None, rec=None, own=None, gem=False):
        self = str.__new__(cls, value)
        self.en, self.rec, self.own, self.gem = en or str.__str__(self), rec, own, gem
        return self

    def __reduce__(self):
        return (ItemName, (str.__str__(self), self.en, self.rec, self.own, self.gem))

    @classmethod
    def short(cls, title):
        """Из названия вида «Русское (English)»; пары нет — оно само."""
        name, _, en = title.partition(' (')
        return cls(name, en[:-1] if en.endswith(')') else None)


# Что даёт узел дерева героя и Восхождения, строками игры на каждом языке: planner/static/treestats.<язык>.json
# (английские — treestats.json; собирает planner/treegeo.py) — {id узла: [строки]}.
STATIC_DIR = Path(__file__).resolve().parent / 'static'
_node_lines = {}


def node_lines(lang):
    """Строки узлов на языке lang: {id узла: [строки]}; файла нет — {}. Файл перечитывается, когда меняется, а занятый
    другой программой — при следующем обращении (datafile)."""
    path = STATIC_DIR / ('treestats.json' if lang == 'en' else 'treestats.%s.json' % lang)
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return {}
    hit = _node_lines.get(lang)
    if hit and hit[0] == mtime:
        return hit[1]
    data = datafile.read(path)[0]
    if not isinstance(data, dict):
        return hit[1] if hit else {}
    _node_lines[lang] = (mtime, data)
    return data


def node_line_in(lang, nid, at, count):
    """Строка at узла nid на языке lang или None. Строки языка встают на место английских, только когда их столько же:
    английская строка GGG бывает разбита надвое там, где в переводе одна, — тогда место не сопоставить."""
    lines = node_lines(lang).get(nid)
    if isinstance(lines, list) and len(lines) == count and 0 <= at < count and isinstance(lines[at], str) and lines[at]:
        return lines[at]
    return None


class NodeLine(str):
    """Строка узла дерева (что он даёт), которая помнит, чья она: nid — id узла, at — её место среди строк узла, count —
    сколько их у узла по-английски, en — сама английская строка GGG. Расчёт узнаёт строки по-английски, а строка в
    тексте программы («узел дерева не учтён: …») — на языке кода (treestats.ru.json); на страницу на другом языке она
    выходит строкой игры этого языка (treestats.<язык>.json), а нет её там — английской."""
    __slots__ = ('nid', 'at', 'count', 'en')

    def __new__(cls, en, nid, at, count):
        self = str.__new__(cls, node_line_in(SOURCE, nid, at, count) or en)
        self.nid, self.at, self.count, self.en = nid, at, count, en
        return self

    def __reduce__(self):
        return (_node_line, (str.__str__(self), self.nid, self.at, self.count, self.en))


def _node_line(value, nid, at, count, en):
    """NodeLine из pickle: как была, без нового чтения файла строк."""
    self = str.__new__(NodeLine, value)
    self.nid, self.at, self.count, self.en = nid, at, count, en
    return self


class GameLine(str):
    """Строка игры без числа, которая помнит себя на языках клиента (said: {язык: строка}): «Не может использовать атаки снарядами». Язык
    без своей строки — английская."""
    __slots__ = ('said',)

    def __new__(cls, said):
        self = str.__new__(cls, said.get(SOURCE) or said.get('en') or '')
        self.said = said
        return self

    def __reduce__(self):
        return (GameLine, (self.said,))


def find_node_line(en, nid=None):
    """Строка узла (NodeLine) по её английскому тексту: узла nid, если она у него есть, а нет — первого узла, у которого она есть
    (правило таблицы статов называет строку без узла: «Maximum Life is 1»). Ни у одного узла такой строки нет — текст как дан."""
    own = node_lines('en')
    for i in ([nid] if nid in own else []) + list(own):
        if isinstance(own[i], list) and en in own[i]:
            return NodeLine(en, i, own[i].index(en), len(own[i]))
    return en


class Text(str):
    """Текст программы: строка с русским текстом, которая помнит, как она собрана.
      kind 'msg'    — сам текст по ключу key;
      kind 'mod'    — key % args[0];        kind 'fmt' — key.format(*args[0], **args[1]);
      kind 'plural' — форма числа args (ключ «шаг|шага|шагов»);
      kind 'cat'    — склейка частей args (тексты программы и обычные строки);
      kind 'rmod'   — обычный шаблон args[0], в который подставлен текст программы args[1].
    Действие, которого Text не знает (срез, lower, f-строка), возвращает обычную русскую строку."""
    __slots__ = ('key', 'args', 'kind')

    def __new__(cls, value, key=None, args=None, kind='msg'):
        self = str.__new__(cls, value)
        self.key, self.args, self.kind = key, args, kind
        return self

    def __mod__(self, args):
        value = str.__mod__(self, args)
        if self.kind == 'msg':
            return Text(value, self.key, (args,), 'mod')
        return value

    def __rmod__(self, fmt):
        value = str.__mod__(fmt, str.__str__(self))
        return Text(value, None, (fmt, self), 'rmod') if isinstance(fmt, str) else value

    def format(self, *args, **kwargs):
        value = str.format(self, *args, **kwargs)
        if self.kind == 'msg':
            return Text(value, self.key, (args, kwargs), 'fmt')
        return value

    def __add__(self, other):
        if not isinstance(other, str):
            return NotImplemented
        return Text(str.__add__(self, other), None, _parts(self) + _parts(other), 'cat')

    def __radd__(self, other):
        if not isinstance(other, str):
            return NotImplemented
        return Text(str.__add__(other, self), None, _parts(other) + _parts(self), 'cat')

    def __reduce__(self):
        return (Text, (str.__str__(self), self.key, self.args, self.kind))


def _parts(x):
    return x.args if isinstance(x, Text) and x.kind == 'cat' else (x,)


# --- число на месте «#» (задание 2 работы stat-props) ---------------------------------------------------------------
# Решение автора 2026-12-08 «Число вместо #»: название свойства игры рядом с его значением пишется, как пишет игра, —
# строкой, в которой на месте числа стоит значение («от 25% увеличение урона от чар»). Одна функция места — fill; рядом
# с ней — два вида строк, которые собираются на языке страницы при выводе (to): PropName — название свойства там, где
# значения рядом нет (как было: в кавычках), и StatValue — название со значением.

_FIRST_NUM = re.compile(r'([+\-−]?)(\d+(?:[.,]\d+)?)')


def signed(value, plus):
    """Знак числа на месте «#» — как у этой строки в игре (поправка П2 ведущего к заданию 2): plus — игра пишет строку
    «+#» / «+#%» (формат семейства, gamedata.plus_stats), иначе — без знака. В каждой части выражения («10 → 30» — две
    части) первое число получает «+» или его теряет: «от 11%» → «от +11%», «+25%» → «25%», «35–44%» → «+35–44%»;
    отрицательное число — как есть. plus None — знак не трогается (значение уже в виде строки игры)."""
    if plus is None:
        return value
    out = []
    for part in value.split('→'):
        m = _FIRST_NUM.search(part)
        if m and m.group(1) not in ('-', '−'):
            part = part[:m.start()] + ('+' if plus else '') + m.group(2) + part[m.end():]
        out.append(part)
    return '→'.join(out)


class Bound(str):
    """Порог или потолок внутри строки игры в двух видах (поправка П5 ведущего к заданию 2): first — обычный («от 15%»,
    «до 7%»), after — для строки, где прямо перед «#» стоит слово из списка языка boundAfter («на», «с»: «увеличенный на
    минимум 15% урон», «с максимум 7% шансом»). Какой вид встаёт, решает fill по самой строке игры (bound_word); оба вида —
    тексты программы, их язык ставится при выводе. Строка — обычный вид по-русски."""
    __slots__ = ('first', 'after')

    def __new__(cls, first, after):
        self = str.__new__(cls, str.__str__(first))
        self.first, self.after = first, after
        return self

    def __reduce__(self):
        return (Bound, (self.first, self.after))


_WORD_BEFORE = re.compile(r'(\S+)\s*\+?$')


def bound_word(name):
    """Слово строки игры прямо перед местом числа «#» (без «+» и пробелов), строчными: «на» у «… увеличенный на #% урон»,
    «на» и у «На #% быстрее …»; «#» в начале строки — ''."""
    at = name.find('#')
    m = _WORD_BEFORE.search(name[:at]) if at > 0 else None
    return m.group(1).lower() if m else ''


def bound_after(lang):
    """Слова языка lang, после которых порог и потолок внутри строки игры берут второй вид (данные языка: boundAfter в
    его файле перевода; по-русски «на», «с»). Нет списка — пусто."""
    words = (table(lang) or {}).get('boundAfter') or ()
    return {str(w).lower() for w in words if isinstance(w, str)}


# Место числа со знаком «%»: «#», за ним пробелы (любые: обычный, неразрывный, тонкий — французская типографика «# %»,
# поправка П6) и «%». Страница — тем же правилом (STAT_PLACE в pick.html).
_PLACE_PCT = re.compile('#[ \t   -   　]*%')
# Знак «%» ПЕРЕД числом: так пишет турецкий клиент («%# hareket hızı artışı», «Ateş Direncine %+#») — место числа тогда
# «%» и «#» за ним (STAT_PLACE_BEFORE в pick.html).
_PCT_BEFORE = re.compile('%[ \t   -   　]*$')
# Число со знаком «%» за ним («15%», «+25%», «35–44%», «1 234,5%») — для языка, у которого знак перед числом (pct_first).
_PCT_AFTER = re.compile('([+\\-\u2212]?\\d(?:[\\d.,\u00a0\u202f]*\\d)?(?:[\u2013-]\\d(?:[\\d.,]*\\d)?)?)[ \u00a0\u202f]?%')
PERCENTS = ('after', 'before')


def percent_rule(lang):
    """Где язык lang ставит знак процента: after — за числом («15%»), before — перед числом (турецкий: «%15», «%+30» —
    так пишет клиент игры). Поле percent файла языка; не названо — after."""
    hit = _tables.get(lang)
    rule = (hit[1] if hit else table(lang) or {}).get('percent')
    return rule if rule in PERCENTS else 'after'


# Значение, которое целиком — число со знаком процента («6%», «+25%», «35–44%»): его код ставит в переведённый текст.
_PCT_ARG = re.compile('[+\\-\u2212]?\\d[\\d.,\u00a0\u202f]*(?:[\u2013-]\\d[\\d.,]*)?[ \u00a0\u202f]?%')


def pct_arg(value, lang):
    """Подстановка в текст программы на языке lang: число со знаком процента («6%») на языке, у которого знак перед
    числом (турецкий: «%6»), — со знаком впереди; прочее (название, строка игры) — как есть."""
    if isinstance(value, str) and '%' in value and _PCT_ARG.fullmatch(value.strip()) and percent_rule(lang) == 'before':
        return pct_first(value)
    return value


def pct_first(text):
    """Числа со знаком «%» за ними — со знаком перед числом: «от 15%» -> «от %15», «+25%» -> «%+25», «35–44%» ->
    «%35–44». Число без знака и знак уже перед числом — как есть."""
    return _PCT_AFTER.sub(r'%\1', text) if isinstance(text, str) and '%' in text else text


def fill(name, value, plus=None, lang=SOURCE):
    """Название свойства игры со значением на месте числа: name — строка игры с одним местом числа «#», value —
    выражение значения, как его пишет программа («от 15%», «41%», «35–44%», «10 → 30», «до 7%», «от +1»). Место числа —
    «#» вместе со знаком «%» за ним — сразу или через пробелы («de # %», поправка П6); выражение встаёт на него целиком,
    «%» в итоге один раз, слитно с числом: там, где его ставит выражение, а если выражение его не несёт («10 → 30»), —
    сразу за ним. Знак числа — как у строки в игре (signed: plus). Порог и потолок (Bound) — в виде, который берёт строка
    на языке lang (bound_word, bound_after). Мест не одно (два «#» — «от # до #», ни одного) или значения нет — None:
    такое название пишется как было."""
    if not isinstance(name, str) or not isinstance(value, str):
        return None
    if isinstance(value, Bound):
        pick = value.after if bound_word(str.__str__(name)) in bound_after(lang) else value.first
        value = str.__str__(pick) if lang == SOURCE else to(pick, lang)
    name, value = str.__str__(name), str.__str__(value)
    if name.count('#') != 1 or not value.strip():
        return None
    value = signed(value, plus)
    at = name.index('#')
    place = _PLACE_PCT.match(name, at)
    before = None if place else _PCT_BEFORE.search(name, 0, at)
    if before:
        # знак перед числом (турецкий клиент: «%# hareket hızı artışı»): значение — со знаком перед числом, а если знака в
        # нём нет («10 → 30») — перед первым числом
        value = pct_first(value)
        if '%' not in value:
            value = _FIRST_NUM.sub(lambda m: '%' + m.group(0), value, count=1)
        return name[:before.start()] + value + name[at + 1:]
    if place and '%' not in value:
        value += '%'
    return name[:at] + value + name[place.end() if place else at + 1:]


class PropName(str):
    """Название свойства игры с одним местом числа там, где значения рядом нет, — как было (quoted: в кавычках языка
    страницы, текст программы); label — сама строка игры с «#»; plus — пишет ли игра число этой строки со знаком «+»
    (signed). По нему место, где к названию приклеивают значение (with_value), узнаёт свойство."""
    __slots__ = ('label', 'quoted', 'plus')

    def __new__(cls, label, quoted, plus=None):
        self = str.__new__(cls, str.__str__(quoted))
        self.label, self.quoted, self.plus = label, quoted, plus
        return self

    def __add__(self, other):
        if not isinstance(other, str):
            return NotImplemented
        return Text(str.__add__(str.__str__(self), other), None, (self,) + _parts(other), 'cat')

    def __radd__(self, other):
        if not isinstance(other, str):
            return NotImplemented
        return Text(str.__add__(other, str.__str__(self)), None, _parts(other) + (self,), 'cat')

    def __rmod__(self, fmt):
        value = str.__mod__(fmt, str.__str__(self))
        return Text(value, None, (fmt, self), 'rmod') if isinstance(fmt, str) else value

    def __reduce__(self):
        return (PropName, (self.label, self.quoted, self.plus))


class StatValue(str):
    """Название свойства игры со значением на месте числа (fill): name — строка игры с «#» (на языке, на котором её
    собрали: у «Крафта» — уже язык страницы; русская переводится Names при выводе), value — выражение значения (текст
    программы, переводится при выводе), old — то же, как писалось без правила (название и значение порознь): им
    выводится, когда у названия на языке страницы место числа не одно; plus — знак строки в игре (signed). Строка —
    по-русски заполненная."""
    __slots__ = ('name', 'value', 'old', 'plus')

    def __new__(cls, name, value, old, plus=None):
        self = str.__new__(cls, fill(name, value, plus) or str.__str__(old))
        self.name, self.value, self.old, self.plus = name, value, old, plus
        return self

    def __add__(self, other):
        if not isinstance(other, str):
            return NotImplemented
        return Text(str.__add__(str.__str__(self), other), None, (self,) + _parts(other), 'cat')

    def __radd__(self, other):
        if not isinstance(other, str):
            return NotImplemented
        return Text(str.__add__(other, str.__str__(self)), None, _parts(other) + (self,), 'cat')

    def __rmod__(self, fmt):
        value = str.__mod__(fmt, str.__str__(self))
        return Text(value, None, (fmt, self), 'rmod') if isinstance(fmt, str) else value

    def __reduce__(self):
        return (StatValue, (self.name, self.value, self.old, self.plus))


def with_value(name, value, old):
    """Название стата и его значение одной фразой: название свойства игры (PropName) — строкой игры, в которой на месте
    числа стоит value со знаком этой строки (StatValue); любое другое — old, как было."""
    return StatValue(name.label, value, old, name.plus) if isinstance(name, PropName) else old


def beside(name, value):
    """Значение сразу за названием («35–44%», «10 → 30», «+15%»): у свойства — на месте числа, у остальных — через
    пробел, как было."""
    return with_value(name, value, join(' ', [name, value]))


def tr(key):
    """Текст программы по его русскому ключу."""
    return Text(bare(key), key, None, 'msg')


def join(sep, items):
    """sep.join(items), который не теряет тексты программы и названия: каждая часть переводится сама."""
    items = [x if isinstance(x, str) else str(x) for x in items]
    parts = []
    for n, x in enumerate(items):
        if n:
            parts.append(sep)
        parts.extend(_parts(x))
    return Text(str.__str__(sep).join(items), None, tuple(parts), 'cat')


def quoted(names):
    """Перечень названий, каждое — в кавычках языка страницы: «Инфекция (Contagion)», «Кратер (Crater)». Склеенный строкой, он терял
    запятую и кавычки между названиями."""
    return join(', ', [tr('«%s»##свой стат') % n for n in names])


# --- число: какая форма слова у числа n ------------------------------------------------------------
# Правило называет файл языка (поле plural); формы в ключе и в переводе идут в порядке правила.

def _slavic(n):       # 1 шаг · 2 шага · 5 шагов
    a, b = abs(n) % 100, abs(n) % 10
    return 2 if 10 < a < 20 else 0 if b == 1 else 1 if 2 <= b <= 4 else 2


def _polish(n):
    a, b = abs(n) % 100, abs(n) % 10
    return 0 if abs(n) == 1 else 1 if 2 <= b <= 4 and not 12 <= a <= 14 else 2


def _czech(n):
    return 0 if abs(n) == 1 else 1 if 2 <= abs(n) <= 4 else 2


PLURALS = {
    'slavic': (3, _slavic),                                    # русский, украинский, белорусский
    'one_other': (2, lambda n: 0 if abs(n) == 1 else 1),       # английский, немецкий, испанский…
    'french': (2, lambda n: 0 if abs(n) <= 1 else 1),          # французский, бразильский португальский
    'polish': (3, _polish),
    'czech': (3, _czech),                                      # чешский, словацкий
    'none': (1, lambda n: 0),                                  # китайский, японский, корейский…
}


def plural(n, key):
    """Форма слова для числа n: plural(3, 'шаг|шага|шагов') -> «шага». Само число в текст не входит."""
    forms = bare(key).split('|')
    return Text(forms[min(_slavic(n), len(forms) - 1)], key, n, 'plural')


# --- файлы перевода --------------------------------------------------------------------------------

_tables = {}


def table(lang):
    """Перевод языка lang: {lang, name, plural, quotes, locale, case, texts, plan, patterns}. Файл перечитывается, когда
    меняется (планировщик работает часами, перевод могут поправить на ходу), а занятый другой программой — при следующем
    обращении (datafile). Нет файла — None."""
    path = LANG_DIR / ('%s.json' % lang)
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    hit = _tables.get(lang)
    if hit and hit[0] == mtime:
        return hit[1]
    data = datafile.read(path, lambda body: json.loads(body.decode('utf-8-sig')))[0]
    if not isinstance(data, dict):
        return hit[1] if hit else None
    data.setdefault('texts', {})
    data.setdefault('plan', {})
    data['_patterns'] = [(re.compile(p), t) for p, t in data.get('patterns') or [] if isinstance(p, str)]
    _tables[lang] = (mtime, data)
    return data


def languages():
    """Языки, у которых есть файл перевода: [{code, name}] — язык по умолчанию первым, за ним язык кода,
    дальше по алфавиту."""
    found = []
    for path in sorted(LANG_DIR.glob('*.json')):
        code = path.stem
        if code == 'raw' or not re.fullmatch(r'[a-z]{2,3}(-[A-Za-z]{2,4})?', code):
            continue
        tab = table(code)
        if tab:
            found.append({'code': code, 'name': tab.get('name') or code})
    order = {DEFAULT: 0, SOURCE: 1}
    return sorted(found, key=lambda x: (order.get(x['code'], 2), x['code']))


def pick(code):
    """Язык запроса: названный, если его файл есть; иначе язык по умолчанию."""
    if code == SOURCE:
        return SOURCE
    if isinstance(code, str) and re.fullmatch(r'[a-z]{2,3}(-[A-Za-z]{2,4})?', code) and table(code):
        return code
    return DEFAULT if table(DEFAULT) else SOURCE


def _words(lang):
    """Тексты кода и слова из файлов плана языка lang одним словарём; чего в его файле нет (текст добавили в код,
    а перевод на этот язык ещё не сделан), — по-английски: язык по умолчанию понятнее русского."""
    tab = table(lang) or {}
    own = dict(tab.get('plan') or {}, **(tab.get('texts') or {}))
    if lang in (SOURCE, DEFAULT):
        return own
    base = table(DEFAULT) or {}
    out = dict(base.get('plan') or {})
    out.update(base.get('texts') or {})
    out.update(own)
    return out


# --- название внутри строки: со строчной буквы или как есть ------------------------------------------
# Правило называет файл языка (поле case), как и правило числа (plural); оно одно на всю программу: сервер (low) и
# страницы (lowName — правило им отдаёт page).
#   lower — название внутри строки пишут строчными: «энергетический щит», «energy shield» (игра пишет «Energy Shield»),
#           «nível das habilidades de lacaios»; сокращение («ES»), слово с цифрой («T13») и одна заглавная буква внутри
#           названия (номер «I») остаются как есть;
#   keep  — как есть: по-немецки существительное пишут с прописной («Energieschild», «Nebenhand»); в японском, корейском
#           и тайском заглавных букв нет, а латинское слово в названии («Strength» у тайского клиента) — как его пишет
#           клиент игры.
CASES = ('lower', 'keep')
_WORD = re.compile(r'\w+')


def case_rule(lang):
    """Правило регистра названия внутри строки на языке lang (поле case файла языка); не названо — lower. Берётся из уже
    прочитанного файла (его перечитывает table, когда он меняется): название внутри строки в счёте бывает тысячи раз, и
    смотреть каждый раз на диск, не поменялся ли файл, ему ни к чему."""
    hit = _tables.get(lang)
    rule = (hit[1] if hit else table(lang) or {}).get('case')
    return rule if rule in CASES else 'lower'


def _low_word(m):
    word = m.group()
    if (len(word) > 1 and word.isupper()) or any('0' <= c <= '9' for c in word) or (len(word) == 1 and m.start()):
        return word
    return word.lower()


def low(text, lang):
    """Название со строчной буквы внутри строки на языке lang («уровень умений приспешников: от +1», «сейчас: вторая
    рука») — по правилу языка (case_rule): «energy shield», а не «energy Shield»; по-немецки «Energieschild» — как есть.
    Пустое и не строка — как есть."""
    if not isinstance(text, str) or not text or text.lower() == text or case_rule(lang) == 'keep':
        return text
    return _WORD.sub(_low_word, text)


def quote_gap(tab):
    """Что язык ставит внутри кавычек: по-французски — неразрывный пробел, на остальных — ничего. Сказано его же переводом «%s»
    (tab — table языка)."""
    m = re.match(r'\S(\s*)%s', (tab.get('texts') or {}).get('«%s»##свой стат') or '')
    return m.group(1) if m else ''


def page(lang):
    """Что нужно странице, чтобы говорить на языке lang: его тексты и список языков для переключателя."""
    tab = table(lang) or {}
    return {'lang': lang, 'source': SOURCE, 'default': DEFAULT, 'name': tab.get('name') or lang,
            'plural': tab.get('plural') or 'slavic', 'quotes': tab.get('quotes') or '',
            'quoteGap': quote_gap(tab),
            'locale': tab.get('locale') or lang, 'case': case_rule(lang), 'percent': percent_rule(lang),
            # тексты кода и слова из файлов плана — одним словарём: странице они нужны вместе
            'texts': {} if lang == SOURCE else _words(lang),
            'patterns': [] if lang == SOURCE else tab.get('patterns') or [], 'langs': languages(),
            # слова строки игры перед «#», после которых порог внутри строки — второй вид (поправка П5): редактор
            # пишет порог цели сам (statFrom в pick.html)
            'boundAfter': sorted(bound_after(lang))}


# --- текст на языке --------------------------------------------------------------------------------

def to(x, lang, names=None):
    """Текст программы x на языке lang. Обычная строка — название из плана: показывается по правилу языка
    (names — Names этого языка), без names остаётся как есть. Исключение — отказ: его слова на этом языке (Fault)."""
    if lang == SOURCE:
        return x
    if not isinstance(x, str):
        return Fault(to(said(x), lang, names), x) if isinstance(x, BaseException) else x
    if isinstance(x, Raw):
        return str.__str__(x)
    if isinstance(x, NodeName):
        # название узла — по его id на языке страницы; язык без названий (окно программы) — английское
        return names.node(x) if names is not None else x.en
    if isinstance(x, ItemName):
        return names.item(x) if names is not None else x.en
    if isinstance(x, Thing):
        return names.thing(x) if names is not None else str.__str__(x)
    if isinstance(x, GameLine):
        return x.said.get(lang) or x.said.get('en') or str.__str__(x)
    if isinstance(x, NodeLine):
        # строка узла — строкой игры языка страницы по id узла и её месту; нет такой — английская
        return (node_line_in(lang, x.nid, x.at, x.count) if lang != 'en' else None) or x.en
    if isinstance(x, PropName):
        return to(x.quoted, lang, names)
    if isinstance(x, StatValue):
        # название — на языке страницы (собранное по-русски переводит Names), значение — тоже (порог и потолок — в виде,
        # который берёт строка на этом языке: fill); нет в названии одного места числа — как было
        name = names.of(x.name) if names is not None else x.name
        out = fill(name, x.value if isinstance(x.value, Bound) else to(x.value, lang, names), x.plus, lang)
        return out if out is not None else to(x.old, lang, names)
    if isinstance(x, Bound):
        return to(x.first, lang, names)          # порог сам по себе, без строки игры, — обычным видом
    if not isinstance(x, Text):
        return names.of(x) if names is not None else x
    kind = x.kind
    # склейке файл языка не нужен: её части переводятся каждая сама, а table смотрит на диск, не сменился ли он
    if kind == 'cat':
        # части, сложенные кодом («сопротивление огню» + « » + «+10%»): часть «число%» — по правилу языка (pct_arg)
        return ''.join(pct_arg(to(p, lang, names), lang) for p in x.args)
    if kind == 'rmod':
        return x.args[0] % to(x.args[1], lang, names)
    tab = table(lang) or {}
    texts = tab.get('texts') or {}
    tmpl = texts.get(x.key)
    if tmpl is None and lang != DEFAULT:
        # на этот язык текст ещё не переведён — по-английски, по правилу числа английского
        tab = table(DEFAULT) or {}
        tmpl = (tab.get('texts') or {}).get(x.key)
    if tmpl is None:
        return str.__str__(x)                     # перевода нет: текст как в коде
    if kind == 'msg':
        return tmpl
    if kind == 'plural':
        forms = tmpl.split('|')
        rule = PLURALS.get(tab.get('plural') or '', PLURALS['one_other'])[1]
        return forms[min(rule(x.args), len(forms) - 1)]
    try:
        if kind == 'mod':
            args = x.args[0]
            if isinstance(args, tuple):
                args = tuple(pct_arg(to(a, lang, names), lang) for a in args)
            elif isinstance(args, dict):
                args = {k: pct_arg(to(v, lang, names), lang) for k, v in args.items()}
            else:
                args = pct_arg(to(args, lang, names), lang)
            return tmpl % args
        if kind == 'fmt':
            return tmpl.format(*[pct_arg(to(a, lang, names), lang) for a in x.args[0]],
                               **{k: pct_arg(to(v, lang, names), lang) for k, v in x.args[1].items()})
    except (TypeError, ValueError, KeyError, IndexError):
        pass
    return str.__str__(x)                         # перевод не подошёл к подстановке: текст как в коде


# Поля состояния, значения которых не показывают как названия: ключи и коды (их сравнивает код страницы)
# и тексты автора (заметки) — они идут как записаны. en, baseEn — английская половина названия: страница пишет её рядом с местным.
KEEP = frozenset(('id', 'code', 'attr', 'path', 'key', 'icon', 'slot', 'row', 'node', 'hash', 'stat', 'part',
                  'note', 'notes', 'error', 'en', 'baseEn', 'gemIcon'))
# Заметка автора — целый текст, не название: она переводится только целиком, если её перевод есть среди слов плана
# в файле языка (раздел plan: так переведены заметки плана, который идёт с программой); нет — идёт как записана.
NOTES = frozenset(('note', 'notes'))


def render(obj, lang, names=None, plain=False):
    """Данные для страницы на языке lang: каждый Text — на этом языке. plain — показывать по правилу языка
    и обычные строки (названия из плана): так отдаётся состояние страницы забега, где всё только читают;
    редактору плана записи плана отдаются как есть (он их правит и присылает обратно).
    Для языка кода данные возвращаются без перемен."""
    if lang == SOURCE:
        return obj

    def walk(x, key=None):
        if isinstance(x, (Text, Thing, NodeName, ItemName, NodeLine, GameLine, PropName, StatValue, Bound)):
            # текст программы, название и строка узла по его id — на языке страницы и в ответе редактору, под любым ключом
            return to(x, lang, names)
        if isinstance(x, Raw):
            return str.__str__(x)
        if isinstance(x, str):
            if not plain or names is None:
                return x
            if key in NOTES:
                return names.whole(x)
            # число со знаком процента целиком («19%» — шанс шага «Крафта») — по правилу языка: по-турецки «%19»
            return pct_arg(names.of(x), lang) if key not in KEEP else x
        if isinstance(x, dict):
            return {k: walk(v, k) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [walk(v, key) for v in x]
        return x

    return walk(obj)


# --- названия из плана и из игры --------------------------------------------------------------------

# «Русское (English)»: в скобках латиница без кириллицы. Перед парой — начало строки или один из разделителей.
_PAIR = re.compile(r' \(([^()]*)\)')
_LATIN = re.compile('[A-Za-z]')
_PLACE = re.compile(r'([^()]*[А-Яа-яЁё][^()]*) \(([^()А-Яа-яЁё]+)\)')      # «Кладка (Hatchery)» — вся строка
_EDGE = re.compile(r': | → | · | — |(?<=\)), |; ')
_SPLIT = re.compile(r'(: | → | · | — )')
# Имена перед парой, которые английскими оставил и русский клиент: «Greatwolf's Bane, Кратер (Crater)», «Blazing Glare / Кратер
# (Crater)» — к паре они не относятся.
_BEFORE = re.compile('(?:[^,А-Яа-яЁё]+(?:, +| [/+] | (?:и|или|вместо|с) ))*')
_UNION = re.compile('(?<=[^\\sА-Яа-яЁё] )(?:и|или|вместо)(?= [^\\sА-Яа-яЁё])')      # союз между двумя названиями — слово программы
_LIST = re.compile('(, | [/+] )')                      # знак между названиями перечня
# Между двумя парами подряд — знак или слово: «Кратер (Crater) / Возмездие (Retribution)», «… вместо Возмездие (…)». Русская половина
# второй пары начинается после него: названия игры — с прописной, а перед названием со строчной («кольца») — только союз.
_JOIN = re.compile(r'[^\w(]*(?:(?:[а-яё]+\s+)+(?=[А-ЯЁ])|(?:и|или|вместо|с)\s+)?')
_OPENS = re.compile('.*[«“]', re.S)                    # кавычка перед названием — не его часть: «к шагу «Кратер (Crater)»»
_DIGITS = re.compile(r'\d+')
_TAIL = re.compile(r'(.+?) \(([^()]+)\)')              # «Оружие (скипетры)»: слово и уточнение в скобках
_QUOTED = re.compile('([«“])([^«»“”]+)([»”])')         # название в кавычках внутри текста
# Число в тексте свойства игры: знак, число и, может быть, диапазон «61–73» (так автор пишет разброс аффикса).
RE_STAT_NUM = re.compile(r'(?P<s>[+\-−])?(?P<a>\d+(?:[.,]\d+)?)(?P<b>\s*[–-]\s*\d+(?:[.,]\d+)?)?')
# Место для числа в шаблоне описания свойства: {0}, {1:+d}.
RE_ARG_AT = re.compile(r'\{(\d*)(?::([^{}]*))?\}')


class _Shape:
    """Шаблон вида «с шага «%s»» как выражение для узнавания готового текста."""
    __slots__ = ('rx', 'kinds')

    def __init__(self, rx, kinds):
        self.rx, self.kinds = rx, kinds

    def fullmatch(self, s):
        return self.rx.fullmatch(s)


def _reverse(key):
    """Выражение, которое узнаёт текст, собранный по ключу с подстановками %s и %d; None — подстановки
    сложнее (точность, имена): такой ключ узнаётся только по своему Text."""
    out, kinds, pos = [], [], 0
    text = bare(key)
    for m in _SPEC.finditer(text):
        out.append(re.escape(text[pos:m.start()]))
        spec = m.group()
        if spec == '%%':
            out.append('%')
        elif spec == '%d':
            out.append(r'(-?\d+)')
            kinds.append('d')
        elif spec == '%s':
            out.append('(.+?)')
            kinds.append('s')
        else:
            return None
        pos = m.end()
    out.append(re.escape(text[pos:]))
    return _Shape(re.compile(''.join(out), re.S), tuple(kinds)) if kinds else None


def _head(key):
    """Первые два знака ключа, если он начинается с текста, а не с подстановки: по ним шаблоны разложены
    по полкам, чтобы не примерять каждый к каждой строке."""
    text = bare(key)
    return '' if text[:1] == '%' or text[1:2] == '%' else text[:2]


def game_name(local, english, lang):
    """Название из игры на языке lang: «Местное (English)», а по-английски и там, где местного названия нет
    или оно то же, — только «English»."""
    if lang == 'en' or not local or local == english:
        return english
    return '%s (%s)' % (local, english)


class Names:
    """Как показать на языке lang название, записанное в плане по-русски.
      * слово программы, попавшее в план («любой», «Оружие», «уровень камня»), — по точному совпадению
        с ключом перевода;
      * название из игры, записанное парой «Русское (English)», — по-английски своей английской частью, на
        другом языке игры — «Местное (English)», если данные игры знают его на этом языке (иначе английским);
      * русское название из данных игры без пары (класс героя из лога, база надетого предмета, зона) —
        так же без пары: названием на языке страницы из каталога, а нет его — английским;
      * камень, который игра на этом языке оставила английским, — английским, даже если тем же словом зовётся другая вещь
        (kept); название без пары, которое английским оставил русский клиент («Blazing Glare»), — именем этого языка (bare);
      * уникальный предмет — своим именем, даже если его английское слово носит и другая вещь игры (twins);
      * метка карты мира — словом самой карты, а не босса, зоны или предмета с тем же английским словом (marks);
      * составная строка («уровень камня: 3 → Инфекция (Contagion)») — по частям;
      * название, о котором известно, что это (Thing), — умением, узлом, монетой или меткой карты: thing;
      * название узла дерева, которое помнит свой id (NodeName), — по id: node;
      * короткое имя предмета, которое помнит английское (ItemName), — по нему: item.
    Чего в данных нет, остаётся как записано. cat — каталог данных игры, zones — {код зоны: её название
    в логе игры}, pack — названия из игры на языке lang по английскому названию и узлы деревьев по id
    (gamedata.names_pack)."""

    def __init__(self, lang, cat=None, zones=None, pack=None, stats=None):
        self.lang, self.cat = lang, cat
        # узлы деревьев на этом языке по id (таблицы игры); по-английски — английское название из данных дерева
        self.nodes = ((pack or {}).get('nodes') or {}) if lang != 'en' else {}
        # Тексты свойств игры (строка награды, вариант награды с выбором): описания свойств из файлов игры — русские
        # шаблоны и шаблоны языка страницы ({коды свойств: [варианты шаблона]}, gamedata.log_pack(…)['stat']).
        self.stat_src, self.stat_dst = stats if stats else ({}, {})
        self._stat_index = None
        # Уникальные предметы на этом языке по английскому имени, а нет местного — оно само. Слой языка держит их наоборот —
        # {местное: English}, одно имя у двух предметов — списком.
        self.uniques = {en: en for en in (cat or {}).get('uniques') or {}}
        for loc, ens in (((cat or {}).get('lang') or {}).get(lang) or {}).get('uniques', {}).items():
            self.uniques.update((en, loc) for en in ([ens] if isinstance(ens, str) else ens))
        tab = table(lang) or {}
        # слова программы: тексты кода и слова из файлов плана (раздел plan файла языка)
        self.texts = _words(lang)
        self.patterns = tab.get('_patterns') or []
        self.exact = {}
        self.cache = {}
        packs = (cat or {}).get('lang') or {}
        src, own = packs.get(SOURCE) or {}, packs.get(lang) or {}
        # Название из игры на этом языке по английскому названию: слой языка каталога (базы, камни, классы героя)
        # и таблицы игры (pack: монстры, NPC, задания, предметы, зоны…). По-английски его нет: там название — само.
        self.local = {}
        if lang != 'en':
            for part in ('bases', 'gems', 'heroClasses'):
                for en, loc in (own.get(part) or {}).items():
                    if isinstance(loc, str) and loc and loc != en:
                        self.local.setdefault(en, loc)
            for en, loc in ((pack or {}).get('names') or {}).items():
                self.local.setdefault(en, loc)
        # Камень, который игра на этом языке оставила английским, а его слово в таблицах — ещё и имя другой вещи: {English:
        # русское название камня} (gamedata.kept_gems). По русской половине пары «Тлен (Decay)» — камень, «Разложение (Decay)» — узел.
        # skills — умения, чьё слово занял камень поддержки, а зовут их иначе: {English: имя умения} (gamedata.skill_twins; thing).
        self.kept, self.skills = {}, {}
        if lang != 'en' and cat:
            import gamedata        # здесь: gamedata сама стоит на этом модуле
            self.kept, self.skills = gamedata.kept_gems(cat, lang, pack), gamedata.skill_twins(cat, lang)
        # Метка карты мира — словом карты: {(русское слово метки, English): её слово}; both — пары, которыми зовут ещё и умение,
        # узел или предмет: меткой такая пара читается, только когда известно, что это она (gamedata.map_marks; thing).
        self.marks, self.both = {}, frozenset()
        if lang != 'en' and cat:
            self.marks, self.both = gamedata.map_marks(cat, lang, pack)
        # Место, которое игра отмечает только на миникарте («Кладка (Hatchery)»): имени его в каталоге нет, и оно стоит парой среди слов
        # плана файла языка. Такая пара — та же метка: и внутри строки, и в редакторе (game_names).
        for key, shown in (tab.get('plan') or {}).items() if lang != 'en' else ():
            place = _PLACE.fullmatch(key)
            if place:
                self.marks.setdefault(place.groups(), shown.removesuffix(' (%s)' % place.group(2)))
        # Уникальный предмет — именем этого языка, как база. Английское слово, которое носит и другая вещь игры («Briarpatch» — и
        # предмет, и умение), — отдельно: {(русское имя предмета, English): его имя на этом языке}. По русской половине пары
        # «Терновники (Briarpatch)» — предмет, «Колючие кусты (Briarpatch)» — умение; половина одна на двоих («Быстрина (Riptide)») —
        # пара читается предметом: умение и узел помнят, что они такое, сами (Thing, NodeName).
        self.twins = {}
        for ru, ens in (src.get('uniques') or {}).items() if lang != 'en' else ():
            for en in ([ens] if isinstance(ens, str) else ens):
                loc = self.uniques.get(en)
                if loc and (en in self.kept or self.local.get(en, loc) != loc):
                    self.twins[ru, en] = loc
                elif loc and loc != en:
                    self.local[en] = loc
        self.shared = {en for _ru, en in self.twins}
        for part in ('bases', 'gems', 'heroClasses'):
            for en, ru in (src.get(part) or {}).items():
                if isinstance(ru, str) and ru != en:
                    self.exact.setdefault(ru, en if self.kept.get(en) == ru else self.local.get(en) or en)
        # имя другой записи той же базы («Скипетр святыни» — basesOther): именем этой записи и здесь, а своего у неё нет — именем базы
        for en, more in (src.get('basesOther') or {}).items():
            for ru, ids in more.items():
                there = (own.get('basesOther') or {}).get(en) or {}
                self.exact.setdefault(ru, next((x for x, at in there.items() if set(at) & set(ids)), None) or self.local.get(en) or en)
        # Камень, база, уникальный предмет и монета Просперо, которых не перевёл и русский клиент: в плане они стоят без пары
        # (gamedata.pair, coins.title), а на этом языке своё имя у них бывает: {English: «Местное (English)»}. Служебные записи игры
        # («[DNT] …») в планах не встречаются.
        self.bare = {}
        coin_names = [by for by in (((cat or {}).get('coins') or {}).get('names') or {}).values() if by.get('en')]
        self.coins = {by['en']: by.get(lang) or by['en'] for by in reversed(coin_names)} if lang != 'en' else {}      # thing
        whole = {en: en for en in self.uniques if (src.get('uniques') or {}).get(en) == en}
        for said, there in (*((src.get(part) or {}, own.get(part) or {}) for part in ('gems', 'bases')), (whole, self.uniques),
                            ({by['en']: by.get('ru') or by['en'] for by in coin_names},
                             {by['en']: by.get(lang) for by in coin_names})) if lang != 'en' else ():
            for en, ru in said.items():
                loc = there.get(en)
                if ru == en and '[' not in en and isinstance(loc, str) and loc not in ('', en):
                    self.bare.setdefault(en, '%s (%s)' % (loc, en))
        # Метка карты мира — тоже («Gnawing Alcove: Алый амулет»): русский клиент оставил её английской, а карта этого языка — нет
        for (ru, en), loc in self.marks.items():
            if ru == en and loc != en and (ru, en) not in self.both:
                self.bare.setdefault(en, '%s (%s)' % (loc, en))
        # союзы этого языка между названиями перечня: русские к этому месту переведены (_pairs)
        self.unions = re.compile('( (?:%s) )' % '|'.join(re.escape(self.texts.get(w, w)) for w in ('и', 'или', 'вместо')))
        # Классы предметов: слово клиента («Сапоги») и название из таблицы классов игры («Обувь») -> по-английски
        # класс игры, а где его id — не слово («CrestShield»), слово клиента (codes: gamedata.class_codes); на другом языке —
        # слово клиента этого языка («Stiefel»).
        codes = {}
        if cat:
            import gamedata        # здесь: gamedata сама стоит на этом модуле
            codes = gamedata.class_codes(cat, every=lang == 'en')
        words = {}
        for word, cid in (own.get('classes') or {}).items():
            words.setdefault(cid, word)
        for cid, word in (own.get('classNames') or {}).items():
            words.setdefault(cid, word)
        cls = (lambda cid: codes.get(cid) or cid) if lang == 'en' else (lambda cid: words.get(cid) or codes.get(cid) or cid)
        if lang != 'en':
            # Группа баз («Helmet · Energy Shield»: gamedata.base_groups) называется классом игры («Helmet») и статами
            # защиты («Energy Shield») — их слова на этом языке
            eng = packs.get('en') or {}
            for cid, word in words.items():
                if isinstance(cid, str) and word and word != cid:
                    self.local.setdefault(cid, word)
                    if codes.get(cid, word) != word:
                        self.local.setdefault(codes[cid], word)
            for sid, pair in (eng.get('statNames') or {}).items():
                there = (own.get('statNames') or {}).get(sid)
                for n, word in enumerate(pair if isinstance(pair, list) else ()):
                    if there and n < len(there) and isinstance(word, str) and isinstance(there[n], str) and there[n] != word:
                        self.local.setdefault(word, there[n])
        for word, cid in (src.get('classes') or {}).items():
            self.exact.setdefault(word, cls(cid))
        for cid, word in (src.get('classNames') or {}).items():
            self.exact.setdefault(word, cls(cid))
        for sid, pair in (src.get('statNames') or {}).items():
            there = (own.get('statNames') or {}).get(sid)
            for n, word in enumerate(pair if isinstance(pair, list) else ()):
                if there and n < len(there) and isinstance(word, str):
                    self.exact.setdefault(word, there[n])
        # Зоны: русское название из таблиц игры (слой языка каталога) и название из лога игры -> название зоны в данных
        # игры на языке страницы. Оба: лог называет зону словами клиента игрока, а план — словами своего автора; одно не
        # затирает другое (раньше название из лога вытесняло русское — и шаг плана «Клирфелл» оставался русским).
        areas = (cat or {}).get('areas') or {}
        there = own.get('areas') or {}
        for words in (src.get('areas') or {}, zones or {}):
            for code, word in words.items():
                en = (areas.get(code) or {}).get('name') if isinstance(areas.get(code), dict) else None
                if isinstance(word, str) and en and word != en:
                    self.exact.setdefault(word, (there.get(code) if lang != 'en' else None) or en)
        # Названия умений, которые игра собирает по шаблону («Spectre: {0}» — призрак монстра): английский шаблон ->
        # шаблон этого языка; имя внутри — названием игры на этом языке (_lookup).
        self.templates = []
        for en, loc in (own.get('gems') or {}).items() if lang != 'en' else ():
            if isinstance(loc, str) and en.count('{0}') == 1 and loc.count('{0}') == 1:
                head, tail = en.split('{0}')
                self.templates.append((re.compile(re.escape(head) + '(.+)' + re.escape(tail)), loc))
        # Текст программы, который дошёл сюда уже обычной строкой (его вставили в другой текст, склеили
        # через join, прочли из файла забега): узнаётся по своему шаблону — «зона 12» по ключу «зона %d».
        self.shapes = {}
        for key, text in self.texts.items():
            if '%' not in key or len(CYR.findall(key)) < 3:
                continue
            rx = _reverse(key)
            if rx is not None:
                self.shapes.setdefault(_head(key), []).append((rx, text))

    def _lookup(self, en):
        """Название из игры на языке страницы по английскому; составное («Spectre: Powered Zealot») — по частям,
        если игра знает каждую. Нет на этом языке (или оно то же) — None."""
        if not self.local:
            return None
        hit = self.local.get(en)
        for rx, loc in self.templates if hit is None else ():
            m = rx.fullmatch(en)
            if m:
                inner = m.group(1)
                hit = loc.replace('{0}', self.local.get(inner) or inner)
                break
        if hit is None and ': ' in en:
            parts = [self.local.get(p) for p in en.split(': ')]
            hit = ': '.join(parts) if all(parts) else None
        if hit is None and ' · ' in en:
            # группа баз — класс и род через « · », род — статы защиты через « / »; слово, которого у языка нет
            # (то же, что по-английски), остаётся английским
            hit = ' · '.join(' / '.join(self.local.get(w) or w for w in p.split(' / ')) for p in en.split(' · '))
        return hit if hit and hit != en else None

    def game(self, en, ru=None):
        """Название из игры, записанное в плане парой, на языке страницы: по-английски — английское, на другом
        языке — «Местное (English)», если игра называет его иначе, а нет — английское. ru — русская половина пары: по ней камень
        без перевода на этом языке (kept), уникальный предмет (twins) и метка карты мира (marks) отличаются от другой вещи с тем же
        английским словом."""
        if (ru, en) in self.marks and (ru, en) not in self.both:
            loc = self.marks[ru, en]
            return en if loc == en else '%s (%s)' % (loc, en)
        if (ru, en) in self.twins:
            loc = self.twins[ru, en]
            return en if loc == en else '%s (%s)' % (loc, en)
        if en in self.kept and ru in (None, en, self.kept[en]):
            return en
        loc = self._lookup(en)
        return '%s (%s)' % (loc, en) if loc else en

    def thing(self, x):
        """Название, о котором известно, что это (Thing): умение, чьё слово занял камень поддержки, — своим именем (skills), узел — именем
        из таблиц игры, даже когда камень с тем же словом остался английским (kept); слово, которое носит и уникальный предмет (twins),
        у них — их собственное; запись справочника маршрута — словом карты мира (marks). Остальное — как обычная строка."""
        s = str.__str__(x)
        key = (x.kind, s)
        hit = self.cache.get(key)
        if hit is None:
            def own(en, ru):
                if x.kind == 'coin' and en in self.coins:
                    return self.coins[en]
                if x.kind == 'mark':
                    return self.marks.get((ru, en))
                return self.skills.get(en) if x.kind == 'skill' and (ru, en) not in self.twins else self._lookup(en)
            # «Охват (Overreach) или Перевес (Leverage)» — каждое название само
            hit = self.of(self._pairs(s, own) if any(own(en, ru) for _a, _b, ru, en in self._found(s)) else s)
            self.cache[key] = hit
        return hit

    def node(self, x):
        """Название узла дерева (NodeName) на языке страницы: таблицы игры этого языка по id узла, а нет там — английское
        название из данных дерева."""
        loc = self.nodes.get(x.nid)
        return loc if isinstance(loc, str) and loc else x.en

    def item(self, x):
        """Короткое имя предмета (ItemName) на языке страницы: строка клиента этого языка — сама она; уникальный — по английскому имени,
        база — именем своей записи (basepick), путевой камень — именем из таблиц игры; а чего игра на этом языке не назвала — английским."""
        if x.own and x.own[0] == self.lang:
            return x.own[1]
        if x.gem:
            import gamedata        # здесь: gamedata сама стоит на этом модуле
            return gamedata.gem_name(self.cat, self.lang, x.en)
        pack, hit = ((self.cat or {}).get('lang') or {}).get(self.lang) or {}, self.uniques.get(x.en)
        if not hit and x.rec is not None and x.en in (pack.get('basesOther') or {}):
            import basepick        # здесь: basepick стоит на модулях, которые стоят на этом
            hit = basepick.own_name(self.cat, self.lang, basepick.named(self.cat, x.en, x.rec))
        hit = hit or (pack.get('bases') or {}).get(x.en) or self._lookup(x.en)
        if not hit:
            hit = self.of(str.__str__(x))
            hit = x.en if CYR.search(hit) else hit
        return hit

    def game_names(self, data):
        """Названия из игры, записанные парами «Русское (English)» где-нибудь в data: {English: на языке страницы}
        — для страницы, которая показывает пары сама (редактор плана). Только те, что игра называет иначе. Слово камня, который игра
        на этом языке не перевела (kept), остаётся английским; у другой вещи с тем же словом ключ — вся пара. Уникальный предмет,
        чьё слово носит и другая вещь (twins), и метка карты мира (marks) — тоже по всей паре; имя, что и там английское, — оно само."""
        found = {}
        # метка, чьё слово на этом языке то же, что у остальных вещей игры, отдельного ключа не просит
        marked = {en for (ru, en), loc in self.marks.items() if (ru, en) not in self.both and loc != (self._lookup(en) or en)}

        def walk(x):
            if isinstance(x, str):
                if '(' in x:
                    for m in _PAIR.finditer(x):
                        en = m.group(1)
                        if en in marked:
                            found.update({'%s (%s)' % (ru, e): self.marks[ru, e] for _a, _b, ru, e in self._found(x)
                                          if (ru, e) in self.marks and (ru, e) not in self.both})
                        if en in self.shared:
                            found.update({'%s (%s)' % (ru, e): self.twins[ru, e] for _a, _b, ru, e in self._found(x)
                                          if (ru, e) in self.twins})
                        if en in self.kept:
                            found.update({'%s (%s)' % (ru, e): self._lookup(e) for _a, _b, ru, e in self._found(x)
                                          if e == en and ru not in (en, self.kept[en])})
                        elif en not in found and _LATIN.search(en) and not CYR.search(en):
                            found[en] = self._lookup(en)
            elif isinstance(x, dict):
                for v in x.values():
                    walk(v)
            elif isinstance(x, (list, tuple)):
                for v in x:
                    walk(v)

        if self.local:
            walk(data)
        return {en: loc for en, loc in found.items() if loc}

    def whole(self, s):
        """Текст автора целиком (заметка) на языке страницы: только его перевод из слов плана в файле языка; нет
        перевода — как записан (заметка чужого плана остаётся на языке своего автора)."""
        hit = self.texts.get(s.strip()) if isinstance(s, str) and CYR.search(s) else None
        return hit if isinstance(hit, str) and hit else s

    def of(self, s):
        hit = self.cache.get(s)
        if hit is None:
            if len(self.cache) > 50000:      # программа работает часами: память показанных строк не копится
                self.cache.clear()
            # без русских букв — только по частям: название, которое английским оставил и русский клиент (bare), и одно слово
            # дважды («Crater (Crater)» — так его писала прежняя программа)
            hit = self.cache[s] = self._show(s) if CYR.search(s) else self._parts(s)
        return hit

    def _word(self, s):
        """Точное совпадение: слово программы или название из данных игры; заодно с другой буквой в начале
        («оружие» по ключу «Оружие»). Найденное по прописной, а в тексте стоящее со строчной — со строчной по правилу
        языка (low): «energy shield», по-немецки «Energieschild»."""
        for table_ in (self.texts, self.exact):
            if s in table_:
                return table_[s]
        if len(s) > 1 and s[0].isalpha():
            other = s[0].swapcase() + s[1:]
            for table_ in (self.texts, self.exact):
                hit = table_.get(other)
                if hit:
                    return low(hit, self.lang) if s[0].islower() else hit[0].upper() + hit[1:]
        hit = self.stat(s)
        if hit is None:
            hit = self._shaped(s)
        if hit is None and len(s) > 1 and s[0].islower() and s[0].isalpha():
            # «кольцо 1» — название слота «Кольцо 1» со строчной буквы
            hit = self._shaped(s[0].upper() + s[1:])
            hit = hit and low(hit, self.lang)
        return hit

    def stat(self, s):
        """Текст свойства игры («30% увеличение длительности эффекта оберега», «+61–73 к максимуму энергетического щита»)
        на языке страницы — словами игры: русский шаблон описания свойства узнаётся по тексту без чисел, числа (и
        диапазон «61–73») встают в шаблон того же варианта на языке страницы. Не узнан — None."""
        if not self.stat_src or not self.stat_dst or not RE_STAT_NUM.search(s):
            return None
        if self._stat_index is None:
            index = {}
            for key, temps in self.stat_src.items():
                for n, t in enumerate(temps if isinstance(temps, list) else ()):
                    if isinstance(t, str) and '\\n' not in t and '\n' not in t:
                        index.setdefault(logtext.skeleton(t), (key, n, t))
            self._stat_index = index
        nums = list(RE_STAT_NUM.finditer(s))
        hit = self._stat_index.get(logtext.skeleton(RE_STAT_NUM.sub(lambda m: m.group('a'), s)))
        if hit is None:
            return None
        key, n, src = hit
        dst = self.stat_dst.get(key)
        dst = dst[n] if isinstance(dst, list) and n < len(dst) and isinstance(dst[n], str) else None
        # числа идут в тексте в порядке мест русского шаблона; в шаблоне другого языка места могут стоять иначе
        order = [int(m.group(1)) if m.group(1) else k for k, m in enumerate(RE_ARG_AT.finditer(src))]
        if not dst or len(order) != len(nums):
            return None
        value = {k: (m.group('s') or '', m.group('a') + (m.group('b') or '')) for k, m in zip(order, nums)}

        def put(m):
            k = int(m.group(1)) if m.group(1) else 0
            if k not in value:
                return m.group(0)
            sign, text = value[k]
            minus = '-' if sign in ('-', '−') else ''
            return (minus or '+') + text if (m.group(2) or '').startswith('+') else minus + text
        out = RE_ARG_AT.sub(put, dst)
        return out if '{' not in out else None

    def _shaped(self, s):
        """Текст по образцу: образцы файла языка («от 120» -> «from 120») и шаблоны ключей («зона 12» по
        ключу «зона %d»)."""
        for rx, tmpl in self.patterns:
            m = rx.fullmatch(s)
            if m:
                try:
                    out = tmpl.format(*[self.of(g) if g else '' for g in m.groups()])
                except (IndexError, KeyError, ValueError):
                    continue
                # «от 15%» на языке, у которого знак процента перед числом: «en az %15»
                return pct_first(out) if percent_rule(self.lang) == 'before' else out
        for rx, tmpl in (self.shapes.get(s[:2]) or []) + (self.shapes.get('') or []):
            m = rx.fullmatch(s)
            if m:
                try:
                    return tmpl % tuple(int(g) if kind == 'd' else pct_arg(self.of(g), self.lang)
                                        for g, kind in zip(m.groups(), rx.kinds))
                except (TypeError, ValueError):
                    continue
        return None

    def _found(self, s):
        """Пары «Русское (English)» внутри строки, с последней: [(начало, конец, русское, English)]. Одно слово дважды («Crater
        (Crater)») — тоже пара."""
        out = []
        for m in reversed(list(_PAIR.finditer(s))):
            en = m.group(1)
            if not _LATIN.search(en) or CYR.search(en):
                continue
            # начало русской части — за ближайшим разделителем; разделитель, который есть и в английской
            # части («Призрак: Заряженный подвижник (Spectre: Powered Zealot)»), — часть самого названия
            edges = [(e.group(), e.end()) for e in _EDGE.finditer(s, 0, m.start())]
            inside = [e.group() for e in _EDGE.finditer(en)]
            while edges and edges[-1][0] in inside:
                inside.remove(edges.pop()[0])
            start = edges[-1][1] if edges else 0
            for p in _PAIR.finditer(s, 0, m.start()):
                if p.end() > start and _LATIN.search(p.group(1)) and not CYR.search(p.group(1)):
                    start = _JOIN.match(s, p.end(), m.start()).end()                # перед парой стоит другая — их разделяет _JOIN
            if ', ' not in en:
                start = _BEFORE.match(s, start, m.start()).end()
            opens = _OPENS.match(s, start, m.start())
            if opens:                      # закрытая ещё до скобки кавычка — часть самого названия: ««Любезная Марлена» (The Fair Marylene)»
                start = opens.end() - (s[m.start() - 1] in '»”')
            ru = s[start:m.start()]
            if ru != en and (not CYR.search(ru) or ru != ru.strip()):
                continue
            # число в русской части, которого нет в английской, — это не перевод, а уточнение автора
            if any(d not in _DIGITS.findall(en) for d in _DIGITS.findall(ru)):
                continue
            out.append((start, m.end(), ru, en))
        return out

    def _pairs(self, s, own=None):
        """Пары «Русское (English)» внутри строки -> «English» (на другом языке игры — «Местное (English)»: game). own — своё местное
        имя пары, если известно, что это (thing); нет его — как обычная пара."""
        out, end = [], len(s)
        for start, stop, ru, en in self._found(s):
            between = s[stop:end]
            word = between.strip() if out else ''                 # союз между двумя названиями («и», «вместо») — слово программы
            out.append(between.replace(word, self.texts[word]) if CYR.search(word) and word in self.texts else between)
            loc = own(en, ru) if own else None
            out.append(self.game(en, ru) if not loc else en if loc == en else '%s (%s)' % (loc, en))
            end = start
        out.append(s[:end])
        return _UNION.sub(lambda m: self.texts.get(m.group(), m.group()), ''.join(reversed(out)))

    def _pieces(self, s):
        """Перечень без русских букв по названиям: [название, знак или союз, название, …]. Название, в котором знак есть и сам, — одно."""
        for rx in (_LIST, self.unions) if s not in self.bare else ():
            got = rx.split(s)
            if len(got) > 1:
                return [y for n, x in enumerate(got) for y in ([x] if n % 2 else self._pieces(x))]
        return [s]

    def _part(self, s, whole=False):
        """Часть составной строки на языке страницы: слово программы или название; «Оружие (скипетры)» —
        слово и уточнение в скобках порознь; перечень через запятую — по словам. None — перевести нечем.
        whole — это вся строка целиком: точное совпадение для неё уже проверено."""
        hit = None if whole else self._word(s)
        if hit is None:
            m = _TAIL.fullmatch(s)
            if m and CYR.search(m.group(2)):
                head, inner = self._part(m.group(1)), self._part(m.group(2))
                if head is not None or inner is not None:
                    hit = '%s (%s)' % (m.group(1) if head is None else head, m.group(2) if inner is None else inner)
        if hit is None and ', ' in s:
            # перечень через запятую («Оружие, Шлем»): каждое слово само
            items = s.split(', ')
            found = [self._word(x.strip()) if CYR.search(x) else self.bare.get(x) for x in items]
            if any(f is not None for f in found):
                hit = ', '.join(x if f is None else f for f, x in zip(found, items))
        return hit

    def _quoted(self, m):
        """Название в кавычках внутри текста: «к шагу «Клирфелл»», «вместо «Карты · Господство»» — целиком или по
        частям, как название вне кавычек."""
        inner = m.group(2)
        hit = self._word(inner) if CYR.search(inner) else None
        return m.group(1) + self._less_russian(hit, self._parts(inner)) + m.group(3)

    @staticmethod
    def _less_russian(hit, parts):
        """Из двух прочтений строки — целиком (hit; None — не узнана) и по частям — то, где меньше осталось по-русски;
        поровну — целиком. Шаблон программы узнаёт и чужую строку: «урон %s» — подпись автора с порогом «урон союзников в
        присутствии: от 75%», и у подписи переводилось одно первое слово, хотя перевод у неё есть."""
        if hit is None:
            return parts
        return parts if len(CYR.findall(parts)) < len(CYR.findall(hit)) else hit

    def _parts(self, text):
        """Составная строка по частям: пары «Русское (English)», затем части между « · », «: », « → », « — »."""
        parts = _SPLIT.split(self._pairs(text))
        n = 0
        while self.bare and n + 2 < len(parts):               # «Weapon Mastery: Ruin» — одно название, а не слово и его значение
            both = ''.join(parts[n:n + 3])
            if not CYR.search(both) and any(parts[n + 1] in x and x in self.bare for x in self._pieces(both.strip())):
                parts[n:n + 3] = [both]
            n += 2
        for n in range(0, len(parts), 2):
            if not CYR.search(parts[n]):
                if self.bare and parts[n].strip():        # перечень: каждое название само
                    parts[n] = parts[n].replace(parts[n].strip(), ''.join(self.bare.get(x, x) for x in self._pieces(parts[n].strip())), 1)
            else:
                hit = self._part(parts[n].strip(), whole=len(parts) == 1)
                if hit is not None:
                    parts[n] = parts[n].replace(parts[n].strip(), hit, 1)
        return ''.join(parts)

    def _show(self, s):
        text, lead, tail = s.strip(), s[:len(s) - len(s.lstrip())], s[len(s.rstrip()):]
        hit = self._word(text)
        if hit is not None and not CYR.search(hit):
            return lead + hit + tail
        text = self._parts(text)
        if CYR.search(text):
            text = _QUOTED.sub(self._quoted, text)
        return lead + self._less_russian(hit, text) + tail


# --- консоль ---------------------------------------------------------------------------------------

CONSOLE = [SOURCE]     # язык сообщений в окне программы (server.py --lang)


def say(*parts, **kwargs):
    """print() для окна программы: тексты программы — на языке окна."""
    kwargs.setdefault('flush', True)
    print(*[to(p, CONSOLE[0]) if isinstance(p, Text) else p for p in parts], **kwargs)


# --- проверка перевода (для test_lang.py) -----------------------------------------------------------



def shape(text):
    """Что в текст подставляется: (подстановки вида %s по порядку, места вида {0} набором). У перевода
    должно быть то же самое — иначе подстановка упадёт или перепутает значения."""
    specs = [m[-1] for m in _SPEC.findall(text) if m != '%%']
    return specs, sorted(set(_FIELD.findall(text)))
