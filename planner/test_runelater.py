# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Задание 6 «Руна после шага на удачу» (слова автора 16.12: «100% вариант, который не сгорит после шага с вероятностью,
лучше применить в конце»; макет 8): шаг с гнездом у надетого предмета — руна в гнездо, Сфера астромантии + руна, руна на
место руны (средство «Нужд» с гнездом или руна роста) — не стоит раньше шага со свойствами и не убирает его из ответа.

Ядро называет шаг (на удачу, верный, раскрытие) — ответ шаг ядра целиком, как без шага с гнездом, а шаг с гнездом —
добавочный «потом» после всех его строк: средство строкой со значками, что даёт (руна роста — строкой игры самой руны на
предмете, средство «Нужд» — прежними словами его исхода) и «наверняка». Ядро шага не называет — шаг с гнездом первым, как
было; сущность «Нужд» — первой, как было (шаг с гнездом места — «потом» после неё); «на замену» и «Не вкладывать» руны
роста не называют; найденный предмет — без изменений. Те же шаги — у окна (F2, карточка слота, «Верстак»: строки ответа),
строки «Слотов», «Улучшения надетого» и блока «Верстака».

Учебный герой DeskCase (мир 0.5.5.10) и тот же герой на данных 1.0 (NewDeskCase); проверка — против ответа той же
программы, у которой шага с гнездом нет (правило ничего не пересчитывает).

Запуск: python -X utf8 -m unittest planner.test_runelater"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import craftdesk  # noqa: E402
import craftplan  # noqa: E402
import i18n  # noqa: E402
import itemstats  # noqa: E402
import runeset  # noqa: E402
import test_craftdesk as tc  # noqa: E402

PAIR = tc.PAIR


def ru(x):
    return str(i18n.render(x, 'ru')) if x is not None else ''


def plain(x):
    return PAIR.sub('', ru(x))


def rows(a):
    """Строки ответа словами: (подпись, текст без английской половины названий, шанс)."""
    return [(ru(r.get('label')), plain(r.get('text')), ru(r.get('odds'))) for r in (a or {}).get('rows') or ()]


# облачение «Готово на сейчас» (все места заняты: test_craftdesk.test_done_only_when_nothing_useful_fits) — с гнездом или без
FULL_BODY = ('IncreasedSpirit7', 55), ('LocalIncreasedEnergyShieldPercent5', 74, 'Ремесленное '), ('IncreasedMana5',), \
    ('Intelligence5',), ('FireResist4',), ('LightningResist4',)


