# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Списки статов этапа и слотов (задание 1, 2026-11-30): этап с чистого листа, список в трёх группах («решают по
порядку», «складываются», «если остальное равно»), свой список слота на этапе, одна функция «действующий список
слота на шаге», программа стат только понижает, перевод плана прежнего вида.
Запуск: python -m unittest planner.test_stagelists"""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import buildcheck  # noqa: E402
import buildstage  # noqa: E402
import core  # noqa: E402
import gamedata  # noqa: E402
import herostats  # noqa: E402
import jewels  # noqa: E402
import planguard  # noqa: E402
import test_herostats as th  # noqa: E402
from test_herostats import STAGED, TREE_LINES, body, boots, text  # noqa: E402

EMPTY = {'order': [], 'sum': [], 'tie': []}


def groups(order=(), sum=(), tie=()):     # noqa: A002 — слова групп, как в файле
    return {'order': list(order), 'sum': list(sum), 'tie': list(tie)}


class Base(th.Base):
    """Учебный каталог и билд с двумя этапами (test_herostats.STAGED): броня в кампании, энергощит на картах."""

    def setUp(self):
        super().setUp()
        # как в test_herostats.StageTest: базы требуют атрибут своего рода; здоровье теряет смысл с узлом «Maximum Life is 1»
        self.cat['bases']['Armours/Body/Plate']['req'] = {'level': 33, 'str': 54}
        self.cat['bases']['Armours/Helmets/Hat']['req'] = {'level': 20, 'int': 30}
        self.cat['stats']['stats']['int'] = {'ids': ['int'], 'local': []}
        self.cat['stats']['order'].append('int')
        self.cat['stats']['stats']['life']['void'] = ['Maximum Life is 1']

    def upgraded(self):
        return dict(STAGED, stages=herostats.upgrade_stages(self.cat, STAGED, TREE_LINES))

    def ids(self, lst):
        return {g: [x['id'] for x in lst[g]] for g in buildstage.GROUPS}


class UpgradeTest(Base):
    def test_old_stages_become_clean_slate_with_rare_stats_first(self):
        """Перевод плана прежнего вида: каждый этап записывает всё, что на нём действовало (дерево, защита, атрибуты,
        статы — с прежних этапов тоже); что программа считала на этапе редким (stage_rare), встаёт в «решают по
        порядку» в своём порядке — сначала названные этапом, потом добавленные выбором защиты; остальное, что этап
        назвал, — в «складываются»; «если остальное равно» пусто, своих списков нет."""
        up = herostats.upgrade_stages(self.cat, STAGED, TREE_LINES)
        self.assertEqual(up, [
            {'id': 'armour', 'name': 'Кампания', 'tree': 'early', 'kind': 'str_armour', 'attrs': ['str'],
             'stats': groups(['minion_level', 'spirit', 'speed', 'armour'], ['res_fire', 'res_cold', 'life'])},
            {'id': 'es', 'from': 'maps', 'name': 'Карты', 'tree': 'late', 'kind': 'int_armour', 'attrs': [],
             'stats': groups(['minion_level', 'spirit', 'speed', 'es'], ['res_fire', 'res_cold', 'life'])}])
        self.assertTrue(buildstage.clean(up))
        self.assertFalse(buildstage.clean(STAGED['stages']))
        # уже нового вида или этапов нет — переводить нечего
        self.assertIsNone(herostats.upgrade_stages(self.cat, dict(STAGED, stages=up), TREE_LINES))
        self.assertIsNone(herostats.upgrade_stages(self.cat, dict(STAGED, stages=[]), TREE_LINES))
        # прочие поля этапа и записи стата (свой порог) остаются
        odd = dict(STAGED, stages=[dict(STAGED['stages'][0], note='своё', stats=[{'id': 'res_cold', 'cap': 80}, {'id': 'speed'}])])
        self.assertEqual(herostats.upgrade_stages(self.cat, odd, TREE_LINES)[0]['stats'], groups(['speed', 'armour'], [{'id': 'res_cold', 'cap': 80}]))
        self.assertEqual(herostats.upgrade_stages(self.cat, odd, TREE_LINES)[0]['note'], 'своё')

    def test_answers_are_the_same_after_the_upgrade(self):
        """Ответы сравнения до и после перевода — те же: редкий стат решает первым, остальное складывается."""
        new = self.upgraded()
        self.wear('boots', boots('+30% к сопротивлению огню', '+60 к максимуму здоровья'))
        self.wear('body', body('+50 к максимуму здоровья', armour=400))
        # На картах здоровье отменит узел «Иммунитет к хаосу» версии дерева этапа: раньше оно выпадало из сравнения
        # сразу, теперь — когда герой узел взял (taken), а до того стоит в «если остальное равно» (программа только
        # понижает): ответ тот же, строка здоровья — внизу.
        line = lambda ln: (ln['id'], ln['cls'], ln['d'], bool(ln.get('decides')))      # noqa: E731
        for pos, taken in ((0, None), (1, ['ci']), (1, None)):
            for slot, item in (('boots', boots('30% повышение скорости передвижения')), ('boots', boots('+40% к сопротивлению огню')),
                               ('body', body(armour=300)), ('body', body('+80 к максимуму здоровья', armour=420))):
                a = self.cmp(slot, item, plan=herostats.at_step(self.cat, STAGED, pos, TREE_LINES))
                b = self.cmp(slot, item, plan=herostats.at_step(self.cat, new, pos, TREE_LINES, taken=taken))
                low = [line(ln) for ln in b['lines'] if ln.get('group') == 'tie']
                self.assertEqual([line(ln) for ln in a['lines']], [line(ln) for ln in b['lines'] if ln.get('group') != 'tie'], (pos, slot))
                self.assertEqual({x[0] for x in low}, {'life'} if low else set(), (pos, slot, taken))
                if pos == 0 or taken:
                    self.assertEqual((low, a['verdict'], a['score']), ([], b['verdict'], b['score']), (pos, slot))
                elif b['byTie']:
                    # выше всё равно — решает здоровье внизу (у кого его больше), пока узел не взят
                    self.assertEqual((a['verdict'], slot, [ln['id'] for ln in b['lines'] if ln.get('decides')]), ('same', 'body', ['life']))
                else:
                    self.assertEqual((a['verdict'], a['score']), (b['verdict'], b['score']), (pos, slot))

    def test_plan_reads_both_shapes(self):
        """Чтение плана: список группами и свои списки слотов; стат — один раз на весь список; слот — из билда."""
        raw = dict(self.upgraded())
        raw['stages'] = [dict(raw['stages'][0], slotStats={'body': groups(['life'], [], ['spirit']), 'nope': EMPTY,
                                                            'belt': groups(['res_cold'], ['res_cold'])}), raw['stages'][1]]
        problems = []
        plan = {'steps': raw['steps'], 'tree': raw['tree'], 'atlas': {'phases': []}, 'slots': raw['slots']}
        out = core.norm_stages(raw, plan, self.cat, problems)
        self.assertEqual(problems, ['Этап «armour»: свой список статов — у слота, которого в билде нет',
                                    'Этап «armour», свой список слота «belt»: стат «res_cold» записан дважды'])
        self.assertEqual(self.ids(out[0]['stats'])['order'], ['minion_level', 'spirit', 'speed', 'armour'])
        self.assertEqual({s: self.ids(v) for s, v in out[0]['slotStats'].items()},
                         {'body': groups(['life'], [], ['spirit']), 'belt': groups(['res_cold'])})


class CleanSlateTest(Base):
    def test_a_stage_names_everything_itself(self):
        """Этап с чистого листа: чего он не назвал, того на нём нет (не с прежнего этапа). Это — замечание проверки
        билда («Выбор не сделан»), а не молчаливое значение."""
        up = herostats.upgrade_stages(self.cat, STAGED, TREE_LINES)
        bare = {'id': 'es', 'from': 'maps', 'name': 'Карты', 'stats': groups([], ['res_cold'])}
        plan = dict(STAGED, stages=[up[0], bare])
        e = buildstage.effective(plan['stages'], 1)
        self.assertEqual((e['tree'], e['kind'], e['attrs'], buildstage.ids(e['stats'])), (None, None, None, ['res_cold']))
        # у прежнего вида — как раньше: дерево и защита с прежнего этапа
        old = buildstage.effective(STAGED['stages'], 1)
        self.assertEqual((old['tree'], old['kind'], buildstage.ids(old['stats'])[:2]), ('late', 'int_armour', ['minion_level', 'spirit']))
        # на шаге этапа: ни защиты, ни атрибутов — только то, что он назвал
        self.assertEqual([s['id'] for s in herostats.wanted(herostats.at_step(self.cat, plan, 1, TREE_LINES))], ['res_cold'])
        found = buildcheck.stage_findings(plan)
        self.assertEqual([(f['kind'], f['tab'], f['text']) for f in found],
                         [('choice', 'stages', 'Этап «Карты»: не выбрано — версия дерева, защита')])
        # списков редактор не показывает — о пустом не говорит и проверка
        empty = dict(plan, stages=[up[0], dict(bare, tree='late', kind='int_armour', stats=EMPTY)])
        self.assertEqual(buildcheck.stage_findings(empty), [])
        # у плана прежнего вида таких замечаний нет: там действует наследование
        self.assertEqual(buildcheck.stage_findings(STAGED), [])


class SlotListTest(Base):
    def own(self, **lists):
        up = herostats.upgrade_stages(self.cat, STAGED, TREE_LINES)
        return dict(STAGED, stages=[dict(up[0], slotStats=lists), up[1]])

    def test_own_list_replaces_the_common_one_for_its_slot(self):
        """Свой список слота на этапе заменяет общий для этого слота — и только на этом этапе; это одна функция для
        сравнения, карточки слота и окна сравнения (slot_list)."""
        plan = self.own(body=groups(['life'], ['res_fire'], ['spirit']))
        at = herostats.at_step(self.cat, plan, 0, TREE_LINES)
        self.assertEqual(dict(self.ids(herostats.slot_list(at, 'body')), own=herostats.slot_list(at, 'body')['own']),
                         dict(groups(['life'], ['res_fire'], ['spirit']), own=True))
        common = herostats.slot_list(at, 'boots')
        self.assertEqual((self.ids(common)['order'], common['own']), (['minion_level', 'spirit', 'speed', 'armour'], False))
        # защиту и атрибуты в свой список программа сама не добавляет: в общем — броня и сила, в своём их нет
        self.assertEqual((self.ids(common)['sum'][-1:], 'armour' in str(herostats.slot_list(at, 'body'))), (['str'], False))
        # на этапе карт своего списка нет — общий
        self.assertFalse(herostats.slot_list(herostats.at_step(self.cat, plan, 1, TREE_LINES), 'body')['own'])
        # верхняя группа — по списку слота: на доспехе первым решает здоровье, дух — если остальное равно
        where = herostats.carriers(self.cat, at)
        self.assertEqual([herostats.is_rare(where, s, 'body') for s in ('life', 'spirit', 'res_fire')], [True, False, False])
        self.assertEqual([herostats.is_rare(where, s, 'boots') for s in ('speed', 'life')], [True, False])
        self.assertEqual((herostats.order_numbers(where, at, 'body'), herostats.order_numbers(where, at, 'amulet')),
                         ({'life': 1}, {'minion_level': 1, 'spirit': 2}))
        self.wear('body', body('+60 к максимуму здоровья', armour=300))
        new = body('+70 к духу', armour=300)
        mine = self.cmp('body', new, plan=at)
        self.assertEqual((mine['verdict'], [(ln['id'], ln.get('group'), ln.get('n')) for ln in mine['lines']]),
                         ('worse', [('life', 'order', 1), ('spirit', 'tie', None)]))
        # по общему списку тот же доспех лучше: дух там решает первым
        plain = self.cmp('body', new, plan=herostats.at_step(self.cat, self.upgraded(), 0, TREE_LINES))
        self.assertEqual((plain['verdict'], plain['lines'][0]['id'], plain['lines'][0]['n']), ('better', 'spirit', 1))

    def test_empty_own_list_means_nothing_is_sought(self):
        """Пустой свой список — на этом слоте ничего не ищем: ответ «так же», строк нет, так и сказано (empty)."""
        plan = self.own(belt=EMPTY)
        at = herostats.at_step(self.cat, plan, 0, TREE_LINES)
        self.wear('belt', text('Пояса', 'Сыромятный пояс', '+35% к сопротивлению холоду'))
        res = self.cmp('belt', text('Пояса', 'Сыромятный пояс', '+60 к максимуму здоровья', '+20% к сопротивлению огню'), plan=at)
        self.assertEqual((res['verdict'], res['lines'], res['empty']), ('same', [], True))
        self.assertFalse(self.cmp('boots', boots('+60 к максимуму здоровья'), plan=at)['empty'])
        # карточка слота: по пустому списку нечего показать строками
        key = herostats.hero_keys(at)['belt']
        self.assertEqual(herostats.slot_item(self.cat, at, 'belt', key, self.worn, {})['lines'], [])

    def test_slot_card_follows_the_list_of_its_slot(self):
        """Карточка слота «Игры»: строки по действующему списку слота, верхняя группа первой (n — номер), строка «нет» —
        у стата верхней группы, который слот может нести."""
        plan = self.own(body=groups(['spirit', 'life'], ['res_fire']))
        at = herostats.at_step(self.cat, plan, 0, TREE_LINES)
        self.wear('body', body('+40% к сопротивлению огню', armour=300))
        key = herostats.hero_keys(at)['body']
        lines = herostats.slot_item(self.cat, at, 'body', key, self.worn, {})['lines']
        self.assertEqual([(ln['id'], ln['cls'], ln.get('n'), ln['missing']) for ln in lines],
                         [('spirit', 'scarce', 1, True), ('life', 'scarce', 2, True), ('res_fire', 'need', None, False)])

    def test_editor_gets_what_each_place_has(self):
        """Редактору — на каждом этапе: что на месте бывает (stage_view); из этого поле «Ищем» предлагает свойства."""
        view = herostats.stage_view(self.cat, self.upgraded(), TREE_LINES)
        self.assertEqual(sorted(view), ['armour', 'es'])
        has = {k.split('|')[0]: x['carry'] for k, x in view['armour']['periods'].items()}
        self.assertEqual(set(has), {s['id'] for s in STAGED['slots']})
        # скорость на доспехе не бывает, на сапогах — да; силы в учебном каталоге не несёт ни одно место
        self.assertEqual(('speed' in has['body'], 'speed' in has['boots'], [s for s in has if 'str' in has[s]]), (False, True, []))
        # план прежнего вида — без ответа
        self.assertEqual(herostats.stage_view(self.cat, STAGED, TREE_LINES), {})

    def test_editor_gets_what_each_period_has(self):
        """Вещь на месте меняется посреди этапа: что на нём бывает — по его периодам, каждому своё."""
        plan = self.upgraded()
        plan = dict(plan, stages=plan['stages'][:1], slots=[dict(s, wear=[{'classes': ['Helmet']}, {'from': 'maps', 'classes': ['Boots']}])
                                                            if s['id'] == 'boots' else s for s in plan['slots']])
        view = herostats.stage_view(self.cat, plan, TREE_LINES)['armour']['periods']
        self.assertEqual([k for k in sorted(view) if k.startswith('boots|')], ['boots|', 'boots|maps'])
        one, two = view['boots|'], view['boots|maps']
        for part in ('carry', 'props'):
            self.assertEqual(('speed' in one[part], 'speed' in two[part]), (False, True), part)
        self.assertIn('minion_level', one['carry'])

    def test_editor_gets_game_properties_of_each_place(self):
        """Поле «Ищем» находит и свойства игры (замечание автора № 1, сборка 133): на этапе у места — строки
        свойств, которые бывают аффиксом на его базах (props). Это строки выбора
        свойств (gamedata.affix_lines): строки, меняющей саму вещь («#% увеличение духа» скипетра — внутри его числа), нет;
        скорость передвижения — только у сапог, броня героя — только у пояса. Гнёзд в учебном дереве нет — самоцветов
        и видов (propKinds) нет."""
        view = herostats.stage_view(self.cat, self.upgraded(), TREE_LINES)
        props = {k.split('|')[0]: x['props'] for k, x in view['armour']['periods'].items()}
        self.assertEqual(props['boots'], ['cold', 'fire', 'life', 'speed'])
        self.assertEqual(props['body'], ['cold', 'fire', 'life', 'spirit'])
        self.assertEqual(props['belt'], ['armour', 'cold', 'fire', 'life'])
        self.assertEqual(props['weapon'], ['minion'])
        pick = set(gamedata.affix_lines(self.cat))
        self.assertTrue(all(set(v) <= pick for v in props.values()))
        self.assertEqual(sorted(view['armour']), ['periods'])


class SeekTest(Base):
    """«Проверка билда» об «Ищем»: свойства на этом месте в этот период не бывает (buildcheck.seek_findings)."""

    def found(self, *rows, **plan):
        return [(f['kind'], f['level'], f['tab'], f['slot'], f['text'], f.get('where')) for f in
                buildcheck.seek_findings(self.cat, dict(self.upgraded(), seek=list(rows), **plan))]

    def test_property_that_the_place_never_has(self):
        """Скорость на сапогах бывает, на доспехе — нет; у «Героя» хватает одного места, где свойство бывает."""
        self.assertEqual(self.found({'slot': 'boots', 'stats': ['speed', 'res_fire']}, {'slot': 'hero', 'stats': ['speed', 'spirit']}), [])
        self.assertEqual(self.found({'slot': 'body', 'stats': ['speed', 'life']}),
                         [('game', 'bad', 'items', 'body', 'Не получить: Скорость передвижения на месте «Нательный доспех» не бывает', None)])
        # силы в учебных данных не несёт ни одно место
        self.assertEqual([x[3:5] for x in self.found({'slot': 'hero', 'stats': ['str']})], [('hero', 'Не получить: Сила на месте «Герой» не бывает')])

    def test_half_of_the_hero_is_no_property(self):
        """Урон и выживаемость героя целиком — не свойства вещи: у «Героя» о них сказать нечего."""
        import seek
        self.assertEqual(self.found({'slot': 'hero', 'stats': list(seek.AIMS)}), [])

    def test_each_period_is_judged_by_its_own_items(self):
        """Период с другой вещью: что было верно до него, в нём — уже нет, и сказано, с какого шага."""
        slots = [dict(s, wear=[{'classes': ['Boots']}, {'from': 'maps', 'classes': ['Helmet']}]) if s['id'] == 'boots' else s for s in self.upgraded()['slots']]
        rows = [{'slot': 'boots', 'stats': ['speed']}, {'slot': 'boots', 'from': 'maps', 'stats': ['speed']}]
        got = self.found(*rows, slots=slots)
        self.assertEqual([(x[3], x[5]) for x in got], [('boots', 'с шага «%s»' % next(s.get('name') or s['id'] for s in STAGED['steps'] if s['id'] == 'maps'))])

    def test_what_the_plan_itself_reports(self):
        """Шага нет в маршруте, свойства нет в игре, места нет у героя — об этом говорит сборка плана: второй раз не сказано. Нет раздела или
        данных игры — проверять нечего."""
        self.assertEqual(self.found({'slot': 'body', 'from': 'nowhere', 'stats': ['speed']}, {'slot': 'body', 'stats': ['no_such_stat']},
                                    {'slot': 'no-such-place', 'stats': ['speed']}), [])
        self.assertEqual(self.found(), [])
        self.assertEqual(buildcheck.seek_findings({}, dict(STAGED, seek=[{'slot': 'body', 'stats': ['speed']}])), [])


class GroupsTest(Base):
    def clean(self, order=(), sum=(), tie=()):    # noqa: A002
        stage = {'id': 'one', 'name': 'Один', 'tree': 'early', 'attrs': [], 'stats': groups(order, sum, tie)}
        return herostats.at_step(self.cat, dict(STAGED, stages=[stage]), 0, TREE_LINES)

    def test_top_decides_in_order_sum_adds_up_tie_decides_last(self):
        """Верхняя группа — по порядку, первая заметная разница решает; средняя — сумма; нижняя — сумма, решает
        последней, только когда выше всё равно."""
        self.wear('boots', boots('30% повышение скорости передвижения', '+30% к сопротивлению огню'))
        fast_res = boots('35% повышение скорости передвижения')
        # скорость наверху: она и решает, что бы ни было с сопротивлением
        top = self.cmp('boots', fast_res, plan=self.clean(['speed'], ['res_fire']))
        self.assertEqual((top['verdict'], [ln['id'] for ln in top['lines'] if ln.get('decides')]), ('better', ['speed']))
        # скорость в «складываются»: сумма — сопротивления потеряно больше, чем скорости прибавилось
        mid = self.cmp('boots', fast_res, plan=self.clean([], ['speed', 'res_fire']))
        self.assertEqual((mid['verdict'], mid['byTie'], [ln['id'] for ln in mid['lines'] if ln.get('decides')]), ('worse', False, []))
        # сопротивление внизу: решает «складываются» (скорость), а нижняя группа молчит
        low = self.cmp('boots', fast_res, plan=self.clean([], ['speed'], ['res_fire']))
        fire = next(ln for ln in low['lines'] if ln['id'] == 'res_fire')
        self.assertEqual((low['verdict'], low['byTie'], low['tie'], fire['group']), ('better', False, fire['d'], 'tie'))
        # выше всё равно — решает нижняя группа, её строка обведена
        same_speed = boots('30% повышение скорости передвижения', '+40% к сопротивлению огню')
        last = self.cmp('boots', same_speed, plan=self.clean(['speed'], [], ['res_fire']))
        self.assertEqual((last['verdict'], last['byTie'], [ln['id'] for ln in last['lines'] if ln.get('decides')]),
                         ('better', True, ['res_fire']))
        self.assertEqual([(ln['id'], ln.get('group')) for ln in last['lines']], [('speed', 'order'), ('res_fire', 'tie')])

    def test_a_top_stat_decides_only_on_a_slot_that_carries_it(self):
        """Стат верхней группы решает по порядку на слоте, который может его нести; уникальный предмет с ним на другом
        слоте — в общий счёт, как раньше."""
        at = self.clean(['speed'], ['life'])
        where = herostats.carriers(self.cat, at)
        self.assertEqual([herostats.is_rare(where, 'speed', s) for s in ('boots', 'belt')], [True, False])


class OnlyLowersTest(Base):
    def test_surplus_over_the_cap_goes_to_if_the_rest_is_equal(self):
        """Стат с пределом: часть до предела — в своей группе, излишек сверх предела — в «если остальное равно».
        Раньше излишек не стоил ничего (план прежнего вида — так и осталось)."""
        self.wear('boots', boots('+35% к сопротивлению холоду'))
        self.wear('belt', text('Пояса', 'Сыромятный пояс', '+35% к сопротивлению холоду'))
        new = boots('+10% к сопротивлению холоду')
        stage = {'id': 'one', 'name': 'Один', 'tree': 'early', 'attrs': [], 'stats': groups([], ['res_cold'])}
        at = herostats.at_step(self.cat, dict(STAGED, stages=[stage]), 0, TREE_LINES)
        # герой сверх предела и до, и после (110 → 85): в счёте ничего, а излишек меньше — хуже, когда всё прочее равно
        res = self.cmp('boots', new, extra={'res_cold': 40}, plan=at)
        cold = res['lines'][0]
        self.assertEqual((cold['cls'], cold['d'], cold['tie'], res['score'], res['verdict'], res['byTie'], cold.get('decides')),
                         ('over', 0, round(-25 / 35.0, 2), 0, 'worse', True, True))
        # тот же случай у плана прежнего вида — как раньше: «так же»
        self.assertEqual(self.cmp('boots', new, extra={'res_cold': 40})['verdict'], 'same')
        # до предела — своя группа решает (80 → 55: 20 до предела потеряно; излишек 5 — тоже в минус)
        part = self.cmp('boots', new, extra={'res_cold': 10}, plan=at)['lines'][0]
        self.assertEqual((part['cls'], part['d'], part['tie']), ('need', -0.57, round(-5 / 35.0, 2)))

    def test_a_stat_the_tree_will_void_is_lowered_until_the_node_is_taken(self):
        """Стат, который отменит узел версии дерева этапа (здоровье при «Иммунитете к хаосу»), — в «если остальное
        равно», пока герой узел не взял; взял — не в счёт. Поднять стат программа не может."""
        stage = {'id': 'es', 'name': 'Карты', 'tree': 'late', 'kind': 'int_armour', 'attrs': [], 'stats': groups(['life'], ['res_fire'])}
        plan = dict(STAGED, stages=[stage])
        at = herostats.at_step(self.cat, plan, 0, TREE_LINES)
        self.assertEqual((self.ids(herostats.slot_list(at, 'body')), list(at['lowered'])),
                         (groups([], ['res_fire', 'es'], ['life']), ['life']))
        self.assertEqual(at['lowered']['life']['id'], 'ci')
        taken = herostats.at_step(self.cat, plan, 0, TREE_LINES, taken=['ci'])
        self.assertEqual((self.ids(herostats.slot_list(taken, 'body')), taken['lowered']), (groups([], ['res_fire', 'es']), {}))
        self.assertNotIn('life', [s['id'] for s in herostats.wanted(taken)])
        # без строк дерева узел не узнать — стат на своём месте
        self.assertEqual(self.ids(herostats.slot_list(herostats.at_step(self.cat, plan, 0), 'body'))['order'], ['life'])


class GuardTest(unittest.TestCase):
    def test_new_fields_pass_the_import_gate(self):
        """Чужой план с этапами нового вида принимается; поле не того вида — отказ (planguard)."""
        build = {'version': 2, 'stages': [
            {'id': 'start', 'name': 'Кампания', 'tree': 'start', 'kind': 'str_armour', 'attrs': ['str'],
             'stats': {'order': ['minion_level'], 'sum': ['res_fire', {'id': 'res_cold', 'cap': 80}], 'tie': []},
             'slotStats': {'body': {'order': ['es'], 'sum': [], 'tie': ['spirit']}, 'ring2': EMPTY}},
            {'id': 'old', 'from': 'maps', 'name': 'Карты', 'stats': ['res_fire']}]}
        route = {'steps': [{'id': 'maps'}], 'goals': []}
        self.assertEqual(planguard.problems(route, build), [])
        bad = copy.deepcopy(build)
        bad['stages'][0]['stats']['first'] = ['life']
        bad['stages'][0]['slotStats']['../x'] = EMPTY
        bad['stages'][0]['slotStats']['body']['order'] = 'es'
        found = planguard.problems(route, bad)
        self.assertEqual(len(found), 3, found)


if __name__ == '__main__':
    unittest.main()
