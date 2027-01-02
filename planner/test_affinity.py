# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Родство (affinity): бонусы уникального самоцвета «Наказ Бледного владыки (Pale Sovereign's Demand)» за метки надетых предметов — строки
клиента, метки, открытые бонусы, герой и его урон, сосед в сравнении, — слово окна F2 об уникальном самоцвете и его предел
(«Максимум: 1»: jewels.limit, welcome).

Запуск: python -m unittest planner.test_affinity"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import affinity  # noqa: E402
import basepick  # noqa: E402
import gamedata  # noqa: E402
import geardmg  # noqa: E402
import heroinput  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import itemtext  # noqa: E402
import jewelradius  # noqa: E402
import jewels  # noqa: E402
import pobcount  # noqa: E402
import pobhost  # noqa: E402
import test_craftdesk as tc  # noqa: E402
import test_geardmg as tg  # noqa: E402
import test_heropool as th  # noqa: E402
import test_pobcount  # noqa: E402

UNSEEN = 'уникальные свойства программа не оценивает'
TIERS = ('Lesser', 'Moderate', 'Greater')


def copy(cat, title, lines, lang='ru', plain=False, base='Diamond', rarity='unique'):
    """Самоцвет title со строками lines — подробной копией клиента языка lang; plain — простой."""
    say = itemtext.Client(cat, lang)
    text = say.text(basepick.named(cat, base), rarity, title, [[x for ln in lines for x in ('{ %s }' % say.say['uniqueMod'], ln)]])
    return itemtext.short(text) if plain else text


def grants(cat, name, lang='ru'):
    """Строка родства name («Lesser Elusion») клиента языка lang."""
    return affinity.line_on(cat, 'en', 'Grants %s Affinity' % name, lang)


def called(cat, name, lang='ru'):
    """Уникальный предмет name словами клиента языка lang; имени он не перевёл — по-английски."""
    return next((w for w, en in (cat['lang'][lang].get('uniques') or {}).items() if en == name), name)


def demand(cat, *names, lang='ru', **kw):
    return copy(cat, called(cat, "Pale Sovereign's Demand", lang), [grants(cat, n, lang) for n in names], lang=lang, **kw)


def read(cat, text):
    item = itemcopy.parse(text)
    itemcopy.identify(cat, item)
    return item


def ring(*lines, tags=(), rarity='Редкий'):
    """Кольцо со строками lines; tags — слова меток в заголовке каждой (нет — заголовок без них)."""
    said = list(tags) + [''] * (len(lines) - len(tags))
    head = '{ Префикс "Проба" (Уровень: 1)%s }\n%s'
    return tc.item_text('Кольца', rarity, 'Проба', 'Кольцо с рубином', ilvl=80, mods=[head % (' — ' + t if t else '', ln) for t, ln in zip(said, lines)])


