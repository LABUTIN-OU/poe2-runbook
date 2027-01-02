# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Свойства игры — статы программы (gamedata.prop_ids, with_stats, def_prop, stat_refs): id свойства, запись в таблице
статов, старые записи своих статов, которые на деле свойства, запись плана главнее, версия файла плана 7, название —
строка игры на языке страницы.
Запуск: python -m unittest planner.test_statprops"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import buildplan  # noqa: E402
import core  # noqa: E402
import gamedata  # noqa: E402
import planlib  # noqa: E402
import test_buildplan as tb  # noqa: E402

REAL = Path(HERE).parent / 'catalog' / 'data'


def mini(pins=None, ready=('spirit',)):
    """Каталог из одних строк аффиксов (по семейству на строку) и готовых статов ready: для правила id."""
    keys = ('chaos_damage_+%', 'stun_threshold_+', 'stun_threshold_+%', 'accuracy_rating', 'accuracy_rating_+%', 'spirit_+%',
            '1_handed_thing', 'minimum_x maximum_x')
    mods = {'F%d' % n: {'type': 'F%d' % n, 'gen': 'suffix', 'stats': key.split(), 'lines': [key], 'fmt': ['#'] * len(key.split()),
                        'mods': []} for n, key in enumerate(keys)}
    stats = {'stats': {sid: {'ids': [sid]} for sid in ready}, 'order': list(ready)}
    if pins is not None:
        stats['propIds'] = pins
    return {'mods': mods, 'stats': stats, 'lang': {'ru': {'stats': {k: ['текст ' + k] for k in keys}}}}


class PropIdTest(unittest.TestCase):
    """id свойства — ключ строки без знаков; совпадения, id готового стата, закрепления."""

    def test_rule(self):
        self.assertEqual(gamedata.prop_key_id('chaos_damage_+%'), 'chaos_damage')
        self.assertEqual(gamedata.prop_key_id('minimum_x maximum_x'), 'minimum_x_maximum_x')
        self.assertEqual(gamedata.prop_key_id('local_attack_speed_+%'), 'local_attack_speed')
        self.assertEqual(gamedata.prop_key_id('1_handed_thing'), 'x_1_handed_thing')     # первая не буква — спереди «x_»
        # то же правило, что заводило id своего стата из одной строки в редакторе, — без обрезки до 34 знаков
        key = 'a' * 50 + '_+%'
        self.assertEqual(gamedata.prop_key_id(key), 'a' * 50)

    def test_pairs_ready_and_owner(self):
        cat = mini()
        ids = gamedata.prop_ids(cat)
        self.assertEqual(ids['chaos_damage'], 'chaos_damage_+%')
        # одна пара: id и у строки «accuracy_rating», и у «accuracy_rating_+%» — им владеет строка, чей ключ равен id
        self.assertEqual(ids['accuracy_rating'], 'accuracy_rating')
        self.assertIsNone(gamedata.prop_id(cat, 'accuracy_rating_+%'))
        # другая пара: ключа, равного id, нет — id ни у одной
        self.assertNotIn('stun_threshold', ids)
        self.assertIsNone(gamedata.prop_id(cat, 'stun_threshold_+'))
        self.assertIsNone(gamedata.prop_id(cat, 'stun_threshold_+%'))
        # id готового стата строке не достаётся: «spirit_+%» — не «Дух»
        self.assertNotIn('spirit', ids)
        self.assertIsNone(gamedata.prop_id(cat, 'spirit_+%'))
        self.assertEqual(ids['x_1_handed_thing'], '1_handed_thing')
        self.assertEqual(ids['minimum_x_maximum_x'], 'minimum_x maximum_x')
        self.assertTrue(all(gamedata.RE_PROP_ID.fullmatch(i) for i in ids))

    def test_pins_first(self):
        # строка сменила ключ в новой версии игры: закрепление сохраняет прежний id; занятый ею id другой строке не
        # достаётся; закрепление на строку, которой нет, на id готового стата или второе на ту же строку — не действует
        cat = mini({'stun_threshold': 'stun_threshold_+%', 'chaos_damage': 'accuracy_rating_+%', 'spirit': 'spirit_+%',
                    'gone': 'no_such_line', 'twice': 'stun_threshold_+%'})
        ids = gamedata.prop_ids(cat)
        self.assertEqual(ids['stun_threshold'], 'stun_threshold_+%')
        self.assertEqual(ids['chaos_damage'], 'accuracy_rating_+%')
        self.assertIsNone(gamedata.prop_id(cat, 'chaos_damage_+%'))       # её id закреплён за другой строкой
        self.assertEqual(ids['accuracy_rating'], 'accuracy_rating')
        self.assertNotIn('spirit', ids)
        self.assertNotIn('gone', ids)
        self.assertNotIn('twice', ids)
        # у «stun_threshold_+» по правилу тот же id «stun_threshold» — он закреплён за другой строкой: id у неё нет
        self.assertIsNone(gamedata.prop_id(cat, 'stun_threshold_+'))

    def test_live_catalogue(self):
        cat = gamedata.load(REAL)
        if not cat or not cat.get('stats'):
            self.skipTest('каталог данных игры не собран')
        lines, ids = gamedata.affix_lines(cat), gamedata.prop_ids(cat)
        self.assertTrue(set(ids.values()) <= set(lines))
        self.assertEqual(len(set(ids.values())), len(ids))
        ready = {sid for sid, s in cat['stats']['stats'].items() if not s.get('own')}
        self.assertFalse(ready & set(ids))
        self.assertLessEqual(max(len(i) for i in ids), 128)
        # четыре строки, у которых по правилу id нет (два спора за id, id готового стата «Дух»), закреплены в
        # catalog/extra/stats.json (propIds): id есть у каждой строки
        pins = {'stun_threshold': 'stun_threshold_+', 'stun_threshold_pct': 'stun_threshold_+%',
                'accuracy_rating_pct': 'accuracy_rating_+%', 'spirit_pct': 'spirit_+%'}
        for pid, key in pins.items():
            if key in lines:
                self.assertEqual(gamedata.prop_id(cat, key), pid, key)
        self.assertEqual([k for k in lines if gamedata.prop_id(cat, k) is None], [])
        # id шести своих статов плана автора, заведённых редактором из одной строки, — id этих свойств
        for key, sid in (('spell_skill_gem_level_+', 'spell_skill_gem_level'), ('chaos_damage_+%', 'chaos_damage'),
                         ('minion_critical_strike_multiplier_+', 'minion_critical_strike_multiplier')):
            if key in lines:
                self.assertEqual(ids.get(sid), key)


