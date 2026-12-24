# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Свойства «меньше — лучше»: меньше зарядов флакона за глоток, короче отравление на вас, слабее замедление. Игра держит такое
число с минусом, и окно сравнения звало пояс с «20% уменьшением» хуже пояса без него, а «20% увеличение» — «НАДЕТЬ» (нашлось
22.12.2026). Направление записано у каждого свойства (catalog/extra/stat-ways.json), в памяти число такого свойства — размер
уменьшения (gamedata.turn, itemstats.passport, heromodel.node_parts), и «больше — лучше» верно везде: в окне, у целей, в
«Крафте», у монет, самоцветов и вставок. Остальные свойства — как были: их число — число игры.
Запуск: python -m unittest planner.test_statways"""
import json
import os
import re
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import coins  # noqa: E402
import craftcore  # noqa: E402
import craftdesk  # noqa: E402
import craftplan  # noqa: E402
import gamedata  # noqa: E402
import heromodel  # noqa: E402
import herostats  # noqa: E402
import i18n  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import jewels  # noqa: E402
import modsref  # noqa: E402
import pinned  # noqa: E402
import test_coins  # noqa: E402
import test_craftdesk  # noqa: E402

ROOT = Path(HERE).parent
WAYS = json.loads((ROOT / 'catalog' / 'extra' / 'stat-ways.json').read_text(encoding='utf-8'))      # запись направлений
FLASK, CHARM, SLOW = 'flask_charges_used_+%', 'charm_charges_used_+%', 'base_slow_potency_+%'
APEX = 'ascendancy_chronomancer_apex_of_the_moment_base_slow_aura_value'
# Свойство -> (где носят, уменьшение, прибавка): строки русского клиента с числом на месте «{}», как их пишет игра 1.0
SAID = {
    FLASK: ('belt', '{}% уменьшение используемого количества зарядов флакона',
            '{}% увеличение используемого количества зарядов флакона'),
    CHARM: ('belt', '{}% уменьшение количества используемых зарядов оберегов',
            '{}% увеличение количества используемых зарядов оберегов'),
    SLOW: ('boots', '{}% ослабление влияния замедления от отрицательных эффектов на вас',
           '{}% усиление влияния замедления от отрицательных эффектов на вас'),
    'movement_speed_penalty_+%_while_performing_action': (
        'weapon', '{}% уменьшение штрафа к скорости передвижения при использовании умений во время движения',
        '{}% увеличение штрафа к скорости передвижения при использовании умений во время движения'),
    # строка мечей: страниц мечей в каталоге может не быть, и свойством предмета оно тогда не бывает (said)
    'movement_speed_penalty_+%_while_performing_ready_stance': (
        'weapon', '{}% уменьшение штрафа к скорости передвижения с оружием наизготовку',
        '{}% увеличение штрафа к скорости передвижения с оружием наизготовку'),
    'global_item_attribute_requirements_+%': (
        'amulet', '{}% уменьшение требований к характеристикам у снаряжения и камней умений',
        '{}% увеличение требований к характеристикам у снаряжения и камней умений'),
    'local_attribute_requirements_+%': (
        'boots', '{}% снижение требований к характеристикам', '{}% увеличение требований к характеристикам'),
    'self_bleed_duration_+%': (
        'body', '{}% уменьшение длительности кровотечения на вас', '{}% увеличение длительности кровотечения на вас'),
    'self_poison_duration_+%': (
        'body', '{}% уменьшение длительности отравления на вас', '{}% увеличение длительности отравления на вас'),
    'base_all_ailment_duration_on_self_+%': (
        'boots', '{}% уменьшение длительности состояний на вас', '{}% увеличение длительности состояний на вас'),
    # −20 игры — «быстрее»: задержка короче
    'curse_delay_+%': ('amulet', 'На {}% быстрее активация проклятия', 'На {}% медленнее активация проклятия'),
    'enemies_cursed_by_you_have_life_regeneration_rate_+%': (
        'amulet', '{}% снижение скорости регенерации здоровья проклятых вами целей',
        '{}% повышение скорости регенерации здоровья проклятых вами целей'),
    # строка — сама про замедление: другой у игры нет
    APEX: ('amulet', 'Враги в вашем присутствии  замедляются на {}%', None),
    'base_enemy_critical_strike_chance_+%_against_self': (
        'body', '{}% уменьшение шанса критического удара ударами по вам',
        '{}% увеличение шанса критического удара ударами по вам'),
    'curse_effect_on_self_+%': (
        'body', '{}% ослабление эффекта проклятий на вас', '{}% усиление эффекта проклятий на вас'),
    'slow_potency_+%_if_you_have_used_a_charm_recently': (
        'belt', '{}% уменьшение силы замедления у отрицательных эффектов на вас, если недавно вы использовали оберег',
        '{}% увеличение силы замедления у отрицательных эффектов на вас, если недавно вы использовали оберег'),
    'fishing_pool_consumption_+%': (
        'weapon', '{}% снижение потребляемой рыбы', '{}% увеличение потребляемой рыбы'),
}
# «Меньше» у них — правда хуже: у суффикса-монеты это цена («длительность яда на 20% меньше»)
PRICES = ('pathfinder_poison_duration_+%_final', 'local_jewel_small_passive_in_radius_effect_+%', 'base_life_leech_rate_+%')
BASES = {'belt': ('Пояса', 'Кожаный пояс'), 'boots': ('Сапоги', 'Грубые поножи'), 'body': ('Нательные доспехи', 'Ратное облачение'),
         'amulet': ('Амулеты', 'Лазурный амулет'), 'weapon': ('Скипетры', 'Гремящий скипетр')}
CLASSES = {'belt': 'Belt', 'boots': 'Boots', 'body': 'Body Armour', 'amulet': 'Amulet', 'weapon': 'Sceptre'}
LIFE = '+{} к максимуму здоровья'


def folders():
    """{версия: папка её каталога} — текущая и закреплённая за проверками 0.5.5.10; чего нет на диске — нет в списке."""
    out = {}
    base = ROOT / 'catalog' / 'data'
    try:
        now = (base / 'current.txt').read_text(encoding='utf-8').strip()
    except OSError:
        now = None
    for name, folder in ((now, base / now if now else None), (pinned.VERSION, pinned.folder())):
        if folder is not None and (folder / 'meta.json').is_file():
            out.setdefault(name, folder)
    return out


_CATS, _PROPS = {}, {}


def world(name):
    """Каталог версии name — как его читает программа (один на модуль: проверки его не меняют)."""
    if name not in _CATS:
        _CATS[name] = pinned.catalog() if name == pinned.VERSION else gamedata.load(ROOT / 'catalog' / 'data')
    return _CATS[name]


def props(cat):
    """(каталог, где свойства «меньше — лучше» и цены — статы плана, {код свойства: id стата}) — один на мир."""
    if id(cat) not in _PROPS:
        sids = {g: gamedata.prop_id(cat, g) for g in sorted(gamedata.less_better(cat)) + list(PRICES)}
        sids = {g: s for g, s in sids.items() if s}
        full, problems = gamedata.with_stats(cat, [], list(sids.values()))
        assert not problems, problems
        _PROPS[id(cat)] = (full, sids)
    return _PROPS[id(cat)]


def said(cat):
    """Строки списка — тех свойств, что в этих данных бывают строкой предмета, а значит и свойством плана."""
    mine = props(cat)[1]
    return {g: x for g, x in SAID.items() if g in mine}


def new_world():
    """Каталог данных 1.0 (в нём все свойства списка) или None."""
    if not pinned.new_world():
        return None
    return world(next(n for n in folders() if n != pinned.VERSION))


class WorldCase(unittest.TestCase):
    def setUp(self):
        self.worlds = [(n, world(n)) for n in folders()]
        if not self.worlds:
            self.skipTest('каталог данных игры не собран')

    def new(self):
        cat = new_world()
        if cat is None:
            self.skipTest(pinned.NEW_WORLD)
        return cat


class MemoryTest(WorldCase):
    """Каталог в памяти против своих файлов: перевёрнуты числа только этих свойств."""

    def test_only_these_numbers_turn(self):
        for name, folder in folders().items():
            cat, less = world(name), set(WAYS['less'])
            raw = {f: json.loads((folder / (f + '.json')).read_text(encoding='utf-8')) for f in ('mods', 'implicits', 'craft', 'jewels', 'augments')}
            seen = dict.fromkeys(raw, 0)

            def same(part, gid, was, now, at):
                self.assertEqual(len(was), len(now), at)
                if gid.rsplit(':', 1)[-1] in less:         # и в строке радиуса: «radius_notable:base_slow_potency_+%»
                    seen[part] += 1
                    want = [-x if isinstance(x, (int, float)) and x else x for x in reversed(was)]
                else:
                    want = list(was)
                self.assertEqual(list(now), want, (name, part, at, gid))
            for k, fam in raw['mods'].items():
                for was, now in zip(fam['mods'], cat['mods'][k]['mods']):
                    for gid, a, b in zip(fam['stats'], was['vals'], now['vals']):
                        same('mods', gid, a, b, was['id'])
            for k, rec in raw['implicits'].items():
                for gid, a, b in zip(rec.get('stats') or (), rec.get('vals') or (), cat['implicits'][k].get('vals') or ()):
                    same('implicits', gid, a, b, k)
            for part, pages, live in (('craft', raw['craft']['pages'], cat['craft']['pages']), ('jewels', {'': raw['jewels']}, {'': cat['jewels']})):
                for page, body in pages.items():
                    for sec, rows in body.items() if isinstance(body, dict) else ():
                        for was, now in zip(rows, live[page][sec]) if isinstance(rows, list) else ():
                            for a, b in zip((was.get('st') or ()) if isinstance(was, dict) else (), (now.get('st') or ()) if isinstance(now, dict) else ()):
                                self.assertEqual(a[0], b[0])
                                same(part, a[0], a[1:3], b[1:3], (page, sec, was.get('id')))
            for k, a in raw['augments'].items():
                for on, body in (a.get('on') or {}).items():
                    now = cat['augments'][k]['on'][on]
                    self.assertEqual(now.get('nums'), body.get('nums'), (name, k))
                    for gid, was, turned in zip(body.get('stats') or (), body.get('vals') or (), now.get('vals') or ()):
                        if body.get('nums'):
                            same('augments', gid, [was], [turned], (k, on))
                        else:                   # данные 0.5.5.10: числа строк не разобраны, уменьшение записано без минуса
                            self.assertEqual(turned, was, (name, k, on))
                            seen['augments'] += gid in less
            self.assertTrue(all(seen.values()), (name, seen))


class LineTest(WorldCase):
    """Строка предмета на языке клиента: уменьшение — плюс, прибавка — минус, и обратно — той же строкой игры."""

    def passport(self, cat, gid, text, lang):
        full, sids = props(cat)
        line = itemcopy.stat_line(text)
        item = {'lang': lang, 'rarity': 'rare', 'cls_id': 'Belt', 'plain': [],
                'mods': [{'kind': 'explicit', 'gen': 'suffix', 'fam': None, 'lines': [text], 'shapes': [line['shape']],
                          'values': [line['values']]}]}
        return itemstats.passport(full, item)['stats'].get(sids[gid])

    def test_russian_client_lines(self):
        cat = self.new()
        self.assertEqual(set(SAID), gamedata.less_better(cat))
        self.assertGreaterEqual(len(said(cat)), 16)
        for gid, (_slot, down, up) in SAID.items():
            for text, n in ((down.format(15), 15), (up and up.format(15), -15)):
                if text:
                    self.assertEqual(itemstats.game_line(cat, gid, n, 'ru'), text)
                    if gid in said(cat):
                        self.assertEqual(self.passport(cat, gid, text, 'ru'), n, text)

    def test_every_language(self):
        """Строка, которой программа называет уменьшение, на каждом языке читается обратно тем же числом; у прибавки слова другие."""
        for name, cat in self.worlds:
            mine = sorted(gamedata.less_better(cat) & set(props(cat)[1]))        # свойства строк аффиксов этой версии
            self.assertGreaterEqual(len(mine), 9, name)
            for lang in cat['lang']:
                for gid in mine:
                    down = itemstats.game_line(cat, gid, 15, lang)
                    self.assertIsNotNone(down, (name, lang, gid))
                    self.assertNotRegex(down, r'[-−]\s*15', (name, lang, gid))
                    self.assertEqual(self.passport(cat, gid, down, lang), 15, (name, lang, down))
                    up = itemstats.game_line(cat, gid, -15, lang)
                    if gid != APEX:
                        self.assertNotEqual(up, down, (name, lang, gid))
                        self.assertEqual(self.passport(cat, gid, up, lang), -15, (name, lang, up))

    def test_a_price_is_a_price(self):
        """«Длительность яда на 20% меньше» у монеты — минус двадцать, как у игры."""
        cat = self.new()
        self.assertEqual(self.passport(cat, PRICES[0], 'Длительность яда на 20% меньше', 'ru'), -20)
        self.assertEqual(self.passport(cat, PRICES[2], 'Здоровье похищается на 30% медленнее', 'ru'), -30)
        for gid in PRICES:
            self.assertEqual(gamedata.way(cat, gid), 1)

    def test_line_of_two_ways(self):
        """Строка из двух статов разного направления и строка радиуса: направление — у каждого числа своё."""
        cat = {'stats': {'lessBetter': ['b'], 'stats': {'sa': {'ids': ['a']}, 'sb': {'ids': ['b']}}, 'order': ['sa', 'sb']},
               'lang': {'xx': {'stats': {'a b': ['# up and # down']}, 'less': {}}}, 'bases': {}, 'mods': {}, 'classes': {}}
        item = {'lang': 'xx', 'rarity': 'rare', 'cls_id': 'Belt', 'plain': [],
                'mods': [{'kind': 'explicit', 'gen': 'suffix', 'fam': None, 'lines': ['5 up and 7 down'], 'shapes': ['# up and # down'],
                          'values': [[5, 7]]}]}
        self.assertEqual(itemstats.passport(cat, item)['stats'], {'sa': 5, 'sb': -7})
        self.assertEqual((gamedata.way(cat, 'b'), gamedata.way(cat, 'radius_notable:b'), gamedata.way(cat, 'a')), (-1, -1, 1))


class NameTest(WorldCase):
    """Имя свойства и порог цели — уменьшением; план, где свойство записано прежним именем, читается как был."""

    def test_name_and_threshold(self):
        cat = self.new()
        full, sids = props(cat)
        for gid, (_slot, down, _up) in said(cat).items():
            sid = sids[gid]
            name = str(full['lang']['ru']['statNames'][sid][0])
            self.assertEqual(name.split(' · ')[0], down.format('#'), gid)
            after = down.startswith('На ') or ' на {}' in down          # «на от 15%» по-русски не говорят
            self.assertEqual(str(craftplan.threshold_text(full, sid, 15)).split(' · ')[0],
                             down.format('минимум 15' if after else 'от 15'), gid)
        # остальные свойства называются, как назывались, — первым написанием клиента
        self.assertEqual(gamedata.line_text(cat, 'attack_speed_+%'), cat['lang']['ru']['stats']['attack_speed_+%'][0])
        for gid in PRICES:
            self.assertEqual(gamedata.line_text(cat, gid), cat['lang']['ru']['stats'][gid][0])

    def test_record_of_an_old_plan(self):
        """Свой стат плана из этой одной строки под прежним именем («#% увеличение …») — по-прежнему свойство игры."""
        cat = self.new()
        for name in ('Увеличение используемого количества зарядов флакона', 'Уменьшение используемого количества зарядов флакона',
                     'Increased Flask Charges used'):
            self.assertEqual(gamedata.def_prop(cat, {'id': 'flask_charges_used', 'name': name, 'lines': [FLASK]}), FLASK, name)
        self.assertIsNone(gamedata.def_prop(cat, {'id': 'flask_charges_used', 'name': 'Мои флаконы', 'lines': [FLASK]}))

    def test_own_stat_adds_the_reduction(self):
        """Стат автора из двух строк разного направления: уменьшение прибавляется, прибавка — вычитается."""
        cat = self.new()
        full, problems = gamedata.with_stats(cat, [{'id': 'own_flask', 'name': 'Флаконы', 'lines': [FLASK, 'flask_charges_gained_+%']}], [])
        self.assertEqual(problems, [])
        gain = cat['lang']['ru']['stats']['flask_charges_gained_+%'][0]
        for text, want in ((SAID[FLASK][1].format(15), 15), (SAID[FLASK][2].format(15), -15), (gain.replace('#', '20'), 20)):
            line = itemcopy.stat_line(text)
            item = {'lang': 'ru', 'rarity': 'rare', 'cls_id': 'Belt', 'plain': [],
                    'mods': [{'kind': 'explicit', 'gen': 'suffix', 'fam': None, 'lines': [text], 'shapes': [line['shape']], 'values': [line['values']]}]}
            self.assertEqual(itemstats.passport(full, item)['stats'].get('own_flask'), want, text)


class CompareTest(WorldCase):
    """Окно сравнения: вещь с уменьшением лучше такой же без него, сильное — лучше слабого, прибавка — хуже пустоты."""

    def compare(self, sids, slot, worn, new, group='sum', floors=()):
        """Ответ окна: надета вещь слота со строками worn, скопирована — с new; список слота — свойства sids в группе group
        ({группа: [стат]} — по группам) и здоровье; floors — цели [(стат, число)]."""
        cat = props(self.new())[0]
        lst = {'own': True, 'order': [], 'sum': [], 'tie': []}
        for g, ids in (group if isinstance(group, dict) else {group: sids}).items():
            lst[g] = [{'id': s} for s in ids]
        key = slot + '/'
        plan = {'slots': [{'id': slot, 'name': slot, 'gear': CLASSES[slot]}], 'keys': {slot: key}, 'goals': [], 'lists': {slot: lst},
                'stats': [x for g in ('order', 'sum', 'tie') for x in lst[g]],
                'floors': {key: [{'stat': s, 'min': n, 'goal': 'g%d' % i} for i, (s, n) in enumerate(floors)]}}
        put = lambda lines, name: itemcopy.identify(cat, itemcopy.parse(     # noqa: E731
            test_craftdesk.item_text(BASES[slot][0], 'Редкий', name, BASES[slot][1], extra=[list(lines)], ilvl=80)))
        return herostats.compare(cat, plan, slot, key, put(new, 'Новая'), {key: {'at': 1.0, 'item': put(worn, 'Надетая')}}, {}, 80)

    def line(self, st, sid):
        ln = next(x for x in st['lines'] if x['id'] == sid)
        return ln['now'], ln['new'], ln['delta']

    def test_every_property_in_every_group(self):
        cat = self.new()
        for gid, (slot, down, up) in said(cat).items():
            sid = gamedata.prop_id(cat, gid)
            life = LIFE.format(40)
            for group in ('order', 'sum', 'tie'):
                at = (gid, group)
                # с уменьшением — лучше такой же без него, и наоборот
                st = self.compare([sid], slot, [life], [life, down.format(15)], group)
                self.assertEqual((st['verdict'], self.line(st, sid)), ('better', (0, 15, 1)), at)
                st = self.compare([sid], slot, [life, down.format(15)], [life], group)
                self.assertEqual((st['verdict'], self.line(st, sid)), ('worse', (15, 0, -1)), at)
                # два уменьшения: сильное лучше слабого
                st = self.compare([sid], slot, [life, down.format(10)], [life, down.format(25)], group)
                self.assertEqual((st['verdict'], self.line(st, sid)), ('better', (10, 25, 1)), at)
                st = self.compare([sid], slot, [life, down.format(25)], [life, down.format(10)], group)
                self.assertEqual((st['verdict'], self.line(st, sid)), ('worse', (25, 10, -1)), at)
                # прибавка — потеря
                if up:
                    st = self.compare([sid], slot, [life], [life, up.format(15)], group)
                    self.assertEqual((st['verdict'], self.line(st, sid)), ('worse', (0, -15, -1)), at)

    def test_a_price_still_lowers(self):
        """«Меньше», которое игроку во вред, остаётся вредом."""
        for sid, text in ((PRICES[0], 'Длительность яда на 20% меньше'), (PRICES[2], 'Здоровье похищается на 30% медленнее')):
            sid = gamedata.prop_id(self.new(), sid)
            st = self.compare([sid], 'amulet', [LIFE.format(40)], [LIFE.format(40), text])
            self.assertEqual((st['verdict'], self.line(st, sid)[2]), ('worse', -1), text)

    def test_an_item_of_both_directions(self):
        """На одной вещи — уменьшение, обычное свойство и прибавка: у каждой строки своя сторона, счёт — их сумма."""
        flask, charm = 'flask_charges_used', 'charm_charges_used'
        worn = [LIFE.format(120), SAID[FLASK][1].format(10), SAID[CHARM][1].format(18)]
        new = [LIFE.format(60), SAID[FLASK][1].format(25), SAID[CHARM][2].format(5)]
        st = self.compare([flask, charm, 'life'], 'belt', worn, new)
        self.assertEqual([self.line(st, s) for s in (flask, charm, 'life')], [(10, 25, 1), (18, -5, -1), (120, 60, -1)])
        self.assertEqual((st['up'], st['down'], st['verdict']), (1, 2, 'worse'))
        back = self.compare([flask, charm, 'life'], 'belt', new, worn)
        self.assertEqual((back['up'], back['down'], back['verdict']), (2, 1, 'better'))
        # решает по порядку: первым — заряды флакона
        st = self.compare([flask, charm, 'life'], 'belt', worn, new, {'order': [flask], 'sum': [charm, 'life']})
        self.assertEqual((st['verdict'], next(x['id'] for x in st['lines'] if x.get('decides'))), ('better', flask))

    def test_measure_is_the_best_affix(self):
        """Мера — лучший аффикс слота: 25% уменьшение расхода на поясе 80-го уровня — почти целый аффикс."""
        st = self.compare(['flask_charges_used'], 'belt', [LIFE.format(40)], [LIFE.format(40), SAID[FLASK][1].format(25)])
        ln = st['lines'][0]
        top = max(m['vals'][0][1] for m in self.new()['mods']['BeltReducedFlaskChargesUsed|suffix|' + FLASK]['mods'] if m['level'] <= 80)
        self.assertEqual(ln['d'], round(25.0 / top, 2))

    def test_goal_from_n(self):
        """Цель «от 15% уменьшение …»: берёт вещь, у которой уменьшение не меньше."""
        flask = 'flask_charges_used'
        life = LIFE.format(40)
        st = self.compare([flask], 'belt', [life, SAID[FLASK][1].format(14)], [life, SAID[FLASK][1].format(16)], floors=[(flask, 15)])
        ln = st['lines'][0]
        self.assertEqual((st['verdict'], ln['cls'], ln['floor'], ln['delta']), ('better', 'floor', 15, 1))
        st = self.compare([flask], 'belt', [life, SAID[FLASK][1].format(16)], [life, SAID[FLASK][2].format(16)], floors=[(flask, 15)])
        self.assertEqual((st['verdict'], st['lines'][0]['cls'], st['lines'][0]['delta']), ('worse', 'floor', -1))

    def test_worn_item_tile(self):
        """Плитка слота: сколько на надетой и какая доля от лучшего, что бывает; отрезок аффикса — работает на билд."""
        cat = gamedata.with_stats(self.new(), [], ['flask_charges_used'])[0]
        text = test_craftdesk.item_text('Пояса', 'Редкий', 'Проба', 'Кожаный пояс', ilvl=80, mods=[
            '{ Суффикс "Проба" (Уровень: 1) }\n18(19-17)% уменьшение используемого количества зарядов флакона'])
        item = itemcopy.identify(cat, itemcopy.parse(text))
        lst = {'own': True, 'order': [], 'sum': [{'id': 'flask_charges_used'}], 'tie': []}
        plan = {'slots': [{'id': 'belt', 'name': 'Пояс', 'gear': 'Belt'}], 'keys': {'belt': 'belt/'}, 'goals': [], 'lists': {'belt': lst},
                'stats': lst['sum'], 'floors': {}}
        got = herostats.slot_item(cat, plan, 'belt', 'belt/', {'belt/': {'at': 1.0, 'item': item}}, {}, 80)
        ln = got['lines'][0]
        self.assertEqual((ln['id'], ln['value']), ('flask_charges_used', 18))
        self.assertGreater(ln['top'], 18)
        self.assertEqual(ln['q'], round(18.0 / ln['top'], 2))
        self.assertEqual((got['bar'][0]['stat'], got['bar'][0]['q']), ('flask_charges_used', ln['q']))


class HeroTest(WorldCase):
    """Дерево: узел с уменьшением прибавляет стату, узел с прибавкой — отнимает, и складываются они с вещами."""

    def test_tree_nodes(self):
        path = ROOT / 'planner' / 'static' / 'treevalues.json'
        cat = self.new()
        values = json.loads(path.read_text(encoding='utf-8'))
        full, sids = props(cat)
        sids = {g: s for g, s in sids.items() if g not in PRICES}
        self.assertEqual(set(sids), set(said(cat)))
        seen = {}
        for nid, rows in values.items():
            for gid, v in rows:
                if gid in sids:
                    parts = heromodel.node_parts(full, values, [nid])
                    flat = [x[0] for x in parts[sids[gid]]['flat']]
                    self.assertIn(-v, flat, (nid, gid))
                    seen.setdefault(v < 0, []).append(nid)
        self.assertGreater(len(seen[True]), 50)
        self.assertEqual(seen.get(False), ['duelist41'])        # «Штраф … на 5% больше»: цена узла — минус
        # остальные статы дерева — числами игры
        speed = next(n for n, rows in values.items() if ['attack_speed_+%', 3] in rows)
        self.assertEqual([x[0] for x in heromodel.node_parts(full, values, [speed]).get('attack_speed', {'flat': [(3,)]})['flat']], [3])

    def test_tree_and_items_add_up(self):
        cat = gamedata.with_stats(self.new(), [], ['self_poison_duration'])[0]
        hero = {'fixed': heromodel.node_parts(cat, {'n': [['self_poison_duration_+%', -20]]}, ['n']), 'level': 70}
        p = itemstats.passport(cat, itemcopy.identify(cat, itemcopy.parse(test_craftdesk.item_text(
            'Нательные доспехи', 'Редкий', 'Проба', 'Ратное облачение', extra=[[SAID['self_poison_duration_+%'][1].format(36)]]))))
        self.assertEqual(heromodel.totals(cat, hero, [(p, 'Body Armour')])['self_poison_duration']['total'], 56)


class TierTest(WorldCase):
    """Ступени и числа «Крафта»: сильнейшая — та, что уменьшает больше; строка ступени — уменьшением, без минусов."""

    def test_tiers_grow(self):
        for name, cat in self.worlds:
            less = gamedata.less_better(cat)
            for key, fam in cat['mods'].items():
                for j, gid in enumerate(fam['stats']):
                    if gid in less and len(fam['mods']) > 1:
                        tops = [m['vals'][j][1] for m in sorted(fam['mods'], key=lambda m: m['level'] or 0)]
                        self.assertEqual(tops, sorted(tops), (name, key))

    def test_tier_words(self):
        """Ступень словами страницы: «20–25% уменьшение …» на языке страницы, и тип строки — тоже уменьшение."""
        for name, cat in self.worlds:
            rec = next(m for m in cat['craft']['pages']['Belts']['normal'] if [x[0] for x in m.get('st') or ()] == [FLASK])
            lo, hi = rec['st'][0][1:3]
            self.assertTrue(0 < lo <= hi, (name, rec['id']))
            for lang, words in (('ru', '%g–%g%% уменьшение используемого количества зарядов флакона'), ('en', '%g–%g%% reduced Flask Charges used')):
                game = craftplan.Game(cat, lang)
                self.assertEqual(str(game.text(rec)), words % (lo, hi), (name, lang))
                self.assertEqual(game.said(rec, FLASK)[1], [(lo, hi)], name)

    def test_trial_item(self):
        """Предмет «если выпадет»: строка — уменьшением, число — положительное, ступень узнаётся; порог «от N» — своим числом."""
        cat = gamedata.with_stats(self.new(), [], ['flask_charges_used'])[0]
        rows = [m for m in cat['craft']['pages']['Belts']['normal'] if [x[0] for x in m.get('st') or ()] == [FLASK]]
        rec = max(rows, key=lambda m: m['st'][0][2])
        lo, hi = rec['st'][0][1:3]
        for lang, words in (('ru', '%g%% уменьшение используемого количества зарядов флакона'), ('en', '%g%% reduced Flask Charges used')):
            item = itemcopy.identify(cat, itemcopy.parse(test_craftdesk.item_text('Пояса', 'Редкий', 'Проба', 'Кожаный пояс', ilvl=80)))
            item['lang'] = lang
            for kw, num in (({'low': True}, lo), ({}, (lo + hi) / 2.0), ({'val': hi}, hi)):
                got = craftdesk.with_rec(cat, item, rec, **kw)
                m = got['mods'][-1]
                self.assertEqual((m['lines'], m['values'], m['ranges']), ([words % num], [[num]], [[[lo, hi]]]), (lang, kw))
                self.assertEqual(itemstats.passport(cat, got)['stats']['flask_charges_used'], num)
                self.assertEqual(craftplan._tier(cat['mods'][m['fam']], m, got.get('tags'))['id'], rec['id'])

    def test_tier_of_a_copied_line(self):
        """Клиент пишет диапазон уменьшения от сильного к слабому — «14(15-10)%»: ступень узнаётся и так."""
        cat = self.new()
        fam = cat['mods']['BeltReducedFlaskChargesUsed|suffix|' + FLASK]
        for m in fam['mods']:
            lo, hi = m['vals'][0]
            text = '%g(%g-%g)%% уменьшение используемого количества зарядов флакона' % (lo, hi, lo)
            line = itemcopy.stat_line(text)
            mod = {'ranges': [line['ranges']], 'values': [line['values']], 'tier': None}
            self.assertEqual(craftplan._tier(fam, mod, None)['id'], m['id'], text)

    def test_white_base(self):
        """Белая база: собственное свойство — слабым концом броска и диапазоном, как у клиента: «10(15-10)% уменьшение …»."""
        cat = self.new()
        name = next(b['name'] for b in cat['bases'].values() if isinstance(b, dict) and any(
            FLASK in ((cat['implicits'].get(i) or {}).get('lines') or ()) for i in b.get('implicits') or ()))
        core = craftcore.Core.__new__(craftcore.Core)
        core.cat, core.game, core.rule = cat, craftplan.Game(cat, 'ru'), craftplan.rules(cat)
        item = core.white(name, 80)
        self.assertIsNotNone(item, name)
        m = next(m for m in item['mods'] if m['kind'] == 'implicit')
        self.assertEqual((m['shapes'], m['values'], m['ranges']),
                         ([SAID[FLASK][1].format('#')], [[10.0]], [[(15.0, 10.0)]]))

    def test_reference_says_the_game_numbers(self):
        """«Возможные свойства»: число ступени — каким его держит игра (со знаком), строка — её же словами: раздел не менялся."""
        for name, cat in self.worlds:
            rec = next(m for m in cat['craft']['pages']['Belts']['normal'] if [x[0] for x in m.get('st') or ()] == [FLASK])
            lo, hi = rec['st'][0][1:3]
            self.assertEqual(modsref._have(modsref.game_of(cat, 'ru'), rec), {FLASK: (-hi, -lo)}, name)


class InsertTest(WorldCase):
    """Вставки в гнёзда и самоцветы: ядро Куиполатла даёт сапогам 15% ослабление замедления."""

    def boots(self, cat, line):
        return itemcopy.identify(cat, itemcopy.parse(test_craftdesk.item_text(
            'Сапоги', 'Редкий', 'Проба', 'Грубые поножи', extra=[['Гнезда: S'], [line + ' (rune)']], ilvl=80)))

    def test_soul_core_line(self):
        cat = gamedata.with_stats(self.new(), [], ['base_slow_potency'])[0]
        item = self.boots(cat, SAID[SLOW][1].format(15))
        self.assertEqual(itemstats.passport(cat, item)['stats'].get('base_slow_potency'), 15)
        part = itemstats.rune_parts(cat, item)
        self.assertEqual([(p['name'], p['vals']) for p in part], [('Soul Core of Quipolatl', (15.0,))])
        body = next(a for a in cat['augments'].values() if a.get('name') == 'Soul Core of Quipolatl')['on']['Boots']
        mod = craftdesk.rune_mod(cat, item, body)
        self.assertEqual((mod['lines'], mod['values']), ([SAID[SLOW][1].format(15)], [[15.0]]))

    def test_insert_that_raises(self):
        """Вставка с прибавкой (сейчас таких нет): в памяти — минус, строка предмета узнаётся, стат падает."""
        cat = self.new()
        body = {'stats': [SLOW], 'vals': [12], 'nums': [[12]], 'lines': [SLOW]}
        small = {'stats': {'lessBetter': [SLOW]}, 'augments': {'X': {'name': 'Проба', 'type': 'Rune', 'on': {'Boots': body}}}}
        gamedata.turn(small)
        self.assertEqual((body['vals'], body['nums']), ([-12], [[12]]))
        full = dict(gamedata.with_stats(cat, [], ['base_slow_potency'])[0], augments=small['augments'])
        full.pop('_augment_lines', None)
        item = self.boots(full, SAID[SLOW][2].format(12))
        self.assertEqual([(p['name'], p['vals']) for p in itemstats.rune_parts(full, item)], [('Проба', (12.0,))])
        self.assertEqual(itemstats.passport(full, item)['stats'].get('base_slow_potency'), -12)
        mod = craftdesk.rune_mod(full, item, body)
        self.assertEqual((mod['lines'], mod['values']), ([SAID[SLOW][2].format(12)], [[12.0]]))

    def test_jewel_names(self):
        cat = self.new()
        words = cat['lang']['ru']['stats']
        table = gamedata.with_stats(cat, [], ['base_slow_potency'])[0]['stats']['stats']
        got = json.dumps(jewels._lines(gamedata.with_stats(cat, [], ['base_slow_potency'])[0], table, words, 'ru'), ensure_ascii=False, default=str)
        self.assertIn(SAID[SLOW][1].format('#'), got)
        self.assertNotIn(SAID[SLOW][2].format('#'), got)


class BeltCase:
    """«Крафт» и окно на поясе в плане, где расход зарядов флакона стоит в списке слота."""
    stages = [dict(test_craftdesk.STAGES[0], slotStats={'belt': {'order': ['res_fire'], 'sum': ['flask_charges_used', 'res_cold'], 'tie': []}})]

    def belt(self, name, *mods):
        suffix = lambda t: '{ Суффикс "Проба" (Уровень: 1) }\n' + t        # noqa: E731
        return test_craftdesk.item_text('Пояса', 'Редкий', name, 'Кожаный пояс', ilvl=72, mods=[
            test_craftdesk.mod_text(self.cat, 'IncreasedLife5')] + [suffix(x) for x in mods])

    def test_window(self):
        self.wear(self.belt('Старый', '10(10-8)% уменьшение используемого количества зарядов флакона'), 'belt')
        for ts, mods, want in ((200.0, ['18(19-17)% уменьшение используемого количества зарядов флакона'], ('better', 'wear', 10, 18)),
                               (300.0, [], ('worse', 'sell', 10, 0))):
            self.assertTrue(self.app.take_copy(self.belt('Новый', *mods), ts=ts))
            cp = self.app.view()['copy']
            row = next(r for r in cp['rows'] if r['slot'] == 'belt')
            ln = next(x for x in row['st']['lines'] if x['id'] == 'flask_charges_used')
            self.assertEqual((row['verdict'], cp['answer']['kind'], ln['now'], ln['new']), want)

    def test_craft_page_seeks_the_reduction(self):
        """Страница зовёт ловить уменьшение — порогом «от N%», и ни одной строки с «увеличением» расхода или с минусом."""
        self.wear(self.belt('Старый', '10(10-8)% уменьшение используемого количества зарядов флакона'), 'belt')
        said = json.dumps(i18n.render(self.app.craft_view('ru'), 'ru'), ensure_ascii=False, default=str)
        self.assertRegex(said, r'от \d+% уменьшение используемого количества зарядов флакона')
        self.assertNotIn('увеличение используемого количества зарядов флакона', said)
        self.assertIsNone(re.search(r'[-−]\d+(?:[.,]\d+)?% уменьшение используемого', said))


class BeltTest(BeltCase, test_craftdesk.DeskCase):
    pass


class BeltNewTest(BeltCase, test_craftdesk.NewDeskCase):
    pass


class CoinTest(test_coins.AppCoinTest):
    """Монеты плана Убийцы с этими суффиксами: строка — уменьшением, окно считает её пользой, ячейка — та, где монета слабее."""
    SLOW = ('Неустанная охота', '{}% ослабление влияния замедления от отрицательных эффектов на вас')
    WALK = ('Нападение на бегу', '{}% уменьшение штрафа к скорости передвижения при использовании умений во время движения')
    NEED = ('Adaptive Capability', '{}% уменьшение требований к характеристикам у снаряжения и камней умений')

    # проверки родителя идут в его модуле: здесь — только свои
    for _name in [n for n in dir(test_coins.AppCoinTest) if n.startswith('test_')]:
        locals()[_name] = None
    del _name

    def coin(self, what, num, prefix='+12 к силе'):
        return test_coins.coin(what[0], [what[1].format(num)], prefix)

    def test_words(self):
        cat = test_coins.need_coins(self)
        for key, want in (('SlowPotency|suffix|base_slow_potency_+%|40', '35–50% ослабление влияния замедления от отрицательных эффектов на вас'),
                          ('AssassinCoinApexoftheMoment|suffix|%s|40' % APEX, 'Враги в вашем присутствии  замедляются на 10%'),
                          (test_coins.TOX, 'Длительность яда на 20% меньше')):
            self.assertEqual(coins.lines(cat, key)[-1], want)

    def test_window(self):
        ids = {'order': [], 'sum': ['movement_speed_penalty_while_performing_action', 'global_item_attribute_requirements', 'base_slow_potency'],
               'tie': []}
        app = self.start_with(ids)
        for n, (what, num) in enumerate(((self.WALK, 12), (self.SLOW, 25)), 1):         # 12 из 15 и 25 из 50 (монета, найденная до 1.0.1)
            self.assertEqual(self.copy(app, self.coin(what, num), 100.0 * n)['answer']['kind'], 'wear')
            with app.cond:
                self.assertTrue(app.wear({'row': 'coin:%d' % n}))
        # обе ячейки заняты: новая (20 из 20) сменяет ту, где монета слабее
        cp = self.copy(app, self.coin(self.NEED, 20), 300.0)
        self.assertEqual((cp['pick'], cp['answer']['kind']), ('coin:2', 'wear'))
        row = next(r for r in cp['rows'] if r['row'] == 'coin:2')
        self.assertEqual({ln['id']: (ln['now'], ln['new'], ln['delta']) for ln in row['st']['lines']},
                         {'global_item_attribute_requirements': (0, 20, 1), 'base_slow_potency': (25, 0, -1)})
        # та же монета слабее надетой — продать, сильнее — надеть вместо неё
        for num, want in ((10, 'sell'), (15, 'wear')):
            cp = self.copy(app, self.coin(self.WALK, num), 400.0 + num)
            row = next(r for r in cp['rows'] if r['row'] == 'coin:1')
            self.assertEqual((cp['pick'], row['answer']['kind']), ('coin:1', want), num)
        # монета без единого свойства списка — продать
        self.assertEqual(self.copy(app, test_coins.HARMONY_CHAOS, 500.0)['answer']['kind'], 'sell')

    def test_empty_cell(self):
        """Каждое из трёх свойств, что ждали этой правки, на пустую ячейку — «НАДЕТЬ»."""
        ids = {'order': [], 'sum': ['movement_speed_penalty_while_performing_action', 'global_item_attribute_requirements'], 'tie': ['base_slow_potency']}
        app = self.start_with(ids)
        for n, (what, num) in enumerate(((self.WALK, 12), (self.NEED, 17), (self.SLOW, 30))):
            cp = self.copy(app, self.coin(what, num), 100.0 + n)
            ln = cp['rows'][0]['st']['lines'][0]
            self.assertEqual((cp['answer']['kind'], ln['now'], ln['new'], ln['delta']), ('wear', 0, num, 1), what[0])


if __name__ == '__main__':
    unittest.main()
