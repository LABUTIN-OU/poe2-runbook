# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Уникальный предмет закрывает или меняет другое место: «Невозможно использовать нагрудную броню» («Несущий дождь (The
Bringer of Rain)»), «Невозможно использовать другие кольца» («Воровская мука (Thief's Torment)»), «Можно держать только в
правой руке» («Эхо Каландры (Echo of Kalandra)»), «Флаконы здоровья и маны можно разместить в любой ячейке» («Врата на талии
(Waistgate)»). До 26.12.2026 первые три проверка билда пропускала молча, а у последнего ставила замечание, которого нет.
Запуск: python -X utf8 -m unittest planner.test_itemplaces"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import buildcheck  # noqa: E402
import core  # noqa: E402
import gamedata  # noqa: E402
import hands  # noqa: E402
import i18n  # noqa: E402
import places  # noqa: E402

CAT = gamedata.load(HERE.parent / 'catalog' / 'data')
HAVE = bool(CAT and CAT.get('hands') and CAT.get('uniques'))
STEPS = [{'id': 's%d' % i, 'zone': 'G1_%d' % i, 'name': 'Шаг %d' % i} for i in range(1, 7)]
RAIN, TORMENT = 'Несущий дождь (The Bringer of Rain)', "Воровская мука (Thief's Torment)"
KALANDRA, GATE = 'Эхо Каландры (Echo of Kalandra)', 'Врата на талии (Waistgate)'
BODY, HELMET, RING, BELT = 'Нательные доспехи (Body Armour)', 'Шлемы (Helmet)', 'Кольца (Ring)', 'Пояса (Belt)'
LIFE, MANA, SWORD = 'Флаконы жизни (Life Flask)', 'Флаконы маны (Mana Flask)', 'Двуручные мечи (Two Hand Sword)'


def goal(gid, slot, title, **more):
    return dict({'id': gid, 'slot': slot, 'title': title}, **more)


def plan(*goals):
    made, problems = core.norm_plan({'title': 'проба', 'steps': STEPS, 'slots': [], 'goals': list(goals)}, CAT)
    assert not problems, problems
    return made


def found(*goals, lang='ru'):
    """Замечания проверки о предметах: [(цель, текст, шаги, строка игры)]."""
    return [(f.get('goal'), f['text'], f.get('where'), f.get('detail')) for f in buildcheck.run(CAT, plan(*goals), {}, None, lang=lang)
            if f['kind'] in ('hands', 'flasks') and f['level'] == 'bad']


def wear(made, pid):
    s = next(x for x in made['slots'] if x['id'] == pid)
    return [(p.get('from'), p.get('until'), p.get('cut'), p.get('gaps')) for p in s['wear']]


@unittest.skipUnless(HAVE, 'каталог данных игры не собран')
class ClosedPlaceTest(unittest.TestCase):
    """Место, которое закрыл уникальный предмет плана."""

    def test_the_whole_list_of_the_game(self):
        """Уникальные предметы, которые закрывают или меняют другое место или требования оружия либо выключают умения, — все, какие
        называет игра."""
        self.assertEqual({n: u['hands'] for n, u in CAT['uniques'].items() if u.get('hands')}, {
            'The Bringer of Rain': ['giants-blood', 'no-body-armour'], "Thief's Torment": ['no-other-rings'],
            'Echo of Kalandra': ['main-hand-only'], 'Waistgate': ['flasks-either-slot'],
            'Treefingers': ['giants-blood', 'giants-blood-needs', 'main-hand-no-strength'],
            'The Vertex': ['equipment-no-needs', 'gems-no-needs'], 'Pragmatism': ['charm-bonus', 'no-charms'],
            "Tyranny's Grip": ['no-projectile-attacks'], 'The Wailing Wall': ['no-shield-skills'], 'The Empty Roar': ['no-warcries']})

    def test_a_helmet_that_closes_the_body_armour(self):
        text = 'Шлем [%s] и Нательный доспех [Нательные доспехи] вместе не надеть' % RAIN
        why = 'Невозможно использовать нагрудную броню'
        # оба без срока: всё время вместе; замечание — у обеих целей
        self.assertEqual(found(goal('h', 'helmet', RAIN), goal('b', 'body', BODY)),
                         [(x, text, 'шаги «Шаг 1» — «Шаг 6»', why) for x in ('h', 'b')])
        # доспех нужен позже шлема; любой доспех и стат на нём — тоже
        for want in (goal('b', 'body', BODY, need='s5'), goal('b', 'body', 'любой', any=True, need='s5'),
                     goal('b', 'body', 'от 50', part='life', stat='life', min=50, need='s5')):
            self.assertEqual(found(goal('h', 'helmet', RAIN, need='s4'), want),
                             [(x, text, 'шаги «Шаг 5» — «Шаг 6»', why) for x in ('h', 'b')], want)
        # два предмета одного периода: первый успели сносить до шлема
        self.assertEqual([f[0] for f in found(goal('h', 'helmet', RAIN, need='s4'), goal('b1', 'body', BODY, need='s2'),
                                              goal('b2', 'body', BODY, need='s5'))], ['h', 'b2'])

    def test_what_the_plan_does_not_say_is_not_judged(self):
        for goals in (
                [goal('h', 'helmet', RAIN, need='s4'), goal('b', 'body', BODY, need='s2')],                 # доспех — до шлема
                [goal('h', 'helmet', RAIN, need='s4'), goal('b', 'body', BODY)],                            # до шлема его носят
                [goal('h', 'helmet', RAIN), goal('w', 'weapon', SWORD)],                                    # о доспехе план молчит
                [goal('h', 'helmet', RAIN), goal('h2', 'helmet', HELMET, need='s2'), goal('b', 'body', BODY, need='s6')],   # какой из двух шлемов на герое
                [goal('h', 'helmet', RAIN, need='s2'), goal('h2', 'helmet', HELMET, need='s4'), goal('b', 'body', BODY, need='s6')],    # шлем сменили
                [goal('h', 'helmet', RAIN, use='s2'), goal('h2', 'helmet', HELMET, use='s4'), goal('b', 'body', BODY, use='s4')],
                [goal('h', 'helmet', 'любой', any=True), goal('b', 'body', BODY)]):
            self.assertEqual(found(*goals), [], goals)

    def test_a_ring_that_closes_the_other_ring(self):
        self.assertEqual(found(goal('r', 'ring2', TORMENT), goal('q', 'ring1', RING)), [
            (x, 'Кольцо 2 [%s] и Кольцо 1 [Кольца] вместе не надеть' % TORMENT, 'шаги «Шаг 1» — «Шаг 6»',
             'Невозможно использовать другие кольца') for x in ('r', 'q')])
        self.assertEqual([f[0] for f in found(goal('r', 'ring1', TORMENT), goal('q', 'ring2', TORMENT))], ['r', 'q'])   # одно замечание, а не два
        self.assertEqual(found(goal('r', 'ring1', TORMENT)), [])

    def test_the_period_of_a_closed_place_ends(self):
        why = 'место закрывает «Несущий дождь»'
        # доспех носят до шлема: период кончается шагом раньше
        self.assertEqual(wear(plan(goal('h', 'helmet', RAIN, need='s4'), goal('b', 'body', BODY, need='s2')), 'body'),
                         [(None, 's3', {'at': 's4', 'why': why}, None)])
        # о доспехе план молчит: место свободно с шага шлема, а с первого — весь период
        self.assertEqual(wear(plan(goal('h', 'helmet', RAIN, use='s3')), 'body'), [(None, 's2', {'at': 's3', 'why': why}, None)])
        self.assertEqual(wear(plan(goal('h', 'helmet', RAIN)), 'body'), [(None, None, {'at': 's1', 'why': why}, None)])
        # другой шлем — место снова открыто
        self.assertEqual(wear(plan(goal('h', 'helmet', RAIN, use='s3'), goal('h2', 'helmet', HELMET, use='s5')), 'body'),
                         [(None, None, None, [{'at': 's3', 'why': why, 'to': 's5'}])])
        # период, закрытый уже на первом шаге, не тронут: это ошибка плана, её говорит проверка
        self.assertEqual(wear(plan(goal('h', 'helmet', RAIN), goal('b', 'body', BODY)), 'body'), [(None, None, None, None)])
        # второй раз — то же
        once = plan(goal('h', 'helmet', RAIN, need='s4'), goal('b', 'body', BODY, need='s2'))
        self.assertEqual(wear(core.norm_plan(once, CAT)[0], 'body'), wear(once, 'body'))

    def test_the_run_page_says_the_place_is_closed(self):
        made = plan(goal('h', 'helmet', RAIN, use='s2'), goal('b', 'body', BODY, need='s1'))

        def body(*zones):
            run = core.Run('r', 100)
            run.events = [{'type': 'zone', 'ts': 100 + 600 * i, 'code': z, 'level': i + 1, 'name': z, 'seed': 1} for i, z in enumerate(zones)]
            v = core.derive(made, run, 100 + 600 * len(zones), hand_rules=hands.Rules(CAT, made['hands']))
            return next(r for r in v['holders'] if r.get('slot') == 'body').get('free')
        self.assertEqual((body('G1_1'), body('G1_1', 'G1_2', 'G1_3')), (None, 'место закрывает «Несущий дождь»'))

    def test_the_words_in_every_language(self):
        """Причина у места называет предмет на языке страницы, строка игры в замечании — на нём же."""
        cut = wear(plan(goal('h', 'helmet', RAIN)), 'body')[0][2]
        for lang in [x['code'] for x in i18n.languages() if x['code'] != i18n.SOURCE]:
            said = i18n.render({'why': cut['why']}, lang, i18n.Names(lang, CAT))['why']
            self.assertFalse(any('а' <= c.lower() <= 'я' for c in said), (lang, said))
            detail = found(goal('h', 'helmet', RAIN), goal('b', 'body', BODY), lang=lang)[0][3]
            self.assertTrue(detail and not any('а' <= c.lower() <= 'я' for c in detail), (lang, detail))
        self.assertEqual(found(goal('h', 'helmet', RAIN), goal('b', 'body', BODY), lang='en')[0][3], "Can't use Body Armour")


@unittest.skipUnless(HAVE, 'каталог данных игры не собран')
class MainHandOnlyTest(unittest.TestCase):
    def test_a_sword_that_is_held_only_in_the_main_hand(self):
        """«Эхо Каландры» во второй руке не наденется и при «Крови гиганта»; в пары рук такая цель не идёт."""
        want = [('o', '%s во вторую руку не надеть' % KALANDRA, None, 'Можно держать только в правой руке')]
        self.assertEqual(found(goal('g', 'gloves', 'Древохваты (Treefingers)'), goal('w', 'weapon', SWORD), goal('o', 'offhand', KALANDRA)), want)
        self.assertEqual(found(goal('w', 'weapon', SWORD), goal('o', 'offhand', KALANDRA, need='s2')), want)
        self.assertEqual(found(goal('g', 'gloves', 'Древохваты (Treefingers)'), goal('w', 'weapon', KALANDRA), goal('o', 'offhand', SWORD)), [])
        # остальные цели второй руки судятся по-прежнему
        self.assertEqual([f[:2] for f in found(goal('w', 'weapon', SWORD, need='s1'), goal('o', 'offhand', KALANDRA, need='s2'),
                                               goal('f', 'offhand', 'Фокусы (Focus)', use='s3', need='s3'))],
                         [want[0][:2], (None, 'Оружие [Двуручные мечи] и Вторая рука [Фокусы] вместе не надеть')])


@unittest.skipUnless(HAVE, 'каталог данных игры не собран')
class FlaskPlaceTest(unittest.TestCase):
    NO = 'В «Флакон маны» игра пускает только: Флаконы маны'

    def test_two_life_flasks_with_the_belt(self):
        self.assertEqual(found(goal('b', 'belt', GATE), goal('f1', 'flask-life', LIFE), goal('f2', 'flask-mana', LIFE)), [])
        self.assertEqual(found(goal('b', 'belt', GATE, need='s3'), goal('f', 'flask-life', MANA, need='s3')), [])
        # без пояса — как было; оберегам в ячейки флаконов нельзя и с ним
        self.assertEqual(found(goal('f', 'flask-mana', LIFE)), [('f', self.NO, None, None)])
        self.assertEqual([f[0] for f in found(goal('b', 'belt', GATE), goal('f', 'flask-mana', 'Обереги (Charm)'))], ['f'])

    def test_the_belt_by_steps(self):
        """Пояс в плане есть, но не на тех шагах, к которым нужен флакон: замечание называет шаги."""
        gate = [goal('b', 'belt', GATE, use='s3'), goal('b2', 'belt', BELT, use='s5')]
        self.assertEqual(found(*gate, goal('f', 'flask-mana', LIFE, use='s3', need='s3')), [('f', self.NO, 'шаги «Шаг 5» — «Шаг 6»', None)])
        self.assertEqual(found(*gate, goal('f', 'flask-mana', LIFE, use='s3', need='s3'), goal('m', 'flask-mana', MANA, use='s5')), [])
        self.assertEqual(found(*gate, goal('f', 'flask-mana', LIFE, need='s1'), goal('m', 'flask-mana', MANA, use='s3')),
                         [('f', self.NO, 'шаги «Шаг 1» — «Шаг 2»', None)])
        self.assertEqual(found(*gate, goal('f', 'flask-mana', LIFE)), [])       # без срока: пока пояс надет, флакон на месте

    def test_what_the_place_takes(self):
        """Место флакона берёт оба класса, пока в плане пояс; пустое место — по-прежнему своё; герою пояс нужен надетый."""
        with_belt, plain = plan(goal('b', 'belt', GATE)), plan(goal('b', 'belt', BELT))
        got = lambda p, f: {s['id']: f(s) for s in p['slots'] if s['id'].startswith('flask-')}     # noqa: E731
        takes, classes = (lambda s: s['takes']), (lambda s: s['wear'][0]['classes'])
        own = {'flask-life': ['LifeFlask'], 'flask-mana': ['ManaFlask']}
        both = {'flask-life': ['LifeFlask', 'ManaFlask'], 'flask-mana': ['ManaFlask', 'LifeFlask']}
        self.assertEqual((got(with_belt, takes), got(plain, takes)), (both, own))
        self.assertEqual((got(with_belt, classes), got(plain, classes)), (own, own))
        self.assertEqual({k: v for k, v in places.hand_takes(CAT, with_belt)['takes'].items() if k in both}, both)
        self.assertEqual({k: v for k, v in places.hand_takes(CAT, plain)['takes'].items() if k in both}, own)
        bare, worn = hands.Rules(CAT), hands.Rules(CAT, active={'flasks-either-slot'})
        self.assertEqual((got(places.widened(with_belt, bare), takes), got(places.widened(plain, worn), takes)), (own, both))
        self.assertIs(places.widened(plain, bare), plain)
        self.assertIs(places.widened(with_belt, worn), with_belt)


@unittest.skipUnless(HAVE, 'каталог данных игры не собран')
class WornTest(unittest.TestCase):
    def test_a_property_that_makes_two_rules(self):
        """«Кровь гиганта» на перчатках — и о двуручном в одной руке, и о требованиях оружия."""
        def worn(*lines):
            return hands.active(CAT, items=[{'lang': 'ru', 'mods': [{'kind': 'unique', 'shapes': list(lines)}]}])
        self.assertEqual(worn('Кровь гиганта'), {'giants-blood', 'giants-blood-needs'})
        self.assertEqual(worn('Вы можете брать двуручные топоры, булавы и мечи в одну руку', 'Невозможно использовать нагрудную броню'),
                         {'giants-blood', 'no-body-armour'})
        self.assertEqual(worn('Флаконы здоровья и маны можно разместить в любой ячейке'), {'flasks-either-slot'})


if __name__ == '__main__':
    unittest.main()
