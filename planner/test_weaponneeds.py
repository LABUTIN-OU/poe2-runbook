# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Требования снаряжения к характеристикам с правилами игры: «Кровь гиганта (Giant's Blood)» утраивает их у боевого оружия, «Древохваты
(Treefingers)» дают её и снимают требование силы с оружия основной руки, узлы Мастера оружия снижают требования боевого оружия, а узлы «на
N% меньше требований» — всего снаряжения. Что говорит проверка билда о плане, пределы статов, вкладка «Дерево», а о герое — окно F2 и
проверка надетого. До 26.12.2026 всё это считало числа базы.

Запуск: python -X utf8 -m unittest planner.test_weaponneeds"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import attrneed  # noqa: E402
import buildcheck  # noqa: E402
import core  # noqa: E402
import craftdesk  # noqa: E402
import gamedata  # noqa: E402
import hands  # noqa: E402
import i18n  # noqa: E402
import invest  # noqa: E402
import itemcopy  # noqa: E402
import limits  # noqa: E402
import places  # noqa: E402
import treeplan  # noqa: E402
import wearcheck  # noqa: E402

STATIC = HERE / 'static'
CAT = gamedata.load(HERE.parent / 'catalog' / 'data')
HAVE = bool(CAT and CAT.get('hands') and CAT.get('uniques')) and (STATIC / 'tree.json').exists()
GEO = treeplan.load_geo(STATIC / 'tree.json') if HAVE else {}
LINES = json.loads((STATIC / 'treestats.json').read_text(encoding='utf-8')) if HAVE else {}
STEPS = [{'id': 's%d' % i, 'zone': 'G1_%d' % i, 'name': 'Шаг %d' % i} for i in range(1, 7)]
BLOOD, EASE = 'passive_keystone_giants_blood', 'all_attributes7'         # «Кровь гиганта»; «на 4% меньше требований»
MASTER = 'AscendancyDuelist1Style3Choice1Notable1'                       # «Боевое оружие имеет 30% уменьшение требований к характеристикам»
HAMMER, SWORD = 'Освинцованный молот (Leaden Greathammer)', 'Большой меч (Greatsword)'        # 60 силы; 114 силы и 41 ловкости
FINGERS, RAIN, VERTEX = 'Древохваты (Treefingers)', 'Несущий дождь (The Bringer of Rain)', 'Вертекс (The Vertex)'
WHY = "«Кровь гиганта (Giant's Blood)»"


def goal(gid, slot, title, **more):
    return dict({'id': gid, 'slot': slot, 'title': title}, **more)


def gives(n, stat='str', slot='belt', need='s1'):
    """Характеристика, запланированная на предмете: к первому шагу."""
    return goal('%s-%s' % (slot, stat), slot, 'от %d' % n, part=stat, stat=stat, min=n, need=need)


def plan(*goals, trees=((BLOOD,),), starts=(), asc=()):
    """План из шести шагов. trees — узлы версий дерева этапов по порядку, starts — шаги, с которых начинаются второй и следующие."""
    ids = ['t%d' % k for k in range(len(trees))]
    raw = {'title': 'проба', 'hero': {'class': 'Warrior'}, 'steps': STEPS, 'slots': [],
           'stages': [dict({'id': 'e%d' % k, 'name': 'Этап %d' % (k + 1), 'tree': t}, **({'from': starts[k - 1]} if k else {}),
                           **({'ascendancy': 'asc'} if asc else {})) for k, t in enumerate(ids)],
           'tree': {'phases': [{'id': t, 'name': t, 'nodes': [{'id': n} for n in nodes]} for t, nodes in zip(ids, trees)]},
           'goals': list(goals)}
    if asc:
        raw['ascendancy'] = {'phases': [{'id': 'asc', 'name': 'asc', 'nodes': [{'id': n} for n in asc]}]}
        raw['goals'].append({'id': 'lab', 'kind': 'ascension', 'title': 'Восхождение (Ascendancy)', 'need': 's2'})
    made, problems = core.norm_plan(gamedata.with_facts(CAT, places.apply(CAT, raw)), CAT)
    assert not problems, problems
    return made


def mail():
    """Нательный доспех, которому нужна одна сила, и больше 60."""
    return next(b for b in CAT['bases'].values() if b.get('class') == 'Body Armour' and b.get('drop') == 'n'
                and set(b.get('req') or ()) == {'level', 'str'} and b['req']['str'] > 60)


def short(made, lang='ru'):
    """Нехватка в проверке билда: [(цель, откуда, текст)]."""
    return [(f['goal'], f['where'], f['text']) for f in buildcheck.run(CAT, made, LINES, GEO, lang=lang) if f['kind'] == 'attr']


