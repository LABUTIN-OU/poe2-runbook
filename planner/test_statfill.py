# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Число на месте «#» (задание 2 работы stat-props; решение автора 2026-12-08 «Число вместо #»): название свойства игры
рядом с его значением пишется строкой игры, в которой на месте числа стоит значение. Правило места — i18n.fill (на странице
— statFill в pick.html, тем же правилом); строки, которые собираются на языке страницы при выводе, — i18n.StatValue и
i18n.PropName; кого касается — gamedata.prop_one. Поправки ведущего (2026-12-09): П1 — порог и потолок внутри строки
игры своими ключами перевода; П2 — знак числа как у строки в игре; П3 — строка, что сама стоит в списке свойством,
называется им одним, «или» со свойством — без общего порога в хвосте."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import core  # noqa: E402
import craftdesk  # noqa: E402
import craftplan  # noqa: E402
import gamedata  # noqa: E402
import i18n  # noqa: E402
import test_buildplan as tb  # noqa: E402
from i18n import tr  # noqa: E402
import pinned  # noqa: E402

REAL = HERE.parent / 'catalog' / 'data'


def prop(label, plus=None):
    """Название свойства игры, как его даёт «Крафт» (Desk.say): строка с «#», в кавычках, со знаком строки."""
    return i18n.PropName(label, tr('«%s»##свой стат') % label, plus)


class FillTest(unittest.TestCase):
    """Место числа — «#» вместе с «%» сразу за ним; выражение встаёт на него целиком; «%» в итоге один раз; знак числа —
    как у строки в игре (П2)."""

    def test_every_expression_of_the_rule(self):
        cases = [
            ('#% увеличение урона от чар', 'от 25%', 'от 25% увеличение урона от чар'),
            ('# к уровню всех камней умений чар', 'от +1', 'от +1 к уровню всех камней умений чар'),
            ('Приспешники имеют #% повышение шанса критического удара', 'от 10%',
             'Приспешники имеют от 10% повышение шанса критического удара'),
            ('#% увеличение урона от чар', '35–44%', '35–44% увеличение урона от чар'),
            ('#% увеличение урона от чар', '10 → 30', '10 → 30% увеличение урона от чар'),        # «%» — за выражением
            ('#% увеличение урона хаосом', 'до 7%', 'до 7% увеличение урона хаосом'),
            ('#% увеличение урона от чар', '41%', '41% увеличение урона от чар'),
        ]
        for name, value, want in cases:
            self.assertEqual(i18n.fill(name, value), want, (name, value))

    def test_place_at_start_middle_end(self):
        self.assertEqual(i18n.fill('#% увеличение урона', 'от 5%'), 'от 5% увеличение урона')                        # начало
        self.assertEqual(i18n.fill('Союзники наносят на #% больше урона', '20%'), 'Союзники наносят на 20% больше урона')  # середина
        self.assertEqual(i18n.fill('Daño de hechizos aumentado un #%', 'mínimo de 15%'),
                         'Daño de hechizos aumentado un mínimo de 15%')                                           # конец
        self.assertEqual(i18n.fill('毎秒#のライフを自動回復する', '10'), '毎秒10のライフを自動回復する')            # без пробелов
        self.assertEqual(i18n.fill('# к уровню', '10%'), '10% к уровню')            # у места нет «%» — выражение как есть

    def test_no_single_place(self):
        self.assertIsNone(i18n.fill('Добавляет от # до # урона', '5'))              # два места — как было
        self.assertIsNone(i18n.fill('Ловушки бросаются быстрее', '5'))              # ни одного
        self.assertIsNone(i18n.fill('#% увеличение урона', ''))                     # значения нет
        self.assertIsNone(i18n.fill(None, '5'))

    def test_sign_of_the_game_line(self):
        """П2: четыре класса строк каталога (процент без знака, процент со знаком, число со знаком, число без знака) ×
        выражения п. 2 правила. Знак, который поставила программа по своему правилу («процент без знака, число со
        знаком», «+N» руны), заменяется знаком строки; у каждой части «было → стало» — свой; разброс — один знак."""
        classes = [
            ('#% увеличение урона от чар', False,
             ['от 15% увеличение урона от чар', '41% увеличение урона от чар', '35–44% увеличение урона от чар',
              '10 → 30% увеличение урона от чар', 'до 7% увеличение урона от чар', '25% увеличение урона от чар']),
            ('#% к сопротивлению хаосу', True,
             ['от +15% к сопротивлению хаосу', '+41% к сопротивлению хаосу', '+35–44% к сопротивлению хаосу',
              '+10 → +30% к сопротивлению хаосу', 'до +7% к сопротивлению хаосу', '+25% к сопротивлению хаосу']),
            ('# к уровню всех камней умений чар хаоса', True,
             ['от +15 к уровню всех камней умений чар хаоса', '+41 к уровню всех камней умений чар хаоса',
              '+35–44 к уровню всех камней умений чар хаоса', '+10 → +30 к уровню всех камней умений чар хаоса',
              'до +7 к уровню всех камней умений чар хаоса', '+25 к уровню всех камней умений чар хаоса']),
            ('Дарует # здоровья за каждого убитого врага', False,
             ['Дарует от 15 здоровья за каждого убитого врага', 'Дарует 41 здоровья за каждого убитого врага',
              'Дарует 35–44 здоровья за каждого убитого врага', 'Дарует 10 → 30 здоровья за каждого убитого врага',
              'Дарует до 7 здоровья за каждого убитого врага', 'Дарует 25 здоровья за каждого убитого врага']),
        ]
        for name, plus, want in classes:
            pct = '#%' in name
            values = ['от %s' % ('15%' if pct else '+15'), '41%' if pct else '41', '35–44%' if pct else '+35–44',
                      '10 → 30', 'до 7%' if pct else 'до 7', '+25%' if pct else '+25']
            got = [i18n.fill(name, v, plus) for v in values]
            self.assertEqual(got, want, name)
        self.assertEqual(i18n.signed('−5 → 3%', True), '−5 → +3%')                 # отрицательное — как есть
        self.assertEqual(i18n.signed('от +11%', None), 'от +11%')                  # знак строки не известен — не трогается


