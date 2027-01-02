# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Имена камней игры: окно F2, плитки и редактор зовут камень так, как его зовёт клиент игры на языке страницы, — именем самого
камня, а не другой вещи с тем же английским словом, — и ни одно слово не стоит дважды («Crater (Crater)»). План, записанный
прежней программой с таким названием, узнаётся по-прежнему и показывается с нынешним, а его файл от этого не переписывается.
Запуск: python -m unittest planner.test_gemnames"""
import copy
import itertools
import json
import os
import pickle
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import buildplan  # noqa: E402
import core  # noqa: E402
import craftplan  # noqa: E402
import gamedata  # noqa: E402
import i18n  # noqa: E402
import invest  # noqa: E402
import itemcopy  # noqa: E402
import itemtext  # noqa: E402
import planlib  # noqa: E402
import slotwear  # noqa: E402
import test_invest  # noqa: E402

CAT = gamedata.load(Path(HERE).parent / 'catalog' / 'data')
LANGS = [x['code'] for x in i18n.languages()]
FIXED = {'Accelerated Growth': 'Ускоренный рост', 'Bone Shrapnel': 'Костяная шрапнель', 'Crater': 'Кратер',
         'Elemental Discharge': 'Разряд стихий', 'Ice Fragments': 'Куски льда', 'Parry': 'Парирование'}
TWICE = re.compile(r'(.+?) \(\1\)')


def doubles(x):
    """Строки внутри x, где название стоит дважды: «Crater (Crater)» — целиком или частью строки после «: », « → », « · »."""
    if isinstance(x, dict):
        return [d for v in x.values() for d in doubles(v)]
    if isinstance(x, (list, tuple)):
        return [d for v in x for d in doubles(v)]
    return [p for p in re.split(r': | → | · |\n', x) if TWICE.fullmatch(p.strip(' +'))] if isinstance(x, str) else []


def names_of(lang):
    return i18n.Names(lang, CAT, None, gamedata.names_pack(CAT, lang))


def gems(lang):
    return CAT['lang'][lang]['gems']


@unittest.skipUnless(CAT and CAT.get('gems') and CAT.get('lang'), 'каталог данных игры не собран')
class RealNames(unittest.TestCase):
    """Имена на каталоге данных игры, который стоит у программы."""

    def test_the_russian_names_the_catalogue_had_lost(self):
        self.assertEqual({en: gems('ru')[en] for en in FIXED}, FIXED)

    def test_f2_calls_a_gem_by_its_own_name(self):
        """Имя в ответе F2 (craftplan.Game.name) — имя камня в слое языка: в общей таблице названий под его словом бывает
        другая вещь. До 23.12.2026 «Тлен» звался «Разложение (Decay)» — это узел дерева."""
        want = {'ru': 'Тлен (Decay)', 'en': 'Decay', 'de': 'Verfall (Decay)', 'th': 'Decay', 'tr': 'Çürüme (Decay)'}
        self.assertEqual({lang: craftplan.Game(CAT, lang).name('Decay') for lang in want}, want)
        for lang in LANGS:
            game, own = craftplan.Game(CAT, lang), gems(lang)
            self.assertEqual({en: game.name(en) for en, local in own.items()
                              if en not in (CAT['lang'][lang].get('bases') or {}) and game.name(en) != i18n.game_name(local, en, lang)}, {}, lang)

    def test_what_f2_reads_is_never_a_gem_s_word(self):
        """Имена ресурсов F2 (сферы, руны, знамения, сущности…) от камней не зависят: общих английских слов у них нет."""
        self.assertEqual(set(invest._known(CAT)) & set(gems('en')), set())

    def test_a_skill_nobody_cuts(self):
        """Умение, камня которого не огранивают, остаётся английским, только когда игрок видит его сам (от восхождения, от предмета), а слово
        занято узлом дерева или второй записью. Иначе слово — у другой вещи, и зовётся она по-прежнему."""
        fr = names_of('fr')
        self.assertEqual([fr.of(s) for s in ('Силовые линии (Leylines)', 'Злость (Malice)')], ['Lignes telluriques (Leylines)', 'Malice'])
        self.assertEqual(fr.of('Кровавое жертвоприношение (Blood Sacrifice)'), 'Sacrifice de sang (Blood Sacrifice)')

    def test_a_tile_calls_every_gem_as_f2_does(self):
        """Название камня из плана на странице каждого языка — то же, что в ответе F2: и у камня, который огранивают, и у любого
        камня поддержки, какой предлагает редактор."""
        known = gamedata.fact_index(CAT)['gems']
        titles = [r['name'] for r in buildplan.gem_choices(CAT)['supports']] + [
            r['name'] for r in buildplan.gem_choices(CAT)['skills'] if known[gamedata.english(r['name'])]['level']]
        self.assertGreater(len(titles), 900)
        for lang in LANGS:
            if lang == i18n.SOURCE:
                continue
            shown, game = names_of(lang), craftplan.Game(CAT, lang)
            self.assertEqual({t: shown.of(t) for t in titles if shown.of(t) != game.name(gamedata.english(t))}, {}, lang)

    def test_a_gem_the_client_left_in_english(self):
        """Тайский клиент камень «Decay» не перевёл, а узел дерева с тем же словом перевёл: камень — английским, узел — его именем.
        Чем название было, говорит русская половина пары."""
        th = names_of('th')
        self.assertEqual((th.of('Тлен (Decay)'), th.of('Разложение (Decay)')), ('Decay', 'เสื่อมสลาย (Decay)'))
        self.assertEqual(th.of('Тлен (Decay): 2 → Инфекция (Contagion)'), 'Decay: 2 → %s (Contagion)' % gems('th')['Contagion'])
        self.assertEqual((th.of('Тлен'), th.of('Инфекция')), ('Decay', gems('th')['Contagion']))         # и без английской половины
        # редактору — тем же правилом: слово камня остаётся английским, у узла ключ — вся пара
        got = th.game_names({'a': 'Тлен (Decay)', 'b': 'Разложение (Decay)', 'c': 'Инфекция (Contagion)'})
        self.assertEqual(got, {'Разложение (Decay)': 'เสื่อมสลาย', 'Contagion': gems('th')['Contagion']})
        # клиент перевёл всё — такого различия нет
        self.assertEqual(names_of('de').kept, {})

    def test_a_name_the_russian_client_left_in_english(self):
        """В плане такое название — одно английское, без пары, а на других языках имя у него бывает своё."""
        shown = {lang: [names_of(lang).of(x) for x in ('Fervent Cry', 'Rapid Reposition', 'Conscripted Instrument')]
                 for lang in ('en', 'de', 'fr', 'tr', 'th')}
        self.assertEqual(shown, {
            'en': ['Fervent Cry', 'Rapid Reposition', 'Conscripted Instrument'],
            'de': ['Inbrünstiger Schrei (Fervent Cry)', 'Rasche Neupositionierung (Rapid Reposition)', 'Eingezogenes Instrument (Conscripted Instrument)'],
            'fr': ['Cri fervent (Fervent Cry)', 'Repositionnement rapide (Rapid Reposition)', 'Instrument conscrit (Conscripted Instrument)'],
            'tr': ['Şevkli Nara (Fervent Cry)', 'Hızlı Konumlanma (Rapid Reposition)', 'Devşirme Alet (Conscripted Instrument)'],
            'th': ['คำรามเร่าร้อน (Fervent Cry)', 'เปลี่ยนตำแหน่งฉับไว (Rapid Reposition)', 'Conscripted Instrument']})
        self.assertEqual(names_of('de').of('Инфекция (Contagion): Rapid Reposition → Кратер (Crater)'),
                         'Verseuchung (Contagion): Rasche Neupositionierung (Rapid Reposition) → Krater (Crater)')
        # переводится только название целиком, а не его слово внутри чужой строки
        self.assertEqual(names_of('de').of('Fervent Cry Damage'), 'Fervent Cry Damage')
        self.assertEqual([en for lang in LANGS for en in names_of(lang).bare if '[' in en], [])          # служебных записей игры здесь нет

    def test_the_english_half_stays_english(self):
        """Рядом с названием страница пишет его английскую половину (en, baseEn): она — для глаз и поиска, а не название."""
        got = i18n.render({'base': 'Conscripted Instrument', 'baseEn': 'Conscripted Instrument', 'rows': [{'name': 'Fervent Cry', 'en': 'Fervent Cry'}]},
                          'de', names_of('de'), plain=True)
        self.assertEqual(got, {'base': 'Eingezogenes Instrument (Conscripted Instrument)', 'baseEn': 'Conscripted Instrument',
                               'rows': [{'name': 'Inbrünstiger Schrei (Fervent Cry)', 'en': 'Fervent Cry'}]})

    def test_a_title_of_the_previous_program(self):
        """«Crater (Crater)» в чужом плане — то же название: на странице — имя из игры, одним словом или парой."""
        self.assertEqual({lang: names_of(lang).of('Crater (Crater)') for lang in ('en', 'de', 'th')},
                         {'en': 'Crater', 'de': 'Krater (Crater)', 'th': 'Crater'})
        self.assertEqual(names_of('de').of('Fervent Cry (Fervent Cry)'), 'Inbrünstiger Schrei (Fervent Cry)')

    def test_a_skill_and_a_node_whose_word_belongs_to_a_support(self):
        """«Unleash» по-тайски: камень поддержки клиент не перевёл, а умение посоха перевёл. Название, о котором программа знает, что это
        (i18n.Thing), — именем умения или узла; без пометки слово принадлежит камню."""
        title = 'Высвобождение (Unleash)'
        skill, node = i18n.Thing(title, 'skill'), i18n.Thing('Проводник (Conduit)', 'node')
        show = lambda x, lang: i18n.to(x, lang, names_of(lang))         # noqa: E731
        self.assertEqual({lang: (show(skill, lang), show(title, lang)) for lang in ('ru', 'en', 'de', 'th')},
                         {'ru': (title, title), 'en': ('Unleash', 'Unleash'), 'de': ('Entfesseln (Unleash)',) * 2, 'th': ('ปลดปล่อย (Unleash)', 'Unleash')})
        self.assertEqual((show(node, 'fr'), show('Проводник (Conduit)', 'fr')), ('Conducteur de Charges (Conduit)', 'Conduit'))
        # внутри фразы программы и в ответе страницы — тоже; копия и запись помнят, что это; без названий языка — как записано
        self.assertEqual(show(i18n.tr('вставить «%s»') % skill, 'th').count('ปลดปล่อย (Unleash)'), 1)
        self.assertEqual(i18n.render({'title': skill, 'rows': [skill, title]}, 'th', names_of('th'), plain=True),
                         {'title': 'ปลดปล่อย (Unleash)', 'rows': ['ปลดปล่อย (Unleash)', 'Unleash']})
        for got in (copy.deepcopy(skill), pickle.loads(pickle.dumps(skill))):
            self.assertEqual((got, type(got), got.kind), (title, i18n.Thing, 'skill'))
        self.assertEqual(i18n.to(skill, 'th'), title)

    def test_a_skill_and_a_unique_item_of_one_word(self):
        """«Requiem» — уникальный предмет и умение другого предмета, которое на нём написано «Сочинение реквиема». Умение зовётся своим именем
        там, где известно, что это умение, а предмет — как звался; камень, который огранивают («Briarpatch»), у предмета слова не берёт."""
        skill = gamedata.skill_title(CAT, 'Requiem')
        self.assertEqual((skill, gamedata.unique_title(CAT, 'Requiem')), ('Сочинение реквиема (Requiem)', 'Реквием (Requiem)'))
        show = lambda title, kind, lang: i18n.to(i18n.Thing(title, kind) if kind else title, lang, names_of(lang))        # noqa: E731
        self.assertEqual({lang: (show(skill, 'skill', lang), show('Реквием (Requiem)', None, lang)) for lang in ('ru', 'en', 'de', 'es')},
                         {'ru': (skill, 'Реквием (Requiem)'), 'en': ('Requiem', 'Requiem'), 'de': ('Requiem komponieren (Requiem)', 'Requiem'),
                          'es': ('Componer réquiem (Requiem)', 'Réquiem (Requiem)')})
        # по-русски своё имя с 1.0.1 только у умения, которое пускает поддержка «Разряд стихий»
        self.assertEqual((names_of('ru').skills, 'Briarpatch' in names_of('pt').skills), ({'Elemental Discharge': 'Стихийный разряд'}, False))

    def test_one_word_is_remembered_for_each_of_its_things(self):
        """Показанное помнится, и одно слово — умением, узлом и без пометки — остаётся тремя ответами, кого бы ни спросили первым."""
        for lang, title, own, kind in (('th', 'Высвобождение (Unleash)', 'ปลดปล่อย (Unleash)', 'skill'),
                                       ('fr', 'Проводник (Conduit)', 'Conducteur de Charges (Conduit)', 'node')):
            shown, other = names_of(lang), {'skill': 'node', 'node': 'skill'}[kind]
            plain = shown.of(title)
            self.assertNotIn(plain, (own, title), lang)
            for order in itertools.permutations((kind, None, kind)):
                shown.cache.clear()
                got = [i18n.to(i18n.Thing(title, k) if k else title, lang, shown) for k in order]
                self.assertEqual(got, [own if k else plain for k in order], (lang, order))
            if kind == 'node':
                self.assertEqual(i18n.to(i18n.Thing(title, other), lang, shown), plain)

    def test_two_names_in_one_title(self):
        """«Охват (Overreach) или Перевес (Leverage)»: второе имя начинается после знака или союза между ними, и каждое — своё: сам по себе
        и вдвоём узел или умение зовётся одинаково. Знак остаётся на месте, союз — слово программы на языке страницы."""
        for (one, two), sign in itertools.product((('Охват (Overreach)', 'Перевес (Leverage)'), ('Кратер (Crater)', 'Инфекция (Contagion)'),
                                                   ('Призрак: Заряженный подвижник (Spectre: Powered Zealot)', 'Кратер (Crater)')),
                                                  (' / ', ' + ', ' или ', ' и ', ' вместо ', ', ')):
            for lang, kind in itertools.product(LANGS, ('node', 'skill', None)):
                shown = names_of(lang)
                show = lambda s: i18n.to(i18n.Thing(s, kind) if kind else s, lang, shown)          # noqa: E731,B023
                word = ' %s ' % shown.texts[sign.strip()] if i18n.CYR.search(sign) and lang != i18n.SOURCE else sign
                tight = (lambda s: s.replace(' ', '')) if lang in ('ja', 'th') else str       # союз там пишут без пробелов
                self.assertEqual(tight(show(one + sign + two)), tight(show(one) + word + show(two)), (lang, kind, sign))
        self.assertEqual(i18n.to(i18n.Thing('Проводник (Conduit), Охват (Overreach)', 'node'), 'fr', names_of('fr')),
                         'Conducteur de Charges (Conduit), Atteinte (Overreach)')

    def test_a_line_of_parts_does_not_look_at_the_disk(self):
        """Строка из частей (i18n.join) файла языка не спрашивает: на странице таких сотни, а i18n.table каждый раз смотрит на диск, не
        сменился ли файл, — ответ «Игры» на другом языке от этого шёл бы дольше."""
        shown = names_of('th')
        line = i18n.join(' → ', ['Тлен (Decay)', i18n.Thing('Высвобождение (Unleash)', 'skill')])
        with mock.patch.object(i18n, 'table', side_effect=AssertionError('файл языка спрошен')):
            self.assertEqual(i18n.to(line, 'th', shown), 'Decay → ปลดปล่อย (Unleash)')

    def test_the_mark_changes_nothing_else(self):
        """Пометка «умение» меняет только слова, занятые камнями поддержки: остальные умения зовутся на каждом языке, как и без неё."""
        titles = {en: gamedata.skill_title(CAT, en) for en in gamedata.fact_index(CAT)['gems']}
        for lang in LANGS:
            if lang == i18n.SOURCE:             # русская страница показывает название плана как есть (i18n.to)
                continue
            shown = names_of(lang)
            other = {en for en, t in titles.items() if shown.thing(i18n.Thing(t, 'skill')) != shown.of(t)}
            # и слово, которое в плане стоит за уникальным предметом с тем же русским именем: «Праздные руки (Idle Hands)»
            shared = {en for ru, en in shown.twins if titles.get(en) == '%s (%s)' % (ru, en)}
            self.assertEqual(other, set(shown.skills) | shared, lang)
            self.assertLessEqual(other, {g['name'] for g in CAT['gems'].values() if g.get('type') == 'support'} | set(CAT['uniques']), lang)
        self.assertIn('Unleash', names_of('th').skills)

    def test_a_name_before_a_pair_in_a_list(self):
        """Перечень через запятую: название без пары стоит само и к паре за ним не относится. Запятая внутри названия — часть названия."""
        self.assertEqual({lang: names_of(lang).of('Conscripted Instrument, Кратер (Crater), Fervent Cry') for lang in ('en', 'de', 'th')},
                         {'en': 'Conscripted Instrument, Crater, Fervent Cry', 'th': 'Conscripted Instrument, Crater, คำรามเร่าร้อน (Fervent Cry)',
                          'de': 'Eingezogenes Instrument (Conscripted Instrument), Krater (Crater), Inbrünstiger Schrei (Fervent Cry)'})
        de, en = names_of('de'), 'Kelari, the Tainted Sands'
        # рядом со словом без пары — тоже, и сразу: второй показ того же ничего не меняет
        for s in ('любой, Rapid Reposition', 'Rapid Reposition, Кратер (Crater), Fervent Cry', 'Fervent Cry (Fervent Cry)', 'Bolstered Bulwark: 5 ур.'):
            self.assertEqual(de.of(de.of(s)), de.of(s))
        self.assertEqual(de.of('любой, Rapid Reposition'), 'beliebig, Rasche Neupositionierung (Rapid Reposition)')
        self.assertEqual(de.of('Bolstered Bulwark,  Кратер (Crater)'), 'Verstärktes Bollwerk (Bolstered Bulwark),  Krater (Crater)') # и с лишним пробелом
        self.assertEqual({de.of(x) for x in ('%s (%s)' % (gems('ru')[en], en), '%s (%s)' % (en, en))}, {'%s (%s)' % (gems('de')[en], en)})

    def test_the_program_names_the_picture(self):
        """Файл картинки камня называет программа по данным игры: и у названия без английской половины, и со словами автора после него.
        Названию, которого игра не знает, она его не называет, и записанное в чужом плане не берёт."""
        def pics(kind, *titles, **kw):
            goals = [dict({'id': 'g%d' % n, 'kind': kind, 'title': t}, **kw) for n, t in enumerate(titles)]
            return [g.get('gemIcon') for g in gamedata.with_facts(CAT, {'goals': goals})['goals']]
        self.assertEqual(pics('skill', 'Инфекция (Contagion)', 'Moonbeams', 'Инфекция (Contagion): 5 ур.', 'Contagion', 'Кратер (Crater)'),
                         ['skill-contagion', 'skill-moonbeams', 'skill-contagion', 'skill-contagion', 'skill-crater'])
        self.assertEqual(pics('support', 'Кратер (Crater)', "Greatwolf's Bane", 'Увеличенная область II (Magnified Area II)', 'Кратер (Crater) — для боссов'),
                         ['sup-crater', 'sup-greatwolf-s-bane', 'sup-magnified-area', 'sup-crater'])
        self.assertEqual(pics('skill', 'Contagion for bosses', 'Инфекция', 'Моё (Mine)', '', gemIcon='skill-crater') +
                         pics('support', 'Цепь I', 'Моё умение', gemIcon='sup-crater') + pics('boss', 'Кратер (Crater)'), [None] * 7)
        # камень с монстром внутри — картинкой заготовки игры: у «Чумной жнейки» автора её не было, и место картинки мигало (30.12.2026)
        self.assertEqual(pics('skill', 'Компаньон: Чумная жнейка (Companion: Plague Harvester)', 'Companion: Mighty Silverfist', 'Companion: ',
                              'Призрак: Заряженный подвижник (Spectre: Powered Zealot)', 'Plague Harvester'),
                         ['skill-companion-0', 'skill-companion-0', None, 'skill-spectre-0', None])
        zealot = {'id': 'g', 'kind': 'skill', 'title': 'Призрак: Заряженный подвижник (Spectre: Powered Zealot)'}
        self.assertEqual([gamedata.with_facts(CAT, {'goals': [dict(zealot)]}, have)['goals'][0]['gemIcon']
                          for have in ((), {'skill-spectre-powered-zealot', 'skill-spectre-0'})], ['skill-spectre-0', 'skill-spectre-powered-zealot'])
        # камень умения в гнезде мета-умения — картинкой умения
        meta = {'id': 'm', 'kind': 'skill', 'title': gamedata.skill_title(CAT, 'Blasphemy')}
        curse = {'id': 'c', 'kind': 'support', 'for': 'm', 'title': gamedata.skill_title(CAT, 'Temporal Chains')}
        self.assertEqual([g['gemIcon'] for g in gamedata.with_facts(CAT, {'goals': [meta, curse]})['goals']], ['skill-blasphemy', 'skill-temporal-chains'])
        files = {p.stem for p in (Path(HERE) / 'static' / 'icons').glob('*')}         # картинки лежат не в каждой копии
        for kind, rows in (('skill', 'skills'), ('support', 'supports')) if files else ():
            got = dict(zip([r['name'] for r in buildplan.gem_choices(CAT)[rows]], pics(kind, *[r['name'] for r in buildplan.gem_choices(CAT)[rows]])))
            self.assertEqual({t: f for t, f in got.items() if f not in files and not ('{0}' in t or f is None)}, {})
            self.assertGreater(sum(f in files for f in got.values()), 600)

    def test_no_word_twice_in_the_lists_of_the_editor(self):
        rows = {'gems': buildplan.gem_choices(CAT), 'facts': [{k: f.get(k) for k in ('bases', 'uniques')} for f in buildplan.gem_facts(CAT).values()],
                'uniques': buildplan.class_uniques(CAT), 'bases': buildplan.class_bases(CAT)}
        self.assertEqual({k: doubles(v)[:5] for k, v in rows.items()}, {k: [] for k in rows})
        found = {r['name'] for part in rows['gems'].values() for r in part}
        self.assertLessEqual({'%s (%s)' % (ru, en) for en, ru in FIXED.items()} | {'Fervent Cry', "Проклятие Великого волка (Greatwolf's Bane)"}, found)
        self.assertIn('Conscripted Instrument', {r['name'] for r in rows['bases']['Crossbow']})

    def test_one_writer_of_a_pair(self):
        self.assertEqual([gamedata.pair(*x) for x in (('Кратер', 'Crater'), ('Crater', 'Crater'), (None, 'Crater'), ('', 'Crater'))],
                         ['Кратер (Crater)', 'Crater', 'Crater', 'Crater'])
        self.assertEqual((gamedata.skill_title(CAT, 'Fervent Cry'), gamedata.base_title(CAT, 'Conscripted Instrument')),
                         ('Fervent Cry', 'Conscripted Instrument'))


@unittest.skipUnless(CAT and CAT.get('gems') and CAT.get('lang'), 'каталог данных игры не собран')
class ReadingTest(unittest.TestCase):
    """Копия предмета на языке клиента: чьё имя стоит в строке «Дарует умение» и на какой базе предмет."""

    @classmethod
    def setUpClass(cls):
        itemcopy.use_catalog(CAT)           # подписи копии на всех языках клиента: программа ставит их при запуске

    @classmethod
    def tearDownClass(cls):
        itemcopy.use_catalog(None)          # прочим проверкам — встроенные подписи

    def grant(self, lang, said, cat=CAT):
        client = itemtext.Client(cat, lang)
        line = '%s: %s 11' % (client.name('Grants Skill'), said)
        return [g['skill'] for _n, g in gamedata.grant_lines(cat, {'lang': lang, 'plain': [{'text': line}]})]

    def test_every_name_the_client_may_write(self):
        """Умение узнаётся и по имени камня, и по имени другой записи с тем же английским словом: своё умение предмета клиент иногда
        зовёт иначе, чем камень (тайское «Unleash» посоха, японское «Withering Presence» у «Воли Коспри»)."""
        self.assertEqual((self.grant('th', 'ปลดปล่อย'), self.grant('ja', '衰弱の存在感'), self.grant('es', 'Arremetida desgarradora')),
                         (['Unleash'], ['Withering Presence'], ['Rending Dash']))
        self.assertEqual((self.grant('ru', 'Парирование'), self.grant('ru', 'Parry')), (['Parry'], ['Parry']))
        # как строка стоит на предмете: именем умения, а не камня; испанское имя — с неразрывным пробелом
        for lang, said, en in (('ru', 'Бессветный охотник', 'Lightless Stalker'), ('ru', 'Сочинение реквиема', 'Requiem'), ('en', 'Compose Requiem', 'Requiem'),
                               ('fr', "Chute d'ancre", 'Anchor Drop'), ('de', 'Runenhaut', 'Runic Tempering'), ('es', 'Nova\xa0enervadora', 'Enervating Nova')):
            self.assertEqual(self.grant(lang, said), [en], (lang, said))
        known = gamedata.fact_index(CAT)['gems']
        for lang in CAT['lang']:
            if lang not in LANGS:
                continue
            words = [(en, w) for en in known for w in {gems(lang).get(en)} | set((CAT['lang'][lang].get('gemsOther') or {}).get(en) or ())
                     if w and '{' not in w]
            # одно имя у двух умений бывает (так в самой игре): предмет даёт то, что игра так и назвала
            same = {}
            for en, w in words:
                same.setdefault(w.lower(), set()).add(en)
            self.assertEqual([(en, w) for en, w in words if not set(self.grant(lang, w)) & same[w.lower()]][:5], [], lang)

    def test_a_gem_s_own_name_goes_before_the_name_of_a_second_record(self):
        """Клиент зовёт вторую запись одного умения так же, как сам камень другого: строка называет этот камень."""
        said = gems('de')['Contagion']
        cat = dict(CAT, lang=dict(CAT['lang'], de=dict(CAT['lang']['de'], gemsOther={'Unleash': [said]})))
        self.assertEqual(self.grant('de', said, cat), ['Contagion'])

    def test_a_base_without_a_pair_is_the_base(self):
        """Базу, которую английской оставил и русский клиент, план пишет без пары: названа точно, а копию на любом языке цель узнаёт."""
        title = gamedata.base_title(CAT, 'Conscripted Instrument')
        exact, recs = gamedata.named_bases(CAT, title, ['Crossbow'])
        self.assertEqual((title, exact, [b['name'] for b in recs]), ('Conscripted Instrument', True, ['Conscripted Instrument']))
        base = next(b for b in CAT['bases'].values() if b['name'] == title)
        for lang in ('ru', 'en', 'de', 'ja', 'th'):
            item = itemcopy.identify(CAT, itemcopy.parse(itemtext.Client(CAT, lang).copy(base)))
            self.assertTrue(slotwear.fits({'slot': 'weapon', 'title': title}, item), lang)
            self.assertFalse(slotwear.fits({'slot': 'weapon', 'title': 'Арбалет получше'}, item), lang)


class F2Test(test_invest.HeroCase):
    """Окно F2 на скопированный неогранённый камень: чьим именем названы умение и камень поддержки."""

    def rows(self, lang, en, level, skill, *sups):
        """Строки ответа на языке lang герою, у которого стоит умение skill, а камни поддержки sups ждут гнёзд."""
        h = invest.Hero(self.desk(lang), self.app._dmg[1]['hin'])
        hold = test_invest.SkillsTest.holder(skill, 8, sups=[(None, s) for s in sups])
        w = invest.Words(invest.Invest(h, test_invest.resource(self.cat, en, level), {'holders': [hold]}))
        page = i18n.render(w.page(w.i.answer()), lang, self.app.names(lang), plain=True)
        self.assertEqual(page['verdict'], 'put', (lang, page['why']))
        return page['rows']

    def test_the_support_the_plan_waits_for(self):
        """Случай автора: план ждёт «Тлен (Decay)», окно отвечало «+ Разложение (Decay)»."""
        self.wear(self.dagger())
        level = gamedata.fact_index(self.cat)['sups']['Decay']
        ask = lambda lang, title: self.rows(lang, 'Uncut Support Gem (Level %d)' % level, level,      # noqa: E731
                                            'Удар гадюки (Viper Strike)', title)[0]['add']['name']
        self.assertEqual({lang: ask(lang, 'Тлен (Decay)') for lang in ('ru', 'en', 'de', 'th')},
                         {'ru': '+ Тлен (Decay)', 'en': '+ Decay', 'de': '+ Verfall (Decay)', 'th': '+ Decay'})

    def test_the_skill_itself(self):
        """Имя умения — тоже: французский клиент зовёт камень во множественном числе, а окно брало имя одного монстра."""
        self.wear(self.dagger())
        row = self.rows('fr', 'Uncut Skill Gem (Level 9)', 9, 'Скелет-стрелок (Skeletal Sniper)')[0]
        self.assertEqual((row['title'], row['sub'].split(' · ')[0]), ("Tireurs d'élite squelettiques", 'Skeletal Sniper'))


ROUTE = {'id': 'r', 'steps': [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'}, {'id': 'clearfell', 'zone': 'G1_2', 'name': 'Клирфелл'}]}
STAGES = [{'id': 'start', 'name': 'Кампания', 'kind': 'dex_int_armour', 'attrs': [], 'stats': {'order': [], 'sum': ['life'], 'tie': []}}]
GOALS = [{'id': 'bow', 'slot': 'weapon', 'title': 'Conscripted Instrument (Conscripted Instrument)', 'need': 'clearfell'},
         {'id': 'skill', 'kind': 'skill', 'group': 'Навыки', 'title': 'Инфекция (Contagion)', 'gemFrom': 1, 'need': 'riverbank'},
         {'id': 'sup-1', 'kind': 'support', 'group': 'Навыки', 'title': 'Crater (Crater)', 'for': 'skill', 'need': 'riverbank'},
         {'id': 'sup-2', 'kind': 'support', 'group': 'Навыки', 'title': "Greatwolf's Bane (Greatwolf's Bane)", 'for': 'skill', 'need': 'riverbank'},
         {'id': 'sup-3', 'kind': 'support', 'group': 'Навыки', 'title': 'Тлен (Decay)', 'for': 'skill', 'need': 'riverbank'},
         {'id': 'own', 'kind': 'skill', 'group': 'Навыки', 'title': 'Parry', 'need': 'riverbank'}]
NOW = {'bow': 'Conscripted Instrument', 'skill': 'Инфекция (Contagion)', 'sup-1': 'Кратер (Crater)', 'sup-2': "Проклятие Великого волка (Greatwolf's Bane)",
       'sup-3': 'Тлен (Decay)', 'own': 'Парирование (Parry)'}


@unittest.skipUnless(CAT and CAT.get('stats') and CAT.get('uniques'), 'каталог данных игры не собран')
class OldPlanTest(unittest.TestCase):
    """Билд, записанный прежней программой: камни, которых она не знала по-русски, — «Crater (Crater)», умение, пришедшее само, —
    «Parry»."""

    def setUp(self):
        import server
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        (root / 'Client.txt').write_text(test_invest.LOG, encoding='utf-8')
        (root / 'plan.json').write_text(json.dumps({'version': 2, 'route': 'route.json', 'build': 'build.json'}), encoding='utf-8')
        (root / 'route.json').write_text(json.dumps(ROUTE, ensure_ascii=False), encoding='utf-8')
        self.build = root / 'build.json'
        self.build.write_text(buildplan.render_sections(planlib.empty_build('проба', 'r'), {'stages': STAGES, 'goals': GOALS}), encoding='utf-8')
        self.before = self.build.read_bytes()
        self.root, self.server = root, server
        self.app = self.start()

    def start(self):
        app = self.server.App(self.root / 'Client.txt', self.root / 'plan.json', self.root / 'runs', backup_dir=self.root / 'backup')
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        return app

    def titles(self, goals):
        return {g['id']: g['title'] for g in goals if g['id'] in NOW}

    def test_the_plan_reads_with_the_names_of_now(self):
        self.assertIsNone(self.app.plan_error)
        self.assertEqual(self.titles(self.app.plan['goals']), NOW)
        self.assertEqual(self.titles(self.app.plan_parts()['build']['goals']), NOW)
        self.assertEqual(self.build.read_bytes(), self.before)

    def test_no_word_twice_on_any_page(self):
        for lang in LANGS:
            view, edit = json.loads(self.app.view_json(lang)), self.app.build_view(lang)
            self.assertEqual((doubles(view), doubles(edit['goals'])), ([], []), lang)
        shown = {lang: json.dumps(json.loads(self.app.view_json(lang)), ensure_ascii=False) for lang in ('ru', 'de', 'th')}
        self.assertTrue('Кратер (Crater)' in shown['ru'] and 'Krater (Crater)' in shown['de'])
        self.assertNotIn('เสื่อมสลาย', shown['th'])

    def test_the_editor_gets_both_kinds_of_names(self):
        """Редактор переводит названия сам: пары — по gameNames, а названия без пары — по bareNames."""
        view = self.app.build_view('de')
        self.assertEqual((view['gameNames']['Crater'], view['bareNames']['Rapid Reposition']), ('Krater', 'Rasche Neupositionierung (Rapid Reposition)'))
        self.assertNotIn('Decay', self.app.build_view('th')['gameNames'])
        self.assertNotIn('bareNames', self.app.build_view('ru'))

    def test_the_file_is_written_only_by_the_author(self):
        """Запись другого раздела целей не трогает; записанные автором цели уходят в файл с нынешними названиями."""
        with self.app.cond:
            self.assertEqual(self.app.save_build({'title': 'проба 2'}), (True, []))
        self.assertIn('"Crater (Crater)"', self.build.read_text(encoding='utf-8'))
        with self.app.cond:
            self.app.load_plan()
            goals = self.app.plan_parts()['build']['goals']
            ok, problems = self.app.save_build({'goals': goals})
        self.assertTrue(ok, problems)
        text = self.build.read_text(encoding='utf-8')
        self.assertIn('"Кратер (Crater)"', text)
        self.assertNotIn('Crater (Crater)', text)

    def test_a_gem_put_in_by_the_previous_program(self):
        """Камень поддержки, вставленный в умение предмета, записан в файле забега прежним названием: показан нынешним, вынут — тоже."""
        client, name = itemtext.Client(CAT, 'ru'), "Solerai's Radiance"
        base = next(b for b in CAT['bases'].values() if b['name'] == CAT['uniques'][name]['bases'][0])
        text = client.text(base, 'unique', next(k for k, v in client.pack['uniques'].items() if v == name),
                           [['%s: %s 11' % (client.name('Grants Skill'), gems('ru')['Blazing Glare'])], client.own(base)])
        app = self.app
        self.assertTrue(app.take_copy(text, ts=100.0), text)
        self.assertTrue(app.wear({'row': app.view()['copy']['rows'][0]['row']}))
        self.assertTrue(app.socket({'skill': 'Blazing Glare', 'support': 'Crater (Crater)'}))
        self.assertEqual([x['support'] for x in app.run.sockets], ['Кратер (Crater)'])
        with app.cond:
            app.run.sockets = [dict(x, support='Crater (Crater)') for x in app.run.sockets]
            app.save_run()
        app = self.start()
        skill = lambda lang: next(x for x in json.loads(app.view_json(lang))['itemSkills'] if x['skill'] == 'Blazing Glare')     # noqa: E731
        self.assertEqual((skill('ru')['title'], skill('ru')['supports']), ('Слепящий свет (Blazing Glare)', ['Кратер (Crater)']))
        # skill — код для ответа страницы: на её язык не переводится, а название — переводится
        self.assertEqual((skill('de')['skill'], skill('de')['title'], skill('de')['supports']),
                         ('Blazing Glare', 'Feuerschein (Blazing Glare)', ['Krater (Crater)']))
        self.assertTrue(app.socket({'skill': 'Blazing Glare', 'support': 'Krater (Crater)', 'on': False}))
        self.assertEqual(app.run.sockets, [])


@unittest.skipUnless(CAT and CAT.get('stats') and CAT.get('uniques'), 'каталог данных игры не собран')
class PageTest(unittest.TestCase):
    """«Игра» на другом языке: имена, которые дал не камень поддержки, — свои."""
    NODE = 'passive_keystone_conduit'

    def setUp(self):
        import server
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        goals = [{'id': 'skill', 'kind': 'skill', 'group': 'Навыки', 'title': 'Высвобождение (Unleash)', 'need': 'riverbank'},
                 {'id': 'sup', 'kind': 'support', 'group': 'Навыки', 'title': 'Высвобождение (Unleash)', 'for': 'skill', 'need': 'riverbank'},
                 {'id': 'node', 'group': 'Прочее', 'title': 'Проводник (Conduit)', 'node': self.NODE, 'need': 'clearfell'}]
        build = json.loads(buildplan.render_sections(planlib.empty_build('проба', 'r'), {'stages': [dict(STAGES[0], tree='t')], 'goals': goals}))
        build['tree'] = {'phases': [{'id': 't', 'name': 'дерево', 'nodes': [{'id': self.NODE, 'name': 'Conduit'}]}]}
        (root / 'Client.txt').write_text(test_invest.LOG.replace('Проба (Тень)', 'Fervent Cry (Волшебница)'), encoding='utf-8')
        (root / 'plan.json').write_text(json.dumps({'version': 2, 'route': 'route.json', 'build': 'build.json'}), encoding='utf-8')
        (root / 'route.json').write_text(json.dumps(ROUTE, ensure_ascii=False), encoding='utf-8')
        (root / 'build.json').write_text(json.dumps(build, ensure_ascii=False), encoding='utf-8')
        self.app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs', backup_dir=root / 'backup')
        with self.app.cond:
            self.app.load_plan()
            self.app.poll_log(initial=True)
            self.app.attach_run()
        self.assertIsNone(self.app.plan_error)

    def shown(self, lang):
        """{id цели: как она названа на странице языка lang}, имя героя."""
        view, got = json.loads(self.app.view_json(lang)), {}

        def walk(x):
            if isinstance(x, dict):
                if x.get('id') in ('skill', 'sup', 'node') and x.get('title'):
                    got.setdefault(x['id'], set()).add(x['title'])
                x = list(x.values())
            for v in x if isinstance(x, list) else ():
                walk(v)
        walk(view)
        return got, view

    def test_goals_of_one_word(self):
        """Умение, камень поддержки в нём и узел дерева — каждый своим именем."""
        self.assertEqual(self.shown('th')[0], {'skill': {'ปลดปล่อย (Unleash)'}, 'sup': {'Unleash'}, 'node': {names_of('th').of('Проводник (Conduit)')}})
        got, view = self.shown('fr')
        self.assertEqual(got['node'], {'Conducteur de Charges (Conduit)'})
        self.assertEqual([x['name'] for x in view['tree']['held']], ['Conducteur de Charges (Conduit)'])        # и в списке узлов, которые ждут
        self.assertEqual(self.shown('ru')[0], {'skill': {'Высвобождение (Unleash)'}, 'sup': {'Высвобождение (Unleash)'}, 'node': {'Проводник (Conduit)'}})

    def test_the_journal_and_the_line_of_a_support(self):
        """Журнал забега и строка «камень → умение» зовут умение и узел так же, как карточка цели, — и когда камень сняли."""
        with self.app.cond:
            self.assertEqual([self.app.mark(g, 2) for g in ('node', 'sup', 'skill')], [True] * 3)
        said = {}
        for lang in ('ru', 'fr', 'th'):
            got, view = self.shown(lang)
            said[lang] = [h['text'].split(' — ')[0] for h in view['history'] if h['kind'] == 'mark']
            line = next(x['fullTitle'] for x in self.goals(view) if x['id'] == 'sup')
            self.assertEqual(line, {'ru': 'Высвобождение (Unleash) → Высвобождение (Unleash)', 'fr': 'Déchaînement (Unleash) → Déchaînement (Unleash)',
                                    'th': 'Unleash → ปลดปล่อย (Unleash)'}[lang])
        self.assertEqual({k: sorted(v) for k, v in said.items()}, {
            'ru': ['Высвобождение (Unleash)', 'Высвобождение (Unleash): Высвобождение (Unleash)', 'Проводник (Conduit)'],
            'fr': ['Conducteur de Charges (Conduit)', 'Déchaînement (Unleash)', 'Déchaînement (Unleash): Déchaînement (Unleash)'],
            'th': ['ปลดปล่อย (Unleash)', 'ปลดปล่อย (Unleash): Unleash', names_of('th').of('Проводник (Conduit)')]})
        run = core.Run('r', 100)
        run.events, run.off = [{'type': 'zone', 'ts': 100, 'code': 'G1_1', 'level': 1, 'name': 'G1_1', 'seed': 1}], {'skill': 200, 'sup': 300}
        texts = [h['text'] for h in i18n.render(core.derive(self.app.plan, run, 1000)['history'], 'th', names_of('th'), plain=True) if h['ts'] in (200, 300)]
        self.assertEqual([t.split(' — ')[0].split(' ถูก')[0] for t in sorted(texts, key=len)], ['ปลดปล่อย (Unleash)', 'ปลดปล่อย (Unleash): Unleash'])

    def goals(self, x):
        """Цели внутри ответа страницы, у которых есть полное название."""
        if isinstance(x, dict):
            return ([x] if x.get('fullTitle') and x.get('id') else []) + [g for v in x.values() for g in self.goals(v)]
        return [g for v in x for g in self.goals(v)] if isinstance(x, list) else []

    def test_the_picture_goes_to_the_page(self):
        """Плитка умения и гнездо получают имя файла картинки на любом языке, а чужого имени из плана страница не увидит."""
        def files(view):
            tile = {g['id']: g.get('gemIcon') for g in self.goals(view) if g['id'] in ('skill', 'sup')}
            rungs = [x['gemIcon'] for r in view['holders'] for part in r.get('parts') or () for x in part.get('rungs') or () if x['id'] == 'sup']
            return tile, rungs
        for lang in ('ru', 'en', 'fr', 'th'):
            self.assertEqual(files(self.shown(lang)[1]), ({'skill': 'skill-unleash', 'sup': 'sup-unleash'}, ['sup-unleash']), lang)
        with self.app.cond:
            self.app.plan['goals'] = [dict(g, gemIcon='../x') for g in self.app.plan['goals']]
        self.assertEqual(files(self.shown('en')[1]), ({'skill': None, 'sup': None}, [None]))

    def test_a_skill_of_the_worn_staff(self):
        base = next(b for b in CAT['bases'].values() if b['name'] == 'Roaring Staff')
        self.assertTrue(self.app.take_copy(itemtext.Client(CAT, 'ru').copy(base), ts=100.0))
        self.assertTrue(self.app.wear({'row': self.app.view()['copy']['rows'][0]['row']}))
        title = lambda lang: [x['title'] for x in json.loads(self.app.view_json(lang))['itemSkills'] if x['skill'] == 'Unleash']     # noqa: E731
        with self.app.cond:                                 # умение посоха, которого в плане нет
            self.app.plan['goals'] = [g for g in self.app.plan['goals'] if g['id'] == 'node']
        self.assertEqual({lang: title(lang) for lang in ('ru', 'de', 'th')},
                         {'ru': ['Высвобождение (Unleash)'], 'de': ['Entfesseln (Unleash)'], 'th': ['ปลดปล่อย (Unleash)']})

    def test_a_skill_of_a_taken_node(self):
        """Умение взятого узла восхождения, которого нет в плане, — тоже умение."""
        run = core.Run('r', 100)
        run.events = [{'type': 'zone', 'ts': 100, 'code': 'G1_1', 'level': 1, 'name': 'G1_1', 'seed': 1},
                      {'type': 'passive', 'op': 'take', 'id': 'AscendancyProbe1', 'ts': 260}]
        plan = dict(self.app.plan, goals=[], ascGrants={'AscendancyProbe1': {'skill': 'Unleash', 'title': 'Высвобождение (Unleash)', 'node': 'узел'}})
        rows = i18n.render(core.derive(plan, run, 1000)['itemSkills'], 'th', names_of('th'), plain=True)
        self.assertEqual([(x['skill'], x['title']) for x in rows], [('Unleash', 'ปลดปล่อย (Unleash)')])

    def test_a_hero_is_called_as_the_player_called_them(self):
        """Имя героя — слово игрока, даже когда так же зовётся камень, которого не перевёл русский клиент («Fervent Cry»)."""
        self.assertIn('Fervent Cry', names_of('de').bare)
        for lang in LANGS:
            view = self.shown(lang)[1]
            self.assertEqual((view['hero']['name'], [r['name'] for r in view['runs']]), ('Fervent Cry', ['Fervent Cry']), lang)
        app = self.app
        app.plans_dir, app.library, app.plan_of = Path(HERE), lambda: [{'id': 'a'}, {'id': 'b'}], lambda *_a: 'a'
        ok, why = app.remove_plan('a')                      # план занят: отказ называет героя
        self.assertFalse(ok)
        self.assertTrue(': Fervent Cry — ' in i18n.to(why[0], 'de', names_of('de')), why)


class TitleNowTest(unittest.TestCase):
    """Правило без каталога целиком: какое название из файла плана — прежнее."""
    CAT = {'gems': {'a': {'name': 'Crater', 'type': 'support', 'level': 3}, 'b': {'name': 'Parry', 'level': 0},
                    'c': {'name': 'Spark', 'level': 1}, 'd': {'name': 'Blazing Glare', 'level': 0}, 'e': {'name': 'Requiem', 'level': 0},
                    'f': {'name': 'Leylines', 'level': 0, 'ascendancy': 'X'}, 'g': {'name': 'Unleash', 'type': 'support'}, 'h': {'name': 'Unleash', 'level': 0}},
           'bases': {'x': {'name': 'Conscripted Instrument'}, 'y': {'name': 'Spark'}},
           'lang': {'ru': {'gems': {'Crater': 'Кратер', 'Parry': 'Парирование', 'Spark': 'Искра', 'Blazing Glare': 'Blazing Glare',
                                    'Requiem': 'Сочинение реквиема', 'Leylines': 'Леи', 'Unleash': 'Высвобождение'},
                           'gemsOther': {'Requiem': ['Реквием'], 'Spark': ['Искорка'], 'Leylines': ['Лей-линии'], 'Unleash': ['Раскрытие']},
                           'bases': {'Conscripted Instrument': 'Conscripted Instrument', 'Spark': 'Запал'}, 'uniques': {'Реквием': 'Requiem'}}},
           'uniques': {'Requiem': {}}}

    def test_what_is_renamed(self):
        now = lambda t, **kw: gamedata.title_now(self.CAT, t, **kw)      # noqa: E731
        self.assertEqual([now(t) for t in ('Crater (Crater)', 'Parry', 'Blazing Glare (Blazing Glare)', 'Blazing Glare')],
                         ['Кратер (Crater)', 'Парирование (Parry)', 'Blazing Glare', 'Blazing Glare'])
        self.assertEqual([now(t, item=True) for t in ('Requiem (Requiem)', 'Conscripted Instrument (Conscripted Instrument)', 'Spark (Spark)')],
                         ['Реквием (Requiem)', 'Conscripted Instrument', 'Запал (Spark)'])

    def test_what_stays_as_written(self):
        """Верное название, слово автора, умение, камень которого огранивают, — без пары, предмет — и не строка."""
        for t in ('Искра (Spark)', 'Моя искра (Spark)', 'Spark', 'любой', 'Неведомое', '', None, 5):
            self.assertEqual(gamedata.title_now(self.CAT, t), t)
        self.assertEqual(gamedata.title_now(self.CAT, 'Parry', item=True), 'Parry')
        self.assertEqual(gamedata.title_now(None, 'Parry'), 'Parry')

    def test_a_former_name_of_a_skill_that_an_item_gives(self):
        """«Реквием (Requiem)» прежняя программа писала и умению; теперь у него имя, какое игра пишет на предмете. Уникальный предмет с тем же
        словом, камень, который огранивают, умение восхождения и слово камня поддержки остаются как записаны."""
        now = lambda t, **kw: gamedata.title_now(self.CAT, t, **kw)      # noqa: E731
        self.assertEqual([now(t) for t in ('Реквием (Requiem)', 'Реквием (Requiem): 5 ур.', 'Сочинение реквиема (Requiem)')],
                         ['Сочинение реквиема (Requiem)', 'Сочинение реквиема (Requiem): 5 ур.', 'Сочинение реквиема (Requiem)'])
        self.assertEqual(now('Реквием (Requiem)', item=True), 'Реквием (Requiem)')
        for t in ('Мой реквием (Requiem)', 'Искорка (Spark)', 'Лей-линии (Leylines)', 'Раскрытие (Unleash)', 'Реквием (Requiem)х'):
            self.assertEqual(now(t), t)

    def test_words_of_the_author_after_the_name(self):
        now = lambda t, **kw: gamedata.title_now(self.CAT, t, **kw)      # noqa: E731
        self.assertEqual([now(t) for t in ('Crater (Crater): 5 ур.', 'Crater (Crater) II', ' Crater (Crater) ')],
                         ['Кратер (Crater): 5 ур.', 'Кратер (Crater) II', 'Кратер (Crater)'])
        self.assertEqual(now('Spark (Spark), любой', item=True), 'Запал (Spark), любой')

    def test_a_word_twice_that_the_game_does_not_know(self):
        """Группа баз и слово автора — не название камня или вещи: по названию группы программа узнаёт группу, и оно остаётся как есть."""
        for t in ('Helmet · Energy Shield (Helmet · Energy Shield)', 'Моё (Моё)', 'Crater (Craters)', 'Crater (Crater)s'):
            self.assertEqual([gamedata.title_now(self.CAT, t, item=item) for item in (True, False)], [t, t])
        self.assertEqual(gamedata.title_now(self.CAT, 'Crater (Crater)', item=True), 'Crater (Crater)')         # камень — не предмет
        self.assertEqual(gamedata.title_now(None, 'Crater (Crater)'), 'Crater (Crater)')

    def test_the_own_name_of_a_skill_is_known_only_when_it_is_one(self):
        gems = {'s': {'name': 'Crater', 'type': 'support'}, 't': {'name': 'Crater'}, 'u': {'name': 'Parry'}, 'v': {'name': 'Spark', 'type': 'support'}}
        twins = lambda other: gamedata.skill_twins({'gems': gems, 'lang': {'xx': {'gemsOther': other}}}, 'xx')      # noqa: E731
        self.assertEqual(twins({'Crater': ['A'], 'Parry': ['B'], 'Spark': ['C']}), {'Crater': 'A'})      # Parry — не камень поддержки, Spark — не умение
        self.assertEqual((twins({'Crater': ['A', 'B']}), twins({}), gamedata.skill_twins({'lang': {}}, 'xx')), ({}, {}, {}))
        # слово уникального предмета: умение, камня которого не огранивают; по-русски своё имя у каждого — уже в плане
        cat = {'gems': {'p': {'name': 'Requiem', 'level': 0}, 'q': {'name': 'Briarpatch', 'level': 4}}, 'uniques': {'Requiem': {}, 'Briarpatch': {}},
               'lang': {lang: {'gemsOther': {'Requiem': ['A'], 'Briarpatch': ['B']}} for lang in ('ru', 'xx')}}
        self.assertEqual((gamedata.skill_twins(cat, 'xx'), gamedata.skill_twins(cat, 'ru')), ({'Requiem': 'A'}, {}))

    def test_only_goals_that_name_a_gem_or_a_thing(self):
        raw = {'title': 'x', 'goals': [{'id': 'a', 'kind': 'skill', 'title': 'Parry'}, {'id': 'b', 'kind': 'support', 'for': 'a', 'title': 'Crater (Crater)'},
                                       {'id': 'c', 'kind': 'task', 'title': 'Parry'}, {'id': 'd', 'slot': 'weapon', 'title': 'Spark (Spark)'}, 'мусор']}
        got = gamedata.titles_now(self.CAT, raw)
        self.assertEqual([g['title'] for g in got['goals'][:4]], ['Парирование (Parry)', 'Кратер (Crater)', 'Parry', 'Запал (Spark)'])
        self.assertEqual(raw['goals'][0]['title'], 'Parry')                         # присланное не тронуто
        self.assertIs(got['goals'][2], raw['goals'][2])
        # нечего менять — тот же план: по этому программа видит, что переводить нечего
        self.assertIs(gamedata.titles_now(self.CAT, got), got)
        for raw in (None, {}, {'goals': None}, []):
            self.assertIs(gamedata.titles_now(self.CAT, raw), raw)


class PageScriptTest(unittest.TestCase):
    """Код страниц: редактор переводит названия сам — тем же правилом, что программа (i18n.Names), а «Игра» по названию ищет картинку."""

    def page(self, name):
        return (Path(HERE) / 'static' / name).read_text(encoding='utf-8')

    def test_the_page_takes_the_picture_the_program_named(self):
        """Картинка — по имени файла от программы; названию, которого игра не знает, — по скобкам или под именем цели, как раньше. У камней
        умения от предмета названия из списка игры: без пары английское имя — само название."""
        page = self.page('index.html')
        for line in ("const file = g.gemIcon || (slug && (g.skillGem ? 'skill-' : 'sup-') + slug);",
                     "const slug = (splitName(g.title)[1] || g.en || '').replace(/\\s+[IVX]+$/, '')",
                     "const icon = g.gemIcon || (slug ? 'skill-' + slug : r.id.startsWith('skill:') ? r.id.slice(6) : r.id);",
                     '${supIcon({title: name, en: name})}'):
            self.assertEqual(page.count(line), 1, line)

    def test_the_heroes_and_the_plans_are_not_translated_again(self):
        """Имя героя, названия планов и всё, что стоит с ними рядом, приходят уже на языке страницы: редактор их не трогает, и герой или
        план «Moonbeams» остаётся собой. Отказ программы тоже приходит целиком (test_refusals). Русское в этих окнах — название самого плана:
        «Plan “Ведьма (Witch)” removed»."""
        page = self.page('admin.html')
        for line in ('<div id="ctx" role="dialog" tabindex="-1" translate="no" hidden>', "if (p.closest && asSaid(p)) return;", "if (asSaid(n)) return;",
                     "const asSaid = el => { const t = el.closest('[translate]'); return !!t && t.getAttribute('translate') === 'no'; };"):
            self.assertEqual(page.count(line), 1, line)
        for name in ('admin.html', 'index.html'):                                     # шапка, список и окно «Новый план» у страниц одни
            for line in ('<span class="ctxt" translate="no">', "box.id = 'ctxnew'; box.setAttribute('translate', 'no');",
                         """<p class="cxmsg${CTX.msg.ok ? ' ok' : ''}">${ctxEsc(CTX.msg.text)}</p>`;""", '<p class="cxmsg">${ctxEsc(NW.msg)}</p>`'):
                self.assertEqual(self.page(name).count(line), 1, (name, line))
            self.assertNotIn('translate="yes"', self.page(name))

    def test_the_name_of_a_new_place_fits(self):
        """Имя гнезда для замены — из названия камня: программа принимает 40 знаков, вместе с номером."""
        cut = re.search(r"let p = slug\(engOf\(rung\.title\)\.replace\(.+?, ''\)\)\.slice\(0, (\d+)\)\.replace\(/-\+\$/, ''\) \|\| 'socket', n = 2;", self.page('admin.html'))
        self.assertLessEqual(int(cut[1]) + len('-99'), buildplan.GOAL_TEXT['part'])

    def test_the_editor_has_the_same_rule(self):
        page = self.page('admin.html')
        for line in ("if (ru !== en && (!CYR_RX.test(ru) || ru !== ru.trim())) continue;",            # одно слово дважды — тоже пара
                     "local[ru + ' (' + en + ')'] || local[en]",                                       # вещь, чьё слово занял камень
                     "parts[n] = parts[n].replace(t, () => bareShown(t))",                              # название без пары
                     "for (const rx of bareOwn(s) == null ? [/(, | [/+] )/, new RegExp('( (?:' + own + ') )')] : []) {",     # и в перечне
                     "found = items.map(x => (CYR_RX.test(x) ? nameWord(x.trim()) : bareShown(x)));",   # и рядом со словом без пары
                     "if (!en.includes(', ')) start += /^%s/.exec(s.slice(start, m.index))[0].length;" % i18n._BEFORE.pattern,
                     "return m ? m[1] : CYR_RX.test(title || '') ? '' : title || ''; };",               # id новой цели
                     "|| !(CYR_RX.test(s) || LATIN_RX.test(s))) return s;",                             # пробелы — не название
                     "window.bareNames = () => (D && D.bareNames) || null;"):
            self.assertEqual(page.count(line), 1, line)


if __name__ == '__main__':
    unittest.main()
