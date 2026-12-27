# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Герой не сильнее настоящего: четыре строки уникальных предметов, что убавляют его запас, и дух, которого не хватит новому умению.

«-1 ко всем характеристикам за уровень» («Серый мрак»), «Ваш максимум сопротивлений: 78%» («Плетение преданий»), «Постепенный урон обходит
ваш энергетический щит» («Мрачные сомнения»), «Удары по вам разрушают броню …» («Обет прощения») — записи таблицы статов
(catalog/extra/stats.json: perLevel, capSet, раздел taken), названий предметов в коде нет. Дух решает один счёт — limits.Prep.counted.
Строки — русского клиента 1.0.1, числа посчитаны рукой.
Запуск: python -m unittest planner.test_herosafe"""
import contextlib
import io
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import attrneed  # noqa: E402
import bossdanger  # noqa: E402
import buildcheck  # noqa: E402
import core  # noqa: E402
import heromodel  # noqa: E402
import invest  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import limits  # noqa: E402
import pinned  # noqa: E402
import places  # noqa: E402
import test_craftdesk as tc  # noqa: E402
import test_heropool as tp  # noqa: E402
import test_invest as ti  # noqa: E402
from itemtext import Client  # noqa: E402

SOURCES = Path(HERE).parent / 'catalog' / 'sources'
MARK = ('Шлемы', 'Серый мрак', 'Шлем с полями')
WEAVE = ('Нательные доспехи', 'Плетение преданий', 'Парадный кольчатый доспех')
DOUBT = ('Нательные доспехи', 'Мрачные сомнения', 'Ведьмино облачение')
PLEDGE = ('Перчатки', 'Обет прощения', 'Полированные перчатки')
BY_LEVEL, SET_CAP = 'local_all_attributes_-_per_level', 'override_maximum_damage_resistance_%'
PAST_SHIELD = 'unique_body_armour_black_doubt_drain_%_mana_to_recover_life_until_full_and_dot_bypasses_es'
BREAKS = 'hits_against_self_have_armour_break_physical_damage_%_dealt_as_armour_break'
EACH = ['+40(30-50) к силе', '+40(30-50) к ловкости', '+40(30-50) к интеллекту', '-1 ко всем характеристикам за уровень']
DARK = ('Постепенный урон обходит ваш энергетический щит\n'
        'При неполном здоровья жертвует 10% маны в секунду, чтобы восстановить такое же количество здоровья')
BROKEN = 'Удары по вам разрушают броню в размере 50(40-60)% от физического урона'
ATTRS = ('str', 'dex', 'int')


def text(what, *lines, rarity='Уникальный', **kw):
    """Копия предмета what = (класс, название, база) со строками lines."""
    head = tp.UNI if rarity == 'Уникальный' else tp.PREFIX
    return tc.item_text(what[0], rarity, *(what[1:] if rarity != 'Обычный' else (what[2],)), mods=[head + ln for ln in lines], ilvl=82, **kw)


class SafeCase(tp.AppCase):
    """Программа целиком: герой 70-го уровня на карте, 7 силы, 7 ловкости и 15 интеллекта класса."""

    def attrs(self):
        return tuple(a['value'] for a in self.app.view()['heroAttrs']['attrs'])

    def row(self, copy, slot):
        """Строка окна F2 о предмете copy в слоте slot."""
        self.at = getattr(self, 'at', 300.0) + 1
        self.assertTrue(self.app.take_copy(copy, ts=self.at))
        return next(r for r in self.app.view()['copy']['rows'] if r['slot'] == slot)

    def told(self, copy, slot, *ids):
        """[(стат, у героя сейчас, станет, из скольких, лучше это или хуже: 1, −1, 0)] — строки окна о статах ids."""
        return [(ln['id'], ln['hero'], ln['heroNew'], ln['cap'], (ln['delta'] > 0) - (ln['delta'] < 0))
                for ln in self.row(copy, slot)['st']['lines'] if ln['id'] in ids]

    def silent(self, copy, slot, plain):
        """Что окно говорит о предмете copy под словами «не в счёт» и «уйдёт» сверх того, что о таком же без этой строки (plain)."""
        a, b = ([str(o['text']) for o in self.row(x, slot)['answer']['offs']] for x in (copy, plain))
        return [x for x in a if x not in b]


class LevelTest(SafeCase):
    """«-1 ко всем характеристикам за уровень»: на 70-м уровне — минус 70 к каждой."""
    stages = [dict(tc.STAGES[0], stats=[*ATTRS, 'life', 'mana'])]
    slots = [dict(tc.SLOTS[0], classes=['Sceptre', 'Staff']), *tc.SLOTS[1:],
             {'id': 'offhand', 'name': 'Вторая рука', 'classes': ['Targe'], 'gear': 'Targe'}]

    def test_the_worn_helmet(self):
        """Кольцо «+93 к силе» — 100 силы. Шлем «+40» к каждой: силы 100 + 40 − 70 = 70, а ловкости (7 + 40 − 70) и интеллекта
        (15 + 40 − 70) не осталось — ниже нуля характеристика не бывает. Здоровья на 2 × 30 меньше, маны — на 2 × 15. Надет другой
        шлем — всё как было."""
        self.wear(self.ring('+93 к силе'))
        was = self.totals()
        self.assertEqual(self.attrs(), (100, 7, 15))
        self.wear(text(MARK, *EACH), 'helmet')
        now = self.totals()
        self.assertEqual((self.attrs(), tuple(now[a] for a in ATTRS)), ((70, 0, 0), (70, 0, 0)))
        self.assertEqual((now['life'] - was['life'], now['mana'] - was['mana']), (-60, -30))
        worn = itemcopy.identify(self.cat, itemcopy.parse(text(MARK, *EACH)))
        self.assertEqual(self.desk().hero_value('helmet/', worn, 'str'), -30)       # столько «Крафт» не досчитается с заменой шлема
        plain = text(MARK, rarity='Обычный')
        advice = invest.Hero(self.desk()).totals('helmet/', itemcopy.identify(self.cat, itemcopy.parse(plain)))     # «Куда вложить»
        self.wear(plain, 'helmet')
        now = self.totals()
        self.assertEqual((self.attrs(), now['life'] - was['life'], now['mana'] - was['mana']), ((100, 7, 15), 0, 0))
        self.assertEqual([advice[s] for s in ('life', 'mana')], [now[s] for s in ('life', 'mana')])

    def test_the_window(self):
        """Окно о найденном шлеме называет то же, а строку «за уровень» не зовёт «не в счёт»; о снятом — то же наоборот. Хуже или лучше
        стало — у интеллекта: силы и ловкости надетому на этом шаге не нужно."""
        self.wear(self.ring('+93 к силе'))
        found = text(MARK, *EACH)
        self.assertEqual(sorted(self.told(found, 'helmet', *ATTRS)),
                         [('dex', 7, 0, None, 0), ('int', 15, 0, None, -1), ('str', 100, 70, None, 0)])
        self.assertEqual(self.silent(found, 'helmet', text(MARK, *EACH[:3])), [])
        self.wear(found, 'helmet')
        self.assertEqual(sorted(self.told(text(MARK, rarity='Обычный'), 'helmet', *ATTRS)),
                         [('dex', 0, 7, None, 0), ('int', 0, 15, None, 1), ('str', 70, 100, None, 0)])

    def test_what_stops_working(self):
        """Доспеху нужно 90 силы, у героя 100. Со шлемом останется 70 — доспех перестанет работать; процент кольца множит то, что
        осталось: (7 + 93 + 40 − 70) × 1,1 = 77."""
        self.wear(self.ring('+93 к силе'))
        self.wear(tc.item_text('Нательные доспехи', 'Редкий', 'Проба', tp.ROBE[2], ilvl=72, req='Требуется: Уровень 1, 90 Сила'), 'body')
        wear = self.row(text(MARK, *EACH), 'helmet')['wear']
        self.assertEqual(wear['state'], 'drop')
        self.assertIn('сила 90, останется 70', wear['lines'][0])
        self.wear(self.ring('+93 к силе', '10% повышение силы'))
        self.assertEqual(self.attrs()[0], 110)
        self.assertIn('сила 90, останется 77', self.row(text(MARK, *EACH), 'helmet')['wear']['lines'][0])

    def test_what_the_worn_helmet_takes(self):
        """«Серый мрак» на герое: силы 70, надетому нужно 60. На плитке шлема не сказано «без него 30»: без него 100. Найденному
        шлему нужно 85 — хватит, когда «Мрак» снимут; перчаткам нужно 71 — не хватит: шлем остаётся."""
        self.wear(self.ring('+93 к силе'))
        self.wear(tc.item_text('Нательные доспехи', 'Редкий', 'Проба', tp.ROBE[2], ilvl=72, req='Требуется: Уровень 1, 60 Сила'), 'body')
        self.wear(text(MARK, *EACH), 'helmet')
        card = next(r['item'] for r in self.app.view()['holders'] if (r.get('item') or {}).get('lines') and r['slot'] == 'helmet')
        self.assertEqual([(ln['hero'], ln['limit'], ln.get('without'), ln['cls']) for ln in card['lines'] if ln['id'] == 'str'],
                         [(70, 60, None, 'over')])
        wear = lambda what, slot, need: self.row(text(what, rarity='Обычный', req='Требуется: Уровень 1, %d Сила' % need), slot)['wear']['state']    # noqa: E731
        self.assertEqual([wear(MARK, 'helmet', n) for n in (85, 100, 101)], ['ok', 'ok', 'no'])
        self.assertEqual([wear(PLEDGE, 'gloves', n) for n in (70, 71)], ['ok', 'no'])

    def test_what_leaves_with_the_other_hand(self):
        """Правило — у строки, а не у шлема: на щите она забирает то же. Посох займёт обе руки, щит уйдёт — и силы снова 100."""
        self.wear(self.ring('+93 к силе'))
        self.wear(text(('Тарджеты', 'Проба', 'Серповидный тарджет'), *EACH), 'offhand')
        self.assertEqual(self.attrs(), (70, 0, 0))
        self.assertEqual(self.told(tc.item_text('Посохи', 'Обычный', 'Ясеневый посох'), 'weapon', 'str'), [('str', 70, 100, None, 0)])

    def test_the_level_of_the_hero(self):
        """Паспорт предмета героя не знает: числом строка становится на его уровне — и один раз. Без уровня она молчит."""
        p = itemstats.passport(self.cat, itemcopy.identify(self.cat, itemcopy.parse(text(MARK, *EACH))))
        at = lambda level: itemstats.at_level(self.cat, p, level)        # noqa: E731
        self.assertEqual([tuple(at(n)['stats'][a] for a in ATTRS) for n in (None, 1, 70, 100)], [(40,) * 3, (39,) * 3, (-30,) * 3, (-60,) * 3])
        self.assertIs(at(70), at(70))
        self.assertIs(itemstats.at_level(self.cat, at(70), 70), at(70))
        plain = itemstats.passport(self.cat, itemcopy.identify(self.cat, itemcopy.parse(text(MARK, EACH[0]))))
        self.assertIs(itemstats.at_level(self.cat, plain, 70), plain)
        self.assertEqual([x['text'] for x in at(70)['parts']['str']], [EACH[0], EACH[3]])


class CapTest(SafeCase):
    """«Ваш максимум сопротивлений: 78%» — предел всех сопротивлений, какие бы прибавки к нему ни были. В плане — два из четырёх."""
    stages = [dict(tc.STAGES[0], stats=['res_fire', 'res_lightning'])]
    FIRE = '+5% к максимальному сопротивлению огню'

    @staticmethod
    def weave(n):
        return text(WEAVE, 'Ваш максимум сопротивлений: %d(75-80)%%' % n)

    def caps(self):
        return tuple(self.desk().totals()[1][s] for s in tp.RES)

    def test_the_worn_armour(self):
        """Кольцо «+5% к максимальному сопротивлению огню» — предел огня 80. С доспехом 78 у всех четырёх: прибавка кольца к
        записанному числу не добавляется. С доспехом 75 — предел огня ниже, чем без него."""
        self.wear(self.ring(self.FIRE))
        self.assertEqual(self.caps(), (80, 75, 75, 75))
        for n in (78, 75):
            self.wear(self.weave(n), 'body')
            self.assertEqual(self.caps(), (n,) * 4)

    def test_the_window(self):
        """У героя 140 − 60 = 80 огня. Доспех «78%»: работает 75, станет 78 из 78; о доспехе «80%» — 80 из 80. Надет «78%», найден
        обычный — 75 из 75. У молнии (−60%) не меняется ничего, кроме предела; «не в счёт» о строке предела окно не говорит."""
        self.wear(self.ring('+140% к сопротивлению огню'))
        ask = lambda copy: self.told(copy, 'body', 'res_fire', 'res_lightning')       # noqa: E731
        self.assertEqual([ask(self.weave(n)) for n in (78, 80)],
                         [[('res_fire', 75, n, n, 1), ('res_lightning', -60, -60, n, 0)] for n in (78, 80)])
        self.assertEqual(self.silent(self.weave(78), 'body', text(WEAVE)), [])
        self.wear(self.weave(78), 'body')
        plain = tc.item_text('Нательные доспехи', 'Обычный', tp.ROBE[2], ilvl=82)
        self.assertEqual([ask(x) for x in (plain, self.weave(75))], [[('res_fire', 78, 75, 75, -1), ('res_lightning', -60, -60, 75, 0)]] * 2)

    def test_a_lower_cap(self):
        """С кольцом «+5% …» предел огня 80, и 80 работает. Доспех «75%» опустит его до 75."""
        self.wear(self.ring('+140% к сопротивлению огню', self.FIRE))
        self.assertEqual(self.told(self.weave(75), 'body', 'res_fire'), [('res_fire', 80, 75, 75, -1)])

    def test_the_hit(self):
        """1000 урона огнём при 80% сопротивления: предел 75 пропускает 250, 78 — 220."""
        fire = '+140% к сопротивлению огню'
        self.wear(self.ring(fire))
        got = []
        for body in (text(tp.ROBE, rarity='Обычный'), self.weave(78)):
            self.wear(body, 'body')
            tot, caps = self.desk().totals()
            got.append(round(sum(bossdanger.parts([('fire', 1000)], bossdanger.hero_of(dict(tot, armour=0), caps), 1.0, 'hit'))))
        self.assertEqual(got, [250, 220])


class OffsTest(SafeCase):
    """Под словами «не в счёт» окно по-прежнему называет то, чего в строках о герое нет."""
    stages = [dict(tc.STAGES[0], stats=['es'])]

    def test_a_line_of_three_stats(self):
        """В плане один щит, а строка кольца — ещё о броне и уклонении."""
        line = '10%% %s' % self.cat['lang']['ru']['stats']['global_armour_evasion_energy_shield_+%'][0].split('% ', 1)[1]
        self.assertEqual(self.silent(self.ring(line), 'ring', self.ring()), ['не в счёт: броня', 'не в счёт: уклонение'])

    def test_the_helmet(self):
        """Характеристик в плане нет: «+40» и «-1 за уровень» — одним числом, -30, а не «+40»."""
        offs = self.row(text(MARK, *EACH), 'helmet')['answer']['offs']
        self.assertEqual([(o['id'], o['diff']) for o in offs if o.get('id') in ATTRS], [(a, -30) for a in ATTRS])


class BlowTest(tp.PoolCase):
    """Удар по герою, чей щит урон во времени обходит, а броню удары ломают."""
    DATA, target, hit = tp.BlowTest.DATA, tp.BlowTest.target, tp.BlowTest.hit

    def lasts(self, target):
        """Сколько секунд герой держит 1000 урона в секунду."""
        return round(target['pool'] / bossdanger.through('dot', 1000, 0, target), 6)

    def test_damage_over_time_past_the_shield(self):
        """1000 здоровья и 3000 щита: 1000 урона в секунду — 4 секунды, с доспехом — одна; барьер 500 стоит за щитом — полторы. Удары щит
        держит по-прежнему: 3900 — жив."""
        armour = self.pair(DOUBT, DARK)
        plain, bare, ward = (self.target(self.hero(), *x, life=1000, es=3000, ward=w) for x, w in (((), 0), ((armour,), 0), ((armour,), 500)))
        self.assertEqual([self.lasts(t) for t in (plain, bare, ward)], [4, 1, 1.5])
        self.assertEqual([bossdanger.through('hit', 3900, 0, t) < t['pool'] for t in (plain, bare)], [True, True])
        self.assertNotEqual(bossdanger.hero_key(plain), bossdanger.hero_key(bare))

    def test_the_nodes_past_the_shield(self):
        """Узел «10% of Damage taken bypasses Energy Shield» и доспех: удару мимо щита — 10%, урону во времени — весь, а не 110%."""
        got = self.target(self.hero(self.past_shield(10)), self.pair(DOUBT, DARK), life=1000, es=3000)
        self.assertEqual(((got['bypass'], got['bypassDot']), self.lasts(got)), ((0.1, 1), 1))
        # один узел: десятая доля урона во времени идёт мимо щита — 100 здоровья кончатся за секунду, щит ещё цел
        self.assertEqual(self.lasts(self.target(self.hero(self.past_shield(10)), life=100, es=3000)), 1)

    def test_armour_does_not_help_against_hits(self):
        """Удар 1000 физическим по герою с бронёй 5000: проходит 706, а с перчатками — весь. В окне героя броня прежняя."""
        gloves = self.pair(PLEDGE, BROKEN)
        plain, bare = (self.target(self.hero(), *x, armour=5000) for x in ((), (gloves,)))
        self.assertEqual([self.hit(t, physical=1000) for t in (plain, bare)], [706, 1000])
        self.assertEqual(self.total(self.hero(armour=5000), 'armour', gloves), 5000)


class WholeTest(SafeCase):
    """Черты удара доходят до прогноза боёв."""

    def test_the_program_counts_the_fight(self):
        """Доспех и перчатки надеты — герой боёв знает обе черты, а его числа прежние."""
        self.wear(text(DOUBT, DARK, props=['Энергетический щит: 300']), 'body')
        self.wear(text(PLEDGE, BROKEN, props=['Броня: 200']), 'gloves')
        tot, caps = self.desk().totals()
        got = bossdanger.hero_of(tot, caps)
        self.assertEqual((tot['armour'] > 0, got['armour'], got['bypass'], got['bypassDot']), (True, 0, 0, 1))
        self.assertEqual(self.app.view()['bz']['hero']['es'], tot['es'])


class LineTest(tp.PoolCase):
    """Строки предметов в данных игры."""
    # свойство: (предмет, число игры); «за уровень» игра держит числом 1, а пишет «-1»
    WHERE = {BY_LEVEL: ('Greymake', 1), SET_CAP: ('Loreweave', 78), PAST_SHIELD: ('The Black Doubt', 10), BREAKS: ('Pledge of Absolution', 50)}

    def test_every_language_of_the_client(self):
        """Каждая строка узнаётся на каждом языке клиента и даёт герою одно и то же. Плюсом предмета она не считается: ни сопротивления,
        ни характеристик такой предмет не несёт."""
        itemcopy.use_catalog(self.cat)
        want = {BY_LEVEL: ({}, dict.fromkeys(ATTRS, -90)), SET_CAP: (dict.fromkeys(tp.RES, 78), {}),
                PAST_SHIELD: ({'bypassDot': 100}, {}), BREAKS: ({'armourGone': 1}, {})}
        self.assertGreater(len(self.cat['lang']), 9)
        for gid, (name, value) in self.WHERE.items():
            base = self.cat['bases'][self.cat['uniques'][name]['base']]
            for lang in self.cat['lang']:
                copy = Client(self.cat, lang).copy(base, 'rare', mods=[(gid, value)])
                it = itemcopy.identify(self.cat, itemcopy.parse(copy))
                p, hero = itemstats.passport(self.cat, it), self.hero()
                tot = heromodel.totals(self.cat, hero, [(p, it.get('cls_id'))])
                caps = {s: tot[s]['cap'] for s in tp.RES if tot[s]['cap'] != 75}
                own = {a: v for a, v in itemstats.at_level(self.cat, p, 90)['stats'].items() if a in ATTRS and v}
                self.assertEqual((caps or heromodel.traits(self.cat, hero, [(p, it.get('cls_id'))]) or {}, own), want[gid], (lang, gid, copy))
                self.assertEqual(itemstats.carried(self.cat, it) & {*ATTRS, *tp.RES}, set(), (lang, gid))

    def test_the_lower_of_two_caps(self):
        """Двух таких доспехов на герое не бывает; появится строка на другом предмете — предел меньший из двух."""
        pairs = [self.pair(WEAVE, 'Ваш максимум сопротивлений: %d(75-80)%%' % n) for n in (80, 76)]
        for two in (pairs, pairs[::-1]):
            tot = heromodel.totals(self.cat, self.hero(), two)
            self.assertEqual({tot[s]['cap'] for s in tp.RES}, {76})

    @unittest.skipUnless((SOURCES / 'current.txt').is_file(), 'нужны таблицы игры (catalog/sources)')
    def test_every_property_is_on_its_item_only(self):
        """В проверке билда предмет плана известен названием: «за уровень» записано при нём руками (catalog/extra/game.json). Обновление
        игры дало бы такую строку ещё одному предмету или другое число — этот тест о них скажет."""
        now = (SOURCES / 'current.txt').read_text(encoding='utf-8').strip()
        mods = json.loads((SOURCES / now / 'mods.json').read_text(encoding='utf-8'))
        have = {gid: [(mid, st) for mid, m in mods.items() for st in m.get('stats') or () if st.get('id') == gid] for gid in self.WHERE}
        self.assertEqual([len({mid for mid, _st in rows if 'BigRange' not in mid}) for rows in have.values()], [1] * 4)
        (_mid, st), = have[BY_LEVEL]
        self.assertEqual((st['min'], st['max']), (1, 1))
        rule = self.cat['stats']['stats']['str']['perLevel'][BY_LEVEL]
        self.assertEqual([self.cat['stats']['stats'][a]['perLevel'] for a in ATTRS], [{BY_LEVEL: rule}] * 3)
        self.assertEqual(self.cat['rules']['uniqueAttributes'], {'Greymake': {'least': 30, 'perLevel': rule}})


@unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
class PlanTest(tp.PoolCase):
    """«Проверка билда»: шлем, который забирает характеристики, назван планом."""
    STEPS = [{'id': 'a', 'zone': 'G1_1', 'name': 'Берег'}, {'id': 'maps', 'level': 65, 'name': 'Карты'}, {'id': 'maps-70', 'level': 70, 'name': 'Карты 70'}]
    HAMMER = 'Освинцованный молот (Leaden Greathammer)'        # 60 силы

    def plan(self, *goals):
        raw = {'title': 'проба', 'hero': {'class': 'Warrior'}, 'steps': self.STEPS, 'slots': [],
               'stages': [{'id': 'e', 'name': 'Этап', 'tree': 't'}], 'tree': {'phases': [{'id': 't', 'name': 't', 'nodes': []}]},
               'goals': [{'id': 'belt', 'slot': 'belt', 'part': 'str', 'stat': 'str', 'min': 80, 'title': 'от 80', 'need': 'a'},
                         {'id': 'hammer', 'slot': 'weapon', 'title': self.HAMMER, 'need': 'a'}, *goals]}
        made, problems = core.norm_plan(places.apply(self.cat, raw), self.cat)
        self.assertEqual(problems, [])
        return made

    def total(self, plan):
        """Характеристики героя на каждом шаге плана: 15 / 7 / 7 Воина и 80 силы пояса."""
        return [tuple(attrneed.hero_at(plan, self.lines, self.tree, n, cat=self.cat, values=self.values)['total'][a] for a in ATTRS) for n in range(3)]

    def test_the_helmet_of_the_plan(self):
        """Шлем даёт каждой характеристике не меньше 30 и забирает на 65-м уровне 65, на 70-м — 70: силы 60, потом 55, а молоту нужно 60;
        ловкости и интеллекта не остаётся, а самому шлему нужно 7 ловкости. Обычный шлем не меняет ничего; и место, где план предлагает выбор, — тоже: какой из них
        наденут, не известно."""
        mark = {'id': 'h', 'slot': 'helmet', 'title': 'Серый мрак (Greymake)', 'use': 'maps', 'need': 'maps'}
        plain = dict(mark, title='Шлем с полями (Brimmed Helm)')
        self.assertEqual([self.total(self.plan(g)) for g in (mark, plain, dict(mark, any=True))],
                         [[(95, 7, 7), (60, 0, 0), (55, 0, 0)], [(95, 7, 7)] * 3, [(95, 7, 7)] * 3])
        said = lambda *g: [(f['goal'], f['step'], str(f['text'])) for f in buildcheck.run(self.cat, self.plan(*g), self.lines, self.tree, values=self.values)      # noqa: E731
                           if f['kind'] == 'attr']
        self.assertEqual(said(plain), [])
        self.assertEqual([x[:2] for x in said(mark)], [('h', 'maps'), ('hammer', 'maps-70')])
        self.assertEqual([text in x[2] for text, x in zip(('нужно 7, есть 0', 'нужно 60, есть 55'), said(mark))], [True, True])

    def test_the_goals_about_the_helmet_itself(self):
        """План сам назвал, сколько силы ищет на этом шлеме: число одно, вместе с его собственными «от 30» оно не складывается."""
        mark = {'id': 'h', 'slot': 'helmet', 'title': 'Серый мрак (Greymake)', 'use': 'maps', 'need': 'maps'}
        roll = lambda n: {'id': 'hs', 'slot': 'helmet', 'part': 'str', 'stat': 'str', 'min': n, 'title': 'от %d' % n, 'use': 'maps', 'need': 'maps'}      # noqa: E731
        self.assertEqual([self.total(self.plan(mark, roll(n)))[1] for n in (45, 20)], [(75, 0, 0), (60, 0, 0)])

    def test_the_helmet_is_taken_off(self):
        """На 70-м уровне зоны план меняет шлем — характеристики снова все."""
        mark = {'id': 'h', 'slot': 'helmet', 'title': 'Серый мрак (Greymake)', 'use': 'maps', 'need': 'maps'}
        then = {'id': 'h2', 'slot': 'helmet', 'title': 'Шлем с полями (Brimmed Helm)', 'use': 'maps-70', 'need': 'maps-70'}
        self.assertEqual(self.total(self.plan(mark, then)), [(95, 7, 7), (60, 0, 0), (95, 7, 7)])

    def test_a_plan_without_steps(self):
        """План без маршрута и каталог без правила — считать нечего."""
        plan = self.plan()
        self.assertEqual([attrneed.unique_gives(self.cat, dict(plan, steps=[])), attrneed.unique_gives({}, plan), attrneed.unique_gives(None, plan)], [[]] * 3)


def goal(gid, title, own=None, **more):
    return dict({'id': gid, 'kind': 'support' if own else 'skill', 'group': 'Навыки', 'title': title}, **dict({'for': own} if own else {}, **more))


class SpiritTest(ti.HeroCase):
    """Неогранённый камень: новому умению нужно столько же духа, сколько в пределе духа шага, — с камнями поддержки тех, что стоят, и с
    узлами героя."""
    slots = ti.SLOTS + [{'id': 'amulet', 'name': 'Амулет', 'classes': ['Amulet'], 'gear': 'Amulet'}]
    goals = ti.GOALS + [
        goal('skill-heal', 'Оздоровление (Convalescence)', gemFrom=4), goal('heal-mind', 'Ясность ума II (Clarity II)', 'skill-heal', need='wolvenhold'),
        goal('skill-hex', 'Богохульство (Blasphemy)', gemFrom=8, need='clearfell'),
        goal('hex-weak', 'Беззащитность (Vulnerability)', 'skill-hex', need='wolvenhold'),
        goal('hex-dear', 'Возвышенное проклятие (Heightened Curse)', 'skill-hex', need='wolvenhold'),
        goal('skill-sniper', 'Скелет-снайпер (Skeletal Sniper)', gemFrom=1, minions=2, need='clearfell')]
    HEAL, HEX = ('skill-heal', 'gem8-heal', 'heal-mind'), ('skill-hex', 'gem8-hex', 'hex-weak')
    TENTH = 'reservation_efficiency_+%_of_non_minion_skills'

    @classmethod
    def setUpClass(cls):
        tp.PoolCase.setUpClass.__func__(cls)

    def setUp(self):
        super().setUp()
        self.wear(self.dagger())

    def marked(self, *ids):
        for gid in ids:
            self.assertTrue(self.app.mark(gid, 2), gid)

    def take(self, gid):
        """Взять узел дерева со свойством gid — строкой лога."""
        with self.log.open('a', encoding='utf-8') as f:
            f.write(tp.AppCase.take_line % (40, 0, tp.PoolCase.node(self, gid)))
        with self.app.cond:
            self.app.poll_log()
            self.app._bump()

    def says(self, spirit, what='духа'):
        """Ответ окна о неогранённом камне 8 уровня, когда у героя столько духа (его даёт кольцо): (вывод, причина)."""
        self.at = getattr(self, 'at', 300.0) + 1
        self.wear(tc.item_text('Кольца', 'Редкий', 'Проба', tp.RING[2], mods=[tp.PREFIX + '+%d к духу' % spirit], ilvl=33), 'ring')
        self.assertEqual(self.hero()[0].now['spirit'], spirit)
        self.assertTrue(self.app.take_copy(ti.stack('Неогранённые камни ' + self.MANY.get(what, what), 'Неогранённый камень %s (уровень 8)' % what),
                                           ts=self.at))
        got = self.app.view()['copy']
        return got['verdict'], str(got['why'])

    MANY = {'умения': 'умений'}

    def lacks(self, need, *few, what='духа'):
        """При каждом из чисел few духа окно говорит, что умению нужно need и его не хватает; при следующем за последним числе — огранить."""
        self.assertEqual([self.says(n, what) for n in few], [('hold', 'не хватает духа: умению нужно %d' % need)] * len(few))
        self.assertEqual(self.says(few[-1] + 1, what)[0], 'put')

    def test_support_gems_of_the_skills_that_stand(self):
        """Стоит «Оздоровление» (30 духа) с «Ясностью ума II» (ещё 20), «Зазубренной кромке» нужно 30: всего 80."""
        self.marked(*self.HEAL, *self.HEX[:2])
        self.lacks(30, 40, 60, 79)

    def test_a_support_that_makes_the_skill_dearer(self):
        """«Богохульство» с одним проклятием — 60 духа, с «Возвышенным проклятием» — 84. С «Оздоровлением» (30) и «Зазубренной кромкой»
        (30) — 144."""
        self.marked(*self.HEX, 'hex-dear', 'skill-heal', 'gem8-heal')
        self.lacks(30, 60, 90, 143)

    def test_nodes_of_the_hero(self):
        """«10% increased Reservation Efficiency of non-Minion Skills»: (30 + 20 + 30) / 1,1 — 73 духа вместо 80, а самой «Зазубренной
        кромке» — 28."""
        self.marked(*self.HEAL, *self.HEX[:2])
        self.take(self.TENTH)
        self.lacks(28, 60, 72)

    def test_blasphemy_with_its_first_curse(self):
        """«Богохульство» само духа не занимает, а с первым проклятием — 60: столько ему и нужно."""
        self.marked(*self.HEAL, 'skill-jagged', 'gem8-jagged')
        self.lacks(60, 80, 139)

    def test_the_first_minion(self):
        """Скелетов-снайперов план ставит двух, каждый занимает свои 35. Умение работает и с одним: ему нужно 35 — у неогранённого камня и у
        цели."""
        self.marked('gem8-viper', 'gem8-shroud', 'skill-shroud')
        self.lacks(35, 0, 34, what='умения')
        self.assertEqual(self.fact('skill-sniper'), 'нужно 35 духа')

    def test_the_minions_that_stand(self):
        """Стоят «Оздоровление» (30) и снайперы (по 35), «Зазубренной кромке» нужно 30. Снайперов двое, если обоих вмещает дух героя (со
        100), — тогда ей нужно 130; меньше духа — стоит один, и ей хватает 95."""
        self.marked('skill-heal', 'gem8-heal', *self.HEX[:2], 'skill-sniper', 'gem8-sniper')
        self.lacks(30, 60, 94)
        self.assertEqual(self.says(99)[0], 'put')
        self.lacks(30, 100, 129)
        # из двух умений приспешника первым убирает последнее: снайперы (по 35) стоят оба, призрак (по 50) — один
        title = {g['id']: g['title'] for g in self.goals}['skill-sniper']
        mine = [goal('skill-sniper', title, minions=2), goal('skill-ghost', ti.MONSTERS['Spectre: {0}'], minions=2)]
        prep = limits.Prep(self.app.catalog, dict(self.app.plan, goals=mine))
        rows = [{'id': 'skill:' + g['id'], 'base': {'have': dict(g, itemLevel=8)}, 'parts': []} for g in mine]
        got = [prep.counted(prep.standing({'holders': rows}, [], n), [])[0] for n in (None, 170, 169, 120, 119, 85, 0)]
        self.assertEqual(got, [170, 170, 120, 120, 85, 85, 85])

    def test_the_goal_and_the_window_say_one_number(self):
        """«Нужно N духа» у цели, чей срок подошёл, — то же число, что скажет окно: у «Богохульства» 60, с узлом на 10% — 55."""
        self.assertEqual(self.fact('skill-hex'), 'нужно 60 духа')
        self.take(self.TENTH)
        self.assertEqual(self.fact('skill-hex'), 'нужно 55 духа')
        self.marked(*self.HEAL, 'skill-jagged', 'gem8-jagged')
        self.assertEqual(self.says(100), ('hold', 'не хватает духа: умению нужно 55'))

    def test_the_node_on_the_amulet(self):
        """Тот же узел зачарованием на амулете: у цели «Богохульство» 55 духа вместо 60, и окно говорит 55."""
        node = tp.PoolCase.node(self, self.TENTH)
        name = self.cat['lang']['ru']['anoint']['nodes'][str(self.tree['anoint']['nodes'][node][0])]
        self.wear(tc.item_text('Амулеты', 'Обычный', 'Лазурный амулет', ilvl=33, extra=[['Активирует %s (enchant)' % name]]), 'amulet')
        self.assertEqual(self.app.view()['tree']['anoint'][0]['node'], node)
        self.assertEqual(self.fact('skill-hex'), 'нужно 55 духа')
        self.marked('skill-heal', 'gem8-heal', 'skill-jagged', 'gem8-jagged')
        self.lacks(55, 109)         # (30 + 30 + 60) / 1,1 — 109,1, вверх
        given, found = self.app._given()
        self.assertEqual((given([node], set(), 0)[0], found['had']), ({node}, {node}))

    def test_two_nodes_of_one_name(self):
        """У двух узлов дерева бывает одно название: какой из них на амулете, говорит версия дерева плана (had). Не сказала — такой
        узел не в счёт, а узел с единственным названием — в счёт."""
        node, hex_ = tp.PoolCase.node(self, self.TENTH), next(g for g in self.app.plan['goals'] if g['id'] == 'skill-hex')
        need = lambda *ids, **had: self.app._spirit_price(dict({'rows': [{'ids': list(ids)}]}, **had))(hex_, 8)       # noqa: E731
        self.assertEqual([need(node), need(node, 'other'), need(node, 'other', had={node}), need(node, had=set())], [55, 60, 55, 60])

    def fact(self, gid):
        """Строка под названием цели gid на странице забега."""
        def walk(x):
            if isinstance(x, dict):
                if x.get('id') == gid and 'fact' in x:
                    yield x['fact']
                x = list(x.values())
            for y in x if isinstance(x, list) else ():
                yield from walk(y)
        return str(next(walk(self.app.view())))

    def prep(self):
        return limits.Prep(self.app.catalog, self.app.plan, self.app.tree_lines(), self.app.tree_values())

    def test_the_count_is_the_limit_of_the_step(self):
        """Стоит всё, чего ждёт план, — умения занимают ровно предел духа последнего шага, с узлом и без него."""
        self.marked(*self.HEAL, *self.HEX, 'hex-dear', 'skill-jagged', 'gem8-jagged', 'skill-sniper', 'gem8-sniper')
        view, prep = self.app.view(), self.prep()
        levels = dict.fromkeys(('skill-heal', 'skill-hex', 'skill-jagged', 'skill-sniper'), 8)
        got = []
        for nodes in ([], [tp.PoolCase.node(self, self.TENTH)]):
            total, parts, unknown = prep.counted(prep.standing(view, nodes), nodes)
            at = prep.reserve(len(prep.steps) - 1, nodes, levels)
            by = lambda rows: {p['goal']: p['spirit'] for p in rows}       # noqa: E731
            self.assertEqual((total, unknown, by(parts)), (at['value'], [], by(at['parts'])))
            got.append(total)
        self.assertEqual(got, [50 + 84 + 30 + 70, 150 + 70])       # (50 + 84 + 30) / 1,1 — 149,1, вверх; приспешникам узел не помогает

    def test_the_level_of_the_skill(self):
        """Цена скелетов зависит от уровня умения. Снайперов двое, на 8-м уровне первый — 35 духа. Уровень умения от предмета — у самого
        предмета: на 3-м — по 50, а пока предмета нет, программа о цене молчит. Уровень не отмечен — стартовый у камня: маг бури (с 11-го
        уровня) — 42. Цену призрака пишет план; не написал — считается начальная, 50 за каждого."""
        title = {g['id']: g['title'] for g in self.goals}['skill-sniper']
        mine = [{'id': 'wand', 'slot': 'weapon', 'title': 'Жезл'}, goal('skill-mage', 'Скелет-маг бури (Skeletal Storm Mage)'),
                goal('skill-ghost', ti.MONSTERS['Spectre: {0}'], minions=2)]
        have = lambda gid, **x: {'id': 'skill:' + gid, 'base': {'have': dict({'id': gid, 'title': title}, **x)}, 'parts': []}      # noqa: E731
        got = []
        for of in ({}, {'fromItem': True}, {'grantedBy': 'wand'}):
            sniper = goal('skill-sniper', title, minions=2, **of)
            prep = limits.Prep(self.app.catalog, dict(self.app.plan, goals=[*mine, sniper]))
            stand = lambda *rows: prep.counted(prep.standing({'holders': rows}, []), [])[0]       # noqa: E731
            got.append((prep.price(sniper, 8, []), stand(have('skill-sniper', itemLevel=3)), stand(have('skill-mage')), stand(have('skill-ghost'))))
        self.assertEqual(got, [(35, 100, 42, 100), (0, 100, 42, 100), (0, 100, 42, 100)])

    def test_a_skill_the_plan_takes_off(self):
        """Умение, которое план на этом шаге снимает, место уступает: его духа новое не ждёт."""
        self.marked(*self.HEAL, *self.HEX[:2])
        rows, prep = self.app.view()['holders'], self.prep()
        heal = next(r for r in rows if r['id'] == 'skill:skill-heal')
        got = [prep.counted(prep.standing({'holders': [dict(r, drop=gone) if r is heal else r for r in rows]}, []), [])[0] for gone in (False, True)]
        self.assertEqual(got, [50, 0])

    def test_the_limits_are_prepared_once(self):
        """«Нужно N духа» у цели и пределы шага одной сборки берут одну заготовку: она стоит десятую часть страницы."""
        made, real = [], limits.Prep
        with mock.patch.object(limits, 'Prep', side_effect=lambda *a, **k: made.append(real(*a, **k)) or made[-1]), self.app.cond:
            self.app._bump()
            view = self.app.view()
        self.assertIn('духа', str(view['holders']))
        self.assertEqual(len(made), 1)

    def test_nobody_counted(self):
        """Предел духа не посчитался — о новом умении духа окно молчит («не посчитано»), а уровни взятым говорит, как прежде."""
        h, view = self.hero()
        h.d.spirit = None
        ask = lambda: invest.Invest(h, ti.resource(self.cat, 'Uncut Spirit Gem (Level 8)', 8), view).do_uncut()       # noqa: E731
        self.assertIsNone(ask())
        view = dict(view, holders=[dict(r, base=dict(r['base'], have=r['base']['next'], next=None)) if r['id'] == 'skill:skill-jagged' else r
                                   for r in view['holders'] if r['id'] not in ('skill:skill-heal', 'skill:skill-hex')])
        self.assertEqual(ask()['verdict'], 'put')
        with mock.patch.object(limits, 'Prep', side_effect=ValueError('проба')), contextlib.redirect_stdout(io.StringIO()), self.app.cond:
            self.app._bump()
            self.assertTrue(self.app.view()['holders'])
        self.assertIsNone(self.app._desk_kw['ru']['spirit'])


if __name__ == '__main__':
    unittest.main()
