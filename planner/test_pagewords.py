# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Страница говорит на своём языке и названиями, а не кодами. 23 и 24.12.2026 проверки страниц нашли места, где это не так: место
надетой вещи и подсказки путевого камня — по-русски на всех языках, имя вещи — на языке клиента, рецепт узла с амулета и класс
предметов — кодами игры, узлы плана — по-английски на русской странице, коды и служебные записи игры — в списках и отказах
«Редактора». Тест стоит на каждом таком месте. Код страниц без браузера не выполняется: его тесты читают текстом.

Запуск: python -m unittest planner.test_pagewords"""
import functools
import itertools
import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = Path(HERE).parent
sys.path.insert(0, HERE)
import anoint  # noqa: E402
import core  # noqa: E402
import craftcore  # noqa: E402
import gamedata  # noqa: E402
import i18n  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import itemtext  # noqa: E402
import lang_pages  # noqa: E402
import places  # noqa: E402
import server  # noqa: E402
import test_craftdesk  # noqa: E402
import test_gamewords  # noqa: E402
import treeplan  # noqa: E402
import waystone  # noqa: E402

CYR = re.compile('[А-Яа-яЁё]')
PAIR = re.compile(r'(.+) \(([^()]+)\)')                               # «Чёрное пламя (Blackflame)»
LANGS = tuple(x['code'] for x in i18n.languages())                    # языки страниц; русский — язык кода
OTHER = tuple(x for x in LANGS if x != i18n.SOURCE)
OWN = ('ja', 'ko', 'th')                                              # своя письменность: английское слово видно сразу
CAT = gamedata.load(ROOT / 'catalog' / 'data')
WHOLE = bool(CAT and CAT.get('stats') and CAT.get('emotions') and gamedata.names_pack(CAT, i18n.SOURCE))
WHY = 'каталога данных игры с названиями на её языках нет'
STATIC = Path(HERE) / 'static'
ADMIN = (STATIC / 'admin.html').read_text(encoding='utf-8')
INDEX = (STATIC / 'index.html').read_text(encoding='utf-8')


def source(name):
    return (Path(HERE) / name).read_text(encoding='utf-8')


@functools.lru_cache(None)
def names_of(lang):
    return None if lang == i18n.SOURCE else i18n.Names(lang, CAT, {}, gamedata.names_pack(CAT, lang))


def shown(x, lang):
    """x так, как его покажет страница на языке lang."""
    return i18n.to(x, lang, names_of(lang))


def out(x, lang):
    """Данные x, какими их получает страница на языке lang: JSON туда и обратно."""
    return json.loads(json.dumps(i18n.render(x, lang, names_of(lang), plain=True), ensure_ascii=False))


@functools.lru_cache(None)
def geo_of(kind):
    return treeplan.load_geo(STATIC / (kind + '.json'))


def node_word(lang, nid, en):
    """Название узла дерева на странице: слово таблиц игры этого языка, а где их нет — английское."""
    return ((gamedata.names_pack(CAT, lang) or {}).get('nodes') or {}).get(nid) or en if lang != 'en' else en


def class_word(lang, cid):
    """Класс предметов словом клиента этого языка («Ringe»); по-английски — в единственном числе, как на всей странице («Ring»)."""
    return gamedata.class_codes(CAT).get(cid, cid) if lang == 'en' else next(w for w, c in CAT['lang'][lang]['classes'].items() if c == cid)


def item(name, base_en, cls, lang='en', rarity='normal', line=None, **more):
    """Предмет, каким его узнаёт программа (itemcopy.identify): имя и база — строками клиента языка lang."""
    return dict({'name': name, 'base': line or name, 'base_en': base_en, 'cls_id': cls, 'cls': cls, 'rarity': rarity, 'lang': lang,
                 'mods': [], 'tags': [], 'ilvl': 40, 'at': 1.0}, **more)


# --- «Игра» и окно F2 -------------------------------------------------------------------------------

LOG = ['2026/11/11 20:07:03 1 a [DEBUG Client 1] Generating level 1 area "G1_1" with seed 1',
       '2026/11/11 20:07:03 1 a [INFO Client 1] [SCENE] Set Source [Берег реки]',
       '2026/11/11 20:09:00 1 a [INFO Client 1] : Проба (Чародейка) достигает 50 уровня',
       '2026/11/11 20:10:55 1 a [DEBUG Client 1] Generating level 2 area "G1_2" with seed 5',
       '2026/11/11 20:10:56 1 a [INFO Client 1] [SCENE] Set Source [Клирфелл]']
STEPS = [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'}, {'id': 'clearfell', 'zone': 'G1_2', 'name': 'Клирфелл'},
         {'id': 'maps', 'zone': 'G_Endgame_Town', 'name': 'Выход на карты'}]


@unittest.skipUnless(WHOLE, WHY)
class WornPlaceTest(unittest.TestCase):
    """Место надетой вещи («Нательный доспех», «Кольцо 1») — на языке страницы: в окне F2 и на плитке надетого."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        (root / 'Client.txt').write_text('\n'.join(LOG) + '\n', encoding='utf-8')
        (root / 'plan.json').write_text(json.dumps({
            'steps': STEPS, 'goals': [], 'tree': {'phases': [{'id': 'none', 'name': 'Без узлов', 'nodes': []}]},
            'stages': [{'id': 'all', 'name': 'Общий', 'tree': 'none', 'kind': 'int_armour',
                        'stats': {'order': [], 'sum': ['life', 'res_cold'], 'tie': []}}]}, ensure_ascii=False), encoding='utf-8')
        self.app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs')
        with self.app.cond:
            self.app.load_plan()
            self.app.poll_log(initial=True)
            self.app.attach_run()

    def copy(self, text, ts):
        self.assertTrue(self.app.take_copy(text, ts=ts))
        until = time.time() + 120
        while True:
            with self.app.cond:
                cp = self.app.view(bosses=False)['copy']
            if not cp.get('pending') or time.time() > until:
                return cp
            time.sleep(0.05)

    def test_every_language_names_the_place(self):
        text = '\n'.join(['Класс предмета: Нательные доспехи', 'Редкость: Обычный', CAT['lang']['ru']['bases']['Full Plate'], '--------',
                          'Уровень предмета: 12', ''])
        cp = self.copy(text, 100.0)
        with self.app.cond:
            self.assertTrue(self.app.wear({'row': cp['pick'] or cp['rows'][0]['row']}))
        cp = self.copy(text, 200.0)                       # та же вещь ещё раз — «надето · Нательный доспех»
        self.assertEqual(cp['answer'].get('mode'), 'worn')
        places_ru = set(places.NAMES.values())
        for lang in OTHER:
            with self.app.cond:
                state = json.loads(self.app.view_json(lang))
            said = state['copy']['answer']
            self.assertFalse([k for k, v in said.items() if isinstance(v, str) and v in places_ru], (lang, said))
            self.assertEqual(said['slotName'], shown('Нательный доспех', lang), lang)
            self.assertFalse(CYR.search(said['slotName']), (lang, said['slotName']))
        self.assertEqual(cp['answer']['slotName'], 'Нательный доспех')                    # по-русски — слово плана, как и было

    def test_the_page_shows_the_name_not_the_key(self):
        """Под ключом slot — код места (i18n.KEEP его не переводит), название — slotName: его страница и показывает."""
        self.assertNotRegex(INDEX, r"esc\(a\.slot( \|\| '')?\)|»', a\.slot\)")
        self.assertEqual(len(re.findall(r'a\.slotName', INDEX)), 4)

    def test_a_node_from_another_item(self):
        """Узел с предмета, который не амулет, — тоже: у места и код, и название, каждое под своим ключом."""
        tree = {'versions': [{'id': 'v', 'name': 'Версия', 'nodes': [], 'items': [{'id': 'd', 'slot': 'body'}]}]}
        found = [{'name': 'D', 'ids': ['d'], 'key': 'body/', 'amulet': False}]
        geo = {'name': {'d': 'Узел'}, 'en': {'d': 'Node'}, 'kind': {'d': 'n'}, 'adj': {}}
        rows = anoint.view(found, tree, {}, None, geo, 'ru', {'body': 'Нательный доспех'})
        self.assertTrue(rows)
        for lang in OTHER:
            self.assertEqual({r.get('slotName') for r in out(rows, lang)}, {shown('Нательный доспех', lang)}, lang)


# шапка копии путевого камня и строка уровня предмета — клиентов en и de
STONE = {'en': 'Item Class: Waystones\nRarity: %s', 'de': 'Gegenstandsklasse: Wegsteine\nSeltenheit: %s'}
ILVL = {'en': 'Item Level', 'de': 'Gegenstandsstufe'}


