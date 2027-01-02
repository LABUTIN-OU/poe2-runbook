# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Ядро режима «Крафт» (craftcore.py, задание 8): одна мера вместо цепочки условий — на настоящем каталоге и
синтетическом герое (test_craftdesk.DeskCase: скипетр «+2» с духом 28%, синяя тиара «+1», доспех со свободным гнездом;
этап «Карты» — приспешники, дух, сопротивления; «Иммунитет к хаосу» в дереве плана, герой его не брал).

Случаи — одной таблицей (CASES: текст копии, слот, ожидаемый вид ответа) и одним тестом; отдельно — порядок важности
(нужда, запас, отменяемое планом), кандидаты и лучшая пара, «Нужды» с низшим приоритетом, классы цены из данных игры.

Запуск: python -X utf8 -m unittest planner.test_craftcore"""
import itertools
import os
import random
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import craftcore  # noqa: E402
import craftdesk  # noqa: E402
import craftplan  # noqa: E402
import itemstats  # noqa: E402
import test_craftdesk  # noqa: E402
from test_craftdesk import item_text, mod_text, ring_text  # noqa: E402

CI = 'passive_keystone_chaos_inoculation'
# Синее Радужное кольцо льва (задание 8, раздел 4: текст копии автора; уровень предмета и тир — правдоподобные)
LION = '''Класс предмета: Кольца
Редкость: Волшебный
Радужное кольцо льва
--------
Требуется: Уровень 35
--------
Уровень предмета: 70
--------
+10(7-10)% к сопротивлению всем стихиям (implicit)
--------
{ Суффикс "льва" (Уровень: 5) — Характеристика }
+19(17-20) к силе
'''


def helmet(mods, ilvl=70, base='Тиара волшебника', es=90):
    return item_text('Шлемы', 'Волшебный', base, props=['Энергетический щит: %d' % es], mods=mods, ilvl=ilvl)


def sceptre(mods, spirit, ilvl=70):
    return item_text('Скипетры', 'Волшебный', 'Гремящий скипетр', props=['Дух: %d' % spirit], mods=mods, ilvl=ilvl)


class CoreCase(test_craftdesk.DeskCase):
    """Герой DeskCase; ядро — над Desk, как его строит сервер. taken — узлы, которые герой взял."""

    def core(self, taken=(), lang='ru'):
        """Ядро Desk, как его строит сервер странице языка lang, — с узлами, которые герой взял (свой кэш: исходы зависят от taken)."""
        with self.app.cond:
            self.app.view(lang)
            kw = dict(self.app._desk_kw[lang], icons=set(), taken=list(taken))
            kw.pop('grow', None)
            return craftdesk.Desk(*self.app._desk_args[lang], lang=lang, **kw).core

    def counted(self, **kw):
        """Ядро героя, чей урон программа посчитала: только ему зовут шаги, что у вещи что-то забирают (craftcore.TAKES)."""
        core = self.core(**kw)
        core.may_take = lambda: True
        return core

    def item(self, text):
        self.assertTrue(self.app.take_copy(text, ts=200.0), text)
        return dict(self.app.copied)


class AnswerTableTest(CoreCase):
    """Таблица случаев: один тест, ответ — из исходов сравнений, без условий «под случай»."""

    def test_cases(self):
        c = self.cat
        cases = [
            # синий шлем: ключ +2 на месте и мусорная мана — предмет в работе (лучше надетого): сущность, а не «лишнее»
            ('шлем +2 и мана', 'helmet', helmet([mod_text(c, 'IncreasedMana7', 85),
                                                  mod_text(c, 'GlobalMinionSpellSkillGemLevel2')]),
             {'kind': 'next', 'act': 'essence'}),
            # синий шлем без ключа с меткостью на стоящем префиксе — база с потерянным местом: не вкладывать. База — та, что падает
            # сейчас (97 энергощита): у «Тиары волшебника» (90) первым назвали бы её саму — сущность щита умножает и разницу баз
            ('шлем с меткостью', 'helmet', helmet([mod_text(c, 'IncreasedAccuracy5', 135)], base='Чародейская тиара', es=97),
             {'kind': 'keep', 'loss': 0}),
            # синий скипетр: дух старше, чем на надетом (28%), ключа нет — база: дешёвая Сфера усиления раньше сущности
            ('скипетр дух T3', 'weapon', sceptre([mod_text(c, 'LocalIncreasedSpiritPercent6', 52)], 152),
             {'kind': 'next', 'act': 'augment', 'stage': 'cheap'}),
            # тот же дух младше надетого — тир на месте не поднять: не вкладывать
            ('скипетр дух младше', 'weapon', sceptre([mod_text(c, 'LocalIncreasedSpiritPercent1', 22)], 122),
             {'kind': 'keep', 'loss': 'worse'}),
            # белый скипетр: «достойна синих сфер» — шаг ловли с шансом
            ('белый скипетр', 'weapon', item_text('Скипетры', 'Обычный', 'Гремящий скипетр', props=['Дух: 100'], ilvl=70),
             {'kind': 'yes', 'act': 'catch'}),
            # синее Радужное кольцо льва: сила занимает стоящий суффикс; с сущностью оно даёт не больше, чем чистое
            # Радужное (суффикс свободен, своё свойство — серединой броска 7–10, решение 4) — «Не вкладывать · лишнее:
            # «+19 к силе»» (вердикт автора 30.11 на его герое: «Да, не вкладывать»). Бросок 8% — не выше середины, а 10% —
            # на полтора процента: живучести героя это не меняет
            ('кольцо льва, бросок 8%', 'ring', LION.replace('+10(7-10)%', '+8(7-10)%'),
             {'kind': 'keep', 'loss': 0, 'why': 'лишнее: «+19 к силе»'}),
            ('кольцо льва, бросок 10%', 'ring', LION, {'kind': 'keep', 'loss': 0, 'why': 'лишнее: «+19 к силе»'}),
        ]
        for title, slot, text, want in cases:
            with self.subTest(title):
                core = self.core()
                key = core.d.keys[slot]
                a = core.answer(slot, key, self.item(text))
                self.assertEqual(a['kind'], want['kind'], (title, a.get('vs'), a.get('losses')))
                if 'act' in want:
                    self.assertEqual(a['step']['act'], want['act'], title)
                    self.assertGreater(a['step']['p'], craftdesk.EPS, title)       # шага без шанса нет
                if 'stage' in want:
                    self.assertEqual(a['step']['stage'], want['stage'], title)
                if want.get('loss') == 0:
                    self.assertEqual(a['losses'][0]['cls'], 0, title)
                if want.get('loss') == 'worse':
                    self.assertEqual(a['losses'][0]['vs'], 'worse', title)
                if 'why' in want:
                    # слова ответа — те же, что в окне: одна причина, первая потеря
                    line = core.d.answer(slot, key, self.app.copied, 'unknown')
                    self.assertEqual((str(line['answer']), str(line['why'])), ('Готово', want['why']), title)


class OrderTest(CoreCase):
    """Порядок важности строки: нужда и рост → запас (наименьший запас после — выше) → стат, который план позже отменит
    узлом, пока узел не взят героем; узел взят — стат снят."""

    def test_late_and_voided_by_the_hero_node(self):
        core = self.core()
        self.assertIn('res_chaos', core.late)
        self.assertIn('res_chaos', core.want)           # мера его видит
        self.assertNotIn('res_chaos', core.capped)       # но запасом и нуждой первого порядка он не бывает
        core = self.core(taken=[CI])
        self.assertIn('res_chaos', core.voided)
        self.assertNotIn('res_chaos', core.want)

    def test_classes(self):
        core = self.core()
        caps = {'res_fire': 75, 'res_cold': 75, 'res_lightning': 75, 'res_chaos': 75}
        core.caps, core.capped, core.late = caps, ['res_fire', 'res_cold', 'res_lightning'], {'res_chaos': {'id': CI, 'name': 'CI'}}
        totals = {'a': {'res_fire': 79, 'res_cold': 98, 'res_lightning': 98, 'res_chaos': 25},
                  'fire': {'res_fire': 112, 'res_cold': 98, 'res_lightning': 98, 'res_chaos': 25},
                  'all': {'res_fire': 92, 'res_cold': 111, 'res_lightning': 111, 'res_chaos': 25},
                  'chaos': {'res_fire': 79, 'res_cold': 98, 'res_lightning': 98, 'res_chaos': 45}}
        core.tot = lambda key, item: totals[item['name']]
        core.cmp = lambda slot, key, new, ref: {'verdict': 'same', 'lines': []}
        fire, every, chaos = (core.gain('ring', 'ring/', {'name': x}, {'name': 'a'}) for x in ('fire', 'all', 'chaos'))
        self.assertEqual((fire['cls'], every['cls'], chaos['cls']), (2, 2, 3))
        # запас: огонь (наименьший запас после — 23) раньше «всех стихий» (17): последняя стихия первой
        self.assertTrue(core.better(fire, every))
        self.assertTrue(core.better(every, chaos))


class CandidatesTest(CoreCase):
    """Кандидаты в один слот — порядок одной мерой от пустого слота; лучшая пара — вместе, у каждого своя сущность."""
    slots = test_craftdesk.RINGS

    def test_rank_and_best_pair(self):
        core = self.core()
        rings = [self.item(ring_text('Кольцо с рубином', '+25(20-30)% к сопротивлению огню')),
                 self.item(ring_text('Кольцо с сапфиром', '+25(20-30)% к сопротивлению холоду')),
                 self.item(ring_text('Радужное кольцо', '+8(7-10)% к сопротивлению всем стихиям'))]
        k1, k2 = core.d.keys['ring'], core.d.keys['ring2']
        ranked = core.rank('ring', k1, rings)
        self.assertEqual(sorted(n for n, *_ in ranked), [0, 1, 2])
        self.assertTrue(all(g['cls'] for _n, g, _p, _x in ranked))
        pts = [p for _n, _g, p, _x in ranked]
        pairs = core.best_pair([('ring', k1), ('ring2', k2)], rings)
        i, j, best = pairs[0][0], pairs[0][1], pairs[0][2]
        self.assertNotEqual(i, j)
        # пара не хуже лучшего одиночки и любой другой пары
        self.assertGreaterEqual(best, max(pts))
        self.assertTrue(all(best >= p[2] for p in pairs))


class NeedsTest(CoreCase):
    """«Нужды» по ядру: ступень средства — старшая из падающих; нужда с низшим приоритетом (хаос до «Иммунитета к
    хаосу») не берёт гнездо, куда встала бы руна энергощита."""

    def test_late_need_takes_no_socket_of_growth(self):
        core = self.core()
        rows = core.d.needs()
        chaos = next(r for r in rows if r['id'] == 'res_chaos')
        self.assertEqual(chaos.get('late'), core.late['res_chaos']['name'])
        self.assertFalse([f for f in chaos.get('fixes') or () if f['what'] in ('rune', 'swap')])
        # узел взят героем — стат снят
        rows = self.core(taken=[CI]).d.needs()
        self.assertEqual(next(r for r in rows if r['id'] == 'res_chaos')['state'], 'moot')

    def test_senior_grade(self):
        d = self.core().d
        lacks = {r['id']: r['lack'] for r in d.needs() if r['state'] == 'open'}
        for fixes in d.assign(lacks)['fixes'].values():
            for f in fixes:
                if f['what'] in ('rune', 'swap') and f['tool']:
                    self.assertFalse(f['tool'].startswith('Lesser '), f)


class RareFirstTest(CoreCase):
    """Цель ловли сужается по классу важности, а редкий стат слота идёт первым и один (задание 8, раздел 10, поправка 2:
    скипетр — «уровень умений приспешников от +3», хотя крит. урон союзников — тоже редкий стат оружия и тоже может
    лечь). Белый скипетр — со своим духом базы 100 (ручной факт baseProps правил крафта, решение 7.7)."""
    stages = [dict(test_craftdesk.STAGES[0], stats=['minion_level', 'ally_crit'] + test_craftdesk.STAGES[0]['stats'][1:])]

    def test_the_rare_stat_of_the_slot_first(self):
        core = self.core()
        key = core.d.keys['weapon']
        a = core.answer('weapon', key, self.item(sceptre([mod_text(self.cat, 'LocalIncreasedSpiritPercent6', 52)], 152)))
        self.assertEqual({x for _r, g in a['step']['aim'] for x in g['stats']}, {'minion_level'})

    def test_a_white_sceptre_has_its_spirit(self):
        core = self.core()
        key = core.d.keys['weapon']
        white = core.white('Rattling Sceptre', 70)
        self.assertEqual(core.tot(key, white)['spirit'] - core.tot(key, None)['spirit'], 100)



# --- Парные проверки на данных игры 1.0 (test_craftdesk.NewDeskCase): каталог 1.0.0.2-early от 12.12.2026 02:01 -------------

class NewCoreCase(CoreCase):
    """Герой CoreCase на текущих данных игры 1.0: каталог и программа — текущие (test_craftdesk.NewDeskCase)."""
    new = True


class AnswerTableNewTest(NewCoreCase):
    def test_sceptre_spirit_t3_in_1_0(self):
        """Пара к случаю «скипетр дух T3» AnswerTableTest. Синий скипетр с духом 52% (T3) на префиксе: в 0.5.5 ключ слота
        («уровень умений приспешников») был суффиксом — дешёвая Сфера усиления клала его на свободную сторону; в 1.0 ключ —
        префикс (GlobalMinionSpellSkillGemLevelWeaponPrefix1–4, work/dat/reports/mods-1.0.md), место префикса у синего
        занято духом — шаг дальше — Сфера царей (жёлтый: три места префикса), наверняка."""
        core = self.core()
        key = core.d.keys['weapon']
        a = core.answer('weapon', key, self.item(sceptre([mod_text(self.cat, 'LocalIncreasedSpiritPercent6', 52)], 152)))
        self.assertEqual((a['kind'], a['step']['act'], a['step']['stage'], a['step']['p']), ('next', 'regal', 'dear', 1.0))


class RareFirstNewTest(NewCoreCase):
    stages = RareFirstTest.stages

    def test_the_rare_stat_of_the_slot_first_in_1_0(self):
        """Пара к RareFirstTest.test_the_rare_stat_of_the_slot_first. Правило то же — редкий стат слота первым и один;
        другое — какой стат может лечь: на синем скипетре с духом на префиксе свободен только суффикс, а уровень умений
        приспешников в 1.0 — префикс. Ловля Сферой усиления целит в редкий стат, что ложится суффиксом, — крит. урон
        союзников (ally_crit), а не уровень приспешников, как в 0.5.5."""
        core = self.core()
        key = core.d.keys['weapon']
        a = core.answer('weapon', key, self.item(sceptre([mod_text(self.cat, 'LocalIncreasedSpiritPercent6', 52)], 152)))
        self.assertEqual((a['step']['act'], {x for _r, g in a['step']['aim'] for x in g['stats']}), ('augment', {'ally_crit'}))

class PriceTest(unittest.TestCase):
    def test_price_classes_are_game_data(self):
        cat = test_craftdesk.real()
        if cat is None:
            self.skipTest('нет каталога')
        rule = craftdesk.craftplan.rules(cat)
        self.assertIn('price', rule)
        self.assertIn('price', rule.get('src') or {})
        self.assertEqual([craftcore.price_of(rule, a) for a in ('augment', 'essence', 'bone', 'exalt', 'regal')],
                         ['cheap', 'once', 'once', 'dear', 'dear'])


class Task16Test(CoreCase):
    """Задание 16 и поправки ведущей (02.12): верный шаг и база слота. Сущность, после которой «Продать», не советуется;
    база слабее падающей — прямым сравнением, на ней — только дешёвые шаги на удачу; верный шаг к «лучше надетого»
    советуется и с лишней строкой; цель шага на удачу нижним числом — не мусор; предмет после сущности — нижним числом,
    жёлтый; у баз разных составов защит причина — близость рода к плановому."""

    def wear_gloves(self):
        """Надеты жёлтые Инкрустированные перчатки (энергощит 40, холод): белые базы — «ХУЖЕ», после верных шагов — нет."""
        c = self.cat
        self.wear(item_text('Перчатки', 'Редкий', 'Проба', 'Инкрустированные перчатки', props=['Энергетический щит: 40'],
                            mods=[mod_text(c, 'LocalIncreasedEnergyShield3'), mod_text(c, 'ColdResist2')], ilvl=60))

    def window(self, core, slot, item):
        """Блок «КРАФТ» окна: шапка — сравнение с надетым, как у строки окна."""
        key = core.d.keys[slot]
        a = core.d.answer(slot, key, item, core.versus(slot, key, item, core.worn_of(key)))
        return str(a['answer']), str(a['why'])

    def test_essence_that_ends_in_sell_is_not_advised(self):
        """(1) Сущность, после которой предмету «Продать», не советуется: синий Золотой обруч с лишней строкой — его
        сущность (огонь) поднимала бы его к строке выше планки, но жёлтый после неё хуже надетого кольца с тремя
        сопротивлениями — ответ «Продать», шага сущности нет."""
        c = self.cat
        self.wear(ring_text('Кольцо с рубином', '+25(20-30)% к сопротивлению огню', rarity='Редкий', name='Проба',
                            mods=[mod_text(c, 'ColdResist3'), mod_text(c, 'LightningResist3')]), 'ring')
        core = self.core()
        key = core.d.keys['ring']
        w = core.white('Golden Hoop', 72)
        x = core.outcome(w, next(r for r in core.pool(w, 'S') if r['id'] == 'LifeGainedFromEnemyDeath1'))
        _rec, g = core.essence('ring', key, x)
        b = core.bar('ring', key, x)
        self.assertTrue(core.versus('ring', key, g['new'], b['item']) == 'better' or core._can_lift('ring', key, g['new'], b['item']))
        self.assertTrue(core.sells('ring', key, g['new']))
        a = core.answer('ring', key, x)
        self.assertFalse([s for s in a.get('steps') or () if s['act'] == 'essence'])
        self.assertEqual(self.window(core, 'ring', x)[0], 'Не нужно')

    def test_keep_word_never_keeps_a_weak_base(self):
        """Задание 23, поправка К1: мерка «оставить» (Desk.keep_word) на базе слабее той, что падает сейчас
        (Core.base_weak), «оставить» не говорит, даже если после своей сущности предмет лучше надетого после его шага, —
        перчатки «Затейливые» при «Богатых» (задание 16) и доспех на «Костяном облачении» (база 16-го уровня, случай
        состояния автора): «Продать», причина — «хуже надетого» и слова о базе. То же слово — у блока о крафте."""
        self.wear_gloves()
        core = self.core()
        d = core.d
        for slot, base in (('gloves', 'Intricate Gloves'), ('body', 'Bone Raiment')):
            key = d.keys[slot]
            w = core.white(base, 72)
            x = core.outcome(w, core.pool(w, 'P')[0])
            self.assertNotEqual(core.versus(slot, key, x, core.worn_of(key)), 'better', slot)
            got = d.keep_word(slot, key, x)
            self.assertEqual((got['keep'], got['weak'] is not None), (False, True), slot)
            self.assertIsNotNone(core.base_weak(slot, key, x, core.sure(slot, key, x)[0], core.bar(slot, key, x)), slot)
            answer, why = self.window(core, slot, x)
            self.assertEqual((answer, why), ('Не нужно', 'хуже надетого · ' + str(d.sell_why(slot, key, x, got))), slot)
        # база не слабее (названная «Богатые»): мерка прежняя — верная сущность к «лучше надетого» даёт «Оставить»
        named = core.white('Opulent Gloves', 72)
        self.assertIsNone(d.keep_word('gloves', d.keys['gloves'], named)['weak'])

    def test_white_on_a_weak_base_sells_and_the_named_base_keeps_its_sure_path(self):
        """(2) Белая на базе слабее падающей — «Продать · мерка базы» (поправка 1: сущность на ней не советуется; задание
        23, поправка К1: мерка keep_word «оставить» на такой базе не говорит, причина — «хуже надетого» и мерка базы);
        белая названной базы — верный путь «Сфера превращения → сущность»; после Сферы превращения легла лишняя строка —
        синему не «Продать», а этот шаг (поправка 2); на слабой базе тот же синий — «Продать»."""
        self.wear_gloves()
        core = self.core()
        key = core.d.keys['gloves']
        weak = core.white('Intricate Gloves', 72)
        # задание 23, поправка К1: белая на базе слабее падающей — «Продать» и мерка базы
        self.assertEqual(self.window(core, 'gloves', weak), ('Не нужно', 'хуже надетого · энергощит голой базы 27 против 48 у базы, что падает сейчас'))
        named = core.white('Opulent Gloves', 72)
        a = core.answer('gloves', key, named)
        self.assertEqual((a['step']['act'], a['step']['then']['act']), ('transmute', 'essence'))
        self.assertEqual(self.window(core, 'gloves', named), ('Улучшить', 'сейчас хуже надетого · с сущностью — лучше'))
        life = lambda w: next(r for r in core.pool(w, 'P') if r['id'] == 'IncreasedLife1')     # noqa: E731
        blue = core.outcome(named, life(named))
        self.assertEqual(core.versus('gloves', key, blue, core.worn_of(key)), 'worse')
        self.assertEqual(self.window(core, 'gloves', blue), ('Улучшить', 'сейчас хуже надетого · с сущностью — лучше'))
        a = core.answer('gloves', key, blue)
        self.assertEqual((a['step']['act'], a.get('sureUp'), core.sells('gloves', key, blue)), ('essence', True, False))
        self.assertEqual(self.window(core, 'gloves', core.outcome(weak, life(weak)))[0], 'Не нужно')

    def test_chance_aim_is_no_junk_at_its_low_roll(self):
        """(3) Цель шага на удачу у предмета в работе — строка, что нижним числом ступени не мусор: энергощит +8–14 на
        белом амулете серединой ступени полезен, нижним числом (+8) — нет; в цель он не идёт."""
        core = self.core()
        key = core.d.keys['amulet']
        w = core.white('Amber Amulet', 72)
        low = [rec['id'] for rec, g in core.side_lines('amulet', key, w, 'P') if g['cls'] and core.junk_low('amulet', key, w, rec)]
        self.assertTrue(low)
        aim = {rec['id'] for rec, _g in core.aim('amulet', key, w, 'P', None, True)}
        self.assertTrue(aim)
        self.assertFalse(aim & set(low), low)

    def test_weaker_base_by_direct_compare(self):
        """(4) «Слабее базы, что падает сейчас» — прямым сравнением, разница баз не стирается: синие Затейливые перчатки
        (энергощит 27) с одной строкой после верных шагов хуже Богатых (48) после их верных шагов — «Продать» и мерка
        базы."""
        self.wear_gloves()
        core = self.core()
        key = core.d.keys['gloves']
        x = self.item(item_text('Перчатки', 'Волшебный', 'Затейливые перчатки', props=['Энергетический щит: 27'],
                                mods=[mod_text(self.cat, 'IncreasedMana3')], ilvl=72))
        x_sure = core.sure('gloves', key, x)[0]
        weak = core.weak_of('gloves', key, x_sure, core.bar('gloves', key, x))
        self.assertEqual(weak['base_en'], 'Opulent Gloves')
        self.assertEqual(core.versus('gloves', key, x_sure, weak, direct=True), 'worse')
        # задание 23, поправка К1: база слабее падающей — «оставить» нет, «Продать» и мерка базы
        self.assertEqual(self.window(core, 'gloves', x), ('Не нужно', 'хуже надетого · энергощит голой базы 27 против 48 у базы, что падает сейчас'))

    def test_in_work_on_a_weaker_base_keeps_only_cheap_steps(self):
        """(5) В работе, а база слабее падающей: у жёлтого шаги — кость и Сферы возвышения (редкие) — «Не вкладывать ·
        мерка базы»; у синего остаётся Сфера усиления (дешёвый шаг на удачу), сущности в шагах нет, и «зачем» её не
        называет."""
        self.wear_gloves()
        core = self.core()
        key = core.d.keys['gloves']
        c = self.cat
        rare = self.item(item_text('Перчатки', 'Редкий', 'Проба', 'Сшитые перчатки', props=['Энергетический щит: 18'],
                                   mods=[mod_text(c, 'FireResist4'), mod_text(c, 'ColdResist4')], ilvl=72))
        a = core.answer('gloves', key, rare)
        self.assertEqual((a['kind'], a.get('inWork'), a['weak']['base_en']), ('keep', True, 'Opulent Gloves'))
        a = core.d.answer('gloves', key, rare, 'better')
        self.assertEqual((str(a['answer']), str(a['why'])), ('Готово', 'энергощит голой базы 18 против 48 у базы, что падает сейчас'))
        blue = self.item(item_text('Перчатки', 'Волшебный', 'Сшитые перчатки', props=['Энергетический щит: 18'],
                                   mods=[mod_text(c, 'ColdResist2')], ilvl=72))
        a = core.answer('gloves', key, blue)
        self.assertEqual((a['step']['stage'], a['weakWork']['base_en']), ('cheap', 'Opulent Gloves'))
        self.assertFalse([s for s in a['steps'] if s['act'] == 'essence' or (s.get('then') or {}).get('act') == 'essence'])
        # задание 23, поправка К1: на базе слабее падающей «оставить» нет — «Продать» и слова о базе
        self.assertEqual(self.window(core, 'gloves', blue),
                         ('Не нужно', 'хуже надетого · энергощит голой базы 18 против 48 у базы, что падает сейчас'))

    def test_item_after_essence_is_rare_at_the_low_roll(self):
        """(7) Предмет после верного шага сущностью — каким его получит игрок: жёлтый, строка сущности — нижним числом
        ступени; им же меряется выбор сущности."""
        core = self.core()
        key = core.d.keys['gloves']
        w = core.white('Opulent Gloves', 72)
        rec, g = core.essence('gloves', key, w)
        new = core.after_essence(w, rec)
        # верный шаг ответа о находке (sure) целей не несёт, а путь «дальше» идёт от того же предмета
        self.assertEqual(craftcore.sig(core.after_item(w, {'act': 'essence', 'rec': rec, 'sure': True})), craftcore.sig(new))
        self.assertIsNone(core.after_item(w, {'act': 'exalt'}))
        self.assertEqual((new['rarity'], new.get('advanced')), ('rare', True))
        self.assertEqual([v for vals in new['mods'][-1]['values'] for v in vals], [lo for _s, lo, _hi in rec['st']])
        self.assertEqual(craftcore.sig(g['new']), craftcore.sig(new))

    def test_other_defence_mix_says_how_far_from_the_plan(self):
        """Поправка 6: база слабее падающей и другого состава защит — числа одной защиты не сравниваются, причина —
        близость рода к плановому словами строки «База»: белое Одеяние паломника (AR/ES) при плановом ES."""
        core = self.core()
        w = core.white('Pilgrim Vestments', 72)
        # задание 23, поправка К1: «хуже надетого» и слова о базе прежние
        self.assertEqual(self.window(core, 'body', w), ('Не нужно', 'хуже надетого · база дальше от плановой: AR/ES · по плану ES'))


class RiskTest(CoreCase):
    """Слова автора 30.12.2026 («потратить сферу отмены, чтобы ухудшить урон?»): шаг, после которого вещь может стать хуже нынешней,
    зовут, только когда в среднем он делает героя сильнее на herostats.WON процентов."""
    HELM = item_text('Шлемы', 'Редкий', 'Проба', 'Тиара волшебника', props=['Энергетический щит: 90'], ilvl=70, mods=[
        '{ Очернённое Суффикс "Проба" (Уровень: 1) }', 'Регенерация 8(6.1-9) здоровья в секунду'])

    def test_five_percent_on_average_or_never_worse(self):
        worth = craftcore.worth_risk
        # скипетр автора: снять «24% крит. урона» и бросить кость снова — в среднем +1%
        self.assertFalse(worth([(0.21, 7, False), (0.26, 1.5, False), (0.07, 0, False), (0.46, -2, True)]))
        self.assertTrue(worth([(0.6, 12, False), (0.4, -3, True)]))         # в среднем +6%
        self.assertTrue(worth([(0.5, 3, False), (0.5, 0, False)]))          # хуже не станет ни при одном исходе
        self.assertFalse(worth([(1.0, 0, True)]))                           # ничего не прибавит, а нужное уйдёт
        self.assertFalse(worth([]))

    def test_the_answer_drops_a_step_that_spoils(self):
        """Кость легла мимо списка слота: снять её зовут, когда уходит то, что герою не нужно; нужна она — цепочка идёт до конца."""
        core = self.counted()
        key, item = core.d.keys['helmet'], self.item(self.HELM)
        clear = next(s for s in core.steps('helmet', key, item, item, True) if s['act'] == 'clear')
        self.assertEqual(core.risks('helmet', key, item, clear), [(1.0, 0, False)])
        self.assertIn(clear, core._sound('helmet', key, item, [clear]))
        outs = core.risks('helmet', key, item, dict(clear, lost=['damage']))
        self.assertAlmostEqual(sum(w for w, _x, _bad in outs), 1.0, places=6)
        self.assertTrue(any(bad for _w, x, bad in outs if not x))
        for seen, stays in (([(0.5, 4, False), (0.5, -2, True)], False), ([(0.7, 9, False), (0.3, -2, True)], True), (None, False)):
            with mock.patch.object(craftcore.Core, 'risks', lambda *_a, seen=seen: seen):
                self.assertEqual(bool(core._sound('helmet', key, item, [clear])), stays, seen)
        bone = {'act': 'bone', 'reveal': True}          # этот только добавляет: чего он стоит, решают не здесь
        with mock.patch.object(craftcore.Core, 'risks', lambda *_a: None):
            self.assertEqual(core._sound('helmet', key, item, [bone]), [bone])

    def test_nothing_is_taken_off_before_the_damage_is_known(self):
        """Скипетр автора, 30.12, 21:12: счёт урона не успел, итог — одна выживаемость, и окно звало снять «24% крит. урона союзников» с «хуже не
        станет». Без посчитанного урона такого шага нет ни в ответе, ни среди шагов; счёт пути (raw) собирает вещь с белой базы — там он есть."""
        core = self.core()
        key, item = core.d.keys['helmet'], self.item(self.HELM)
        acts = lambda core, **k: {s['act'] for s in core.steps('helmet', key, item, item, True, **k)}        # noqa: E731
        self.assertEqual((core.priced, acts(core) & craftcore.TAKES, acts(core, raw=True) & craftcore.TAKES), (False, set(), {'clear'}))
        self.assertFalse({s['act'] for s in core.answer('helmet', key, item).get('steps') or ()} & craftcore.TAKES)
        self.assertEqual(acts(self.counted()) & craftcore.TAKES, {'clear'})


class LinesNotBaseTest(CoreCase):
    """Поправка 8 ведущей (задание 16): «слабая база» — свойство базы, не строк. Этап, где у доспеха энергощит «решает по
    порядку» первым (как у героя 79-го): строка Сферы превращения, что заняла семейство сущности, делает синего слабее
    свежей базы, но базу слабой не делает — верная сущность к «лучше надетого» советуется."""
    stages = test_craftdesk.LIST_STAGES

    def test_a_line_that_took_the_essence_family_keeps_the_sure_step(self):
        # надетый держит столько же (меньше щита, но есть броня), и решает его холод
        self.wear(item_text('Нательные доспехи', 'Редкий', 'Проба', 'Ратное облачение', props=['Броня: 150', 'Энергетический щит: 165'],
                            mods=[mod_text(self.cat, m) for m in ('IncreasedLife5', 'ColdResist2')], ilvl=70))
        core = self.core()
        key = core.d.keys['body']
        w = core.white('Vile Robe', 72)
        own = core.essence('body', key, w)[0]
        self.assertEqual(own['essence'], 'Greater Essence of Enhancement')
        rec = next(r for r in core.pool(w, 'P') if r['id'] == 'LocalIncreasedEnergyShieldPercent1')
        blue = core.outcome(w, rec)
        x_sure, sure_steps = core.sure('body', key, blue)
        b = core.bar('body', key, blue)
        # строка заняла семейство сущности белой: у синего — другая, и после неё он слабее свежей базы после её пути
        self.assertNotEqual(core.essence('body', key, blue)[0]['essence'], own['essence'])
        self.assertIsNotNone(core.weak_of('body', key, x_sure, b))
        # а база та же, что падает сейчас, — не слабее; верная сущность даёт «лучше надетого»
        self.assertIsNone(core.base_weak('body', key, blue, x_sure, b))
        self.assertTrue(core.sure_up('body', key, blue, x_sure, sure_steps))
        worn = core.worn_of(key)
        self.assertEqual(core.versus('body', key, blue, worn), 'worse')
        a = core.d.answer('body', key, blue, 'worse')
        # задание 23: ответ «Улучшить» — мерой окна (keep_word), его словами
        self.assertEqual((str(a['answer']), str(a['why'])), ('Улучшить', 'сейчас хуже надетого · с сущностью — лучше'))
        self.assertEqual(core.answer('body', key, blue)['step']['act'], 'essence')
        self.assertFalse(core.sells('body', key, blue))



class RawStepTest(CoreCase):
    """Сборка 121 (решение ведущей 05.12, вариант «а»; интерфейс — третьей сессии): Core.steps(..., raw=True) — шаг синего
    в работе для модуля пути без отсева keep_aim: Сфера усиления — все строки целей свободной стороны; места нет —
    лучшая сущность без «выше планки» и sells; сущности нет — Сфера царей. Белый, жёлтый и синий не в работе — как без
    raw. Доспех учебного героя: белая база слота, синие с одной строкой и с двумя, жёлтые."""

    def found(self, core, slot='body'):
        """(место, планка — надетое как есть, белый, синие с одной строкой, синие с двумя, жёлтые)."""
        d = core.d
        key = d.keys[slot]
        base = d.slot_base(slot)['base']['name']
        white = d.white_of(base)
        page = craftplan.page_of(self.cat, d.game.base(base))
        blue = dict(white, rarity='magic')
        ones = {'P': [], 'S': []}
        for side in 'PS':
            pool = craftplan.pool(page, d.ilvl, side, frozenset(), 0)
            for m in pool[::max(1, len(pool) // 6)]:
                it = craftdesk.with_rec(self.cat, blue, m, None, low=True)
                if it is not None:
                    ones[side].append((m, it))
        twos = [it for _m, a in ones['P'][:3] for m, _b in ones['S'][:3]
                for it in [craftdesk.with_rec(self.cat, a, m, None, low=True)] if it is not None]
        rng, rares = random.Random(5), []
        for _i in range(3):
            cur = dict(white, rarity='rare')
            for _k in range(rng.randint(2, 4)):
                thing, pg, st = core.parts(cur)
                pool = [m for x in 'PS' if st['used'][x] < 3 for m in craftplan.pool(pg, core.ilvl_of(thing), x, st['taken'], 0)]
                nxt = craftdesk.with_rec(self.cat, cur, rng.choices(pool, weights=[z['w'] for z in pool])[0], None, low=True)
                cur = nxt or cur
            rares.append(cur)
        return key, d.worn[key]['item'], white, [it for s in 'PS' for _m, it in ones[s]], twos, rares

    def test_a_blue_in_work_takes_every_goal_line_of_a_free_side(self):
        """Синий с одной строкой: Сфера усиления на свободную сторону — цели все строки целей стороны (aim), без keep_aim и
        sells; шанс и ступень — та же формула; у той же ступени цели без raw — часть целей raw."""
        core = self.core()
        key, bar, _white, ones, _twos, _rares = self.found(core)
        acts = set()
        for it in ones:
            got = core.steps('body', key, it, bar, True, raw=True)
            with mock.patch.object(craftcore.Core, 'keep_aim', side_effect=AssertionError('keep_aim')), \
                    mock.patch.object(craftcore.Core, 'sells', side_effect=AssertionError('sells')):
                self.assertEqual(core.steps('body', key, it, bar, True, raw=True), got)
            plain = {s['side']: s for s in core.steps('body', key, it, bar, True) if s['act'] == 'augment'}
            for s in got:
                acts.add(s['act'])
                if s['act'] != 'augment':
                    continue
                self.assertEqual(s['aim'], core.aim('body', key, it, s['side'], bar, True, s['lvl']))
                thing, page, st = core.parts(it)
                ids = {rec['id'] for rec, _g in s['aim']}
                pool = craftplan.pool(page, core.ilvl_of(thing), s['side'], st['taken'], s['lvl'])
                self.assertAlmostEqual(s['p'], craftplan.chance(pool, lambda m: m['id'] in ids))
                p0 = plain.get(s['side'])
                if p0 is not None and p0['lvl'] == s['lvl']:
                    self.assertLessEqual({r['id'] for r, _g in p0['aim']}, ids)
        self.assertIn('augment', acts)

    def test_a_full_blue_takes_its_essence_or_the_regal_orb(self):
        """Синий с двумя строками (места нет): лучшая сущность (essence) — и тогда, когда после неё окно сказало бы
        «Продать» (без raw её нет); сущности нет — Сфера царей, когда у жёлтого после неё есть цель."""
        core = self.core()
        key, bar, _white, _ones, twos, _rares = self.found(core)
        self.assertTrue(twos)
        for it in twos:
            got = core.steps('body', key, it, bar, True, raw=True)
            ess = core.essence('body', key, it)
            if ess:
                self.assertEqual([(s['act'], s['rec']) for s in got], [('essence', ess[0])])
            else:
                self.assertIn([s['act'] for s in got], ([], ['regal']))
        with_ess = [it for it in twos if core.essence('body', key, it)]
        self.assertTrue(with_ess)
        with mock.patch.object(craftcore.Core, 'sells', lambda *a: True):
            for it in with_ess:
                self.assertEqual([s['act'] for s in core.steps('body', key, it, bar, True, raw=True)], ['essence'])
                self.assertNotIn('essence', [s['act'] for s in core.steps('body', key, it, bar, True)])
        with mock.patch.object(craftcore.Core, 'essence', lambda *a: None):
            got = [core.steps('body', key, it, bar, True, raw=True) for it in twos]
        self.assertTrue(any([s['act'] for s in g] == ['regal'] for g in got))

    def test_white_rare_and_blue_not_in_work_are_as_without_raw(self):
        """Белый и жёлтый (в работе и нет) и синий не в работе — raw ничего не меняет."""
        core = self.core()
        key, bar, white, ones, _twos, rares = self.found(core)
        for it in [white] + rares:
            for in_work in (True, False):
                self.assertEqual(core.steps('body', key, it, bar, in_work, raw=True), core.steps('body', key, it, bar, in_work))
        for it in ones[:4]:
            self.assertEqual(core.steps('body', key, it, bar, False, raw=True), core.steps('body', key, it, bar, False))



def jewel(mods, rarity='Редкий', ilvl=76):
    """Сапфир, как его пишет русский клиент (образцы автора, work/jewels/samples): строки — mod_text по свойствам игры."""
    return item_text('Самоцветы', rarity, 'Проба' if rarity == 'Редкий' else 'Сапфир', 'Сапфир' if rarity == 'Редкий' else None,
                     mods=mods, ilvl=ilvl)


class JewelTest(CoreCase):
    """Кусок 3 работы «Самоцветы»: самоцвет — тем же ядром и той же мерой, отличия — данными класса (страница весов
    Jewel_Сапфир). Слот «Самоцветы» в плане явный (слот гнёзд строит кусок 2); этап ищет и энергощит."""
    slots = test_craftdesk.SLOTS + [{'id': 'jewel', 'name': 'Самоцветы', 'classes': ['Jewel'], 'gear': 'Jewel'}]
    stages = [dict(test_craftdesk.STAGES[0], stats=test_craftdesk.STAGES[0]['stats'] + ['es'])]

    def worn_jewel(self, text):
        """Самоцвет «вставлен» — в памяти надетого (запомнить его — дело куска 2)."""
        item = self.item(text)
        with self.app.cond:
            self.app.run.worn['jewel/'] = {'at': 100.0, 'item': item}
            self.app._bump()
        return item

    def test_places_two_and_two(self):
        c = self.cat
        core = self.core()
        item = self.item(jewel([mod_text(c, 'JewelEnergyShield'), mod_text(c, 'JewelShockEffect'),
                                mod_text(c, 'JewelStunThresholdfromEnergyShield')]))
        places = core.places('jewel', 'jewel/', item, None)
        self.assertEqual([pl['state'] for pl in places['P']], ['line', 'line'])
        self.assertEqual([pl['state'] for pl in places['S']], ['line', 'free'])
        blue = self.item(jewel([mod_text(c, 'JewelShockEffect')], rarity='Волшебный'))
        p = core.parts(blue)
        self.assertEqual(craftplan.free_of(core.cat, p[1], 'magic', p[2]), {'P': 0, 'S': 1})

    def test_white_catch_names_the_junior_orbs(self):
        """Ступень у свойства одна — старшие сферы ничего не меняют, и шаг называет младшие (правило «младшая ступень, если
        результат тот же»), хотя герою падают и Совершенные; шанс — «оценка» (равные веса)."""
        a = self.core().answer('jewel', 'jewel/', self.item(jewel([], rarity='Обычный', ilvl=79)))
        s = a['step']
        self.assertEqual((s['act'], s['tool']), ('catch', ['Orb of Transmutation', 'Orb of Augmentation']))
        self.assertTrue(s.get('est'))
        self.assertNotIn('simpler', s)

    def test_cranium_draws_three_jewel_options(self):
        """Свободный префикс жёлтого: «Сохранившийся череп» (с 65-го уровня зоны; у героя — 72), варианты — очернённые
        свойства самоцвета (их энергощит — 5–10%); шанс — перебором троек вариантов (не той же формулой). У учебного
        героя нижний бросок 5% мера считает мелким (junk_low — правило 2 задания 16: шаг уходит Сфере возвышения), поэтому
        здесь отсев нижним броском выключен: проверяется набор и счёт шанса черепа."""
        c = self.cat
        item = self.worn_jewel(jewel([mod_text(c, 'JewelShockEffect'), mod_text(c, 'JewelStunThresholdfromEnergyShield'),
                                      mod_text(c, 'JewelAilmentThresholdfromEnergyShield')]))
        core = self.core()
        with mock.patch.object(craftcore.Core, 'junk_low', lambda *_a, **_k: False):
            a = core.answer('jewel', 'jewel/', item)
        bone = next(s for s in a['steps'] if s['act'] == 'bone')
        self.assertTrue(core.detail(dict(bone), 'jewel', 'jewel/', item).get('est'))
        self.assertEqual(bone['tool'][0], 'Preserved Cranium')
        self.assertEqual(bone['side'], 'P')
        p = core.parts(item)
        pool = craftplan.pool(p[1], 76, 'P', p[2]['taken'], 0, 'desecrated')
        aim = {rec['id'] for rec, _g in bone['aim']}
        self.assertTrue(aim and aim <= {m['id'] for m in pool})
        hit = total = 0
        for x in itertools.permutations(range(len(pool)), 3):
            total += 1
            hit += any(pool[i]['id'] in aim for i in x)
        self.assertAlmostEqual(bone['p'], hit / float(total), places=12)

    def test_emotion_replaces_a_mod_of_its_full_side(self):
        """Жидкая эмоция — только там, где правило известно: сторона её строки занята целиком — уходит одно из свойств
        стороны поровну; оба префикса — мусор, строка эмоции (энергощит) — нужна: верный шаг. Префикс энергощита уже
        стоит (группа занята) или на стороне эмоции свободное место — что будет, не известно: шага нет."""
        c = self.cat
        junk = [mod_text(c, 'JewelSpellDamage'), mod_text(c, 'JewelCurseArea')]
        item = self.worn_jewel(jewel(junk + [mod_text(c, 'JewelCastSpeed'), mod_text(c, 'JewelMinionResistances')]))
        self.assertIsNone(self.core().sure_emotion('jewel', 'jewel/', item))            # урон героя не посчитан: что она отнимет, не видно
        self.assertFalse([s for s in self.core().answer('jewel', 'jewel/', item).get('steps') or () if s['act'] == 'emotion'])
        core = self.counted()
        a = core.answer('jewel', 'jewel/', item)
        emo = [s for s in a['steps'] if s['act'] == 'emotion']
        self.assertEqual([s['tool'] for s in emo], [['Diluted Liquid Ire']])
        s = emo[0]
        self.assertTrue(s['sure'])
        self.assertEqual((s['p'], s['side'], s['rec']['id']), (1.0, 'P', 'JewelEnergyShield'))
        self.assertEqual(len(s['remove']), 2)
        self.assertFalse(s.get('est'))
        # исход — ремесленная строка нижним числом, свойств столько же
        new = s['new']
        self.assertEqual(sum(1 for m in new['mods'] if m.get('kind') == 'explicit'), 4)
        self.assertEqual([m.get('how') for m in new['mods'] if m.get('how')], ['crafted'])
        self.assertEqual(a['step']['act'], 'emotion')
        # энергощит уже на предмете — шага эмоции нет
        has = self.worn_jewel(jewel([mod_text(c, 'JewelEnergyShield'), mod_text(c, 'JewelCurseArea'),
                                     mod_text(c, 'JewelCastSpeed'), mod_text(c, 'JewelMinionResistances')]))
        self.assertFalse([s for s in (self.counted().answer('jewel', 'jewel/', has).get('steps') or ()) if s['act'] == 'emotion'])
        # свободный префикс — что уйдёт, не известно: шага эмоции нет (есть череп и Сфера возвышения)
        room = self.worn_jewel(jewel([mod_text(c, 'JewelCurseArea'), mod_text(c, 'JewelCastSpeed'),
                                      mod_text(c, 'JewelMinionResistances')]))
        steps = self.counted().answer('jewel', 'jewel/', room).get('steps') or ()
        self.assertFalse([s for s in steps if s['act'] == 'emotion'])
        self.assertTrue([s for s in steps if s['act'] in ('bone', 'exalt')])

    def test_emotion_names_what_goes_in_the_language_of_the_page(self):
        """Свойства, что снимет эмоция, — строками игры на языке страницы, без пределов броска: копия русского клиента, страница — и
        русская, и английская."""
        c, junk = self.cat, ('JewelSpellDamage', 'JewelCurseArea')
        item = self.worn_jewel(jewel([mod_text(c, x) for x in (*junk, 'JewelCastSpeed', 'JewelMinionResistances')]))

        def line(mod, lang):
            fam, tier = next((f, m) for f in c['mods'].values() for m in f['mods'] if m['id'] == mod)
            return itemstats.game_line(c, fam['lines'][0], sum(tier['vals'][0]) // 2, lang)
        for lang in ('ru', 'en'):
            steps = self.counted(lang=lang).answer('jewel', 'jewel/', item)['steps']
            self.assertEqual(sorted(next(s for s in steps if s['act'] == 'emotion')['remove']), sorted(line(x, lang) for x in junk), lang)

    def test_every_step_chance_is_an_estimate(self):
        """Фаза Б: веса страницы самоцвета — допущение «свойства вида равновероятны»: у каждого шага (кроме эмоции — у неё
        своя пометка: какая из строк встанет) пометка est, слово шанса — «оценка · N%»."""
        c = self.cat
        core = self.core()
        steps = []
        for item in (self.item(jewel([], rarity='Обычный', ilvl=79)),
                     self.item(jewel([mod_text(c, 'JewelShockEffect')], rarity='Волшебный', ilvl=79))):
            steps += core.steps('jewel', 'jewel/', item, core.bar('jewel', 'jewel/', item)['item'], True)
        self.assertTrue(steps)
        self.assertTrue(all(s.get('est') for s in steps if s['act'] != 'emotion'))
        s = next(s for s in steps if not s.get('sure'))
        self.assertTrue(str(craftdesk.Desk.luck_of(s, 0.25)).startswith('оценка · '))


class SplitTest(unittest.TestCase):
    """Раздача надёжных средств нуждам (Core.split): перебор отсекает ветви, что ответа не меняют, — ответ тот же, что у
    полного перебора всех раскладов, и из равных — тот же, первый. Без отсечения у героя, чьи доспехи и оружие все на
    страницах весов, это 11 средств на 4 нужды — два миллиона шагов и 4 с страницы «Крафт» (22.12.2026)."""
    NEEDS = ('res_fire', 'res_cold', 'res_lightning', 'res_chaos')

    class Fake:
        """Ядро, от которого раздаче нужны только итоги героя, порядок нужд и цена средства."""
        def __init__(self, tot, caps):
            self.d = self
            self.t = tot, caps

        def totals(self):
            return self.t

        def by_build(self, lacks):
            return [s for s in SplitTest.NEEDS if s in lacks]

        def price_d(self, r, sid):
            return r['opts'][sid]['cost']

    def sample(self, rnd, places):
        res = []
        for key in rnd.sample(('helmet/', 'body/', 'gloves/', 'belt/', 'ring1/', 'ring2/'), places):
            for kind in rnd.sample(('rune', 'swap', 'essence', 'new'), rnd.choice((1, 1, 2))):
                cost = round(rnd.random(), 2) if kind in ('swap', 'new') and rnd.random() < .8 else 0.0
                lost = {rnd.choice(self.NEEDS): rnd.choice((4, 9))} if kind in ('swap', 'new') and rnd.random() < .5 else {}
                own = {rnd.choice(self.NEEDS): (6, 10)} if kind == 'new' and rnd.random() < .5 else {}
                res.append({'kind': kind, 'key': key, 'orb': kind == 'rune' and rnd.random() < .5,
                            'opts': {s: {'gain': rnd.choice((4, 11, 11, 14, 14)), 'priced': cost > 0, 'cost': cost, 'loss': lost,
                                         'room': own} for s in rnd.sample(self.NEEDS, rnd.randint(1, 4))}})
        rnd.shuffle(res)            # новый предмет места бывает и далеко после руны на прежнем — так их и подаёт программа
        tot = {s: rnd.choice((0, 30, 74, 82)) for s in self.NEEDS}
        lacks = {s: rnd.choice((2, 5, 8, 14, 22, 28, 41, 75)) for s in rnd.sample(self.NEEDS, rnd.randint(1, 4))}
        return self.Fake(tot, {s: 75 for s in self.NEEDS}), res, lacks

    def every(self, core, res, lacks):
        """Полный перебор: каждому средству — нужда или никакой (None — последним), лучший ключ, из равных — первый."""
        tot, caps = core.totals()
        needs = core.by_build(lacks)
        best = None
        for pick in itertools.product(*[[s for s in needs if s in r['opts']] + [None] for r in res]):
            mine = [(r, s) for r, s in zip(res, pick) if s]
            fresh = {r['key'] for r, _s in mine if r['kind'] == 'new'}
            if any(r['kind'] != 'new' and r['key'] in fresh for r, _s in mine):
                continue            # новый предмет и средство на прежнем в том же месте вместе не живут
            by = {s: [r for r, x in mine if x == s] for s in needs}
            got = {s: sum(r['opts'][s]['gain'] for r in by[s]) for s in needs}
            shut = [s for s in needs if got[s] >= lacks[s]]
            left = [s for s in needs if s not in shut]
            if any(r['opts'][s]['priced'] for s in left for r in by[s]):
                continue            # средство с ценой — только закрытой нужде
            lost, own = {}, {}
            for r, s in mine:
                for x, v in r['opts'][s]['loss'].items():
                    lost[x] = lost.get(x, 0) + v
                for x, (lo, hi) in r['opts'][s]['room'].items():
                    own[x] = own.get(x, 0) + hi - lo
            if any(v > max(0, tot.get(x, 0) + got.get(x, 0) - caps[x]) + own.get(x, 0) for x, v in lost.items()):
                continue            # потерю другого стата с пределом покрывает только его запас и бросок своего свойства базы
            hole = lambda group, f: sum(f(r) for s in group for r in by[s])      # noqa: E731
            orb, sock, one = (lambda r: bool(r['orb'])), (lambda r: r['kind'] in ('rune', 'swap')), (lambda r: 1)
            key = (sum(lacks[s] for s in left), round(sum(r['opts'][s]['cost'] for r, s in mine), 3),
                   sum(r['opts'][s]['priced'] for r, s in mine), hole(shut, orb), hole(shut, sock), hole(shut, one),
                   sum(lacks[s] - got[s] for s in left), hole(left, orb), hole(left, sock), hole(left, one),
                   max([lacks[s] - got[s] for s in left] + [0]), sum(not by[s] for s in needs), len(fresh))
            if best is None or key < best[0]:
                best = key, {s: [i for i, x in enumerate(pick) if x == s] for s in needs}
        return best

    def test_the_answer_of_the_full_search(self):
        rnd = random.Random(41)
        closed = 0
        for _case in range(400):
            core, res, lacks = self.sample(rnd, rnd.randint(1, 4))
            key, pick = self.every(core, res, lacks)
            got, after, mine = craftcore.Core.split(core, res, lacks)
            self.assertEqual((got, tuple(mine)), (pick, key), (res, lacks))
            self.assertEqual(after, {s: lacks[s] - sum(res[i]['opts'][s]['gain'] for i in pick[s]) for s in pick})
            closed += any(v <= 0 for v in after.values())
        self.assertGreater(closed, 50)

    def test_what_equal_beginnings_differ_in(self):
        """Одинаково розданное начало бывает разным для продолжения: место занято (руна на прежнем кольце — нового кольца уже
        не надеть) или потеряно свойство, которое нечем покрыть. Такое начало другого не заменяет."""
        def one(kind, key, gains, cost=0.0, loss=None, room=None):
            return {'kind': kind, 'key': key, 'orb': False, 'opts': {
                s: {'gain': g, 'priced': cost > 0, 'cost': cost, 'loss': loss or {}, 'room': room or {}} for s, g in gains.items()}}
        core = self.Fake({'res_cold': 75}, dict.fromkeys(self.NEEDS, 75))
        rings = [one('rune', 'ring1/', {'res_fire': 14}), one('rune', 'helmet/', {'res_fire': 14}),
                 one('new', 'ring1/', {'res_lightning': 11}, .5)]
        got = craftcore.Core.split(core, rings, {'res_fire': 14, 'res_lightning': 11})[0]
        self.assertEqual(got, {'res_fire': [1], 'res_lightning': [2]})
        swaps = [one('swap', 'helmet/', {'res_fire': 14}, .5, loss={'res_cold': 9}), one('swap', 'body/', {'res_fire': 14}, .5),
                 one('new', 'belt/', {'res_lightning': 11}, .3, room={'res_cold': (0, 10)})]
        got = craftcore.Core.split(core, swaps, {'res_fire': 14, 'res_lightning': 40})[0]
        self.assertEqual(got, {'res_fire': [1], 'res_lightning': []})
        for res, lacks in ((rings, {'res_fire': 14, 'res_lightning': 11}), (swaps, {'res_fire': 14, 'res_lightning': 40})):
            mine = craftcore.Core.split(core, res, lacks)
            self.assertEqual((mine[0], tuple(mine[2])), self.every(core, res, lacks)[::-1])

    def test_a_full_set_of_gear_is_quick(self):
        """Средства настоящего героя (зона 33, все предметы): пять рун, сущности на три предмета, три новых — считаются за тысячи
        шагов, а не за миллионы; кончился предел шагов — ответ всё равно есть."""
        one = lambda kind, key, gain, cost=0.0, orb=False, only=self.NEEDS[:3]: {      # noqa: E731
            'kind': kind, 'key': key, 'orb': orb, 'opts': {s: {'gain': gain if s != 'res_chaos' else 4, 'priced': cost > 0, 'cost': cost,
                                                              'loss': {}, 'room': {}} for s in only}}
        res = [one('rune', k, 14, orb=True) for k in ('helmet/', 'body/', 'body/', 'gloves/', 'boots/')]
        res += [one('essence', 'helmet/', 11, only=self.NEEDS), one('essence', 'body/', 11), one('essence', 'amulet/', 11, only=self.NEEDS[1:])]
        res += [one('new', 'belt/', 11, .64, only=self.NEEDS[1:]), one('new', 'ring1/', 11, .51, only=self.NEEDS[1:]),
                one('new', 'ring2/', 11, .38, only=self.NEEDS[1:])]
        core = self.Fake(dict.fromkeys(self.NEEDS, 0), dict.fromkeys(self.NEEDS, 75))
        lacks = {'res_fire': 8, 'res_cold': 49, 'res_lightning': 57, 'res_chaos': 75}
        with mock.patch.object(craftcore, 'NODES', 40000):
            within = craftcore.Core.split(core, res, lacks)
        full = craftcore.Core.split(core, res, lacks)
        self.assertEqual(within, full)          # хватило 40 тысяч шагов
        with mock.patch.object(craftcore, 'NODES', 1):
            got, after, key = craftcore.Core.split(core, res, lacks)
        self.assertGreaterEqual(tuple(key), tuple(full[2]))
        self.assertEqual(sorted(got), sorted(lacks))


if __name__ == '__main__':
    unittest.main()