@unittest.skipUnless((REAL / 'current.txt').is_file(), 'каталог данных игры не собран')
class RenderTest(unittest.TestCase):
    """StatValue — строкой игры языка страницы со значением на языке страницы; порог и потолок внутри строки — своими
    словами перевода (П1); места нет — как было (old); PropName — как было, в кавычках; у стата, который не свойство, —
    как было."""

    @classmethod
    def setUpClass(cls):
        base = gamedata.load(REAL)
        cls.cat = gamedata.with_stats(base, None, ['spell_damage', 'chaos_damage', 'spell_skill_gem_level'])[0]

    def names(self, lang):
        return i18n.Names(lang, self.cat)

    def test_threshold_inside_the_line_in_every_language(self):
        """П1: «от 15%» внутри строки игры — словами, что встают после служебного слова строки перед «#» и в её начало."""
        sv = gamedata.from_value(prop('#% увеличение урона от чар', False), '15%')
        self.assertIsInstance(sv, i18n.StatValue)
        self.assertEqual(str.__str__(sv), 'от 15% увеличение урона от чар')        # по-русски — как было
        want = {'en': 'at least 15% increased Spell Damage', 'de': 'mindestens 15% erhöhter Zauberschaden',
                'fr': "au moins 15% d'Augmentation des Dégâts des Sorts",
                'es': 'Daño de hechizos aumentado un mínimo de 15%', 'pt': 'Dano mágico aumentado em no mínimo 15%',
                'ja': 'スペルダメージが15%以上増加する', 'ko': '주문 피해 15% 이상 증가',
                'th': 'เพิ่มความเสียหาย เวท อย่างน้อย 15%'}
        for lang, text in want.items():
            self.assertEqual(i18n.to(sv, lang, self.names(lang)), text, lang)
        cap = i18n.with_value(prop('#% увеличение урона хаосом', False), gamedata.inline_up_to('7%'), 'old')
        self.assertEqual(str.__str__(cap), 'до 7% увеличение урона хаосом')
        self.assertEqual(i18n.to(cap, 'es', self.names('es')), 'Daño de caos aumentado un máximo de 7%')
        self.assertEqual(i18n.to(cap, 'en', self.names('en')), 'up to 7% increased Chaos Damage')
        # знак строки — и на языке страницы: «+1 к уровню …» по-английски «at least +1 to Level of all Spell Skills»
        gems = gamedata.from_value(prop('# к уровню всех камней умений чар', True), '1')
        self.assertEqual(str.__str__(gems), 'от +1 к уровню всех камней умений чар')
        self.assertEqual(i18n.to(gems, 'en', self.names('en')), 'at least +1 to Level of all Spell Skills')

    def test_threshold_outside_the_line_as_before(self):
        """Порог вне строки игры («здоровье от +30») — прежним ключом «%s от %s»."""
        outside = gamedata.from_value('уровень умений приспешников', '+3')
        self.assertIsInstance(outside, i18n.Text)
        self.assertEqual(outside, tr('%s от %s') % ('уровень умений приспешников', '+3'))
        self.assertEqual(i18n.to(outside, 'en', self.names('en')),
                         i18n.to(tr('%s от %s') % ('уровень умений приспешников', '+3'), 'en', self.names('en')))

    def test_inside_a_phrase(self):
        sv = i18n.beside(prop('#% увеличение урона от чар', False), '35–44%')
        text = tr('даёт %s') % sv
        self.assertEqual(str(text), 'даёт 35–44% увеличение урона от чар')
        self.assertEqual(i18n.to(text, 'en', self.names('en')), 'gives 35–44% increased Spell Damage')
        joined = i18n.join(' · ', [sv, tr('наверняка')])
        self.assertEqual(i18n.to(joined, 'en', self.names('en')), '35–44% increased Spell Damage · ' + i18n.to(tr('наверняка'), 'en'))
        rune = i18n.beside(prop('#% увеличение урона от чар', False), '+25%')         # руна «+N»: строка пишет без знака
        self.assertEqual(str(tr('даёт %s') % rune), 'даёт 25% увеличение урона от чар')

    def test_no_place_on_the_page_language_keeps_the_old_form(self):
        old = tr('%s от %s') % ('Добавляет от # до # урона', '5')
        sv = i18n.StatValue('Добавляет от # до # урона', gamedata.inline_from('5'), old)
        self.assertEqual(str.__str__(sv), str.__str__(old))
        self.assertEqual(i18n.to(sv, 'en', self.names('en')), i18n.to(old, 'en', self.names('en')))

    def test_other_names_as_before(self):
        quoted = tr('«%s»##свой стат') % 'Урон хаосом'
        self.assertEqual(str(i18n.beside(quoted, '35%')), '«Урон хаосом» 35%')
        p = prop('#% увеличение урона от чар', False)
        self.assertEqual(str.__str__(p), '«#% увеличение урона от чар»')            # без значения рядом — как было
        self.assertEqual(i18n.to(p, 'en', self.names('en')), '“#% increased Spell Damage”')

    def test_who(self):
        self.assertTrue(gamedata.prop_one(self.cat, 'spell_damage'))
        self.assertFalse(gamedata.prop_one(self.cat, 'life'))                     # готовый стат
        two = next((k for k in gamedata.affix_lines(self.cat) if gamedata.line_text(self.cat, k).count('#') == 2
                    and gamedata.prop_id(self.cat, k)), None)
        if two:
            cat = gamedata.with_stats(self.cat, None, [gamedata.prop_id(self.cat, two)])[0]
            self.assertFalse(gamedata.prop_one(cat, gamedata.prop_id(self.cat, two)))      # «от # до #»
        own = gamedata.with_stats(self.cat, [{'id': 'mine', 'name': 'Урон', 'lines': ['spell_damage_+%', 'chaos_damage_+%']}])[0]
        self.assertFalse(gamedata.prop_one(own, 'mine'))                           # свой стат автора
        # знак строки (П2): «+#» у камней чар, «#%» у урона от чар
        self.assertTrue(gamedata.prop_plus(self.cat, 'spell_skill_gem_level'))
        self.assertFalse(gamedata.prop_plus(self.cat, 'spell_damage'))

    def test_threshold_text(self):
        """«Так рано не получить: …» — порог цели по свойству на месте числа (craftplan.threshold_text)."""
        got = craftplan.threshold_text(self.cat, 'spell_damage', 15)
        self.assertEqual(str(got), 'от 15% увеличение урона от чар')
        self.assertEqual(i18n.to(got, 'en', self.names('en')), 'at least 15% increased Spell Damage')


