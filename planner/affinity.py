# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Родство (affinity): бонусы самоцвета за надетые предметы со свойствами нужной метки.

«Дарует Lesser Elusion Affinity» — строка уникального «Наказа Бледного владыки (Pale Sovereign's Demand)». У родства есть метка
(«Уклонение») и бонусы по порядку: n-й открывают n надетых предметов, на которых есть свойство с этой меткой. Предмет считается один раз;
самоцветы, флаконы, обереги и камни умений — не надетые (справка игры: AffinityModifier, Equipped). О рунах и зачарованиях справка молчит:
они не в счёт — меньшее число, безопасная сторона; так же считает Path of Building.

  Виды, метки и числа — каталог, jewels.affinity (catalog/build.py, build_affinities); слова клиента — слой языка, affinity.
  Метки предмета называет подробная копия, в заголовке свойства; у простой (Ctrl+C) и у того, что собрал «Крафт», они — по самим
  свойствам (каталог: tags).

Самоцвет в гнезде (jewelradius.seated) держит открытое в поле around: opens — {строка самоцвета: [[свойство игры, число строки]]}; по нему
строку читают паспорт (itemstats.passport) и счёт урона (heroinput.item_stats). Path of Building бонусы знает сам: программа называет ему
метки предметов (pobcount.Speech.item)."""
import coins
import heroinput
import itemstats
import jewels

APART = ('rune', 'enchant')         # строки, чьи метки не в счёт
AWAY = itemstats.FLASK_CLASSES + (jewels.CLASS, coins.CLASS)     # чего игра надетым не считает


def _rule(cat):
    return ((cat or {}).get('jewels') or {}).get('affinity') or {}


def _said(cat, lang):
    """Строки самоцвета о родстве, какими их пишет клиент языка lang: {строка: английское название}. Раз на каталог и язык. Название, которого
    клиент не перевёл, он пишет по-английски."""
    memo = cat.setdefault('_affinity', {})
    if lang not in memo:
        rule, pack = _rule(cat), (cat.get('lang') or {}).get(lang) or {}
        names = (pack.get('affinity') or {}).get('names') or {}
        phrases = [x for gid in rule.get('lines') or () for x in (pack.get('stats') or {}).get(gid) or ()]
        memo[lang] = {phrase.replace('…', said): name for by in (names.get, lambda name: name) for phrase in phrases
                      for name in rule['kinds'] for said in (by(name),) if said}
    return memo[lang]


def named(cat, lang, text):
    """Английское название родства, о котором говорит строка text клиента языка lang; другая строка — None."""
    return _said(cat, lang).get(text)


def line_on(cat, said, text, lang):
    """Строка родства text клиента языка said — словами языка lang; другая строка — None."""
    name = named(cat, said, text)
    return next((line for line, one in _said(cat, lang).items() if one == name), None) if name else None


def tags(cat, item):
    """Метки свойств предмета, у которых есть родство: {метка}. У предмета, который игра надетым не считает, — пусто. Раз на предмет: «Крафт»
    меряет с одним надетым тысячи находок."""
    of = _rule(cat).get('tags')
    if not of or not item or item.get('cls_id') in AWAY:
        return frozenset()
    memo = cat.setdefault('_affinity_tags', {})
    was = memo.get(id(item))
    if was is None or was[0] is not item or was[1] is not item.get('mods'):
        if len(memo) > 5000:
            memo.clear()
        was = memo[id(item)] = (item, item.get('mods'), _tags(cat, item, of))
    return was[2]


def _tags(cat, item, of):
    words, out = (((cat.get('lang') or {}).get(item.get('lang')) or {}).get('affinity') or {}).get('tags') or {}, set()
    for m in item.get('mods') or ():
        if m.get('kind') in APART:
            continue
        if m.get('tags'):
            out.update(words[w] for w in m['tags'] if w in words)
        else:
            out.update(t for gid in heroinput.item_stats(cat, dict(item, mods=[m]), own=True)[0] for t in of.get(gid) or ())
    return frozenset(out)


def counts(cat, items, have=None, sign=1):
    """Сколько предметов items несут свойства каждой метки: {метка: сколько}; have — прибавить к таким (sign −1 — снять с них)."""
    out = dict(have or {})
    for item in items:
        for tag in tags(cat, item):
            out[tag] = out.get(tag, 0) + sign
    return out


def opened(cat, item, have):
    """Что дают строки родства самоцвета, когда у героя столько надетых предметов с метками (have: counts):
    {строка: [[свойство игры, число строки]]}. Строк родства нет — пусто."""
    kinds = _rule(cat).get('kinds')
    if not kinds or not jewels.is_jewel(item) or item.get('lang') not in (cat.get('lang') or {}):
        return {}
    said, out = _said(cat, item['lang']), {}
    for text in (x for m in item.get('mods') or () for x in m.get('lines') or ()):
        if text in said:
            kind = kinds[said[text]]
            out[text] = kind['gives'][:max(0, have.get(kind['tag'], 0))]
    return out