@unittest.skipUnless(WHOLE, WHY)
class ItemWordsTest(unittest.TestCase):
    """Имя, база и класс вещи — на языке страницы, на каком бы языке ни был клиент игрока."""
    BLACKFLAME = item('Blackflame', 'Amethyst Ring', 'Ring', rarity='unique', line='Amethyst Ring')

    @classmethod
    def setUpClass(cls):
        itemcopy.use_catalog(CAT)                             # подписи копии всех клиентов: программа ставит их при запуске
        cls.addClassCleanup(itemcopy.use_catalog, None)       # прочим проверкам — встроенные подписи

    def words(self, x, lang):
        """Имя и база в окне F2 — как их отдаёт сравнение вещей (itemcopy.compare)."""
        with mock.patch.object(itemcopy, '_CAT', CAT):
            cp = out(itemcopy.compare({'slots': [], 'goals': []}, {'rows': []}, x), lang)
        return [cp['name'], cp['base']]

    def test_unique_item(self):
        """«Blackflame» с английского клиента: по-русски — «Чёрное пламя», по-немецки — его немецкое имя; база — тоже."""
        ru = item('Чёрное пламя', 'Amethyst Ring', 'Ring', lang='ru', rarity='unique', line='Кольцо с аметистом')
        de = CAT['lang']['de']
        name = next(loc for loc, en in de['uniques'].items() if 'Blackflame' in ([en] if isinstance(en, str) else en))
        for x in (self.BLACKFLAME, ru):
            self.assertEqual(self.words(x, 'ru'), ['Чёрное пламя', 'Кольцо с аметистом'], x['lang'])
            self.assertEqual(self.words(x, 'en'), ['Blackflame', 'Amethyst Ring'], x['lang'])
            self.assertEqual(self.words(x, 'de'), [name, de['bases']['Amethyst Ring']], x['lang'])

    def test_base_of_another_client(self):
        """Обычная вещь английского клиента на русской странице и на остальных: название базы — их языка."""
        for lang in LANGS:
            want = CAT['lang'][lang]['bases'].get('Full Plate', 'Full Plate') if lang != 'en' else 'Full Plate'
            self.assertEqual(self.words(item('Full Plate', 'Full Plate', 'Body Armour'), lang), [want, want], lang)

    def test_name_the_client_made_up_stays(self):
        """Имя редкого складывает клиент из случайных слов: перевода у него нет. Строка со словами свойств — на странице своего
        клиента, на другой — база вещи."""
        rare = item('Гнев Клыка', 'Full Plate', 'Body Armour', lang='ru', rarity='rare', line=CAT['lang']['ru']['bases']['Full Plate'])
        self.assertEqual(self.words(rare, 'de'), ['Гнев Клыка', CAT['lang']['de']['bases']['Full Plate']])
        magic = item('Крепкие латы кита', 'Full Plate', 'Body Armour', lang='ru', rarity='magic')
        self.assertEqual((self.words(magic, 'ru')[0], self.words(magic, 'en')[0]), ('Крепкие латы кита', 'Full Plate'))

    def test_every_place_asks_the_same_words(self):
        """Окно F2, плитка надетого, «Верстак» и строки «уйдёт: …» берут имя, базу и класс из одного места, а не из копии."""
        for name, call in (('server.py', 'self._copy_head(item)'), ('craftdesk.py', 'gamedata.item_words(self.cat, item)'),
                           ('herostats.py', 'gamedata.item_words(cat, item)'), ('wearcheck.py', 'gamedata.base_word(cat, it)'),
                           ('jewels.py', 'gamedata.item_title(cat, ')):
            self.assertIn(call, source(name), name)
        with mock.patch.object(itemcopy, '_CAT', CAT):
            cp = itemcopy.compare({'slots': [], 'goals': []}, {'rows': []}, self.BLACKFLAME)
        for lang in LANGS:
            self.assertEqual(out(cp, lang)['cls'], class_word(lang, 'Ring'), lang)            # по-английски — словом страницы

    def test_class_that_is_not_in_the_plan(self):
        """«класс «LifeFlask» не из плана» — словом клиента на языке страницы."""
        text = 'Item Class: Life Flasks\nRarity: Normal\nLesser Life Flask\n--------\nItem Level: 12\n'
        with mock.patch.object(itemcopy, '_CAT', CAT):
            cp = itemcopy.compare({'slots': [{'id': 'ring', 'name': 'Кольцо', 'classes': ['Ring']}], 'goals': []}, {'rows': []},
                                  dict(itemcopy.identify(CAT, itemcopy.parse(text)), at=1.0))
        for lang in LANGS:
            note = out(cp, lang)['note']
            self.assertIn(class_word(lang, 'LifeFlask'), note, lang)
            self.assertNotIn('LifeFlask', note, lang)

    def test_waystone(self):
        """Путевой камень английского клиента на русской странице и немецкого — на английской; имя редкого — как в клиенте."""
        en = 'Waystone (Tier 5)'
        ru, de = (gamedata.client_name(CAT, x, en) for x in ('ru', 'de'))
        self.assertTrue(CYR.search(ru))

        def said(client, head, line, lang):
            text = '\n'.join([STONE[client] % head, line, '--------', '%s: 70' % ILVL[client], ''])
            return out(waystone.read(CAT, itemcopy.parse(text)), lang)['name']
        self.assertEqual([said('en', 'Normal', en, x) for x in ('ru', 'de', 'en')], [ru, de, en])
        self.assertEqual([said('de', 'Normal', de, x) for x in ('ru', 'de', 'en')], [ru, de, en])
        self.assertEqual(said('en', 'Rare', 'Blight Grave\n' + en, 'ru'), 'Blight Grave')

    def test_waystone_property_the_program_does_not_know(self):
        """Свойство, которого среди свойств камней нет, окно камня зовёт строкой игры на языке страницы: и одну строку, и две. Строка,
        которой игра не знает, остаётся словами клиента."""
        odd = [('map_monsters_area_of_effect_+%', 20), ('map_monsters_shock_chance_+%', 15)]
        line = {lang: [itemstats.game_line(CAT, k, v, lang) for k, v in odd] for lang in LANGS}
        for client in LANGS:
            c = itemtext.Client(CAT, client)
            one, two = c.stone(4, 'MapMonsterDamageAsFire', odd=odd[:1]), c.stone(4, odd=odd[:1]).rstrip('\n') + '\n' + line[client][1] + '\n'
            for lang in LANGS:
                for text, want in ((one, line[lang][0]), (two, ' / '.join(line[lang])), (one.replace(line[client][0], 'Qx 20 zz'), 'Qx 20 zz')):
                    stone = waystone.read(CAT, itemcopy.parse(text))
                    got = waystone.judge(CAT, None, stone, 70, lang=lang)['rows']
                    self.assertEqual([r['label'] for r in got if not r['fam']], [want], (client, lang))
        # каталога данных игры нет — свойство зовётся словами клиента
        got = waystone.judge(None, None, waystone.read(CAT, itemcopy.parse(two)), 70, lang='ru')['rows']
        self.assertEqual([r['label'] for r in got], [' / '.join(line[client])])


