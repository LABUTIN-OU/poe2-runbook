# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Простая копия предмета (Ctrl+C) — тот же предмет, что подробная (Ctrl+Alt+C): запас, сопротивления, урон и требования по ней
те же, надетое узнаётся любой из двух, а о крафте, для которого нужны префиксы и суффиксы, программа просит подробную.

Подробную снимает окно F2, простая приходит от того, кто жмёт Ctrl+C рукой. Заголовков свойств и пределов броска в ней нет, а
строка с пометкой — (implicit), (rune), (enchant) — есть. Правило — itemcopy.own_mods. Предметы пишет itemtext: подробную копию —
словами клиента из слоя языка каталога, простую — из неё же (short).

Запуск: python -m unittest planner.test_shortcopy"""
import json
import os
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import basepick  # noqa: E402
import coins  # noqa: E402
import craftdesk  # noqa: E402
import flasks  # noqa: E402
import gamedata  # noqa: E402
import hands  # noqa: E402
import heroinput  # noqa: E402
import herostats  # noqa: E402
import i18n  # noqa: E402
import invest  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import test_coins as tm  # noqa: E402
import test_craftdesk as tc  # noqa: E402
import test_flaskplaces as tf  # noqa: E402
import test_heropool as th  # noqa: E402
import test_invest as ti  # noqa: E402
import test_wearcheck as tw  # noqa: E402
import waystone  # noqa: E402
from itemtext import SEP, Client, short  # noqa: E402
from test_craftdesk import item_text, mod_text  # noqa: E402

CATALOG = Path(HERE).parent / 'catalog'
OWN_FIRE = '+25(20-30)% к сопротивлению огню (implicit)'
WHY = 'не видно префиксов и суффиксов — скопируйте через Ctrl+Alt+C'


def rounded(x):
    """Число и словарь чисел — без хвоста сложения дробей."""
    if isinstance(x, dict):
        return {k: rounded(v) for k, v in x.items()}
    return round(x, 6) if isinstance(x, float) else x


def passport(cat, item):
    p = itemstats.passport(cat, item) or {}
    return {k: p.get(k) for k in ('stats', 'req', 'props', 'sockets', 'runes')}


# что программа читает на предмете: по обеим копиям — одно
READ = {'статы': lambda cat, x: heroinput.item_stats(cat, x)[0], 'не узнано': lambda cat, x: heroinput.item_stats(cat, x)[1],
        'числа самой вещи': lambda cat, x: heroinput.item_stats(cat, x, own=True)[0], 'паспорт': passport,
        'флакон': flasks.numbers, 'вложенное': invest.own_stats, 'руки': lambda cat, x: hands.active(cat, items=[x]),
        'умения': lambda _cat, x: x.get('grants'), 'база': lambda _cat, x: (x.get('base_en'), x.get('cls_id'), x.get('tags'))}


class CopyCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (CATALOG / 'data' / 'current.txt').is_file():
            raise unittest.SkipTest('каталог данных игры не собран')
        cls.cat = gamedata.load(CATALOG / 'data')
        itemcopy.use_catalog(cls.cat)
        cls.clients = [Client(cls.cat, lang) for lang in cls.cat['lang']]

    def setUp(self):
        self.bad, self.seen = [], 0

    def read(self, text):
        return itemcopy.identify(self.cat, itemcopy.parse(text))

    def same(self, got, want, *what):
        """Промах — в общий список: видны все языки сразу."""
        self.seen += 1
        if got != want:
            self.bad.append((*what, 'вышло', got, 'надо', want))

    def told(self, least):
        self.assertGreaterEqual(self.seen, least)
        self.assertEqual(self.bad[:8], [], 'промахов %d из %d' % (len(self.bad), self.seen))

    def both(self, text, *what):
        """Подробная копия text и простая того же предмета: читаются одинаково и узнаются как один предмет."""
        full, brief = self.read(text), self.read(short(text))
        self.same((full['advanced'], brief['advanced']), (True, False), *what, 'вид копии')
        for name, look in READ.items():
            self.same(rounded(look(self.cat, brief)), rounded(look(self.cat, full)), *what, name)
        self.same((itemcopy.same_item(full, brief), itemcopy.same_item(brief, full)), (True, True), *what, 'тот же предмет')
        return full, brief


class FormsTest(CopyCase):
    """Предмет каждого рода двумя копиями — на всех языках каталога."""

    def test_a_ring_with_its_own_property(self):
        """Собственное свойство помечено и в простой копии: рядом с ним прочие три — тоже в счёте."""
        for c in self.clients:
            _full, brief = self.both(c.item('Ruby Ring', 'rare', 'IncreasedLife', 'ColdResistance', 'Strength'), c.lang)
            self.same(sorted(heroinput.item_stats(self.cat, brief)[0]), ['additional_strength', 'base_cold_damage_resistance_%',
                                                                         'base_fire_damage_resistance_%', 'base_maximum_life'], c.lang)
            # откуда число — это пишет окно сравнения: стороны свойства не видно, источник — «аффиксы»
            parts = itemstats.passport(self.cat, brief)['parts'].values()
            self.same({x['src'] for ps in parts for x in ps} - {'property'}, {'implicit', 'affix'}, c.lang, 'источник')
        self.told(100)

    def test_gloves_with_a_rune(self):
        for c in self.clients:
            _full, brief = self.both(c.item('Stocky Mitts', 'rare', 'IncreasedLife', 'ColdResistance', sockets=1,
                                            above=c.rune('Lesser Desert Rune', 'Armour')), c.lang)
            self.same(sorted(heroinput.item_stats(self.cat, brief)[0]),
                      ['base_cold_damage_resistance_%', 'base_fire_damage_resistance_%', 'base_maximum_life'], c.lang)
        self.told(100)

    def test_items_of_every_kind(self):
        """Руна и доля защиты, сущность, очернение, расколотое свойство и ещё не раскрытое, зачарование амулета, «Дарует умение»,
        радиус самоцвета, волшебный предмет, осквернённый."""
        for c in self.clients:
            iron = c.rune('Lesser Iron Rune', 'Armour')
            node = next(iter(c.pack['anoint']['nodes']))
            radius = '%s: %s' % (c.say['radius'], next(w for w, k in c.say['radii'].items() if k == 'medium'))
            ilvl = '\n%s: ' % c.say['ilvl']
            jewel = c.item('Time-Lost Sapphire', 'rare', 'JewelRadiusSmallNodeEffect', 'IncreasedCastSpeed', 'EnergyShieldDelay')
            for what, text in {
                'доспех': c.item('Vile Robe', 'rare', ('IncreasedLife', 'crafted'), 'LocalEnergyShieldPercent', 'BaseSpirit',
                                 ('ColdResistance', 'fractured'), ('ChaosResistance', 'desecrated'), sockets=2, above=iron + iron),
                'нераскрытое': c.item('Vile Robe', 'rare', 'IncreasedLife', 'suffix', sockets=1, above=iron),
                'амулет': c.item('Crimson Amulet', 'rare', 'IncreasedMana', 'AllResistances', above=c.anoint(node)),
                'скипетр': c.item('Rattling Sceptre', 'rare', 'IncreasedMana', 'LocalIncreasedSpiritPercent', 'Intelligence'),
                'синее кольцо': c.item('Ruby Ring', 'magic', 'EvasionRating', 'LightningResistance'),
                'самоцвет': jewel.replace(ilvl, '\n%s%s' % (radius + SEP, ilvl.lstrip()), 1),
                'осквернён': c.item('Ruby Ring', 'rare', 'IncreasedMana', 'Dexterity', below=[c.say['corrupted']]),
            }.items():
                full, brief = self.both(text, c.lang, what)
                self.same([m['kind'] for m in brief['mods']].count('explicit') > 1, True, c.lang, what)
                # строки самоцвета самоцветы читают по записи каталога (mod): у простой копии она та же
                self.same([m['mod'] for m in brief['mods'] if 'mod' in m], [m['mod'] for m in full['mods'] if 'mod' in m], c.lang, what)
                # пометка строки — ремесло, очернение, расколотое — есть в обеих копиях
                self.same(sorted(m['how'] for m in brief['mods'] if m.get('how')), sorted(m['how'] for m in full['mods'] if m.get('how')),
                          c.lang, what, 'пометка')
        self.told(600)

    def test_a_unique_and_its_legend(self):
        """Легенда стоит под свойствами и свойством не становится: ни в счёт, ни в «не узнано». С собственным свойством базы и
        без него."""
        for c in self.clients:
            for en, key, stat in (('Blackheart', 'base_maximum_life', 'base_maximum_life'),
                                  ('Bramblejack', 'base_fire_damage_resistance_%', 'base_fire_damage_resistance_%')):
                text = c.unique(en, (key, 31), ('light_radius_+%', 12))
                legend = [c.name('Orb of Alchemy') + ' — 13', c.name('Divine Orb')]
                full, brief = self.both(text.rstrip('\n') + SEP + '\n'.join(legend) + '\n', c.lang, en)
                got, lost = heroinput.item_stats(self.cat, brief)
                self.same((got.get(stat), lost), (31, []), c.lang, en)
                self.same([p['text'] for p in brief['plain']][-2:], legend, c.lang, en, 'легенда')
                # сторон у свойств уникального нет и в подробной копии: вид у них свой, и просить её незачем
                self.same([m['kind'] for m in brief['mods']], [m['kind'] for m in full['mods']], c.lang, en, 'вид свойства')
        self.told(250)

    def test_a_unique_that_grants_a_skill(self):
        """Строка «Дарует умение» среди свойств уникального предмета: что говорит о ней подробная копия, то и простая — и в свежей
        копии, и в записи, прочитанной второй раз."""
        for c in self.clients:
            _full, brief = self.both(c.unique('Blackheart', ('dummy_display_conquerors_unleash', 1), ('base_maximum_life', 31)), c.lang)
            again = itemcopy.identify(self.cat, json.loads(json.dumps(brief)))
            self.same(again.get('grants'), brief.get('grants'), c.lang)
        self.told(100)

    def test_a_unique_with_an_affix(self):
        """Уникальное свойство в простой копии от аффикса не отличить: предмет с тем и другим — тот же, и свойство из двух строк
        ему не помеха."""
        base = basepick.named(self.cat, 'Iron Ring')
        for c in self.clients:
            self.both(c.unique('Blackheart', ('unique_gloves_item_rarity_only_+%', 7)) + '\n'.join(c.affix(base, 'IncreasedMana')), c.lang)
        self.told(100)

    def test_flasks_and_charms(self):
        """Числа подсказки стоят до уровня предмета — и строка подсказки, которую игра пишет и свойством («На вашу скорость не
        влияют замедления»), свойством оберега не становится. Флакон «восстанавливает мгновенно» — мгновенный в обеих копиях."""
        for c in self.clients:
            for base, *kinds in (('Ultimate Life Flask', 'FlaskIncreasedRecoverySpeed', 'FlaskGainChargePerMinute'),
                                 ('Ultimate Mana Flask', 'FlaskIncreasedRecoveryAmount', 'FlaskIncreasedMaxCharges')):
                self.both(c.item(base, 'magic', *kinds), c.lang, base)
            hint = c.line('slows_have_no_potency_on_you')[0]
            text = c.item('Silver Charm', 'magic', 'CharmIncreasedDuration', 'FlaskChargesUsed').replace(SEP, SEP + hint + '\n', 1)
            _full, brief = self.both(text, c.lang, 'оберег')
            self.same((hint in [p['text'] for p in brief['plain']], len(brief['mods'])), (True, 3), c.lang, 'подсказка оберега')
            text = c.item('Ultimate Life Flask', 'magic', 'FlaskFullInstantRecovery')
            got = [flasks.numbers(self.cat, self.read(t)) for t in (text, short(text))]
            self.same(got[1], got[0], c.lang, 'мгновенный флакон')
            self.same((got[1]['secs'], got[1]['instant'] == got[1]['recover'], 'perSec' in got[1]), (0, True, False), c.lang)
        self.told(300)

    def test_one_property_of_two_affixes(self):
        """Одно свойство двумя аффиксами простая копия пишет одной строкой с суммой — предмет тот же."""
        for c in self.clients:
            text = c.item('Vile Robe', 'rare', 'LocalEnergyShield', 'LocalIncreasedEnergyShieldAndBase', 'IncreasedLife')
            rows = [sum(len(m['lines']) for m in item['mods']) for item in self.both(text, c.lang)]
            self.same(rows[0] - rows[1], 1, c.lang)
        self.told(100)

    def test_a_line_with_a_colon(self):
        """Свойство с двоеточием в словах — свойство, а не число самой вещи («Броня: 150»)."""
        for c in self.clients:
            stats = c.pack['stats']
            key = next((k for k in stats if ':' in stats[k][0] and '#' in stats[k][0] and len(k.split()) == 1
                        and itemstats.read_line(self.cat, c.lang, stats[k][0], [7])), None)
            if key is None:
                continue
            _full, brief = self.both(c.unique('Blackheart', (key, 7), ('base_maximum_life', 31)), c.lang, key)
            self.same(len(brief['mods']), 3, c.lang, key)
        self.told(12)

    def test_a_class_word_of_the_old_game(self):
        """Запись прежней версии игры: слова класса в нынешнем клиенте нет («Щиты»), снаряжение ли это — видно по названию базы."""
        c = next(c for c in self.clients if c.lang == 'ru')
        shield = next(b['name'] for b in self.cat['bases'].values() if b['class'] == 'CrestShield' and basepick.real(b))
        text = c.item(shield, 'rare', 'IncreasedLife', 'ColdResistance', sockets=1, above=c.rune('Lesser Desert Rune', 'Armour'))
        now, old = self.read(short(text)), self.read(short(text).replace(c.classes['CrestShield'], 'Щиты', 1))
        self.assertEqual(old['cls'], 'Щиты')
        self.assertEqual(heroinput.item_stats(self.cat, old), heroinput.item_stats(self.cat, now))
        self.assertEqual(len(heroinput.item_stats(self.cat, old)[0]), 3)

    def test_read_twice(self):
        """Запись надетого проходит то же узнавание, что новая копия: второй раз — то же самое, и она узнаётся."""
        for c in self.clients:
            rune = c.rune('Lesser Desert Rune', 'Armour')
            for text in (c.item('Stocky Mitts', 'rare', 'IncreasedLife', 'ColdResistance', sockets=1, above=rune),
                         c.unique('Blackheart', ('base_maximum_life', 31))):
                once = self.read(short(text))
                twice = itemcopy.identify(self.cat, json.loads(json.dumps(once)))
                self.same(json.dumps(twice, sort_keys=True), json.dumps(once, sort_keys=True), c.lang)
                self.same((len(once['mods']), itemcopy.same_item(once, twice)), (3 if once['rarity'] == 'rare' else 2, True), c.lang)
        self.told(20)

    def test_other_things_as_before(self):
        """Белый предмет, неопознанный и путевой камень (его свойства читает waystone) простой копией — как были."""
        for c in self.clients:
            white = self.read(short(c.item('Ruby Ring', 'normal')))
            self.same([m['kind'] for m in white['mods']], ['implicit'], c.lang, 'белый')
            hidden = c.item('Ruby Ring', 'rare', below=[c.say['unidentified']])
            self.same([m['kind'] for m in self.read(short(hidden))['mods']], ['implicit'], c.lang, 'неопознан')
            stones = self.cat['waystones']
            kinds = [k for k, m in stones['mods'].items() if m['bands'].get(stones['tiers']['8']['band'])][:3]
            full, brief = (self.read(t) for t in (c.stone(8, *kinds), short(c.stone(8, *kinds))))
            self.same(brief['mods'], [], c.lang, 'камень')
            a, b = (waystone.read(self.cat, x) for x in (full, brief))
            self.same([(m.get('fam') or m.get('id'), m.get('values')) for m in b['mods']],
                      [(m.get('fam') or m.get('id'), m.get('values')) for m in a['mods']], c.lang, 'камень')
        self.told(40)

    def test_another_item(self):
        """Тот же предмет — только когда сошлось всё: число, строка, уровень предмета, осквернение. Две подробные копии разных
        вещей простой не помирить."""
        for c in self.clients:
            text = c.item('Ruby Ring', 'rare', 'IncreasedLife', 'ColdResistance')
            full, line = self.read(text), itemcopy.bare_line(short(text).rstrip('\n').split('\n')[-1])
            number = itemcopy.RE_NUM.findall(line)[0]
            for what, other in {'число': line.replace(number, '%d' % (int(number) - 1)),
                                'ещё строка': line + '\n' + c.line('light_radius_+%', 12)[0]}.items():
                self.same(itemcopy.same_item(full, self.read(short(text).replace(line, other))), False, c.lang, what)
            self.same(itemcopy.same_item(full, self.read(short(text.replace(': 75\n', ': 74\n')))), False, c.lang, 'уровень')
            self.same(itemcopy.same_item(full, self.read(short(text).rstrip('\n') + SEP + c.say['corrupted'] + '\n')), False, c.lang, 'осквернён')
        self.told(40)

    def test_an_item_improved_by_an_orb(self):
        """Синее кольцо, которому сфера добавила свойства, — то же самое, какой копией ни сними его до и после: надето оно с того
        же времени. Прежнего свойства на нём нет — другое кольцо."""
        for c in self.clients:
            before = c.item('Ruby Ring', 'magic', 'IncreasedLife')
            for what, kinds, want in (('то же', ('IncreasedLife', 'ColdResistance', 'Strength'), True), ('другое', ('IncreasedMana', 'ColdResistance'), False)):
                after = c.item('Ruby Ring', 'rare', *kinds)
                got = [itemcopy.improved(self.read(a(before)), self.read(b(after))) for a in (str, short) for b in (str, short)]
                self.same(got, [want] * 4, c.lang, what)
        self.told(20)

    def test_a_fraction_of_a_sum(self):
        """Дробные числа игра складывает до округления: «1.3» и «1.3» двух свойств — «2.7» одной строкой, и предмет тот же. Строке,
        которую складывать не с чем, поблажки нет: «1.3» и «1.4» — разные предметы."""
        c = next(c for c in self.clients if c.lang == 'ru')
        line = '{ %s }\n%s\n' % (c.say['uniqueMod'], c.line('base_life_regeneration_rate_per_minute', 1.3)[0])
        for rows, had, numbers in ((line * 2, '2.6', {'2.6': True, '2.7': True, '2.8': False}), (line, '1.3', {'1.3': True, '1.4': False})):
            text = c.unique('Blackheart').rstrip('\n') + SEP + rows
            for number, want in numbers.items():
                brief = self.read(short(text).replace(had, number))
                self.assertIs(itemcopy.same_item(self.read(text), brief), want, number)


class CoinTest(CopyCase):
    """Монета Просперо простой копией: сторон в ней не видно, а план ждёт монету по суффиксу — он узнаётся по строкам."""

    def test_every_suffix(self):
        base = next((b for b in self.cat['bases'].values() if b['class'] == coins.CLASS), None)
        if base is None:
            self.skipTest('монет Просперо в каталоге нет')
        fams = {gen: [f for f in self.cat['mods'].values() if f['gen'] == gen and f.get('lines') and gamedata.tiers(f, base['tags'])]
                for gen in ('prefix', 'suffix')}
        for c in self.clients:
            for i, fam in enumerate(fams['suffix']):
                rows = []
                for f in (fams['prefix'][i % len(fams['prefix'])], fam):
                    rows += ['{ %s }' % c.say[f['gen']].replace('{0}', 'Zz')] + c.lines(f, gamedata.tiers(f, base['tags'])[-1]['vals'])
                text = c.text(base, 'magic', None, [rows])
                full, brief = self.read(text), self.read(short(text))
                self.same([(m['gen'], m['fam']) for m in brief['mods']], [(m['gen'], m['fam']) for m in full['mods']], c.lang, fam['type'])
                self.same((coins.fam_of(full) is not None, itemcopy.same_item(full, brief)), (True, True), c.lang, fam['type'])
        self.told(1000)


class CoinWindowTest(unittest.TestCase):
    """Надетая монета, записанная простой копией, — та же монета плана: её узнают по суффиксу."""
    setUp, tearDown, start, copy = (vars(tm.AppCoinTest)[k] for k in ('setUp', 'tearDown', 'start', 'copy'))

    def test_the_worn_coin_of_the_plan(self):
        """Обе ячейки заняты монетами плана. Ставить вместо них такую же с другим префиксом или монету не из плана окно не зовёт,
        какой копией ни записано надетое."""
        app = self.start()
        cat, at = app.catalog, 100.0
        base = next(b for b in cat['bases'].values() if b['class'] == coins.CLASS)
        first, other = [f for f in cat['mods'].values() if f['gen'] == 'prefix' and f.get('lines') and gamedata.tiers(f, base['tags'])][:2]
        for lang in ('ru', 'de', 'ko'):
            c = Client(cat, lang)

            def coin(prefix, suffix):
                rows = []
                for f in (prefix, cat['mods'][suffix]):
                    rows += ['{ %s }' % c.say[f['gen']].replace('{0}', 'Zz')] + c.lines(f, gamedata.tiers(f, base['tags'])[-1]['vals'])
                return c.text(base, 'magic', None, [rows])

            got = []
            for look in (short, str):
                app.run.worn.clear()
                for n, fam in enumerate((tm.TOX, tm.MERCY), 1):
                    at += 100
                    self.copy(app, look(coin(first, fam)), at)
                    with app.cond:
                        self.assertTrue(app.wear({'row': 'coin:%d' % n}))
                for fam in (tm.TOX, tm.SMITH_ES):
                    at += 100
                    app.copy_pick = None
                    cp = self.copy(app, coin(other, fam), at)
                    got.append([(r['row'], r['answer']['kind'], str(r['answer']['why'])) for r in cp['rows']])
            self.assertEqual(got[:2], got[2:], lang)
            self.assertEqual({kind for rows in got for _row, kind, _why in rows}, {'sell'}, lang)


class WindowTest(tc.NewDeskCase):
    """Окно F2, «Верстак» и «Возможные свойства»: простая копия надета и простая копия — новый предмет."""
    slots = tc.RINGS

    def setUp(self):
        super().setUp()
        self.at = 200.0

    def ring(self, name, *mods):
        return item_text('Кольца', 'Редкий', name, 'Рубиновое кольцо', ilvl=72, extra=[['{ Собственное свойство — Огонь }', OWN_FIRE]],
                         mods=[mod_text(self.cat, *m) for m in mods])

    def good(self):
        return self.ring('Хватка скорби', ('IncreasedLife5',), ('ColdResist4', 23), ('LightningResist4', 23))

    def weak(self):
        return self.ring('Петля воя', ('IncreasedLife2',), ('ColdResist2', 12))

    def ask(self, text):
        """Скопировать предмет: {слот: строка окна} словами страницы."""
        self.at += 10
        self.assertTrue(self.app.take_copy(text, ts=self.at))
        cp = i18n.render(self.app.view('ru')['copy'], 'ru', self.app.names('ru'), plain=True)
        self.answer = cp['answer']
        return {r['slot']: r for r in cp['rows']}

    @staticmethod
    def lines(row):
        """Вердикт и строки: было у героя → станет. У живучести итог героя — сами её числа."""
        return row['verdict'], [(x['id'], x.get('hero', x.get('now')), x.get('heroNew', x.get('new'))) for x in row['st']['lines']]

    def kept(self, slot='ring'):
        return next(e['item'] for k, e in self.app.run.worn.items() if k == herostats.worn_key(slot))

    def test_the_worn_item_is_not_too_weak(self):
        """Надетое записано простой копией — кольцо с собственным свойством и ещё тремя. Кольцо похуже, какой копией его ни
        скопируй, — не лучше: надевать его окно не зовёт."""
        self.wear(short(self.good()), 'ring')
        self.assertFalse(self.kept()['advanced'])
        full, brief = self.ask(self.weak())['ring'], self.ask(short(self.weak()))['ring']
        self.assertEqual((full['verdict'], brief['verdict']), ('worse', 'worse'))
        self.assertNotEqual((full['answer']['kind'], brief['answer']['kind']), ('wear', 'wear'))
        self.wear(self.good(), 'ring')
        self.assertTrue(self.kept()['advanced'])
        self.assertEqual(self.lines(self.ask(self.weak())['ring']), self.lines(full))
        self.assertEqual(self.lines(brief), self.lines(full))

    def test_the_found_item(self):
        """Новый предмет простой копией — те же строки о герое и тот же вердикт: слабый — хуже, сильный — «надеть»."""
        self.wear(self.weak(), 'ring')
        full, brief = self.ask(self.good())['ring'], self.ask(short(self.good()))['ring']
        self.assertEqual((full['verdict'], full['answer']['kind']), ('better', 'wear'))
        self.at += 10
        self.app.desk = None                    # иначе простую копию узнают по подробной, что лежит на «Верстаке»
        fresh = self.ask(short(self.good()))['ring']
        self.assertTrue(itemcopy.short(self.app.copied))
        for row in (brief, fresh):
            self.assertEqual((self.lines(row), row['answer']['kind']), (self.lines(full), 'wear'))

    def test_the_worn_item_in_the_other_copy(self):
        """Надетое узнаётся любой копией. Записано подробной — простая его не обедняет: ступени и стороны остаются; записано
        простой — подробная их добавляет."""
        self.wear(self.good(), 'ring')
        had = json.dumps(self.kept()['mods'], sort_keys=True)
        self.assertEqual(self.ask(short(self.good()))['ring']['verdict'], 'worn')
        self.assertEqual((json.dumps(self.kept()['mods'], sort_keys=True), self.kept()['advanced']), (had, True))
        self.assertFalse(itemcopy.short(self.app.copied))
        self.wear(short(self.weak()), 'ring2')
        self.assertTrue(itemcopy.short(self.kept('ring2')))
        self.assertEqual(self.ask(self.weak())['ring2']['verdict'], 'worn')
        self.assertFalse(itemcopy.short(self.kept('ring2')))
        self.assertEqual({m['gen'] for m in self.kept('ring2')['mods'] if m['kind'] == 'explicit'}, {'prefix', 'suffix'})

    def test_craft_asks_for_the_detailed_copy(self):
        """Префиксов и суффиксов в простой копии не видно: сколько мест свободно, не сказать. Окно, «Верстак» и «Возможные
        свойства» просят подробную копию и не говорят ни «продать», ни «оставить». С подробной ответ — прежний."""
        self.wear(self.good(), 'ring')
        row = self.ask(short(self.weak()))['ring']
        self.assertEqual((row['answer']['kind'], row['answer']['why']), ('uncounted', 'хуже на 8% · ' + WHY))
        self.assertEqual({k: row['craftLine'][k] for k in ('kind', 'answer', 'why')},
                         {'kind': 'short', 'answer': 'Нужна подробная копия', 'why': WHY})
        data = i18n.render(self.app.craft_view('ru'), 'ru', self.app.names('ru'), plain=True)
        self.assertEqual((data['table']['answer']['why'], data['table'].get('cells'), data['mods']['dead']), (WHY, None, 'short'))
        self.assertIsNone(data.get('error'))
        row = self.ask(self.weak())['ring']
        self.assertTrue(row['answer']['why'].startswith('хуже на 8%'), row['answer']['why'])
        self.assertNotIn(WHY, row['answer']['why'])
        self.assertNotEqual(row['craftLine']['kind'], 'short')
        self.assertIsNone(self.app.craft_view('ru')['mods']['dead'])

    def test_the_worn_item_and_craft(self):
        """Надетое записано простой копией: о нём самом — та же просьба, а свободными местами его с находкой не сравнивают."""
        self.wear(short(self.good()), 'ring')
        self.app.desk = None
        self.assertEqual(self.ask(short(self.good()))['ring']['verdict'], 'worn')
        self.assertEqual((self.answer['mode'], self.answer['text']), ('worn', WHY))
        twin = self.ring('Близнец', ('ColdResist4', 23), ('LightningResist4', 23))        # тот же холод и молния, без здоровья
        self.ask(twin)
        with self.app.cond:
            got = self.desk().keep_word('ring', 'ring', self.app.copied)
        self.assertIsNone(got['room'])

    def test_other_items(self):
        """Уникальный и осквернённый: о них и по простой копии всё известно."""
        self.wear(self.good(), 'ring')
        row = self.ask(short(self.weak()).rstrip('\n') + SEP + 'Осквернено\n')['ring']
        self.assertEqual((row['answer']['kind'], row['answer']['why']), ('sell', 'хуже на 8% · осквернён — изменить нельзя'))
        self.assertFalse(itemcopy.short(self.kept()))


class FlaskTest(unittest.TestCase):
    """Флакон простой копией. Собственного свойства у него нет, пометок тоже — все строки обычные; паспорт считает его по ним."""
    setUp, tearDown, start, copy, wear = (vars(tf.AppFlaskTest)[k] for k in ('setUp', 'tearDown', 'start', 'copy', 'wear'))

    def test_the_worn_flask_is_not_too_weak(self):
        """Надет сильный флакон, записанный простой копией. Находка слабее — хуже надетого, и числа те же, что с подробной
        записью: сменить его на худший окно не зовёт."""
        plan = json.loads(self.plan.read_text(encoding='utf-8'))
        plan['stages'][0]['slotStats']['flask-mana'] = {'order': ['flask_mana'], 'sum': ['flask_uses'], 'tie': []}
        self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        app, at = self.start(), 100.0
        for lang in ('ru', 'de', 'ko'):
            words = Client(app.catalog, lang)
            for base, sid in (('Ultimate Life Flask', 'flask_life'), ('Ultimate Mana Flask', 'flask_mana')):
                strong, weak = (words.item(base, 'magic', 'FlaskIncreasedRecoveryAmount', ilvl=n) for n in (75, 20))
                app.run.worn.clear()
                got = []
                for look in (short, str):
                    at += 100
                    self.copy(app, look(strong), at)
                    self.assertTrue(self.wear(app))
                    cp = self.copy(app, weak, at + 50)
                    row = next(r for r in cp['rows'] if r['row'] == cp['pick'])
                    got.append((cp['answer']['kind'], str(cp['answer']['why']), [(x['id'], x['now'], x['new']) for x in row['st']['lines']]))
                self.assertEqual(got[0], got[1], (lang, base))
                self.assertEqual((got[0][0], got[0][1], got[0][2][0][0]), ('sell', 'хуже надетого', sid), (lang, base))


class JewelTest(th.AppCase):
    """Утерянный самоцвет простой копией: ответ в гнезде — тот же, а «оставить» или «продать» без подробной не сказать."""
    SOCKET = th.JewelAnswerTest.SOCKET

    def jewel(self, pct):
        line = self.cat['lang']['ru']['stats']['radius_small:maximum_energy_shield_+%'][0].replace('#', '%d' % pct)
        return item_text('Самоцветы', 'Редкий', 'Проба %d' % pct, 'Утерянный сапфир', ilvl=80, extra=[['Радиус: Маленький']],
                         mods=[th.PREFIX + line, mod_text(self.cat, 'JewelRadiusCastSpeed')])

    def ask(self, text):
        self.at = getattr(self, 'at', 300.0) + 1
        self.app.desk = None
        self.assertTrue(self.app.take_copy(text, ts=self.at))
        for _again in range(5):         # крафт окно досчитывает следующим состоянием
            row = {r['jewel']['node']: r for r in self.app.view()['copy']['rows']}[self.SOCKET]
            if row['answer'] is not None:
                break
        return row

    def test_a_jewel_in_a_socket(self):
        near = th.RadiusTest('test_an_ordinary_jewel_is_the_same_item')
        near.cat, near.tree, near.kinds = self.cat, self.tree, self.kinds
        self.take(self.SOCKET, *near.ring(self.SOCKET, 0, th.SMALL, 'small')[:3])
        self.ask(short(self.jewel(20)))
        self.assertTrue(self.app.wear({'row': 'jewel:' + self.SOCKET}))
        self.app.view()
        self.assertEqual(self.app._dmg[1]['hin']['mods'].get('maximum_energy_shield_+%'), 60)     # три узла по 20%
        full, brief = self.ask(self.jewel(10)), self.ask(short(self.jewel(10)))
        self.assertEqual([(r['verdict'], WindowTest.lines(r)) for r in (brief,)], [(full['verdict'], WindowTest.lines(full))])
        self.assertEqual((full['verdict'], str(full['answer']['why'])), ('worse', 'хуже на 3%'))
        said = [i18n.render(x, 'ru', self.app.names('ru'), plain=True) for x in (brief['answer'], self.app.view()['copy']['answer'])]
        self.assertEqual([(x['kind'], x['why']) for x in said], [('uncounted', 'хуже на 3% · ' + WHY)] * 2)
        self.assertEqual(self.ask(self.jewel(20))['verdict'], 'worn')


class BladeCase(ti.HeroCase):
    """Герой с кинжалом, руной в нём и уроном от «Удара гадюки»."""
    RUNE = ['20% увеличение физического урона (rune)']

    def blade(self, name, *mods):
        return item_text('Кинжалы', 'Редкий', name, 'Простой кинжал', props=self.DAGGER, ilvl=60, extra=[self.RUNE],
                         mods=[mod_text(self.cat, m) for m in mods])

    def look(self, text, slot='weapon'):
        """Скопировать предмет: строка окна словами страницы. Крафт окно досчитывает следующим состоянием."""
        self.at = getattr(self, 'at', 300.0) + 10       # урон героя программа помнит по времени копий надетого
        self.assertTrue(self.app.take_copy(text, ts=self.at))
        for _again in range(5):
            cp = i18n.render(self.app.view('ru')['copy'], 'ru', self.app.names('ru'), plain=True)
            row = next(r for r in cp['rows'] if r['slot'] == slot)
            if row['answer'] is not None:
                break
        return row

    def put(self, text, slot='weapon'):
        self.assertTrue(self.app.wear({'row': self.look(text, slot)['row']}))
        self.app.view()


class DamageTest(BladeCase):
    def test_the_damage_of_the_hero(self):
        """Вход счёта урона (время боя с боссом, мера советов) берёт каждое свойство надетого: у кольца с собственным свойством —
        и прочие три."""
        ring = item_text('Кольца', 'Редкий', 'Проба', 'Рубиновое кольцо', ilvl=72, extra=[['{ Собственное свойство — Огонь }', OWN_FIRE]],
                         mods=[mod_text(self.cat, m) for m in ('AddedPhysicalDamage5', 'IncreasedAccuracy3', 'ColdResist3')])
        got = []
        for look in (short, str):
            self.put(look(self.blade('Жало', 'LocalCriticalMultiplier2', 'LocalAddedPhysicalDamage2')))
            self.put(look(ring), 'ring')
            hin = self.app._dmg[1]['hin']
            got.append([rounded(hin[k]) for k in ('gear', 'mods', 'rows', 'unknown')])
        self.assertEqual(got[0], got[1])
        self.assertEqual(set(got[0][0]), {'attack_minimum_added_physical_damage', 'attack_maximum_added_physical_damage', 'accuracy_rating',
                                          'base_fire_damage_resistance_%', 'base_cold_damage_resistance_%'})


class AdviceTest(BladeCase):
    """Находка по статам — как надетое. Свободные места сами слова не дают (правило автора 30.12.2026): они стоят того, что на них ляжет, —
    это и есть шанс крафта. Поэтому и простая запись надетого, где мест не видно, ответу не мешает."""
    stages = ti.WorthTest.stages
    OLD = 'LocalAddedPhysicalDamage2', 'Dexterity2', 'LifeGainedFromEnemyDeath2'
    WORN = 'у надетого не видно префиксов и суффиксов — скопируйте его через Ctrl+Alt+C'

    def test_a_find_with_more_room(self):
        """Мест на находке больше, а сделать её лучше надетого крафт не может: слово — одного сравнения, «не нужно · почти так же», какой
        копией ни записано надетое."""
        old, new = self.blade('Старый', *self.OLD), self.blade('Новый', *self.OLD[:2])
        for look in (short, str):
            self.put(look(old))
            row = self.look(new)
            self.assertEqual((row['verdict'], row['answer']['kind'], row['answer']['why']), ('same', 'sell', 'почти так же'))
            self.assertEqual((row['craftLine']['kind'], row['craftLine']['hold'], row['craftLine']['why']), ('no', 'sell', 'почти так же'))

    def test_a_find_without_room(self):
        """Мест на находке нет — и крафтить нечего: слово то же, какой копией ни записано надетое."""
        old = self.OLD + ('LocalAddedFireDamage2', 'WeaponElementalDamage2')
        for look in (short, str):
            self.put(look(self.blade('Старый', *old)))
            row = self.look(self.blade('Новый', *old, 'Intelligence2'))
            self.assertEqual((row['verdict'], row['answer']['kind']), ('same', 'sell'))


class WornTest(tc.NewDeskCase):
    """Надетое из простой копии на странице «Крафт»: какой шаг ему нужен, по такой записи не сказать. «Улучшение надетого» называет
    его слот, а не пишет «улучшать нечего»; нужду, которую закрыла бы сущность на нём, ответ окна безнадёжной не зовёт."""

    def tiara(self):
        base = next(b for b in self.cat['bases'].values() if b['name'] == 'Magus Tiara')
        return item_text('Шлемы', 'Волшебный', 'Тиара волшебника надзирателя', props=['Энергетический щит: %d' % base['props']['energy_shield']],
                         mods=[mod_text(self.cat, 'GlobalMinionSpellSkillGemLevel1')])

    def brief(self):
        """Синий шлем героя надет заново — теперь записан простой копией."""
        del self.app.run.worn[herostats.worn_key('helmet')]
        self.app.desk = None
        self.wear(short(self.tiara()))
        self.assertFalse(self.app.run.worn[herostats.worn_key('helmet')]['item'].get('advanced'))

    def page(self):
        data = self.app.craft_view('ru')
        self.assertIsNone(data.get('error'))
        return {r['slot']: r for group in data['slots'].values() for r in group}, {r['id']: r for r in data['needs']}, data.get('unseen')

    def test_the_craft_page_names_the_slot(self):
        full, _needs, _said = self.page()
        self.assertEqual([s for s, r in full.items() if r.get('unseen')], [])
        self.assertIn('сущность изоляции', str(full['helmet']['upgrade']['tool']))
        self.brief()
        rows, _needs, _said = self.page()
        self.assertEqual([s for s, r in rows.items() if r.get('unseen')], ['helmet'])
        self.assertIsNone(rows['helmet']['upgrade'])

    def test_the_needs_name_the_item(self):
        """Сущность на синем шлеме — огню. По простой копии она не названа, и строка под заголовком говорит, на каком предмете есть
        что посмотреть; у подробной копии её нет."""
        means = lambda needs: [f['what'] for f in needs['res_fire']['fixes']]           # noqa: E731
        _rows, full, said = self.page()
        self.assertEqual(means(full), ['essence'])
        self.assertIsNone(said)
        self.brief()
        _rows, needs, said = self.page()
        self.assertNotIn('essence', means(needs))
        self.assertEqual(str(said), 'Шлем · ' + WHY)

    def test_a_need_is_not_called_hopeless(self):
        """Холод закрывает только сущность на синем шлеме: рун и новых предметов под него нет."""
        said = []
        for again in (lambda: None, self.brief):
            again()
            d = self.desk()
            d._rune_cands, d._best_swap, d.new_item_ways = (lambda *a, **k: []), (lambda *a, **k: None), (lambda *a, **k: [])
            for slot in ('body', 'helmet'):         # снимают доспех — шлем остаётся; снимают сам шлем — сущности ставить не на что
                key = herostats.worn_key(slot)
                got = d.hole_answer(('res_cold', 40, 10, 30), key, self.app.run.worn[herostats.worn_key('body')]['item'])
                said.append(str(got['why']))
        self.assertIn('Большая сущность таяния', said[0])
        self.assertEqual(said[1:], ['надёжного способа нет', 'надёжного способа нет · Шлем · ' + WHY, 'надёжного способа нет'])

    def test_only_a_blue_item_takes_an_essence(self):
        """Жёлтому и осквернённому предмету сущность не поставить; чего не даёт снаряжение или сущности шлема, не даст и она:
        простая копия тут ничего не скрыла. Нужду, которую закроет другое, строка не сопровождает."""
        self.brief()
        key = herostats.worn_key('helmet')
        for change, said in (({}, 'Шлем · ' + WHY), ({'rarity': 'rare'}, None), ({'corrupted': True}, None)):
            d = self.desk()
            d.worn = dict(d.worn, **{key: dict(d.worn[key], item=dict(d.worn[key]['item'], **change))})
            got = d.unseen_essence(['spirit', 'res_cold'])
            self.assertEqual(got if got is None else str(got), said, change)
        d = self.desk()
        self.assertIsNone(d.unseen_essence(['spirit']))
        d.no_gear = {'res_cold'}
        self.assertIsNone(d.unseen_essence(['res_cold']))
        near = dict.fromkeys(('res_fire', 'res_cold', 'res_lightning', 'res_chaos'), 75)
        d = self.author_numbers(self.desk(), **dict(near, res_cold=70))
        self.assertGreaterEqual(next(r for r in d.needs() if r['id'] == 'res_cold')['after']['lo'], 75)
        self.assertIsNone(d.unseen_words())
        self.assertEqual(str(self.author_numbers(self.desk(), **dict(near, res_cold=-60)).unseen_words()), 'Шлем · ' + WHY)


class InvestTest(ti.HeroCase):
    """Куда вложить сферу: надетое записано простой копией — программа просит подробную, а не говорит «не подходит»."""

    def test_an_orb_and_the_worn_item(self):
        text = self.dagger('LocalIncreasedPhysicalDamagePercent2', 'LocalAddedPhysicalDamage2', rarity='Редкий')
        self.wear(short(text))
        got = self.ask('Exalted Orb')
        self.assertEqual((got['verdict'], got['why']), ('uncounted', AdviceTest.WORN))
        self.wear(text)
        self.assertNotIn('Ctrl+Alt+C', str(self.ask('Exalted Orb').get('why')))

    def test_what_the_copy_does_not_hide(self):
        """Не подходит по редкости — так и сказано: копия тут ни при чём."""
        self.wear(short(self.dagger('LocalIncreasedPhysicalDamagePercent2')))
        self.assertEqual(self.ask('Exalted Orb')['why'], 'ждёт жёлтую вещь со свободным местом')


class NeedTest(unittest.TestCase):
    """Требования: сила с надетого амулета, какой копией он ни записан. Без неё окно запретило бы сапоги, на которые силы хватает, и
    промолчало бы, что без этого амулета они перестанут работать."""
    setUp, tearDown, wear, answer = (vars(tw.ServerTest)[name] for name in ('setUp', 'tearDown', 'wear', 'answer'))

    def said(self, look):
        cat = tc.current()
        if cat is None:
            self.skipTest('нет каталога данных игры')
        amulet = item_text('Амулеты', 'Редкий', 'Знак бури', 'Лазурный амулет', ilvl=30,
                           extra=[['{ Собственное свойство — Мана }', '+25(20-30) к максимуму маны (implicit)']],
                           mods=[mod_text(cat, 'Strength2', 10), mod_text(cat, 'IncreasedLife2')])
        self.assertTrue(self.app.pick({'node': 'intelligence12', 'attr': 'int'}))       # узел мимо плана назван: сила известна точно
        self.wear(look(amulet), 'slot:amulet:')
        boots = self.answer(tw.GREAVES)
        self.wear(tw.GREAVES, 'slot:boots:')
        other = self.answer(tw.AZURE)
        self.assertEqual((boots['state'], boots['hero']['str'], other['state'], other['lines']),
                         ('ok', {'lo': 22, 'hi': 22}, 'drop', ['перестанет работать «Стальные рифлёные поножи»: сила 21, останется 12']))

    def test_a_short_copy(self):
        self.said(short)

    def test_a_detailed_copy(self):
        self.said(str)


class WordsTest(unittest.TestCase):
    def test_the_page_knows_the_reason(self):
        """Причина «Возможных свойств» и строка раздела «Улучшение надетого» на странице — тем же текстом, что в окне."""
        page = (Path(HERE) / 'static' / 'index.html').read_text(encoding='utf-8')
        self.assertIn("const UNSEEN = T('%s');" % craftdesk.unseen(), page)
        self.assertEqual((str(craftdesk.unseen()), page.count('short: UNSEEN'), page.count('filter(r => r.unseen)')), (WHY, 1, 1))
        self.assertIn('[D.blind, D.unseen].map(', page)


if __name__ == '__main__':
    unittest.main()
