# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Гнёзда под вставку (руны, ядра душ) у предмета и Сфера астромантии (Artificer's Orb), которая гнездо добавляет.

Что знает модуль (задание 38, часть 1 — work/craft/Задание 38 — Сфера астромантии, новое гнездо как верный шаг.md):
  * предел гнёзд класса базы — сколько их бывает у класса со сферой: таблица каталога craft.json → sockets.max (её пишет
    catalog/build.py из ручного правила catalog/extra/craft.json, у правила — источник и дата); 0 — сфера к классу не
    применяется (бижутерия, колчан, ловушки), класс не узнан или в каталоге правила нет;
  * сколько гнёзд на предмете и сколько из них пусто — тем же счётом, что craftdesk.Desk._sockets: гнёзда — строка
    «Гнезда: S S» блока свойств (itemstats.passport), занятые — вставки по одной (itemstats.rune_parts);
  * сколько гнёзд можно добавить: предел минус гнёзда предмета, не меньше нуля; у осквернённого — ноль (сферу к нему
    не применить; вставку в его пустое гнездо — можно, это craftdesk); гнёзд сверх предела (порча, исключительная
    база) — тоже ноль;
  * предмет с ещё одним гнездом — копия, у которой строка гнёзд на языке предмета на одно гнездо длиннее (её нет —
    встаёт сразу после строки требований): в новое гнездо вставка встаёт тем же craftdesk.rune_swap / Desk.with_rune, а
    паспорт видит и гнездо, и вставку.
Падает ли сфера герою, модуль не решает: это спрашивает вызывающий (craftplan.falls с именем orb()). Текст копии заново не
разбирается — модуль читает разобранный предмет (itemcopy.parse + identify), как паспорт.
"""
import copy

import itemstats


def _part(cat):
    part = ((cat or {}).get('craft') or {}).get('sockets')
    return part if isinstance(part, dict) else {}


def orb(cat):
    """Английское имя Сферы астромантии (craft.json → sockets.orb); None — в каталоге правила гнёзд нет."""
    name = _part(cat).get('orb')
    return name if isinstance(name, str) and name else None


def limit(cat, item):
    """Предел гнёзд предмета — сколько их бывает у его класса со сферой. 0 — сфера к классу не применяется, класс предмета
    не узнан или в каталоге правила нет."""
    table = _part(cat).get('max')
    n = table.get((item or {}).get('cls_id')) if isinstance(table, dict) else None
    return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else 0


def count(cat, item):
    """(гнёзд на предмете, из них пусто) — счёт craftdesk.Desk._sockets: строка гнёзд паспорта минус вставки по одной (две
    одинаковые руны игра пишет одной строкой — их две). Предмета или паспорта нет — (0, 0)."""
    if not item:
        return 0, 0
    total = (itemstats.passport(cat, item) or {}).get('sockets') or 0
    if not total:
        return 0, 0
    return total, max(0, total - len(itemstats.rune_parts(cat, item)))


def state(cat, item):
    """Гнёзда предмета разом: {limit — предел класса, sockets — гнёзд на предмете, empty — из них пусто, add — сколько можно
    добавить сферой (предел минус гнёзда, не меньше нуля; осквернённому — 0)}."""
    lim = limit(cat, item)
    total, empty = count(cat, item)
    add = 0 if not item or item.get('corrupted') else max(0, lim - total)
    return {'limit': lim, 'sockets': total, 'empty': empty, 'add': add}


def can_add(cat, item):
    """Сколько гнёзд можно добавить сферой: предел класса минус гнёзда предмета, не меньше нуля; осквернённому — 0."""
    return state(cat, item)['add']


def spent(cat, name, worn, out=None):
    """Не даст ли игра вставить name: «Ограничение: N» на героя (правило limit каталога) или одно на семью — «Древнее усиление» (family). worn —
    названия вставок, что уже стоят у героя ({название: сколько}), out — какая из них уйдёт."""
    part, have = _part(cat), dict(worn or {})
    if out in have:
        have[out] -= 1
    top, kin = (part.get('limit') or {}).get(name), (part.get('family') or {}).get(name)
    return bool(top) and (have.get(name) or 0) >= top or bool(kin) and any(n > 0 and (part.get('family') or {}).get(x) == kin for x, n in have.items())


def _head(text):
    """Название свойства в строке блока свойств («Гнезда» в «Гнезда: S S»)."""
    cut = itemstats.RE_COLON.split(text or '', maxsplit=1)
    return cut[0].strip() if len(cut) == 2 else None


def with_socket(cat, item):
    """Предмет с ещё одним гнездом — копия. Строка гнёзд — как её пишет игра на языке предмета: та же строка на одно гнездо
    длиннее («Гнезда: S» → «Гнезда: S S»), а нет её — новая строка «<слово>: S» сразу после строки требований (игра пишет
    гнёзда своей секцией за требованиями; разделитель — как у строки требований: у китайского и японского клиента
    двоеточие широкое). Предел не проверяется — это can_add. None — предмета нет или слова гнёзд нет в слое языка."""
    if not item:
        return None
    words = (((cat or {}).get('lang') or {}).get(item.get('lang')) or {}).get('words') or {}
    word = words.get('sockets')
    if not isinstance(word, str) or not word:
        return None
    new = copy.deepcopy(item)
    plain = new.get('plain')
    if not isinstance(plain, list):
        plain = new['plain'] = []
    for p in plain:
        if _head(p.get('text')) == word:
            marks = itemstats.RE_COLON.split(p['text'], maxsplit=1)[1].split()
            p['text'] = p['shape'] = p['text'].rstrip() + ' ' + (marks[-1] if marks else 'S')
            return new
    need = words.get('requires')
    at = next((i for i, p in enumerate(plain) if need and _head(p.get('text')) == need), None)
    sep = itemstats.RE_COLON.search(plain[at]['text']).group(0) if at is not None else ': '
    text = word + (sep if sep.strip() else ': ') + 'S'
    line = {'sec': plain[at].get('sec') if at is not None else None, 'text': text, 'shape': text, 'values': [], 'mark': None}
    plain.insert(at + 1 if at is not None else len(plain), line)
    return new