@unittest.skipUnless((REAL / 'current.txt').is_file(), 'каталог данных игры не собран')
class BoundTest(unittest.TestCase):
    """П5: порог и потолок внутри строки игры — второй вид, если прямо перед «#» стоит слово из списка языка (boundAfter:
    по-русски «на», «с» — без учёта регистра); все остальные строки — как были. Одно устройство для всех языков: второй
    вид — свои ключи перевода, список — данные языка (у языка без стыков пуст)."""

    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(REAL)
        cls.keys = [k for k in gamedata.affix_lines(cls.cat) if gamedata.line_text(cls.cat, k).count('#') == 1]

    def line(self, text):
        return next(k for k in self.keys if gamedata.line_text(self.cat, k) == text)

    def shown(self, key, lang, bound):
        label = gamedata.line_text(self.cat, key) if lang == 'ru' else gamedata.line_text(self.cat, key, lang)
        return i18n.fill(label, bound, gamedata.prop_plus(self.cat, gamedata.prop_id(self.cat, key)), lang)

    def world(self, cat):
        """Проверка — на каталоге cat (а не на текущем): его строки с одним «#»."""
        self.cat = cat
        self.keys = [k for k in gamedata.affix_lines(cat) if gamedata.line_text(cat, k).count('#') == 1]

    def bound(self):
        """Строки, где «#» стоит сразу за «на» или «с»."""
        return [k for k in self.keys if i18n.bound_word(gamedata.line_text(self.cat, k)) in i18n.bound_after('ru')]

    def families(self, cat):
        """Тот же каталог без страниц крафта: строки свойств только из семейств аффиксов — без строк очернения (их
        affix_lines берёт с 2026-12-19)."""
        self.world({k: v for k, v in cat.items() if k != 'craft' and not k.startswith('_')})

    @pinned.world
    def test_eighteen_russian_lines_after_a_preposition(self):
        """Мир 0.5.5.10 (каталог по папке, pinned): русских строк свойств, где «#» стоит сразу за «на» или «с», — 18 в
        семействах аффиксов и ещё 12 строк очернения (с 2026-12-19 они тоже строки свойств, gamedata.affix_lines): всего 30."""
        cat = pinned.catalog()
        self.families(cat)
        self.assertEqual(len(self.bound()), 18)
        self.world(cat)
        after = self.bound()
        self.assertEqual(len(after), 30)
        for k in after:
            pct = '#%' in gamedata.line_text(self.cat, k)
            low = self.shown(k, 'ru', gamedata.inline_from('15%' if pct else '15'))
            top = self.shown(k, 'ru', gamedata.inline_up_to('7%' if pct else '7'))
            self.assertIn('минимум 15', low)
            self.assertIn('максимум 7', top)
            self.assertNotIn('от 15', low)
            self.assertNotIn('до 7', top)
        cases = [('Союзники в вашем присутствии наносят увеличенный на #% урон', '15%', True,
                  'Союзники в вашем присутствии наносят увеличенный на минимум 15% урон'),
                 ('Удары атаками с #% шансом могут наложить Разрез', '15%', True,
                  'Удары атаками с минимум 15% шансом могут наложить Разрез'),
                 ('Здоровье похищается на #% быстрее', '7%', False, 'Здоровье похищается на максимум 7% быстрее'),
                 ('На #% быстрее активация проклятия', '15%', True, 'На минимум 15% быстрее активация проклятия')]  # «На» с заглавной
        for text, num, low, want in cases:
            bound = gamedata.inline_from(num) if low else gamedata.inline_up_to(num)
            self.assertEqual(self.shown(self.line(text), 'ru', bound), want)

    @unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
    def test_twenty_four_russian_lines_after_a_preposition_in_1_0(self):
        """Пара к test_eighteen_russian_lines_after_a_preposition на текущих данных игры 1.0 (каталог 1.0.0.2-early от
        12.12.2026 02:01: строки — lang-ru.json из файлов Exiled Exchange 2 под 1.0.0.2, тексты новых свойств — описания игры
        stat_descriptions 1.0.0.2). Таких строк 24: из 18 прежних ушла одна (шанс наложить Разрез —
        chance_to_inflict_incision_on_attack_hit_%), пришли семь — «На #% больше урона от чар» у жезла, посоха и фокуса
        (в 1.0 вместо «увеличения урона чарами», mods-1.0.md), расселина, дополнительный снаряд атак луком, два снаряда чар
        и повторный заряд помех. Все 24 программа пишет вторым видом: «на минимум 15%», «с максимум 7%» — без «от» и «до».
        «Помехи с #%превосходящим шансом…» без пробела за «%» — так строка написана в самой игре (stat_descriptions 1.0.0.2:
        «с {0}%[Surpassing|превосходящим шансом]»), программа её не правит. Остаточная волна в 1.0 пишется иначе — число
        в начале строки («{0}% у превосходящему шансу для используемых вами умений мощных ударов вызвать остаточную волну»,
        stat_descriptions 1.0.0.2, одно написание; «у» игра сама исправила на «к» в 1.0.1): она идёт первым видом, «от 15%».
        С 2026-12-19 строки свойств — и строки очернения (gamedata.affix_lines): к 24 строкам семейств пришли ещё 10 —
        всего 34, и все они пишутся тем же вторым видом. Тот же день — монеты Просперо Убийцы в каталоге (семейства домена
        игры 40): к строкам семейств пришли ещё 14 («Длительность яда на #% больше», «Каскадные чары с #% шансом…»; строки
        самой игры, «Сгустки можно собрать с на #%…» — тоже) — 38 и 48 с очернением, все тем же вторым видом. 2026-12-22
        ушла строка очернения «Вызываемые чары наносят увеличенный на #% урон»: игра 1.0 такого свойства не даёт (на страницах
        весов стоял прежний id), её место заняла «Invocated Spells deal #% more Damage» — множитель с условием, он среди строк
        свойств тогда не стоял — 47. С того же дня страницы весов есть у всех классов, что показывает poe2db (52
        вместо 20): со строками их очернения («Создающие расселины умения с #% шансом…», «Атаки снарядами с #% шансом…») — 52."""
        cat = self.cat
        self.families(cat)
        # 1.0.1: русский клиент перевёл «Повторяемые атаки с #% шансом…» и «Враги получают увеличенный на #% урон от холода…»
        # (были английскими), а «…мощных ударов булавами с #% превосходящим шансом…» написал со словом перед числом — 40 и 55.
        # 26.12.2026: множитель с условием («На #% больше урона от чар с оружием ближнего боя в руках») — тоже свойство
        # (gamedata.is_more): четыре строки монет и три очернения — 44 и 62
        self.assertEqual(len(self.bound()), 44)
        self.world(cat)
        after = self.bound()
        self.assertEqual(len(after), 62)
        self.assertNotIn('damage_+%_with_invocated_spells', after)
        for k in after:
            pct = '#%' in gamedata.line_text(self.cat, k)
            low = self.shown(k, 'ru', gamedata.inline_from('15%' if pct else '15'))
            top = self.shown(k, 'ru', gamedata.inline_up_to('7%' if pct else '7'))
            self.assertIn('минимум 15', low)
            self.assertIn('максимум 7', top)
            self.assertNotIn('от 15', low)
            self.assertNotIn('до 7', top)
        self.assertNotIn('chance_to_inflict_incision_on_attack_hit_%', after)
        new = {'wand_mod_all_spell_damage_+%_final': 'На минимум 15% больше урона от чар',
               'staff_mod_all_spell_damage_+%_final': 'На минимум 15% больше урона от чар',
               'foci_mod_all_spell_damage_+%_final': 'На минимум 15% больше урона от чар',
               'skill_additional_fissure_chance_%':
                   'Создающие расселины умения с минимум 15% шансом могут создать дополнительную расселину',
               'chance_to_fire_1_additional_projectile_%_with_rollover_with_bow_attacks':
                   'Атаки луком с минимум 15% превосходящим шансом могут выпустить дополнительный снаряд',
               'spell_skills_fire_2_additional_projectiles_final_chance_%':
                   'Умения чар с минимум 15% шансом могут выпустить 2 дополнительных снаряда',
               'hazard_rearm_surpassing_%_chance': 'Помехи с минимум 15%превосходящим шансом могут повторно зарядиться'}
        self.assertEqual({k: self.shown(k, 'ru', gamedata.inline_from('15%')) for k in new}, new)
        self.assertEqual(self.shown('wand_mod_all_spell_damage_+%_final', 'ru', gamedata.inline_up_to('7%')),
                         'На максимум 7% больше урона от чар')
        self.assertNotIn('your_slam_aftershock_chance_%', after)
        self.assertEqual(self.shown('your_slam_aftershock_chance_%', 'ru', gamedata.inline_from('15%')),
                         'от 15% к превосходящему шансу для используемых вами умений мощных ударов вызвать остаточную волну')
        cases = [('Союзники в вашем присутствии наносят увеличенный на #% урон', '15%', True,
                  'Союзники в вашем присутствии наносят увеличенный на минимум 15% урон'),
                 ('Здоровье похищается на #% быстрее', '7%', False, 'Здоровье похищается на максимум 7% быстрее'),
                 ('На #% быстрее активация проклятия', '15%', True, 'На минимум 15% быстрее активация проклятия')]
        for text, num, low, want in cases:
            bound = gamedata.inline_from(num) if low else gamedata.inline_up_to(num)
            self.assertEqual(self.shown(self.line(text), 'ru', bound), want)

    def test_other_lines_as_before(self):
        self.assertEqual(self.shown(self.line('#% увеличение урона от чар'), 'ru', gamedata.inline_from('15%')),
                         'от 15% увеличение урона от чар')                                          # «#» в начале
        self.assertEqual(self.shown(self.line('Приспешники имеют #% повышение шанса критического удара'), 'ru',
                                    gamedata.inline_from('10%')), 'Приспешники имеют от 10% повышение шанса критического удара')
        size = next(k for k in self.keys if 'в размере #%' in gamedata.line_text(self.cat, k))
        self.assertIn('в размере от 15% от', self.shown(size, 'ru', gamedata.inline_from('15%')))   # «в размере» — «от»
        self.assertEqual(self.shown(self.line('#% увеличение урона хаосом'), 'ru', gamedata.inline_up_to('7%')),
                         'до 7% увеличение урона хаосом')
        # порог вне строки игры — как было
        self.assertEqual(str(gamedata.from_value('здоровье', '+30')), 'здоровье от +30')

    def test_same_device_in_other_languages(self):
        spell = self.line('#% увеличение урона от чар')
        ganas = next(k for k in self.keys if (gamedata.line_text(self.cat, k, 'es') or '').startswith('Ganas # de vida por cada enemigo impactado'))
        frde = next(k for k in self.keys if gamedata.line_text(self.cat, k, 'fr') == 'Vous gagnez une Réduction supplémentaire des Dégâts Physiques de #%')
        self.assertEqual(self.shown(ganas, 'es', gamedata.inline_from('15')),
                         'Ganas un mínimo de 15 de vida por cada enemigo impactado con ataques')
        self.assertEqual(self.shown(spell, 'es', gamedata.inline_from('15%')), 'Daño de hechizos aumentado un mínimo de 15%')
        self.assertEqual(self.shown(frde, 'fr', gamedata.inline_from('15%')),
                         'Vous gagnez une Réduction supplémentaire des Dégâts Physiques de pas moins de 15%')
        self.assertEqual(self.shown(frde, 'fr', gamedata.inline_up_to('7%')),
                         'Vous gagnez une Réduction supplémentaire des Dégâts Physiques de pas plus de 7%')
        self.assertEqual(self.shown(spell, 'fr', gamedata.inline_from('15%')), "au moins 15% d'Augmentation des Dégâts des Sorts")
        # язык без стыков: список пуст, вид один
        self.assertEqual(i18n.bound_after('en'), set())
        prep = self.line('Союзники в вашем присутствии наносят увеличенный на #% урон')
        self.assertTrue(self.shown(prep, 'en', gamedata.inline_from('15%')).startswith('Allies in your Presence deal at least 15%'))
        # данные языка — и странице (statFrom в pick.html берёт тот же список)
        self.assertEqual(i18n.page('ru')['boundAfter'], ['на', 'с'])
        self.assertEqual(i18n.page('en')['boundAfter'], [])
        self.assertEqual(i18n.page('fr')['boundAfter'], ['de'])

    def test_goal_title_and_render_in_a_phrase(self):
        """Цель по стату без своей подписи на таком свойстве: сервер ставит второй вид и в заголовок цели (inline_title),
        и на языке страницы."""
        label = 'Союзники в вашем присутствии наносят увеличенный на #% урон'
        sv = i18n.StatValue(label, gamedata.inline_title({'min': 10}, 'от 10%'), 'old', False)
        self.assertEqual(str.__str__(sv), 'Союзники в вашем присутствии наносят увеличенный на минимум 10% урон')
        names = i18n.Names('en', gamedata.with_stats(self.cat, None, [gamedata.prop_id(self.cat, self.line(label))])[0])
        self.assertEqual(i18n.to(sv, 'en', names), 'Allies in your Presence deal at least 10% increased Damage')


