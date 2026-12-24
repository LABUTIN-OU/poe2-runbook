# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""F2 на любом клиенте игры: каждый ресурс, база, уникальный предмет и путевой камень каталога узнан на каждом языке — собой, а не
другой вещью с похожим названием. Копии пишет itemtext — словами самого клиента, списков отдельных слов здесь нет: новые данные
игры проверяются тем же тестом.

Запуск: python -m unittest planner.test_clients
"""
import copy
import gzip
import json
import os
import re
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import basepick  # noqa: E402
import gamedata  # noqa: E402
import invest  # noqa: E402
import itemcopy  # noqa: E402
import slotwear  # noqa: E402
import waystone  # noqa: E402
from itemtext import SEP, Client  # noqa: E402

CATALOG = Path(HERE).parent / 'catalog'
# как игра складывает имя волшебного предмета (строки MagicNamePrefix, MagicNameSuffix, MagicNamePrefixSuffix): слова свойств — до
# названия, после него и с обеих сторон; китайский клиент ставит их к названию вплотную, и слово, что оставил английским, тоже ({2})
AROUND = ('{1} {0}', '{0} {1}', '{1} {0} {1}')
GLUED = {'zh-Hant': ('{1}{0}', '{0} {1}', '{1}{1}{0}', '{2}{0}', '{1}{2}{0}')}


class ClientsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (CATALOG / 'data' / 'current.txt').is_file():
            raise unittest.SkipTest('каталог данных игры не собран')
        cls.cat = gamedata.load(CATALOG / 'data')
        itemcopy.use_catalog(cls.cat)
        cls.clients = [Client(cls.cat, lang) for lang in cls.cat['lang']]
        cls.known = invest._known(cls.cat)
        cls.gear = {b['class'] for b in cls.cat['bases'].values()}

    def setUp(self):
        self.bad, self.seen = [], 0

    def read(self, text):
        return itemcopy.identify(self.cat, itemcopy.parse(text))

    def same(self, got, want, *what):
        """Сверка одной вещи: промах — в общий список, чтобы увидеть все сразу."""
        self.seen += 1
        if got != want:
            self.bad.append((*what, 'вышло', got, 'надо', want))

    def told(self, least):
        self.assertGreater(self.seen, least)
        self.assertEqual(self.bad[:12], [], 'промахов %d из %d' % (len(self.bad), self.seen))

    def word(self, client):
        """Слово клиента, каким он пишет свойства: своей письменности."""
        return client.rarities['magic']

    def names(self, client, name):
        """Имена волшебного предмета, у которого название базы — name."""
        return [t.replace('{0}', name).replace('{1}', self.word(client)).replace('{2}', 'Qq') for t in GLUED.get(client.lang, AROUND)]

    def resources(self):
        """[(класс, английское название)] — ресурсы: чьё действие программа знает, чей рисунок держит, знамения и неогранённые камни."""
        packs = [(gamedata.names_pack(self.cat, c.lang) or {}).get('names') or {} for c in self.clients]
        every = set(self.known).union(*packs)
        uncut = {en: cls for word, cls in (('Skill', 'UncutSkillGemStackable'), ('Support', 'UncutSupportGemStackable'),
                                           ('Spirit', 'UncutReservationGemStackable'))
                 for en in every if re.match(r'Uncut %s Gem \(Level \d+\)$' % word, en)}
        self.assertTrue(uncut)
        omens = {en for en in every if en.startswith('Omen of ')}
        rest = set(self.cat['craft']['icons']) - omens - set(uncut) - set(self.known)
        return ([('SoulCore' if kind == 'rune' else 'StackableCurrency', en) for en, (kind, _arg) in sorted(self.known.items())]
                + [('StackableCurrency', en) for en in sorted(rest)] + [('Omen', en) for en in sorted(omens)]
                + [(cls, en) for en, cls in sorted(uncut.items())])

    def test_every_resource(self):
        """Ресурс — он сам, каким бы словом его ни звал клиент: переводом, по-английски или словом, в котором стоит чужое название
        («Geringere Essenz …» — не кольцо). Знает программа его действие — знает и на этом клиенте."""
        rows = self.resources()
        for client in self.clients:
            for cls, en in rows:
                item = self.read(client.thing(cls, en))
                got = invest.read(self.cat, item) or {}
                level = re.search(r'\(Level (\d+)\)', en)
                want = 'uncut' if level else self.known.get(en, ('other',))[0]
                self.same((item['cls_id'], item.get('base_en'), got.get('en'), got.get('kind'), got.get('level')),
                          (cls, None, en, want, int(level.group(1)) if level else None), client.lang, client.name(en))
        self.told(1000)

    def test_one_name_of_several_resources(self):
        """Одним словом клиент зовёт два ресурса, а строк действия в копии нет — программа не выбирает: называет оба."""
        for client in self.clients:
            by = {}
            for en in self.known:
                by.setdefault(client.name(en), []).append(en)
            for local, ens in by.items():
                for en in ens if len(ens) > 1 else ():
                    text = client.thing('SoulCore', en)
                    self.same(invest.read(self.cat, self.read(text))['en'], en, client.lang, local)
                    blind = invest.read(self.cat, self.read(SEP.join(text.split(SEP)[:2]) + '\n'))
                    self.same((blind['en'], blind['kind'], sorted(blind['both'])), (None, 'other', sorted(ens)), client.lang, local)
        if not self.seen:
            self.skipTest('таких названий в каталоге нет')
        self.told(0)

    def test_every_waystone(self):
        """Путевой камень каждого тира: белый, волшебный (слова свойств вокруг названия) и редкий — тир тот самый."""
        for client in self.clients:
            for tier in self.cat['waystones']['tiers']:
                name = client.name(self.cat['waystones']['tiers'][tier]['name'])
                texts = [client.stone(tier, rarity='normal'), client.stone(tier)]
                texts += [client.stone(tier, rarity='magic', name=x) for x in self.names(client, '{0}')]
                for text in texts:
                    item = self.read(text)
                    self.same((waystone.tier_of(self.cat, item), item.get('base_en')), (int(tier), None), client.lang, item['base'])
                # названия каталог не знает — тир говорит число в скобках, где бы ни стояло слово клиента
                self.same(basepick.RE_STEP.findall(name), [tier], client.lang, name)
        self.told(100)

    def test_every_unique(self):
        """Уникальный предмет — он сам и на своей базе. У нескольких базы в каталоге нет: их узнают по имени."""
        for client in self.clients:
            local = {en: x for x, ens in (client.pack.get('uniques') or {}).items() for en in ([ens] if isinstance(ens, str) else ens)}
            for en, u in self.cat['uniques'].items():
                base = basepick.named(self.cat, u['bases'][0]) if u.get('bases') else None
                if base is None:
                    found = gamedata.find_unique(self.cat, client.lang, local.get(en, en))
                    self.same(found and found[0], en, client.lang, local.get(en))
                    continue
                item = self.read(client.unique(en))
                found = gamedata.find_unique(self.cat, client.lang, item['name'], item.get('base_en'))
                self.same((item['cls_id'], item.get('base_en'), found and found[0]), (base['class'], base['name'], en), client.lang, item['name'])
        self.told(1000)

    def base(self, client, cls, rarity, name, bases, mods=''):
        """Копия с названием name — одна из баз bases класса cls. mods — строки свойств."""
        item = self.read('\n'.join(client.head(cls, rarity) + [name]) + mods + '\n')
        self.same((item['cls_id'], item.get('base_en') in {b['name'] for b in bases}), (cls, True),
                  client.lang, rarity, name, item.get('base_en'))
        return item

    def magic(self, client, cls, called, local, name, word=None):
        """Волшебный предмет с именем name — база класса cls, которую клиент зовёт local. word — слово свойства, как его называет
        подробная копия. И целям плана он отвечает так же, как белый той же базы: цель названа базой, чьё название стоит в его
        имени, — парой «Местное (English)» или одним местным. called — названия баз класса (self.called)."""
        mods = '%s{ %s }\nZz 5' % (SEP, client.say['prefix'].replace('{0}', word)) if word else ''
        item = self.base(client, cls, 'magic', name, called[local.lower()][1], mods)
        white = {'rarity': 'normal', 'base': local, 'base_en': item.get('base_en'), 'cls_id': cls}
        for low, (other, bases) in called.items():
            for title in (gamedata.pair(other, bases[0]['name']), other) if low in basepick.spaced(name).lower() else ():
                goal = {'slot': 'x', 'title': title}
                self.same(slotwear.fits(goal, item), slotwear.fits(goal, white), client.lang, name, 'цель', title)

    def called(self, client):
        """{класс: {название строчными: (название, [базы])}} — каждым из названий, какими базу зовёт клиент."""
        by = {}
        for b in self.cat['bases'].values():
            for local in basepick.names(client.pack, b['name']) if b['class'] in client.classes else ():
                local = basepick.spaced(local)
                by.setdefault(b['class'], {}).setdefault(local.lower(), (local, []))[1].append(b)
        return by

    def test_every_base_inside_a_name(self):
        """База — та самая и в имени волшебного предмета (белый предмет каждой базы — test_basepick), каким бы из своих названий
        её ни звал клиент. Общее название не в счёт: по имени таких баз не различить."""
        for client in self.clients:
            for cls, called in self.called(client).items():
                for n, (local, _bases) in enumerate(called.values()):
                    names = self.names(client, local)
                    self.magic(client, cls, called, local, names[n % len(names)])
        self.told(1000)

    def test_a_word_that_makes_another_name(self):
        """Слово свойства вместе с базой складывается в название другой базы того же класса: «Рыцарский Доспех героя» — Доспех героя,
        а не Рыцарский доспех. Подробная копия называет слово сама, и база — та самая, даже когда имена совпали буква в букву. Простая
        (Ctrl+C) о нём молчит: там базу выдают буквы — если чужое название не стоит в имени буква в букву."""
        for client in self.clients:
            gap = '' if client.lang in GLUED else ' '
            for cls, called in self.called(client).items():
                for n, (other, (spelt, _bases)) in enumerate(called.items()):
                    for at in [i for i, x in enumerate(spelt) if i and gap in ('', x)]:
                        a, z = spelt[:at], spelt[at:].strip()
                        fits = [(a, a + gap + x, x) for low, (x, _b) in called.items() if low.startswith(z.lower())]
                        fits += [(z, x + ' ' + z, x) for low, (x, _b) in called.items() if low.endswith(a.lower())]
                        fits = [f for f in fits if basepick.whole(f[1].lower(), other)]
                        # баз к слову много: по одной на каждое название, по кругу
                        for word, name, local in fits[n % len(fits):][:1] if fits else ():
                            self.magic(client, cls, called, local, name, word)
                            if max((x for x, _b in called.values() if basepick.whole(name, x)), key=len) == local:
                                self.magic(client, cls, called, local, name)
        self.told(1000)

    def test_a_thing_of_another_class_is_not_gear(self):
        """Камень умения «Кольцо льда» — не кольцо, «Pestbringer» — тоже: вещь класса, у которого баз нет, базой не названа."""
        for client in self.clients:
            for n, local in enumerate(client.pack['gems'].values()):
                cls = ('Active Skill Gem', 'Support Skill Gem')[n % 2]
                item = self.read('\n'.join(client.head(cls, 'currency') + [local]) + '\n')
                self.same((item['cls_id'], item.get('base_en')), (cls, None), client.lang, local)
        self.told(1000)

    def test_every_item_of_the_game(self):
        """Таблица предметов самой игры (в выгрузке для открытого репозитория её нет): класс каждого — тот, что стоит в копии, а
        база, ресурс и путевой камень — те, чьё имя в этой строке таблицы."""
        folder = CATALOG / 'sources' / self.cat['version'] / 'dat'
        if not (folder / 'BaseItemTypes.json.gz').is_file():
            self.skipTest('таблиц игры этой версии нет')
        sys.path.insert(0, str(CATALOG))
        try:
            import build
        finally:
            sys.path.remove(str(CATALOG))
        items, classes = (json.loads(gzip.decompress((folder / (t + '.json.gz')).read_bytes()).decode('utf-8'))['columns']
                          for t in ('BaseItemTypes', 'ItemClasses'))
        ours = {build.base_key(rid): b for rid, b in self.cat['bases'].items()}
        tiers = {t['name']: int(n) for n, t in self.cat['waystones']['tiers'].items()}
        for client in self.clients:
            things, bases = set(), {}
            for rid, cid, said, en in zip(items['Id'], items['ItemClass'], items['Name'][client.lang], items['Name']['en']):
                cls, name = classes['Id'][cid] if isinstance(cid, int) else None, build.plain_name(said)
                if name and cls in client.classes and cls not in self.gear:
                    en = build.plain_link(build.plain_name(en))
                    things.add((cls, build.plain_link(name), en if en in self.known or en in tiers else ''))
                elif name and build.base_key(rid) in ours:
                    for x in {name, build.possessive_name(said) or name}:       # имя в «… Yüzüğü» — у турецкого клиента
                        bases.setdefault((cls, x), []).append(ours[build.base_key(rid)])
            for cls, name, en in sorted(things):
                item = self.read('\n'.join(client.head(cls, 'normal') + [name]) + '\n')
                self.same((item['cls_id'], item.get('base_en')), (cls, None), client.lang, name)
                if en in tiers:
                    self.same(waystone.tier_of(self.cat, item), tiers[en], client.lang, name)
                elif en:
                    got = invest.read(self.cat, item) or {}
                    self.same(en in (got.get('en'), *(got.get('both') or ())), True, client.lang, name, en)
            for (cls, name), recs in sorted(bases.items(), key=lambda x: x[0]):
                self.base(client, cls, 'normal', name, recs)
        self.told(1000)


class WholeNameTest(unittest.TestCase):
    """Название целиком: где кончается слово, решает письменность, а не язык."""

    def test_a_piece_of_another_word_is_not_a_name(self):
        for text, name, want in (('geringere essenz des körpers', 'ring', False), ('orb of scouring', 'ring', False), ('ring', 'ring', True),
                                 ('sanguine iron ring of the ox', 'iron ring', True), ('verlobungsring', 'ring', False),
                                 ('messer (hochwertig)', 'messer', True), ('кольцо льда', 'кольцо', True), ('yoltaşı (kademe 4)', 'olta', False),
                                 ('ring ringer', 'ring', True), ('ringer ring', 'ring', True), ('ring2', 'ring', False),
                                 ('wegstein (level 1)', 'wegstein (level 1)', True), ('wegstein (level 10)', 'wegstein (level 1)', False),
                                 ('ไม้พลองที่', 'ไม้พลอง', False), ('nin\u0303o', 'nin', False), ('健壯之戒指', '戒指', True),
                                 ('of blood戒指', '戒指', True), ('戒指2', '戒指', True), ('', 'ring', False), ('ring', '', False)):
            self.assertEqual(basepick.whole(text, name), want, (text, name))

    def test_spaces_of_the_client(self):
        """Клиент пишет и двойной пробел, и неразрывный — каталог хранит простой: база и ресурс узнаются."""
        self.assertEqual(basepick.spaced('  Pürüzlü  Uzun\u00a0Kılıç '), 'Pürüzlü Uzun Kılıç')
        cat = {'bases': {'a': {'name': 'Long Sword', 'class': 'Sword'}, 'b': {'name': 'Rugged Long Sword', 'class': 'Sword'}},
               'lang': {'tr': {'bases': {'Long Sword': 'Uzun Kılıç', 'Rugged Long Sword': 'Pürüzlü Uzun Kılıç'}, 'classes': {'Kılıçlar': 'Sword'}}}}
        for text in ('Pürüzlü  Uzun Kılıç', 'Ağır Pürüzlü\u00a0Uzun Kılıç'):
            self.assertEqual([b['name'] for b in basepick.called(cat, 'tr', text, 'Sword')], ['Rugged Long Sword'])

    def test_other_name_of_a_base(self):
        """Записи одной базы игра назвала по-разному: слой языка держит имя падающей и имена остальных (basesOther) — база узнаётся по
        каждому. База, что на этом клиенте осталась английской, другим словом не зовётся: так зовут другую вещь."""
        cat = {'bases': {'a': {'name': 'Shrine Sceptre', 'class': 'Sceptre'}, 'c': {'name': 'Shrine Sceptre', 'class': 'Sceptre'},
                         'b': {'name': 'Ring', 'class': 'Ring'}},
               'lang': {'ru': {'bases': {'Shrine Sceptre': 'Храмовый скипетр', 'Ring': 'Ring'},
                               'basesOther': {'Shrine Sceptre': {'Скипетр святыни': ['c'], 'Скипетра святыни': []}}}}}
        for name, want in (('Храмовый скипетр', ['Shrine Sceptre'] * 2), ('Крепкий Скипетр святыни', ['Shrine Sceptre'] * 2),
                           ('Крепость Скипетра святыни', ['Shrine Sceptre'] * 2), ('Ring', ['Ring']), ('Кольцо', [])):
            self.assertEqual([b['name'] for b in basepick.called(cat, 'ru', name)], want, name)
        # название без слов свойств — то из имён, что стоит в строке; стоят два — порядок тот же, что у базы; ни одного — имя записи
        magic = lambda name, *words: {'lang': 'ru', 'rarity': 'magic', 'base': name, 'mods': [{'gen': 'prefix', 'name': x} for x in words]}
        for item, want in ((magic('Крепкий Скипетр святыни'), ['Скипетр святыни'] * 2), (magic('Крепкий Храмовый скипетр'), ['Храмовый скипетр'] * 2),
                           (magic('Храмовый скипетр святыни', 'Храмовый'), ['Скипетр святыни'] * 2),
                           (magic('Храмовый скипетр святыни', 'святыни'), ['Храмовый скипетр'] * 2),
                           (magic('Храмовый Скипетр святыни'), ['Скипетр святыни'] * 2), (magic('Храмовый скипетр святыни'), ['Храмовый скипетр'] * 2),
                           (magic('Крепость Скипетра святыни'), ['Храмовый скипетр', 'Скипетр святыни'])):
            self.assertEqual([basepick.name_in(cat, item, cat['bases'][x]) for x in 'ac'], want, item['base'])

    def test_words_of_the_properties_are_not_the_name(self):
        """Из названий в строке верное — то, кроме которого в ней ровно слова свойств, где бы их ни ставил клиент; слова неизвестны
        или с ними не сошлось — то, что стоит буква в букву; и такого нет — самое длинное."""
        cat = {'bases': {'a': {'name': 'Garment', 'class': 'Body Armour'}, 'b': {'name': 'Ironclad Vestments', 'class': 'Body Armour'}},
               'lang': {'ru': {'bases': {'Garment': 'Доспех героя', 'Ironclad Vestments': 'Рыцарский доспех'}},
                        'de': {'bases': {'Garment': 'Gewand', 'Ironclad Vestments': 'Gepanzertes Gewand'}},
                        'zh-Hant': {'bases': {'Garment': '戒指', 'Ironclad Vestments': '健壯戒指'}}}}
        short, long = 'Garment', 'Ironclad Vestments'
        for lang, name, words, want in (
                ('ru', 'Рыцарский Доспех героя', ['Рыцарский'], short), ('ru', 'Рыцарский Доспех героя', None, short),
                ('ru', 'рыцарский доспех героя', None, long), ('ru', 'рыцарский доспех героя', ['Рыцарский'], short),
                ('ru', 'Доспех героя кита Рыцарский', ['Рыцарский ', 'кита'], short), ('ru', 'Рыцарский доспех кита', ['кита'], long),
                ('de', 'Gepanzertes Gewand', ['Gepanzertes'], short), ('de', 'Gepanzertes Gewand', None, long),
                ('de', 'Gepanzertes Gewand', [], long), ('de', 'Gepanzertes Gepanzertes Gewand', ['Gepanzertes'], long),
                ('de', 'gepanzertes Gewand', [], long), ('de', 'gepanzertes Gewand', None, short),
                ('de', 'Gepanzertes Gewand des Wals', ['des\u00a0Wals', 'Gepanzertes'], short),
                ('de', 'Gepanzertes Gewand des Wals', ['des Walfischs', 'Gepanzerter'], long),
                ('zh-Hant', '健壯戒指', ['健壯'], short), ('zh-Hant', '健壯戒指', None, long)):
            self.assertEqual([b['name'] for b in basepick.called(cat, lang, name, 'Body Armour', words)], [want], (lang, name, words))
        # какие слова в строке базы, говорит сама копия: у волшебного предмета — имена его свойств, у прочих их там нет
        for rarity, mods, want in (('magic', [{'gen': 'prefix', 'name': 'Gepanzertes'}, {'gen': 'suffix', 'name': None}], short),
                                   ('magic', [{'gen': None, 'name': 'Gepanzertes'}], long), ('magic', [], long),
                                   ('rare', [{'gen': 'prefix', 'name': 'Gepanzertes'}], long), ('normal', [], long)):
            item = {'lang': 'de', 'rarity': rarity, 'base': 'Gepanzertes Gewand', 'mods': mods}
            self.assertEqual(basepick.of_text(cat, item)['name'], want, (rarity, mods))

    def test_class_of_the_copy_is_stronger_than_a_name(self):
        cat = {'bases': {'a': {'name': 'Ring', 'class': 'Ring'}, 'b': {'name': 'Crown', 'class': 'Helmet'}},
               'lang': {'en': {'bases': {'Ring': 'Ring', 'Crown': 'Crown', 'Regal Orb': 'Regal Orb'}}}}
        called = lambda *x: [b['name'] for b in basepick.called(cat, 'en', *x)]        # noqa: E731
        self.assertEqual((called('Frost Ring', 'Ring'), called('Frost Ring', 'Helmet'), called('Frost Ring', 'Currency')), (['Ring'], [], []))
        # класс не узнан — самое длинное из названий; у валюты базы нет
        self.assertEqual((called('Ring Crown'), called('Regal Orb'), called('Crowning')), (['Crown'], [], []))


class SavedItemTest(unittest.TestCase):
    """Предмет, записанный в забеге прежней сборкой, узнаётся заново так же, как новая копия."""

    def test_read_twice(self):
        if not (CATALOG / 'data' / 'current.txt').is_file():
            self.skipTest('каталог данных игры не собран')
        cat = gamedata.load(CATALOG / 'data')
        itemcopy.use_catalog(cat)
        for lang in cat['lang']:
            client = Client(cat, lang)
            for text in (client.stone(4), client.thing('StackableCurrency', 'Regal Orb'), client.copy(next(iter(cat['bases'].values())))):
                item = itemcopy.identify(cat, itemcopy.parse(text))
                self.assertEqual(itemcopy.identify(cat, copy.deepcopy(item)), item, lang)


if __name__ == '__main__':
    unittest.main()