@unittest.skipUnless((REAL / 'current.txt').is_file(), 'каталог данных игры не собран')
class TableTest(unittest.TestCase):
    """Свойство в таблице статов: только если план ссылается; запись — как у своего стата из этой строки; название —
    строка игры на языке страницы; старые записи своих статов; запись плана главнее."""

    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(REAL)

    def line(self, key):
        if key not in gamedata.affix_lines(self.cat) or not gamedata.prop_id(self.cat, key):
            self.skipTest('в каталоге нет строки %s' % key)
        return gamedata.prop_id(self.cat, key)

    def test_only_what_the_plan_names(self):
        sid = self.line('chaos_damage_+%')
        self.assertIs(gamedata.with_stats(self.cat, None)[0], self.cat)
        self.assertIs(gamedata.with_stats(self.cat, None, ['life', 'res_fire'])[0], self.cat)    # готовые — уже в таблице
        cat, problems = gamedata.with_stats(self.cat, None, ['life', sid, 'no_such_stat'])
        self.assertEqual(problems, [])
        table = cat['stats']['stats']
        self.assertIn(sid, table)
        self.assertNotIn('no_such_stat', table)
        self.assertEqual(len(table), len(self.cat['stats']['stats']) + 1)
        self.assertEqual(cat['stats']['order'][-1], sid)
        self.assertNotIn(sid, self.cat['stats']['stats'])          # исходный каталог не меняется
        self.assertTrue(gamedata.is_prop(cat, sid))
        self.assertFalse(gamedata.is_prop(cat, 'life'))

    def test_record_equals_one_line_own_stat(self):
        self.line('chaos_damage_+%')
        lines = gamedata.affix_lines(self.cat)
        pick = lambda fits: next((k for k in lines if fits(k) and gamedata.prop_id(self.cat, k)), None)   # noqa: E731
        # процентная строка, строка «от # до #» (в стат — среднее), строка без «%» и свойство без числа
        keys = ['chaos_damage_+%', pick(lambda k: len(lines[k]) == 2), pick(lambda k: not gamedata.is_percent(self.cat, k)),
                pick(lambda k: gamedata.is_flag(self.cat, k))]
        self.assertTrue(all(keys), keys)
        recs = []
        for key in keys:
            sid = gamedata.prop_id(self.cat, key)
            own = gamedata.with_stats(self.cat, [{'id': 'mine', 'name': 'Мой', 'lines': [key]}])[0]['stats']['stats']['mine']
            prop = gamedata.with_stats(self.cat, None, [sid])[0]['stats']['stats'][sid]
            self.assertEqual(prop, dict(own, line=key), key)
            self.assertEqual(prop, gamedata.prop_record(self.cat, key))
            recs.append(prop)
        self.assertEqual([r.get('unit') for r in recs[:1]] + [r.get('scale') for r in recs[1:2]] + [r.get('unit') for r in recs[2:3]],
                         ['%', 0.5, None])
        self.assertEqual([r.get('flag') for r in recs], [None, None, None, True])

    def test_name_is_the_game_line(self):
        sid = self.line('chaos_damage_+%')
        cat = gamedata.with_stats(self.cat, None, [sid])[0]
        names = {code: cat['lang'][code]['statNames'][sid] for code in ('ru', 'en', 'fr', 'ja') if code in cat['lang']}
        self.assertEqual(names['ru'], ['#% увеличение урона хаосом', '#% увеличение урона хаосом'])
        self.assertEqual(names['en'][0], '#% increased Chaos Damage')
        # как есть, с местом числа: на французском и японском без числа фраза ломается
        for code in ('fr', 'ja'):
            if code in names:
                self.assertEqual(names[code][0], gamedata.line_text(self.cat, 'chaos_damage_+%', code))
                self.assertIn('#', names[code][0])
        # имя цели по стату — со строчной не пишется (core.stat_names); готовый стат — по-прежнему со строчной
        self.assertEqual(core.stat_names(cat, [sid, 'life']), {sid: '#% увеличение урона хаосом', 'life': 'здоровье'})

    def test_local_line_carries_the_mark(self):
        key = next((k for k in gamedata.affix_lines(self.cat) if k.startswith('local_') and gamedata.prop_id(self.cat, k)), None)
        if key is None:
            self.skipTest('нет строки local_ с id')
        sid = gamedata.prop_id(self.cat, key)
        cat = gamedata.with_stats(self.cat, None, [sid])[0]
        self.assertEqual(cat['lang']['ru']['statNames'][sid][0], gamedata.line_text(self.cat, key) + ' · на самом предмете')
        row = next(r for r in buildplan.prop_choices(self.cat) if r['key'] == key)
        self.assertEqual((row['id'], row['text']), (sid, cat['lang']['ru']['statNames'][sid][0]))

    def test_old_one_line_record_is_the_property(self):
        """Запись своего стата, заведённая выбором свойства: одна строка, название, какое давал редактор (на любом языке),
        короткого нет, id выведен редактором из id строки — сам он, первые 34 знака или с «_N» (задание 3), — свойство:
        название — строка игры, line. Иначе — стат автора: своё название, короткое, связка, свой id («own_…», чужой)."""
        sid = self.line('chaos_damage_+%')
        key = 'chaos_damage_+%'
        for d in ({'id': sid, 'name': 'Увеличение урона хаосом', 'lines': [key]},
                  {'id': sid, 'name': 'Increased Chaos Damage', 'lines': [key]},
                  {'id': sid + '_2', 'name': 'Увеличение урона хаосом', 'lines': [key]}):        # id свойства был занят
            self.assertEqual(gamedata.def_prop(self.cat, d), key, d)
            cat, problems = gamedata.with_stats(self.cat, [d], [d['id']])
            self.assertEqual(problems, [])
            self.assertEqual(cat['stats']['stats'][d['id']], gamedata.prop_record(self.cat, key))
            self.assertEqual(cat['lang']['ru']['statNames'][d['id']][0], '#% увеличение урона хаосом')
        for d in ({'id': sid, 'name': 'Урон хаосом', 'lines': [key]},                    # своё название
                  {'id': sid, 'name': 'Увеличение урона хаосом', 'short': 'Хаос', 'lines': [key]},   # короткое название
                  {'id': 'own_chaos_damage', 'name': 'Увеличение урона хаосом', 'lines': [key]},     # «Добавить свой стат»
                  {'id': 'spell_damage', 'name': 'Увеличение урона хаосом', 'lines': [key]},         # id другой строки
                  {'id': sid, 'name': 'Увеличение урона хаосом', 'lines': [key, 'spell_damage_+%']}):  # связка
            self.assertIsNone(gamedata.def_prop(self.cat, d), d)
            rec = gamedata.with_stats(self.cat, [d], [d['id']])[0]['stats']['stats'][d['id']]
            self.assertNotIn('line', rec, d)
        # в редактор запись-свойство под id своей строки не идёт, при записи билда она уходит из файла (buildplan.defs_kept);
        # запись-свойство под другим id остаётся: на неё ссылаются списки — редактор получает её в statDefs и её id в propDefs
        bundle = {'id': 'chaos_lvl', 'name': 'Уровень камней хаоса', 'lines': ['chaos_spell_skill_gem_level_+', 'spell_skill_gem_level_+']}
        alias = {'id': sid + '_2', 'name': 'Увеличение урона хаосом', 'lines': [key]}
        old = [{'id': sid, 'name': 'Увеличение урона хаосом', 'lines': [key]}, bundle, alias]
        self.assertEqual(buildplan.defs_kept(self.cat, old), [bundle, alias])
        self.assertIsNone(buildplan.defs_kept(self.cat, [bundle, alias]))
        whole = buildplan.describe_whole(self.cat, {'statDefs': old}, None)
        self.assertEqual((whole['statDefs'], whole['propDefs']), ([bundle, alias], [alias['id']]))

    def test_pinned_stun_threshold(self):
        """Закрепление stun_threshold → «stun_threshold_+»: запись старого плана с этим id, но другой строкой
        («stun_threshold_+%»), — та, что заводил прежний редактор (id по правилу ключа), — свойство своей строки под этим id
        и в своём плане заслоняет закреплённое свойство; переименованная автором — его стат; запись со строкой
        «stun_threshold_+» и названием, какое давал редактор, — свойство."""
        if gamedata.prop_ids(self.cat).get('stun_threshold') != 'stun_threshold_+':
            self.skipTest('в каталоге нет закрепления stun_threshold')
        other = {'id': 'stun_threshold', 'name': 'Увеличение порога оглушения', 'lines': ['stun_threshold_+%']}
        self.assertEqual(gamedata.def_prop(self.cat, other), 'stun_threshold_+%')
        cat, problems = gamedata.with_stats(self.cat, [other], ['stun_threshold'])
        self.assertEqual(problems, [])
        self.assertEqual(cat['stats']['stats']['stun_threshold'], gamedata.prop_record(self.cat, 'stun_threshold_+%'))
        self.assertEqual(cat['lang']['ru']['statNames']['stun_threshold'][0], gamedata.prop_label(self.cat, 'stun_threshold_+%'))
        mine = dict(other, name='Порог оглушения')
        self.assertIsNone(gamedata.def_prop(self.cat, mine))
        rec = gamedata.with_stats(self.cat, [mine], ['stun_threshold'])[0]['stats']['stats']['stun_threshold']
        self.assertNotIn('line', rec)
        self.assertEqual(rec['ids'], list(gamedata.affix_lines(self.cat)['stun_threshold_+%']))
        same = {'id': 'stun_threshold', 'name': 'К порогу оглушения', 'lines': ['stun_threshold_+']}
        self.assertEqual(gamedata.def_prop(self.cat, same), 'stun_threshold_+')
        cat = gamedata.with_stats(self.cat, [same], ['stun_threshold'])[0]
        self.assertEqual(cat['stats']['stats']['stun_threshold'], gamedata.prop_record(self.cat, 'stun_threshold_+'))
        self.assertEqual(cat['lang']['ru']['statNames']['stun_threshold'][0], '# к порогу оглушения')

    def test_order_same_before_and_after_first_write(self):
        """Порядок таблицы — по первой ссылке плана, без ссылок — за ним (поправка П3): до первой записи билда записи-
        свойства ещё в statDefs, после неё их нет — таблица и названия те же. Строки окна сравнения, ранги «Крафта» и
        строки рун идут по этому порядку."""
        p1, p2 = self.line('chaos_damage_+%'), self.line('spell_damage_+%')
        old_p1 = {'id': p1, 'name': 'Увеличение урона хаосом', 'lines': ['chaos_damage_+%']}
        old_p2 = {'id': p2, 'name': 'Увеличение урона от чар', 'lines': ['spell_damage_+%']}
        own_a = {'id': 'own_a', 'name': 'Уровень камней', 'lines': ['chaos_spell_skill_gem_level_+', 'spell_skill_gem_level_+']}
        own_b = {'id': 'own_b', 'name': 'Скорость', 'lines': ['base_cast_speed_+%']}
        idle = {'id': 'own_idle', 'name': 'Нигде', 'lines': ['base_cast_speed_+%']}
        stages = [{'id': 's', 'stats': {'order': [p2, 'own_a'], 'sum': ['life', p1], 'tie': ['own_b']}}]
        before = [own_b, old_p1, idle, own_a, old_p2]
        self.assertEqual(buildplan.defs_kept(self.cat, before), [own_b, idle, own_a])
        cats = []
        for defs in (before, buildplan.defs_kept(self.cat, before)):
            raw = {'statDefs': defs, 'stages': stages}
            cat, problems = gamedata.with_stats(self.cat, defs, gamedata.stat_refs(raw))
            self.assertEqual(problems, [])
            cats.append(cat)
        n = len(self.cat['stats']['order'])
        self.assertEqual(cats[0]['stats']['order'][n:], [p2, 'own_a', p1, 'own_b', 'own_idle'])
        self.assertEqual(cats[1]['stats']['order'], cats[0]['stats']['order'])
        self.assertEqual(list(cats[1]['stats']['stats']), list(cats[0]['stats']['stats']))
        self.assertEqual(cats[1]['stats']['stats'], cats[0]['stats']['stats'])
        self.assertEqual(cats[1]['lang']['ru']['statNames'], cats[0]['lang']['ru']['statNames'])

    def test_plan_record_wins(self):
        """План hc-ssf-lich: «chaos_damage» — его связка из двух строк, а не свойство с тем же id."""
        sid = self.line('chaos_damage_+%')
        bundle = {'id': sid, 'name': 'Урон хаосом', 'lines': ['chaos_damage_+%', 'spell_damage_+%']}
        raw = {'statDefs': [bundle], 'stages': [{'id': 's', 'stats': {'order': [sid], 'sum': [], 'tie': []}}]}
        cat, problems = gamedata.with_stats(self.cat, raw['statDefs'], gamedata.stat_refs(raw))
        self.assertEqual(problems, [])
        rec = cat['stats']['stats'][sid]
        self.assertNotIn('line', rec)
        self.assertEqual(len(rec['ids']), 2)
        self.assertEqual(cat['lang']['ru']['statNames'][sid], ['Урон хаосом', 'Урон хаосом'])
        # запись с замечанием (строки нет в данных игры) тоже главнее: id не становится свойством молча
        broken = dict(bundle, lines=['no_such_line'])
        cat, problems = gamedata.with_stats(self.cat, [broken], [sid])
        self.assertTrue(problems)
        self.assertNotIn(sid, cat['stats']['stats'])