@unittest.skipUnless((REAL / 'current.txt').is_file(), 'каталог данных игры не собран')
class PercentSpaceTest(unittest.TestCase):
    """П6: «# %» — «#», пробелы (любые), «%» — тоже место числа со знаком «%»: «%» в итоге один раз, слитно с числом, как у
    «#%». В каталоге так пишет только французский (три строки свойств с одним «#»); было «15% %»."""

    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(REAL)
        cls.keys = [k for k in gamedata.affix_lines(cls.cat) if gamedata.line_text(cls.cat, k).count('#') == 1]

    def fr(self, start):
        return next(gamedata.line_text(self.cat, k, 'fr') for k in self.keys
                    if (gamedata.line_text(self.cat, k, 'fr') or '').startswith(start))

    def test_three_french_lines(self):
        bleed = self.fr('Réduit la durée des saignements vous affectant de # %')       # «меньше — лучше»: зовётся уменьшением
        proj = self.fr('Augmente les dégâts des projectiles de # % si ')
        rest = self.fr('Les vestiges peuvent être récupérés # % plus loin')
        tail = ' si vous avez infligé des dégâts instantanés en mêlée dans les huit dernières secondes.'
        cases = [(bleed, gamedata.inline_from('15%'), 'Réduit la durée des saignements vous affectant de pas moins de 15%.'),
                 (bleed, gamedata.inline_up_to('7%'), 'Réduit la durée des saignements vous affectant de pas plus de 7%.'),
                 (bleed, '15%', 'Réduit la durée des saignements vous affectant de 15%.'),
                 (proj, gamedata.inline_from('15%'), 'Augmente les dégâts des projectiles de pas moins de 15%' + tail),
                 (proj, gamedata.inline_up_to('7%'), 'Augmente les dégâts des projectiles de pas plus de 7%' + tail),
                 (proj, '15%', 'Augmente les dégâts des projectiles de 15%' + tail),
                 (rest, gamedata.inline_from('15%'), 'Les vestiges peuvent être récupérés au moins 15% plus loin.'),
                 (rest, gamedata.inline_up_to('7%'), "Les vestiges peuvent être récupérés jusqu'à 7% plus loin."),
                 (rest, '15%', 'Les vestiges peuvent être récupérés 15% plus loin.')]
        for name, value, want in cases:
            self.assertEqual(i18n.fill(name, value, False, 'fr'), want)
        # выражение без «%» — «%» сразу за ним, один раз
        self.assertEqual(i18n.fill(rest, '10 → 30', None, 'fr'), 'Les vestiges peuvent être récupérés 10 → 30% plus loin.')

    def test_any_spaces_and_only_before_percent(self):
        for gap in (' ', ' ', ' ', '  ', '  '):
            self.assertEqual(i18n.fill('de #%s%%.' % gap, '15%'), 'de 15%.')
            self.assertEqual(i18n.fill('de #%s%% si' % gap, '15'), 'de 15% si')
        # пробел без «%» за ним — место числа одно «#», как было
        self.assertEqual(i18n.fill('La Roulade a un bonus de distance de # mètre', '+15'),
                         'La Roulade a un bonus de distance de +15 mètre')
        self.assertEqual(i18n.fill('#% increased Spell Damage', '15%'), '15% increased Spell Damage')

    def test_no_doubled_percent_in_any_language(self):
        for lang in ('ru', 'en', 'de', 'fr', 'es', 'pt', 'ja', 'ko', 'th'):
            for k in self.keys:
                label = gamedata.line_text(self.cat, k) if lang == 'ru' else gamedata.line_text(self.cat, k, lang)
                if not label or label.count('#') != 1:
                    continue
                for value in (gamedata.inline_from('15%'), gamedata.inline_up_to('7%'), '15%'):
                    out = i18n.fill(label, value, None, lang)
                    self.assertFalse(re.search(r'%\s*%', out), (lang, out))