@unittest.skipUnless(WHOLE, WHY)
class ItemLineTest(unittest.TestCase):
    maxDiff = None
    """Строка предмета, которой сравнение не считает («не в счёт: …», «уйдёт: …»), и строка части в подсказке паспорта — на языке
    страницы, на каком бы языке ни был клиент игрока: строкой игры с теми же числами (itemcopy.line_on)."""
    setUp, copy = WornPlaceTest.setUp, WornPlaceTest.copy
    KEYS = (('ascendancy_titan_damage_reduction_rating_from_body_armour_+%_final', 20), ('gain_%_life_from_body_es', 15),
            ('light_radius_+%', 12), ('light_radius_+%', -12), ('base_self_freeze_duration_-%', 30), ('base_fire_damage_resistance_%', 25))

    def test_every_client_and_page(self):
        """Строка клиента говорит на другой странице то же, что пишет там игра: увеличение, уменьшение, «меньше — лучше»."""
        for key, v in self.KEYS:
            line = {lang: itemstats.game_line(CAT, key, v, lang) for lang in LANGS}
            for client in LANGS:
                self.assertTrue(line[client], (key, client))
                for lang in LANGS:
                    want = line[lang] if lang == client else ' '.join(line[lang].split())
                    self.assertEqual(itemcopy.line_on(CAT, client, line[client], lang), want, (key, v, client, lang))
        self.assertEqual(itemcopy.line_on(CAT, 'en', 'A line the game does not have: 7', 'ru'), 'A line the game does not have: 7')
        self.assertEqual(itemcopy.line_on(CAT, None, '+20 to Strength', 'ru'), '+20 to Strength')       # язык копии не известен

    def test_every_property_of_the_game(self):
        """Каждая строка, что бывает на предмете, — семейства свойств, сущности, очернённое, ремесленное, вставки, неявные — у любого клиента
        говорит на странице любого языка то же, что пишет там игра, со своим «+». Одними словами клиент пишет и разные свойства. Чьё оно,
        у свойства с семейством известно; у прочих предмет этого не говорит. Строка двойника встаёт у двух — с тем же смыслом. Строка,
        которой игра на язык страницы не перевела, там английская: у английского клиента это сама копия."""
        lines, twins, words = {}, {}, lambda key, lang: {itemstats.norm(x) for x in CAT['lang'][lang]['stats'].get(key) or ()}
        for rec in itemstats._item_recs(CAT):
            spans = dict(zip(rec.get('stats') or [x[0] for x in rec.get('st') or ()],
                             rec['mods'][0]['vals'] if rec.get('mods') else rec.get('vals') or [x[1:] for x in rec.get('st') or ()]))
            for key, fmt in itertools.zip_longest(rec.get('lines') or (), rec.get('fmt') or ()):
                if all(x in spans for x in key.split()):
                    nums = [spans[x][0] if isinstance(spans[x], (list, tuple)) else spans[x] for x in key.split()]
                    lines.setdefault(key, ([v * gamedata.way(CAT, x) for x, v in zip(key.split(), nums)], rec['lines'] if rec.get('mods') else None,
                                           str(fmt).startswith('+')))
        self.assertGreater(len(lines), 700)
        for key, (nums, keys, plus) in lines.items():
            line = {lang: ' '.join(itemstats.write_line(CAT, key, nums, lang)[0].split()) for lang in LANGS}
            self.assertTrue(not plus or re.search('[+-]', line['en']), key)
            for client in LANGS:
                for lang in LANGS:
                    got = itemcopy.line_on(CAT, client, line[client], lang, keys or ())
                    same = CYR.search(line[client]) is None and words(key, lang) <= words(key, client)
                    want = line[client] if same else line[lang]
                    if key == 'ambushing_strikes_are_lunaris_boosted' and lang == 'fr':     # у игры там по ошибке фраза другого
                        want = line[client]                                                 # свойства, с процентом: его копия не называет
                    if keys or got == line[client]:
                        self.assertEqual(got, want, (key, client, lang))
                    elif got != want:
                        twins.setdefault(key, (client, lang, got, want))
        self.assertLessEqual(set(twins), {'base_all_attributes', 'local_culling_strike'}, twins)

    def test_property_is_known_by_its_family(self):
        """Урон, что похищает атака самим оружием, и урон, что похищает герой, русский клиент пишет одними словами, а английский — разными.
        Чьё свойство, известно по предмету (lines_on): и строке с пределом броска, и без него."""
        c = itemtext.Client(CAT, 'ru')
        for base, kind, key in (('Glass Shank', 'LifeLeechLocalPermyriad', 'local_life_leech_from_physical_damage_permyriad'),
                                ('Stocky Mitts', 'LifeLeechPermyriad', 'base_life_leech_from_physical_attack_damage_permyriad')):
            item = itemcopy.identify(CAT, itemcopy.parse(c.item(base, 'rare', kind)))
            line = next(m['lines'][0] for m in item['mods'] if m.get('fam'))
            bare, on = itemcopy.RE_RANGE.sub('', line), itemcopy.lines_on(CAT, item, 'en')
            want = itemstats.game_line(CAT, key, itemcopy.stat_line(bare)['values'][0], 'en')
            self.assertNotEqual(line, bare)
            self.assertEqual((on(bare), itemcopy.RE_RANGE.sub('', on(line)), len(itemcopy.RE_RANGE.findall(on(line)))), (want, want, 1))
            self.assertEqual(itemcopy.lines_on(CAT, item, 'ru')(line), line)
        # на одной монете бывают оба свойства, и японский клиент пишет их одними словами: которое — говорит только семейство
        coin, line = next(b for b in CAT['bases'].values() if b['name'] == "Prospero's Coin"), 'エナジーシールドリチャージレートが12%増加する'
        for key, want in (('energy_shield_recovery_rate_+%', '12% increased Energy Shield Recovery rate'),
                          ('energy_shield_recharge_rate_+%', '12% increased Energy Shield Recharge Rate')):
            fam = next(k for k, f in CAT['mods'].items() if f['lines'] == [key] and any(gamedata.fits(m, coin['tags']) for m in f['mods']))
            item = {'lang': 'ja', 'base_en': coin['name'], 'cls_id': coin['class'], 'tags': coin['tags'],
                    'mods': [{'kind': 'explicit', 'fam': fam, 'lines': [line]}]}
            self.assertEqual(itemcopy.lines_on(CAT, item, 'en')(line), want)

    def test_rolls_and_signs_stay(self):
        """Пределы броска, «+» и минус — как в копии: у двух чисел — у каждого свои, у «меньше — лучше» — с его знаком; «+», которого
        каталог у строки не знает, — тоже. Две строки игры одними словами — та, что бывает на предмете."""
        for text, want in (
                ('+62(60-79) к максимуму здоровья', '+62(60-79) to maximum Life'),
                ('Добавляет от 3(2-5) до 9(7–10) физического урона к атакам', 'Adds 3(2-5) to 9(7-10) Physical Damage to Attacks'),
                ('20(22-20)% уменьшение используемого количества зарядов флакона', '20(22-20)% reduced Flask Charges used'),
                ('Регенерация 8,5(6,1-9) здоровья в секунду', '8.5(6.1-9) Life Regeneration per second'),
                ('+2 к уровню всех камней умений приспешников', '+2 to Level of all Minion Skills'),
                ('+7(7-10)% к сопротивлению всем стихиям', '+7(7-10)% to all Elemental Resistances'),
                ('+30(30-34) к духу', '+30(30-34) to Spirit'),
                ('-15(-20--10)% к сопротивлению огню', '-15(-20--10)% to Fire Resistance'),
                ('+1 к максимуму зарядов выносливости', '+1 to Maximum Endurance Charges')):       # бывает только у уникальных
            self.assertEqual(itemcopy.line_on(CAT, 'ru', text, 'en'), want)
            self.assertEqual(itemcopy.line_on(CAT, 'en', want, 'ru'), text.replace('–', '-').replace(',', '.'))
        for client, text, lang, want in (
                ('en', 'Has 2 Charm Slots', 'ru', 'Имеет 2 ячейки для оберегов'),
                ('en', '+1 Charm Slot', 'de', '+1 Phiolen-Platz'),                                      # один — иным словом, чем много
                ('de', 'Hat 3 Fassungen', 'ru', 'Имеет гнезд: 3'),
                ('en', '+0(0-30) to maximum Life', 'ru', '+0(0-30) к максимуму здоровья'),              # ноль игра пишет с плюсом
                ('en', '-1 to all Attributes per Level', 'ru', '-1 ко всем характеристикам за уровень'),        # число — с обратным знаком
                ('ru', 'Добавляет от 3(2-4) до 3(3-6) физического урона', 'en', 'Adds 3(2-4) to 3(3-6) Physical Damage'),     # пределы — по местам
                # португальский клиент пишет «больше» плюсом, а «меньше» минусом: предел броска при нём — без минуса
                ('pt', 'ㅤ+53(49-61)% de dano físico mágico', 'en', '53(49-61)% more Spell Physical Damage'),
                ('en', '53(49-61)% more Spell Physical Damage', 'pt', 'ㅤ+53(49-61)% de dano físico mágico'),
                ('pt', 'ㅤ-5(5-4)% de dano sofrido, se em vida baixa', 'ru', 'На 5(5-4)% меньше получаемого урона при малом количестве здоровья'),
                ('pt', 'Você e aliados em sua presença têm +10(10-14)% de velocidade de recarga', 'en',
                 'You and Allies in your Presence have 10(10-14)% increased Cooldown Recovery Rate'),
                ('pt', '+12(12-16)% à resistência a dano de fogo e frio', 'en', '+12(12-16)% to Fire and Cold Resistances'),
                # числа в строке нет: на другом языке — тоже, если такая строка у игры есть, и процента строка не выдумывает
                ('en', 'Slam Skills you use yourself cause an additional Aftershock', 'de',
                 'Hieb-Fertigkeiten, die Ihr selbst benutzt, erzeugen ein zusätzliches Nachbeben'),
                ('en', 'No Physical Damage', 'ru', 'Не наносит физический урон'),
                # число самой фразы: игра сменила его раньше каталога — на другом языке стояло бы прежнее, и строка остаётся словами клиента
                ('en', 'Gain Guard for 4 seconds equal to 12% of Damage Blocked', 'ru', 'Дарует оборону на 4 секунды в размере 12% от заблокированного урона'),
                ('en', 'Gain Guard for 5 seconds equal to 12% of Damage Blocked', 'ru', 'Gain Guard for 5 seconds equal to 12% of Damage Blocked')):
            self.assertEqual(itemcopy.line_on(CAT, client, text, lang), want, (client, text))
        # предел стоит у своего числа, а скобка с пределом без числа перед ней числом не считается — как и в самой строке (stat_line)
        for text, marks in (('Qx (5-9) zz +3(2-4) to -30(-30--20) yy 7', [(True, (2, 4)), (False, (30, 20)), (False, None)]),
                            ('Adds 8,5(6,1-9) to 12', [(False, (6.1, 9)), (False, None)])):
            self.assertEqual((itemcopy._marks(text), len(itemcopy.stat_line(text)['values'])), (marks, len(marks)))
        # сама запись строки (itemstats.write_line): −100 — своей фразой; на турецком «больше» и «меньше» здоровья — одна фраза, и у «больше»
        # минуса в ней нет; «+» — и у собственного свойства базы
        for key, v, lang, want in (('local_strength_requirement_+%', -100, 'en', 'No Strength Requirement'),
                                   ('vivisection_maximum_life_+%_final', 5, 'tr', '%5 daha fazla maksimum can'),
                                   ('local_all_attributes_-_per_level', 1, 'en', '-1 to all Attributes per Level'),
                                   ('base_maximum_ward', 300, 'ru', '+300 к максимуму рунического барьера')):
            self.assertEqual(itemstats.game_line(CAT, key, v, lang), want)
        self.assertEqual(itemstats.write_line(CAT, 'base_maximum_life', [0], 'ru', say=lambda _n, _lo, _hi: '+0(0-30)'),
                         ('+0(0-30) к максимуму здоровья', '+# к максимуму здоровья', [0.0]))
        self.assertEqual(itemcopy.line_on(CAT, 'ja', '品質の最大値 +20%', 'en'), '+20% to Maximum Quality')         # без «+» — «равно 20%»

    def test_the_game_says_the_same(self):
        """Строка обычного свойства, какой её пишет клиент любого языка (описания свойств самой игры, а не слой языка программы), на
        странице говорит то же, что пишет там игра: та же строка, те же числа и знаки. Слово при числе — «секунду» или «секунд(-ы)» — у
        программы одно на все числа."""
        game = test_gamewords.world()
        if not game:
            self.skipTest('описаний свойств игры нет')
        signs, pages, seen, exact = re.compile(r'[-+](?=\d)'), ('en', 'ru'), set(), 0
        for _name, key, fam, raw, _nums in game.tiers():
            line = {lang: ' '.join((game.said(key, lang, raw) or '').split()) for lang in CAT['lang']}
            for client in line:
                for lang in pages:
                    if client == lang or not line[client] or (key, client, lang, line[client]) in seen:
                        continue
                    seen.add((key, client, lang, line[client]))
                    got, at = itemcopy.line_on(CAT, client, line[client], lang, fam['lines']), (key, client, lang)
                    exact += got == line[lang]
                    if got != line[lang]:
                        self.assertEqual(*(test_gamewords.read(CAT, lang, x, (key,)) for x in (got, line[lang])), at)
                        if key != 'attack_critical_strike_multiplier_+':         # «+» русской строки: в каталоге знак один на все языки
                            self.assertEqual(*(signs.findall(x) for x in (got, line[lang])), at)
        self.assertGreater(len(seen), 25000)
        self.assertGreater(exact / len(seen), 0.995)

    def test_property_is_known_by_its_item(self):
        """Собственное свойство базы и вставка в гнезде: своего семейства у них нет, а чья это строка, говорит сам предмет — его база и
        вставки, что в него идут. Без него похищение здоровья оружием русский клиент не отличил бы от похищения героем."""
        bases, twins, seen = CAT['bases'].values(), {}, 0
        cases = [('implicit', b, CAT['implicits'].get(mid) or {}) for b in bases for mid in b.get('implicits') or ()]
        for a in CAT['augments'].values():
            for category, body in (a.get('on') or {}).items():
                base = next((b for b in bases if gamedata.augment_fits(category, b['class'], b['tags'], a['on'])), None)
                cases += [('rune', base, body)] if base and body.get('vals') else []
        for kind, base, rec in cases:
            spans = dict(zip(rec.get('stats') or (), rec.get('vals') or ()))
            for key in rec.get('lines') or ():
                nums = [x[1] if isinstance(x, (list, tuple)) else x for x in map(spans.get, key.split())]
                if not any(nums):
                    continue
                line = {lang: ' '.join(itemstats.write_line(CAT, key, nums, lang)[0].split()) for lang in ('ru', 'en', 'de', 'ko', 'pt')}
                for client in ('ru', 'ko', 'pt'):
                    item = {'lang': client, 'base_en': base['name'], 'cls_id': base['class'], 'tags': base['tags'], 'rarity': 'rare',
                            'mods': [{'kind': kind, 'fam': None, 'lines': [line[client]]}]}
                    seen += 1
                    for lang in ('en', 'de'):
                        got = itemcopy.lines_on(CAT, item, lang)(line[client])
                        if got != line[lang]:
                            twins.setdefault((key, kind), (base['name'], client, got, line[lang]))
        self.assertGreater(seen, 2000)
        self.assertFalse(twins)

    def test_a_line_of_a_unique_item(self):
        """У уникального предмета семейств нет: строка, что бывает только на другом классе («Unblockable» — у кистеня), — не его."""
        shown = lambda en, client, key, v, lang: [            # noqa: E731
            itemcopy.lines_on(CAT, item, lang)(m['lines'][0]) for item in [itemcopy.identify(CAT, itemcopy.parse(
                itemtext.Client(CAT, client).unique(en, (key, v))))] for m in item['mods'] if m['kind'] == 'unique']
        cls = lambda *names: sorted(n for n, u in CAT['uniques'].items() if u['class'] in names)[0]         # noqa: E731
        self.assertEqual(shown(cls('Helmet'), 'ko', 'cannot_block', 1, 'en'), ['Cannot Block'])
        self.assertEqual(shown(cls('Ring'), 'ru', 'base_life_leech_from_physical_attack_damage_permyriad', 5, 'en'),
                         ['Leech 5% of Physical Attack Damage as Life'])
        self.assertEqual(shown(cls('Sword'), 'ru', 'local_life_leech_from_physical_damage_permyriad', (5, 9), 'en'),
                         ['Leeches 5(5-9)% of Physical Damage as Life'])

    def test_a_property_only_unique_items_have(self):
        """Строки, какие бывают лишь у уникальных предметов этой игры, у уникальных перчаток на обмотках для рук и у самих обмоток:
        до 25.12.2026 каталог их не знал, и на странице другого языка стояли слова клиента. Слова здесь — самой игры."""
        for en, ru, de in (
                ('No Mana Recovery', 'Не восстанавливает ману', 'Keine Manawiederherstellung'),
                ('+1(1-3) to Level of all Physical Skills', '+1(1-3) к уровню всех физических камней умений', '+1(1-3) zur Stufe aller physischen Fertigkeiten'),
                ('Attacks Gain 25(20-30)% of damage as Extra damage of a random Element',
                 'Атаки наносят 25(20-30)% от урона в виде дополнительного урона от случайной стихии',
                 'Angriffe verursachen 25(20-30)% des Schadens als extra Schaden eines zufälligen Elements'),
                ('Has +1 to maximum Runic Ward per 2 player levels', '+1 к максимуму рунического барьера за каждые 2 уровня игрока',
                 'Hat +1 zu maximalem Runenschutz pro 2 Spielerstufen')):
            for client, text in (('en', en), ('ru', ru), ('de', de)):
                self.assertEqual([itemcopy.line_on(CAT, client, text, lang) for lang in ('en', 'ru', 'de')], [en, ru, de], client)
        # собственное свойство базы, рядом с которым игра держит скрытое число: доля урона молнией, требование уровня
        own = {b['name']: [key for mid in b.get('implicits') or () for key in (CAT['implicits'].get(mid) or {}).get('lines') or ()]
               for b in CAT['bases'].values()}
        self.assertEqual({n: own[n] for n in ('Voltfang Talisman', 'Blackfire Crossbow', 'Charged Dirk', 'Fists of Stone', 'Ember Greataxe')}, {
            'Voltfang Talisman': ['shock_effect_+%'], 'Blackfire Crossbow': ['local_blackfire_implicit_ignite_duration_+%_final'],
            'Charged Dirk': ['local_impales_are_electrified'], 'Ember Greataxe': [],
            'Fists of Stone': ['local_hand_wraps_evasion_rating_per_2_levels', 'local_hand_wraps_energy_shield_per_2_levels']})

    def test_a_line_of_several_messages(self):
        """Свойство из нескольких сообщений — словами страницы целиком: одно число в нём бывает дважды; слова бывают разные по числу,
        которого в строке нет (какая земля, огонь ли это, чьё войско); у второго сообщения пары, где первое — целая строка другого
        свойства, своей записи в каталоге нет. До 25.12.2026 такие строки оставались словами клиента."""
        for en, ru, de in (
                ('Alternating every 5 seconds: 100% increased Armour 100% increased Evasion Rating',
                 'Меняется каждые 5 секунд: 100% увеличение брони 100% увеличение уклонения',
                 'Wechselt alle 5 Sekunden: 100% erhöhte Rüstung 100% erhöhter Ausweichwert'),
                ('Wind Skills which can be boosted by Elemental Ground Surfaces count as being boosted by Shocked Ground',
                 'Умения ветра, подпитывающиеся стихийной землей, считаются подпитанными заряженной землей',
                 'Wind-Fertigkeiten, die durch elementare Bodenflächen verstärkt werden können, zählen so, als ob sie durch schockenden Boden '
                 'verstärkt würden'),
                ("Has 8 to 12 Physical damage, +3 to +4 per Boss's Face Broken",
                 'Наносит от 8 до 12 физического урона, от +3 до +4 за каждое разбитое лицо босса',
                 'Verursacht 8 bis 12 physischen Schaden, +3 bis +4 pro zerbrochenem Gesicht des Bosses'),
                ("Has 8 to 12 Fire damage, +3 to +4 per Boss's Face Broken",
                 'Наносит от 8 до 12 урона от огня, от +3 до +4 за каждое разбитое лицо босса',
                 'Verursacht 8 bis 12 Feuerschaden, +3 bis +4 pro zerbrochenem Gesicht des Bosses'),
                ('Commanded leadership over 18000(10000-18000) warriors under Akoya Passives in radius are Conquered by the Karui',
                 'Повелевает 18000(10000-18000) воинами Акойи Пассивные умения в радиусе завоеваны каруи',
                 'Übernahm die Führung über 18000(10000-18000) Krieger unter Akoya Passive im Radius wurden von den Karui erobert')):
            for client, text in (('en', en), ('ru', ru), ('de', de)):
                self.assertEqual([itemcopy.line_on(CAT, client, text, lang) for lang in ('en', 'ru', 'de')], [en, ru, de], client)
        second = 'Your other Modifiers to Rarity of Items found do not apply'
        self.assertEqual(itemcopy.line_on(CAT, 'en', second, 'ru'), 'Ваши другие свойства редкости находимых предметов не применяются')
        self.assertEqual(itemcopy.line_on(CAT, 'en', second + ' here', 'ru'), second + ' here')

    def test_a_decrease_is_said_by_words(self):
        """Убыль — словами языка страницы, и тогда, когда их даёт лишь второй ключ того же свойства: прежде по-немецки выходило
        «Stellt bei Tötung -1% des Manas wieder her»."""
        text = 'Lose 1% of maximum Mana on Kill'
        for lang, said in (('ru', 'Теряет 1% маны при убийстве'), ('de', 'Verliert bei Tötung 1% des Manas')):
            self.assertEqual(itemcopy.line_on(CAT, 'en', text, lang), said)
        for lang in CAT['lang']:
            self.assertNotIn('-1', itemcopy.line_on(CAT, 'en', text, lang), lang)

    def test_a_name_inside_a_line_is_not_a_number(self):
        """«Legacy of Gold» — имя по номеру: своих имён другого языка каталог не знает, и строка остаётся словами клиента. Прежде на русской
        странице стояла «Сера», а на немецкой — «Vermächtnis von 1»."""
        for text in ('Legacy of Gold', 'Legacy of Ruby', 'Passives in Radius of Oasis can be Allocated without being connected to your tree',
                     '+3 to Level of all Fireball Skills'):
            for lang in ('ru', 'de', 'ja', 'tr'):
                self.assertEqual(itemcopy.line_on(CAT, 'en', text, lang), text, lang)

    def test_the_twin_that_is_translated(self):
        """Одними словами клиент пишет два свойства, а на языке страницы игра перевела лишь одно: на странице — его слова. Но только
        если слова одни и по-английски: по-корейски «если вас недавно оглушали» и «если не оглушали» игра пишет одинаково."""
        for text, lang, said in (
                ('Reveal Weaknesses against Rare and Unique enemies', 'fr', 'Révèle les Points faibles des Ennemis Rares et Uniques'),
                ('Gain 1 Fragile Regrowth each second', 'tr', 'Her saniye 1 Kırılgan Yeniden Büyüme kazanırsın'),
                ('+100% of Armour also applies to Lightning Damage', 'tr', 'Zırhın +%100 kadarı Yıldırım Hasarına karşı da uygulanır')):
            self.assertEqual(itemcopy.line_on(CAT, 'en', text, lang), said)
        key = 'stun_threshold_+%_if_stunned_recently'
        text = CAT['lang']['ko']['stats'][key][0].replace('#', '40')
        self.assertEqual(itemcopy.line_on(CAT, 'ko', text, 'tr', here=(key,)), "40% increased Stun Threshold if you've been Stunned Recently")

    def test_the_lines_of_real_unique_items(self):
        """Уникальные предметы нынешней игры со словами самой игры на десяти языках (список раздела сайта): строк, что остались бы словами
        клиента, нет. До 25.12.2026 их было две с половиной сотни."""
        path = ROOT / 'work' / 'site' / 'src' / 'uniques' / ('data-%s.json' % Path(CAT['dir']).name)
        if not path.is_file():
            self.skipTest('нет данных раздела сайта этой версии')
        roll = lambda text: re.sub(r'\(([-+]?[\d.,]+)[—–-]([-+]?[\d.,]+)\)', r'\1(\1-\2)', ' '.join(text.split()))      # noqa: E731
        items, seen, left = json.loads(path.read_text(encoding='utf-8'))['uniques'], 0, {}
        for client, pages in (('en', ('ru', 'de', 'ja')), ('ru', ('en',))):
            for u in items:
                # строки реликвий и плиток игра держит в других файлах описаний
                if u['cls'] in ('Relic', 'TowerAugmentation') or not u['lines'].get(client):
                    continue
                said = [itemcopy.stat_line(roll(x)) for x in u['lines'][client]]           # «(8—12)» списка — «8(8-12)» копии
                item = {'lang': client, 'rarity': 'unique', 'base_en': u.get('base'), 'mods': [
                    dict({k: [x[one] for x in said] for k, one in (('lines', 'text'), ('shapes', 'shape'), ('values', 'values'), ('ranges', 'ranges'))},
                         kind='unique', name=u['en'])]}
                itemcopy.join_lines(CAT, item)
                for lang in pages:
                    on = itemcopy.lines_on(CAT, item, lang)
                    for row in item['mods'][0]['lines']:
                        # строку умения и слово «Осквернено» страница пишет сама, не как свойство
                        if re.match('Grants Skill|Дарует умение|Corrupted$|Осквернен', row):
                            continue
                        seen += 1
                        if ' '.join(on(row).split()) == ' '.join(row.split()):
                            left.setdefault(u['en'], (client, lang, row))
        self.assertGreater(seen, 7000)
        # у этих список держит не строку игры, а слова самой poe2db: без имени умения, с обрывком разметки, склеив две строки фразы
        words = ('Abyssus', 'Mageblood', "Pale Sovereign's Demand", 'Prism of Belief', 'Rondel of Fragility', 'The Flesh Poppet')
        self.assertEqual({k: v for k, v in left.items() if k not in words}, {})

    def test_worn_from_another_client(self):
        """Язык клиента сменили: надетое скопировано на одном языке, находка — на другом. Та же вставка на обоих — равна, а не «не в счёт» и
        «уйдёт» сразу."""
        for client in ('en', 'de'):
            self.setUp()
            for n, (lang, kinds) in enumerate(((client, ('IncreasedLife',)), ('ru', ('IncreasedLife', 'ColdResistance')))):
                c = itemtext.Client(CAT, lang)
                cp = self.copy(c.item('Full Plate', 'rare', *kinds, sockets=1, above=c.rune('Glacial Rune', 'Armour')), 100.0 + 50 * n)
                offs = [o['text'] for r in cp['rows'] for o in (r.get('answer') or {}).get('offs') or () if o['kind'] in ('text', 'gone')]
                if not n:
                    rune = [x for x in offs if itemstats.game_line(CAT, 'base_cold_damage_resistance_%', 1, 'ru').split('1')[1] in str(x)]
                    self.assertTrue(rune, offs)             # без надетого вставка — «не в счёт»: сравнение идёт без вставок
                    with self.app.cond:
                        self.assertTrue(self.app.wear({'row': cp['pick'] or cp['rows'][0]['row']}))
            self.assertEqual(offs, [], client)

    def test_an_anoint_line(self):
        """Зачарование амулета: «Активирует <узел>» — строкой игры и именем узла на языке страницы. Узлы, которых клиент зовёт одним
        именем, а язык страницы разными, остаются строкой клиента: какой из них, она не говорит."""
        layer = {lang: CAT['lang'][lang]['anoint'] for lang in LANGS}
        for client in LANGS:
            named = {}
            for k, v in layer[client]['nodes'].items():
                named.setdefault(v, []).append(k)
            self.assertGreater(len(named), 900, client)
            for lang in LANGS:
                for name, ks in sorted(named.items()):
                    line, here = layer[client]['line'].replace('{0}', name.strip()), {layer[lang]['nodes'].get(k) for k in ks}
                    want = layer[lang]['line'].replace('{0}', here.pop().strip()) if len(here) == 1 else line
                    self.assertEqual(itemcopy.line_on(CAT, client, line, lang), want, (client, lang, ks))

    def seen(self, client, pages):
        """Что окно F2 показывает о вещах клиента client на страницах pages: {язык: [(вещь, «не в счёт» | «уйдёт» | «паспорт», строка)]}.
        Вещи — проверки страниц (lang_pages.GEAR, FOUND, BESIDE): узел зачарования, нераскрытое очернённое, уровни камней умений, руна."""
        c, at, rows = itemtext.Client(CAT, client), [100.0], {lang: [] for lang in pages}
        things = {**lang_pages.GEAR, **lang_pages.FOUND, **lang_pages.BESIDE,
                  'amulet-bare': lambda c: c.item('Pearlescent Amulet', 'rare', 'EnergyShield')}
        self.setUp()
        # сначала вещи, которым есть с чем сравниться: первая — надетая, её строки «уйдут»
        order = [('rare', 1), ('normal', 0), ('desecrated', 1), ('fractured', 0), ('amulet', 1), ('amulet-bare', 1), ('amulet', 0)]
        for name, wear in order + [(n, 0) for n in things if n not in dict(order)]:
            at[0] += 50
            # у каждой вещи своё имя: с одним именем и базой найденная была бы уже надетой (itemcopy.reworked)
            cp = self.copy(things[name](c).replace('Zzyzx', 'Zzyzx ' + name), at[0])
            for lang in pages:
                with self.app.cond:
                    said = json.loads(self.app.view_json(lang))['copy']
                offs = [o for r in said['rows'] for o in (r.get('answer') or {}).get('offs') or ()]
                rows[lang] += [(name, o['kind'], o['text']) for o in offs if o['kind'] in ('text', 'gone')]
                rows[lang] += [(name, 'паспорт', ' '.join(itemcopy.RE_RANGE.sub('', p['text']).split()))
                               for r in (said.get('stats') or {}).get('rows') or () for p in r['parts'] if p.get('text')]
            if wear:
                with self.app.cond:
                    self.assertTrue(self.app.wear({'row': cp['pick'] or cp['rows'][0]['row']}), name)
        return rows

    def test_another_client_says_the_same(self):
        """Вещь, скопированная чужим клиентом, — теми же строками, что скопированная клиентом языка страницы: слово внутри строки (узел,
        умение) не теряется и чужим не становится."""
        langs = ('ru', 'en', 'de')
        got = {client: self.seen(client, langs) for client in langs}
        for lang in langs:
            kinds = {(name, kind) for name, kind, _ in got[lang][lang]}
            for one in (('amulet', 'text'), ('amulet-bare', 'gone'), ('desecrated', 'text'), ('fractured', 'gone'), ('amulet', 'паспорт')):
                self.assertIn(one, kinds, lang)
            for client in langs:
                self.assertEqual(got[client][lang], got[lang][lang], (client, lang))

    def test_a_hidden_desecrated_line(self):
        """Нераскрытое очернённое свойство — подпись игры, а не свойство: «Desecrated Suffix» → «Очернённый суффикс»."""
        for side in ('veiledPrefix', 'veiledSuffix'):
            for client in LANGS:
                for lang in LANGS:
                    self.assertEqual(itemcopy.line_on(CAT, client, CAT['lang'][client]['copy'][side], lang), CAT['lang'][lang]['copy'][side],
                                     (side, client, lang))

    def test_lines_out_of_the_count(self):
        """Весь путь: копия, сравнение, страница. Доспех английского клиента со свойством, которого план не ищет и выживаемость героя
        не знает: о критических ударах."""
        key = 'base_self_critical_strike_multiplier_-%'
        line = {lang: itemstats.game_line(CAT, key, 20, lang) for lang in LANGS}
        self.copy('\r\n'.join(['Item Class: Body Armours', 'Rarity: Rare', 'Dread Shell', 'Full Plate', '--------', 'Armour: 150', '--------',
                               'Item Level: 40', '--------', '+30 to maximum Life', line['en'], '']), 100.0)
        for lang in LANGS:
            with self.app.cond:
                state = json.loads(self.app.view_json(lang))
            offs = [o for r in state['copy']['rows'] for o in (r.get('answer') or {}).get('offs') or () if o['kind'] == 'text']
            self.assertEqual([o['text'] for o in offs], [shown(i18n.tr('не в счёт: %s') % line[lang], lang)], lang)
            self.assertEqual([o['line'] for o in offs], [line['en']], lang)          # ключ, по которому строку узнают, — текст копии
            parts = [p['text'] for r in state['copy']['stats']['rows'] if r['id'] == 'life' for p in r['parts']]        # паспорт предмета
            self.assertEqual(parts, [itemstats.game_line(CAT, 'base_maximum_life', 30, lang)], lang)


