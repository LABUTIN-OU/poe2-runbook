# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Окно F2 и места, которые закрывает уникальный предмет: «Невозможно использовать нагрудную броню» («Несущий дождь (The Bringer of
Rain)»), «Невозможно использовать другие кольца» («Воровская мука (Thief's Torment)»), «Можно держать только в правой руке» («Эхо
Каландры (Echo of Kalandra)»). До 26.12.2026 окно их не спрашивало: на вещь для закрытого места отвечало «НАДЕТЬ · слот пуст», а при
копии самого уникального предмета молчало о том, что уйдёт. «Игра» при этом звала искать вещь в закрытое место. Правила — из
таблицы рук каталога (hands.json: closes, only), имён предметов программа не знает.
То же говорят узлы: «Не может использовать обереги» («Оазис (Oasis)») и «Можно использовать только обычный нательный доспех»
(«Шедевр кузнеца (Smith's Masterwork)») — о них NodeTest и NodePlanTest (до 1.0.1.7 их не спрашивал никто).
Запуск: python -X utf8 -m unittest planner.test_closedplaces"""
import json
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import buildcheck  # noqa: E402
import gamedata  # noqa: E402
import hands  # noqa: E402
import herodamage  # noqa: E402
import i18n  # noqa: E402
import server  # noqa: E402
import slotwear  # noqa: E402
import test_flaskplaces  # noqa: E402
import test_weaponneeds as needs  # noqa: E402

CAT = gamedata.load(HERE.parent / 'catalog' / 'data')
HAVE = bool(CAT and CAT.get('hands') and CAT.get('uniques'))
RU = CAT['lang']['ru']['bases'] if HAVE else {}
BLOOD = 'passive_keystone_giants_blood'         # узел «Кровь гиганта (Giant's Blood)»
LOG = ('2026/11/11 20:06:00 1 a [DEBUG Client 1] Generating level 1 area "G1_1" with seed 1\n'
       '2026/11/11 20:07:00 1 a [INFO Client 1] [SCENE] Set Source [Берег реки]\n')
TOOK = '2026/11/11 20:08:00 1 a [INFO Client 1] Successfully allocated passive skill id: %s, name: %s\n'
TAKEN = TOOK % (BLOOD, 'Кровь гиганта')
OASIS, SMITH = 'passive_keystone_oasis', 'AscendancyWarrior3Notable6_0'
NO_BODY, NO_RINGS, MAIN_ONLY = 'Невозможно использовать нагрудную броню', 'Невозможно использовать другие кольца', 'Можно держать только в правой руке'


def copy(cls, name, base, *lines, rare=True, rarity=None):
    """Копия предмета из клиента: класс, имя (у обычного и волшебного его нет), база (по-английски, как в каталоге), строки свойств."""
    head = '{ Префикс "Здоровый" (Ранг: 1) }' if rare else '{ Уникальный модификатор }'
    return 'Класс предмета: %s\nРедкость: %s\n%s%s\n--------\nУровень предмета: 80\n--------\n%s' % (
        cls, rarity or ('Редкий' if rare else 'Уникальный'), name and name + '\n', RU.get(base, base), ''.join('%s\n%s\n' % (head, ln) for ln in lines))


LIFE = '+%d к максимуму здоровья'
RAIN = copy('Шлемы', 'Несущий дождь', 'Decorated Helm', NO_BODY, LIFE % 80, rare=False)
TORMENT = copy('Кольца', 'Воровская мука', 'Emerald Ring', NO_RINGS, '+10 к силе', rare=False)
ECHO = copy('Двуручные мечи', 'Эхо Каландры', 'Primordial Blade', MAIN_ONLY, rare=False)
SWORDS = [copy('Двуручные мечи', name, 'Primordial Blade') for name in ('Меч бури', 'Меч горя')]
BODY = copy('Нательные доспехи', 'Панцирь бури', 'Rusted Cuirass', LIFE % 100)
HELMET = copy('Шлемы', 'Венец бури', 'Decorated Helm', LIFE % 40)
WAND, SCEPTRE = copy('Жезлы', 'Жало бури', 'Withered Wand'), copy('Скипетры', 'Зов бури', 'Rattling Sceptre')
FOCUS = copy('Фокусы', 'Око бури', 'Twig Focus', LIFE % 30)
KNIVES = [copy('Кинжалы', name, base, LIFE % n) for name, base, n in (('Клык бури', 'Engraved Knife', 30), ('Клык горя', 'Moon Dagger', 40))]
RINGS = [copy('Кольца', name, base, LIFE % n) for name, base, n in (('Вихрь горя', 'Iron Ring', 100), ('Око горя', 'Lazuli Ring', 20))]
GONE = 'уйдёт: %s'
PLAIN, MAGIC = (copy('Нательные доспехи', '', 'Rusted Cuirass', *lines, rarity=word) for word, *lines in (('Обычный',), ('Волшебный', LIFE % 20)))
FAMED = copy('Нательные доспехи', 'Кровь Бронтида', 'Rusted Cuirass', LIFE % 60, rare=False)
CHARMS = [re.sub(r'\([\d-]+\)', '', text) for text in (test_flaskplaces.THAWING_98, test_flaskplaces.THAWING_160)]
BELT = re.sub(r'\([\d-]+\)', '', test_flaskplaces.BELT_2)
NO_CHARMS, NORMAL = 'место закрывает «Оазис (Oasis)»', 'Можно использовать только обычный нательный доспех'


@unittest.skipUnless(HAVE, 'каталог данных игры не собран')
class RuleTest(unittest.TestCase):
    """Правило несёт сам предмет строкой своего свойства — на любом языке клиента."""

    def test_the_line_in_every_language(self):
        for eid, field in (('no-body-armour', 'closes'), ('no-other-rings', 'closes'), ('main-hand-only', 'only')):
            stat = next(e['stats'][0] for e in hands.saying(CAT, field) if e['id'] == eid)
            for lang, pack in CAT['lang'].items():
                line = pack['stats'][stat][0]
                item = {'lang': lang, 'mods': [{'kind': 'unique', 'shapes': [line]}]}
                self.assertEqual([e['id'] for e in hands.own(CAT, item, field)], [eid], (lang, line))
                self.assertEqual(hands.own(CAT, item, 'only' if field == 'closes' else 'closes'), [], lang)

    def test_places_an_item_closes(self):
        rain, torment = ({'lang': 'ru', 'mods': [{'shapes': [x]}]} for x in (NO_BODY, NO_RINGS))
        plan = {'slots': [{'id': 'helmet', 'takes': ['Helmet']}, {'id': 'body', 'takes': ['Body Armour']}, {'id': 'ring1', 'takes': ['Ring']},
                          {'id': 'ring2', 'classes': ['Ring']}, {'id': 'both', 'takes': ['Ring', 'Amulet']}, {'id': 'free', 'takes': []}]}
        kinds = slotwear.kinds(plan)
        self.assertEqual((kinds['ring2'], kinds['free']), (frozenset({'Ring'}), frozenset()))
        self.assertEqual(hands.shuts(CAT, 'helmet', rain, kinds), ['body'])
        self.assertEqual([hands.shuts(CAT, sid, torment, kinds) for sid in ('ring1', 'ring2')], [['ring2'], ['ring1']])
        # у прочих предметов, у класса строкой и у пустого места правил нет
        self.assertEqual([hands.shuts(CAT, 'helmet', x, kinds) for x in ({'lang': 'ru', 'mods': [{'shapes': ['+# к духу']}]}, 'Helmet', None)], [[]] * 3)
        self.assertEqual(hands.shuts({}, 'helmet', rain, kinds), [])


class Window(unittest.TestCase):
    """Настоящая программа: копия предмета — ответ окна — «Надеть» — «Крафт»."""

    def app(self, log=LOG, goals=()):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for name, what in (('plan.json', {'version': 2, 'route': 'route.json', 'build': 'build.json'}),
                           ('route.json', {'id': 'r', 'steps': [{'id': 's1', 'zone': 'G1_1', 'name': 'Шаг 1'}]}),
                           ('build.json', {'title': 'Учебный билд', 'hero': {'class': 'Warrior'}, 'goals': list(goals), 'stages': [
                               {'id': 'e', 'name': 'Начало', 'stats': {'order': ['life'], 'sum': ['str'], 'tie': []}}]})):
            (root / name).write_text(json.dumps(what, ensure_ascii=False), encoding='utf-8')
        (root / 'Client.txt').write_text(log, encoding='utf-8')
        app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs', backup_dir=root / 'backup')
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        self.assertEqual(app.plan_problems, [])
        return app

    def ask(self, app, text):
        """Копия предмета -> (слово окна, {место: строка}). Ответ, который ждёт счёта пути крафта, приходит не сразу (pending)."""
        self.assertTrue(app.take_copy(text))
        until = time.time() + 120
        while True:
            with app.cond:
                cp = app.view(bosses=False)['copy']
            if not cp.get('pending') or time.time() > until:
                return cp['answer'], {r['slot']: r for r in cp['rows']}
            time.sleep(0.05)

    def put(self, app, text, slot):
        self.ask(app, text)
        self.assertTrue(app.wear({'row': 'slot:%s:' % slot}), slot)

    def record(self, app, text, spot):
        """Запись, какую оставляла прежняя версия: предмет «надет» в место, которое закрыто."""
        self.assertTrue(app.take_copy(text))
        with app.cond:
            app.run.worn[spot] = {'at': max(e['at'] for e in app.run.worn.values()) + 5, 'item': app.copied}
            app.copied = None
            app._bump()

    def worn(self, app):
        return {k: str(e['item']['name']) for k, e in app.run.worn.items()}

    def refused(self, row, line):
        """Место закрыто: слово строки, причина и проверка надевания — те же, что у рук («НЕ НУЖНО», строка под словом)."""
        hand = row.get('hand') or {}
        self.assertEqual((row['answer']['kind'], str(row['answer']['why']), hand.get('state'), str(hand.get('line'))), ('no', line, 'no', line))
        self.assertEqual((row['keep'], row['empty'], row['verdict']), (False, False, 'unknown'))
        self.assertEqual((row['wear']['state'], [str(x) for x in row['wear']['lines']], row['wear']['hand']), ('no', [line], True))

    def craft(self, app, slot):
        view = app.craft_view('ru')
        self.assertFalse(view.get('error'))
        return next(r for grp in view['slots'].values() for r in grp or () if r['slot'] == slot)

    def taken(self, app):
        """Места, базу которых «Игра» показывает надетой или найденной."""
        with app.cond:
            rows = [r for r in app.view(bosses=False)['holders'] if r.get('slot')]
        return sorted(r['slot'] for r in rows if (r.get('base') or {}).get('have') or (r.get('base') or {}).get('bag'))

    def goals(self, app):
        """Цели мест на странице «Игра»: {id: (срочность, почему не ищут)}."""
        with app.cond:
            v = app.view(bosses=False)
        lads = [x for r in v['holders'] if r.get('slot') for x in (r.get('base'), *(r.get('parts') or ())) if x]
        rows = [g for x in lads for g in (x['have'], x['next'], x['later']) if g] + list((v.get('charms') or {}).get('goals') or ())
        return {g['id']: (g['urgency'], g['since'] and i18n.to(g['since'], 'ru')) for g in rows}


@unittest.skipUnless(HAVE, 'каталог данных игры не собран')
class WindowTest(Window):
    """Место закрывает надетый уникальный предмет."""

    def test_body_armour_under_a_helmet_that_closes_it(self):
        app = self.app()
        self.put(app, RAIN, 'helmet')
        answer, rows = self.ask(app, BODY)
        self.refused(rows['body'], 'место закрывает «Несущий дождь»')
        self.assertEqual((answer['kind'], answer['why']), ('nowear', 'место закрывает «Несущий дождь»'))
        self.assertEqual([i18n.to(rows['body']['hand']['line'], lang).split('«')[0].split('“')[0] for lang in ('ru', 'en')], ['место закрывает ', 'blocked by '])
        # ни кнопка, ни клавиша не надевают
        self.assertFalse(app.wear({'row': 'slot:body:'}))
        self.assertFalse(app.hotkey_wear())
        self.assertEqual(self.worn(app), {'helmet/': 'Несущий дождь'})
        # «Крафт» в закрытое место ничего не ищет и говорит почему
        done = self.craft(app, 'body')
        self.assertEqual((str(done['done']['answer']), str(done['done']['why'])), ('Готово', 'пока: место закрывает «Несущий дождь»'))
        # с обычным шлемом место снова открыто
        self.put(app, HELMET, 'helmet')
        answer, rows = self.ask(app, BODY)
        self.assertEqual((answer['kind'], str(answer['why']), rows['body'].get('hand')), ('wear', 'слот пуст', None))
        self.assertIsNone((self.craft(app, 'body').get('done') or {}).get('answer'))

    def test_a_ring_beside_the_ring_that_closes_the_others(self):
        app = self.app()
        self.put(app, TORMENT, 'ring1')
        answer, rows = self.ask(app, RINGS[0])
        self.refused(rows['ring2'], 'место закрывает «Воровская мука»')
        # вместо самой «Воровской муки» — можно: окно меряет с ней
        self.assertEqual((answer['kind'], answer['row'], rows['ring1']['answer']['kind']), ('wear', 'slot:ring1:', 'wear'))
        self.assertEqual([str(x['name']) for x in rows['ring1']['answer']['vs']], ['Воровская мука'])
        self.assertFalse(app.wear({'row': 'slot:ring2:'}))
        self.assertTrue(app.wear({'row': 'slot:ring1:'}))
        answer, rows = self.ask(app, RINGS[1])
        self.assertEqual((answer['kind'], answer['row']), ('wear', 'slot:ring2:'))
        # копия надетого, которое закрывает остальные: второго такого же в пустое место не предложить
        app = self.app()
        self.put(app, TORMENT, 'ring1')
        answer, rows = self.ask(app, TORMENT)
        self.assertEqual((answer['mode'], answer['into']), ('worn', None))
        self.refused(rows['ring2'], 'место закрывает «Воровская мука»')

    def test_a_sword_only_for_the_main_hand(self):
        """С «Кровью гиганта» второй двуручный меч держат во второй руке, а «Эхо Каландры» — нет: не пускает его собственная строка."""
        app = self.app(LOG + TAKEN)
        self.put(app, SWORDS[0], 'weapon')
        answer, rows = self.ask(app, SWORDS[1])
        self.assertEqual((rows['offhand']['hand']['state'], rows['offhand']['answer']['kind']), ('ok', 'wear'))
        answer, rows = self.ask(app, ECHO)
        self.refused(rows['offhand'], 'Эхо Каландры во вторую руку не надеть')
        self.assertEqual(rows['weapon']['hand']['state'], 'ok')
        self.assertFalse(app.wear({'row': 'slot:offhand:'}))
        # с пустыми руками — в основную; без узла о второй руке и речи нет
        for log, rest in ((LOG + TAKEN, {'offhand'}), (LOG, set())):
            answer, rows = self.ask(self.app(log), ECHO)
            self.assertEqual((answer['kind'], answer['row'], set(rows) - {'weapon'}), ('wear', 'slot:weapon:', rest))
            for sid in rest:
                self.refused(rows[sid], 'Эхо Каландры во вторую руку не надеть')

    def test_the_helmet_that_closes_worn_body_armour(self):
        """Обратный случай: скопирован сам «Несущий дождь», а доспех надет — доспех уйдёт. Мерят с ним: 100 здоровья против 80."""
        app = self.app()
        self.put(app, BODY, 'body')
        answer, rows = self.ask(app, RAIN)
        row = rows['helmet']
        hand = row.get('hand') or {}
        self.assertEqual((hand.get('state'), str(hand.get('line')), hand.get('gone')), ('swap', GONE % RU['Rusted Cuirass'], 'body'))
        self.assertEqual([str(x['name']) for x in row['answer']['vs']], ['Панцирь бури'])
        self.assertEqual([(ln['id'], ln['now'], ln['new']) for ln in row['st']['lines'] if ln['id'] == 'life'], [('life', 100, 80)])
        self.assertNotEqual(answer['kind'], 'wear')
        self.assertIn(GONE % RU['Rusted Cuirass'], [str(x) for x in row['wear']['lines']])
        self.assertTrue(app.wear({'row': 'slot:helmet:'}))
        self.assertEqual(self.worn(app), {'helmet/': 'Несущий дождь'})

    def test_the_ring_that_closes_the_other_one(self):
        app = self.app()
        for text, slot in zip(RINGS, ('ring1', 'ring2')):
            self.put(app, text, slot)
        _answer, rows = self.ask(app, TORMENT)
        self.assertEqual({s: (str((r.get('hand') or {}).get('line')), sorted(str(x['name']) for x in r['answer']['vs'])) for s, r in rows.items()},
                         {'ring1': (GONE % RU['Lazuli Ring'], ['Вихрь горя', 'Око горя']), 'ring2': (GONE % RU['Iron Ring'], ['Вихрь горя', 'Око горя'])})
        self.assertTrue(app.wear({'row': 'slot:ring2:'}))
        self.assertEqual(self.worn(app), {'ring2/': 'Воровская мука'})

    def test_goals_of_a_closed_place(self):
        """«Игра»: пока место закрыто, его целей не ищут, срок их не горит и переложить туда вещь не зовут — как у второй руки при
        двуручном оружии. Снят уникальный предмет — цели снова по плану."""
        app = self.app(goals=[dict(g, need='s1') for g in (
            {'id': 'body', 'slot': 'body', 'title': 'Ржавая кираса', 'base': 'Rusted Cuirass'},
            {'id': 'life', 'slot': 'body', 'part': 'Здоровье', 'title': 'Здоровье 90', 'stat': 'life', 'min': 90},
            {'id': 'ring', 'slot': 'ring2', 'title': 'Кольцо с изумрудом', 'base': 'Emerald Ring'})])

        def said():
            with app.cond:
                rows = {r.get('slot'): r for r in app.view(bosses=False)['holders']}
            goals = {g['id']: g for r in rows.values() for lad in [r.get('base'), *(r.get('parts') or ())] if lad
                     for g in (lad['have'], lad['next'], lad['later']) if g}
            return {k: (g['urgency'], g['since'] and i18n.to(g['since'], 'ru'), g['heldIn']) for k, g in goals.items()}, goals
        due, none = ('due', None, None), {'body', 'life', 'ring'}
        self.assertEqual(said()[0], dict.fromkeys(none, due))
        self.put(app, RAIN, 'helmet')
        got, goals = said()
        shut = ('early', 'пока: место закрывает «Несущий дождь»', None)
        self.assertEqual(got, {'body': shut, 'life': shut, 'ring': due})
        self.assertTrue(i18n.to(goals['body']['since'], 'en').startswith('for now: blocked by '))
        self.put(app, HELMET, 'helmet')
        self.assertEqual(said()[0], dict.fromkeys(none, due))
        # доспех надет по плану, а «Несущий дождь» его снял: ни доспеха, ни здоровья на нём снова нет, но и искать их негде
        self.put(app, BODY, 'body')
        self.assertEqual([said()[0][k][0] for k in ('body', 'life')], ['done', 'done'])
        self.put(app, RAIN, 'helmet')
        self.assertEqual([said()[0][k] for k in ('body', 'life')], [shut, shut])
        # база «Воровской муки» — та же, что ждёт план во втором кольце; перекладывать её туда не зовут
        self.put(app, TORMENT, 'ring1')
        self.assertEqual(said()[0]['ring'], ('early', 'пока: место закрывает «Воровская мука»', None))

    ANY = [{'id': s, 'slot': s, 'title': 'любой', 'any': True} for s in ('helmet', 'body', 'ring1', 'ring2')]
    HANDS = [{'id': s, 'slot': s, 'title': 'любой', 'any': True} for s in ('weapon', 'offhand')]

    def test_a_place_that_opens_again_is_empty(self):
        """Вещь ушла из места, которое закрыл уникальный предмет, а потом его сменили обычным: в том месте пусто. Отметка «любая база»,
        которую поставило «Надеть», уходит вместе с вещью — иначе место считалось бы занятым неизвестно чем: «надетое не
        запомнено», а о кольце для пустого «Кольца 2» — «ПРОДАТЬ»."""
        app = self.app(goals=self.ANY)
        self.put(app, BODY, 'body')
        self.assertEqual(self.taken(app), ['body'])
        self.put(app, RAIN, 'helmet')
        self.assertEqual(self.taken(app), ['helmet'])
        self.put(app, HELMET, 'helmet')
        answer = self.ask(app, BODY)[0]
        self.assertEqual((answer['kind'], str(answer['why'])), ('wear', 'слот пуст'))
        for text, slot in ((RINGS[0], 'ring1'), (RINGS[1], 'ring2'), (TORMENT, 'ring1'), (RINGS[0], 'ring1')):
            self.put(app, text, slot)
        answer = self.ask(app, copy('Кольца', 'Вихрь бури', 'Iron Ring', LIFE % 60))[0]
        self.assertEqual((answer['kind'], answer['row'], str(answer['why'])), ('wear', 'slot:ring2:', 'слот пуст'))

    def test_marks_of_a_closed_place(self):
        """Уходит только отметка «надето» вещи, которой в закрытом месте нет: «найдено» — правда и о закрытом месте, а отметка, которую
        игрок поставил ему сам, — его слово."""
        # «Несущий дождь» надела прежняя версия: запись доспеха и отметка остались. Первое же «Надеть» убирает обе
        app = self.app(goals=[dict(g, doneOn='find') if g['id'] == 'body' else g for g in self.ANY])
        self.put(app, BODY, 'body')
        self.record(app, RAIN, 'helmet/')
        self.put(app, RINGS[0], 'ring1')
        self.assertEqual((sorted(self.worn(app)), self.taken(app)), (['helmet/', 'ring1/'], ['helmet', 'ring1']))
        # цели, которой довольно находки (doneOn), закрытое место не помеха
        app.mark('body', 1)
        self.assertEqual(self.taken(app), ['body', 'helmet', 'ring1'])
        self.put(app, RAIN, 'helmet')
        self.assertEqual(self.taken(app), ['body', 'helmet', 'ring1'])
        # игрок отметил доспех сам: шлем он уже сменил, а программе ещё не сказал
        app.mark('body', 2)
        self.put(app, RINGS[1], 'ring2')
        self.put(app, HELMET, 'helmet')
        self.assertEqual(self.taken(app), ['body', 'helmet', 'ring1', 'ring2'])
        self.assertEqual(self.ask(app, BODY)[0]['kind'], 'unknown')
        # тот же шлем надет ещё раз, а его запись — прежнего вида («слот/шаг»): она уходит, отметка места остаётся
        app.run.worn['helmet/old'] = app.run.worn.pop('helmet/')
        self.put(app, HELMET, 'helmet')
        self.assertEqual((sorted(self.worn(app)), app._status('helmet')), (['helmet/', 'ring1/', 'ring2/'], 2))

    def test_take_off_empties_the_place(self):
        """«Снять» обещает: «слот останется пустым». Отметка «надето» уходит вместе с вещью у любого места. До 26.12.2026 она
        оставалась: «Игра» показывала место занятым, окно отвечало «надетое не запомнено», а о кольце слабее первого —
        «ПРОДАТЬ», хотя «Кольцо 2» пусто."""
        app = self.app(goals=self.ANY + self.HANDS)
        worn = {'helmet': HELMET, 'body': BODY, 'ring1': RINGS[0], 'ring2': RINGS[1], 'weapon': WAND, 'offhand': FOCUS}
        for slot, text in worn.items():
            self.put(app, text, slot)
        for slot, text in worn.items():
            self.assertTrue(app.wear({'forget': slot + '/'}))
            self.assertEqual(self.taken(app), sorted(set(worn) - {slot}))
            self.assertEqual([s for s in worn if app._status(s) != 2], [slot])      # и только у этого места
            ans, rows = self.ask(app, text)
            self.assertEqual((ans['kind'], ans['row'], str(rows[slot]['answer']['why'])), ('wear', 'slot:%s:' % slot, 'слот пуст'))
            self.put(app, text, slot)
        self.assertEqual(self.taken(app), sorted(worn))
        app.mark('helmet', 1)                                    # «найдено» — правда и о снятом
        self.assertTrue(app.wear({'forget': 'helmet/'}))
        self.assertEqual(app._status('helmet'), 1)

    def test_two_daggers_change_hands(self):
        """То же правило у второй руки: кинжал получше переложили из неё в основную. До 26.12.2026 отметка «надето» во второй руке
        оставалась, и о снятом кинжале, которому место там, окно говорило «ПРОДАТЬ — не лучше надетого»."""
        app = self.app(goals=self.HANDS)
        self.put(app, KNIVES[0], 'weapon')
        self.put(app, KNIVES[1], 'offhand')
        self.put(app, KNIVES[1], 'weapon')
        self.assertEqual((self.worn(app), self.taken(app)), ({'weapon/': 'Клык горя'}, ['weapon']))
        ans, rows = self.ask(app, KNIVES[0])
        self.assertEqual((ans['kind'], ans['row'], str(rows['offhand']['answer']['why'])), ('wear', 'slot:offhand:', 'слот пуст'))
        self.put(app, KNIVES[0], 'offhand')
        self.assertEqual((self.worn(app), self.taken(app)), ({'offhand/': 'Клык бури', 'weapon/': 'Клык горя'}, ['offhand', 'weapon']))

    def test_a_sceptre_moved_to_the_main_hand(self):
        """Скипетр из второй руки перекладывает в основную «Надеть» — или сама игра, когда «Снять» нажали у оружия. До 26.12.2026
        «Игра» показывала вторую руку занятой, а окно о любом щите и фокусе отвечало «надетое не запомнено»."""
        for how in ('надеть', 'снять'):
            app = self.app(goals=self.HANDS)
            self.put(app, WAND, 'weapon')
            self.put(app, SCEPTRE, 'offhand')
            self.assertEqual(self.taken(app), ['offhand', 'weapon'])
            if how == 'надеть':
                self.put(app, SCEPTRE, 'weapon')
            else:
                self.assertTrue(app.wear({'forget': 'weapon/'}))
            self.assertEqual((self.worn(app), self.taken(app), app._status('weapon')), ({'weapon/': 'Зов бури'}, ['weapon'], 2), how)
            row = self.ask(app, FOCUS)[1]['offhand']
            self.assertEqual((row['answer']['kind'], str(row['answer']['why'])), ('wear', 'слот пуст'), how)
        # двуручное оружие отметку не снимает: у героя с двумя наборами щит остаётся в другом, и пустой вторую руку звать нельзя
        for text, slot in ((FOCUS, 'offhand'), (SWORDS[0], 'weapon'), (WAND, 'weapon')):
            self.put(app, text, slot)
        self.assertEqual((self.worn(app), self.taken(app)), ({'weapon/': 'Жало бури'}, ['offhand', 'weapon']))

    def test_records_of_an_older_version(self):
        """Прежняя программа записывала доспех надетым и при «Несущем дожде»: в игре так не бывает — в счёт он не идёт, а при
        следующем «Надеть» запись уходит."""
        app = self.app()
        self.put(app, RAIN, 'helmet')
        self.record(app, BODY, 'body/')
        with app.cond:
            self.assertEqual(app.view(bosses=False)['wornAt'], {'helmet': 'helmet/'})
        self.refused(self.ask(app, BODY)[1]['body'], 'место закрывает «Несущий дождь»')
        self.put(app, RINGS[0], 'ring1')
        self.assertEqual(self.worn(app), {'helmet/': 'Несущий дождь', 'ring1/': 'Вихрь горя'})
        # кольцо из такой записи не надето: его можно надеть вместо того, что закрывает место
        app = self.app()
        self.put(app, TORMENT, 'ring1')
        self.record(app, RINGS[0], 'ring2/')
        ans = self.ask(app, RINGS[0])[1]['ring1']['answer']
        self.assertEqual((ans['kind'], ans['twin']), ('wear', False))
        self.assertTrue(app.wear({'row': 'slot:ring1:'}))
        self.assertEqual(self.worn(app), {'ring1/': 'Вихрь горя'})
        # два кольца, каждое из которых закрывает место другого: надето то, что раньше
        app = self.app()
        self.put(app, TORMENT, 'ring2')
        with app.cond:
            old = app.run.worn['ring2/']
            app.run.worn['ring1/'] = {'at': old['at'] + 5, 'item': dict(old['item'], raw='другое такое же')}
            app._bump()
            self.assertEqual(app.view(bosses=False)['wornAt'], {'ring2': 'ring2/'})

    def test_fight_time_with_a_closed_place(self):
        """Время боя с боссом: запись закрытого места в счёт героя не идёт, а в «что в нём надето, программа не видела» место не попадает —
        в нём пусто, как во второй руке при двуручном оружии."""
        app = self.app()
        data = herodamage.load_cat(app.catalog)
        if data is None:
            self.skipTest('каталог без данных урона')

        def counted():
            with app.cond:
                v = app.view(bosses=False)
                v['bz'] = {'goals': {}}
                app._damage_view(v, 'ru')
                return v['bz']['unknownSlots'], app._damage_prep(v, data)['hin']['gear'].get('base_maximum_life')
        self.put(app, BODY, 'body')
        self.assertEqual(counted(), (9, 100))
        self.put(app, RAIN, 'helmet')
        self.assertEqual(counted(), (8, 80))
        self.record(app, BODY, 'body/')
        self.assertEqual(counted(), (8, 80))


@unittest.skipUnless(HAVE, 'каталог данных игры не собран')
class NodeTest(Window):
    """Место закрывает взятый узел. До 1.0.1.7 окно с «Оазисом» отвечало об обереге «ОСТАВИТЬ · в пустую ячейку 1», с «Шедевром кузнеца» о
    редком доспехе — «НАДЕТЬ · слот пуст», а «Игра» и «Крафт» за ними звали."""
    WITH = {n: LOG + TOOK % (n, name) for n, name in ((OASIS, 'Оазис'), (SMITH, 'Шедевр кузнеца'))}
    PARTS = [dict(g, need='s1') for g in (
        {'id': 'any', 'slot': 'body', 'title': 'любой', 'any': True},
        {'id': 'rare', 'slot': 'body', 'title': 'Ржавая кираса (Rusted Cuirass)', 'rarity': 'Rare'},
        {'id': 'life', 'slot': 'body', 'part': 'Здоровье', 'title': 'Здоровье 90', 'stat': 'life', 'min': 90},
        {'id': 'armour', 'slot': 'body', 'part': 'Броня', 'title': 'Броня 40', 'stat': 'armour', 'min': 40},
        {'id': 'helm', 'slot': 'helmet', 'title': 'любой', 'any': True},
        {'id': 'charm', 'slot': 'charms', 'title': 'Тающий оберег (Thawing Charm)'})]

    def test_a_charm(self):
        app = self.app(self.WITH[OASIS])
        self.put(app, BELT, 'belt')
        answer, rows = self.ask(app, CHARMS[0])
        self.refused(rows['charms'], NO_CHARMS)
        self.assertEqual((answer['kind'], answer['why'], list(rows)), ('nowear', NO_CHARMS, ['charms']))
        self.assertTrue(i18n.to(rows['charms']['hand']['line'], 'en').startswith('blocked by '))
        self.assertFalse(any(app.wear({'row': 'charm:%s' % n}) for n in ('', 1, 2)) or app.hotkey_wear())
        # без узла тот же оберег встаёт в пустую ячейку пояса
        app = self.app()
        self.put(app, BELT, 'belt')
        answer = self.ask(app, CHARMS[0])[0]
        self.assertEqual((answer['kind'], str(answer['why']), app.wear({'row': 'charm:1'})), ('keep', 'с 12 уровня героя: в пустую ячейку 1', True))

    def test_a_charm_worn_before_the_node(self):
        """Оберег надет, потом взят «Оазис»: цель снова не закрыта, но искать её негде; все ячейки закрыты, запись цела — узел можно вернуть."""
        app = self.app(goals=self.PARTS)
        self.put(app, BELT, 'belt')
        self.ask(app, CHARMS[0])
        self.assertTrue(app.wear({'row': 'charm:1'}))
        self.assertEqual(self.goals(app)['charm'], ('done', None))
        tiles = lambda: [(t['open'], t['why'] and str(t['why'])) for t in app.view(bosses=False)['charms']['tiles']]       # noqa: E731
        self.assertEqual([x[0] for x in tiles()][:2], [True, True])
        with open(app.log_path, 'a', encoding='utf-8') as f:
            f.write(TOOK % (OASIS, 'Оазис'))
        with app.cond:
            app.poll_log()
        self.assertEqual(self.goals(app)['charm'], ('early', 'пока: ' + NO_CHARMS))
        self.assertEqual(set(tiles()), {(False, NO_CHARMS)})
        self.assertEqual(sorted(app.run.worn), ['belt/', 'charms/1'])
        self.refused(self.ask(app, CHARMS[1])[1]['charms'], NO_CHARMS)

    def test_a_body_armour(self):
        """Правило — о редкости: обычный доспех надеть можно, волшебный, редкий и уникальный — нет."""
        app = self.app(self.WITH[SMITH])
        for text in (MAGIC, BODY, FAMED):
            answer, rows = self.ask(app, text)
            self.refused(rows['body'], NORMAL)
            self.assertEqual((answer['kind'], answer['why']), ('nowear', NORMAL))
            self.assertFalse(app.wear({'row': 'slot:body:'}) or app.hotkey_wear())
        self.assertEqual(i18n.to(rows['body']['hand']['line'], 'en'), 'Can only use a Normal Body Armour')
        # «Крафт» в этом месте ничего не делает и говорит почему
        done = self.craft(app, 'body')['done']
        self.assertEqual((str(done['answer']), str(done['why'])), ('Готово', 'пока: ' + NORMAL))
        answer, rows = self.ask(app, PLAIN)
        self.assertEqual((answer['kind'], str(answer['why']), app.wear({'row': 'slot:body:'})), ('wear', 'слот пуст', True))
        done = self.craft(app, 'body')['done']
        self.assertEqual((str(done['answer']), str(done['why'])), ('Готово', 'пока: ' + NORMAL))
        # другие места узел не трогает, а без него и редкий — как прежде
        self.assertEqual(self.ask(app, HELMET)[0]['kind'], 'wear')
        self.assertEqual([self.ask(self.app(), x)[0]['kind'] for x in (PLAIN, MAGIC, BODY)], ['wear'] * 3)

    def test_goals(self):
        """«Игра»: чего обычный доспех не даст, того не ищут; броня на нём своя — её ищут. Другие места — по плану."""
        due = ('due', None)
        self.assertEqual(self.goals(self.app(goals=self.PARTS)), dict.fromkeys(('any', 'life', 'armour', 'helm', 'charm'), due))
        no_armour, no_charm = ('early', 'пока: ' + NORMAL), ('early', 'пока: ' + NO_CHARMS)
        self.assertEqual(self.goals(self.app(self.WITH[SMITH], self.PARTS)),
                         {'any': due, 'rare': no_armour, 'life': no_armour, 'armour': due, 'helm': due, 'charm': due})
        self.assertEqual(self.goals(self.app(self.WITH[OASIS], self.PARTS)), dict(dict.fromkeys(('any', 'life', 'armour', 'helm'), due), charm=no_charm))

    def test_an_armour_worn_before_the_node(self):
        """Редкий доспех был на герое, когда взяли «Шедевр кузнеца»: игра его больше не даёт носить. Место — как пустое: ни его здоровья в
        счёте, ни «надетое не запомнено» об обычном."""
        app = self.app(goals=self.PARTS)
        self.put(app, BODY, 'body')
        life = lambda: next((ln['now'] for ln in self.ask(app, PLAIN)[1]['body']['st']['lines'] if ln['id'] == 'life'), 0)      # noqa: E731
        self.assertEqual((self.taken(app), self.goals(app)['life'][0], life()), (['body'], 'done', 100))
        with open(app.log_path, 'a', encoding='utf-8') as f:
            f.write(TOOK % (SMITH, 'Шедевр кузнеца'))
        with app.cond:
            app.poll_log()
        self.assertEqual((self.taken(app), self.goals(app)['any'], self.goals(app)['life']), ([], ('due', None), ('early', 'пока: ' + NORMAL)))
        answer, rows = self.ask(app, PLAIN)
        self.assertEqual((answer['kind'], str(answer['why']), life()), ('wear', 'слот пуст', 0))
        self.assertTrue(app.wear({'row': 'slot:body:'}))
        self.assertEqual(self.taken(app), ['body'])


@unittest.skipUnless(HAVE, 'каталог данных игры не собран')
class NodePlanTest(unittest.TestCase):
    """Проверка билда о том же. Узел взят точно, когда его этап кончился (attrneed.rule_nodes); восхождение в этих планах — к «Шагу 2»."""
    CHARM = needs.goal('c', 'charms', 'Тающий оберег (Thawing Charm)')
    armour = staticmethod(lambda gid='b', **more: needs.goal(gid, 'body', 'Ржавая кираса (Rusted Cuirass)', **more))

    def says(self, *goals, zones=None, lang='ru', **more):
        return [(f['goal'], f['where'], str(f['text']), str(f['detail'])) for f in
                buildcheck.run(CAT, needs.plan(*goals, **dict({'trees': ((),)}, **more)), needs.LINES, needs.GEO, lang=lang, zones=zones) if f['kind'] == 'hands']

    def test_a_charm(self):
        said = lambda where: [('c', where, NO_CHARMS, 'Не может использовать обереги')]       # noqa: E731
        ask = lambda trees=((OASIS,),), starts=(), **more: self.says(dict(self.CHARM, **more), trees=trees, starts=starts)     # noqa: E731
        self.assertEqual((ask(), ask(need='s6'), ask(trees=((),))), (said('шаг «Шаг 6»'), said('шаг «Шаг 6»'), []))
        # до узла оберег носят: срок раньше, а без срока — период начался, когда узла в деревьях ещё не было
        late = dict(trees=((), (OASIS,)), starts=('s4',))
        self.assertEqual((ask(need='s2'), ask(need='s5', **late), ask(**late)), ([], [], []))
        self.assertEqual((ask(need='s6', **late), ask(use='s4', **late)), (said('шаг «Шаг 6»'),) * 2)
        self.assertEqual(ask(trees=((OASIS,), (OASIS,)), starts=('s4',), use='s4'), said('шаги «Шаг 4» — «Шаг 6»'))

    def test_the_item_that_gives_its_own_for_charms(self):
        """«Прагматизм (Pragmatism)» сам не даёт носить обереги и сам же усиливает героя за каждый: место открыто и с «Оазисом»."""
        name = gamedata.unique_title(CAT, next(k for k, u in CAT['uniques'].items() if 'charm-bonus' in (u.get('hands') or ())))
        self.assertEqual(self.says(self.CHARM, needs.goal('b', 'body', name), trees=((OASIS,),)), [])

    def test_a_body_armour(self):
        master = gamedata.pair('Шедевр кузнеца', "Smith's Masterwork")
        said = lambda gid='b', where='шаги «Шаг 2» — «Шаг 6»': [(gid, where, NORMAL, master)]      # noqa: E731
        with_node = lambda *goals, **more: self.says(*goals, asc=(SMITH,), **more)              # noqa: E731
        famed = needs.goal('b', 'body', gamedata.unique_title(CAT, 'Bramblejack'))
        self.assertEqual((with_node(self.armour(rarity='Rare')), with_node(famed)), (said(), said()))
        self.assertEqual([with_node(x) for x in (self.armour(), self.armour(rarity='Normal'), needs.goal('b', 'body', 'любой', any=True))], [[]] * 3)
        self.assertEqual((self.says(self.armour(rarity='Rare')), self.says(famed)), ([], []))
        # редкий сменили обычным до узла или он последний — судят того, кого носят до конца периода; срок после узла — всегда
        rare, plain = self.armour('r', rarity='Rare', need='s1'), self.armour('n', need='s2')
        self.assertEqual((with_node(rare, plain), with_node(rare), with_node(dict(rare, need='s4'), dict(plain, need='s5'))),
                         ([], said('r'), said('r', 'шаги «Шаг 4» — «Шаг 6»')))

    def test_a_threshold_on_a_body_armour(self):
        """Порог, который на обычном доспехе к этому шагу не набрать ни вставками, ни порчей, — того же рода цель; броня — своя у базы."""
        part = lambda stat, n, need='s5': needs.goal(stat, 'body', 'от %d' % n, part=stat, stat=stat, min=n, need=need)      # noqa: E731
        low, high = ({'G1_%d' % i: n for i in range(1, 7)} for n in (10, 70))
        ask = lambda *goals, zones=low: [x[0] for x in self.says(*goals, asc=(SMITH,), zones=zones)]        # noqa: E731
        self.assertEqual((ask(part('life', 90)), ask(part('life', 90), zones=high), ask(part('life', 90, 's1')), ask(part('armour', 40))), (['life'], [], [], []))


if __name__ == '__main__':
    unittest.main()