@unittest.skipUnless(HAVE, 'каталог данных игры не собран')
class RuleTest(unittest.TestCase):
    """Правило игры: у какого оружия и что."""

    def test_martial_weapons(self):
        """«Martial Weapons» игры — базы с меткой weapon: не жезлы, посохи и скипетры, не то, чем закрываются."""
        held = {b['class'] for b in CAT['bases'].values() if b.get('class') in CAT['hands']['classes']}
        self.assertEqual({c for c in held if hands.tagged(CAT, c)},
                         held - {'Wand', 'Staff', 'Sceptre', 'Focus', 'TowerShield', 'Targe', 'CrestShield', 'Buckler', 'Quiver'})
        self.assertTrue({'Two Hand Mace', 'Bow', 'Crossbow', 'Warstaff', 'Talisman', 'Dagger'} <= held)
        three = {'giants-blood', 'giants-blood-needs'}
        self.assertEqual([hands.needs(CAT, three, c, True) for c in ('Two Hand Mace', 'Bow', 'Wand', 'Body Armour', None)],
                         [(3, set()), (3, set()), (1, set()), (1, set()), (3, set())])
        # «Древохваты»: в основной руке силы не нужно, во второй — втрое больше
        grip = set(places.rules_of(CAT, {'title': FINGERS}))
        self.assertEqual((hands.needs(CAT, grip, 'Two Hand Sword', True), hands.needs(CAT, grip, 'Two Hand Sword')), ((3, {'str'}), (3, set())))
        # «Несущий дождь» пускает двуручное в одну руку, требований не трогает; каталог без правила — ничего
        self.assertEqual(hands.needs(CAT, set(places.rules_of(CAT, {'title': RAIN})), 'Two Hand Mace'), (1, set()))
        self.assertEqual(hands.needs({'bases': CAT['bases']}, three, 'Two Hand Mace'), (1, set()))
        # «Вертекс»: ничего не требует никакой предмет, в какой бы руке ни был
        free = {'equipment-no-needs'}
        self.assertEqual([hands.needs(CAT, on, *x) for on, x in ((free, ('Two Hand Mace', True)), (free | three, ('Bow',)), (free, ('Body Armour',)))],
                         [(1, set(attrneed.ATTRS)), (3, set(attrneed.ATTRS)), (1, set(attrneed.ATTRS))])

    def test_what_the_tree_gives(self):
        gives = attrneed.tree_gives([{'id': BLOOD}, {'id': MASTER}, {'id': EASE}], LINES, cat=CAT, geo=GEO)
        self.assertEqual((gives['ease'], gives['arms'], gives['odd']), (4, 30, []))
        # каталог старше правила — расчёт говорит, чего не учёл
        self.assertEqual([str(line) for _, line in attrneed.tree_gives([{'id': BLOOD}], LINES)['odd']],
                         ['Утраивает требования к характеристикам у боевого оружия'])


@unittest.skipUnless(HAVE, 'каталог данных игры не собран')
class PlanTest(unittest.TestCase):
    """«Проверка билда»: герой плана — Воин, 15 силы и 7 ловкости, остальное — с предметов."""

    def test_the_weapon_asks_three_times_more(self):
        """Версия дерева — то, каким оно станет к концу этапа: с последнего его шага узел точно взят."""
        self.assertEqual(short(plan(goal('m', 'weapon', HAMMER), gives(100))),
                         [('m', 'с шага «Шаг 6»', 'Сила: нужно 180, есть 115 — не хватает 65')])
        self.assertEqual(short(plan(goal('m', 'weapon', HAMMER), gives(165))), [])
        self.assertEqual(short(plan(goal('m', 'weapon', HAMMER), gives(100), trees=((),))), [])
        f, = [f for f in buildcheck.run(CAT, plan(goal('m', 'weapon', HAMMER), gives(100), trees=((BLOOD, EASE),)), LINES, GEO) if f['kind'] == 'attr']
        # 4% меньше требований — после утроения: 60 × 3 × 0,96 = 172,8
        self.assertEqual((f['text'], f['detail'].split(' · ', 1)[1]), (
            'Сила: нужно 173, есть 115 — не хватает 58',
            WHY + ': требования боевого оружия ×3 (было 60) · требования снижены на 4% (было 180)'))

    def test_the_first_shortage_does_not_hide_the_bigger_one(self):
        self.assertEqual(short(plan(goal('m', 'weapon', HAMMER))), [
            ('m', 'не позже «Шаг 1»', 'Сила: нужно 60, есть 15 — не хватает 45'),
            ('m', 'с шага «Шаг 6»', 'Сила: нужно 180, есть 15 — не хватает 165')])

    def test_a_weapon_changed_before_the_node_is_taken(self):
        """Когда на этапе возьмут узел, план не говорит: молот, который сменили до конца этапа, утроенного не требует."""
        two = (goal('m', 'weapon', HAMMER), goal('w', 'weapon', 'Вытягивающий жезл (Attuned Wand)', use='s5'), gives(100))
        self.assertEqual(short(plan(*two)), [])
        # узел взят уже прежним этапом — молот следующего требует втрое больше с первого своего шага
        self.assertEqual(short(plan(goal('m', 'weapon', HAMMER, use='s4'), goal('w', 'weapon', 'Вытягивающий жезл (Attuned Wand)', use='s5'),
                                    gives(100), trees=((BLOOD,), (BLOOD, EASE)), starts=('s4',))),
                         [('m', 'не позже «Шаг 4»', 'Сила: нужно 173, есть 115 — не хватает 58')])
        # молот с начала забега, узел — к концу первого этапа: нехватка — с того же шага и дальше, сказано о первом
        self.assertEqual(short(plan(goal('m', 'weapon', HAMMER), gives(100), trees=((BLOOD,), (BLOOD,)), starts=('s4',))),
                         [('m', 'с шага «Шаг 3»', 'Сила: нужно 180, есть 115 — не хватает 65')])
        # следующий этап узла не берёт: до его начала молот сменят или нет — а с него требования снова обычные
        self.assertEqual(short(plan(goal('m', 'weapon', HAMMER, use='s4'), gives(100), trees=((BLOOD,), ()), starts=('s4',))), [])

    def test_only_martial_weapons(self):
        """Жезл, доспех и камень умения требуют своё."""
        robe = mail()
        made = plan(goal('b', 'body', gamedata.base_title(CAT, robe['name'])), gives(robe['req']['str'] - 15))
        self.assertEqual(short(made), [])
        self.assertEqual(attrneed.WeaponRules(CAT, made, LINES).at(('Wand', True), 5), (1, set()))

    def test_an_item_gives_the_rule(self):
        """«Древохваты»: в основной руке силы не нужно вовсе, ловкости — втрое больше; во второй руке — втрое больше того и другого."""
        fit = [gives(100), gives(35, 'dex', 'amulet')]
        self.assertEqual(short(plan(goal('w', 'weapon', SWORD), goal('g', 'gloves', FINGERS, need='s3'), *fit, trees=((),))),
                         [('w', 'с шага «Шаг 3»', 'Ловкость: нужно 123, есть 42 — не хватает 81')])
        made = plan(goal('m', 'offhand', HAMMER), goal('g', 'gloves', FINGERS), *fit, trees=((),))
        self.assertEqual(short(made), [('m', 'не позже «Шаг 1»', 'Сила: нужно 180, есть 115 — не хватает 65')])
        f = next(f for f in buildcheck.run(CAT, made, LINES, GEO) if f['kind'] == 'attr')
        self.assertIn('«Древохваты (Treefingers)»: требования боевого оружия ×3 (было 60)', f['detail'])
        # надеты ли перчатки, план не говорит (в периоде есть и другие) — не утроено, но и нехватки силы не названо
        self.assertEqual(short(plan(goal('w', 'weapon', SWORD), goal('g', 'gloves', FINGERS), goal('g2', 'gloves', 'любые', any=True), *fit, trees=((),))), [])
        # перчатки сменили — молоту основной руки сила снова нужна
        self.assertEqual(short(plan(goal('m', 'weapon', HAMMER), goal('g', 'gloves', FINGERS), goal('g2', 'gloves', 'любые', any=True, use='s4'), trees=((),))),
                         [('g', 'не позже «Шаг 1»', 'Сила: нужно 16, есть 15 — не хватает 1'),          # силы просят и сами перчатки
                          ('m', 'с шага «Шаг 4»', 'Сила: нужно 60, есть 15 — не хватает 45')])
        # «Несущий дождь» требований не трогает (самому ему нужно 42 ловкости: 7 + 35)
        self.assertEqual(short(plan(goal('m', 'offhand', HAMMER), goal('h', 'helmet', RAIN), *fit, trees=((),))), [])

    def test_a_helmet_with_which_equipment_needs_nothing(self):
        """«Вертекс»: у одних копий — «У снаряжения нет требований к характеристикам», у других — «У камней умений…». Какая будет,
        план не говорит, — пока шлем в ходу, требования снаряжения не судим. До него и после — судим."""
        helm = lambda *more, **kw: (goal('m', 'weapon', HAMMER), goal('h', 'helmet', VERTEX, **kw), *more)     # noqa: E731
        self.assertEqual(short(plan(*helm())), [])
        self.assertEqual(short(plan(*helm(use='s3'))), [('m', 'не позже «Шаг 1»', 'Сила: нужно 60, есть 15 — не хватает 45')])
        late = goal('h2', 'helmet', 'любой', any=True, use='s5')
        self.assertEqual(short(plan(*helm(late), trees=((),))), [('m', 'с шага «Шаг 5»', 'Сила: нужно 60, есть 15 — не хватает 45')])
        # не только оружие
        robe = mail()
        want = 'Сила: нужно %d, есть 15 — не хватает %d' % (robe['req']['str'], robe['req']['str'] - 15)
        body = goal('b', 'body', gamedata.base_title(CAT, robe['name']))
        self.assertEqual(short(plan(body, trees=((),))), [('b', 'не позже «Шаг 1»', want)])
        self.assertEqual(short(plan(body, goal('h', 'helmet', VERTEX), late, trees=((),))), [('b', 'с шага «Шаг 5»', want)])
        # обещать такое свойство план не может ни со срока, ни без него
        rule, = [e for e in CAT['hands']['exceptions'] if e['id'] == 'equipment-no-needs']
        self.assertEqual([places.surely(CAT, plan(*helm(**kw)), [rule]) for kw in ({}, {'need': 's2'})], [[], []])

    def test_a_node_that_eases_martial_weapons(self):
        made = plan(goal('m', 'weapon', HAMMER, need='s3'), gives(30), trees=((),), asc=(MASTER,))
        self.assertEqual(short(made), [])                                  # 60 × 0,7 = 42 при 45
        self.assertEqual(short(plan(goal('m', 'weapon', HAMMER, need='s3'), gives(20), trees=((),), asc=(MASTER,))),
                         [('m', 'не позже «Шаг 3»', 'Сила: нужно 42, есть 35 — не хватает 7')])

    def test_the_words_in_other_languages(self):
        names = i18n.Names('en', CAT, None, gamedata.names_pack(CAT, 'en'))
        f = next(f for f in buildcheck.run(CAT, plan(goal('m', 'weapon', HAMMER), gives(100)), LINES, GEO, lang='en') if f['kind'] == 'attr')
        self.assertEqual((i18n.to(f['where'], 'en', names), i18n.to(f['detail'], 'en', names).split(' · ', 1)[1]),
                         ('from step “Шаг 6”', '“Giant\'s Blood”: requirements of martial weapons ×3 (was 60)'))