@unittest.skipUnless(WHOLE, WHY)
class CraftLineTest(test_craftdesk.NewDeskCase):
    """Строки свойств предмета на «Крафте» — на языке страницы, на каком бы языке ни был клиент: клетки «Верстака» с пределами броска,
    «снять «…»», «лишнее: «…»», карточка «Свойства» — «уже на предмете: …»."""
    at = 300.0
    SAME = ('at', 'line')               # время копии; line — ключ, по которому строку узнают: текст копии (test_lines_out_of_the_count)
    THINGS = {
        'remove': lambda c: c.item('Magus Tiara', 'rare', 'IncreasedMana', ('LocalEnergyShieldPercent', 'crafted'),
                                   'GlobalIncreaseMinionSpellSkillGemLevel', ('LifeRegeneration', 'desecrated'), 'Intelligence'),
        'spare': lambda c: c.item('Iron Ring', 'magic', 'Strength'),
        'veiled': lambda c: c.item('Magus Tiara', 'rare', 'LocalIncreasedEnergyShieldAndLife', 'prefix',
                                   'GlobalIncreaseMinionSpellSkillGemLevel', 'Intelligence')}

    def craft(self, thing, client, lang):
        """Что страница «Крафта» на языке lang показывает о вещи, скопированной клиентом client: «Верстак» и «Свойства»."""
        self.at += 60
        self.assertTrue(self.app.take_copy(self.THINGS[thing](itemtext.Client(self.cat, client)), ts=self.at), (thing, client))
        doc = json.loads(self.app.craft_json(lang))
        return [doc['table'], doc['mods']]

    @classmethod
    def leaves(cls, x, at=()):
        if isinstance(x, (dict, list)):
            for k, v in x.items() if isinstance(x, dict) else enumerate(x):
                yield from cls.leaves(v, at + (k,)) if k not in cls.SAME else ()
        else:
            yield at, x

    def test_the_page_says_the_same_whatever_the_client(self):
        """Ответ о вещи — слово в слово тот же, что о ней же, скопированной клиентом языка страницы. Разное одно — имя волшебной вещи: у клиента
        языка страницы оно его словами, у прочих — её база."""
        pairs = [(lang, thing) for lang in ('ru', 'en', 'ja') for thing in self.THINGS]
        for i, (lang, thing) in enumerate(pairs):
            client = [x for x in LANGS if x != lang][i % (len(LANGS) - 1)]
            own, other = (dict(self.leaves(self.craft(thing, x, lang))) for x in (lang, client))
            for x in (own, other) if thing == 'spare' else ():
                del x[0, 'name'], x[0, 'base']
            self.assertEqual(other, own, (thing, client, lang))

    def test_every_place_of_a_property(self):
        """Эти места на странице есть, и слова в них — строки игры на языке страницы: у немецкого клиента — и по-русски, и по-японски."""
        for lang in ('ru', 'ja', 'de'):
            say = lambda key, v, lang=lang: ' '.join(itemstats.write_line(self.cat, key, [v], lang)[0].split())                # noqa: E731
            # урон героя в этой пробе не посчитан, и снимать строку окно не позвало бы (Core.may_take): слова шага проверяют, будто посчитан
            with mock.patch.object(craftcore.Core, 'may_take', lambda _core: True):
                table, mods = self.craft('remove', 'de', lang)
            cells = [c.get('text') for side in 'PS' for c in table['cells'][side]]
            self.assertEqual([x and itemcopy.RE_RANGE.sub('', x) for x in cells], [
                say('base_maximum_mana', 125), say('local_energy_shield_+%', 92), None, say('minion_skill_gem_level_+', 2),
                say('base_life_regeneration_rate_per_minute', 18.1), say('additional_intelligence', 31)], lang)
            self.assertEqual([len(itemcopy.RE_RANGE.findall(x or '')) for x in cells], [1, 1, 0, 0, 1, 1], lang)
            gone = say('base_life_regeneration_rate_per_minute', 18.1)
            self.assertIn(shown(i18n.tr('снять «%s»') % gone, lang), table['answer']['why'], lang)
            busy = [r['busy'] for side in 'PS' for r in mods['sides'][side]['rows'] if r['busy']]
            self.assertIn(gone, busy, lang)
            self.assertIn(say('base_maximum_mana', 125), busy, lang)
            table = self.craft('spare', 'de', lang)[0]
            self.assertEqual(table['answer']['why'], shown(i18n.tr('лишнее: «%s»') % say('additional_strength', 31), lang), lang)
            table = self.craft('veiled', 'de', lang)[0]
            self.assertIn(self.cat['lang'][lang]['copy']['veiledPrefix'], [c.get('text') for c in table['cells']['P']], lang)


