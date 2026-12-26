# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Свойство, которое игра пишет не одной строкой. «Накладываемые поджоги распространяются ⏎ на других врагов, находящихся в
радиусе 1.5 м …» — одно свойство, а копия вещи отдаёт его двумя строками. До 22.12.2026 программа читала их порознь:
монета с таким свойством была не узнана (окно советовало её продать), вставка считалась двумя, строки шли «не в счёт».
Теперь строки собирает itemcopy.join_lines по фразам каталога (itemstats.broken).

Какие это свойства, знает каталог: проверки берут из него все, на всех языках клиента.
Запуск: python -m unittest planner.test_twolines"""
import copy
import json
import os
import sys
import types
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import coins  # noqa: E402
import craftcore  # noqa: E402
import craftplan  # noqa: E402
import gamedata  # noqa: E402
import herostats  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import modsref  # noqa: E402
import waystone  # noqa: E402

IGNITE = ('Накладываемые поджоги распространяются', 'на других врагов, находящихся в радиусе 1.5 м в течение 0.5 секунды')
# два сообщения в одном описании, и первое (где язык пишет его так же) — целая фраза другого свойства: редкость идёт в счёт,
# строки остаются двумя
RARITY = ('unique_body_armour_item_rarity_only_+%', 'unique_gloves_item_rarity_only_+%')
FOUND = {'base_item_found_rarity_+%', 'item_found_rarity_+%'}
WAYS = ('под заголовком', 'пометка на каждой строке', 'пометка в конце', 'простая копия')
_CAT = []


def catalogue():
    if not _CAT:
        _CAT.append(gamedata.load(Path(HERE).parent / 'catalog' / 'data'))
    return _CAT[0]


def mod(kind, rows, **more):
    return dict({'kind': kind, 'gen': None, 'name': None, 'tier': None, 'tags': [], 'lines': [r['text'] for r in rows],
                 'shapes': [r['shape'] for r in rows], 'values': [r['values'] for r in rows],
                 'ranges': [r['ranges'] for r in rows]}, **more)


def copied(lang, lines, way=WAYS[0], **more):
    """Предмет, каким его отдаёт разбор копии (itemcopy.parse), со свойством из строк lines."""
    rows = [itemcopy.stat_line(x) for x in lines]
    loose = [{'sec': 3, 'text': r['text'], 'shape': r['shape'], 'values': r['values'], 'mark': None} for r in rows]
    mods, plain = {WAYS[0]: ([mod('unique', rows)], []), WAYS[1]: ([mod('rune', [r]) for r in rows], []),
                   WAYS[2]: ([mod('rune', rows[-1:])], loose[:-1]), WAYS[3]: ([], loose)}[way]
    return dict({'lang': lang, 'cls': 'X', 'rarity': 'rare', 'name': 'X', 'base': 'X', 'ilvl': 80, 'mods': mods, 'plain': plain}, **more)


def rows_of(item):
    """Все строки свойств предмета: [(форма, числа)]."""
    return [x for m in item['mods'] for x in zip(m['shapes'], m['values'])] + [(p['shape'], p['values']) for p in item['plain']]


class TwoLinesTest(unittest.TestCase):
    def setUp(self):
        self.cat = catalogue()
        if not self.cat:
            self.skipTest('нет каталога данных игры')

    def phrases(self, langs=None):
        """Все фразы игры с переносом: (язык, ключ, фраза)."""
        for lang in langs or self.cat['lang']:
            for key, shapes in self.cat['lang'][lang]['stats'].items():
                for phrase in shapes:
                    if '\n' in phrase:
                        yield lang, key, phrase

    def test_every_phrase_is_one_property(self):
        """Каждая такая фраза на каждом языке, как бы игра её ни отдала, — одно свойство с его числами; второй раз — то же
        самое (запись надетого узнаётся заново при каждом открытии забега)."""
        bad, seen, apart = [], 0, 0
        for lang, key, phrase in self.phrases():
            said, nums = phrase, []
            while '#' in said:
                nums.append(float(61 + len(nums)))
                said = said.replace('#', '%g' % nums[-1], 1)
            for way in WAYS:
                item = itemcopy.identify(self.cat, copied(lang, said.split('\n'), way))
                rows = rows_of(item)
                read = [itemstats.read_line(self.cat, lang, *x) for x in rows]
                got = read[0]
                seen += 1
                if key in RARITY and FOUND & {k for k, _told in itemstats.fitting(self.cat, lang, phrase.split('\n')[0], ())[0]}:
                    apart += 1
                    if len(rows) != 2 or not FOUND & {x[0] for x in read if x}:
                        bad.append((lang, way, key, rows))
                    continue
                same = {k for k, _sign in itemstats.line_index(self.cat, lang)[itemstats.norm(phrase)]}
                again = itemcopy.identify(self.cat, copy.deepcopy(item))
                if len(rows) != 1 or rows[0][1] != nums or not got or got[0] not in same or again != item \
                        or way != WAYS[3] and (len(item['mods']) != 1 or item['plain']):
                    bad.append((lang, way, key, rows))
        self.assertEqual(bad[:5], [], '%d из %d' % (len(bad), seen))
        self.assertGreater(seen, 3000)
        self.assertGreater(apart, 0)

    def test_every_coin_is_known(self):
        """Монета Просперо с любым суффиксом на любом языке узнана: семейство — его (окно судит её по свойствам плана)."""
        names = [n for n in self.cat['mods'] if coins.family(self.cat, n)]
        if not names:
            self.skipTest('в каталоге нет монет Просперо')
        base = next(b for b in self.cat['bases'].values() if b['class'] == coins.CLASS)
        bad, long = [], {}
        for lang, pack in self.cat['lang'].items():
            for name in names:
                fam = self.cat['mods'][name]
                nums = {s: v[1] for s, v in zip(fam['stats'], fam['mods'][0]['vals'])}
                texts = [itemstats.write_line(self.cat, key, [nums.get(s) for s in key.split()], lang) for key in fam.get('lines') or ()]
                if not texts or not all(texts):
                    continue
                lines = '\n'.join(t[0] for t in texts).split('\n')
                long[lang] = long.get(lang, 0) + (len(lines) > len(texts))
                item = copied(lang, lines, base=(pack.get('bases') or {}).get(base['name']) or base['name'])
                item['mods'][0].update(kind='explicit', gen=fam['gen'])
                itemcopy.identify(self.cat, item)
                got = self.cat['mods'].get(item['mods'][0]['fam']) or {}
                if len(item['mods'][0]['lines']) != len(texts) or (len(lines) > len(texts) and got.get('lines') != fam['lines']):
                    bad.append((lang, name, lines, item['mods'][0]['fam']))
        self.assertEqual(bad[:5], [], len(bad))
        self.assertTrue(all(long.get(lang) for lang in self.cat['lang']), long)

    def test_a_worn_item_of_the_older_program_is_the_same_item(self):
        """Запись надетого от прежней программы (строки порознь — так кольцо лежит в забеге автора 12.12.2026) и новая копия
        того же кольца — один предмет, и свойство на нём одно."""
        text = '\n'.join(['Класс предмета: Кольца', 'Редкость: Уникальный', 'Чёрное пламя', 'Кольцо с рубином', '--------',
                          'Требуется: Уровень 8', '--------', 'Уровень предмета: 12', '--------', '{ Уникальное свойство — Урон }',
                          '26(20-30)% увеличение урона от огня', '{ Уникальное свойство }', *IGNITE, '--------',
                          'Бойся огня, что распространяется как чума.', ''])
        fresh, old = itemcopy.parse(text), itemcopy.parse(text)
        self.assertEqual(old['mods'][1]['lines'], list(IGNITE))      # так её записала прежняя программа
        old = json.loads(json.dumps(old, ensure_ascii=False))
        self.assertTrue(itemcopy.same_item(old, fresh))
        for item in (old, fresh):
            itemcopy.identify(self.cat, item)
        self.assertTrue(itemcopy.same_item(old, fresh))
        self.assertEqual(herostats.signature(old), herostats.signature(fresh))
        self.assertEqual([len(m['lines']) for m in fresh['mods']], [1, 1])
        self.assertEqual(fresh['mods'][1]['lines'], ['\n'.join(IGNITE)])
        self.assertEqual((fresh['mods'][1]['shapes'], fresh['mods'][1]['values']), (['\n'.join(IGNITE)], [[]]))
        self.assertEqual([p['text'] for p in fresh['plain']], ['Требуется: Уровень 8', 'Бойся огня, что распространяется как чума.'])
        # запись, где строки уже собраны, прочтена ещё раз — те же строки
        self.assertEqual(itemcopy.identify(self.cat, copy.deepcopy(fresh)), fresh)
        # «не в счёт» — одна строка, а не две
        off = [x['text'] for x in itemstats.passport(self.cat, fresh)['otherLines'] if 'поджог' in x['text'] or 'врагов' in x['text']]
        self.assertEqual(off, ['\n'.join(IGNITE)])

    def test_lines_of_two_properties_stay_two(self):
        """Соединяются только соседние строки одного места, которые вместе — фраза игры."""
        def lines(*rows, **more):
            item = copied('ru', rows, **more)
            itemcopy.join_lines(self.cat, item)
            return [ln for m in item['mods'] for ln in m['lines']] + [p['text'] for p in item['plain']]
        one, two = IGNITE
        for rows in (['17% повышение брони', '+12 к максимуму здоровья'], [one], [two], [two, one], [one, two.replace('врагов', 'союзников')],
                     [one, '+12 к силе', two]):
            for way in WAYS:
                if len(rows) < 3 or way != WAYS[2]:     # пометка в конце: где стояла строка без неё, разбор не хранит
                    self.assertEqual(sorted(lines(*rows, way=way)), sorted(rows), way)
        # разные места: секции простой копии, руна рядом с собственным свойством
        item = copied('ru', IGNITE, WAYS[3])
        item['plain'][1]['sec'] = 4
        itemcopy.join_lines(self.cat, item)
        self.assertEqual(len(item['plain']), 2)
        item = copied('ru', IGNITE, WAYS[1])
        item['mods'][0]['kind'] = 'implicit'
        itemcopy.join_lines(self.cat, item)
        self.assertEqual(len(item['mods']), 2)
        # три строки: лишняя остаётся сама по себе, с какой бы стороны ни стояла
        self.assertEqual(lines(one, two, '+12 к силе'), ['\n'.join(IGNITE), '+12 к силе'])
        self.assertEqual(lines('+12 к силе', one, two), ['+12 к силе', '\n'.join(IGNITE)])

    def test_a_crooked_record_is_left_alone(self):
        """Кривая запись надетого (файл забега правили руками) сборку строк не роняет."""
        one, two = IGNITE
        for mods, plain in (([{'kind': 'rune'}, {'kind': 'rune', 'lines': ['a'], 'shapes': ['a', 'b'], 'values': [[]], 'ranges': [[]]}, None,
                              {'kind': 'unique', 'lines': [one, two], 'shapes': [one, two], 'values': [None, [1.5, 0.5]], 'ranges': [[], []]},
                              {'kind': 'unique', 'lines': [one, None], 'shapes': [one, two], 'values': [[], []], 'ranges': [[], []]}],
                             [None, {'text': 5}, {'text': one, 'shape': one}, {'text': two, 'shape': two, 'values': 7}, {'text': 'b', 'shape': None}]),
                            (None, None)):
            item = {'lang': 'ru', 'mods': mods, 'plain': plain}
            was = copy.deepcopy(item)
            itemcopy.join_lines(self.cat, item)
            self.assertEqual(item, was)

    def test_an_insert_of_two_lines_is_one_insert(self):
        """Вставка, чьё свойство игра пишет двумя строками, занимает одно гнездо: до 22.12.2026 строк было две — и вставок
        выходило две, свободного гнезда «Крафт» не видел."""
        cat, seen = self.cat, 0
        for lang in ('ru', 'en'):
            for aid, a in cat['augments'].items():
                for where, body in (a.get('on') or {}).items():
                    keys = body.get('lines') or ()
                    base = next((b for b in cat['bases'].values() if b['class'] == where and gamedata.augment_fits(
                        where, b['class'], tuple(b.get('tags') or ()), a.get('on'))), None)
                    said = itemstats.write_line(cat, keys[0], body['vals'], lang, own=True) \
                        if len(keys) == 1 and body.get('vals') and base else None
                    if not said or '\n' not in said[0]:
                        continue
                    for way in WAYS[1:3]:
                        item = copied(lang, said[0].split('\n'), way, base=cat['lang'][lang]['bases'].get(base['name']) or base['name'])
                        item['plain'].insert(0, {'sec': 0, 'text': '%s: S S' % cat['lang'][lang]['words']['sockets'], 'shape': '',
                                                 'values': [], 'mark': None})
                        parts = itemstats.rune_parts(cat, itemcopy.identify(cat, item))
                        self.assertEqual([p['name'] for p in parts], [a['name']], (lang, aid, where, way))
                        seen += 1
        self.assertGreater(seen, 4)

    def test_the_white_base_of_the_craft_desk(self):
        """Белая база «Крафта» с собственным свойством в две строки (кинжалы): свойство одно, с его числом."""
        cat = self.cat
        desk = types.SimpleNamespace(cat=cat, game=modsref.game_of(cat, 'ru'), rule=craftplan.rules(cat))
        long = {i: r for i, r in cat['implicits'].items() if any('\n' in x for k in r.get('lines') or () for x in
                                                                 cat['lang']['ru']['stats'].get(k) or ())}
        names = [b['name'] for b in cat['bases'].values() if set(b.get('implicits') or ()) & set(long)]
        if not names:
            self.skipTest('баз с таким собственным свойством в игре нет')
        for name in names:
            white = craftcore.Core.white(desk, name, 80)
            own = [m for m in white['mods'] if m['kind'] == 'implicit']
            self.assertEqual([len(m['lines']) for m in own], [1], name)
            got = itemstats.read_line(cat, 'ru', own[0]['shapes'][0], own[0]['values'][0])
            rec = next(long[i] for i in desk.game.base(name)['implicits'] if i in long)
            # у записи бывает и скрытое число (доля урона от огня у капкана): число строки — у её стата, у фразы без числа его нет
            vals = dict(zip(rec['stats'], rec['vals']))
            self.assertEqual((got[0], got[1]), (rec['lines'][0], [min(vals[s]) if own[0]['values'][0] else None
                                                                  for s in rec['lines'][0].split()]), name)

    def test_the_other_readers_of_a_copy(self):
        """Самоцвет, очернённое свойство фокуса и свойство путевого камня: каждое в две строки хоть на одном языке клиента."""
        cat, seen = self.cat, {'самоцвет': 0, 'очернённое': 0, 'путевой камень': 0}

        def lines(lang, key, nums):
            said = itemstats.write_line(cat, key, nums, lang)
            return said[0].split('\n') if said and '\n' in said[0] else None
        for lang, pack in cat['lang'].items():
            named = lambda en: (pack.get('bases') or {}).get(en) or en      # noqa: E731
            for row in (cat.get('jewels') or {}).get('crafted') or ():
                got = lines(lang, row['lines'][0], [x[1] for x in row['st']]) if len(row['lines']) == 1 else None
                if got:
                    item = copied(lang, got, base=named(row['base']))
                    item['mods'][0].update(kind='explicit', gen='prefix' if row['side'] == 'P' else 'suffix', how='crafted')
                    self.assertEqual(itemcopy.identify(cat, item)['mods'][0].get('mod'), row['id'], (lang, got))
                    seen['самоцвет'] += 1
            for cls, page in ((cat.get('craft') or {}).get('pages') or {}).items():
                for row in page.get('desecrated') or () if isinstance(page, dict) else ():
                    got = lines(lang, row['lines'][0], [x[2] for x in row['st']]) if len(row.get('lines') or ()) == 1 else None
                    base = next((b for b in cat['bases'].values() if got
                                 and craftplan.class_page(cat, craftplan.base_named(cat, b['name'])) is page), None)
                    if base:
                        item = copied(lang, got, base=named(base['name']))
                        item['mods'][0].update(kind='explicit', gen='prefix' if row['side'] == 'P' else 'suffix', how='desecrated')
                        read = craftplan.copied_item(cat, itemcopy.identify(cat, item))
                        self.assertEqual([m['id'] for m in read['mods']], [row['id']], (lang, cls, got))
                        seen['очернённое'] += 1
            for fam, rec in ((cat.get('waystones') or {}).get('mods') or {}).items():
                for key in rec.get('lines') or ():
                    got = lines(lang, key, [30.0] * len(key.split()))
                    if got:
                        tier = next(iter(cat['waystones']['tiers'].values()))
                        item = copied(lang, got, base=named(tier['name']), cls=next(w for w, c in pack['classes'].items() if c == 'Map'))
                        item['mods'][0].update(kind='explicit', gen='suffix')
                        stone = waystone.read(cat, itemcopy.identify(cat, item))
                        self.assertEqual([(m['fam'], m['value']) for m in stone['mods']], [(fam, 30.0)], (lang, got))
                        seen['путевой камень'] += 1
        self.assertTrue(all(seen.values()), seen)

    def test_a_mark_is_a_word_of_the_game(self):
        """Скобка в конце строки — пометка, только если это слово игры: у французского «Repoussé(e)» и португальского «(exceto
        para corrida)» скобка — часть самого свойства."""
        for text, mark in (('+36% к сопротивлению холоду (rune)', 'rune'), ('+36% к сопротивлению холоду (added rune)', 'added rune'),
                           ('Allocates Cooked (enchant)', 'enchant'), ('Броня: 358 (augmented)', 'augmented')):
            self.assertEqual((itemcopy.stat_line(text)['mark'], itemcopy.stat_line(text)['text']), (mark, text[:text.index(' (')]))
        for text in ('Vous ne pouvez pas être Repoussé(e)', 'Não aplica outros modificadores de velocidade de movimento (exceto para corrida)'):
            self.assertEqual((itemcopy.stat_line(text)['mark'], itemcopy.stat_line(text)['text']), (None, text))
        for lang, pack in self.cat['lang'].items():
            for key, shapes in pack['stats'].items():
                for ln in (x for sh in shapes for x in sh.split('\n')):
                    self.assertIsNone(itemcopy.stat_line(ln.replace('#', '7'))['mark'], (lang, key, ln))


if __name__ == '__main__':
    unittest.main()
