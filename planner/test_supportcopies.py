# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""«Проверка билда» об одном и том же камне поддержки в двух умениях (buildcheck.copy_findings). Династический камень и камень,
который с постоянным умением даёт эффект самому герою, игра держит у героя в одном экземпляре: «Ваш персонаж уже использует такой
камень поддержки». План каталога с «Ясностью ума II» в «Оздоровлении» и в «Истощающем присутствии» проверка пропускала молча.
Запуск: python -X utf8 -m unittest planner.test_supportcopies"""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCES = HERE.parent / 'catalog' / 'sources'
sys.path.insert(0, str(HERE))
import buildcheck  # noqa: E402
import core  # noqa: E402
import gamedata  # noqa: E402
import granted  # noqa: E402
import i18n  # noqa: E402
import places  # noqa: E402

CLARITY1, CLARITY2 = 'Ясность ума I (Clarity I)', 'Ясность ума II (Clarity II)'
VITALITY1, VITALITY2 = 'Живучесть I (Vitality I)', 'Живучесть II (Vitality II)'
GASP, CHAIN, FLOW = 'Последний вздох (Last Gasp)', 'Цепь I (Chain I)', "Поток Ракиаты (Rakiata's Flow)"
CONV, PRESENCE = 'Оздоровление (Convalescence)', 'Истощающее присутствие (Withering Presence)'
SPARK, CONTAGION = 'Искра (Spark)', 'Инфекция (Contagion)'
SOLUS, HELMET = 'Солипсист (Solus Ipse)', 'Шлемы (Helmet)'
# неогранённый камень 4 уровня («Ясность ума II») падает с зоны 45 — здесь это «Шаг 3»
STEPS = [dict({'id': 's%d' % i, 'name': 'Шаг %d' % i}, **s) for i, s in enumerate(
    ({'zone': 'G1_1'}, {'zone': 'G2_1'}, {'zone': 'G3_1'}, {'zone': 'G4_1_1'}, {'level': 65}, {'level': 70}))]
NEED = {'Clarity I', 'Clarity II', 'Vitality I', 'Vitality II', 'Last Gasp', 'Chain I', "Rakiata's Flow"}


def at(n, **more):
    return dict({'need': 's%d' % n}, **more)


class SupportCopiesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(HERE.parent / 'catalog' / 'data')
        if not NEED <= {g.get('name') for g in ((cls.cat or {}).get('gems') or {}).values() if g.get('type') == 'support'}:
            raise unittest.SkipTest('в каталоге данных игры нет камней поддержки этого теста')

    def plan(self, *skills, gear=(), steps=STEPS):
        """План, собранный как на сервере. Умение — (название, гнёзда…) или ((название, поля цели), гнёзда…); гнездо — камень или
        список сменяющих друг друга; камень — название или (название, поля цели). gear — [(слот, название, поля)]."""
        goals, pair = [], lambda x: x if isinstance(x, tuple) else (x, {})      # noqa: E731
        for n, (skill, *sockets) in enumerate(skills, 1):
            title, fields = pair(skill)
            goals.append(dict({'id': 'k%d' % n, 'kind': 'skill', 'title': title}, **fields))
            for m, chain in enumerate(sockets, 1):
                for i, (title, fields) in enumerate(map(pair, chain if isinstance(chain, list) else [chain])):
                    goals.append(dict({'id': 'k%d-%d%s' % (n, m, 'abc'[i]), 'kind': 'support', 'title': title, 'for': 'k%d' % n,
                                       'part': 'p%d' % m}, **fields))
        goals += [dict({'id': 'i%d' % n, 'slot': slot, 'title': title}, **fields) for n, (slot, title, fields) in enumerate(gear, 1)]
        raw = {'title': 'проба', 'steps': list(steps), 'slots': [], 'goals': goals}
        plan, problems = core.norm_plan(gamedata.with_facts(self.cat, granted.add(self.cat, raw)), self.cat)
        self.assertEqual(problems, [])
        return plan

    def found(self, *skills, **kw):
        """Замечания: [(цель, с какого шага, где)]."""
        return [(f['goal'], f['since'], str(f['where'])) for f in buildcheck.copy_findings(self.cat, self.plan(*skills, **kw))]

    def test_the_plan_of_the_catalogue(self):
        """Сам случай: замечание — у обоих камней одними словами: в списке «Проверки» это одна строка с двумя камнями."""
        plan = self.plan((CONV, (CLARITY2, at(4))), (PRESENCE, CHAIN, (CLARITY2, at(4))))
        found = [f for f in buildcheck.run(self.cat, plan, {}, None) if f['kind'] == 'plan']
        self.assertEqual([(f['goal'], str(f['what'])) for f in found], [('k1-1a', '%s → %s' % (CLARITY2, CONV)), ('k2-2a', '%s → %s' % (CLARITY2, PRESENCE))])
        self.assertEqual({(f['kind'], f['level'], f['tab'], f['since'], str(f['where']), str(f['text']), str(f['detail'])) for f in found}, {
            ('plan', 'bad', 'gems', 'Шаг 4', 'с шага «Шаг 4»',
             'Такой камень поддержки у героя может быть только один, а по плану он стоит в умениях: «%s», «%s»' % (CONV, PRESENCE),
             'игра пишет: ваш персонаж уже использует такой камень поддержки')})

    def test_which_gems_the_game_keeps_single(self):
        """Граница — метки камня: династический и тот, что с постоянным умением даёт эффект герою. Остальные игра даёт повторить."""
        one = gamedata.single_supports(self.cat)
        self.assertEqual({n: one.get(n) for n in sorted(NEED)}, {
            'Clarity I': False, 'Clarity II': False, 'Vitality I': False, 'Vitality II': False, "Rakiata's Flow": True, 'Last Gasp': None, 'Chain I': None})
        for gem, much in ((CLARITY2, True), (VITALITY1, True), (FLOW, True), (GASP, False), (CHAIN, False)):
            self.assertEqual(bool(self.found((CONV, gem), (PRESENCE, gem))), much, gem)
        self.assertEqual([gamedata.single_supports(x) for x in (None, {}, {'gems': None})], [{}] * 3)

    def test_what_is_allowed(self):
        """Ступени одного камня — разные камни: у одного героя стоят вместе. Один камень — одно умение; камня, которого игра не
        знает, проверка не судит, как и пустой строки."""
        self.assertEqual(self.found((CONV, CLARITY1, VITALITY2), (PRESENCE, CLARITY2, VITALITY1)), [])
        self.assertEqual(self.found((CONV, CLARITY2), (PRESENCE, CHAIN)), [])
        self.assertEqual(self.found((CONV, 'Моё (Mine)'), (PRESENCE, 'Моё (Mine)')), [])
        plan = self.plan((CONV, CLARITY2), (PRESENCE, CLARITY2))
        self.assertEqual([buildcheck.copy_findings(cat, plan) for cat in (None, {})], [[], []])
        for title in ('', None):
            goals = [dict(g, title=title) if g['kind'] == 'support' else g for g in plan['goals']]
            self.assertEqual(buildcheck.copy_findings(self.cat, dict(plan, goals=goals)), [])
        # два таких в гнёздах одного умения — другое замечание (support_findings), и оно одно
        plan = self.plan((CONV, CLARITY2, CLARITY2))
        self.assertEqual([f['goal'] for f in buildcheck.run(self.cat, plan, {}, None) if f.get('goal') in ('k1-1a', 'k1-2a')], ['k1-2a'])

    def test_a_gem_that_moves(self):
        """Камень переставляют из умения в умение: замечание — только о шагах, где план держит оба."""
        both = lambda a, b: self.found((CONV, a), (PRESENCE, b))                                # noqa: E731
        rows = lambda since, where: [(g, since, where) for g in ('k1-1a', 'k2-1a')]             # noqa: E731
        self.assertEqual(both((CLARITY1, at(0, until='s2')), (CLARITY1, at(2))), [])            # «Снять» — и вставить в другое
        self.assertEqual(both([(CLARITY1, at(0)), (CLARITY2, at(3))], (CLARITY1, at(3))), [])   # в гнезде его сменил следующий
        self.assertEqual(both((CLARITY1, at(0, until='s3')), (CLARITY1, at(2))), rows('Шаг 2', 'шаг «Шаг 2»'))
        self.assertEqual(both([(CLARITY1, at(0)), (CLARITY2, at(4))], (CLARITY1, at(2))), [
            ('k1-1a', 'Шаг 2', 'шаги «Шаг 2» — «Шаг 3»'), ('k2-1a', 'Шаг 2', 'шаги «Шаг 2» — «Шаг 3»')])
        self.assertEqual(both((CLARITY1, at(1)), (CLARITY1, at(3))), rows('Шаг 3', 'с шага «Шаг 3»'))
        # без срока план не говорит, когда камень сменят: оба могли и не встретиться
        self.assertEqual(both([CLARITY1, CLARITY2], CLARITY1), [])
        self.assertEqual(both([CLARITY1, CLARITY2], [CLARITY1, CHAIN]), [])

    def test_the_time_of_the_skill(self):
        """Умение сняли — и камень освободился; умение взяли позже — камень раньше него не стоит."""
        gem, skill = (CLARITY1, at(1)), lambda n, **kw: (PRESENCE, at(n, **kw))                 # noqa: E731
        self.assertEqual(self.found(((CONV, {'until': 's3'}), gem), (skill(3), gem)), [])
        self.assertEqual([x[1:] for x in self.found((CONV, gem), (skill(3), gem))], [('Шаг 3', 'с шага «Шаг 3»')] * 2)
        self.assertEqual([x[1:] for x in self.found((CONV, gem), (skill(2, until='s4'), gem))], [('Шаг 2', 'шаги «Шаг 2» — «Шаг 3»')] * 2)
        # свой срок камня длиннее срока умения: без умения камень не стоит
        self.assertEqual(self.found(((CONV, {'until': 's3'}), (CLARITY1, at(1, until='s5'))), (skill(3), gem)), [])

    def test_gems_without_a_step(self):
        """Камень без срока стоит, как только его можно вставить, а умение — как только его камень огранят: неогранённые камни старших
        уровней падают не с первой зоны. Маршрут до них может и не дойти — тогда судить не о чем."""
        self.assertEqual({x[1:] for x in self.found((SPARK, CLARITY1), (CONTAGION, CLARITY1))}, {('Шаг 0', 'с шага «Шаг 0»')})
        self.assertEqual({x[1:] for x in self.found((CONV, CLARITY1), (PRESENCE, CLARITY1))}, {('Шаг 1', 'с шага «Шаг 1»')})
        self.assertEqual(self.found((CONV, CLARITY1), (PRESENCE, CLARITY1), steps=STEPS[:1]), [])
        self.assertEqual({x[1:] for x in self.found((CONV, CLARITY2), (PRESENCE, CLARITY2))}, {('Шаг 3', 'с шага «Шаг 3»')})
        self.assertEqual({x[1:] for x in self.found((CONV, CLARITY2), (PRESENCE, (CLARITY2, at(4))))}, {('Шаг 4', 'с шага «Шаг 4»')})
        self.assertEqual({x[1:] for x in self.found((CONV, [CLARITY1, CLARITY2]), (PRESENCE, [CLARITY1, CLARITY2]))}, {('Шаг 3', 'с шага «Шаг 3»')})
        self.assertEqual(self.found((CONV, CLARITY2), (PRESENCE, CLARITY2), steps=STEPS[:3]), [])
        # третье гнездо делает сфера златокузнеца: раньше неё камню стоять негде
        two = (CONV, CHAIN, GASP, CLARITY1), (PRESENCE, CLARITY1)
        self.assertGreater(int(self.found(*two)[0][1][-1]), 0)

    def test_the_helmet_that_allows_copies(self):
        """«Солипсист (Solus Ipse)»: ещё по две копии каждого династического, пока он на герое; другим камням он не поможет."""
        three, four = [(s, FLOW) for s in (CONV, PRESENCE, SPARK)], [(s, FLOW) for s in (CONV, PRESENCE, SPARK, CONTAGION)]
        worn = [('helmet', SOLUS, {})]
        self.assertEqual(len(self.found(*three)), 3)
        self.assertEqual(self.found(*three, gear=worn), [])
        found = buildcheck.copy_findings(self.cat, self.plan(*four, gear=worn))
        self.assertEqual([(f['goal'], f.get('detail')) for f in found], [('k%d-1a' % n, None) for n in (1, 2, 3, 4)])
        self.assertEqual({str(f['text']) for f in found}, {'Таких камней поддержки у героя может быть не больше 3, а по плану они стоят в умениях: '
                                                           '«%s», «%s», «%s», «%s»' % (CONV, PRESENCE, SPARK, CONTAGION)})
        both = [(CONV, FLOW, CLARITY2), (PRESENCE, FLOW, CLARITY2), (SPARK, FLOW)]
        self.assertEqual([x[0] for x in self.found(*both, gear=worn)], ['k1-2a', 'k2-2a'])
        # второй такой же в самом умении — замечание о двух гнёздах, а умений с этим камнем по-прежнему три
        twice = self.plan((CONV, FLOW, FLOW), *three[1:], gear=worn)
        self.assertEqual((buildcheck.copy_findings(self.cat, twice), [f['goal'] for f in buildcheck.support_findings(self.cat, twice)]), ([], ['k1-2a']))
        # шлем надевают на третьем шаге и сменяют на пятом: до него и после него камень снова один (камни духа — с первого шага)
        worn = [('helmet', HELMET, {'use': 's0'}), ('helmet', SOLUS, {'use': 's3'}), ('helmet', HELMET, {'use': 's5'})]
        self.assertEqual({x[1:] for x in self.found(*[(s, (FLOW, at(0))) for s, _gem in three], gear=worn)},
                         {('Шаг 1', 'шаги «Шаг 1» — «Шаг 2»'), ('Шаг 5', 'с шага «Шаг 5»')})
        # камни без срока стоят наверняка к концу: о времени до шлема план не говорит
        self.assertEqual({x[1:] for x in self.found(*three, gear=worn)}, {('Шаг 5', 'с шага «Шаг 5»')})
        self.assertEqual(self.found(*three, gear=worn[:2]), [])

    def test_the_rule_of_the_helmet_is_in_the_catalogue(self):
        """Предмет правила каталог знает; предметы плана называет places.uniques — с шагами, пока их носят."""
        self.assertEqual({n: (self.cat['uniques'].get(n) or {}).get('class') for n in self.cat['rules']['lineageCopies']}, {'Solus Ipse': 'Helmet'})
        worn = lambda *gear: places.uniques(self.cat, self.plan((SPARK, CHAIN), gear=gear))     # noqa: E731
        self.assertEqual(worn(('helmet', SOLUS, {'use': 's2'}), ('helmet', HELMET, {'use': 's4'}), ('body', 'Нательные доспехи (Body Armour)', {})),
                         [(2, 3, {'Solus Ipse'})])
        self.assertEqual(worn(('helmet', HELMET, {})), [])

    @unittest.skipUnless((SOURCES / 'current.txt').is_file(), 'нужны таблицы игры (catalog/sources)')
    def test_no_other_property_of_the_game_allows_copies(self):
        """Правило записано руками (catalog/extra/game.json). Предел двигает один стат игры: сколько свойств с ним — столько и предметов в
        правиле, и числа те же. Обновление игры добавило ещё одно — этот тест о нём скажет."""
        mods = json.loads((SOURCES / (SOURCES / 'current.txt').read_text(encoding='utf-8').strip() / 'mods.json').read_text(encoding='utf-8'))
        found = [x.get('max') for m in mods.values() for x in m.get('stats') or () if x.get('id') == 'lineage_support_gem_limit_+']
        self.assertEqual(sorted(found), sorted(self.cat['rules']['lineageCopies'].values()))

    def test_words_on_every_language(self):
        """Слова замечания и его пояснения переведены: русских букв на другом языке нет, умения названы, а число — на месте."""
        langs = [x['code'] for x in i18n.languages() if x['code'] != i18n.SOURCE]
        self.assertGreater(len(langs), 8)
        four = [(s, FLOW) for s in (CONV, PRESENCE, SPARK, CONTAGION)]
        for skills, gear, much in ((((CONV, CLARITY2), (PRESENCE, CLARITY2)), (), ''), (four, [('helmet', SOLUS, {})], '3')):
            f = buildcheck.copy_findings(self.cat, self.plan(*skills, gear=gear))[0]
            for lang in langs:
                names = i18n.Names(lang, self.cat, None, gamedata.names_pack(self.cat, lang))
                text = i18n.render(f['text'], lang, names)
                self.assertNotRegex(text + i18n.render(f.get('detail') or '', lang, names), '[А-Яа-яЁё]|%', lang)
                self.assertIn(much, text, lang)
                for skill, *_ in skills:
                    self.assertIn(names.of(skill), text, lang)


if __name__ == '__main__':
    unittest.main()