@unittest.skipUnless(WHOLE, WHY)
class WaystoneHintTest(unittest.TestCase):
    def test_every_hint_is_translated(self):
        """Подсказки строк окна путевого камня (why в knowledge/waystones.json) — слова плана: перевод есть у каждой на каждом языке."""
        book, hints = json.loads((ROOT / 'knowledge' / 'waystones.json').read_text(encoding='utf-8-sig')), set()

        def walk(x):
            if isinstance(x, dict):
                if isinstance(x.get('why'), str):
                    hints.add(x['why'])
                for v in x.values():
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk(book)
        self.assertGreater(len(hints), 20)
        for lang in OTHER:
            self.assertEqual([w for w in sorted(hints) if CYR.search(shown(w, lang))], [], lang)


# --- узлы деревьев и рецепт амулета -----------------------------------------------------------------

@unittest.skipUnless(WHOLE, WHY)
class NodeWordsTest(unittest.TestCase):
    def test_recipe_is_told_by_names(self):
        """Рецепт узла с амулета — тринадцатью названиями эмоций на каждом языке, а не их кодами («LiquidEnvy»)."""
        geo = geo_of('tree')
        ids = geo['anoint']['emotions']
        english = {en.replace(' ', ''): en for en in CAT['emotions']}
        self.assertEqual((len(ids), set(ids) - set(english)), (13, set()))
        for lang in LANGS:
            got = anoint.emotion_names(CAT, geo, lang)
            self.assertEqual(got, [gamedata.client_name(CAT, lang, english[e]) for e in ids], lang)
            self.assertFalse(set(got) & set(ids), lang)
            if lang in OWN:
                self.assertFalse([x for x in got if re.match('[A-Za-z]', x)], lang)

    def test_potent_emotion_names_the_atlas_node(self):
        """Пометка о густой эмоции зовёт узел атласа на языке страницы: «Du jagst mir keine Angst mehr ein!»."""
        got = anoint.potent_atlas(geo_of('atlas'))
        for lang in OTHER:
            self.assertEqual(shown(got['name'], lang), node_word(lang, got['id'], "You can't scare me anymore!"), lang)
        self.assertIn('Angst', shown(got['name'], 'de'))
        self.assertTrue(CYR.search(got['name']))

    def test_a_trait_of_a_waystone_is_a_node(self):
        """Черта камня — узел атласа: на другом языке его зовёт сама игра."""
        self.assertIn("i18n.NodeName(t.get('name') or k, t['node']", source('waystone.py'))

    def test_a_name_with_a_colon(self):
        """Монета «Weapon Mastery: Ruin» — одно название, а не слово и его значение: русский клиент оставил его английским, и план
        пишет его без пары, а на других языках имя у монеты бывает своё."""
        name, seen = 'Weapon Mastery: Ruin', 0
        coin = next(by for by in CAT['coins']['names'].values() if by['en'] == name)
        self.assertEqual(coin['ru'], name)
        for lang in OTHER:
            own = coin.get(lang) not in (None, name)
            self.assertEqual(shown(name, lang), '%s (%s)' % (coin[lang], name) if own else name, lang)
            seen += own
            both = shown('Кратер (Crater), %s' % name, lang).split(', ')                              # и в перечне — тоже
            self.assertEqual(both, [shown('Кратер (Crater)', lang), shown(name, lang)], lang)
        self.assertGreater(seen, 3)
        self.assertRegex(ADMIN, r"parts\.slice\(n, n \+ 3\)\.join\(''\)")                # страница собирает его так же

    def test_a_name_left_in_english_beside_a_pair(self):
        """Название, которое русский клиент оставил английским, стоит в плане без пары. Рядом с парой, через знак или союз, до неё
        и после — оно не пропадает и зовётся на языке страницы, как само по себе: «Weapon Mastery: Ruin / Кратер (Crater)»."""
        alone = sorted(en for en, by in {by['en']: by for by in CAT['coins']['names'].values()}.items() if by['ru'] == en)
        plain = next(en for en in alone if ':' not in en and ',' not in en and shown(en, 'de') != en)
        for lang in OTHER:
            tight = (lambda s: s.replace(' ', '')) if lang in ('ja', 'th') else str       # союз там пишут без пробелов
            for one, sign in itertools.product((plain, 'Weapon Mastery: Ruin'), (' / ', ' + ', ', ', ' и ', ' или ', ' вместо ')):
                word = ' %s ' % shown(sign.strip(), lang) if CYR.search(sign) else sign
                for pair in (one, 'Кратер (Crater)'), ('Кратер (Crater)', one), (one, 'Rapid Reposition'):
                    self.assertEqual(tight(shown(sign.join(pair), lang)), tight(word.join(shown(x, lang) for x in pair)), (lang, sign, pair))
        # редактор читает такие строки тем же правилом: отдельные имена перед парой и союз между названиями
        self.assertIn(i18n._BEFORE.pattern, ADMIN)
        self.assertIn(i18n._UNION.pattern, ADMIN)

    def test_a_coin_goal_is_named_as_the_coin(self):
        """Цель «Монеты» на «Игре» зовётся, как монету зовёт клиент: французский оставил «Thrilling Chase» английской, а узел
        восхождения с этим словом перевёл. Редактор и окно F2 зовут её так же."""
        coin = {by['en']: by for by in reversed(CAT['coins']['names'].values())}
        nodes, other = {en: nid for nid, en in geo_of('ascendancy')['en'].items()}, 0
        for en, by in coin.items():
            title = '%s (%s)' % (by['ru'], en) if by['ru'] != en else en
            goal = {'id': 'coin-1', 'slot': 'coins', 'title': title}
            for lang in OTHER:
                own = by.get(lang) or en
                self.assertEqual(shown(core.called(goal), lang), en if own == en else '%s (%s)' % (own, en), (lang, title))
                other += en in nodes and shown(i18n.Thing(title, 'node'), lang) != shown(core.called(goal), lang)
            self.assertEqual(shown(core.called(goal), 'ru'), title)
        self.assertGreater(other, 50)                                         # узел с тем же словом остаётся при своём имени