class EitherTest(unittest.TestCase):
    """П3: «или» с одним порогом на всех — порог один раз в хвосте, только если среди имён нет свойства игры; есть —
    у каждого имени свой («от 15% увеличение урона от чар или от 15% увеличение урона хаосом»)."""

    def test_or_with_a_property(self):
        a, b = prop('#% увеличение урона от чар', False), prop('#% увеличение урона хаосом', False)
        self.assertEqual(str(craftdesk.either_words([a, b], ['15%', '15%'])),
                         'от 15% увеличение урона от чар или от 15% увеличение урона хаосом')
        self.assertEqual(str(craftdesk.either_words(['здоровье', a], ['+30', '30%'])),
                         'здоровье от +30 или от 30% увеличение урона от чар')
        self.assertEqual(str(craftdesk.either_words(['здоровье', a], ['+30', '+30'])),
                         'здоровье от +30 или от 30% увеличение урона от чар')       # равные пороги, знак — строки
        # без свойства — как было: общий порог один раз в хвосте
        self.assertEqual(str(craftdesk.either_words(['сопротивление огню', 'сопротивление холоду'], ['6%', '6%'])),
                         'сопротивление огню или холоду от 6%')


class FindPartsTest(unittest.TestCase):
    """П3: строка игры, которую считают готовый стат, связка автора и она сама свойством из того же списка, называется
    этим свойством — одна, без имён остальных статов, при любом порядке списка (craftdesk.find_parts). План и лог —
    test_craftdesk (герой на картах, скипетр); связка «Уровень камней» — строки камней приспешников и чар."""

    def desk_for(self, order):
        import server
        import test_craftdesk as tcd
        import test_craftplan as tc
        import test_server
        if tc.real() is None:
            self.skipTest('нет каталога с частью о крафте')
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / 'Client.txt').write_text(tcd.LOG, encoding='utf-8')
        defs = [{'id': 'gems', 'name': 'Уровень камней', 'lines': ['minion_skill_gem_level_+', 'spell_skill_gem_level_+']}]
        stages = [{'id': 'maps', 'name': 'Карты', 'kind': 'int_armour', 'tree': 'maps', 'stats': order}]
        plan = dict(test_server.PLAN, slots=tcd.SLOTS, goals=tcd.GOALS, stages=stages, tree=tcd.TREE, statDefs=defs,
                    steps=test_server.PLAN['steps'] + tcd.STEPS)
        (root / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs')
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
            app.view('ru')
            return craftdesk.Desk(*app._desk_args['ru'], lang='ru')

    def test_the_line_is_named_by_the_property_alone(self):
        rec = {'st': [['minion_skill_gem_level_+', 2, 3]], 'fmt': ['+#']}
        for order in (['minion_level', 'gems', 'minion_skill_gem_level', 'spirit'],
                      ['minion_skill_gem_level', 'minion_level', 'gems', 'spirit']):
            d = self.desk_for(order)
            parts = d.find_parts('weapon', {}, rec)
            self.assertEqual(len(parts), 1, order)
            self.assertIsInstance(parts[0][0], i18n.PropName, order)
            self.assertEqual(str(d.find_words(parts)), 'от +2 к уровню всех камней умений приспешников', order)
            self.assertEqual(i18n.to(d.find_words(parts), 'en', i18n.Names('en', d.cat)),
                             'at least +2 to Level of all Minion Skills', order)
        # свойства в списке нет — строка, как была, именами статов, что её считают
        d = self.desk_for(['minion_level', 'gems', 'spirit'])
        self.assertNotIn('#', str(d.find_words(d.find_parts('weapon', {}, rec))))


@unittest.skipUnless((REAL / 'current.txt').is_file(), 'каталог данных игры не собран')
class CheckTest(unittest.TestCase):
    """«Проверка билда» (buildcheck.stat_findings) о цели по свойству без своей подписи: имя цели и текст замечания —
    строкой игры с порогом на месте числа (i18n.StatValue, craftplan.threshold_text). План, лог и уровни зон —
    test_craftplan.EarlyTest; цель — тот же «+3» скипетру к «Клирфеллу», но свойством игры, а не готовым статом."""

    def test_finding_names_the_goal_with_the_value_on_its_place(self):
        import buildcheck
        import server
        import test_craftplan as tc
        import test_server
        if tc.real() is None:
            self.skipTest('нет каталога с частью о крафте')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'Client.txt').write_text(tc.PATH_LOG, encoding='utf-8')
            word = next(w for w, cid in tc.real()['lang']['ru']['classes'].items() if cid == 'Sceptre')
            slots = [{'id': 'weapon', 'name': 'Оружие', 'classes': ['Sceptre', word], 'gear': 'Sceptre'}]
            goals = [{'id': 'w-prop-3', 'slot': 'weapon', 'part': 'gem', 'stat': 'minion_skill_gem_level', 'min': 3,
                      'title': 'от +3', 'need': 'clearfell'}]
            plan = dict(test_server.PLAN, slots=slots, goals=goals, steps=tc.PATH_STEPS,
                        stages=[{'id': 'start', 'name': 'Старт', 'stats': ['minion_skill_gem_level', 'spirit']}])
            (root / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
            app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs')
            with app.cond:
                app.load_plan()
                app.poll_log(initial=True)
                app.attach_run()
            self.assertTrue(gamedata.prop_one(app.catalog, 'minion_skill_gem_level'))
            found = {f['goal']: f for f in buildcheck.stat_findings(app.catalog, app.plan, 'ru', tc.PATH_ZONES)}
            f = found['w-prop-3']
            self.assertEqual(str(f['what']), 'от +3 к уровню всех камней умений приспешников')
            self.assertEqual(tc.PAIR.sub('', str(f['text'])), 'Так рано не получить: от +3 к уровню всех камней умений '
                             'приспешников бывает только с шага «Карты 6–10»')
            en = i18n.render(f, 'en', app.names('en'), plain=True)
            self.assertEqual(en['what'], 'at least +3 to Level of all Minion Skills')
            self.assertNotIn('#', en['text'])


@unittest.skipUnless((REAL / 'current.txt').is_file(), 'каталог данных игры не собран')
class GoalTest(unittest.TestCase):
    """Цель по стату на свойстве: без своей подписи — «от 10% увеличение урона от чар» (core.derive), со своей подписью
    автора — как было; страница и «Крафт» получают statFill — свойства и знак их строки."""

    def test_goal_title(self):
        import server
        import test_treeplan
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'Client.txt').write_text(test_treeplan.LOG, encoding='utf-8')
            (root / 'plan.json').write_text(json.dumps({'version': 2, 'route': 'route.json', 'build': 'build.json'}), encoding='utf-8')
            (root / 'route.json').write_text(json.dumps(tb.GOALS_ROUTE, ensure_ascii=False), encoding='utf-8')
            build = json.loads(tb.GOALS_BUILD)
            build['goals'] += [{'id': 'spell-10', 'slot': 'weapon', 'part': 'spell', 'stat': 'spell_damage', 'min': 10, 'title': 'от 10%'},
                               {'id': 'chaos-mine', 'slot': 'weapon', 'part': 'chaos', 'stat': 'chaos_damage', 'min': 5, 'title': 'от 5%',
                                'label': 'урон хаосом'},
                               {'id': 'gems-1', 'slot': 'weapon', 'part': 'gems', 'stat': 'spell_skill_gem_level', 'min': 1,
                                'title': 'от 1'}]
            (root / 'build.json').write_text(json.dumps(build, ensure_ascii=False), encoding='utf-8')
            app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs', backup_dir=root / 'backup')
            with app.cond:
                app.load_plan()
                app.poll_log(initial=True)
                app.attach_run()
            if not app.catalog or 'spell_damage' not in ((app.catalog.get('stats') or {}).get('stats') or {}):
                self.skipTest('каталог данных игры не собран')
            # отклонение урона — в таблице у любого плана: выживаемость героя меряют и им
            fill = {'base_deflection_rating_of_evasion_rating': '', 'chaos_damage': '', 'spell_damage': '', 'spell_skill_gem_level': '+'}
            self.assertEqual(app.plan.get('statFill'), fill)
            # «Крафт» получает тот же список: по нему ряды окна сравнения на «Верстаке» ставят значение на место «#»
            self.assertEqual(app.craft_view('ru')['statFill'], fill)
            for lang, want, gems in (('ru', 'от 10% увеличение урона от чар', 'от +1 к уровню всех камней умений чар'),
                                     ('en', 'at least 10% increased Spell Damage', 'at least +1 to Level of all Spell Skills')):
                # как отдаёт страница (server: /api/state) — переведённым на язык страницы
                v = json.loads(json.dumps(i18n.render(app.view(lang), lang, app.names(lang), plain=True), ensure_ascii=False, default=str))
                self.assertEqual(v['statFill'], fill)
                titles = {g['id']: g.get('fullTitle') for g in self.goals(v)}
                self.assertEqual(titles.get('spell-10'), want, lang)
                self.assertEqual(titles.get('gems-1'), gems, lang)       # знак строки — и у заголовка без «+»
                if lang == 'ru':
                    # своей подписи у цели по стату нет (решение автора программы 2026-12-19): подпись из файла программа
                    # не читает — цель названа строкой игры, как и без подписи
                    self.assertEqual(titles.get('chaos-mine'), 'от 5% увеличение урона хаосом')

    def goals(self, view):
        out = []

        def walk(x):
            if isinstance(x, dict):
                if 'fullTitle' in x and 'id' in x:
                    out.append(x)
                for v in x.values():
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk(view)
        return out


