# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверка карточки «Возможные свойства» страницы «Крафт» (modsref.py; задание 1 работы «Возможные свойства»): наборы и
шансы — те же, что считает craftplan на тех же входах; занятая группа; уровень предмета; род доспеха у сущности; сторона
без мест; предел очернённого; самоцвет; сфера заголовка по редкости; причины «ничего не сделать»; числа — как пишет игра
(«в минуту» — в секунду, отрицательное — словом «наоборот»); имена владык и предзнаменований; ответ «Крафта» и его лёгкий
шаг несут карточку предмета на столе.

Мир — 0.5.5.10 по папкам (pinned.world, каталог test_craftplan.real); парные проверки — на текущих данных игры 1.0
(pinned.new_world, каталог test_craftdesk.current): числа шлема автора — макета 1Б (work/mods/mock1/build.py, каталог
1.0.0.3.2-early).

Сторона «Гнёзда» (задание 7, часть Б) — SocketsTest и ServerSocketsTest, на данных игры 1.0.

Запуск: python -X utf8 -m unittest planner.test_modsref"""
import copy
import json
import os
import re
import sys
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pinned  # noqa: E402
import craftplan  # noqa: E402
import gamedata  # noqa: E402
import i18n  # noqa: E402
import itemcopy  # noqa: E402
import modsref  # noqa: E402
import test_craftdesk  # noqa: E402
import test_craftplan  # noqa: E402

CYR = re.compile('[А-Яа-яЁё]')
SIDE_WORD = {'P': 'Префикс', 'S': 'Суффикс'}


def tier_id(cat, page, stat, lo, hi, part='normal'):
    """id ступени страницы весов по стату и диапазону его чисел."""
    return next(m['id'] for m in page[part] if any(s == stat and a == lo and b == hi for s, a, b in m.get('st') or ()))


def copy_text(cat, cls, rarity, name, base_en, ilvl, mods=(), extra=()):
    """Предмет, как его пишет русский клиент (Ctrl+Alt+C): mods — (id ступени, как: '' / 'Ремесленное ' / 'Очернённое '[,
    число]). У белого и синего в шапке одно имя — база (у синего игра пишет её внутри имени)."""
    base = (cat['lang']['ru'].get('bases') or {}).get(base_en) or base_en
    lines = []
    for mid, how, *value in mods:
        text = test_craftdesk.mod_text(cat, mid, value[0] if value else None, how=how)
        lines += text.split('\n')
    head = ['Класс предмета: ' + cls, 'Редкость: ' + rarity] + ([name, base] if rarity in ('Редкий', 'Уникальный') else [base])
    secs = [head, ['Уровень предмета: %d' % ilvl]] + ([lines] if lines else []) + [list(x) for x in extra]
    return '\n--------\n'.join('\n'.join(s) for s in secs) + '\n'


def item_of(cat, text):
    item = itemcopy.parse(text)
    itemcopy.identify(cat, item)
    return item


def rows_of(block, side):
    return block['sides'][side]['rows']


def row_with(block, side, shape_part):
    return next(r for r in rows_of(block, side) if any(shape_part in s for s in r['shape']))


def row_is(block, side, *shape):
    return next(r for r in rows_of(block, side) if r['shape'] == list(shape))


def now(row, ilvl=None):
    """Значения ступеней сфер, что выпадут на этом уровне предмета, — лучшая первой (orb.now)."""
    return [t['v'] for t in (row['orb'] or {}).get('now') or ()]


def more(row, ilvl=None):
    """Ступени выше уровня предмета — по возрастанию уровня: [(значения, с какого уровня)] (orb.more)."""
    return [(t['v'], t['lvl']) for t in (row['orb'] or {}).get('more') or ()]


def tiers(row):
    """Все ступени сфер строки: доступные и выше уровня."""
    orb = row['orb'] or {}
    return list(orb.get('now') or ()) + list(orb.get('more') or ())


class CardCase(unittest.TestCase):
    """Карточка на каталоге мира (cat): шлем энергощита автора «Венец из золота» — жёлтый, ур. 44, здоровье префиксом,
    хаос, крит и редкость суффиксами: на префиксах свободно 2 из 3, на суффиксах мест нет."""
    new = False

    def setUp(self):
        if self.new and not pinned.new_world():
            self.skipTest(pinned.NEW_WORLD)
        self.cat = test_craftdesk.current() if self.new else test_craftplan.real()
        if self.cat is None:
            self.skipTest('нет каталога с частью о крафте')
        self.page = self.cat['craft']['pages']['Helmets_int']

    def helmet(self, rarity='Редкий', ilvl=44, mods=None, extra=()):
        c, p = self.cat, self.page
        mods = mods if mods is not None else [
            (tier_id(c, p, 'base_maximum_life', 40, 59), '', 45),
            (tier_id(c, p, 'base_chaos_damage_resistance_%', 12, 15), ''),
            (tier_id(c, p, 'critical_strike_chance_+%', 10, 14), ''),
            (tier_id(c, p, 'base_item_found_rarity_+%', 15, 18), '')]
        return item_of(c, copy_text(c, 'Шлемы', rarity, 'Трупный капюшон' if rarity == 'Редкий' else 'Проба', 'Gold Circlet', ilvl,
                                    mods, extra))


@pinned.world
class SetsTest(CardCase):
    """Наборы и шансы карточки — функциями craftplan на тех же входах (одна мера с «Крафтом»)."""

    def test_shares_equal_craftplan(self):
        """Доля свойства — его вес в наборе pool свободных сторон (одна чаша) против всего набора: та же, что craftplan.chance
        на тех же ступенях; у стороны без мест шанса нет; доступное сферой — по убыванию шанса."""
        item = self.helmet()
        b = modsref.block(self.cat, item)
        thing = craftplan.copied_item(self.cat, item)
        game = craftplan.Game(self.cat)
        st = craftplan.state(game, thing, self.page)
        free = craftplan.free_of(self.cat, self.page, 'rare', st)
        self.assertEqual((b['free'], b['room']), (free, {'P': 3, 'S': 3}))
        self.assertEqual((free['P'], free['S']), (2, 0))
        every = [m for s in craftplan.SIDES if free[s] > 0 for m in craftplan.pool(self.page, 44, s, st['taken'])]
        seen = 0
        for r in rows_of(b, 'P'):
            if not r['orb'] or r['busy'] or not now(r, 44):
                continue
            stats = {tuple(x[0] for x in m['st']) for m in every if m['side'] == 'P'
                     and craftplan.Game(self.cat).shape(m).split(' / ') == r['shape']}
            want = craftplan.chance(every, lambda m: tuple(x[0] for x in m['st']) in stats)
            self.assertAlmostEqual(r['p'], want, 12, r['shape'])
            seen += 1
        self.assertGreater(seen, 4)
        live = [r['p'] for r in rows_of(b, 'P') if r['p']]
        self.assertEqual(live, sorted(live, reverse=True))
        self.assertTrue(all(r['p'] is None and r['odds'] is None for r in rows_of(b, 'S')))
        self.assertEqual(b['orb']['en'], 'Exalted Orb')

    def test_busy_group_is_the_items_own_line(self):
        """Группа свойства занята — строка самого предмета, способов не перечисляет, стоит в конце списка."""
        b = modsref.block(self.cat, self.helmet())
        life = row_is(b, 'P', '+N к максимуму здоровья')
        self.assertEqual(life['busy'], '+45 к максимуму здоровья')
        self.assertIsNone(life['p'])
        rows = rows_of(b, 'P')
        self.assertEqual(rows[-1]['shape'], life['shape'])
        self.assertEqual([r for r in rows if r['busy']], [life])

    def test_busy_line_in_the_language_of_the_page(self):
        """Строка занятой группы — на языке страницы: копию русского клиента английская страница показывает строкой игры по-английски."""
        def busy(lang):
            block = modsref.block(self.cat, self.helmet(), lang)
            return {s: [r['busy'] for r in rows_of(block, s) if r['busy']] for s in craftplan.SIDES}
        ru, en, ja = busy('ru'), busy('en'), busy('ja')
        self.assertEqual((ru['P'], en['P']), (['+45 к максимуму здоровья'], ['+45 to maximum Life']))
        self.assertEqual([len(x['S']) for x in (ru, en, ja)], [3] * 3)
        for lang, got in (('en', en), ('ja', ja)):
            self.assertFalse(re.search('[А-яЁё]', ' '.join(got['P'] + got['S'])), lang)

    def test_item_level_splits_now_and_higher(self):
        """Ступени не выше уровня предмета — «что выпадет» (лучшее первым), выше — «выше» с уровнем; свойство без единой
        ступени по уровню — недоступное, после доступных."""
        b = modsref.block(self.cat, self.helmet(ilvl=44))
        for side in craftplan.SIDES:
            for r in rows_of(b, side):
                if not r['orb']:
                    continue
                lvls = [t['lvl'] for t in r['orb']['now']]
                self.assertEqual(lvls, sorted(lvls, reverse=True), r['shape'])          # лучшая ступень первой
                self.assertTrue(all(t['lvl'] <= 44 for t in r['orb']['now']), r['shape'])
                ups = [t['lvl'] for t in r['orb']['more']]
                self.assertEqual(ups, sorted(ups), r['shape'])                         # выше — по возрастанию
                self.assertTrue(all(lv > 44 for lv in ups), r['shape'])
                self.assertTrue(all(t['w'] > 0 for t in tiers(r)), r['shape'])
        rows = rows_of(b, 'S')
        dead = [i for i, r in enumerate(rows) if r['orb'] and not now(r, 44) and not r['busy'] and not r['ess']]
        live = [i for i, r in enumerate(rows) if r['orb'] and now(r, 44) and not r['busy']]
        self.assertTrue(dead and live)
        self.assertLess(max(live), min(dead))

    def test_essence_of_the_base_kind_only(self):
        """Сущность улучшения у шлема энергощита — только строка энергощита (страница держит строку всех шести родов
        защиты): одна строка сущности с тремя ступенями, малая — 27–42% (gamedata.fits)."""
        b = modsref.block(self.cat, self.helmet())
        ess = [e for side in craftplan.SIDES for r in rows_of(b, side) for e in r['ess'] if 'улучшения' in (e['name'] or '')]
        self.assertEqual(len(ess), 1, [e['name'] for e in ess])
        self.assertEqual([g['g'] for g in ess[0]['grades']], ['greater', 'normal', 'lesser'])
        row = next(r for r in rows_of(b, 'P') if ess[0] in r['ess'])
        self.assertIn('энергетического щита', row['shape'][0])
        self.assertEqual(ess[0]['grades'][-1]['v'], ['27–42%'])

    def test_full_side_and_removing_essence(self):
        """Сторона без мест: строки без шанса; снимающая свойство сущность годится жёлтому предмету и здесь — снимает
        свойство этой стороны (full), прочие сущности — «только на синий предмет»."""
        b = modsref.block(self.cat, self.helmet())
        ess = [e for r in rows_of(b, 'S') for e in r['ess']]
        rm = [e for e in ess if e['removes']]
        self.assertTrue(rm)
        self.assertTrue(all(e['ok'] and e['full'] for e in rm))
        self.assertTrue(all(not e['ok'] and e['why'] == 'magic' for e in ess if not e['removes']))
        self.assertEqual((b['sides']['S']['bone']['ok'], b['sides']['S']['bone']['why']), (False, 'full'))
        self.assertEqual((b['sides']['P']['bone']['ok'], b['sides']['P']['bone']['kind']), (True, 'rib'))

    def test_desecrated_limit_greys_the_bone(self):
        """Очернённое на предмете уже есть (предел limits: одно) — кость нельзя на обеих сторонах, строки владык серые."""
        c, p = self.cat, self.page
        lord = next(m for m in p['desecrated'] if m.get('lord') and m['side'] == 'S' and len(m['st']) == 1)
        shape = c['lang']['ru']['stats'][lord['lines'][0]]
        shape = shape[0] if isinstance(shape, list) else shape
        _sid, lo, hi = lord['st'][0]
        line = ('+' if str(lord['fmt'][0]).startswith('+') else '') + shape.replace('#', '%d(%d-%d)' % (lo, lo, hi), 1)
        text = copy_text(c, 'Шлемы', 'Редкий', 'Трупный капюшон', 'Gold Circlet', 80,
                         [(tier_id(c, p, 'base_maximum_life', 40, 59), '')])
        text += '{ Очернённое Суффикс "Проба" (Уровень: 1) }\n' + line + '\n'
        item = item_of(c, text)
        self.assertTrue(craftplan.state(craftplan.Game(c), craftplan.copied_item(c, item), p)['desecrated'], text)
        b = modsref.block(c, item)
        for side in craftplan.SIDES:
            self.assertEqual((b['sides'][side]['bone']['ok'], b['sides'][side]['bone']['why']), (False, 'limit'))
            self.assertFalse(any(x['ok'] for r in rows_of(b, side) for x in r['bone']))

    def test_orb_of_the_header_by_rarity(self):
        """Сфера заголовка — та, что добавит свойство сейчас: белый — превращения (места синего, одна чаша сторон), синий со
        свободным местом — усиления, синий без места — царей (места жёлтого), жёлтый — возвышения."""
        c, p = self.cat, self.page
        white = modsref.block(c, self.helmet('Обычный', mods=[]))
        self.assertEqual((white['orb']['en'], white['free'], white['room']), ('Orb of Transmutation', {'P': 1, 'S': 1}, {'P': 1, 'S': 1}))
        one = modsref.block(c, self.helmet('Волшебный', mods=[(tier_id(c, p, 'base_maximum_life', 40, 59), '')]))
        self.assertEqual((one['orb']['en'], one['free']), ('Orb of Augmentation', {'P': 0, 'S': 1}))
        two = modsref.block(c, self.helmet('Волшебный', mods=[(tier_id(c, p, 'base_maximum_life', 40, 59), ''),
                                                             (tier_id(c, p, 'base_chaos_damage_resistance_%', 12, 15), '')]))
        self.assertEqual((two['orb']['en'], two['free'], two['room']), ('Regal Orb', {'P': 2, 'S': 2}, {'P': 3, 'S': 3}))
        # на белом и синем сущности малая, обычная, большая — годятся синему; снимающие — только жёлтому
        ess = [e for side in craftplan.SIDES for r in rows_of(one, side) for e in r['ess']]
        self.assertTrue(all(e['ok'] for e in ess if not e['removes']))
        self.assertTrue(all(not e['ok'] and e['why'] == 'rare' for e in ess if e['removes']))
        self.assertEqual(one['sides']['P']['bone']['why'], 'rare')
        # доли белого — одна чаша обеих сторон: сумма всех долей — 1
        total = sum(r['p'] or 0 for side in craftplan.SIDES for r in rows_of(white, side))
        self.assertAlmostEqual(total, 1.0, 9)

    def test_items_nothing_can_be_done_with(self):
        """Не опознан, «Верстак» пуст, класса без страницы весов и без гнёзд (колчан) — карточка без списка, причина кодом.
        Осквернён, уникальный, класса без страницы весов (топор), но гнёзда у класса бывают, — сторон свойств нет (closed —
        прежняя причина), карточка открыта стороной «Гнёзда» (задание 7, правило 8): осквернённому Сфера астромантии
        гнезда не добавит, вставку он принимает."""
        c = self.cat
        corrupted = modsref.block(c, self.helmet(extra=[['Осквернено']]))
        self.assertEqual((corrupted['dead'], corrupted['closed']), (None, 'corrupted'))
        self.assertNotIn('sides', corrupted)
        self.assertEqual(corrupted['base'], 'Венец из золота')
        self.assertEqual((corrupted['sockets']['have'], corrupted['sockets']['free'], corrupted['sockets']['add']), (0, 0, 0))
        self.assertTrue(corrupted['sockets']['rows'])
        self.assertEqual(modsref.block(c, None)['dead'], 'empty')
        unique = modsref.block(c, item_of(c, 'Класс предмета: Шлемы\nРедкость: Уникальный\nПроба\nВенец из золота\n--------\n'
                                             'Уровень предмета: 44\n'))
        self.assertEqual((unique['dead'], unique['closed'], unique['sockets']['add']), (None, 'unique', 1))
        hidden = item_of(c, 'Класс предмета: Шлемы\nРедкость: Редкий\nВенец из золота\n--------\nУровень предмета: 44\n--------\nНеопознано\n')
        self.assertEqual(modsref.block(c, hidden)['dead'], 'unidentified')
        axe = next(b for b in c['bases'].values() if b.get('class') == 'Two Hand Axe')
        self.assertIsNone(craftplan.page_of(c, axe))
        nodata = modsref.block(c, item_of(c, copy_text(c, 'Двуручные топоры', 'Редкий', 'Проба', axe['name'], 44)))
        self.assertEqual((nodata['dead'], nodata['closed'], nodata['sockets']['add']), (None, 'nodata', 2))
        # в мире 1.0 страница весов есть и у колчана: тот же случай — каталогом без неё
        c = dict({k: v for k, v in c.items() if not k.startswith('_')}, craft=dict(c['craft'], pages={
            k: p for k, p in c['craft']['pages'].items() if p.get('class') != 'Quiver'}))
        quiver = next(b for b in c['bases'].values() if b.get('class') == 'Quiver' and craftplan.page_of(c, b) is None)
        bare = modsref.block(c, item_of(c, copy_text(c, 'Колчаны', 'Редкий', 'Проба', quiver['name'], 44)))
        self.assertEqual((bare['dead'], bare['closed'], bare['sockets']), ('nodata', None, None))

    def test_numbers_as_the_game_writes_them(self):
        """Регенерация — в секунду, как в копии («Регенерация 3.8(3.1-4)»): таблица игры держит её в минуту, каталог — уже
        числом строки; отрицательное — словом «наоборот» без знака («25% снижение требований…»)."""
        b = modsref.block(self.cat, self.helmet())
        regen = row_with(b, 'S', 'здоровья в секунду')
        self.assertTrue(all('.' in v[0] or v[0].replace('–', '').isdigit() for v in now(regen, 44)), now(regen, 44))
        self.assertIn('1–2', [v[0] for v in now(regen, 44)])
        less = row_with(b, 'S', 'снижение требований к характеристикам')
        self.assertTrue(all(not v[0].startswith(('-', '−')) for v in now(less, 44)), now(less, 44))
        self.assertTrue(all('снижение' in s for s in less['shape']))

    def test_permyriad_as_percent(self):
        """Похищение здоровья и маны (у игры — в сотых процента, permyriad) — процентом, как пишет игра: «6–6.9%», не
        «600–690%» и не «0.06–0.07%». Число каталога — уже число строки, второй раз не делится."""
        game = craftplan.Game(self.cat)
        recs = [m for p in self.cat['craft']['pages'].values() for part in ('normal', 'essence', 'desecrated')
                for m in p.get(part) or () if any('permyriad' in x[0] for x in m.get('st') or ())]
        self.assertTrue(recs)
        for m in recs:
            sid, lo, hi = next(x for x in m['st'] if 'permyriad' in x[0])
            want = modsref._number(lo) + ('' if lo == hi else '–' + modsref._number(hi)) + '%'
            self.assertIn(want, modsref.values(game, m), (m['id'], sid))
        said = {m['id']: modsref.values(game, m) for m in recs}
        self.assertEqual({k: said.get(k) for k in ('LifeLeech2', 'ManaLeech2', 'ManaLeechLocal3')},
                         {'LifeLeech2': ['6–6.9%'], 'ManaLeech2': ['5–5.9%'], 'ManaLeechLocal3': ['6–6.9%']})

    def test_lords_from_game_tables(self):
        """Владыки — именем из таблиц игры («Баланс сил: …»); предзнаменование владыки — только там, где оно действует
        (челюсть, ключица — правило liegeOmens): у шлема (ребро) его нет, у амулета (ключица) — есть."""
        c = self.cat
        b = modsref.block(c, self.helmet(ilvl=80))
        lords = {x['lord'] for r in rows_of(b, 'S') for x in r['bone'] if x['lord']}
        self.assertEqual(lords, {'Аманаму', 'Каргал', 'Уламан'})
        self.assertFalse(any(x['omen'] for r in rows_of(b, 'S') for x in r['bone']))
        self.assertFalse(any(x['ok'] for r in rows_of(b, 'S') for x in r['bone']))     # суффиксы шлема заняты
        self.assertIsNone(b['sides']['S']['lords'])
        self.assertEqual(b['sides']['P']['lords']['other'], 'S')
        amulet = modsref.block(c, item_of(c, copy_text(c, 'Амулеты', 'Редкий', 'Проба', 'Lunar Amulet', 80)))
        omens = {x['omen'] for side in craftplan.SIDES for r in rows_of(amulet, side) for x in r['bone'] if x['lord']}
        self.assertTrue(omens and None not in omens, omens)
        self.assertTrue(all(x['ok'] for side in craftplan.SIDES for r in rows_of(amulet, side) for x in r['bone']))
        self.assertEqual(amulet['sides']['P']['bone']['kind'], 'collar')
        # один из трёх вариантов кости — свойство владыки: на обеих сторонах амулета ур. 80 они есть (revealLiege)
        self.assertEqual([amulet['sides'][s]['bone']['liege'] for s in craftplan.SIDES], [True, True])

    def test_jewel_by_its_page(self):
        """Самоцвет — по своей странице: мест 2 + 2, кость — череп, очернение — его очернённые свойства (reveal_part),
        сущностей нет."""
        c = self.cat
        item = item_of(c, test_craftdesk.item_text('Самоцветы', 'Редкий', 'Проба', 'Сапфир', ilvl=60))
        b = modsref.block(c, item)
        self.assertEqual((b['room'], b['free']), ({'P': 2, 'S': 2}, {'P': 2, 'S': 2}))
        bone = b['sides']['P']['bone']
        self.assertEqual((bone['kind'], bone['jewel'], bone['liege'], [g['g'] for g in bone['grades']]),
                         ('cranium', True, False, ['preserved']))
        page = craftplan.page_of(c, craftplan.base_named(c, 'Sapphire'))
        reveal = craftplan.reveal_part(page)
        self.assertNotEqual(reveal, 'normal')
        want = {tuple(x[0] for x in m['st']) for m in page[reveal] if m['side'] == 'P' and m['w'] > 0}
        rows = [r for r in rows_of(b, 'P') if r['bone']]
        self.assertEqual(len(rows), len(want))
        self.assertFalse(any(r['ess'] for side in craftplan.SIDES for r in rows_of(b, side)))

    def test_page_language(self):
        """Названия и строки игры — на языке страницы: по-английски в карточке ни слова по-русски (строка самого предмета
        — как в копии: её переводит слой языка сервера), по-японски — имена из таблиц игры."""
        item = self.helmet(ilvl=80)
        en = i18n.render(modsref.block(self.cat, item, 'en'), 'en')
        for side in craftplan.SIDES:
            for r in en['sides'][side]['rows']:
                r['busy'] = None
        self.assertFalse(CYR.search(json.dumps(en, ensure_ascii=False)))
        self.assertEqual(en['orb']['name'], 'Exalted Orb')
        ja = modsref.block(self.cat, item, 'ja')
        self.assertEqual({x['lord'] for r in rows_of(ja, 'S') for x in r['bone'] if x['lord']}, {'アマナム', 'クルガル', 'ウラマン'})
        ru = modsref.block(self.cat, item, 'ru')
        self.assertEqual((ru['orb']['name'], ru['orb']['of']), ('Сфера возвышения', 'Сферы возвышения'))
        self.assertEqual(ja['orb']['of'], ja['orb']['name'])


@pinned.world
class SideRowsTest(CardCase):
    """modsref.side_rows — строки одной стороны страницы весов без предмета и без Desk (раздел сайта «Свойства»,
    дополнение 2 к заданию): страница — аргументом; «Верстак» — тот же расчёт плюс то, что знает только предмет."""

    def tags(self):
        return craftplan.base_named(self.cat, 'Gold Circlet')['tags']

    def check_plain(self, out, side):
        """Простые данные: строки с ключом и долями, ступени сфер со значениями, уровнем и весом, роды сущностей со
        ступенями (у каждой — английское название), строки очернения с уровнем; без знаний предмета."""
        self.assertEqual(set(out), {'rows', 'bone', 'lords'})
        self.assertEqual(json.loads(json.dumps(out, ensure_ascii=False)), out)
        rows = out['rows']
        self.assertEqual(len({r['key'] for r in rows}), len(rows))
        self.assertFalse([r for r in rows if r['busy']])
        for r in rows:
            self.assertEqual(set(r), {'key', 'n', 'shape', 'groups', 'means', 'busy', 'p', 'share', 'orb', 'ess', 'bone'})
            self.assertEqual(r['p'], r['share'] or None)                            # open_sides None — своя сторона
            for t in tiers(r):
                self.assertEqual(set(t), {'v', 'lvl', 'w'})
            for e in r['ess']:
                self.assertEqual(set(e), {'name', 'en', 'icon', 'removes', 'alloy', 'grades'})
                for g in e['grades']:
                    self.assertEqual(set(g), {'g', 'name', 'en', 'icon', 'v', 'lvl'})
                    self.assertTrue(g['en'] and 'Essence' in g['en'] or 'Alloy' in g['en'], g['en'])
            for x in r['bone']:
                self.assertEqual(set(x), {'lord', 'omen', 'name', 'en', 'icon', 'v', 'lvl', 'w'})
        self.assertEqual(sum(len(tiers(r)) for r in rows),
                         sum(1 for m in self.page['normal'] if m['side'] == side and m['w'] > 0))
        self.assertAlmostEqual(sum(r['p'] or 0 for r in rows), 1.0, 9)

    def test_any_level(self):
        """ilvl=None — доступны все ступени (orb.more пуст); доля — в наборе своей стороны (сумма — 1); свойства владык —
        суффиксы шлема: на суффиксах — строки с уровнем 65 и вариант владыки у кости, на префиксах — строка «только
        суффиксы» (не «уровня не хватает»)."""
        for side in craftplan.SIDES:
            out = modsref.side_rows(self.cat, self.page, side, self.tags())
            self.check_plain(out, side)
            self.assertTrue(all(not (r['orb'] or {}).get('more') for r in out['rows']))
            self.assertEqual((out['bone']['kind'], [g['n'] for g in out['bone']['grades']]), ('rib', [64, None, 40]))
        s = modsref.side_rows(self.cat, self.page, 'S', self.tags())
        lords = [x for r in s['rows'] for x in r['bone'] if x['lord']]
        self.assertTrue(lords)
        self.assertTrue(all(x['lvl'] == 65 and x['w'] is None for x in lords))
        self.assertEqual((s['bone']['liege'], s['lords']), (True, None))
        p = modsref.side_rows(self.cat, self.page, 'P', self.tags())
        self.assertEqual((p['bone']['liege'], p['lords']), (False, {'cls': 'Шлемы', 'other': 'S', 'lvl': 65, 'low': False}))

    def test_item_level_44(self):
        """ilvl=44: ступени выше — в orb.more по возрастанию; свойства без ступени этого уровня — после доступных; доля — в
        наборе стороны на этом уровне; владыкам уровня не хватает (low, у кости варианта владыки нет)."""
        seen = []
        for side in craftplan.SIDES:
            out = modsref.side_rows(self.cat, self.page, side, self.tags(), ilvl=44)
            self.check_plain(out, side)
            for r in out['rows']:
                if r['orb']:
                    self.assertTrue(all(t['lvl'] <= 44 for t in r['orb']['now']))
                    self.assertTrue(all(t['lvl'] > 44 for t in r['orb']['more']))
            order = [0 if now(r) else 1 for r in out['rows'] if r['orb']]
            self.assertEqual(order, sorted(order), side)
            seen += order
            self.assertFalse(out['bone']['liege'])
        self.assertIn(1, seen)                      # на шлеме ур. 44 есть свойство без ступени этого уровня
        self.assertTrue(modsref.side_rows(self.cat, self.page, 'P', self.tags(), ilvl=44)['lords']['low'])

    def test_block_is_side_rows_with_the_item_state(self):
        """«Верстак» — side_rows с уровнем, занятыми группами и свободными сторонами предмета (второй реализации нет): ключи,
        доли, ступени, роды сущностей и строки очернения — те же; поверх — только то, что знает предмет."""
        item = self.helmet()
        b = modsref.block(self.cat, item)
        thing = craftplan.copied_item(self.cat, item)
        st = craftplan.state(modsref.game_of(self.cat, 'ru'), thing, self.page)
        opened = [s for s in craftplan.SIDES if b['free'][s] > 0]
        for side in craftplan.SIDES:
            same = modsref.side_rows(self.cat, self.page, side, self.tags(), 'ru', ilvl=44, taken=st['taken'], open_sides=opened)
            mine = {r['key']: r for r in b['sides'][side]['rows']}
            self.assertEqual(set(mine), {r['key'] for r in same['rows']})
            for r in same['rows']:
                got = mine[r['key']]
                for k in ('shape', 'groups', 'means', 'p', 'share', 'orb'):
                    self.assertEqual(got[k], r[k], (side, r['key'], k))
                self.assertEqual(bool(got['busy']), r['busy'])
                self.assertEqual([{k: e[k] for k in r['ess'][0]} for e in got['ess']] if r['ess'] else [], r['ess'])
                self.assertEqual([{k: x[k] for k in x if k != 'ok'} for x in got['bone']], r['bone'])
            self.assertEqual({k: v for k, v in b['sides'][side]['bone'].items() if k not in ('ok', 'why')}, same['bone'])


class NewSideRowsTest(SideRowsTest):
    """Те же проверки на текущих данных игры 1.0."""
    new = True


NewSideRowsTest.pinned_world = False


class BaseRowsTest(unittest.TestCase):
    """side_rows с метками базы — тот же набор, что у помощника (craftplan.page_of → base_page; задание 4 работы «Возможные
    свойства»): на «Раздирающем посохе (Rending Staff)» автора нет строк, которых на нём не бывает, и доли остальных — в
    наборе этой базы; без меток (раздел сайта) — вся страница класса, как было. Данные игры 1.0 (каталог
    1.0.0.3.2-early)."""

    def setUp(self):
        if not pinned.new_world():
            self.skipTest(pinned.NEW_WORLD)
        self.cat = test_craftdesk.current()
        if self.cat is None:
            self.skipTest('нет каталога с частью о крафте')

    def test_staff_rows_by_base_and_the_whole_class_page_without_tags(self):
        cat = self.cat
        staff = craftplan.base_named(cat, 'Rending Staff')
        page, view = craftplan.class_page(cat, staff), craftplan.page_of(cat, staff)
        keys = lambda out: {r['key'] for r in out['rows']}        # noqa: E731
        count = lambda out: sum(len(tiers(r)) for r in out['rows'])        # noqa: E731
        gone = {}
        for side in craftplan.SIDES:
            mine = modsref.side_rows(cat, page, side, staff['tags'], 'en')
            whole = modsref.side_rows(cat, page, side, (), 'en')
            self.assertEqual(count(mine), sum(1 for m in view['normal'] if m['side'] == side and m['w'] > 0))
            self.assertEqual(count(whole), sum(1 for m in page['normal'] if m['side'] == side and m['w'] > 0))
            self.assertAlmostEqual(sum(r['p'] or 0 for r in mine['rows']), 1.0, 9)
            pool = craftplan.pool(view, modsref.ANY_LEVEL, side)
            for r in mine['rows']:
                if r['orb']:
                    stats = tuple(r['key'].split())
                    self.assertAlmostEqual(r['share'], craftplan.chance(pool, lambda m: modsref.key_of(m)[2] == stats), 12)
            # страница базы с её же метками — та же (отобранная страница второй раз не режется)
            self.assertEqual(modsref.side_rows(cat, view, side, staff['tags'], 'en'), mine)
            self.assertTrue(keys(mine) < keys(whole))
            gone[side] = keys(whole) - keys(mine)
        self.assertIn('cold_spell_skill_gem_level_+', gone['P'])
        self.assertIn('fire_spell_skill_gem_level_+', gone['P'])
        self.assertNotIn('chaos_spell_skill_gem_level_+', gone['P'])
        # Сущность бесконечности посоху — только интеллект: строк силы и ловкости нет (сферой на посохе их тоже не бывает)
        self.assertTrue({'additional_strength', 'additional_dexterity'} <= gone['S'])
        s = modsref.side_rows(cat, page, 'S', staff['tags'], 'en')
        self.assertTrue(any(e['en'] == 'Essence of the Infinite' for r in s['rows'] if r['key'] == 'additional_intelligence'
                            for e in r['ess']))

    def test_single_outcome_of_an_essence_stays(self):
        """Сущность истерии перчаткам даёт увеличение бонуса критического урона, хоть сферой оно на перчатках не выпадает
        (по таблице игры — только амулеты): строка с одной сущностью, без ступеней сфер. Сущность улучшения перчаткам
        энергощита — только строка энергощита."""
        cat = self.cat
        gloves = craftplan.base_named(cat, 'Torn Gloves')
        page = craftplan.class_page(cat, gloves)
        s = modsref.side_rows(cat, page, 'S', gloves['tags'], 'en')
        crit = [r for r in s['rows'] if any(e['en'] == 'Essence of Hysteria' for e in r['ess'])]
        self.assertEqual([(r['key'], r['means'], r['orb']) for r in crit], [('base_critical_strike_multiplier_+', ['ess'], None)])
        p = modsref.side_rows(cat, page, 'P', gloves['tags'], 'en')
        self.assertEqual(sorted(r['key'] for r in p['rows'] if any('Enhancement' in (e['en'] or '') for e in r['ess'])),
                         ['local_energy_shield_+%'])

    def test_class_page_by_the_tags_of_every_dropping_base(self):
        """Страница класса раздела сайта (дополнение 2 к заданию 4): tags — перечень наборов меток всех падающих баз вида —
        строка остаётся, если бывает хоть на одной из них; метки одной базы (строки) — как у «Верстака». Самострелы
        (каталог задания 3, 16.12.2026): ступени свойств гранат, что бывают только на «Тератновской пушке (Trarthan
        Cannon)» (метка cannon), с метками всех баз есть, с метками «Самодельного самострела (Makeshift Crossbow)» и с
        общими метками всех баз (пересечение — так сайт звал прежде) — нет. Посохи с метками всех баз — все ступени сфер
        страницы класса; у Сущности бесконечности — только интеллект (силы и ловкости нет ни на одном посохе). Метки
        вперемешку — ошибка вызова."""
        cat = self.cat
        drop = lambda cls: [b for b in cat['bases'].values() if b.get('class') == cls and b.get('drop') == 'n']    # noqa: E731
        orbs = lambda out: sum(len(tiers(r)) for r in out['rows'])        # noqa: E731
        keys = lambda out: {r['key'] for r in out['rows']}        # noqa: E731
        index = {m['id']: m for fam in cat['mods'].values() for m in fam['mods']}
        cross = drop('Crossbow')
        cannon, plain = craftplan.base_named(cat, 'Trarthan Cannon'), craftplan.base_named(cat, 'Makeshift Crossbow')
        page = craftplan.class_page(cat, plain)
        only = [m for m in page['normal'] if gamedata.fits(index[m['id']], cannon['tags'])
                and not gamedata.fits(index[m['id']], plain['tags'])]
        self.assertEqual((len(only), {m['side'] for m in only}), (9, {'S'}))
        self.assertTrue(all(s[0].startswith('grenade_skill') for m in only for s in m['st']))
        common = set(cross[0]['tags']).intersection(*[b['tags'] for b in cross[1:]])
        whole = sum(1 for m in page['normal'] if m['side'] == 'S' and m['w'] > 0)
        every = modsref.side_rows(cat, page, 'S', [b['tags'] for b in cross], 'en')
        one = modsref.side_rows(cat, page, 'S', plain['tags'], 'en')
        self.assertEqual((orbs(every), orbs(one)), (whole, whole - len(only)))
        self.assertEqual(modsref.side_rows(cat, page, 'S', sorted(common), 'en'), one)
        self.assertTrue({'grenade_skill_cooldown_speed_+%', 'grenade_skill_number_of_additional_projectiles'} <= keys(every) - keys(one))
        staves = drop('Staff')
        spage = craftplan.class_page(cat, staves[0])
        for side in craftplan.SIDES:
            every = modsref.side_rows(cat, spage, side, [b['tags'] for b in staves], 'en')
            bare = modsref.side_rows(cat, spage, side, (), 'en')
            self.assertEqual(orbs(every), sum(1 for m in spage['normal'] if m['side'] == side and m['w'] > 0), side)
            self.assertEqual(keys(bare) - keys(every), {'additional_strength', 'additional_dexterity'} if side == 'S' else set())
        with self.assertRaises(TypeError):
            modsref.side_rows(cat, spage, 'S', ['staff', ['staff', 'twohand']], 'en')


class MockNumbersTest(CardCase):
    """Пара на данных игры 1.0 (каталог 1.0.0.3.2-early): числа шлема автора — те, что на макете 1Б, утверждённом автором
    (work/mods/mock1/Макет 1Б — «Возможные свойства», строка — свойство.png)."""
    new = True

    def test_mock_1b_numbers(self):
        b = modsref.block(self.cat, self.helmet())
        rows = rows_of(b, 'P')
        self.assertEqual([(' / '.join(r['shape']), r['odds']) for r in rows if r['odds']], [
            ('+N к максимуму маны', '23%'), ('+N к максимуму энергетического щита', '19%'), ('+N к меткости', '15%'),
            ('N% увеличение энергетического щита', '12%'),
            ('N% увеличение энергетического щита / +N к максимуму здоровья', '12%'),
            ('N% увеличение энергетического щита / +N к максимуму маны', '12%'),
            ('N% повышение редкости найденных предметов', '7,7%')])
        mana = rows[0]
        self.assertEqual([v[0] for v in now(mana, 44)], ['+65–79', '+55–64', '+35–54', '+25–34', '+15–24', '+10–14'])
        self.assertEqual([(v[0], lvl) for v, lvl in more(mana, 44)], [('+80–89', 46), ('+90–104', 54), ('+105–124', 60),
                                                                      ('+125–149', 65)])
        self.assertEqual([(g['g'], g['v']) for g in mana['ess'][0]['grades']],
                         [('greater', ['+80–89']), ('normal', ['+65–79']), ('lesser', ['+25–34'])])
        self.assertEqual((mana['ess'][0]['name'], mana['ess'][0]['why']), ('Сущность разума', 'magic'))
        hybrid = rows[4]
        self.assertEqual(now(hybrid, 44)[0], ['21–26%', '+20–25'])
        self.assertEqual(more(hybrid, 44), [(['27–32%', '+26–32'], 46), (['33–38%', '+33–41'], 60), (['39–42%', '+42–49'], 78)])
        sure = [(' / '.join(r['shape']), r['ess'][0]['name']) for r in rows if r['ess'] and r['ess'][0]['ok']]
        self.assertEqual(sure, [('Носит Метку Владыки Бездны', 'Сущность Бездны'),
                                ('N% увеличение эффективности расхода маны', 'Экспансивный сплав'),
                                ('N% увеличение рунического барьера', 'Державный сплав')])
        self.assertEqual((rows[-1]['shape'], rows[-1]['busy']), (['+N к максимуму здоровья'], '+45 к максимуму здоровья'))
        self.assertEqual([(g['name'], g['n']) for g in b['sides']['P']['bone']['grades']], [
            ('Обглоданное ребро', 64), ('Сохранившееся ребро', None), ('Древнее ребро', 40)])
        # шлем ур. 44: свойства владык (суффиксы) — с ур. 65, строки «один из трёх — свойство владыки» нет ни на одной стороне
        self.assertEqual([b['sides'][s]['bone']['liege'] for s in craftplan.SIDES], [False, False])
        self.assertEqual(b['sides']['P']['lords'], {'cls': 'Шлемы', 'other': 'S', 'lvl': 65, 'low': True})


class NewSetsTest(SetsTest):
    """Те же проверки на текущих данных игры 1.0."""
    new = True


NewSetsTest.pinned_world = False


class ServerCardTest(test_craftdesk.DeskCase):
    """Ответ «Крафта» несёт карточку предмета на столе (mods) рядом с «Верстаком» — в конце строки, вне головы лёгкого
    шага; лёгкий шаг новой копии — уже с карточкой нового предмета."""

    def test_craft_answer_and_light_step(self):
        c = self.cat
        page = c['craft']['pages']['Helmets_int']
        first = copy_text(c, 'Шлемы', 'Редкий', 'Проба', 'Gold Circlet', 44, [(tier_id(c, page, 'base_maximum_life', 40, 59), '')])
        self.assertTrue(self.app.take_copy(first, ts=300.0))
        data = json.loads(self.app.craft_json('ru'))
        self.assertEqual((data['mods']['at'], data['mods']['base'], data['mods']['free']), (300.0, 'Венец из золота', {'P': 2, 'S': 3}))
        self.assertNotIn('"mods"', self.app._last_craft['ru'][0])
        second = copy_text(c, 'Амулеты', 'Редкий', 'Проба', 'Lunar Amulet', 70)
        self.assertTrue(self.app.take_copy(second, ts=310.0))
        light = json.loads(self.app.craft_light('ru'))
        self.assertTrue(light['table']['pending'])
        self.assertEqual((light['mods']['at'], light['mods']['base']), (310.0, 'Лунный амулет'))
        en = json.loads(self.app.craft_json('en'))
        self.assertEqual(en['mods']['base'], 'Lunar Amulet')
        self.assertFalse(CYR.search(json.dumps(en['mods'], ensure_ascii=False)))


class NewServerCardTest(ServerCardTest):
    new = True


# --- сторона «Гнёзда» (задание 7 работы «Возможные свойства», часть Б) ---------------------------------------------------

# именные руны главного списка посоха: падают в зонах с 65-го уровня, предел — одна («Руна дикости тана Гирта» — с числами
# части А: nums [25, 2], «#» в написании один)
NAMED_STAFF = ("Hedgewitch Assandra's Rune of Wisdom", "Saqawal's Rune of the Sky", "Fenumus' Rune of Agony",
               "Thane Girt's Rune of Wildness")
STAFF_ZONE = ['Desert Rune', 'Glacial Rune', 'Storm Rune', 'Iron Rune', 'Body Rune', 'Mind Rune', 'Rebirth Rune', 'Inspiration Rune',
              'Stone Rune', 'Robust Rune', 'Adept Rune', 'Resolve Rune'] + list(NAMED_STAFF)


class Hero:
    """Герой слоя socket_hero для проверок без сервера: с какого уровня ему падают предметы (ilvl), уровень героя, был ли он
    в зоне ядер душ (правило dropZones — как Desk.falls); где начнёт — «с ур. N» (слова Desk.drop_where — в
    ServerSocketsTest, на настоящем Desk)."""

    def __init__(self, cat, ilvl, level, chaos=False):
        self.cat, self.ilvl, self.level, self.chaos = cat, ilvl, level, chaos
        self.kinds = {a.get('name'): a.get('type') for a in cat['augments'].values()}

    def falls(self, name):
        zones = craftplan.rules(self.cat).get('dropZones') or {}
        return craftplan.falls(self.cat, name, self.ilvl) and (self.kinds.get(name) not in zones or self.chaos)

    def drop_where(self, lv):
        return 'с ур. %d' % lv


def sock_of(cat, base_en, lang='ru'):
    """Сторона «Гнёзда» базы (socket_rows по её классу и меткам)."""
    b = craftplan.base_named(cat, base_en)
    return modsref.socket_rows(cat, b['class'], b['tags'], lang)


def fam(side, en):
    """Род вставки стороны по английскому имени рода: (строка, род)."""
    return next((r, x) for r in side['rows'] for x in r['lines'] if x['en'] == en)


def steps(x, now=None):
    """Ступени рода: [(ступень, числа)] — все, только падающие (now=True) или ещё не падающие (now=False)."""
    return [(g['g'], g['v']) for g in x['grades'] if now is None or g['now'] == now]


def where(x):
    """Ступени рода, что ещё не падают: [(ступень, числа, где начнёт)] — старшая первой."""
    return [(g['g'], g['v'], g['where']) for g in x['grades'] if not g['now']]


class SocketsTest(unittest.TestCase):
    """Сторона «Гнёзда» на данных игры 1.0 (каталог test_craftdesk.current): набор вставок по классу, ступени и «выше»,
    герой на 5-м, 52-м уровне и на картах, ядра душ до и после захода в их зону, руны видения, предел, группы и порядок,
    вставки-тексты и вставки без чисел, числа без деления, поля договора К1 и К3. Числа вечернего посоха — макета 9
    (work/mods/mock4, утверждён автором 17.12)."""

    def setUp(self):
        if not pinned.new_world():
            self.skipTest(pinned.NEW_WORLD)
        self.cat = test_craftdesk.current()
        if self.cat is None:
            self.skipTest('нет каталога с частью о крафте')

    def count(self, side, group):
        return sum(len(x['grades']) for r in side['rows'] if r['group'] == group for x in r['lines'])

    def test_inserts_by_class(self):
        """Что встаёт в гнёзда — по классу и меткам базы (gamedata.augment_fits): посох и жезл — руны, ядра душ, идолы;
        скипетр — 32 идола (с 1.0.1 — и Bat Idol); шлем — ещё глаза Бездны и сгущённый туман, нательный доспех — глаза; сапоги — «Руна погони
        Фаррул: 5%», предел 1; одноручный топор (страницы весов нет) — тоже; кольцо — гнёзд у класса не бывает."""
        cat = self.cat
        staff = sock_of(cat, 'Rending Staff')
        self.assertEqual((staff['kinds'], self.count(staff, 'core'), self.count(staff, 'idol')), (['rune', 'core', 'idol'], 18, 3))
        self.assertEqual(sock_of(cat, 'Withered Wand')['kinds'], ['rune', 'core', 'idol'])
        self.assertEqual(self.count(sock_of(cat, 'Wrath Sceptre'), 'idol'), 32)
        self.assertEqual(sock_of(cat, 'Gold Circlet')['kinds'], ['rune', 'core', 'idol', 'eye', 'mist'])
        self.assertEqual(sock_of(cat, 'Silk Robe')['kinds'], ['rune', 'core', 'idol', 'eye'])
        row, chase = fam(sock_of(cat, 'Feathered Sandals'), "Farrul's Rune of the Chase")
        self.assertEqual((row['group'], steps(chase), chase['grades'][0]['limit'], chase['grades'][0]['drop']),
                         ('zone', [(None, ['5%'])], 1, 65))
        axe = next(b for b in cat['bases'].values() if b['class'] == 'One Hand Axe')
        self.assertIsNone(craftplan.page_of(cat, axe))
        self.assertEqual(sock_of(cat, axe['name'])['kinds'], ['rune', 'core', 'idol'])
        self.assertEqual(sock_of(cat, 'Cultist Bow')['kinds'], ['rune', 'core', 'idol'])
        ring = item_of(cat, copy_text(cat, 'Кольца', 'Редкий', 'Проба', 'Iron Ring', 44))
        self.assertIsNone(modsref.block(cat, ring)['sockets'])

    def test_steps_and_higher_on_the_mock_staff(self):
        """Вечерний посох, герой 52-го уровня, падают предметы ур. 53, в зоне ядер был: числа макета 9. Падает — старшая
        первой; не падает — «выше»: у ступени из зон — где начнёт (уровень выпадения), безупречной — без «где» (её делают)."""
        cat = self.cat
        side = modsref.socket_hero(sock_of(cat, 'Rending Staff'), Hero(cat, 53, 52, chaos=True))
        for en in ('Desert Rune', 'Glacial Rune', 'Storm Rune'):
            x = fam(side, en)[1]
            self.assertEqual((steps(x, True), where(x)), ([('greater', ['16%']), ('normal', ['14%']), ('lesser', ['12%'])],
                                                          [('perfect', ['18%'], None)]), en)
        iron = fam(side, 'Iron Rune')[1]
        self.assertEqual((steps(iron, True), where(iron)), ([('greater', ['50%']), ('normal', ['40%']), ('lesser', ['25%'])],
                                                            [('perfect', ['60%'], None)]))
        for en, now, higher in (('Body Rune', ['+45', '+30'], [('perfect', ['+75'], None), ('greater', ['+60'], 'с ур. 57')]),
                                ('Mind Rune', ['+60', '+45'], [('perfect', ['+90'], None), ('greater', ['+75'], 'с ур. 57')]),
                                ('Rebirth Rune', ['8%', '6%'], [('perfect', ['12%'], None), ('greater', ['10%'], 'с ур. 62')]),
                                ('Inspiration Rune', ['25%', '20%'], [('perfect', ['35%'], None), ('greater', ['30%'], 'с ур. 62')]),
                                ('Stone Rune', ['12%', '10%'], [('perfect', ['16%'], None), ('greater', ['14%'], 'с ур. 59')])):
            x = fam(side, en)[1]
            self.assertEqual(([v[0] for _g, v in steps(x, True)], where(x)), (now, higher), en)
        for en in ('Robust Rune', 'Adept Rune', 'Resolve Rune'):
            x = fam(side, en)[1]
            self.assertEqual((steps(x, True), where(x)), ([('greater', ['+12']), ('normal', ['+9']), ('lesser', ['+6'])],
                                                          [('perfect', ['+15'], None)]), en)
        self.assertEqual([(where(fam(side, en)[1]), fam(side, en)[0]['live']) for en in NAMED_STAFF],
                         [([(None, ['+1'], 'с ур. 65')], False), ([(None, ['7%'], 'с ур. 65')], False),
                          ([(None, ['13%'], 'с ур. 65')], False), ([(None, ['25%'], 'с ур. 65')], False)])
        vizoma = fam(side, 'Soul Core of Vizoma')
        self.assertEqual((vizoma[0]['group'], vizoma[0]['live'], steps(vizoma[1], True)), ('core', True, [(None, ['20%'])]))
        self.assertEqual(steps(fam(side, 'Idol of the Pharisee')[1]), [(None, ['2%', '30%'])])

    def test_hero_on_level_5_52_and_maps(self):
        """Герой на 5-м уровне — живы малые руны с уровнем выпадения 5 (пустыни, ледника, шторма, железа, мощи,
        искусности, решительности); на 52-м — живы двенадцать родов; на картах (ур. 70) живы и именные руны, а
        безупречная — всё ещё «выше»: её не находят, а делают."""
        cat = self.cat
        side = sock_of(cat, 'Rending Staff', 'en')
        live = lambda s: [r['lines'][0]['en'] for r in s['rows'] if r['live'] and r['group'] == 'zone']    # noqa: E731
        low = modsref.socket_hero(side, Hero(cat, 5, 5))
        self.assertEqual(live(low), ['Desert Rune', 'Glacial Rune', 'Storm Rune', 'Iron Rune', 'Robust Rune', 'Adept Rune',
                                     'Resolve Rune'])
        self.assertEqual(steps(fam(low, 'Desert Rune')[1], True), [('lesser', ['12%'])])
        self.assertEqual(where(fam(low, 'Body Rune')[1]), [('perfect', ['+75'], None), ('greater', ['+60'], 'с ур. 57'),
                                                           ('normal', ['+45'], 'с ур. 37'), ('lesser', ['+30'], 'с ур. 11')])
        mid = modsref.socket_hero(side, Hero(cat, 53, 52))
        self.assertEqual(live(mid), STAFF_ZONE[:12])
        maps = modsref.socket_hero(side, Hero(cat, 70, 70))
        self.assertEqual(live(maps), STAFF_ZONE)
        self.assertEqual([g['g'] for g in fam(maps, 'Desert Rune')[1]['grades'] if not g['now']], ['perfect'])
        self.assertTrue(all(g['where'] is None for r in maps['rows'] for x in r['lines'] for g in x['grades']))
        # уровень героя ниже требуемого вставкой — не падает, хоть уровень выпадения и пройден
        young = modsref.socket_hero(side, Hero(cat, 70, 40))
        self.assertEqual([fam(young, en)[0]['live'] for en in NAMED_STAFF], [False] * len(NAMED_STAFF))

    def test_soul_cores_before_and_after_their_zone(self):
        """Ядра душ падают только в Испытании хаоса (правило dropZones): герой там не был — серые, был — живы те, чей
        уровень выпадения пройден; «где начнёт» у ядер не пишется — зона одна, она в подзаголовке группы (only)."""
        cat = self.cat
        side = sock_of(cat, 'Rending Staff')
        self.assertEqual(side['only'], {'core': 'Испытание Хаоса (The Trial of Chaos)'})
        cores = lambda s: [r['live'] for r in s['rows'] if r['group'] == 'core']      # noqa: E731
        before = modsref.socket_hero(side, Hero(cat, 53, 52))
        after = modsref.socket_hero(side, Hero(cat, 53, 52, chaos=True))
        self.assertEqual((sum(cores(before)), sum(cores(after)), len(cores(after))), (0, 1, 18))
        self.assertTrue(all(g['where'] is None for r in before['rows'] if r['group'] == 'core' for x in r['lines'] for g in x['grades']))
        on_maps = modsref.socket_hero(side, Hero(cat, 70, 70, chaos=True))
        self.assertEqual(sum(cores(on_maps)), 18)

    def test_what_cannot_be_obtained_and_limits(self):
        """Руны видения не показываются нигде (потолок выпадения 0 у малой, обычной и большой; «Vision Runes can no longer be
        obtained») — с безупречной; предел — у именных рун (craft.sockets.limit), у основных родов его нет."""
        cat = self.cat
        self.assertTrue(any('Vision Rune' in (a.get('name') or '') for a in cat['augments'].values()))
        for base in ('Rending Staff', 'Gold Circlet', 'Feathered Sandals', 'Silk Robe', 'Cultist Bow'):
            names = [g['en'] for r in sock_of(cat, base, 'en')['rows'] for x in r['lines'] for g in x['grades']]
            self.assertFalse([n for n in names if 'Vision Rune' in n], base)
        staff = sock_of(cat, 'Rending Staff', 'en')
        zone = [x for r in staff['rows'] if r['group'] == 'zone' for x in r['lines']]
        self.assertEqual({x['en']: x['grades'][0]['limit'] for x in zone if x['grades'][0]['g'] is None}, dict.fromkeys(NAMED_STAFF, 1))
        self.assertTrue(all(g['limit'] is None for x in zone if x['grades'][0]['g'] for g in x['grades']))
        # предел всех вставок с пределом (часть А): ядро Визомы, идолы — «максимум 1»; общий предел рода — в данных (family)
        self.assertEqual([fam(staff, en)[1]['grades'][0]['limit'] for en in ('Soul Core of Vizoma', 'Idol of the Pharisee')], [1, 1])
        legacy = [g['family'] for r in staff['rows'] for x in r['lines'] for g in x['grades'] if g['family']]
        self.assertTrue(legacy and all(f['en'] in ("Aldur's Legacy", 'Ancient Augment') for f in legacy))

    def test_groups_order_and_how_perfect_is_made(self):
        """Главный список — роды из списка зон (с безупречной ступенью), порядок таблицы вставок игры; живые — выше, в том же
        порядке; прочее — группами видов. Безупречную делают Мастерской руной из большой (made: by, from, to)."""
        cat = self.cat
        pure = sock_of(cat, 'Rending Staff', 'en')
        ns = [r['n'] for r in pure['rows']]
        self.assertEqual(ns, sorted(ns))
        self.assertEqual(sorted({r['group'] for r in pure['rows']}), ['core', 'idol', 'rune', 'zone'])
        side = modsref.socket_hero(pure, Hero(cat, 53, 52, chaos=True))
        zone = [r for r in side['rows'] if r['group'] == 'zone']
        self.assertEqual([r['lines'][0]['en'] for r in zone], STAFF_ZONE)
        self.assertEqual([r['live'] for r in zone], [True] * 12 + [False] * 4)
        self.assertEqual((pure['made']['by']['en'], pure['made']['from'], pure['made']['to']), ('Masterwork Rune', 'greater', 'perfect'))
        made = [x['en'] for r in pure['rows'] for x in r['lines'] if any(g['made'] for g in x['grades'])]
        self.assertEqual(made, STAFF_ZONE[:12])
        self.assertTrue(all(r['group'] == 'zone' for r in pure['rows'] for x in r['lines'] if any(g['made'] for g in x['grades'])))

    def test_text_inserts_and_inserts_without_numbers(self):
        """Вставка-текст (написание без «#») — строкой как есть: руны Альдура; «Мастерская руна» — не строка списка (ею делают
        безупречную ступень: блок «Безупречные руны», дополнение 5). Чисел у строки больше, чем «#», — лишние пишет текст
        написания («Руна дикости тана Гирта»: nums [25, 2] — «… выпустить 2 дополнительных снаряда»). Числа вставок — как в
        таблице игры, без деления «на десять тысяч» (у «Идола фарисея» 2%, не 0.02%); отрицательное — вариантом «наоборот»
        без знака («N% уменьшение максимума маны»)."""
        cat = self.cat
        side = sock_of(cat, 'Rending Staff')
        names = {x['en'] for r in side['rows'] for x in r['lines']}
        self.assertNotIn('Masterwork Rune', names)
        self.assertEqual(side['made']['by']['en'], 'Masterwork Rune')
        self.assertEqual(fam(side, 'Passion of Aldur')[0]['shape'], ['Преобразует все свойства холода и молнии на предмете в такие же свойства огня'])
        wild = fam(side, "Thane Girt's Rune of Wildness")
        self.assertEqual((wild[0]['shape'], steps(wild[1])),
                         (['Умения чар с N% шансом могут выпустить 2 дополнительных снаряда'], [(None, ['25%'])]))
        pharisee = fam(side, 'Idol of the Pharisee')
        self.assertEqual((pharisee[0]['shape'], steps(pharisee[1])),
                         (['Наносит N% от урона в виде дополнительного физического урона за каждые десять процентов недостающей маны',
                           'N% уменьшение максимума маны'], [(None, ['2%', '30%'])]))

    def test_contract_fields(self):
        """Поля договора с частью А задания 7 на малом своём каталоге (копия нынешнего; правило К1 — дополнение 5). К1:
        nums — все числа строки текста игры, «#» берёт nums по порядку, а с augmentFill языка — по его номерам; чисел больше,
        чем «#», — лишние пишет текст написания; номер вне nums — на этом языке не записать (по-английски, потом text
        дословно); ключ из augmentOff языка — так же; отрицательное число (любое) — вариантом «наоборот» без знака, если он у
        строки есть, иначе минус в числе и тип без «+»; категория без строк — text целиком. К2: род общего предела — в данных
        ступени (family), число — тот же limit. К3: правило craft.rules.sockets.made {by, from, to} читается."""
        base = self.cat
        fire = 'non_skill_base_all_damage_%_to_gain_as_fire'

        def catalog(change):
            cat = dict(base, augments=copy.deepcopy(base['augments']), lang=dict(base['lang']))
            cat['lang']['ru'], cat['lang']['en'] = dict(base['lang']['ru']), dict(base['lang']['en'])
            sockets = dict(base['craft']['sockets'], limit=dict(base['craft']['sockets']['limit']))
            cat['craft'] = dict(base['craft'], sockets=sockets, rules=dict(base['craft']['rules']))
            change(cat, {a['name']: a for a in cat['augments'].values()})
            return cat

        def staff(cat, en, lang='ru'):
            return fam(sock_of(cat, 'Rending Staff', lang), en)

        def k1(cat, aug):
            on = lambda name: aug[name]['on']['Wand or Staff']      # noqa: E731
            on('Greater Desert Rune').update(nums=[[5, 99]])         # «#» один, чисел два — пишется первое
            on('Desert Rune').update(nums=[[-10, -10]], fmt=['+#%'])  # отрицательное, у ru есть «наоборот», у en — нет
            on('Lesser Desert Rune').update(nums=[[3, 12]])          # augmentFill ru — второе число
            on('Perfect Desert Rune').update(nums=[[18, 18]])
            cat['lang']['ru']['less'] = dict(base['lang']['ru']['less'], **{fire: ['Наносит на #% меньше урона в виде урона от огня']})
            cat['lang']['ru']['augmentFill'] = {fire: [1]}
        cat = catalog(k1)
        self.assertEqual(steps(staff(cat, 'Desert Rune')[1]), [('perfect', ['18%']), ('greater', ['99%']), ('normal', ['10%']),
                                                               ('lesser', ['12%'])])
        self.assertEqual(steps(staff(cat, 'Desert Rune', 'en')[1]), [('perfect', ['18%']), ('greater', ['5%']), ('normal', ['-10%']),
                                                                     ('lesser', ['3%'])])
        # тип строки — от старшей ступени; «+» у отрицательного не ставится (fmt «+#%»): тип ru — вариант «наоборот»
        one = lambda cat, lang: modsref._insert_text(modsref.game_of(cat, lang), {'lines': [fire], 'nums': [[-10, -10]], 'fmt': ['+#%']}, {})  # noqa: E731
        self.assertEqual(one(cat, 'ru'), (['Наносит на N% меньше урона в виде урона от огня'], ['10%']))
        self.assertEqual(one(cat, 'en'), (['Gain N% of Damage as Extra Fire Damage'], ['-10%']))
        self.assertEqual(modsref._insert_text(modsref.game_of(cat, 'en'), {'lines': [fire], 'nums': [[10]], 'fmt': ['+#%']}, {}),
                         (['Gain +N% of Damage as Extra Fire Damage'], ['+10%']))

        # номер augmentFill вне nums — по-русски не записать: по-английски (там своего augmentFill нет — первое число)
        def outside(cat, aug):
            cat['lang']['ru']['augmentFill'] = {fire: [5]}
        row = staff(catalog(outside), 'Desert Rune')
        self.assertEqual((row[0]['shape'], steps(row[1])[1]), (['Gain N% of Damage as Extra Fire Damage'], ('greater', ['16%'])))

        # строка из augmentOff языка страницы — по-английски; из английского тоже — text дословно
        def off(cat, aug):
            cat['lang']['ru']['augmentOff'] = [fire]
        row = staff(catalog(off), 'Desert Rune')
        self.assertEqual((row[0]['shape'], steps(row[1])[1]), (['Gain N% of Damage as Extra Fire Damage'], ('greater', ['16%'])))

        def both(cat, aug):
            cat['lang']['ru']['augmentOff'] = cat['lang']['en']['augmentOff'] = [fire]
            for name, n in (('Perfect Desert Rune', 18), ('Greater Desert Rune', 16), ('Desert Rune', 14), ('Lesser Desert Rune', 12)):
                aug[name]['on']['Wand or Staff']['text'] = ['Gain %d%% of Damage as Extra Fire Damage' % n]
        row = staff(catalog(both), 'Desert Rune')
        self.assertEqual((row[0]['shape'], steps(row[1])[1]), (['Gain 18% of Damage as Extra Fire Damage'], ('greater', [''])))

        # категория без строк (lines пуст) — text целиком; без text её нет (Идол лисы у нательного доспеха)
        def whole(cat, aug):
            body = aug['Fox Idol']['on']['Body Armour']
            body.update(lines=[], text='Gain 10% of Armour as extra Evasion\nIdol line two')
        row = fam(sock_of(catalog(whole), 'Silk Robe', 'en'), 'Fox Idol')
        self.assertEqual((row[0]['group'], row[0]['shape'], steps(row[1])),
                         ('idol', ['Gain 10% of Armour as extra Evasion', 'Idol line two'], [(None, ['', ''])]))

        def no_text(cat, aug):
            aug['Fox Idol']['on']['Body Armour'].update(lines=[], text=None)
        self.assertNotIn('Fox Idol', {x['en'] for r in sock_of(catalog(no_text), 'Silk Robe', 'en')['rows'] for x in r['lines']})

        def k2k3(cat, aug):
            cat['craft']['sockets'].update(family={"Saqawal's Rune of the Sky": 'AldursLegacy'},
                                           familyName={'AldursLegacy': "Aldur's Legacy"})
            cat['craft']['rules']['sockets'] = dict(base['craft']['rules']['sockets'],
                                                    made={'by': "Artificer's Orb", 'from': 'Greater', 'to': 'Perfect'})
        side = sock_of(catalog(k2k3), 'Rending Staff')
        sky = fam(side, "Saqawal's Rune of the Sky")[1]['grades'][0]
        self.assertEqual((sky['limit'], sky['family']), (1, {'id': 'AldursLegacy', 'name': 'Наследие Альдура', 'en': "Aldur's Legacy"}))
        self.assertIsNone(fam(side, "Fenumus' Rune of Agony")[1]['grades'][0]['family'])
        self.assertEqual(side['made']['by']['en'], "Artificer's Orb")
        self.assertEqual(sock_of(base, 'Rending Staff', 'en')['made']['by']['en'], 'Masterwork Rune')

    def test_rule_k1_text_numbers_and_sign(self):
        """Уточнение 2 к дополнению 5: элемент augmentFill — целое (номер числа стата в nums: «N» в типе, число справа) или
        строка (число самого текста языка: в тип как есть, справа не идёт); «+» из fmt — у «#», что берёт nums[0], хоть он и
        не первый; «наоборот» — без знака только числа nums, строки — как есть; справа — только числа статов, между двумя —
        слова написания, а если между ними число самого текста — « · ». Слой языка — свой, малый."""
        game = types.SimpleNamespace(lang='de', cat=None, pack={
            'stats': {'ward': ['# zu Ausweichwert pro # maximaler Runenschutz'], 'every': ['Every # seconds, gain #% for # seconds'],
                      'two': ['# to # per # Strength'], 'adds': ['Adds # to # Fire Damage']},
            'less': {'ward': ['# weniger Ausweichwert pro # maximaler Runenschutz']}})
        line = modsref._insert_line
        self.assertEqual(line(game, 'ward', [3, 10], True, [0, '10']), ('+N zu Ausweichwert pro 10 maximaler Runenschutz', '+3'))
        self.assertEqual(line(game, 'ward', [-3, 10], True, [0, '10']), ('N weniger Ausweichwert pro 10 maximaler Runenschutz', '3'))
        self.assertEqual(line(game, 'every', [4, 20, 2], True, ['4', 1, '2']), ('Every 4 seconds, gain N% for 2 seconds', '20%'))
        self.assertEqual(line(game, 'every', [20, 4, 2], True, ['4', 0, '2']), ('Every 4 seconds, gain +N% for 2 seconds', '+20%'))
        self.assertEqual(line(game, 'adds', [6, 9], False), ('Adds N to N Fire Damage', '6 to 9'))
        self.assertEqual(line(game, 'two', [1, 2], False, [0, 1, '10']), ('N to N per 10 Strength', '1 to 2'))
        self.assertEqual(line(game, 'two', [1, 2], False, [0, '10', 1]), ('N to 10 per N Strength', '1 · 2'))
        self.assertIsNone(line(game, 'ward', [3], True, [0, 1]))
        self.assertIsNone(line(game, 'ward', [3, 10], True, [0]))

    def test_every_line_by_rule_k1(self):
        """Стык с частью А на настоящем каталоге (дополнение 5, п. 2): у ru каждая строка вставки, ключа которой нет в
        augmentOff языка, записана по-русски (правилом К1, с augmentFill); у en числа каждой записанной строки — те же и в том
        же порядке, что в тексте игры (text), а где в text цифр нет (игра пишет значение словами: «an additional Arrow») —
        числам nums (уточнение к дополнению 5: тип «…fire N additional Arrows» и «1» справа — верная запись), а написание без
        «#» пишется как есть, без чисел (правило К1, п. 4: «Can roll Chronomancy modifiers» при nums [1]). Слова в
        единственном или множественном числе не сверяются. Каталог без полей части А — пропуск."""
        cat = self.cat
        if not any('nums' in body for a in cat['augments'].values() for body in (a.get('on') or {}).values()):
            self.skipTest('в каталоге нет полей части А (К1)')
        ru, en = modsref.game_of(cat, 'ru'), modsref.game_of(cat, 'en')
        number = re.compile(r'\d+(?:\.\d+)?')
        hole = re.compile(r'(?<![A-Za-z])N(?![A-Za-z])')
        not_ru, wrong_en, lines = [], [], 0
        for a in cat['augments'].values():
            for c, body in (a.get('on') or {}).items():
                fmts = body.get('fmt') or []
                for n, key in enumerate(body.get('lines') or ()):
                    lines += 1
                    nums = body['nums'][n]
                    plus = str(fmts[n]).startswith('+') if n < len(fmts) and isinstance(fmts[n], str) else False
                    if key not in (ru.pack.get('augmentOff') or ()):
                        if modsref._insert_line(ru, key, nums, plus, (ru.pack.get('augmentFill') or {}).get(key)) is None:
                            not_ru.append((a['name'], c, key))
                    if key in (en.pack.get('augmentOff') or ()):
                        continue
                    got = modsref._insert_line(en, key, nums, plus, (en.pack.get('augmentFill') or {}).get(key))
                    if got is None:
                        wrong_en.append((a['name'], c, key, 'не записать'))
                        continue
                    shape, value = got
                    numbers = iter(number.findall(value))
                    written = hole.sub(lambda m: next(numbers, '?'), shape)
                    have, want = number.findall(written), number.findall(body['text'][n])
                    if not want and have:
                        want = [modsref._number(abs(v)) for v in nums][:len(have)]
                    if have != want:
                        wrong_en.append((a['name'], c, key, written, body['text'][n]))
        self.assertGreater(lines, 500)
        self.assertEqual(not_ru, [], 'по-русски не записаны строки вне augmentOff')
        self.assertEqual(wrong_en, [], 'числа английской строки не равны числам текста игры')

    def test_plain_data_and_no_hero(self):
        """Чистая функция — простые данные (JSON), без слоя героя; слой без героя — всё «не падает», без «где»."""
        cat = self.cat
        side = sock_of(cat, 'Gold Circlet')
        json.dumps(side, ensure_ascii=False)
        self.assertFalse([g for r in side['rows'] for x in r['lines'] for g in x['grades'] if 'now' in g])
        bare = modsref.socket_hero(side, None)
        self.assertFalse([r for r in bare['rows'] if r['live']])
        self.assertFalse([g for r in bare['rows'] for x in r['lines'] for g in x['grades'] if g['now'] or g['where']])
        self.assertEqual([r['n'] for r in bare['rows']], [r['n'] for r in side['rows']])

    def test_sockets_of_the_item(self):
        """Гнёзда предмета «Верстака»: у посоха без гнёзд — 0, свободных 0, Сфера астромантии добавит 2; два гнезда, в одном
        руна (обычная руна железа: 40% — одна руна, строку не прочесть двумя) — свободно 1, добавить нельзя (предел посоха
        — 2)."""
        cat = self.cat
        bare = modsref.block(cat, item_of(cat, copy_text(cat, 'Посохи', 'Редкий', 'Проба', 'Rending Staff', 48)))
        k = bare['sockets']
        self.assertEqual((k['have'], k['free'], k['add'], k['orb']['en'], k['orb']['drop']), (0, 0, 2, "Artificer's Orb", 5))
        worn = modsref.block(cat, item_of(cat, copy_text(cat, 'Посохи', 'Редкий', 'Проба', 'Rending Staff', 48,
                                                         extra=[['Гнезда: S S'], ['40% увеличение урона от чар (rune)']])))
        self.assertEqual((worn['sockets']['have'], worn['sockets']['free'], worn['sockets']['add']), (2, 1, 0))


class ServerSocketsTest(test_craftdesk.DeskCase):
    """Память карточки (server.mods_card) не держит вчерашнего героя (задание 7, правило 7): тот же посох на столе, герой
    идёт дальше — из кампании в Испытание хаоса (ур. 38: ядро Визомы живое), потом на карту 72-го уровня с 70-м уровнем
    (именные руны живые) — сторона это показывает без новой копии; лёгкий шаг новой копии — со слоем героя последнего
    посчитанного состояния. Данные игры 1.0; герой — лог test_server.LOG (кампания), дальше — строками лога."""
    new = True
    orb = True
    log_text = test_craftdesk.test_server.LOG

    def go(self, *lines):
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write(''.join(lines))
        self.app.tick()             # проход цикла чтения: лог дочитан, состояние новое

    def test_hero_changes_without_a_new_copy(self):
        c = self.cat
        self.assertTrue(self.app.take_copy(copy_text(c, 'Посохи', 'Редкий', 'Проба', 'Rending Staff', 48), ts=400.0))
        named = lambda k: [(fam(k, en)[0]['live'], where(fam(k, en)[1])[0][2] if where(fam(k, en)[1]) else None)    # noqa: E731
                           for en in NAMED_STAFF]
        core = lambda k: fam(k, 'Soul Core of Vizoma')[0]['live']        # noqa: E731
        first = json.loads(self.app.craft_json('ru'))
        self.assertLess(first['drop']['ilvl'], 35)
        self.assertEqual((first['mods']['at'], named(first['mods']['sockets']), core(first['mods']['sockets'])),
                         (400.0, [(False, 'с карт T1')] * len(NAMED_STAFF), False))
        self.go('2026/11/11 21:20:00 1 a [DEBUG Client 1] Generating level 38 area "G3_10" with seed 5\n',
                '2026/11/11 21:20:01 1 a [INFO Client 1] [SCENE] Set Source [Испытание Хаоса]\n')
        chaos = json.loads(self.app.craft_json('ru'))
        self.assertEqual((chaos['drop']['ilvl'], chaos['mods']['at']), (38, 400.0))
        self.assertEqual((named(chaos['mods']['sockets']), core(chaos['mods']['sockets'])), ([(False, 'с карт T1')] * len(NAMED_STAFF), True))
        self.go('2026/11/11 22:00:00 1 a [DEBUG Client 1] Generating level 72 area "MapTrialRuins" with seed 9\n',
                '2026/11/11 22:00:01 1 a [INFO Client 1] [SCENE] Set Source [Пробные руины]\n',
                '2026/11/11 22:05:00 1 a [INFO Client 1] : Проба (Чародейка) достигает 70 уровня\n')
        maps = json.loads(self.app.craft_json('ru'))
        self.assertEqual((maps['drop']['ilvl'], maps['mods']['at']), (72, 400.0))
        self.assertEqual((named(maps['mods']['sockets']), core(maps['mods']['sockets'])), ([(True, None)] * len(NAMED_STAFF), True))
        self.assertEqual((maps['mods']['sockets']['orb']['now'], maps['mods']['sockets']['orb']['where']), (True, None))
        # лёгкий шаг новой копии: сторона «Гнёзда» нового предмета — с героем последнего посчитанного состояния
        self.assertTrue(self.app.take_copy(copy_text(c, 'Посохи', 'Редкий', 'Проба', 'Rending Staff', 50), ts=410.0))
        light = json.loads(self.app.craft_light('ru'))['mods']
        self.assertEqual((light['at'], named(light['sockets']), core(light['sockets'])), (410.0, [(True, None)] * len(NAMED_STAFF), True))


if __name__ == '__main__':
    unittest.main()
