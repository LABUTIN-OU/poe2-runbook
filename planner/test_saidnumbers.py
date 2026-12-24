# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Числа свойств — как их пишет игра: похищение 5%, а не 500 сотых процента; регенерация 2.1 в секунду, а не 126 в
минуту; «-0.3 секунды к задержке перезарядки щита», а не 300 миллисекунд. Каталог держит число СТРОКИ (catalog/build.py,
said_numbers), и всякий, кто его читает, — «Крафт», сравнение вещей, «Возможные свойства», дерево героя — меряет и пишет им
же, ничего не пересчитывая. Нашлось 22.12.2026: кольцо с похищением маны «при равенстве» — «или от 500% физического урона
от атак похищается в виде маны», а число с настоящей вещи (5.4%) мерилось против 890.
Запуск: python -m unittest planner.test_saidnumbers"""
import os
import re
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gamedata  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import pinned  # noqa: E402
import test_craftdesk  # noqa: E402

MANA = 'base_mana_leech_from_physical_attack_damage_permyriad'
LIFE = 'base_life_leech_from_physical_attack_damage_permyriad'
REGEN = 'base_life_regeneration_rate_per_minute'
SHIELD = 'energy_shield_recharge_starts_X_ms_sooner'
# Свойство игры -> [от, до] его пересчитываемого стата, как их пишет строка игры («(5—5.9)% …»: тексты poe2db и описаний
# игры). Строки задания 22.12.2026 — четырнадцать статов, шестнадцать семейств — и две, что нашлись рядом (перекат, флакон).
OLD = {
    'LifeLeech2': [6, 6.9], 'LifeLeech3': [7, 7.9], 'LifeLeech4': [8, 8.9], 'LifeLeech5': [9, 9.9],
    'LifeLeechLocal2': [6, 6.9], 'LifeLeechLocal5': [9, 9.9],
    'DecayInfluenceSlowerLeech1': [8, 12], 'DecayInfluenceFasterLeech1': [8, 12],
    'ManaLeech2': [5, 5.9], 'ManaLeech3': [6, 6.9], 'ManaLeech4': [7, 7.9], 'ManaLeech5': [8, 8.9],
    'ManaLeechLocal2': [5, 5.9], 'ManaLeechLocal5': [8, 8.9],
    'LifeRegeneration1': [1, 2], 'LifeRegeneration2': [2.1, 3], 'LifeRegeneration7': [13.1, 18],
    'LifeRegeneration11____': [33.1, 36], 'NearbyAlliesLifeRegeneration10': [29.1, 33],
    'BerserkInfluenceRageLossDelay1': [1, 2], 'BerserkInfluenceRageLossDelay2': [3, 5],
    'TimeInfluenceDodgeRoll1': [0.3, 0.4],
}
# только в данных 1.0: заряды флаконов на поясе и у самого флакона, монеты Просперо
NEW = dict(OLD, **{
    'BeltFlaskChargeGeneration1': [0.3, 0.35], 'BeltFlaskChargeGeneration5': [0.57, 0.62],
    'FlaskFillChargesPerMinute3': [0.25, 0.25],
    # 1.0.1 подняла числа монет: было 1.5–3, 5–7.5 и 0.3
    'AssassinCoinWeaponMasteryDetermination2': [1, 1], 'AssassinCoinSundertheFlesh1': [2.5, 3.5],
    'AssassinCoinVitalitySiphon1': [7, 8], 'AssassinCoinNavirasOasis1': [1, 1],
    'AssassinCoinTheFourthTeachingBaseRechargeTime1': [0.3, 0.3],
    # 30 в минуту — 0.5 в секунду (обработчик per_minute_to_per_second); до 1.0.1 — 20 в минуту, «0.3%»
    'AssassinCoinSoullessFormManaRecoveryBasedOnLife1': [0.5, 0.5],
})


def worlds():
    """[(имя, каталог)] — данные текущей версии игры и закреплённой за проверками 0.5.5.10; чего нет на диске — нет."""
    out = [(getattr(pinned, 'VERSION', 'прежний'), pinned.catalog())] if pinned.ready() else []
    now = gamedata.load(Path(HERE).parent / 'catalog' / 'data')
    return out + ([(now.get('version') or 'текущий', now)] if now and now.get('version') != pinned.VERSION else [])


def new_world(cat):
    return any('AssassinCoinNavirasOasis1' == m['id'] for f in cat['mods'].values() for m in f['mods'])


class CatalogueTest(unittest.TestCase):
    """Каталог, каким его читает программа: число ступени — число строки игры."""

    def setUp(self):
        self.worlds = worlds()
        if not self.worlds:
            self.skipTest('каталог данных игры не собран')

    def test_the_numbers_of_the_game_lines(self):
        for name, cat in self.worlds:
            units = cat['stats']['units']
            want = NEW if new_world(cat) else OLD
            got = {m['id']: v for f in cat['mods'].values() for m in f['mods'] if m['id'] in want
                   for s, v in zip(f['stats'], m['vals']) if s in units}
            self.assertEqual(got, want, name)

    def test_craft_pages_say_the_same_numbers(self):
        """Запись страницы весов и ступень семейства — одно свойство игры: число у них одно (ступень страницы узнаётся по
        нему: craftplan._tier, порог «от N» берётся из него)."""
        for name, cat in self.worlds:
            units = cat['stats']['units']
            tiers = {m['id']: dict(zip(f['stats'], m['vals'])) for f in cat['mods'].values() for m in f['mods']}
            seen = 0
            for page in cat['craft']['pages'].values():
                for rows in page.values():
                    for r in rows if isinstance(rows, list) else ():
                        for sid, lo, hi in (r.get('st') or ()) if isinstance(r, dict) else ():
                            if sid in units and sid in (tiers.get(r['id']) or {}):
                                seen += 1
                                self.assertEqual([lo, hi], tiers[r['id']][sid], (name, r['id']))
            self.assertGreater(seen, 100, name)

    def test_rolls_are_the_numbers_the_game_rolls(self):
        """Бросает игра целое своих единиц: «5–5.9%» — 91 число с шагом 0.01, «2.1–3 в секунду» — 55 бросков, хоть разных
        чисел в строке десять; строка без пересчёта — целые, как и были."""
        for name, cat in self.worlds:
            leech = gamedata.rolls(cat, MANA, 5, 5.9)
            self.assertEqual((len(leech), leech[0], leech[1], leech[45], leech[-1]), (91, 5, 5.01, 5.45, 5.9), name)
            regen = gamedata.rolls(cat, REGEN, 2.1, 3)
            self.assertEqual((len(regen), sorted(set(regen))), (55, [2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 3]), name)
            self.assertEqual(list(gamedata.rolls(cat, 'base_maximum_life', 10, 14)), [10, 11, 12, 13, 14], name)
            self.assertEqual(list(gamedata.rolls(cat, 'base_maximum_life', -3, -1)), [-3, -2, -1], name)
            self.assertEqual(list(gamedata.rolls(cat, MANA, 5, 5)), [5], name)
        # каталог без единиц (собран прежней программой) — целые
        self.assertEqual(list(gamedata.rolls({}, MANA, 2, 4)), [2, 3, 4])


class ItemLineTest(unittest.TestCase):
    """Копия вещи: число и знак строки — число и знак каталога."""

    def setUp(self):
        self.worlds = worlds()
        if not self.worlds:
            self.skipTest('каталог данных игры не собран')

    def read(self, cat, key, lang, n, spell=0, fam=None):
        """Сумма свойства-стата строки key на вещи, где эта строка написана на языке lang с числом n."""
        sid = next(i for i, k in gamedata.prop_ids(cat).items() if k == key)
        full, problems = gamedata.with_stats(cat, [], [sid])
        self.assertEqual(problems, [])
        text = cat['lang'][lang]['stats'][key][spell].replace('#', '%g' % n, 1)
        line = itemcopy.stat_line(text)
        item = {'lang': lang, 'rarity': 'rare', 'cls_id': 'Ring', 'plain': [],
                'mods': [{'kind': 'explicit', 'gen': 'suffix', 'fam': fam, 'lines': [text], 'shapes': [line['shape']],
                          'values': [line['values']]}]}
        return text, itemstats.passport(full, item)['stats'].get(sid)

    def test_every_converted_line_reads_as_the_catalogue_says(self):
        """Каждая строка каталога, чьё число игра пересчитывает, на русском и английском клиенте: сколько написано на вещи,
        столько и в паспорте, и знак — тот же, что у ступени."""
        for name, cat in self.worlds:
            units, seen, props = cat['stats']['units'], set(), set(gamedata.prop_ids(cat).values())
            for fam_key, fam in cat['mods'].items():
                for key in fam.get('lines') or ():
                    # строка самого флакона — не свойство героя: её число читает flasks.numbers (test_flasks)
                    if key not in units or key in seen or key not in props:
                        continue
                    seen.add(key)
                    top = fam['mods'][-1]['vals'][fam['stats'].index(key)][1]
                    for lang in ('ru', 'en'):
                        text, got = self.read(cat, key, lang, top, fam=fam_key)
                        self.assertEqual(got, top, (name, lang, text))
            self.assertTrue({MANA, LIFE, REGEN} <= seen, name)
            if new_world(cat):
                self.assertIn(SHIELD, seen)

    def test_a_minus_of_the_games_own_words(self):
        """«-0.3 секунд к задержке перезарядки энергетического щита» — минус стоит в самой фразе игры: число стата («раньше на
        столько») — 0.3, и больше — лучше. Минус числа — по-прежнему минус: «-10% к сопротивлению огню» — это −10."""
        cat = self.worlds[-1][1]
        if not new_world(cat):
            self.skipTest(pinned.NEW_WORLD)
        for lang in ('ru', 'en'):
            text, got = self.read(cat, SHIELD, lang, 0.3, spell=-1)
            self.assertTrue(text.startswith('-0.3'), text)
            self.assertEqual(got, 0.3, text)
        fire = itemcopy.stat_line('-10% к сопротивлению огню')
        self.assertEqual((fire['shape'], fire['values']), ('-#% к сопротивлению огню', [10]))
        item = {'lang': 'ru', 'rarity': 'rare', 'cls_id': 'Ring', 'mods': [], 'plain': [dict(fire, text='-10% к сопротивлению огню')]}
        self.assertEqual(itemstats.passport(cat, item)['stats'].get('res_fire'), -10)

    def test_sign_of_a_spelling(self):
        """Знак строки — по её же написаниям: своё «снижение» (less) — минус; минус в тексте переворачивает знак, если это
        минус числа, и не трогает, если он — часть слов игры."""
        cat = {'lang': {'xx': {
            'stats': {'plain': ['+#% к огню'], 'both': ['#% скорости', '#% снижение скорости'], 'words': ['-# с к задержке'],
                      'less_first': ['-#% маны', '#% маны'], 'only_less': ['-#% запаса']},
            'less': {'both': ['#% снижение скорости'], 'less_first': ['-#% маны'], 'only_less': ['-#% запаса']}}}}
        idx = itemstats.line_index(cat, 'xx')

        def sign(shape):
            s = idx[itemstats.norm(shape)][0][1]
            return -s if itemstats.RE_MINUS.match(shape) else s
        self.assertEqual({x: sign(x) for x in ('+#% к огню', '-#% к огню', '#% скорости', '#% снижение скорости', '-# с к задержке',
                                               '#% маны', '-#% маны', '-#% запаса')},
                         {'+#% к огню': 1, '-#% к огню': -1, '#% скорости': 1, '#% снижение скорости': -1, '-# с к задержке': 1,
                          '#% маны': 1, '-#% маны': -1, '-#% запаса': -1})


class RingCase:
    """Кольцо с похищением маны «при равенстве» — тот же случай, каким ошибку нашли (план Убийцы, 22.12.2026)."""
    slots = test_craftdesk.RINGS
    stages = [dict(test_craftdesk.STAGES[0], slotStats={
        s: {'order': ['res_fire'], 'sum': ['res_cold'], 'tie': [MANA]} for s in ('ring', 'ring2')})]

    def ring(self, *mods, base='Кольцо с сапфиром', own='+25(20-30)% к сопротивлению холоду', name='Проба'):
        return test_craftdesk.ring_text(base, own, 'Редкий', mods=mods, name=name)

    def test_the_craft_page_says_five_percent(self):
        """Крафт: порог строки — число, какое пишет игра, — «от 5%», а не «от 500%»."""
        c = self.cat
        self.wear(self.ring(test_craftdesk.mod_text(c, 'FireResist6'), test_craftdesk.mod_text(c, 'IncreasedLife3')))
        d = self.served()
        key = d.keys['ring']
        used = d.world_item(key, d.worn[key]['item'])
        s = d.after_core().answer('ring', key, used)['step']
        rows = [test_craftdesk.words(x['text']) for x in d.said_lines(d.stat_lines(s, 'ring', key, used, d.after_core()))]
        self.assertIn('или от 5% физического урона от атак похищается в виде маны', rows)
        self.assertFalse([x for x in rows if re.search(r'\d{3}', x)], rows)

    def test_the_item_is_measured_against_the_tiers(self):
        """Сравнение с надетым: 6.9% с вещи — это лучшая ступень кольца на картах, целый аффикс (d — 1), а не сотая его
        часть; числа строки — как на вещи."""
        c = self.cat
        rest = [test_craftdesk.mod_text(c, 'FireResist6'), test_craftdesk.mod_text(c, 'IncreasedLife3')]
        self.wear(self.ring(*rest, name='Старое'), 'ring')
        leech = '{ Суффикс "Проба" (Уровень: 1) }\n6.9(6-6.9)% физического урона от атак похищается в виде маны'
        self.assertTrue(self.app.take_copy(self.ring(*rest, leech, name='Новое'), ts=200.0))
        row = next(r for r in self.app.view()['copy']['rows'] if r['slot'] == 'ring')
        line = next(x for x in row['st']['lines'] if x['id'] == MANA)
        self.assertEqual((line['now'], line['new'], line['d'], line['minor']), (0, 6.9, 1.0, False))


class RingTest(RingCase, test_craftdesk.DeskCase):
    pass


class RingNewTest(RingCase, test_craftdesk.NewDeskCase):
    pass


if __name__ == '__main__':
    unittest.main()
