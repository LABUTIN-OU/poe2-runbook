# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Польза оберега для героя (charmuse): сопротивление на пределе, иммунитет, который уже есть, свирепость без своих атак; окно F2 не зовёт
такой оберег лучше работающего — слова автора 01.01.2027: «сравнение в F2 вводит в заблуждение».
Запуск: python -X utf8 -m unittest planner.test_charmuse"""
import json
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import charmuse  # noqa: E402
import flaskplaces  # noqa: E402
import itemcopy  # noqa: E402
import test_flaskplaces as tf  # noqa: E402

HEAD = '''Класс предмета: Обереги
Редкость: %s
%s
--------
Длится 4 сек.
Расходует 20 из %d зарядов при использовании
Содержит зарядов: 40
%s
--------
Требуется: Уровень 5
--------
Уровень предмета: 67
--------
{ Собственное свойство }
%s
%s--------
Используется автоматически при определённых условиях. Содержит заряды только когда висит на поясе. Пополняется у колодцев или по мере убийства монстров.'''
BASES = {'Ruby Charm': ('Оберег с рубином', '+25% к сопротивлению огню', 'Используется, когда вы получаете урон от огня от удара'),
         'Sapphire Charm': ('Оберег с сапфиром', '+25% к сопротивлению холоду', 'Используется, когда вы получаете урон от холода от удара'),
         'Dousing Charm': ('Охлаждающий оберег', 'Дарует иммунитет к поджогу', 'Используется, когда вы получаете поджог'),
         'Antidote Charm': ('Оберег противоядия', 'Дарует иммунитет к отравлению', 'Используется, когда вы получаете отравление'),
         'Staunching Charm': ('Рубцующий оберег', 'Дарует иммунитет к кровотечению', 'Используется при наложении на вас кровотечения'),
         'Thawing Charm': ('Тающий оберег', 'Дарует иммунитет к заморозке', 'Используется, когда вы получаете заморозку'),
         'Stone Charm': ('Каменный оберег', 'Не может быть оглушен', 'Используется, когда вас оглушают')}


def charm(base, unique=None, lines=(), charges=40):
    """Копия оберега из русского клиента: белый, волшебный (lines — его свойства) или уникальный (unique — имя)."""
    name, effect, when = BASES[base]
    head = 'Уникальный' if unique else 'Волшебный' if lines else 'Обычный'
    kind = 'Уникальное свойство' if unique else 'Префикс "Стойкий" (Уровень: 1)'
    body = ''.join('--------\n{ %s }\n%s\n' % (kind, ln) for ln in lines)
    return HEAD % (head, '%s\n%s' % (unique, name) if unique else name, charges, effect, when, body)


RAGE = 'Дарует вплоть до максимума вашей свирепости при использовании'
CHOSEN = charm('Ruby Charm', 'Избранник Нгамаху', ('35(30-40)% увеличение максимума зарядов', RAGE), 54)
def gift(life, mana):
    """«Дар Аракаали» с такими бросками: доля флакона маны — здоровьем, флакона жизни — маной."""
    return charm('Antidote Charm', 'Дар Аракаали', ('При использовании восстанавливает здоровье в размере %d(40-60)%% от объёма восстановления флакона маны.' % life,
                                                    'При использовании восстанавливает ману в размере %d(15-20)%% от объёма восстановления флакона здоровья.' % mana))


GIFT = gift(50, 15)


BREATH = charm('Sapphire Charm', 'Дыханье гор', ('Дарует заряд энергии при использовании',))


def have(own=(), attacks=False, flasks=((flaskplaces.LIFE, 1822), (flaskplaces.MANA, 640)), **stats):
    """Герой: стихии на пределе (огонь с запасом), своих атак нет — как у автора 01.01.2027."""
    base = {'res_fire': (83, 75), 'res_cold': (75, 75), 'res_lightning': (76, 75), 'res_chaos': (26, 75), 'es': (0, None), 'armour': (0, None)}
    return {'stats': dict(base, **stats), 'own': set(own), 'attacks': attacks, 'flasks': dict(flasks)}


class UseTest(unittest.TestCase):
    def setUp(self):
        self.cat = tf.need_flasks(self)
        if 'charm_grants_up_to_your_maximum_rage_when_used' not in self.cat['lang']['ru']['stats']:
            self.skipTest('оберегов 1.0 в каталоге нет')

    def use(self, text, hero=None):
        return charmuse.of(self.cat, tf.item(text), hero or have())

    def test_a_resistance_at_the_cap_gives_nothing(self):
        """Случай автора: огонь 83% из 75, урон — звери и медведь."""
        use = self.use(CHOSEN)
        self.assertTrue(use.idle)
        self.assertEqual(str(use.why()), 'сопротивление огню уже 83% из 75% · свирепость усиливает только ваши атаки, а урон у вас не от них')
        self.assertTrue(self.use(charm('Ruby Charm')).idle and self.use(charm('Sapphire Charm')).idle)      # ровно на пределе — тоже

    def test_what_still_works(self):
        for why, text, hero in (('своими атаками бьёт герой', CHOSEN, have(attacks=True)), ('счёта урона ещё нет', CHOSEN, have(attacks=None)),
                                ('огонь ниже предела', CHOSEN, have(res_fire=(60, 75))), ('предел выше', charm('Ruby Charm'), have(res_fire=(83, 85))),
                                ('оборона есть и у такого', charm('Ruby Charm', lines=('Также дарует 64(44-66) обороны',)), have()),
                                ('иммунитет', charm('Dousing Charm'), have()), ('и у дара', GIFT, have())):
            self.assertFalse(self.use(text, hero).idle, why)

    def test_a_line_the_program_does_not_know(self):
        """Заряд энергии сам ничего не даёт, его тратят умения, а какие — в данных нет: ни «работает», ни «без пользы»."""
        use = self.use(BREATH)
        self.assertEqual([acts for _k, _t, acts, _w in use.parts], [False, None])
        self.assertEqual((use.idle, use.doubt, str(use.why())), (False, True, 'сопротивление холоду уже 75% из 75%'))
        self.assertFalse(self.use(BREATH, have(res_cold=(40, 75))).doubt or self.use(GIFT).doubt or self.use(CHOSEN).doubt)

    def test_an_immunity_the_hero_always_has(self):
        for base, own in (('Dousing Charm', 'base_cannot_be_ignited'), ('Thawing Charm', 'base_cannot_be_frozen'), ('Antidote Charm', 'immune_to_poison'),
                          ('Staunching Charm', 'base_unaffected_by_bleeding'), ('Stone Charm', 'cannot_be_light_stunned')):
            use = self.use(charm(base), have(own=[own]))
            self.assertEqual((use.idle, str(use.why())), (True, 'такой иммунитет у вас уже есть'), base)
            self.assertFalse(self.use(charm(base), have(own=['immune_to_curses'])).idle, base)

    def test_an_unique_line_needs_its_stat(self):
        """«Начинает перезарядку энергетического щита» без щита — ничто; сам оберег работает: заморозку он снимает."""
        text = charm('Thawing Charm', 'Зарождающаяся надежда', ('Начинает перезарядку энергетического щита при использовании',))
        use = self.use(text)
        self.assertEqual([(acts, str(why or '')) for _k, _t, acts, why in use.parts], [(True, ''), (False, 'у вас нет энергощита')])
        self.assertEqual([acts for _k, _t, acts, _w in self.use(text, have(es=(300, None))).parts], [True, True])

    def test_every_charm_of_the_game_is_read(self):
        """Действие каждой базы программа знает: сопротивление — стат героя, иммунитет — со строками, что дают его всегда; новая база — красное."""
        for base in self.cat['bases'].values():
            buff = (base.get('flask') or {}).get('buff') if base.get('class') == 'UtilityFlask' else None
            for gid in (buff or {}).get('flags') or ():
                self.assertIn(gid, charmuse.IMMUNE, base['name'])
            for gid in (buff or {}).get('stats') or ():
                self.assertTrue(gid in charmuse.RESIST or gid == 'base_item_found_rarity_+%', (base['name'], gid))

    def test_what_the_hero_has_comes_from_items_and_nodes(self):
        """Число — без оберегов: «+25%» надетого не делает огонь пределом сам себе; иммунитет — и с узла, и с вещи."""
        worn = {'charms/1': {'item': itemcopy.parse(CHOSEN)}, 'body/': {'item': {'lang': 'ru', 'cls_id': 'Body Armour', 'mods': [
            {'kind': 'implicit', 'lines': ['У вас иммунитет к кровотечению'], 'shapes': ['У вас иммунитет к кровотечению'], 'values': [[]]}]}}}
        with mock.patch.object(charmuse.heromodel, 'totals', side_effect=lambda cat, hero, pairs, **kw: {'res_fire': {'total': len(pairs), 'cap': 75}}):
            got = charmuse.facts(self.cat, {}, worn, ('poison38',), {'poison38': [['immune_to_poison', 1]], 'x': [['immune_to_curses', 1]]})
        self.assertEqual((got['stats'], got['own'], got['attacks'], got['flasks']), ({'res_fire': (1, 75)}, {'immune_to_bleeding', 'immune_to_poison'}, None, {}))
        self.assertIsNone(charmuse.facts(self.cat, None, worn))
        # флакон: число из самой копии («Восстанавливает 1065 здоровья»), в счёте оно бывает на единицу другим
        self.assertEqual(charmuse._gulp(self.cat, tf.item(tf.LIFE_50)), 1065)
        self.assertEqual(charmuse._gulp(self.cat, tf.item(tf.LIFE_50.replace('1065', '1066'))), 1066)
        for own, said in (('attack', True), ('spell', False), (None, False)):
            self.assertIs(charmuse.attacks({'meter': SimpleNamespace(dmg=SimpleNamespace(model=SimpleNamespace(own=own)))}), said)


class WindowTest(tf.AppFlaskTest):
    """То же — в окне F2: план автора зовёт «Тающий», «Серебряный», «Каменный»."""

    def answers(self, goals, worn, new, hero=None):
        """Ответ окна об обереге new, когда надеты worn: (строка, вид, причина), слова ячеек, строки окна."""
        self.runs = Path(self.tmp.name) / ('runs-%d' % len(os.listdir(self.tmp.name)))      # свой забег на случай
        plan = json.loads(self.plan.read_text(encoding='utf-8'))
        plan['stages'][0]['slotStats'].pop('charms', None)          # списка «Обереги» нет ни у одного плана автора
        if goals is not None:
            plan['goals'] = [g for g in plan['goals'] if g.get('slot') != 'charms'] + [
                {'id': 'g%d' % n, 'slot': 'charms', 'title': title, 'need': 'clearfell'} for n, title in enumerate(goals)]
        self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        app = self.start()
        if 'charm_grants_up_to_your_maximum_rage_when_used' not in app.catalog['lang']['ru']['stats']:
            self.skipTest('оберегов 1.0 в каталоге нет')
        with mock.patch.object(charmuse, 'facts', return_value=hero or have()):
            self.copy(app, tf.BELT_2, 100.0)
            self.assertTrue(self.wear(app))
            for n, text in enumerate(worn, 1):
                self.copy(app, text, 100.0 + 100 * n)
                with app.cond:
                    self.assertTrue(app.wear({'row': 'charm:%d' % n}))
                    app.copy_pick = None
            cp = self.copy(app, new, 900.0)
        a = cp['answer']
        return (cp['pick'], a['kind'], a.get('why') or a.get('text')), [r['answer']['word'] for r in cp['rows']], cp['rows']

    DOUSING = ['Охлаждающий оберег (Dousing Charm)']

    def test_the_authors_case(self):
        """01.01.2027, 07:53: «Охлаждающий» против «Избранника Нгамаху» — «хуже», выбрана ячейка «Дара Аракаали». Меняют тот, что не даёт ничего."""
        got, words, rows = self.answers(self.DOUSING, (CHOSEN, GIFT), charm('Dousing Charm'))
        self.assertEqual(got, ('charm:1', 'wear', 'надетый в ячейке 1 ничего вам не даёт'))
        self.assertEqual(words, ['better', 'other'])        # о «Даре Аракаали» — «другой»: ни лучше, ни хуже
        self.assertEqual([(ln['short'], ln['delta']) for ln in rows[0]['st']['lines'] if ln.get('flag')], [('Дарует иммунитет к поджогу', 1)])
        said = [o['text'] for o in rows[0]['answer']['offs']]
        self.assertIn('уйдёт: +25% к сопротивлению огню · сопротивление огню уже 83% из 75%', said)
        self.assertIn('уйдёт: %s · свирепость усиливает только ваши атаки, а урон у вас не от них' % RAGE, said)
        self.assertFalse([t for t in said if t.startswith('не в счёт: сопротивление')], said)
        self.assertEqual([(ln['short'], ln['delta']) for ln in rows[1]['st']['lines'] if ln.get('flag')],
                         [('Дарует иммунитет к поджогу', 1), ('Дарует иммунитет к отравлению', -1)])
        self.assertEqual({ln['id']: (ln['now'], ln['new']) for ln in rows[1]['st']['lines'] if ln['id'] in ('charm_life', 'charm_mana')},
                         {'charm_life': (320, 0), 'charm_mana': (273, 0)})       # 50% от 640 и 15% от 1822

    def test_numbers_of_different_charms(self):
        """Оборона — одна и та же у любых баз, а длительность и запас использований — о разном действии: тихо, у оберега без пользы их нет."""
        new = charm('Dousing Charm', lines=('Также дарует 64(44-66) обороны',)).replace('Длится 4 сек.', 'Длится 3 сек.')
        _got, _words, rows = self.answers(self.DOUSING, (CHOSEN, GIFT), new)
        seen = [[(ln['id'], bool(ln.get('minor'))) for ln in r['st']['lines'] if not ln.get('flag')] for r in rows]
        self.assertEqual(seen[0], [('charm_guard', False)])
        self.assertFalse([o['text'] for o in rows[0]['answer']['offs'] if o['text'].startswith('не в счёт')])     # и серым их нет
        self.assertIn(('charm_guard', False), seen[1])
        self.assertTrue(all(quiet for sid, quiet in seen[1] if sid not in charmuse.GAIN), seen[1])

    def test_the_worn_one_that_gives_nothing(self):
        got, _w, _r = self.answers(None, (CHOSEN, GIFT), CHOSEN)
        self.assertEqual(got, ('charm:1', 'replace', 'ничего вам не даёт: сопротивление огню уже 83% из 75% · '
                                                     'свирепость усиливает только ваши атаки, а урон у вас не от них'))
        self.assertEqual(self.answers(None, (CHOSEN, GIFT), GIFT)[0][:2], ('charm:2', 'worn'))
        self.assertEqual(self.answers(None, (BREATH, GIFT), BREATH)[0],
                         ('charm:1', 'uncounted', 'без уникальных свойств ничего вам не даёт: сопротивление холоду уже 75% из 75%'))

    def test_a_found_one_that_gives_nothing(self):
        """Такой не нужен ни вместо работающего, ни в пустую ячейку; оберег, что назвал план, в пустую надевают."""
        why = 'сопротивление огню уже 83% из 75%'
        self.assertEqual(self.answers(None, (GIFT, charm('Thawing Charm')), charm('Ruby Charm'))[0][1:], ('sell', why))
        self.assertEqual(self.answers(None, (GIFT,), charm('Ruby Charm'))[0], ('charm:2', 'sell', why))
        named = ['Оберег с рубином (Ruby Charm)']
        self.assertEqual(self.answers(named, (GIFT,), charm('Ruby Charm'))[0], ('charm:2', 'wear', 'в пустую ячейку 2'))
        got, words, _r = self.answers(named, (GIFT, charm('Thawing Charm')), charm('Ruby Charm'))
        self.assertEqual((got[1:], words), (('sell', why), ['worse', 'worse']))

    def test_a_charm_out_of_the_plan_is_better_than_nothing(self):
        """Плана в нём нет, а в ячейке пусто или оберег без пользы: надевают; вместо работающего — нет."""
        self.assertEqual(self.answers(None, (CHOSEN, charm('Thawing Charm')), GIFT)[0], ('charm:1', 'wear', 'надетый в ячейке 1 ничего вам не даёт'))
        self.assertEqual(self.answers(None, (charm('Thawing Charm'),), GIFT)[0], ('charm:2', 'wear', 'в пустую ячейку 2'))
        self.assertEqual(self.answers(None, (charm('Thawing Charm'), charm('Stone Charm')), GIFT)[0][1:], ('sell', 'такого оберега в плане нет'))

    def test_without_goals_the_player_decides(self):
        """План об оберегах молчит, оба работают, базы разные: мерить нечем — «НЕ СЧИТАЮ», а не «лучше» по обороне."""
        new = charm('Dousing Charm', lines=('Также дарует 64(44-66) обороны',))
        got, words, _r = self.answers([], (GIFT, charm('Thawing Charm')), new)
        self.assertEqual((got[1:], words), (('uncounted', 'действие у них разное: что нужнее, решать вам'), ['other', 'other']))

    def test_the_same_base_is_judged_by_its_numbers(self):
        """Такой же оберег с обороной лучше белого, а белый — хуже: «такой же в ячейке N лучше» — только когда это так."""
        plain, strong = charm('Thawing Charm'), charm('Thawing Charm', lines=('Также дарует 160(148-200) обороны',))
        self.assertEqual(self.answers(None, (plain, GIFT), strong)[0], ('charm:1', 'wear', 'лучше надетого'))
        self.assertEqual(self.answers(None, (strong, GIFT), plain)[0], ('charm:1', 'sell', 'такой же в ячейке 1 лучше'))


    def test_two_of_the_same_unique(self):
        """01.01.2027, 13:47: второй «Дар Аракаали», 59% и 20%, против надетого, 50% и 15%, — «НЕ НУЖНО · такой же в ячейке 2 лучше». Он лучше."""
        thaw, new = charm('Thawing Charm'), gift(59, 20)
        got, words, rows = self.answers(None, (thaw, GIFT), new)
        self.assertEqual((got, words[1]), (('charm:2', 'wear', 'лучше надетого'), 'better'))
        self.assertEqual([(ln['id'], ln['now'], ln['new'], ln['delta'] > 0) for ln in rows[1]['st']['lines']],
                         [('charm_life', 320, 377, True), ('charm_mana', 273, 364, True)])
        self.assertEqual(rows[1]['answer']['offs'], [])         # строки уникального — в числах, второй раз их нет
        self.assertEqual(self.answers(None, (thaw, new), GIFT)[0], ('charm:2', 'sell', 'такой же в ячейке 2 лучше'))
        # числа те же, а копия другая: надетый не «лучше», а «не хуже»
        twin = GIFT.replace('Уровень предмета: 67', 'Уровень предмета: 79')
        self.assertEqual(self.answers(None, (thaw, GIFT), twin)[0], ('charm:2', 'sell', 'такой же в ячейке 2 не хуже'))

    def test_an_unique_against_a_plain_one_of_its_base(self):
        """377 здоровья за срабатывание — больше, чем 64 обороны: доля флакона стоит столько же, сколько «Здоровье при использовании»."""
        plain = charm('Antidote Charm', lines=('Также дарует 64(44-66) обороны',))
        self.assertEqual(self.answers(None, (charm('Thawing Charm'), gift(59, 20)), plain)[0], ('charm:2', 'sell', 'такой же в ячейке 2 лучше'))
        self.assertEqual(self.answers(None, (charm('Thawing Charm'), plain), gift(59, 20))[0][:2], ('charm:2', 'wear'))


for name in [n for n in dir(tf.AppFlaskTest) if n.startswith('test_')]:      # тесты самого AppFlaskTest идут в своём файле
    setattr(WindowTest, name, None)

if __name__ == '__main__':
    unittest.main()