@unittest.skipUnless((REAL / 'current.txt').is_file(), 'каталог данных игры не собран')
class NotCountedTest(unittest.TestCase):
    """«не в счёт» под окном F2: стат, что зовётся строкой игры, — самой строкой предмета, число в ней на своём месте, и справа его нет;
    на обоих предметах — одной строкой «8 → 12%», справа разница."""
    MANA, CHAOS, MORE = '%s%% повышение скорости регенерации маны', '%s%% увеличение урона хаосом', 'На %s%% больше урона от чар'
    GEMS, HIT, LUCKY = '+%s к уровню всех камней умений чар', 'Добавляет от %s до %s физического урона к атакам', 'Физический урон от ударов удачлив'
    PROPS = ('mana_regeneration_rate', 'chaos_damage', 'spell_skill_gem_level', 'physical_damage_is_lucky', 'foci_mod_all_spell_damage_final',
             'attack_minimum_added_physical_damage_attack_maximum_added_physical_damage', 'base_resist_all_elements')

    def setUp(self):
        import server
        import test_server
        self.ts, tmp = test_server, tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / 'Client.txt').write_text(test_server.LOG, encoding='utf-8')
        # свойства ищет оружие, у кольца их в списке нет
        stage = {'id': 'start', 'name': 'Старт', 'stats': ['res_fire'], 'slotStats': {'weapon': {'order': [], 'sum': list(self.PROPS), 'tie': []}}}
        plan = dict(test_server.PLAN, slots=test_server.PLAN['slots'] + [{'id': 'ring', 'name': 'Кольцо', 'classes': ['Ring'], 'gear': 'Ring'}],
                    stages=[stage])
        (root / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        self.app, self.at = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs'), 0.0
        with self.app.cond:
            self.app.load_plan()
            self.app.poll_log(initial=True)
            self.app.attach_run()

    def ring(self, *lines):
        return self.ts.ring_item('Кольцо', *(('Префикс "Проба" (Уровень: 1)', x) for x in lines))

    def offs(self, worn, found, lang='ru'):
        """Строки под окном, когда надето кольцо со строками worn, а найдено — с found: [(слова, число справа)]."""
        for k, lines in enumerate((worn, found)):
            self.at += 10.0
            self.assertTrue(self.app.take_copy(self.ring(*lines).replace('Кольцо\n', 'Находка\n' if k else 'Кольцо\n'), ts=self.at))
            if not k:
                self.assertTrue(self.app.wear({'row': 'slot:ring:'}))
        row = json.loads(self.app.view_json(lang))['copy']['rows'][0]
        return [(o['text'], '%+g%s' % (o['diff'], o['unit']) if o['kind'] == 'stat' else '') for o in row['answer']['offs']]

    def test_the_number_of_the_item(self):
        """Строка только на найденном — «не в счёт», только на надетом — «уйдёт»: число в самой строке, справа его нет."""
        plain = '+5(5-10) к меткости'
        for line, said in ((self.MANA % '12(10-13)', self.MANA % 12), (self.GEMS % 1, self.GEMS % 1), (self.HIT % ('2(1-3)', '5(4-6)'), self.HIT % (2, 5)),
                           (self.LUCKY, self.LUCKY), (self.MORE % '30(27-31)', self.MORE % 30)):
            self.assertEqual(self.offs((plain,), (plain, line)), [('не в счёт: ' + said, '')], line)
            self.assertEqual(self.offs((plain, line), (plain,)), [('уйдёт: ' + said, '')], line)

    def test_on_both_items(self):
        """Строка на обоих — одна, с обоими числами, справа разница; знак у чисел — как в строке игры. Двух чисел в строке («от # до #»)
        так не записать — строками обоих предметов."""
        self.assertEqual(self.offs((self.MANA % 8,), (self.MANA % 12,)), [('не в счёт: ' + self.MANA % '8 → 12', '+4%')])
        self.assertEqual(self.offs((self.CHAOS % 12,), (self.CHAOS % 7,)), [('не в счёт: ' + self.CHAOS % '12 → 7', '-5%')])
        self.assertEqual(self.offs((self.MORE % 20,), (self.MORE % 30,)), [('не в счёт: ' + self.MORE % '20 → 30', '+10%')])
        self.assertEqual(self.offs((self.GEMS % 1,), (self.GEMS % 3,)), [('не в счёт: +1 → +3 к уровню всех камней умений чар', '+2')])
        self.assertEqual(self.offs((self.HIT % (1, 4),), (self.HIT % (2, 5),)),
                         [('не в счёт: ' + self.HIT % (2, 5), ''), ('уйдёт: ' + self.HIT % (1, 4), '')])
        self.assertEqual(self.offs((self.MANA % 12,), (self.MANA % 12,)), [])

    def test_a_line_another_stat_counts(self):
        """Свойство «#% к сопротивлению всем стихиям» ищет оружие, а на кольце ту же строку считают сами сопротивления: этап просит одно
        огню, оно в строках о герое. Второй раз, самой собой, она под окном не стоит."""
        got = self.offs(('+5 к меткости',), ('+5 к меткости', '+12% к сопротивлению всем стихиям'))
        self.assertEqual([x for x in got if 'стихиям' in x[0]], [])

    def test_a_higher_cap(self):
        """«+3% к максимальному сопротивлению холоду» — прибавка к пределу, до которого герою далеко: строка предмета целиком, а не
        «сопротивление холоду, +3%», и раз — хоть она и о трёх пределах. Сопротивление огню этап просит, и предел — в его строке."""
        plain, cold, all3 = '+5 к меткости', '+%d%% к максимальному сопротивлению холоду', '+%d%% к максимуму всех сопротивлений'
        self.assertEqual(self.offs((plain,), (plain, cold % 3)), [('не в счёт: ' + cold % 3, '')])
        self.assertEqual(self.offs((cold % 1,), (cold % 3,)), [('не в счёт: ' + cold % 3, ''), ('уйдёт: ' + cold % 1, '')])
        self.assertEqual(self.offs((cold % 3,), (cold % 3,)), [])
        self.assertEqual(self.offs((plain,), (plain, all3 % 1)), [])

    def test_every_language_of_the_page(self):
        """Места числа «#» нет ни на одном языке страницы."""
        for lang in (x['code'] for x in i18n.languages()):
            got = self.offs((self.CHAOS % 9, self.MANA % 8), (self.GEMS % 1, self.MANA % 12), lang)
            self.assertEqual((len(got), [x for x in got if '#' in x[0]], [n for _t, n in got if n]), (3, [], ['+4%']), lang)


if __name__ == '__main__':
    unittest.main()
