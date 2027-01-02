# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Усиление свойств самого предмета (modeffect): «Густая жидкая свирепость» на самоцвете и качество катализатора на бижутерии.
Числа копии — те, что получает герой, какой бы копией и на каком бы языке клиента их ни дали.

Запуск: python -m unittest planner.test_modeffect"""
import copy
import json
import os
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import basepick  # noqa: E402
import craftcore  # noqa: E402
import craftdesk  # noqa: E402
import craftpath  # noqa: E402
import craftplan  # noqa: E402
import gamedata  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import itemtext  # noqa: E402
import modeffect  # noqa: E402
import test_craftcore  # noqa: E402
import test_craftdesk  # noqa: E402
import test_heropool  # noqa: E402

CATALOG = Path(__file__).resolve().parent.parent / 'catalog' / 'data'
PREFIX = 'local_non_unique_item_explicit_prefix_mod_magnitudes_+%'
SUFFIX = 'local_non_unique_item_explicit_suffix_mod_magnitudes_+%'
# пометка усиления в заголовке свойства у каждого клиента (строка игры AlternateQualityModIncreaseText, таблицы 1.0.1.2.2)
MARK = {'de': ' — {0}% erhöht', 'en': ' — {0}% Increased', 'es': ' — Aumentado un {0}%', 'fr': ' — Augmentation : {0}%',
        'ja': '- {0}%増加', 'ko': ' — {0}% 증가', 'pt': ' — {0}% Aumentada', 'ru': ' — {0}% увеличение', 'th': ' — เพิ่มขึ้น {0}%',
        'tr': ' — %{0} Artırılmış', 'zh-Hant': ' — 增加 {0}%'}


class ClientTest(unittest.TestCase):
    """Самоцвет подробной и простой копией — словами каждого клиента."""

    @classmethod
    def setUpClass(cls):
        if not (CATALOG / 'current.txt').is_file():
            raise unittest.SkipTest('каталог данных игры не собран')
        cls.cat = gamedata.load(CATALOG)
        itemcopy.use_catalog(cls.cat)

    def copy(self, base, mods, lang='ru', rarity='rare', tags=True):
        """Подробная копия предмета на базе base. mods — [(сторона, {ключ строки: (бросок, от, до)}, процент заголовка, чем дано)]."""
        say, rows = itemtext.Client(self.cat, lang), []
        for gen, said, up, how in mods:
            head = say.say[gen].replace('{0}', 'Zz')
            if how != 'crafted':
                head += ' %s — Zz' % say.say['tier'].replace('{0}', '1') if tags else ''
            head = say.say[how].replace('{0}', head) if how else head
            rows += ['{ %s%s }' % (head, MARK[lang].replace('{0}', '%g' % up) if up else '')]
            for key, roll in said.items():
                show = lambda *_a, r=roll: '%g(%g-%g)' % r      # noqa: E731
                rows += itemstats.write_line(self.cat, key, [roll[1:]], lang, own=True, say=show)[0].split('\n')
        return say.text(basepick.named(self.cat, base), rarity, None, [rows])

    def read(self, text):
        item = itemcopy.parse(text)
        self.assertIsNotNone(item, text)
        itemcopy.identify(self.cat, item)
        return item

    def said(self, item):
        return [[v for vs in m['values'] for v in vs] for m in item['mods']]

    SAPPHIRE = [('prefix', {'maximum_energy_shield_+%': (18, 10, 20)}, 73, None),
                ('suffix', {'base_critical_strike_multiplier_+': (12, 10, 20)}, 0, None),
                ('suffix', {PREFIX: (60, 40, 60)}, 0, 'crafted')]

    def test_every_client_says_what_the_hero_gets(self):
        """Подробная копия пишет бросок, а сумму процентов — в заголовке: 18 при 73% (60% свирепости и 13% качества) — это 31, как
        на самоцвете с лестницы. Простая копия пишет 31 сразу. Свойство другой стороны — как брошено; второй разбор той же
        записи ничего не меняет."""
        self.assertLessEqual(set(self.cat['lang']), set(MARK))
        for lang in self.cat['lang']:
            with self.subTest(lang=lang):
                text = self.copy('Sapphire', self.SAPPHIRE, lang)
                item = self.read(text)
                self.assertEqual(self.said(item), [[31.0], [12.0], [60.0]])
                es = item['mods'][0]
                self.assertEqual((es['up'], es['raw'], es['ranges']), (73.0, [[18.0]], [[(10.0, 20.0)]]))
                self.assertIn('31', es['lines'][0])
                self.assertEqual(item['mods'][2]['lifts'], ['prefix', 60.0])
                self.assertTrue(all('up' not in m for m in item['mods'][1:]))
                self.assertEqual(es['tags'], ['Zz'])                      # пометка усиления — не метка свойства
                was = copy.deepcopy(item)
                itemcopy.identify(self.cat, item)
                self.assertEqual(item, was)
                back = json.loads(json.dumps(item))                     # запись надетого после файла — та же
                itemcopy.identify(self.cat, back)
                self.assertEqual(json.dumps(back, sort_keys=True), json.dumps(was, sort_keys=True))
                plain = self.read(itemtext.short(text))
                self.assertTrue(itemcopy.short(plain))
                self.assertEqual(self.said(plain), self.said(item))
                self.assertEqual(itemstats.passport(self.cat, plain)['stats'], itemstats.passport(self.cat, item)['stats'])

    def test_real_ladder_jewels(self):
        """Самоцветы пяти героев лестницы целиком: бросок внутри своих пределов, усиленный на сумму процентов, — ровно то число, что
        показывает игра. Усилены и расколотые, и очернённые свойства, обе строки одного свойства; другая сторона — как брошена."""
        shield, rage = 'maximum_energy_shield_+%', 'maximum_rage'
        aura, zone, totem, crit = 'aura_effect_+%', 'presence_area_+%', 'totem_damage_+%', 'base_critical_strike_multiplier_+'
        for base, line, mods, shown in (
                ('Sapphire', 60, [('prefix', {shield: (18, 10, 20)}, 73, None),            # 60% строки и 13% катализатора
                                  ('prefix', {shield: (10, 5, 10), totem: (4, 4, 8)}, 73, 'desecrated'),
                                  ('suffix', {crit: (12, 10, 20)}, 0, None)], [[31], [17, 6], [12]]),
                ('Ruby', 51, [('prefix', {rage: (2, 1, 2)}, 51, 'fractured'),
                              ('prefix', {aura: (4, 2, 4), zone: (14, 8, 15)}, 51, 'desecrated')], [[3], [6, 21]]),
                ('Ruby', 56, [('prefix', {rage: (2, 1, 2)}, 56, 'fractured'),
                              ('prefix', {aura: (4, 2, 4), zone: (10, 8, 15)}, 56, 'desecrated')], [[3], [6, 15]]),
                ('Emerald', 56, [('prefix', {'ailment_effect_+%': (10, 8, 12)}, 56, None),
                                 ('prefix', {'shock_effect_+%': (10, 10, 15)}, 56, None),
                                 ('suffix', {crit: (16, 10, 20)}, 0, None)], [[15], [15], [16]])):
            for told in (True, False):          # процент в заголовках и без него
                rows = [m if told else (*m[:2], 0, m[3]) for m in mods] + [('suffix', {PREFIX: (line, 40, 60)}, 0, 'crafted')]
                if not told and any(m[2] not in (0, line) for m in mods):
                    continue                    # часть процента дал катализатор: без заголовка о нём не узнать
                with self.subTest(base=base, line=line, told=told):
                    item = self.read(self.copy(base, rows, 'en'))
                    self.assertEqual(self.said(item), [*shown, [line]])
                    self.assertEqual(self.said(self.read(itemtext.short(self.copy(base, rows, 'en'))))[-1], [line])

    def test_percent_of_the_line_when_the_header_is_silent(self):
        """Заголовок без процента (запись, сделанная прежней программой): процент — у самой усиливающей строки. Числа вне
        пределов броска уже усилены: их не трогают."""
        rows = [(*r[:2], 0, r[3]) for r in self.SAPPHIRE]
        item = self.read(self.copy('Sapphire', rows))
        self.assertEqual(self.said(item), [[28.0], [12.0], [60.0]])          # 18 × 1,6
        done = [('prefix', {'maximum_energy_shield_+%': (28, 10, 20)}, 0, None), *rows[1:]]
        self.assertEqual(self.said(self.read(self.copy('Sapphire', done)))[0], [28.0])
        # пределов броска в копии нет вовсе (предмет со страницы героя, собранный в копию): числа — какие получает герой
        bare = re.sub(r'\([\d.]+-[\d.]+\)', '', self.copy('Sapphire', rows))
        self.assertEqual(self.said(self.read(bare)), [[18.0], [12.0], [60.0]])

    def test_plain_copy_is_never_raised_twice(self):
        """Простая копия (Ctrl+C) пишет усиленные числа и усиливающую строку без сторон: её числа — как есть."""
        item = self.read(itemtext.short(self.copy('Sapphire', self.SAPPHIRE)))
        self.assertEqual(self.said(item), [[31.0], [12.0], [60.0]])
        self.assertFalse([m for m in item['mods'] if 'up' in m or 'raw' in m])

    def test_what_the_game_never_raises(self):
        """Радиус утерянного самоцвета и эффект его узлов игра не усиливает (Stats.IsScalable), и строку с пометкой
        «Неизменяемое значение» — тоже."""
        rows = [('prefix', {'local_jewel_notable_passive_in_radius_effect_+%': (20, 15, 25)}, 50, None),
                ('suffix', {PREFIX: (50, 40, 60)}, 0, 'crafted')]
        text = self.copy('Time-Lost Sapphire', rows)
        self.assertEqual(self.said(self.read(text)), [[20.0], [50.0]])
        spec = itemcopy.copy_lang(text.split('\n')[0])
        lines = self.copy('Sapphire', self.SAPPHIRE).split('\n')
        at = next(i for i, ln in enumerate(lines) if ln.startswith('18('))
        lines[at] += spec.unscalable
        self.assertEqual(self.said(self.read('\n'.join(lines)))[0], [18.0])

    def test_ring_with_a_catalyst(self):
        """Качество катализатора: кольцо, скопированное подробно, несёт усиленные числа — те же, что его простая копия."""
        rows = [('prefix', {'base_maximum_life': (95, 85, 99)}, 20, None), ('suffix', {'base_fire_damage_resistance_%': (40, 36, 40)}, 0, None)]
        text = self.copy('Sapphire Ring', rows)
        item = self.read(text)
        self.assertEqual(self.said(item)[-2:], [[114.0], [40.0]])
        plain = self.read(itemtext.short(text))
        self.assertEqual(self.said(plain)[-2:], [[114.0], [40.0]])
        self.assertTrue(itemcopy.same_item(item, plain))
        # запись, сделанная до того, как программа читала усиление: новая копия узнаёт в ней тот же предмет
        old = self.read(self.copy('Sapphire Ring', [(*r[:2], 0, r[3]) for r in rows]))
        self.assertEqual(self.said(old)[-2:], [[95.0], [40.0]])
        self.assertTrue(itemcopy.same_item(old, item))
        other = self.read(self.copy('Sapphire Ring', [('prefix', {'base_maximum_life': (94, 85, 99)}, 20, None), rows[1]]))
        self.assertFalse(itemcopy.same_item(old, other))

    def test_half_numbers_round_in_the_unit_of_the_game(self):
        """Дробь отброшена у числа игры, а не у числа строки: «0,5% … в секунду» игра держит в шестидесятых."""
        gid = 'life_leech_from_physical_attack_damage_permyriad'
        unit = (self.cat['stats']['units'].get(gid) or [1])[0]
        got = itemstats.share_line(self.cat, gid, 1.5, 1.5)
        self.assertEqual(got, itemstats._number(int(1.5 * unit * 1.5 + 1e-6) / unit))


class StepTest(test_craftcore.CoreCase):
    """Эмоция «Густая жидкая свирепость» — исходы шага и цена строк на герое проверок «Крафта»."""
    slots = test_craftcore.JewelTest.slots
    stages = test_craftcore.JewelTest.stages
    worn_jewel = test_craftcore.JewelTest.worn_jewel

    def jewel_of(self, *mods, **kw):
        return self.item(test_craftcore.jewel([test_craftdesk.mod_text(self.cat, x) for x in mods], **kw))

    def rec(self, base, rid):
        page = craftplan.page_of(self.cat, craftplan.base_named(self.cat, base))
        return next(r for r in page['crafted'] if r['id'] == rid)

    def of(self, item, gen):
        return [v for m in item['mods'] if m.get('gen') == gen and 'lifts' not in m for vs in m['values'] for v in vs]

    def test_line_that_comes_and_goes_changes_the_other_side(self):
        """Усиливающая строка пришла — свойства её стороны выросли, ушла — снова броски; обычная строка на усиленную сторону
        ложится усиленной. Порядок шагов чисел не меняет."""
        cat = self.app.catalog
        item = self.jewel_of('JewelEnergyShield', 'JewelShockEffect', 'JewelStunThresholdfromEnergyShield')
        base = self.of(item, 'prefix'), self.of(item, 'suffix')
        rec = self.rec('Sapphire', 'CraftedJewelPrefixEffect')
        grown = craftdesk.with_rec(cat, item, rec, 'crafted', low=True)
        self.assertEqual(self.of(grown, 'prefix'), [float(int(v * 1.4)) for v in base[0]])
        self.assertEqual(self.of(grown, 'suffix'), base[1])
        gone = craftdesk.without(cat, grown, len(grown['mods']) - 1)
        self.assertEqual((self.of(gone, 'prefix'), self.of(gone, 'suffix')), base)
        self.assertEqual([m['lines'] for m in gone['mods']],
                         [[itemcopy.bare_line(x) for x in m['lines']] if m['gen'] == 'prefix' else m['lines'] for m in item['mods']])
        # сначала усиление, потом строка — и наоборот: одно и то же
        less = craftdesk.without(cat, item, 0)
        lost = item['mods'][0]
        late = craftdesk.with_rec(cat, craftdesk.with_rec(cat, less, rec, 'crafted', low=True), self.rec_of(lost), low=True)
        early = craftdesk.with_rec(cat, craftdesk.with_rec(cat, less, self.rec_of(lost), low=True), rec, 'crafted', low=True)
        self.assertEqual(sorted(self.of(late, 'prefix')), sorted(self.of(early, 'prefix')))

    def rec_of(self, m):
        page = craftplan.page_of(self.cat, craftplan.base_named(self.cat, 'Sapphire'))
        lines = self.cat['mods'][m['fam']]['mods']
        return next(r for r in page['normal'] if r['id'] in {x['id'] for x in lines})

    def test_counting_core_builds_the_same_item(self):
        """Предметы, что собирает счёт (Core.put, off, turn), — с теми же числами, что у отдельной сборки."""
        core = self.core()
        item = self.worn_jewel(test_craftcore.jewel([test_craftdesk.mod_text(self.cat, x) for x in (
            'JewelEnergyShield', 'JewelShockEffect', 'JewelStunThresholdfromEnergyShield', 'JewelAilmentThresholdfromEnergyShield')]))
        rec = self.rec('Sapphire', 'CraftedJewelPrefixEffect')
        put = core.put(item, rec, 'crafted', low=True)
        one = craftdesk.with_rec(self.app.catalog, item, rec, 'crafted', low=True)
        self.assertEqual([m['values'] for m in put['mods']], [m['values'] for m in one['mods']])
        self.assertEqual([m['lines'] for m in put['mods']], [m['lines'] for m in one['mods']])
        self.assertIs(put['mods'][0], core.put(item, rec, 'crafted', low=True)['mods'][0])
        off = core.off(put, len(put['mods']) - 1)
        self.assertEqual([m['values'] for m in off['mods']], [m['values'] for m in item['mods']])

    def test_ferocity_is_a_sure_step_only_where_every_outcome_wins(self):
        """Два сильных префикса и два лишних суффикса: что бы ни ушло, префиксы усилены или остаётся прежнее. Верный шаг — когда каждый из
        четырёх исходов лучше самоцвета; исход, где ушёл нужный префикс, хуже — шага нет."""
        core = self.core()
        item = self.worn_jewel(test_craftcore.jewel([test_craftdesk.mod_text(self.cat, x) for x in (
            'JewelEnergyShield', 'JewelShockEffect', 'JewelCastSpeed', 'JewelMinionResistances')]))
        page, st = core.parts(item)[1:]
        lines = core.emotions_of(page, st)['Potent Liquid Ferocity']
        outs = core.emotion_outcomes(item, page, st, lines)
        self.assertEqual(len(outs), 4)
        self.assertAlmostEqual(sum(o[0] for o in outs), 1.0)
        for _p, rec, i, new in outs:
            side = modeffect.lift_of(rec)
            self.assertEqual(sum(1 for m in new['mods'] if m.get('up')), len(self.of(new, side)))
            self.assertEqual(len([m for m in new['mods'] if 'lifts' in m]), 1)
        steps = core._emotion_steps('jewel', 'jewel/', item, *core.parts(item), item, True)
        win = [core.clearly('jewel', 'jewel/', o[3], item) for o in outs]
        self.assertEqual('Potent Liquid Ferocity' in [s['tool'][0] for s in steps], all(win))


class WindowTest(test_heropool.AppCase):
    """Окно F2 о самоцвете с «Густой жидкой свирепостью»: герой получает усиленные числа, а строка эмоции — не «не в счёт»."""
    SOCKET = test_heropool.JewelAnswerTest.SOCKET
    copy_of = ClientTest.copy

    def ask(self, text):
        self.at = getattr(self, 'at', 300.0) + 50
        self.assertTrue(self.app.take_copy(text, ts=self.at))
        for _again in range(5):         # крафт окно досчитывает следующим состоянием
            row = next(r for r in self.app.view()['copy']['rows'] if r['jewel']['node'] == self.SOCKET)
            if row['answer'] is not None:
                break
        return row

    def test_the_hero_gets_the_strengthened_number(self):
        """12% с усилением на 60% — это 19%: тот же ответ и тот же энергощит, что у самоцвета с 19%. Ни строка усиления, ни «+1 префикс» не
        названы «не в счёт»."""
        self.take(self.SOCKET)
        es = lambda *roll: ('prefix', {'maximum_energy_shield_+%': roll}, None)        # noqa: E731
        plain = self.copy_of('Sapphire', [(*es(19, 10, 20)[:2], 0, None)])
        ferocity = self.copy_of('Sapphire', [(*es(12, 10, 20)[:2], 60, None), ('suffix', {PREFIX: (60, 40, 60)}, 0, 'crafted')])
        got = []
        for text in (plain, ferocity):
            row = self.ask(text)
            self.assertEqual(row['answer']['offs'], [])
            self.assertTrue(self.app.wear({'row': row['row']}))
            self.app.view()
            got.append((row['verdict'], [(x['id'], x['now'], x['new']) for x in row['st']['lines']], self.totals()['es']))
            with self.app.cond:
                self.app.run.worn.pop('jewels/' + self.SOCKET)
                self.app._bump()
        self.assertEqual(got[0], got[1])
        self.assertEqual(got[0][0], 'better')

    def test_the_word_names_the_gain(self):
        """Вставлен самоцвет «10%», скопирован «20%» с усилением на 60%: «лучше на N%» — то же число, что у итога героя."""
        self.take(self.SOCKET)
        weak = self.copy_of('Sapphire', [('prefix', {'maximum_energy_shield_+%': (10, 10, 20)}, 0, None)])
        strong = self.copy_of('Sapphire', [('prefix', {'maximum_energy_shield_+%': (20, 10, 20)}, 60, None),
                                           ('suffix', {PREFIX: (60, 40, 60)}, 0, 'crafted')])
        self.assertTrue(self.app.wear({'row': self.ask(weak)['row']}))
        self.app.view()
        whole = self.ask(strong)['st']['whole']
        got = self.app.view()['copy']['answer']
        self.assertGreater(whole['total'], 0)
        self.assertEqual((got['kind'], str(got['why'])), ('insert', 'лучше на %d%%' % whole['total']))


if __name__ == '__main__':
    unittest.main()