class WordsTest(unittest.TestCase):
    """Каталог и копия: строки и метки словами каждого клиента."""

    @classmethod
    def setUpClass(cls):
        cls.cat = tc.current()
        if not cls.cat or not affinity._rule(cls.cat):
            raise unittest.SkipTest('в каталоге нет родства')
        itemcopy.use_catalog(cls.cat)

    @classmethod
    def tearDownClass(cls):
        itemcopy.use_catalog(None)

    def test_every_client_names_every_kind(self):
        """97 видов: 19 малых, 59 средних, 19 великих. Строка каждого переводится с языка на язык и назад, а метка каждого есть среди слов
        заголовков каждого клиента."""
        kinds = affinity._rule(self.cat)['kinds']
        self.assertEqual([sum(n.startswith(t) for n in kinds) for t in TIERS], [19, 59, 19])
        self.assertEqual([len(k['gives']) for k in kinds.values()], [(3, 5, 7)[k['tier']] for k in kinds.values()])
        wanted = {k['tag'] for k in kinds.values()}
        self.assertEqual(len(wanted), 19)
        for lang, pack in self.cat['lang'].items():
            with self.subTest(lang=lang):
                self.assertEqual(set(pack['affinity']['tags'].values()), wanted)
                for name in kinds:
                    line = affinity.line_on(self.cat, 'en', 'Grants ' + name, lang)
                    self.assertEqual(affinity.line_on(self.cat, lang, line, 'en'), 'Grants ' + name)
        self.assertEqual(grants(self.cat, 'Lesser Elusion'), 'Дарует Lesser Elusion Affinity')         # русский клиент названий не перевёл
        self.assertIsNone(affinity.line_on(self.cat, 'ru', 'Дарует что-нибудь', 'en'))

    def test_every_client_opens_the_same(self):
        """Самоцвет клиента любого языка, подробной и простой копией, даёт одно и то же."""
        want = [[['evasion_rating_+%', 12], ['base_evasion_rating', 100]], []]
        for lang in self.cat['lang']:
            for plain in (False, True):
                with self.subTest(lang=lang, plain=plain):
                    item = read(self.cat, demand(self.cat, 'Lesser Elusion', 'Moderate Vitae', lang=lang, plain=plain))
                    self.assertEqual([m['lines'] for m in item['mods']], [[grants(self.cat, n, lang)] for n in ('Lesser Elusion', 'Moderate Vitae')])
                    self.assertEqual(list(affinity.opened(self.cat, item, {'evasion': 2}).values()), want)

    def test_tags_of_an_item(self):
        """Метки называет заголовок свойства; у простой копии, где заголовков нет, они — по самим свойствам. Предмет с двумя свойствами одной
        метки считается один раз."""
        lines = ('+50 к максимуму здоровья', '+20% к сопротивлению холоду', '+20% к сопротивлению огню')
        text = ring(*lines, tags=('Здоровье', 'Стихии, Холод, Сопротивление', 'Стихии, Огонь, Сопротивление'))
        for one in (text, ring(*lines), itemtext.short(text)):
            self.assertEqual(affinity.tags(self.cat, read(self.cat, one)), {'life', 'cold', 'fire', 'resistance'})
        self.assertEqual(affinity.counts(self.cat, [read(self.cat, text)] * 2, {'life': 1}), {'life': 3, 'cold': 2, 'fire': 2, 'resistance': 2})
        self.assertEqual(affinity.counts(self.cat, [read(self.cat, text)], {'life': 1, 'cold': 1, 'fire': 1, 'resistance': 1}, -1),
                         dict.fromkeys(('life', 'cold', 'fire', 'resistance'), 0))

    def test_what_is_not_worn(self):
        """Самоцвет и флакон — не надетые предметы, а метки рун и зачарований не в счёт."""
        jewel = read(self.cat, copy(self.cat, 'Проба', ['12% увеличение максимума энергетического щита'], base='Sapphire', rarity='rare'))
        self.assertEqual(jewel['cls_id'], 'Jewel')
        flask = dict(read(self.cat, ring('+50 к максимуму здоровья')), cls_id='LifeFlask')
        gloves = read(self.cat, tc.item_text('Перчатки', 'Редкий', 'Проба', 'Инкрустированные перчатки', extra=[['+12% к сопротивлению огню (rune)']],
                                             mods=['{ Префикс "Проба" (Уровень: 1) }\n+50 к максимуму здоровья']))
        self.assertEqual([m['kind'] for m in gloves['mods']], ['rune', 'explicit'])
        self.assertEqual([affinity.tags(self.cat, x) for x in (jewel, flask, gloves, None)], [set(), set(), {'life'}, set()])

    def test_bonuses_open_one_by_one(self):
        """n-й бонус открывают n предметов: у «Lesser Elusion» — 12% уклонения, +100 к нему и отклонение. Не самоцвет, самоцвет без таких строк и
        каталог прежней версии игры — ничего."""
        item = read(self.cat, demand(self.cat, 'Lesser Elusion'))
        got = [len(affinity.opened(self.cat, item, {'evasion': n})[grants(self.cat, 'Lesser Elusion')]) for n in range(6)]
        self.assertEqual(got, [0, 1, 2, 3, 3, 3])
        other = read(self.cat, copy(self.cat, 'Проба', ['12% увеличение максимума энергетического щита'], base='Sapphire', rarity='rare'))
        self.assertEqual([affinity.opened(self.cat, x, {'evasion': 3}) for x in (other, read(self.cat, ring('+50 к максимуму здоровья')))], [{}, {}])
        self.assertEqual((affinity.opened({}, item, {'evasion': 3}), affinity.tags({}, item)), ({}, set()))

    def seated(self, *names, **have):
        return jewelradius.seated(self.cat, read(self.cat, demand(self.cat, *names)), None, None, have)

    def test_what_the_hero_gets(self):
        """Паспорт и вход счёта урона знают открытое, и только его; «не в счёт» — открытый бонус, которого не знает ни один стат, словами игры."""
        item = self.seated('Lesser Elusion', 'Moderate Gelid', evasion=2, cold=3)
        p = itemstats.passport(self.cat, item)
        self.assertEqual((p['stats'], [(x['stat'], x['layer'], x['v']) for x in p['layered']]), ({'evasion': 100}, [('evasion', 'inc', 12), ('res_cold', 'capUp', 1)]))
        line = grants(self.cat, 'Moderate Gelid')
        self.assertEqual([(x['text'], x['of']) for x in p['otherLines']],
                         [('20% уменьшение длительности заморозки на вас', line), ('20% увеличение длительности стихийного насыщения', line)])
        self.assertEqual(heroinput.item_stats(self.cat, item)[0], {'evasion_rating_+%': 12, 'base_evasion_rating': 100, 'infusion_duration_+%': 20,
                                                                   'base_maximum_cold_damage_resistance_%': 1, 'base_self_freeze_duration_-%': 20})
        shut = self.seated('Lesser Elusion', life=5)
        self.assertEqual((itemstats.passport(self.cat, shut)['stats'], heroinput.item_stats(self.cat, shut)[0]), ({}, {}))

    def test_a_bonus_is_an_ordinary_line(self):
        """Открытый бонус даёт герою то же, что та же строка игры на обычном самоцвете: паспорту — все, урону — все с числом.
        «2% повышение скорости атаки» на самоцвете — скорость героя: своей у самоцвета нет."""
        twice = {'base_culling_strike_threshold_+%': 'culling_strike_threshold_+%',        # у двух свойств игры одна фраза
                 'damage_+%_with_invocated_spells': 'invocation_spell_damage_+%'}
        worth = lambda p: (p['stats'], [(x['stat'], x['layer'], x['v']) for x in p['layered']], [x['text'] for x in p['otherLines']])        # noqa: E731
        seen = set()
        for name, kind in affinity._rule(self.cat)['kinds'].items():
            item = jewelradius.seated(self.cat, read(self.cat, demand(self.cat, name[:-len(' Affinity')])), None, None, {kind['tag']: 9})
            for gid, v in kind['gives']:
                said = itemstats.write_line(self.cat, gid, [gamedata.way(self.cat, gid) * v], 'ru')
                if not said or (gid, v) in seen:
                    continue
                seen.add((gid, v))
                one = dict(item, around=dict(item['around'], opens={k: [[gid, v]] for k in item['around']['opens']}))
                line = read(self.cat, copy(self.cat, 'Проба', said[0].split('\n'), rarity='rare'))
                with self.subTest(gid):
                    self.assertEqual(worth(itemstats.passport(self.cat, one)), worth(itemstats.passport(self.cat, line)))
                    mine, his = (heroinput.item_stats(self.cat, x)[0] for x in (one, line))
                    if his:         # строку без числа («Удары сокрушают врагов») обычный самоцвет счёту не называет
                        self.assertEqual({twice.get(k, k): n for k, n in mine.items()}, his)
        self.assertGreater(len(seen), 300)

    def test_two_of_one_name_are_two_items(self):
        """Уникальные самоцветы одного имени и уровня различает строка с названием — родство, узел: второй «Наказ» — не тот, что вставлен.
        Свой же узнаётся и простой копией, и после того, как клиент перевёл название родства."""
        same = lambda a, b: itemcopy.same_item(read(self.cat, a), read(self.cat, b))        # noqa: E731
        first, other = (('Lesser Vitae', 'Moderate Vitae'), ('Lesser Vitae', 'Moderate Elusion'))
        for lang in self.cat['lang']:
            with self.subTest(lang=lang):
                self.assertFalse(same(demand(self.cat, *first, lang=lang), demand(self.cat, *other, lang=lang)))
                self.assertTrue(same(demand(self.cat, *first, lang=lang), demand(self.cat, *first, lang=lang, plain=True)))
        node = 'Пассивные умения в радиусе %s могут быть размещены без соединения с вашим древом'
        nothing = [copy(self.cat, called(self.cat, 'From Nothing'), [node % x]) for x in ('Соглашение ваал', 'Стойкость')]
        self.assertEqual([same(nothing[0], x) for x in nothing], [True, False])
        now, was = grants(self.cat, 'Lesser Vitae', 'de'), 'Gewährt: Lesser Vitae Affinity'
        self.assertNotEqual(now, was)
        text = demand(self.cat, *first, lang='de')
        self.assertTrue(same(text.replace(now, was), text))

    def test_how_many_the_game_lets_in(self):
        """«Максимум: 1» — по имени самоцвета на языке любого клиента; «исторические» делят один предел, каким бы ни было имя."""
        for lang in self.cat['lang']:
            for title, base, want in (("Pale Sovereign's Demand", 'Diamond', ("Pale Sovereign's Demand", 1)), ('Grand Spectrum', 'Ruby', ('Grand Spectrum', 3)),
                                      ('Heroic Tragedy', 'Timeless Jewel', ('Timeless Jewel', 1)), ('Undying Hate', 'Timeless Jewel', ('Timeless Jewel', 1))):
                with self.subTest(lang=lang, title=title):
                    self.assertEqual(jewels.limit(self.cat, read(self.cat, copy(self.cat, called(self.cat, title, lang), ['Проба'], lang=lang, base=base))), want)
        rare = read(self.cat, copy(self.cat, called(self.cat, "Pale Sovereign's Demand"), ['Проба'], rarity='rare'))
        self.assertEqual((jewels.limit(self.cat, rare), jewels.limit({}, rare), jewels.limit(self.cat, None)), (None, None, None))
        spots = [{'node': n, 'n': i, 'key': jewels.place(n)} for i, n in enumerate(('a', 'b', 'c', 'd'), 1)]
        here = lambda title, base, *nodes: jewels.welcome(        # noqa: E731
            self.cat, read(self.cat, copy(self.cat, called(self.cat, title), ['Проба'], base=base)),
            {jewels.place(n): {'item': read(self.cat, copy(self.cat, called(self.cat, title), ['Другая'], base=base))} for n in nodes}, spots)
        self.assertEqual([len(here('Grand Spectrum', 'Ruby', *nodes)) for nodes in ('', 'ab', 'abc')], [4, 4, 3])
        self.assertEqual([sp['node'] for sp in here('From Nothing', 'Diamond', 'c')], ['c'])

    def test_a_neighbour_is_changed(self):
        """Герой меняет предмет — у самоцвета в гнезде открыто другое. Меток столько же — самоцвет тот же самый, и вернулись к прежним — тоже он."""
        item, line = self.seated('Lesser Elusion', evasion=1), grants(self.cat, 'Lesser Elusion')
        got = [jewelradius.redress(self.cat, item, {'evasion': n}) for n in (0, 1, 2, 9)]
        self.assertEqual([len(x['around']['opens'][line]) for x in got], [0, 1, 2, 3])
        self.assertIs(got[1], item)
        self.assertIs(jewelradius.redress(self.cat, got[0], {'evasion': 1}), item)
        self.assertIs(jewelradius.redress(self.cat, got[3], {'evasion': 2, 'life': 4}), got[2])
        plain = read(self.cat, ring('+50 к уклонению'))
        self.assertIs(jewelradius.redress(self.cat, plain, {'evasion': 2}), plain)            # не самоцвет
        self.assertEqual([jewelradius.kindred(x) for x in ([item, plain], [plain, None], [])], [True, False, False])

    def test_what_the_program_does_not_count(self):
        """«Не оценивает» — только о строке, что меняет дерево, гнёзда и другие самоцветы, даёт ключевой узел или каталогу не знакома. Обычные свойства
        «Сердца Колодца», «к уровню умений», родство и «Значимые умения в радиусе также дают …» программа считает."""
        said = lambda *lines, **kw: jewelradius.beyond(self.cat, read(self.cat, copy(self.cat, 'Проба', lines, lang='en', **kw)))      # noqa: E731
        for lines in (['Allocates Deadly Flourish', 'Allocates Blur'], ['Passives in Radius of Vaal Pact can be Allocated without being connected to your tree'],
                      ['Allocates 2 Sinister Jewel sockets'], ['13% less Spirit', "Zealot's Oath"], ['2% increased maximum Life per socketed Grand Spectrum'], []):
            self.assertTrue(said(*lines), lines)
        for lines in (['12% increased Evasion Rating', '+1% to Maximum Cold Resistance'], ['+3 to Level of all Forge Hammer Skills'],
                      ['Grants Lesser Elusion Affinity', 'Grants Moderate Thirst Affinity']):
            self.assertFalse(said(*lines), lines)
        self.assertFalse(said('Notable Passive Skills in Radius also grant 3% increased Strength', base='Time-Lost Diamond'))

    def test_the_words_for_path_of_building(self):
        """Родство Path of Building считает сам, по меткам строк: метки предмета программа ставит перед первой его строкой."""
        speech = pobcount.Speech(self.cat)
        said = speech.item(read(self.cat, ring('+50 к максимуму здоровья', '+20% к сопротивлению холоду')))
        self.assertEqual(said['tags'], ['cold', 'life', 'resistance'])
        rows = pobhost.item_text(said).split('\n')
        self.assertEqual(rows[-2:], ['{tags:cold,life,resistance}+50 to maximum Life', '+20% to Cold Resistance'])
        jewel = speech.item(read(self.cat, demand(self.cat, 'Lesser Elusion', 'Moderate Vitae')))
        self.assertEqual((jewel['lines'], jewel.get('tags')), (['Grants Lesser Elusion Affinity', 'Grants Moderate Vitae Affinity'], None))
        self.assertNotIn('{tags', pobhost.item_text(jewel))