class RefsTest(unittest.TestCase):
    """На что ссылается план: этапы (оба вида, свои списки слотов, самоцветы), цели по стату, «даёт герою»."""

    def test_every_place(self):
        raw = {'stages': [{'id': 'old', 'stats': ['life', {'id': 'p1', 'cap': 10}]},
                          {'id': 'new', 'stats': {'order': ['p2'], 'sum': ['life'], 'tie': []},
                           'slotStats': {'jewels': {'order': [], 'sum': ['p3'], 'tie': []}, 'body': {'tie': [{'id': 'p4'}]}}}],
               'goals': [{'id': 'g1', 'slot': 'body', 'stat': 'p5', 'min': 1},
                         {'id': 'g2', 'gives': {'p6': 1}, 'options': [{'gives': {'p7': 5}}, 'мусор']}, 'мусор'],
               'route': {'goals': [{'id': 'r1', 'gives': {'p8': 2}}]}}
        self.assertEqual(gamedata.stat_refs(raw), ['life', 'p1', 'p2', 'p3', 'p4', 'p5', 'p6', 'p7', 'p8'])
        self.assertEqual(gamedata.stat_places(raw)[:4], [('stage:old', 'life'), ('stage:old', 'p1'), ('stage:new', 'p2'),
                                                         ('stage:new', 'life')])
        self.assertIn(('stage:new/jewels', 'p3'), gamedata.stat_places(raw))
        self.assertIn(('g2', 'p7'), gamedata.stat_places(raw))
        self.assertEqual(gamedata.stat_refs(None), [])
        self.assertEqual(gamedata.stat_refs({'stages': 'x', 'goals': {'a': 1}}), [])