@unittest.skipUnless(HAVE, 'каталог данных игры не собран')
class LimitTest(unittest.TestCase):
    """Предел характеристики — столько её требует то, что в ходу."""

    def test_the_plan(self):
        made = plan(goal('m', 'weapon', HAMMER), trees=((), (BLOOD, EASE)), starts=('s4',))
        got = limits.Prep(CAT, made, LINES, {}).stages()
        self.assertEqual([(got[e]['str']['value'], got[e]['str']['step'], got[e]['str']['parts'][0]) for e in ('e0', 'e1')], [
            (60, 's1', {'what': HAMMER, 'by': 'item', 'need': 60}),
            (173, 's6', {'what': HAMMER, 'by': 'item', 'need': 173, 'times': 3})])

    def test_the_hero(self):
        prep = limits.Prep(CAT, plan(goal('m', 'weapon', HAMMER)), LINES, {})
        ask = lambda nodes, **more: prep.at(1, nodes=nodes, **more)['str']['value']      # noqa: E731
        # план ждёт узел к концу этапа, а герой его уже взял — или ещё нет; то же — предметом
        self.assertEqual((ask([]), ask([BLOOD]), ask([], rules={'giants-blood-needs'})), (60, 180, 180))
        self.assertEqual((ask([MASTER]), ask([BLOOD, MASTER, EASE])), (42, 119))        # 60 × 3 × (100 − 30 − 4) / 100 = 118,8
        # надетому, чьё требование уже посчитано целиком, снижение дерева второй раз не положено
        self.assertEqual((ask([EASE], worn=[('Молот', {'str': 200}, True)]), ask([EASE], worn=[('Молот', {'str': 200})])), (200, 192))

    def test_a_requirement_is_gone_only_with_the_item(self):
        """«Древохваты» нужны к третьему шагу: до него силу молоту ещё копят, после — только самим перчаткам (16). «Вертекс» у плана
        бывает с другой строкой: предел остаётся, пока шлем с нужной строкой не надет."""
        ask = lambda made, pos, **more: limits.Prep(CAT, made, LINES, {}).at(pos, **more)['str']['value']      # noqa: E731
        grip = plan(goal('m', 'weapon', HAMMER), goal('g', 'gloves', FINGERS, need='s3'), trees=((),))
        self.assertEqual([ask(grip, pos) for pos in (0, 1, 2, 5)], [60, 60, 16, 16])
        self.assertEqual((ask(grip, 1, nodes=[]), ask(grip, 1, nodes=[], rules={'main-hand-no-strength'})), (60, 0))
        helm = plan(goal('m', 'weapon', HAMMER), goal('h', 'helmet', VERTEX, need='s3'), trees=((),))
        self.assertEqual([ask(helm, pos) for pos in (0, 5)], [60, 60])
        self.assertEqual((ask(helm, 5, nodes=[]), ask(helm, 5, nodes=[], rules={'equipment-no-needs'})), (60, 0))

    def test_the_tree_card(self):
        made = plan(trees=((), (BLOOD,), (EASE, MASTER)), starts=('s3', 's5'))
        got = attrneed.versions_attrs(made, LINES, GEO, CAT)
        self.assertEqual([(got[t]['times'], got[t]['arms'], got[t]['ease'], got[t]['odd']) for t in ('t0', 't1', 't2')],
                         [(1, 0, 0, []), (3, 0, 0, []), (1, 30, 4, [])])