class HeroTest(th.AppCase):
    """Окно F2 на герое, у которого взято гнездо самоцвета."""
    SOCKET, SECOND = th.JewelAnswerTest.SOCKET, 'jewel_slot2007'

    def setUp(self):
        super().setUp()
        self.take(self.SOCKET)
        self.at = 300.0

    def ask(self, text, jewel=True):
        """Строка окна о копии: самоцвет — в гнезде SOCKET, кольцо — в своём слоте."""
        self.at += 50
        self.assertTrue(self.app.take_copy(text, ts=self.at))
        for _again in range(5):         # крафт окно досчитывает следующим состоянием
            rows = self.app.view()['copy']['rows']
            row = next(r for r in rows if (r['jewel']['node'] == self.SOCKET if jewel else r['slot'] == 'ring'))
            if row['answer'] is not None and not row['answer'].get('counting'):
                break
        return row

    def put(self, text, jewel=True):
        self.assertTrue(self.app.wear({'row': self.ask(text, jewel)['row']}))
        self.app.view()

    def said(self):
        a = self.app.view()['copy']['answer']
        return a['kind'], str(a['why'] or '')

    def test_the_hero_wears_the_open_bonuses(self):
        """«Lesser Vitae» и «Moderate Vitae» при одном предмете с меткой «Здоровье» — это +30 к здоровью; второй открывает ещё 4% его. Окно зовёт вставить:
        посчитано всё, и о «не оценивает» ни слова."""
        self.assertEqual(self.app.kinship(), {'minion': 2, 'cold': 1, 'resistance': 1, 'life': 1})
        was = self.totals()['life']
        text = demand(self.cat, 'Lesser Vitae', 'Moderate Vitae')
        self.ask(text)
        kind, why = self.said()
        self.assertEqual(kind, 'insert')
        self.assertNotIn(UNSEEN, why)
        self.put(text)
        self.assertEqual(self.totals()['life'], was + 30)
        self.put(ring('+50 к максимуму здоровья'), jewel=False)
        self.assertEqual((self.app.kinship()['life'], self.totals()['life']), (2, round((was + 80) * 1.04)))

    def test_a_ring_changes_the_jewel_in_its_socket(self):
        """Кольцо несёт единственную метку «Уклонение»: снять его — самоцвет теряет 12% уклонения. И окно, и «Крафт» говорят заранее то число, какое
        выходит, когда кольцо надето."""
        first, second = ring('+80 к уклонению'), ring('+81 к максимуму здоровья')
        self.put(first, jewel=False)
        self.assertEqual(self.app.kinship().get('evasion'), 1)
        self.put(demand(self.cat, 'Lesser Elusion', 'Moderate Vitae'))
        key = next(k for k, e in self.app.run.worn.items() if e['item'].get('cls_id') == 'Ring')
        life = lambda row: row['st']['fitted']['life']        # с кольцом, что надето, и с новым; noqa: E731
        for text, count in ((second, 0), (first, 1)):
            was, row = self.totals(), self.ask(text, jewel=False)
            soon, d = life(row)[1], self.desk()
            told = d.totals((key, self.app.copied))[0]
            self.assertEqual({s: v for s, v in d.core.tot(key, self.app.copied).items() if v != told.get(s)}, {})
            self.assertTrue(self.app.wear({'row': row['row']}))
            self.app.view()
            now = self.totals()
            self.assertEqual(self.app.kinship().get('evasion', 0), count)
            self.assertEqual(({s: now[s] for s in ('evasion', 'life')}, now['evasion'] == was['evasion']), ({s: told[s] for s in ('evasion', 'life')}, False))
            self.assertEqual(life(self.ask(second if text is first else first, jewel=False))[0], soon)

    def test_the_window_never_sells_a_unique_jewel(self):
        """Уникальный самоцвет, которого программа не понимает, — «НЕ СЧИТАЮ», как уникальные предметы других мест, и подробной копией, и простой. Редкий с
        тем же — «НЕ НУЖНО»."""
        strong = copy(self.cat, 'Проба', ['60% увеличение максимума энергетического щита'], base='Sapphire', rarity='rare')
        self.put(strong)
        line = 'Пассивные умения в радиусе Соглашение ваал могут быть размещены без соединения с вашим древом'
        title = called(self.cat, 'From Nothing')
        for plain in (False, True):
            row = self.ask(copy(self.cat, title, [line], plain=plain))
            self.assertEqual(row['verdict'], 'worse')
            kind, why = self.said()
            self.assertEqual(kind, 'uncounted')
            self.assertRegex(why, r'^без уникальных свойств — хуже на \d+%$')
        self.ask(copy(self.cat, 'Проба', ['5% увеличение максимума энергетического щита'], base='Sapphire', rarity='rare'))
        self.assertEqual(self.said()[0], 'sell')

    def test_a_unique_one_that_is_read_whole(self):
        """Все строки уникального самоцвета программе понятны: о «не оценивает» ни слова, а почти такой же, как вставленный, — без слов о крафте: его не
        крафтят."""
        for worn, line, want in ((12, '11% увеличение максимума энергетического щита', ('sell', r'^почти так же(: [−+]\d+%)?$')),
                                 (60, '10% увеличение урона от огня', ('sell', r'^хуже на \d+%$'))):
            self.put(copy(self.cat, 'Проба', ['%d%% увеличение максимума энергетического щита' % worn], base='Sapphire', rarity='rare'))
            row = self.ask(copy(self.cat, called(self.cat, 'Heart of the Well'), [line]))
            kind, why = self.said()
            self.assertEqual((kind, row['answer']['step']), (want[0], None))
            self.assertRegex(why, want[1])

    def test_a_corrupted_one_cannot_be_changed(self):
        """Осквернённый самоцвет — как и предметы прочих мест: слово — по итогу героя, причина — что изменить его нельзя."""
        self.put(copy(self.cat, 'Проба', ['40% увеличение максимума энергетического щита'], base='Sapphire', rarity='rare'))
        for line, want in (('39% увеличение максимума энергетического щита', 'sell'), ('5% увеличение максимума энергетического щита', 'sell')):
            text = copy(self.cat, 'Проба', [line], base='Sapphire', rarity='rare')
            for tail, last in (('', None), ('\n--------\nОсквернено\n', 'осквернён — изменить нельзя')):
                self.ask(text.rstrip('\n') + tail)
                self.assertEqual(self.app.copied.get('corrupted'), bool(tail))
                kind, why = self.said()
                self.assertEqual(kind, want)
                self.assertEqual(why.split(' · ')[-1] == 'осквернён — изменить нельзя', bool(last), why)

    def test_a_second_one_goes_only_to_its_own_place(self):
        """«Максимум: 1»: второй «Наказ» игра пустит только на место первого — пустое гнездо окно ему не предлагает; тот же самый, вынутый
        из гнезда, — в любое, как и самоцвет, которого у героя ещё нет."""
        self.take(self.SECOND)
        first, other = demand(self.cat, 'Lesser Vitae', 'Moderate Vitae'), demand(self.cat, 'Lesser Elusion', 'Moderate Tumble')
        self.put(first)
        nodes = lambda: sorted(r['jewel']['node'] for r in self.app.view()['copy']['rows'])        # noqa: E731
        both = sorted((self.SOCKET, self.SECOND))
        for text, want in ((other, [self.SOCKET]), (first, both), (copy(self.cat, called(self.cat, 'From Nothing'), ['Проба']), both)):
            self.ask(text)
            self.assertEqual(nodes(), want)

    def test_an_empty_socket(self):
        """Гнездо пусто, а строки самоцвета программе незнакомы: сказано это, а не «в нём нет ничего из списка»."""
        title = called(self.cat, 'From Nothing')
        self.ask(copy(self.cat, title, ['Пассивные умения в радиусе Соглашение ваал могут быть размещены без соединения с вашим древом']))
        self.assertEqual(self.said(), ('uncounted', UNSEEN))