class VersionTest(unittest.TestCase):
    """Версия файла плана 7 — билд ссылается на свойство без своей записи: прежняя программа (0.5.5.139 читает до 6) скажет
    «обновите программу»."""

    def build(self, stats, defs=None):
        data = {'version': 2, 'stages': [{'id': 's', 'name': 'Этап', 'stats': stats}], 'goals': []}
        if defs is not None:
            data['statDefs'] = defs
        return json.dumps(data, ensure_ascii=False)

    def test_version_7(self):
        ready = {'life', 'res_fire'}
        new = {'order': [], 'sum': ['life', 'chaos_damage'], 'tie': []}
        self.assertEqual(planlib.file_version(self.build(new), ready), 7)
        # тот же билд со своей записью (план старого вида) — версию не меняет
        defs = [{'id': 'chaos_damage', 'name': 'Увеличение урона хаосом', 'lines': ['chaos_damage_+%']}]
        self.assertEqual(planlib.file_version(self.build(new, defs), ready), 2)
        self.assertEqual(planlib.file_version(self.build({'order': [], 'sum': ['life'], 'tie': []}), ready), 2)
        # цель по стату — тоже ссылка
        data = json.loads(self.build({'order': [], 'sum': ['life'], 'tie': []}))
        data['goals'] = [{'id': 'g', 'slot': 'body', 'stat': 'chaos_damage', 'min': 1}]
        self.assertEqual(planlib.file_version(json.dumps(data), ready), 7)
        # готовые статы программы — из её каталога
        if planlib.ready_stats():
            self.assertIn('life', planlib.ready_stats())
            self.assertEqual(planlib.file_version(self.build(new)), 7)
        self.assertEqual(planlib.NEWEST, 11)    # 11 — цель-самоцвет (test_jewelgoal); 10 — раздел «Ищем» (test_seek); 9 — место «Монеты» (работа «Монеты Просперо»); 8 — места флаконов и оберегов

    def test_old_program_refuses_7(self):
        data = {'format': planlib.FORMAT, 'version': 7, 'uid': 'abc', 'title': 'x', 'groups': [], 'route': '{}', 'build': '{}'}
        old = planlib.NEWEST
        try:
            planlib.NEWEST = 6          # 0.5.5.139: читает файлы до 6
            with self.assertRaises(ValueError) as e:
                planlib.parse_bundle(data)
            self.assertEqual(str(e.exception), 'файл плана новее программы: обновите программу')
        finally:
            planlib.NEWEST = old