def famed(gid, slot, name, **more):
    """Цель — уникальный предмет по английскому имени."""
    return goal(gid, slot, gamedata.unique_title(CAT, name), **more)


@unittest.skipUnless(HAVE, 'каталог данных игры не собран')
class UniqueNeedsTest(unittest.TestCase):
    """Требования уникального предмета: его базы и свои — «+200 к требованию интеллекта», «Требования к характеристикам повышены на 50%»,
    «Отсутствуют требования к характеристикам» (каталог: uniques[…].needs). До 1.0.1.7 проверка билда не спрашивала с такого предмета
    ничего — ни своего, ни базы."""

    def wants(self, name, slot, cls='Warrior'):
        """Чего плану не хватает из-за одного этого предмета: {характеристика: сколько нужно}. У героя 15 / 7 / 7."""
        rows = short(plan(famed('u', slot, name), trees=((),)))
        self.assertTrue(all(r[:2] == ('u', 'не позже «Шаг 1»') for r in rows), rows)
        return {r[2].split(':')[0]: int(r[2].split('нужно ')[1].split(',')[0]) for r in rows}

    def base(self, name):
        return {a: n for a, n in gamedata.unique_base(CAT, name)['req'].items() if a != 'level'}

    def test_what_the_item_adds(self):
        hammer = self.base('Mjölner')
        self.assertEqual(set(hammer), {'str'})
        self.assertEqual(self.wants('Mjölner', 'weapon'), {'Интеллект': 200, 'Сила': hammer['str'] + 100})
        self.assertEqual(self.wants('Shyaba', 'weapon'), {'Сила': self.base('Shyaba')['str'] - 15, 'Ловкость': 50})

    def test_the_base_of_a_unique(self):
        self.assertEqual(self.wants('Treefingers', 'gloves'), {'Сила': self.base('Treefingers')['str']})

    def test_more_and_less_percent(self):
        self.assertEqual([self.wants(name, slot) for name, slot in (("Greed's Embrace", 'body'), ('Trampletoe', 'boots'), ('The Rat Cage', 'body'))],
                         [{'Сила': self.base("Greed's Embrace")['str'] * 3 // 2}, {'Сила': self.base('Trampletoe')['str'] * 3 // 2},
                          {'Ловкость': self.base('The Rat Cage')['dex'] * 3 // 4}])

    def test_no_requirement_at_all(self):
        self.assertTrue(all(self.base(name) for name in ("Atziri's Splendour", 'The Vertex')))
        self.assertEqual([self.wants(name, slot) for name, slot in (("Atziri's Splendour", 'body'), ('The Vertex', 'helmet'))], [{}, {}])

    def test_every_unique_that_changes_its_requirements(self):
        """Правило — по каталогу: предметов со своим требованием у игры больше десятка, и каждый читается."""
        own = {name: u['needs'] for name, u in CAT['uniques'].items() if u.get('needs')}
        self.assertGreater(len(own), 10)
        self.assertEqual({k for n in own.values() for k in n}, {'add', 'inc', 'none'})
        for name in own:
            if CAT['uniques'][name].get('base'):
                got = attrneed.item_need(CAT, gamedata.unique_title(CAT, name), None)
                self.assertEqual(bool(got[1]), 'none' not in own[name], name)
        # база рядом — как прежде; класса слота предмет не того — не считаем; такого имени нет
        self.assertEqual(attrneed.item_need(CAT, HAMMER, None), ('Two Hand Mace', {'str': 60}))
        self.assertEqual([attrneed.item_need(CAT, *x) for x in ((gamedata.unique_title(CAT, 'Mjölner'), ['Helmet']), ('Zz (Zz)', None), ('любой', None))], [None] * 3)

    def test_the_hand_rules_apply(self):
        """Оружие с именем — тоже боевое: «Кровь гиганта» утраивает и его требование."""
        got = dict((r[2].split(':')[0], r[2]) for r in short(plan(famed('u', 'weapon', 'Mjölner'))))
        self.assertIn('нужно %d,' % (3 * (self.base('Mjölner')['str'] + 100)), got['Сила'])

    def test_limits_count_it(self):
        """Предел стата на этапе: силы и интеллекта нужно столько, сколько просит предмет, — «Крафт» не отдаёт их раньше."""
        at = limits.Prep(CAT, plan(famed('u', 'weapon', 'Mjölner', need='s3'), trees=((),)), LINES, {}).at(5)
        self.assertEqual((at['int']['value'], at['str']['value']), (200, self.base('Mjölner')['str'] + 100))


@unittest.skipUnless(HAVE, 'каталог данных игры не собран')
class GemRuleTest(unittest.TestCase):
    """«У камней умений нет требований к характеристикам» — строка «Вертекса (The Vertex)» (needs.on таблицы рук — gems). До 1.0.1.7 она
    не значила ничего: требование камня считалось и в плане, и у героя."""
    FREE, GEAR = 'У камней умений нет требований к характеристикам', 'У снаряжения нет требований к характеристикам'

    def gem(self, **more):
        """Умение на интеллекте, которому на уровне 20 своих семи мало."""
        return dict({'id': 'g', 'kind': 'skill', 'title': gamedata.pair('Огненный шар', 'Fireball'), 'gemFrom': 20}, **more)

    def plan(self, *goals):
        return plan(*goals, trees=((),))

    def test_the_check_of_a_plan(self):
        """Какая строка будет на шлеме, план не говорит: пока он в ходу, требования камней не судим. До него и после — судим."""
        helm = lambda **more: goal('h', 'helmet', VERTEX, **more)       # noqa: E731
        miss = [x[:1] for x in short(self.plan(self.gem()))]
        self.assertEqual(miss, [('g',)])
        self.assertEqual(short(self.plan(self.gem(), helm())), [])
        late = short(self.plan(self.gem(), helm(), goal('h2', 'helmet', 'любой', any=True, use='s5')))
        self.assertEqual([x[:2] for x in late], [('g', 'с шага «Шаг 5»')])
        self.assertEqual([x[0] for x in short(self.plan(self.gem(), helm(use='s3')))], ['g'])

    def test_limits(self):
        """Предел по плану остаётся, пока шлема с этой строкой на герое нет, и уходит с правилом."""
        prep = limits.Prep(CAT, self.plan(self.gem(need='s1'), goal('h', 'helmet', VERTEX)), LINES, {})
        need = prep.at(5)['int']['value']
        self.assertGreater(need, 7)
        self.assertEqual([prep.at(5, nodes=[], rules=rules)['int']['value'] for rules in ((), {'gems-no-needs'}, {'equipment-no-needs'})], [need, 0, need])


def copy(cls, base, req, *lines, name='Знак бури', rarity='Редкий'):
    """Предмет из текста, как его копирует русский клиент."""
    return itemcopy.identify(CAT, itemcopy.parse('Класс предмета: %s\nРедкость: %s\n%s\n%s\n--------\nТребуется: %s\n--------\n'
                                                 'Уровень предмета: 80\n--------\n%s\n' % (cls, rarity, name, base, req, '\n'.join(lines))))


def mace(req='Уровень 33, 60 Сила'):
    return copy('Двуручные булавы', 'Освинцованный молот', req)


def sword(req='Уровень 73, 114 Сила, 41 Ловк', *lines):
    return copy('Двуручные мечи', 'Большой меч', req, *lines)


def vertex(line='У снаряжения нет требований к характеристикам'):
    return copy('Шлемы', 'Племенная маска', 'Уровень 50', '{ Уникальное свойство }', 'Отсутствуют требования к характеристикам', '{ Уникальное свойство }',
                line, name='Вертекс', rarity='Уникальный')


def gloves():
    return copy('Перчатки', 'Клёпаные перчатки', 'Уровень 11, 14 Сила', '{ Уникальное свойство }', 'Кровь гиганта', '{ Уникальное свойство }',
                'Игнорирует требования к силе для взятия оружия в правую руку', name='Древохваты', rarity='Уникальный')


@unittest.skipUnless(HAVE, 'каталог данных игры не собран')
class HeroTest(unittest.TestCase):
    """Герой: окно F2 и то, что на нём надето."""
    PLACES = {'weapon': 'weapon/', 'offhand': 'offhand/', 'gloves': 'gloves/', 'belt': 'belt/', 'helmet': 'helmet/', 'body': 'body/'}

    def state(self, *nodes, attrs=(), gem=0, said=None, **worn):
        """Воин (15 силы, 7 ловкости) со взятыми узлами nodes, прибавками attrs ({характеристика: число}), надетым worn и камнем умения
        на интеллекте уровня gem."""
        import heromodel
        real = heromodel.reward_flat
        heromodel.reward_flat = lambda *a: dict({'str': 0, 'dex': 0, 'int': 0}, **dict(attrs))
        try:
            view = {'holders': [{'base': {'have': {'id': 'g', 'title': gamedata.pair('Огненный шар', 'Fireball')}},
                                 'parts': [{'have': {'part': 'level', 'title': str(gem)}}]}]} if gem else {}
            return wearcheck.hero_state(CAT, plan(trees=((),)), view, [{'type': 'passive', 'op': 'take', 'id': n} for n in nodes],
                                        {self.PLACES[k]: {'item': it} for k, it in worn.items()}, self.PLACES, LINES, GEO, cls='Warrior', said=said)
        finally:
            heromodel.reward_flat = real

    def says(self, state, slot, item, gone=()):
        got = wearcheck.describe(CAT, state, self.PLACES[slot], item, gone=gone)
        return got['state'], got['lines']

    def test_the_copied_weapon(self):
        """Подсказка предмета утроенного не показывает (у девяти сохранённых героев на оружии — числа самих баз): считает программа."""
        strong = {'str': 100}
        self.assertEqual(self.says(self.state(attrs=strong), 'weapon', mace()), ('ok', []))
        self.assertEqual(self.says(self.state(BLOOD, attrs=strong), 'weapon', mace()), ('no', ['сила: нужно 180, у героя 115']))
        self.assertEqual(self.says(self.state(BLOOD, attrs={'str': 165}), 'weapon', mace()), ('ok', []))
        # число уже утроено — второй раз не множится; с «на 4% меньше требований» — вместе
        self.assertEqual(self.says(self.state(BLOOD, attrs=strong), 'weapon', mace('Уровень 33, 180 Сила')), ('no', ['сила: нужно 180, у героя 115']))
        self.assertEqual(self.says(self.state(BLOOD, EASE, attrs=strong), 'weapon', mace()), ('no', ['сила: нужно 173, у героя 115']))
        # Мастер оружия: 60 × 0,7 = 42; предмет с собственным снижением требований пишет своё число
        self.assertEqual(self.says(self.state(MASTER, attrs={'str': 27}), 'weapon', mace()), ('ok', []))
        self.assertEqual(self.says(self.state(BLOOD, attrs=strong), 'weapon', sword('Уровень 73, 91 Сила, 32 Ловк', '20% уменьшение требований к характеристикам')),
                         ('no', ['сила: нужно 273, у героя 115', 'ловкость: нужно 96, у героя 7']))
        # не оружие — как есть
        self.assertEqual(self.says(self.state(BLOOD), 'gloves', copy('Перчатки', 'Клёпаные перчатки', 'Уровень 11, 14 Сила')), ('ok', []))

    def test_the_word_of_the_game_is_about_the_printed_number(self):
        """Пометку «(unmet)» игра ставит у числа подсказки, а требует она другое: узел «на 4% меньше требований» его снижает, «Кровь гиганта» утраивает.
        «Хватает 100» у героя с таким узлом — 96 силы, а с «Кровью гиганта» о герое не говорит ничего."""
        def reach(*nodes, **said):
            got = self.state(*nodes, said=dict({'least': {}, 'most': {}}, **said))['b']['attrs']['str']
            return got['lo'], got['hi']
        self.assertEqual((reach(), reach(least={'str': 100}), reach(EASE, least={'str': 100})), ((15, 15), (100, None), (96, None)))
        self.assertEqual((reach(most={'str': 10}), reach(EASE, most={'str': 10})), ((9, 9), (9, 9)))
        self.assertEqual((reach(BLOOD, least={'str': 100}), reach(BLOOD, most={'str': 10})), ((15, 15), (15, 15)))

    def test_the_worn_weapon(self):
        """Надетое оружие работает — значит, силы у героя не меньше утроенного; снимешь то, что её даёт, — молот встанет."""
        belt = copy('Пояса', 'Плетёный пояс', 'Уровень 1', '+30 к силе')
        state = self.state(BLOOD, attrs={'str': 140}, weapon=mace(), belt=belt)
        self.assertEqual({a['id']: (a['need'], a['by'], a['low']) for a in wearcheck.hero_view(state)['attrs']}['str'], (180, 'Освинцованный молот', False))
        self.assertEqual(self.says(state, 'belt', copy('Пояса', 'Плетёный пояс', 'Уровень 1', '+40 к максимуму здоровья')),
                         ('drop', ['перестанет работать «Освинцованный молот»: сила 180, останется 155']))
        self.assertEqual(wearcheck.worn_needs(state), [('Плетёный пояс', {}, False), ('Освинцованный молот', {'str': 180}, True)])
        self.assertEqual(wearcheck.worn_needs(None), [])

    def test_nodes_that_ease_all_equipment(self):
        """«Снаряжение и камни умений имеют 4% снижение требований к характеристикам» — обо всём снаряжении, а подсказка пишет число без
        узлов: у семи сохранённых героев с такими узлами на всех 43 требованиях надетого стоят числа баз. Прежде программа снижала их
        только у оружия с его собственными правилами: доспеху хватало силы, а окно отвечало, что надеть нельзя."""
        full = mail()['req']['str']
        less = attrneed.eased(full, 4)
        body = lambda n: copy('Нательные доспехи', CAT['lang']['ru']['bases'][mail()['name']], 'Уровень %d, %d Сила' % (mail()['req']['level'], n))   # noqa: E731
        hero = lambda n, *nodes, **worn: self.state(*nodes, attrs={'str': n - 15}, **worn)          # силы у героя — n    # noqa: E731
        short = lambda need, have: ('no', ['сила: нужно %d, у героя %d' % (need, have)])            # noqa: E731
        self.assertLess(less, full)
        self.assertEqual([self.says(hero(n, *nodes), 'body', body(full)) for n, nodes in ((less, [EASE]), (less - 1, [EASE]), (less, []), (full, []))],
                         [('ok', []), short(less, less - 1), short(full, less), ('ok', [])])
        # подсказка, где число уже снижено, второй раз не снижается; оружие без своих правил — так же: 60 × 0,96 = 57,6
        self.assertEqual(self.says(hero(less - 1, EASE), 'body', body(less)), short(less, less - 1))
        self.assertEqual([self.says(hero(n, EASE), 'weapon', mace()) for n in (58, 57)], [('ok', []), short(58, 57)])
        # в каталоге без правил требований (прежняя версия игры) узлы действуют так же
        with mock.patch.object(hands, 'saying', lambda *a, **k: []):
            self.assertIsNone(hero(less, EASE)['rules'])
            self.assertEqual([self.says(hero(n, EASE), 'body', body(full)) for n in (less, less - 1)], [('ok', []), short(less, less - 1)])

    def test_worn_equipment_with_such_nodes(self):
        """Надетый доспех доказывает герою столько силы, сколько требует с узлами; им же мерят замену пояса, а предел стата узлов
        второй раз не вычитает."""
        full, belt = mail()['req']['str'], lambda line: copy('Пояса', 'Плетёный пояс', 'Уровень 1', line)
        less, name = attrneed.eased(full, 4), CAT['lang']['ru']['bases'][mail()['name']]
        body = copy('Нательные доспехи', name, 'Уровень %d, %d Сила' % (mail()['req']['level'], full))
        state = self.state(EASE, attrs={'str': less - 15 - 30}, body=body, belt=belt('+30 к силе'))
        got = {a['id']: (a['value'], a['need'], a['by'], a['low']) for a in wearcheck.hero_view(state)['attrs']}
        self.assertEqual(got['str'], (less, less, name, False))
        self.assertEqual(self.says(state, 'belt', belt('+29 к силе')), ('drop', ['перестанет работать «%s»: сила %d, останется %d' % (name, less, less - 1)]))
        self.assertEqual(self.says(state, 'belt', belt('+31 к силе')), ('ok', []))
        needs = wearcheck.worn_needs(state)
        self.assertEqual([x for x in needs if x[1]], [(name, {'str': less}, True)])
        prep = limits.Prep(CAT, plan(trees=((),)), LINES, {})
        self.assertEqual((prep.at(1, nodes=[EASE], worn=needs)['str']['value'], prep.at(1, nodes=[EASE], worn=[(name, {'str': full})])['str']['value']), (less, less))
        # крафт спрашивает то же
        asks = wearcheck.asker(CAT, state)
        self.assertEqual((asks('body/', body, {'level': 65, 'str': full}), asks('belt/', belt('+30 к силе'), {'level': 1})), ({'level': 65, 'str': less}, {'level': 1}))

    def test_gloves_that_give_the_rule(self):
        """«Древохваты»: наденешь — меч второй руки потребует втрое больше, а мечу основной сила не нужна; снимешь — наоборот."""
        both = dict(weapon=mace(), offhand=sword())
        state = self.state(attrs={'str': 200, 'dex': 60}, **both)
        self.assertEqual(self.says(state, 'gloves', gloves()), ('drop', ['перестанет работать «Большой меч»: сила 342, останется 215',
                                                                         'перестанет работать «Большой меч»: ловкость 123, останется 67']))
        state = self.state(attrs={'str': 30}, weapon=mace(), gloves=gloves())
        self.assertEqual([m[2] for m in state['mine'] if m[0] == 'weapon/'], [{}])
        self.assertEqual(self.says(state, 'gloves', copy('Перчатки', 'Клёпаные перчатки', 'Уровень 11, 14 Сила')),
                         ('drop', ['перестанет работать «Освинцованный молот»: сила 60, останется 45']))
        self.assertEqual(self.says(state, 'weapon', mace()), ('ok', []))
        # узел «Кровь гиганта» взят и так: перчатки ничего не утроят второй раз
        state = self.state(BLOOD, attrs={'str': 330, 'dex': 120}, **both)
        self.assertEqual(self.says(state, 'gloves', gloves()), ('ok', []))

    def test_a_helmet_with_which_equipment_needs_nothing(self):
        """«Вертекс» с «У снаряжения нет требований…»: молот на герое работает и без силы — значит, о его силе ничего не говорит, и
        копии ничего не нужно (герой лестницы: молоту нужно 312, силы 242). Снимешь шлем — требования вернутся."""
        plain = copy('Шлемы', 'Племенная маска', 'Уровень 50')
        state = self.state(BLOOD, weapon=mace(), helmet=vertex())
        self.assertEqual({a['id']: (a['value'], a['need']) for a in wearcheck.hero_view(state)['attrs']}['str'], (15, 0))
        body = copy('Нательные доспехи', CAT['lang']['ru']['bases'][mail()['name']], 'Уровень 65, 121 Сила')
        self.assertEqual((self.says(state, 'weapon', sword()), self.says(state, 'body', body)), (('ok', []), ('ok', [])))
        self.assertEqual(self.says(self.state(BLOOD, weapon=mace(), helmet=plain), 'body', body)[0], 'ok')          # молот доказывает 180
        self.assertEqual(self.says(self.state(BLOOD, helmet=plain), 'body', body), ('no', ['сила: нужно 121, у героя 15']))
        self.assertEqual(self.says(state, 'helmet', plain), ('drop', ['перестанет работать «Освинцованный молот»: сила 180, останется 15']))
        self.assertEqual(wearcheck.asker(CAT, state)('body/', body, {'level': 65, 'str': 121}), {'level': 65})
        # строка о камнях снаряжения не касается: молот по-прежнему доказывает свои 180
        state = self.state(BLOOD, attrs={'str': 165}, weapon=mace(), helmet=vertex('У камней умений нет требований к характеристикам'))
        self.assertEqual({a['id']: a['need'] for a in wearcheck.hero_view(state)['attrs']}['str'], 180)
        self.assertEqual(self.says(state, 'weapon', sword())[0], 'no')
        # и шлем из буфера: с ним надетому молоту сила не нужна
        self.assertEqual(self.says(self.state(weapon=mace(), helmet=plain), 'helmet', vertex()), ('ok', []))

    def test_a_helmet_with_which_gems_need_nothing(self):
        """«Вертекс» с «У камней умений нет требований…»: камень у героя работает и без интеллекта — значит, об интеллекте не говорит
        ничего. Снимешь шлем — камень перестанет работать. До 1.0.1.7 он «доказывал» герою интеллект, которого у того нет."""
        plain, free = copy('Шлемы', 'Племенная маска', 'Уровень 50'), vertex(GemRuleTest.FREE)
        got = lambda **worn: next((a['value'], a['need']) for a in wearcheck.hero_view(self.state(gem=20, **worn))['attrs'] if a['id'] == 'int')     # noqa: E731
        need = got()[1]
        self.assertGreater(need, 7)
        self.assertEqual((got(), got(helmet=plain), got(helmet=vertex()), got(helmet=free)), ((7, need),) * 3 + ((7, 0),))
        self.assertEqual(self.says(self.state(gem=20, helmet=free), 'helmet', plain),
                         ('drop', ['перестанет работать «%s · камень 20 ур.»: интеллект %d, останется 7' % (gamedata.pair('Огненный шар', 'Fireball'), need)]))
        self.assertEqual(self.says(self.state(gem=20, helmet=free), 'helmet', free), ('ok', []))
        # шлем из буфера: с ним интеллект камню не нужен, а поясу, который его даёт, уйти можно
        belt = lambda line: copy('Пояса', 'Плетёный пояс', 'Уровень 1', line)          # noqa: E731
        worn = dict(gem=20, attrs={'int': need - 7 - 40}, belt=belt('+40 к интеллекту'))
        self.assertEqual([self.says(self.state(helmet=h, **worn), 'belt', belt('+40 к максимуму здоровья'))[0] for h in (plain, free)], ['drop', 'ok'])

    def test_the_craft_asks_the_same(self):
        """Крафт (craftdesk, invest) берёт требования оружия у того же счёта; без правил у героя — числа подсказки."""
        req = {'level': 33, 'str': 60}
        self.assertIsNone(wearcheck.asker(CAT, self.state(weapon=mace())))
        self.assertIsNone(wearcheck.asker(CAT, None))
        asks = wearcheck.asker(CAT, self.state(BLOOD, weapon=mace()))
        self.assertEqual((asks('weapon/', mace(), req), asks('gloves/', gloves(), {'level': 11, 'str': 14})), ({'level': 33, 'str': 180}, {'level': 11, 'str': 14}))
        asks = wearcheck.asker(CAT, self.state(weapon=mace(), gloves=gloves()))
        self.assertEqual((asks('weapon/', mace(), req), asks('offhand/', mace(), req), asks(None, mace(), req)),
                         ({'level': 33}, {'level': 33, 'str': 180}, {'level': 33, 'str': 180}))
        self.assertEqual(wearcheck.asker(CAT, self.state(MASTER))('weapon/', mace(), req), {'level': 33, 'str': 42})


def log_of(node, name):
    """Журнал игры: герой на берегу реки, взят один узел дерева."""
    return ''.join('2026/11/11 20:0%d:00 1 a %s\n' % row for row in enumerate((
        '[DEBUG Client 1] Generating level 1 area "G1_1" with seed 1', '[INFO Client 1] [SCENE] Set Source [Берег реки]',
        '[INFO Client 1] Successfully allocated passive skill id: %s, name: %s' % (node, name)), 6))


LOG = log_of(BLOOD, 'Кровь гиганта')


@unittest.skipUnless(HAVE, 'каталог данных игры не собран')
class ServerTest(unittest.TestCase):
    """Ответ доходит до окна F2 и до пределов: настоящая программа, узел — из лога игры."""

    def app(self, tmp, node=BLOOD, log=LOG):
        import server
        root = Path(tmp)
        (root / 'Client.txt').write_text(log, encoding='utf-8')
        (root / 'plan.json').write_text(json.dumps({'version': 2, 'route': 'route.json', 'build': 'build.json'}), encoding='utf-8')
        (root / 'route.json').write_text(json.dumps({'id': 'r', 'steps': STEPS[:1]}, ensure_ascii=False), encoding='utf-8')
        (root / 'build.json').write_text(json.dumps({
            'title': 'Учебный билд', 'hero': {'class': 'Warrior'}, 'stages': [{'id': 'e', 'name': 'Начало', 'tree': 't', 'stats': ['str']}],
            'tree': {'phases': [{'id': 't', 'name': 'Дерево', 'nodes': [{'id': node}]}]},
            'goals': [goal('m', 'weapon', HAMMER, need='s1')]}, ensure_ascii=False), encoding='utf-8')
        app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs', backup_dir=root / 'backup')
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        self.assertEqual(app.plan_problems, [])
        return app

    def test_the_answer_about_copied_armour(self):
        """Узел «на 4% меньше требований» из журнала игры: и окно F2, и «надетое требует» говорят число с узлом."""
        full = mail()['req']['str']
        with tempfile.TemporaryDirectory() as tmp:
            app = self.app(tmp, EASE, log_of(EASE, 'Требования к характеристикам'))
            self.assertTrue(app.take_copy('Класс предмета: Нательные доспехи\nРедкость: Редкий\nПанцирь бури\n%s\n--------\nТребуется: Уровень %d, %d Сила\n'
                                          '--------\nУровень предмета: 80\n' % (CAT['lang']['ru']['bases'][mail()['name']], mail()['req']['level'], full)))
            row = next(r for r in app.view()['copy']['rows'] if r['slot'] == 'body')
            self.assertEqual(row['wear']['lines'][-1], 'сила: нужно %d, у героя 15' % attrneed.eased(full, 4))
            self.assertTrue(app.wear({'row': 'slot:body:'}))
            by = {a['id']: a['need'] for a in app.view()['heroAttrs']['attrs']}
            self.assertEqual(by['str'], attrneed.eased(full, 4))

    def test_the_answer_about_a_copied_weapon(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self.app(tmp)
            self.assertTrue(app.take_copy(
                'Класс предмета: Двуручные булавы\nРедкость: Редкий\nЗнак бури\nОсвинцованный молот\n--------\nТребуется: Уровень 33, 60 Сила\n'
                '--------\nУровень предмета: 33\n'))
            row = next(r for r in app.view()['copy']['rows'] if r['slot'] == 'weapon')
            self.assertEqual((row['wear']['state'], row['wear']['lines'][-1]), ('no', 'сила: нужно 180, у героя 15'))
            self.assertTrue(app.wear({'row': 'slot:weapon:'}))
            by = {a['id']: (a['need'], a['by']) for a in app.view()['heroAttrs']['attrs']}
            self.assertEqual(by['str'], (180, 'Освинцованный молот'))
            # крафт: белая база того же вида, на которую герою хватит силы без «Крови гиганта», ему не по силам
            desk = craftdesk.Desk(*app._desk_args['ru'], lang='ru', **app._desk_kw['ru'])
            inv = invest.Invest(invest.Hero(desk), {'kind': 'alch'})
            inv.level = 80
            eff = {'broke': {}, 'tot': dict(inv.h.now, str=100)}
            with mock.patch.object(inv.h, 'trust', {'str', 'dex', 'int'}):
                white = {'base_en': 'Leaden Greathammer', 'cls_id': 'Two Hand Mace', 'rarity': 'normal'}
                self.assertEqual([inv.wearable(white, dict(eff, tot=dict(eff['tot'], str=n)), 'weapon/') for n in (100, 180)], [False, True])


if __name__ == '__main__':
    unittest.main()