class RuneLaterTest(tc.DeskCase):
    """Мир 0.5.5.10 (по папкам); RuneLaterNewTest — тот же герой на данных 1.0."""
    orb = True
    life_rune = '+60 к максимуму здоровья'          # Большая руна тела (Greater Body Rune)

    @staticmethod
    def no_needs():
        """«Нужды» без средств: гнёзда надетого остаются руне роста (как test_craftdesk.OrbSocketTest)."""
        return mock.patch.object(craftdesk.Desk, 'assign', tc.OrbSocketTest.no_needs)

    @staticmethod
    def without_socket_step():
        """Та же программа без шага с гнездом у надетого: без руны роста и без средств «Нужд» на нём (их расчёт — прежний)."""
        return mock.patch.multiple(craftdesk.Desk, grow_step=lambda *a: None, worn_pre=lambda *a: [])

    def full_body(self, sockets=0):
        c = self.cat
        mods = [tc.mod_text(c, m[0], *(m[1:2]), **({'how': m[2]} if len(m) > 2 else {})) for m in FULL_BODY]
        extra = [['Гнезда: ' + ' '.join(['S'] * sockets)]] if sockets else []
        self.wear(tc.item_text('Нательные доспехи', 'Редкий', 'Сумрачный покров', 'Нечестивое облачение',
                               props=['Энергетический щит: 297'], extra=extra, mods=mods), 'body')

    def surfaces(self, d, slot):
        """Ответ окна, строка «Слотов», «Улучшение надетого» и блок «Верстака» (без блока окна — строкой «Сейчас») места
        слота slot."""
        key = d.keys[slot]
        item = d.worn[key]['item']
        return (d.answer(slot, key, item, 'worn'), d.row_of(slot), d.upgrade_of(slot),
                d.table_card(item, [{'slot': slot}]))

    def check_then(self, d, slot, s, ref, words=None):
        """Ответ надетому места slot — шаг ядра целиком (ref — ответы без шага с гнездом), шаг с гнездом s — «потом» после
        всех его строк, на каждой поверхности; words — что даёт шаг «потом» (по умолчанию — then_gives)."""
        key = d.keys[slot]
        item = d.worn[key]['item']
        a, row, up, card = self.surfaces(d, slot)
        a0, row0, up0, card0 = ref
        tool = plain(d.step_row(s)['tool'])
        gives = words if words is not None else plain(d.then_gives(item, s, d.step_row(s)))
        gain = d.after_step(key, s.get('after'))
        if gain:            # что станет с героем — итогом и его частями, а не одной строкой руны
            gives = plain(craftdesk.gain_words(gain))
        parts = [plain(craftdesk.part_words(d, gain))] if gain else []
        # окно: слово, средство и строки шага ядра — те же; «потом» — последними, без «хуже не станет»
        self.assertEqual((a['kind'], ru(a['answer']), ru(a['why'])), (a0['kind'], ru(a0['answer']), ru(a0['why'])))
        self.assertEqual(rows(a)[:len(rows(a0))], rows(a0))
        tail = rows(a)[len(rows(a0)):]
        price = [('', x, '') for x in parts] if gain else [('цена', plain(d.step_row(s)['price']), '')] if d.step_row(s).get('price') else []
        self.assertEqual(tail, [('гнёзда', tool, ''), ('', gives, 'наверняка')] + price)
        then = a['rows'][len(rows(a0))]
        self.assertEqual((then.get('means'), then.get('icons')), (True, d.step_row(s)['icons']))
        # строка «Слотов»: первым — шаг ядра, вторым — шаг с гнездом
        self.assertEqual([x.get('act') for x in row['steps']], [x.get('act') for x in row0['steps']] + ['rune'])
        self.assertEqual(plain(row['steps'][-1]['tool']), tool)
        # «Улучшение надетого»: шаг ядра (и место в списке — по его шансу), шаг с гнездом — after
        self.assertEqual({k: v for k, v in up.items() if k != 'after'}, up0)
        self.assertEqual((plain(up['after']['tool']), [(plain(x['text']), ru(x['odds'])) for x in up['after']['lines']]),
                         (tool, [(gives, 'наверняка')] + [(x, '') for x in parts]))
        # «Верстак»: клетки, путь и шаг ядра — те же; «потом» — строкой шага (блока окна нет)
        self.assertEqual(card['cells'], card0['cells'])
        self.assertEqual((card.get('next'), card.get('nextIcons')), (card0.get('next'), card0.get('nextIcons')))
        step, step0 = dict(card['step']), dict(card0['step'])
        notes = step.pop('notes')
        self.assertEqual(step, {k: v for k, v in step0.items() if k != 'notes'})
        self.assertEqual([plain(x) for x in notes], [plain(x) for x in step0['notes']] +
                         ['гнёзда · %s → %s · наверняка%s' % (tool, gives, ''.join(' · ' + x[1] for x in price))])
        return a

    def test_a_growth_rune_comes_after_a_chance_step(self):
        """Руна роста и шаг на удачу (кость в облачение): первым — кость, руна роста — «потом» строкой игры самой руны на
        облачении («+18% к сопротивлению огню»), а не «стат N → M»; поверхности называют то же."""
        with self.no_needs():
            d = self.served()
            key = d.keys['body']
            body = d.worn[key]['item']
            core = d.worn_core(key).answer('body', key, d.world_item(key, body))
            self.assertEqual((core['kind'], core['step']['act'], bool(core['step'].get('sure'))), ('next', 'bone', False))
            g = d.grow_step(key, body, core)
            self.assertTrue(g and g['grow'])
            with self.without_socket_step():
                ref = self.surfaces(self.served(), 'body')
            rune = [x for x in g['uses'] if x][-1]
            body_rec = d._rune_body(rune, body)
            line = itemstats.game_line(self.cat, body_rec['lines'][0], body_rec['vals'][0], 'ru')
            self.assertNotIn('→', line)
            self.check_then(d, 'body', g, ref, words=line)
            self.assertIsNone(d.grow_first('body', key, body, core))

    def test_a_growth_rune_comes_after_a_sure_step(self):
        """Руна роста и верный шаг ядра (сущность в шлем): руна, которой раньше в ответе не было вовсе, — «потом» после
        сущности (Сфера астромантии + руна: средство строкой на ингредиент)."""
        with self.no_needs():
            d = self.served()
            key = d.keys['helmet']
            tiara = d.worn[key]['item']
            core = d.worn_core(key).answer('helmet', key, d.world_item(key, tiara))
            self.assertEqual((core['step']['act'], core['step'].get('sure')), ('essence', True))
            g = d.grow_step(key, tiara, core)
            self.assertEqual(len([x for x in g['uses'] if x]), 2)          # сфера и руна
            with self.without_socket_step():
                ref = self.surfaces(self.served(), 'helmet')
            self.check_then(d, 'helmet', g, ref)

    def test_a_growth_rune_is_first_when_the_core_names_no_step(self):
        """Руна роста и «Готово на сейчас» (облачение, все места заняты; гнездо добавит Сфера астромантии): руна — первым
        шагом, как было («даёт <стат> N → M · наверняка»); «Пока нечем» — так же; шаг ядра — «потом» не бывает."""
        self.full_body()
        with self.no_needs():
            d = self.served()
            key = d.keys['body']
            body = d.worn[key]['item']
            core = d.worn_core(key).answer('body', key, d.world_item(key, body))
            self.assertEqual(core['kind'], 'done')
            g = d.grow_first('body', key, body, core)
            self.assertTrue(g and g['grow'])
            a = d.answer('body', key, body, 'worn')
            self.assertEqual(ru(a['answer']), 'Дальше: ' + ru(d.step_row(g)['tool']))
            self.assertEqual(rows(a), rows(d.pre_answer('body', body, g)))
            self.assertNotIn('гнёзда', [x[0] for x in rows(a)])
            self.assertRegex(ru(a['why']), r'^выживаемость \+\d+% · наверняка')
            self.assertTrue(d.grow_first('body', key, body, {'kind': 'wait'})['grow'])
            for st in ({'act': 'bone', 'sure': False}, {'act': 'essence', 'sure': True}, {'act': 'bone', 'reveal': True}):
                self.assertIsNone(d.grow_first('body', key, body, {'kind': 'next', 'step': st}))
                self.assertTrue(d.grow_step(key, body, {'kind': 'next', 'step': st})['grow'])
            u = d.upgrade_of('body')
            self.assertEqual((plain(u['tool']), u['p'], 'after' in u), (plain(d.step_row(g)['tool']), craftdesk.shown(1.0), False))

    def test_a_socket_need_comes_after_the_core_step(self):
        """Средство «Нужд» с гнездом и шаг ядра (руна в свободное гнездо облачения, кость): первым — кость, руна — «потом». Руна
        сопротивления — прежними словами её исхода («сопротивление огню +18%»), руна здоровья — строкой игры самой руны, как руна роста.
        Вторая — на место руны ледника — тем же шагом (Desk.joined)."""
        rune_for = craftdesk.Desk.rune_for
        for life in (True, False):
            # False — герою не падает ни одна руна здоровья
            with self.subTest(life=life), mock.patch.object(runeset, 'lives', runeset.lives if life else lambda *a: 0), \
                    mock.patch.object(craftdesk.Desk, 'rune_for', lambda d, kind, item: rune_for(d, kind, item) if life or kind != runeset.LIFE else None):  # noqa: B023
                tc.forget()
                d = self.served()
                key = d.keys['body']
                body = d.worn[key]['item']
                pre = d.worn_pre(key, body)
                self.assertEqual([(x['act'], len(x['uses']), len(x['over'])) for x in pre], [('rune', 2, 1)])
                with self.without_socket_step():
                    ref = self.surfaces(self.served(), 'body')
                self.assertEqual(ref[0]['step']['act'], 'bone')
                aim = plain(d.step_row(pre[0])['aim'])
                self.check_then(d, 'body', pre[0], ref)
                self.assertIn(self.life_rune if life else 'сопротивление огню', plain(d.then_gives(body, pre[0], d.step_row(pre[0]))))
                self.assertIn('здоровье 93' if life else 'сопротивление огню', aim)

    def test_a_socket_need_is_first_without_a_core_step(self):
        """Средство «Нужд» с гнездом, а ядро шага не называет («Готово на сейчас»; «Не вкладывать»; «на замену») — оно
        первым шагом, как было; «потом» нет."""
        self.full_body(sockets=1)
        d = self.served()
        key = d.keys['body']
        body = d.worn[key]['item']
        pre = d.worn_pre(key, body)
        self.assertTrue(pre)
        self.assertEqual({x['act'] for x in pre}, {'rune'})            # свободное гнездо, потом гнездо Сферы астромантии
        self.assertEqual(d.worn_core(key).answer('body', key, d.world_item(key, body))['kind'], 'done')
        for kind in (None, 'keep', 'change'):
            d2 = self.served()
            core = d2.worn_core(key)
            real = core.answer
            with mock.patch.object(core, 'answer', lambda s, k, it: {'kind': kind} if kind and s == 'body' else real(s, k, it)):
                a = d2.answer('body', key, body, 'worn')
                self.assertEqual(ru(a['answer']), 'Дальше: ' + ru(d2.step_row(pre[0])['tool']), kind)
                self.assertEqual(rows(a), rows(d2.pre_answer('body', body, pre[0])), kind)
                self.assertEqual(d2.worn_order('body', key, body)[1], None)

    def test_a_needs_essence_stays_first_and_the_socket_comes_after_it(self):
        """Сущность «Нужд» (меняет свойства) — первой, как было; средство «Нужд» с гнездом того же места (Сфера астромантии
        + руна в шлем) — «потом» после её строк, строка «искать» — последней; «дальше» «Верстака» его не повторяет."""
        d = self.served()
        key = d.keys['helmet']
        tiara = d.worn[key]['item']
        pre = d.worn_pre(key, tiara)
        self.assertEqual([x['act'] for x in pre], ['essence', 'rune'])
        a = d.answer('helmet', key, tiara, 'worn')
        ref = d.pre_answer('helmet', tiara, pre[0])
        seek = [x for x in rows(ref) if x[0] == 'искать']
        body = [x for x in rows(ref) if x[0] != 'искать']
        tool = plain(d.step_row(pre[1])['tool'])
        self.assertEqual(ru(a['answer']), ru(ref['answer']))
        self.assertEqual([x for x in rows(a) if x[0] or x[2]], body + [('гнёзда', tool, ''), ('', plain(craftdesk.gain_words(d.after_step(key, pre[1]['after']))), 'наверняка')] + seek)
        card = d.table_card(tiara, [{'slot': 'helmet'}])
        self.assertEqual(card['step']['act'], 'essence')
        self.assertNotIn(tool, [plain(x) for x in card.get('next') or ()])
        self.assertEqual(d.worn_order('helmet', key, tiara), (pre[0], pre[1]))

    def test_replace_and_no_invest_name_no_growth_rune(self):
        """«на замену» и «Не вкладывать» руну роста не называют (К3) — ни первой, ни «потом»."""
        with self.no_needs():
            d = self.served()
            key = d.keys['body']
            body = d.worn[key]['item']
            g = d.grow_step(key, body, d.worn_core(key).answer('body', key, d.world_item(key, body)))
            rune = plain(d.step_row(g)['tool'])
            for kind in ('keep', 'change'):
                d2 = self.served()
                core = d2.worn_core(key)
                real = core.answer
                with mock.patch.object(core, 'answer', lambda s, k, it: {'kind': kind} if s == 'body' else real(s, k, it)):
                    a = d2.answer('body', key, body, 'worn')
                    said = ' '.join(x[1] for x in rows(a)) + ru(a['answer']) + ru(a['why'])
                    self.assertNotIn(rune, said, kind)
                    self.assertNotIn('гнёзда', [x[0] for x in rows(a)], kind)
                    self.assertIsNone(d2.upgrade_of('body'), kind)

    def test_a_found_item_is_unchanged(self):
        """Найденный (не надетый) предмет — без изменений: шагов «потом» с гнездом нет, порядок шагов надетого его не
        касается; «Не хватит: … закрыть: руна в гнездо» найденному — как было (test_craftdesk)."""
        c = self.cat
        tiara = next(b for b in c['bases'].values() if b['name'] == 'Magus Tiara')['props']['energy_shield']
        self.assertTrue(self.app.take_copy(tc.item_text('Шлемы', 'Обычный', 'Тиара волшебника', props=[
            'Энергетический щит: %d' % tiara]), ts=100.0))
        found = self.app.copied
        with self.no_needs(), mock.patch.object(craftdesk.Desk, 'then_rows', side_effect=AssertionError('then_rows')):
            d = self.served()
            key = d.keys['helmet']
            a = d.answer('helmet', key, found, 'better')
            card = d.table_card(found, [{'slot': 'helmet'}])
            self.assertIsNone(d.worn_order('helmet', key, found))
        self.assertNotIn('гнёзда', [x[0] for x in rows(a) if x[1].startswith('Сфера астромантии')])
        self.assertTrue(card)

    def test_two_thens_in_the_order_of_actions(self):
        """У шага ядра своё «потом» (белая тиара: Сфера превращения, потом сущность) — два «потом» в порядке действий:
        его — в строках шага ядра, шага с гнездом — последним; в «Улучшении надетого» — then и after."""
        c = self.cat
        # база — что падает сейчас: от заметно слабее её ядро зовёт к замене, и своего «потом» у шага нет
        tiara = next(b for b in c['bases'].values() if b['name'] == 'Sorcerous Tiara')['props']['energy_shield']
        self.wear(tc.item_text('Шлемы', 'Обычный', 'Чародейская тиара', props=['Энергетический щит: %d' % tiara]), 'helmet')
        with self.no_needs():
            d = self.served()
            key = d.keys['helmet']
            white = d.worn[key]['item']
            core = d.worn_core(key).answer('helmet', key, d.world_item(key, white))
            if (core or {}).get('kind') != 'next' or core['step']['act'] not in ('transmute', 'regal', 'clear'):
                self.skipTest('у белой тиары в этом мире шаг ядра без своего «потом»: %s' % ((core or {}).get('step') or {}).get('act'))
            g = d.grow_step(key, white, core)
            with self.without_socket_step():
                ref = self.surfaces(self.served(), 'helmet')
            a = self.check_then(d, 'helmet', g, ref)
            labels = [x[0] for x in rows(a)]
            self.assertEqual((labels.index('гнёзда'), labels.count('гнёзда'), labels.count('потом')), (len(labels) - 3, 1, 1))
            self.assertTrue(d.upgrade_of('helmet')['then'])

    def test_the_rune_line_is_in_the_page_language(self):
        """Строка руны роста в «потом» — строкой игры на языке страницы (по-английски — ни слова по-русски)."""
        with self.no_needs():
            d = self.served('en')
            key = d.keys['body']
            body = d.worn[key]['item']
            g = d.grow_step(key, body, d.worn_core(key).answer('body', key, d.world_item(key, body)))
            a = i18n.render(d.answer('body', key, body, 'worn'), 'en')
        tail = a['rows'][-3:]
        self.assertEqual((tail[0]['label'], tail[1]['odds']), tuple(i18n.render([craftdesk.tr('гнёзда'), craftdesk.odds_words(1.0)], 'en')))
        self.assertFalse(i18n.CYR.search(''.join(x['text'] for x in tail)), tail)
        self.assertEqual(tail[1]['text'], i18n.render(craftdesk.gain_words(d.after_step(key, g['after'])), 'en'))

    def test_the_window_over_the_game_names_the_same(self):
        """Окно над игрой (F2) и карточка слота — ответ надетого (блок окна, mode worn): средство шага ядра первой строкой,
        строки ответа — с «потом» последней и средством значками; «Верстак» показывает тот же объект."""
        with self.no_needs():
            self.assertTrue(self.app.take_copy(self.body_text(), ts=200.0))
            cp = self.app.view('ru')['copy']
        w = cp['answer']
        self.assertEqual(w['mode'], 'worn')
        lines = [(r.get('label'), PAIR.sub('', str(r.get('text'))), r.get('odds')) for r in w['lines']]
        n = [x[0] for x in lines].index('гнёзда')
        self.assertTrue(w['lines'][n].get('means'))
        self.assertEqual((lines[n + 1][2], lines[n + 2][2]), ('наверняка', None))
        self.assertNotIn('руна', PAIR.sub('', str(w['tool']['text'])).lower())

    def body_text(self):
        """Облачение учебного героя (DeskCase.setUp) — тем же текстом копии: на столе оно — надетое."""
        c = self.cat
        return tc.item_text('Нательные доспехи', 'Редкий', 'Сумрачная броня', 'Ратное облачение',
                            props=['Броня: 150', 'Энергетический щит: 50'], extra=[['Гнезда: S S'], ['+14% к сопротивлению холоду (rune)']],
                            mods=[tc.mod_text(c, 'IncreasedSpirit2', 36), tc.mod_text(c, 'IncreasedLife5'), tc.mod_text(c, 'ColdResist4', 23)])


class RuneLaterNewTest(RuneLaterTest):
    """Тот же герой на данных игры 1.0 (NewDeskCase)."""
    new = True
    life_rune = '+75 к максимуму здоровья'


if __name__ == '__main__':
    unittest.main()
