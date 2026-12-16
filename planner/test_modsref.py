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

Запуск: python -X utf8 -m unittest planner.test_modsref"""
import json
import os
import re
import sys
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
        """Осквернён, уникальный, не опознан, класса без страницы весов, «Верстак» пуст — карточка без списка, причина
        кодом."""
        c = self.cat
        corrupted = modsref.block(c, self.helmet(extra=[['Осквернено']]))
        self.assertEqual(corrupted['dead'], 'corrupted')
        self.assertNotIn('sides', corrupted)
        self.assertEqual(corrupted['base'], 'Венец из золота')
        self.assertEqual(modsref.block(c, None)['dead'], 'empty')
        unique = item_of(c, 'Класс предмета: Шлемы\nРедкость: Уникальный\nПроба\nВенец из золота\n--------\nУровень предмета: 44\n')
        self.assertEqual(modsref.block(c, unique)['dead'], 'unique')
        hidden = item_of(c, 'Класс предмета: Шлемы\nРедкость: Редкий\nВенец из золота\n--------\nУровень предмета: 44\n--------\nНеопознано\n')
        self.assertEqual(modsref.block(c, hidden)['dead'], 'unidentified')
        bow = next(b for b in c['bases'].values() if b.get('class') == 'Bow')
        self.assertIsNone(craftplan.page_of(c, bow))
        nodata = item_of(c, copy_text(c, 'Луки', 'Редкий', 'Проба', bow['name'], 44))
        self.assertEqual(modsref.block(c, nodata)['dead'], 'nodata')

    def test_numbers_as_the_game_writes_them(self):
        """Таблица «в минуту» в строке «в секунду» — делённой на 60, до сотых (как в копии: «Регенерация 3.8(3.1-4)»);
        отрицательное — словом «наоборот» без знака («25% снижение требований…»)."""
        b = modsref.block(self.cat, self.helmet())
        regen = row_with(b, 'S', 'здоровья в секунду')
        self.assertTrue(all('.' in v[0] or v[0].replace('–', '').isdigit() for v in now(regen, 44)), now(regen, 44))
        self.assertIn('1–2', [v[0] for v in now(regen, 44)])
        less = row_with(b, 'S', 'снижение требований к характеристикам')
        self.assertTrue(all(not v[0].startswith(('-', '−')) for v in now(less, 44)), now(less, 44))
        self.assertTrue(all('снижение' in s for s in less['shape']))

    def test_permyriad_as_percent(self):
        """Таблица «на десять тысяч» (permyriad: похищение здоровья и маны) — процентом, как пишет игра («6–6.9%», не
        «600–690%»)."""
        game = craftplan.Game(self.cat)
        recs = [m for p in self.cat['craft']['pages'].values() for part in ('normal', 'essence', 'desecrated')
                for m in p.get(part) or () if any('permyriad' in x[0] for x in m.get('st') or ())]
        self.assertTrue(recs)
        for m in recs:
            sid, lo, hi = next(x for x in m['st'] if 'permyriad' in x[0])
            want = modsref._number(round(lo / 100.0, 2)) + ('' if lo == hi else '–' + modsref._number(round(hi / 100.0, 2))) + '%'
            self.assertIn(want, modsref.values(game, m), (m['id'], sid))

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


if __name__ == '__main__':
    unittest.main()
