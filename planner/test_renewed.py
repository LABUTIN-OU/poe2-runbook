# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Вещь, полученная до обновления игры: предмет остаётся прежним, а клиент пишет его по своим новым таблицам — другие
границы ступеней, названия, слова строк и требования (1.0.1: границы 94 ступеней, имена 90 монет, требования 28
нагрудников). Запись надетого, сделанная раньше, узнаёт его копию (itemcopy.same_item), берёт её себе
(server.App.fresh_grants), а помнит то, что сама уже знала: базу и семейство свойства. Настоящая разница — другое число,
ступень, свойство, уровень предмета, качество — по-прежнему другой предмет.
Запуск: python -X utf8 -m unittest planner.test_renewed"""
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import coins  # noqa: E402
import gamedata  # noqa: E402
import itemcopy  # noqa: E402
import server  # noqa: E402
import test_server  # noqa: E402

CAT = gamedata.load(HERE.parent / 'catalog' / 'data')

RING = '''Класс предмета: Кольца
Редкость: Редкий
Вихрь скорби
Кольцо с сапфиром
--------
Требуется: Уровень 45
--------
Уровень предмета: 60
--------
{ Собственное свойство — Стихийный, Холод, Сопротивление }
+25(20-30)% к сопротивлению холоду (implicit)
--------
{ Префикс "Горький" (Уровень: 4) — Урон, Стихийный, Холод }
14(13-17)% увеличение урона от холода
{ Префикс "Здоровый" (Уровень: 6) — Здоровье }
+43(40-54) к максимуму здоровья
{ Суффикс "саламандры" (Уровень: 5) — Стихийный, Огонь, Сопротивление }
+24(21-25)% к сопротивлению огню
'''
RING_NOW = RING.replace('14(13-17)%', '14(15-18)%')
BLUE = '''Класс предмета: Кольца
Редкость: Волшебный
Горький Железное кольцо
--------
Уровень предмета: 30
--------
{ Префикс "Горький" (Уровень: 5) — Урон, Стихийный, Холод }
10(8-12)% увеличение урона от холода
'''
BLUE_NOW = BLUE.replace('10(8-12)%', '10(12-14)%').replace('Горький', 'Морозный')
VEST = '''Класс предмета: Нательные доспехи
Редкость: Редкий
Шкура ворона
Изысканный нагрудник
--------
Качество: +20%
Уклонение: 510 (augmented)
--------
Требуется: Уровень 61, 113 Ловк
--------
Гнезда: S S
--------
Уровень предмета: 66
--------
18% повышение брони, уклонения и энергетического щита (rune)
--------
{ Префикс "Здоровый" (Уровень: 6) — Здоровье }
+43(40-54) к максимуму здоровья
'''
VEST_NOW = VEST.replace('113 Ловк', '105 Ловк').replace('18% повышение брони', '18% увеличение брони').replace(
    'Уклонение: 510', 'Уклонение: 535')
COIN = '''Класс предмета: Монеты
Редкость: Волшебный
Монета Просперо - Stone Skin
--------
Уровень предмета: 70
--------
{ Префикс "Живучий" (Уровень: 3) }
+30(25-35) к максимуму здоровья
{ Суффикс "- Stone Skin" }
На 18(16-24)% больше брони от надетого нательного доспеха
--------
Осквернено
'''
COIN_NOW = COIN.replace('Stone Skin', 'Каменная кожа').replace('18(16-24)%', '18(20-24)%')


def item(text, cat=CAT):
    return itemcopy.identify(cat, itemcopy.parse(text))


def saved(x):
    """Запись предмета из файла забега."""
    return json.loads(json.dumps(x, ensure_ascii=False))


@unittest.skipUnless(CAT and CAT.get('bases') and (CAT.get('coins') or {}).get('names'), 'каталог данных игры 1.0 не собран')
class SameItemTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.addClassCleanup(itemcopy.use_catalog, itemcopy._CAT)
        itemcopy.use_catalog(CAT)

    def same(self, a, b):
        x, y = saved(item(a)), item(b)
        self.assertEqual(itemcopy.same_item(x, y), itemcopy.same_item(y, x))
        return itemcopy.same_item(x, y)

    def test_new_ranges_names_words_and_needs_are_the_same_item(self):
        """Редкое и волшебное кольцо (границы, имя свойства в названии), нагрудник (требования и уклонение базы, слова
        руны), монета (имя и границы)."""
        for old, now in ((RING, RING_NOW), (BLUE, BLUE_NOW), (VEST, VEST_NOW), (COIN, COIN_NOW)):
            self.assertNotEqual(old, now)
            self.assertTrue(self.same(old, now), now.split('\n')[2])
            self.assertTrue(self.same(old, old))

    def test_a_real_difference_is_another_item(self):
        for old, now, was, new in ((RING, RING_NOW, '14(15-18)%', '15(15-18)%'),                  # число свойства
                                   (RING, RING_NOW, 'предмета: 60', 'предмета: 61'),
                                   (RING, RING_NOW, 'урона от холода', 'урона от огня'),          # другое свойство, число то же
                                   (RING, RING_NOW, '+25(20-30)%', '+26(20-30)%'),                # собственное свойство
                                   (RING, RING_NOW, 'Кольцо с сапфиром', 'Кольцо с рубином'),
                                   (RING, RING_NOW, 'Редкий', 'Уникальный'),
                                   (BLUE, BLUE_NOW, '(Уровень: 5)', '(Уровень: 4)'),              # у волшебного в счёт и ступень
                                   (BLUE, BLUE_NOW, 'урона от холода', 'урона от молнии'),
                                   (VEST, VEST_NOW, 'Качество: +20%', 'Качество: +10%'),
                                   (VEST, VEST_NOW, 'Гнезда: S S', 'Гнезда: S'),
                                   (VEST, VEST_NOW, '18% увеличение брони', '20% увеличение брони'),
                                   (COIN, COIN_NOW, '\n--------\nОсквернено', ''),
                                   (COIN, COIN_NOW, '18(20-24)%', '21(20-24)%')):
            self.assertEqual(now.count(was), 1, was)
            self.assertFalse(self.same(old, now.replace(was, new)), new)

    def test_a_rare_name_translated_again(self):
        """Имя редкого клиент складывает из своих слов и тоже переводит заново: предмет узнают три совпавших аффикса, двух
        мало; имя уникального — его собственное."""
        self.assertTrue(self.same(RING, RING_NOW.replace('Вихрь скорби', 'Скорбный вихрь')))
        cut = lambda t: t[:t.index('{ Суффикс')]                                                  # noqa: E731
        self.assertTrue(self.same(cut(RING), cut(RING_NOW)))
        self.assertFalse(self.same(cut(RING), cut(RING_NOW).replace('Вихрь скорби', 'Скорбный вихрь')))
        belt = ('Класс предмета: Пояса\nРедкость: Уникальный\nРемень Мегинорда\nСыромятный пояс\n--------\nУровень предмета: 11\n'
                '--------\n{ Уникальное свойство }\n+43(40-50) к силе\n{ Уникальное свойство }\n+11(10-15)% к сопротивлению холоду\n'
                '--------\nС Каомом мог помериться силой\nтолько великий Мегинорд с севера.\n')
        self.assertTrue(self.same(belt, belt.replace('(40-50)', '(45-55)').replace('только великий', 'один лишь')))
        self.assertFalse(self.same(belt, belt.replace('Ремень Мегинорда', 'Пояс Мегинорда').replace('(40-50)', '(45-55)')))

    def test_a_line_the_catalogue_does_not_know(self):
        """Прежних слов строки в каталоге нет: у предмета, узнанного по имени (редкий, уникальный) или по другому свойству
        (волшебный), числа её говорят, что это она; одной такой строки мало."""
        gone = lambda t: t.replace('увеличение урона от холода', 'больше стужи прежними словами')  # noqa: E731
        self.assertTrue(self.same(gone(RING), RING_NOW))
        self.assertFalse(self.same(gone(BLUE), BLUE_NOW))
        two = '{ Суффикс "саламандры" (Уровень: 5) — Стихийный, Огонь, Сопротивление }\n+24(21-25)% к сопротивлению огню\n'
        self.assertTrue(self.same(gone(BLUE) + two, BLUE_NOW + two))

    def test_an_item_improved_after_the_update(self):
        """Волшебное кольцо, усиленное уже у нового клиента, — то же кольцо (improved): прежняя строка на месте, хоть
        границы её другие."""
        two = '{ Суффикс "саламандры" (Уровень: 5) — Стихийный, Огонь, Сопротивление }\n+24(21-25)% к сопротивлению огню\n'
        old = saved(item(BLUE))
        self.assertTrue(itemcopy.improved(old, item(BLUE_NOW + two)))
        self.assertFalse(itemcopy.improved(old, item(BLUE_NOW.replace('10(12-14)%', '13(12-14)%') + two)))


@unittest.skipUnless(CAT and CAT.get('bases') and (CAT.get('coins') or {}).get('names'), 'каталог данных игры 1.0 не собран')
class RecordTest(unittest.TestCase):
    """Что запись прежней версии помнит сама."""

    def test_a_base_renamed_by_the_client(self):
        """База узнаётся по английскому имени из записи, когда прежнего её названия у клиента нет."""
        old = saved(item(VEST))
        old['base'] = 'Прежнее имя нагрудника'
        new = itemcopy.identify(CAT, saved(old))
        self.assertEqual((new['base_en'], new['cls_id'], new['tags']), ('Exquisite Vest', 'Body Armour', item(VEST)['tags']))
        fresh = itemcopy.parse(VEST.replace('Изысканный нагрудник', 'Прежнее имя нагрудника'))
        self.assertIsNone(itemcopy.identify(CAT, fresh).get('base_en'))        # копия без записи: базы нет

    def test_a_property_with_new_numbers_and_words(self):
        """«Огромная форма (Hulking Form)»: до 1.0.1 — сила малых пассивных умений, теперь — своё свойство. Запись и цель
        плана с прежним семейством читаются нынешним."""
        now = next((k for k in CAT['mods'] if k.startswith('AssassinTitanSmallPassiveEffect|')), None)
        self.assertEqual(now, 'AssassinTitanSmallPassiveEffect|suffix|has_hulking_form|40')
        was = 'AssassinTitanSmallPassiveEffect|suffix|small_passives_effect_+%|40'
        self.assertEqual([gamedata.family_now(CAT, k) for k in (was, now, was.replace('|suffix|', '|prefix|'), 'Нет|suffix|x|40', None)],
                         [now, now, None, None, None])
        line = 'На 18(16-24)% больше брони от надетого нательного доспеха'
        rec = itemcopy.parse(COIN.replace('Stone Skin', 'Hulking Form').replace(line, '12(10-14)% усиление эффекта малых пассивных умений'))
        rec['mods'][1]['fam'] = was
        self.assertEqual(coins.fam_of(itemcopy.identify(CAT, rec)), now)
        # надетая монета, скопированная теперь, — та же (и после записи в файл); с другой приставкой и другая монета — нет
        fresh = COIN.replace('Stone Skin', 'Огромная форма').replace(line, coins.lines(CAT, now, 'ru')[-1])
        self.assertEqual(coins.fam_of(item(fresh)), now)
        for _again in range(2):
            rec = itemcopy.identify(CAT, saved(rec))
            self.assertTrue(itemcopy.same_item(rec, item(fresh)))
            for other in (fresh.replace('+30(25-35)', '+31(25-35)'), COIN_NOW):
                self.assertFalse(itemcopy.same_item(rec, item(other)))
        goals = [{'id': 'c1', 'slot': 'coins', 'title': 'Hulking Form', 'fam': was}]
        got = gamedata.titles_now(CAT, {'goals': goals})['goals'][0]
        self.assertEqual((got['fam'], got['title']), (now, 'Огромная форма (Hulking Form)'))
        self.assertTrue(coins.fits(got, dict(rec, cls_id=coins.CLASS)))

    def test_a_coin_goal_is_named_as_the_client_names_it(self):
        fam = next(k for k, n in CAT['coins']['names'].items() if n.get('en') == 'Stone Skin')
        one = lambda title: gamedata.titles_now(CAT, {'goals': [{'id': 'c', 'slot': 'coins', 'title': title, 'fam': fam}]})  # noqa: E731
        self.assertEqual(one('Stone Skin')['goals'][0]['title'], 'Каменная кожа (Stone Skin)')
        self.assertEqual(one('Прежнее имя (Stone Skin)')['goals'][0]['title'], 'Каменная кожа (Stone Skin)')
        self.assertEqual(one('моя броня')['goals'][0]['title'], 'моя броня')            # слова автора
        whole = {'goals': [{'id': 'c', 'slot': 'coins', 'title': 'Каменная кожа (Stone Skin)', 'fam': fam}]}
        self.assertIs(gamedata.titles_now(CAT, whole), whole)


def ru_names(layer):
    """{английское имя: {имена}} баз, камней и уникальных предметов русского слоя каталога."""
    out = {}
    for part in ('bases', 'gems'):
        for en, name in layer.get(part, {}).items():
            out.setdefault(en, set()).add(name.strip().lower())
    for name, ens in (layer.get('uniques') or {}).items():
        for en in [ens] if isinstance(ens, str) else ens:
            out.setdefault(en, set()).add(name.strip().lower())
    return out


class FormerNamesTest(unittest.TestCase):
    """Вещь, которую игра переименовала: цель плана, записанного прежней программой, зовётся нынешним именем. Прежние имена помнит каталог
    (namesWas, catalog/extra/lang-ru.json); до 1.0.1.7 «Наряд аскета (Ascetic Garb)» так и оставался."""
    RU = CAT['lang']['ru'] if CAT else {}

    def now(self, title, **goal):
        return gamedata.titles_now(CAT, {'goals': [dict(goal or {'slot': 'body'}, id='g', title=title)]})['goals'][0]['title']

    def test_every_former_name_is_renewed(self):
        self.assertEqual(self.now('Наряд аскета (Ascetic Garb): с сокетами'), 'Одеяние аскета (Ascetic Garb): с сокетами')
        self.assertGreater(len(self.RU['namesWas']), 20)
        for en, was in self.RU['namesWas'].items():
            goal = {'kind': 'support', 'for': 'x'} if en in self.RU['gems'] else {'slot': 'body'}
            want = gamedata.skill_title(CAT, en) if 'kind' in goal else next(t for t in (gamedata.base_title(CAT, en), gamedata.unique_title(CAT, en)) if t != en)
            for name in was:
                self.assertEqual(self.now('%s (%s)' % (name, en), **goal), want)
                self.assertNotIn(name.lower(), ru_names(self.RU)[en], en)              # записано именно прежнее

    def test_only_the_name_of_the_thing_changes(self):
        """Имя без пары — когда так сейчас не зовут ничего: «Фальшион» теперь другой меч. Слова автора и чужая пара — как записаны."""
        self.assertEqual(self.now('Наряд аскета'), 'Одеяние аскета')
        self.assertEqual(self.now('Фальшион (Dark Blade)'), 'Тёмный клинок (Dark Blade)')
        for title in ('Фальшион', 'Фальшион (Falchion)', 'Мой наряд аскета (Ascetic Garb)', 'Наряд аскета (Iron Ring)', 'Одеяние аскета (Ascetic Garb)', 'наряд'):
            self.assertEqual(self.now(title), title)
        self.assertEqual(self.now('Песчаный скачок', kind='skill'), 'Песчаный скачок')          # камень без пары — как записан
        self.assertEqual(self.now('Наряд аскета (Ascetic Garb)', kind='task'), 'Наряд аскета (Ascetic Garb)')      # не вещь слота

    def test_no_former_name_is_forgotten(self):
        """Каталоги прежних версий игры, что ещё лежат рядом: каждое имя вещи, которого игра больше не пишет, записано. Не прошёл после новой
        версии игры — допишите названные имена в namesWas (catalog/extra/lang-ru.json) и пересоберите каталог."""
        here, now, seen, missing = Path(CAT['dir']), ru_names(self.RU), 0, {}
        kept = {en: {x.lower() for x in was} for en, was in self.RU['namesWas'].items()}
        for part in ('basesOther', 'gemsOther'):                       # имена других записей той же вещи — их знает base_now
            for en, more in (self.RU.get(part) or {}).items():
                kept.setdefault(en, set()).update(x.lower() for x in more)
        for file in here.parent.glob('*/lang-ru.json'):
            if file.parent != here:
                seen += 1
                for en, names in ru_names(json.loads(file.read_text(encoding='utf-8'))).items():
                    for name in names - {en.lower()} - now.get(en, names) - kept.get(en, set()):
                        missing.setdefault(en, set()).add(name)
        if not seen:
            self.skipTest('каталогов прежних версий игры рядом нет')
        self.assertEqual(missing, {})


PLAN = {
    'slots': [{'id': 'ring1', 'name': 'Кольцо 1', 'wear': [{'classes': ['Ring']}]},
              {'id': 'ring2', 'name': 'Кольцо 2', 'wear': [{'classes': ['Ring']}]}],
    'steps': test_server.PLAN['steps'],
    'stages': [{'id': 'start', 'name': 'Старт', 'stats': ['life', 'res_fire']}],
    'goals': [{'id': 'r1', 'slot': 'ring1', 'title': 'любое', 'any': True}, {'id': 'r2', 'slot': 'ring2', 'title': 'любое', 'any': True}],
}


class WornTest(unittest.TestCase):
    """Программа целиком: запись надетого сделана до обновления, копия — после."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.log, self.plan, self.runs = root / 'Client.txt', root / 'plan.json', root / 'runs'
        self.log.write_text(test_server.LOG, encoding='utf-8')
        self.plan.write_text(json.dumps(PLAN, ensure_ascii=False), encoding='utf-8')
        self.app = server.App(self.log, self.plan, self.runs)
        with self.app.cond:
            self.app.load_plan()
            self.app.poll_log(initial=True)
            self.app.attach_run()
        if not (self.app.catalog or {}).get('bases'):
            self.skipTest('каталог данных игры не собран')

    def answer(self):
        """Ответ окна о копии — готовый: счёт пути идёт своим потоком."""
        until = time.monotonic() + 60
        while True:
            cp = self.app.view()['copy']
            if not cp.get('pending'):
                return cp['answer']['mode'], cp['answer']['kind'], cp['answer'].get('why')
            self.assertLess(time.monotonic(), until, 'окно всё ещё «СЧИТАЮ»')
            time.sleep(0.02)

    def test_the_advice_is_the_same(self):
        """Состояние посчитано до копии, с прежней записью: ответ о крафте надетого — тот же, что о прежнем тексте (в него
        же попадает и повторная копия), а не «не вкладывать», как о чужом предмете."""
        self.assertTrue(self.app.take_copy(RING, ts=100.0))
        self.assertTrue(self.app.wear({'row': 'slot:ring1:'}))
        self.app.view()
        self.assertTrue(self.app.take_copy(RING, ts=150.0))
        was = self.answer()
        self.assertEqual(was[0], 'worn')
        self.assertNotEqual(was[1], 'noinvest')
        for n in range(2):
            self.assertTrue(self.app.take_copy(RING_NOW, ts=200.0 + n))
            self.assertEqual(self.answer(), was)

    def test_the_worn_ring_changed_in_the_game_is_worn(self):
        """Игрок улучшил надетое в игре — сферой, руной, качеством: прежнего кольца больше нет, и окно говорит о нём как о надетом, а не «НЕ
        НУЖНО» (31.12.2026: шлем автора после деталей доспеха). Запись новая, время надевания прежнее, в файл — раз."""
        self.assertTrue(self.app.take_copy(RING, ts=100.0))
        self.assertTrue(self.app.wear({'row': 'slot:ring1:'}))
        at = self.app.run.worn['ring1/']['at']
        for n, text in enumerate((RING.replace('+25(20-30)%', '+29(20-30)%'), RING.replace('14(13-17)%', '17(13-17)%'))):
            self.assertTrue(self.app.take_copy(text, ts=200.0 + n))
            self.assertEqual(self.answer()[0], 'worn')
            self.assertEqual([r['verdict'] for r in self.app.view()['copy']['rows'] if r['slot'] == 'ring1'], ['worn'])
            self.assertEqual((self.app.run.worn['ring1/']['at'], itemcopy.parse(text)['mods'][n]['lines']), (at, self.app.run.worn['ring1/']['item']['mods'][n]['lines']))
        self.app._copy_mono = time.monotonic() - 2 * server.PATH_QUIET
        self.assertEqual([self.app.fresh_due(), self.app.fresh_due()], [True, False])

    def test_the_worn_ring_is_worn_and_its_record_takes_the_new_text(self):
        self.assertTrue(self.app.take_copy(RING, ts=100.0))
        self.assertTrue(self.app.wear({'row': 'slot:ring1:'}))
        at = self.app.run.worn['ring1/']['at']
        for n, text in enumerate((RING_NOW, RING_NOW)):
            self.assertTrue(self.app.take_copy(text, ts=200.0 + n))
            rec, view = self.app.run.worn['ring1/'], self.app.view()['copy']
            self.assertEqual(view['answer']['mode'], 'worn')
            self.assertEqual({r['slot']: r['verdict'] for r in view['rows']}['ring1'], 'worn')
            self.assertEqual((rec['at'], rec['item']['mods'][1]['lines']), (at, ['14(15-18)% увеличение урона от холода']))
        # в файл — один раз, когда ответ окна ушёл
        self.app._copy_mono = time.monotonic() - 2 * server.PATH_QUIET
        self.assertEqual([self.app.fresh_due(), self.app.fresh_due()], [True, False])
        kept = json.loads(self.app._run_path().read_text(encoding='utf-8'))['worn']
        self.assertEqual((list(kept), kept['ring1/']['at'], kept['ring1/']['item']['mods'][1]['lines']),
                         (['ring1/'], at, ['14(15-18)% увеличение урона от холода']))
        # другое кольцо — не надетое: запись прежняя
        self.assertTrue(self.app.take_copy(RING_NOW.replace('14(15-18)%', '16(15-18)%').replace('Вихрь скорби', 'Вихрь страха'), ts=300.0))
        self.assertNotEqual({r['slot']: r['verdict'] for r in self.app.view()['copy']['rows']}['ring1'], 'worn')
        self.assertEqual(self.app.run.worn['ring1/']['item']['mods'][1]['lines'], ['14(15-18)% увеличение урона от холода'])


if __name__ == '__main__':
    unittest.main()
