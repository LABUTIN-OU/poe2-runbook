# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Задание 8: предмет, что даёт умение, — тот же при любом ТЕКУЩЕМ уровне умения. Игра пишет в строке «Дарует умение: X N
уровня» текущий уровень (его ограничивают уровень героя и характеристики) и «(Макс. уровень M)», пока он ниже предела
предмета: тот же посох после роста героя копируется другой строкой. Признак «тот же предмет» (itemcopy.same_item и
herostats.signature — одна функция itemcopy.same_lines) берёт строку умения тем, какое умение она даёт и в какой форме
подписи (узнаёт её gamedata.grant_lines — то же, что у item_grants); копия того же предмета со свежей строкой отдаёт её
записи надетого (server.App.fresh_grants), время надевания прежнее, файл забега пишется, когда ответ окна ушёл
(fresh_due). Запуск: python -m unittest planner.test_grantline"""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gamedata  # noqa: E402
import herostats  # noqa: E402
import itemcopy  # noqa: E402
import pinned  # noqa: E402
import server  # noqa: E402
import test_server  # noqa: E402

# посох автора (work/after-release/f2-skill-level): так он записан до 22:55 (герой 33-го уровня), так его копирует игра у
# героя 48-го уровня и выше, и так — если умению не хватит интеллекта на 12-й; тексты отличаются одной строкой
LINE9 = 'Дарует умение: Разрыв души 9 уровня (Макс. уровень 12)'
STAFF9 = '''Класс предмета: Посохи
Редкость: Редкий
Беспамятный напев
Раздирающий посох
--------
Требуется: Уровень 33, 60 Инт
--------
Гнезда: S S
--------
Уровень предмета: 48
--------
100% увеличение урона от чар (rune)
--------
Дарует умение: Разрыв души 9 уровня (Макс. уровень 12)
--------
{ Префикс "Катаклизменный" (Уровень: 3) — Хаос, Чародейский, Камень }
+3 к уровню всех камней умений чар хаоса
{ Префикс "Берилловый" (Уровень: 11) — Мана }
+21(20-28) к максимуму маны
{ Очернённое Префикс "Профессорский" (Уровень: 5) }
На 55(51-57)% больше урона от чар
{ Суффикс "тепла" (Уровень: 3) — Мана }
10(8-12)% повышение скорости регенерации маны
5% увеличение радиуса обзора
{ Суффикс "гнева" (Уровень: 4) — Чародейский, Критический }
31(30-36)% увеличение бонуса к критическому урону от чар
{ Суффикс "сноровки" (Уровень: 6) — Чародейский, Скорость }
21(19-23)% повышение скорости сотворения чар
'''
STAFF12 = STAFF9.replace(LINE9, 'Дарует умение: Разрыв души 12 уровня')
STAFF11 = STAFF9.replace(LINE9, 'Дарует умение: Разрыв души 11 уровня (Макс. уровень 12)')
# настоящая разница — другой предмет (случай 6 брифа): уровень предмета, число свойства, другое умение
OTHER = {'уровень предмета': STAFF12.replace('Уровень предмета: 48', 'Уровень предмета: 49'),
         'число свойства': STAFF12.replace('+21(20-28) к максимуму маны', '+22(20-28) к максимуму маны'),
         'другое умение': STAFF12.replace('Разрыв души 12 уровня', 'Снаряд хаоса 12 уровня')}
# тот же посох у английского клиента (подпись «Grants Skill», «Max Level» — слова игры этого языка)
STAFF_EN9 = '''Item Class: Staves
Rarity: Rare
Oblivion Chant
Rending Staff
--------
Requires: Level 33, 60 Int
--------
Sockets: S S
--------
Item Level: 48
--------
100% increased Spell Damage (rune)
--------
Grants Skill: Level 9 Soulrend (Max Level 12)
--------
{ Prefix Modifier "Cataclysmic" (Tier: 3) — Chaos, Caster, Gem }
+3 to Level of all Chaos Spell Skills
{ Prefix Modifier "Beryl" (Tier: 11) — Mana }
+21(20-28) to maximum Mana
'''
STAFF_EN12 = STAFF_EN9.replace('Level 9 Soulrend (Max Level 12)', 'Level 12 Soulrend')
# белый скипетр, синий жезл, уникальные поножи — как строки в записях автора (таблица брифа)
SCEPTRE2 = '''Класс предмета: Скипетры
Редкость: Обычный
Гремящий скипетр
--------
Дух: 100
--------
Требуется: Уровень 1
--------
Уровень предмета: 6
--------
Дарует умение: Приспешник скелет-воин 2 уровня (Макс. уровень 3)
'''
SCEPTRE3 = SCEPTRE2.replace('2 уровня (Макс. уровень 3)', '3 уровня')
WAND2 = '''Класс предмета: Жезлы
Редкость: Волшебный
Увядший жезл тепла
--------
Требуется: Уровень 1
--------
Уровень предмета: 9
--------
Дарует умение: Снаряд хаоса 2 уровня (Макс. уровень 3)
--------
{ Суффикс "тепла" (Уровень: 1) — Мана }
10(8-12)% повышение скорости регенерации маны
'''
WAND3 = WAND2.replace('2 уровня (Макс. уровень 3)', '3 уровня')
BOOTS7 = '''Класс предмета: Сапоги
Редкость: Уникальный
Трупная топь
Железные поножи
--------
Броня: 30
--------
Требуется: Уровень 11
--------
Уровень предмета: 26
--------
Дарует умение: Разложение 7 уровня (Макс. уровень 8)
--------
{ Уникальное свойство }
+12% к сопротивлению хаосу
'''
BOOTS8 = BOOTS7.replace('7 уровня (Макс. уровень 8)', '8 уровня')
NO_SKILL = test_server.ITEM          # доспех без умения


class Lines:
    """Признак «тот же предмет»: строка умения — какое умение и в какой форме подписи. Проверки — на двух мирах
    (GrantLineTest — текущие данные игры 1.0, GrantLineOldWorldTest — мир 0.5.5.10 по папке)."""
    world = 'new'

    @classmethod
    def setUpClass(cls):
        cls.cat = pinned.catalog() if cls.world == 'old' else gamedata.load(Path(HERE).parent / 'catalog' / 'data')
        if not cls.cat or not cls.cat.get('bases') or not cls.cat.get('gems'):
            raise unittest.SkipTest('каталог данных игры %s не собран' % cls.world)

    def item(self, text):
        return itemcopy.identify(self.cat, itemcopy.parse(text))

    def same(self, a, b):
        """Оба признака — одним словом: same_item и signature говорят одно."""
        x, y = self.item(a), self.item(b)
        self.assertEqual(itemcopy.same_item(x, y), herostats.signature(x) == herostats.signature(y))
        return itemcopy.same_item(x, y)

    def test_the_level_and_the_max_note_do_not_make_another_item(self):
        """Белый скипетр и синий жезл (оба мира): «2 уровня (Макс. уровень 3)» ≡ «3 уровня»; уровень — в grants."""
        self.assertTrue(self.same(SCEPTRE2, SCEPTRE3))
        self.assertTrue(self.same(WAND2, WAND3))
        self.assertEqual([g['level'] for g in self.item(SCEPTRE2)['grants'] + self.item(SCEPTRE3)['grants']], [2, 3])
        self.assertEqual([p.get('grant') for p in self.item(SCEPTRE3)['plain'] if p.get('grant')],
                         [{'skill': 'Skeletal Warrior', 'off': False}])
        self.assertFalse(self.same(SCEPTRE3, SCEPTRE3.replace('Приспешник скелет-воин', 'Снаряд хаоса')))

    def test_a_copy_without_catalog_is_known_by_its_text(self):
        """Без разбора по каталогу (parse без identify) строку умения узнать нечем — признак по тексту, как прежде."""
        a, b = itemcopy.parse(SCEPTRE2), itemcopy.parse(SCEPTRE3)
        self.assertFalse(itemcopy.same_item(a, b))
        self.assertTrue(itemcopy.same_item(a, itemcopy.parse(SCEPTRE2)))

    def test_the_mark_is_made_again_when_the_record_is_read(self):
        """Запись прежнего разбора — без метки строки (или с меткой не той строки): разбор при чтении забега (identify)
        ставит её заново, и запись узнаётся наравне со свежей копией."""
        old = json.loads(json.dumps(self.item(SCEPTRE2)))
        for p in old['plain']:
            p.pop('grant', None)
        old['plain'][0]['grant'] = {'skill': 'Chaos Bolt', 'off': False}       # чужая метка на строке «Дух: 100»
        self.assertFalse(itemcopy.same_item(old, self.item(SCEPTRE3)))
        itemcopy.identify(self.cat, old)
        self.assertEqual([p.get('grant', {}).get('skill') for p in old['plain']], [None, None, 'Skeletal Warrior'])
        self.assertTrue(itemcopy.same_item(old, self.item(SCEPTRE3)))


class GrantLineOldWorldTest(Lines, unittest.TestCase):
    """Мир 0.5.5.10 (каталог по папке): подписи формы «в левой руке» в его данных нет — обычная узнаётся так же."""
    world = 'old'

    @classmethod
    def setUpClass(cls):
        if not pinned.folder():
            raise unittest.SkipTest(pinned.MISSING)
        super().setUpClass()


class GrantLineTest(Lines, unittest.TestCase):
    """Текущие данные игры 1.0 — и только на них: посох автора (Разрыв души), английский клиент, все языки клиента и обе
    формы подписи."""

    def test_the_authors_staff(self):
        """«Разрыв души 9 уровня (Макс. уровень 12)» ≡ «12 уровня» ≡ «11 уровня (Макс. уровень 12)»; настоящая разница —
        уровень предмета, число свойства, другое умение, редкость — другой предмет."""
        self.assertTrue(self.same(STAFF9, STAFF12))
        self.assertTrue(self.same(STAFF9, STAFF11))
        self.assertEqual([self.item(t)['grants'][0]['level'] for t in (STAFF9, STAFF12, STAFF11)], [9, 12, 11])
        for why, text in OTHER.items():
            self.assertFalse(self.same(STAFF9, text), why)
        # редкость: её знает same_item (signature — нет, как прежде)
        self.assertFalse(itemcopy.same_item(self.item(STAFF9), self.item(STAFF12.replace('Редкость: Редкий', 'Редкость: Уникальный'))))
        self.assertFalse(self.same(NO_SKILL, STAFF9))
        self.assertTrue(self.same(NO_SKILL, NO_SKILL))

    def test_the_english_client(self):
        """Английский клиент: «Grants Skill: Level 9 Soulrend (Max Level 12)» ≡ «Level 12 Soulrend»."""
        self.assertTrue(self.same(STAFF_EN9, STAFF_EN12))
        self.assertEqual([self.item(t)['grants'][0]['level'] for t in (STAFF_EN9, STAFF_EN12)], [9, 12])
        self.assertFalse(self.same(STAFF_EN12, STAFF_EN12.replace('Soulrend', 'Chaos Bolt')))

    def test_every_client_language_and_both_forms(self):
        """Подписи и названия камней — из данных игры языка клиента. Обычная форма узнаётся на всех языках; форма «в левой
        руке» — где её подпись начинается с обычной (de, es, fr, ru, th — off: True). У pt, ja, ko, zh-Hant, tr она
        начинается иначе — строки не узнаёт и item_grants (признак — по тексту, как прежде). Французскую подпись этой
        формы игра дописала в 1.0.1."""
        names = {}
        for lang in ['en'] + sorted(self.cat.get('namePacks') or ()):
            pack = (gamedata.names_pack(self.cat, lang) or {}).get('names') or {}
            label = 'Grants Skill' if lang == 'en' else pack.get('Grants Skill')
            off = 'Grants Skill if in off hand' if lang == 'en' else pack.get('Grants Skill if in off hand')
            most = 'Max Level' if lang == 'en' else pack.get('Max Level')
            sw = self.cat['lang'][lang]['gems']['Skeletal Warrior'] if lang != 'en' else 'Skeletal Warrior'
            cb = self.cat['lang'][lang]['gems']['Chaos Bolt'] if lang != 'en' else 'Chaos Bolt'
            self.assertTrue(label and most, lang)

            def mark(text):
                it = itemcopy.identify(self.cat, {'lang': lang, 'plain': [{'text': text}], 'mods': []})
                return it['plain'][0].get('grant'), itemcopy.same_lines(it)
            low, top = mark('%s: %s 2 (%s 3)' % (label, sw, most)), mark('%s: %s 3' % (label, sw))
            self.assertEqual(low[0], {'skill': 'Skeletal Warrior', 'off': False}, lang)
            self.assertEqual(low[1], top[1], lang)
            self.assertNotEqual(low[1], mark('%s: %s 3' % (label, cb))[1], lang)
            if off is None:
                names[lang] = None
                continue
            got = mark('%s: %s 2 (%s 3)' % (off, sw, most))
            names[lang] = bool(got[0] and got[0]['off'])
            if got[0]:
                self.assertEqual(got[1], mark('%s: %s 3' % (off, sw))[1], lang)
                self.assertNotEqual(got[1], low[1], lang)          # другая форма подписи — другая строка
        self.assertEqual(names, {'en': True, 'de': True, 'es': True, 'fr': True, 'ja': False, 'ko': False, 'pt': False,
                                 'ru': True, 'th': True, 'zh-Hant': False, 'tr': False})


PLAN8 = {
    'slots': [{'id': 'weapon', 'name': 'Оружие', 'wear': [{'classes': ['Staff', 'Wand', 'Sceptre']}]},
              {'id': 'offhand', 'name': 'Вторая рука', 'wear': [{'classes': ['Sceptre', 'Focus']}]},
              {'id': 'boots', 'name': 'Сапоги', 'wear': [{'classes': ['Boots']}]}],
    'steps': test_server.PLAN['steps'],
    'stages': [{'id': 'start', 'name': 'Старт', 'stats': ['spirit', 'es']}],
    'goals': [{'id': 'w-any', 'slot': 'weapon', 'title': 'любое', 'any': True},
              {'id': 'o-any', 'slot': 'offhand', 'title': 'любой', 'any': True},
              {'id': 'b-any', 'slot': 'boots', 'title': 'любые', 'any': True}],
}


class GrantServerTest(unittest.TestCase):
    """Программа целиком: копия того же предмета со свежей строкой умения (F2, Ctrl+Alt+C, буфер — take_copy) — надетый
    предмет; запись надетого берёт свежий уровень, время надевания прежнее; «Игра» видит уровень сразу, файл забега —
    когда ответ окна ушёл."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.log, self.plan, self.runs = root / 'Client.txt', root / 'plan.json', root / 'runs'
        self.log.write_text(test_server.LOG, encoding='utf-8')
        self.plan.write_text(json.dumps(PLAN8, ensure_ascii=False), encoding='utf-8')
        self.app = server.App(self.log, self.plan, self.runs)
        with self.app.cond:
            self.app.load_plan()
            self.app.poll_log(initial=True)
            self.app.attach_run()
        if not (self.app.catalog or {}).get('bases'):
            self.skipTest('каталог данных игры не собран')

    def tearDown(self):
        self.tmp.cleanup()

    def wear(self, slot, text, ts):
        """Надеть: копия и «Надеть»; надет минуту назад (камни, вставленные потом, — после времени надевания)."""
        self.assertTrue(self.app.take_copy(text, ts=ts))
        self.assertTrue(self.app.wear({'row': 'slot:%s:' % slot}))
        rec = self.app.run.worn['%s/' % slot]
        rec['at'] -= 60
        self.app.save_run()
        return rec['at']

    def saved(self, slot):
        return json.loads(self.app._run_path().read_text(encoding='utf-8'))['worn']['%s/' % slot]

    def quiet(self):
        """Ответ окна о копии ушёл: тишина после копии дольше PATH_QUIET."""
        self.app._copy_mono = time.monotonic() - 2 * server.PATH_QUIET

    def answer(self):
        """Слово окна о копии (mode: worn — надетый, found — найденный; у найденного в этом плане слова может не быть —
        None) и ответы строк слотов (worn — это надетый предмет)."""
        cp = self.app.view()['copy']
        return (cp.get('answer') or {}).get('mode'), [r['verdict'] for r in cp['rows']]

    def level(self, slot):
        return [g['level'] for g in self.app.run.worn['%s/' % slot]['item']['grants']]

    def test_the_worn_staff_takes_the_fresh_level(self):
        """Случай 1: в записи «9 уровня (Макс. уровень 12)», копия «12 уровня» — надет; в записи level 12 и строка игры,
        время прежнее; «Игра» — умение 12-го уровня сразу; «Верстак» — надетый; файл забега — после ответа окна."""
        at = self.wear('weapon', STAFF9, 100.0)
        before = time.monotonic()
        self.assertTrue(self.app.take_copy(STAFF12, ts=200.0))
        rec = self.app.run.worn['weapon/']
        self.assertEqual((rec['at'], self.level('weapon')), (at, [12]))
        self.assertIn('Дарует умение: Разрыв души 12 уровня', [p['text'] for p in rec['item']['plain']])
        self.assertNotIn(LINE9, [p['text'] for p in rec['item']['plain']])
        self.assertEqual(self.answer(), ('worn', ['worn']))
        self.assertEqual([(x['skill'], x['level']) for x in self.app.view()['itemSkills']], [('Soulrend', 12)])
        if (self.app.catalog or {}).get('craft'):
            table = self.app.craft_view('ru')['table']
            self.assertEqual((table['worn'], table['verdict']), (True, 'worn'))
        # файл забега: пока ответ окна не ушёл — прежняя запись; потом — свежая, один раз
        self.assertEqual(self.saved('weapon')['item']['grants'][0]['level'], 9)
        self.assertGreaterEqual(self.app._copy_mono, before)        # отсчёт начала сама копия
        self.app._copy_mono = time.monotonic()                      # проверки выше на занятой машине идут дольше PATH_QUIET
        self.assertFalse(self.app.fresh_due())
        self.quiet()
        self.assertTrue(self.app.fresh_due())
        self.assertEqual((self.saved('weapon')['at'], self.saved('weapon')['item']['grants'][0]['level']), (at, 12))
        self.assertFalse(self.app.fresh_due())
        # программа перезапущена: запись из файла — тот же надетый
        again = server.App(self.log, self.plan, self.runs)
        with again.cond:
            again.load_plan()
            again.poll_log(initial=True)
            again.attach_run()
        self.assertTrue(again.take_copy(STAFF9, ts=300.0))
        self.assertEqual((again.view()['copy']['answer']['mode'], again.run.worn['weapon/']['at']), ('worn', at))

    def test_the_level_falls_back(self):
        """Случай 2: в записи «12 уровня», копия «11 уровня (Макс. уровень 12)» (интеллекта не хватило) — надет, в записи
        level 11 и строка с пределом, время прежнее."""
        at = self.wear('weapon', STAFF12, 100.0)
        self.assertTrue(self.app.take_copy(STAFF11, ts=200.0))
        rec = self.app.run.worn['weapon/']
        self.assertEqual((rec['at'], self.level('weapon')), (at, [11]))
        self.assertIn('Дарует умение: Разрыв души 11 уровня (Макс. уровень 12)', [p['text'] for p in rec['item']['plain']])
        self.assertEqual(self.answer()[0], 'worn')

    def test_a_white_sceptre_keeps_its_time_and_its_support(self):
        """Случай 3: белый скипетр «2 уровня (Макс. уровень 3)», копия «3 уровня» — надет, время прежнее, камень поддержки,
        вставленный после того, как скипетр надели, — на месте; «Надеть» ещё раз — тоже (правило 4: и у белого). Скипетр — в
        основной руке: при пустой основной игра наденет его туда."""
        at = self.wear('weapon', SCEPTRE2, 100.0)
        self.assertTrue(self.app.socket({'skill': 'Skeletal Warrior', 'support': 'Последний вздох (Last Gasp)', 'on': True}))

        def supports():
            return [len(x.get('supports') or ()) for x in self.app.view()['itemSkills'] if x['skill'] == 'Skeletal Warrior']
        self.assertEqual(supports(), [1])
        self.assertTrue(self.app.take_copy(SCEPTRE3, ts=200.0))
        self.assertEqual((self.app.run.worn['weapon/']['at'], self.level('weapon'), supports()), (at, [3], [1]))
        self.assertEqual(self.answer()[0], 'worn')
        self.assertTrue(self.app.take_copy(SCEPTRE2, ts=300.0) and self.app.wear({'row': 'slot:weapon:'}))
        self.assertEqual((self.app.run.worn['weapon/']['at'], self.level('weapon'), supports()), (at, [2], [1]))

    def test_a_magic_wand_and_unique_boots(self):
        """Случаи 4 и 5: синий жезл «2 уровня (Макс. уровень 3)» → «3 уровня», уникальные поножи «7 уровня (Макс. уровень
        8)» → «8 уровня» — надеты (ответ надетому), время прежнее."""
        at = self.wear('weapon', WAND2, 100.0)
        self.assertTrue(self.app.take_copy(WAND3, ts=200.0))
        self.assertEqual((self.app.run.worn['weapon/']['at'], self.level('weapon'), self.answer()[0]), (at, [3], 'worn'))
        at = self.wear('boots', BOOTS7, 300.0)
        self.assertTrue(self.app.take_copy(BOOTS8, ts=400.0))
        self.assertEqual((self.app.run.worn['boots/']['at'], self.level('boots'), self.answer()[0]), (at, [8], 'worn'))

    def test_a_real_difference_is_another_item(self):
        """Случай 6: уровень предмета, число свойства, другое умение — не надет, запись не меняется, файл не пишется."""
        at = self.wear('weapon', STAFF9, 100.0)
        for n, (why, text) in enumerate(OTHER.items()):
            self.assertTrue(self.app.take_copy(text, ts=200.0 + n))
            self.assertEqual(self.answer(), (None, ['same']), why)
            self.assertEqual((self.app.run.worn['weapon/']['at'], self.level('weapon')), (at, [9]), why)
            self.assertIsNone(self.app._grants_due, why)

    def test_the_english_client(self):
        """Случай 7: запись и копия английского клиента — подпись и название умения из данных игры этого языка."""
        at = self.wear('weapon', STAFF_EN9, 100.0)
        self.assertTrue(self.app.take_copy(STAFF_EN12, ts=200.0))
        self.assertEqual((self.app.run.worn['weapon/']['at'], self.level('weapon'), self.answer()[0]), (at, [12], 'worn'))

    def test_the_same_line_writes_nothing(self):
        """Копия текстом своей записи (и предмет без умения) — ответ как прежде, записи в файл нет."""
        self.wear('weapon', STAFF12, 100.0)
        before = self.app._run_path().read_bytes()
        self.assertTrue(self.app.take_copy(STAFF12, ts=200.0))
        self.assertIsNone(self.app._grants_due)
        self.quiet()
        self.assertFalse(self.app.fresh_due())
        self.assertEqual(self.app._run_path().read_bytes(), before)
        self.assertEqual(self.answer()[0], 'worn')

    def test_moved_and_twin_by_the_same_rule(self):
        """«Переложили» и «второй такой же» — тем же признаком: скипетр, записанный в основной руке «2 уровня», и его копия
        «3 уровня» — один предмет: «Надеть» во вторую руку уберёт запись основной (server.displaced), места записи того же
        предмета — _twin_spots."""
        self.wear('weapon', SCEPTRE2, 100.0)
        new = itemcopy.identify(self.app.catalog, itemcopy.parse(SCEPTRE3))
        self.assertEqual(self.app.displaced('offhand/', new), ['weapon/'])
        self.assertEqual(self.app._twin_spots(new), ['weapon/'])


if __name__ == '__main__':
    unittest.main()