class ServerTest(unittest.TestCase):
    """Через программу: план из частей, каталог настоящий."""

    def setUp(self):
        import server
        import test_treeplan
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / 'Client.txt').write_text(test_treeplan.LOG, encoding='utf-8')
        (root / 'plan.json').write_text(json.dumps({'version': 2, 'route': 'route.json', 'build': 'build.json'}), encoding='utf-8')
        (root / 'route.json').write_text(json.dumps(tb.GOALS_ROUTE, ensure_ascii=False), encoding='utf-8')
        self.build = root / 'build.json'
        self.root = root
        self.server = server

    def tearDown(self):
        self.tmp.cleanup()

    def app(self, text):
        self.build.write_bytes(text.replace('\n', '\r\n').encode('utf-8'))
        app = self.server.App(self.root / 'Client.txt', self.root / 'plan.json', self.root / 'runs', backup_dir=self.root / 'backup')
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        if not app.catalog or not app.catalog.get('stats') or 'chaos_damage_+%' not in gamedata.affix_lines(app.catalog):
            self.skipTest('каталог данных игры не собран')
        return app

    def test_property_straight_into_the_stage(self):
        app = self.app(tb.GOALS_BUILD)
        d = app.build_view()
        prop = next(r for r in d['props'] if r['key'] == 'chaos_damage_+%')
        self.assertEqual((prop['id'], prop['text']), ('chaos_damage', '#% увеличение урона хаосом'))
        stages = [{'id': 'start', 'name': 'Кампания', 'stats': {'order': ['chaos_damage'], 'sum': ['res_cold', 'life'], 'tie': []}}]
        goals = d['goals'] + [{'id': 'weapon-chaos', 'use': 'clearfell', 'slot': 'weapon', 'part': 'chaos_damage', 'stat': 'chaos_damage',
                               'min': 10, 'title': 'от 10%', 'need': 'maps'}]
        ok, problems = app.save_build({'stages': stages, 'goals': goals})
        self.assertEqual((ok, problems), (True, []))
        build = json.loads(self.build.read_bytes().decode('utf-8'))
        self.assertNotIn('statDefs', build)
        self.assertEqual(build['stages'][0]['stats']['order'], ['chaos_damage'])
        self.assertEqual(app.plan_problems, [])
        self.assertEqual(app.catalog['stats']['stats']['chaos_damage'],
                         {'ids': ['chaos_damage_+%'], 'own': True, 'unit': '%', 'line': 'chaos_damage_+%'})
        d = app.build_view()
        self.assertEqual(d['statDefs'], [])
        row = next(c for c in d['catalog'] if c['id'] == 'chaos_damage')
        self.assertEqual((row['name'], row['line']), ('#% увеличение урона хаосом', 'chaos_damage_+%'))
        self.assertEqual(d['units']['chaos_damage'], '%')
        en = next(c for c in app.build_view('en')['catalog'] if c['id'] == 'chaos_damage')
        self.assertEqual(en['name'], '#% increased Chaos Damage')
        # файл плана для обмена — версии 7
        self.assertEqual(planlib.file_version(self.build.read_bytes().decode('utf-8')), 7)
        # ссылки нет — свойства нет и в таблице
        ok, problems = app.save_build({'stages': [{'id': 'start', 'name': 'Кампания', 'stats': {'order': [], 'sum': ['res_cold', 'life'], 'tie': []}}],
                                       'goals': d['goals'][:-1]})
        self.assertEqual((ok, problems), (True, []))
        self.assertNotIn('chaos_damage', app.catalog['stats']['stats'])

    def test_bundle_and_property_share_a_line(self):
        """Задание 3: связка автора под id свойства (как у плана лича) и свойство, чью строку она считает, стоят в одном
        списке — счёт запрета не требует: паспорт предмета отдаёт число строки обоим статам, в ответе сравнения оба ряда,
        «не в счёт» пуст."""
        import test_craftdesk
        app = self.app(tb.GOALS_BUILD)
        bundle = {'id': 'chaos_spell_skill_gem_level', 'name': 'Уровень камней хаоса',
                  'lines': ['chaos_spell_skill_gem_level_+', 'spell_skill_gem_level_+']}
        stages = [{'id': 'start', 'name': 'Кампания',
                   'stats': {'order': ['chaos_spell_skill_gem_level'], 'sum': ['spell_skill_gem_level', 'res_cold', 'life'], 'tie': []}}]
        ok, problems = app.save_build({'statDefs': [bundle], 'stages': stages})
        self.assertEqual((ok, problems), (True, []))
        table = app.catalog['stats']['stats']
        self.assertNotIn('line', table['chaos_spell_skill_gem_level'])             # связка — стат автора
        self.assertEqual(table['spell_skill_gem_level']['line'], 'spell_skill_gem_level_+')
        text = test_craftdesk.item_text('Амулеты', 'Редкий', 'Проба', 'Амулет с лазуритом',
                                        mods=[test_craftdesk.mod_text(app.catalog, 'GlobalSpellGemsLevel2')])
        self.assertTrue(app.take_copy(text))
        cp = app.view('ru')['copy']
        got = {r['id']: r['value'] for r in cp['stats']['rows']}
        self.assertEqual((got.get('chaos_spell_skill_gem_level'), got.get('spell_skill_gem_level')), (2, 2))
        row = next(r for r in cp['rows'] if r.get('st'))
        lines = {ln['id']: (ln['now'], ln['new']) for ln in row['st']['lines']}
        self.assertEqual((lines.get('chaos_spell_skill_gem_level'), lines.get('spell_skill_gem_level')), ((0, 2), (0, 2)))
        self.assertIn('offs', row.get('answer') or {})
        self.assertEqual(row['answer']['offs'], [])

    def test_property_under_a_bundle_id(self):
        """Задание 3, п. 5: id свойства занят связкой автора — свойство встаёт записью-свойством под «_2» (так её заводит
        редактор: propAlias). Она — свойство (название — строка игры), в «Своих статах» её нет (propDefs), в файле остаётся
        и после записи без раздела statDefs; связка — со своим id и ссылками."""
        app = self.app(tb.GOALS_BUILD)
        bundle = {'id': 'chaos_spell_skill_gem_level', 'name': 'Уровень камней хаоса',
                  'lines': ['chaos_spell_skill_gem_level_+', 'spell_skill_gem_level_+']}
        alias = {'id': 'chaos_spell_skill_gem_level_2', 'name': 'К уровню всех камней умений чар хаоса', 'lines': ['chaos_spell_skill_gem_level_+']}
        stages = [{'id': 'start', 'name': 'Кампания',
                   'stats': {'order': ['chaos_spell_skill_gem_level'], 'sum': ['chaos_spell_skill_gem_level_2', 'res_cold'], 'tie': []}}]
        ok, problems = app.save_build({'statDefs': [bundle, alias], 'stages': stages})
        self.assertEqual((ok, problems), (True, []))
        table = app.catalog['stats']['stats']
        self.assertNotIn('line', table['chaos_spell_skill_gem_level'])
        self.assertEqual(table['chaos_spell_skill_gem_level_2'], gamedata.prop_record(app.catalog, 'chaos_spell_skill_gem_level_+'))
        self.assertEqual(app.catalog['lang']['ru']['statNames']['chaos_spell_skill_gem_level_2'][0], '# к уровню всех камней умений чар хаоса')
        d = app.build_view()
        self.assertEqual((d['statDefs'], d['propDefs']), ([bundle, alias], ['chaos_spell_skill_gem_level_2']))
        # запись без раздела statDefs (название): запись-свойство под «_2» остаётся — на неё ссылается список
        ok, problems = app.save_build({'title': d['buildTitle'] + ' 2'})
        self.assertEqual((ok, problems), (True, []))
        build = json.loads(self.build.read_bytes().decode('utf-8'))
        self.assertEqual(build['statDefs'], [bundle, alias])
        self.assertEqual(build['stages'][0]['stats']['sum'][0], 'chaos_spell_skill_gem_level_2')
        self.assertEqual(app.plan_problems, [])

    def test_old_record_leaves_the_file_at_the_first_save(self):
        defs = [{'id': 'chaos_damage', 'name': 'Увеличение урона хаосом', 'lines': ['chaos_damage_+%']},
                {'id': 'chaos_lvl', 'name': 'Уровень камней хаоса', 'lines': ['chaos_spell_skill_gem_level_+', 'spell_skill_gem_level_+']}]
        text = buildplan.render_sections(tb.GOALS_BUILD, {
            'statDefs': defs, 'stages': [{'id': 'start', 'name': 'Кампания', 'attrs': [],
                                          'stats': {'order': ['chaos_damage', 'chaos_lvl'], 'sum': ['res_cold', 'life'], 'tie': []}}]})
        app = self.app(text)
        self.assertEqual(app.plan_problems, [])
        table = app.catalog['stats']['stats']
        self.assertEqual(table['chaos_damage']['line'], 'chaos_damage_+%')
        self.assertNotIn('line', table['chaos_lvl'])
        self.assertEqual(app.catalog['lang']['ru']['statNames']['chaos_damage'][0], '#% увеличение урона хаосом')
        # редактор её не показывает; файл, пока его не пишут, не меняется
        self.assertEqual(app.build_view()['statDefs'], defs[1:])
        self.assertEqual(self.build.read_bytes().decode('utf-8'), text.replace('\n', '\r\n'))
        self.assertEqual(planlib.file_version(text), 2)
        # первая запись билда (название) — запись-свойство уходит из файла, ссылки остаются, ответы те же
        ok, problems = app.save_build({'title': 'Хаос'})
        self.assertEqual((ok, problems), (True, []))
        build = json.loads(self.build.read_bytes().decode('utf-8'))
        self.assertEqual((build['title'], build['statDefs']), ('Хаос', defs[1:]))
        self.assertEqual(build['stages'][0]['stats']['order'], ['chaos_damage', 'chaos_lvl'])
        self.assertEqual(app.catalog['stats']['stats']['chaos_damage'], table['chaos_damage'])
        self.assertEqual(app.plan_problems, [])


if __name__ == '__main__':
    unittest.main()