# --- «Редактор» -------------------------------------------------------------------------------------

CI = 'passive_keystone_chaos_inoculation'
SCARE = anoint.POTENT_ATLAS
BUILD = {
    'version': 2, 'title': 'Проба', 'hero': {'class': 'Sorceress'},
    'stages': [{'id': 'st-1', 'name': 'Общий', 'tree': 'tv-1', 'stats': {'order': [], 'sum': ['res_cold', 'life'], 'tie': []}},
               {'id': 'st-2', 'from': 'maps', 'name': 'Карты', 'tree': 'tv-2', 'stats': {'order': [], 'sum': ['life'], 'tie': []}}],
    'tree': {'phases': [{'id': 'tv-1', 'name': 'Дерево', 'nodes': []},
                        {'id': 'tv-2', 'name': 'Карты', 'nodes': [{'id': CI, 'name': 'Chaos Inoculation'}]}]},
    'atlas': {'phases': [{'id': 'av-1', 'name': 'Атлас', 'nodes': [{'id': SCARE, 'name': "You can't scare me anymore!"}]}]},
    'goals': [{'id': 'g-staff', 'slot': 'weapon', 'use': 'riverbank', 'title': 'Посохи (Staff)', 'key': True, 'need': 'clearfell'},
              {'id': 'g-focus', 'slot': 'offhand', 'use': 'riverbank', 'title': 'Фокусы (Focus)', 'key': True, 'need': 'clearfell'},
              {'id': 'g-skill', 'kind': 'skill', 'group': 'Навыки', 'title': 'Морозная бомба (Frost Bomb)', 'gemFrom': 1, 'need': 'riverbank'}]}
ROUTE = {'id': 'r', 'steps': STEPS, 'goals': [{'id': 'hero-7', 'group': 'Уровень', 'title': '7 уровень героя', 'reach': 7, 'need': 'clearfell'}]}


def dumped(build, **how):
    """Файл билда так, как его пишет программа: раздел — строкой, запись списка — тоже; how — как его пересохранила другая программа
    (отступ json.dumps)."""
    if how:
        return json.dumps(build, ensure_ascii=False, **how) + '\n'
    rows = []
    for key, val in build.items():
        if isinstance(val, list):
            rows.append('  %s: [\n%s\n  ]' % (json.dumps(key), ',\n'.join('    ' + json.dumps(x, ensure_ascii=False) for x in val)))
        elif isinstance(val, dict) and 'phases' in val:
            rows.append('  %s: {\n    "phases": [\n%s\n    ]\n  }' % (json.dumps(key), ',\n'.join(
                '      {"id": %s, "name": %s, "nodes": [%s]}' % (
                    json.dumps(p['id']), json.dumps(p['name'], ensure_ascii=False),
                    '\n%s\n      ' % ',\n'.join('        ' + json.dumps(n, ensure_ascii=False) for n in p['nodes']) if p['nodes'] else '')
                for p in val['phases'])))
        else:
            rows.append('  %s: %s' % (json.dumps(key), json.dumps(val, ensure_ascii=False)))
    return '{\n%s\n}\n' % ',\n'.join(rows)