class CountedTest(test_pobcount.RealCase):
    """Родство счётом Path of Building: урон растёт, когда открылся бонус об уроне."""
    SOCKET = 'jewel_slot1981'
    log_text = tg.ti.LOG + '2026/12/20 21:11:30 1 a [INFO Client 1] Successfully allocated passive skill id: %s, name: Проба\n' % SOCKET

    def test_both_counts_open_the_same_bonuses(self):
        """«Moderate Enhancement»: 14% урона атак за один предмет с меткой «Атака» и 4% скорости за три. У Path of Building столько же бонусов, сколько у
        программы: самоцвет с родством — как самоцвет, на котором открытые бонусы стоят обычными строками."""
        self.wear(self.gloves(*self.WORN))
        self.assertTrue(self.app.take_copy(demand(self.cat, 'Moderate Enhancement'), ts=300.0))
        m, key = self.meter(), 'jewels/' + self.SOCKET
        here = self.app.seated(key, self.app.copied)
        rows = here['around']['opens'][grants(self.cat, 'Moderate Enhancement')]
        have = self.app.kinship().get('attack', 0)
        self.assertEqual(rows, [['attack_damage_+%', 14], ['melee_range_+', 0.1], ['attack_speed_+%', 4], ['melee_range_+', 0.2], ['melee_splash', 1]][:have])
        self.assertGreater(have, 0)
        said = {'attack_damage_+%': '%g%% увеличение урона от атак', 'attack_speed_+%': '%g%% повышение скорости атаки'}
        plain = read(self.cat, copy(self.cat, 'Проба', [said[g] % v for g, v in rows if g in said], base='Diamond', rarity='rare'))
        empty, with_it, same = m.dps(key, None), m.dps(key, here), m.dps(key, plain)
        self.assertGreater(with_it, empty * 1.01)
        self.assertAlmostEqual(with_it / same, 1.0, places=6)


if __name__ == '__main__':
    unittest.main()
