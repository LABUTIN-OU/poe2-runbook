# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""«Проверка билда» о камнях поддержки одной категории в двух гнёздах умения (buildcheck.support_findings): второй такой
игра в умение не вставит (ItemDescriptionSupportSkillGem), а проверка об этом молчала — «Искра» с двумя «Последними
вздохами» замечаний не давала. Судит она только о том, чего план ждёт в обоих гнёздах разом: камни одного гнезда
сменяют друг друга.
Запуск: python -X utf8 -m unittest planner.test_supportpairs"""
import os
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import buildcheck  # noqa: E402
import core  # noqa: E402
import gamedata  # noqa: E402
import granted  # noqa: E402
import i18n  # noqa: E402

GASP, CHAIN1, CHAIN2, MUSTER = 'Последний вздох (Last Gasp)', 'Цепь I (Chain I)', 'Цепь II (Chain II)', 'Сборище (Muster)'
SPARK, CONTAGION = 'Искра (Spark)', 'Инфекция (Contagion)'
STEPS = [{'id': 's%d' % i, 'zone': z, 'name': 'Шаг %d' % i} for i, z in enumerate(('G1_1', 'G2_1', 'G3_1', 'G3_3'))]


class SupportPairsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(Path(HERE).parent / 'catalog' / 'data')
        names = {g.get('name') for g in ((cls.cat or {}).get('gems') or {}).values() if g.get('type') == 'support'}
        if not {'Last Gasp', 'Chain I', 'Chain II', 'Muster'} <= names:
            raise unittest.SkipTest('в каталоге данных игры нет камней поддержки этого теста')

    def plan(self, *sockets, skill=SPARK, extra=(), **own):
        """План, собранный как на сервере: умение и его гнёзда по порядку. Гнездо — камень или список сменяющих друг
        друга; камень — название или (название, поля цели)."""
        goals = [dict({'id': 'sk', 'kind': 'skill', 'title': skill}, **own)]
        for n, chain in enumerate(sockets, 1):
            for k, gem in enumerate(chain if isinstance(chain, list) else [chain]):
                title, fields = gem if isinstance(gem, tuple) else (gem, {})
                goals.append(dict({'id': 'g%d%s' % (n, 'abc'[k]), 'kind': 'support', 'title': title, 'for': 'sk', 'part': 'p%d' % n}, **fields))
        raw = {'title': 'проба', 'steps': STEPS, 'slots': [], 'goals': goals + list(extra)}
        plan, problems = core.norm_plan(gamedata.with_facts(self.cat, granted.add(self.cat, raw)), self.cat)
        self.assertEqual(problems, [])
        return plan

    def found(self, *sockets, **kw):
        """Замечания проверки: [(цель, где)]."""
        return [(f['goal'], str(f['where']) if f.get('where') else None) for f in buildcheck.support_findings(self.cat, self.plan(*sockets, **kw))]

    def test_the_same_gem_in_two_sockets(self):
        """Сам случай: «Искра» с двумя «Последними вздохами». Замечание — у второго камня, в общем списке «Проверки»."""
        plan = self.plan(GASP, MUSTER, GASP)
        found = [f for f in buildcheck.run(self.cat, plan, {}, None) if f.get('goal') == 'g3a']
        self.assertEqual([(f['kind'], f['level'], f['tab'], str(f['what']), str(f['text']), f.get('where')) for f in found],
                         [('plan', 'bad', 'gems', 'Последний вздох (Last Gasp) → Искра (Spark)',
                           'Камень поддержки этой категории в умении уже есть — «Последний вздох (Last Gasp)» в гнезде 1: '
                           'второй игра вставить не даст', None)])
        # группа замечаний на странице такая есть: замечание с незнакомым видом список не показал бы
        page = (Path(HERE) / 'static' / 'admin.html').read_text(encoding='utf-8')
        self.assertIn("CHECK_GROUPS = [['plan', ", page)
        # три одинаковых — замечание у второго и у третьего, оба называют первое гнездо
        got = buildcheck.support_findings(self.cat, self.plan(GASP, GASP, GASP))
        self.assertEqual([(f['goal'], 'в гнезде 1:' in f['text']) for f in got], [('g2a', True), ('g3a', True)])

    def test_ranks_of_one_gem(self):
        """«Цепь I» и «Цепь II» — одна категория игры: рядом им не стоять, а сменить друг друга в одном гнезде можно."""
        self.assertEqual(self.found(CHAIN1, CHAIN2), [('g2a', None)])
        self.assertIn('«Цепь I (Chain I)» в гнезде 1', buildcheck.support_findings(self.cat, self.plan(CHAIN1, CHAIN2))[0]['text'])
        self.assertEqual(self.found([CHAIN1, CHAIN2], GASP), [])

    def test_different_gems_of_one_category(self):
        """Одна категория игры бывает и у камней с разными именами — таких категорий 80 (SupportGems.Family): «Выжигающее» и
        «Обжигающее пламя», «Овладение огнём» и «Овладение физическим», «Кровожадность» и «Ярость». Второй такой игра в умение не
        вставит, а проверка судила по имени и молчала. У «Расширения» категорий две — оно спорит с камнем каждой, а они между
        собой — нет. Сменить друг друга в одном гнезде можно."""
        gem = lambda en: '%s (%s)' % (((self.cat['lang']['ru'].get('gems') or {}).get(en) or 'Камень'), en)       # noqa: E731
        for a, b in (('Scouring Flame', 'Searing Flame I'), ('Fire Mastery', 'Physical Mastery'), ('Bloodthirst', 'Rage II'),
                     ('Expand', 'Magnified Area I'), ('Expand', 'Unleash')):
            self.assertEqual(self.found(gem(a), GASP, gem(b)), [('g3a', None)], (a, b))
            self.assertIn('«%s» в гнезде 1' % gem(a), buildcheck.support_findings(self.cat, self.plan(gem(a), gem(b)))[0]['text'])
            self.assertEqual(self.found([gem(a), gem(b)], GASP), [], (a, b))
        self.assertEqual(self.found(gem('Magnified Area I'), gem('Unleash')), [])
        self.assertEqual(self.found(gem('Searing Flame I'), gem('Fire Mastery')), [])

    def test_a_catalogue_without_categories(self):
        """Каталог прежней версии игры категорий не знает: тот же камень и его ступени проверка узнаёт по имени, об остальном молчит."""
        old = dict(self.cat, gems={k: {f: v for f, v in g.items() if f != 'categories'} for k, g in self.cat['gems'].items()})
        for sockets, want in (((CHAIN1, CHAIN2), ['g2a']), ((GASP, GASP), ['g2a']), (('Камень (Scouring Flame)', 'Камень (Searing Flame I)'), [])):
            self.assertEqual([f['goal'] for f in buildcheck.support_findings(old, self.plan(*sockets))], want)

    def test_the_socket_is_called_as_in_the_editor(self):
        """Гнездо в замечании — тем же словом, каким его зовёт редактор над самим камнем: в корейском гнездо умения и гнездо
        самоцвета в дереве — разные слова."""
        phrase = 'Камень поддержки этой категории в умении уже есть — «{0}» в гнезде {1}: второй игра вставить не даст'
        langs = [x['code'] for x in i18n.languages() if x['code'] != i18n.SOURCE]
        self.assertGreater(len(langs), 8)
        for lang in langs:
            self.assertIn(i18n.to(i18n.tr('Гнездо'), lang).lower(), i18n.to(i18n.tr(phrase), lang).lower(), lang)

    def test_what_is_allowed(self):
        """Разные камни в одном умении и один камень в двух умениях — не замечание; камня, которого игра не знает, эта
        проверка не судит (о нём — name_findings), как и пустой строки."""
        self.assertEqual(self.found(GASP, CHAIN1, MUSTER), [])
        other = [{'id': 'co', 'kind': 'skill', 'title': CONTAGION}, {'id': 'x', 'kind': 'support', 'title': GASP, 'for': 'co'}]
        self.assertEqual(self.found(GASP, extra=other), [])
        self.assertEqual(self.found('Моё (Mine)', 'Моё (Mine)'), [])
        plan = self.plan(GASP, GASP)
        for g in plan['goals']:
            if g['kind'] == 'support':
                g['title'] = ''
        self.assertEqual(buildcheck.support_findings(self.cat, plan), [])
        self.assertEqual(buildcheck.support_findings({}, self.plan(GASP, GASP)), [])
        self.assertEqual(buildcheck.support_findings(None, self.plan(GASP, GASP)), [])

    def test_gems_that_change_places(self):
        """Камни одного гнезда сменяют друг друга: без сроков план не говорит, что одинаковые стоят разом, — молчим."""
        # «Последний вздох» переезжает во второе гнездо, когда в первое встаёт «Сборище»
        self.assertEqual(self.found([GASP, MUSTER], GASP), [])
        self.assertEqual(self.found(GASP, [GASP, MUSTER]), [])
        # последние камни обоих гнёзд — одинаковые: так план и останется
        self.assertEqual(self.found([MUSTER, GASP], GASP), [('g2a', None)])
        self.assertEqual(self.found([MUSTER, GASP], [CHAIN1, GASP]), [('g2b', None)])

    def test_steps_of_the_gems(self):
        """Со сроками видно, стоят ли одинаковые разом: от «Вставить» камня до «Вставить» следующего или «Снять»."""
        at = lambda n, **kw: dict({'need': 's%d' % n}, **kw)       # noqa: E731
        # первый до шага 3, второй — с шага 1: вместе на шагах 1 и 2
        self.assertEqual(self.found([(GASP, at(0)), (MUSTER, at(3))], (GASP, at(1))), [('g2a', 'шаги «Шаг 1» — «Шаг 2»')])
        self.assertEqual(self.found([(GASP, at(0)), (MUSTER, at(2))], (GASP, at(1))), [('g2a', 'шаг «Шаг 1»')])
        # на одном шаге камень переставили из гнезда в гнездо
        self.assertEqual(self.found([(GASP, at(0)), (MUSTER, at(2))], (GASP, at(2))), [])
        self.assertEqual(self.found((GASP, at(0, until='s2')), (GASP, at(2))), [])
        self.assertEqual(self.found((GASP, at(0, until='s2')), (GASP, at(1))), [('g2a', 'шаг «Шаг 1»')])
        # «Снять» умения — до него стоят оба: шаги не называются, это всё время умения
        self.assertEqual(self.found(GASP, GASP, until='s2'), [('g2a', None)])

    def test_curses_of_a_meta_skill_are_not_judged(self):
        """Правило игры — о камнях поддержки: два одинаковых проклятия в «Богохульстве» проверка не судит."""
        curse = 'Путы времени (Temporal Chains)'
        plan = self.plan(curse, curse, skill='Богохульство (Blasphemy)')
        self.assertTrue(all(g.get('skillGem') for g in plan['goals'] if g['kind'] == 'support'))
        self.assertEqual(buildcheck.support_findings(self.cat, plan), [])

    def test_words_on_every_language(self):
        """Слова замечания переведены: на другом языке страницы русских букв в них нет, гнездо и камень названы."""
        found = buildcheck.support_findings(self.cat, self.plan(GASP, GASP))[0]
        for lang in [x['code'] for x in i18n.languages() if x['code'] != 'ru']:
            names = i18n.Names(lang, self.cat, None, gamedata.names_pack(self.cat, lang))
            text = i18n.render(found['text'], lang, names)
            self.assertNotRegex(text, '[А-Яа-яЁё]', lang)
            self.assertIn('1', text, lang)
            self.assertIn(names.of(GASP), text, lang)


if __name__ == '__main__':
    unittest.main()