class Editor(unittest.TestCase):
    """«Редактор» на плане из частей: что получает его страница на каждом языке и чем отказывает запись."""

    def open(self, text=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / 'Client.txt').write_text('\n'.join(LOG) + '\n', encoding='utf-8')
        (root / 'plan.json').write_text(json.dumps({'version': 2, 'route': 'route.json', 'build': 'build.json'}), encoding='utf-8')
        (root / 'route.json').write_text(json.dumps(ROUTE, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        self.build = root / 'build.json'
        self.build.write_bytes((text or dumped(BUILD)).encode('utf-8'))
        app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs', backup_dir=root / 'backup')
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        self.assertEqual(app.plan_problems, [])
        return app


class CountWordsTest(unittest.TestCase):
    """«Может убить 1 из 1 удара», «убьёт 21 из 81 босса»: слово — по числу, из которого считают. До 1.0.1.7 было «1 из 1 ударов»."""
    MANY = {'en': 'hits|bosses', 'de': 'Treffern|Bossen', 'es': 'golpes|jefes', 'fr': 'aucun des', 'pt': 'golpes|chefes'}

    def test_the_word_follows_its_number(self):
        self.assertEqual(re.findall(r"T\('[^']*из \{\d\} (?:ударов|боссов)[^']*'", INDEX), [])       # слово при любом числе одно
        keys = [k for k in i18n.table('en')['texts'] if re.search(r'из \{\d\} (?:удара|босса)\b', k)]
        self.assertGreater(len(keys), 10)
        for key in keys:
            said = lambda n, lang: i18n.to(i18n.plural(n, key), lang)       # noqa: B023, E731
            for n in (1, 21, 81):
                self.assertRegex(said(n, 'ru'), r'из \{\d\} (?:удара|босса)\b')
            for n in (2, 5, 11, 85):
                self.assertRegex(said(n, 'ru'), r'из \{\d\} (?:ударов|боссов)\b')
            for lang, words in self.MANY.items():
                self.assertNotRegex(said(1, lang), words, key)
                self.assertTrue(lang == 'fr' or re.search(words, said(2, lang)), (lang, key))


@unittest.skipUnless(WHOLE, WHY)
class EditorListsTest(Editor):
    """Списки и подписи «Редактора»: что программа прислала странице."""

    @classmethod
    def setUpClass(cls):
        case = cls('open')
        cls.app, cls.case = Editor.open(case), case
        cls.views = {lang: json.loads(json.dumps(i18n.render(cls.app.build_view(lang), lang, cls.app.names(lang)), ensure_ascii=False))
                     for lang in LANGS}

    @classmethod
    def tearDownClass(cls):
        cls.case.doCleanups()

    def local(self, lang, title):
        """Название из списка страницы так, как его выбирает она сама (admin.html: zoneWords, gameShown, bareShown)."""
        v, pair = self.views[lang], PAIR.fullmatch(title)
        if not pair:
            return v['bareNames'].get(title) or title
        coin = next((o for o in v['coinOptions'] if o['title'] == title), None)
        en = pair.group(2)
        loc = coin['name'] if coin else v['gameNames'].get(title) or v['gameNames'].get(en) or en
        return '%s (%s)' % (loc, en) if loc != en else en

    def test_uniques_and_coins_are_local(self):
        """Уникальные предметы и монеты Просперо в списках слотов: у кого в игре есть имя на языке страницы, у того оно и стоит —
        и у тех, кого русский клиент оставил английскими («Riptide», «Weapon Mastery: Ruin»)."""
        coin = {o['fam']: CAT['coins']['names'][o['fam']] for o in self.views['de']['coinOptions'] if o['fam'] in CAT['coins']['names']}
        self.assertGreater(len(coin), 100)
        for lang in OTHER:
            if lang == 'en':
                continue
            own = {}
            for loc, ens in (CAT['lang'][lang].get('uniques') or {}).items():
                own.update((en, loc) for en in ([ens] if isinstance(ens, str) else ens))
            rows = [(r['name'], own.get((PAIR.fullmatch(r['name']) or [0, 0, r['name']])[2]))
                    for rows in self.views[lang]['classUniques'].values() for r in rows]
            rows += [(o['title'], coin[o['fam']].get(lang)) for o in self.views[lang]['coinOptions'] if o['fam'] in coin]
            named = {}                                 # у двух монет одно английское имя: по-японски их два, а «Warcaller's Bellow» —
            for title, want in rows:                   # у одной из них английское и там
                named.setdefault(title, set()).add(want or title)
            named = {t: want for t, want in named.items() if not [w for w in want if t == w or t.endswith('(%s)' % w)]}
            self.assertGreaterEqual(len(named), 0 if lang == 'th' else 200, lang)       # тайский клиент оставил их английскими
            self.assertEqual([(t, want, self.local(lang, t)) for t, want in named.items()
                              if not self.local(lang, t).startswith(tuple(want))], [], lang)

    def test_class_groups_are_named_by_words(self):
        """Группа «любая база» и класс в карточке слота: в скобках — слово клиента («Гербовые щиты (Crest Shield)», «Обереги (Charm)»),
        а не код класса («CrestShield», «UtilityFlask»)."""
        words = {'AssassinCoin': 'Coin', 'CrestShield': 'Crest Shield', 'FishingRod': 'Fishing Rod', 'LifeFlask': 'Life Flask',
                 'ManaFlask': 'Mana Flask', 'TowerShield': 'Tower Shield', 'TrapTool': 'Trap', 'UtilityFlask': 'Charm',
                 'Warstaff': 'Quarterstaff'}
        said = {cid: w for w, cid in CAT['lang']['en']['classes'].items()}
        for cid, word in words.items():                                       # это и есть слово английского клиента, одно из многих
            self.assertIn(said[cid], (word + 's', word.replace('staff', 'staves')), cid)
        for lang in LANGS:
            view = self.views[lang]
            self.assertEqual(view['classEn'], words, lang)
            for cid, rows in view['classGroups'].items():
                for r in rows:
                    if r.get('gone'):
                        continue                                              # удочка: группу не предлагают
                    self.assertNotIn(cid if cid in words else '?', re.split(r'[ ()·]+', r['name']), r['name'])
                    if lang in OWN:                                           # и на странице она зовётся словом клиента этого языка
                        self.assertFalse(re.match('[A-Za-z]', self.local(lang, r['name'])), (lang, r['name'], self.local(lang, r['name'])))
            if lang not in ('ru', 'en'):
                self.assertEqual(self.local(lang, 'Обереги (Charm)'), '%s (Charm)' % class_word(lang, 'UtilityFlask'), lang)
                self.assertEqual(self.local(lang, 'Монеты (Coin)'), '%s (Coin)' % class_word(lang, 'AssassinCoin'), lang)
        self.assertIn("I18N.lang === 'en' || c.name === en ? c.name : c.name + ' (' + en + ')'", ADMIN)      # «Crest Shields», без повтора

    def test_a_class_without_bases_is_named_too(self):
        """Реликвия, плитка, предмет для задания: баз их классов в каталоге нет, и окно F2 говорит «класс «…» не из плана». Класс — словом
        языка страницы: не словом клиента и не кодом игры («TowerAugmentation», «SmallRelic»). Планы таких классов не
        называют: в карточке слота и в файле плана — прежний список (class_codes без every)."""
        said = {}
        for lang, pack in CAT['lang'].items():
            for word, cid in pack['classes'].items():
                said.setdefault((lang, cid), word)
        have, seen = {b.get('class') for b in CAT['bases'].values()}, 0
        self.assertEqual(set(gamedata.class_codes(CAT)) - have, set())
        for cid in ('SmallRelic', 'MediumRelic', 'LargeRelic', 'TowerAugmentation', 'QuestItem', 'PinnacleKeyStackable'):
            self.assertNotIn(cid, have)
            for client in LANGS:
                words = CAT['lang'][client]['copy']
                thing = itemcopy.identify(CAT, itemcopy.parse('%s: %s\n%s: ?\nProbe\n--------\nx: 1\n' % (
                    words['class'], said[client, cid], words['rarity'])))
                self.assertEqual((thing['lang'], thing['cls_id']), (client, cid))
                note = itemcopy.compare({'slots': [{'id': 'weapon', 'name': 'Оружие', 'classes': ['Wand']}], 'goals': [], 'steps': []},
                                        {'holders': []}, thing)['note']
                for lang in LANGS:
                    text, want = shown(note, lang), said[lang, cid]
                    self.assertIn(want.rstrip('s') if lang == 'en' else want, text, (client, lang))      # по-английски — в единственном числе
                    self.assertNotIn(cid, text, (client, lang))
                    self.assertEqual(text, shown(i18n.tr('класс «%s» не из плана') % said['ru', cid], lang), (client, lang))
                    seen += 1
        self.assertEqual(seen, 6 * len(LANGS) ** 2)

    def test_service_records_of_the_game_are_not_offered(self):
        """Служебные записи игры — вход и выбор героя, карты мира, «[DNT] …» — игроку не предлагают: ни зоной шага, ни базой."""
        areas = self.views['ru']['areas']
        service = {a['code'] for a in areas if a.get('service')}
        self.assertLessEqual({'BlackTest', 'G_login', 'CharacterSelect', 'CurrentTown', 'G1_WorldMap'}, service)
        self.assertEqual([a['name'] for a in areas if a['name'].startswith('[') and a['code'] not in service], [])
        known = set()                                                         # зоны, о которых говорит справочник маршрута, — настоящие
        for name in ('landmarks.json', 'area-variants.json', 'campaign.json', 'no-return.json'):
            known |= set(re.findall(r'"(\w+)"', (ROOT / 'knowledge' / name).read_text(encoding='utf-8-sig')))
        self.assertGreater(len(known & {a['code'] for a in areas}), 80)
        self.assertEqual(known & service, set())
        # у сцен игры уровень первый, как у «Речного берега»: новая сцена с новой версией игры попалась бы здесь
        self.assertLessEqual({a['code'] for a in areas if a['code'] not in service and not a['town'] and (a['level'] or 0) <= 1},
                             {'G1_1', 'PersonalHideout', 'GuildHideout__', 'Conquerors_Endgame_Recruit'})
        self.assertIn('const real = a => !a.service && ', ADMIN)
        self.assertIn("(D.areas || []).filter(a => !a.service && hit(a))", ADMIN)
        self.assertEqual([r['name'] for rows in self.views['ru']['classBases'].values() for r in rows
                          if r['name'].startswith('[') and not r.get('gone')], [])

    def test_service_rows_of_the_log_are_not_offered(self):
        """Поля «Реплики в логе» и «Награда в логе»: служебных строк игры («[DNT-UNUSED] Random map exile!») в поиске нет ни на одном
        языке — и там, где перевод потерял пометку. Остальные — все, и со словами «couldn't», «wouldn't» тоже."""
        mark = re.compile(r'\[?DNT\b|UNUSED')
        for part, offered in (('stat', self.app.stat_lines), ('say', self.app.speech_lines)):
            service = {k for k, row in gamedata.log_pack(CAT, 'en')[part].items() if row and mark.search(row[0])}
            self.assertGreater(len(service), 20, part)
            for lang in LANGS:
                rows, whole = offered(lang), {k for k, row in gamedata.log_pack(CAT, lang)[part].items() if row}
                self.assertEqual([t for t in rows.values() if mark.search(t)], [], (part, lang))
                self.assertEqual(whole - set(rows), whole & service, (part, lang))

    def test_zones_of_one_name_are_named(self):
        """«Ворота Халани» — две зоны игры с одним названием: в списке — название на языке страницы и вид зоны, а не один вид."""
        for lang in OTHER:
            for a in self.views[lang]['areas']:
                if a.get('variant'):
                    self.assertFalse(CYR.search(a.get('here') or a['name']), (lang, a['code']))
        self.assertIn('const zoneSaid = a => (I18N.lang === I18N.source ? zoneWord(a) : a.here || a.name);', ADMIN)
        self.assertIn('name: zoneSaid(a) + zoneKind(a), now: !!now', ADMIN)

    def test_node_that_makes_a_stat_useless(self):
        """«Не в счёт до узла дерева «…»»: и узел, и его строка — словами игры на языке страницы, русский тоже."""
        own = i18n.node_lines('en')[CI]
        for lang in LANGS:
            v = self.views[lang]
            why = next(x for x in v['trees']['tree'][1]['voids'] if x['id'] == 'life')
            line = out({'x': i18n.NodeLine('Maximum Life is 1', CI, own.index('Maximum Life is 1'), len(own))}, lang)['x']
            self.assertEqual((why['node'], why['line']), (node_word(lang, CI, 'Chaos Inoculation'), line), lang)
            self.assertEqual(next(x for x in v['catalog'] if x['id'] == 'life')['parts']['void'], [line], lang)
            self.assertEqual('Maximum' in line, lang == 'en', lang)

    def test_a_node_of_the_hands_rule_is_named(self):
        """«Посох и фокус вместе не надеть: нужен узел «Орудия власти»» — названием узла, а не его кодом в правилах рук."""
        for lang in LANGS:
            said = json.dumps(out(self.views[lang]['findings'], lang), ensure_ascii=False)
            self.assertNotIn('instruments-of-power', said, lang)
            nid = next(n for n, en in geo_of('ascendancy')['en'].items() if en == 'Instruments of Power')
            self.assertIn(node_word(lang, nid, 'Instruments of Power'), said, lang)

    def test_the_node_an_off_hand_waits_for_is_named(self):
        """Скипетр во второй руке, а оружие дальше — талисман: «дальше свободна: нужен узел «Царь дикой природы»» — тоже названием узла."""
        goals = [{'id': 'w', 'slot': 'weapon', 'title': 'Жезлы (Wand)'}, {'id': 't', 'slot': 'weapon', 'title': 'Талисманы (Talisman)', 'use': 'maps'},
                 {'id': 'o', 'slot': 'offhand', 'title': 'Скипетры (Sceptre)'}]
        slots = places.apply(self.app.catalog, {'steps': STEPS, 'slots': [], 'goals': goals})['slots']
        cut = next(s for s in slots if s['id'] == 'offhand')['wear'][0]['cut']
        nid = next(n for n, en in geo_of('tree')['en'].items() if en == 'Lord of the Wilds')
        for lang in LANGS:
            said = out(cut, lang)['why']
            self.assertNotIn('lord-of-the-wilds', said, lang)
            self.assertIn(node_word(lang, nid, 'Lord of the Wilds'), said, lang)

    def test_the_sources_of_nodes_without_a_path_are_named(self):
        """«Knoten ohne Pfad: 3 — nötig: Juwel „Aus dem Nichts (From Nothing)“»: имя встаёт в свою фразу уже на языке страницы — пара «Русское
        (English)» в чужих кавычках унесла бы с собой начало фразы. Строка кольца самоцвета приходит сразу словами игры на языке страницы."""
        self.assertIn("r.node ? T('узел восхождения «{0}»', showName(r.name)) : T('самоцвет «{0}»', showName(r.name))", ADMIN)
        self.assertIn('loose.size, teNeeds(loose.ways))', ADMIN)
        # под курсором — тот же источник в своём падеже: «нажать — взять без пути, с самоцветом «Из ничего (From Nothing)»»
        self.assertIn("r.by ? T('нажать — взять без пути, с {0}', r.by.map(x => (x.node ? T('узлом восхождения «{0}»', showName(x.name))", ADMIN)
        self.assertIn("T('самоцветом «{0}»', showName(x.name)))).join(` ${T('или')} `))", ADMIN)
        # кнопка рядом с «добавлено: N узлов»: что останется и что нужно — теми же словами, что скажет карточка
        self.assertIn("T('Узлы пути уйдут, останется «{0}». Нужно: {1}', teName(g.at.get(bare.id)), teNeeds(bare.ways))", ADMIN)
        self.assertIn("T('взять без пути:')} 1 ${plural(1, 'узел', 'узла', 'узлов')}", ADMIN)
        # какие узлы стоят без пути, решает версия вместе с нажатым узлом: путь, пришедший к такому узлу, ставит его за соседом
        self.assertIn('loose = teLoose(all, roots), whole = teRepair(all, roots, loose);', ADMIN)
        for lang in LANGS:
            key, ring, node = self.views[lang]['loose']
            self.assertEqual([x[3] for x in ring['rings']], CAT['lang'][lang]['rings'], lang)
            self.assertEqual(len({x[3] for x in ring['rings']}), 8, lang)
            if lang in ('ru', 'en'):                                          # по-русски имя уже своё, по-английски — своей английской половиной
                continue
            for r, en in ((key, 'From Nothing'), (ring, 'Controlled Metamorphosis')):
                loc = next((x for x, e in (CAT['lang'][lang].get('uniques') or {}).items() if e == en), en)
                self.assertTrue(self.local(lang, r['name']).startswith(loc), (lang, r['name']))
            self.assertTrue(self.local(lang, node['name']).startswith(node_word(lang, node['node'], 'Entwined Realities')), lang)

    def test_fields_show_the_plan_s_names_translated(self):
        """Поле с названием записи плана («Дерево», «Карты», «До восхождения») показывает его на языке страницы: такое поле стоит в
        NAME_INPUTS. Название самого билда — слова автора, оно на всех языках одно."""
        fields = re.search(r"const NAME_INPUTS = (.+?);\n", ADMIN, re.S).group(1)
        marks = set(re.findall(r'input\[(data-[a-z]+(?:="[a-z]+")?)', fields))
        tags = re.findall(r"""<input class="(?:name|t)" [^`]*?value="\$\{esc\(\w+\.name""", ADMIN)
        self.assertEqual(len(tags), 4)                                        # этап, свой стат, шаг, версия дерева
        for tag in tags:
            self.assertTrue([m for m in marks if re.search(re.escape(m) + r'[\s=]', tag + ' ')], tag)
        self.assertNotIn('data-btitle', marks)
        for lang in OTHER:
            for word in ('Дерево', 'Атлас', 'Восхождение', 'Общий', 'Карты', 'До восхождения', 'После восхождения'):
                self.assertFalse(CYR.search(shown(word, lang)), (lang, word))

    def test_nodes_of_the_plan_are_named_by_the_game(self):
        """Русская страница зовёт узлы дерева словами русского клиента, а не так, как их записал план («Chaos Inoculation»)."""
        self.assertIn('if (teFaceOf(id) !== id || (g.here && g.here[id])) return geoName(g, i);', ADMIN)
        here = json.loads(self.app.geo_file(STATIC / 'tree.json', 'ru').decode('utf-8'))['here']
        self.assertEqual(here[CI], 'Иммунитет к хаосу')

    def test_the_window_is_named_in_its_language(self):
        """Вкладка браузера: до перевода страницы — одно имя программы, потом — «Редактор плана» на языке страницы."""
        self.assertEqual(re.search('<title>(.*?)</title>', ADMIN).group(1), 'PoE2 Runbook')
        self.assertIn("document.title = T('Редактор плана') + ' — PoE2 Runbook';", ADMIN)


@unittest.skipUnless(WHOLE, WHY)
class EditorSaveTest(Editor):
    """Запись плана: отказ называет вещь словами, а не кодом, и план, записанный другой программой, пишется."""

    def refused(self, app, **req):
        ok, said = app.save_build(req)
        self.assertFalse(ok)
        return said

    def test_a_refusal_never_names_a_record_by_its_code(self):
        """Новая запись без названия: код («goal-new», «step») придумала страница, автор его нигде не видел. Стёртое название — прежнее."""
        app = self.open()
        v = app.build_view()
        stages, goals, tree, atlas, route = v['stages'], v['goals'], v['treePlan']['tree'], v['treePlan']['atlas'], v['route']
        cases = {
            'новый этап': (dict(stages=stages + [{'id': 'st-new', 'from': 'clearfell', 'name': ''}]), 'st-new'),
            'этап без названия': (dict(stages=[dict(stages[0], name='')] + stages[1:]), 'st-1'),
            'предмет': (dict(goals=goals + [{'id': 'body-new', 'slot': 'body', 'title': '', 'need': 'maps'}]), 'body-new'),
            'умение': (dict(goals=goals + [{'id': 'skill-new', 'kind': 'skill', 'title': '', 'need': 'maps'}]), 'skill-new'),
            'поддержка': (dict(goals=goals + [{'id': 'support-new-1', 'kind': 'support', 'for': 'g-skill', 'title': '', 'need': 'maps'}]), 'support-new'),
            'цель без названия': (dict(goals=goals[:2] + [dict(goals[2], title='')]), 'g-skill'),
            'свой стат': (dict(statDefs=[{'id': 'own_new', 'name': '', 'ids': ['life', 'spirit']}]), 'own_new'),
            'версия дерева': (dict(tree={'versions': tree['versions'][:1] + [dict(tree['versions'][1], nodes=[]), {'id': 'tv-new', 'name': '', 'nodes': []}]}), 'tv-new'),
            'версия атласа': (dict(atlas={'versions': [dict(atlas['versions'][0], nodes=[]), {'id': 'av-new', 'name': '', 'nodes': []}]}), 'av-new'),
            'шаг': (dict(route={'steps': route['steps'] + [{'id': 'step', 'zone': 'G1_4', 'name': ''}], 'goals': route['goals']}), '«step'),
            'цель шага': (dict(route={'steps': route['steps'], 'goals': route['goals'] + [{'id': 'goal-new', 'title': '', 'need': 'clearfell'}]}), 'goal-new'),
            'нет места': (dict(tree={'versions': [dict(tree['versions'][0], items=[{'id': CI, 'slot': 'amulet'}] * 2), dict(tree['versions'][1], nodes=[])]}), CI),
            'версия нужна этапу': (dict(tree={'versions': tree['versions'][:1]}), 'tv-2'),
            'гнездо': (dict(tree={'versions': tree['versions'][:1] + [dict(tree['versions'][1], nodes=[{'id': 'jewel_slot1981'}])]}), 'jewel_slot'),
        }
        for what, (req, code) in cases.items():
            said = self.refused(app, **req)
            for lang in LANGS:
                text = '; '.join(i18n.to(x, lang, app.names(lang)) for x in said)
                self.assertNotIn(code, text, (what, lang))
                self.assertEqual(bool(CYR.search(text)), lang == 'ru', (what, lang, text))
        self.assertIn('Гнездо для самоцвета', '; '.join(self.refused(app, **cases['гнездо'][0])))
        self.assertIn('новое умение: нужно название', self.refused(app, **cases['умение'][0]))
        self.assertNotRegex(ADMIN, r"\b(?:s|st|sl|d|g|to)\.(?:name|title) \|\| (?:s|st|sl|d|g|to)\.id\b")       # и страница — тоже: called()

    def test_a_plan_saved_by_another_program(self):
        """План, пересохранённый с отступами: «hero» и остальное — в несколько строк. Каждый раздел с него записывается."""
        app = self.open(dumped(BUILD, indent=2))
        v = app.build_view()
        hero = {'class': 'Witch'}
        stages, goals = v['stages'], v['goals']
        for req in (dict(hero=hero), dict(title='Другое название'), dict(stages=[dict(stages[0], name='Начало')] + stages[1:]),
                    dict(goals=goals[:-1]), dict(atlas={'versions': [dict(v['treePlan']['atlas']['versions'][0], nodes=[])]}),
                    dict(tree={'versions': [dict(x, nodes=[]) for x in v['treePlan']['tree']['versions']]})):
            self.assertEqual(app.save_build(req), (True, []), list(req))
        got = json.loads(self.build.read_text(encoding='utf-8'))
        self.assertEqual((got['hero'], got['title'], got['stages'][0]['name'], len(got['goals'])), (hero, 'Другое название', 'Начало', 2))

    def test_a_new_node_is_written_as_the_game_names_it(self):
        """Узел, взятый на карте, встаёт в план названием русского клиента, а не английским, на каком бы языке ни была страница."""
        geo = geo_of('tree')
        path, seen = [], {geo['classes']['Sorceress']['start']}
        while len(path) < 12:
            nid = next(n for x in sorted(seen) for n in sorted(geo['near'][x]) if n not in seen and geo['kind'][n] != treeplan.START)
            path.append(nid)
            seen.add(nid)
        app = self.open()
        versions = app.build_view('en')['treePlan']['tree']['versions']
        self.assertEqual(app.save_build({'tree': {'versions': [versions[0], dict(versions[1], nodes=[{'id': n} for n in path])]}}), (True, []))
        got = json.loads(self.build.read_text(encoding='utf-8'))['tree']['phases'][1]['nodes']
        self.assertEqual([n['name'] for n in got], [node_word('ru', n, '?') for n in path])
        self.assertTrue(all(CYR.search(n['name']) for n in got))

    def test_the_plan_file_keeps_the_class_as_it_was(self):
        """Группа класса в файле плана записана кодом («Гербовые щиты (CrestShield)»): так её читает и прежняя программа. Страница
        показывает слово («Crest Shield»), а запись, которой ничего не правили, остаётся в файле прежней."""
        old = 'Гербовые щиты (CrestShield)'
        build = dict(BUILD, goals=[dict(BUILD['goals'][1], title=old), BUILD['goals'][2]])
        app = self.open(dumped(build))
        goals = app.build_view()['goals']
        self.assertEqual(goals[0]['title'], 'Гербовые щиты (Crest Shield)')
        self.assertEqual(app.save_build({'goals': [goals[0], dict(goals[1], need='clearfell')]}), (True, []))
        self.assertEqual(json.loads(self.build.read_text(encoding='utf-8'))['goals'][0]['title'], old)
        self.assertEqual(next(g for g in app.plan['goals'] if g['id'] == 'g-focus')['title'], 'Гербовые щиты (Crest Shield)')


# --- слова вне страниц плана ------------------------------------------------------------------------

@unittest.skipUnless(WHOLE, WHY)
class OutsideThePageTest(Editor):
    def test_missing_page_is_told_in_the_client_s_language(self):
        """Файла страницы нет — адрес отвечает словами. Языка у такого ответа нет (его выбирает сама страница): берётся язык клиента."""
        app = self.open()
        httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.make_handler(app, 0))
        self.addCleanup(httpd.server_close)
        port = httpd.server_address[1]
        httpd.RequestHandlerClass = server.make_handler(app, port)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.shutdown)
        for lang in ('de', 'en', 'ru'):
            with mock.patch.object(app, 'client_lang', lang), mock.patch.object(server, 'page_body', side_effect=OSError):
                with self.assertRaises(urllib.error.HTTPError) as got:
                    urllib.request.urlopen('http://127.0.0.1:%d/admin' % port)
                with got.exception as e:
                    self.assertEqual((e.code, e.read().decode('utf-8')), (500, i18n.to(i18n.tr('Нет файла страницы'), lang)))

    def test_an_english_line_of_the_journal_ends_in_english(self):
        """«plan … not added: %s»: строка журнала английская — и отказ на её конце тоже, а не «это не файл плана»."""
        self.assertEqual(i18n.logged(ValueError(i18n.tr('это не файл плана'))), 'this is not a plan file')
        self.assertEqual(i18n.logged(OSError(2, 'no such file')), str(OSError(2, 'no such file')))
        self.assertEqual(len(re.findall(r"print\('plan .+ not (?:added|made): %s' % .*i18n\.logged\(e\)", source('desktop.py'))), 2)
        self.assertIn("i18n.say('plan catalogue: %s not marked: %s' % (p['id'], i18n.logged(x))", source('server.py'))


if __name__ == '__main__':
    unittest.main()
