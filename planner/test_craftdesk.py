# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверка режима «Крафт» и строки о крафте в окне сравнения (craftdesk.py) — на настоящем каталоге: слова и шансы,
число предмета после шага, нужды и чем их закрыть наверняка, шесть мест, что искать и где ловить, ответ строки окна
сравнения (четыре случая макета), «На столе» с предзнаменованиями шага; срока плана нигде нет; по-английски — ни слова
по-русски.

Запуск: python -X utf8 -m unittest planner.test_craftdesk"""
import contextlib
import copy
import functools
import gc
import io
import itertools
import json
import os
import random
import re
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pinned  # noqa: E402
import basepick  # noqa: E402
import craftcore  # noqa: E402
import craftdesk  # noqa: E402
import craftpath  # noqa: E402
import craftplan  # noqa: E402
import gamedata  # noqa: E402
import heromodel  # noqa: E402
import herostats  # noqa: E402
import i18n  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import server  # noqa: E402
import sockets  # noqa: E402
import test_craftplan  # noqa: E402
import test_server  # noqa: E402
import toughness  # noqa: E402

PAIR = re.compile(r' \([A-Z][^()]*\)')      # «Сфера царей (Regal Orb)»: английская половина названия
# Лог: Берег реки и Клирфелл, затем карта 72-го уровня и 70-й уровень героя — предметы сейчас падают 72-го уровня.
LOG = test_craftplan.PATH_LOG
# Билд на картах: энергощит (род баз int_armour), «Иммунитет к хаосу» в дереве — сопротивление хаосу не нужно.
TREE = {'phases': [{'id': 'maps', 'name': 'Карты', 'nodes': [{'id': 'passive_keystone_chaos_inoculation', 'name': 'Chaos Inoculation'}]}]}
STAGES = [{'id': 'maps', 'name': 'Карты', 'kind': 'int_armour', 'tree': 'maps',
           'stats': ['minion_level', 'spirit', 'res_fire', 'res_cold', 'res_lightning', 'res_chaos']}]
SLOTS = [{'id': 'weapon', 'name': 'Оружие', 'classes': ['Sceptre'], 'gear': 'Sceptre'},
         {'id': 'helmet', 'name': 'Шлем', 'classes': ['Helmet'], 'gear': 'Helmet int_armour'},
         {'id': 'body', 'name': 'Нательный доспех', 'classes': ['Body Armour'], 'gear': 'Body Armour int_armour'},
         # остальные слоты пусты: с ними сопротивления и энергощит у билда — обычные статы, как в настоящем плане
         {'id': 'gloves', 'name': 'Перчатки', 'classes': ['Gloves'], 'gear': 'Gloves int_armour'},
         {'id': 'boots', 'name': 'Сапоги', 'classes': ['Boots'], 'gear': 'Boots int_armour'},
         {'id': 'belt', 'name': 'Пояс', 'classes': ['Belt'], 'gear': 'Belt'},
         {'id': 'amulet', 'name': 'Амулет', 'classes': ['Amulet'], 'gear': 'Amulet'},
         {'id': 'ring', 'name': 'Кольцо', 'classes': ['Ring'], 'gear': 'Ring'}]
GOALS = [{'id': 'w-sceptre', 'slot': 'weapon', 'title': 'Гремящий скипетр (Rattling Sceptre)', 'need': 'clearfell'},
         # пол автора со сроком: в крафт он не идёт ни целью, ни словом
         {'id': 'w-minion-3', 'slot': 'weapon', 'part': 'minion', 'stat': 'minion_level', 'min': 3, 'title': 'от +3', 'need': 'clearfell'},
         # умение, чьей цены духа в данных игры нет (джинн): предел духа учебного героя не известен — дух ценится, как
         # до пределов шага (задание 10: крафт меряет с пределами; случаи с известным пределом — LimitsTest)
         {'id': 'skill-ruzhan', 'kind': 'skill', 'title': 'Ружан, Пылающий меч (Ruzhan, the Blazing Sword)'}]
# Зоны интерлюдий в маршруте: уровень 55–56 по данным игры — окно «+3» скипетра (55–57). Имена зон — из данных игры
# («Вольфенхолд»), а не названия шагов плана
STEPS = [{'id': 'blackwood', 'zone': 'P1_3', 'name': 'Чернолесье'}, {'id': 'wolvenhold', 'zone': 'P1_5', 'name': 'Волчья крепость'}]


def mod_text(cat, mod_id, value=None, gen=None, how=''):
    """Свойство, как его пишет русский клиент (Ctrl+Alt+C): заголовок и строка с числом и диапазоном ступени."""
    fam, tier = next((f, m) for f in cat['mods'].values() for m in f['mods'] if m['id'] == mod_id)
    vals = dict(zip(fam['stats'], tier['vals']))
    key = fam['lines'][0]
    shape = cat['lang']['ru']['stats'][key]
    text = shape[0] if isinstance(shape, list) else shape
    for sid in key.split():
        lo, hi = vals[sid]
        x = value if value is not None else (lo + hi) // 2
        text = text.replace('#', str(lo) if lo == hi else '%d(%d-%d)' % (x, lo, hi), 1)
    if str((fam.get('fmt') or [''])[0]).startswith('+') and not text.startswith('+'):
        text = '+' + text
    side = 'Префикс' if (gen or fam['gen']) == 'prefix' else 'Суффикс'
    return '{ %s%s "Проба" (Уровень: 1) }\n%s' % (how, side, text)


def item_text(cls, rarity, name, base=None, props=(), mods=(), ilvl=66, extra=(), req='Требуется: Уровень 1'):
    head = ['Класс предмета: %s' % cls, 'Редкость: %s' % rarity, name] + ([base] if base else [])
    secs = [head]
    if props:
        secs.append(list(props))
    secs.append([req])
    secs += [list(x) for x in extra]
    secs.append(['Уровень предмета: %d' % ilvl])
    if mods:
        secs.append(list(mods))
    return '\n--------\n'.join('\n'.join(s) for s in secs) + '\n'


def real():
    return test_craftplan.real()


def current():
    """Текущий каталог проекта (catalog/data) с частью о крафте — данные игры 1.0 для парных проверок (NewDeskCase)."""
    cat = gamedata.load(server.ROOT / 'catalog' / 'data')
    return cat if cat and (cat.get('craft') or {}).get('pages') else None


def forget():
    """Памяти счёта «Крафта» уровня модуля, чей ключ — подпись состояния и строк предмета, а не каталог (Desk.memo_sig,
    herostats.signature): тот же предмет на каталогах двух миров дал бы один ключ. Проверки мира 0.5.5.10 (DeskCase) и
    парные на данных 1.0 (NewDeskCase) идут в одном прогоне — на входе и выходе каждой проверки памяти чистятся."""
    import craftcore
    import invest
    for m in (craftdesk._CHEAP, craftdesk._KEEP_FIRST, craftdesk._DEAR, craftdesk._BEST, craftdesk._WHITES, craftdesk._LOCAL, craftpath._PATH,
              craftpath._STEP, craftcore._SIG, invest._INSERTS):
        m.clear()
    craftpath._NOW['sig'] = None


# Два кольца, как в плане автора: у каждого свой слот
RINGS = [s for s in SLOTS if s['id'] != 'ring'] + [{'id': 'ring', 'name': 'Кольцо 1', 'classes': ['Ring'], 'gear': 'Ring'},
                                                    {'id': 'ring2', 'name': 'Кольцо 2', 'classes': ['Ring'], 'gear': 'Ring'}]


def ring_text(base, own, rarity='Обычный', mods=(), name=None):
    """Кольцо, как его пишет русский клиент (Ctrl+Alt+C): собственное свойство базы — с числом и границами броска."""
    return item_text('Кольца', rarity, name or base, base if name else None, extra=[[own + ' (implicit)']], mods=mods, ilvl=72)


class WordsTest(unittest.TestCase):
    def test_roll_range_is_cut_whole(self):
        """Предел броска снимается со строки копии целиком — и с минусом, и с дробью через запятую: одно правило на все места."""
        for text, want in (('-17(-20--15)% к скорости', '-17% к скорости'), ('8,5(6,1-9) здоровья', '8,5 здоровья'), ('от 3(2-5) до 9(7–10)', 'от 3 до 9')):
            for rule in (craftdesk.RANGE, craftplan.RANGE):
                self.assertEqual(rule.sub('', text), want)

    def test_ratio_and_odds_in_words(self):
        """Отношение — словами, а не «×»; шанс — процентом (заход 5, В: «во всех случаях можно использовать проценты»): от 10%
        целым, ниже — с одним знаком, ниже 0,1% — «меньше 0,1%»; шаг на удачу — не выше 99%."""
        self.assertEqual([str(craftdesk.ratio_words(r)) for r in (171 / 71.0, 45 / 23.0, 31 / 48.0, 5.0, 90 / 28.0)],
                         ['в 2,4 раза выше', 'в 2 раза выше', 'в 1,5 раза ниже', 'в 5 раз выше', 'в 3,2 раза выше'])
        self.assertIsNone(craftdesk.ratio_words(1.02))
        self.assertEqual([str(craftdesk.odds_words(p)) for p in (1 / 22.0, 1 / 69.0, 1.0, 0.0005, 0.001, 0.0999, 0.1, 0.37,
                                                                  0.405, 0.91, 0.358, 0.274)],
                         ['4,5%', '1,4%', 'наверняка', 'меньше 0,1%', '0,1%', '10%', '10%', '37%', '41%', '91%', '36%', '27%'])
        self.assertIsNone(craftdesk.odds_words(0))
        # шаг на удачу — не «наверняка» и не «100%»: верх 99%
        self.assertEqual([str(craftdesk.luck_words(p)) for p in (0.995, 1.0, 0.986)], ['99%', '99%', '99%'])
        # «как читается» — то же округление: 1,45% и 1,41% — оба «1,4%», места с ними — с равным шансом
        self.assertEqual(craftdesk.shown(1 / 69.0), craftdesk.shown(1 / 71.0))
        self.assertNotEqual(craftdesk.shown(0.31), craftdesk.shown(0.29))
        en = i18n.render({'a': craftdesk.ratio_words(2.4), 'b': craftdesk.odds_words(1 / 22.0), 'c': craftdesk.odds_words(0.0005)}, 'en')
        self.assertFalse(i18n.CYR.search(json.dumps(en, ensure_ascii=False)), en)
        self.assertEqual((en['b'], en['c']), ('4.5%', 'under 0.1%'))


class DeskCase(unittest.TestCase):
    """Герой на карте 72-го уровня, 70-й уровень, надеты: скипетр «+2» (ур. 40), синяя Тиара волшебника «+1» (ур. 66),
    Ратное облачение (энергощит 50) с духом, холодом и рунами в двух гнёздах из трёх… — одно гнездо свободно.

    Мир — 0.5.5.10 по папкам (pinned): каталог проверки, программа, дерево и справочник — его, какой бы каталог ни стоял;
    логика «Крафта» от стоящего каталога не зависит. Мира рядом нет — пропуск (pinned.MISSING). Тот же герой на текущих
    данных игры 1.0 — NewDeskCase (new = True): парные проверки и проверки фактов данных 1.0."""
    slots = SLOTS
    stages = STAGES
    goals = GOALS
    plan_tree = None    # с «Иммунитетом к хаосу»: здоровье, которого список слота не назвал, — лишняя строка (OnePoolTest — без узла)

    orb = False         # задание 38: тесты прежних правил — без Сферы астромантии; тесты гнёзд сферы ставят True
    new = False         # парные проверки (NewDeskCase): тот же герой на текущих данных игры 1.0 — каталог и программа текущие

    def setUp(self):
        if self.new and not pinned.new_world():
            self.skipTest(pinned.NEW_WORLD)
        if not self.new and not pinned.ready():
            self.skipTest(pinned.MISSING)
        self.cat = current() if self.new else real()
        if self.cat is None:
            self.skipTest('нет каталога %s с частью о крафте' % ('данных игры' if self.new else 'версии ' + test_craftplan.VERSION))
        # мир 0.5.5.10: программа — на его каталоге (тот же, что self.cat), дереве и справочнике, по папкам; памяти счёта —
        # чистые на входе и выходе (forget): проверки двух миров идут в одном прогоне
        self.old = not self.new
        if self.old:
            self.enterContext(pinned.lines())
        forget()
        self.addCleanup(forget)
        if not self.orb:
            real_falls = craftdesk.Desk.falls
            off = mock.patch.object(craftdesk.Desk, 'falls',
                                    lambda d, name, _f=real_falls: False if name == "Artificer's Orb" else _f(d, name))
            off.start()
            self.addCleanup(off.stop)
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.log, self.plan, self.runs = root / 'Client.txt', root / 'plan.json', root / 'runs'
        self.log.write_text(getattr(self, 'log_text', None) or LOG, encoding='utf-8')
        plan = dict(test_server.PLAN, slots=self.slots, goals=self.goals, stages=self.stages, tree=self.plan_tree or TREE,
                    steps=test_server.PLAN['steps'] + STEPS)
        self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        self.app = (pinned.app if self.old else server.App)(self.log, self.plan, self.runs)
        with self.app.cond:
            self.app.load_plan()
            self.app.poll_log(initial=True)
            self.app.attach_run()
        c = self.cat
        # уровень умений приспешников на скипетре: в 0.5.5 — суффикс, в 1.0 — префикс (NewDeskCase)
        minion = 'GlobalMinionSpellSkillGemLevelWeaponPrefix2' if self.new else 'GlobalMinionSpellSkillGemLevelWeapon2'
        self.wear(item_text('Скипетры', 'Редкий', 'Кровавая песнь', 'Гремящий скипетр', props=['Дух: 128'], ilvl=40, mods=[
            mod_text(c, 'LocalIncreasedSpiritPercent2', 28), mod_text(c, minion)]))
        # энергощит синей Тиары волшебника без свойств защиты — её база: 90 в 0.5.5, 86 в 1.0 (базы 1.0 — catalog/dat_items.py)
        tiara = next(b for b in c['bases'].values() if b['name'] == 'Magus Tiara')['props']['energy_shield']
        self.first_helm = functools.partial(item_text, 'Шлемы', 'Волшебный', 'Тиара волшебника надзирателя', props=['Энергетический щит: %d' % tiara],
                                            mods=[mod_text(c, 'GlobalMinionSpellSkillGemLevel1')])
        self.wear(self.first_helm())
        self.wear(item_text('Нательные доспехи', 'Редкий', 'Сумрачная броня', 'Ратное облачение',
                            props=['Броня: 150', 'Энергетический щит: 50'], extra=[['Гнезда: S S'], ['+14% к сопротивлению холоду (rune)']],
                            mods=[mod_text(c, 'IncreasedSpirit2', 36), mod_text(c, 'IncreasedLife5'), mod_text(c, 'ColdResist4', 23)]))

    def lift_the_helm(self):
        """Шлем героя — ещё и со здоровьем: новому одной слабой строки мало — нужна пара."""
        self.wear(self.first_helm(mods=[mod_text(self.cat, 'IncreasedLife3'), mod_text(self.cat, 'GlobalMinionSpellSkillGemLevel1')]), 'helmet')

    def tearDown(self):
        if getattr(self, 'tmp', None):
            self.tmp.cleanup()

    def wear(self, text, slot=None):
        self.assertTrue(self.app.take_copy(text, ts=100.0), text)
        rows = self.app.view()['copy']['rows']
        self.assertTrue(rows, text)
        row = next(r for r in rows if r['slot'] == slot) if slot else rows[0]
        self.assertTrue(self.app.wear({'row': row['row']}), text)

    def desk(self, lang='ru'):
        with self.app.cond:
            self.app.view(lang)
            return craftdesk.Desk(*self.app._desk_args[lang], lang=lang)

    def known(self):
        """Урон героя дальше в тесте посчитан: только тогда у вещи что-то снимают (craftcore.TAKES)."""
        self.enterContext(mock.patch.object(craftcore.Core, 'may_take', lambda _core: True))

    def served(self, lang='ru', icons=None):
        """Desk, как его строит программа: со строками слотов «Игры» (holders); icons — какие картинки «лежат в папке»."""
        with self.app.cond:
            self.app.view(lang)
            kw = dict(self.app._desk_kw[lang], icons=set(icons or ()))
            return craftdesk.Desk(*self.app._desk_args[lang], lang=lang, **kw)

    def author_numbers(self, d, runes=False, **now):
        """Итоги героя с числами автора: «сейчас» — подменённые, «после замены» — они же минус настоящий вклад снятого
        предмета (тот же счёт дыры, что у «Не хватит»); свободных гнёзд и сущностей на надетом нет, рун на замену
        тоже (runes — оставить руны надетого: руна на место руны). Расстановка рун меряет самого героя, а числа здесь не его:
        выживаемость — не в счёт, всё делит перебор (Desk.deal)."""
        real = d.totals
        real_now, caps = real()
        fake = dict(real_now, **now)

        def totals(swap=None):
            if swap is None:
                return fake, caps
            then, c2 = real(swap)
            return {k: (fake.get(k) or 0) - ((real_now.get(k) or 0) - (then.get(k) or 0)) for k in set(fake) | set(then)}, c2
        d.totals, d._firm = totals, False
        d._sockets = lambda swap=None: []
        d._essences = lambda sid, item: []
        if not runes:
            d._rune_parts = lambda item: []
        return d


class NewDeskCase(DeskCase):
    """Учебный герой DeskCase на текущих данных игры 1.0: каталог и программа — текущие; вещи собраны по каталогу 1.0
    (настоящих копий предметов 1.0 у проекта нет). Скипетр «+2» — префиксом GlobalMinionSpellSkillGemLevelWeaponPrefix2: в
    1.0 уровень умений приспешников на скипетре — префикс (+1…+4 на ур. 2, 25, 55, 78; work/dat/reports/mods-1.0.md), в
    0.5.5 был суффиксом. Синяя Тиара волшебника — с энергощитом своей базы 1.0: 86 (в 0.5.5 — 90). Остальные свойства
    надетого — те же id."""
    new = True


class DeskTest(DeskCase):
    """Режим «Крафт» на этом герое: нужды, слоты, строка окна сравнения, «На столе»."""

    def test_needs_and_what_closes_them_for_sure(self):
        """Нужды — в порядке таблицы статов. Руны сопротивлений, железа и здоровья стоят, как в окне F2, — там, где выживаемость героя
        от них выше, закрывают они нужду или нет (test_craftrunes): оба гнезда доспеха — здоровью, нуждам сопротивлений рун не досталось.
        Сущности и новые предметы делит точный перебор (заход 7, Б): огню — синий шлем, холоду — новый пояс, молнии — новое кольцо;
        «после всех шагов» — сколько станет на самом деле. Хаос:
        «Иммунитет к хаосу» есть в дереве плана, герой его не взял — нужда с низшим приоритетом (решение автора 29.11): ей — только
        остатки без цены, серой строкой узел; взял — «не закрывать»."""
        d = self.desk()
        rows = {r['id']: r for r in d.needs()}
        self.assertEqual(list(rows), ['res_fire', 'res_cold', 'res_lightning', 'res_chaos'])
        fire, cold, light, chaos = (rows[k] for k in ('res_fire', 'res_cold', 'res_lightning', 'res_chaos'))
        self.assertEqual((fire['state'], fire['total'], fire['lack']), ('open', -60, 135))
        got = [[(f['what'], PAIR.sub('', str(f['tool'])), str(f['where']), f['lo'], f['hi'], str(f['price']) if f.get('price') else None)
                for f in r['fixes']] for r in (fire, cold, light)]
        self.assertEqual(got, [[('essence', 'Большая сущность изоляции', 'Шлем', 31, 35, None)],
                               [('new', 'Большая сущность таяния', 'Пояс', 31, 35, None)],
                               [('new', 'Большая сущность заземления', 'Кольцо', 31, 35, None)]])
        # холод: руна ледника (14%) ушла, пояс дал 31–35%
        self.assertEqual([(r['total'], r['after']) for r in (fire, cold, light)],
                         [(-60, {'lo': -29, 'hi': -25}), (-23, {'lo': -6, 'hi': -2}), (-60, {'lo': -29, 'hi': -25})])
        self.assertEqual(d.rest_lacks(), {'res_fire': 104, 'res_cold': 81, 'res_lightning': 104, 'res_chaos': 75})
        self.assertEqual([(s['key'], s['kind'], bool(s['part'])) for s in d.rune_set()], [('body/', 'life', False), ('body/', 'life', True)])
        self.assertEqual((fire['rest'], cold['rest'], light['rest'], str(fire['restText'])), ([], [], [], ''))
        rows = [r for g in d.slots(itemcopy.slot_rows(self.app.view())).values() for r in g]
        # «Слоты» зовут нужду там, куда «Нужды» отдали новый предмет: пояс — холод, кольцо — молния
        self.assertEqual(sorted((r['slot'], f['stat'], f.get('how')) for r in rows for f in r['facts'] if f['kind'] == 'need'),
                         [('belt', 'res_cold', 'essence'), ('ring', 'res_lightning', 'essence')])
        self.assertEqual((chaos['state'], str(chaos['late']), chaos['fixes'], chaos.get('rest')), ('open', 'Иммунитет к хаосу', [], []))
        with self.app.cond:
            self.app.view('ru')
            took = craftdesk.Desk(*self.app._desk_args['ru'], lang='ru', taken=['passive_keystone_chaos_inoculation'])
        chaos = {r['id']: r for r in took.needs()}['res_chaos']
        self.assertEqual((chaos['state'], str(chaos['node'])), ('moot', 'Иммунитет к хаосу'))

    def test_slots_name_the_needs_that_are_left(self):
        """«Слоты» и шаги считают нужды, оставшиеся после надёжных средств (числа автора: огонь 78, холод 61, молния 66).
        Нужду закрывает новый предмет наверняка — любая база → Сфера превращения → сущность — раньше ловли на удачу;
        в «Нуждах» это средство в том же виде, что руна (сколько прибавит к итогу за вычетом надетого), слот — один, у двух
        нужд разный (сущность на предмете одна), остальные годные слоты — серой строкой. Слот без своей цели (кольцо,
        пояс) зовёт ту же нужду: «сущность → холод 21–25% · наверняка», вторую нужду — порогом ловли; его путь — без
        ловли и без Сферы царей в конце, место — там, где герой сейчас, без шанса. Слоты со своей целью нужд не зовут."""
        d = self.author_numbers(self.desk(), res_fire=78, res_cold=61, res_lightning=66)
        needs = {r['id']: r for r in d.needs()}
        # после всех надёжных средств не остаётся ничего, кроме хаоса — нужды с низшим приоритетом (новый предмет на удачу
        # ей не называют): новые предметы закрывают обе нужды
        self.assertEqual(d.rest_lacks(), {'res_chaos': 75})
        cold, light = needs['res_cold'], needs['res_lightning']
        self.assertEqual([(f['what'], PAIR.sub('', str(f['tool'])), str(f['where']), f['lo'], f['hi']) for f in cold['fixes']],
                         [('new', 'Большая сущность таяния', 'Пояс', 31, 35)])
        self.assertEqual(cold['after'], {'lo': 92, 'hi': 96})
        self.assertEqual([(f['what'], str(f['where'])) for f in light['fixes']], [('new', 'Кольцо')])
        # серой строки «или» нет: кольцо уже под молнией — занятый слот другой нужде не предлагают
        self.assertEqual((cold['alts'], cold['others']), ([], []))
        rows = {r['slot']: r for g in d.slots(itemcopy.slot_rows(self.app.view())).values() for r in g}
        belt = rows['belt']
        # пояс закрывает холод (не хватает 14 — столько ему и закрыть); молнию он уже не берёт — сущность на предмете одна
        self.assertEqual([(f['stat'], f.get('how'), f['lack']) for f in belt['facts']], [('res_cold', 'essence', 14)])
        self.assertEqual((belt['facts'][0]['range'], PAIR.sub('', str(belt['facts'][0]['tool']))), ('31–35%', 'Большая сущность таяния'))
        # путь нового предмета строка «Менять» не пишет — он на «На столе», когда предмет скопирован (ниже)
        self.assertEqual(belt['steps'], [])
        self.assertEqual((str(belt['where']['name']), belt['where']['odds']), ('карты T8', None))
        for slot in ('weapon', 'amulet', 'body', 'gloves', 'boots'):
            self.assertFalse([f for f in rows[slot]['facts'] if f['kind'] == 'need'], slot)
        # скопированный белый пояс — сразу путь наверняка: Сфера превращения старшей ступени, «потом» — сущность
        sb = d.slot_base('belt')
        white = d.core.white(sb['base']['name'], 72)
        a = d.answer('belt', d.keys['belt'], white)
        self.assertEqual((a['step']['act'], str(a['step']['odds'])), ('transmute', 'наверняка'))
        then = next(r for r in a['rows'] if str(r['label']) == 'потом')
        self.assertEqual(str(then['odds']), 'наверняка')
        self.assertIn('сущность', PAIR.sub('', str(then['text'])).lower())

    def test_a_slot_whose_replacement_opens_a_hole_is_not_named(self):
        """Слот, замена которого «любой базой» откроет дыру в другом стате с пределом (тем же счётом, что «Не хватит»),
        нужде не предлагают (проверка ведущей сессии: кольцо с сапфиром — холод 61 → 40): кольцо с огнём, огонь 78."""
        self.wear(item_text('Кольца', 'Редкий', 'Проба', 'Железное кольцо', mods=[mod_text(self.cat, 'FireResist4')]))
        d = self.author_numbers(self.desk(), res_fire=78, res_cold=75, res_lightning=66)
        self.assertTrue(d.hole(d.keys.get('ring'), None, skip='res_lightning'))
        ways = [w['slot'] for w in d.new_item_ways('res_lightning', 9)]
        self.assertNotIn('ring', ways)
        self.assertIn('belt', ways)

    def test_like_for_like_keeps_the_base_own_modifier(self):
        """Подобное на подобное (третий заход проверки): кольцо без своей цели меняют на ту же базу — её собственное
        свойство остаётся (кольцо с сапфиром держит холод), и замена дыры не открывает; «любая база» уронила бы холод.
        Из годных слотов называют тот, где прибавка к итогу больше (пустой пояс); слот под чужим надёжным средством
        (гнездо доспеха под руну холода) закрывающим не бывает. Строка кольца — по решению ведущей (задание 8, раздел 9):
        чистая база после верных шагов лучше надетого — «Менять», сущность наверняка; базы строка не называет: годится любая."""
        c = self.cat
        self.wear(item_text('Кольца', 'Редкий', 'Проба', 'Кольцо с сапфиром', extra=[['+25% к сопротивлению холоду (implicit)']],
                            mods=[mod_text(c, 'LightningResist2')]))
        # только молния: кольцо с сапфиром годно (холод держит сама база), но прибавка больше у пустого пояса
        d = self.author_numbers(self.desk(), res_fire=78, res_cold=75, res_lightning=66)
        ring = (d.worn.get(d.keys.get('ring')) or {}).get('item')
        like, same, span = d.like_for_like(ring)
        self.assertTrue(same)
        # у новой той же базы число ещё не выпало: считается нижняя граница броска. На предмете границ нет (простая
        # строка «+25%») — они из данных игры: кольцо с сапфиром, холод 20–30
        self.assertEqual(span['res_cold'], (20, 30, 25))
        self.assertEqual(d._value(like, self.cat, 'res_cold'), 20)
        # холод ровно у предела (75) с кольцом 25%: с нижней границей — дыра, её закрывает бросок от 25% — порог
        self.assertEqual(d.hole(d.keys.get('ring'), like, skip='res_lightning')[:3], ('res_cold', 75, 70))
        self.assertTrue(d.hole(d.keys.get('ring'), None, skip='res_lightning'))
        ways = {w['slot']: w for w in d.new_item_ways('res_lightning', 9)}
        self.assertEqual(PAIR.sub('', str(ways['ring']['base'])), 'Кольцо с сапфиром')
        self.assertEqual([(o['stat'], o['min']) for o in ways['ring']['ownNeed']], [('res_cold', 25)])
        self.assertEqual(str(d.own_words(ways['ring']['ownNeed'])), 'холод от 25%')
        # слот, где годится любая база (пояс), — раньше слота с порогом броска
        self.assertEqual((ways['belt']['ownNeed'], ways['belt']['share']), ([], 1.0))
        self.assertGreater(ways['belt']['gain'], ways['ring']['gain'])
        needs = {r['id']: r for r in d.needs()}
        self.assertEqual([str(f['where']) for f in needs['res_lightning']['fixes']], ['Пояс'])
        rows = {r['slot']: r for g in d.slots(itemcopy.slot_rows(self.app.view())).values() for r in g}
        ring = rows['ring']
        self.assertEqual((ring['group'], ring['base']), ('change', None))
        self.assertEqual((ring['facts'][-1]['kind'], ring['facts'][-1]['how']), ('sure', 'essence'))
        # ответ надетому кольцу — тот же: «на замену»; искать — базу «Поиска», у колец стихий и радужного шанс почти один
        key = d.keys['ring']
        a = d.answer('ring', key, d.worn[key]['item'], 'worn')
        self.assertEqual(str(a['answer']), 'На замену')
        self.assertTrue(str(a['why']).startswith('новая база лучше надетого · наверняка · искать: %s · ' % d.find_of('ring')['base']), a['why'])
        # холод и молния: пояс берёт холод, молния — кольцу той же базы «на место»
        d = self.author_numbers(self.desk(), res_fire=78, res_cold=61, res_lightning=66)
        needs = {r['id']: r for r in d.needs()}
        self.assertEqual([(str(f['where']), PAIR.sub('', str(f['base']))) for f in needs['res_lightning']['fixes']],
                         [('Кольцо', 'Кольцо с сапфиром')])
        # холод закрывает пояс (+31 наверняка) — счёт вместе с ним: кольцу годится любой бросок, порога нет; «после всех
        # шагов» у холода — с потерей от нового кольца (25 → 20 нижней границей): 61 + 31 − 5
        self.assertIsNone(needs['res_lightning']['fixes'][0]['own'])
        self.assertEqual(needs['res_cold']['after'], {'lo': 87, 'hi': 91})
        # гнездо доспеха — под руну холода: доспех закрывающим не бывает
        del d._sockets
        d._needs = None
        d.needs()
        self.assertNotIn('body', [w['slot'] for w in d._ways.get('res_lightning') or ()])

    def test_a_slot_holding_nothing_needed_changes_by_growth(self):
        """Слот без своей цели, на надетом которого нет ничего нужного, — «Менять»: чистая та же база после верных шагов
        лучше надетого (решение ведущей, задание 8, раздел 9) — факт: её сущность наверняка; утверждения о выпадении
        («лучше надетого сейчас не падает») нет. Годится любая база кольца — строка говорит «любая база» (задание 17,
        дополнение 3, поправка 5)."""
        self.wear(item_text('Кольца', 'Редкий', 'Проба', 'Железное кольцо', mods=[mod_text(self.cat, 'IncreasedLife5')]))
        # нужды закрыты: иначе кольцо — под новый предмет «Нужд» (заход 7: средства берёт и нужда, которую они не закрывают)
        d = self.author_numbers(self.desk(), res_fire=78, res_cold=78, res_lightning=78)
        rows = {r['slot']: r for g in d.slots(itemcopy.slot_rows(self.app.view())).values() for r in g}
        ring = rows['ring']
        self.assertEqual((ring['group'], ring['base'], ring['facts'][-1]['kind']), ('change', None, 'sure'))
        self.assertTrue(str(ring['facts'][-1]['range']).endswith('%'), ring['facts'])
        self.assertNotIn('не падает', json.dumps(i18n.render(ring, 'ru'), ensure_ascii=False))

    def test_a_listed_step_names_the_omen_its_chance_counts(self):
        """Число — того, что названо (пятый заход проверки): в списке шагов инструмент называется вместе с
        предзнаменованием, с которым посчитан его шанс («Древняя челюсть + Предзнаменование некромантии левши → … · 1 из 5
        костей»); «На столе» заголовок без них — там они строками «＋» с обоими числами. Снятие промаха называет
        Предзнаменование света всегда: без него Сфера отмены снимает случайное свойство."""
        d = self.desk()
        rule = craftplan.rules(self.cat)
        side = (rule.get('omens') or {}).get('bone', {}).get('P')
        # шаг ядра: инструмент с предзнаменованием, шанс строк верхнего класса и без предзнаменования
        bone = {'act': 'bone', 'side': 'P', 'tool': ['Ancient Jawbone', side], 'p': 0.21, 'pTop': 0.21, 'p0': 0.05,
                'by': [(1, ['spirit'], 0.21)], 'aim': []}
        self.assertIn('Предзнаменование', str(d.step_row(bone)['tool']))
        self.assertNotIn('Предзнаменование', str(d.step_row(bone, bare=True)['tool']))
        self.assertEqual(str(d.step_row(bone)['aim']), 'поймать дух')
        light = (rule.get('omens') or {}).get('light')
        clear = {'act': 'clear', 'p': 1.0, 'sure': True, 'tool': [light, (rule.get('items') or {}).get('annul')], 'remove': 'x'}
        for bare in (False, True):
            self.assertIn('Предзнаменование света', str(d.step_row(clear, bare=bare)['tool']))
        self.assertEqual(str(d.step_row(clear)['aim']), 'снять «x»')
        self.assertFalse([o for o in d.omens(clear) if 'света' in str(o['name'])])

    def test_the_price_of_a_removal(self):
        """Снять очернённое свойство — наверняка, но не всегда даром: что герой без него теряет, шаг говорит ценой, как у руны на место
        руны. «хуже не станет» — только когда не теряет ничего (1.0.1.11: окно обещало это, а урон падал на 2%)."""
        d = self.desk()
        rule = craftplan.rules(self.cat)
        clear = {'act': 'clear', 'p': 1.0, 'sure': True, 'tool': [(rule.get('omens') or {}).get('light'), (rule.get('items') or {}).get('annul')],
                 'remove': 'x'}
        damage = lambda rel: {'id': herostats.DAMAGE, 'now': 100000 - 1000 * rel, 'new': 100000, 'rel': rel, 'delta': 1}      # noqa: E731
        es = {'id': 'es', 'now': 180, 'new': 200, 'delta': 1}
        for lines, price in (([damage(2)], 'урон героя −2%'), ([damage(0.4)], None), ([dict(es, delta=-1)], None), ([dict(es, id='x')], None),
                             ([es, damage(2)], 'энергощит 200 → 180 · урон героя −2%'), ([], None)):
            step = dict(clear, lost=d.core.lost('helmet', {'lines': lines}))
            row = d.step_row(step)
            for known in (True, False):             # обещание — только итогом героя: пока его урон не посчитан, строки нет
                with mock.patch.object(craftdesk.Desk, 'weighs', lambda _d, known=known: known):
                    self.assertEqual((row['price'] and str(row['price']), str(d.base_worst(step))), (price, 'None' if price or not known else 'хуже не станет'))
                    self.assertEqual([(str(r['label']), str(r['text'])) for r in d.why_rows(row, step)],
                                     [('даёт', 'снять «x»')] + ([('цена', price)] if price else [('', 'хуже не станет')] * known))
        self.assertEqual(d.core.lost('helmet', None), [])

    def test_a_worn_item_starts_with_its_sure_means(self):
        """Надетому предмету «Нужды» назначили надёжное средство (здесь — Большая сущность изоляции на синий шлем): его
        путь в «Слотах» начинается им, теми же словами, а не второй сущностью; скопированный этот же предмет — «Дальше:
        Большая сущность изоляции» в окне сравнения и на «Верстаке» — блоком окна (задание 35: t.own; «Сейчас» у надетого нет)
        (пятый заход: у героя кампании перчатки звали сущность хаоса, когда «Нужды» уже отдали им сущность холода)."""
        c = self.cat
        d = self.desk()
        fire = next(r for r in d.needs() if r['id'] == 'res_fire')
        self.assertIn(('essence', 'Шлем'), [(f['what'], str(f['where'])) for f in fire['fixes']])
        rows = {r['slot']: r for g in d.slots(itemcopy.slot_rows(self.app.view())).values() for r in g}
        first = rows['helmet']['steps'][0]
        self.assertEqual((first['act'], PAIR.sub('', str(first['tool'])), str(first['odds'])),
                         ('essence', 'Большая сущность изоляции', 'наверняка'))
        self.assertEqual([s['act'] for s in rows['helmet']['steps']].count('essence'), 1)
        helmet = item_text('Шлемы', 'Волшебный', 'Тиара волшебника надзирателя', props=['Энергетический щит: 90'],
                           mods=[mod_text(c, 'GlobalMinionSpellSkillGemLevel1')])
        self.assertTrue(self.app.take_copy(helmet, ts=700.0))
        with self.app.cond:
            line = next(r['craftLine'] for r in self.app.view()['copy']['rows'] if r['slot'] == 'helmet')
            table = self.app.craft_view('ru')['table']
        self.assertEqual(PAIR.sub('', str(line['answer'])), 'Дальше: Большая сущность изоляции')
        self.assertNotIn('step', table)
        self.assertEqual(PAIR.sub('', str(table['own']['tool']['text'])), 'Большая сущность изоляции')

    def test_equal_chance_stays_where_the_hero_is(self):
        """Шанс, который читается одинаково («1 из 11» и «1 из 11»), — место там, где герой сейчас (его тир карт):
        сначала остаться (проверка ведущей сессии: «Ворота Галаи» при «T1 — 1 из 11» у героя на T1). Шанс лучше в зоне
        кампании — тоже место героя первым (задание 17, правило Ж: «эти 3 процента никогда не окупаются на самом деле,
        кроме каких-то крайних случаев»)."""
        d = self.desk()
        tier_now, _zones = d.here()
        zone = {'kind': 'zone', 'code': 'G1_2', 'level': 60, 'order': 5, 'ok': True, 'p': 1 / 11.2}
        here = {'kind': 'maps', 'tier': tier_now, 'level': 72, 'order': 10 ** 6 + tier_now, 'ok': True, 'p': 1 / 10.9}
        d.spots = lambda page, pred, side, low: [dict(zone), dict(here)]
        spot = d.place(None, lambda m: True, None, 1)
        self.assertEqual((spot['kind'], spot['tier']), ('maps', tier_now))
        d.spots = lambda page, pred, side, low: [dict(zone, p=1 / 8.0), dict(here)]
        spot = d.place(None, lambda m: True, None, 1)
        self.assertEqual((spot['kind'], spot['tier']), ('maps', tier_now))

    def test_a_path_does_not_end_with_a_random_step(self):
        """Путь кончается на последнем шаге с целью: Сфера царей без шага с целью после неё не пишется (проверка ведущей
        сессии: «Шаг 2 · Сфера царей → случайное свойство» у колец и пояса)."""
        d = self.desk()
        c = d.core
        key = d.keys['helmet']
        item = d.worn[key]['item']
        regal = {'act': 'regal', 'stage': 'dear', 'side': None, 'tool': ['Regal Orb'], 'p': 1.0, 'aim': [], 'top': None,
                 'mean': 0, 'sure': True}
        exalt = {'act': 'exalt', 'stage': 'dear', 'side': 'S', 'tool': ['Exalted Orb', None], 'p': 0.3, 'aim': [], 'top': 1,
                 'mean': 1.0, 'sure': False}
        c.after_item = lambda cur, s: cur
        seq = iter([exalt, regal, regal])
        c.answer = lambda slot, k, cur: {'step': dict(next(seq))}
        self.assertEqual([s['act'] for s in c._path('helmet', key, item, regal, 3)], ['exalt'])
        c.answer = lambda slot, k, cur: {'step': dict(regal)}
        self.assertEqual(c._path('helmet', key, item, regal, 3), [])

    def test_a_sure_essence_before_a_chance_catch(self):
        """Белой базе, которая после верных шагов лучше надетого, первым — верный путь: «Сфера превращения → синий
        предмет» старшей ступени из падающих и «потом: сущность · наверняка», без ловли на удачу (четвёртый заход
        проверки: у перчаток была ловля энергощита «1 из 3 баз», хотя тот же энергощит давала сущность). Путь нового
        предмета «Слоты» не пишут — он на «На столе», когда предмет скопирован."""
        d = self.desk()
        for slot, base in (('ring', 'Iron Ring'), ('gloves', None)):
            white = d.core.white(base or d.slot_base(slot)['base']['name'], 72)
            a = d.answer(slot, d.keys.get(slot), white)
            self.assertEqual((a['kind'], a['step']['act'], str(a['step']['odds']), str(a['step']['aim'])),
                             ('next', 'transmute', 'наверняка', 'синий предмет'), slot)
            then = next(r for r in a['rows'] if str(r['label']) == 'потом')
            self.assertEqual(str(then['odds']), 'наверняка')
            self.assertIn('сущность', PAIR.sub('', str(then['text'])).lower())
        rows = {r['slot']: r for g in d.slots(itemcopy.slot_rows(self.app.view())).values() for r in g}
        self.assertEqual(rows['gloves']['steps'], [])

    def test_a_need_is_closed_not_maximised(self):
        """Порог нужды — тот, что закрывает (нехватка + надетое в этом слоте), нижним значением ступени, а не «к
        максимуму»: нехватка 9, надетое кольцо даёт 16 — порог 25, ступень «26–30%». Ни одна ступень сама не закрывает —
        None: слот для этой нужды не предлагают."""
        d = self.desk()
        ring = craftplan.page_of(self.cat, next(b for b in self.cat['bases'].values() if b.get('class') == 'Ring'))
        self.assertEqual(d.need_floor(ring, 'res_cold', 72, 16, lack=9), (26, 40))
        self.assertEqual(d.need_floor(ring, 'res_cold', 72, 0, lack=9), (9, 40))
        self.assertEqual(d.need_floor(ring, 'res_cold', 72, 0, lack=60), (None, 40))

    def test_the_senior_sure_means_that_drops(self):
        """Сорт надёжного средства — старший из падающих (слова автора 29.11: «какая накладывается должно зависеть
        исключительно от стадии падают они или нет»; задание 8, раздел 5, п. 4): и когда нехватку закрыл бы младший (13
        — не Руна ледника +14, а Большая +18), и следом — сущность на синий предмет, тоже старшая. «Безупречную» руну
        делают из Большой уже в гнезде — она не падает и не называется."""
        d = self.desk()
        got = d.solve({'res_cold': 13})['res_cold']
        self.assertEqual([(PAIR.sub('', str(d.game.name(f['tool']))), f['lo']) for f in got], [('Большая руна ледника', 18)])
        got = d.solve({'res_cold': 30})['res_cold']
        self.assertEqual([(f['what'], PAIR.sub('', str(d.game.name(f['tool']))), f['lo']) for f in got],
                         [('rune', 'Большая руна ледника', 18), ('essence', 'Большая сущность таяния', 31)])
        self.assertNotIn('Perfect', ' '.join(c[0] for c in d._runes('res_cold', 'Body Armour', ['armour'])))

    def test_six_places_by_the_comparison(self):
        """Шесть мест надетого доспеха: дух — редкий стат слота, холод — нужное (без него герой холоднее), здоровье —
        мусор (при «Иммунитете к хаосу» здоровья у героя нет: стата нет в этапе), свободно — остальное."""
        d = self.desk()
        key = d.keys['body']
        item = d.worn[key]['item']
        cells = d.cells(d.core.answer('body', key, item), item)
        self.assertEqual([(c['kind'], c.get('stats')) for c in cells['P']],
                         [('rare', ['spirit']), ('junk', []), ('free', None)])
        self.assertEqual([c['kind'] for c in cells['S']], ['need', 'free', 'free'])

    def test_an_attribute_is_never_junk(self):
        """Атрибут — не мусор: на нём держится требование другого надетого предмета — «нужное»; не держится — «не
        оценено» (требования камней плана так не проверить)."""
        c = self.cat
        body = lambda: item_text('Нательные доспехи', 'Редкий', 'Сумрачная броня', 'Ратное облачение',   # noqa: E731
                                 props=['Броня: 150', 'Энергетический щит: 50'],
                                 mods=[mod_text(c, 'IncreasedSpirit2', 36), mod_text(c, 'Strength3')])
        self.wear(body())

        def cell():
            d = self.desk()
            key = d.keys['body']
            places = d.core.places('body', key, d.worn[key]['item'], None)
            return next(x for x in places['S'] if x['state'] == 'line' and 'сил' in x['text'])
        self.assertEqual(cell()['kind'], 'unknown')
        have = self.desk().totals()[0]['str']
        self.wear(item_text('Перчатки', 'Обычный', 'Шёлковые перчатки', props=['Энергетический щит: 20'],
                            req='Требуется: Уровень 1, %d Сила' % have))
        self.assertEqual(cell()['kind'], 'need')

    def test_what_to_look_for_and_one_place_to_catch_it(self):
        """Доспех: голая база Нечестивого облачения — род ES ближе к плановому (ES), чем надетый AR/ES; энергощит 171 против
        50 разных составов защит не сравнивается (поправка 2 ведущей, 01.12); у надетого
        свой шаг (кость; руна «Нужд» в свободное гнездо — после неё, задание 6) — «Держать» с ним, шанс новой базы — в той
        же строке (решение ведущей, задание 8, раздел 9). Скипетр: «+3» лучше надетого «+2» бывает с ур. предмета 55; у
        надетого свой шаг — кость.
        Место — одно и только из тех, куда герой может войти сейчас (проверка ведущей сессии: герою на T1 называлось
        «карты T7»): зоны маршрута до его шага и из его лога, тиры карт до старшего, где он был (здесь T8); шанс
        одинаков — место там, где герой сейчас. Числа плана («от +3» к «Клирфеллу») в цель не идут."""
        d = self.desk()
        self.assertEqual(d.reach()[1], 8)
        rows = {r['slot']: r for g in d.slots(itemcopy.slot_rows(self.app.view())).values() for r in g}
        body = rows['body']
        self.assertEqual((body['group'], PAIR.sub('', str(body['base']))), ('keep', 'Нечестивое облачение'))
        f = body['facts'][0]
        self.assertEqual((f['kind'], f['mixed'], f['dir'], f['words'], str(f['kindText'])),
                         ('base', True, 1, None, 'база ближе к плановой: ES · на надетом AR/ES'))
        self.assertEqual((str(body['where']['name']), str(body['where']['odds'])), ('карты T8', 'лучше надетого · 3,2%'))
        self.assertEqual((body['next']['act'], [s['act'] for s in body['steps']]), ('bone', ['bone', 'rune']))
        weapon = rows['weapon']
        key = weapon['facts'][0]
        self.assertEqual((weapon['group'], key['kind'], key['min'], key['worn'], str(key['aim'])),
                         ('keep', 'key', 3, 2, 'уровень умений приспешников от +3'))
        w = weapon['where']
        # старшая пара сфер даёт на T1–T8 один шанс: место — где герой сейчас, тиры ниже — серой строкой «так же»
        # (задание 17, правило Ж); Чернолесье (зона кампании) герою, который вошёл в карты, не место
        self.assertEqual((w['kind'], str(w['name']), str(w['odds'])), ('maps', 'карты T8', 'лучше надетого · 2,5%'))
        self.assertEqual((weapon['next']['act'], [s['act'] for s in weapon['steps']]), ('bone', ['bone']))
        # тиров выше старшего, где герой был, нет нигде (и когда шанс там лучше)
        for r in rows.values():
            name = str((r['where'] or {}).get('name') or '')
            if name.startswith('карты T'):
                self.assertLessEqual(int(name.split('T')[-1]), 8, r['slot'])
        # доступного места нет — «—», а уровень места впереди — lo
        page = craftplan.page_of(self.cat, d.game.base('Rattling Sceptre'))
        d._reach = (set(), None)
        none = d.place(page, lambda m: d.game.gives(m, 'minion_level', 3), None, 1)
        self.assertEqual((none['kind'], none['name'], none['odds']), ('none', '—', None))
        self.assertEqual(none['lo'], next(a['level'] for a in self.cat['areas'].values() if PAIR.sub('', str(d.game.name(a.get('name') or ''))) == 'Чернолесье'))

    def test_answers_of_the_copy_line(self):
        """Строка о крафте — один ответ: белая база (мерка голой базы — фактом «на базе», заход 5; что ловить и шанс),
        следующий шаг (дыра, которую предмет откроет, — фактом при нём, заход 4), дыра в стате с пределом, когда шага
        нет, осквернённый предмет."""
        c = self.cat

        def line(text):
            self.assertTrue(self.app.take_copy(text, ts=200.0))
            with self.app.cond:
                row = self.app.view()['copy']['rows'][0]
            return row['craftLine'], row['verdict']
        robe = lambda rarity, name, mods=(), props=('Энергетический щит: 171',), extra=(): item_text(   # noqa: E731
            'Нательные доспехи', rarity, name, 'Нечестивое облачение' if rarity == 'Редкий' else None, props=list(props),
            mods=list(mods), extra=extra)
        # правило автора 30.12.2026: шанс ниже 20% — «Продать», и шанс назван
        no, _ = line(robe('Обычный', 'Нечестивое облачение', props=('Энергетический щит: 170',)))
        self.assertEqual((no['kind'], no['hold'], str(no['answer']), str(no['why'])),
                         ('no', 'sell', 'Не нужно', 'почти так же: +1%, но дух 164 → 128 · шанс синими сферами 6,5%'))
        with mock.patch.object(craftdesk, 'DEAR_FLOOR', 0.001):         # будь этого шанса довольно
            yes, _ = line(robe('Обычный', 'Нечестивое облачение'))
        # не надетый, шапка «ХУЖЕ»: «Оставить / Продать» с задания 23 — мерой окна (keep_word: после своего верного шага
        # против надетого после его шага); задание 24: верного пути нет, а синие сферы могут сделать мантию лучше надетого
        # («дух от +30») — «Попробовать N%»: средства по порядку и строки «если выпадет» (hold_word — мера окна)
        self.assertEqual((yes['kind'], yes['hold'], str(yes['answer']), str(yes['why'])),
                         ('next', 'try', 'Попробовать 6,5%',
                          'сейчас почти так же: +1%, но дух 164 → 128 · синими сферами и сущностью может стать лучше на 5% и больше'))
        labels = [str(r['label']) for r in yes['rows']]
        # задание 25: одна следующая сфера (обычная: старшие ступени попыток не сокращают), за ней — «если выпадет»
        self.assertEqual(labels[:2], ['зачем', 'дальше'])
        self.assertTrue(labels[2:] and set(labels[2:]) == {'если выпадет'}, labels)
        self.assertEqual([PAIR.sub('', str(r['text'])) for r in yes['rows'][1:2]], ['Сфера превращения'])
        self.assertTrue(str(yes['rows'][2]['text']).startswith('дух от +'), yes['rows'][2])
        # та же база, что надета, чуть крепче (энергощит 92 против 90): чистая база слота (Чародейская тиара, 97) после своих
        # верных шагов — «то же» по мере, и ловля идёт против надетого (поправка 1 ведущей к остановке 1): «+2» на ней лучше «+1»
        with mock.patch.object(craftdesk, 'DEAR_FLOOR', 0.001):
            same, _ = line(item_text('Шлемы', 'Обычный', 'Тиара волшебника', props=['Энергетический щит: 92']))
        # задание 24: верного пути нет, а синие сферы могут положить уровень умений приспешников — «Попробовать N%»;
        # задание 25: Большая (дешёвая: падает и Совершенная; предмету 66-го уровня она не считается) сокращает попытки —
        # шанс её ступени
        self.assertEqual((same['kind'], str(same['answer']), str(same['why'])),
                         ('next', 'Попробовать 1,5%', 'сейчас хуже надетого · синими сферами и сущностью может стать лучше на 5% и больше'))
        nxt, _ = line(robe('Волшебный', 'Одухотворённое Нечестивое облачение', [mod_text(c, 'IncreasedSpirit7', 55)]))
        # синий лучше надетого — не база, а предмет в работе (заход 3): дешёвый шаг на стоящую свободную сторону — раньше
        # сущности (задание 8, раздел 3.3), старшей ступенью, что предмету годится (задание 45: Совершенная — с порога 70,
        # предмет ниже); дыра — фактом
        self.assertEqual((nxt['kind'], PAIR.sub('', str(nxt['answer'])), str(nxt['why'])),
                         ('next', 'Дальше: Большая сфера усиления',
                          'поймать сопротивление огню, холоду или молнии от 26% · 32% · если надеть сейчас — не хватит: холод -60 из 75'))
        # жёлтый лучше надетого со свободными местами: шаг этого предмета — первым, дыра — фактом при нём, без средства
        grow, verdict = line(robe('Редкий', 'Сумрачный покров', [mod_text(c, 'IncreasedSpirit7', 55)],
                                  props=['Энергетический щит: 171'], extra=[['Гнезда: S']]))
        self.assertEqual((verdict, grow['kind']), ('better', 'next'))
        self.assertTrue(str(grow['why']).endswith(' · если надеть сейчас — не хватит: холод -60 из 75'), grow['why'])
        self.assertNotIn('закрыть', str(grow['why']))
        # окно под «НАДЕТЬ» говорит о нехватке всегда — и о предмете, у которого есть шаг: сопротивления внутри «Живучести героя», и
        # строка холода сама не горит. Не роняет предмет ничего — нет и строки
        with self.app.cond:
            short = self.app.view()['copy']['rows'][0]['answer']['hole']
        self.assertEqual(str(short['text']), 'Не хватит: холод -60 из 75')
        # руну не предлагает: окно и так судит с лучшими рунами в гнёздах
        self.assertTrue(PAIR.sub('', str(short['why'])).startswith('закрыть: Большая сущность таяния на синий предмет · +31–35% · наверняка'), short['why'])
        # мест нет — шага нет: ответ о дыре прежний, целиком, с тем, чем закрыть
        full = [mod_text(c, 'IncreasedSpirit7', 55), mod_text(c, 'LocalIncreasedEnergyShieldPercent5', 74, how='Ремесленное '),
                mod_text(c, 'IncreasedMana5'), mod_text(c, 'Intelligence5'), mod_text(c, 'FireResist4'), mod_text(c, 'LightningResist4')]
        hole, verdict = line(robe('Редкий', 'Сумрачный покров', full, props=['Энергетический щит: 297'], extra=[['Гнезда: S']]))
        self.assertEqual(verdict, 'better')
        self.assertEqual((hole['kind'], str(hole['answer'])), ('hole', 'Не хватит: холод -60 из 75'))
        self.assertTrue(PAIR.sub('', str(hole['why'])).startswith('закрыть: Большая сущность таяния на синий предмет · +31–35% · наверняка'),
                        hole['why'])
        stop, _ = line(robe('Редкий', 'Сумрачный покров', [mod_text(c, 'IncreasedSpirit7', 55)], extra=[['Осквернено']]))
        self.assertIn(stop['kind'], ('stop', 'next', 'hole'))

    def test_a_craft_page_that_was_not_counted(self):
        """Счёт «Крафта» упал: странице — слова программы, а журналу — что это было и где."""
        with self.app.cond, mock.patch.object(craftdesk.Desk, 'needs', side_effect=KeyError('goals')), \
                contextlib.redirect_stdout(io.StringIO()) as said:
            data = self.app.craft_view('ru')
        self.assertEqual(data['error'], 'ошибка программы — подробности в журнале программы')
        self.assertRegex(said.getvalue(), r"^craft not computed: KeyError: 'goals' \(server\.py:\d+ craft_view\)\n$")

    def test_on_the_table_a_found_item_better_than_worn(self):
        """На столе — последний скопированный предмет (задание 31: найденный — ответ окна, found). Синий с духом лучше
        надетого — «НАДЕТЬ»: шагов у ответа нет, «Сейчас» нет (после «Надеть» шаг покажет «Верстак» надетого); «дальше» —
        путь ядра от самого предмета: Большая сфера усиления (задание 45: Совершенная предмету ниже 70-го уровня не
        годится), сущность, ребро; подсказок в клетках нет — они от шагов
        ответа. Жёлтый с духом и энергощитом лучше надетого — так же: «дальше» начинается костью."""
        c = self.cat
        self.assertTrue(self.app.take_copy(item_text('Нательные доспехи', 'Волшебный', 'Одухотворённое Нечестивое облачение',
                                                     props=['Энергетический щит: 171'], mods=[mod_text(c, 'IncreasedSpirit7', 55)]), ts=300.0))
        with self.app.cond:
            data = self.app.craft_view('ru')
        t = data['table']
        self.assertEqual((t['slot'], t['rarity'], t['worn']), ('body', 'magic', False))
        self.assertEqual((t['found']['kind'], str(t['found']['why'])), ('wear', 'лучше надетого'))
        self.assertNotIn('step', t)
        self.assertEqual([PAIR.sub('', str(x)) for x in i18n.render(t['next'], 'ru')],
                         ['Большая сфера усиления', 'Большая сущность улучшения', 'Сохранившееся ребро'])
        self.assertEqual([c2['kind'] for c2 in t['cells']['P']], ['rare', 'free', 'free'])
        self.assertEqual([c2['kind'] for c2 in t['cells']['S']], ['free', 'free', 'free'])
        rare = item_text('Нательные доспехи', 'Редкий', 'Сумрачный покров', 'Нечестивое облачение', props=['Энергетический щит: 297'],
                         mods=[mod_text(c, 'IncreasedSpirit7', 55), mod_text(c, 'ColdResist4', 23)]
                         + [mod_text(c, 'LocalIncreasedEnergyShieldPercent5', 74, how='Ремесленное ')])
        self.assertTrue(self.app.take_copy(rare, ts=400.0))
        with self.app.cond:
            t = self.app.craft_view('ru')['table']
        self.assertEqual((t['found']['kind'], 'step' in t), ('wear', False))
        self.assertEqual(PAIR.sub('', str(i18n.render(t['next'], 'ru')[0])), 'Сохранившееся ребро')
        # шанс с предзнаменованием и без — одной меркой: та же цель (строки верхнего класса), те же занятые группы, тот
        # же порог (шаг ядра)
        d = self.desk()
        step = d.core.answer('body', d.keys['body'], self.app.copied)['step']
        side = next(o for o in d.omens(step) if str(o['does']) in ('только префикс', 'только суффикс'))
        self.assertEqual((side['p'], side['p0']), (step['pTop'], step['p0']))
        self.assertLessEqual(step['p0'], step['pTop'])

    def test_omen_chances_differ_only_by_side(self):
        """Шанс с предзнаменованием стороны и без него — одной меркой (проверка ведущей сессии: «1 из 3 костей (без него
        1 из 28)» при настоящем «без него 1 из 4»): та же цель шага, те же занятые группы, тот же порог уровня свойства;
        пара отличается только стороной. У возвышения без предзнаменования свойство ложится на любую свободную сторону;
        у кости сторону задаёт случай (вики, заход 4): доля стороны по весу наборов свободных сторон × шанс на ней."""
        c = self.cat
        d = self.desk()
        text = item_text('Нательные доспехи', 'Редкий', 'Сумрачный покров', 'Нечестивое облачение', props=['Энергетический щит: 297'],
                         mods=[mod_text(c, 'IncreasedSpirit7', 55), mod_text(c, 'ColdResist4', 23)]
                         + [mod_text(c, 'LocalIncreasedEnergyShieldPercent5', 74, how='Ремесленное ')])
        self.assertTrue(self.app.take_copy(text, ts=600.0))
        item = self.app.copied
        key = d.keys['body']
        thing, page, st = d.core.parts(item)
        ilvl = thing['ilvl']
        # задание 43: у возвышения цель на обеих свободных сторонах — один шаг без предзнаменования стороны: куда ляжет,
        # шанс по весу всего набора
        both = [s for s in d.core.answer('body', key, item)['steps'] if s['act'] == 'exalt']
        self.assertEqual([(s['side'], s['tool'][1]) for s in both], [(None, None)])
        self.assertEqual({r['side'] for r, _g in both[0]['aim']}, {'P', 'S'})
        every = {r['id'] for r, _g in both[0]['aim']}
        self.assertAlmostEqual(both[0]['p'], craftplan.chance(craftplan.pool(page, ilvl, None, st['taken'], both[0].get('lvl') or 0),
                                                              lambda m: m['id'] in every), places=12)
        real = craftdesk.craftcore.Core.aim

        def aim(core, slot, key_, it, side, *a, **k):
            # цель префикса у возвышения убрана подменой: сфера легла бы туда мусором — предзнаменование стороны нужно
            got = real(core, slot, key_, it, side, *a, **k)
            return [] if k.get('act') == 'exalt' and side == 'P' else got
        d = self.desk()
        with mock.patch.object(craftdesk.craftcore.Core, 'aim', aim):
            steps = d.core.answer('body', key, item)['steps']
        seen = set()
        # шаги ядра на суффикс: возвышение и кость — их шанс на строки верхнего класса цели с предзнаменованием и без
        for s in steps:
            if s['act'] not in ('exalt', 'bone') or s.get('side') != 'S' or s['act'] in seen:
                continue
            s = d.core.detail(dict(s), 'body', key, item)
            if s.get('p0') is None:
                continue
            seen.add(s['act'])
            top = min(g['cls'] for _r, g in s['aim'])
            ids = {r['id'] for r, g in s['aim'] if g['cls'] == top}
            aim = lambda m, ids=ids: m['id'] in ids          # noqa: E731
            lvl = s.get('lvl') or 0
            if s['act'] == 'exalt':
                want = (craftplan.chance(craftplan.pool(page, ilvl, 'S', st['taken'], lvl), aim),
                        craftplan.chance(craftplan.pool(page, ilvl, None, st['taken'], lvl), aim))
            else:
                p1 = craftplan.reveal(c, page, ilvl, 'S', st['taken'], aim, lvl, 0)
                want = (p1, craftplan.side_share(page, ilvl, 'S', st['taken'], lvl, ('P', 'S')) * p1)
            self.assertEqual((s['pTop'], s['p0']), want, s['act'])
            self.assertLess(s['p0'], s['pTop'])
            side = next(o for o in d.omens(s) if str(o['does']) == 'только суффикс')
            self.assertEqual((side['p'], side['p0']), want)
        self.assertEqual(seen, {'exalt', 'bone'})

    def test_same_words_with_and_without_an_omen_are_not_printed(self):
        """Предзнаменование, с которым шанс читается так же, как без него («31%» и «31%»), программа не называет вовсе
        (слово ведущей, заход 6): ни строкой «＋», ни в «Дальше: … + …» — путь шагов убирает его из шага."""
        d = self.desk()
        omen = (craftplan.rules(self.cat).get('omens') or {}).get('exalt', {}).get('S')
        s = {'act': 'exalt', 'side': 'S', 'tool': ['Exalted Orb', omen], 'p': 0.312, 'pTop': 0.312, 'p0': 0.308,
             'by': [(1, ['res_fire'], 0.312)], 'aim': []}
        self.assertEqual(d.omens(s), [])
        self.assertEqual(d.quiet(s)['tool'], ['Exalted Orb'])
        self.assertNotIn('Предзнаменование', str(d.step_row(s)['tool']))
        echo = {'act': 'bone', 'side': 'P', 'tool': ['Preserved Rib', 'Omen of Sinistral Necromancy'], 'p': 0.995, 'pTop': 0.995,
                'p0': 0.4, 'p2': 1.0, 'echo': 'Omen of Abyssal Echoes', 'by': [(1, ['es'], 0.995)], 'aim': []}
        quiet = d.quiet(echo)
        self.assertEqual((quiet['tool'][1], quiet['echo']), ('Omen of Sinistral Necromancy', None))
        self.assertEqual([PAIR.sub('', str(o['name'])) for o in d.omens(echo)], ['Предзнаменование некромантии левши'])
        o = d.omens(dict(s, pTop=0.47, p0=0.248))[0]
        self.assertEqual((str(o['odds']), str(o['odds0'])), ('47%', '25%'))

    def test_no_plan_deadline_in_craft(self):
        """Срока плана в крафте нет: ни срока, ни этапа, ни «по плану нужно N» — ни в режиме, ни в строке окна."""
        self.assertTrue(self.app.take_copy(item_text('Скипетры', 'Обычный', 'Гремящий скипетр', ilvl=56), ts=500.0))
        with self.app.cond:
            text = json.dumps(self.app.craft_view('ru'), ensure_ascii=False, default=str)
            text += json.dumps([r.get('craftLine') for r in self.app.view()['copy']['rows']], ensure_ascii=False, default=str)
        for word in ('срок', 'не позже', 'по плану нужно', 'Клирфелл', 'этап'):
            self.assertNotIn(word, text)

    def test_english_page_has_no_russian(self):
        """По-английски — ни слова по-русски (кроме строк самого предмета: они на языке клиента игры)."""
        self.assertTrue(self.app.take_copy(item_text('Нательные доспехи', 'Волшебный', 'Одухотворённое Нечестивое облачение',
                                                     props=['Энергетический щит: 171'], mods=[mod_text(self.cat, 'IncreasedSpirit7', 55)]),
                                           ts=600.0))
        with self.app.cond:
            data = json.loads(self.app.craft_json('en'))
            view = json.loads(self.app.view_json('en'))
        for g in data['slots'].values():
            for r in g:
                r.pop('cells', None)
                r.pop('worn', None)
        data['table'].pop('cells', None)
        for k in ('name', 'base', 'plans', 'runs'):
            data['table'].pop(k, None)
        # ответ окна (задание 31): «вместо …» и «не в счёт» — имена и строки предметов на языке клиента игры
        for k in ('vs', 'offs'):
            (data['table'].get('found') or {}).pop(k, None)
        data.pop('plans', None)
        data.pop('runs', None)
        text = json.dumps(data, ensure_ascii=False) + json.dumps([r.get('craftLine') for r in view['copy']['rows']], ensure_ascii=False)
        self.assertFalse(i18n.CYR.search(text), i18n.CYR.findall(text)[:5])


class FoundTableTest(DeskCase):
    """Задание 31 (данные «Верстака», бриф, раздел 2в): у найденного предмета «Верстак» отдаёт found — ответ окна строки,
    что выбрало окно (row.answer, той же функцией), и после того, как окно ушло; «Сейчас» (step) нет; pick и later — первого
    шага на удачу из шагов ответа, next — путь ядра после шагов ответа, подсказки клеток — из шагов ответа. Надетый — как
    прежде."""

    BLUE = None

    def copy_table(self, text, ts):
        self.assertTrue(self.app.take_copy(text, ts=ts))
        with self.app.cond:
            view = self.app.view('ru')
            t = self.app.craft_view('ru', view)['table']
        cp = view['copy']
        row = next(r for r in cp['rows'] if r['row'] == cp['pick'])
        self.said = cp['answer']
        return t, row

    def window_found(self, row):
        """Каким должен быть found (поправка ведущей к договору данных): ответ строки окна, а слово, шанс, причина и
        «решает» — ответа окна (cp.answer)."""
        out = dict(row['answer'], kind=self.said['kind'], why=self.said['why'], by=self.said.get('by'))
        out.update({k: self.said[k] for k in ('odds', 'oddsText') if k in self.said})
        return out

    @staticmethod
    def same(a, b):
        return json.dumps(i18n.render(a, 'ru'), ensure_ascii=False, default=str, sort_keys=True) == \
            json.dumps(i18n.render(b, 'ru'), ensure_ascii=False, default=str, sort_keys=True)

    def test_found_is_the_window_answer_also_after_the_window(self):
        """Синяя мантия с духом (задание 30: «оставить», сфера и сущность): found — тот же объект, что ответ строки окна;
        окно ушло (минута копии), предмет на столе — found тот же по содержанию (тот же расчёт той же функцией)."""
        text = item_text('Нательные доспехи', 'Волшебный', 'Одухотворённое Нечестивое облачение', props=['Энергетический щит: 171'],
                         mods=[mod_text(self.cat, 'IncreasedSpirit1')])
        t, row = self.copy_table(text, 300.0)
        self.assertTrue(self.same(t['found'], self.window_found(row)))
        before = t['found']
        with self.app.cond:
            self.assertTrue(self.app.expire_copy(now=10 ** 10))
            self.app._bump(copy=True)
            view = self.app.view('ru')
            self.assertIsNone(view['copy'])
            t2 = self.app.craft_view('ru', view)['table']
        self.assertTrue(self.same(t2['found'], before))
        self.assertNotIn('step', t2)

    def test_a_kept_blue_on_the_table(self):
        """«Оставить» синей мантии с духом: шаги ответа — Большая сфера усиления (задание 45: Совершенная — с порога 70,
        мантия ниже), потом сущность улучшения; «Сейчас» нет; «что брать» — у сферы; клетки — сфера в суффиксе «→ цель · шанс» и
        исход сущности в префиксе словами окна. Щита на надетом 90: мантия хуже его, пока без сущности."""
        self.wear(item_text('Нательные доспехи', 'Редкий', 'Сумрачная броня', 'Ратное облачение',
                            props=['Броня: 150', 'Энергетический щит: 90'], extra=[['Гнезда: S S'], ['+14% к сопротивлению холоду (rune)']],
                            mods=[mod_text(self.cat, 'IncreasedSpirit2', 36), mod_text(self.cat, 'IncreasedLife5'),
                                  mod_text(self.cat, 'ColdResist4', 23)]))
        text = item_text('Нательные доспехи', 'Волшебный', 'Одухотворённое Нечестивое облачение', props=['Энергетический щит: 171'],
                         mods=[mod_text(self.cat, 'IncreasedSpirit1')])
        t, _row = self.copy_table(text, 300.0)
        f = i18n.render(t['found'], 'ru')
        self.assertEqual((f['kind'], [(x.get('n'), PAIR.sub('', str(x['tool']))) for x in f['step']['tools']]),
                         ('keep', [(1, 'Большая сфера усиления'), (2, 'Большая сущность улучшения')]))
        self.assertNotIn('step', t)
        self.assertEqual(str(i18n.render(t['pick'], 'ru')['head']), 'Что из выпавшего полезно — сверху лучшее')
        cells = {s: [(c['kind'], str(c.get('text') or ''), str(c.get('odds') or '')) for c in i18n.render(t['cells'][s], 'ru')] for s in 'PS'}
        self.assertEqual(cells['S'][0], ('now', 'поймать сопротивление огню, холоду или молнии от 26%', '32%'))
        self.assertEqual(cells['P'][1], ('next', 'энергетический щит 68–79%', 'наверняка'))

    def test_a_sold_item_has_only_its_word(self):
        """«Продать» — слово и причина; ни «что брать», ни «позже», ни «дальше», ни подсказок в клетках."""
        text = item_text('Нательные доспехи', 'Волшебный', 'Нечестивое облачение', props=['Энергетический щит: 171'],
                         mods=[mod_text(self.cat, 'IncreasedLife1')])
        t, row = self.copy_table(text, 300.0)
        self.assertEqual((t['found']['kind'], str(t['found']['why'])),
                         ('sell', 'почти так же: +2%, но дух 164 → 128 · префикс занят — дух здесь не появится'))
        self.assertTrue(self.same(t['found'], self.window_found(row)))
        self.assertEqual(t.get('wear'), row.get('wear'))
        for k in ('step', 'pick', 'later', 'next'):
            self.assertNotIn(k, t)
        self.assertFalse([c for s in 'PS' for c in t['cells'][s] if c['kind'] in ('now', 'next')])

    def test_a_worn_item_keeps_its_table(self):
        """Надетый предмет (задание 35): «Верстак» — блок окна надетого (t.own — тот же объект, что ответ окна о нём), found
        нет, «Сейчас» нет — это шаг блока."""
        worn = item_text('Нательные доспехи', 'Редкий', 'Сумрачная броня', 'Ратное облачение',
                         props=['Броня: 150', 'Энергетический щит: 50'], extra=[['Гнезда: S S'], ['+14% к сопротивлению холоду (rune)']],
                         mods=[mod_text(self.cat, 'IncreasedSpirit2', 36), mod_text(self.cat, 'IncreasedLife5'),
                               mod_text(self.cat, 'ColdResist4', 23)])
        self.assertTrue(self.app.take_copy(worn, ts=300.0))
        with self.app.cond:
            t = self.app.craft_view('ru')['table']
        self.assertTrue(t['worn'])
        self.assertNotIn('found', t)
        self.assertNotIn('step', t)
        with self.app.cond:
            v = self.app.view('ru')
            t = self.app.craft_view('ru', v)['table']
        self.assertIs(t['own'], v['copy']['answer'])
        self.assertEqual(t['own']['mode'], 'worn')


class PlaceRulesTest(DeskCase):
    """Задание 17: место «Ловить» даёт то, что строка называет (заметка автора 02.12: «многие вещи рекомендуют ловить на
    карте Берег реки… на эту карту нельзя попасть… в первом акте не может быть поясов с 2 слотами»). Герой в кампании:
    маршрут — Берег реки (G1_1), Клирфелл (G1_2), Чернолесье (P1_3), Волчья крепость (P1_5)."""
    LEVELS = {'G1_1': 1, 'G1_2': 5, 'P1_3': 55, 'P1_5': 58}

    def campaign(self, d, pos, ilvl=58):
        """Герой на шаге pos маршрута: войти можно в зоны до его шага (их уровни — как в логе), предметы падают ур. ilvl."""
        steps = d.plan['steps']
        d.levels = {c: lv for c, lv in self.LEVELS.items() if any(s.get('zone') == c for s in steps[:pos + 1])}
        d.ilvl, d.pos, d._reach, d._catch = ilvl, pos, None, {}
        return d

    def name(self, code):
        return craftdesk.zone_name(self.cat, code, 'ru')

    def test_the_place_is_for_the_base_the_row_names(self):
        """А: место ищется для базы, которую строка называет (её уровень выпадения): «Кольцо с рубином» падает с 8-го —
        Клирфелл (ур. 5) ему не место, хоть кольца там и падают; младший уровень набора баз — только у «любая база»."""
        d = self.campaign(self.served(), 1)
        sb = d.slot_base('ring')
        ruby = d.game.base('Ruby Ring')
        any_low = min(b.get('level') or 1 for b in sb['bases'])
        self.assertLess(any_low, 5)
        self.assertGreater(ruby['level'], 5)
        bare = dict(sb, fact=None, named=False)
        worn = {'base_en': 'Ruby Ring', 'cls_id': 'Ring', 'mods': []}
        self.assertEqual(d.place_low(bare, None, None, [])[0], any_low)                                     # «любая база»
        self.assertEqual(d.place_low(bare, worn, {'sure': True, 'base': ruby}, [])[0], ruby['level'])       # новая база наверняка
        self.assertEqual(d.place_low(bare, worn, {'sure': False, 'base': ruby}, [])[0], any_low)            # ловля: «любая база»
        self.assertEqual(d.place_low(bare, worn, None, [], worn_base=True)[0], ruby['level'])                # база пути «Нужд»
        self.assertEqual(d.place_low(dict(sb, named=True, base=ruby), None, None, [])[0], ruby['level'])    # база плана
        page = sb['page']
        self.assertEqual(str(d.place(page, None, None, any_low)['name']), self.name('G1_2'))
        none = d.place(page, None, None, ruby['level'])
        self.assertEqual((none['kind'], none['lo']), ('none', self.cat['areas']['P1_3']['level']))

    def test_the_named_tier_lands_on_the_item_of_the_place(self):
        """Б: у строки с ключом «от N» место не ниже уровня свойства младшей ступени, что даёт «от N» (их перчатки:
        «энергощит от +80» ложится с 60-го — «Воды Хаталя» 59-го уровня места не дают); так же у порога нужды на удачу (у
        сущности он наверняка) и у «до N» роста слота."""
        d = self.campaign(self.served(), 3)
        sb = d.slot_base('amulet')
        page = sb['page']
        tiers = [(m['lvl'], r) for m in page['normal'] for r in [d.game.span(m, 'minion_level')] if r and r[0] is not None]
        two = min(lv for lv, r in tiers if r[0] >= 2)
        any_low = min(b.get('level') or 1 for b in sb['bases'])
        self.assertGreater(two, max(any_low, min(lv for lv, _r in tiers)))
        bare = dict(sb, fact=None, named=False)
        self.assertEqual(d.place_low(bare, None, None, [{'kind': 'key', 'stat': 'minion_level', 'min': 2}])[0], two)
        need = {'kind': 'need', 'stat': 'minion_level', 'min': 2}
        self.assertEqual(d.place_low(bare, None, None, [need])[0], two)
        self.assertEqual(d.place_low(bare, None, None, [dict(need, how='essence')])[0], any_low)
        self.assertEqual(d.tier_from(page, 'minion_level', lo=2), two)
        top = max(r[1] for lv, r in tiers if lv <= 58)
        self.assertEqual(d.tier_from(page, 'minion_level', hi=top), min(lv for lv, r in tiers if r[1] >= top))
        self.assertIsNone(d.tier_from(page, 'minion_level', lo=99))
        # места ниже — не места этой строки, и когда шанс там выше
        zone = lambda code, lv, order, p: {'kind': 'zone', 'code': code, 'level': lv, 'order': order, 'ok': True, 'p': p}  # noqa: E731
        d.spots = lambda page, pred, side, low: [c for c in (zone('G1_2', 5, 1, 0.5), zone('P1_3', 55, 2, 0.1)) if c['level'] >= low]
        self.assertEqual(str(d.place(page, lambda m: True, None, 1)['name']), self.name('P1_3'))
        self.assertEqual(str(d.place(page, lambda m: True, None, two)['name']), self.name('P1_3'))

    def test_a_sure_row_is_where_the_hero_plays(self):
        """В: строке без условия ловли (база наверняка) — где герой играет сейчас: зона его шага; база там не падает или
        его шаг в городе — старшее доступное место, при равных — ближе к герою по маршруту; «нижний край» к ней не
        применяется. Строке с условием ловли — то же место первым (правило Ж)."""
        d = self.campaign(self.served(), 3)
        zone = lambda code, lv, order, p=1.0: {'kind': 'zone', 'code': code, 'level': lv, 'order': order, 'ok': True, 'p': p}  # noqa: E731
        d.spots = lambda page, pred, side, low: [c for c in (zone('G1_2', 5, 1), zone('P1_3', 55, 2), zone('P1_5', 58, 3))
                                                 if c['level'] >= low]
        d.here = lambda: (None, {'P1_3'})
        self.assertEqual(str(d.place(None, None, None, 1)['name']), self.name('P1_3'))      # его зона, хоть есть и старше
        self.assertEqual(str(d.place(None, None, None, 56)['name']), self.name('P1_5'))     # база там не падает — старшее
        d.here = lambda: (None, {'G1_town'})
        self.assertEqual(str(d.place(None, None, None, 1)['name']), self.name('P1_5'))      # шаг в городе — старшее
        d.pos = 2
        d.spots = lambda page, pred, side, low: [zone('G1_2', 58, 0), zone('P1_5', 58, 3)]
        self.assertEqual(str(d.place(None, None, None, 1)['name']), self.name('P1_5'))      # равные — ближе к герою
        d.spots = lambda page, pred, side, low: [zone('G1_2', 5, 1, 0.5), zone('P1_3', 55, 2, 0.3)]
        d.here = lambda: (None, {'P1_3'})
        spot = d.place(None, lambda m: True, None, 1)                                       # с ловлей — тоже его зона
        self.assertEqual(str(spot['name']), self.name('P1_3'))

    def test_a_zone_without_return_is_not_a_place(self):
        """Г: зона без возврата (knowledge/no-return.json: «Берег реки» — слова автора, лог 52 героев) — не место ловли, и
        когда герой в ней был; Desk без справочника — как прежде. Запись без источника не в счёт, битый файл — пусто."""
        d = self.campaign(self.served(), 1)
        self.assertIn('G1_1', d.no_return)
        page = d.slot_base('ring')['page']
        self.assertEqual([c.get('code') for c in d.spots(page, None, None, 1) if c['ok']], ['G1_2'])
        bare = self.campaign(self.desk(), 1)
        self.assertEqual([c.get('code') for c in bare.spots(page, None, None, 1) if c['ok']], ['G1_1', 'G1_2'])
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'no-return.json'
            p.write_text(json.dumps({'areas': {'G1_1': {'source': 'слова автора'}, 'G1_2': {}, 'G1_3': 'да'}}), encoding='utf-8')
            self.assertEqual(gamedata.no_return(p), frozenset({'G1_1'}))
            p.write_text('{', encoding='utf-8')
            self.assertEqual(gamedata.no_return(p), frozenset())
            self.assertEqual(gamedata.no_return(Path(tmp) / 'нет.json'), frozenset())

    def test_a_belt_is_not_sought_where_it_has_fewer_charm_slots(self):
        """Д: новый пояс не ищется там, где у него ячеек оберегов бывает меньше, чем на надетом (poe2wiki, Belt: уровень
        предмета 1–29 — одна, 30–59 — до двух, 60+ — до трёх; правила игры beltCharmSlots), а в «Поиске» — серой строкой
        словами игры в форме порогов страницы: «ячейки для оберегов от 2» (дополнение 1 ведущей). Число на надетом — по
        строке игры на языке клиента; название на языке страницы — из строки игры (num_charm_slots), не переводом."""
        self.assertEqual(self.cat['rules']['beltCharmSlots'], {'1': 1, '2': 30, '3': 60})
        self.wear(item_text('Пояса', 'Редкий', 'Проба', 'Длинный пояс', ilvl=54,
                            mods=[mod_text(self.cat, 'IncreasedLife1')],
                            extra=[['15(15-20)% увеличение длительности эффекта оберега (implicit)',
                                    'Имеет 2(1-2) ячейки для оберегов (implicit)']]))
        d = self.campaign(self.served(), 1)
        belt = d.worn[d.keys['belt']]['item']
        self.assertEqual(d.charm_slots(belt), 2)
        self.assertEqual(d.charm_slots({'lang': 'en', 'mods': [{'shapes': ['Has # Charm Slots'], 'values': [[3]]}]}), 3)
        self.assertIsNone(d.charm_slots({'lang': 'ru', 'mods': []}))
        self.assertEqual([d.charm_from(n) for n in (1, 2, 3, 4)], [1, 30, 60, None])
        sb = d.slot_base('belt')
        self.assertEqual(d.place_low(dict(sb, fact=None, named=False), belt, None, []), (30, 2))
        # герой в Клирфелле (ур. 5): пояса там падают, но не с двумя ячейками — места нет, впереди — Чернолесье
        row = {r['slot']: r for g in d.slots(itemcopy.slot_rows(self.app.view())).values() for r in g}['belt']
        self.assertEqual((row['where']['kind'], row['where']['lo']), ('none', self.cat['areas']['P1_3']['level']))
        self.assertEqual([str(g['text']) for g in row['find'].get('grey') or () if g['kind'] == 'charms'], ['ячейки для оберегов от 2'])
        # название — строкой игры на языке страницы, без числа и его счётного слова
        names = {lang: craftdesk.Desk(*self.app._desk_args['ru'], lang=lang).charm_name()
                 for lang in ('ru', 'en', 'de', 'es', 'fr', 'ja', 'ko', 'pt', 'th')}
        self.assertEqual(names, {'ru': 'ячейки для оберегов', 'en': 'Charm Slots', 'de': 'Phiolen-Plätze',
                                 'es': 'espacios para viales', 'fr': 'Emplacements de Charme', 'ja': 'チャームスロット',
                                 'ko': '호신부 슬롯', 'pt': 'espaços de patuá', 'th': 'ช่องของขลัง'})

    def test_the_percent_says_what_it_is(self):
        """Е: процент места подписан — «лучше надетого · 2,5%» (шанс, что новая база станет лучше надетого любой
        строкой). Строки, где процента места нет (база наверняка), — без подписи. Шанс ключа «шанс N%» был у прежней
        строки «Поиска» — ушёл с ней (задание 22): шансы строк «Поиска» — у каждой строки сами."""
        d = self.desk()
        rows = {r['slot']: r for g in d.slots(itemcopy.slot_rows(self.app.view())).values() for r in g}
        weapon = rows['weapon']
        w, key = weapon['where'], weapon['facts'][0]
        self.assertEqual((weapon['group'], key['kind'], str(w['odds']), key.get('odds')), ('keep', 'key', 'лучше надетого · 2,5%', None))
        self.assertEqual(str(i18n.render(w['odds'], 'en')), 'better than worn · 2.5%')
        for r in rows.values():
            if r['where'] and r['where'].get('odds') is None:
                self.assertNotIn('лучше надетого', json.dumps(i18n.render(r['where'], 'ru'), ensure_ascii=False), r['slot'])
        # «Менять»: скипетр снят — место на картах
        with self.app.cond:
            self.app.run.worn.pop(herostats.hero_keys(self.app.plan).get('weapon') or 'weapon', None)
            self.app.save_run()
            self.app._bump()
        d = self.desk()
        weapon = {r['slot']: r for g in d.slots(itemcopy.slot_rows(self.app.view())).values() for r in g}['weapon']
        w = weapon['where']
        self.assertEqual((weapon['group'], w['kind']), ('change', 'maps'))

    def test_any_base_when_any_fits(self):
        """Дополнение 3, поправка 5: базу новой вещи наверняка строка называет, только когда годится не всякая база класса,
        что падает герою; годится любая (каждая после верных шагов лучше надетого) — «любая база» без рисунка (пояс
        героя 59-го: все 15 баз). Не годится хоть одна — строка называет базу."""
        self.wear(item_text('Пояса', 'Редкий', 'Проба', 'Длинный пояс', ilvl=54, mods=[mod_text(self.cat, 'IncreasedMana3')],
                            extra=[['15(15-20)% увеличение длительности эффекта оберега (implicit)',
                                    'Имеет 2(1-2) ячейки для оберегов (implicit)']]))
        icons = {b.get('icon') for b in self.cat['bases'].values() if isinstance(b, dict) and b.get('class') == 'Belt' and b.get('icon')}
        d = self.served(icons=icons)
        key = d.keys['belt']
        core = d.after_core()
        item = d.planned_item(key, d.worn[key]['item'])
        self.assertTrue(d.new_base('belt', key, item, core)['sure'])
        self.assertTrue(d.any_base('belt', key, item, core, d.slot_base('belt')))
        belt = {r['slot']: r for g in d.slots(itemcopy.slot_rows(self.app.view())).values() for r in g}['belt']
        self.assertEqual((belt['group'], belt['base']), ('change', None))
        # одна база не годится — строка называет базу слота с рисунком
        d = self.served(icons=icons)
        core = d.after_core()
        wide = lambda a: (a or {}).get('base_en') == 'Wide Belt'                                                                   # noqa: E731
        won, versus = craftcore.Core.won, craftcore.Core.versus
        with (mock.patch.object(craftcore.Core, 'won', lambda core_, slot, k, a, b, **kw: not wide(a) and won(core_, slot, k, a, b, **kw)),
              mock.patch.object(craftcore.Core, 'versus', lambda core_, slot, k, a, b, **kw: 'worse' if wide(a) else versus(core_, slot, k, a, b, **kw))):
            self.assertFalse(d.any_base('belt', key, d.planned_item(key, d.worn[key]['item']), core, d.slot_base('belt')))
            belt = {r['slot']: r for g in d.slots(itemcopy.slot_rows(self.app.view())).values() for r in g}['belt']
        self.assertTrue(belt['base'])

    def test_a_catch_row_starts_where_the_hero_plays(self):
        """Ж (дополнение 2, ответ автора 03.12: «эти 3 процента никогда не окупаются на самом деле, кроме каких-то
        крайних случаев»): у строки с условием ловли первым — место, где герой играет сейчас, как в правиле В, и шанс этого
        места; «лучший шанс первым» и «нижний край» ушли. Серые строки других мест были у прежней строки «Поиска» —
        ушли с ней (задание 22)."""
        d = self.campaign(self.served(), 3)
        zone = lambda code, lv, order, p: {'kind': 'zone', 'code': code, 'level': lv, 'order': order, 'ok': True, 'p': p}  # noqa: E731
        d.here = lambda: (None, {'P1_5'})
        d.spots = lambda page, pred, side, low: [c for c in (zone('G1_2', 5, 1, 0.10), zone('P1_3', 55, 2, 0.083),
                                                              zone('P1_5', 58, 3, 0.071)) if c['level'] >= low]
        spot = d.place(None, lambda m: True, None, 1, with_p=True)
        self.assertEqual((str(spot['name']), str(spot['odds']), spot['p']), (self.name('P1_5'), 'лучше надетого · 7,1%', 0.071))
        # карты: тир героя первым
        tier = lambda t, p: {'kind': 'maps', 'tier': t, 'level': 64 + t, 'order': 10 ** 6 + t, 'ok': True, 'p': p}  # noqa: E731
        d.here = lambda: (9, set())
        d.spots = lambda page, pred, side, low: [tier(t, 0.03 if 3 <= t <= 5 else 0.025) for t in range(1, 10)]
        self.assertEqual(str(d.place(None, lambda m: True, None, 1)['name']), 'карты T9')

    def test_one_fact_once_in_the_worn_answer(self):
        """Окно, ответ надетому (задание 33, А; прежде — дополнение 1 ведущей): у строки «искать» — шанс «Поиска» («один
        из N найденных»), не шанс места ловли («лучше надетого · N%»); в «Не вкладывать: на замену» с шансом сфер строки
        «новая база лучше надетого · N%» нет — один факт один раз, строкой «Поиска»."""
        d = self.desk()
        d.row_of = lambda slot: {'group': 'change', 'where': {'kind': 'zone', 'name': 'Проба'}}
        d.find_of = lambda slot, row=None: {'state': 'odds', 'base': 'Гремящий скипетр', 'lines': [
            {'kind': 'head', 'odds': '0,5%'}, {'kind': 'cond', 'text': 'уровень умений приспешников от +3', 'odds': '0,4%'}]}
        self.assertEqual(str(d.seek_row('weapon')['odds']), '0,5%')
        ans = d.replace_answer('weapon', 0.025)
        self.assertEqual([(str(r['label']), str(r.get('odds'))) for r in ans['rows']], [('искать', '0,5%')])
        self.assertNotIn('лучше надетого', str(ans['why']))
        self.assertNotIn('2,5%', str(ans['why']))


class OwnRollTest(DeskCase):
    """Собственное свойство новой базы — бросок в границах (вопрос автора 2026-11-28: «в данных нет этих значений,
    почему при надевании они есть?»). В данных игры есть границы (кольцо с рубином — огонь 20–30%); число выпадает
    вместе с предметом: на надетом оно написано, у базы, которой ещё нет, известны только границы. Герой — как у
    автора на выходе на карты: огонь 78, холод 75, молния 66; «Кольцо 1» — с сапфиром (холод 21%), «Кольцо 2» — с
    рубином (огонь 29%), на обоих аффиксом молния; пояс держит огонь."""
    slots = RINGS

    def setUp(self):
        super().setUp()
        c = self.cat
        self.wear(ring_text('Кольцо с сапфиром', '+21(20-30)% к сопротивлению холоду', 'Редкий',
                            [mod_text(c, 'LightningResist2')], 'Проба'), 'ring')
        self.wear(ring_text('Кольцо с рубином', '+29(20-30)% к сопротивлению огню', 'Редкий',
                            [mod_text(c, 'LightningResist2')], 'Проба два'), 'ring2')
        self.wear(item_text('Пояса', 'Редкий', 'Проба три', 'Кольчужный ремень', mods=[mod_text(c, 'FireResist4')]))
        self.d = self.author_numbers(self.desk(), res_fire=78, res_cold=75, res_lightning=66)

    def test_the_worn_card_shows_the_worn_item_when_the_needs_bring_a_new_one(self):
        """Вопрос автора 2026-12-14 (кольцо с одним очернённым: «разве можно два очернения?»): «Нужды» отдали место новому
        предмету — карточка надетого «Верстака» показывает и мерит НАДЕТЫЙ: его клетки, его шаг; новый предмет «Нужд» —
        другая вещь, не надетый после шагов (у него пустые места и строка сущности). Строка «Слотов» по-прежнему говорит о
        вещи, что встанет на место (planned_item)."""
        d = self.d
        key = d.keys['ring']
        worn = d.worn[key]['item']
        need = {r['id']: r for r in d.needs()}['res_lightning']
        self.assertEqual((need['fixes'][0]['what'], need['fixes'][0]['key']), ('new', key))
        self.assertIn(key, d._world_new)
        self.assertIs(d.world_item(key, worn), worn)
        self.assertIsNot(d.planned_item(key, worn), worn)
        self.assertIs(d.worn_core(key).worn_of(key), worn)
        t = d.table_card(worn, [{'slot': 'ring'}])
        self.assertTrue(t['worn'])
        filled = [c for side in ('P', 'S') for c in t['cells'][side] if c['kind'] != 'free']
        explicit = [m for m in worn['mods'] if m.get('kind') == 'explicit']
        self.assertEqual(len(filled), len(explicit), t['cells'])
        self.assertFalse([c for c in filled if c.get('how') == 'crafted'], t['cells'])

    def line(self, text, slot):
        """Строка о крафте для скопированного предмета на месте slot — тем же героем с числами автора."""
        self.assertTrue(self.app.take_copy(text, ts=200.0), text)
        with self.app.cond:
            rows = self.app.view()['copy']['rows']
        row = next(r for r in rows if r['slot'] == slot)
        return self.d.answer(slot, self.d.keys.get(slot), self.app.copied, row['verdict']), rows

    def test_the_page_names_the_roll_that_fits(self):
        """Новая та же база считается по нижней границе броска; сколько нужно сверх неё, чтобы замена не открыла дыру, —
        порог: кольцу с сапфиром (надето 21%, холод ровно у предела) — «холод от 21%», кольцу с рубином (надето 29%,
        огонь 78 из 75) — «огонь от 26%». Порог стоит у базы в «Нуждах», в серой строке и в строке слота; первым идёт
        слот, где годится больше бросков. Замена пояса роняет огонь аффикса — это настоящая дыра, не бросок."""
        d = self.d
        ways = {w['slot']: w for w in d.new_item_ways('res_lightning', 9)}
        self.assertEqual([(o['stat'], o['min'], o['lo'], o['hi'], o['worn']) for o in ways['ring']['ownNeed']],
                         [('res_cold', 21, 20, 30, 21)])
        self.assertEqual([(o['stat'], o['min'], o['worn']) for o in ways['ring2']['ownNeed']], [('res_fire', 26, 29)])
        self.assertAlmostEqual(ways['ring']['share'], 10 / 11.0)
        self.assertAlmostEqual(ways['ring2']['share'], 5 / 11.0)
        self.assertNotIn('belt', ways)
        need = {r['id']: r for r in d.needs()}['res_lightning']
        fix = need['fixes'][0]
        self.assertEqual((fix['what'], str(fix['where']), PAIR.sub('', str(fix['base'])), str(fix['own'])),
                         ('new', 'Кольцо 1', 'Кольцо с сапфиром', 'холод от 21%'))
        alt = need['alts'][0]
        self.assertEqual((str(alt['where']), PAIR.sub('', str(alt['base'])), str(alt['own']), alt['lo'], alt['hi']),
                         ('Кольцо 2', 'Кольцо с рубином', 'огонь от 26%', ways['ring2']['lo'], ways['ring2']['hi']))
        rows = {r['slot']: r for g in d.slots(itemcopy.slot_rows(self.app.view())).values() for r in g}
        own, essence = rows['ring']['facts'][:2]
        self.assertEqual((own['kind'], str(own['text']), own['worn'], own['unit']), ('own', 'холод от 21%', 21, '%'))
        self.assertEqual((essence['kind'], essence.get('how')), ('need', 'essence'))
        # слот, которому «Нужды» отдали новый предмет, — «Менять»; строку второго кольца решает мера ядра по настоящим
        # вещам героя (числа автора здесь подменяют только итоги «Нужд»)
        self.assertEqual(rows['ring']['group'], 'change')
        # по-английски порог — без русских слов
        en = self.author_numbers(self.desk('en'), res_fire=78, res_cold=75, res_lightning=66)
        words = i18n.render({r['id']: r for r in en.needs()}['res_lightning']['fixes'][0]['own'], 'en')
        self.assertFalse(i18n.CYR.search(str(words)), words)
        self.assertIn('21%', str(words))

    def test_a_copied_ring_is_judged_by_its_own_roll(self):
        """Скопированное кольцо уже существует — считается его число, а не границы: кольцо с сапфиром 30% и 20% на том
        же месте дают герою холод, разный ровно на 10. Годное кольцо — «Дальше: Сфера превращения» старшей ступени и
        «потом: сущность наверняка»; ответ — мерой ядра (задание 8): прежний ответ «Не хватит … · закрыть: Кольцо с
        сапфиром · холод от 21%» был ветвью цепочки условий и ушёл вместе с ней."""
        sapphire = lambda n: ring_text('Кольцо с сапфиром', '+%d(20-30)%% к сопротивлению холоду' % n)     # noqa: E731
        good, _ = self.line(sapphire(30), 'ring')
        self.assertEqual((good['kind'], PAIR.sub('', str(good['answer']))), ('next', 'Улучшить'))
        self.assertEqual(PAIR.sub('', str(next(r for r in good['rows'] if str(r['label']) == 'дальше')['text'])),
                         'Совершенная сфера превращения')
        then = next(r for r in good['rows'] if str(r['label']) == 'потом')
        self.assertEqual(str(then['odds']), 'наверняка')
        hi = self.app.copied
        low, _ = self.line(sapphire(20), 'ring')
        lo = self.app.copied
        # дыра после пути (раздел 10, поправка 8): после верных шагов холод ниже предела, а был у него — строкой всегда, в
        # окне и на «На столе»; у кольца 30% её нет
        hole = next(r for r in low['rows'] if str(r['label']) == 'если надеть')
        self.assertEqual(str(hole['text']), 'не хватит: холод 74 из 75')
        self.assertEqual(str(self.d.table_card(lo, [{'slot': 'ring'}])['step']['hole']), 'если надеть — не хватит: холод 74 из 75')
        self.assertFalse([r for r in good['rows'] if str(r['label']) == 'если надеть'])
        key = self.d.keys['ring']
        self.assertEqual(self.d.totals((key, hi))[0]['res_cold'] - self.d.totals((key, lo))[0]['res_cold'], 10)


class SocketsTest(DeskCase):
    """Гнёзда надетого (случай автора 2026-11-29: «меня смущает ответ» — «Дальше: Руна ледника… хуже не станет» на
    доспехе, где оба гнезда заняты). В доспехе две руны железа: игра пишет их одной строкой «32% повышение брони,
    уклонения и энергетического щита». Свободного гнезда там нет; руна встаёт на место руны (прежняя уничтожается), и
    что герой при этом теряет — названо числом. Билд ведёт энергощит: он и есть цена."""
    stages = [dict(STAGES[0], stats=STAGES[0]['stats'] + ['es'])]

    def setUp(self):
        super().setUp()
        self.wear(item_text('Нательные доспехи', 'Редкий', 'Чумной подбой', 'Ратное облачение',
                            props=['Броня: 216', 'Энергетический щит: 71'],
                            extra=[['Гнезда: S S'], ['32% повышение брони, уклонения и энергетического щита (rune)']],
                            mods=[mod_text(self.cat, 'IncreasedSpirit2', 36), mod_text(self.cat, 'IncreasedLife5')]))

    def test_a_socket_under_a_merged_rune_line_is_not_free(self):
        """Одна строка «32%» — две руны железа по 16%: оба гнезда заняты, свободным ни одно не называют. Осквернённый
        предмет со свободным гнездом вставку принимает — его гнездо свободно."""
        d = self.desk()
        key = d.keys['body']
        body = d.worn[key]['item']
        self.assertEqual([(p['name'], p['vals'], p['sure']) for p in d._rune_parts(body)], [('Iron Rune', (16,), True)] * 2)
        self.assertNotIn(key, [k for k, _item, _n in d._sockets()])
        self.wear(item_text('Сапоги', 'Редкий', 'Проба', 'Плетёные сапоги', props=['Энергетический щит: 30'],
                            extra=[['Гнезда: S'], ['Осквернено']], mods=[mod_text(self.cat, 'IncreasedLife5')]))
        d = self.desk()
        self.assertEqual([n for k, _item, n in d._sockets() if k == d.keys['boots']], [1])

    def test_a_rune_takes_the_place_of_a_rune_at_a_named_price(self):
        """Холод 61 и молния 66 из 75, свободных гнёзд и синих предметов нет: Большая руна ледника встаёт на место руны
        железа, Большая руна шторма — на место второй (сорт — старший из падающих, задание 8, раздел 7; «после всех шагов»
        честно показывает запас). Цена — энергощит героя, у второй замены она считается после первой. То же говорят ответ
        на скопированный надетый доспех и «На столе»: вместо «хуже не станет» — цена; ядро называет доспеху шаг (кость) —
        замена «потом» после его строк, с ценой (задание 6). Новых предметов здесь нет: с ними при той же нехватке руны
        остались бы в гнёздах (гнёзда автор оставляет энергощиту — уточнение к заходу 7)."""
        d = self.author_numbers(self.desk(), runes=True, res_fire=78, res_cold=61, res_lightning=66)
        d._new_opts = lambda sid, tot, caps, moot: []
        rows = {r['id']: r for r in d.needs()}
        cold, light = rows['res_cold']['fixes'][0], rows['res_lightning']['fixes'][0]
        self.assertEqual((cold['what'], PAIR.sub('', str(cold['tool'])), PAIR.sub('', str(cold['out'])), str(cold['where']), cold['lo']),
                         ('swap', 'Большая руна ледника', 'Руна железа', 'Нательный доспех', 18))
        self.assertEqual((light['what'], PAIR.sub('', str(light['tool'])), PAIR.sub('', str(light['out'])), light['lo']),
                         ('swap', 'Большая руна шторма', 'Руна железа', 18))
        self.assertRegex(str(cold['price']), r'^энергощит \d+ → \d+$')
        a, b = (int(x) for x in re.findall(r'\d+', str(cold['price'])))
        c, e = (int(x) for x in re.findall(r'\d+', str(light['price'])))
        self.assertTrue(a > b == c > e, (cold['price'], light['price']))
        # хаос — нужда с низшим приоритетом: замены рун с ценой ему не отдают
        self.assertEqual((rows['res_cold']['after'], rows['res_lightning']['after'], d.rest_lacks()),
                         ({'lo': 79, 'hi': 79}, {'lo': 84, 'hi': 84}, {'res_chaos': 75}))
        key = d.keys['body']
        body = d.worn[key]['item']
        ans = d.answer('body', key, body, 'worn')
        self.assertEqual((ans['kind'], ans['step']['act']), ('next', 'bone'))
        self.assertEqual([(str(r['label']), PAIR.sub('', str(r['text'])), str(r.get('odds') or '')) for r in i18n.render(ans['rows'][-3:], 'ru')],
                         [('гнёзда', 'Большая руна ледника на место «Руна железа»', ''), ('', 'сопротивление холоду +18%', 'наверняка'),
                          ('цена', str(cold['price']), '')])
        step = d.table_card(body, [{'slot': 'body'}])['step']
        self.assertEqual(PAIR.sub('', str(i18n.render(step['notes'][-1], 'ru'))),
                         'гнёзда · Большая руна ледника на место «Руна железа» → сопротивление холоду +18% · наверняка · ' + str(cold['price']))
        # по-английски — без русских слов (название слота — слово плана: его переводит страница)
        en = self.author_numbers(self.desk('en'), runes=True, res_fire=78, res_cold=61, res_lightning=66)
        en._new_opts = lambda sid, tot, caps, moot: []
        fix = {r['id']: r for r in en.needs()}['res_cold']['fixes'][0]
        text = json.dumps(i18n.render({k: fix[k] for k in ('tool', 'out', 'price')}, 'en'), ensure_ascii=False)
        self.assertFalse(i18n.CYR.search(text), text)

    def test_growth_is_not_paid_for_a_part_of_a_need(self):
        """Заменой, за которую герой платит ростом, нужду закрывают, а не «подтягивают»: холоду не хватает 55, две
        Большие руны ледника на месте рун железа дали бы 36 — нужда осталась бы открытой, а энергощит ушёл. Такой
        замены нет."""
        d = self.author_numbers(self.desk(), runes=True, res_fire=78, res_cold=20, res_lightning=75)
        cold = {r['id']: r for r in d.needs()}['res_cold']
        self.assertFalse([f for f in cold.get('fixes') or [] if f['what'] == 'swap'], cold.get('fixes'))


# Синий скипетр из задания 2 (копия игрока): дух 52% — префикс, суффиксы свободны
BLUE = """Класс предмета: Скипетры
Редкость: Волшебный
Герцогский Гремящий скипетр
--------
Дух: 152 (augmented)
--------
Требуется: Уровень 48
--------
Уровень предмета: 70
--------
Дарует умение: Приспешник скелет-воин 15 уровня
--------
{ Префикс "Герцогский" (Уровень: 3) — Дух }
52(51-55)% увеличение духа
"""


class ZonesTest(unittest.TestCase):
    """Что сейчас падает и куда герой может войти — только по зонам, которые он проходит как обычные (заход 2: один
    заход на арену 79-го уровня давал цель «от +4 · карты T14» герою на T1–T5)."""

    def test_special_zones_by_game_data(self):
        """Признак — данные игры о зоне: город; арена со своим постоянным уровнем; зона внутри другой (Глубины бездны —
        уровень зоны входа и на единицу больше); комната испытания (зона кампании без перехода и путевой точки); убежище
        (его уровень — 65-й, а зайти в него может герой кампании). Обычная карта атласа — с базовым уровнем городов карт,
        и карта, где убежище открывают, — тоже; зона, которой в данных нет, не отсекается."""
        cat = real()
        if cat is None:
            self.skipTest('нет каталога версии %s' % test_craftplan.VERSION)
        sp = gamedata.special_zones(cat)
        for code in ('MapUberBoss_Delirium', 'Abyss_Depths1', 'Sanctum_1_Foyer_1', 'IncursionTemple', 'G_Endgame_Town', 'P1_Town',
                     'HideoutShoreline', 'PlayerAtlasHideout'):
            self.assertIn(code, sp, code)
        for code in ('MapHive', 'MapSulphuricCaverns', 'G4_11_2', 'P1_3', 'G3_10', 'G1_9', 'MapHideoutFelled_Claimable'):
            self.assertNotIn(code, sp, code)
        ev = [{'type': 'zone', 'code': 'MapMarrow', 'level': 69}, {'type': 'zone', 'code': 'Abyss_Depths1', 'level': 70},
              {'type': 'zone', 'code': 'MapUberBoss_Delirium', 'level': 79}, {'type': 'zone', 'code': 'G_Endgame_Town', 'level': 65},
              {'type': 'level', 'level': 74}]
        self.assertEqual(gamedata.drop_level(ev, sp), 69)
        self.assertEqual(gamedata.drop_level(ev), 79)                     # без признака — как было
        self.assertEqual(gamedata.drop_level([{'type': 'zone', 'code': 'Nowhere_1', 'level': 12}], sp), 12)
        home = [{'type': 'zone', 'code': 'G2_5_2', 'level': 22}, {'type': 'zone', 'code': 'HideoutShoreline', 'level': 65}]
        self.assertEqual(gamedata.drop_level(home, sp), 22)               # из убежища вещи 65-го уровня не падают
        self.assertIsNone(gamedata.drop_level([], sp))
        self.assertEqual(gamedata.special_zones(None), frozenset())


class RoundTwoTest(DeskCase):
    """Заход 2 после первой игры автора: цель — что падает там, куда герой может войти сейчас, ступень выше — «позже»;
    синий предмет хуже надетого — база на шаг дальше белой; ответ о предмете — одна мысль словами игрока, согласованная
    со строкой слота; «Слоты» — что искать и где; значки ресурсов — только когда картинка есть."""

    def test_the_next_tier_is_later_with_its_place(self):
        """Ступень ключа выше той, что падает сейчас, — серой строкой с местом, откуда она начинается: на картах — тир,
        в кампании — первая зона маршрута, где предметы её уровня уже падают. Выше ступени нет — строки нет. Герой на
        картах ловит на картах: зон кампании среди мест нет."""
        d = self.desk()
        page = craftplan.page_of(self.cat, d.game.base('Rattling Sceptre'))
        self.assertEqual(str(d.later(page, 'minion_level', 3)), 'позже: от +4 — с карт T14')
        self.assertIsNone(d.later(page, 'minion_level', 4))
        spots = d.spots(page, lambda m: d.game.gives(m, 'minion_level', 3), None, 1)
        self.assertEqual({c['kind'] for c in spots}, {'maps'})
        d.ilvl, d._reach = 40, None
        self.assertEqual(PAIR.sub('', str(d.later(page, 'minion_level', 2))), 'позже: от +3 — с зоны «Чернолесье»')
        self.assertIn('zone', {c['kind'] for c in d.spots(page, lambda m: d.game.gives(m, 'minion_level', 2), None, 1)})

    def test_the_next_tier_speaks_as_the_line_it_continues(self):
        """«Искать» назвало ступень процентом — процентом и «позже»: дух скипетра — «от 56%», не «+56». У энергощита шлема число и
        процент — разные строки одного стата: «позже» сравнивает только строки своего вида."""
        d = self.desk()
        page = craftplan.page_of(self.cat, d.game.base('Rattling Sceptre'))
        rec = min((m for m in page['normal'] if d.game.gives(m, 'spirit')), key=lambda m: m['lvl'])
        self.assertEqual(str(d.later(page, 'spirit', d.game.gives(rec, 'spirit'), rec)), 'позже: от 56% — с карт T11')
        page = self.cat['craft']['pages']['Helmets_int']
        rows = [m for m in page['normal'] if d.game.gives(m, 'es')]
        d.ilvl, d._reach = 40, None
        for fmt, want in (('#%', 'позже: от 27% — '), ('+#', 'позже: от +42 — ')):
            mine = [m for m in rows if m['fmt'][0] == fmt]
            low = min(mine, key=lambda m: m['lvl'])
            self.assertEqual({m['id'] for m in d.same_kind(page, 'es', low)}, {m['id'] for m in mine})
            self.assertTrue(str(d.later(page, 'es', d.game.gives(low, 'es'), low)).startswith(want), fmt)

    def test_a_blue_item_with_right_properties_is_a_base(self):
        """Синий предмет, у которого все свойства правильные, — база под слот (ответ автора 29.11): мерка «хуже надетого»
        к ней не применяется, её меряют тем, что на ней уже стоит, против того же свойства на надетом — по тиру. Скипетр
        задания (дух 52% T3, надет дух 28% T7) — дешёвый шаг на свободный суффикс с шансом на одну сферу: старшей ступенью
        из падающих (решение ведущей 3 к остановке 1: Совершенная сфера — шагом; строки «проще» нет — задание 39), рядом
        «T3 против T7»; что делать при неудаче — нет (и на «На столе»). Лишнее свойство — «Не вкладывать» с названным
        свойством; дух того же тира — как белая база, число рядом; дух тира ниже — «Не вкладывать: … тир на месте не
        поднять».
        Задание 23: ответ окна «Оставить / Продать» — мерой keep_word (улучшение против улучшения): верного шага у синего
        скипетра нет, шаг на удачу «Оставить» не даёт — у всех четырёх «Продать»; «На столе» — прежний."""
        def line(text, ts):
            self.assertTrue(self.app.take_copy(text, ts=ts))
            w = next(r for r in self.app.view()['copy']['rows'] if r['slot'] == 'weapon')
            return w['craftLine'], w['verdict']
        # задание 24: у синего скипетра свободна вторая сторона — Сфера усиления может положить уровень умений приспешников; правило
        # автора 30.12.2026: шанс ниже 20% — «Продать», и шанс назван
        c, verdict = line(BLUE, 300.0)
        self.assertEqual((verdict, c['kind'], c['hold'], str(c['why']), str(c['answer'])),
                         ('worse', 'no', 'sell', 'хуже надетого · шанс синими сферами 1,4%', 'Не нужно'))
        t = self.served().table_card(self.app.copied, [{'slot': 'weapon'}])
        # «Верстак» отвечает тем же словом; шага ядра на нём нет
        self.assertEqual((t['verdict'], str(t['answer']['answer']), 'step' in t), ('worse', str(c['answer']), False))
        d = self.desk()
        page = craftplan.page_of(self.cat, d.game.base('Rattling Sceptre'))
        ids = {m['id'] for f in self.cat['mods'].values() for m in f['mods']}
        # лишний префикс вместо духа — не база: синий предмет не «чинят»
        pfx = next(m['id'] for m in page['normal'] if m['side'] == 'P' and m['lvl'] <= 40 and m['id'] in ids
                   and not d.game.gives(m, 'spirit') and not d.game.gives(m, 'minion_level'))
        sceptre = lambda mod: item_text('Скипетры', 'Волшебный', 'Гремящий скипетр', props=['Дух: 100'], ilvl=70, mods=[mod])  # noqa: E731
        never = 'синими сферами лучше не станет'
        for n, (mod, tail) in enumerate(((mod_text(self.cat, pfx), 'префикс занят — дух здесь не появится'),
                                         (mod_text(self.cat, 'LocalIncreasedSpiritPercent2', 28), never),
                                         (mod_text(self.cat, 'LocalIncreasedSpiritPercent1'), never))):
            c, _ = line(sceptre(mod), 301.0 + n)
            self.assertEqual((c['kind'], c['hold'], str(c['why']), str(c['answer'])), ('no', 'sell', 'хуже надетого · ' + tail, 'Не нужно'), n)

    def test_an_item_with_the_key_or_better_is_in_work(self):
        """Заход 3. Правило базы (лишнее свойство, тир) судит только БАЗУ: ключа слота на предмете нет и сравнение не
        говорит «лучше». Синий шлем с ключом «+2» и маной, лучше надетого, — предмет в работе: следующий шаг движка,
        лишнее свойство в строке не названо. Синий шлем с меткостью без ключа, хуже надетого, — база: «Не вкладывать ·
        лишнее: «+135 к меткости»», без «исправить жёлтыми сферами» (причина — факт, без действия, которого программа
        не советует)."""
        h1 = """Класс предмета: Шлемы
Редкость: Волшебный
Перламутровая Чародейская тиара деспота
--------
Качество: +14% (augmented)
Энергетический щит: 111 (augmented)
--------
Требуется: Уровень 70, 99 (unmet) Инт
--------
Уровень предмета: 69
--------
{ Префикс "Перламутровая" (Уровень: 5) — Мана }
+86(80-89) к максимуму маны
{ Суффикс "деспота" (Уровень: 3) — Приспешник }
+2 к уровню всех камней умений приспешников
"""
        h2 = """Класс предмета: Шлемы
Редкость: Волшебный
Планомерная Чародейская тиара
--------
Энергетический щит: 97
--------
Требуется: Уровень 70, 99 Инт
--------
Уровень предмета: 70
--------
{ Префикс "Планомерная" (Уровень: 5) — Атака }
+135(124-167) к меткости
"""
        def line(text, ts):
            self.assertTrue(self.app.take_copy(text, ts=ts))
            w = next(r for r in self.app.view()['copy']['rows'] if r['slot'] == 'helmet')
            return w['craftLine'], w['verdict']
        c, verdict = line(h1, 499.0)
        self.assertEqual((verdict, c['kind'], str(c['answer'])), ('better', 'keep', 'Позже'))        # 99 интеллекта у героя ещё нет
        self.assertRegex(str(c['why']), r'^ждёт \d+ интеллекта на другой вещи: лучше на \d+%$')
        c, verdict = line(h1.replace('99 (unmet) Инт', '9 Инт'), 500.0)
        self.assertEqual(verdict, 'better')
        self.assertEqual(c['kind'], 'next', c)
        self.assertTrue(str(c['answer']).startswith('Дальше: '), c)
        self.assertNotIn('лишнее', str(c['why']))
        self.assertNotIn('маны', str(c['why']))
        c, verdict = line(h2, 501.0)
        self.assertNotEqual(verdict, 'better')
        # задание 24: суффикс свободен — Сфера усиления может положить уровень умений приспешников, но шанс ниже 20% — «Продать»
        self.assertEqual((c['kind'], c['hold'], str(c['why']), str(c['answer'])),
                         ('no', 'sell', 'почти так же: +1%, но приспешники 1 → 0 · шанс синими сферами 1,4%', 'Не нужно'))

    def test_worn_item_answer_matches_its_slot_row(self):
        """Ответ надетому и строка его слота говорят одно (решение ведущей, задание 8, раздел 9: «Держать» — у надетого
        есть свой шаг). Надетый скипетр «+2»: свой шаг — кость, слот «Держать» с тем же шагом; новой базы строка не называет: окно F2 скажет о
        ней «ПРОДАТЬ» (шанс 0,06%). Надетый шлем «+1» в «Держать» — его шаг, и строка слота называет его первым."""
        d = self.served()
        key = d.keys['weapon']
        a = d.answer('weapon', key, d.worn[key]['item'], 'worn')
        row = d.row_of('weapon')
        self.assertEqual((a['kind'], row['group'], row['next']['act'], str(row['next']['aim'])),
                         ('next', 'keep', a['step']['act'], str(a['step']['aim'])))
        self.assertLess(d.white_word('weapon', key)[2], 0.001)
        self.assertIsNone(row.get('where'))
        row = d.row_of('helmet')
        self.assertEqual(row['group'], 'keep')
        self.assertEqual(row['next'], row['steps'][0])
        h = d.answer('helmet', d.keys['helmet'], d.worn[d.keys['helmet']]['item'], 'worn')
        self.assertEqual(h['kind'], 'next')

    def test_no_engine_words_in_answers(self):
        """В ответах о предмете нет слов движка: «у потолка», «лучшее здесь», «готово по форме», «ключа слота» — на
        каждом надетом предмете, надетым и как находка хуже надетого."""
        d = self.desk()
        bad = re.compile(r'у потолка|лучшее здесь|готово по форме|ключа слота')
        seen = 0
        for slot, key in d.keys.items():
            item = (d.worn.get(key) or {}).get('item')
            for verdict in ('worn', 'worse') if item else ():
                a = d.answer(slot, key, item, verdict)
                if a:
                    seen += 1
                    self.assertFalse(bad.search(json.dumps(i18n.render(a, 'ru'), ensure_ascii=False)), (slot, a))
        self.assertGreater(seen, 0)

    def test_free_places_in_player_words(self):
        """«Готово на сейчас» всегда с фактом (задание 8, раздел 9): мест нет — «все места заняты»; свободные места —
        фактом о стороне (задание 11, пункт 1): «на суффиксах для героя ничего нет», «на префиксах и суффиксах для героя
        ничего нет» (свойства владык — DoneSideTest). Что мешает поднять место — словами шести мест («… — тир на месте не
        поднять», проверка скипетров выше). По-английски — ни слова по-русски."""
        def places(p, s):
            return {'places': {'P': [{'state': 'line'}] * (3 - p) + [{'state': 'free'}] * p,
                               'S': [{'state': 'line'}] * (3 - s) + [{'state': 'free'}] * s}}
        d = self.desk()
        self.assertEqual(str(d.done_words(places(0, 0))), 'все места заняты')
        self.assertEqual(str(d.done_words(places(0, 1))), 'на суффиксах для героя ничего нет')
        self.assertEqual(str(d.done_words(places(2, 1))), 'на префиксах и суффиксах для героя ничего нет')
        en = self.desk('en')
        text = json.dumps(i18n.render([en.done_words(places(0, 0)), en.done_words(places(2, 1))], 'en'), ensure_ascii=False)
        self.assertFalse(i18n.CYR.search(text), text)

    def test_icons_only_when_the_file_is_there(self):
        """Значок ресурса и рисунок базы — только когда файл картинки есть: без файла строка как была."""
        d = self.desk()
        rec = ((self.cat.get('craft') or {}).get('icons') or {}).get('Greater Orb of Augmentation') or {}
        self.assertEqual(rec.get('icon'), 'cur-currencyaddmodtomagic')
        step = {'act': 'augment', 'stat': 'minion_level', 'side': 'S', 'p': 0.1, 'uses': ['Greater Orb of Augmentation'],
                'label': 'x'}
        self.assertEqual(d.step_row(step)['icons'], [])
        self.assertIsNone(self.served().base_icon(self.served().game.base('Rattling Sceptre')))
        d = self.served(icons={'cur-currencyaddmodtomagic', 'art-sceptre01'})
        self.assertEqual([x['icon'] for x in d.step_row(step)['icons']], ['cur-currencyaddmodtomagic'])
        self.assertEqual(d.base_icon(d.game.base('Rattling Sceptre')), 'art-sceptre01')
        self.assertEqual(d.table_card(d.worn[d.keys['weapon']]['item'], [{'slot': 'weapon'}])['icon'], 'art-sceptre01')


# Шлем автора после «Большой сущности улучшения» (задание 4): мана — мусор, 76% энергощита, «+2» к приспешникам; свободны
# 1 префикс и 2 суффикса
HELM4 = """Класс предмета: Шлемы
Редкость: Редкий
Звериный гребень
Чародейская тиара
--------
Качество: +14% (augmented)
Энергетический щит: 195 (augmented)
--------
Требуется: Уровень 70, 99 Инт
--------
Уровень предмета: 70
--------
{ Префикс "Перламутровая" (Уровень: 5) — Мана }
+86(80-89) к максимуму маны
{ Ремесленное Префикс "Несокрушимая" (Уровень: 2) — Энергетический щит }
76(68-79)% увеличение энергетического щита
{ Суффикс "деспота" (Уровень: 3) — Приспешник }
+2 к уровню всех камней умений приспешников
"""
# тот же шлем: третий префикс — очернённый плоский энергощит (префиксы полны, кость потрачена)
HELM4_D = HELM4.replace('Энергетический щит: 195', 'Энергетический щит: 305').replace(
    '{ Суффикс "деспота"', '{ Очернённое Префикс "Пылающая" (Уровень: 2) }\n+55(48-60) к максимуму энергетического щита\n'
    '{ Суффикс "деспота"')


class RoundFourTest(DeskCase):
    """Заход 4 после третьей игры автора: предмет в работе не «готов», пока на свободном месте может встать полезная
    строка (мера — сравнение: со строкой лучше, и держится это на стате этапа); шаг этого предмета — первым, дыра —
    фактом при нём; очернение — как его описывает вики (сторона задана костью, на стороне владык обычных вариантов два);
    двойные сопротивления и атрибуты владык — в таблице статов."""

    def line(self, text, ts, slot='helmet'):
        self.assertTrue(self.app.take_copy(text, ts=ts))
        with self.app.cond:
            row = next(r for r in self.app.view()['copy']['rows'] if r['slot'] == slot)
        return row['craftLine'], row['verdict']

    def test_a_worn_item_with_free_places_is_not_done(self):
        """Надетый шлем автора: ключ и защита базы стоят, места свободны — не «Готово на сейчас», а шаг роста: кость в
        префикс на энергощит (лучший шанс среди сторон и средств), следом возвышение в суффикс на сопротивления.
        «Слоты» называют тот же шаг; на «На столе» — третий префикс «→ энергетический щит», второй суффикс — цель
        следующего шага с его шансом."""
        self.wear(HELM4, 'helmet')
        # у тестового героя открыты нужды (сопротивления), «Нуждами» шлему не отданные: они — среди полезных строк роста
        # (поправка ведущей к заходу 4), а не раньше него; шаг роста — первым
        d = self.served()
        key = d.keys['helmet']
        item = d.worn[key]['item']
        a = d.answer('helmet', key, item, 'worn')
        self.assertEqual(a['kind'], 'next', a)
        self.assertEqual(a['step']['act'], 'bone')
        self.assertTrue(str(a['why']).startswith('поймать энергетический щит от '), a['why'])
        self.assertIn('Предзнаменование некромантии левши', str(a['answer']))
        self.assertNotIn('если надеть', str(a['why']))               # надетый дыры не открывает
        row = d.row_of('helmet')
        self.assertEqual((row['group'], row['next']['act'], str(row['next']['aim'])),
                         ('keep', 'bone', 'поймать энергетический щит от +10 или от 14%'))
        t = d.table_card(item, [{'slot': 'helmet'}])
        self.assertEqual([c['kind'] for c in t['cells']['P']], ['junk', 'need', 'now'])
        self.assertEqual(str(t['cells']['P'][2]['text']), 'поймать энергетический щит от +10 или от 14%')
        nxt = t['cells']['S'][1]
        self.assertEqual(nxt['kind'], 'next')
        self.assertTrue(str(nxt['text']).startswith('поймать сопротивление '), nxt)
        self.assertTrue(nxt['odds'])
        self.assertEqual([PAIR.sub('', str(x)) for x in t['next']][:1], ['Большая сфера возвышения'])

    def test_growth_lines_are_measured_by_the_comparison(self):
        """Полезная строка — та, с которой сравнение говорит «лучше» (герой — в этом предмете), и «лучше» держится на
        стате этапа; порядок важности (задание 8, раздел 3.1а): нужда и рост — первыми, сопротивление хаосу, которое план
        позже отменит узлом, пока герой его не взял, — последним (решение автора 29.11: «с максимально нижним
        приоритетом»), но в цели. Строки, которых ни один стат этапа не берёт, мера не сравнивает."""
        self.wear(HELM4, 'helmet')
        d = self.desk()
        key = d.keys['helmet']
        item = d.worn[key]['item']
        page = d.core.parts(item)[1]
        lines = {side: [(r, g) for r, g in d.core.side_lines('helmet', key, item, side) if g['cls']] for side in ('P', 'S')}
        self.assertEqual({x for _r, g in lines['P'] for x in g['stats']}, {'es'})
        top = {x for _r, g in lines['S'] if g['cls'] == 1 for x in g['stats']}
        self.assertTrue(top and top <= {'res_fire', 'res_cold', 'res_lightning'}, top)
        self.assertEqual({g['cls'] for _r, g in lines['S'] if 'res_chaos' in g['stats']}, {3})
        # каждая строка порядка 1 — «лучше» и по сравнению
        mem = dict(d.worn)
        for side in ('P', 'S'):
            for rec, _g in [x for x in lines[side] if x[1]['cls'] == 1][:4]:
                res = craftdesk.herostats.compare(self.cat, d.at, 'helmet', key, craftdesk.with_rec(self.cat, item, rec), mem,
                                                  d.extra, d.ilvl, 'ru', hero=d.hero, prep={'plain': True})
                self.assertEqual(res['verdict'], 'better', rec['id'])
        # строки, которых ни один стат этапа не берёт, мера не сравнивает — и полезными не называет
        life = [m['id'] for m in page['normal'] if m['side'] == 'P' and d.game.gives(m, 'life') and not d.game.gives(m, 'es')]
        self.assertTrue(life)
        self.assertFalse(set(life) & {r['id'] for r, _g in lines['P']})

    def test_the_step_comes_first_and_the_hole_is_a_fact(self):
        """Скопированный шлем, который лучше надетого, со свободными местами: ответ — его шаг (и когда он на удачу), дыра
        — фактом при нём числами героя («если надеть сейчас: …»), без «закрыть»; на «На столе» — строкой «!» в блоке
        шага. Тот же шлем с очернённым префиксом: префиксы полны — возвышение в суффикс, предзнаменование стороны не
        названо."""
        cl, verdict = self.line(HELM4.replace('99 Инт', '9 Инт'), 700.0)            # надеть его можно
        self.assertEqual((verdict, cl['kind'], cl['step']['act']), ('better', 'next', 'bone'))
        t = self.served().table_card(self.app.copied, [{'slot': 'helmet'}])
        self.assertEqual((t['answer']['kind'], t['step']['act']), ('next', 'bone'))
        hole = self.served().hole(self.served().keys['helmet'], self.app.copied)
        if hole:
            fact = 'если надеть сейчас — не хватит: %s %s из %s' % (str(self.served().stat_name(hole[0], True)).lower(), hole[2],
                                                                    self.served().totals()[1][hole[0]])
            self.assertTrue(str(cl['why']).endswith(fact), cl['why'])
            self.assertEqual(str(t['step']['hole']), fact)
        else:
            self.assertIsNone(t['step']['hole'])
        self.assertNotIn('закрыть', str(cl['why']))
        cd, _ = self.line(HELM4_D.replace('99 Инт', '9 Инт'), 701.0)
        self.assertEqual((cd['kind'], cd['step']['act'], cd['step']['side']), ('next', 'exalt', 'S'))
        self.assertNotIn('Предзнаменование', str(cd['answer']))
        self.assertIn('сопротивление ', str(cd['why']))

    def test_desecration_as_the_wiki_tells(self):
        """Очернение (poe2wiki): сторона задана, когда кость применена; на стороне, где у класса есть свойства владык и
        уровень предмета не ниже их уровня, обычных вариантов два — шанс «не меньше»; у шлема их нет на префиксах, у
        скипетра — вовсе. Без предзнаменования стороны — доля стороны × шанс на ней."""
        c = self.cat
        helm = craftplan.page_of(c, craftplan.Game(c).base('Sorcerous Tiara'))
        sceptre = craftplan.page_of(c, craftplan.Game(c).base('Rattling Sceptre'))
        self.assertEqual(craftplan.reveal_draws(c, helm, 70, 'S'), (2, True))
        self.assertEqual(craftplan.reveal_draws(c, helm, 64, 'S'), (3, False))
        self.assertEqual(craftplan.reveal_draws(c, helm, 70, 'P'), (3, False))
        self.assertEqual({craftplan.reveal_draws(c, sceptre, 80, s) for s in ('P', 'S')}, {(3, False)})
        # шлем автора: суффикс костью — шанс нижний (atleast), без предзнаменования — доля стороны × шанс на ней (шаг ядра)
        item = itemcopy.parse(HELM4)
        itemcopy.identify(c, item)
        d = self.desk()
        key = d.keys['helmet']
        st = d.core.parts(item)[2]
        step = next(s for s in d.core.answer('helmet', key, item)['steps'] if s['act'] == 'bone' and s.get('side') == 'S')
        step = d.core.detail(dict(step), 'helmet', key, item)
        self.assertTrue(step['atleast'])
        share = craftplan.side_share(helm, 70, 'S', st['taken'], step.get('lvl') or 0, ('P', 'S'))
        self.assertAlmostEqual(step['p0'], share * step['pTop'])
        self.assertTrue(0 < share < 1)
        self.assertRegex(str(d.step_row(step, bare=True)['odds']), r'^\d+%$')        # показ — просто процент (слово автора 30.12.2026)
        # правило — в таблице правил крафта, с источником
        rules = craftplan.rules(c)
        self.assertEqual(rules.get('revealLiege'), 2)
        self.assertIn('poe2wiki', rules['src']['revealLiege'])
        self.assertEqual(rules['liegeOmens']['bones'], ['jaw', 'collar'])
        self.assertIn('Omen_of_the_Liege', rules['src']['liegeOmens'])

    def test_lich_double_resistances_and_attributes_count(self):
        """Двойные сопротивления владык («огню и хаосу») дают герою и стихию, и хаос; двойные атрибуты («силе и
        интеллекту») таблица знает — предмет даёт оба атрибута (итог атрибутов героя модель берёт из расчёта требований,
        wearcheck, — по тем же паспортам предметов)."""
        d = self.desk()
        key = d.keys['helmet']
        lines = ['+15% к сопротивлениям огню и хаосу', '+12% к сопротивлениям холоду и хаосу', '+9% к сопротивлениям молнии и хаосу',
                 '+11 к силе и интеллекту']
        text = HELM4.replace('+2 к уровню всех камней умений приспешников', '+2 к уровню всех камней умений приспешников\n'
                             + '\n'.join('{ Очернённое Суффикс "Аманаму" (Уровень: 1) }\n' + ln for ln in lines))
        item = itemcopy.parse(text)
        itemcopy.identify(self.cat, item)
        plain = itemcopy.parse(HELM4)
        itemcopy.identify(self.cat, plain)
        with_lines, _ = d.totals((key, item))
        without, _ = d.totals((key, plain))
        got = {s: (with_lines.get(s) or 0) - (without.get(s) or 0) for s in ('res_fire', 'res_cold', 'res_lightning', 'res_chaos')}
        self.assertEqual(got, {'res_fire': 15, 'res_cold': 12, 'res_lightning': 9, 'res_chaos': 36})
        parts = (itemstats.passport(self.cat, item) or {}).get('parts') or {}
        self.assertEqual({a: sum(x['v'] for x in parts.get(a) or () if x['src'] == 'suffix') for a in ('str', 'int')},
                         {'str': 11, 'int': 11})

    def test_words_of_the_growth_aim(self):
        """Статы цели одной строкой: общее первое (или последнее) слово — один раз; иначе названия целиком через «или»."""
        w = lambda names, lang='ru': i18n.render(craftdesk.either_words(names), lang)   # noqa: E731
        self.assertEqual(w(['энергетический щит']), 'энергетический щит')
        self.assertEqual(w(['сопротивление огню', 'сопротивление холоду', 'сопротивление молнии']),
                         'сопротивление огню, холоду или молнии')
        self.assertEqual(w(['fire resistance', 'cold resistance', 'lightning resistance'], 'en'), 'fire, cold or lightning resistance')
        self.assertEqual(w(['Feuerwiderstand', 'Kältewiderstand', 'Blitzwiderstand'], 'de'),
                         'Feuerwiderstand, Kältewiderstand oder Blitzwiderstand')

    def test_done_only_when_nothing_useful_fits(self):
        """«Готово на сейчас» — только когда мест нет или полезного для них нет; причина — факт о предмете («все места
        заняты»), а не «нужное уже стоит»: надетое облачение с шестью свойствами. Строка «Держать» без своего шага —
        тот же ответ с фактом."""
        c = self.cat
        full = [mod_text(c, 'IncreasedSpirit7', 55), mod_text(c, 'LocalIncreasedEnergyShieldPercent5', 74, how='Ремесленное '),
                mod_text(c, 'IncreasedMana5'), mod_text(c, 'Intelligence5'), mod_text(c, 'FireResist4'), mod_text(c, 'LightningResist4')]
        self.wear(item_text('Нательные доспехи', 'Редкий', 'Сумрачный покров', 'Нечестивое облачение', props=['Энергетический щит: 297'],
                            mods=full), 'body')
        d = self.served()
        key = d.keys['body']
        a = d.answer('body', key, d.worn[key]['item'], 'worn')
        self.assertEqual((a['kind'], str(a['answer']), str(a['why'])), ('done', 'Готово', 'все места заняты'))
        row = d.row_of('body')
        if row['group'] == 'keep' and not row.get('next'):
            self.assertEqual((str(row['done']['answer']), str(row['done']['why'])), ('Готово', 'все места заняты'))



class RoundFourFixTest(DeskCase):
    """Поправки ведущей к заходу 4: «станет» у шага роста — диапазон от числа самого предмета; карточка шага не говорит,
    что делать при неудаче; рост — и у кольца (у предмета без формы); надетый в слоте «Менять» не растёт и в «дальше»;
    нужда без порога, не отданная слоту, — среди строк роста; дыра фактом — только у предмета лучше надетого."""
    slots = RINGS

    def setUp(self):
        super().setUp()
        self.wear(HELM4, 'helmet')
        self.wear(ring_text('Кольцо с рубином', '+25(20-30)% к сопротивлению огню', 'Редкий',
                            mods=[mod_text(self.cat, 'ColdResist4', 23)], name='Кровавый круг'), 'ring')

    def strong_ring(self):
        """Кольцо, которое держат: два сопротивления — чистая та же база с одной сущностью его не обгонит (решение
        ведущей, задание 8, раздел 9); свободны суффикс и три префикса."""
        self.wear(ring_text('Кольцо с рубином', '+25(20-30)% к сопротивлению огню', 'Редкий',
                            mods=[mod_text(self.cat, 'LightningResist6'), mod_text(self.cat, 'ColdResist6')], name='Крепкий круг'),
                  'ring2')
        return self.served()

    def test_growth_lists_what_to_take(self):
        """Шаг роста — список «что брать» по ТИПАМ строк (заход 6, А: у Колодца душ три варианта — три разные строки, у
        каждой своя ступень): тип — как игра предлагает строку одним вариантом («+N к максимуму энергетического щита»),
        под ним все его ступени этим средством от лучшей, каждая с итогом («+61–73 → 347»); порядок типов — по лучшей
        ступени. Свойство самого предмета — числом предмета; у типа, который двигает число героя, текущее число — в
        названии («(сейчас 53)»). Строки «станет» у шага роста нет."""
        d = self.served()
        key = d.keys['helmet']
        t = d.table_card(d.worn[key]['item'], [{'slot': 'helmet'}])
        s = t['step']
        self.assertEqual(s['act'], 'bone')
        self.assertIsNone(s['become'])
        pk = s['pick']
        self.assertEqual(str(pk['head']), 'Что брать из трёх — сверху лучший тип')
        first = pk['rows'][0]
        self.assertEqual(first['text'], '+N к максимуму энергетического щита')
        self.assertTrue(first['tiers'][0].startswith('+61–73 → '), first['tiers'])
        nums = [int(re.match(r'^\S+ → (\d+)$', x).group(1)) for x in first['tiers']]
        self.assertEqual(nums, sorted(nums, reverse=True))
        self.assertGreater(nums[-1], 195)
        # ступени одного типа — в одной строке: типов меньше, чем ступеней, и названия не повторяются
        self.assertEqual(len({r['text'] for r in pk['rows']}), len(pk['rows']))
        self.assertGreater(sum(len(r['tiers']) for r in pk['rows']), len(pk['rows']))
        self.assertNotIn('lich', pk)                        # о строках владык, что мера не ценит, — ни слова (задание 28, Д)
        # кольцо, которое держат, растёт на свободный суффикс
        d = self.strong_ring()
        ring = d.table_card(d.worn[d.keys['ring2']]['item'], [{'slot': 'ring2'}])
        self.assertEqual(ring['step']['act'], 'bone')
        self.assertIsNone(ring['step']['become'])
        # у кольца — числа героя: текущее — в названии типа, у ступени — что станет («+11–15% → 74»; у строки всех стихий —
        # по стату: «холод 65, молния 70»)
        for r in ring['step']['pick']['rows']:
            self.assertIn('(сейчас ', r['text'])
            self.assertTrue(all(' → ' in x for x in r['tiers']), r)

    def test_the_step_card_says_nothing_about_a_miss(self):
        """Строк «промах займёт место · снять: …» и «не выпало — на верстак 3 → 1» нет: после шага предмет копируют снова.
        «хуже не станет» у шага наверняка и «случайное свойство займёт место» у Сферы царей — остаются."""
        d = self.served()
        t = d.table_card(d.worn[d.keys['helmet']]['item'], [{'slot': 'helmet'}])
        self.assertIsNone(t['step']['worst'])
        self.assertTrue(t['step']['keep'])
        self.assertIsNone(d.base_worst({'act': 'catch'}))
        self.assertIsNone(d.base_worst({'act': 'exalt'}))
        self.assertEqual(str(d.base_worst({'act': 'regal', 'sure': True})), 'случайное свойство займёт место')
        self.assertIsNone(d.base_worst({'act': 'essence', 'sure': True}))              # урон героя не посчитан: обещать нечем
        with mock.patch.object(craftdesk.Desk, 'weighs', lambda _d: True):
            self.assertEqual(str(d.base_worst({'act': 'essence', 'sure': True})), 'хуже не станет')

    def test_a_ring_grows_too(self):
        """Кольцо — ни ключа, ни защиты базы: рост и у него (надето, слот «Держать» — у надетого свой шаг): шаг на
        свободный суффикс с сопротивлениями, тот же — в строке «Слотов». Предмет класса, который слот по плану не носит,
        ответа о крафте там не получает."""
        d = self.strong_ring()
        key = d.keys['ring2']
        a = d.answer('ring2', key, d.worn[key]['item'], 'worn')
        self.assertEqual((a['kind'], a['step']['act']), ('next', 'bone'))
        # слова цели — по типам строк, которые могут лечь (раздел 10, поправка 6): холод и молния заняты — огонь и все
        # стихии; тип нескольких статов — именем стата, общее слово один раз
        self.assertTrue(str(a['why']).startswith('поймать сопротивление огню или всем стихиям'), a['why'])
        row = d.row_of('ring2')
        self.assertEqual((row['group'], str(row['next']['aim'])), ('keep', str(a['step']['aim'])))
        # предмет класса, который слот по плану не носит (скипетр в ряду шлема), не растёт: он не для этого слота
        self.assertEqual(d.slot_classes('ring2'), {'Ring'})
        sceptre = itemcopy.parse(BLUE)
        itemcopy.identify(self.cat, sceptre)
        self.assertIsNone(d.answer('helmet', d.keys['helmet'], sceptre, 'worse'))

    def test_a_worn_item_to_replace_does_not_grow(self):
        """Надетый с руной «Нужд» — «Держать» с этим шагом (у надетого свой шаг — решение ведущей, задание 8, раздел 9):
        ядро называет ему шаг (кость) — шаг сейчас он, руна «Нужд» — «потом» после него (задание 6; прежде — руна, а
        «дальше» — только руны «Нужд»). Надетое «на замену» (новая база после верных шагов лучше — слабое кольцо) не растёт: шага
        нет; его места на «На столе» видны."""
        self.wear(item_text('Кольца', 'Редкий', 'Проба', 'Кольцо с топазом', mods=[mod_text(self.cat, 'IncreasedLife2')]), 'ring')
        d = self.served()
        row = d.row_of('body')
        self.assertEqual((row['group'], [s['act'] for s in row['steps']]), ('keep', ['bone', 'rune']))
        t = d.table_card(d.worn[d.keys['body']]['item'], [{'slot': 'body'}])
        self.assertEqual(t['step']['act'], 'bone')
        self.assertTrue(str(i18n.render(t['step']['notes'][-1], 'ru')).startswith('гнёзда · Большая руна'), t['step']['notes'])
        w = d.table_card(d.worn[d.keys['ring']]['item'], [{'slot': 'ring'}])
        self.assertEqual((str(w['answer']['answer']), w.get('step')), ('На замену', None))
        self.assertTrue(w['cells'])
        self.assertEqual(d.row_of('ring')['group'], 'change')

    def test_a_need_not_given_to_the_slot_is_growth(self):
        """Открытая нужда, которую «Нужды» шлему не отдали, — не наполнитель раньше роста, а одна из полезных строк своей
        стороны: первый шаг шлема — кость в префикс на энергощит, сопротивления — в цели суффикса."""
        d = self.served()
        key = d.keys['helmet']
        item = d.worn[key]['item']
        a = d.answer('helmet', key, item, 'worn')
        self.assertEqual((a['step']['act'], a['step']['side']), ('bone', 'P'))
        top = {x for _r, g in d.core.side_lines('helmet', key, item, 'S') if g['cls'] == 1 for x in g['stats']}
        self.assertTrue(top & {'res_fire', 'res_cold', 'res_lightning'}, top)

    def test_the_hole_fact_only_when_better(self):
        """Дыра фактом — только у предмета лучше надетого (его и собираются надеть); у базы и у предмета хуже надетого её
        нет."""
        c = self.cat
        robe = item_text('Нательные доспехи', 'Волшебный', 'Одухотворённое Нечестивое облачение', props=['Энергетический щит: 171'],
                         mods=[mod_text(c, 'IncreasedSpirit7', 55)])
        self.assertTrue(self.app.take_copy(robe, ts=800.0))
        d = self.served()
        key = d.keys['body']
        better = d.answer('body', key, self.app.copied, 'better')
        worse = d.answer('body', key, self.app.copied, 'worse')
        self.assertIn('если надеть сейчас', str(better['why']))
        self.assertNotIn('если надеть сейчас', str((worse or {}).get('why')))


    def test_a_chance_step_is_never_sure(self):
        """Шаг на удачу не пишется «наверняка», даже когда по модели шанс единица (три варианта из разных групп — допущение):
        у кости, возвышения, усиления верх — «99 из 100». «Наверняка» — только у средств, верных по правилам игры."""
        d = self.served()
        # шаг «Нужд» в виде движка (uses): верен, только когда его средство верно по правилам игры (sure)
        self.assertEqual(str(d.step_row({'act': 'bone', 'p': 1.0, 'uses': ['Preserved Rib'], 'label': 'x'})['odds']), '99%')
        self.assertEqual(str(d.step_row({'act': 'exalt', 'p': 0.999, 'uses': ['Exalted Orb'], 'label': 'x'})['odds']), '99%')
        self.assertEqual(str(d.step_row({'act': 'essence', 'p': 1.0, 'uses': ['Essence of Insulation'], 'label': 'x',
                                         'sure': True})['odds']), 'наверняка')
        # шаг ядра
        bone = {'act': 'bone', 'side': 'P', 'tool': ['Preserved Rib'], 'p': 1.0, 'pTop': 1.0, 'by': [(1, ['es'], 1.0)], 'aim': []}
        self.assertEqual(str(d.step_row(bone)['odds']), '99%')
        o = d.omens(dict(bone, tool=['Preserved Rib', 'Omen of Sinistral Necromancy'], p0=0.5, p2=1.0, echo='Omen of Abyssal Echoes'))
        self.assertEqual([str(x['odds']) for x in o if x.get('odds')][:1], ['99%'])

    def test_the_property_to_remove_is_named_as_on_the_item(self):
        """Снимаемое свойство (промах кости) названо строкой самого предмета, без диапазона броска: «Регенерация 8 здоровья в
        секунду», а не записью страницы весов («366–540 … в секунду» — там число в минуту)."""
        text = HELM4.replace('+2 к уровню всех камней умений приспешников', '+2 к уровню всех камней умений приспешников\n'
                             '{ Очернённое Суффикс "Проба" (Уровень: 1) }\nРегенерация 8(6.1-9) здоровья в секунду\n'
                             '{ Суффикс "Проба" (Уровень: 1) }\n+22(21-24) к интеллекту')
        item = itemcopy.parse(text)
        itemcopy.identify(self.cat, item)
        d = self.served()
        key = d.keys['helmet']
        clear = next(s for s in d.core.steps('helmet', key, item, d.worn[key]['item'], True, raw=True) if s['act'] == 'clear')
        self.assertEqual(str(d.step_row(clear)['aim']), 'снять «Регенерация 8 здоровья в секунду»')



# шлем 4, префиксы полны обычным плоским энергощитом (кость — только в суффикс, там один из трёх — свойство владыки)
HELM4_S = HELM4_D.replace('{ Очернённое Префикс', '{ Префикс')


class RoundFiveTest(DeskCase):
    """Заход 5: средство называют, только если оно падает там, куда герой ходит (уровень выпадения — каталог craft.drops:
    таблица игры и ручной пол предзнаменований Бездны), Обглоданная кость — на предмет до ур. 64, средство посильнее —
    серой строкой «позже»; у шага роста — список «что брать». Герой теста — на карте 72-го уровня."""

    def helm(self, text=HELM4):
        item = itemcopy.parse(text)
        itemcopy.identify(self.cat, item)
        return item

    def step_at(self, item, drop=None):
        """Шаг ядра для шлема item у героя, которому падают предметы уровня drop (None — как у героя теста, 72)."""
        d = self.desk()
        if drop is not None:
            d.ilvl = drop
        return d, d.core.answer('helmet', d.keys['helmet'], item)

    def test_drop_levels_are_in_the_catalogue(self):
        """С какого уровня зоны падает средство — в каталоге (catalog/build.py: drop_level таблицы игры); предзнаменования
        Бездны — с 65-го (ручной пол правил, патч 0.5.0), хотя таблица пишет 1; у части сущностей уровня нет (1)."""
        drops = self.cat['craft']['drops']
        self.assertEqual([drops[n] for n in ('Gnawed Rib', 'Preserved Rib', 'Ancient Rib', 'Exalted Orb', 'Greater Exalted Orb',
                                             'Perfect Exalted Orb', 'Orb of Annulment', 'Glacial Rune', 'Greater Glacial Rune')],
                         [25, 61, 75, 5, 72, 79, 35, 31, 52])
        self.assertEqual([drops[n] for n in ('Omen of Abyssal Echoes', 'Omen of Sinistral Necromancy', 'Omen of Light',
                                             'Omen of the Liege', 'Omen of Sinistral Exaltation')], [65, 65, 65, 65, 1])
        self.assertEqual(drops['Essence of Insulation'], 1)
        self.assertIn('dropFloor', self.cat['craft']['rules']['src'])

    def test_a_tool_that_does_not_drop_is_not_named(self):
        """Шаг — лучшим из того, что падает: герою на карте 72-го уровня Древнее ребро (с 75-го) не падает — Сохранившимся,
        Древнее — в «позже»; герою, которому падают предметы ур. 60, — ни Сохранившейся кости, ни Большой сферы
        возвышения, ни предзнаменований Бездны."""
        item = self.helm(HELM4)
        _d, now = self.step_at(item)
        self.assertEqual(now['step']['tool'], ['Preserved Rib', 'Omen of Sinistral Necromancy'])
        self.assertEqual(now['step']['later']['name'], 'Ancient Rib')
        _d, low = self.step_at(item, 60)
        named = ' '.join(str(u) for s in low['steps'] for u in s['tool'] if u)
        for word in ('Preserved Rib', 'Ancient Rib', 'Greater Exalted Orb', 'Omen of Sinistral Necromancy', 'Omen of Abyssal Echoes'):
            self.assertNotIn(word, named)
        # задание 43: цель на обеих свободных сторонах — Сфера возвышения без предзнаменования стороны
        self.assertEqual((low['step']['tool'], low['step']['side']), (['Exalted Orb', None], None))

    def test_an_omen_that_does_not_drop_is_not_named(self):
        """Предзнаменования Бездны падают с 65-го уровня зон: у кости, которой падают предметы ур. 62, ни некромантии, ни
        отголосков — шанс без них (доля стороны × шанс на ней: тот же, что «без него» у героя, которому они падают)."""
        item = self.helm(HELM4_S)
        _d, hi = self.step_at(item)
        d, lo = self.step_at(item, 62)
        hi, lo = hi['step'], lo['step']
        self.assertEqual((hi['act'], hi['tool'][0], hi['echo']), ('bone', 'Preserved Rib', 'Omen of Abyssal Echoes'))
        self.assertEqual((lo['act'], lo['tool'], lo.get('echo'), lo.get('p2')), ('bone', ['Preserved Rib', None], None, None))
        self.assertAlmostEqual(lo['p'], hi['p'], places=9)       # префиксы полны: предзнаменование стороны не нужно
        self.assertEqual(d.omens(lo), [])

    def test_a_gnawed_bone_for_an_item_up_to_level_64(self):
        """Обглоданная кость — только на предмет до ур. 64; ступени у неё те же, что у Сохранившейся (poe2db: порога
        уровня свойства нет), — где падают обе, шаг называет её: младшая ступень с тем же результатом идёт шагом,
        старшую берегут (задание 6; задание 8, раздел 10, поправка 9). На картах Обглоданная не падает (допущение, заход
        6: ручной потолок dropCeiling 64) — шаг Сохранившейся, Обглоданная — младшей ступенью шага (simpler) с тем же
        шансом: могла остаться с кампании (задание 39: строкой её не показывают). На предмет старше 64 её не положить —
        simpler нет."""
        self.assertEqual([craftplan.falls(self.cat, 'Gnawed Rib', lv) for lv in (24, 25, 64, 65, 72)],
                         [False, True, True, False, False])
        item = self.helm(HELM4_S.replace('Уровень предмета: 70', 'Уровень предмета: 60'))
        _d, a = self.step_at(item, 62)
        self.assertEqual((a['step']['tool'][0], a['step'].get('simpler')), ('Gnawed Rib', None))
        _d, a = self.step_at(item)
        s = a['step']
        self.assertEqual((s['tool'][0], s['simpler']['name']), ('Preserved Rib', 'Gnawed Rib'))
        self.assertAlmostEqual(s['simpler']['p'], s['pTop'], places=9)
        _d, a = self.step_at(self.helm(HELM4_S))
        self.assertIsNone(a['step'].get('simpler'))

    def test_later_names_one_stronger_tool(self):
        """«Позже» — одно средство: ближайшая старшая ступень, что герою ещё не падает, — когда она заметно сильнее шага
        (удач больше на пятую часть или промахов на пятую часть меньше; у сущности — свойство старше), с тиром карт, до
        карт — зоной маршрута впереди героя (задание 11, пункт 2); у героя теста впереди зон 60-го и 61-го уровня нет — уровнем
        зоны."""
        d = self.served()
        words = lambda s: PAIR.sub('', str(d.later_words(s)))       # noqa: E731
        self.assertIsNone(d.later_words({'p': 0.5, 'later': {'name': 'Ancient Rib', 'drop': 75, 'p': 0.55}}))
        # со своим шансом на ту же цель (дополнение Б.3); у сущности шанса нет — она и так наверняка
        self.assertEqual(words({'p': 0.94, 'later': {'name': 'Ancient Rib', 'drop': 75, 'p': 0.97}}),
                         'позже: Древнее ребро — с карт T11 · 97%')
        self.assertEqual(words({'p': 0.27, 'later': {'name': 'Preserved Rib', 'drop': 61, 'p': 0.49}}),
                         'позже: Сохранившееся ребро — с зон 61-го уровня · 49%')
        self.assertEqual(words({'p': 1.0, 'sure': True, 'later': {'name': 'Greater Essence of Enhancement', 'drop': 60, 'more': True}}),
                         'позже: Большая сущность улучшения — с зон 60-го уровня')
        self.assertEqual(words({'p': 0.014, 'later': {'name': 'Perfect Orb of Augmentation', 'drop': 72, 'p': 0.025}}),
                         'позже: Совершенная сфера усиления — с карт T8 · 2,5%')

    def test_the_card_names_the_later_tool_and_what_to_take(self):
        """«На столе» у шлема 4 (герой на карте 72-го уровня): шаг Сохранившимся ребром; кость в суффикс у шлема с
        полными префиксами — один из трёх вариантов будет свойством владыки, которого мера не ценит; шанс — просто процент."""
        self.assertTrue(self.app.take_copy(HELM4_S, ts=500.0))
        d = self.served()
        t = d.table_card(self.app.copied, [{'slot': 'helmet'}])
        s = t['step']
        self.assertEqual((s['act'], PAIR.sub('', str(s['tool']))), ('bone', 'Сохранившееся ребро'))
        self.assertRegex(str(s['odds']), r'^\d+%$')
        # строки владык, что мера ценит, — в самом списке (двойные сопротивления, ниже); о прочих — ни слова (задание 28, Д)
        self.assertNotIn('lich', s['pick'])
        # типы сопротивлений — с текущим числом героя в названии, двойные сопротивления владык — своими типами
        self.assertTrue(all('(сейчас ' in r['text'] and all(' → ' in x for x in r['tiers']) for r in s['pick']['rows']))
        self.assertTrue(any('хаосу' in r['text'] for r in s['pick']['rows']))

    def test_runes_and_essences_that_do_not_drop_are_not_named(self):
        """«Нужды» называют руну и сущность, только если они падают: герою, которому падают предметы ур. 20, — Малая руна
        ледника (с 5-го), не руна ледника (с 31-го). Сущность рода, у которого в таблице игры уровня нет (1 у всех
        ступеней), падает с уровня своей ступени — допущение с источником (задание 8, раздел 10, поправка 3): Малая — 25,
        обычная — 40, Большая — 60, Совершенная — 72; особые сущности одной ступени не трогаются."""
        d = self.served()
        body = d.worn[d.keys['body']]['item']
        d.ilvl = 20
        names = [n for n, _v, _lv in d._runes('res_cold', body.get('cls_id'), body.get('tags'))]
        self.assertIn('Lesser Glacial Rune', names)
        self.assertNotIn('Glacial Rune', names)
        self.assertFalse(d.falls('Greater Essence of Enhancement'))
        grades = ('Lesser Essence of Insulation', 'Essence of Insulation', 'Greater Essence of Insulation',
                  'Perfect Essence of Insulation')
        self.assertEqual([craftplan.drop_of(self.cat, n) for n in grades], [25, 40, 60, 72])
        self.assertEqual([craftplan.falls(self.cat, n, 53) for n in grades], [True, True, False, False])
        self.assertEqual(craftplan.drop_of(self.cat, 'Essence of Hysteria'), 1)
        self.assertIn('допущение', craftplan.rules(self.cat)['src']['essenceGrades'].lower())


    def test_the_craft_block_is_rows(self):
        """Блок «КРАФТ» окна сравнения (дополнение Г) — строками с подписью: что ловим и шанс; «если надеть сейчас»;
        «позже» серой; цель из нескольких статов — по стату на строку со словом «или», шанс один — у всей цели."""
        d = self.served()
        rows = d.why_rows({'aim': 'суффикс: сопротивление огню, холоду или молнии', 'odds': '37%', 'price': None},
                          {'act': 'exalt', 'side': 'S', 'p': 0.37, 'pTop': 0.37, 'tool': ['Exalted Orb'], 'aim': [],
                           'by': [(1, ['res_fire', 'res_cold', 'res_lightning'], 0.37)]}, hole=('res_fire', 78, 53))
        self.assertEqual([(str(r['label']), str(r['text']), str(r.get('odds') or ''), bool(r.get('mut'))) for r in rows],
                         [('поймать', 'сопротивление огню', '37%', False), ('', 'или холоду', '', False),
                          ('', 'или молнии', '', False), ('если надеть', 'не хватит: огонь 53 из 75', '', False)])
        # строки цели ниже верхнего класса — своей строкой «или» со своим шансом, без слов программы (задание 12, пункт 4)
        rows = d.why_rows({'aim': 'суффикс: сопротивление огню', 'odds': '20%', 'price': None},
                          {'act': 'exalt', 'side': 'S', 'p': 0.3, 'pTop': 0.2, 'tool': ['Exalted Orb'], 'aim': [],
                           'by': [(1, ['res_fire'], 0.2), (2, ['res_cold'], 0.1)]})
        self.assertEqual([(str(r['label']), str(r['text']), str(r.get('odds') or ''), bool(r.get('mut'))) for r in rows],
                         [('поймать', 'сопротивление огню', '20%', False),
                          ('', 'или сопротивление холоду', '10%', True)])
        rows = d.why_rows({'aim': 'префикс: энергетический щит', 'odds': '94%', 'price': None},
                          {'act': 'bone', 'side': 'P', 'p': 0.94, 'pTop': 0.94, 'tool': ['Preserved Rib'], 'aim': [],
                           'by': [(1, ['es'], 0.94)], 'later': {'name': 'Ancient Rib', 'drop': 75, 'p': 0.97}})
        self.assertEqual([(str(r['label']), PAIR.sub('', str(r['text'])), str(r.get('odds') or ''), bool(r.get('mut'))) for r in rows],
                         [('поймать', 'энергетический щит', '94%', False),
                          ('позже', 'Древнее ребро — с карт T11', '97%', True)])
        # на языке страницы — и место «позже» тоже (оно — текст программы внутри строки)
        en = i18n.render(rows, 'en')
        self.assertEqual((en[0]['label'], en[1]['label']), ('roll', 'later'))
        self.assertTrue(en[1]['text'].endswith(' — starting at maps T11'), en[1]['text'])
        # у шага наверняка — «даёт»; «хуже не станет» — серой строкой без подписи «цена» (заход 7, В.4: подпись говорила
        # одно, текст другое); «цена» — только когда она есть (руна на место руны)
        with mock.patch.object(craftdesk.Desk, 'weighs', lambda _d: True):
            rows = d.why_rows({'aim': 'сопротивление холоду +31–35%', 'odds': 'наверняка', 'price': None}, {'act': 'essence', 'sure': True})
        self.assertEqual([(str(r['label']), str(r['text']), bool(r.get('mut'))) for r in rows],
                         [('даёт', 'сопротивление холоду +31–35%', False), ('', 'хуже не станет', True)])
        rows = d.why_rows({'aim': 'сопротивление холоду +18%', 'odds': 'наверняка', 'price': 'энергощит 3570 → 3532'},
                          {'act': 'rune', 'sure': True})
        self.assertEqual([(str(r['label']), str(r['text'])) for r in rows],
                         [('даёт', 'сопротивление холоду +18%'), ('цена', 'энергощит 3570 → 3532')])

    def test_no_simpler_line(self):
        """Задание 39: строки «проще» (заход 6, Б: младшая ступень средства со своим шансом) нет нигде — шаг показывает
        один рецепт. Окно и блок карточки слота (why_rows): исходы шага и «позже»; младшая ступень шага ядра (simpler)
        считается, как было (выбор ступени, задание 25), — не показывается."""
        d = self.served()
        s = {'act': 'bone', 'side': 'P', 'p': 0.97, 'pTop': 0.97, 'tool': ['Ancient Rib'], 'aim': [], 'by': [(1, ['es'], 0.97)],
             'simpler': {'name': 'Preserved Rib', 'p': 0.94}, 'later': {'name': 'Ancient Rib', 'drop': 75, 'p': 0.995}}
        rows = d.why_rows({'aim': 'префикс: энергетический щит', 'odds': '97%', 'price': None}, s)
        self.assertEqual([str(r['label']) for r in rows], ['поймать', 'позже'])
        self.assertFalse([r for r in rows if 'Сохранившееся ребро' in PAIR.sub('', str(r.get('text')))])
        self.assertFalse(hasattr(d, 'simpler_of') or hasattr(d, 'simpler_words'))

    def test_the_essence_note_is_one_fact(self):
        """Под сущностью на синем — один факт о шаге, без другого средства (дополнение Д)."""
        d = self.served()
        self.assertEqual(str(d.order_note({'act': 'essence'}, {'rarity': 'magic'})),
                         'эта сущность применяется только к синему предмету')
        self.assertIsNone(d.order_note({'act': 'essence'}, {'rarity': 'rare'}))



# сапоги автора (заход 6, Г): скорость 20% стоит (ниже порога слота 25%, группа занята), энергощит, третий префикс свободен
BOOTS6 = """Класс предмета: Сапоги
Редкость: Редкий
Засадный путь
Сандалии с обмотками
--------
Энергетический щит: 110 (augmented)
--------
Требуется: Уровень 65, 80 Инт
--------
Уровень предмета: 68
--------
{ Префикс "Гепардовые" (Уровень: 4) — Скорость }
20% повышение скорости передвижения
{ Префикс "Сияющие" (Уровень: 5) — Энергетический щит }
+35(31-35) к максимуму энергетического щита
{ Суффикс "достойного" (Уровень: 5) }
15% снижение требований к характеристикам
{ Суффикс "гранитной кожи" (Уровень: 5) }
+102(98-124) к порогу оглушения
"""
CHANCE_ACTS = ('bone', 'exalt', 'augment', 'catch')


class RoundSixTest(DeskCase):
    """Заход 6, Г: шанс не выше EPS — ноль, такой вариант шагом не бывает; шага на удачу без числа шанса нет."""

    def test_a_zero_chance_is_not_a_step(self):
        """Ключ стоит ниже цели («скорость от 25%», на сапогах 20%), его группа занята — на этом предмете его не поднять:
        ни возвышения (шанс ровно 0), ни кости (было 1 − 0,999…9 = 1e-16 — «шаг» без шанса); движок идёт к росту."""
        item = itemcopy.parse(BOOTS6)
        itemcopy.identify(self.cat, item)
        thing = craftplan.copied_item(self.cat, item)
        page = craftplan.page_of(self.cat, craftplan.Game(self.cat).base(thing['base']))
        speed = lambda m: craftplan.Game(self.cat).gives(m, 'speed', 25)      # noqa: E731
        st = craftplan.state(craftplan.Game(self.cat), thing, page)
        self.assertEqual(craftplan.reveal(self.cat, page, 68, 'P', st['taken'], speed), 0.0)
        self.assertEqual(craftplan.reveal(self.cat, page, 68, 'P', st['taken'], speed, 0, 1), 0.0)
        # шаги ядра — только с шансом больше нуля; скорости среди целей нет
        d = self.desk()
        for s in (d.core.answer('boots', d.keys['boots'], item) or {}).get('steps') or ():
            self.assertGreater(s['p'], craftplan.EPS, s['act'])
            self.assertFalse([1 for _r, g in s.get('aim') or () if 'speed' in g['stats']], s['act'])
        # на странице о ключе — ни слова
        self.wear(BOOTS6, 'boots')
        d = self.served()
        t = d.table_card(d.worn[d.keys['boots']]['item'], [{'slot': 'boots'}])
        s = t.get('step') or {}
        self.assertNotIn('скорость', str(s.get('aim') or ''))
        if s.get('act') in CHANCE_ACTS:
            self.assertTrue(s.get('odds'), s)

    def test_no_chance_step_without_a_number(self):
        """Шаг на удачу (кость, возвышение, усиление, ловля) без числа шанса не бывает — в окне сравнения, на «На столе»
        и в пути: на копиях заданий (скипетр, шлемы 4 — с полными префиксами и с очернённым, сапоги) и надетом героя."""
        texts = [BLUE, HELM4, HELM4_S, HELM4_D, BOOTS6]
        seen = 0
        for n, text in enumerate(texts):
            self.assertTrue(self.app.take_copy(text, ts=700.0 + n))
            with self.app.cond:
                rows = self.app.view()['copy']['rows']
            d = self.served()
            for r in rows:
                c = r.get('craftLine') or {}
                if (c.get('step') or {}).get('act') in CHANCE_ACTS:
                    seen += 1
                    self.assertTrue((c['step'].get('odds')), c)
                    self.assertTrue(any(x.get('odds') for x in c.get('rows') or ()), c)
                t = d.table_card(self.app.copied, [{'slot': r['slot']}])
                s = (t or {}).get('step') or {}
                if s.get('act') in CHANCE_ACTS:
                    seen += 1
                    self.assertTrue(s.get('odds'), (text[:40], s))
        for spot, w in d.worn.items():
            key = spot
            slot = d.slot_of_key(key)
            if not slot:
                continue
            t = d.table_card(w['item'], [{'slot': slot}])
            s = (t or {}).get('step') or {}
            if s.get('act') in CHANCE_ACTS:
                seen += 1
                self.assertTrue(s.get('odds'), (slot, s))
        self.assertGreater(seen, 3)


class RoundSevenTest(DeskCase):
    """Заход 7: надёжные средства — туда, где дыра больше; сущность синего предмета — мерой; незапомненный слот."""

    def test_closing_comes_first(self):
        """Числа героя автора (огонь 10, холод 29, молния 69; нехватка 65, 46, 6) и только два новых предмета (решение
        ведущей: цена — только за закрытие): сначала расклад, закрывающий больше. Холод (46) закрывают оба новых предмета
        (сильнейшее первым); огонь (65) не закрыть ничем, молнию (6) — только новым предметом, который уже закрывает холод:
        им остаются средства без цены, а их нет. Остаток молнии закроет новый предмет другого слота на удачу. Строки — в
        прежнем порядке."""
        d = self.author_numbers(self.desk(), runes=True, res_fire=10, res_cold=29, res_lightning=69)
        rows = d.needs()
        self.assertEqual([r['id'] for r in rows], ['res_fire', 'res_cold', 'res_lightning', 'res_chaos'])
        need = {r['id']: r for r in rows}
        fire, cold, light = need['res_fire'], need['res_cold'], need['res_lightning']
        self.assertEqual([(f['what'], str(f['where']), f['lo']) for f in cold['fixes']], [('new', 'Пояс', 31), ('new', 'Кольцо', 31)])
        self.assertEqual((cold['after'], fire['fixes'], light['fixes']), ({'lo': 91, 'hi': 99}, [], []))
        # хаос — нужда с низшим приоритетом («Иммунитет к хаосу» не взят героем): ей средств не осталось
        self.assertEqual(d.rest_lacks(), {'res_fire': 65, 'res_lightning': 6, 'res_chaos': 75})
        self.assertTrue(light['rest'])

    def test_the_split_is_exact(self):
        """Перебор точный: при равной нехватке — меньше занятых гнёзд (свободных и под замену руны: гнёзда автор
        оставляет энергощиту), потом меньше средств с ценой, потом меньше самих средств (руны здесь условные: с ценой —
        первая)."""
        d = self.author_numbers(self.desk(), res_fire=55, res_cold=65, res_lightning=75)
        opt = lambda v, priced: {'gain': v, 'hi': v, 'loss': {}, 'room': {}, 'priced': priced,      # noqa: E731
                                 'cands': [('Rune %d' % v, v, v, 1)]}
        d._res_needs = lambda lacks: [
            {'kind': 'rune', 'key': 'a/', 'group': ('a',), 'opts': {'res_fire': opt(20, True), 'res_cold': opt(20, True)}},
            {'kind': 'rune', 'key': 'b/', 'group': ('b',), 'opts': {'res_fire': opt(12, False), 'res_cold': opt(12, False)}},
            {'kind': 'rune', 'key': 'c/', 'group': ('c',), 'opts': {'res_fire': opt(10, False), 'res_cold': opt(10, False)}}]
        got = d.assign({'res_fire': 20, 'res_cold': 10})
        # 22 без цены нехватку 30 не закрывают: одна руна с ценой нужна — огню; холоду — одна руна без цены (из двух
        # годных — первая по порядку), третья не нужна
        self.assertEqual({s: [(f['key'], f['lo']) for f in fs] for s, fs in got['fixes'].items()},
                         {'res_fire': [('a/', 20)], 'res_cold': [('b/', 12)]})
        self.assertEqual(got['left'], {})
        # цена — только за закрытие (решение ведущей): руна с ценой не «подтягивает» незакрываемую нужду (хаос 60), её
        # подтягивает руна без цены, что осталась после закрытия огня
        d._res_needs = lambda lacks: [
            {'kind': 'rune', 'key': 'a/', 'group': ('a',), 'opts': {'res_fire': opt(20, True), 'res_chaos': opt(20, True)}},
            {'kind': 'rune', 'key': 'b/', 'group': ('b',), 'opts': {'res_fire': opt(5, False), 'res_chaos': opt(10, False)}}]
        got = d.assign({'res_fire': 20, 'res_chaos': 60})
        self.assertEqual({s: [f['key'] for f in fs] for s, fs in got['fixes'].items()}, {'res_fire': ['a/'], 'res_chaos': ['b/']})
        self.assertEqual(got['left'], {'res_chaos': 50})
        # огню нужны обе: свободного средства не остаётся — хаосу ничего («надёжного способа нет»)
        got = d.assign({'res_fire': 25, 'res_chaos': 60})
        self.assertEqual({s: [f['key'] for f in fs] for s, fs in got['fixes'].items()}, {'res_fire': ['a/', 'b/']})
        self.assertEqual(got['left'], {'res_chaos': 60})
        # гнёзда — энергощиту (уточнение автора): огню не хватает 5 — новый пояс с сущностью, а не руна в свободное гнездо
        # доспеха, хотя у руны цены нет
        d = self.author_numbers(self.desk(), res_fire=70, res_cold=75, res_lightning=75)
        del d._sockets
        self.assertTrue(d._sockets())
        fire = next(r for r in d.needs() if r['id'] == 'res_fire')
        self.assertEqual([(f['what'], str(f['where'])) for f in fire['fixes']], [('new', 'Пояс')])

    def test_a_blue_item_takes_its_essence_by_the_measure(self):
        """Синий предмет в работе получает одну сущность — мерой, раньше Сферы царей и раньше сущности, которую «Нужды»
        отдали слоту: строка, лучшая для героя в этом предмете; при равном счёте — где дыра больше. Кольцо с молнией у
        героя тестов — Большая сущность изоляции: огня в ударах монстров карт больше всего; кольцо с огнём — заземления: после огня
        в них больше всего молнии. Подпись — «даёт»; «хуже не станет» герою, чей урон не посчитан, не обещают. Белое кольцо из
        тайника (так автор подбирает кольца, сняв их из памяти) — тем же правилом после Сферы превращения."""
        c = self.cat
        d = self.served()
        key = d.keys['ring']
        for mod, want in (('LightningResist5', 'Большая сущность изоляции'), ('FireResist5', 'Большая сущность заземления')):
            item = itemcopy.parse(ring_text('Жемчужное кольцо', '10(7-10)% повышение скорости сотворения чар', 'Волшебный',
                                            mods=[mod_text(c, mod)]))
            itemcopy.identify(c, item)
            a = d.answer('ring', key, item, 'unknown')
            self.assertEqual((a['kind'], PAIR.sub('', str(a['answer']))), ('next', 'Дальше: ' + want), a)
            self.assertEqual([(str(r['label']), str(r['odds']), bool(r.get('mut'))) for r in a['rows']], [('даёт', 'наверняка', False)])
        # белое кольцо из тайника — Сфера превращения, потом сущность мерой; собственное свойство базы в счёте: и с рубином
        # (огонь +25) огню до предела далеко — изоляция
        item = itemcopy.parse(ring_text('Кольцо с рубином', '+25(20-30)% к сопротивлению огню'))
        itemcopy.identify(c, item)
        a = d.answer('ring', key, item, 'unknown')
        # Сфера превращения — старшей ступени из падающих (задание 8, раздел 3.1)
        self.assertEqual(PAIR.sub('', str(a['answer'])), 'Дальше: Совершенная сфера превращения')
        self.assertEqual([(str(r['label']), PAIR.sub('', str(r['text']))) for r in a['rows']],
                         [('даёт', 'синий предмет'), ('потом', 'Большая сущность изоляции → сопротивление огню +31–35%')])

    def test_a_slot_not_remembered_is_said_so(self):
        """Слот, где предмет отмечен надетым, а программа его не видела: сравнения с надетым нет («на базе» — без «на
        надетом нет», «станет … против N на надетом» — нет), над «Нуждами» — одна строка, какие слоты и что числа без них."""
        c = self.cat
        d = self.served()
        self.assertIsNone(d.blind_words())
        page = craftplan.page_of(c, d.game.base('Pearl Ring'))
        # место против планки словами шести мест: на надетом стата нет — «… · на надетом нет»; надетое не запомнено —
        # сравнения с ним нет, слов о нём тоже
        pl = {'stat': 'res_lightning', 'vs': 'absent', 'tiers': {'v': 36}}
        self.assertTrue(str(d.place_words(pl, page, 'ring')).endswith('· на надетом нет'))
        d.blind = {'ring'}
        self.assertEqual(str(d.place_words(pl, page, 'ring')), 'молния +36%')
        self.assertEqual(str(d.blind_words()), 'Кольцо: надетое не запомнено — числа без него')
        # строка «Слотов» знает, что слот занят (страница пишет его нужду или «надетое не запомнено», а не «слот пуст»)
        ring = next(s for s in d.at['slots'] if s['id'] == 'ring')
        self.assertEqual((d.slot_row(ring)['blind'], d.slot_row(next(s for s in d.at['slots'] if s['id'] == 'belt'))['blind']),
                         (True, False))
        d.blind = {'ring', 'belt'}
        self.assertEqual(str(d.blind_words()), 'Пояс и Кольцо не запомнены — числа без них')

    def test_a_regal_orb_gives_a_rare_item(self):
        """Сфера царей — не «ловим · случайное свойство»: её верный итог — жёлтый предмет со случайным свойством
        («даёт · … · наверняка»), ниже — «потом»: шаг с целью, ради которого она нужна."""
        d = self.served()
        regal = {'act': 'regal', 'p': 1.0, 'sure': True, 'tool': ['Regal Orb']}
        row = d.step_row(regal)
        self.assertEqual((str(row['aim']), str(row['odds'])), ('жёлтый предмет со случайным свойством', 'наверняка'))
        nxt = {'act': 'exalt', 'side': 'S', 'p': 0.31, 'pTop': 0.31, 'tool': ['Exalted Orb'], 'aim': [],
               'by': [(1, ['res_fire'], 0.31)]}
        rows = d.why_rows(row, regal, nxt=nxt)
        self.assertEqual([(str(r['label']), PAIR.sub('', str(r['text'])), str(r.get('odds') or '')) for r in rows],
                         [('даёт', 'жёлтый предмет со случайным свойством', 'наверняка'),
                          ('потом', 'Сфера возвышения → поймать сопротивление огню', '31%')])



# полные перчатки: три префикса и три суффикса малой ступени — своего шага роста у них нет
FULL_GLOVES = ['IncreasedLife1', 'IncreasedMana1', 'LocalIncreasedEnergyShield1', 'Dexterity1', 'Intelligence1', 'FireResist1']


class RoundEightTest(DeskCase):
    """Проверка ведущей, остановка 2 (задание 8, раздел 10): «Слоты» и ответ надетому — героем после средств «Нужд»
    (поправка 1); цель ловли — по классу важности (2); надетому в слоте «Менять» — что искать (4); снятие — ради
    следующего шага (5); дыра после пути — всегда (8, случай автора — в OwnRollTest)."""
    slots = RINGS

    def test_slots_and_the_worn_answer_after_the_needs(self):
        """«Нужды» кладут руну в свободное гнездо доспеха: в мире после средств она на доспехе стоит и огонь выше; ядро
        называет доспеху шаг (кость) — первым он, руна — «потом» после его строк (задание 6; прежде руна шла первой строкой),
        группу слота решает шаг роста самого доспеха. «Наверняка» в строке
        «Слотов» — только за то, что герою в этом мире прибавится (gains — что даёт чистая база против надетого): огонь
        открыт — сущность огня «наверняка»; закрыт средствами «Нужд» (в gains его нет) — не пишут."""
        d = self.served()
        key = d.keys['body']
        body = d.worn[key]['item']
        world = d.world_item(key, body)
        runes = lambda it: sum(1 for m in it['mods'] if m.get('kind') == 'rune')       # noqa: E731
        self.assertEqual(runes(world), runes(body) + 1)
        self.assertGreater(d.after_core().tot(key, world)['res_fire'], d.core.tot(key, body)['res_fire'])
        a = d.answer('body', key, body, 'worn')
        n = [str(x['label']) for x in a['rows']].index('гнёзда')
        self.assertEqual((a['step']['act'], str(a['rows'][n + 1]['odds'])), ('bone', 'наверняка'))
        row = d.row_of('body')
        self.assertEqual((row['group'], [s['act'] for s in row['steps']]), ('keep', ['bone', 'rune']))
        self.wear(item_text('Перчатки', 'Редкий', 'Полные руки', 'Богатые перчатки', props=['Энергетический щит: 20'],
                            mods=[mod_text(self.cat, x) for x in FULL_GLOVES], ilvl=60), 'gloves')
        d = self.served()
        key = d.keys['gloves']
        nb = d.new_base('gloves', key, d.worn[key]['item'], d.after_core())
        self.assertIn('res_fire', nb['gains'])
        self.assertEqual(d.sure_fact(nb)['stat'], 'res_fire')
        self.assertIsNone(d.sure_fact(dict(nb, gains=[x for x in nb['gains'] if x != 'res_fire'])))

    def test_the_aim_narrows_by_class(self):
        """Синее кольцо с мусорным префиксом и свободным суффиксом, колец нет (огню, холоду и молнии не хватает): цель —
        все строки класса 1, что могут лечь, — огонь, холод, молния и все стихии; в окне — по типу на строку, со
        второй — «или»; шанс — любой из них. Задание 20: строка — полное имя стата со своим шансом («или сопротивление
        молнии от 36%»), а не хвост имени после общего слова."""
        c = self.cat
        ring = ring_text('Кольцо с лазуритом', '+25(20-30) к максимуму маны', 'Волшебный',
                         mods=[mod_text(c, 'IncreasedAccuracy5', 135)])
        self.assertTrue(self.app.take_copy(ring, ts=300.0))
        d = self.served()
        key = d.keys['ring']
        step = d.core.answer('ring', key, self.app.copied)['step']
        self.assertEqual({x for _r, g in step['aim'] for x in g['stats']}, {'res_fire', 'res_cold', 'res_lightning'})
        a = d.answer('ring', key, self.app.copied, None)
        aim = [str(r['text']) for r in a['rows'] if str(r['label']) in ('поймать', '') and not r.get('mut')]
        self.assertEqual(aim[0], 'сопротивление огню от 36%')
        self.assertEqual(sorted(aim[1:4]), ['или сопротивление всем стихиям от 15%', 'или сопротивление молнии от 36%',
                                            'или сопротивление холоду от 36%'])
        self.assertTrue(all(r.get('odds') for r in a['rows'][:4]))

    def test_what_to_look_for_under_done(self):
        """Надетые перчатки без свободных мест в слоте «Менять»: ответ без шага — и строка «искать · база · что ловить»
        в окне и на «На столе» (решение 2 раздела 9)."""
        self.wear(item_text('Перчатки', 'Редкий', 'Полные руки', 'Богатые перчатки', props=['Энергетический щит: 20'],
                            mods=[mod_text(self.cat, x) for x in FULL_GLOVES], ilvl=60), 'gloves')
        d = self.served()
        key = d.keys['gloves']
        worn = d.worn[key]['item']
        self.assertEqual(d.row_of('gloves')['group'], 'change')
        a = d.answer('gloves', key, worn, 'worn')
        self.assertIn('искать', str(a['why']))
        card = d.table_card(worn, [{'slot': 'gloves'}])
        self.assertEqual(str(card['answer']['why']), str(a['why']))

    def test_a_clear_step_says_what_it_is_for(self):
        """Снятие очернённого мусора — дорогой шаг ради следующего: «потом · кость → цель · N%» в окне и на «На столе»."""
        junk = '\n'.join(['+2 к уровню всех камней умений приспешников', '{ Очернённое Суффикс "Проба" (Уровень: 1) }',
                          'Регенерация 8(6.1-9) здоровья в секунду', '{ Суффикс "Проба" (Уровень: 1) }', '+22(21-24) к интеллекту'])
        self.assertTrue(self.app.take_copy(HELM4.replace('+2 к уровню всех камней умений приспешников', junk), ts=400.0))
        d = self.served()
        self.assertNotIn('Сфера отмены', str(d.answer('helmet', d.keys['helmet'], self.app.copied, None)['answer']))     # урон ещё не посчитан
        self.known()
        self.app._bump()                # счёт готов — состояние новое, и прежних ответов в памяти нет
        d = self.served()
        a = d.answer('helmet', d.keys['helmet'], self.app.copied, None)
        self.assertIn('Сфера отмены', str(a['answer']))
        then = next(r for r in a['rows'] if str(r['label']) == 'потом')
        self.assertIn('ребро', str(then['text']))
        self.assertTrue(str(then['odds']).endswith('%'))
        card = d.table_card(self.app.copied, [{'slot': 'helmet'}])
        self.assertTrue(str(card['step']['notes'][0]).startswith('потом · '))



class SpeedTest(DeskCase):
    """Скорость (задание 8, раздел 11): «Нужды» и «Слоты» от скопированного предмета не зависят — копия их не
    пересчитывает (Desk состояния тот же); страница «Крафт» считает их без общего замка; условие ловли новой базы
    делением пополам по ступеням — те же строки, что перебор всех."""
    slots = RINGS

    def test_a_copy_keeps_needs_and_slots(self):
        with self.app.cond:
            self.app.view('ru')
            first = self.app.craft_json('ru')
            desk, state = self.app.desk_for('ru'), self.app.state_version
        self.assertTrue(self.app.take_copy(ring_text('Кольцо с лазуритом', '+25(20-30) к максимуму маны', 'Волшебный',
                                                     mods=[mod_text(self.cat, 'IncreasedAccuracy5', 135)]), ts=300.0))
        page = json.loads(self.app.craft_json('ru'))         # без замка: счёт «Нужд» и «Слотов» замок не держит
        with self.app.cond:
            self.assertEqual((self.app.state_version, self.app.desk_for('ru')), (state, desk))
        old = json.loads(first)
        self.assertEqual((page['needs'], page['slots']), (old['needs'], old['slots']))
        self.assertIsNotNone(page['table'])
        # надеть — другое состояние: Desk новый
        self.wear(item_text('Перчатки', 'Редкий', 'Полные руки', 'Богатые перчатки', props=['Энергетический щит: 20'],
                            mods=[mod_text(self.cat, x) for x in FULL_GLOVES], ilvl=60), 'gloves')
        with self.app.cond:
            self.assertNotEqual(self.app.state_version, state)
            self.app.view('ru')
            self.assertIsNot(self.app.desk_for('ru'), desk)

    def test_the_catch_by_halves_is_the_full_search(self):
        d = self.served()
        core = d.after_core()
        for slot in ('helmet', 'body'):
            key = d.keys[slot]
            white = core.slot_white(slot, key)
            worn = core.sure(slot, key, d.world_item(key, d.worn[key]['item']))[0]
            ess = (core.essence(slot, key, white) or (None,))[0]
            for side in ('P', 'S'):
                full = {r['id'] for r, _g in core.aim(slot, key, white, side, worn, False, 0, ess)}
                self.assertEqual({r['id'] for r in core.lifting(slot, key, white, side, worn, ess)}, full, (slot, side))



class RaceTest(DeskCase):
    """Одновременные запросы (задание 8, раздел 11): страница «Крафт» считает «Нужды» и «Слоты» без общего замка, пока
    «Игра» под замком принимает копии, считает окно, меняет состояние и надевает. Часы остановлены, ходы одни и те же:
    ответы «Игры» с гонкой — те же, что без неё; ошибок и повторов счёта нет; страница после гонки — та же, что посчитанная
    с нуля."""
    slots = RINGS
    MOVES = 40

    def moves(self, page):
        """Ходы «Игры» под замком (page — поток страницы «Крафт» без замка или None): [ответ «Игры»], ошибки потока."""
        import random
        import threading
        c, app, rnd = self.cat, self.app, random.Random(35)
        rings = [ring_text('Кольцо с рубином', '+%d(20-30)%% к сопротивлению огню' % n, 'Редкий',
                           mods=[mod_text(c, 'ColdResist4', 23)], name='Круг %d' % n) for n in (21, 25, 29)] + \
            [ring_text('Кольцо с лазуритом', '+25(20-30) к максимуму маны', 'Волшебный', mods=[mod_text(c, 'IncreasedAccuracy5', 135)])]
        out, errors, stop = [], [], threading.Event()

        def craft():
            while not stop.is_set():
                try:
                    json.loads(app.craft_json('ru'))
                except Exception as e:          # noqa: BLE001 — поток проверки: любая ошибка — провал
                    errors.append(repr(e))
        thread = threading.Thread(target=craft) if page else None
        if thread:
            thread.start()
        try:
            for n in range(self.MOVES):
                with app.cond:
                    app.take_copy(rnd.choice(rings), ts=1000.0 + n)
                    if n % 10 == 9:
                        rows = app.view('ru')['copy']['rows']
                        app.wear({'row': next(r for r in rows if r['slot'] == ('ring', 'ring2')[n // 10 % 2])['row']})
                    if n % 7 == 3:
                        app._bump()             # перемена не копии: новое состояние
                    # cp.took (задание 36) — миллисекунды счёта ответа: от прогона к прогону разные, в сравнение не идут
                    out.append(re.sub(r', "took": \d+', '', app.view_json('ru')).replace(str(self.tmp.name), '')
                               .replace(json.dumps(str(self.tmp.name))[1:-1], ''))
        finally:
            stop.set()
            if thread:
                thread.join()
        return out, errors

    def test_the_game_does_not_feel_the_craft_page(self):
        from unittest import mock
        said = []
        with mock.patch('time.time', return_value=1795990000.0), \
                mock.patch.object(i18n, 'say', side_effect=lambda text, **_k: said.append(str(text))):
            self.tearDown()
            self.setUp()                        # оба прогона — с героем, собранным при остановленных часах
            alone, _ = self.moves(False)
            self.tearDown()
            self.setUp()
            raced, errors = self.moves(True)
            last = self.app.craft_json('ru')
            with self.app.cond:
                self.app._desks.clear()
                self.app._craft, self.app._grow_mem = (None, None), (None, {})
            fresh = self.app.craft_json('ru')
        self.assertEqual(errors, [])
        self.assertFalse([x for x in said if 'Крафт не посчитан' in x], said)
        self.assertEqual(raced, alone)
        self.assertEqual(json.loads(last), json.loads(fresh))

    def test_a_count_overtaken_by_a_change_is_not_published(self):
        """Пока «Слоты» считаются без замка, состояние сменилось (смена — под замком, посреди счёта): посчитанное по
        старому снимку Desk нового состояния не становится, страница — счёт нового состояния."""
        from unittest import mock
        app, first, real = self.app, [], craftdesk.Desk.slots

        def slots(desk, holders=()):
            if not first:
                first.append(desk)
                with app.cond:
                    app._bump()
            return real(desk, holders)
        with mock.patch.object(craftdesk.Desk, 'slots', slots):
            page = json.loads(self.app.craft_json('ru'))
        with app.cond:
            state, desk, ready = app._desks['ru']
            self.assertEqual((state, ready), (app.state_version, True))
            self.assertIsNot(desk, first[0])
            app._desks.clear()
            app._craft, app._grow_mem = (None, None), (None, {})
        self.assertEqual(page['slots'], json.loads(self.app.craft_json('ru'))['slots'])



class AuthorFloorTest(DeskCase):
    """Пороги автора («стат от N» со сроком) — тревоги «Игры»: в «Крафте» их нет вовсе (механизм, §3; задание 9) — ни в
    мере, ни в планке, ни в «Слотах», ни в строке «КРАФТ»; окно сравнения решает с ними, как договорено."""

    def desks(self):
        with self.app.cond:
            self.app.view('ru')
            args, kw = self.app._desk_args['ru'], dict(self.app._desk_kw['ru'], grow={})
        bare = list(args)
        bare[2] = dict(args[2], floors={})
        return args[2], craftdesk.Desk(*args, lang='ru', **kw), craftdesk.Desk(*bare, lang='ru', **dict(kw, grow={}))

    def test_the_craft_measure_is_the_same_without_them(self):
        """У оружия порог автора «уровень приспешников от +3»; у синего скипетра с духом группа приспешников свободна —
        строка «+3» порог переходит. Исход каждой строки, ответ скипетру и надетому, «Слоты» — те же, что у плана без
        порогов."""
        self.assertTrue(self.app.take_copy(item_text('Скипетры', 'Волшебный', 'Гремящий скипетр', props=['Дух: 152'], ilvl=70,
                                                     mods=[mod_text(self.cat, 'LocalIncreasedSpiritPercent6', 52)]), ts=500.0))
        at, d, d0 = self.desks()
        key = d.keys['weapon']
        self.assertTrue((at.get('floors') or {}).get(key))
        item = self.app.copied
        self.assertEqual(d.answer('weapon', key, item, None), d0.answer('weapon', key, item, None))
        for side in ('P', 'S'):
            self.assertEqual([(r['id'], g['cls'], g['value']) for r, g in d.core.side_lines('weapon', key, item, side)],
                             [(r['id'], g['cls'], g['value']) for r, g in d0.core.side_lines('weapon', key, item, side)])
        worn = d.worn[key]['item']
        self.assertEqual(d.answer('weapon', key, worn, 'worn'), d0.answer('weapon', key, worn, 'worn'))
        rows = itemcopy.slot_rows(self.app.view())
        self.assertEqual(d.slots(rows), d0.slots(rows))

    def test_the_comparison_window_keeps_them(self):
        """Скопированный скипетр «+3» переходит порог автора: в окне сравнения строка порога есть (там он решает, как
        договорено), а строка «КРАФТ» посчитана своей мерой."""
        c = self.cat
        text = item_text('Скипетры', 'Редкий', 'Проба', 'Гремящий скипетр', props=['Дух: 128'], ilvl=60, mods=[
            mod_text(c, 'LocalIncreasedSpiritPercent2', 28), mod_text(c, 'GlobalMinionSpellSkillGemLevelWeapon3')])
        self.assertTrue(self.app.take_copy(text, ts=500.0))
        row = next(r for r in self.app.view()['copy']['rows'] if r['slot'] == 'weapon')
        self.assertTrue([ln for ln in row['st']['lines'] if ln.get('cls') == 'floor'])
        self.assertIsNotNone(row['craftLine'])



RES = ('res_fire', 'res_cold', 'res_lightning', 'res_chaos')


def with_res_first(at, slot):
    """Списки этапа at, где у слота сопротивления решают по порядку, до щита: они тогда своей строкой, а не внутри живучести героя
    (herostats.defended), и верный шаг предмета — сущность сопротивления, а не щита."""
    one = at['lists'][slot]
    first = [x for x in one['order'] if x['id'] not in RES + ('es',)] + [{'id': s} for s in RES]
    return dict(at, lists=dict(at['lists'], **{slot: dict(one, order=first, sum=[{'id': 'es'}], tie=[])}))


def res_first(case, slot):
    """«Крафт» того же героя с таким списком слота (with_res_first)."""
    with case.app.cond:
        case.app.view('ru')
        args = list(case.app._desk_args['ru'])
        args[2] = with_res_first(args[2], slot)
        return craftdesk.Desk(*args, lang='ru', **dict(case.app._desk_kw['ru'], icons=set()))
# этап нового вида (задание 1): общий список — приспешники и дух «решают по порядку», сопротивления «складываются»; свой
# список доспеха — как у автора на «Картах» (энергощит первым, дух — «если остальное равно»); свой пустой — у кольца
LIST_STAGES = [dict(STAGES[0], stats={'order': ['minion_level', 'spirit'], 'sum': list(RES), 'tie': []},
                    slotStats={'body': {'order': ['es'], 'sum': list(RES), 'tie': ['spirit']},
                               'ring': {'order': [], 'sum': [], 'tie': []}})]
BODY_ES3 = ['LocalIncreasedEnergyShieldPercent5', 'IncreasedSpirit7', 'IncreasedLife5']
# доспех в работе: два префикса (энергощит, здоровье) и суффикс холода — свободны префикс и два суффикса
ES_BODY = ('Нательные доспехи', 'Редкий', 'Проба', 'Нечестивое облачение')
ES_BODY_MODS = ['LocalIncreasedEnergyShieldPercent5', 'IncreasedLife5', 'ColdResist4']


class SlotListTest(DeskCase):
    """Задание 10: крафт читает действующий список своего слота (herostats.slot_list) — по нему решает, что нужно, и в
    каком порядке: «решают по порядку» по местам, затем «складываются», затем «если остальное равно»."""
    stages = LIST_STAGES

    def test_the_slot_list_is_the_order(self):
        """Статы слота — его список; место для «выше по списку»: энергощит доспеха — 0, сопротивления — 1, дух — 2.
        Ключ слота — первый стат верхней группы, который класс несёт: у доспеха — энергощит. Пустой свой список кольца —
        ничего не ищут."""
        d = self.served()
        c = d.core
        self.assertEqual(c.want_of('body'), ['es'] + list(RES) + ['spirit'])
        self.assertEqual(c.levels('body'), dict({'es': 0, 'spirit': 2}, **{x: 1 for x in RES}))
        self.assertEqual(c.want_of('ring'), [])
        self.assertEqual(c.want_of('helmet')[:2], ['minion_level', 'spirit'])
        sb = d.slot_base('body')
        self.assertEqual(d.key_of('body', sb['cls'], sb['page'], sb['item'], d.ilvl)['stat'], 'es')

    def test_the_essence_of_a_blue_body_goes_to_the_first_stat(self):
        """Синий доспех: сущность — по порядку списка доспеха (энергощит первым), а не той, что даёт больше долей лучшего
        аффикса (сопротивление); первыми в списке сопротивления — сущность сопротивления."""
        text = item_text('Нательные доспехи', 'Волшебный', 'Прочное Нечестивое облачение', props=['Энергетический щит: 171'],
                         mods=[mod_text(self.cat, 'IncreasedLife5')])
        self.assertTrue(self.app.take_copy(text, ts=300.0))
        d = self.served()
        key = d.keys['body']
        got = d.core.essence('body', key, self.app.copied)
        self.assertEqual((got[1]['cls'], got[1]['tier'], got[1]['stats'][:1]), (1, 0, ['es']))
        with self.app.cond:
            args = list(self.app._desk_args['ru'])
            kw = dict(self.app._desk_kw['ru'], grow={})
        args[2] = with_res_first(args[2], 'body')
        first = craftdesk.Desk(*args, lang='ru', **kw)
        got = first.core.essence('body', key, self.app.copied)
        self.assertIn(got[1]['stats'][0], RES)

    def test_a_step_on_the_first_stat_goes_first(self):
        """Доспех в работе со свободным префиксом (энергощит) и свободными суффиксами (сопротивления): у шагов префикса —
        место энергощита (0), суффикса — «складываются» (1); шаг — в префикс. Внутри стадии место в списке решает раньше
        «шанс × прибавка»: шаг на место 0 с малым шансом — раньше шага на место 1 с большим. Задание 43: Сфера возвышения
        при цели на обеих сторонах — один шаг без стороны (место — верхнее из целей)."""
        self.assertTrue(self.app.take_copy(item_text(*ES_BODY, props=['Энергетический щит: 300'],
                                                     mods=[mod_text(self.cat, x) for x in ES_BODY_MODS]), ts=330.0))
        d = self.served()
        a = d.core.answer('body', d.keys['body'], self.app.copied)
        self.assertEqual(a['kind'], 'next')
        self.assertEqual({(s['side'], s['tier']) for s in a['steps']}, {('P', 0), ('S', 1), (None, 0)})
        self.assertEqual((a['step']['side'], a['step']['tier']), ('P', 0))
        few = {'stage': 'dear', 'top': 1, 'tier': 0, 'p': 0.05, 'mean': 0.1}
        many = {'stage': 'dear', 'top': 1, 'tier': 1, 'p': 0.9, 'mean': 0.9}
        self.assertIs(d.core.pick([many, few], 'rare'), few)

    def test_a_socket_is_kept_for_a_stat_above_the_need(self):
        """«Нужды раньше порядка» убраны: свободное гнездо доспеха нужде сопротивления не отдают — в него встанет руна
        энергощита, а энергощит в списке доспеха выше; синий шлем — сущности стата выше (уровень приспешников), если такая
        есть. Средство идёт нужде только со слота, в списке которого её стат есть."""
        d = self.served()
        key = d.keys['body']
        res = d._res_needs({s: 10 for s in RES})
        self.assertFalse([r for r in res if r['key'] == key and r['kind'] in ('rune', 'swap')])
        self.assertTrue(d.core.above({'kind': 'rune', 'key': key, 'opts': {'res_fire': {'cands': []}}}, 'res_fire'))
        self.assertFalse([r for r in res if r.get('slot') == 'ring'])
        # без своего списка доспеха (общий список: энергощит — «складываются», как сопротивления) гнездо нужде отдают
        with self.app.cond:
            args = list(self.app._desk_args['ru'])
            kw = dict(self.app._desk_kw['ru'], grow={})
        at = dict(args[2])
        at['lists'] = dict(at['lists'], body=at['lists']['helmet'])
        args[2] = at
        common = craftdesk.Desk(*args, lang='ru', **kw)
        self.assertTrue([r for r in common._res_needs({s: 10 for s in RES}) if r['key'] == key and r['kind'] == 'rune'])

    def test_a_rare_cell_carries_its_number(self):
        """Клетка «редкий» на «На столе» — номер стата в «решают по порядку» (как в окне сравнения): у скипетра уровень
        приспешников — 1, дух — 2."""
        d = self.served()
        key = d.keys['weapon']
        card = d.table_card(d.worn[key]['item'], [{'slot': 'weapon'}])
        nums = sorted(c['n'] for side in ('P', 'S') for c in card['cells'][side] if c['kind'] == 'rare')
        self.assertEqual(nums, [1, 2])

    def test_nothing_is_sought_on_an_empty_own_list(self):
        """Свой список кольца пуст: на кольце ничего не ищут — «Не вкладывать · на этом слоте ничего не ищем» в строке
        «КРАФТ» и в «Слотах»; новые предметы «Нужд» туда не идут."""
        self.assertTrue(self.app.take_copy(ring_text('Кольцо с рубином', '+25(20-30)% к сопротивлению огню'), ts=310.0))
        d = self.served()
        a = d.answer('ring', d.keys['ring'], self.app.copied, 'better')
        self.assertEqual((a['kind'], str(a['answer']), str(a['why'])), ('keep', 'Готово', 'на этом слоте ничего не ищем'))
        row = d.row_of('ring')
        self.assertEqual((str(row['done']['answer']), str(row['done']['why'])), ('Готово', 'на этом слоте ничего не ищем'))
        self.assertFalse([w for row in d.needs() for w in row.get('fixes') or () if w.get('what') == 'new' and str(w.get('where')) == 'Кольцо'])


class TwoListsTest(DeskCase):
    """Задание 18: страница «Крафт» раскладывает строки слотов в два списка — «Улучшение надетого» (upgrade: шаг, который
    окно называет надетому) и «Поиск экипировки» (seek: что искать на слот — только о новой базе). Оба — из одних строк
    поля slots ответа /api/craft; слот может стоять в обоих."""

    def rows(self, d):
        return [r for g in d.slots(itemcopy.slot_rows(self.app.view())).values() for r in g]

    @staticmethod
    def planned(d, slot, name):
        """План зовёт на место уникальный предмет name, и дело до него дошло (top строки места на «Игре»)."""
        goal = {'id': 'planned', 'slot': slot, 'title': name, 'unique': name, 'uniqueNames': [name]}
        d.plan = dict(d.plan, goals=list(d.plan.get('goals') or ()) + [goal])
        row = d.holders.get(slot) or {}
        d.holders = dict(d.holders, **{slot: dict(row, base=dict(row.get('base') or {}, top={'id': 'planned', 'title': name}))})

    def test_the_upgrade_is_the_window_step(self):
        """Б: строка «Улучшения надетого» — ровно у слота, чьему надетому окно называет шаг («Дальше: …»), с тем же
        средством, целью и шансом; у пустого слота её нет. Название — база надетого, не имя предмета: редкий «Кровавая
        песнь» — «Гремящий скипетр», волшебный «Тиара волшебника надзирателя» — «Тиара волшебника». Шанс для порядка —
        как он читается: у верного шага — 1."""
        d = self.served()
        rows = self.rows(d)
        self.assertEqual(sorted(r['slot'] for r in rows), sorted(s['id'] for s in SLOTS))
        for r in rows:
            key = d.keys.get(r['slot'])
            item = (d.worn.get(key) or {}).get('item')
            a = d.answer(r['slot'], key, item, 'worn') if item else None
            st = a.get('step') if a and a.get('kind') in ('next', 'yes') and isinstance(a.get('step'), dict) else None
            u = r['upgrade']
            if st is None:
                self.assertIsNone(u, r['slot'])
                continue
            self.assertEqual((str(u['tool']), str(u['aim']), str(u['odds'])),
                             (str(st['tool']), str(st['aim']), str(st['odds'])), r['slot'])
        up = {r['slot']: r['upgrade'] for r in rows if r['upgrade']}
        self.assertEqual(set(up), {'weapon', 'helmet', 'body'})
        self.assertEqual(PAIR.sub('', str(up['weapon']['base'])), 'Гремящий скипетр')
        self.assertEqual(PAIR.sub('', str(up['helmet']['base'])), 'Тиара волшебника')
        self.assertEqual((up['helmet']['p'], str(up['helmet']['odds'])), (1.0, 'наверняка'))
        self.assertLess(up['weapon']['p'], 1.0)

    def test_the_search_row_says_what_to_seek(self):
        """В (задание 22 — строка find): у каждого слота — строка «Поиска» в одном состоянии: слот пуст — с пометкой;
        шанс найти лучше надетого; искать нечего — на этом слоте ничего не ищем (база надетого), надет уникальный, которого
        зовёт план (его имя). Шага надетого в строке «Поиска» нет — он в upgrade."""
        d = self.served()
        rows = {r['slot']: r for r in self.rows(d)}
        for s in ('gloves', 'boots', 'belt', 'amulet', 'ring'):
            self.assertTrue(rows[s]['find'].get('empty'), s)
        for s in ('weapon', 'helmet', 'body'):
            f = rows[s]['find']
            self.assertEqual((f['state'], f.get('empty')), ('odds', False), s)
            self.assertGreater(f['p'], 0, s)
            self.assertNotIn('next', f)
        # на слоте ничего не ищут — строка всё равно называет надетое (задание 19)
        none = d._find('helmet', {'none': True})
        self.assertEqual((none['state'], PAIR.sub('', str(none['base']))), ('none', 'Тиара волшебника'))
        key = d.keys['helmet']
        d.worn[key] = dict(d.worn[key], item=dict(d.worn[key]['item'], rarity='unique', name='Ремень Мегинорда'))
        self.planned(d, 'helmet', 'Ремень Мегинорда')
        got = d._find('helmet', {})
        self.assertEqual((got['state'], PAIR.sub('', str(got['base']))), ('unique', 'Ремень Мегинорда'))

    def test_a_prep_step_names_the_step_it_is_for(self):
        """Дополнение 2, А: подготовительный шаг (снятие очернённого мусора) — вместе с шагом, ради которого он, словами
        строки «потом» окна; справа — шанс того шага, место в списке — по нему, не «наверняка» снятия."""
        junk = '\n'.join(['+2 к уровню всех камней умений приспешников', '{ Очернённое Суффикс "Проба" (Уровень: 1) }',
                          'Регенерация 8(6.1-9) здоровья в секунду', '{ Суффикс "Проба" (Уровень: 1) }', '+22(21-24) к интеллекту'])
        self.wear(HELM4.replace('+2 к уровню всех камней умений приспешников', junk), 'helmet')
        self.known()
        d = self.served()
        key = d.keys['helmet']
        a = d.answer('helmet', key, d.worn[key]['item'], 'worn')
        then = next(r for r in a['rows'] if str(r['label']) == 'потом')
        u = {r['slot']: r for r in self.rows(d)}['helmet']['upgrade']
        self.assertEqual((str(i18n.join(' → ', [u['then']['tool'], u['then']['aim']])), str(u['then']['odds'])),
                         (str(then['text']), str(then['odds'])))
        self.assertEqual((str(u['odds']), u['or']), ('наверняка', []))           # шаг окна — само снятие
        self.assertLess(u['p'], 1.0)
        self.assertEqual(str(u['then']['odds']), str(craftdesk.luck_words(u['p'])))
        # шаг не подготовительный — «потом» нет
        self.assertIsNone(d.then_step('helmet', key, d.worn[key]['item'], {'act': 'exalt'}))

    def test_lower_tiers_go_grey_and_the_whole_step_places_the_row(self):
        """Дополнение 2, Б: у шага с несколькими ступенями цели остальные — строками «или» окна со своим шансом (серым под
        строкой); справа — шанс первой ступени, место строки в списке — по шансу шага целиком (любая цель)."""
        d = self.served()
        step = {'act': 'exalt', 'side': 'S', 'p': 0.3, 'pTop': 0.04, 'tool': ['Exalted Orb'], 'aim': [],
                'by': [(1, ['res_fire'], 0.04), (2, ['res_cold'], 0.26)]}

        class Core:
            def answer(self, *args, **kw):
                return {'kind': 'next', 'step': step}
        d.after_core = Core
        d.worn_pre = lambda key, item: []
        d.answer = lambda *args, **kw: {'kind': 'next', 'step': {'tool': 'Сфера возвышения', 'aim': 'поймать сопротивление огню',
                                                                 'odds': '4,0%', 'icons': []}}
        u = d.upgrade_of('body')
        self.assertEqual([(str(x['text']), str(x['odds'])) for x in u['or']], [('или сопротивление холоду', '26%')])
        self.assertEqual((u['then'], u['p'], str(u['odds'])), (None, craftdesk.shown(0.3), '4,0%'))
        # одна ступень — серых строк нет, место — по её шансу
        step.update(p=0.04, by=[(1, ['res_fire'], 0.04)])
        u = d.upgrade_of('body')
        self.assertEqual((u['or'], u['p']), ([], craftdesk.shown(0.04)))

    def test_a_unique_is_named_in_the_page_language(self):
        """Задание 19, ответ ведущей 3: копия русского клиента пишет «Ремень Мегинорда»; на английской странице строка
        пишет «Meginord's Girdle», на русской и немецкой — «Местное (English)», как базы; уникального, которого нет в
        каталоге, — как в копии."""
        en = "Meginord's Girdle"
        local = {lang: next((w for w, e in ((self.cat['lang'].get(lang) or {}).get('uniques') or {}).items()
                             if (e == en or (isinstance(e, list) and en in e))), None) for lang in ('ru', 'de')}
        self.assertTrue(local['ru'] and local['de'])
        item = {'rarity': 'unique', 'lang': 'ru', 'name': local['ru'], 'base_en': 'Rawhide Belt',
                'base': self.cat['lang']['ru']['bases']['Rawhide Belt']}
        for lang, want in (('en', en), ('ru', '%s (%s)' % (local['ru'], en)), ('de', '%s (%s)' % (local['de'], en))):
            d = self.served(lang)
            self.assertEqual(str(d.worn_base(item)), want, lang)
            key = d.keys['belt']
            d.worn[key] = dict(d.worn.get(key) or {}, item=item)
            self.planned(d, 'belt', item['name'])
            got = d._find('belt', {})
            self.assertEqual((got['state'], str(got['base'])), ('unique', want), lang)
        stranger = dict(item, name='Пояс, которого нет в каталоге')
        self.assertEqual(self.served('en').worn_base(stranger), 'Пояс, которого нет в каталоге')

    def test_the_window_compares_bases_like_the_page(self):
        """Дополнение 2, вопрос 1: строка окна «искать» называет обе стороны сравнения, как строка «Поиска экипировки»:
        «энергощит базы в 2,1 раза выше надетого»; надетое без этой защиты — «энергощит базы 90»."""
        d = self.served()
        name = d.stat_name('es', short=True)          # как в факте базы (base_fact)
        f = dict({'kind': 'base', 'ok': True, 'name': name, 'new': 90, 'words': 'в 2,1 раза выше'}, **d.said('es', True))
        low = str(d.game.low(name))
        self.assertEqual(str(d._fact_words(f)), '%s базы в 2,1 раза выше надетого' % low)
        self.assertEqual(str(d._fact_words(dict(f, words=None))), '%s базы 90' % low)


class WaitTest(DeskCase):
    """Задание 10, пункт 7: «Готово на сейчас» — только когда ничего не может лечь. Свободное стоящее место есть, а средства
    герою не падают — «Пока нечем» с фактом: какие места свободны и какое средство начнёт падать."""
    stages = LIST_STAGES

    def low(self, ilvl):
        with self.app.cond:
            self.app.view('ru')
            args = list(self.app._desk_args['ru'])
            kw = dict(self.app._desk_kw['ru'], grow={})
        args[6], args[7] = ilvl, 5
        return craftdesk.Desk(*args, lang='ru', **kw)

    def test_free_places_and_nothing_falls(self):
        """Доспех в работе, свободны префикс и два суффикса, предметы падают с зон 1-го уровня: ни Сфера возвышения, ни
        кость не падают — «Позже · ждёт: Сфера возвышения, падает с зоны «…» · свободны 1 префикс и 2 суффикса» (в
        кампании — зона маршрута впереди героя по имени, задание 11, пункт 2); средства падают — шаг есть."""
        self.assertTrue(self.app.take_copy(item_text(*ES_BODY, props=['Энергетический щит: 300'],
                                                     mods=[mod_text(self.cat, x) for x in ES_BODY_MODS]), ts=340.0))
        d = self.low(1)
        key = d.keys['body']
        a = d.core.answer('body', key, self.app.copied)
        self.assertEqual((a['kind'], a['inWork']), ('wait', True))
        why = str(d.wait_words(a))
        self.assertTrue(why.startswith('ждёт: Сфера возвышения'), why)
        self.assertTrue(why.endswith(', падает с зоны «%s» · свободны 1 префикс и 2 суффикса' % craftdesk.zone_name(self.cat, 'P1_3', 'ru')), why)
        self.assertEqual(self.served().core.answer('body', key, self.app.copied)['kind'], 'next')

    def test_done_only_when_nothing_can_land(self):
        """Все места заняты — «Готово на сейчас · все места заняты», и средства тут ни при чём."""
        c = self.cat
        self.wear(item_text('Нательные доспехи', 'Редкий', 'Полный доспех', 'Нечестивое облачение', props=['Энергетический щит: 171'],
                            mods=[mod_text(c, x) for x in BODY_ES3] + [mod_text(c, 'FireResist4'), mod_text(c, 'ColdResist4'),
                                                                        mod_text(c, 'LightningResist4')]), 'body')
        d = self.low(1)
        key = d.keys['body']
        a = d.core.answer('body', key, d.worn[key]['item'])
        self.assertEqual((a['kind'], str(d.done_words(a))), ('done', 'все места заняты'))


class LimitsTest(DeskCase):
    """Задание 10, пределы шага в крафте: дух — сколько займут умения (у умения цена автора, «Дух»). Предел выше духа героя —
    в «Нуждах» строка духа («Дух 164 из 300»); ниже — излишек духа не цель: место духа на скипетре — «запас»."""
    stages = LIST_STAGES

    def goals_with(self, cost):
        return GOALS[:-1] + [dict(GOALS[-1], spiritCost=cost)]

    def test_spirit_row_when_skills_lack_it(self):
        self.tearDown()
        self.goals = self.goals_with(300)
        self.setUp()
        d = self.served()
        row = next(r for r in d.needs() if r['id'] == 'spirit')
        self.assertEqual((row['state'], row['total'], row['cap'], row['lack'], row['unit']), ('open', 164, 300, 136, ''))

    def test_spirit_over_the_limit_is_spare(self):
        self.tearDown()
        self.goals = self.goals_with(100)
        self.setUp()
        d = self.served()
        self.assertFalse([r for r in d.needs() if r['id'] == 'spirit'])
        key = d.keys['weapon']
        places = d.core.places('weapon', key, d.worn[key]['item'])
        kinds = {pl.get('stat'): pl['kind'] for side in ('P', 'S') for pl in places[side] if pl['state'] == 'line'}
        self.assertEqual((kinds.get('minion_level'), kinds.get('spirit')), ('rare', 'reserve'))


class WindowLimitsTest(DeskCase):
    """Задание 10: строка «КРАФТ» окна берёт ответ окна с пределами шага (обход craft_verdict убран). Общий список этапа:
    дух — «решают по порядку»; предел духа 100 (цена автора у умения), у героя 164 — дух сверх предела."""
    goals = GOALS[:-1] + [dict(GOALS[-1], spiritCost=100)]

    def test_the_craft_line_takes_the_window_answer(self):
        """Доспех с духом 55 без здоровья и холода против надетого (дух 36, здоровье, холод): без предела дух тянет вверх, живучесть
        вниз — выбор за игроком; с пределом дух — излишек, решает живучесть — «хуже». Строке «КРАФТ» отдан ответ окна — «хуже»."""
        from unittest import mock
        seen = []
        real = craftdesk.Desk.answer

        def answer(desk, slot, key, item, verdict=None, **kw):
            seen.append(verdict)
            return real(desk, slot, key, item, verdict, **kw)
        text = item_text('Нательные доспехи', 'Редкий', 'Проба', 'Ратное облачение', props=['Броня: 100', 'Энергетический щит: 30'],
                         mods=[mod_text(self.cat, 'IncreasedSpirit7')])
        with mock.patch.object(craftdesk.Desk, 'answer', answer):
            self.assertTrue(self.app.take_copy(text, ts=320.0))
            rows = self.app.view()['copy']['rows']
        row = next(r for r in rows if r['slot'] == 'body')
        self.assertEqual(row['verdict'], 'worse')
        with self.app.cond:
            args = self.app._desk_args['ru']
        cat, at, worn, extra, ilvl = args[0], args[2], args[3], args[5], args[6]
        free = herostats.compare(cat, at, 'body', row['key'], self.app.copied, worn, extra, ilvl, hero=args[4])
        self.assertEqual((free['verdict'], free['by']['id'], free['whole']['split']), ('same', 'spirit', True))
        self.assertEqual(seen, [r['verdict'] for r in rows])



class CatchCacheTest(DeskCase):
    """Шанс «где ловить» запоминается на условие ловли (Desk.catch_at). Условие строят заново на каждый слот; после сборки
    мусора его id может достаться условию другого слота — чужого шанса оно брать не должно («Кольцо 2» с шансом «Кольца 1»).
    id() здесь подменён: оба условия получают один и тот же — так, как бывает, когда память освободилась и занята снова."""

    def test_a_condition_with_a_reused_id_gets_its_own_chance(self):
        from unittest import mock
        d = self.served()
        page = d.slot_base('body')['page']
        every, nothing = (lambda m: True), (lambda m: False)
        with mock.patch.object(craftdesk, 'id', lambda x: 1, create=True):
            got = d.catch_at(page, every, 'S', 70)
            none = d.catch_at(page, nothing, 'S', 70)
        self.assertGreater(got or 0, 0)
        self.assertIsNone(none)


# --- Задание 11 --------------------------------------------------------------------------------------------------------

# амулет ищет энергощит первым (свой список), сопротивления у него складываются; кольцо — только сопротивления
LIEGE_STAGES = [dict(STAGES[0], stats={'order': ['minion_level', 'spirit'], 'sum': list(RES), 'tie': []},
                     slotStats={'amulet': {'order': ['es'], 'sum': list(RES), 'tie': []},
                                'ring': {'order': [], 'sum': list(RES), 'tie': []},
                                'ring2': {'order': [], 'sum': list(RES), 'tie': []}})]


def amulet_text(mods, ilvl=72, name='Проба'):
    return item_text('Амулеты', 'Редкий', name, 'Амулет с лазуритом', mods=mods, ilvl=ilvl)


class Task11Case(DeskCase):
    slots = RINGS
    stages = LIEGE_STAGES

    def item(self, text):
        self.assertTrue(self.app.take_copy(text, ts=500.0), text)
        return self.app.copied

    def lords(self, d, slot, item):
        """Шаги ядра предмету в работе (планка — он сам) и из них — шаги с предзнаменованием владыки."""
        steps = d.core.steps(slot, d.keys[slot], item, item, True)
        return steps, [s for s in steps if s.get('lord')]

    def words(self, d, slot, item, s):
        """Шаг словами «На столе»: (чем — без английских половин названий, шанс)."""
        row = d.step_row(d.core.detail(dict(s), slot, d.keys[slot], item), bare=True)
        return PAIR.sub('', str(i18n.render(row['tool'], 'ru'))), row['odds'] and str(row['odds'])

    def amulet(self, ilvl=72):
        """Жёлтый амулет в работе: префикс энергощита, суффиксы заняты тремя сопротивлениями — свободны два префикса."""
        c = self.cat
        return self.item(amulet_text([mod_text(c, 'IncreasedEnergyShield6'), mod_text(c, 'FireResist5'), mod_text(c, 'ColdResist5'),
                                      mod_text(c, 'LightningResist5')], ilvl=ilvl))


class LiegeOmenTest(Task11Case):
    """Задание 11, пункт 6: предзнаменование владыки — средство сужения, как предзнаменование стороны. С ним все варианты
    раскрытия — строки этого владыки на стороне кости; только челюсть и ключица, кость — Сохранившаяся; строк со свободной
    группой не больше трёх — 100%, больше — без числа (весов нет), и такой шаг не выше шага с известным шансом; шаг —
    только когда строка владыки — стат списка слота; предзнаменование — только то, что падает (с 65-го уровня). Герой — на
    карте 72-го уровня."""

    def test_amulet_prefix_of_kurgal_is_sure_to_be_among_the_variants(self):
        """Амулет 72-го уровня, суффиксы заняты: у Кургала на префиксе три строки, одна — энергощит от нательного доспеха
        (стат списка амулета): вариантами будут все — «Сохранившаяся ключица + Предзнаменование чернокровных · 100%»,
        предзнаменования стороны не нужно (другая сторона полна). У Аманаму на префиксе четыре строки (одна — защита, в ней
        энергощит) — без числа, шагом ответа он не идёт; у Уламана нужного стата нет — шага нет. В «что брать» у
        шага владыки серой строки о владыках нет: все варианты — его строки."""
        item = self.amulet()
        d = self.served()
        steps, lords = self.lords(d, 'amulet', item)
        by = {s['lord']: s for s in lords}
        self.assertEqual(sorted(by), ['amanamu', 'kurgal'])
        k = by['kurgal']
        self.assertEqual((k['side'], k['tool'], k['certain'], k['unknown']),
                         ('P', ['Preserved Collarbone', None, 'Omen of the Blackblooded'], True, False))
        self.assertTrue(all('es' in g['stats'] for _m, g in k['aim']), k['aim'])
        self.assertEqual(self.words(d, 'amulet', item, k), ('Сохранившаяся ключица + Предзнаменование чернокровных', 'наверняка'))
        self.assertTrue(by['amanamu']['unknown'])
        self.assertEqual(self.words(d, 'amulet', item, by['amanamu']),
                         ('Сохранившаяся ключица + Предзнаменование властителя', None))
        self.assertFalse(d.core.pick(steps, 'rare').get('unknown'))
        key = d.keys['amulet']
        pick = d.pick_list('amulet', key, d.core.detail(dict(k), 'amulet', key, item), item)
        self.assertTrue(pick['rows'])
        self.assertNotIn('lich', pick)

    def test_ring_suffix_lords_have_no_known_chance(self):
        """Кольцо 72-го уровня, префиксы заняты, суффиксы свободны: у каждого владыки на суффиксе кольца больше трёх строк
        (Аманаму 5, Кургал 6, Уламан 4), среди них двойные сопротивления — стат списка кольца: шаги есть, все — «шанс
        неизвестен»; шагом ответа идёт шаг с известным шансом."""
        c = self.cat
        item = self.item(ring_text('Кольцо с лазуритом', '+25(20-30) к максимуму маны', 'Редкий', mods=[
            mod_text(c, 'IncreasedLife2'), mod_text(c, 'IncreasedMana1'), mod_text(c, 'IncreasedAccuracy5')]))
        d = self.served()
        steps, lords = self.lords(d, 'ring', item)
        self.assertEqual(sorted(s['lord'] for s in lords), ['amanamu', 'kurgal', 'ulaman'])
        self.assertTrue(all(s['unknown'] and s['side'] == 'S' and s['tool'][1] is None for s in lords), lords)
        self.assertIsNone(self.words(d, 'ring', item, lords[0])[1])
        self.assertFalse(d.core.pick(steps, 'rare').get('unknown'))

    def test_a_step_of_unknown_chance_is_never_above_a_known_one(self):
        """Шаг с неизвестным шансом — последним в своей стадии и только когда шага с известным шансом нет ни в одной."""
        core = self.served().core
        unknown = {'stage': 'once', 'top': 1, 'tier': 0, 'p': 0.0, 'mean': 5.0, 'unknown': True}
        dear = {'stage': 'dear', 'top': 2, 'tier': 0, 'p': 0.1, 'mean': 1.0}
        once = dict(dear, stage='once')
        self.assertIs(core.pick([unknown, dear], 'rare'), dear)
        self.assertIs(core.pick([unknown, once], 'rare'), once)
        self.assertIs(core.pick([unknown], 'rare'), unknown)

    def test_lords_and_their_source_are_in_the_rules(self):
        """Владыка каждого предзнаменования и главный факт с источником — в правилах каталога (правка ведущей 4)."""
        rule = self.cat['craft']['rules']
        lo = rule['liegeOmens']
        self.assertEqual(sorted(lo['lords'].values()), ['amanamu', 'kurgal', 'ulaman'])
        self.assertEqual(sorted(lo['lords']), sorted(lo['names']))
        src = rule['src']['liegeOmens']
        self.assertIn('ВСЕ варианты раскрытия', src)
        self.assertIn('Prohibited Library', src)
        self.assertIn('top_player_methods.md', src)

    def test_no_lord_omen_on_armour_below_their_level_or_where_they_do_not_fall(self):
        """Шлем — ребро: предзнаменования владык на броню не действуют — шага нет. Амулет 60-го уровня — строк владык нет
        (они с 65-го). Предметы падают 63-го уровня — предзнаменования владык не падают (с 65-го), шага нет и у амулета
        72-го, хотя Сохранившаяся ключица падает (с 61-го)."""
        c = self.cat
        helm = self.item(item_text('Шлемы', 'Редкий', 'Проба', 'Тиара волшебника', props=['Энергетический щит: 90'], ilvl=72,
                                   mods=[mod_text(c, 'IncreasedLife2'), mod_text(c, 'IncreasedMana1'),
                                         mod_text(c, 'IncreasedAccuracy5')]))
        self.assertEqual(self.lords(self.served(), 'helmet', helm)[1], [])
        self.assertEqual(self.lords(self.served(), 'amulet', self.amulet(60))[1], [])
        item = self.amulet()
        d = self.served()
        d.ilvl = 63
        self.assertEqual((d.falls('Preserved Collarbone'), d.falls('Omen of the Blackblooded')), (True, False))
        self.assertEqual(self.lords(d, 'amulet', item)[1], [])


class DoneSideTest(Task11Case):
    """Задание 11, пункт 1: «Готово на сейчас» при свободных местах — факт о стороне (задание 8, 3.1а, п. 4): «на префиксах
    для героя ничего нет»; где кроме свойств владык, которых мера не ценит, лечь нечему, — те же слова (часть Д задания 28,
    слова автора: «если есть что улучшать мы получаем подсказку, если нечего, то нечего»); ценит что-то из них, а шага нет,
    — «…для героя — только свойства владык»; шаг есть — не «Готово» (LiegeNoStepTest)."""

    @staticmethod
    def places(p, s):
        return {'places': {'P': [{'state': 'line'}] * (3 - p) + [{'state': 'free'}] * p,
                           'S': [{'state': 'line'}] * (3 - s) + [{'state': 'free'}] * s}}

    def test_words_of_the_sides(self):
        """Стороны с одним фактом — одной фразой, с разными — через «·»: сначала «ничего нет», потом свойства владык; сторона,
        где лечь могут только свойства владык, которых мера не ценит, — «ничего нет», как без них."""
        side = {}
        d = self.served()
        d.lich_side = lambda slot, key, item, s, core=None: side.get(s)
        done = lambda p, s: str(d.done_words(self.places(p, s), 'ring', 'ring', {}))        # noqa: E731
        self.assertEqual(done(0, 0), 'все места заняты')
        self.assertEqual(done(2, 1), 'на префиксах и суффиксах для героя ничего нет')
        side.update(S='blind')
        self.assertEqual(done(2, 1), 'на префиксах и суффиксах для героя ничего нет')
        side.update(P='valued', S=None)
        self.assertEqual(done(1, 1), 'на суффиксах для героя ничего нет · на префиксах для героя — только свойства владык')
        side.update(P='blind', S='blind')
        self.assertEqual(done(1, 1), 'на префиксах и суффиксах для героя ничего нет')
        side.update(P='blind', S='valued')
        self.assertEqual(done(1, 1), 'на префиксах для героя ничего нет · на суффиксах для героя — только свойства владык')
        en = self.served('en')
        en.lich_side = d.lich_side
        side.update(P=None, S='valued')
        text = json.dumps(i18n.render([en.done_words(self.places(1, 1), 'ring', 'ring', {})], 'en'), ensure_ascii=False)
        self.assertFalse(i18n.CYR.search(text), text)

    def test_lord_lines_of_a_side(self):
        """Кольцо 72-го уровня: на префиксе строки владык есть, но ни одной из них таблица статов не знает — 'blind'; на
        суффиксе — двойные сопротивления, стат списка кольца, — 'valued'. Кольцо 60-го уровня — строк владык нет (None). У
        шлема строк владык на префиксе нет."""
        c = self.cat
        ring = self.item(ring_text('Кольцо с лазуритом', '+25(20-30) к максимуму маны', 'Редкий', mods=[mod_text(c, 'IncreasedLife2')]))
        d = self.served()
        key = d.keys['ring']
        self.assertEqual((d.lich_side('ring', key, ring, 'P'), d.lich_side('ring', key, ring, 'S')), ('blind', 'valued'))
        low = self.item(item_text('Кольца', 'Редкий', 'Проба', 'Кольцо с лазуритом', extra=[['+25(20-30) к максимуму маны (implicit)']],
                                  mods=[mod_text(c, 'IncreasedLife2')], ilvl=60))
        d = self.served()
        self.assertEqual((d.lich_side('ring', key, low, 'P'), d.lich_side('ring', key, low, 'S')), (None, None))
        helm = self.item(item_text('Шлемы', 'Редкий', 'Проба', 'Тиара волшебника', props=['Энергетический щит: 90'], ilvl=72,
                                   mods=[mod_text(c, 'IncreasedLife2')]))
        d = self.served()
        self.assertIsNone(d.lich_side('helmet', d.keys['helmet'], helm, 'P'))


class ZoneAheadTest(DeskCase):
    """Задание 11, пункт 2: в кампании средство «начнёт падать» с зоны маршрута впереди героя, названной по имени (первая
    с уровнем от N — как у «позже: от +N»); на картах — «с карт TN»; впереди на маршруте зоны такого уровня нет — уровнем
    («с зон N-го уровня»): у интерлюдий данные игры знают только младший уровень, «с карт» было бы неправдой."""

    def test_the_first_zone_ahead_by_name(self):
        d = self.served()
        steps = d.plan['steps']
        i = next(n for n, s in enumerate(steps) if s.get('zone') == 'P1_3')
        lvl = d.levels.get('P1_3') or self.cat['areas']['P1_3']['level']
        d.pos = 0
        self.assertEqual(d.zone_ahead(lvl), 'P1_3')
        self.assertEqual(str(d.drop_where(lvl)), 'с зоны «%s»' % craftdesk.zone_name(self.cat, 'P1_3', 'ru'))
        d.pos = i + 1
        self.assertNotEqual(d.zone_ahead(lvl), 'P1_3')          # пройденная зона — уже не впереди
        self.assertEqual(str(d.drop_where(72)), 'с карт T8')
        self.assertIsNone(d.zone_ahead(64))
        self.assertEqual(str(d.drop_where(64)), 'с зон 64-го уровня')


class PrepTest(Task11Case):
    """Задание 11, пункт 3 (путь 2): крафт подаёт herostats.compare паспорта и итоги модели героя, посчитанные раз на свой
    счёт (prep), — ответ тот же, что без prep; кэша в herostats и itemstats нет."""

    def test_the_answer_with_prep_is_the_answer_without(self):
        c = self.cat
        items = [self.amulet(), self.item(ring_text('Кольцо с лазуритом', '+25(20-30) к максимуму маны', 'Редкий',
                                                    mods=[mod_text(c, 'IncreasedLife2'), mod_text(c, 'ColdResist2')]))]
        d = self.served()
        seen = 0
        for slot, item in [('amulet', items[0]), ('ring', items[1]), ('ring2', items[1])] + [
                (s, d.worn[k]['item']) for s, k in d.keys.items() if k in d.worn]:
            key = d.keys[slot]
            for worn in (d.worn, {}):
                args = (self.cat, d.at, slot, key, item, worn, d.extra, d.ilvl, 'ru')
                plain = herostats.compare(*args, hero=d.hero, limits=d.at.get('limits'))
                fast = herostats.compare(*args, hero=d.hero, limits=d.at.get('limits'), prep=d.prep)
                self.assertEqual(json.dumps(i18n.render(fast, 'ru'), ensure_ascii=False, sort_keys=True),
                                 json.dumps(i18n.render(plain, 'ru'), ensure_ascii=False, sort_keys=True), slot)
                seen += plain is not None
        self.assertGreater(seen, 4)


class StateKeyTest(DeskCase):
    """Задание 11, пункт 3 (путь 4): без смены «Крафт» не пересчитывается — ответ помнится по версии состояния сервера;
    каждая запись состояния (лог, план, надетое, «На столе», настройки игры, язык) даёт новый ключ — следующий запрос
    считает заново: «Нужды» и «Слоты» — новым Desk, «На столе» — тем же Desk (копия их не меняет)."""
    slots = RINGS

    def count(self, lang='ru'):
        """craft_json и сколько Desk построено за запрос."""
        from unittest import mock
        made, real = [], craftdesk.Desk.__init__

        def init(desk, *a, **k):
            made.append(1)
            real(desk, *a, **k)
        with mock.patch.object(craftdesk.Desk, '__init__', init):
            text = self.app.craft_json(lang)
        return text, len(made)

    def key(self):
        with self.app.cond:
            return self.app._craft[0]

    def test_no_change_no_count(self):
        first, n = self.count()
        self.assertEqual(n, 1)
        again, n = self.count()
        self.assertIs(again, first)
        self.assertEqual(n, 0)

    def test_every_write_changes_the_key(self):
        app, c = self.app, self.cat
        self.count()
        root = Path(self.tmp.name)
        config = root / 'config.ini'
        config.write_text('[DISPLAY]\nitem_filter=Первый\nlanguage=ru\n', encoding='utf-8')
        app.config_path = config

        def log():
            with open(self.log, 'a', encoding='utf-8') as f:
                f.write('2026/11/11 21:06:00 1 a [INFO Client 1] : Проба (Чародейка) достигает 71 уровня\n')
            app.tick()

        def plan():
            data = json.loads(self.plan.read_text(encoding='utf-8'))
            data['goals'] = data['goals'] + [{'id': 'b-life-11', 'slot': 'belt', 'part': 'life', 'stat': 'life', 'min': 40,
                                              'title': 'от 40'}]
            self.plan.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
            os.utime(self.plan, (1795990000, 1795990000))
            app.tick()

        def worn():
            self.wear(item_text('Перчатки', 'Редкий', 'Полные руки', 'Богатые перчатки', props=['Энергетический щит: 20'],
                                mods=[mod_text(c, x) for x in FULL_GLOVES], ilvl=60), 'gloves')

        def table():
            self.assertTrue(app.take_copy(ring_text('Кольцо с лазуритом', '+25(20-30) к максимуму маны', 'Волшебный',
                                                    mods=[mod_text(c, 'IncreasedAccuracy5', 135)]), ts=900.0))

        def settings():
            config.write_text('[DISPLAY]\nitem_filter=Второй\nlanguage=ru\n', encoding='utf-8')
            os.utime(config, (1795990100, 1795990100))
            app.tick()
        app.tick()          # настройки игры прочитаны: дальше — только их смена
        self.count()
        for name, write, desks in (('лог', log, 1), ('план', plan, 1), ('надетое', worn, 1), ('на столе', table, 0),
                                   ('настройки', settings, 1)):
            before = self.key()
            write()
            text, n = self.count()
            self.assertNotEqual(self.key(), before, name)
            self.assertEqual(n, desks, name)
            again, n = self.count()
            self.assertEqual((again is text, n), (True, 0), name)
        ru = self.key()
        en, n = self.count('en')
        self.assertNotEqual(self.key(), ru)
        self.assertEqual(n, 1)
        self.assertFalse(i18n.CYR.search(json.dumps(json.loads(en)['needs'], ensure_ascii=False)))


# --- Задание 11, правки ведущей ----------------------------------------------------------------------------------------

# кольцу и сапогам нужен только огонь: у кольца огонь дают группы «огонь» и «все сопротивления», у сапог — только «огонь»
FIRE_STAGES = [dict(STAGES[0], stats={'order': ['minion_level', 'spirit'], 'sum': list(RES), 'tie': []},
                    slotStats={'ring': {'order': [], 'sum': ['res_fire'], 'tie': []},
                               'ring2': {'order': [], 'sum': ['res_fire'], 'tie': []},
                               'boots': {'order': [], 'sum': ['res_fire'], 'tie': []}})]


class LiegeNoStepTest(Task11Case):
    """Задание 11, правка 2: мера ценит строку владыки на свободном месте, а шага к ней нет — не «Готово». Кольцо
    (ключица): предзнаменование владыки ещё не падает — «Пока нечем · … позже: Предзнаменование властителя — с карт T1»;
    падает — шаг с ним. Сапоги (ребро): кроме строки владыки лечь нечему — шаг обычной костью «шанс неизвестен» (среди трёх
    будет строка владыки), последний в стадии; кость не падает — «Пока нечем · … позже: Сохранившееся ребро …»."""
    stages = FIRE_STAGES

    def ring(self):
        """Кольцо 72-го: префиксы заняты, на суффиксах — огонь и все сопротивления, свободен один суффикс."""
        c = self.cat
        return self.item(ring_text('Кольцо с лазуритом', '+25(20-30) к максимуму маны', 'Редкий', mods=[
            mod_text(c, 'IncreasedLife2'), mod_text(c, 'IncreasedMana1'), mod_text(c, 'IncreasedAccuracy5'),
            mod_text(c, 'FireResist7'), mod_text(c, 'AllResistances5')]))

    def boots(self):
        """Сапоги 72-го: префиксы заняты, на суффиксе — огонь, свободны два суффикса."""
        c = self.cat
        return self.item(item_text('Сапоги', 'Редкий', 'Проба', 'Сандалии гонца дюн', props=['Энергетический щит: 60'], ilvl=72,
                                   mods=[mod_text(c, 'MovementVelocity4'), mod_text(c, 'LocalIncreasedEnergyShield6'),
                                         mod_text(c, 'IncreasedLife6'), mod_text(c, 'FireResist7')]))

    def wait_text(self, d, slot, item, lw):
        key = d.keys[slot]
        a = {'kind': 'wait', 'later': lw[0], 'lichSides': lw[1], 'places': d.core.places(slot, key, item, None)}
        return PAIR.sub('', str(d.wait_words(a)))

    def test_ring_waits_for_the_lord_omen(self):
        item = self.ring()
        d = self.served()
        d.ilvl = 63
        key = d.keys['ring']
        self.assertEqual((d.falls('Preserved Collarbone'), d.falls('Omen of the Liege')), (True, False))
        self.assertEqual([s for s in d.core.steps('ring', key, item, item, True) if s.get('lord')], [])
        lw = d.core.liege_wait('ring', key, item)
        self.assertEqual((lw[0]['name'], lw[1]), ('Omen of the Liege', ['S']))
        self.assertEqual(self.wait_text(d, 'ring', item, lw), 'ждёт: Предзнаменование властителя, падает с карт T1 · свободен 1 суффикс')
        d = self.served()
        lords = [s for s in d.core.steps('ring', key, item, item, True) if s.get('lord')]
        self.assertEqual([(s['lord'], s['unknown']) for s in lords], [('amanamu', True)])
        self.assertIsNone(d.core.liege_wait('ring', key, item))

    def test_armour_bone_for_a_lord_line_has_no_known_chance(self):
        item = self.boots()
        d = self.served()
        key = d.keys['boots']
        steps = d.core.steps('boots', key, item, item, True)
        liege = [s for s in steps if s.get('liege')]
        self.assertEqual([(s['side'], s['tool'], s['unknown']) for s in liege], [('S', ['Preserved Rib', None], True)])
        self.assertIs(d.core.pick(steps, 'rare'), liege[0])
        self.assertEqual(self.words(d, 'boots', item, liege[0]), ('Сохранившееся ребро', None))
        pick = d.pick_list('boots', key, d.core.detail(dict(liege[0]), 'boots', key, item), item)
        texts = [r['text'] for r in pick['rows']]
        self.assertEqual(len(texts), len(set(texts)))
        self.assertNotIn('lich', pick)                      # о строках владык под списком — ни слова (задание 28, Д)
        d = self.served()
        d.ilvl = 60
        self.assertEqual([s for s in d.core.steps('boots', key, item, item, True) if s.get('liege')], [])
        lw = d.core.liege_wait('boots', key, item)
        self.assertEqual((lw[0]['name'], lw[1]), ('Preserved Rib', ['S']))
        self.assertEqual(self.wait_text(d, 'boots', item, lw), 'ждёт: Сохранившееся ребро, падает с зон %d-го уровня · свободны 2 суффикса'
                         % craftplan.drop_of(self.cat, 'Preserved Rib'))


def played_log(tag_a, tag_b, runs):
    """Лог: версия игры tag_a; прошлые герои (runs: [[(время, уровень, код, имя)]], каждый — с Берега реки); версия tag_b;
    нынешний герой — лог проверок (LOG)."""
    out = test_server.ln('09:00:00', '[HTTP2] User agent: PoE poe2_production/tags/%s Windows x64' % tag_a)
    hour = 10
    for zones in runs:
        out += test_server.area('%02d:00:00' % hour, 1, 'G1_1', 'Берег реки')
        for t, level, code, name in zones:
            out += test_server.area('%02d:%s' % (hour, t), level, code, name)
        hour += 2
    out += test_server.ln('19:00:00', '[HTTP2] User agent: PoE poe2_production/tags/%s Windows x64' % tag_b)
    return out + LOG


INTERLUDES = [('10:00', 5, 'G1_2', 'Клирфелл'), ('30:00', 62, 'P1_3', 'Чернолесье'), ('50:00', 63, 'P1_5', 'Волчья крепость')]


class PlayedRunTest(Task11Case):
    """Задание 11, правка 3: уровень зоны — лог этого героя → сыгранный забег того же плана на той же версии игры,
    прошедший дальше по маршруту → данные игры. Без зоны впереди: такой забег есть — «с карт T1», нет — «с зон N-го
    уровня»; так же «позже: от +N» и «Где искать базу» (Desk.spots). Прошлых героев два: первый прошёл интерлюдии
    (Чернолесье 62, Волчья крепость 63), второй — только до Чернолесья (58); берётся первый — он прошёл дальше."""
    log_text = played_log('0.5.5h', '0.5.5h', [INTERLUDES, [('30:00', 58, 'P1_3', 'Чернолесье')]])

    def test_levels_of_the_played_run(self):
        with self.app.cond:
            got = self.app.played_levels()
        self.assertEqual({k: got.get(k) for k in ('P1_3', 'P1_5')}, {'P1_3': 62, 'P1_5': 63})
        d = self.served()
        self.assertEqual(d.played, got)
        self.assertEqual((d.zone_level('P1_3'), d.zone_level('G1_2')), (62, d.levels['G1_2']))      # свой лог — первым
        d.pos = 0
        self.assertEqual(d.zone_ahead(60), 'P1_3')
        self.assertEqual(str(d.drop_where(60)), 'с зоны «%s»' % craftdesk.zone_name(self.cat, 'P1_3', 'ru'))
        self.assertIsNone(d.zone_ahead(64))
        self.assertEqual(str(d.drop_where(64)), 'с карт T1')     # сыгранный забег до 64-го по маршруту не дошёл
        page = craftplan.page_of(self.cat, d.game.base('Rattling Sceptre'))
        d.ilvl, d._reach, d.pos = 40, None, len(d.plan['steps'])
        self.assertEqual(PAIR.sub('', str(d.later(page, 'minion_level', 2))), 'позже: от +3 — с карт T1')
        d.pos = 0
        spots = d.spots(page, None, None, 60)
        self.assertIn(('P1_3', 62), [(c.get('code'), c['level']) for c in spots if c['kind'] == 'zone'])


class PlayedOtherVersionTest(Task11Case):
    """Прошлый герой играл на другой версии игры — его уровни не берутся: после патча уровни зон могут быть другими."""
    log_text = played_log('0.5.5g', '0.5.5h', [INTERLUDES])

    def test_a_run_on_another_game_version_is_not_taken(self):
        with self.app.cond:
            self.assertIsNone(self.app.played_levels())
        d = self.served()
        d.pos = 0
        self.assertIsNone(d.zone_ahead(60))
        self.assertEqual((str(d.drop_where(60)), str(d.drop_where(64))), ('с зон 60-го уровня', 'с зон 64-го уровня'))
        page = craftplan.page_of(self.cat, d.game.base('Rattling Sceptre'))
        d.ilvl, d._reach, d.pos = 40, None, len(d.plan['steps'])
        got = PAIR.sub('', str(d.later(page, 'minion_level', 2)))
        self.assertTrue(got.startswith('позже: от +3 — с зон ') and got.endswith('-го уровня'), got)


# --- Задание 12: ловля на белой базе и слова у шанса --------------------------------------------------------------------

# оружию нужны уровень умений приспешников, потом дух: у ловли на белом скипетре главная цель — суффикс
CATCH_STAGES = [dict(STAGES[0], stats={'order': ['minion_level', 'spirit'], 'sum': list(RES), 'tie': []})]


class CatchCase(DeskCase):
    """Оружие не надето (как у героя автора, в руке синий жезл): белый «Гремящий скипетр» 74-го уровня — шаг ловли."""
    stages = CATCH_STAGES

    def setUp(self):
        super().setUp()
        with self.app.cond:
            self.app.run.worn.pop(herostats.hero_keys(self.app.plan).get('weapon') or 'weapon', None)
            self.app.save_run()
            self.app._bump()

    def white(self, d):
        """Белый скипетр 74-го уровня; предметы падают 20-го уровня — только обычные сферы."""
        self.assertTrue(self.app.take_copy(item_text('Скипетры', 'Обычный', 'Гремящий скипетр', props=['Дух: 100'], ilvl=74),
                                           ts=900.0))
        d.ilvl = 20
        return self.app.copied


class CatchTest(CatchCase):
    """Задание 12, пункты 1–3, 5 — их скипетр: ловля называет одну сферу (Сфера превращения, один значок); у каждой
    стороны своё место «поймать …» со своим шансом (доля веса стороны); две строки без «или», вторая серым; в окне
    подпись «поймать»; у шанса — нижний тир («уровень умений приспешников от +1», «дух от 10%»)."""

    def test_white_sceptre(self):
        icons = {(self.cat['craft']['icons'].get(n) or {}).get('icon') for n in ('Orb of Transmutation', 'Orb of Augmentation')}
        d = self.served(icons=icons)
        item = self.white(d)
        t = d.table_card(item, [{'slot': 'weapon'}])
        s = t['step']
        self.assertEqual((s['act'], PAIR.sub('', str(s['tool'])), str(s['aim']), str(s['odds']), len(s['icons'])),
                         ('catch', 'Сфера превращения', 'поймать уровень умений приспешников от +1', '2,6%', 1))
        self.assertEqual([(str(x['text']), str(x['odds'])) for x in s['lower']], [('поймать дух от 10%', '22%')])
        cells = {side: [(c['kind'], str(c.get('text') or ''), str(c.get('odds') or '')) for c in t['cells'][side]] for side in 'PS'}
        self.assertEqual(cells['P'][0], ('now', 'поймать дух от 10%', '22%'))
        self.assertEqual(cells['S'][0], ('now', 'поймать уровень умений приспешников от +1', '2,6%'))
        self.assertEqual([k for side in 'PS' for k, _x, _o in cells[side]].count('next'), 0)
        self.assertEqual(PAIR.sub('', str(t['next'][0])), 'Сфера усиления')
        a = d.answer('weapon', d.keys['weapon'], item, 'better')
        self.assertEqual((a['kind'], PAIR.sub('', str(a['answer'])), str(a['why'])),
                         ('yes', 'Дальше: Сфера превращения', 'поймать уровень умений приспешников от +1 · 2,6%'))
        rows = [(str(r['label']), PAIR.sub('', str(r['text'])), str(r.get('odds') or ''), bool(r.get('mut'))) for r in a['rows']]
        self.assertEqual(rows[:2], [('поймать', 'уровень умений приспешников от +1', '2,6%', False), ('', 'дух от 10%', '22%', True)])

    def test_later_names_the_transmutation_orb(self):
        """«Позже» у ловли — Сфера превращения той же ступени, и значок её (уровни выпадения пар одни). Задание 39: строки
        «проще» нет — младшая ступень шага ядра (simpler) не показывается."""
        d = self.served()
        s = {'act': 'catch', 'side': None, 'p': 0.2, 'tool': ['Greater Orb of Transmutation', 'Greater Orb of Augmentation'],
             'simpler': {'name': 'Orb of Augmentation', 'p': 0.1}, 'later': {'name': 'Perfect Orb of Augmentation', 'drop': 72, 'p': 0.5}}
        self.assertEqual(PAIR.sub('', str(d.later_words(s))), 'позже: Совершенная сфера превращения — с карт T8 · 50%')
        d.icons = {(self.cat['craft']['icons'].get(n) or {}).get('icon') for n in ('Orb of Transmutation', 'Orb of Augmentation')}
        self.assertEqual([x['icon'] for x in d.later_of(s)['icons']],
                         [self.cat['craft']['icons']['Perfect Orb of Transmutation']['icon']])
        self.assertEqual(PAIR.sub('', str(craftplan._tool(d.game, {'act': 'catch', 'uses': s['tool']}))), 'Большая сфера превращения')


# Задание 12, пункт 4: слова программы у цели — прежние переводы (сборка 42) «{0} — запас», «{0} — по плану позже
# отменит «{1}»» (их ключей больше нет) и «вторая сторона» (осталась в «Сроке на удачу» редактора)
OLD_WORDS = {
    'ru': ['запас', 'позже отменит', 'вторая сторона'],
    'en': ['— spare', 'the plan voids it later', 'other side'],
    'de': ['— Reserve', 'der Plan hebt es später auf', 'andere Seite'],
    'es': ['— margen', 'el plan lo anula más tarde', 'otro lado'],
    'fr': ['— réserve', 'le plan l’annule plus tard', "l'autre côté"],
    'ja': ['— 余裕', 'プランで後に', '反対側'],
    'ko': ['— 여유', '계획상 나중에', '반대쪽'],
    'pt': ['— folga', 'o plano anula depois', 'outro lado'],
    'th': ['— ส่วนเผื่อ', 'ตามแผนจะถูกยกเลิกภายหลังด้วย', 'อีกฝั่ง'],
}
SCEPTRE_MIN1 = '{ Суффикс "деспота" (Уровень: 2) — Приспешник, Камень }\n+1 к уровню всех камней умений приспешников'


def assert_no_program_words(case, texts):
    """Каждый скопированный предмет texts на всех 9 языках: в данных «Крафта» и строке «КРАФТ» окна нет прежних слов
    (у латиницы слово не продолжается буквой: «— Reserve», не «— Reservierung»)."""
    for n, text in enumerate(texts):
        case.assertTrue(case.app.take_copy(text, ts=1000.0 + n))
        for lang, words in OLD_WORDS.items():
            with case.app.cond:
                v = case.app.view(lang)
                data = case.app.craft_view(lang, v)
            got = json.dumps(i18n.render([data, [r.get('craftLine') for r in (v.get('copy') or {}).get('rows') or ()]], lang),
                             ensure_ascii=False)
            tail = r'(?![^\W\d_])' if lang in ('en', 'de', 'es', 'fr', 'pt') else ''
            for word in words:
                case.assertIsNone(re.search(re.escape(word) + tail, got), (lang, n, word))


class NoProgramWordsTest(CatchCase):
    """Задание 12, пункт 4: «вторая сторона» (белый скипетр) и «позже отменит» (доспех с духом) — ни на одном из 9 языков
    (сборка 42 на этих случаях писала их на всех 9); ключей убранных строк в файлах языков нет."""

    def test_no_program_words_in_any_language(self):
        for lang, words in OLD_WORDS.items():
            if lang == 'ru':
                continue
            texts = json.loads((Path(__file__).resolve().parent / 'lang' / (lang + '.json')).read_text(encoding='utf-8'))['texts']
            self.assertNotIn('{0} — запас', texts)
            self.assertNotIn('{0} — по плану позже отменит «{1}»', texts)
            self.assertNotIn('%s, вторая сторона — %s', texts)       # «Срок на удачу» — словами крафта (задание 14, Г3)
        c = self.cat
        assert_no_program_words(self, [
            item_text('Скипетры', 'Обычный', 'Гремящий скипетр', props=['Дух: 100'], ilvl=74),
            item_text('Нательные доспехи', 'Волшебный', 'Одухотворённое Нечестивое облачение', props=['Энергетический щит: 171'],
                      mods=[mod_text(c, 'IncreasedSpirit7', 55)])])


class NoSpareWordTest(DeskCase):
    """Задание 12, пункт 4 — «запас»: дух сверх предела (цена умений 100, у героя 164 — класс 2, как у скипетра автора).
    Сборка 42 писала «— запас» на всех 9 языках у белого и у синего скипетра (+1 к приспешникам); теперь — ни на одном."""
    stages = LIST_STAGES
    goals = GOALS[:-1] + [dict(GOALS[-1], spiritCost=100)]

    def test_no_spare_word_in_any_language(self):
        assert_no_program_words(self, [
            item_text('Скипетры', 'Обычный', 'Гремящий скипетр', props=['Дух: 100'], ilvl=74),
            item_text('Скипетры', 'Волшебный', 'Гремящий скипетр деспота', props=['Дух: 100'], ilvl=74, mods=[SCEPTRE_MIN1])])


class LowTierWordsTest(unittest.TestCase):
    """Задание 12, пункт 5: нижний тир у каждого стата цели; одинаковый — один раз в конце."""

    def test_lows(self):
        self.assertEqual(str(craftdesk.either_words(['сопротивление огню', 'сопротивление холоду'], ['6%', '6%'])),
                         'сопротивление огню или холоду от 6%')
        self.assertEqual(str(craftdesk.either_words(['сопротивление огню', 'сопротивление всем стихиям'], ['6%', '3%'])),
                         'сопротивление огню от 6% или всем стихиям от 3%')
        self.assertEqual(str(craftdesk.either_words(['дух'], ['10%'])), 'дух от 10%')
        self.assertEqual(str(craftdesk.either_words(['+N к броне / +N к максимуму энергетического щита', 'дух'], [None, None])),
                         '+N к броне / +N к максимуму энергетического щита или дух')


class GoalNameTest(DeskCase):
    """Задание 12, поправки ведущей 1–2: имя стата после «поймать» — стат каталога в винительном, где он другой (все 19
    имён каталога — по списку ожиданий; слой языка каталога statNamesAcc), каждое имя в перечне через «или» — тоже; свой
    стат автора (statDefs) — как написал автор, в кавычках языка страницы, не склоняется."""

    ACC = {'minion_level': 'уровень умений приспешников', 'spirit': 'дух', 'weapon_elem': 'добавленный урон от стихий на оружии',
           'ally_damage': 'урон союзников в присутствии', 'ally_crit': 'крит. урон союзников в присутствии',
           'block': 'шанс блока', 'speed': 'скорость передвижения', 'res_fire': 'сопротивление огню',
           'res_cold': 'сопротивление холоду', 'res_lightning': 'сопротивление молнии', 'res_chaos': 'сопротивление хаосу',
           'life': 'здоровье', 'es': 'энергетический щит', 'armour': 'броню', 'evasion': 'уклонение', 'mana': 'ману',
           'str': 'силу', 'dex': 'ловкость', 'int': 'интеллект'}

    def test_every_catalog_name_after_the_verb(self):
        d = self.served()
        self.assertEqual(set(self.ACC), set(self.cat['lang']['ru']['statNames']))
        got = {sid: str(i18n.render(i18n.tr('поймать %s') % d.kind_text([(None, [sid])]), 'ru')) for sid in self.ACC}
        self.assertEqual(got, {sid: 'поймать ' + w for sid, w in self.ACC.items()})
        both = i18n.tr('поймать %s') % craftdesk.either_words([d.goal_name('life'), d.goal_name('armour')], ['+10', '+12'])
        self.assertEqual(str(i18n.render(both, 'ru')), 'поймать здоровье от +10 или броню от +12')
        # другие языки — как в их слое (винительного там нет)
        en = self.served('en')
        self.assertEqual(str(en.goal_name('armour')), str(en.game.low(en.stat_name('armour'))))

    def test_short_names_have_their_accusative_too(self):
        """Короткие имена после «поймать» сейчас не стоят; винительный у них — в той же паре слоя («Молнию»)."""
        layer = self.cat['lang']['ru']
        for sid, pair in layer['statNamesAcc'].items():
            self.assertIn(sid, layer['statNames'])
            self.assertEqual(len(pair), 2, sid)
        self.assertEqual([layer['statNamesAcc'][x][1] for x in ('res_lightning', 'minion_level')], ['Молнию', 'Приспешников'])

    def test_own_stat_as_written_in_quotes(self):
        d = self.served()
        own = {'chaos_lvl': 'К уровню всех камней умений чар хаоса', 'chaos_inc': 'Увеличение урона хаосом',
               'spell_inc': 'Увеличение урона от чар'}
        d.table = dict(d.table, **{sid: {'own': True, 'ids': []} for sid in own})
        d.names = dict(d.names, **{sid: [n, n] for sid, n in own.items()})
        words = i18n.tr('поймать %s') % craftdesk.either_words([d.goal_name('chaos_lvl')], ['+1'])
        self.assertEqual(str(i18n.render(words, 'ru')), 'поймать «К уровню всех камней умений чар хаоса» от +1')
        self.assertEqual(str(i18n.render(words, 'en')), 'roll “К уровню всех камней умений чар хаоса” from +1')
        self.assertEqual(str(i18n.render(words, 'de')), '„К уровню всех камней умений чар хаоса“ ab +1 würfeln')
        # два своих стата с общим первым словом — каждый целиком: кавычки не режутся
        two = craftdesk.either_words([d.goal_name('chaos_inc'), d.goal_name('spell_inc')], ['3%', '15%'])
        self.assertEqual(str(i18n.render(two, 'ru')), '«Увеличение урона хаосом» от 3% или «Увеличение урона от чар» от 15%')


class WholeLinesTest(DeskCase):
    """Задание 12, поправка ведущей 3: склейка целей не теряет слов — строка игры из нескольких строк («… / …») в перечне
    целиком, общее слово (первое или последнее) не выносится; без такой строки — как было («сопротивление огню или
    холоду»)."""

    def test_merge_keeps_game_lines_whole(self):
        hyb = 'N% повышение брони и энергетического щита / +N к максимуму здоровья'
        self.assertEqual(craftdesk.merged([hyb, '+N к максимуму здоровья']), [hyb, '+N к максимуму здоровья'])
        self.assertEqual(str(i18n.render(craftdesk.either_words([hyb, '+N к максимуму здоровья']), 'ru')),
                         hyb + ' или +N к максимуму здоровья')
        self.assertEqual(craftdesk.merged(['сопротивление огню', 'сопротивление холоду']), ['сопротивление огню', 'холоду'])

    def test_kind_names_keep_game_lines_whole(self):
        d = self.served()

        def rec(text):
            return next(fam for fam in self.cat['mods'].values() if str(d.game.shape(fam)) == text)
        kinds = [(rec('+N к броне / +N к максимуму энергетического щита'), ['armour', 'es']),
                 (rec('+N к максимуму здоровья'), ['life'])]
        self.assertEqual(d.kind_names(kinds), ['+N к броне / +N к максимуму энергетического щита', '+N к максимуму здоровья'])
        # цель не печатает строку игры с «N» (задание 14, Г1): у гибрида — стат списка слота, который он даёт
        self.assertEqual(str(i18n.render(d.kind_text(kinds, []), 'ru')), 'энергетический щит или здоровье')


class OwnStatPhraseTest(DeskCase):
    """Задание 13: имя своего стата (statDefs) внутри любой фразы крафта — как написал автор, в кавычках языка страницы
    (тот же текст ««%s»##свой стат», что после «поймать»); подпись (name) — без кавычек; стат каталога — со строчной, как
    было. Все 9 языков."""

    OWN = 'К уровню всех камней умений чар хаоса'
    Q = {'ru': '«%s»', 'en': '“%s”', 'de': '„%s“', 'es': '«%s»', 'fr': '« %s »', 'ja': '「%s」', 'ko': '‘%s’',
         'pt': '“%s”', 'th': '“%s”'}

    def own_cat(self):
        """Каталог со своим статом билда — тем же путём, что у плана (statDefs)."""
        cat, problems = gamedata.with_stats(self.cat, [{'id': 'own_lvl', 'name': self.OWN, 'lines': ['chaos_spell_skill_gem_level_+']}])
        self.assertEqual(problems, [])
        return cat

    def desk(self, lang, cat):
        d = self.served(lang)
        d.table = cat['stats']['stats']
        d.names = herostats._names(cat, lang)
        return d

    def test_phrases_in_nine_languages(self):
        cat = self.own_cat()
        for lang, q in self.Q.items():
            d = self.desk(lang, cat)
            name = q % self.OWN

            def r(x):
                return str(i18n.render(x, lang))
            self.assertEqual(r(d.say('own_lvl')), name, lang)
            self.assertEqual(r(d.say('own_lvl', True)), name, lang)
            self.assertEqual(r(craftplan.Game(cat, lang).say('own_lvl')), name, lang)
            phrases = {'aim': d.aim(None, 'own_lvl', 1), 'own_words': d.own_words([{'stat': 'own_lvl', 'min': 1}]),
                       'short_words': d.short_words(('own_lvl', None, 1, None, 2)), 'price_words': d.price_words([('own_lvl', 3, 1)]),
                       'fix_step': d.fix_step({'stat': 'own_lvl', 'what': 'rune', 'tool': 'Lesser Glacial Rune', 'lo': 1})['label'],
                       'goal_name': d.goal_name('own_lvl'),
                       'fact_base': d._fact_words(dict({'kind': 'base', 'ok': True, 'name': self.OWN, 'words': 'x'}, **d.said('own_lvl', True))),
                       'fact_essence': d._fact_words(dict({'kind': 'sure', 'how': 'essence', 'name': self.OWN, 'tool': 'T', 'range': '1'},
                                                          **d.said('own_lvl', True)))}
            for k, x in phrases.items():
                self.assertIn(name, r(x), (lang, k))
                self.assertNotIn(self.OWN.lower(), r(x), (lang, k))
            self.assertEqual(set(d.said('own_lvl')), {'say'})
            # стат каталога — как было: со строчной (по-немецки — как есть), поля say нет
            self.assertEqual(r(d.say('res_fire')), str(d.game.low(d.stat_name('res_fire'))), lang)
            self.assertEqual(d.said('res_fire'), {})
            # подпись — имя как есть, без кавычек
            self.assertEqual(d.stat_name('own_lvl'), self.OWN)

    def test_page_puts_said_inside_its_phrases(self):
        """Страница «Крафт» ставит имя внутрь своих фраз через said(f) (say с сервера — у своего стата), подпись ряда
        «Нужд» — name как есть."""
        html = (Path(craftdesk.__file__).resolve().parent / 'static' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('const said = f => f.say || lowName(f.name);', html)
        self.assertNotIn('lowName(f.name)}', html)
        self.assertNotIn("lowName(f.name), ", html)
        self.assertNotIn('lowName(n.name)', html)
        self.assertIn('<span class="el">${h(n.name)}</span>', html)


class NextStepLanguageTest(DeskCase):
    """Задание 13: «потом · …» — на языке страницы целиком: цель следующего шага (и свой стат в ней) не превращается в
    русскую строку до отрисовки (раньше — «roll spirit от 10%» на английской странице)."""
    slots = RINGS

    def test_then_row_in_the_page_language(self):
        junk = '\n'.join(['+2 к уровню всех камней умений приспешников', '{ Очернённое Суффикс "Проба" (Уровень: 1) }',
                          'Регенерация 8(6.1-9) здоровья в секунду', '{ Суффикс "Проба" (Уровень: 1) }', '+22(21-24) к интеллекту'])
        self.assertTrue(self.app.take_copy(HELM4.replace('+2 к уровню всех камней умений приспешников', junk), ts=400.0))
        self.known()
        for lang in ('en', 'de', 'ja'):
            d = self.served(lang)
            a = d.answer('helmet', d.keys['helmet'], self.app.copied, None)
            then = next(r for r in a['rows'] if str(r['label']) == 'потом')
            card = d.table_card(self.app.copied, [{'slot': 'helmet'}])
            for x in (then['text'], card['step']['notes'][0]):
                shown = str(i18n.render(x, lang))
                self.assertIsNone(re.search('[А-Яа-яЁё]', shown), (lang, shown))


# тот же шлем 4 после кости в префикс (задание 27): третий префикс — нераскрытое очернённое свойство, как его пишет русский
# клиент (Ctrl+Alt+C): заголовок без ступени, строка без чисел
HELM4_V = HELM4.replace('{ Суффикс "деспота"', '{ Префикс "Завуалированный" }\nОчернённый префикс\n{ Суффикс "деспота"')
WELL = 'Колодец душ (The Well of Souls) — кнопка «Раскрыть»'


class VeiledTest(DeskCase):
    """Задание 27 (заметка автора 04.12 на 112: окно надетого шлема «ГОТОВО · все места заняты», на «Верстаке» — «Очернённый
    префикс — не оценено»; «мы добавили ребро, но как писало до этого раскрытие дает шансы, и там было перечисление того что
    мы ищем, а также шансы при отголосках бездны»): нераскрытое очернённое свойство узнаётся по строкам игры, его место —
    «ждёт раскрытия», шаг — раскрыть у Колодца душ: перечень и шанс — шага кости той же стороны на предмете до броска."""

    def test_a_worn_item_is_led_to_the_well(self):
        """Надет шлем 4 до кости: шаг — кость в префикс на энергощит. Тот же шлем после кости: место — «ждёт раскрытия» (не
        потеря и не свободно); окно, блок о крафте и карточка слота — «Дальше: Колодец душ (The Well of Souls) — кнопка
        «Раскрыть»» с той же целью и тем же шансом, что у кости; «Верстак» — те же исходы, «что брать из трёх» и строка
        отголосков Бездны; предзнаменования стороны нет — сторона известна. По-английски — именами игры английского
        клиента."""
        import craftcore
        self.wear(HELM4, 'helmet')
        d0 = self.served()
        key = d0.keys['helmet']
        before = d0.worn[key]['item']
        a0, t0, row0 = d0.answer('helmet', key, before, 'worn'), d0.table_card(before, [{'slot': 'helmet'}]), d0.row_of('helmet')
        self.assertEqual((a0['kind'], a0['step']['act'], a0['step']['side']), ('next', 'bone', 'P'))
        self.wear(HELM4_V, 'helmet')
        d = self.served()
        item = d.worn[key]['item']
        self.assertEqual(craftcore.veiled_at(item), (2, 'P'))
        pl = d.core.places('helmet', key, item)['P'][2]
        self.assertEqual((pl['kind'], pl['verdict'], pl['text']), ('veiled', 'veiled', 'Очернённый префикс'))
        a = d.answer('helmet', key, item, 'worn')
        self.assertEqual((a['kind'], str(a['answer']), str(a['why'])), ('next', 'Дальше: ' + WELL, str(a0['why'])))
        # задание 28, В: строка отголосков Бездны в окне — у раскрытия, как у кости; задание 41: только название и шанс с ним
        echo = lambda x: [(r['label'], str(r['text']), str(r['odds'])) for r in x['rows'] if r.get('label') == '＋']   # noqa: E731
        self.assertEqual(echo(a), echo(a0))
        self.assertEqual([x[1] for x in echo(a)], ['Предзнаменование отголосков Бездны (Omen of Abyssal Echoes)'])
        self.assertTrue(str(a['why']).startswith('поймать энергетический щит от '), a['why'])
        # «Верстак»: место «ждёт раскрытия», шаг — те же исходы, что у кости
        t = d.table_card(item, [{'slot': 'helmet'}])
        self.assertEqual([c['kind'] for c in t['cells']['P']], ['junk', 'need', 'veiled'])
        self.assertEqual([c['kind'] for c in t0['cells']['P']], ['junk', 'need', 'now'])
        s, s0 = t['step'], t0['step']
        self.assertEqual((s['act'], str(s['tool']), str(s['aim']), str(s['odds'])), ('bone', WELL, str(s0['aim']), str(s0['odds'])))
        self.assertEqual(i18n.render([s['lines'], s['pick']], 'ru'), i18n.render([s0['lines'], s0['pick']], 'ru'))
        echo = lambda st: [(str(o['name']), o.get('does'), o.get('odds0'), str(o['odds']))  # noqa: E731
                           for o in st['omens'] if 'отголосков' in str(o['name'])]
        self.assertTrue(echo(s0))
        self.assertEqual(echo(s), echo(s0))
        self.assertEqual([x[1:3] for x in echo(s)], [(None, None)])        # задание 41: только название и шанс с ним
        self.assertEqual([str(o['name']) for o in s['omens'] if 'некромантии' in str(o['name'])], [])
        # карточка слота — тот же шаг
        row = d.row_of('helmet')
        self.assertEqual((row['group'], str(row['next']['tool']), str(row['next']['aim']), str(row['next']['odds'])),
                         ('keep', WELL, str(row0['next']['aim']), str(row0['next']['odds'])))
        # английская страница — именами игры английского клиента
        en = i18n.render(self.served('en').answer('helmet', key, item, 'worn'), 'en')
        self.assertEqual(en['answer'], 'Next: The Well of Souls — “Reveal” button')

    def test_a_found_item_with_a_veiled_line(self):
        """Скопированный шлем 4 после кости лучше надетой синей тиары: в работе — шаг раскрытия; цель и шанс — кости в
        префикс на нём до броска. Надет тот же шлем до кости — это он же, сделанный в игре (itemcopy.reworked): окно говорит о
        нём как о надетом и зовёт раскрыть строку."""
        import craftcore
        self.assertTrue(self.app.take_copy(HELM4_V.replace('99 Инт', '9 Инт'), ts=700.0))
        with self.app.cond:
            row = next(r for r in self.app.view()['copy']['rows'] if r['slot'] == 'helmet')
        self.assertEqual((row['verdict'], row['craftLine']['kind'], str(row['craftLine']['answer'])), ('better', 'next', 'Дальше: ' + WELL))
        d = self.served()
        key = d.keys['helmet']
        found = self.app.copied
        a = d.core.answer('helmet', key, found)
        s = a['step']
        self.assertEqual((s['act'], s.get('reveal'), s['side'], a['inWork']), ('bone', True, 'P', True))
        i, _side = craftcore.veiled_at(found)
        rest = craftdesk.without(d.cat, found, i)
        bone = next(b for b in d.core.steps('helmet', key, rest, d.core.bar('helmet', key, found)['item'], True)
                    if b['act'] == 'bone' and b.get('side') == 'P' and not b.get('lord'))
        self.assertEqual([r['id'] for r, _g in s['aim']], [r['id'] for r, _g in bone['aim']])
        self.assertEqual((round(s['p'], 9), s['atleast']), (round(bone['p'], 9), bone['atleast']))
        # надет тот же шлем до кости: теперь на герое — он после кости
        self.wear(HELM4, 'helmet')
        self.assertTrue(self.app.take_copy(HELM4_V, ts=800.0))
        with self.app.cond:
            row = next(r for r in self.app.view()['copy']['rows'] if r['slot'] == 'helmet')
        self.assertEqual((row['verdict'], row['craftLine']['kind'], str(row['craftLine']['answer'])), ('worn', 'next', 'Дальше: ' + WELL))


# вторая рука: на этапе план носит там щит; фокус и скипетр — классы других периодов (окно даёт строку второй руки)
OFFHAND = SLOTS + [{'id': 'offhand', 'name': 'Вторая рука', 'classes': ['Focus', 'Shield', 'Sceptre'], 'gear': 'Shield'}]
FOCUS_STAGES = [dict(STAGES[0], stats=['minion_level', 'spirit', 'es', 'res_fire', 'res_cold', 'res_lightning', 'res_chaos'])]


def focus_text(mods, ilvl=72, name='Проба'):
    """Фокус, как его пишет русский клиент (Ctrl+Alt+C): Друидский фокус (Druidic Focus) — база автора; щит — с двумя его строками."""
    return item_text('Фокусы', 'Редкий', name, 'Друидский фокус', props=['Энергетический щит: 257'], mods=mods, ilvl=ilvl)


class WornClassTest(DeskCase):
    """Задание 28 (заметки автора 04.12 на 114: окно надетого фокуса — только «НАДЕТО · Вторая рука»; «фокус не предлагает
    улучшений… такое ощущение что окно отличается от остальных для фокуса»). План носит во второй руке щит, надет жёлтый
    фокус 72-го уровня: мана, плоский энергощит, процент энергощита; суффиксы — огонь и «+2 к уровню всех камней умений
    чар» (свободен один суффикс)."""
    slots = OFFHAND
    stages = FOCUS_STAGES

    def setUp(self):
        super().setUp()
        c = self.cat
        self.focus = focus_text([mod_text(c, 'IncreasedMana6'), mod_text(c, 'LocalIncreasedEnergyShield9'),
                                 mod_text(c, 'LocalIncreasedEnergyShieldPercent6'), mod_text(c, 'FireResist6'),
                                 mod_text(c, 'GlobalSpellGemsLevel2')])
        self.wear(self.focus, 'offhand')

    def window(self, text, ts):
        self.assertTrue(self.app.take_copy(text, ts=ts))
        with self.app.cond:
            return self.app.view('ru')['copy']

    def test_the_slot_holds_what_is_worn_there(self):
        """А. Слот носит класс по плану или класс того, что на нём надето сейчас: надетому фокусу отвечают — окно «УЛУЧШИТЬ»
        с шагом, блок о крафте, «Улучшение надетого», «Верстак». Скипетр — класс ни плана, ни надетого: у строки второй руки
        ответа о крафте нет. Что искать во второй руке — по-прежнему по плану."""
        d = self.served()
        key = d.keys['offhand']
        worn = d.worn[key]['item']
        self.assertEqual(d.slot_classes('offhand'), {'Shield'})
        self.assertTrue(d.held('offhand', worn))
        self.assertFalse(d.held('offhand', d.white_of('Rattling Sceptre')))
        find = d.find_of('offhand')
        cp = self.window(self.focus, 300.0)
        a = cp['answer']
        self.assertEqual((a['mode'], a['kind'], PAIR.sub('', str(a['tool']['text']))), ('worn', 'try', 'Сохранившееся ребро'))
        row = next(r for r in cp['rows'] if r['slot'] == 'offhand')
        self.assertEqual((row['craftLine']['kind'], str(row['craftLine']['why'])),
                         ('next', 'поймать сопротивление холоду или молнии от 6% · 54%'))
        d = self.served()
        self.assertTrue(d.upgrade_of('offhand')['lines'])
        self.assertEqual(d.table_card(d.worn[key]['item'], [{'slot': 'offhand'}])['step']['act'], 'bone')
        self.assertEqual(d.find_of('offhand'), find)
        # скипетр в строке второй руки — ответа о крафте нет
        cp = self.window(item_text('Скипетры', 'Редкий', 'Проба два', 'Гремящий скипетр', props=['Дух: 100'], ilvl=72,
                                   mods=[mod_text(self.cat, 'GlobalMinionSpellSkillGemLevelWeapon2')]), 400.0)
        self.assertIsNone(next(r for r in cp['rows'] if r['slot'] == 'offhand').get('craftLine'))

    def test_lord_lines_and_echoes_are_in_the_window(self):
        """Б, В. Шаг надетого фокуса — кость в суффикс (рёбер предзнаменования владык не берут). Исходы окна — по одному стату, просто
        процентом (слово автора 30.12.2026: «не меньше» не писать). Строка владыки — только та, что сама даёт герою от +5%: двойные
        сопротивления дают здесь 3–4%, и строк их нет; планка ниже — они одной приглушённой строкой под шансами (решено 30.12.2026: без
        числа в общем ряду они читались как поломка). Те же исходы — у «Улучшения надетого» и
        «Верстака» (один источник строк). Последней — строка предзнаменования отголосков Бездны, числами шага — как общий шанс (К2)."""
        d = self.served()
        key = d.keys['offhand']
        worn = d.worn[key]['item']

        def rows_of():
            a = d.answer('offhand', key, worn, 'worn')
            return str(a['why']), [(r['label'], str(r['text']), r['odds'] and str(r['odds']), bool(r.get('mut'))) for r in i18n.render(a['rows'], 'ru')]
        plain = [('поймать', 'сопротивление холоду от 6%', '30%', False), ('', 'или сопротивление молнии от 6%', '30%', False),
                 ('', 'или сопротивление хаосу от 4%', '5,7%', True),
                 ('＋', 'Предзнаменование отголосков Бездны (Omen of Abyssal Echoes)', '79%', False)]
        why, rows = rows_of()
        self.assertEqual((why, rows), ('поймать сопротивление холоду или молнии от 6% · 54%', plain))
        said = [(x[1] if x[0] != 'поймать' else 'поймать ' + x[1], x[2]) for x in rows[:-1]]
        up = [(str(x['text']), str(x['odds'])) for x in i18n.render(d.upgrade_of('offhand')['lines'], 'ru')]
        self.assertEqual(up, said)
        t = d.table_card(worn, [{'slot': 'offhand'}])
        self.assertEqual([(str(x['text']), str(x['odds'])) for x in i18n.render(t['step']['lines'], 'ru')], said)
        with mock.patch.object(craftdesk.craftcore.Core, 'notable', lambda *_a: True):
            got, rows = rows_of()
            label, text, *rest = rows.pop(3)
            self.assertEqual((got, rows), (why, plain))
            # по порядку пользы герою, а у холода и молнии она почти равна: сверяют, кто назван
            head, names = text.split(': ')
            self.assertEqual((label, head, sorted(names.split(', ')), rest),
                             ('', 'может выпасть и свойство владыки', ['молния и хаос', 'огонь и хаос', 'холод и хаос'], [None, True]))
        # «что брать из трёх» — те же строки владык (одна выборка)
        lich = d.valued_lords(d.after_core().answer('offhand', key, d.world_item(key, worn))['step'], 'offhand', key,
                              d.world_item(key, worn), d.after_core())
        self.assertEqual(len(lich), 3)


if __name__ == '__main__':
    unittest.main()


class ItemLevelGradeTest(DeskCase):
    """Задание 45 (заметка автора 05.12: надетый синий скипетр 36-го уровня, окно советовало Большую сферу усиления с
    порогом 44 — «уровень предмета слишком маленький»)."""

    def sceptre(self):
        it = itemcopy.parse(item_text('Скипетры', 'Волшебный', 'Гремящий скипетр деспота', 'Гремящий скипетр', props=['Дух: 100'],
                                      ilvl=36, mods=[mod_text(self.cat, 'GlobalMinionSpellSkillGemLevelWeapon2')]))
        itemcopy.identify(self.cat, it)
        return it

    def test_a_grade_above_the_item_level_is_not_named(self):
        """А: ступень с порогом выше уровня предмета не годится — ни в ступенях ядра, ни в парах ловли, ни у «Поиска»."""
        d = self.served()
        core = d.core
        drops = [n for n, _l in core.senior('augment')]
        fit = [n for n, _l in core.senior('augment', ilvl=36)]
        self.assertEqual([lv for n, lv in core.senior('augment', ilvl=36)], [lv for n, lv in core.senior('augment') if lv <= 36])
        self.assertTrue(set(fit) <= set(drops))
        self.assertNotIn('Greater Orb of Augmentation', fit)
        self.assertTrue(all(max(t[1], a[1]) <= 36 for t, a in core.catch_pairs(36)))
        page = craftplan.page_of(self.cat, d.game.base('Rattling Sceptre'))
        rows = craftplan.catch(self.cat, page, 36, lambda m: True, None, 80)
        self.assertTrue(rows)
        self.assertNotIn('Greater Orb of Transmutation', [r[0] for r in rows])
        # шаги ядра скипетру 36-го уровня: ни одного средства со ступенью выше уровня предмета
        it = self.sceptre()
        key = d.keys['weapon']
        lv = dict(core.senior('augment'))
        for s in core.steps('weapon', key, it, it, True):
            if s['act'] == 'augment':
                self.assertLessEqual(lv[s['tool'][0]], 36, s['tool'])

    def test_a_worn_blue_keeps_the_bone_side_free(self):
        """Б: синему надетому Сфера усиления — только на сторону, в которую не целит его редкий шаг после верного (кость
        на префикс после сущности); у находки в работе — как было."""
        d = self.served()
        core = d.core
        it = self.sceptre()
        key = d.keys['weapon']
        sure = core._magic_sure('weapon', key, it, core.essence('weapon', key, it), it, True)
        side = core._dear_side('weapon', key, it, sure, it) if sure else None
        free = [s['side'] for s in core.steps('weapon', key, it, it, True) if s['act'] == 'augment']
        worn = [s['side'] for s in core.steps('weapon', key, it, it, True, worn=True) if s['act'] == 'augment']
        self.assertEqual((side, free, worn), ('P', ['P'], []))      # кость — в префикс: у надетого сферы туда нет


class OrbSocketTest(DeskCase):
    """Задание 38, часть 2 (Сфера астромантии: гнездо, которое можно добавить, — то же свободное с ценой одной сферы) и
    раздел 2а (руна роста гнёздам, что нужды не взяли; вставка «падает» — зонная, без ограничения числа)."""
    orb = True
    ORB = "Artificer's Orb"

    def test_an_added_socket_comes_after_the_free_ones(self):
        """2.1–2.2: добавляемые гнёзда — у надетых, которым сфера применима (sockets.can_add), после свободных; средство —
        «руна в гнездо» с пометкой сферы, предмет средства — с новым гнездом (паспорт видит его)."""
        d = self.served()
        free = {key: n for key, _it, n in d._sockets()}
        added = {key: n for key, _it, n in d._orb_sockets()}
        self.assertTrue(added)
        for key, n in added.items():
            item = d.worn[key]['item']
            self.assertEqual(n, sockets.can_add(self.cat, item))
        tot, caps = d.totals()
        lacks = {s: caps[s] - (tot.get(s) or 0) for s in caps if (tot.get(s) or 0) < caps[s]}
        res = [r for r in d._res_needs(lacks) if r['kind'] == 'rune']
        kinds = [bool(r.get('orb')) for r in res]
        self.assertEqual(kinds, sorted(kinds))          # свободные — первыми
        for r in res:
            if r.get('orb'):
                self.assertEqual(r['orb'], self.ORB)
                worn = d.worn[r['key']]['item']
                self.assertEqual(sockets.count(self.cat, r['item'])[0], sockets.count(self.cat, worn)[0] + 1)
            else:
                self.assertIn(r['key'], free)

    def test_the_orb_step_names_two_tools(self):
        """2.4: шаг — «Сфера астромантии + руна», два значка, «даёт … · наверняка»; мир после «Нужд» — предмет с новым
        гнездом и руной в нём."""
        d = self.served()
        key = next(key for key, _it, _n in d._orb_sockets())
        rune = next(a['name'] for a in self.cat['augments'].values()
                    if a.get('type') == 'Rune' and d.insert_falls(a['name']) and d._rune_body(a['name'], d.worn[key]['item']))
        f = {'what': 'rune', 'tool': rune, 'orb': self.ORB, 'key': key, 'stat': 'res_fire', 'lo': 18, 'hi': 18}
        step = d.fix_step(f)
        self.assertEqual((step['act'], step['uses'], step['sure']), ('rune', [self.ORB, rune], True))
        row = d.step_row(step)
        self.assertEqual(PAIR.sub('', str(i18n.render(row['tool'], 'ru'))).count(' + '), 1)
        fr = d.fix_row(f)
        self.assertNotIn('orb', fr)
        self.assertEqual(str(i18n.render(fr['tool'], 'ru')), str(i18n.render(row['tool'], 'ru')))
        world = d.world_of({'fixes': {'res_fire': [f]}, 'news': {}, 'cur': {}})
        worn = d.worn[key]['item']
        self.assertEqual(sockets.count(self.cat, world[key]), (sockets.count(self.cat, worn)[0] + 1, 0))

    def test_fewer_orbs_at_the_same_closure(self):
        """Точный перебор: при том же закрытии — меньше сфер (сразу после цены): свободное гнездо раньше добавляемого, даже
        когда добавляемое стоит в списке первым."""
        d = self.served()
        sid = sorted(d.totals()[1])[0]

        def opts():
            return {sid: {'gain': 18, 'hi': 18, 'loss': {}, 'room': {}, 'priced': False, 'cands': []}}
        res = [{'kind': 'rune', 'key': 'helmet/', 'orb': self.ORB, 'group': ('orb', 'helmet/'), 'opts': opts()},
               {'kind': 'rune', 'key': 'body/', 'group': ('rune', 'body/'), 'opts': opts()}]
        got, _after, _key = d.core.split(res, {sid: 10})
        self.assertEqual(got[sid], [1])

    def test_a_finished_search_leaves_nothing_behind(self):
        """Перебор средств «Нужд» кончился — разобранные расклады (до craftcore.NODES) ушли вместе с ним, а не ждут полной уборки памяти: функция
        перебора звала себя и этим держала себя и всё, что видела. То же — набор лучших строк предмета (craftplan.best_lines)."""
        d = self.served()
        sid = sorted(d.totals()[1])[0]
        res = [{'kind': 'rune', 'key': key, 'group': ('rune', key), 'opts': {sid: {'gain': 5 + n, 'hi': 5 + n, 'loss': {}, 'room': {}, 'priced': False, 'cands': []}}}
               for n, key in enumerate(('helmet/', 'body/', 'gloves/', 'boots/'))]
        gc.collect()
        on = gc.isenabled()
        gc.disable()
        try:
            self.assertTrue(d.core.split(res, {sid: 20})[0][sid])
            self.assertGreater(craftplan.best_lines([(5, 'P', frozenset('a'), False), (4, 'S', frozenset('b'), False)], (1, 1)), 8)
            left = {o.__qualname__ for o in gc.get_objects() if isinstance(o, types.FunctionType)
                    and o.__qualname__.startswith(('Core.split.<locals>.', 'best_lines.<locals>.'))}
        finally:
            if on:
                gc.enable()
        self.assertEqual(left, set())

    def test_a_slot_to_replace_gets_no_orb(self):
        """Ответ ведущей на вопрос 1, (б): слот, чей надетый ядро до «Нужд» называет «на замену» (чистая база лучше
        наверняка), сферы не получает; свободные гнёзда — как были."""
        d = self.served()
        key = next(key for key, _it, _n in d._orb_sockets())
        slot = d.slot_of_key(key)
        real = d.core.answer
        d._orb_off = None
        with mock.patch.object(d.core, 'answer', lambda s, k, it: {'kind': 'change'} if s == slot else real(s, k, it)):
            self.assertIn(key, d.orb_off())
            self.assertNotIn(key, [k for k, _it, _n in d._orb_sockets()])

    def test_a_rare_step_replace_still_gets_the_orb_first(self):
        """Ответ ведущей на вопрос 1, (в): «на замену» по редкому шагу (задание 14, Б) к сфере не применяется — сфера с
        руной верное средство нужды; окно надетого называет её шаг первым."""
        d = self.served()
        tot, caps = d.totals()
        lacks = {s: caps[s] - (tot.get(s) or 0) for s in caps if (tot.get(s) or 0) < caps[s]}
        plan = d.assign(lacks)
        orb_fixes = [f for fs in plan['fixes'].values() for f in fs if f.get('orb')]
        self.assertTrue(orb_fixes)
        key = orb_fixes[0]['key']
        slot = d.slot_of_key(key)
        with mock.patch.object(craftdesk.Desk, 'over_step', lambda *a: 0.9):
            d2 = self.served()
            d2.row_of(slot)
            a = d2.answer(slot, key, d2.worn[key]['item'], 'worn')
        self.assertNotIn(key, d2.orb_off())
        self.assertIn(slot, d2._replace)                 # «на замену» по редкому шагу — есть
        # окно называет средство «Нужд» на нём (их шаги — первыми), не «на замену»; среди них — шаг сферы
        self.assertEqual(a['kind'], 'next')
        self.assertTrue(str(i18n.render(a['answer'], 'ru')).startswith('Дальше: '), a['answer'])
        self.assertTrue(any(self.ORB in (s.get('uses') or ()) for s in d2.worn_pre(key, d2.worn[key]['item'])))

    @staticmethod
    def no_needs(_self, _lacks):
        """Раздача «Нужд» без средств: все гнёзда надетого остаются руне роста."""
        return {'fixes': {}, 'news': {}, 'left': {}, 'res': [], 'plan': [], 'cur': {}, 'drop': {}, 'tot': {}, 'moved': {}, 'laid': False}

    def test_a_socket_the_needs_leave_gets_a_growth_rune(self):
        """Раздел 2а с поправкой К2(38): месту без средств «Нужд» — одна руна роста (свободное гнездо раньше добавляемого
        сферой), стат — первый по списку слота, которому руна ещё нужна; числа шага — от НЫНЕШНЕГО стата героя к стату после
        этого одного шага; месту со средствами «Нужд» — нет (они первыми)."""
        with mock.patch.object(craftdesk.Desk, 'assign', self.no_needs):
            d = self.served()
            got = {key: f for key, item in d.items() for f in [d.grow_fix(key, item)] if f}
            self.assertTrue(got)
            tot = d.totals()[0]
            free = {key: n for key, _it, n in d._sockets()}
            for key, f in got.items():
                self.assertTrue(f['grow'])
                self.assertTrue(d.insert_falls(f['tool']))
                self.assertEqual(f['lo'], itemstats._number(tot.get(f['stat']) or 0))       # К2: от нынешнего героя
                self.assertGreater(f['hi'], f['lo'])
                self.assertEqual(bool(f.get('orb')), not free.get(key))                      # свободное — раньше сферы
                self.assertIn('→', str(i18n.render(d.fix_step(f)['label'], 'ru')))
        d = self.served()
        with_pre = [(key, item) for key, item in d.items() if d.worn_pre(key, item)]
        self.assertTrue(with_pre)
        for key, item in with_pre:
            self.assertIsNone(d.grow_fix(key, item))

    def test_stats_of_one_place_are_decided_by_the_common_score(self):
        """Вопрос автора 2026-12-14 (посох: «для меня на оружии урон важнее энергощита»): статы одного места списка
        («складываются») решает общий счёт, а не их порядок и не имя стата в программе (раньше ничью решал алфавит: «es»
        раньше «own_caster_damage»). Тот же список в обратном порядке внутри одного места — та же руна; разные места —
        руна стата выше."""
        with mock.patch.object(craftdesk.Desk, 'assign', self.no_needs):
            d = self.served()
            keys = [key for key, item in d.items() if d.grow_fix(key, item)]
            self.assertTrue(keys)
            seen = 0
            for key in keys:
                slot = d.slot_of_key(key)
                stats = list(d.core.levels(slot)) if d.core.lists else list(d.core.want_of(slot))
                scores = []
                for order in (stats, stats[::-1]):
                    d2 = self.served()
                    d2.core.lists = True
                    d2.core._levels[slot] = {s: 0 for s in order}
                    worn = d2.worn[key]['item']
                    d2.needs()
                    got = d2.grow_rune_of(key, worn, d2._world or {})
                    judge = d2.worn_core(key)
                    g = judge.gain(slot, key, judge.with_inserts(got[2]), judge.with_inserts(worn))
                    scores.append(judge.order_key(g))
                    # выбранная — лучшая по общему счёту из всех годных вставок, что поднимают стат списка
                    for a in (d2.cat.get('augments') or {}).values():
                        if a.get('type') not in ('Rune', 'SoulCore') or not a.get('name') or not d2.insert_falls(a['name']):
                            continue
                        if d2.level is not None and (a.get('level') or 0) > d2.level:
                            continue
                        body = d2._rune_body(a['name'], worn)
                        if not body or not set(body.get('stats') or ()) & set().union(
                                *(d2.core.ids_on(x, worn.get('cls_id')) for x in order)):
                            continue
                        other = craftdesk.rune_swap(d2.cat, worn, None, body)
                        if other is None:
                            continue
                        go = judge.gain(slot, key, judge.with_inserts(other), judge.with_inserts(worn))
                        if go['cls'] == 0:
                            continue
                        self.assertLessEqual(scores[-1], judge.order_key(go), (key, got[1], a['name']))
                # равный счёт (огонь и молния поровну до предела) решает порядок — счёт выбранной от порядка не зависит
                self.assertEqual(scores[0], scores[1], (key, stats))
                # места разные: руна — стата выше; у двух разных порядков с разными первыми статами руны могут разойтись
                firsts = []
                for order in (stats, stats[::-1]):
                    d3 = self.served()
                    d3.core.lists = True
                    d3.core._levels[slot] = {s: n for n, s in enumerate(order)}
                    f = d3.grow_fix(key, d3.worn[key]['item'])
                    firsts.append(f['stat'])
                    hits = [s for s in order if s == f['stat']]
                    self.assertTrue(hits)
                seen += firsts[0] != firsts[1]
            self.assertTrue(seen, 'нет места, где руны поднимают два разных стата: проба ничего не проверила бы')

    def test_the_growth_rune_comes_after_the_sure_and_reveal_steps(self):
        """К1(38) с правилом задания 6: руна роста — после шага ядра, каким бы он ни был (раскрытие, верный — сущность,
        Сфера царей, на удачу — кость, Сфера возвышения): «потом» после его строк (прежде шагу на удачу она шла первой, а
        при верном шаге её не было вовсе); «Готово на сейчас» и «Пока нечем» — руна роста вместо них, первым шагом;
        «Не вкладывать» и «на замену» — без неё (К3)."""
        with mock.patch.object(craftdesk.Desk, 'assign', self.no_needs):
            d = self.served()
            key, item = next((k, it) for k, it in d.items() if d.grow_fix(k, it))
            slot = d.slot_of_key(key)
            for st in ({'act': 'essence', 'sure': True}, {'act': 'regal', 'sure': True}, {'act': 'bone', 'reveal': True, 'sure': False},
                       {'act': 'bone', 'sure': False}, {'act': 'exalt', 'sure': False}):
                self.assertIsNone(d.grow_first(slot, key, item, {'kind': 'next', 'step': st}))
                self.assertTrue(d.grow_step(key, item, {'kind': 'next', 'step': st})['grow'])
            for a in ({'kind': 'done'}, {'kind': 'wait'}):
                self.assertTrue(d.grow_first(slot, key, item, a)['grow'])
            for kind in ('keep', 'no', 'change'):
                self.assertIsNone(d.grow_first(slot, key, item, {'kind': kind}))
                self.assertIsNone(d.grow_step(key, item, {'kind': kind}))
            # на настоящем ответе ядра: первым — шаг ядра (верный и на удачу), руна роста — «потом» после его строк
            said = set()
            for key, item in d.items():
                slot = d.slot_of_key(key)
                if not slot or not d.grow_fix(key, item):
                    continue
                st = (d.after_core().answer(slot, key, d.world_item(key, item)) or {}).get('step') or {}
                a = d.answer(slot, key, item, 'worn')
                rune = str(i18n.render(d.step_row(d.fix_step(d.grow_fix(key, item)))['tool'], 'ru'))
                said.add(bool(st.get('sure') or st.get('reveal')))
                self.assertNotIn(rune, str(i18n.render(a['answer'], 'ru')))
                self.assertEqual([str(i18n.render(x['text'], 'ru')) for x in a['rows'] if x['label'] == 'гнёзда'], [rune])
            self.assertEqual(said, {True, False})

    def test_the_window_the_slot_row_and_the_upgrade_name_one_step(self):
        """К1(38) с правилом задания 6: окно надетого, строка «Слотов» и «Улучшение надетого» называют один первый шаг —
        шаг ядра — и одну руну роста «потом»: последней строкой средства окна, вторым шагом строки, after «Улучшения».
        Руна первым шагом («Дальше: <руна>», «<стат> N → M · наверняка») — только без шага ядра (test_runelater)."""
        with mock.patch.object(craftdesk.Desk, 'assign', self.no_needs):
            d = self.served()
            seen = 0
            for key, item in d.items():
                slot = d.slot_of_key(key)
                g = d.grow_step(key, item, d.worn_core(key).answer(slot, key, d.world_item(key, item))) if slot else None
                if g is None:
                    continue
                seen += 1
                tool = str(i18n.render(d.step_row(g)['tool'], 'ru'))
                a = d.answer(slot, key, item, 'worn')
                first = str(i18n.render(a['step']['tool'], 'ru'))
                self.assertEqual(str(i18n.render(a['answer'], 'ru')), 'Дальше: ' + first)
                self.assertEqual([str(i18n.render(x['text'], 'ru')) for x in a['rows'] if x['label'] == 'гнёзда'], [tool])
                row = d.row_of(slot)
                self.assertEqual([str(i18n.render(x['tool'], 'ru')) for x in row['steps']], [first, tool])
                up = d.upgrade_of(slot)
                self.assertEqual((str(i18n.render(up['tool'], 'ru')), str(i18n.render(up['after']['tool'], 'ru'))), (first, tool))
            self.assertTrue(seen)

    def test_a_slot_to_replace_names_no_growth_rune(self):
        """К3(38): «на замену» — новая база лучше надетого наверняка (ядро: change) или слот, что «Нужды» отдали новому
        предмету, — руны роста не называет, хотя гнездо для неё есть: ответ «Не вкладывать: на замену»."""
        with mock.patch.object(craftdesk.Desk, 'assign', self.no_needs):
            d = self.served()
            key, item = next((k, it) for k, it in d.items() if d.slot_of_key(k) and d.grow_fix(k, it))
            slot = d.slot_of_key(key)
            d2 = self.served()
            core = d2.after_core()
            real = core.answer
            with mock.patch.object(core, 'answer', lambda s, k, it: {'kind': 'change'} if s == slot else real(s, k, it)):
                a = d2.answer(slot, key, d2.worn[key]['item'], 'worn')
                self.assertTrue(a.get('replace'))
                self.assertEqual(str(i18n.render(a['answer'], 'ru')), 'На замену')
                self.assertIsNone(d2.upgrade_of(slot))
            d3 = self.served()
            with mock.patch.object(craftdesk.Desk, 'need_slots', lambda self_: {slot: ['res_fire']}):
                self.assertIsNone(d3.grow_fix(key, d3.worn[key]['item']))

    def test_an_insert_falls_only_from_the_zone_list(self):
        """Раздел 2а, пункт 4 (данные — задание 46 каталога): вставка «падает» — в sockets.zone и без ограничения числа
        (sockets.limit); ключей нет (старый каталог) — как прежде."""
        d = self.served()
        part = self.cat['craft'].get('sockets') or {}
        zone, limit = part.get('zone') or [], part.get('limit') or {}
        self.assertTrue(zone)
        other = next(a['name'] for a in self.cat['augments'].values()
                     if a.get('type') in ('Rune', 'SoulCore') and a['name'] not in zone and d.falls(a['name']))
        self.assertFalse(d.insert_falls(other))
        for name in limit:
            self.assertFalse(d.insert_falls(name))
        plain = [n for n in zone if n not in limit and d.falls(n)]
        self.assertTrue(plain)
        self.assertTrue(all(d.insert_falls(n) for n in plain))
        old = dict(self.cat, craft=dict(self.cat['craft'], sockets={k: v for k, v in part.items() if k not in ('zone', 'limit')}))
        d.cat, d._zone = old, None
        self.assertTrue(d.insert_falls(other))

    def test_the_hole_closes_with_the_orb_and_a_rune(self):
        """«Если надеть»: средство в добавляемое гнездо — «закрыть: Сфера астромантии + руна в гнездо», два значка."""
        d = self.served()
        key = next(key for key, _it, _n in d._orb_sockets())
        fix = {'what': 'rune', 'tool': 'Greater Desert Rune', 'orb': self.ORB, 'key': key, 'stat': 'res_fire', 'lo': 18, 'hi': 18}
        with mock.patch.object(craftdesk.Desk, 'solve', lambda self_, lacks, swap: {'res_fire': [fix]}):
            a = d.hole_answer(('res_fire', 75, 60, 15), key, d.worn[key]['item'])
        why = PAIR.sub('', str(i18n.render(a['why'], 'ru')))
        self.assertTrue(why.startswith('закрыть: Сфера астромантии + Большая руна пустыни в гнездо'), why)


class WornUniqueTest(DeskCase):
    """Надетый уникальный предмет (30.12): того, которого зовёт план, «Поиск» не меняет; прочий — обычный надетый: и находку,
    и белую базу под крафт страница меряет с ним, как с редким, и говорит то же, что окно."""
    BELT = item_text('Пояса', 'Уникальный', 'Ремень Мегинорда', 'Сыромятный пояс', ilvl=11, mods=[
        '{ Уникальное свойство — Характеристика }\n+43(40-50) к силе',
        '{ Уникальное свойство — Стихийный, Холод, Сопротивление }\n+11(10-15)% к сопротивлению холоду'])
    ANY = {'id': 'b-any', 'slot': 'belt', 'title': 'любой', 'any': True, 'soft': True, 'need': 'clearfell'}
    OWN = {'id': 'b-own', 'slot': 'belt', 'title': "Ремень Мегинорда (Meginord's Girdle)", 'need': 'clearfell'}
    NEXT = {'id': 'b-next', 'slot': 'belt', 'title': 'Широкий ремень (Wide Belt)', 'need': 'clearfell'}
    LATE = {'heroLevel': 90}         # ступень откроется с 90-го уровня героя

    @staticmethod
    def ru(x):
        return str(i18n.render(x, 'ru')) if x is not None else ''

    def belted(self, *goals):
        """Герой в «Ремне Мегинорда»; ступени пояса в его плане — goals."""
        data = json.loads(self.plan.read_text(encoding='utf-8'))
        data['goals'] = [dict(g) for g in self.goals] + [dict(g) for g in goals]
        self.plan.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        with self.app.cond:
            self.app._plan_mtime = None
            self.assertTrue(self.app.load_plan())
            self.app.attach_run()
        self.wear(self.BELT, 'belt')
        d = self.served()
        self.assertEqual(d.worn[d.keys['belt']]['item']['rarity'], 'unique')
        return d

    def test_only_the_unique_of_the_plan_keeps_its_place(self):
        """Место держит только тот, кого план зовёт сейчас, — и названный дальше по маршруту, но уже надетый: его цель
        сделана. План не называет его вовсе или уже зовёт следующую базу — ищем замену. Имя — на любом языке клиента."""
        for goals, own in (((), False), ((self.ANY,), False), ((self.ANY, self.OWN), True), ((self.OWN,), True),
                           ((self.ANY, dict(self.OWN, **self.LATE)), True),
                           ((self.OWN, self.NEXT), False), ((self.OWN, dict(self.NEXT, **self.LATE)), True)):
            d = self.belted(*goals)
            names = [(g['id'], g.get('heroLevel')) for g in goals]
            worn = d.worn[d.keys['belt']]['item']
            f = d.find_of('belt', d.row_of('belt'))
            self.assertEqual(d.by_plan('belt', worn), own, names)
            self.assertEqual(f['state'] == 'unique', own, names)
            if own:
                self.assertEqual(self.ru(f['base']), "Ремень Мегинорда (Meginord's Girdle)")
                self.assertEqual((d.find_sure('belt'), d.craft_gate('belt'), d.craft_line('belt')), (False, None, None), names)
            said = gamedata.unique_names(self.cat, "Meginord's Girdle")
            self.assertGreater(len(said), 5)
            for name in said:
                self.assertEqual(d.by_plan('belt', dict(worn, name=name)), own, (names, name))
            self.assertFalse(d.by_plan('belt', dict(worn, name='Чужое имя')), names)
            self.assertFalse(d.by_plan('belt', dict(worn, rarity='rare')), names)

    def test_the_search_asks_as_of_a_rare_one(self):
        """Те же строки у редкого: «Поиск» обещает то же, и белая база под крафт — та же."""
        said = []
        for rarity in ('unique', 'rare'):
            d = self.belted(self.ANY)
            key = d.keys['belt']
            d.worn[key] = dict(d.worn[key], item=dict(d.worn[key]['item'], rarity=rarity))
            f, g = d.find_of('belt', d.row_of('belt')), d.craft_gate('belt')
            self.assertIn(f['state'], ('odds', 'nothing'))
            said.append((f['state'], f['p'], self.ru(f['base']), i18n.render(f['lines'], 'ru'), g[2]['name']))
        self.assertEqual(said[0], said[1])
        self.assertGreater(said[0][1], 0)

    def test_the_craft_line_is_the_word_of_the_window(self):
        """Строка «под крафт» у пояса — слово окна о том же белом поясе: число, слова и первое средство."""
        self.enterContext(mock.patch.object(craftdesk, 'DEAR_FLOOR', 0.001))
        d = self.belted(self.ANY)
        key, white, _base = d.craft_gate('belt')
        w = self.served().for_white('belt', key, white)
        h, a = w.hold_word('belt', key, white), d.craft_line('belt')
        self.assertEqual((h['kind'], a['p'], self.ru(a['odds'])), ('try', h['p'], self.ru(craftdesk.try_words(h))))
        self.assertGreater(a['p'], 0)
        self.assertEqual(self.ru(a['first']), self.ru(w.hold_step(white, h)['tools'][0]['tool']))

    def test_the_whole_craft_counts_against_it(self):
        """Синих сфер мало — полный крафт белой базы меряют и с уникальным: расти ему некуда, планка — он сам. Страница и окно
        обещают один шанс. Против предмета, которого зовёт план, полного крафта нет."""
        some = {'p': 0.42, 'cheap': True, 'luck': 1.0, 'first': {'act': 'transmute', 'tool': ['Orb of Transmutation'], 'cheap': True}}
        for goals, own in (((self.ANY,), False), ((self.ANY, self.OWN), True)):
            d = self.belted(*goals)
            key = d.keys['belt']
            worn, white = d.worn[key]['item'], d.white_of('Wide Belt')
            self.assertIs(d.worn_full('belt', key), None if own else worn)
            self.assertIs(d.path_gate('belt', key, white), None if own else worn)
            with mock.patch.object(craftpath, 'known', lambda *_a: some, create=True), \
                    mock.patch.object(craftdesk.Desk, 'plain_word', lambda _d, s, k, _it, light=False: dict(CraftLineTest.SELL, slot=s, key=k)):
                h = d.for_found('belt', key, white).hold_word('belt', key, white)
                self.assertEqual((h['kind'], h['p']), ('sell', None) if own else ('try', 0.42))
                line = d.craft_line('belt')
            self.assertEqual(line and (line['p'], self.ru(line['odds'])), None if own else (0.42, self.ru(craftdesk.luck_words(0.42))))


class SureFindTest(DeskCase):
    """К4 (сборка 121): слоту, которому «Поиск» говорит «наверняка» (Desk.find_sure — тот же признак, что состояние sure
    его строки), окно не советует вложений: Сферы астромантии и руны роста нет, редкий шаг ядра уступает «Не вкладывать:
    на замену» (слова — как в 119: строкой «искать»), верное средство нужды без сферы — первым, как было."""
    orb = True
    ORB = "Artificer's Orb"
    BASE = 'Гремящий скипетр (Rattling Sceptre)'

    @staticmethod
    def ru(x):
        return str(i18n.render(x, 'ru')) if x is not None else ''

    def sure(self, slot, state='sure'):
        """«Поиск» слота slot говорит «наверняка»: признак и строка «Поиска» вместе (в программе одно следует из другого);
        state none — признак есть, а строки «искать» нет."""
        real_find = craftdesk.Desk.find_of

        def find_of(d, s, row=None):
            if s != slot:
                return real_find(d, s, row)
            if state == 'sure':
                return {'state': 'sure', 'base': self.BASE, 'icon': None, 'lines': [{'kind': 'sure'}], 'grey': []}
            return {'state': state, 'base': None, 'icon': None}
        import invest

        @contextlib.contextmanager
        def fresh():
            invest._INSERTS.clear()         # «наверняка» подменено, а подпись героя прежняя: ответы о вставках — заново
            with mock.patch.multiple(craftdesk.Desk, find_sure=lambda d, s: s == slot, find_of=find_of):
                yield
            invest._INSERTS.clear()
        return fresh()

    def test_the_sign_is_the_state_of_the_search_row(self):
        """find_sure — «наверняка» строки «Поиска» без её счёта: белые перчатки и туфли слабой базы — да (белый предмет
        базы, что «Поиск» ищет, лучше надетого), скипетр, тиара и облачение — нет (у «Поиска» — шанс)."""
        self.wear(item_text('Перчатки', 'Обычный', 'Шёлковые перчатки', props=['Энергетический щит: 10']))
        self.wear(item_text('Сапоги', 'Обычный', 'Шёлковые туфли', props=['Энергетический щит: 15']))
        d = self.served()
        got = {}
        for key, _item in d.items():
            slot = d.slot_of_key(key)
            if slot:
                got[slot] = d.find_sure(slot)
                self.assertEqual(got[slot], d.find_of(slot)['state'] == 'sure', slot)
        self.assertEqual(got, {'weapon': False, 'helmet': False, 'body': False, 'gloves': True, 'boots': True})
        # слабый уникальный — так же; того, которого зовёт план, не меняют
        name = 'Ремень Мегинорда'
        for planned in (False, True):
            d = self.served()
            for slot in ('gloves', 'boots'):
                key = d.keys[slot]
                d.worn[key] = dict(d.worn[key], item=dict(d.worn[key]['item'], rarity='unique', name=name))
                if planned:
                    TwoListsTest.planned(d, slot, name)
                self.assertEqual((d.find_sure(slot), d.find_of(slot)['state']), (not planned, 'unique' if planned else 'sure'), slot)

    def test_no_orb_and_no_growth_rune(self):
        """1): месту слота «наверняка» Сферы астромантии нет — ни нужде, ни росту; руны роста — тоже."""
        d0 = self.served()
        key = 'weapon/'
        self.assertIn(key, [k for k, _it, _n in d0._orb_sockets()])
        with self.sure('weapon'):
            d = self.served()
            self.assertIn(key, d.orb_off())
            self.assertNotIn(key, [k for k, _it, _n in d._orb_sockets()])
            self.assertFalse(d.worn_pre(key, d.worn[key]['item']))
            a = d.answer('weapon', key, d.worn[key]['item'], 'worn')
        self.assertNotIn('Сфера астромантии', self.ru(a['answer']) + self.ru(a['why']))
        # руна роста: место, где она есть, когда «Нужды» средств не дали
        with mock.patch.object(craftdesk.Desk, 'assign', OrbSocketTest.no_needs):
            d0 = self.served()
            key, item = next((k, it) for k, it in d0.items() if d0.slot_of_key(k) and d0.grow_fix(k, it))
            slot = d0.slot_of_key(key)
            rune = self.ru(d0.step_row(d0.fix_step(d0.grow_fix(key, item)))['tool'])
            # без «наверняка» «Поиска» руна роста в ответе есть (задание 6: «потом» после шага ядра)
            said = lambda a: self.ru(a['answer']) + self.ru(a['why']) + ' '.join(self.ru(r.get('text')) for r in a.get('rows') or ())  # noqa: E731
            self.assertIn(rune, said(d0.answer(slot, key, item, 'worn')))
            with self.sure(slot):
                d = self.served()
                self.assertIsNone(d.grow_fix(key, d.worn[key]['item']))
                a = d.answer(slot, key, d.worn[key]['item'], 'worn')
        self.assertNotIn(rune, said(a))

    def test_a_rare_step_yields_to_replace(self):
        """2): редкий шаг ядра надетому (здесь — кость) уступает «Не вкладывать: на замену · искать: <база> · любой
        предмет этой базы · наверняка» — как в 119, без строки факта; строки «искать» нет — «новая база лучше надетого ·
        наверняка»; «Улучшения надетого» нет."""
        key = 'weapon/'
        d0 = self.served()
        st = (d0.after_core().answer('weapon', key, d0.world_item(key, d0.worn[key]['item'])) or {}).get('step') or {}
        self.assertEqual((st.get('act'), st.get('stage'), bool(st.get('reveal'))), ('bone', 'once', False))
        self.assertTrue(self.ru(d0.answer('weapon', key, d0.worn[key]['item'], 'worn')['answer']).startswith('Дальше: '))
        with self.sure('weapon'):
            d = self.served()
            a = d.answer('weapon', key, d.worn[key]['item'], 'worn')
            self.assertIsNone(d.upgrade_of('weapon'))
        self.assertTrue(a.get('replace'))
        self.assertEqual(self.ru(a['answer']), 'На замену')
        self.assertEqual(self.ru(a['why']), 'искать: %s · любой предмет этой базы · наверняка' % self.BASE)
        self.assertEqual([self.ru(r['label']) for r in a['rows']], ['искать'])
        with self.sure('weapon', 'none'):
            d = self.served()
            a = d.answer('weapon', key, d.worn[key]['item'], 'worn')
        self.assertEqual(self.ru(a['answer']), 'На замену')
        self.assertEqual(self.ru(a['why']), 'новая база лучше надетого · наверняка')

    def test_a_sure_need_without_the_orb_stays_first(self):
        """3): верное средство нужды на надетом без сферы (руна в свободное гнездо облачения) — первым, как было: редкий
        шаг ядра уступает «на замену», а средство «Нужд» при «на замену» — первым (задание 6, правило 2); шагов со сферой у
        слота нет. Без «наверняка» «Поиска» ядро называет облачению кость — первой она, руна — «потом» (задание 6)."""
        key = 'body/'
        d0 = self.served()
        before = d0.answer('body', key, d0.worn[key]['item'], 'worn')
        with self.sure('body'):
            d = self.served()
            pre = d.worn_pre(key, d.worn[key]['item'])
            a = d.answer('body', key, d.worn[key]['item'], 'worn')
        self.assertTrue(pre)
        self.assertFalse([s for s in pre if self.ORB in (s.get('uses') or ())])
        self.assertEqual(self.ru(a['answer']), 'Дальше: ' + self.ru(d.step_row(pre[0])['tool']))
        # обе руны облачения — одним шагом (Desk.joined): вторая встаёт на место руны ледника, и у шага есть цена
        rows = [(self.ru(r['label']), self.ru(r['text'])) for r in before['rows']]
        n = next(i for i, x in enumerate(rows) if x[0] == 'гнёзда')
        self.assertEqual((before['step']['act'], rows[n][1], [x[0] for x in rows[n:]]), ('bone', self.ru(d.step_row(pre[0])['tool']), ['гнёзда', '', '']))
        self.assertRegex(' | '.join(x[1] for x in rows[n + 1:]), r'^выживаемость \+\d+% \| здоровье \d+ → \d+ · ')


class PathHookTest(DeskCase):
    """Задание 34, шаг 2 (крючок пути): plain_word и его лёгкий режим, памяти уровня модуля одной операцией, ступень пути
    (path_rung) — ответ модуля из памяти (craftpath.known) здесь заглушка: сборки 4 модуля в копии ещё нет."""

    TRY = 'сейчас хуже надетого · синими сферами и сущностью может стать лучше'
    PATH = 'сейчас хуже надетого · полным крафтом может стать лучше'

    def items(self, d, slot, n_blue=12, n_rare=12):
        """Найденные предметы слота: белая база, синие с одной строкой (часть набора), с двумя, жёлтые с 2–5 строками."""
        base = d.slot_base(slot)['base']['name']
        white = d.white_of(base)
        page = craftplan.page_of(self.cat, d.game.base(base))
        blue = dict(white, rarity='magic')
        ones = []
        for side in 'PS':
            pool = craftplan.pool(page, d.ilvl, side, frozenset(), 0)
            for m in pool[::max(1, len(pool) // n_blue)]:
                it = craftdesk.with_rec(self.cat, blue, m, None, low=True)
                if it is not None:
                    ones.append((side, m, it))
        out = [white] + [it for _s, _m, it in ones]
        for a in [it for s, _m, it in ones if s == 'P'][:4]:
            for m in [m for s, m, _it in ones if s == 'S'][:4]:
                it = craftdesk.with_rec(self.cat, a, m, None, low=True)
                if it is not None:
                    out.append(it)
        rng = random.Random(7)
        core = d.core
        for _i in range(n_rare):
            cur = dict(white, rarity='rare')
            for _k in range(rng.randint(2, 5)):
                p = core.parts(cur)
                if not p:
                    break
                thing, pg, st = p
                pool = [m for x in 'PS' if st['used'][x] < 3
                        for m in craftplan.pool(pg, core.ilvl_of(thing), x, st['taken'], 0)]
                if not pool:
                    break
                nxt = craftdesk.with_rec(self.cat, cur, rng.choices(pool, weights=[z['w'] for z in pool])[0], None, low=True)
                if nxt is not None:
                    cur = nxt
            out.append(cur)
        return out

    @staticmethod
    def said(d, slot, key, it, h):
        """Что путь берёт из слова (сборка 4 модуля): вид, редкий шаг, белый, ступень синей сферы, шаги ответа."""
        cheap = h.get('cheap') or {}
        g = cheap.get('grade') or {}
        ds = (h.get('dear') or {}).get('step') or {}
        steps = [(s.get('act'), tuple(s.get('tool') or ()), s.get('side')) for s, _y in d.answer_steps(slot, key, it, h)]
        return (h['kind'], bool(h.get('dear')), (ds.get('act'), tuple(ds.get('tool') or ()), ds.get('side')),
                bool(h.get('white')), cheap.get('white'), g.get('tool'), g.get('lvl'), steps)

    def test_the_light_word_is_the_full_word(self):
        """Лёгкий режим (бриф, раздел 3): то же слово, тот же вид следующего шага и то же средство (ступень сферы), что у
        полного, — на белых, синих с одной и двумя строками и жёлтых трёх слотов; ступеней сферы он считает не больше."""
        d = self.served()
        n = {'full': 0, 'light': 0, 'other': 0}
        mode = ['other']
        real = craftdesk.Desk.start_odds

        def counted(self_, *a, **k):
            n[mode[0]] += 1
            return real(self_, *a, **k)
        kinds = set()
        with mock.patch.object(craftdesk.Desk, 'start_odds', counted):
            for slot in ('weapon', 'helmet', 'body'):
                key = d.keys[slot]
                for it in self.items(d, slot):
                    craftdesk._CHEAP.clear()
                    mode[0] = 'full'
                    full = d.plain_word(slot, key, it)
                    craftdesk._CHEAP.clear()
                    mode[0] = 'light'
                    light = d.plain_word(slot, key, it, light=True)
                    mode[0] = 'other'
                    self.assertEqual(self.said(d, slot, key, it, light), self.said(d, slot, key, it, full))
                    kinds.add(full['kind'])
        self.assertLessEqual(n['light'], n['full'])
        self.assertTrue({'try', 'sell'} <= kinds, kinds)

    def test_the_grade_bound_skips_only_what_cannot_win(self):
        """Ступень сферы в лёгком режиме: старшая, чей шанс и с верхней границей не берётся (grade_wins), не считается
        (в grades её шанс — None), выбранная — та же, что у полного; граница не ниже настоящего шанса."""
        d = self.served()
        key = d.keys['body']
        skipped = 0
        for it in self.items(d, 'body', 16, 0):
            c_full = d.cheap('body', key, it)
            c_light = d.cheap('body', key, it, light=True)
            if c_full is None:
                self.assertIsNone(c_light)
                continue
            gf, gl = c_full['grade'], c_light['grade']
            self.assertEqual((gf['tool'], gf['lvl'], gf['dear'], gf['low']), (gl['tool'], gl['lvl'], gl['dear'], gl['low']))
            self.assertEqual(gf['p'], gl['p'])
            skipped += sum(1 for g in gl['grades'] if g[2] is None)
            for (n1, l1, p1), (n2, l2, p2) in zip(gf['grades'], gl['grades']):
                self.assertEqual((n1, l1), (n2, l2))
                if p2 is not None:
                    self.assertEqual(p1, p2)
        self.assertGreater(skipped, 0)

    def test_the_rare_step_cut_keeps_the_answer(self):
        """Решение ведущей, п. 4: лёгкий редкий шаг находки (Desk._dear) не считает раскрытия и снятия (их редкий шаг не
        берёт) и «продать» ядра, пока шаг не выбран; ответ тот же, что у полного (шаг, шанс, предмет, верные шаги, Сфера
        царей); целей (Core.aim) он считает меньше."""
        d = self.served()
        n = {'light': 0, 'full': 0}
        mode = ['full']
        real = craftdesk.craftcore.Core.aim

        def counted(self_, *a, **k):
            n[mode[0]] += 1
            return real(self_, *a, **k)

        def view(x):
            if x is None:
                return None
            s = x['step']
            return (round(x['p'], 9), s.get('act'), tuple(s.get('tool') or ()), s.get('side'), s.get('reveal'),
                    [q.get('act') for q in x['sure']], x['regal'], craftdesk.craftcore.sig(x['item']))
        with mock.patch.object(craftdesk.craftcore.Core, 'aim', counted):
            for slot in ('weapon', 'helmet', 'body'):
                key = d.keys[slot]
                for it in self.items(d, slot, 8, 16):
                    mode[0] = 'full'
                    full = d._dear(slot, key, it)
                    mode[0] = 'light'
                    self.assertEqual(view(d._dear(slot, key, it, light=True)), view(full))
        self.assertLess(n['light'], n['full'])

    def test_memories_cleared_by_another_thread(self):
        """Бриф, раздел 3 (гонка с пределом памяти): памяти уровня модуля, что чистят gctune и счёт пути (_DEAR,
        _KEEP_FIRST, _WHITES, _CHEAP), читаются одной операцией — очистка из другого потока посреди счёта слова не роняет
        и не меняет."""
        d = self.served()
        work = [(slot, d.keys[slot], it) for slot in ('helmet', 'body') for it in self.items(d, slot, 6, 6)]
        want = [self.said(d, s, k, it, d.plain_word(s, k, it, light=True)) for s, k, it in work]
        stop = threading.Event()

        def clear():
            while not stop.is_set():
                for m in (craftdesk._DEAR, craftdesk._KEEP_FIRST, craftdesk._WHITES, craftdesk._CHEAP):
                    m.clear()
                time.sleep(0)
        t = threading.Thread(target=clear, daemon=True)
        t.start()
        try:
            for _round in range(2):
                self.assertEqual([self.said(d, s, k, it, d.plain_word(s, k, it, light=True)) for s, k, it in work], want)
        finally:
            stop.set()
            t.join(5)

    def test_memories_are_read_in_one_operation(self):
        """_DEAR, _KEEP_FIRST и _WHITES читаются одной операцией (get с меткой отсутствия): «есть ли ключ» и чтение по
        ключу — две операции, между ними другой поток может очистить память (KeyError)."""
        class OneOp(dict):
            def __contains__(self, k):
                raise AssertionError('две операции: in')

            def __getitem__(self, k):
                raise AssertionError('две операции: чтение по ключу')
        d = self.served()
        work = [(slot, d.keys[slot], it) for slot in ('helmet', 'body') for it in self.items(d, slot, 6, 6)]
        with mock.patch.object(craftdesk, '_DEAR', OneOp()), mock.patch.object(craftdesk, '_KEEP_FIRST', OneOp()),                 mock.patch.object(craftdesk, '_WHITES', OneOp()):
            for s, k, it in work:
                self.said(d, s, k, it, d.plain_word(s, k, it, light=True))
                h = d.plain_word(s, k, it)
                if h['kind'] in ('keep', 'try'):
                    d.hold_step(it, h)

    def rung(self, d, answer, room=0, early=None):
        """Белая мантия на доспехе (слово — «попробовать» синими сферами ниже 20%), у надетого после его шага мест нет
        (room_of — room); ответ модуля из памяти — answer (заглушка craftpath.known), слово без числа — early. (слово, вызовы known)."""
        calls = []

        def known(core, slot, key, item, bar):
            calls.append((slot, key, bar))
            return answer
        white = d.white_of('Vile Robe')
        with mock.patch.object(craftpath, 'known', known, create=True), \
                mock.patch.object(craftpath, 'early', lambda *a: early), \
                mock.patch.object(craftdesk.Desk, 'room_of', lambda self_, s, k, it: (room, (room, 0))):
            h = d.hold_word('body', d.keys['body'], white)
        return h, calls, white

    def test_the_word_is_known_before_the_number(self):
        """Шанс ещё считается, но уже точно больше шанса синих сфер — слово пути без числа: причина и первый шаг те же, что будут; для всех,
        кроме окна, это ожидание. Задание остаётся: сперва слово (over — шанс синих сфер), потом полный счёт (over None)."""
        d = self.served()
        orb = {'act': 'transmute', 'tool': ['Orb of Transmutation'], 'lvl': 0, 'cheap': True}
        h, _c, white = self.rung(d, None)
        due = ('body', d.keys['body'], craftdesk.craftcore.sig(white))
        self.assertAlmostEqual(d.path_due[due]['over'], d.plain_word('body', d.keys['body'], white)['p'])
        d = self.served()
        h, _c, _w = self.rung(d, None, early={'p': None, 'cheap': True, 'luck': 3.4, 'first': orb})
        self.assertEqual((h['kind'], h['p'], h['why'], h['wait'], d.path_due[due]['over']), ('try', None, self.PATH, True, None))
        self.assertIsNone(craftdesk.try_words(h))
        self.assertEqual(str(i18n.render(d.try_answer(white, h)['answer'], 'ru')), 'Попробовать')
        full, _c, _w = self.rung(self.served(), {'p': 0.3, 'cheap': True, 'luck': 3.4, 'first': orb})
        steps = [[str(i18n.render(x, 'ru')) for x in (t['tool'], *[ln['text'] for ln in t['lines']])] for w in (h, full) for t in d.hold_step(white, w)['tools']]
        self.assertEqual([steps[0][:-1], steps[0][-1], steps[1][-1]], [steps[1][:-1], 'шагов на удачу в пути: около …', 'шагов на удачу в пути: около 3'])

    def test_a_failed_count_keeps_the_word_it_said(self):
        """Счёт числа упал уже после слова: «Попробовать» остаётся — без числа, знака счёта и строки о шагах на удачу, второй раз счёт не
        спрашивают. Строки «белая база под крафт» без числа нет. Не сказано слова — нет и ступени."""
        d = self.served()
        white, key = d.white_of('Vile Robe'), d.keys['body']
        orb = {'act': 'transmute', 'tool': ['Orb of Transmutation'], 'lvl': 0, 'cheap': True}
        d.path_failed.add((d.memo_sig(), 'body', key, craftdesk.craftcore.sig(white)))
        h, calls, _w = self.rung(d, {'p': 0.3, 'cheap': True, 'luck': 3.4, 'first': orb}, early={'p': None, 'cheap': True, 'luck': 3.4, 'first': orb})
        self.assertEqual((h['kind'], h['p'], h['why'], h.get('wait'), calls, d.path_due), ('try', None, self.PATH, None, [], {}))
        self.assertEqual([(str(i18n.render(t['tool'], 'ru')), t['lines']) for t in d.hold_step(white, h)['tools']],
                         [(str(i18n.render(d.game.name('Orb of Transmutation'), 'ru')), [])])
        self.assertEqual(str(i18n.render(d.try_answer(white, h)['answer'], 'ru')), 'Попробовать')
        with mock.patch.object(craftdesk.Desk, 'craft_gate', lambda *_a: (key, white, {'name': 'Vile Robe'})):
            for word, there in ((h, False), (dict(h, p=0.3), True)):
                with mock.patch.object(craftdesk.Desk, 'hold_word', lambda *_a: word):
                    self.assertEqual(d.craft_line('body') is not None, there)

    def test_the_path_waits_for_its_count(self):
        """Ответа модуля в памяти нет — слово без ступени с отметкой wait и задание счёта в path_due (планка — надетое как
        есть); надетому есть куда расти — путь не спрашивается."""
        d = self.served()
        h, calls, white = self.rung(d, None)
        self.assertTrue(h.get('wait'))
        self.assertEqual(h['why'], self.TRY)
        job = d.path_due[('body', d.keys['body'], craftdesk.craftcore.sig(white))]
        self.assertIs(job['bar'], d.worn[d.keys['body']]['item'])
        self.assertEqual(calls, [('body', d.keys['body'], job['bar'])])
        d2 = self.served()
        h2, calls2, _w = self.rung(d2, None, room=1)
        self.assertFalse(h2.get('wait'))
        self.assertEqual((calls2, d2.path_due), ([], {}))

    def test_any_path_chance_above_zero_is_a_try(self):
        """Раздел 1в брифа: «ПОПРОБОВАТЬ P%» при любом P больше нуля (и больше точного шанса синих сфер — К2), у любого
        первого шага — дешёвого и редкого; P = 0 — слово без ступени. Счёт упал (path_failed) — модуль не спрашивается,
        слово без ступени. Белая мантия: синими сферами — 6,18%."""
        d = self.served()
        orb = 'Orb of Transmutation'
        cheap = {'p': 0.09, 'cheap': True, 'luck': 3.4, 'first': {'act': 'transmute', 'tool': [orb], 'lvl': 0, 'cheap': True}}
        h, _c, white = self.rung(d, cheap)
        self.assertEqual((h['kind'], h['p'], h['why']), ('try', 0.09, self.PATH))
        s = d.hold_step(white, h)
        self.assertEqual(len(s['tools']), 1)
        self.assertEqual(str(i18n.render(s['tools'][0]['tool'], 'ru')), str(i18n.render(d.game.name(orb), 'ru')))
        last = s['tools'][0]['lines'][-1]
        self.assertTrue(last['mut'])
        self.assertEqual(str(i18n.render(last['text'], 'ru')), 'шагов на удачу в пути: около 3')
        self.assertEqual(craftdesk.try_words(h), craftdesk.luck_words(0.09))
        rare = {'p': 0.07, 'cheap': False, 'luck': 1.0, 'first': {}}
        h1, _c1, _w1 = self.rung(self.served(), rare)
        self.assertEqual((h1['kind'], h1['p'], h1['why']), ('try', 0.07, self.PATH))
        for answer in ({'p': 0.0, 'cheap': True, 'first': {}}, {'p': 0.0, 'cheap': False, 'first': {}}):
            h2, _c2, _w2 = self.rung(self.served(), answer)
            self.assertEqual((h2['kind'], h2['why']), ('try', self.TRY))
            self.assertNotIn('path', h2)
        d3 = self.served()
        d3.path_failed.add((d3.memo_sig(), 'body', d3.keys['body'], craftdesk.craftcore.sig(d3.white_of('Vile Robe'))))
        h3, calls3, _w3 = self.rung(d3, cheap)
        self.assertEqual((h3['why'], calls3), (self.TRY, []))

    def test_a_path_not_above_the_blue_orbs_keeps_their_word(self):
        """К2(121): шанс пути не больше точного шанса синих сфер (оценка по 400 путям бывает ниже) — слово синих сфер
        целиком: число, причина, их средство; больше — ступень пути."""
        d0 = self.served()
        white = d0.white_of('Vile Robe')
        blue = d0.plain_word('body', d0.keys['body'], white)
        self.assertEqual(blue['kind'], 'try')
        for p in (0.0, 0.03, blue['p']):          # 0 — К4(122): выборка пути без удач, у окна тоже слово синих сфер
            d = self.served()
            h, calls, _w = self.rung(d, {'p': p, 'cheap': True, 'luck': 1.0,
                                         'first': {'act': 'transmute', 'tool': ['Orb of Transmutation'], 'cheap': True}})
            self.assertEqual((h['kind'], h['p'], h['why']), ('try', blue['p'], self.TRY), p)
            self.assertNotIn('path', h)
            self.assertEqual(len(calls), 1)
            self.assertEqual(d._beaten, {('body', d.keys['body'], craftdesk.craftcore.sig(white)): p})
        h, _c, _w = self.rung(self.served(), {'p': blue['p'] + 0.001, 'cheap': True, 'luck': 1.0,
                                              'first': {'act': 'transmute', 'tool': ['Orb of Transmutation'], 'cheap': True}})
        self.assertEqual((h['kind'], h['why']), ('try', self.PATH))

    def test_only_a_useless_line_stops_the_path(self):
        """Правило 1в, условие 3: путь останавливает только строка без пользы на стоящей стороне (Core.junk_sides);
        строка цели слабее той же у надетого (Core.loses) — нет; база слабее падающей — да."""
        core = craftdesk.craftcore.Core
        with mock.patch.object(core, 'loses', lambda *a: True), mock.patch.object(core, 'junk_sides', lambda *a: frozenset()):
            h, calls, _w = self.rung(self.served(), None)
        self.assertTrue(h.get('wait'))
        self.assertEqual(len(calls), 1)
        with mock.patch.object(core, 'loses', lambda *a: False),                 mock.patch.object(core, 'junk_sides', lambda *a: frozenset({'P'})):
            h, calls, _w = self.rung(self.served(), None)
        self.assertEqual((h.get('wait'), calls), (None, []))
        with mock.patch.object(core, 'base_weak', lambda *a: {'base': 'x'}):
            h, calls, _w = self.rung(self.served(), None)
        self.assertEqual((h.get('wait'), calls), (None, []))

    def test_a_strong_word_needs_no_path(self):
        """Условие 1: «оставить», «попробовать» редким шагом или синими сферами от 20% — путь не спрашивается."""
        d = self.served()
        for h0 in ({'kind': 'keep'}, {'kind': 'try', 'p': 0.3, 'dear': None}, {'kind': 'try', 'p': 0.05, 'dear': {'p': 0.3}}):
            with mock.patch.object(craftdesk.Desk, 'plain_word', lambda self_, *a, h0=h0, **k: dict(h0, why=None)):
                h, calls, _w = self.rung(d, {'p': 0.9, 'cheap': True, 'first': {}})
            self.assertEqual((h['kind'], calls), (h0['kind'], []))


class FoundMeasureTest(DeskCase):
    """Найденный предмет крафт судит сравнением окна (Desk.for_found): порог автора и база, которую план зовёт по имени. Раньше
    слово и шанс крафта обещали предмет, который окно потом звало «ХУЖЕ», — мера крафта надетого их не знает."""
    slot = 'body'
    ROW = {'now': 'база плана', 'new': 'любая', 'delta': -1}

    def found(self, d):
        """(найденный, надетый, порог): итогом героя лучше надетого, а с порогом автора на духе, где его берёт только надетое, окно зовёт
        его «хуже». Прочие пороги автора слова не меняют: защита — внутри «Живучести героя»."""
        key, was = d.keys[self.slot], d.window
        worn = d.worn[key]['item']
        have = d.bare(d.passport(worn))['stats']
        floor = {'stat': 'spirit', 'min': have['spirit'], 'goal': 'проба'}
        for it in PathHookTest.items(self, d, self.slot, 12, 60):
            if self.window(d)(it) == 'better' and self.window(d, [floor])(it) == 'worse':
                d.window, d._gauge_of = was, {}
                return it, worn, floor
        self.fail('такого предмета нет')

    def window(self, d, floors=(), base=None):
        """Окно, где у места стоят пороги floors: ответ сравнения окна о предмете."""
        key = d.keys[self.slot]
        w = d.window = dict(d.window, plan=dict(d.window['plan'], floors={key: list(floors)}))
        d._gauge_of = {}            # меру места Desk собирает раз: у другого окна — своя
        return lambda it: herostats.compare(d.cat, w['plan'], self.slot, key, it, w['worn'], w['extra'], d.ilvl, base=base,
                                            hero=d.hero, limits=w['limits'])['verdict']

    def steps(self, core, key, item, worn, said):
        """Каждый исход пути крафта судит то же сравнение, что шапка окна. Сколько исходов сверено."""
        n = 0
        for t in craftpath.trace(core, self.slot, key, item, worn, runs=6):
            for m in t['moves']:
                if m.get('item') is not None and m.get('vs'):
                    self.assertEqual(m['vs'], said(m['item']))
                    n += 1
        return n

    def test_a_threshold_of_the_author(self):
        """Порог автора на духе у надетого есть, у находки нет: окно — «хуже», и крафт судит её и всё, что из неё выйдет, так же. Целью
        крафта порог не становится: польза строк — та же, что без него; надетому — прежний Desk."""
        d = self.served()
        key = d.keys[self.slot]
        it, worn, floor = self.found(d)
        free = d.for_found(self.slot, key, it)
        self.assertIsNot(free, d)                                       # мера находки — окно, и без порога
        self.assertEqual(free.core.versus(self.slot, key, it, worn), 'better')
        said = self.window(d, [floor])
        f = d.for_found(self.slot, key, it)
        self.assertEqual((said(it), f.core.versus(self.slot, key, it, worn)), ('worse', 'worse'))
        self.assertIs(d.for_found(self.slot, key, it), f)               # на меру — одна копия
        self.assertIs(d.for_found(self.slot, key, worn), d)
        for side in ('P', 'S'):
            self.assertEqual([(r['id'], g['cls'], g['value']) for r, g in f.core.side_lines(self.slot, key, it, side)],
                             [(r['id'], g['cls'], g['value']) for r, g in free.core.side_lines(self.slot, key, it, side)])
        white = d.white_of(d.slot_base(self.slot)['base']['name'])
        self.assertGreater(self.steps(d.for_found(self.slot, key, white).core, key, white, worn, said), 0)

    def test_only_what_the_total_does_not_see_has_a_threshold(self):
        """Порог автора на сопротивлении хаосу и на щите слова не меняет: они внутри «Живучести героя» (правило автора 30.12.2026)."""
        d = self.served()
        key = d.keys[self.slot]
        have = d.bare(d.passport(d.worn[key]['item']))['stats']
        items = PathHookTest.items(self, d, self.slot, 12, 40)
        free = [self.window(d)(it) for it in items]
        for sid in ('es', 'res_chaos', 'life'):
            said = self.window(d, [{'stat': sid, 'min': (have.get(sid) or 0) + 1, 'goal': 'проба'}])
            self.assertEqual([said(it) for it in items], free, sid)

    def test_a_base_the_plan_names(self):
        """План зовёт по имени базу надетого, у находки — другая: базу крафт не меняет, и что бы на ней ни вышло, окно скажет «хуже» —
        обещать нечего."""
        d = self.served()
        key = d.keys[self.slot]
        it, worn, _floor = self.found(d)
        said = self.window(d, base=self.ROW)
        self.assertEqual(said(it), 'worse')
        f, free = d.for_found(self.slot, key, it, self.ROW), d.for_found(self.slot, key, it)
        self.assertEqual((f.core.versus(self.slot, key, it, worn), free.core.versus(self.slot, key, it, worn)), ('worse', 'better'))
        self.assertEqual(craftpath.chance(f.core, self.slot, key, it, worn)['p'], 0.0)
        self.assertFalse(f.hold_word(self.slot, key, it).get('path'))
        # чистая база самой находки против неё же — без строки о базе: база у них одна
        white = f.white_of(it['base_en'], it.get('ilvl'))
        self.assertEqual(f.core.versus(self.slot, key, it, white), free.core.versus(self.slot, key, it, white))

    def test_a_unique_the_plan_names(self):
        """План назвал целью уникальный предмет (wish): место он держит, пока находка не лучше заметно. Крафт судит так же, как окно, —
        и по строкам (herostats.by_rows), и целым сравнением."""
        d = self.served()
        key = d.keys[self.slot]
        worn = d.worn[key]['item']
        said, got = self.window(d, base=dict(self.ROW, wish=True)), set()
        for it in PathHookTest.items(self, d, self.slot, 12, 40):
            f = d.for_found(self.slot, key, it, dict(self.ROW, wish=True))
            seen, bare = f.gauge, f.core._ear(f.core._all(self.slot, key), it)[0]
            rows = f.core._by_rows(self.slot, key, bare, worn, False, seen)
            word = f.core.versus(self.slot, key, it, worn)
            self.assertEqual((word, f.core.cmp(self.slot, key, bare, worn, seen=seen)['verdict']), (said(it),) * 2)
            if rows is not None:
                self.assertEqual(rows['verdict'], word)
            got.add((word, d.core.versus(self.slot, key, it, worn), rows is not None))
        self.assertTrue({('better', 'better', True), ('worse', 'worse', True)} <= got, got)

    def test_the_count_keeps_the_measure_of_the_window(self):
        """Счёт пути идёт в своём потоке на своём Desk: мера окна — в задании, живо ли оно, сервер узнаёт по подписи самого Desk, а
        готовый ответ окно находит под тем же ключом. Копия Desk живёт дольше задания: уступает она нынешнему."""
        d, other = self.served(), self.served()
        key = d.keys[self.slot]
        _it, worn, floor = self.found(d)
        self.window(d, [floor])
        self.window(other, [floor])
        white = d.white_of(d.slot_base(self.slot)['base']['name'])
        f = d.for_found(self.slot, key, white)
        with mock.patch.object(craftdesk.Desk, 'room_of', lambda *_a: (0, (0, 0))):
            self.assertTrue(f.path_rung(self.slot, key, white, {'kind': 'sell'}).get('wait'))
            job = d.path_due[(self.slot, key, craftdesk.craftcore.sig(white))]
            self.assertEqual((job['fail'][0], job['gauge']), (d.memo_sig(), f.gauge))
            for at in (1, 2):
                other.pause = lambda at=at: at
                g = other.as_found(job['gauge'])
                self.assertEqual(g.pause(), at)
            got = craftpath.chance(g.core, self.slot, key, white, worn)
            self.assertEqual(craftpath.known(f.core, self.slot, key, white, worn), got)
            self.assertIsNone(craftpath.known(d.core, self.slot, key, white, worn))     # мера надетого — другой ответ
            f.path_failed.add(job['fail'])
            self.assertIsNone(f.path_rung(self.slot, key, white, {'kind': 'sell'}))

    def test_the_search_line_and_the_window_count_once(self):
        """Строка «белая база под крафт» обещает то, что окно скажет о найденной такой базе (задание 47): та же мера и тот же счёт. Порог
        автора, которого у базы нет, меняет их вместе, и посчитанное для страницы окно говорит сразу."""
        d = self.served()
        key = d.keys[self.slot]
        _it, worn, floor = self.found(d)
        self.window(d, [floor])
        with mock.patch.object(craftdesk.Desk, 'room_of', lambda *_a: (0, (0, 0))), mock.patch.object(craftpath, 'N_MAX', 60):
            _key, white, _base = d.craft_gate(self.slot)
            self.assertTrue(d.craft_line(self.slot)['pending'])
            w = d.for_white(self.slot, key, white)
            self.assertIsNot(w, d)
            got = craftpath.chance(w.core, self.slot, key, white, worn)
            line, h = d.craft_line(self.slot) or {}, None
            mine = json.loads(json.dumps(white))        # найденная база — тот же предмет, написанный игрой
            f = d.for_found(self.slot, key, mine)
            self.assertIs(f, w)
            self.assertEqual(craftpath.known(f.core, self.slot, key, mine, worn), got)
            h = f.hold_word(self.slot, key, mine)
            self.assertEqual(line.get('p'), h['p'] if h['kind'] == 'try' else None)
            self.assertNotEqual(got['p'], craftpath.chance(d.core, self.slot, key, white, worn)['p'])

    def test_the_state_signature_knows_the_thresholds_and_the_bases_of_the_plan(self):
        """Порог автора и база, до которой герой дошёл, — в подписи состояния: по ней живут посчитанные строки «под крафт», и после правки
        плана старый шанс не остаётся."""
        a, b, c = self.served(), self.served(), self.served()
        self.assertEqual(a.memo_sig(), b.memo_sig())
        key = b.keys[self.slot]
        b._msig = None
        b.window = dict(b.window, plan=dict(b.window['plan'], floors={key: [{'stat': 'es', 'min': 900, 'goal': 'проба'}]}))
        slot, row = next((s, h) for s, h in sorted(c.holders.items()) if (h.get('base') or {}).get('chain'))
        c.holders = dict(c.holders, **{slot: dict(row, base=dict(row['base'], have={'id': 'другая', 'title': 'другая'}))})
        self.assertEqual(len({a.memo_sig(), b.memo_sig(), c.memo_sig()}), 3)

    def test_the_search_line_knows_the_base_the_plan_names(self):
        """Герой дошёл до второй базы лесенки плана: белую первой окно и после любого крафта зовёт «хуже» — строка «белая база под
        крафт» её не обещает. Что план говорит о базе, решает одно место (itemcopy.base_row) — у окна и у строки."""
        d = self.served()
        key = d.keys[self.slot]
        worn = d.worn[key]['item']
        have = craftdesk.basepick.of_item(d.cat, worn)
        low = next(b for b in d.cat['bases'].values() if b.get('class') == have['class'] and b['name'] != have['name']
                   and d.game.base(b['name']) is b and d.white_of(b) is not None)
        goals = [{'id': i, 'slot': self.slot, 'title': str(d.game.base_name(b))} for i, b in (('low', low), ('top', have))]
        held = {'id': 'top', 'title': goals[1]['title']}
        d.plan = dict(d.plan, goals=goals)
        d.holders = dict(d.holders, **{self.slot: dict(d.holders.get(self.slot) or {}, base={'chain': ['low', 'top'], 'have': held,
                                                                                              'bag': None})})
        view = {'holders': [{'id': 'slot:' + self.slot, 'slot': self.slot, 'line': None, 'base': d.holders[self.slot]['base']}]}
        for b, delta in ((low, -1), (have, 0)):
            white = d.white_of(b)
            row = next(r for r in itemcopy.compare(d.plan, view, white)['rows'] if r['slot'] == self.slot)
            self.assertEqual(row['base']['delta'], delta)
            self.assertEqual(itemcopy.base_row(d.holders[self.slot]['base'], goals, white), row['base'])
            f = d.for_white(self.slot, key, white)
            if delta:
                self.assertEqual(f.gauge['base'], row['base'])
                free = d.for_found(self.slot, key, white)
                rich = next(x for x in PathHookTest.items(self, d, self.slot, 12, 40)
                            if free.core.versus(self.slot, key, x, worn) == 'better')
                self.assertEqual(f.core.versus(self.slot, key, rich, worn), 'worse')
            else:
                self.assertIsNone(f.gauge['base'])

    def test_the_two_measures_do_not_share_a_parent(self):
        """Сравнение предмета, с которого шагают, ядро помнит: строки, которых шаг не изменил, берутся из него. У меры окна оно своё:
        порог автора на стате списка превращает обычную строку в решающую."""
        d = self.served()
        key = d.keys[self.slot]
        worn = d.worn[key]['item']
        have = d.bare(d.passport(worn))['stats']
        white = d.white_of(d.slot_base(self.slot)['base']['name'])
        mine = d.bare(d.passport(white))['stats']
        sid = next(x['id'] for x, _g in herostats.slot_seq(d.at, self.slot) if have.get(x['id'], 0) > mine.get(x['id'], 0))
        said = self.window(d, [{'stat': sid, 'min': have[sid], 'goal': 'проба'}])
        core = d.for_found(self.slot, key, white).core
        seen, n, other = core.d.gauge, 0, 0
        show = lambda st: (st['verdict'], [(ln['id'], ln['cls']) for ln in st['lines']])        # noqa: E731
        for t in craftpath.trace(core, self.slot, key, white, worn, runs=6):
            was = white
            for m in t['moves']:
                x = m.get('item')
                if x is None or x is was:
                    continue
                core._pres.clear()
                mine = show(core.cmp(self.slot, key, x, worn, parent=was))
                got = show(core.cmp(self.slot, key, x, worn, parent=was, seen=seen))
                self.assertEqual(got, show(core.cmp(self.slot, key, x, worn, seen=seen)))
                self.assertEqual(got[0], said(x))
                n, other, was = n + 1, other + (mine != got), x
        self.assertGreater(n, 0)
        self.assertGreater(other, 0)

    def test_the_window_is_the_only_measure_of_a_find(self):
        """Ни порогов, ни ячеек, ни названной базы: находку крафт всё равно судит итогом героя, как окно, а не порядком списка, которым
        крафтят надетое, — и другой порядок списка ответа не меняет."""
        d = self.served()
        key = d.keys[self.slot]
        worn, plan = d.worn[key]['item'], d.window['plan']
        items = PathHookTest.items(self, d, self.slot, 12, 40)
        said = self.window(d)
        f = d.for_found(self.slot, key, items[0])
        words = [f.core.versus(self.slot, key, it, worn) for it in items]
        self.assertEqual(words, [said(it) for it in items])
        self.assertTrue(all(d.for_found(self.slot, key, it) is f for it in items))
        lst = plan['lists'][self.slot]
        d.window = dict(d.window, plan=dict(d.window['plan'], lists=dict(plan['lists'], **{
            self.slot: dict(lst, order=[{'id': 'es'}] + [x for x in lst['order'] if x['id'] != 'es'], sum=[x for x in lst['sum'] if x['id'] != 'es'])})))
        d._gauge_of = {}
        g = d.for_found(self.slot, key, items[0])
        self.assertIsNot(g, f)
        self.assertEqual([g.core.versus(self.slot, key, it, worn) for it in items], words)

    def test_a_pair_of_hands_has_its_own_copy(self):
        """Двуручное меряют против пары, одноручное того же места — против него одного: порог у них один, а копии с мерой окна разные —
        иначе ответ о втором считался бы против того, что было у первого."""
        d = self.served()
        key = d.keys[self.slot]
        it, _worn, floor = self.found(d)
        self.window(d, [floor])
        other = next(k for k in sorted(d.worn) if k != key)
        for first in (0, 1):
            d._gauges.clear()
            d._gone.clear()
            pick = [lambda: d.for_found(self.slot, key, it), lambda: d.for_gone([other]).for_found(self.slot, key, it)]
            got = {i: pick[i]() for i in ((0, 1) if not first else (1, 0))}
            self.assertEqual((got[0].core.gone, got[1].core.gone), ((), (other,)))
            self.assertEqual((pick[0]() is got[0], pick[1]() is got[1]), (True, True))

    def test_a_path_without_steps_is_no_advice(self):
        """Предохранитель: путь с шансом 1 без первого шага (предмет лучше планки как есть) — не «ПОПРОБОВАТЬ»; слово окна остаётся, а
        окну с таким путём показать нечего — пустой список шагов, не сбой."""
        d = self.served()
        key = d.keys[self.slot]
        white = d.white_of('Vile Robe')
        word = d.plain_word(self.slot, key, white)
        with mock.patch.object(craftdesk.Desk, 'room_of', lambda *_a: (0, (0, 0))), \
                mock.patch.object(craftpath, 'known', lambda *_a: {'p': 1.0, 'cheap': None, 'luck': 0, 'first': None}):
            self.assertIsNone(d.path_rung(self.slot, key, white, dict(word)))
            self.assertEqual(words(d.hold_word(self.slot, key, white)['why']), 'сейчас хуже надетого · ' + words(word['why']))
        self.assertEqual(d.path_tools(white, {'kind': 'try', 'p': 1.0, 'path': {'p': 1.0, 'first': None}}), [])


class CraftLineTest(DeskCase):
    """Задание 47: строка «Поиска» «под крафт» (Desk.craft_line) — слово окна о белом предмете базы шапки «Поиска» слота (у слота без
    названной базы — лучшая по шансу, что «Поиск» выбрал; уровень выпадения героя), когда ему ступень пути что-то даёт;
    ответ модуля пути из памяти — заглушка craftpath.known; надетому некуда расти — заглушка room_of."""

    SELL = {'kind': 'sell', 'why': None, 'p': None, 'cheap': None, 'white': False, 'by': None,
            'got': {'keep': False, 'weak': None, 'steps': [], 'room': None}}

    @staticmethod
    def ru(x):
        return str(i18n.render(x, 'ru')) if x is not None else ''

    def line(self, answer, room=0, word=None, slot='body'):
        """Строка слота дважды подряд и знак счёта; слово без пути — word (по умолчанию «продать»), у надетого после его
        шага мест — room. (Desk, первая строка, вторая, знак счёта, вызовы {known, plain, light})."""
        calls = {'known': 0, 'plain': 0, 'light': []}

        def known(core, slot_, key, item, bar):
            calls['known'] += 1
            return answer

        def plain(self_, slot_, key, item, light=False):
            calls['plain'] += 1
            calls['light'].append(light)
            return dict(word or self.SELL, slot=slot_, key=key)
        d = self.served()
        with mock.patch.object(craftpath, 'known', known, create=True), \
                mock.patch.object(craftdesk.Desk, 'room_of', lambda self_, s, k, it: (room, (room, 0))), \
                mock.patch.object(craftdesk.Desk, 'plain_word', plain):
            first = d.craft_line(slot)
            again = d.craft_line(slot)
            pend = d.craft_pending(slot)
        return d, first, again, pend, calls

    def test_the_base_is_the_head_of_the_search_row(self):
        """База строки — та, что в шапке «Поиска» слота (у доспеха — названная, у скипетра без названной базы — лучшая по
        шансу, что «Поиск» выбрал), белым предметом уровня выпадения героя; знак счёта — та же база и значок."""
        d, a, _b, pend, _c = self.line(None)
        f = d.find_of('body', d.row_of('body'))
        self.assertEqual(f['state'], 'odds')
        self.assertEqual((self.ru(a['base']), a['icon']), (self.ru(f['base']), f['icon']))
        _key, white, base = d.craft_gate('body')
        self.assertEqual(white, d.white_of(base['name']))
        self.assertEqual(pend, a)
        d, a, _b, _p, _c = self.line(None, slot='weapon')
        sb = d.slot_base('weapon')
        self.assertFalse(sb['fact'] or sb['named'])
        self.assertIs(d.craft_gate('weapon')[2], d._find_best['weapon'])
        self.assertEqual(self.ru(a['base']), self.ru(d.game.base_name(d._find_best['weapon'])))

    def test_the_line_waits_for_its_count(self):
        """Ответа модуля нет — {base, icon, pending} (знак счёта на месте числа), задание счёта — в path_due; слово без
        пути — раз на Desk, лёгким режимом; ответ модуля спрашивается каждый раз."""
        d, a, b, _p, calls = self.line(None)
        self.assertTrue(a['pending'])
        self.assertEqual(a, b)
        self.assertEqual((calls['plain'], calls['known'], calls['light']), (1, 2, [False]))
        key, white, _base = d.craft_gate('body')
        self.assertIn(('body', key, craftdesk.craftcore.sig(white)), d.path_due)

    def test_a_counted_line_names_the_chance_and_the_first_means(self):
        """Готово — {base, icon, odds, p, first, firstIcons}: шанс словами шанса, первое средство — тот же шаг, что у окна."""
        orb = 'Orb of Transmutation'
        first = {'act': 'transmute', 'tool': [orb], 'lvl': 0, 'cheap': True}
        _d, a, _b, pend, _c = self.line({'p': 0.32, 'cheap': True, 'luck': 3.0, 'first': first})
        self.assertEqual(a['p'], 0.32)
        self.assertEqual(self.ru(a['odds']), self.ru(craftdesk.luck_words(0.32)))
        self.assertEqual(self.ru(a['first']), self.ru(_d.game.name(orb)))
        self.assertIsInstance(a['firstIcons'], list)
        self.assertNotIn('pending', a)
        self.assertTrue(pend['pending'])          # знак счёта — без ответа модуля: его ставит страница до прогрева

    def test_no_line_when_the_window_has_nothing_to_advise(self):
        """Строки нет, когда окно о белой базе скажет «ПРОДАТЬ»: шанс пути ниже 20% (число автора); пути нет (надетому есть куда расти), а слово
        без него — «продать». Нет её и у вещи, что пригодится только с другого уровня героя (ripe): «наверняка» о ней сейчас
        неправда. У «Поиска» «наверняка», «ничего не ищем», «уникальный предмет» — ни строки, ни знака счёта."""
        some = {'p': 0.3, 'cheap': True, 'first': {}}
        for p in (0.0, 0.19):
            self.assertIsNone(self.line({'p': p, 'cheap': True, 'first': {}})[1], p)
        _d, a, _b, _p, calls = self.line(some, room=1)
        self.assertEqual((a, calls['known']), (None, 0))
        with mock.patch.object(craftdesk.Desk, 'ripe', lambda self_, s, k, it, h: dict(h, kind='keep', ripe=80)):
            self.assertIsNone(self.line(some)[1])
        for state in ('sure', 'unique', 'none'):
            with mock.patch.object(craftdesk.Desk, 'find_of', lambda self_, s, row=None, st=state: {'state': st}):
                _d, a, _b, pend, _c = self.line(some)
            self.assertEqual((a, pend), (None, None), state)

    def test_the_line_stands_whenever_the_window_advises(self):
        """Лучшие белые базы — тоже (слова автора 25.12: «Да, показывать»): окно скажет «ПОПРОБОВАТЬ» —
        строка с его числом, «ОСТАВИТЬ» — «наверняка»; есть ли надетому куда расти (без этого у базы нет пути), строке
        всё равно. Счёт пути этим словам не нужен — ни знака счёта, ни задания."""
        for room in (0, 1):
            for p in (0.21, 0.64, 1.0):
                d, a, _b, _p, calls = self.line(None, room=room, word=dict(self.SELL, kind='try', p=p, white=True))
                self.assertEqual((a['p'], self.ru(a['odds'])), (p, self.ru(craftdesk.luck_words(p))))
                self.assertEqual((a.get('pending'), calls['known'], d.path_due), (None, 0, {}))
            keep = dict(self.SELL, kind='keep', got=dict(self.SELL['got'], keep=True))
            _d, a, _b, _p, calls = self.line(None, room=room, word=keep)
            self.assertEqual((a['p'], self.ru(a['odds']), a.get('pending'), calls['known']), (1.0, 'наверняка', None, 0))

    def test_every_line_is_the_word_of_the_window(self):
        """Без заглушек: у каждого слота с белой базой число, слова и первое средство строки — те же, что скажет окно о такой
        найденной базе; окно скажет «ПРОДАТЬ» — строки нет (надетому здесь ещё есть куда расти: пути у базы нет).
        Порог шанса здесь опущен: сверяются число и слова."""
        self.enterContext(mock.patch.object(craftdesk, 'DEAR_FLOOR', 0.001))
        d, n = self.served(), 0
        for slot in ('weapon', 'helmet', 'body'):
            key, white, _base = d.craft_gate(slot)
            self.assertIsNone(d.worn_full(slot, key), slot)
            w = self.served().for_white(slot, key, white)
            h, a = w.hold_word(slot, key, white), d.craft_line(slot)
            if h['kind'] == 'sell':
                self.assertIsNone(a, slot)
                continue
            self.assertEqual((h['kind'], a['p'], self.ru(a['odds'])), ('try', h['p'], self.ru(craftdesk.try_words(h))), slot)
            self.assertEqual(self.ru(a['first']), self.ru(w.hold_step(white, h)['tools'][0]['tool']), slot)
            n += 1
        self.assertGreater(n, 0)

    def test_a_base_the_window_tells_to_wear_has_no_line(self):
        """Белая база сама лучше надетого — окно скажет «НАДЕТЬ»: ни строки, ни знака счёта."""
        wear = mock.Mock(core=mock.Mock(versus=lambda *_a: 'better', sure=lambda _s, _k, it: (it, [])), costs=lambda *_a: False)
        with mock.patch.object(craftdesk.Desk, 'for_white', lambda *_a: wear):
            d = self.served()
            self.assertEqual((d.craft_gate('body'), d.craft_pending('body', True), d.craft_line('body')), (None, None, None))

    def test_the_count_sign_stands_only_for_a_line_to_come(self):
        """Место строки не прыгает. Знак счёта — когда видно, что строка будет (craft_ahead): ступень пути возможна или
        хватает шанса самой находки — от DEAR_FLOOR. Не видно — нет ни
        строки, ни знака счёта, пока слово не готово; строка стояла до смены состояния (stood) — знак счёта на её месте."""
        orbs = [(('Orb of Transmutation', 0), ('Orb of Augmentation', 0)),
                (('Greater Orb of Transmutation', 44), ('Greater Orb of Augmentation', 44))]
        for drops, p, room, ahead in ((1, 0.19, 1, False), (1, 0.2, 1, True), (2, 0.19, 1, False), (2, 0.2, 1, True),
                                      (2, 0.0, 1, False), (1, 0.0, 0, True)):
            def find_of(self_, s, row=None, p=p):
                self_._find_best[s] = self_.game.base('Vile Robe')
                return {'state': 'odds' if p else 'nothing', 'p': p}
            with mock.patch.object(craftdesk.Desk, 'find_of', find_of), \
                    mock.patch.object(craftdesk.craftcore.Core, 'catch_pairs', lambda self_, n=drops: orbs[:n]), \
                    mock.patch.object(craftdesk.Desk, 'room_of', lambda self_, s, k, it, r=room: (r, (r, 0))):
                d = self.served()
                self.assertEqual((d.craft_ahead('body'), d.craft_pending('body') is not None), (ahead, ahead), (drops, p, room))
                self.assertTrue(d.craft_pending('body', True)['pending'])

    def test_the_search_of_the_page_is_not_counted_twice(self):
        """Прогрев берёт «Поиск», белые базы и серые строки у Desk страницы (take_search) — сам «Поиск» не считает, а строки
        выходят те же."""
        page, own, warm = self.served(), self.served(), self.served()
        page.slots()
        self.assertEqual(page.memo_sig(), warm.memo_sig())
        want = [i18n.render(own.craft_line(s), 'ru') for s in ('weapon', 'helmet', 'body')]
        warm.take_search(page)
        with mock.patch.object(craftdesk.Desk, '_find', side_effect=AssertionError('«Поиск» считается второй раз')):
            got = [i18n.render(warm.craft_line(s), 'ru') for s in ('weapon', 'helmet', 'body')]
            self.assertTrue(warm.craft_pending('body', True)['pending'])
        self.assertEqual(got, want)

    def test_a_long_word_gives_way_between_comparisons(self):
        """Слово о белой базе — десятки сравнений исходов: перед каждым новым счёт зовёт tick (ticking); прерванный им счёт в
        памяти не остаётся и потом даёт тот же ответ. Вне ticking никого не зовут."""
        class Stop(Exception):
            pass
        d, n = self.served(), []
        key, white, _base = d.craft_gate('body')

        def tick():
            n.append(1)
            if len(n) == 5:
                raise Stop
        craftdesk._CHEAP.clear()
        with self.assertRaises(Stop), craftdesk.ticking(tick):
            d.plain_word('body', key, white)
        self.assertEqual((len(n), len(craftdesk._CHEAP)), (5, 0))
        more = []
        with craftdesk.ticking(lambda: more.append(1)):
            a = d.plain_word('body', key, white)
        self.assertGreater(len(more), 5)
        craftdesk._CHEAP.clear()
        self.assertEqual(self.served().plain_word('body', key, white)['p'], a['p'])
        self.assertEqual(len(n), 5)

    def test_a_slot_where_nothing_beats_the_worn_gets_the_line(self):
        """«Лучше надетого сейчас не найти» (nothing) — главный случай автора («больше ни одна вещь не будет
        рекомендована?»): строка «под крафт» есть — белый предмет базы, что «Поиск» поставил первой."""
        def find_of(self_, s, row=None):
            self_._find_best[s] = self_.game.base('Vile Robe')
            return {'state': 'nothing'}
        with mock.patch.object(craftdesk.Desk, 'find_of', find_of):
            d, a, _b, pend, _c = self.line(None)
        self.assertEqual((a['pending'], self.ru(a['base'])), (True, self.ru(d.game.name('Vile Robe'))))
        self.assertEqual(pend, a)

    def test_the_line_takes_the_number_of_the_window_word(self):
        """К2(121): число строки = числу слова окна о том же белом: шанс пути от 20% — его число и первое средство; ниже —
        окно говорит «ПРОДАТЬ», и строки нет."""
        def known_p(p):
            return lambda core, slot, key, item, bar: {'p': p, 'cheap': True, 'luck': 1.0,
                                                       'first': {'act': 'transmute', 'tool': ['Orb of Transmutation'], 'cheap': True}}
        for p in (0.0, 0.03, 0.19, 0.2, 0.42):
            with mock.patch.object(craftpath, 'known', known_p(p), create=True), \
                    mock.patch.object(craftdesk.Desk, 'room_of', lambda self_, s, k, it: (0, (0, 0))):
                d = self.served()
                a = d.craft_line('body')
                key, white, _base = d.craft_gate('body')
                w = d.for_white('body', key, white)
                h = w.hold_word('body', key, white)
            if p < 0.2:
                self.assertEqual((h['kind'], a), ('sell', None), p)
                continue
            self.assertEqual((h['p'], bool(h.get('path')), a['p']), (p, True, p))
            self.assertEqual(self.ru(a['odds']), self.ru(craftdesk.try_words(h)))
            self.assertEqual(self.ru(a['first']), self.ru(w.hold_step(white, h)['tools'][0]['tool']))

    def test_no_line_with_a_path_module_without_its_memory(self):
        """Модуль пути без ответа из памяти (сборка до 4: нет craftpath.known) — ни строки, ни знака счёта."""
        with mock.patch.object(craftdesk.Desk, 'room_of', lambda self_, s, k, it: (0, (0, 0))),                 mock.patch.object(craftpath, 'known', None, create=True):
            d = self.served()
            self.assertEqual((d.craft_gate('body'), d.craft_pending('body'), d.craft_line('body')), (None, None, None))

    def test_the_slot_list_counts_the_gate_with_the_search_rows(self):
        """Desk.slots считает craft_gate вместе со строками «Поиска» (у craft_json — вне замка): под замком знак счёта —
        только память."""
        with mock.patch.object(craftdesk.Desk, 'room_of', lambda self_, s, k, it: (0, (0, 0))),                 mock.patch.object(craftpath, 'known', lambda *a: None, create=True):
            d = self.served()
            d.slots()
            self.assertTrue({'weapon', 'helmet', 'body'} <= set(d._craft_gates))
            self.assertEqual(set(d._craft_ahead), {s for s, g in d._craft_gates.items() if g is not None})
            with mock.patch.object(craftdesk.Desk, 'path_gate', side_effect=AssertionError('счёт под замком')), \
                    mock.patch.object(craftdesk.Desk, 'for_white', side_effect=AssertionError('счёт под замком')):
                self.assertIsNotNone(d.craft_pending('body'))


class CraftLaterTest(DeskCase):
    """Задание 48: серая строка под строкой «белая база под крафт» (Desk.craft_later; поле later строки) — ближайшее место
    впереди, с которого рецепт строки получает что-то сильнее: база слота по защите из рода сильнее нынешней (событие
    «база») или старшая Сфера превращения (событие «сфера»); событий нет, а база — по защите из рода, — «сильнее базы в
    игре нет». Учебный герой — билд на энергощите (род int_armour); уровень выпадения — Desk.ilvl до счёта."""

    SELL = CraftLineTest.SELL
    ru = staticmethod(CraftLineTest.ru)
    line = CraftLineTest.line

    def later(self, slot, ilvl):
        d = self.served()
        d.ilvl = ilvl
        x = d.craft_later(slot)
        return d, (self.ru(x) if x is not None else None)

    def said(self, d, name, where):
        return 'позже: %s — %s' % (self.ru(d.game.name(name)), where)

    def test_a_stronger_base_of_the_kind_names_its_base_and_place(self):
        """Событие «база»: наименьший уровень выпадения выше нынешнего, на котором лучшая по энергощиту база рода сильнее
        нынешней, — лестницей рода: шлем — Чародейская тиара (T6), Тиара Камасы (T11), Фамильная тиара (T16); перчатки и
        сапоги — их ступень T6; в кампании место — зона маршрута впереди."""
        for slot, ilvl, base, where in (('helmet', 65, 'Sorcerous Tiara', 'с карт T6'),
                                        ('helmet', 72, 'Kamasan Tiara', 'с карт T11'),
                                        ('helmet', 75, 'Ancestral Tiara', 'с карт T16'),
                                        ('gloves', 65, 'Opulent Gloves', 'с карт T6'),
                                        ('boots', 65, 'Luxurious Slippers', 'с карт T6')):
            d, x = self.later(slot, ilvl)
            self.assertEqual(x, self.said(d, base, where), (slot, ilvl))
        d, x = self.later('helmet', 46)
        self.assertTrue(x.startswith('позже: %s — с зоны «' % self.ru(d.game.name('Jade Tiara'))), x)

    def test_a_nearer_orb_comes_first(self):
        """Событие «сфера» ближе базы: шлему на ур. 70–71 Совершенная сфера превращения (с 72-го, T8) — раньше Тиары
        Камасы (с 75-го); на ур. 45 — Большая (с 46-го) раньше Нефритовой тиары (с 50-го)."""
        for ilvl in (70, 71):
            d, x = self.later('helmet', ilvl)
            self.assertEqual(x, self.said(d, 'Perfect Orb of Transmutation', 'с карт T8'), ilvl)
        d, x = self.later('helmet', 45)
        self.assertTrue(x.startswith('позже: %s — ' % self.ru(d.game.name('Greater Orb of Transmutation'))), x)

    def test_equal_levels_name_the_base(self):
        """Равные уровни — строка о базе: падай Совершенная сфера превращения с 70-го — шлему на ур. 65 строка о
        Чародейской тиаре (тоже с 70-го); с 69-го — о сфере."""
        real = craftplan.drop_of
        for lv, name in ((70, 'Sorcerous Tiara'), (69, 'Perfect Orb of Transmutation')):
            with mock.patch.object(craftplan, 'drop_of',
                                   lambda cat, n, _lv=lv: _lv if n == 'Perfect Orb of Transmutation' else real(cat, n)):
                d, x = self.later('helmet', 65)
            self.assertEqual(x, self.said(d, name, 'с карт T%d' % craftdesk.tier_of(self.cat, lv)), lv)

    def test_the_edge_when_nothing_stronger_comes(self):
        """Край: впереди ни базы сильнее, ни сферы старше, а база — по защите из рода: «сильнее базы в игре нет» — шлему с
        ур. 80, доспеху (Мерзкое одеяние — старшее по энергощиту, Совершенная сфера уже падает) на ур. 72."""
        for slot, ilvl in (('helmet', 80), ('helmet', 84), ('body', 72)):
            _d, x = self.later(slot, ilvl)
            self.assertEqual(x, 'сильнее базы в игре нет', (slot, ilvl))

    def test_a_slot_not_chosen_by_defence_gets_only_the_orb(self):
        """База не по защите (скипетр, пояс, кольцо, амулет): события «база» нет — только «сфера», пока она впереди; края
        нет."""
        for slot in ('weapon', 'belt', 'ring', 'amulet'):
            d, x = self.later(slot, 65)
            self.assertEqual(x, self.said(d, 'Perfect Orb of Transmutation', 'с карт T8'), slot)
            self.assertIsNone(self.later(slot, 72)[1], slot)

    def test_a_base_named_by_the_plan_has_no_edge(self):
        """База названа планом (slot_base: named): ни события «база», ни края — шлему на ур. 65 строка о сфере, а не о
        Чародейской тиаре; на ур. 80 строки нет."""
        real = craftdesk.Desk.slot_base

        def named(d, slot, chain=()):
            sb = real(d, slot, chain)
            return dict(sb, named=True) if sb else sb
        got = []
        for ilvl in (65, 80):
            d = self.served()
            d.ilvl = ilvl
            with mock.patch.object(craftdesk.Desk, 'slot_base', named):
                x = d.craft_later('helmet')
            got.append(self.ru(x) if x is not None else None)
        self.assertEqual(got, [self.said(d, 'Perfect Orb of Transmutation', 'с карт T8'), None])

    def test_the_line_carries_it_also_while_counting(self):
        """Поле later — у строки и со знаком счёта (pending), и с числом; строки «позже» нет — поля нет (скипетру на ур. 72
        впереди нечего)."""
        _d, a, _b, pend, _c = self.line(None)                 # доспех: ответа модуля пути нет — знак счёта
        self.assertTrue(a['pending'])
        self.assertEqual((self.ru(a['later']), self.ru(pend['later'])), ('сильнее базы в игре нет',) * 2)
        first = {'act': 'transmute', 'tool': ['Orb of Transmutation'], 'lvl': 0, 'cheap': True}
        _d, a, _b, _p, _c = self.line({'p': 0.32, 'cheap': True, 'luck': 3.0, 'first': first})
        self.assertEqual((a['p'], self.ru(a['later'])), (0.32, 'сильнее базы в игре нет'))
        _d, a, _b, pend, _c = self.line(None, slot='weapon')
        self.assertTrue(a['pending'])
        self.assertNotIn('later', a)
        self.assertNotIn('later', pend)

    def test_the_slot_list_counts_it_with_the_gate(self):
        """Desk.slots считает серую строку вместе с craft_gate (у craft_json — вне замка): под замком знак счёта с ней —
        только память."""
        with mock.patch.object(craftdesk.Desk, 'room_of', lambda self_, s, k, it: (0, (0, 0))), \
                mock.patch.object(craftpath, 'known', lambda *a: None, create=True):
            d = self.served()
            d.slots()
            self.assertIn('body', d._craft_laters)
            self.assertTrue(set(d._craft_laters) <= {s for s, g in d._craft_gates.items() if g is not None})
            with mock.patch.object(craftdesk.Desk, 'slot_base', side_effect=AssertionError('счёт под замком')):
                self.assertEqual(self.ru(d.craft_pending('body')['later']), 'сильнее базы в игре нет')


class ClearlyBetterTest(unittest.TestCase):
    """Задание 44, А: «явно лучше» (craftcore.clear_of) — по строкам того же сравнения: выигрыш по всем строкам, кроме
    группы «если остальное равно», не меньше herostats.MIXED × потери; решивший порог автора — без счёта; стат «решают по
    порядку» — своей долей, как остальные."""

    def test_the_gain_must_cover_the_loss(self):
        clear_of = craftdesk.craftcore.clear_of
        # перчатки автора (заметка 05.12): энергощит «решает по порядку» +0,13, молния −0,43 — «лучше», но не явно
        gloves = {'verdict': 'better', 'lines': [{'id': 'es', 'cls': 'scarce', 'group': 'order', 'd': 0.13, 'decides': True},
                                                 {'id': 'res_lightning', 'cls': 'need', 'group': 'sum', 'd': -0.43}]}
        self.assertFalse(clear_of(gloves))
        # выигрыш 0,6 против потери 0,43 — не меньше 1,35 × потери (0,5805): явно
        self.assertTrue(clear_of(dict(gloves, lines=[dict(gloves['lines'][0], d=0.6), gloves['lines'][1]])))
        # строки «если остальное равно» в счёт не идут
        tie = {'id': 'life', 'cls': 'grow', 'group': 'tie', 'd': 5.0}
        self.assertFalse(clear_of(dict(gloves, lines=gloves['lines'] + [tie])))
        # решил порог автора — явно без счёта
        floor = {'verdict': 'better', 'lines': [{'id': 'spirit', 'cls': 'floor', 'delta': 1, 'decides': True, 'd': 0.05},
                                                {'id': 'res_fire', 'cls': 'need', 'group': 'sum', 'd': -0.9}]}
        self.assertTrue(clear_of(floor))
        # без потерь — явно
        self.assertTrue(clear_of({'verdict': 'better', 'lines': [{'id': 'es', 'cls': 'grow', 'group': 'sum', 'd': 0.2}]}))


class CheapPathTest(DeskCase):
    """Задание 24, часть А: дешёвый путь — синие сферы до броска (Desk.hold_word — одна мера у окна, «Верстака» и блока
    карточки слота). Учебный герой: надеты скипетр, шлем и нательный доспех."""

    TRY = 'сейчас хуже надетого · синими сферами и сущностью может стать лучше'

    def blue(self, d, base_en, rid):
        page = craftplan.page_of(self.cat, d.game.base(base_en))
        rec = next(m for m in page['normal'] if m['id'] == rid)
        return craftdesk.with_rec(self.cat, dict(d.white_of(base_en), rarity='magic'), rec, None, low=True), page, rec

    def test_a_roll_keeps_the_range_of_its_tier(self):
        """Порог по числу ставит число броска со своим диапазоном ступени («23(20-29)»): такую строку программа узнаёт —
        сущность на предмет встаёт. Строку с диапазоном (23-23) — нет: она ремесленная, и мерка «оставить» на ней ломалась
        (скорость передвижения 10% — «оставить», 11–13% — нет)."""
        d = self.desk()
        _it, page, rec = self.blue(d, 'Vile Robe', 'IncreasedLife2')
        lo, hi = rec['st'][0][1], rec['st'][0][2]
        self.assertLess(lo, hi)
        blue = dict(d.white_of('Vile Robe'), rarity='magic')
        it = craftdesk.with_rec(self.cat, blue, rec, None, low=True, val=lo + 1)
        self.assertEqual((it['mods'][-1]['values'], it['mods'][-1]['ranges']), ([[lo + 1.0]], [[[lo, hi]]]))
        self.assertFalse(craftplan.state(d.game, craftplan.copied_item(self.cat, it), page)['crafted'])
        old = craftdesk.with_rec(self.cat, blue, dict(rec, st=[[rec['st'][0][0], lo + 1, lo + 1]]), None, low=True)
        self.assertTrue(craftplan.state(d.game, craftplan.copied_item(self.cat, old), page)['crafted'])

    def test_a_white_robe_tries_the_blue_orbs(self):
        """Белая мантия: верного пути нет, а две синие сферы с шансом кладут дух — «Попробовать 6,2%»: одна следующая сфера
        (задание 25: Сфера превращения ступени, что выбрало правило; что бросать дальше, ответит следующая копия) и строка
        «если выпадет» грамматикой «Поиска»."""
        d = self.served()
        white = d.white_of('Vile Robe')
        h = d.hold_word('body', d.keys['body'], white)
        self.assertEqual((h['kind'], str(craftdesk.luck_words(h['p'])), h['white'], str(h['why'])), ('try', '6,2%', False, self.TRY))
        s = d.hold_step(white, h)
        self.assertEqual([PAIR.sub('', str(t['tool'])) for t in s['tools']], ['Сфера превращения'])
        self.assertEqual([(str(x['text']), str(x['odds'])) for x in s['lines']], [('дух от +30', '6,2%')])
        a = d.answer('body', d.keys['body'], white, 'worse')
        self.assertEqual((a['kind'], a['hold'], str(a['answer'])), ('next', 'try', 'Попробовать 6,2%'))

    def test_a_taken_side_names_the_line_that_cannot_appear(self):
        """Синий с одной строкой, чья нужная сторона занята: Сфера усиления положит только другую сторону — шанса нет,
        причина названа строкой белой базы с наибольшей долей на занятой стороне; занята другая сторона — «Попробовать»."""
        d = self.served()
        for slot, base_en, rid, why in (
                ('body', 'Vile Robe', 'IncreasedLife1', 'хуже надетого · префикс занят — дух здесь не появится'),
                ('weapon', 'Rattling Sceptre', 'ReducedLocalAttributeRequirements1',
                 'хуже надетого · суффикс занят — уровень умений приспешников здесь не появится')):
            it, _page, _rec = self.blue(d, base_en, rid)
            h = d.hold_word(slot, d.keys[slot], it)
            self.assertEqual((h['kind'], str(h['why'])), ('sell', why), rid)
        it, _page, _rec = self.blue(d, 'Vile Robe', 'FireResist1')
        h = d.hold_word('body', d.keys['body'], it)
        self.assertEqual((h['kind'], str(craftdesk.luck_words(h['p']))), ('try', '6,2%'))
        self.assertEqual([PAIR.sub('', str(t['tool'])) for t in d.hold_step(it, h)['tools']], ['Сфера усиления'])

    def test_the_needed_kind_named_like_the_line_there(self):
        """Задание 28, Г (снимок автора: синий фокус со «100% увеличение энергетического щита» — «префикс занят — энергетический
        щит здесь не появится»: игрок читает, что у предмета с энергощитом энергощит не появится). Имя нужного вида совпало с
        именем вида строки, что стоит на этой стороне, — этот вид не называется, остальные — называются (К1 ведущей);
        совпали все — причина «синими сферами лучше не станет»; имена разные — прежняя: синяя мантия с плоским энергощитом,
        нужен дух."""
        d = self.served()
        got = {'steps': [], 'weak': None}
        why = lambda need, have: str(d.cheap_why('body', d.keys['body'], None, got, {   # noqa: E731
            'p': 0.0, 'side': 'P', 'need': need, 'have': have, 'grade': {'low': False}}))
        self.assertEqual(why(['энергетический щит'], 'энергетический щит'), 'синими сферами лучше не станет')
        self.assertEqual(why(['дух', 'энергетический щит'], 'энергетический щит'), 'префикс занят — дух здесь не появится')
        self.assertEqual(why(['энергетический щит', 'дух'], 'энергетический щит'), 'префикс занят — дух здесь не появится')
        self.assertEqual(why(['дух'], 'энергетический щит'), 'префикс занят — дух здесь не появится')
        it, _page, _rec = self.blue(d, 'Vile Robe', 'LocalIncreasedEnergyShield1')
        h = d.hold_word('body', d.keys['body'], it)
        self.assertEqual((h['kind'], str(h['why']), str(h['cheap']['have'])),
                         ('sell', 'хуже надетого · префикс занят — дух здесь не появится', 'энергетический щит'))

    def test_a_kept_blue_starts_with_the_augment_step(self):
        """Задание 30 (заметка автора 04.12 на 115: синий пояс «ОСТАВИТЬ», шаг один — сущность; «почему он не предлагает сферу
        синюю показывая шанс … весь смысл … поймать нужное сопротивление, сверху сущность»): найденный синий с одной строкой,
        которому «оставить», — предмет в работе. Первым — шаг ядра Сферой усиления на свободную сторону (и ту, куда ляжет
        сущность), когда у него есть цель: средство и ступень ядра, исходы по одному стату; потом — сущность; шаги
        с номерами. Синяя мантия с духом: сущность — в суффикс, Сфера усиления — тоже в суффикс. Блок о крафте («Верстак»,
        карточка слота) — те же шаги. Цели нет — сферы нет, и строки «… свободен · хуже не станет» тоже."""
        d = res_first(self, 'body')
        key = d.keys['body']
        it, _page, _rec = self.blue(d, 'Vile Robe', 'IncreasedSpirit1')
        h = d.hold_word('body', key, it)
        self.assertEqual((h['kind'], [x['rec'].get('side') for x in h['got']['steps'] if x.get('act') == 'essence']), ('keep', ['S']))
        s = d.hold_step(it, h)
        self.assertEqual([(t.get('n'), PAIR.sub('', str(t['tool']))) for t in s['tools']],
                         [(1, 'Совершенная сфера усиления'), (2, 'Большая сущность изоляции')])
        lines = [(str(x['text']), str(x['odds']), x['mut']) for x in i18n.render(s['tools'][0]['lines'], 'ru')]
        self.assertEqual(lines[:4], [('поймать сопротивление огню от 36%', '12%', False), ('или сопротивление холоду от 36%', '12%', True),
                                     ('или сопротивление молнии от 36%', '12%', True), ('или сопротивление хаосу от 20%', '3,0%', True)])
        self.assertFalse([t for t, _o, _m in lines if t.startswith('проще')])       # задание 39: строки «проще» нет
        self.assertEqual((str(s['out']['text']), str(s['out']['odds'])), ('сопротивление огню +31–35%', 'наверняка'))
        # шаг — тот, что называет ядро предмету в работе: сторона, средство и ступень
        core_step = next(x for x in d.core.steps('body', key, it, d.core.bar('body', key, it)['item'], True) if x['act'] == 'augment')
        self.assertEqual((core_step['side'], str(d.step_row(core_step)['tool'])), ('S', str(s['tools'][0]['tool'])))
        # блок о крафте — те же шаги: «дальше» — сфера и её исходы, «потом» — сущность и что она даёт
        a = d.answer('body', key, it, 'worse')
        rows = [(str(r['label']), PAIR.sub('', str(r['text'])), str(r.get('odds') or '')) for r in i18n.render(a['rows'], 'ru')]
        # задание 39: под «дальше» — четыре исхода сферы, строки «проще» нет
        self.assertEqual([r[0] for r in rows], ['зачем', 'дальше', '', '', '', '', 'потом'])
        self.assertFalse([r for r in rows if r[1].startswith('проще')])
        self.assertEqual((rows[1][1], rows[2]), ('Совершенная сфера усиления', ('', 'поймать сопротивление огню от 36%', '12%')))
        self.assertEqual(rows[-1], ('потом', 'Большая сущность изоляции → сопротивление огню +31–35%', 'наверняка'))
        # цели у Сферы усиления нет — шаг один, без номера и без строки «… свободен · хуже не станет» (память шага — общая
        # для состояний с той же подписью: до подмены ядра и после — чистая)
        craftdesk._KEEP_FIRST.clear()
        try:
            d2 = self.served()
            d2.core.steps = lambda *a, **k: []
            s2 = d2.hold_step(it, d2.hold_word('body', key, it))
        finally:
            craftdesk._KEEP_FIRST.clear()
        self.assertEqual([(t.get('n'), t.get('note'), PAIR.sub('', str(t['tool']))) for t in s2['tools']],
                         [(None, None, 'Большая сущность изоляции')])

    def test_the_answer_does_not_fall_as_a_line_grows(self):
        """Задание 24 (поправка к части В): у строки по возрастанию ступеней и бросков ответ сравнения не ухудшается — на
        базах «Поиска» учебного героя: каждый вид строки обеих сторон синим предметом, свойство с одним числом — каждым
        броском игры, гибрид — каждой ступенью (на этом стоят пороги «Поиска», что ищутся делением пополам)."""
        d = self.served()
        rank = {'worse': 0, 'same': 1, 'better': 2}
        for slot, base_en in (('weapon', 'Rattling Sceptre'), ('helmet', 'Sorcerous Tiara'), ('body', 'Vile Robe')):
            key = d.keys[slot]
            worn = d.worn[key]['item']
            page = craftplan.page_of(self.cat, d.game.base(base_en))
            blue = dict(d.white_of(base_en), rarity='magic')
            for side in 'PS':
                groups = {}
                for m in craftplan.pool(page, d.ilvl, side, frozenset(), 0):
                    groups.setdefault((tuple(m.get('fams') or ()), tuple(x[0] for x in m.get('st') or ())), []).append(m)
                for g in groups.values():
                    g.sort(key=lambda m: (m.get('lvl') or 0, ((m.get('st') or [[None, 0]])[0][1] or 0)))
                    one = all(len(m.get('st') or ()) == 1 and all(isinstance(x, (int, float)) for x in m['st'][0][1:3]) for m in g)
                    items = ([craftdesk.with_rec(self.cat, blue, m, None, low=True, val=v)
                              for m in g for v in range(int(m['st'][0][1]), int(m['st'][0][2]) + 1)] if one
                             else [craftdesk.with_rec(self.cat, blue, m, None, low=True) for m in g])
                    ranks = [rank[d.core.versus(slot, key, it, worn)] for it in items if it is not None]
                    self.assertEqual(ranks, sorted(ranks), (slot, g[0]['id']))

    def test_a_white_keeps_only_for_sure(self):
        """«Оставить» белого — только когда строка Сферы превращения при любом броске оставляет верный путь (шанс 100%);
        иначе «Попробовать N%» с шагами его верного пути (пункт 5 ответа ведущей)."""
        d = self.served()
        key = d.keys['body']
        it, _page, _rec = self.blue(d, 'Vile Robe', 'IncreasedSpirit1')
        steps = [{'act': 'transmute', 'sure': True}] + [s for s in d.keep_word('body', key, it)['steps'] if s.get('act') == 'essence']
        white = d.white_of('Vile Robe')
        d.keep_word = lambda slot, key, item: {'keep': True, 'after': item, 'steps': steps, 'weak': None}
        d.transmute_odds = lambda slot, key, item, page, ilvl: 0.92
        h = d.hold_word('body', key, white)
        self.assertEqual((h['kind'], h['white'], str(craftdesk.luck_words(h['p']))), ('try', True, '92%'))
        self.assertEqual(len(d.hold_step(white, h)['tools']), 2)
        d.transmute_odds = lambda slot, key, item, page, ilvl: 1.0
        self.assertEqual(d.hold_word('body', key, white)['kind'], 'keep')

    def test_the_count_starts_from_the_item_in_hand(self):
        """Поправка К1 ведущей: счёт дешёвого пути — по предмету в руках, а не по нижним числам базы (нижние числа —
        правда «Поиска» о любом будущем предмете базы). Надето жёлтое кольцо с сапфиром (холод 25%, огонь и молния). Белое
        кольцо с рубином +20 / +25 / +30% огня — свой шанс и свои пороги «если выпадет»; синий со строкой здоровья — шанс
        своего числа огня; память — по подписи предмета с числами; нужная строка занятой стороны — от того же предмета без
        его строки (bare_of: собственное свойство — его число)."""
        c = self.cat
        self.wear(ring_text('Кольцо с сапфиром', '+25(20-30)% к сопротивлению холоду', 'Редкий',
                            [mod_text(c, 'FireResist4'), mod_text(c, 'LightningResist3')], 'Проба'), 'ring')
        craftdesk._CHEAP.clear()
        desk = self.served()
        key = desk.keys['ring']

        def item(own, rarity='Обычный', mods=(), name=None):
            it = itemcopy.parse(ring_text('Кольцо с рубином', '+%d(20-30)%% к сопротивлению огню' % own, rarity, mods, name))
            itemcopy.identify(c, it)
            return it

        def by_grade(h):
            return [str(craftdesk.luck_words(p)) for _n, _lv, p in h['cheap']['grade']['grades']]

        got = []
        for own in (20, 25):
            it = item(own)
            d = desk.for_found('ring', key, it)
            h = d.hold_word('ring', key, it)
            got.append((h['kind'], by_grade(h), PAIR.sub('', str(d.hold_step(it, h)['tools'][0]['tool'])), words(h['why'])))
        # обычной ступенью — шанс своего числа огня (23 / 33%, пороги свойств — ниже); правило ступени (задание 25): рубинам +20 и
        # +25 — Большую, она сокращает попытки больше чем на одну и на четверть, рубину +30 (ниже) — уже меньше чем на одну; чем
        # меньше огня, тем кольцо сейчас хуже
        tail = ' · синими сферами и сущностью может стать лучше на 5% и больше'
        self.assertEqual(got, [('try', ['23%', '44%', '41%'], 'Большая сфера превращения', 'сейчас хуже на 6%' + tail),
                               ('try', ['33%', '54%', '49%'], 'Большая сфера превращения', 'сейчас хуже на 5%' + tail)])
        # рубин +30: и на нём «ПОПРОБОВАТЬ» дешёвым путём (синие сферы и сущность), не верным путём белого; места не решают
        h = d.hold_word('ring', key, item(30))
        self.assertEqual((h['kind'], h['white'], h['got']['room'], h['cheap']['tools']),
                         ('try', False, None, ['Orb of Transmutation']))
        plain = [[str(x['text']) for x in d.odds_lines('ring', craftplan.page_of(c, d.game.base('Ruby Ring')),
                                                       d.start_odds('ring', key, d.worn[key]['item'], item(own),
                                                                    craftplan.page_of(c, d.game.base('Ruby Ring')), 72))[0]
                  if x['kind'] == 'cond'][:1] for own in (20, 25)]
        self.assertEqual(plain, [['здоровье от +44'], ['здоровье от +32']])
        # синий с одной строкой (мана в префиксе) — шанс своего числа огня, не нижнего; средство — Сфера усиления
        mana = [mod_text(c, 'IncreasedMana3')]
        blue = [d.hold_word('ring', key, item(own, 'Волшебный', mana, 'Кольцо с рубином маны')) for own in (20, 25)]
        self.assertEqual([(h['kind'], by_grade(h)[0], h['cheap']['tools']) for h in blue],
                         [('try', '15%', ['Greater Orb of Augmentation']), ('try', '23%', ['Greater Orb of Augmentation'])])
        # память — по подписи предмета с числами: та же копия на новом Desk — из памяти (все три ступени), другое число —
        # счёт заново (все три)
        n0 = dict(craftdesk._CHEAP_N)
        d2 = self.served().for_found('ring', key, item(25))
        d2.hold_word('ring', key, item(25))
        d2.hold_word('ring', key, item(22))
        self.assertEqual((craftdesk._CHEAP_N['hit'] - n0['hit'], craftdesk._CHEAP_N['miss'] - n0['miss']), (3, 3))
        # занятая сторона: нужная строка — от того же предмета без его строки, с его собственным числом (на надетом столько
        # здоровья, что одним префиксом его не обогнать)
        self.wear(ring_text('Кольцо с сапфиром', '+25(20-30)% к сопротивлению холоду', 'Редкий',
                            [mod_text(c, 'IncreasedLife9'), mod_text(c, 'FireResist4'), mod_text(c, 'LightningResist3')], 'Проба'), 'ring')
        it = item(30, 'Волшебный', [mod_text(c, 'LightningResist2')], 'Кольцо с рубином кита')
        d = self.served().for_found('ring', key, it)
        h = d.hold_word('ring', key, it)
        self.assertEqual((h['kind'], str(h['why'])),
                         ('sell', 'хуже на 12% · суффикс занят — сопротивление всем стихиям или сила здесь не появится'))
        bare = d.bare_of(it)
        self.assertEqual((bare['rarity'], [m['lines'] for m in bare['mods'] if m.get('kind') == 'explicit']), ('normal', []))
        self.assertIn('30', ' '.join(ln for m in bare['mods'] for ln in m['lines']))

    def test_a_tool_that_does_not_fall_yet(self):
        """Правило автора 30.12.2026: лежать остаётся только то, что чего-то ждёт. Синее кольцо с рубином Большая сфера усиления сделает заметно лучше
        надетого с шансом от 20%, обычная — нет, а Большая герою ещё не падает: «ПОЗЖЕ», и причина начинается с неё. Дальше десяти уровней зон не
        смотрят: к тому времени и надетое другое. Падает — это уже шаг, а не ожидание; предмету без свободных мест ждать нечего."""
        c = self.cat
        late = [n for n in c['craft']['drops'] if n.startswith(('Greater Orb of', 'Perfect Orb of'))]
        self.wear(ring_text('Кольцо с сапфиром', '+25(20-30)% к сопротивлению холоду', 'Редкий',
                            [mod_text(c, 'FireResist4'), mod_text(c, 'LightningResist3')], 'Проба'), 'ring')
        now, seen = self.served().ilvl, {}

        def item(*mods):
            it = itemcopy.parse(ring_text('Кольцо с рубином', '+20(20-30)% к сопротивлению огню', 'Волшебный', [mod_text(c, m) for m in mods], 'Кольцо с рубином маны'))
            itemcopy.identify(c, it)
            return it
        some, full = item('IncreasedMana1'), item('IncreasedMana1', 'Dexterity1')
        with mock.patch.object(craftdesk.Desk, 'path_rung', lambda *_a: None):
            for ahead, it in ((5, some), (10, some), (11, some), (0, some), (5, full)):          # +10: к тем зонам проще взять белую базу
                with mock.patch.dict(self.app.catalog['craft']['drops'], {n: now + ahead for n in late}):
                    forget()
                    desk = self.served()
                    desk._ahead = None          # таблицу выпадения подменили: уровни впереди и счёт на них — заново
                    desk._elder.clear()
                    h = desk.for_found('ring', desk.keys['ring'], it).hold_word('ring', desk.keys['ring'], it)
                    seen[ahead, it is full] = (h['kind'], (h.get('awaits') or {}).get('drop'), words(h['why']))
                    self.assertEqual((now + ahead) in desk.tools_ahead(), 0 < ahead <= craftdesk.TOOLS_AHEAD, ahead)
        self.assertEqual({k: v[:2] for k, v in seen.items()}, {
            (5, False): ('keep', now + 5), (10, False): ('sell', None), (11, False): ('sell', None), (0, False): ('try', None), (5, True): ('sell', None)}, seen)
        self.assertRegex(seen[5, False][2], r'^ждёт: Большая сфера усиления \(Greater Orb of Augmentation\), падает с .+ · синими сферами ')
        self.assertNotIn('ждёт', seen[11, False][2] + seen[0, False][2])

    def test_free_slots_are_worth_what_they_bring(self):
        """Задание 26 (слова автора: «по сути они равны, но у этого предмета с обоих сторон есть свободные слоты и он лучше желтого»). По
        правилу автора 30.12.2026 места сами слова не дают: они стоят того, что на них ляжет, — это и есть шанс пути. Надет жёлтый
        сапфир: холод 25%, суффиксы огонь, молния и редкость (суффиксов больше нет; префиксам нужного не лечь). Жёлтый с теми же
        свойствами без редкости по итогу героя такой же: слово ждёт счёта пути, потом — «ПОПРОБОВАТЬ» от 20% и заметно выше белой базы
        места, иначе — «ПРОДАТЬ». Сам Desk, без итога героя, судит по-прежнему: равные решают свободные места, первым шагом — кость."""
        c = self.cat
        sapphire = lambda *mods, name='Проба': ring_text('Кольцо с сапфиром', '+25(20-30)% к сопротивлению холоду',   # noqa: E731
                                                         'Редкий', [mod_text(c, m) for m in mods], name)
        self.wear(sapphire('FireResist4', 'LightningResist3', 'ItemFoundRarityIncrease1'), 'ring')
        craftdesk._CHEAP.clear()

        def window(white=None, own=None):
            def known(core, slot, key, item, bar):
                p = white if item['rarity'] == 'normal' else own
                return None if p is None else {'p': p, 'cheap': False, 'luck': 1.0, 'first': {'act': 'transmute', 'tool': ['Orb of Transmutation'],
                                                                                              'lvl': 0, 'cheap': True}}
            with mock.patch.object(craftpath, 'known', known):
                self.assertTrue(self.app.take_copy(sapphire('FireResist4', 'LightningResist3', name='Проба два'), ts=300.0))
                with self.app.cond:
                    cp = self.app.view('ru')['copy']
            row, a = next(r for r in cp['rows'] if r['slot'] == 'ring'), cp['answer']
            self.assertEqual(row['verdict'], 'same')
            return a and (a['kind'], words(a['why']))
        self.assertIsNone(window())                             # путь ещё считается
        self.assertEqual(window(0.0, 0.19), ('sell', 'почти так же'))
        self.assertEqual(window(0.0, 0.3), ('try', 'сейчас почти так же · полным крафтом может стать лучше на 5% и больше'))
        self.assertEqual(window(0.3, 0.44), ('sell', 'почти так же · проще взять белую базу: Кольцо с сапфиром (Sapphire Ring), 30%'))
        self.assertEqual(window(0.3, 0.45), ('try', 'сейчас почти так же · полным крафтом может стать лучше на 5% и больше'))
        d = self.served()
        key = d.keys['ring']
        h = d.hold_word('ring', key, self.app.copied)
        self.assertEqual((h['kind'], words(h['why']), str(h['by'])), ('keep', 'сейчас почти так же', 'решают свободные места: 0 → 1'))
        # задание 40: жёлтому, оставленному по местам, — первый шаг предмета в работе на свободное место: шаг ядра (in_work,
        # выбор — Core.pick), здесь кость на суффикс со своими исходами
        bar = d.core.bar('ring', key, self.app.copied)['item']
        want = d.core.pick([s for s in d.core.steps('ring', key, self.app.copied, bar, True) if s['act'] in ('bone', 'exalt')], 'rare')
        self.assertEqual((want['act'], want['side']), ('bone', 'S'))
        self.assertEqual([(s['act'], s['side']) for s, _y in d.answer_steps('ring', key, self.app.copied, h)], [('bone', 'S')])

    def test_the_orb_grade_follows_the_rule(self):
        """Задание 25, правило ступени синей сферы (раздел 2 брифа) на числах раздела 5: от младшей вверх — ступень выше,
        только если сокращает попытки на удачу не меньше чем на одну (GRADE_SAVES) и на четверть (GRADE_CUT); дорогой
        (старшей из падающих) ещё нужен шанс от 20% (DEAR_FLOOR); дешёвых нет — шанс дорогой ниже порога: «ПРОДАТЬ» с шансом
        в причине; ступень с порогом выше уровня предмета не считается."""
        d = self.served()
        key = d.keys['body']
        worn = d.worn[key]['item']
        page = craftplan.page_of(self.cat, d.game.base('Vile Robe'))
        white = d.white_of('Vile Robe')
        T = [('Orb of Transmutation', 0), ('Greater Orb of Transmutation', 44), ('Perfect Orb of Transmutation', 70)]

        def pick(ps, drops=3, ilvl=72):
            d.core.catch_pairs = lambda: [(t, ('aug', t[1])) for t in T[:drops]]
            d.start_odds = lambda slot, key, worn, start, page, ilvl, side=None, taken=frozenset(), lvl=0: {
                'white': False, 'total': ps[{0: 0, 44: 1, 70: 2}[lvl]]}
            g = d.grade_odds('body', key, worn, white, page, ilvl)
            return g['tool'].split()[0], g['low']

        self.assertEqual([pick(ps, len(ps)) for ps in (
            (0.216, 0.322), (0.119, 0.125), (0.028, 0.048), (0.015, 0.016), (0.008, 0.017), (0.253, 0.322), (0.120, 0.314),
            (0.240, 0.404), (0.100, 0.071), (0.082,), (0.307,), (0.024, 0.062, 0.167), (0.299, 0.385, 0.351),
            (0.307, 0.381, 0.271))],
            [('Greater', False), ('Orb', False), ('Orb', False), ('Orb', False), ('Orb', False), ('Orb', False), ('Greater', False),
             ('Greater', False), ('Orb', False), ('Orb', True), ('Orb', False), ('Greater', False), ('Orb', False), ('Orb', False)])
        # Совершенная не считается у предмета ниже 70-го уровня — Большая остаётся дешёвой: без порога автора
        self.assertEqual(pick((0.024, 0.062, 0.300), 3, ilvl=65), ('Greater', False))
        # ступень выше, чем следующая, сверяется с выбранной: Большая не сокращает попыток, Совершенная — да
        self.assertEqual(pick((0.100, 0.105, 0.300)), ('Perfect', False))
        # дешёвых нет, шанс ниже порога — «ПРОДАТЬ», шанс в причине
        d.core.catch_pairs = lambda: [(T[0], ('aug', 0))]
        d.start_odds = lambda slot, key, worn, start, page, ilvl, side=None, taken=frozenset(), lvl=0: {
            'white': False, 'total': 0.082, 'singles': [], 'ladders': [], 'q': {}, 'cells': {}}
        h = d.hold_word('body', key, white)
        self.assertEqual((h['kind'], str(h['why'])), ('sell', 'хуже надетого · шанс синими сферами 8,2%'))

    def test_the_white_count_is_kept_between_states(self):
        """Шанс дешёвого пути помнится между состояниями (строка лога его не меняет) — по подписи предмета с числами
        (поправка К1): тот же слот, предмет, уровень набора и то, от чего зависит ответ, — второй Desk берёт посчитанное;
        надет другой предмет — считает заново."""
        craftdesk._CHEAP.clear()
        d1 = self.served()
        key = d1.keys['body']
        worn = d1.worn[key]['item']
        page = craftplan.page_of(self.cat, d1.game.base('Vile Robe'))
        n0 = dict(craftdesk._CHEAP_N)
        r1 = d1.start_odds('body', key, worn, d1.white_of('Vile Robe', 72), page, 72)
        d2 = self.served()
        r2 = d2.start_odds('body', key, d2.worn[key]['item'], dict(d2.white_of('Vile Robe', 72)), page, 72)
        self.assertIs(r1, r2)
        self.assertEqual((craftdesk._CHEAP_N['miss'] - n0['miss'], craftdesk._CHEAP_N['hit'] - n0['hit']), (1, 1))
        self.wear(item_text('Нательные доспехи', 'Редкий', 'Сумрачная броня', 'Ратное облачение', props=['Броня: 150',
                            'Энергетический щит: 50'], mods=[mod_text(self.cat, 'IncreasedSpirit2', 36)]))
        d3 = self.served()
        self.assertNotEqual(d3.memo_sig(), d1.memo_sig())


def LIFE_BELT(cat):
    """Пояс со здоровьем: запас героя больше, и малая разница щита остаётся малой."""
    return item_text('Пояса', 'Редкий', 'Проба', 'Кожаный пояс', mods=[mod_text(cat, 'IncreasedLife8')])


class CountedWordTest(DeskCase):
    """Правило автора 30.12.2026 («Да, исправлять») о найденной вещи, что не лучше надетой: «ПОПРОБОВАТЬ» — шанс от 20%, у синей и жёлтой ещё
    и в полтора раза выше, чем у пустой белой базы места; причина — словом и числом. Надето жёлтое кольцо с сапфиром (холод 25%, огонь и
    молния); шансы подменены, вещи меряет само окно."""

    def setUp(self):
        super().setUp()
        self.wear(ring_text('Кольцо с сапфиром', '+25(20-30)% к сопротивлению холоду', 'Редкий',
                            [mod_text(self.cat, 'FireResist4'), mod_text(self.cat, 'LightningResist3')], 'Проба'), 'ring')
        craftdesk._CHEAP.clear()
        self.d = self.served()
        self.key = self.d.keys['ring']

    def ruby(self, own, *mods):
        it = itemcopy.parse(ring_text('Кольцо с рубином', '+%d(20-30)%% к сопротивлению огню' % own, 'Волшебный' if mods else 'Обычный',
                                      [mod_text(self.cat, m) for m in mods], 'Кольцо с рубином кита' if mods else None))
        itemcopy.identify(self.cat, it)
        return it

    def word(self, item, orbs=(0.0, 0.0), paths=(0.0, 0.0), sure=(), surely=()):
        """Слово окна о вещи: orbs — шанс синих сфер, paths — всего крафта (None — ещё считается), у каждого — (белой базы места, самой вещи);
        sure — у кого из них («white», «own») есть верный шаг, surely — чей шанс, которого ещё нет, наверняка больше порога."""
        mine = lambda it: it['rarity'] == item['rarity']        # noqa: E731

        def known(core, slot, key, it, bar):
            p = paths[mine(it)]
            return None if p is None else {'p': p, 'cheap': True, 'luck': 2.0, 'first': {'act': 'transmute', 'tool': ['Orb of Transmutation'],
                                                                                         'lvl': 0, 'cheap': True}}

        def plain(self_, slot, key, it, light=False):
            p, kept = orbs[mine(it)], ('own' if mine(it) else 'white') in sure
            got = {'keep': kept, 'after': it if kept else None, 'weak': None, 'steps': [], 'room': None}
            return {'kind': 'keep' if kept else 'try' if p else 'sell', 'why': self_.rise_sure(slot, key) if kept else self_.rise('cheap', slot) if p else None,
                    'p': p or None, 'cheap': None, 'white': False, 'by': None, 'slot': slot, 'key': key, 'got': got}
        f = self.d.for_found('ring', self.key, item)

        def early(core, slot, key, it, bar, over):
            told = ('own' if mine(it) else 'white') in surely and paths[mine(it)] is None
            return {'p': None, 'first': {'act': 'transmute', 'tool': ['Orb of Transmutation'], 'lvl': 0, 'cheap': True}, 'luck': 2.0} if told else None
        with mock.patch.object(craftpath, 'known', known), mock.patch.object(craftpath, 'early', early), \
                mock.patch.object(craftdesk.Desk, 'room_of', lambda *_a: (0, (0, 0))), mock.patch.object(craftdesk.Desk, 'dear', lambda *_a: None), \
                mock.patch.object(craftdesk.Desk, 'plain_word', plain), \
                mock.patch.object(craftdesk.Desk, 'keep_word', lambda self_, slot, key, it, *_a: plain(self_, slot, key, it)['got']):
            self.d._whites.clear()
            craftdesk._BEST.clear()
            self.d.path_due.clear()
            h = f.hold_word('ring', self.key, item)
        return h['kind'], words(h['why']), bool(h.get('wait'))

    def test_a_white_base_wants_twenty_percent(self):
        """Белую базу с самой собой не сравнивают: порог один — и у синих сфер, и у всего крафта."""
        it, now = self.ruby(20), 'хуже на 6%'
        self.assertEqual(self.word(it, (0, 0.19)), ('sell', now + ' · шанс синими сферами 19%', False))
        self.assertEqual(self.word(it, (0, 0.2)), ('try', 'сейчас %s · синими сферами и сущностью может стать лучше на 5%% и больше' % now, False))
        self.assertEqual(self.word(it, paths=(0, 0.19)), ('sell', now, False))
        self.assertEqual(self.word(it, paths=(0, 0.2)), ('try', 'сейчас %s · полным крафтом может стать лучше на 5%% и больше' % now, False))
        self.assertEqual(self.word(it, (0, 0.1), (0, 0.2)), ('try', 'сейчас %s · полным крафтом может стать лучше на 5%% и больше' % now, False))
        self.assertEqual(self.word(it, paths=(0, None)), ('sell', now, True))         # ещё считается

    def test_a_blue_one_must_beat_the_white_base(self):
        """Синяя вещь с шансом 44% при 30% у белой базы — «ПРОДАТЬ»: белая проще; с 45%, в полтора раза, — «ПОПРОБОВАТЬ»."""
        it, now = self.ruby(20, 'IncreasedLife3'), 'хуже на 3%'
        easier = ('sell', now + ' · проще взять белую базу: Кольцо с сапфиром (Sapphire Ring), 30%', False)
        for n, how in ((0, 'синими сферами и сущностью'), (1, 'полным крафтом')):
            ask = lambda white, own, n=n: self.word(it, *([(white, own)] if n == 0 else [(0, 0), (white, own)]))      # noqa: E731
            self.assertEqual(ask(0.3, 0.44), easier, how)
            self.assertEqual(ask(0.3, 0.45), ('try', 'сейчас %s · %s может стать лучше на 5%% и больше' % (now, how), False), how)
            self.assertEqual(ask(0.1, 0.2)[0], 'try', how)                  # белая сама ниже порога: порог — 20%
        self.assertEqual(self.word(it, (0.3, 0.0), (0.0, 0.44)), easier)    # у белой шанс — больший из двух
        self.assertEqual(self.word(it, (0.1, 0.19)), ('sell', now + ' · шанс синими сферами 19%', False))

    def test_a_path_that_surely_falls_short_is_not_waited_for(self):
        """Числа ещё нет, но шанс уже наверняка ниже порога (craftpath.low): слово — сразу, без нового задания. Наверняка мал путь белой базы — порог
        вещи прежний, и белую тоже не ждут."""
        it = self.ruby(20, 'IncreasedLife3')
        for poor, paths, want in (('magic', (None, None), ('sell', 'хуже на 3%', False)),
                                  ('normal', (None, 0.3), ('try', 'сейчас хуже на 3% · полным крафтом может стать лучше на 5% и больше', False))):
            with mock.patch.object(craftpath, 'low', lambda _c, _s, _k, x, _b, _o, poor=poor: x['rarity'] == poor):
                self.assertEqual((self.word(it, paths=paths), self.d.path_due), (want, {}), poor)

    def test_the_white_base_is_asked_one_question(self):
        """Шанс вещи порог прошёл, а путь белой базы ещё не посчитан: слово ждёт, задание — о белой, под подписью вещи, и спрашивает оно одно: больше
        ли её шанс того, рядом с которым вещи её шанса хватает. Больше наверняка — «проще взять белую», без числа; вещь порога не прошла —
        спрашивать нечего."""
        it = self.ruby(20, 'IncreasedLife3')
        sig = craftdesk.craftcore.sig(it)
        for p, over in ((0.5, 0.335), (0.2, 0.135), (0.24, 0.165)):
            self.assertEqual(self.word(it, paths=(None, p))[2], True)
            ((slot, key, s), job), = self.d.path_due.items()
            self.assertEqual((slot, key, s, job['item']['rarity'], job['key']), ('ring', (self.key, 'white'), sig, 'normal', self.key))
            self.assertAlmostEqual(job['over'], over, places=6)
        self.assertEqual((self.word(it, paths=(None, 0.19)), self.d.path_due), (('sell', 'хуже на 3%', False), {}))
        self.assertEqual((self.word(it, paths=(None, 0.5), surely=('white',)), self.d.path_due),
                         (('sell', 'хуже на 3% · проще взять белую базу: Кольцо с сапфиром (Sapphire Ring)', False), {}))

    def test_the_number_of_the_item_goes_before_the_white_base(self):
        """Вещь порог наверняка прошла, а числа её шанса ещё нет: белая база ниже 13% слову не мешает — оно уже есть; о прочей сперва нужно число
        самой вещи — слово ждёт, и задание одно."""
        it = self.ruby(20, 'IncreasedLife3')
        for white, want in ((0.1, ('try', 'сейчас хуже на 3% · полным крафтом может стать лучше на 5% и больше', True)), (0.3, ('sell', 'хуже на 3%', True)),
                            (None, ('sell', 'хуже на 3%', True))):
            self.assertEqual(self.word(it, paths=(white, None), surely=('own',)), want, white)
            ((_slot, key, _sig), job), = self.d.path_due.items()
            self.assertEqual((key, job['item']['rarity'], job['over']), (self.key, 'magic', None), white)

    def test_what_is_enough_beside_a_white_base(self):
        """Порог о белой базе и порог вещи — одно правило с двух сторон, в числах, что видит игрок."""
        d = craftdesk.Desk
        for a in range(80, 401):
            for b in range(0, 401, 3):
                p, white = a / 400, b / 400
                if abs(white * 100 % 1 - 0.5) > 1e-6:       # ровно половина процента — дело округления
                    self.assertEqual(white <= d.enough(p), p >= d.least(white) - craftdesk.EPS, (p, white))

    def test_a_sure_step_is_kept(self):
        """Верный шаг — «ОСТАВИТЬ»; белая база, чей верный шаг даёт больше, — «проще взять белую». Верный шаг самой вещи не продаётся ради белой,
        которая после своего слабее."""
        blue = self.ruby(20, 'IncreasedLife3')
        kept = ('keep', 'сейчас хуже на 3% · с сущностью — лучше', False)
        self.assertEqual(self.word(blue, sure=('own',)), kept)
        # насколько лучше надетого — числом; в счёте пути, где причина не нужна, — без сравнения
        f, after = self.d.for_found('ring', self.key, blue), self.ruby(20, 'IncreasedLife8')
        with mock.patch.object(craftdesk.craftcore.Core, 'sure', lambda core, slot, key, x: (after if x is blue else None, [])):
            self.assertEqual([words(f.rise_sure('ring', self.key, x)) for x in (blue, None)], ['с сущностью — лучше на 3%', 'с сущностью — лучше'])
        real = craftdesk.craftcore.Core.versus
        for better, want in ((False, kept), (True, ('sell', 'хуже на 3% · проще взять белую базу: Кольцо с сапфиром (Sapphire Ring), наверняка', False))):
            # вещь после шага против белой после её шага: ответ задан, прочие сравнения — настоящие
            def versus(core, slot, key, a, b, better=better, **k):
                if (a or {}).get('rarity') == 'magic' and (b or {}).get('rarity') != 'rare' and b is not None:
                    return 'worse' if better else 'better'
                return real(core, slot, key, a, b, **k)
            with mock.patch.object(craftdesk.craftcore.Core, 'versus', versus), \
                    mock.patch.object(craftdesk.craftcore.Core, 'sure', lambda core, slot, key, x: (None, [])):
                self.assertEqual(self.word(blue, sure=('own', 'white')), want)

    def test_a_step_that_cannot_be_worn_is_no_improvement(self):
        """После верного шага вещь лучше, но с ней перестанет работать другое: «НАДЕТЬ» окно о ней не скажет, и «УЛУЧШИТЬ» не обещает — шага нет, а причина
        начинается с того, чего вещь ждёт. Прибавку меньше 3% не ждут: «не нужно». Мешать нечему — шаг остаётся."""
        blue, stops = self.ruby(20, 'IncreasedLife3'), ['перестанет работать «Молот»']
        f = self.d.for_found('ring', self.key, blue)
        for after, lacking, want in (
                ('IncreasedLife8', None, ('keep', None, 'сейчас хуже на 3% · с сущностью — лучше на 3%')),
                ('IncreasedLife8', {'level': None, 'lacks': ['12 силы'], 'stops': stops}, ('keep', True, 'ждёт 12 силы на другой вещи: с сущностью — лучше на 3%, но перестанет работать «Молот»')),
                ('IncreasedLife8', {'level': 84, 'lacks': [], 'stops': []}, ('keep', True, 'с 84 уровня героя: с сущностью — лучше на 3%')),
                ('IncreasedLife7', {'level': None, 'lacks': ['12 силы'], 'stops': stops}, ('sell', True, 'с сущностью — почти так же: +2%, но перестанет работать «Молот»'))):
            after, asked = self.ruby(20, after), []
            got = {'keep': True, 'after': after, 'weak': None, 'steps': [{'act': 'essence', 'tool': ['Essence']}], 'room': None}
            plain = {'kind': 'keep', 'why': 'с сущностью — лучше на 3%', 'p': None, 'cheap': None, 'white': False, 'by': None, 'slot': 'ring', 'key': self.key, 'got': got}
            with mock.patch.object(f, 'fits', lambda *a, lacking=lacking, asked=asked: asked.append(a) or lacking), \
                    mock.patch.object(craftdesk.Desk, 'white_word', lambda *_a, **_k: (None, None, None)), \
                    mock.patch.object(craftdesk.craftcore.Core, 'sure', lambda core, slot, key, x, after=after: (after if x is blue else None, [])):
                h = f.hold_word('ring', self.key, blue, dict(plain))
                self.assertEqual((h['kind'], h.get('awaits'), words(h['why'])), want)
                self.assertEqual([(a[0], a[1], a[2] is after) for a in asked], [('ring', self.key, True)])
                rows = f.answer('ring', self.key, blue, 'worse')
            self.assertIsNotNone(rows)

    def test_what_waits_names_its_essence(self):
        """«ПОЗЖЕ · ждёт 12 силы на другой вещи: с сущностью — лучше на 5%»: сущность названа, строки о герое — после неё, как у «УЛУЧШИТЬ». Ждёт сам
        шаг (средство ещё не падает) — его нет, и строки обычные."""
        got = {'steps': [{'act': 'essence'}], 'after': {'mods': []}, 'room': {'was': 1, 'now': 2, 'sides': ('P',)}}
        step, lines = {'tools': [{'tool': 'Сущность', 'icons': []}], 'out': None, 'lines': []}, [{'id': 'life', 'delta': 1}]
        for awaits, want in ((True, (True, lines)), ({'name': 'Сущность', 'drop': 70}, (False, None))):
            d = types.SimpleNamespace(hold_step=lambda *_a: dict(step), hold_word=lambda *_a, awaits=awaits, **_k: {
                'kind': 'keep', 'awaits': awaits, 'why': 'ждёт', 'by': None, 'got': got})
            ans = {'offs': [], 'kind': None}
            with mock.patch.object(herostats, 'compare', lambda *_a, **_k: {'lines': lines, 'by': None}), mock.patch.object(itemcopy, 'short', lambda _i: False):
                self.app._hold_answer(ans, {'slot': 'ring', 'row': 'ring:'}, d, self.key, {}, {}, {}, {}, (), 70, 'ru', None, None, (), {})
            self.assertEqual((ans['kind'], ans['awaits'], str(ans['why'])), ('keep', True, 'ждёт'))
            self.assertEqual((bool(ans.get('step')), (ans.get('after') or {}).get('lines')), want)
        page = (Path(craftdesk.__file__).parent / 'static' / 'index.html').read_text(encoding='utf-8')
        self.assertIn("a.kind === 'keep' && step && !ra.awaits", page)            # слово остаётся «ПОЗЖЕ»

    def test_an_outcome_that_stops_something_is_no_luck(self):
        """Шанс «ПОПРОБОВАТЬ» обещает «НАДЕТЬ»: исход, с которым перестанет работать умение или надетое, удачей не считается — ни сам, ни после своей
        верной сущности. Мешает сила — исходы с ней отпали; мешает всё — шанса нет, и причина называет, что перестанет работать."""
        blue, odds = self.ruby(20, 'IncreasedLife3'), {}
        has = lambda x: any('к силе' in t for m in x.get('mods') or () for t in m.get('lines') or ())        # noqa: E731
        for name, stops in (('ничего', lambda x: False), ('сила', has), ('всегда', lambda x: True)):
            craftdesk._CHEAP.clear()
            d = self.served()
            d.fits, d.demands = (lambda slot, key, x, gone=(), lost=False, stops=stops:
                                  {'level': None, 'lacks': [], 'stops': ['перестанет работать «Молот»']} if stops(x) else None), name
            f = d.for_found('ring', self.key, blue)
            odds[name] = (f.cheap('ring', self.key, blue) or {}).get('p') or 0.0
        self.assertGreater(odds['ничего'], odds['сила'])
        self.assertGreater(odds['сила'], 0)
        self.assertEqual(odds['всегда'], 0)
        # и причина «Не нужно» называет помеху: d — последний, где мешает всё
        with mock.patch.object(craftdesk.craftcore.Core, 'sure', lambda core, slot, key, x: (self.ruby(20, 'IncreasedLife8') if x is blue else None, [])):
            why = d.for_found('ring', self.key, blue).sell_why('ring', self.key, blue, {'steps': [{'act': 'essence'}]})
        self.assertRegex(words(why), r'^с сущностью — лучше на \d+%, но перестанет работать «Молот»$')

    def test_a_rune_pays_for_the_attribute(self):
        """Исход, которому не хватает числа атрибута, — удача, когда его закроет руна (Desk.cover), и только пока итог героя за вычетом её цены дотягивает
        до порога крафта. Надетую вещь судят без руны: с ней шаг ничего не ломает."""
        blue, odds, lack = self.ruby(20, 'IncreasedLife3'), {}, {'level': None, 'lacks': ['12 силы'], 'short': {'str': 12}, 'stops': ['перестанет работать «Молот»']}
        for name, cost in (('даром', 0), ('дёшево', -2), ('дорого', -40), ('нечем', None)):
            craftdesk._CHEAP.clear()
            d = self.served()
            d.fits, d.demands = (lambda *a, **k: dict(lack)), name
            f = d.for_found('ring', self.key, blue)
            fix = None if cost is None else {'runes': [], 'cost': cost, 'laid': {}}
            with mock.patch.object(craftdesk.Desk, 'cover', lambda *_a, fix=fix, **_k: fix):
                odds[name] = (f.cheap('ring', self.key, blue) or {}).get('p') or 0.0
                self.assertEqual((f.spares, f.toll('ring', self.key, blue)), (True, -(cost or 0)))
                self.assertTrue(d.costs('ring', self.key, blue))        # у надетого — по-прежнему помеха
        self.assertGreaterEqual(odds['даром'], odds['дёшево'])
        self.assertGreater(odds['дёшево'], 0)
        self.assertEqual((odds['дорого'], odds['нечем']), (0, 0))

    def test_the_kind_of_the_base_and_free_places_decide_nothing(self):
        """Род базы и свободные места — только строки: у окна нет ни «база слабее падающей», ни «решают свободные места»."""
        it = self.ruby(20, 'IncreasedLife3')
        f = self.d.for_found('ring', self.key, it)
        with mock.patch.object(craftdesk.craftcore.Core, 'base_weak', lambda *_a: {'name': 'база'}):
            self.assertIsNone(f.weak_base('ring', self.key, it, it))
            self.assertIsNotNone(self.d.weak_base('ring', self.key, it, it))
        with mock.patch.object(craftdesk.craftcore.Core, 'versus', lambda *_a, **_k: 'same'), \
                mock.patch.object(craftdesk.Desk, 'room_of', lambda _d, _s, _k, x: (2, (1, 1)) if x is it else (0, (0, 0))), \
                mock.patch.object(craftdesk.craftcore.Core, 'sure', lambda core, slot, key, x: (x, [])):
            self.assertEqual((f.keep_word('ring', self.key, it)['keep'], self.d.keep_word('ring', self.key, it)['keep']), (False, True))

    def test_two_numbers_leave_it_to_the_player(self):
        """Шлем с «+2 к уровню камней приспешников» против «+1» при щите 10 против 90: урона приспешников в счёте этого героя нет, живучесть
        ниже на 7% — «ОСТАВИТЬ», и сказано, что тянет вверх. С тем же щитом — просто лучше."""
        d = self.d
        key = d.keys['helmet']

        def answer(es, level):
            it = itemcopy.parse(item_text('Шлемы', 'Редкий', 'Проба', 'Чародейская тиара', props=['Энергетический щит: %d' % es], ilvl=72,
                                          mods=[mod_text(self.cat, 'GlobalMinionSpellSkillGemLevel%d' % level)]))
            itemcopy.identify(self.cat, it)
            f = d.for_found('helmet', key, it)
            verdict = f.core.versus('helmet', key, it, d.worn[key]['item'])
            a = f.answer('helmet', key, it, verdict)
            return verdict, a.get('hold'), words(a['why'])
        self.assertEqual(answer(10, 2), ('same', 'keep', 'ждёт выживаемость на другой вещи: приспешники 1 → 2, выживаемость \u22127%'))
        self.assertEqual(answer(10, 1), ('worse', 'sell', 'хуже на 7%'))
        self.assertEqual(answer(90, 2)[:2], ('better', None))


class OutdoneTest(DeskCase):
    """Совет надетому («НА ЗАМЕНУ · новая база лучше надетого · наверняка», группа «Менять» на «Крафте», «лучше надетого · 25%» у места) и слово
    окна F2 о самой новой базе — одна мера: итог героя. Прежде базу судил порядок списка, и окно звало менять шлем автора на базу, которую само
    же продавало."""
    slots = RINGS
    THINGS = (          # место, класс, база, свойства базы, строки надетого; наверняка ли новая база лучше; группа и шанс у места
        ('ring2', 'Кольца', 'Кольцо с топазом', [], (('IncreasedLife1',),), True, 'change', None),
        ('ring2', 'Кольца', 'Кольцо с топазом', [], (('FireResist4',), ('ColdResist3',)), False, 'change', 'лучше надетого · 25%'),
        ('gloves', 'Перчатки', 'Рваные перчатки', ['Энергетический щит: 63'], (('IncreasedMana5',), ('FireResist4',)), False, 'keep', 'лучше надетого · 34%'))

    def told(self, slot, cls, base, props, mods):
        """Надето такое: (Desk, место, предмет, строка слота, ответ окна надетому)."""
        forget()
        self.wear(item_text(cls, 'Редкий', 'Проба', base, props=props, mods=[mod_text(self.cat, *m) for m in mods]), slot)
        d = self.served()
        key = d.keys[slot]
        item = d.worn[key]['item']
        return d, key, item, find_rows(self, d)[slot], d.answer(slot, key, item, 'worn')

    def total(self, d, slot, key, item):
        """(слово, итог в процентах) сравнения окна F2."""
        res = herostats.compare(self.cat, d.at, slot, key, item, dict(d.worn), d.extra, d.ilvl, 'ru', hero=d.hero)
        return res['verdict'], res['whole']['total']

    def test_the_advice_is_the_word_about_the_base(self):
        for *thing, sure, group, odds in self.THINGS:
            with self.subTest(slot=thing[0], mods=thing[-1]):
                d, key, _item, row, said = self.told(*thing)
                slot = thing[0]
                white = d.white_word(slot, key, sure=True)[1]
                after = d.for_white(slot, key, white).core.sure(slot, key, white)[0]
                # «НАДЕТЬ» — как есть, «ОСТАВИТЬ» — после верного шага, от herostats.WON процентов
                self.assertEqual(self.total(d, slot, key, white)[0] == 'better' or self.total(d, slot, key, after)[1] >= herostats.WON, sure)
                self.assertEqual((d.outdone(slot, key), 'наверняка' in str(said['why'])), (sure, sure), said['why'])
                self.assertEqual((row['group'], (row.get('where') or {}).get('odds')), (group, odds))

    def test_every_line_to_catch_wins(self):
        """Шанс у места — о строках, с которыми базу окно назовёт «НАДЕТЬ» с итогом от herostats.WON; строка на ступень слабее уже не из них."""
        *thing, _sure, _group, _odds = self.THINGS[1]
        d, key, item, _row, _said = self.told(*thing)
        slot = thing[0]
        nb = d.new_base(slot, key, item, d.after_core())
        white, core = d.core.slot_white(slot, key), nb['judge']
        ess = core.essence(slot, key, white)
        seen = {}
        for side in craftdesk.SIDES:
            for recs in core.families(white, side, 0, 'normal'):
                for rec in recs:
                    new = core.put(core.bared(slot, key, white), rec, low=True)
                    new = core.after_essence(new, ess[0]) or new if ess else new
                    if new is not None and (core.line(slot, key, white, rec) or {}).get('cls'):
                        word, whole = self.total(d, slot, key, new)
                        self.assertEqual(nb['pred'](rec), word == 'better' and whole >= herostats.WON, (rec['id'], word, whole))
                        seen[nb['pred'](rec)] = seen.get(nb['pred'](rec), 0) + 1
        self.assertTrue(seen.get(True, 0) > 3 and seen.get(False, 0) > 3, seen)

    def test_a_small_chance_is_not_advised(self):
        """Шанс новой базы ниже порога окна (craftdesk.DEAR_FLOOR): окно скажет о ней «ПРОДАТЬ», и «Крафт» место в «Менять» не ставит."""
        *thing, _sure, _group, _odds = self.THINGS[1]
        with mock.patch.object(craftdesk, 'DEAR_FLOOR', 0.26):
            _d, _key, _item, row, said = self.told(*thing)
            self.assertEqual((row['group'], row.get('where'), bool(said.get('replace'))), ('keep', None, False), said)

    def test_a_hero_without_a_count(self):
        """Героя не посчитать (нет таблицы монстров) — новую базу, как прежде, судит мера крафта."""
        *thing, _sure, _group, _odds = self.THINGS[1]
        with mock.patch.object(toughness, 'of', lambda *_a: None):
            d, key, _item, _row, said = self.told(*thing)
            self.assertEqual((d.outdone(thing[0], key), 'новая база лучше надетого · наверняка' in str(said['why'])), (None, True), said['why'])


class DearStepTest(DeskCase):
    """Задание 29 (заметка автора 04.12 на 114: синий «Неприступный Друидский фокус» со «100% увеличение энергетического
    щита» — «ПРОДАТЬ · префикс занят», «действительно ли в такую вещь нет смысла кидать сферы?»): найденный синий или
    жёлтый, что не лучше надетого как есть, которому не «оставить» и синие сферы шанса не дают, в одном редком шаге от
    «лучше надетого» — «Попробовать N%» шагом ядра (Desk.dear). Предмет — после своих верных шагов (синий — сущность; нет
    полезной — Сфера царей, когда падает); шаг — кость или Сфера возвышения с известным шансом не ниже DEAR_FLOOR, без
    предзнаменования владыки; цель — «улучшение против улучшения» (Core.host_aim): строку, которую надетое после своего
    верного шага может принять само, найденный получает в цель, только если с ней он лучше надетого с ней же."""

    def setUp(self):
        super().setUp()
        craftdesk._DEAR.clear()          # память шага — общая для состояний с той же подписью
        self.addCleanup(craftdesk._DEAR.clear)

    def blue(self, d, base_en, rids):
        page = craftplan.page_of(self.cat, d.game.base(base_en))
        it = dict(d.white_of(base_en), rarity='magic')
        for rid in rids:
            it = craftdesk.with_rec(self.cat, it, next(m for m in page['normal'] if m['id'] == rid), None, low=True)
        return it

    @staticmethod
    def tools(s):
        return [(t.get('n'), PAIR.sub('', str(t['tool'])), [(PAIR.sub('', str(x['text'])), str(x['odds'])) for x in t.get('lines') or ()])
                for t in i18n.render(s['tools'], 'ru')]

    def test_an_essence_then_a_bone(self):
        """Синий шлем «+10 к максимуму энергетического щита, +1 к уровню камней приспешников» против надетого синего «+1»:
        энергощит 100 против 90 — разница малая, «так же» (у героя 1043 здоровья: чем запас меньше, тем +10 щита весомее, — при 934 это уже
        0,12 лучшего аффикса и «лучше»); синим сферам класть нечего. Сущность изоляции (огонь в суффикс),
        потом ребро с предзнаменованием левши — «поймать энергетический щит от 14%» 79%, с отголосками 96%: процент растит и
        плоский энергощит предмета, и надетое с тем же процентом остаётся ниже. Суффикс ребром (сопротивление) в цель не
        идёт: ту же строку надетое после своей сущности примет само; без правила «улучшение против улучшения» шаг суффикса
        был бы с шансом. Блок о крафте («Верстак», карточка слота) — те же шаги."""
        self.wear(LIFE_BELT(self.cat))
        d = res_first(self, 'helmet')
        key = d.keys['helmet']
        it = self.blue(d, 'Magus Tiara', ['LocalIncreasedEnergyShield1', 'GlobalMinionSpellSkillGemLevel1'])
        self.assertEqual(d.core.versus('helmet', key, it, d.worn[key]['item']), 'same')
        h = d.hold_word('helmet', key, it)
        self.assertEqual((h['kind'], str(craftdesk.luck_words(h['p'])), str(h['why'])),
                         ('try', '79%', 'сейчас почти так же · сущностью и костью может стать лучше'))
        self.assertEqual(self.tools(d.hold_step(it, h)), [
            (1, 'Большая сущность изоляции', [('сопротивление огню +31–35%', 'наверняка')]),
            (2, 'Сохранившееся ребро + Предзнаменование некромантии левши',
             [('поймать энергетический щит от 14%', '79%'),
              ('＋ Предзнаменование отголосков Бездны', '96%')])])
        # пункт 5: суффикс — без шанса, потому что надетое примет ту же строку; без надетого (host) — с шансом
        core, x = d.core, h['dear']['item']
        w2 = core.sure('helmet', key, d.worn[key]['item'])[0]
        side_s = lambda host: max((q['p'] for q in core.steps('helmet', key, x, w2, False, host=host)   # noqa: E731
                                   if q['act'] == 'bone' and q['side'] == 'S'), default=0.0)
        self.assertEqual(side_s(w2), 0.0)
        self.assertGreater(side_s(None), craftdesk.DEAR_FLOOR)
        # блок о крафте — те же шаги: «дальше» — сущность и что она даёт, «потом» — кость и её исходы
        a = d.answer('helmet', key, it, 'worse')
        self.assertEqual((a['kind'], a['hold'], str(a['answer'])), ('next', 'try', 'Попробовать 79%'))
        rows = [(str(r['label']), PAIR.sub('', str(r['text'])), str(r.get('odds') or '')) for r in i18n.render(a['rows'], 'ru')]
        self.assertEqual(rows, [('зачем', 'сейчас почти так же · сущностью и костью может стать лучше', ''),
                                ('дальше', 'Большая сущность изоляции', ''), ('', 'сопротивление огню +31–35%', 'наверняка'),
                                ('потом', 'Сохранившееся ребро + Предзнаменование некромантии левши', ''),
                                ('', 'поймать энергетический щит от 14%', '79%'),
                                ('', '＋ Предзнаменование отголосков Бездны', '96%')])

    def test_a_regal_orb_then_a_bone(self):
        """Синий скипетр «15% увеличение духа, 21 к максимуму маны; 2 к уровню камней приспешников» против надетого жёлтого
        «28% духа, +2» — хуже. Полезной сущности нет — Сфера царей (падает): жёлтый со случайным свойством; потом челюсть с
        предзнаменованием левши — «поймать дух от 20%» 40%: надетое такую строку не примет (группа духа занята). Сфера
        царей не падает — «продать», как сейчас; шанс ниже DEAR_FLOOR — тоже; правила ядра (core.sells) — первыми."""
        key = 'weapon'
        d = self.served()
        it = self.blue(d, 'Rattling Sceptre', ['LocalIncreasedSpiritAndMana2', 'GlobalMinionSpellSkillGemLevelWeapon2'])
        h = d.hold_word(key, d.keys[key], it)
        self.assertEqual((h['kind'], str(craftdesk.luck_words(h['p'])), str(h['why'])),
                         ('try', '40%', 'сейчас хуже надетого · Сферой царей и костью может стать лучше'))
        self.assertEqual(self.tools(d.hold_step(it, h)), [
            (1, 'Сфера царей', [('жёлтый предмет со случайным свойством', 'наверняка')]),
            (2, 'Сохранившаяся челюсть + Предзнаменование некромантии левши',
             [('поймать дух от 20%', '40%'), ('＋ Предзнаменование отголосков Бездны', '64%')])])

        def sold(prep):
            craftdesk._DEAR.clear()
            d2 = self.served()
            prep(d2)
            h2 = d2.hold_word(key, d2.keys[key], it)
            return h2['kind'], h2.get('dear'), str(h2['why'])
        SELL = ('sell', None, 'хуже надетого')
        self.assertEqual(sold(lambda d2: setattr(d2, 'falls', lambda name: False)), SELL)
        self.assertEqual(sold(lambda d2: setattr(d2.core, 'sells', lambda *a, **k: True)), SELL)
        with mock.patch.object(craftdesk, 'DEAR_FLOOR', 0.5):
            self.assertEqual(sold(lambda d2: None), SELL)

    def test_the_step_number_is_its_top_band(self):
        """К1 ведущей: число шага одно — верхняя ступень цели (pTop), как у надетого (step_row, omens): шанс ответа и порог —
        по нему. Тот же скипетр (шаг челюстью, p 40%): верхняя ступень 25% — «Попробовать 25%»; 15% — шаг не в счёте,
        «Продать», причина прежняя."""
        key = 'weapon'
        d = self.served()
        it = self.blue(d, 'Rattling Sceptre', ['LocalIncreasedSpiritAndMana2', 'GlobalMinionSpellSkillGemLevelWeapon2'])
        for top, want in ((0.25, ('try', '25%', 'Попробовать 25%')), (0.15, ('sell', 'хуже надетого', 'Не нужно'))):
            craftdesk._DEAR.clear()
            d2 = self.served()
            real = d2.core.detail
            d2.core.detail = lambda s, *a, real=real, top=top, **k: dict(real(s, *a, **k), pTop=top)
            h = d2.hold_word(key, d2.keys[key], it)
            got = (h['kind'], str(craftdesk.luck_words(h['p'])) if h['kind'] == 'try' else str(h['why']),
                   str(d2.answer(key, d2.keys[key], it, 'worse')['answer']))
            self.assertEqual(got, want, top)


# шлем 4 после кости без лишнего: нераскрытый префикс на месте маны (префиксы — нераскрытый и энергощит, суффикс —
# приспешники); надетый шлем 4 с лишним суффиксом — у найденного свободных мест больше (задание 29, К3)
HELM4_VC = HELM4.replace('{ Префикс "Перламутровая" (Уровень: 5) — Мана }\n+86(80-89) к максимуму маны\n',
                         '{ Префикс "Завуалированный" }\nОчернённый префикс\n')
HELM4_DEX = HELM4 + '{ Суффикс "лисицы" (Уровень: 1) — Атрибут }\n+8(5-8) к ловкости\n'


class VeiledFoundTest(DeskCase):
    """Задание 29, К3 ведущей (фокус автора после ребра на t117: окно советовало Сферу возвышения, а раскрытие у Колодца
    душ бесплатно): у найденного жёлтого с нераскрытым очернённым свойством первым — шаг раскрытия ядра. «Попробовать»:
    цель без host (кость уже в предмете), планка — надетое после его верного шага, порога нет; причина «…после раскрытия
    может стать лучше»; шаг один — без номера. «Оставить»: раскрытие — первый шаг предмета в работе (keep_first, как Сфера
    усиления задания 30); слово, причина и «решает» — прежние."""

    def setUp(self):
        super().setUp()
        for memo in (craftdesk._DEAR, craftdesk._KEEP_FIRST):
            memo.clear()
            self.addCleanup(memo.clear)

    def found(self):
        self.assertNotEqual(HELM4_VC, HELM4)
        it = itemcopy.parse(HELM4_VC)
        itemcopy.identify(self.cat, it)
        return it

    @staticmethod
    def tools(s):
        return [(t.get('n'), str(t['tool']), [(str(x['text']), str(x['odds'])) for x in t.get('lines') or ()])
                for t in i18n.render(s['tools'], 'ru')]

    WELL_STEP = [(None, WELL, [('поймать энергетический щит от +10 или от 14%', '81%'),
                               ('＋ Предзнаменование отголосков Бездны (Omen of Abyssal Echoes)', '96%')])]

    def test_a_found_veiled_item_tries_the_well_first(self):
        """Надет шлем 4: найденный — тот же, только вместо маны нераскрытый префикс («так же»). Раскрытие — 81%, раньше кости
        и Сферы возвышения; шаг один, без номера; блок о крафте — те же слова; по-английски — словами игры."""
        self.wear(HELM4, 'helmet')
        d = self.served()
        key = d.keys['helmet']
        it = self.found()
        self.assertEqual(d.core.versus('helmet', key, it, d.worn[key]['item']), 'same')
        h = d.hold_word('helmet', key, it)
        self.assertEqual((h['kind'], str(craftdesk.luck_words(h['p'])), str(h['why'])),
                         ('try', '81%', 'сейчас почти так же · после раскрытия может стать лучше'))
        self.assertTrue(h['dear']['step'].get('reveal'))
        self.assertEqual(self.tools(d.hold_step(it, h)), self.WELL_STEP)
        a = d.answer('helmet', key, it, 'same')
        self.assertEqual((str(a['answer']), [str(r['label']) for r in a['rows']]), ('Попробовать 81%', ['зачем', 'дальше', '', '']))
        en = self.served('en')
        self.assertEqual(i18n.render(en.hold_word('helmet', key, it)['why'], 'en'), 'now almost the same · revealing can make it better')

    def test_a_kept_veiled_item_starts_with_the_well(self):
        """Надет шлем 4 с лишним суффиксом: найденный по свойствам такой же, свободных мест больше — «оставить», решают места.
        Первый шаг предмета в работе — раскрытие ядра (in_work, планка Core.bar) со своими исходами и отголосками; слово,
        причина и «решает» — прежние; блок о крафте — тот же шаг."""
        self.wear(HELM4_DEX, 'helmet')
        d = self.served()
        key = d.keys['helmet']
        it = self.found()
        h = d.hold_word('helmet', key, it)
        self.assertEqual((h['kind'], str(h['why']), str(h['by'])), ('keep', 'сейчас почти так же', 'решают свободные места: 2 → 3'))
        self.assertEqual(self.tools(d.hold_step(it, h)), self.WELL_STEP)
        step = d.core.reveal_step('helmet', key, it, d.core.bar('helmet', key, it)['item'], True)
        self.assertEqual((step['act'], step['side']), ('bone', 'P'))
        a = d.answer('helmet', key, it, 'same')
        self.assertEqual((str(a['answer']), [str(r['label']) for r in a['rows']]), ('Улучшить', ['зачем', 'дальше', '', '']))
        self.assertEqual(str(a['rows'][1]['text']), WELL)


class OrbFirstTest(DeskCase):
    """Задание 32 (заметка автора 04.12 на 117: синий фокус «ПОПРОБОВАТЬ 57%» — сущность, ребро; «здесь нет суффикса, но он не
    предлагает мне сферу»). А: у «Попробовать» редким шагом синему с одной строкой первым — шаг ядра augment на свободную
    сторону (keep_first задания 30), когда у шага есть цель и свободная сторона — не сторона редкого шага. Б: «продать»
    ядра редкий шаг не отменяет, когда на стороне выбранного шага нет мусорной строки (Core.junk_sides); база слабее
    падающей — «продать»."""

    def setUp(self):
        super().setUp()
        for memo in (craftdesk._DEAR, craftdesk._KEEP_FIRST):
            memo.clear()
            self.addCleanup(memo.clear)

    def blue(self, d, base_en, rids):
        page = craftplan.page_of(self.cat, d.game.base(base_en))
        it = dict(d.white_of(base_en), rarity='magic')
        for rid in rids:
            it = craftdesk.with_rec(self.cat, it, next(m for m in page['normal'] if m['id'] == rid), None, low=True)
        return it

    def test_the_orb_goes_first_only_beside_the_rare_step(self):
        """А, условия: синяя мантия с духом (префикс; суффикс свободен, у сферы в суффикс цель есть — задание 30). Редкий шаг
        в префикс — первой сфера, та же, что у «оставить»; редкий шаг в суффикс (туда, куда ляжет сфера), без стороны,
        раскрытие — сферы нет; синему с двумя строками — нет."""
        d = self.served()
        key = d.keys['body']
        it = self.blue(d, 'Vile Robe', ['IncreasedSpirit1'])
        dear = lambda **s: {'step': dict({'act': 'bone'}, **s), 'slot': 'body', 'key': key}     # noqa: E731
        orb = d.orb_first(it, dear(side='P'))
        self.assertEqual(PAIR.sub('', str(i18n.render(orb['tool'], 'ru'))), 'Совершенная сфера усиления')
        self.assertEqual(orb, d.keep_first('body', key, it))
        self.assertIsNone(d.orb_first(it, dear(side='S')))
        self.assertIsNone(d.orb_first(it, dear(side=None)))
        self.assertIsNone(d.orb_first(it, dear(side='P', reveal=True)))
        self.assertIsNone(d.orb_first(self.blue(d, 'Vile Robe', ['IncreasedSpirit1', 'FireResist1']), dear(side='P')))

    def test_the_steps_go_orb_then_essence_then_bone(self):
        """А, порядок: сфера, верный шаг, редкий шаг — номера 1–3; шанс шапки и причина — прежние. Шлем задания 29 (сущность
        изоляции и ребро — 79%; тот же пояс на здоровье); он синий с двумя строками — шаг сферы подменён."""
        self.wear(LIFE_BELT(self.cat))
        d = res_first(self, 'helmet')
        key = d.keys['helmet']
        it = self.blue(d, 'Magus Tiara', ['LocalIncreasedEnergyShield1', 'GlobalMinionSpellSkillGemLevel1'])
        h = d.hold_word('helmet', key, it)
        d.orb_first = lambda item, dear: {'tool': 'Сфера (проба)', 'icons': [], 'lines': []}
        tools = [(t.get('n'), PAIR.sub('', str(t['tool']))) for t in i18n.render(d.hold_step(it, h)['tools'], 'ru')]
        self.assertEqual(tools, [(1, 'Сфера (проба)'), (2, 'Большая сущность изоляции'),
                                 (3, 'Сохранившееся ребро + Предзнаменование некромантии левши')])
        self.assertEqual((str(craftdesk.luck_words(h['p'])), str(h['why'])),
                         ('79%', 'сейчас почти так же · сущностью и костью может стать лучше'))

    def test_next_counts_the_orb_line_before_the_rare_step(self):
        """К1 ведущей к данным 31: «дальше» у «попробовать» редким шагом со сферой первой считается от предмета, на
        котором стоит и строка сферы (каждый шаг ответа — как удавшийся), потом редкий шаг; редкость предмета после верных
        шагов не меняется (сфера на синем ставит «синий», здесь он уже жёлтый). Ядро подменено: проверяется порядок."""
        d = self.served()
        core, seen = d.core, []
        orb, bone = {'act': 'augment', 'side': 'S'}, {'act': 'bone', 'side': 'P'}

        def after(item, s):
            seen.append((s['act'], item.get('rarity'), len(item.get('mods') or ())))
            return dict(item, rarity='magic' if s['act'] == 'augment' else item.get('rarity'),
                        mods=list(item.get('mods') or ()) + [{'id': s['act']}])
        with mock.patch.object(core, 'after_item', after), \
                mock.patch.object(core, 'answer', lambda slot, key, cur: {'step': {'act': 'exalt', 'cur': cur}}), \
                mock.patch.object(core, 'path', lambda slot, key, cur, first, n: []):
            h = {'kind': 'try', 'dear': {'item': {'rarity': 'rare', 'mods': [{'id': 'a'}, {'id': 'b'}]}, 'step': bone}}
            got = d.after_answer('helmet', d.keys['helmet'], {'rarity': 'magic', 'mods': [{'id': 'a'}]},
                                 [(orb, None), ({'act': 'essence', 'sure': True}, None), (bone, None)], h)
        self.assertEqual(seen, [('augment', 'rare', 2), ('bone', 'rare', 3)])
        cur = got[0]['cur']
        self.assertEqual((cur['rarity'], [m['id'] for m in cur['mods']]), ('rare', ['a', 'b', 'augment', 'bone']))

    def test_junk_sides_name_the_useless_line(self):
        """Б, Core.junk_sides: строка без пользы на стоящей стороне — её сторона (жизнь — не стат этапа, а в префикс мантии
        ложится дух); полезная строка — не мусор."""
        d = self.served()
        key = d.keys['body']
        self.assertEqual(d.core.junk_sides('body', key, self.blue(d, 'Vile Robe', ['IncreasedLife1'])), frozenset({'P'}))
        self.assertEqual(d.core.junk_sides('body', key, self.blue(d, 'Vile Robe', ['IncreasedSpirit1'])), frozenset())

    def test_a_sold_item_keeps_the_rare_step_beside_the_junk(self):
        """Б: скипетр задания 29 (Сфера царей и челюсть в префикс, 40%), ядро продаёт его. Мусор только в суффиксе (другая
        сторона) — «Попробовать 40%», как без продажи; мусора нет (продаёт за то, что своего шага на удачу у синего нет) — тоже;
        мусор в префиксе (сторона шага) — «Продать», причина прежняя; база слабее падающей — «Продать» с причиной о базе.
        Продажа и мусор подменены только у этого предмета (исходы шагов ядро меряет само)."""
        key = 'weapon'
        it = self.blue(self.served(), 'Rattling Sceptre', ['LocalIncreasedSpiritAndMana2', 'GlobalMinionSpellSkillGemLevelWeapon2'])

        def word(junk, weak=None):
            craftdesk._DEAR.clear()
            d = self.served()
            core = d.core
            sells, base_weak = core.sells, core.base_weak
            core.sells = lambda slot, k, x: True if x is it else sells(slot, k, x)
            core.junk_sides = lambda slot, k, x: frozenset(junk)
            if weak is not None:
                core.base_weak = lambda slot, k, item, *a: weak if item is it else base_weak(slot, k, item, *a)
            h = d.hold_word(key, d.keys[key], it)
            return h['kind'], str(craftdesk.luck_words(h['p'])) if h['kind'] == 'try' else str(h['why'])
        self.assertEqual(word({'S'}), ('try', '40%'))
        self.assertEqual(word(()), ('try', '40%'))
        self.assertEqual(word({'P'}), ('sell', 'хуже надетого'))
        self.assertEqual(word({'P', 'S'}), ('sell', 'хуже надетого'))
        self.assertEqual(word({'S'}, weak={'name': 'база'}), ('sell', 'хуже надетого · слабее базы, что падает сейчас'))


class KeepOrSellTest(DeskCase):
    """Задание 14: не надетый предмет, чья шапка окна не «ЛУЧШЕ», — ответ на вопрос игрока «оставить или продать» (А);
    надетый: редкий шаг уступает новой базе, когда его шанс не выше её шанса (Б); страница «Крафт» — «На столе»,
    «Слоты», «Нужды» последними и свёрнутыми в одну строку-факт (В)."""

    def test_who_is_asked_to_keep_or_sell(self):
        ask = craftdesk.Desk.asks_hold
        self.assertEqual([ask(False, v) for v in ('worse', 'same', 'better', 'unknown', None)], [True, True, False, False, False])
        self.assertFalse(ask(True, 'worse'))

    def test_sell_is_one_reason_and_keep_says_why_first(self):
        s = craftdesk.Desk.sell('keep', 'лишнее: «+19 к силе»')
        self.assertEqual((s['hold'], str(s['answer']), str(s['why'])), ('sell', 'Не нужно', 'лишнее: «+19 к силе»'))
        self.assertNotIn('rows', s)
        k = self.desk().keep_answer('дух 52% · T3 против T7 на надетом', [{'label': 'дальше', 'text': 'Сфера'}])
        self.assertEqual((k['kind'], k['hold'], str(k['answer'])), ('next', 'keep', 'Улучшить'))
        idle = self.desk().keep_answer('почти так же')          # делать с вещью нечего — «В тайник» (слово автора 30.12.2026)
        self.assertEqual((idle['kind'], idle['hold'], str(idle['answer'])), ('keep', 'keep', 'Позже'))
        self.assertEqual([str(r['label']) for r in k['rows']], ['зачем', 'дальше'])
        self.assertEqual(str(k['rows'][0]['text']), str(k['why']))

    def test_keep_or_sell_is_the_window_measure(self):
        """Задание 23: «Оставить / Продать» — мерой окна сравнения (keep_word): найденный после своего верного шага против
        надетого после его верного шага; шаги на удачу «Оставить» не дают; причины — слова окна. Прежние «зачем» (поправки
        4 и 11 к заданию 16: «этот шаг — и лучше надетого», «… лучше базы, что падает сейчас») ушли вместе с прежней
        меркой."""
        self.assertTrue(self.app.take_copy(BLUE, ts=300.0))
        d = self.served()
        key = d.keys['weapon']
        got = d.keep_word('weapon', key, self.app.copied)
        a = d.answer('weapon', key, self.app.copied, 'worse')
        # задание 24: слово «Оставить / Попробовать / Продать» — одна функция с окном (hold_word); у синего скипетра верного
        # пути нет, шанс Сферы усиления — «Попробовать»
        h = d.hold_word('weapon', key, self.app.copied)
        self.assertEqual((got['keep'], h['kind']), (False, 'try'))
        self.assertEqual((a['hold'], str(a['why'])), (h['kind'], str(h['why'])))
        # надетого нет — мерить не с чем: ни «Оставить», ни «Продать»
        self.assertEqual(d.keep_word('weapon', 'нет/', self.app.copied),
                         {'keep': False, 'after': None, 'steps': [], 'weak': None, 'room': None})

    def test_worn_and_better_keep_their_answers(self):
        """Надетый и «ЛУЧШЕ» — без «Оставить» / «Продать»: прежние ответы; тот же синий скипетр с шапкой «ХУЖЕ» —
        «Оставить», с шапкой «ЛУЧШЕ» — что делать дальше."""
        d = self.served()
        for slot in ('weapon', 'helmet', 'body'):
            key = d.keys[slot]
            a = d.answer(slot, key, d.worn[key]['item'], 'worn')
            self.assertIsNone((a or {}).get('hold'), slot)
        self.assertTrue(self.app.take_copy(BLUE, ts=300.0))
        d = self.served()
        key = d.keys['weapon']
        # задание 23: синий скипетр — шаг у него на удачу (сфера), «Оставить» мерой окна не даёт; задание 24 — «Попробовать»
        self.assertEqual(d.answer('weapon', key, self.app.copied, 'worse')['hold'], 'try')
        better = d.answer('weapon', key, self.app.copied, 'better')
        self.assertIsNone(better.get('hold'))
        self.assertNotIn(str(better['answer']), ('Позже', 'Не нужно'))

    def test_a_rare_step_gives_way_to_a_new_base(self):
        """Правило Б (граница — мерка автора, задание 17, дополнение 3: «я принимаю решение когда стат или в 1,5 круче или
        в 1,5 раза дешевле (надежнее)»): редкий шаг (once / dear) надетому называют, только если его шанс не меньше чем в
        полтора раза выше шанса новой базы (оба — как читает игрок; ровно в полтора раза — шаг), иначе — на замену; у Сферы
        царей — шанс шага, ради которого она; дешёвый шаг, шаг с неизвестным шансом и слот без новой базы не трогают."""
        d = self.desk()
        core = d.after_core()
        step = {'act': 'exalt', 'stage': 'dear', 'p': 0.30}

        def over(s, p):
            return d.over_step(core, 'weapon', None, None, {'step': s}, p)
        self.assertEqual(over(step, 0.43), 0.43)
        self.assertEqual(over(step, 0.25), 0.25)                        # 30% против 25% — в 1,2 раза: на замену
        self.assertIsNone(over(step, 0.20))                             # 30% против 20% — ровно в 1,5 раза: шаг
        self.assertEqual(over(step, 0.21), 0.21)                        # 30% против 21% — меньше 1,5: на замену
        self.assertEqual(over(dict(step, p=0.43), 0.43), 0.43)
        self.assertEqual(over(step, 1.0), 1.0)                          # чистая база лучше наверняка
        self.assertIsNone(over(dict(step, p=1.0), 0.66))                # 100% против 66% — шаг
        self.assertEqual(over(dict(step, p=1.0), 0.67), 0.67)           # 100% против 67% — на замену
        self.assertIsNone(over(dict(step, stage='cheap'), 0.9))
        self.assertIsNone(over(dict(step, unknown=True), 0.43))
        self.assertIsNone(over(step, None))
        regal = {'act': 'regal', 'stage': 'dear', 'p': 1.0, 'then': {'act': 'exalt', 'p': 0.30}}
        self.assertEqual(over(regal, 0.43), 0.43)
        self.assertEqual(over(regal, 0.28), 0.28)                       # ради шага 30%: против 28% — на замену
        self.assertIsNone(over(dict(regal, then={'act': 'exalt', 'p': 0.6}), 0.20))     # 60% против 20% — шаг

    def test_the_replace_answer_says_the_chance_and_what_to_seek(self):
        """Задание 33, А: «на замену» — факт «новая база лучше надетого» только с «наверняка»; с шансом (ловля сферами)
        его место у строки «искать» — словами и числом «Поиска» слота; нет ни «наверняка», ни строки «Поиска» — ответа
        «на замену» нет (None: ответ тот, что был бы без него)."""
        d = self.desk()
        finds = {'ring': {'state': 'odds', 'base': 'Кольцо с топазом', 'p': 0.14,
                          'lines': [{'kind': 'head', 'odds': '14%'},
                                    {'kind': 'cond', 'text': 'сопротивление молнии от 22%', 'odds': '3,8%', 'p': 0.038},
                                    {'kind': 'cond', 'text': 'сопротивление огню от 24%', 'odds': '3,3%', 'p': 0.033}]},
                 'belt': {'state': 'nothing', 'p': 0.0}}
        d.row_of = lambda slot: None
        d.find_of = lambda slot, row=None: finds[slot]
        seek = ('искать', 'Кольцо с топазом', '14%')      # К1(33): условий несколько — база и шанс шапки
        rows = lambda a: [(str(r['label']), str(r['text']), str(r.get('odds') or '')) for r in a['rows']]    # noqa: E731
        a = d.replace_answer('ring', 0.43)
        self.assertEqual((a['kind'], str(a['answer']), a['replace']), ('keep', 'На замену', True))
        self.assertEqual(str(a['why']), 'искать: Кольцо с топазом · 14%')
        self.assertEqual(rows(a), [seek])
        a = d.replace_answer('ring', 1.0)
        self.assertEqual(str(a['why']), 'новая база лучше надетого · наверняка · искать: Кольцо с топазом · 14%')
        self.assertEqual(rows(a), [('', 'новая база лучше надетого', 'наверняка'), seek])
        self.assertEqual(rows(d.replace_answer('ring', None)), [seek])          # «Нужды»: шанса нет — строка «Поиска»
        # «Поиск» говорит «ничего»: с «наверняка» — один факт; с шансом и без него — ответа «на замену» нет
        self.assertEqual(rows(d.replace_answer('belt', 1.0)), [('', 'новая база лучше надетого', 'наверняка')])
        self.assertIsNone(d.replace_answer('belt', 0.43))
        self.assertIsNone(d.replace_answer('belt', None))

    def test_the_seek_line_is_the_line_of_the_search(self):
        """Задание 33, А: строка «искать» — строка «Поиска» слота: база и первая строка условия (у пары — «A и B»), шанс —
        шапки «Поиска» (не шанс строки); база сама лучше надетого — «любой предмет этой базы · наверняка»; «Поиск» без
        базы (годится любая) — одно условие, без «любая база»; «ничего» (nothing, none, unique) — строки нет. Стоит там же,
        где стояла: у слота «Менять» (строка слота: group change и место); у «на замену» слот уже решён (change=False)."""
        d = self.desk()
        group = {'g': 'change'}
        d.row_of = lambda slot: {'group': group['g'], 'where': {'kind': 'zone', 'name': 'Проба'}}
        finds = {
            'boots': {'state': 'odds', 'base': 'Богатые тапочки', 'lines': [
                {'kind': 'head', 'odds': '2,4%'}, {'kind': 'cond', 'text': 'скорость передвижения от 30%', 'odds': '2,4%'}]},
            'belt': {'state': 'odds', 'base': None, 'lines': [
                {'kind': 'head', 'odds': '1,1%'},
                {'kind': 'pair', 'a': 'сопротивление огню от 20%', 'b': 'сопротивление хаосу от 13%', 'odds': '0,3%'},
                {'kind': 'rest', 'odds': '0,1%'}]},
            'ring': {'state': 'sure', 'base': 'Кольцо с рубином', 'lines': [{'kind': 'sure'}]},
            'amulet': {'state': 'nothing', 'p': 0.0}, 'gloves': {'state': 'none'}, 'helmet': {'state': 'unique'}}
        d.find_of = lambda slot, row=None: finds[slot]
        got = {s: d.seek_row(s) for s in finds}
        self.assertEqual({s: (str(x['label']), str(x['text']), str(x['odds'])) for s, x in got.items() if x},
                         {'boots': ('искать', 'Богатые тапочки · скорость передвижения от 30%', '2,4%'),
                          'belt': ('искать', 'сопротивление огню от 20% и сопротивление хаосу от 13%', '0,3%'),
                          'ring': ('искать', 'Кольцо с рубином · любой предмет этой базы', 'наверняка')})
        self.assertEqual(sorted(s for s, x in got.items() if x is None), ['amulet', 'gloves', 'helmet'])
        # строка «искать» ответа без шага — та же: в окне строкой, в причине — через точку
        ans = d.with_seek({'kind': 'done', 'why': 'все места заняты'}, got['boots'])
        self.assertEqual(str(ans['why']), 'все места заняты · искать: Богатые тапочки · скорость передвижения от 30% · 2,4%')
        self.assertIsNone(d.seek_row(None))
        # слот не «Менять» (надетое оставляют) — строки «искать» нет, как и прежде; у «на замену» — есть
        group['g'] = 'keep'
        self.assertIsNone(d.seek_row('boots'))
        self.assertEqual(str(d.seek_row('boots', change=False)['text']), 'Богатые тапочки · скорость передвижения от 30%')

    def test_a_replaced_slot_is_changed_on_the_page_and_in_the_window(self):
        """Слот, где шаг уступил новой базе, — в «Менять», а надетому — «на замену» (задание 33, А): наверняка — строкой
        факта, с шансом — строкой «Поиска»; «Поиск» говорит «ничего» — «на замену» нет."""
        d = self.served()
        for s in d.at.get('slots') or ():
            d.row_of(s['id'])
        for slot, p in d._replace.items():
            row = d.row_of(slot)
            self.assertEqual(row['group'], 'change', slot)
            key = d.keys[slot]
            a = d.answer(slot, key, d.worn[key]['item'], 'worn')
            seek = d.seek_row(slot)
            if p < 1 and seek is None:
                self.assertNotEqual(str(a['answer']), 'На замену', slot)
                continue
            self.assertEqual(str(a['answer']), 'На замену', slot)
            self.assertEqual(str(a['rows'][0]['odds']), 'наверняка' if p >= 1 else str(seek['odds']), slot)

    def test_the_page_order_and_lists_line_by_line(self):
        """Задание 18: «Верстак» — первым (под ним — карточка «Возможные свойства», задание 1 работы «Возможные
        свойства»), «Улучшение надетого» — вторым, «Поиск экипировки» — третьим, «Нужды» — последними. Задание 20: три списка построчно — одна карточка, строки разделены чертой, слева над чем (задание 19),
        справа строки «жёлоб значка | текст | число»; ничего не нажимается и не сворачивается (ни раскрытий строк, ни
        свёрнутых «Нужд»); сравнения с надетым на странице нет — оно в окне."""
        html = (Path(server.__file__).resolve().parent / 'static' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('table() + mods() + upgrades() + search() + needs()', html)
        self.assertIn('function what(icon, name, slot, own)', html)
        self.assertNotIn('-webkit-line-clamp', html)                           # задание 19, ответ ведущей 1
        self.assertIn('.cr-row{display:grid;grid-template-columns:var(--crw) minmax(0,1fr);', html)
        self.assertIn('.cr-ls{display:grid;grid-template-columns:23px minmax(0,1fr) auto;', html)
        self.assertEqual(html.count('class="cr-card cr-list"'), 3)
        # подготовительный шаг — своей строкой «потом» и средства; исходы — строками upgrade.lines; руна — хвостом
        self.assertIn("T('потом')", html)
        self.assertIn('h(af.label)', html)
        self.assertIn('u.lines', html)
        self.assertIn("T('{0} на место «{1}»', '\\u0001', short(out))", html)
        self.assertIn("fill(T('ловить: {0}', '\\u0001'), `<b>${h(at)}</b>`)", html)     # место ловли — в заголовке списка
        for gone in ('cr-cols', 'cr-grp', 'function slots(', 'data-crs', 'data-crn', 'needsOpen', 'cr-nfold', 'cr-open',
                     'cr-two', "T('не хватает: {0}'", "T('надетое держит: {0}'", "T('{0} базы {1} надетого'", 'function why(',
                     "T('Чего не хватает до предела — и чем закрыть наверняка, сразу.')"):
            self.assertNotIn(gone, html)

    def test_a_reason_never_argues_the_other_way(self):
        """Самопроверка задания 14: мерка голой базы против надетого — «зачем» (up) только когда база не ниже надетой,
        причина «Продать» (down) — только когда ниже; база слабее той, что падает сейчас, — против неё самой:
        «энергощит голой базы 35 против 82 у базы, что падает сейчас», а без перевеса защиты — «слабее базы, что падает
        сейчас»."""
        def copied(text, ts):
            self.assertTrue(self.app.take_copy(text, ts=ts))
            return self.app.copied
        low = copied(item_text('Шлемы', 'Обычный', 'Обруч с чётками', props=['Энергетический щит: 35']), 500.0)
        high = copied(item_text('Шлемы', 'Обычный', 'Сумеречная тиара', props=['Энергетический щит: 82']), 501.0)
        d = self.desk()
        key = d.keys['helmet']
        plain = PAIR.sub('', str(d.base_words('helmet', key, low)))
        self.assertTrue(plain.startswith('энергощит голой базы 35 против 90 на надетом'), plain)
        self.assertIsNone(d.base_words('helmet', key, low, up=True))
        self.assertEqual(PAIR.sub('', str(d.base_words('helmet', key, low, down=True))), plain)
        self.assertEqual(str(d.weak_words('helmet', low, high)), 'энергощит голой базы 35 против 82 у базы, что падает сейчас')
        self.assertEqual(str(d.weak_words('helmet', high, low)), 'слабее базы, что падает сейчас')

    def test_place_words_keep_the_number_of_the_line(self):
        """Амулет «28% увеличение максимума энергетического щита» против «+21 к максимуму энергетического щита» на
        надетом: мера числа строки не считает — слова берут число самой строки («энергощит 28% против +21»), а не
        теряют его («энергощит против +21»)."""
        d = self.desk()
        page = craftplan.page_of(self.cat, d.game.base('Veridical Chain'))
        pl = {'stat': 'es', 'tiers': {'by': 'value', 'barV': 21}, 'vs': 'weaker',
              'text': '28(27-32)% увеличение максимума энергетического щита'}
        self.assertEqual(str(d.place_words(pl, page)), 'энергощит 28% против +21 на надетом')

    def test_a_catch_names_only_outcomes_after_which_the_item_is_kept(self):
        """Поправка 5 ведущей (заход 2): у белой базы шаг «поймать …» называет только строки, с которыми предмет, каким он
        выйдет из шага (одна эта строка, числа — нижние в ступени), ядро не продаёт (Core.sells). Ответ окна «Оставить /
        Продать» с задания 23 — своей мерой (keep_word): шаг на удачу «Оставить» не даёт."""
        whites = [('helmet', item_text('Шлемы', 'Обычный', 'Тиара волшебника', props=['Энергетический щит: 90'])),
                  ('helmet', item_text('Шлемы', 'Обычный', 'Обруч с чётками', props=['Энергетический щит: 35'])),
                  ('weapon', item_text('Скипетры', 'Обычный', 'Гремящий скипетр', props=['Дух: 100'])),
                  ('body', item_text('Нательные доспехи', 'Обычный', 'Нечестивое облачение', props=['Энергетический щит: 171']))]
        named, sold = 0, 0
        for n, (slot, text) in enumerate(whites):
            self.assertTrue(self.app.take_copy(text, ts=600.0 + n))
            white = self.app.copied
            d = self.served()
            key = d.keys[slot]
            step = d.core.answer(slot, key, white).get('step') or {}
            got = d.answer(slot, key, white, 'worse')
            self.assertEqual(got['hold'], d.hold_word(slot, key, white)['kind'], slot)
            sold += got['hold'] == 'sell'
            if step.get('act') != 'catch':
                continue
            core = d.core
            for rec, _g in step['aim']:
                self.assertFalse(core.sells(slot, key, core.outcome(white, rec)), (slot, rec['id']))
                named += 1
        self.assertGreater(named, 0)

    def test_the_base_measure_only_between_bases_of_one_defence(self):
        """Поправка 2 ведущей: мерка голой базы — только между базами одного состава защит; составы разные — о базе
        говорит близость рода к плановому (словами шапки окна), равная близость — молчание; причина остаётся настоящей."""
        d = self.desk()
        self.assertEqual(d.planned_kind('body'), 'int_armour')
        self.assertEqual([d.same_kinds(['int_armour'], ['int_armour']), d.same_kinds(['int_armour'], ['str_int_armour']),
                          d.same_kinds(['int_armour'], ['ring'])], [True, False, True])
        near = d.kind_fact('body', ['int_armour'], ['str_int_armour'])
        self.assertEqual((near[0], str(near[1]), str(near[2])),
                         (1, 'база ближе к плановой: ES · на надетом AR/ES', 'ближе к плановой: ES · на надетом AR/ES'))
        far = d.kind_fact('body', ['str_int_armour'], ['int_armour'])
        self.assertEqual((far[0], str(far[1])), (-1, 'база дальше от плановой: AR/ES · на надетом ES'))
        self.assertEqual(d.kind_fact('body', ['str_armour'], ['dex_armour']), (0, None, None))
        # база слабее той, что падает сейчас, другого состава защит — без чисел энергощита
        self.assertTrue(self.app.take_copy(item_text('Шлемы', 'Обычный', 'Обруч с чётками', props=['Энергетический щит: 35']), ts=650.0))
        low = self.app.copied
        hybrid = max((b for b in self.cat['bases'].values() if b.get('class') == 'Helmet' and 'str_int_armour' in (b.get('tags') or ())),
                     key=lambda b: (b.get('props') or {}).get('energy_shield') or 0)
        self.assertGreater((hybrid.get('props') or {}).get('energy_shield') or 0, 35)
        self.assertEqual(str(d.weak_words('helmet', low, {'base_en': hybrid['name']})), 'слабее базы, что падает сейчас')



# Задание 20: амулет автора (герой 64-го): три префикса и суффикс ловкости — Сохранившаяся ключица кладёт суффикс
AUTHOR_AMULET = '\n'.join([
    'Класс предмета: Амулеты', 'Редкость: Редкий', 'Духовные чётки', 'Амулет с янтарём', '--------', 'Требуется: Уровень 43',
    '--------', 'Уровень предмета: 55', '--------', '{ Собственное свойство — Характеристика }', '+10(10-15) к силе (implicit)',
    '--------', '{ Префикс "Маркизский" (Уровень: 2) }', '+43(43-46) к духу', '{ Префикс "Сверкающий" (Уровень: 4) — Энергетический щит }',
    '+55(52-61) к максимуму энергетического щита', '{ Префикс "Маревый" (Уровень: 3) — Уклонение }', '35(33-38)% увеличение уклонения',
    '{ Суффикс "пантеры" (Уровень: 4) — Характеристика }', '+22(21-24) к ловкости']) + '\n'
ES_STAGES = [dict(STAGES[0], stats=['es', 'life', 'spirit', 'minion_level', 'res_fire', 'res_cold', 'res_lightning', 'res_chaos'])]


def words(x):
    return str(i18n.render(x, 'ru'))


class PerStatTest(DeskCase):
    """Задание 20, Б: исходы шага на удачу — один стат на строку со своим шансом. Строка — каждое имя, которое перечисляет
    текст ступени (тот же стат с двумя видами числа — одна строка), шанс — тем же расчётом ядра (Core.detail) над строками
    цели, что дают это имя; порядок — ступени, внутри — имена, как в тексте. «Улучшение надетого» и блок «КРАФТ» окна —
    из одного источника."""

    def amulet_step(self):
        self.wear(AUTHOR_AMULET)
        d = self.served()
        key = d.keys['amulet']
        used = d.world_item(key, d.worn[key]['item'])
        return d, key, used, d.after_core().answer('amulet', key, used)['step']

    def test_the_author_amulet_goes_one_stat_per_line(self):
        """Амулет автора на учебном герое: Сохранившаяся ключица, четыре ступени — строк семь: ступень «сопротивление всем стихиям,
        огню, молнии или холоду от 6%» — четыре строки, по одной на стихию. У кости вариантов три: сумма строк ступени больше
        шанса ступени — так и есть, суммы на экране нет."""
        d, key, used, s = self.amulet_step()
        self.assertEqual((s['act'], s['side']), ('bone', 'S'))
        lines = d.stat_lines(s, 'amulet', key, used, d.after_core())
        self.assertEqual([(words(x['text']), words(x['odds'])) for x in d.said_lines(lines)], [
            ('поймать уровень умений приспешников от +1', '3,7%'),
            ('или сопротивление всем стихиям от 6%', '12%'), ('или сопротивление огню от 6%', '24%'),
            ('или сопротивление молнии от 6%', '24%'),
            ('или сопротивление холоду от 6%', '24%'), ('или сопротивление всем стихиям от 3%', '3,9%'),
            ('или сопротивление хаосу от 4%', '3,9%')])
        self.assertEqual([x['top'] for x in lines], [True] + [False] * 6)
        # строка с одним именем на ступень — шанс ступени; у ступени из нескольких имён — Core.detail над строками цели
        # этого стата (здесь отбор по статам игры в строке, не по имени)
        band = {b[0:1] + ((b[3] if len(b) > 3 else 0),): b[2] for b in s['by']}
        self.assertAlmostEqual(lines[0]['p'], band[(1, 0)])
        self.assertAlmostEqual(lines[6]['p'], band[(3, 0)])
        two = d.band_lines(s, 1, tier=2)
        ids = lambda rec: {x[0] for x in rec.get('st') or ()}             # noqa: E731
        for x, game_id in zip(lines[1:5], ('base_resist_all_elements_%', 'base_fire_damage_resistance_%',
                                            'base_lightning_damage_resistance_%', 'base_cold_damage_resistance_%')):
            s2 = {k: v for k, v in s.items() if k not in ('by', 'pTop', 'p0', 'p2', 'bySide', 'simpler', 'later')}
            s2['aim'] = [m for m in two if ids(m[0]) == {game_id}]
            self.assertAlmostEqual(x['p'], d.after_core().detail(s2, 'amulet', key, used)['by'][0][2])
        self.assertGreater(sum(x['p'] for x in lines[1:5]), band[(1, 2)])

    def test_the_page_and_the_window_read_the_same_lines(self):
        """«Улучшение надетого» (upgrade.lines) и блок «КРАФТ» окна надетому — те же строки: в окне первая — под подписью
        «поймать», остальные — «или …» со своим шансом, ниже верхней ступени — серым; строки «проще» нет (задание 39)."""
        d, key, used, s = self.amulet_step()
        d.icons = set(d.icons or ()) | {'cur-omenonabyssrerolloptions'}       # задание 41: значок строки «＋»
        u = d.upgrade_of('amulet')
        page = [(words(x['text']), words(x['odds'])) for x in u['lines']]
        self.assertEqual(len(page), 7)
        rows = d.answer('amulet', key, d.worn[key]['item'], 'worn')['rows']
        got = [((words(r['label']) + ' ' if r.get('label') else '') + words(r['text']), words(r['odds'] or ''), bool(r.get('mut')))
               for r in rows[:7]]
        self.assertEqual([(t, o) for t, o, _m in got], page)
        self.assertEqual([m for _t, _o, m in got], [False] + [True] * 6)
        # задание 28, В: за исходами — строка предзнаменования отголосков Бездны; «проще» нет (задание 39); задание 41:
        # только название и шанс с ним, значок — icons (страница рисует строку ингредиентом)
        self.assertEqual((rows[7]['label'], PAIR.sub('', words(rows[7]['text']))), ('＋', 'Предзнаменование отголосков Бездны'))
        self.assertEqual([x['icon'] for x in rows[7]['icons']], ['cur-omenonabyssrerolloptions'])
        self.assertNotIn('проще', [words(r.get('label') or '') for r in rows])
        # место строки в списке — по шансу шага целиком
        self.assertEqual(u['p'], craftdesk.shown(s['p']))


class PerStatEsTest(DeskCase):
    """Задание 20, Б: один стат с двумя видами числа — одна строка («энергетический щит от +42 или от 56%»); руна на место
    руны — отдельным полем swap, фразу клеит страница."""
    stages = ES_STAGES

    def test_one_stat_in_two_number_kinds_is_one_line(self):
        c = self.cat
        # суффиксы полны: Сфера возвышения ложится в префикс без предзнаменования (задание 43: при цели на обеих свободных
        # сторонах шаг — без стороны)
        self.assertTrue(self.app.take_copy(item_text('Сапоги', 'Редкий', 'Проба', 'Сетчатые сандалии', props=['Энергетический щит: 30'],
                                                     ilvl=72, mods=[mod_text(c, 'FireResist5'), mod_text(c, 'ColdResist5'),
                                                                    mod_text(c, 'LightningResist5')]), ts=500.0))
        item = self.app.copied
        d = self.served()
        key = d.keys['boots']
        s = next(x for x in d.core.steps('boots', key, item, item, True) if x['act'] == 'exalt' and x.get('side') == 'P')
        s = d.core.detail(dict(s), 'boots', key, item)
        lines = d.stat_lines(s, 'boots', key, item, d.core)
        self.assertEqual([(words(x['text']), words(x['odds'])) for x in d.said_lines(lines)][:1],
                         [('поймать энергетический щит от +42 или от 56%', '32%')])
        self.assertAlmostEqual(lines[0]['p'], s['by'][0][2])

    def test_omen_odds_are_the_step_odds(self):
        """Предзнаменование стороны — числами шага: шанс с ним и без него — верхней ступени цели шага (К2 ведущей к заданию
        28: предзнаменование действует на весь бросок, игрок читает строку как шанс шага; прежде — цели первой строки
        исходов, поправка ведущей 1). «Проще» и «позже» — о цели первой строки, как было."""
        c = self.cat
        self.assertTrue(self.app.take_copy(item_text('Сапоги', 'Редкий', 'Проба', 'Сетчатые сандалии', props=['Энергетический щит: 30'],
                                                     ilvl=72, mods=[mod_text(c, 'FireResist5'), mod_text(c, 'ColdResist5')]), ts=500.0))
        item = self.app.copied
        d = self.desk()
        key = d.keys['boots']
        real = craftdesk.craftcore.Core.aim

        def aim(core, slot, key_, it, side, *a, **k):
            # задание 43: предзнаменование стороны — только когда у другой свободной стороны цели нет; здесь цель суффикса у
            # возвышения убрана подменой (у этих сапог она есть — тогда шаг один, без предзнаменования)
            got = real(core, slot, key_, it, side, *a, **k)
            return [] if k.get('act') == 'exalt' and side == 'S' else got
        with mock.patch.object(craftdesk.craftcore.Core, 'aim', aim):
            s = next(x for x in d.core.steps('boots', key, item, item, True) if x['act'] == 'exalt' and x.get('side') == 'P')
        s = d.core.detail(dict(s), 'boots', key, item)
        band = d.omens(s)
        self.assertEqual(len(band), 1)
        self.assertEqual((words(band[0]['odds']), words(band[0]['odds0'])),
                         (words(craftdesk.luck_words(s['pTop'])), words(craftdesk.luck_words(s['p0']))))

    def test_a_rune_over_a_rune_gives_its_parts(self):
        """Ратное облачение героя, на нём надеты ещё сапоги и перчатки со здоровьем и сопротивлениями: «Нужды» отдают
        облачению Большую руну ледника на место Руны ледника. Ядро называет облачению шаг — первым он, замена — «потом»
        после его строк (задание 6): upgrade.after со swap {tool, out}; tool — как было (окно называет шаг той же фразой),
        исход — итог и «наверняка» (строкой «потом», как в окне: без подписи «даёт»)."""
        c = self.cat
        self.wear(item_text('Сапоги', 'Редкий', 'Проба', 'Сетчатые сандалии', props=['Энергетический щит: 30'], ilvl=72,
                            mods=[mod_text(c, 'IncreasedLife5'), mod_text(c, 'FireResist5'), mod_text(c, 'ColdResist5')]))
        self.wear(item_text('Перчатки', 'Редкий', 'Проба', 'Старинные манжеты', props=['Энергетический щит: 20'], ilvl=72,
                            mods=[mod_text(c, 'IncreasedLife5'), mod_text(c, 'FireResist5')]))
        d = self.served()
        u = d.upgrade_of('body')
        self.assertIsNone(u['swap'])
        after = u['after']
        self.assertEqual({k: PAIR.sub('', words(v)) for k, v in after['swap'].items()},
                         {'tool': 'Большая руна ледника', 'out': 'Руна ледника'})
        self.assertEqual(PAIR.sub('', words(after['tool'])), 'Большая руна ледника на место «Руна ледника»')
        self.assertEqual([re.sub(r'\d+', 'N', words(x['text'])) for x in after['lines']], ['выживаемость +N%', 'холод N → N%'])
        was, now = (int(x) for x in re.findall(r'\d+', words(after['lines'][1]['text'])))
        self.assertEqual((now - was, words(after['lines'][0]['odds'])), (4, 'наверняка'))

    def test_upgrade_lines_are_the_window_lines(self):
        """Задание 33, А.5: строки «Улучшения надетого» — те же, что у окна надетого (outcome_lines — одна функция с
        why_rows): глагол подписи окна — в тексте («поймать …», «даёт …»), ступени ниже верхней — приглушённо (mut); у
        верного шага — «даёт» и «наверняка», его ступени ниже — приглушённо."""
        d = self.desk()
        lines = [{'text': 'дух от 23%', 'odds': '25%', 'top': True, 'word': 'first'},
                 {'text': 'урон союзников в присутствии от 55%', 'odds': '13%', 'top': False, 'word': 'or'},
                 {'text': 'сопротивление огню от 6%', 'odds': '9%', 'top': True, 'word': 'bare'}]
        s = {'act': 'bone', 'aim': 'дух от 23%', 'p': 0.25}
        row = {'aim': 'дух от 23%', 'odds': '25%'}
        got = d.page_lines(d.outcome_lines(row, s, lines))
        self.assertEqual([(words(x['text']), words(x['odds']), bool(x.get('mut'))) for x in got],
                         [('поймать дух от 23%', '25%', False), ('или урон союзников в присутствии от 55%', '13%', True),
                          ('сопротивление огню от 6%', '9%', False)])
        sure = {'act': 'essence', 'sure': True, 'aim': 'x'}
        got = d.page_lines(d.outcome_lines({'aim': 'сопротивление огню +31–35%', 'odds': 'наверняка'}, sure, []))
        self.assertEqual([(words(x['text']), words(x['odds']), bool(x.get('mut'))) for x in got],
                         [('даёт сопротивление огню +31–35%', 'наверняка', False)])
        # окно — те же строки, подпись отдельно
        with mock.patch.object(craftdesk.Desk, 'later_of', lambda *a: None), \
                mock.patch.object(craftdesk.Desk, 'own_of', staticmethod(lambda *a: None)):
            win = d.why_rows(dict(row, tool='x', price=None), s, lines=lines)
        self.assertEqual([(words(r['label']), words(r['text']), words(r['odds']), bool(r.get('mut'))) for r in win],
                         [('поймать', 'дух от 23%', '25%', False), ('', 'или урон союзников в присутствии от 55%', '13%', True),
                          ('', 'сопротивление огню от 6%', '9%', False)])


class PerStatSidesTest(DeskCase):
    """Задание 20, ответ ведущей 1 (03.12): кость без предзнаменования стороны (оно ещё не падает), ступень на обеих
    сторонах — строки по одному стату без слов «префикс:» / «суффикс:»; имена — по стороне, как их называет текст стороны
    («сопротивление всем стихиям» — своей строкой, а не внутри «огню»); порядок — по важности (order_key), а не «сначала
    префикс»; одно имя на обеих сторонах — одна строка, шанс — по строкам цели обеих сторон вместе."""
    stages = ES_STAGES

    def step(self):
        c = self.cat
        self.assertTrue(self.app.take_copy(amulet_text([mod_text(c, 'IncreasedAccuracy5', 135), mod_text(c, 'Dexterity5')], ilvl=30),
                                           ts=500.0))
        item = self.app.copied
        d = self.served()
        d.ilvl = 28                 # предметы падают 28-го уровня: предзнаменований стороны ещё нет
        key = d.keys['amulet']
        s = next(x for x in d.core.steps('amulet', key, item, item, True) if x['act'] == 'bone' and x.get('side') is None)
        return d, key, item, d.core.detail(dict(s), 'amulet', key, item)

    def test_a_band_on_both_sides_goes_one_stat_per_line(self):
        d, key, item, s = self.step()
        n, b = next((n, b) for n, b in enumerate(s['by']) if len({r.get('side') for r, _g in d.band_lines(s, b[0], tier=b[3])}) > 1)
        lines, groups = d.band_groups(s, b[0], b[3])
        names = [words(craftdesk.either_words(*d.one_name(nm, lo))) for nm, lo, _k in groups]
        self.assertIn('сопротивление всем стихиям от 3%', names)
        self.assertEqual(len(names), len(set(names)))
        # по важности: лучшая строка цели каждого имени — не хуже лучшей строки следующего
        keyed = lambda rec: (tuple(rec.get('fams') or ()), tuple(x[0] for x in rec.get('st') or ()))       # noqa: E731
        ranks = [min(d.core.order_key(g) for r, g in lines if keyed(r) in want) for _nm, _lo, want in groups]
        self.assertEqual(ranks, sorted(ranks))
        said = [words(x['text']) for x in d.said_lines(d.stat_lines(s, 'amulet', key, item, d.core))]
        self.assertFalse([x for x in said if 'префикс' in x or 'суффикс' in x], said)
        self.assertEqual(said[0], 'поймать дух от +30')

    def test_one_name_on_both_sides_is_one_line(self):
        """Строка суффикса с тем же именем на префиксе (подставная: её нет в наборе предмета, вклад в шанс — 0) — одна
        строка того же имени и шанса, а не две."""
        d, key, item, s = self.step()
        n, b = next((n, b) for n, b in enumerate(s['by']) if len({r.get('side') for r, _g in d.band_lines(s, b[0], tier=b[3])}) > 1)
        rec, g = next((r, g) for r, g in d.band_lines(s, b[0], 'S', b[3]) if g.get('stats') == ['res_cold'])
        twin = dict(rec, side='P', id=rec['id'] + 'Twin', fams=['Twin'] + list(rec.get('fams') or ()))
        s2 = dict(s, aim=list(s['aim']) + [(twin, g)])
        before = [x for x in d.stat_lines(s, 'amulet', key, item, d.core) if 'холоду' in words(x['text'])]
        after = [x for x in d.stat_lines(s2, 'amulet', key, item, d.core) if 'холоду' in words(x['text'])]
        self.assertEqual(len(after), 1)
        self.assertEqual(words(after[0]['text']), words(before[0]['text']))
        self.assertAlmostEqual(after[0]['p'], before[0]['p'])


class PerStatFollowUpTest(DeskCase):
    """Задание 20, поправки ведущей (03.12): 1) числа «проще» и «позже» — о той же цели, что первая строка исходов («поймать
    …»: первое имя верхней ступени), тем же Core.detail над её строками цели с другой ступенью средства; показывать ли их —
    по шагу, как было; 2) «Верстак» — те же строки исходов по одному стату, «проще» / «позже» — по 1; клетки шести мест —
    как были. Задание 39: строки «проще» нет нигде — «позже» осталось."""

    def ring(self):
        c = self.cat
        ring = ring_text('Кольцо с лазуритом', '+25(20-30) к максимуму маны', 'Волшебный', mods=[mod_text(c, 'IncreasedAccuracy5', 135)])
        self.assertTrue(self.app.take_copy(ring, ts=300.0))
        return self.app.copied

    def test_simpler_is_counted_not_shown(self):
        """Синее кольцо (заход 8): «поймать сопротивление огню от 36% — 6,7%» и три «или». Задание 39:
        строки «проще» нет — младшую ступень ядро считает, как было (той же цели, что первая строка, Большой сферой
        усиления — 3,4%, всей верхней ступени — 13%), окно её не показывает."""
        item = self.ring()
        d = self.served()
        key = d.keys['ring']
        s = d.core.answer('ring', key, item)['step']
        lines = d.stat_lines(s, 'ring', key, item, d.core)
        own = lines[0]['own']
        self.assertIsNotNone(own)
        self.assertEqual((words(craftdesk.luck_words(own['simpler']['p'])), words(craftdesk.luck_words(s['simpler']['p']))),
                         ('3,4%', '13%'))
        a = d.answer('ring', key, item, None)
        self.assertNotIn('проще', [words(r.get('label') or '') for r in a['rows']])
        self.assertEqual([(words(r['label']), words(r['text']), words(r['odds'])) for r in a['rows'][:2]],
                         [('поймать', 'сопротивление огню от 36%', '6,7%'), ('', 'или сопротивление всем стихиям от 15%', '5,4%')])

    def test_later_reads_the_first_line_target(self):
        """«Позже» (поправки ведущей 1 и 3): и число, и «заметно сильнее» — о той же цели, что первая строка (own): сапоги
        героя 23-го — Большая сфера возвышения сильнее всей цели шага (80% против 69%), а для «здоровье от +10» слабее (20%
        против 23%) — строки «позже» нет; кольцо 1 героя 79-го — для первой цели сильнее (10% → 14%) — строка есть, число
        её; одно имя в верхней ступени (амулет автора) — own нет: шаг, как было."""
        d = self.served()
        s = {'act': 'exalt', 'p': 0.69, 'later': {'name': 'Greater Exalted Orb', 'p': 0.80, 'drop': 74}}
        self.assertEqual(words(d.later_of(s)['odds']), '80%')
        self.assertIsNone(d.later_of(s, {'pTop': 0.23, 'p': 0.69, 'later': {'name': 'Greater Exalted Orb', 'p': 0.20}}))
        ring = {'act': 'bone', 'p': 0.307, 'later': {'name': 'Ancient Collarbone', 'p': 0.296, 'drop': 74}}
        self.assertIsNone(d.later_of(ring))
        self.assertEqual(words(d.later_of(ring, {'pTop': 0.102, 'p': 0.307, 'later': {'p': 0.138}})['odds']), '14%')
        self.assertEqual(words(d.later_of(s, d.own_of(s, [{'own': None}]))['odds']), '80%')

    def test_the_workbench_reads_the_same_lines(self):
        """«Верстак» с тем же кольцом: строки исходов — те же, что в окне (по одному стату со своим шансом; верхняя
        ступень — без серого); поля simpler нет (задание 39); клетка шага на «Верстаке» — прежняя цель ступени и её шанс."""
        item = self.ring()
        d = self.served()
        key = d.keys['ring']
        card = d.table_card(item, [{'slot': 'ring'}])
        st = card['step']
        a = d.answer('ring', key, item, None)
        win = [(words(r['label']) + ' ' if r.get('label') else '') + words(r['text']) for r in a['rows'][:4]]
        self.assertEqual([words(x['text']) for x in st['lines']], win)
        self.assertEqual([words(x['odds']) for x in st['lines']], [words(r['odds']) for r in a['rows'][:4]])
        self.assertEqual([x['top'] for x in st['lines']], [True] * 4)
        self.assertNotIn('simpler', st)                     # задание 39: строки «проще» на «Верстаке» нет
        now = [c for side in card['cells'].values() for c in side if c['kind'] == 'now']
        self.assertEqual([(words(c['text']), words(c['odds'])) for c in now], [(words(st['cell'] or st['aim']), words(st['odds']))])
        html = (Path(server.__file__).resolve().parent / 'static' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('const lines = s.lines || [], first = lines[0];', html)


# --- Задание 21, части Б и В: «Нужды» читаются, герой с «Иммунитетом к хаосу» (часть А, «Поиск», приостановлена ведущей) ---

CI = 'passive_keystone_chaos_inoculation'


class NeedsReadTest(DeskCase):
    """Задание 21, Б: средство «Нужд» называет надетый предмет, на который встаёт, — рисунком и базой (on), а не слотом;
    новый предмет — без on (страница пишет «новый предмет: <слот>», как было). Прежние поля строки — без перемен."""

    def test_a_fix_names_the_worn_item(self):
        d = self.desk()
        fixes = [f for r in d.needs() for f in r['fixes']]
        got = [(f['what'], str(f['where']), PAIR.sub('', str((f.get('on') or {}).get('name') or '')), bool((f.get('on') or {}).get('icon')))
               for f in fixes]
        self.assertEqual([x[:3] for x in got], [('essence', 'Шлем', 'Тиара волшебника'), ('new', 'Пояс', ''), ('new', 'Кольцо', '')])
        for f in fixes:
            self.assertTrue({'what', 'tool', 'where', 'key', 'stat', 'lo', 'hi', 'icons'} <= set(f))

    def test_the_page_names_the_worn_item(self):
        """Страница: строка средства — «средство → [рисунок] надетый предмет · +N», без «синий предмет:» и «свободное
        гнездо:»; руна на место руны — без «на место «…»» (оно в «Улучшении надетого»); слева под полосой одной строкой
        «N из M · не хватает K»."""
        html = (Path(craftdesk.__file__).resolve().parent / 'static' / 'index.html').read_text(encoding='utf-8')
        i = html.index('  function needs() {')
        js = html[i:html.index('\n  function ', i + 10)]
        self.assertIn("f.on ? pic(f.on.icon, 'cr-ri') + h(short(f.on.name))", js)
        for gone in ("T('синий предмет: {0}'", "T('свободное гнездо: {0}'", 'around(tool, f.out)'):
            self.assertNotIn(gone, js)
        self.assertIn('<span class="num"><span class="nw">${h(T(\'{0} из {1}\', n.total, n.cap))}</span> · <b class="lack">', js)


class ChaosInoculationTest(DeskCase):
    """Задание 21, В (находка сессии «Боссы в программе»): «Иммунитет к хаосу» взят — здоровье героя в модели равно
    числу строки узла из данных игры («Maximum Life is 1»), как в игре; крафт здоровье больше не ищет (снято со
    списков слотов), сопротивление хаосу — «не закрывать». До узла — прежние числа."""
    slots = RINGS
    stages = ES_STAGES

    def take(self):
        self.app.run.events.append({'type': 'passive', 'id': CI, 'op': 'take', 'ts': max(e['ts'] for e in self.app.run.events) + 1})

    def test_life_is_the_node_number(self):
        d = self.served()
        before = d.totals()[0]
        self.assertGreater(before['life'], 1)
        self.assertIn('life', d.core.want_of('body'))
        lines = self.app.tree_lines().get(CI)
        lines = lines.get('text') if isinstance(lines, dict) else lines
        self.assertIn('Maximum Life is 1', lines)
        self.take()
        d = self.served()
        after = d.totals()[0]
        self.assertEqual(after['life'], 1)
        self.assertEqual(after['es'], before['es'])
        self.assertFalse([s['id'] for s in d.at['slots'] if 'life' in d.core.want_of(s['id'])])
        self.assertEqual({r['id']: r for r in d.needs()}['res_chaos']['state'], 'moot')


class OneGroupTest(DeskCase):
    """Щит складывается, а броню план поставил в «если остальное равно»: живучесть у героя одна, и место у них одно (herostats.pool_rows)."""
    stages = [dict(STAGES[0], slotStats={'body': {'order': ['spirit'], 'sum': ['es'], 'tie': ['armour', 'mana']},
                                         'helmet': {'order': ['spirit'], 'sum': ['mana'], 'tie': ['armour']}})]

    def test_the_place_of_the_defence(self):
        lv = [self.served().core.levels(slot) for slot in ('body', 'helmet')]
        self.assertEqual([x['armour'] - x['mana'] for x in lv], [-1, 1])
        self.assertEqual((lv[0]['armour'], lv[0]['spirit']), (lv[0]['es'], 0))


class OnePoolTest(DeskCase):
    """Запас героя один — здоровье и энергощит (toughness.POOL). Список слота назвал одно — сравнение считает и другое, и «Крафт» его ищет
    (herostats.pool_rows): строка «Поиска», цель шага и «лучше» — об одном. План, чьё дерево здоровье отменит, — без него (DeskCase.tree:
    все прочие проверки)."""
    slots = RINGS
    plan_tree = {'phases': [{'id': 'maps', 'name': 'Карты', 'nodes': []}]}

    def setUp(self):
        super().setUp()
        self.d = self.served()

    def test_it_is_sought_where_the_list_names_its_pair(self):
        """Здоровье — сразу за щитом и той же важности. Узел взят — здоровья у героя нет, и искать его незачем."""
        c = self.d.core
        want = c.want_of('body')
        self.assertEqual((want[want.index('es') + 1], c.levels('body')['life']), ('life', c.levels('body')['es']))
        self.assertIn('base_maximum_life', c.reach)
        ChaosInoculationTest.take(self)
        self.assertNotIn('life', self.served().core.want_of('body'))

    def test_a_line_of_life_is_worth_what_the_comparison_says(self):
        """Шлем со свободными местами: полезные префиксы — щит и здоровье, и с каждым сравнение говорит «лучше»; цель шага называет оба."""
        self.wear(HELM4, 'helmet')
        d = self.served()
        key = d.keys['helmet']
        item = d.worn[key]['item']
        lines = [(r, g) for r, g in d.core.side_lines('helmet', key, item, 'P') if g['cls'] == 1]
        self.assertEqual({x for _r, g in lines for x in g['stats']}, {'es', 'life'})
        for rec, _g in lines:
            res = herostats.compare(self.cat, d.at, 'helmet', key, craftdesk.with_rec(self.cat, item, rec), dict(d.worn), d.extra, d.ilvl, 'ru', hero=d.hero,
                                    prep={'plain': True})
            self.assertEqual(res['verdict'], 'better', rec['id'])
        why = str(d.answer('helmet', key, item, 'worn')['why'])
        self.assertTrue('здоровье от +' in why and 'энергетический щит от +' in why, why)

    def test_the_search_names_it_and_every_line_holds(self):
        """«Поиск» пояса называет здоровье числом, шлема (на герое — со здоровьем) — в паре строк (названы обе); любой предмет под эти слова лучше надетого."""
        self.lift_the_helm()
        self.d = self.served()
        rows = find_rows(self, self.d)
        belt = rows['belt']['find']
        self.assertTrue([x for x in belt['lines'] if x['kind'] == 'cond' and words(x['text']).startswith('здоровье от +')], find_texts(belt))
        for slot in ('belt', 'helmet'):
            bad, seen = FindTest.holds(self, self.d, slot, rows[slot]['find'])
            self.assertEqual((bad, seen > 10), ([], True), slot)
        pairs = [x for x in rows['helmet']['find']['lines'] if x['kind'] == 'pair']
        self.assertIn('здоровье от +40', [words(x['a']) for x in pairs])
        self.assertTrue(all(words(x[k]).strip() for x in pairs for k in 'ab'), pairs)

    base = lambda self, *a: FindTest.base(self, *a)         # noqa: E731 — им пользуется FindTest.holds


# --- Сборка 93 (задание 22, п. Г): что искать — только базы, что падают обычным предметом --------------------------

def class_bases(cat, cls, kind):
    """Базы класса и рода, как их даёт период слота (craftplan._period): с названием, без наград и рунокованых."""
    return [b for b in cat['bases'].values() if b.get('class') == cls and b.get('name') and kind in (b.get('tags') or ())
            and not {'demigods', 'runeforged'} & set(b.get('tags') or ())]


class DropsTest(NewDeskCase):
    """Признак каталога drop (catalog/extra/drops.json, poe2wiki 03.12.2026, блок post — список GGG к 1.0): что искать —
    ОДНО место, Desk.searchable, только базы с «n». Лучшая база, любая база, новая база, белая база слота и новый предмет
    «Нужд» берут базы из него. Надетое на базе, что не падает, меряется как раньше. Проверки фактов данных — на текущих
    данных игры 1.0 (NewDeskCase): каталог 1.0.0.2-early от 12.12.2026 02:01, базы 1.0 — catalog/dat_items.py (таблицы
    BaseItemTypes и ArmourTypes игры 1.0.0.2)."""

    def test_the_best_base_always_drops(self):
        """Ни на одном уровне предметов 1–82, ни у одного класса и рода защиты, ни по одной защите «лучшая база»
        (Desk.best_base над базами Desk.searchable) не называет базу без признака «падает»."""
        d = self.desk()
        cat = d.cat
        kinds = sorted({t for b in cat['bases'].values() for t in b.get('tags') or () if t.endswith('_armour')})
        sids = [sid for sid, st in d.table.items() if st.get('prop') in ('energy_shield', 'armour', 'evasion')]
        self.assertEqual(len(sids), 3)
        seen = 0
        # классы баз с защитой в 1.0 — щит теперь CrestShield, Targe, TowerShield, Buckler (класса Shield нет)
        classes = ('Helmet', 'Body Armour', 'Gloves', 'Boots', 'CrestShield', 'Targe', 'TowerShield', 'Buckler', 'Focus')
        self.assertEqual(sorted({b['class'] for b in cat['bases'].values() if any(t.endswith('_armour') for t in b.get('tags') or ())}),
                         sorted(classes))
        for cls in classes:
            for kind in kinds:
                pool = d.searchable(class_bases(cat, cls, kind))
                for sid in sids:
                    for lvl in range(1, 83):
                        b, _v = d.best_base(pool, sid, lvl)
                        if b is not None:
                            self.assertEqual(b.get('drop'), 'n', (cls, kind, sid, lvl, b['name']))
                            seen += 1
        self.assertGreater(seen, 2000)

    def test_the_authors_three_bases_at_65(self):
        """Герой автора на предметах 65-го. В 0.5.5 «Гербовый щит божества», «Тиару волшебника» и «Украшенные перчатки»
        обычным предметом было не найти — правило называло базы с тем же энергощитом, что падали («Intricate Crest
        Shield», «Skycrown Tiara», «Grim Gloves»; уровень 65, энергощит 31 / 90 / 45). В 1.0 эти три базы падают (список
        GGG «Full Release Item Filter Information», catalog/extra/drops.json, блок post), но по таблицам игры 1.0.0.2 это
        ряд 61-го уровня с энергощитом ниже — 29 / 86 / 43, щит — класс CrestShield (каталог 12.12.2026 02:01). Правило
        называет их на 61–64-м, а на 65-м — базы 65-го ряда с бóльшим энергощитом: те падают по-прежнему и дают столько же."""
        d = self.desk()
        best = lambda cls, kind, lvl: d.best_base(d.searchable(class_bases(d.cat, cls, kind)), 'es', lvl)  # noqa: E731
        at = lambda lvl: [(b['name'], v) for b, v in (best('CrestShield', 'str_int_armour', lvl), best('Helmet', 'int_armour', lvl),  # noqa: E731
                                                       best('Gloves', 'int_armour', lvl))]
        self.assertEqual(at(65), [('Intricate Crest Shield', 31), ('Skycrown Tiara', 90), ('Grim Gloves', 45)])
        self.assertEqual(at(61), [('Deified Crest Shield', 29), ('Magus Tiara', 86), ('Adorned Gloves', 43)])
        base = {b['name']: b for b in d.cat['bases'].values()}
        self.assertEqual([(base[n]['class'], base[n]['level'], base[n]['props']['energy_shield'])
                          for n in ('Deified Crest Shield', 'Magus Tiara', 'Adorned Gloves')],
                         [('CrestShield', 61, 29), ('Helmet', 61, 86), ('Gloves', 61, 43)])
        flag = {b['name']: b.get('drop') for b in d.cat['bases'].values()}
        self.assertEqual([flag[n] for n in ('Deified Crest Shield', 'Magus Tiara', 'Adorned Gloves',
                                            'Intricate Crest Shield', 'Skycrown Tiara', 'Grim Gloves')], ['n'] * 6)
        rule = json.loads((Path(craftdesk.__file__).resolve().parent.parent / 'catalog' / 'extra' / 'drops.json').read_text(encoding='utf-8'))
        was = {k.rsplit('/', 1)[-1]: v[0] for k, v in rule['post']['set'].items()}
        self.assertEqual([was['FourShieldStrInt11'], was['FourHelmetInt11'], was['FourGlovesInt8']], ['-', 'd', '-'])

    def test_the_slot_searches_only_dropping_bases(self):
        """Строки слотов: базы слота (slot_base) — только падающие; надетая синяя «Тиара волшебника» меряется и на
        базе, что не падает (так было в 0.5.5; в 1.0 она падает — признак на время проверки ставится прежним) — у окна
        есть ответ надетому. Каждая запись правила — база каталога."""
        d = self.served()
        for s in d.at['slots']:
            sb = d.slot_base(s['id'])
            if sb:
                self.assertEqual({b.get('drop') for b in sb['bases']}, {'n'}, s['id'])
                self.assertEqual(sb['base'].get('drop'), 'n', s['id'])
        key = d.keys['helmet']
        item = d.worn[key]['item']
        tiara = next(b for b in d.cat['bases'].values() if b.get('name') == 'Magus Tiara')
        self.assertEqual((item['base_en'], tiara['drop']), ('Magus Tiara', 'n'))
        tiara['drop'] = 'd'
        try:
            self.assertIsNotNone(d.answer('helmet', key, item, 'worn'))
        finally:
            tiara['drop'] = 'n'
        rule = json.loads((Path(craftdesk.__file__).resolve().parent.parent / 'catalog' / 'extra' / 'drops.json').read_text(encoding='utf-8'))
        keys = set(d.cat['bases'])
        # записи только таблицы игры 1.0 (блок post: «новая запись таблицы игры», работа «Щиты 1.0», 12.12.2026) — базы
        # каталога 1.0, в каталоге 0.5.5.10 этой проверки их нет
        fresh = {k for k, v in ((rule.get('post') or {}).get('set') or {}).items() if v[0] == '-' and 'новая запись' in v[3]}
        self.assertFalse([k for k in rule['flags'] if k not in keys and k not in fresh])

    def test_a_catalog_without_the_flag_keeps_the_old_rule(self):
        """Каталог без признака (учебный или прежней версии) — как было: без баз, что бывают только уникальным предметом
        (путь «…Unique1»)."""
        d = self.desk()
        cat = d.cat
        pool = class_bases(cat, 'Body Armour', 'str_int_armour')
        uniq = [cat['bases'][k] for k in cat['bases'] if re.search('Unique[0-9]*$', k) and cat['bases'][k] in pool]
        self.assertTrue(uniq)
        saved = {k: b.pop('drop') for k, b in cat['bases'].items() if 'drop' in b}
        cat.pop('_drops', None)
        try:
            got = d.searchable(pool)
            self.assertFalse([b for b in got if any(b is u for u in uniq)])
            self.assertEqual(len(got), len(pool) - len(uniq))
        finally:
            for k, x in saved.items():
                cat['bases'][k]['drop'] = x
            cat.pop('_drops', None)


# --- Задание 22: «Поиск экипировки» ищет предмет целиком ----------------------------------------------------------

def find_rows(case, d):
    """Строки слотов страницы «Крафт» (поле slots ответа /api/craft) по слоту."""
    return {r['slot']: r for g in d.slots(itemcopy.slot_rows(case.app.view())).values() for r in g}


def find_texts(f):
    """Все слова строки «Поиска» (строки и серые) — словами страницы."""
    out = []
    for x in (f.get('lines') or []) + (f.get('grey') or []):
        for k in ('text', 'a', 'b', 'odds'):
            if x.get(k):
                out.append(words(x[k]))
        out += [words(n) for n in x.get('names') or ()]
    return out


class FindTest(DeskCase):
    """Задание 22: строка «Поиска» — найденный синий предмет (белая база с собственным свойством нижним числом, префикс и
    суффикс обычного набора уровня нижними числами) против надетого ответом сравнения программы (Core.versus — та же мера,
    что у шапки окна). Герой тестов: кольцо 2 — волшебное с топазом и огнём; перчатки, сапоги, пояс, амулет пусты."""
    slots = RINGS
    stages = LIST_STAGES

    def setUp(self):
        super().setUp()
        self.wear(ring_text('Кольцо с топазом', '+25(20-30)% к сопротивлению молнии', rarity='Волшебный',
                            mods=[mod_text(self.cat, 'FireResist4')], name='Проба'), 'ring2')
        # энергощита на доспехе столько, что белая база героя не живучее: иначе она «наверняка», и искать нечего
        self.wear(item_text('Нательные доспехи', 'Редкий', 'Сумрачная броня', 'Ратное облачение', ilvl=72,
                            props=['Броня: 150', 'Энергетический щит: 100'],
                            extra=[['Гнезда: S S'], ['+14% к сопротивлению холоду (rune)']],
                            mods=[mod_text(self.cat, 'IncreasedSpirit2', 36), mod_text(self.cat, 'IncreasedLife5'),
                                  mod_text(self.cat, 'ColdResist4', 23)]))

    def base(self, d, slot, base_en=None):
        """(место, надетое, белая база нижним числом, страница весов) слота — как их берёт Desk._find."""
        key = d.keys[slot]
        sb = d.slot_base(slot)
        base_en = base_en or sb['base']['name']
        return key, (d.worn.get(key) or {}).get('item'), d.white_of(base_en), craftplan.page_of(d.cat, d.game.base(base_en)) or sb['page']

    def seen(self, d, slot, base_en=None):
        """(счёт «Поиска» базы, место, надетое, белая база, «лучше надетого» мерой окна) — «Поиск» судит находку, как окно F2."""
        key, worn, white, page = FindTest.base(self, d, slot, base_en)
        f = d.for_found(slot, key, white)
        return f.found(slot, key, worn, white, page), key, worn, white, lambda it: f.core.versus(slot, key, it, worn)

    def test_a_property_passes_from_its_number(self):
        """П. 3.3: свойство само по себе — порогом по ЧИСЛУ: предмет с числом порога лучше надетого, с числом на единицу
        меньше (такой бросок бывает) — нет."""
        d, seen = self.served(), {}
        for slot, base_en in (('body', None), ('ring2', 'Ruby Ring'), ('ring2', 'Sapphire Ring')):
            r, _key, _worn, white, said = self.seen(d, slot, base_en)
            blue = dict(white, rarity='magic')
            for _share, _side, g, thr, _first in r['singles']:
                if thr is None:
                    continue
                top = g[-1]
                at = lambda v: craftdesk.with_rec(d.cat, blue, dict(top, st=[[top['st'][0][0], v, v]]), None, low=True)  # noqa: E731,B023
                self.assertEqual(said(at(thr)), 'better', top['id'])
                if any(m['st'][0][1] <= thr - 1 <= m['st'][0][2] for m in g):
                    self.assertNotEqual(said(at(thr - 1)), 'better', top['id'])
                    seen[slot] = seen.get(slot, 0) + 1
        self.assertTrue(seen.get('body', 0) > 2 and seen.get('ring2', 0) > 1, seen)

    def test_pair_lines_hold_as_written(self):
        """П. 4.4: строка-пара верна, как написана: предмет с названными нижними числами обеих ступеней лучше надетого;
        каждая удачная пара — ровно в одной строке; строки-пары и «другие сочетания» вместе — вся доля пар. Пары — у героя, чей шлем ещё и со здоровьем;
        с простым хватает одной строки: с нею у героя ничего не падает."""
        self.assertEqual(self.served().pair_lines(self.seen(self.served(), 'helmet')[0]), [])
        self.lift_the_helm()
        d = self.served()
        r, _key, _worn, white, said = self.seen(d, 'helmet')
        lines = d.pair_lines(r)
        self.assertTrue(lines)
        cells = [c for _m, _corner, cs in lines for c in cs]
        self.assertEqual(len(cells), len(set(cells)))
        self.assertAlmostEqual(sum(m for m, _c, _cs in lines), r['extra'], places=12)
        blue = dict(white, rarity='magic')
        for _m, (n, i0, j0), _cs in lines:
            gp, gs, _jmin = r['ladders'][n]
            item = craftdesk.with_rec(d.cat, craftdesk.with_rec(d.cat, blue, gp[i0], None, low=True), gs[j0], None, low=True)
            self.assertEqual(said(item), 'better')
        f = find_rows(self, d)['helmet']['find']
        shown = [x for x in f['lines'] if x['kind'] in ('pair', 'rest')]
        pairs = [x for x in shown if x['kind'] == 'pair']
        rest = r['extra'] - sum(x['p'] for x in pairs)
        # «другие сочетания» — остаток доли пар, если он не ниже 0,1%; иначе строки нет
        self.assertEqual(shown[-1]['kind'] == 'rest', rest >= 0.001)
        if shown[-1]['kind'] == 'rest':
            self.assertAlmostEqual(shown[-1]['p'], rest, places=12)
        # три вида «энергетический щит» в процентах — чистый, с здоровьем и с маной (здоровье и мана в меру не идут) — одной
        # строкой с меньшим числом (п. 4.3)
        self.assertEqual([(words(x['a']), words(x['b'])) for x in pairs],
                         [('здоровье от +40', 'уровень умений приспешников от +1')])

    def full(self, d, slot):
        """Общий шанс полным перебором без отсечений (п. 3.3): каждая ступень каждой стороны, у свойства с одним числом —
        каждый бросок; пары — все ступени, что сами не проходят целиком."""
        page, (_r, _key, _worn, white, said) = self.base(d, slot)[3], self.seen(d, slot)
        blue = dict(white, rarity='magic')
        vs = lambda it: it is not None and said(it) == 'better'      # noqa: E731
        if vs(white):
            return 1.0
        frac, tiers, w = {}, {}, {}
        for side in 'PS':
            tiers[side] = craftplan.pool(page, d.ilvl, side, frozenset(), 0)
            w[side] = float(sum(m['w'] for m in tiers[side]))
            for m in tiers[side]:
                st = m.get('st') or ()
                if len(st) == 1 and all(isinstance(x, (int, float)) for x in st[0][1:3]):
                    lo, hi = int(st[0][1]), int(st[0][2])
                    ok = sum(1 for v in range(lo, hi + 1)
                             if vs(craftdesk.with_rec(d.cat, blue, dict(m, st=[[st[0][0], v, v]]), None, low=True)))
                    frac[m['id']] = ok / float(hi - lo + 1)
                else:
                    frac[m['id']] = 1.0 if vs(craftdesk.with_rec(d.cat, blue, m, None, low=True)) else 0.0
        a = sum(m['w'] / w['P'] * frac[m['id']] for m in tiers['P'])
        b = sum(m['w'] / w['S'] * frac[m['id']] for m in tiers['S'])
        extra = sum(p['w'] / w['P'] * (1 - frac[p['id']]) * s['w'] / w['S'] * (1 - frac[s['id']])
                    for p in tiers['P'] if frac[p['id']] < 1 for s in tiers['S'] if frac[s['id']] < 1
                    if vs(craftdesk.with_rec(d.cat, craftdesk.with_rec(d.cat, blue, p, None, low=True), s, None, low=True)))
        return a + b - a * b + extra

    def test_the_total_equals_the_formula_and_a_full_count(self):
        """П. 3.3: общий шанс = 1 − (1 − A)(1 − B) + доля пар — и равен полному перебору без отсечений (шлем: пары; доспех:
        пороги по числу у нескольких видов)."""
        d = self.served()
        for slot in ('helmet', 'body'):
            r = self.seen(d, slot)[0]
            self.assertAlmostEqual(r['total'], 1 - (1 - r['a']) * (1 - r['b']) + r['extra'], places=12)
            self.assertAlmostEqual(r['total'], self.full(d, slot), places=9, msg=slot)

    def test_bases(self):
        """П. 3.4 и 4.1, 4.7: базу назвал план или защита — считается она одна, строка её называет, других баз нет; не
        названа, все базы равны — «любая база» без рисунка; разные — лучшая названа, другие — серыми строками с их
        шансом (базы с одним процентом — одной строкой), хвост остальных — «любая другая база»; другая база, что сама
        лучше надетого, — «наверняка»."""
        d = self.served()
        rows = find_rows(self, d)
        body, belt, weapon, ring2, amulet = (rows[s]['find'] for s in ('body', 'belt', 'weapon', 'ring2', 'amulet'))
        self.assertEqual((PAIR.sub('', words(body['base'])), [g['kind'] for g in body['grey'] if g['kind'] in ('other', 'any')]),
                         ('Нечестивое облачение', []))
        self.assertEqual((belt['base'], belt['icon'], [g for g in belt['grey'] if g['kind'] in ('other', 'any')]), (None, None, []))
        # аура скипетра («Спасение от огня») — в числах героя: база с ней лучше прочих, и строка её называет
        self.assertEqual((PAIR.sub('', words(weapon['base'])), [g['kind'] for g in weapon['grey'] if g['kind'] in ('other', 'any')]),
                         ('Скипетр святыни', ['any']))
        # огонь, холод и молния — живучестью героя, одним числом, а вес у них разный: в ударах монстров карт огня больше всего, холода меньше
        self.assertEqual(PAIR.sub('', words(ring2['base'])), 'Кольцо с рубином')
        others = [g for g in ring2['grey'] if g['kind'] == 'other']
        self.assertEqual([[PAIR.sub('', words(n)) for n in g['names']] for g in others], [['Радужное кольцо'], ['Кольцо с топазом'], ['Кольцо с сапфиром'], ['Кольцо с аметистом']])
        self.assertEqual([words(g['odds']) for g in others], ['13%', '11%', '9,8%', '3,9%'])
        kinds = [(g['kind'], bool(g.get('sure'))) for g in amulet['grey'] if g['kind'] in ('other', 'any')]
        self.assertEqual(kinds, [('other', True), ('any', False)])

    def test_a_white_base_better_than_worn_is_sure(self):
        """П. 4.6 и 3.5: белая база сама лучше надетого (пустой амулет, Лунный амулет с энергощитом) — «лучше надетого
        любой предмет этой базы» — «наверняка», под ней собственное свойство словами игры с диапазоном; белая база
        везде — нижним числом броска (Кольцо с рубином — 20 из 20–30)."""
        d = self.served()
        f = find_rows(self, d)['amulet']['find']
        self.assertEqual((f['state'], [x['kind'] for x in f['lines']], PAIR.sub('', words(f['base']))), ('sure', ['sure'], 'Лунный амулет'))
        self.assertIn('собственное свойство: +20–30 к максимуму энергетического щита', [words(g['text']) for g in f['grey'] if g['kind'] == 'own'])
        ruby = d.core.white('Ruby Ring', d.ilvl)
        own = next(m for m in ruby['mods'] if m.get('kind') == 'implicit')
        self.assertEqual(own['values'][0][0], 20)

    def test_every_shown_line_is_better_than_worn(self):
        """П. 7: согласие с окном — предмет, собранный по условию любой показанной строки (свойство — числом порога или
        нижними числами первой годной ступени; пара — нижними числами угла), мера сравнения окна называет лучше надетого."""
        d = self.served()
        seen = 0
        for slot, row in find_rows(self, d).items():
            f = row['find']
            if f.get('state') != 'odds':
                continue
            sb = d.slot_base(slot)
            base_en = next((b['name'] for b in sb['bases'] if f.get('base') and str(d.game.name(b['name'])) == str(f['base'])), None)
            page, (r, _key, _worn, white, said) = self.base(d, slot, base_en)[3], self.seen(d, slot, base_en)
            blue = dict(white, rarity='magic')
            for _share, _side, g, thr, first in r['singles']:
                rec = dict(g[-1], st=[[g[-1]['st'][0][0], thr, thr]]) if thr is not None else g[first]
                self.assertEqual(said(craftdesk.with_rec(d.cat, blue, rec, None, low=True)), 'better', (slot, rec['id']))
                seen += 1
            for x in sorted(d.merge_pairs(slot, page, r, d.pair_lines(r)), key=lambda x: -x['p'])[:4]:
                gp, gs = x['gp'][x['i0']], x['gs'][x['j0']]
                item = craftdesk.with_rec(d.cat, craftdesk.with_rec(d.cat, blue, gp, None, low=True), gs, None, low=True)
                self.assertEqual(said(item), 'better', (slot, gp['id'], gs['id']))
                seen += 1
        self.assertGreater(seen, 10)

    def holds(self, d, slot, f):
        """Неверные сочетания показанных строк слота (п. 4.4: условие ВЕРНО, как написано): каждая ступень места с тем же
        именем и видом числа, что у части строки, и числом не меньше — самым низким таким броском (у многочисленной
        ступени — броском той строки, прочие нижними числами), у пары — каждая с каждой, — против надетого."""
        sb = d.slot_base(slot)
        base_en = next((b['name'] for b in sb['bases'] if f.get('base') and str(d.game.name(b['name'])) == str(f['base'])), sb['base']['name'])
        page, (r, _key, _worn, white, said) = self.base(d, slot, base_en)[3], FindTest.seen(self, d, slot, base_en)
        blue = dict(white, rarity='magic')
        pool = {side: craftplan.pool(page, d.ilvl, side, frozenset(), 0) for side in 'PS'}

        def num(part):
            v = d.part_number(part)
            return (str(part[0]),) + v if v is not None else None

        def tiers(side, name, low, pct):
            out = []
            for m in pool[side]:
                st = m.get('st') or ()
                got = d.find_parts(slot, page, m)
                g = num(got[0]) if len(got) == 1 else None
                if g is None or g[0] != name or g[2] != pct:
                    continue
                j = next(k for k, x in enumerate(st) if d.find_parts(slot, page, dict(m, st=[x], fmt=(m.get('fmt') or [None] * len(st))[k:k + 1])))
                v = max(st[j][1], -(-low // 1))
                if v <= st[j][2]:
                    out.append(dict(m, st=[[x[0], v, v] if k == j else x for k, x in enumerate(st)]))
            return out
        better = lambda *recs: said(functools.reduce(       # noqa: E731
            lambda it, rec: craftdesk.with_rec(d.cat, it, rec, None, low=True), recs, blue)) == 'better'
        kinds = []
        for share, side, g, thr, first in r['singles']:
            rec = g[-1] if thr is not None else g[min(first, len(g) - 1)]
            parts = d.find_parts(slot, page, rec, thr)
            if parts:
                kinds.append({'parts': list(parts), 'p': share, 'rec': rec, 'thr': thr, 'g': g, 'first': first, 'side': side})
        side_of = {id(x['rec']): x['side'] for x in kinds}
        bad, seen = [], 0
        for c in d.merge_singles(slot, page, kinds):
            parts = [num(x) for x in c['parts'] if num(x)]
            for name, low, pct in {(n, min(y[1] for y in parts if y[0] == n and y[2] == q), q) for n, _l, q in parts}:
                for m in tiers(side_of[id(c['rec'])], name, low, pct):
                    seen += 1
                    if not better(m):
                        bad.append((slot, name, low, m['id']))
        for x in sorted(d.merge_pairs(slot, page, r, d.pair_lines(r)), key=lambda x: -x['p'])[:4]:
            a, b = [num(y) for y in x['a']], [num(y) for y in x['b']]
            if x['p'] < 0.001 or len(a) != 1 or len(b) != 1 or None in a + b:
                continue
            for mp in tiers('P', *a[0]):
                for ms in tiers('S', *b[0]):
                    seen += 1
                    if not better(mp, ms):
                        bad.append((slot, a[0], b[0], mp['id'], ms['id']))
        return bad, seen

    def test_every_line_holds_as_written(self):
        """П. 4.3–4.4: строка «Поиска» ВЕРНА, как написана — любой найденный предмет, у которого свойство (у пары — оба) не
        слабее названного, лучше надетого (Desk.holds-проверка на всех слотах героя тестов). Гибрид назван всеми
        частями, что идут в меру («энергетический щит от 33% и от +21»), — чистый вид с одним числом под его слова не
        попадает; было: «энергетический щит от 33%» у гибрида, и чистый 33% под те же слова не проходил. Так и здоровье, которое план
        отменит узлом, а герой его ещё не взял: слово окна его считает, и условие его называет."""
        d = self.served()
        rows = find_rows(self, d)
        bad, seen = [], 0
        for slot, row in rows.items():
            if (row.get('find') or {}).get('state') == 'odds':
                b, n = self.holds(d, slot, row['find'])
                bad += b
                seen += n
            said = [' · '.join(words(x[k]) for k in ('text', 'a', 'b') if x.get(k)) for x in (row.get('find') or {}).get('lines') or ()]
            self.assertEqual(len([x for x in said if x]), len({x for x in said if x}), said)          # двух строк с одними словами нет
        self.assertEqual(bad, [])
        self.assertGreater(seen, 20)
        conds = [words(x['text']) for x in rows['body']['find']['lines'] if x['kind'] == 'cond']
        self.assertEqual(conds, ['энергетический щит от +55 или от 32%', 'здоровье от +53', 'сопротивление огню от 22%',
                                 'энергетический щит от 21% и здоровье от +20', 'энергетический щит от 27% и от +17',
                                 'сопротивление молнии от 34%', 'сопротивление холоду от 38%'])

    def test_names_in_the_nominative_and_hybrids_whole(self):
        """П. 4.3: имя стата — в именительном («сила», «броня»; «поймать силу» пишут цели); строка игры в несколько статов
        меры — их имена вместе; свойство из нескольких строк, что идут в меру, — одной частью без числа, все строки с
        числами через «и»; строка, что в меру не идёт, не называется: здоровье — когда узел, что его отменяет, уже взят."""
        d = self.served()
        d.core.want = list(d.core.want) + ['str', 'armour']
        page = craftplan.page_of(d.cat, d.game.base('Mail Vestments'))
        said = lambda i: [(words(n), lo) for n, lo in d.find_parts('body', page, next(m for m in page['normal'] if m['id'] == i))]  # noqa: E731
        self.assertEqual(said('Strength1'), [('сила', '+5')])
        self.assertEqual(said('LocalIncreasedArmourAndEnergyShield1'), [('энергетический щит и броня', '15%')])
        self.assertEqual(said('LocalBaseArmourAndEnergyShield1'), [('броня от +9 и энергетический щит от +5', None)])
        self.assertEqual(said('LocalIncreasedArmourAndEnergyShieldAndLife1'), [('энергетический щит и броня от 6% и здоровье от +7', None)])
        self.assertEqual((said('IncreasedLife1'), said('LifeRegeneration1')), ([('здоровье', '+10')], []))
        d.hero, d.core._also = dict(d.hero, voided={'life'}), {}
        self.assertEqual((said('LocalIncreasedArmourAndEnergyShieldAndLife1'), said('IncreasedLife1')), ([('энергетический щит и броня', '6%')], []))
        # строка игры со своим именем в программе — им, как на всей странице (поправка ведущей): «сопротивление всем
        # стихиям», а не список статов; своей строкой — с одиночными сопротивлениями не сводится
        ring = craftplan.page_of(d.cat, d.game.base('Ruby Ring'))
        allres = next(m for m in ring['normal'] if m['id'] == 'AllResistances1')
        self.assertEqual([(words(n), lo) for n, lo in d.find_parts('ring2', ring, allres)], [('сопротивление всем стихиям', '3%')])
        self.assertIsNone(d.line_name(page, next(m for m in page['normal'] if m['id'] == 'LocalIncreasedArmourAndEnergyShield1'),
                                      'local_armour_and_energy_shield_+%', ['es', 'armour']))

    def test_no_craft_words_and_the_window_does_not_count_it(self):
        """П. 4.11 и 3.6: в строках «Поиска» нет сфер, сущностей и «иначе». Окно сравнения (answer) и «Верстак» (table_card)
        счёт «Поиска» зовут только у надетого — ради строки «искать» (задание 33, А): она — строка «Поиска» (шанс шапки или
        «наверняка», без «любая база» и «на надетом»); у найденного предмета «Поиск» не считается."""
        d = self.served()
        for row in find_rows(self, d).values():
            for t in find_texts(row['find']):
                self.assertNotRegex(t.lower(), 'сфер|сущност|иначе', t)
        d2 = self.served()
        real, asked = d2.find_of, []

        def spy(slot, row=None):
            asked.append(slot)
            return real(slot, row)
        d2.find_of = spy
        worn = set()
        for slot, key in d2.keys.items():
            item = (d2.worn.get(key) or {}).get('item')
            if item is None:
                continue
            worn.add(slot)
            a = d2.answer(slot, key, item, 'worn') or {}
            d2.table_card(item, [{'slot': slot}])
            for r in a.get('rows') or ():
                if words(r.get('label') or '') != 'искать':
                    continue
                f = real(slot)
                ls = f.get('lines') or ()
                head = next((x['odds'] for x in ls if x['kind'] == 'head'), None)
                conds = [x for x in ls if x['kind'] in ('cond', 'pair', 'rest')]
                # К1(33): число — то, что стоит на «Поиске» рядом с теми же словами
                want = ('наверняка' if f['state'] == 'sure' else head if len(conds) == 1 or f.get('base')
                        else next(x['odds'] for x in conds if x['kind'] in ('cond', 'pair')))
                self.assertEqual(words(r['odds']), words(want), slot)
                self.assertNotRegex(words(r['text']), 'любая база|на надетом', slot)
        self.assertLessEqual(set(asked), worn)

        def boom(*a, **k):
            raise AssertionError('окно не считает «Поиск» найденному предмету')
        d2.find_of = boom
        self.assertTrue(self.app.take_copy(ring_text('Кольцо с сапфиром', '+20(20-30)% к сопротивлению холоду', rarity='Волшебный',
                                                     mods=[mod_text(self.cat, 'LightningResist2')], name='Проба два'), ts=300.0))
        item = self.app.copied
        key = d2.keys['ring2']
        for verdict in ('worse', 'better', None):
            d2.answer('ring2', key, item, verdict)
        d2.table_card(item, [{'slot': 'ring2'}])
        html = (Path(craftdesk.__file__).resolve().parent / 'static' / 'index.html').read_text(encoding='utf-8')
        self.assertIn("${h(T('шанс — на один найденный предмет'))}", html)
        self.assertIn("tmpl(T('%s и %s'), h(glue(x.a)), h(glue(x.b)))", html)


class FoundOrderTest(DeskCase):
    """План доспеха ставит щит первым, дух — вторым. Надетое крафтят по этому порядку, а находку крафт судит как окно: дух, которого итог героя не
    видит, решает раньше него, где бы в списке ни стоял."""
    slot, window = 'body', FoundMeasureTest.window
    stages = [dict(STAGES[0], slotStats={'body': {'order': ['es', 'spirit'], 'sum': [*RES], 'tie': []}})]

    def test_a_find_is_judged_by_the_window_not_by_the_order(self):
        d = self.served()
        key = d.keys[self.slot]
        worn, said = d.worn[key]['item'], self.window(d)
        items = PathHookTest.items(self, d, self.slot, 12, 40)
        words, craft = [], []
        for it in items:
            words.append(d.for_found(self.slot, key, it).core.versus(self.slot, key, it, worn))
            craft.append(d.core.versus(self.slot, key, it, worn))
        self.assertEqual(words, [said(it) for it in items])
        # щита больше, духа меньше: по порядку плана — лучше, окну — хуже
        self.assertIn(('better', 'worse'), set(zip(craft, words)))


class FindMeasureTest(NewDeskCase):
    """«Поиск» обещает то, что окно скажет о находке: меряет он сравнением окна (Desk.for_found) — с порогами автора («не
    меньше …») и ячейками надетого пояса."""
    slot, base, window = 'body', FindTest.base, FoundMeasureTest.window

    stages = [dict(STAGES[0], slotStats={'body': {'order': [], 'sum': ['es', 'life', 'spirit', *RES], 'tie': []}})]

    def test_the_thresholds_of_the_author(self):
        """Автор требует от доспеха не меньше 38 духа, и у надетого они есть: синий доспех без них окно назовёт хуже, даже когда по
        итогу героя он лучше. Шанс «Поиска» с порогом ниже, чем без него, а каждое его «от N» — число, с которого окно говорит
        «лучше», и ни единицей меньше."""
        slot, floor = self.slot, {'stat': 'spirit', 'min': 38, 'goal': 'проба'}
        self.wear(item_text('Нательные доспехи', 'Редкий', 'Проба', 'Ратное облачение', props=['Броня: 150', 'Энергетический щит: 100'], ilvl=80,
                            mods=[mod_text(self.cat, 'IncreasedLife1'), mod_text(self.cat, 'IncreasedSpirit3', 38)]))
        loose, d = self.served().find_of(slot)['p'], self.served()
        said, seen = self.window(d, [floor]), 0
        key, worn, white, page = self.base(d, slot)
        f, r = d.find_of(slot), d.for_found(slot, key, white).found(slot, key, worn, white, page)
        self.assertEqual((f['state'], round(f['p'], 12), f['p'] < loose), ('odds', round(r['total'], 12), True))
        for _share, _side, g, thr, _first in r['singles']:
            if thr is not None:
                at = lambda v: craftdesk.with_rec(d.cat, dict(white, rarity='magic'), dict(g[-1], st=[[g[-1]['st'][0][0], v, v]]), None, low=True)    # noqa: E731,B023
                self.assertEqual(said(at(thr)), 'better', g[-1]['id'])
                if any(m['st'][0][1] <= thr - 1 <= m['st'][0][2] for m in g):
                    self.assertNotEqual(said(at(thr - 1)), 'better', g[-1]['id'])
                    seen += 1
        self.assertGreater(seen, 0)

    def test_a_belt_has_the_cells_of_the_worn_one(self):
        """Окно считает у пояса и ячейки для оберегов, а «Поиск» зовёт только пояса, у которых их не меньше, чем у надетого, — с
        ними белый пояс и меряется: иначе любая находка была бы хуже на ячейку."""
        self.wear(item_text('Пояса', 'Редкий', 'Проба', 'Длинный пояс', ilvl=54, mods=[mod_text(self.cat, 'IncreasedLife1')],
                            extra=[['15(15-20)% увеличение длительности эффекта оберега (implicit)', 'Имеет 2(1-2) ячейки для оберегов (implicit)']]))
        d = self.served()
        key = d.keys['belt']
        worn = d.worn[key]['item']
        self.slot, bases = 'belt', d.sought(d.slot_base('belt'))
        said = self.window(d)
        whites = [d.find_white(b, worn) for b in bases]
        self.assertEqual({d.charm_slots(w) for w in whites}, {2})
        self.assertEqual([d.for_found('belt', key, w).core.versus('belt', key, w, worn) for w in whites], [said(w) for w in whites])
        self.assertGreater(d.find_of('belt')['p'], 0)

    def test_the_hero_is_not_counted_anew_for_every_base(self):
        """Мерой окна меряется каждая база класса, а ответа надетому с этим счётом ждут: итоги героя — из памяти Desk
        (hero_totals), а не заново на каждое сравнение."""
        d = self.served()
        with mock.patch.object(heromodel, 'totals', side_effect=heromodel.totals) as counted:
            d.find_sure('body')
        self.assertTrue(counted.called)
        self.assertEqual(sum(c.kwargs.get('detail') is not False for c in counted.call_args_list), 0)


class FindConvertTest(DeskCase):
    """П. 3.5: строка, которую мера видит, не теряется — у героя, чей узел превращает 5% здоровья в энергощит (слой convert
    модели героя), строка здоровья меняет итоги по энергощиту: она не пустая (Core.reach), хотя здоровья нет среди статов
    этапа."""
    slots = RINGS
    stages = LIST_STAGES

    def test_a_life_line_counts_when_life_turns_into_energy_shield(self):
        with self.app.cond:
            self.app.view('ru')
            args = list(self.app._desk_args['ru'])
            kw = dict(self.app._desk_kw['ru'], grow={})
        plain = craftdesk.Desk(*args, lang='ru', **kw)
        hero = copy.deepcopy(args[4])
        life = hero['fixed'].setdefault('life', {'flat': [], 'inc': [], 'more': [], 'capUp': [], 'from': {}, 'convert': {}})
        life.setdefault('convert', {})['es'] = [(5, 'проба')]
        args[4] = hero
        conv = craftdesk.Desk(*args, lang='ru', **dict(kw, grow={}))
        self.assertNotIn('base_maximum_life', plain.core.reach)
        self.assertIn('base_maximum_life', conv.core.reach)
        key = conv.keys['body']
        item = conv.worn[key]['item']
        rec = next(m for m in conv.slot_base('body')['page']['normal'] if m['id'] == 'IncreasedLife5')
        # без превращения строка здоровья — пустая (мера её не меряет), с ним — меряется, и итог энергощита растёт
        self.assertIsNone(plain.core.line('body', key, item, rec)['new'])
        got = conv.core.line('body', key, item, rec)
        self.assertIsNotNone(got['new'])
        self.assertGreater(conv.core.tot(key, got['new'])['es'], conv.core.tot(key, item)['es'])


class ChaosInoculationLogTest(DeskCase):
    """Задание 22, п. 6 (к заданию 21, части В): путь программы целиком — узел «Иммунитет к хаосу» взят строкой лога
    героя → App.hero_nodes → модель героя Desk → Desk.totals() даёт здоровье 1 (числом строки узла из данных игры)."""
    log_text = LOG + ('2026/11/11 21:06:00 1 a [INFO Client 1] Successfully allocated passive skill id: '
                      'passive_keystone_chaos_inoculation, name: Иммунитет к хаосу\n')

    def test_the_log_line_sets_life_to_one(self):
        d = self.served()
        self.assertEqual(d.totals()[0]['life'], 1)
        self.assertEqual((d.hero or {}).get('becomes'), {'life': 1})


# «Маска уловки» — +1 к уклонению за каждые 1 энергетического щита на надетом шлеме; «Призрачный барьер» — +1 к максимуму
# энергетического щита за каждые 12 уклонения на надетом нательном доспехе (узлы дерева, данные игры 1.0)
MASK, BARRIER = 'evasion_and_energy_shield25', 'evasion_and_energy_shield11'


class ItemNumberDesk(NewDeskCase):
    """Герой, чьи узлы дают стат от числа на надетом предмете: узлы взяты строками лога, надеты шлем (уклонение 253, щит 81) и
    нательный доспех (270 и 94). Код узлов по именам не знает: их строки — в данных игры (treevalues.json), правило — в
    таблице статов каталога (byItem). Тестов здесь нет."""
    stages = [dict(STAGES[0], kind='dex_armour')]           # род баз этапа — уклонение: оно в списке статов само, щита в нём нет
    nodes = (MASK, BARRIER)

    def setUp(self):
        self.log_text = LOG + ''.join('2026/11/11 21:06:00 1 a [INFO Client 1] Successfully allocated passive skill id: %s, name: Узел\n'
                                      % n for n in self.nodes)
        super().setUp()
        self.wear(self.mask(253, 81))
        self.wear(item_text('Нательные доспехи', 'Редкий', 'Проба', 'Плащ подпольщика', mods=[mod_text(self.cat, 'IncreasedLife5')],
                            props=['Уклонение: 270', 'Энергетический щит: 94']))

    def mask(self, ev, es, mod='IncreasedLife5'):
        props = [s % n for s, n in (('Уклонение: %d', ev), ('Энергетический щит: %d', es)) if n]
        return item_text('Шлемы', 'Редкий', 'Проба %d-%d' % (ev, es), 'Маска тени', props=props, mods=[mod_text(self.cat, mod)])

    def tiara(self, es, *mods):
        return item_text('Шлемы', 'Редкий', 'Проба %d' % es, 'Тиара волшебника', props=['Энергетический щит: %d' % es], ilvl=80,
                         mods=[mod_text(self.cat, m) for m in mods])

    def desk_of(self, **hero):
        """Тот же «Крафт», где у того, что герой имеет не с надетого (heromodel.context), другие поля hero."""
        with self.app.cond:
            self.app.view('ru')
            args, kw = self.app._desk_args['ru'], dict(self.app._desk_kw['ru'], grow={})
            return craftdesk.Desk(*[dict(a, **hero) if isinstance(a, dict) and 'fixed' in a else a for a in args], lang='ru', **kw)

    def plain(self):
        """Тот же «Крафт» без строк «от числа на надетом предмете»."""
        fixed = self.served().hero['fixed']
        return self.desk_of(fixed={sid: dict(rec, byItem={}) for sid, rec in fixed.items()})


class ItemNumberLogTest(ItemNumberDesk):
    """Путь программы целиком: числа героя — те же в «Крафте», в окне сравнения и в опасности боссов, а со сменой предмета
    прибавка меняется сама."""

    def test_the_hero_numbers_everywhere(self):
        """Уклонение героя — 7 без снаряжения + 253 + 270 + 81 от щита шлема = 611; щит — 81 + 94 + 22 от уклонения доспеха
        (270 / 12, целым) = 197. Шлем на один щит, 171: уклонение 448, щит 287."""
        d = self.served()
        tot = d.totals()[0]
        self.assertEqual((tot['evasion'], tot['es']), (611, 197))
        view = self.app.view()
        if view.get('bz'):
            self.assertEqual(view['bz']['hero']['es'], 197)                     # опасность боссов — теми же числами
        self.assertTrue(self.app.take_copy(self.mask(0, 171), ts=200.0))
        row = self.app.view()['copy']['rows'][0]
        ev = next(ln for ln in row['st']['lines'] if ln['id'] == 'evasion')
        self.assertEqual((ev['now'], ev['new'], ev['hero'], ev['heroNew'], ev['byHero']), (253, 0, 611, 448, True))
        d = self.served()
        swap = d.totals(swap={row['key']: self.app.copied})[0]
        self.assertEqual((swap['evasion'], swap['es'], d.core.tot(row['key'], self.app.copied)['evasion']), (448, 287, 448))

    def test_craft_follows_the_shield_of_the_helmet(self):
        """Энергощита этот план не ищет, а уклонение ищет: свойства щита на шлеме меняют уклонение героя — «Крафт» их меряет
        (reach); у героя без «Маски уловки» — нет."""
        es = {'local_energy_shield', 'local_energy_shield_+%'}
        self.assertTrue(es <= self.served().core.reach)
        without = self.plain()
        self.assertFalse(es & without.core.reach)
        self.assertEqual(without.totals()[0]['evasion'], 530)

    def test_totals_from_the_last_set_are_the_whole_ones(self):
        """«Крафт» считает итоги от прошлого набора — только статы, где два шлема разные: с узлом разный щит — это и разное
        уклонение. Числа — те же, что у полного счёта."""
        d = self.served()
        key = d.keys['helmet']
        rest = [(d.passport(e['item']), e['item'].get('cls_id')) for k, e in d.worn.items() if k != key]
        items = [itemcopy.identify(self.cat, itemcopy.parse(self.mask(ev, es))) for ev, es in ((253, 81), (253, 171), (0, 171), (0, 60), (90, 60))]
        got = []
        for it in items:
            pairs = rest + [(d.passport(it), 'Helmet')]
            tot = d.hero_totals(pairs)
            self.assertEqual(tot, heromodel.totals(d.cat, d.hero, pairs, detail=False))
            got.append(tot['evasion']['total'])
        self.assertEqual(got, [611, 701, 448, 337, 427])


class ItemNumberCraftTest(ItemNumberDesk):
    """«Крафт» героя с «Маской уловки», чей план ищет одно уклонение: щит шлема — его уклонение, и строки щита на шлеме ценны,
    как строки уклонения; зовут их собой — «энергетический щит», и с планкой сверяют щитом. Щит бережёт и героя без узла
    (живучесть — одна), но дешевле, и крафтить его не зовут."""
    stages = [dict(STAGES[0], kind='dex_armour', stats=['evasion'])]
    FLAT, PCT = 'LocalIncreasedEnergyShield9', 'LocalIncreasedEnergyShieldPercent7_'

    @staticmethod
    def res(*least):
        """Условия «Поиска» о сопротивлениях огню, молнии и холоду: шлем плана — с энергощитом, уклонения сам не несёт, и «чего больше»
        не решает: в счёте вся защита героя. Огня в ударах монстров карт больше всего, холода меньше всего — и надо его больше."""
        return ['сопротивление %s от %d%%' % x for x in zip(('огню', 'молнии', 'холоду'), least)]

    def test_the_search_looks_for_damage_too(self):
        """Урон героя посчитан — «Поиск» знает и свойство, что его прибавляет, хотя план ищет одно уклонение: своим именем и
        после щита, по шансу. У героя без «Маски уловки» щита на тиаре надо больше: уклонения он не даёт."""
        import test_geardmg         # он сам берёт героев отсюда
        self.app.counter = test_geardmg.FakeKeeper()
        # маска слабее (260) — и голая тиара уже лучше неё на 1%: условий нет, «Поиск» говорит «наверняка»
        self.wear(self.mask(336, 55, 'IncreasedMana3'))
        # щит со здоровьем назван обоими: героя бережёт и оно; щит с маной — одним щитом (или вместе с чистым): маны мера не знает
        for d, shield, life, res, mixed, late in (
                (self.served(), 'энергетический щит от +10 или от 14%', 10, (6, 7, 9), ('6% и здоровье от +7',), ['сопротивление хаосу от 19%']),
                (self.plain(), 'энергетический щит от +17 или от 18%', 16, (8, 12, 14), ('14% и здоровье от +11', '21%'), [])):
            got = i18n.render(d.find_of('helmet'), 'ru')
            self.assertEqual([str(x['text']) for x in got['lines'] if x['kind'] == 'cond'],
                             [shield, 'здоровье от +%d' % life, *self.res(*res), *('энергетический щит от ' + x for x in mixed),
                              'уровень умений приспешников от +1', *late])

    def found(self, text):
        self.assertTrue(self.app.take_copy(text, ts=300.0))
        return self.app.copied

    def test_a_shield_line_is_a_wanted_line_on_the_helmet_only(self):
        """Шлем с двумя строками щита и свободным префиксом (уклонение 697 против 611): место стоящее — и до, и после счёта
        всех строк стороны; строки — нужные; ответ — «Дальше», на щит. Без узла: место не стоящее, строки — мусор."""
        item = self.found(self.tiara(420, self.FLAT, self.PCT))
        d = self.served()
        key, core = d.keys['helmet'], d.core
        lines = lambda c: [(pl['kind'], pl.get('stat')) for pl in c.places('helmet', key, item)['P'] if pl['state'] == 'line']  # noqa: E731
        self.assertEqual((core.sources('evasion', 'Helmet'), core.sources('evasion', 'Gloves')), (['evasion', 'es'], ['evasion']))
        self.assertTrue(core.worthy('helmet', key, item, 'P'))
        self.assertTrue(any(g['cls'] for _r, g in core.side_lines('helmet', key, item, 'P')))
        self.assertTrue(core.worthy('helmet', key, item, 'P'))
        self.assertEqual([(k != 'junk', s) for k, s in lines(core)], [(True, 'es')] * 2)
        got = d.answer('helmet', key, item)
        why = str(i18n.render(got['why'], 'ru'))
        self.assertEqual((got['kind'], 'энергетический щит' in why, 'уклонение' in why), ('next', True, False), why)
        d = self.plain()
        self.assertFalse(d.core.worthy('helmet', key, item, 'P'))
        self.assertEqual(lines(d.core), [('junk', None)] * 2)

    def test_the_search_looks_for_a_shield_helmet(self):
        """«Поиск» слота: у героя с узлом тиара со щитом бывает лучше надетой маски, и условие названо щитом. Без узла — тоже: план щит не
        ищет, но героя он бережёт; уклонения этот щит не даёт, и надо его больше."""
        self.wear(self.mask(400, 60, 'IncreasedMana3'))
        for d, p, first, last in (
                (self.served(), 0.6463, ['энергетический щит от +23 или от 24%', 'здоровье от +26', 'сопротивление огню от 13%'], 'top'),
                (self.plain(), 0.5711, ['энергетический щит от +32 или от 33%', 'здоровье от +31', 'сопротивление огню от 16%'], 'any')):
            got = i18n.render(d.find_of('helmet'), 'ru')
            self.assertEqual((got['state'], round(got['p'], 4), [str(x['text']) for x in got['lines'] if x['kind'] == 'cond'][:3],
                              [x['kind'] for x in got['grey']][-1]), ('odds', p, first, last), got)

    def test_the_essence_and_the_path_know_the_shield(self):
        """Синяя тиара с одной строкой щита: верный шаг — сущность на щит, названная щитом, — и в ответе, и в шагах «Верстака»; а
        мера пути строк (craftpath) видит щит и считает, что такой шлем обгонит надетый, — без узла ни то ни другое."""
        self.wear(self.mask(700, 60))
        text = item_text('Шлемы', 'Волшебный', 'Проба 163', 'Тиара волшебника', props=['Энергетический щит: 163'], ilvl=80,
                         mods=[mod_text(self.cat, self.FLAT)])
        item = self.found(text)
        rec = next(m for m in self.served().slot_base('helmet')['page']['normal'] if m['id'] == 'LocalIncreasedEnergyShieldPercent5')
        for d, sees in ((self.served(), True), (self.plain(), False)):
            key, core = d.keys['helmet'], d.core
            new = craftdesk.with_rec(self.cat, item, rec, None)
            worn = d.worn[key]['item']
            self.assertEqual((craftpath._gain(core, 'helmet', key, item, rec, new)['cls'] == 1,
                              craftpath.potential(core, 'helmet', key, item, worn)), (sees, sees))
        d = self.served()
        got = i18n.render(d.answer('helmet', d.keys['helmet'], item), 'ru')
        self.assertIn('ущность улучшения', got['answer'])
        self.assertIn('энергетический щит', got['why'])
        self.assertNotIn('случайное', got['why'])
        key, core = d.keys['helmet'], d.core
        _tools, out = d.sure_rows(core.sure('helmet', key, item)[1], item)
        self.assertIn('энергетический щит', str(i18n.render(out['text'], 'ru')))

    def test_the_line_is_measured_against_the_same_line_of_the_worn_one(self):
        """На надетом — та же строка щита тиром выше: у найденного она слабее надетой, а не «на надетом нет»."""
        self.wear(self.tiara(420, self.FLAT, self.PCT))
        item = self.found(self.tiara(160, 'LocalIncreasedEnergyShield5'))
        d = self.served()
        key = d.keys['helmet']
        pl = d.core.places('helmet', key, item, d.worn[key]['item'])['P'][0]
        self.assertEqual((pl['stat'], pl['vs'], pl['verdict']), ('es', 'worse', 'loss'))
        self.assertGreater(pl['tiers']['barV'], pl['tiers']['v'])

    def test_a_line_through_another_stat_is_named_by_itself(self):
        """Так же — стат, который модель героя превращает в стат этапа: половина здоровья — в уклонение, и строка здоровья —
        нужная, под своим именем; сила — тоже: она даёт здоровье."""
        fixed = copy.deepcopy(self.served().hero['fixed'])
        fixed.setdefault('life', {})['convert'] = {'evasion': [(50, 'проба')]}
        d = self.desk_of(fixed=fixed)
        key = d.keys['body']
        item = d.worn[key]['item']
        self.assertEqual(d.core.sources('evasion', 'Body Armour'), ['evasion', 'life', 'str'])
        self.assertEqual([(pl['kind'] != 'junk', pl.get('stat')) for pl in d.core.places('body', key, item)['P'] if pl['state'] == 'line'],
                         [(True, 'life')])
        self.assertEqual([(pl['kind'], pl.get('stat')) for pl in self.served().core.places('body', key, item)['P'] if pl['state'] == 'line'],
                         [('junk', None)])


class ItemNumberLossTest(ItemNumberDesk):
    """План ищет уклонение, потом здоровье: чем найденный шлем хуже надетого, называют по важности того, что от строки приходит, —
    слабый щит (это уклонение) раньше слабого здоровья, хотя на предмете он ниже."""
    stages = [dict(STAGES[0], kind='dex_armour', stats=['evasion', 'life'])]

    def test_the_weaker_shield_is_named_first(self):
        self.wear(self.tiara(420, 'IncreasedLife7', 'LocalIncreasedEnergyShield9', 'LocalIncreasedEnergyShieldPercent7_'))
        new = self.tiara(330, 'IncreasedLife2', 'LocalIncreasedEnergyShield5', 'LocalIncreasedEnergyShieldPercent5')
        self.assertTrue(self.app.take_copy(new, ts=300.0))
        d = self.served()
        got = d.core.answer('helmet', d.keys['helmet'], self.app.copied)
        self.assertEqual([[(pl['stat'], pl['vs']) for pl in x] for x in (got['places']['P'], got['losses'])],
                         [[('life', 'worse'), ('es', 'worse'), ('es', 'worse')], [('es', 'worse'), ('es', 'worse'), ('life', 'worse')]])


class NoSpiritFromGearTest(ItemNumberDesk):
    """Узел «Вы не можете получать дух от снаряжения» (его дух — от щита и уклонения надетого нательного доспеха): духа на вещах
    не ищут ни «Нужды», ни строка слота, ни карточка надетого; прибавляет его руна, что поднимает защиту доспеха."""
    nodes = ('AscendancyMonk2Notable1_',)
    stages = [dict(STAGES[0], kind='dex_armour', stats=['spirit'])]
    goals = GOALS[:-1] + [dict(GOALS[-1], spiritCost=35)]

    def test_spirit_is_not_sought_on_gear(self):
        self.wear(item_text('Нательные доспехи', 'Редкий', 'Проба', 'Плащ подпольщика', mods=[mod_text(self.cat, 'IncreasedLife5')],
                            props=['Уклонение: 270', 'Энергетический щит: 94'], extra=[['Гнезда: S']]))
        self.wear(amulet_text([mod_text(self.cat, 'IncreasedLife5')]))
        d = self.served()
        key = d.keys['body']
        body = d.worn[key]['item']
        self.assertEqual((d.totals()[0]['spirit'], d.totals()[1]['spirit'], d.no_gear), (24, 35, {'spirit'}))
        row = next(r for r in d.needs() if r['id'] == 'spirit')
        self.assertEqual((row['state'], row['lack'], row['fixes'], row['rest'], row['others']), ('open', 11, [], [], []))
        self.assertEqual((d._runes('spirit', 'Body Armour', body.get('tags')), d.new_item_ways('spirit', 11), d.carried('spirit', 'amulet')),
                         ([], [], {}))
        self.assertIsNone(d.key_of('body', 'Body Armour', d.slot_base('body')['page'], body, d.ilvl))
        self.assertEqual((d.core.sources('spirit', 'Amulet'), d.core.sources('spirit', 'Body Armour')), ([], ['es', 'evasion']))
        card = lambda hero, slot='body': [  # noqa: E731
            tuple(ln.get(k) for k in ('id', 'hero', 'without', 'byHero', 'missing')) + (ln['top'] is None,)
            for ln in herostats.slot_item(self.cat, d.at, slot, d.keys[slot], d.worn, d.extra, d.ilvl, hero=hero)['lines'] if ln['id'] == 'spirit']
        plain = dict(d.hero, notFromGear=set(), fixed={sid: dict(rec, byItem={}) for sid, rec in d.hero['fixed'].items()})
        self.assertEqual((card(d.hero), card(d.hero, 'amulet')), ([('spirit', 24, 0, True, False, True)], []))      # даёт доспех — щитом и уклонением
        for slot in ('body', 'amulet'):
            self.assertEqual([(r[0], r[3], r[4], r[5]) for r in card(plain, slot)], [('spirit', None, True, False)], slot)
        # ниже предела сказано, сколько из этого даёт доспех
        low = herostats.slot_item(self.cat, d.at, 'body', key, d.worn, d.extra, d.ilvl, hero=d.hero, limits={'spirit': {'value': 60}})
        self.assertEqual([(ln['hero'], ln['limit'], ln['without'], ln['cls']) for ln in low['lines'] if ln['id'] == 'spirit'],
                         [(24, 60, 0, 'scarce')])
        # руна в гнездо доспеха: защита выше — духа больше
        sid, _name, _item, was, then = d.grow_rune_of(key, body, {})
        self.assertEqual((sid, was, then > was), ('spirit', 24, True))
        # тот же герой, которому вещи дух дают: дух — ключ нательного доспеха
        d = self.desk_of(notFromGear=set())
        self.assertEqual(d.key_of('body', 'Body Armour', d.slot_base('body')['page'], body, d.ilvl)['stat'], 'spirit')
        self.assertTrue(d.carried('spirit', 'amulet').get('affix'))

    def test_spirit_on_the_worn_amulet_is_worth_nothing(self):
        """Дух на надетом амулете: на предмете число есть, герою оно ничего не даёт — строка тихая, лучшего нет, и отрезок аффикса
        пустой. Тому же герою без узла — редкий стат слота."""
        self.wear(amulet_text([mod_text(self.cat, 'IncreasedLife5'), mod_text(self.cat, 'IncreasedSpirit3')]))
        d = self.served()

        def card(hero):
            it = herostats.slot_item(self.cat, d.at, 'amulet', d.keys['amulet'], d.worn, d.extra, d.ilvl, hero=hero)
            return ([(ln['value'], ln['hero'] - ln['without'], ln['cls'], ln['top'] is None) for ln in it['lines'] if ln['id'] == 'spirit'],
                    [c['rare'] for c in it['bar'] if c['stat'] == 'spirit'])
        value = card(d.hero)[0][0][0]
        self.assertGreater(value, 0)
        self.assertEqual(card(d.hero), ([(value, 0, 'over', True)], []))
        self.assertEqual(card(dict(d.hero, notFromGear=set())), ([(value, value, 'scarce', False)], [True]))

    def test_what_gear_does_not_give_has_no_rune_and_no_essence(self):
        """Стат, которого вещи герою не дают, ни рунами, ни сущностями не закрывают (рун и сущностей на дух в игре сейчас нет — правило
        то же, на сопротивлении огню)."""
        d = self.served()
        body = d.worn[d.keys['body']]['item']
        blue = itemcopy.identify(self.cat, itemcopy.parse(item_text('Нательные доспехи', 'Волшебный', 'Плащ подпольщика', props=['Уклонение: 150'],
                                                                    mods=[mod_text(self.cat, 'IncreasedLife5')])))
        ask = lambda: (bool(d._runes('res_fire', 'Body Armour', body.get('tags'))), bool(d._essences('res_fire', blue)))  # noqa: E731
        self.assertEqual(ask(), (True, True))
        d.no_gear = frozenset(['res_fire'])
        self.assertEqual(ask(), (False, False))


class FindPauseTest(DeskCase):
    """Задание 22, п. Б: счёт «Поиска» уступает окну сравнения. Сервер считает «Крафт» вне замка (App.craft_json), но
    интерпретатор у потоков один; Desk.pause — вызов сервера App._find_pause: ждёт, пока замок держит другой поток (окно
    сравнения считается под ним). Зовётся между слотами и между группами баз слота."""
    slots = RINGS
    stages = LIST_STAGES

    def test_the_desk_pauses_between_slots_and_base_groups(self):
        """Пауза — перед строкой каждого слота и перед каждой группой баз «Поиска»; повтор на том же состоянии — из
        кэша, без пауз."""
        d = self.served()
        seen = []
        d.pause = lambda: seen.append(1)
        rows = d.slots(itemcopy.slot_rows(self.app.view()))
        n = sum(len(g) for g in rows.values())
        groups = len({id(x) for x in d.__dict__.get('_finds', {}).values()})
        self.assertGreater(len(seen), n + groups)
        again = len(seen)
        d.slots(itemcopy.slot_rows(self.app.view()))
        self.assertEqual(len(seen), again)

    def test_the_pause_waits_for_whoever_holds_the_lock(self):
        """Пока замок держит другой поток, пауза ждёт его; под своим же замком (он повторно входимый) — не ждёт."""
        app = self.app
        held, free, order = threading.Event(), threading.Event(), []

        def window():
            with app.cond:
                held.set()
                free.wait(5)
                order.append('окно')
        th = threading.Thread(target=window)
        th.start()
        self.assertTrue(held.wait(5))
        timer = threading.Timer(0.2, free.set)
        timer.start()
        app._find_pause()
        order.append('поиск')
        th.join()
        timer.join()
        self.assertEqual(order, ['окно', 'поиск'])
        with app.cond:
            app._find_pause()

    def test_the_craft_page_desk_pauses(self):
        """Desk страницы «Крафт» (App.craft_json) получает паузу сервера; Desk окна (App.desk_for) — без пауз."""
        got = []
        slots = craftdesk.Desk.slots

        def spy(desk, *a, **k):
            got.append(desk.pause)
            return slots(desk, *a, **k)
        with mock.patch.object(craftdesk.Desk, 'slots', spy):
            self.app.craft_json('ru')
        self.assertTrue(got)
        self.assertEqual(got[0], self.app._find_pause)
        with self.app.cond:
            self.app._bump()
            self.app.view('ru')
            self.assertIsNone(self.app.desk_for('ru').pause)


class FindTimeTest(DeskCase):
    """Задание 22, п. Б: время счёта «Поиска» — чтобы рост не прошёл незаметно. Герой тестов на карте 72-го уровня
    (кольца, амулет, пояс — все базы украшений); счёт всех слотов на новом состоянии, память белых баз пуста — как
    первый счёт страницы. Мерка — 0,5 с времени процессора (часы на занятой машине показывают чужую работу): у героя тестов
    сейчас 0,3–0,4 с, больше всего — у амулета, 0,2; скипетры, чья аура меняет героя, — 0,1 (на снимках автора мерка — 1 с,
    строки «Поиска» страница показывает сразу, п. 3.6: проба time22.py)."""
    slots = RINGS
    stages = LIST_STAGES

    def test_the_search_fits_its_measure(self):
        rows = itemcopy.slot_rows(self.app.view())
        plain, d = self.served(), self.served()
        plain.find_of = lambda slot, row=None: None
        plain.needs()
        d.needs()
        t = time.process_time()
        plain.slots(rows)
        rest = time.process_time() - t
        craftdesk._WHITES.clear()
        # сборка 122: замер без сборки мусора в окне — в полном наборе её пауза (1,07 с при 3,5 млн объектов прежних
        # тестов) ложилась в окно; паузы сборщика в самой программе стережёт test_gctune
        gc.collect()
        was = gc.isenabled()
        gc.disable()
        try:
            t = time.process_time()
            d.slots(rows)
            took = time.process_time() - t - rest
        finally:
            if was:
                gc.enable()
        self.assertLess(took, 0.5, 'счёт «Поиска» %.2f с' % took)


class FindRollableTest(DeskCase):
    """Сборка 98 (заметка автора к «Поиску»: «скорость передвижения от 14% — мне казалось такого не бывает… для
    человека от 14 это >= 14»): порог строки-свойства — число, которое игра может показать. У скорости передвижения
    ступени ровно 10, 15, 20 …; надеты сапоги с 10% — новый предмет лучше от 11%, но 11–14% не бывает: строка — «от 15%»,
    доля та же."""
    stages = [dict(STAGES[0], stats={'order': ['speed'], 'sum': [], 'tie': []})]

    def setUp(self):
        super().setUp()
        self.wear(item_text('Сапоги', 'Редкий', 'Проба', 'Сандалии с обмотками', props=['Энергетический щит: 68'],
                            mods=[mod_text(self.cat, 'MovementVelocity1')]), 'boots')

    def test_a_threshold_between_tiers_goes_to_the_next_tier(self):
        d = self.served()
        f = find_rows(self, d)['boots']['find']
        self.assertEqual(f['state'], 'odds')
        self.assertIn('скорость передвижения от 15%', [words(x['text']) for x in f['lines'] if x['kind'] == 'cond'])
        key = d.keys['boots']
        worn = d.worn[key]['item']
        white = d.white_of('Bound Sandals')
        page = craftplan.page_of(d.cat, d.game.base('Bound Sandals'))
        r = d.found('boots', key, worn, white, page)
        speed = [(share, g, thr) for share, _side, g, thr, _first in r['singles'] if 'movement_velocity' in g[0]['st'][0][0]]
        self.assertEqual([thr for _s, _g, thr in speed], [15])
        # доля — та же, что у порога 11: ступени от 15% проходят целиком, ниже — нет
        share, g, _thr = speed[0]
        pool = craftplan.pool(page, d.ilvl, 'P', frozenset(), 0)
        w = float(sum(m['w'] for m in pool))
        self.assertAlmostEqual(share, sum(m['w'] for m in g if m['st'][0][1] >= 11) / w, places=12)

    def test_every_threshold_is_a_roll_of_its_kind(self):
        """Порог каждой строки-свойства всех слотов — в диапазоне какой-нибудь ступени своего вида."""
        d = self.served()
        seen = 0
        for slot, row in find_rows(self, d).items():
            f = row['find']
            if f.get('state') != 'odds':
                continue
            sb = d.slot_base(slot)
            base_en = next((b['name'] for b in sb['bases'] if f.get('base') and str(d.game.name(b['name'])) == str(f['base'])),
                           sb['base']['name'])
            key = d.keys[slot]
            r = d.found(slot, key, (d.worn.get(key) or {}).get('item'), d.white_of(base_en),
                        craftplan.page_of(d.cat, d.game.base(base_en)) or sb['page'])
            for _share, _side, g, thr, _first in r['singles']:
                if thr is not None:
                    seen += 1
                    self.assertTrue(any(m['st'][0][1] <= thr <= m['st'][0][2] for m in g), (slot, g[0]['id'], thr))
        self.assertGreater(seen, 0)


class SameNameFindTest(NewDeskCase):
    """Одним названием игра зовёт и разные базы: «Турнирный доспех» — три, с сопротивлением огню, холоду или молнии. «Поиск»
    считает каждую: шапка — о лучшей из них и говорит, о которой, а остальные стоят среди других баз."""
    MAIL = 'Турнирный доспех (Tournament Mail)'
    FULL = {'res_fire': 'FireResist8', 'res_cold': 'ColdResist8', 'res_lightning': 'LightningResist8'}
    slots = [dict(s, gear='Body Armour') if s['id'] == 'body' else s for s in SLOTS]
    stages = [dict({k: v for k, v in STAGES[0].items() if k != 'kind'},
                   stats={'order': [], 'sum': ['res_fire', 'res_cold', 'res_lightning', 'life'], 'tie': []})]

    def setUp(self):
        super().setUp()
        # доспехов под этот слот полсотни; проверке хватит этих — и счёт короче. Без энергощита: он герою — тот же запас, что здоровье; и
        # без доспеха, чьи броня с уклонением дают герою больше, чем одно сопротивление
        some, every = ('Tournament Mail', 'Soldier Cuirass', 'Swiftstalker Coat', 'Heroic Armour'), craftdesk.Desk.searchable
        self.enterContext(mock.patch.object(craftdesk.Desk, 'searchable', lambda d, bases: [
            b for b in every(d, bases) if b['class'] != 'Body Armour' or b['name'] in some]))
        self.body('IncreasedLife9')

    def body(self, *mods):
        """Доспех героя — без щита, а холод на нём, только если назван: его излишек сам различал бы три одноимённых."""
        plain = self.cat['lang']['ru']['bases']['Soldier Cuirass']
        self.wear(item_text('Нательные доспехи', 'Редкий', 'Проба', plain, ilvl=80, props=['Броня: 560'], mods=[mod_text(self.cat, m) for m in mods]))

    def mails(self, d):
        got = [b for b in d.cat['bases'].values() if b['name'] == 'Tournament Mail' and basepick.real(b)]
        if len(got) != 3:
            self.skipTest('в данных игры не три «Турнирных доспеха»')
        return {sid: next(b for b in got if word in b['implicits'][0])
                for sid, word in (('res_fire', 'Fire'), ('res_cold', 'Cold'), ('res_lightning', 'Lightning'))}

    def lacking(self, *want):
        """Герой, которому не хватает только сопротивлений want: остальных — с запасом на прочих предметах."""
        for n, (cls, base) in enumerate((('Кольца', 'Железное кольцо'), ('Амулеты', 'Амулет с янтарём'), ('Пояса', 'Ремень из сыромятной кожи'),
                                         ('Сапоги', 'Сандалии с обмотками'))):
            self.wear(item_text(cls, 'Редкий', 'Проба %d' % n, base, ilvl=80,
                                mods=[mod_text(self.cat, m, gen='suffix') for sid, m in self.FULL.items() if sid not in want]))
        return self.served()

    def direct(self, d, base):
        """Исход базы тем же счётом, взятый прямо, — мерой окна о находке."""
        key, white = d.keys['body'], d.white_of(base)
        return d.for_found('body', key, white).found('body', key, d.worn[key]['item'], white, craftplan.page_of(d.cat, base))

    def test_the_best_of_the_name_is_sought(self):
        """Не хватает одного сопротивления — шапка о том «Турнирном доспехе», который его даёт, со своим шансом (под названием —
        чем он отличается); два других — строкой среди других баз, со своим. Так у каждого из трёх, где бы в данных он ни стоял."""
        for sid in self.FULL:
            with self.subTest(sid=sid):
                d = self.lacking(sid)
                mails = self.mails(d)
                r = {k: self.direct(d, b) for k, b in mails.items()}
                own = {k: words(d.implicit_words(b)) for k, b in mails.items()}
                rest = [k for k in self.FULL if k != sid]
                self.assertTrue(all(r[sid]['total'] > 1.5 * r[k]['total'] for k in rest))
                f = d.find_of('body')
                self.assertEqual((words(f['base']), words(f['own'])), (self.MAIL, own[sid]))
                self.assertEqual((f['state'], round(f['p'], 9)), ('sure' if r[sid]['white'] else 'odds', round(r[sid]['total'], 9)))
                self.assertEqual([g for g in f['grey'] if g['kind'] == 'own'], [])          # сказано у названия — второй раз не говорится
                other = next(g for g in f['grey'] if g['kind'] == 'other' and self.MAIL in words(g['names'][0]))
                name, what = words(other['names'][0]).split(', ')
                self.assertEqual((name, words(other['odds'])), (self.MAIL, words(craftdesk.luck_words(r[rest[0]]['total']))))
                self.assertEqual(what, words(craftdesk.either_words([d.implicit_words(mails[k]) for k in rest])))
                self.assertFalse(any(self.MAIL in words(n) for g in f['grey'] if g['kind'] == 'other' for n in g['names'][1:]))
                self.assertEqual(words(d.seek_row('body', change=False)['text']).split(' · ')[:2], [self.MAIL, own[sid]])
                self.assertEqual(d.find_sure('body'), r[sid]['white'])

    def test_the_order_of_the_data_does_not_matter(self):
        d = self.lacking('res_cold')
        mails, every, got = list(self.mails(d).values()), d.cat['bases'], []
        ids = [rid for rid, b in every.items() if any(b is m for m in mails)]
        for turn in itertools.permutations(ids):
            order = [turn[ids.index(rid)] if rid in ids else rid for rid in every]
            with mock.patch.dict(d.cat, bases={rid: every[rid] for rid in order}):
                f = self.served().find_of('body')
            got.append((f['state'], f['p'], words(f['base']), words(f['own']), [(x['kind'], words(x.get('text') or '')) for x in f['lines']]))
        self.assertEqual(len(got), 6)
        self.assertEqual(got, got[:1] * 6)

    def test_one_answer_is_one_row(self):
        """Ответ у одноимённых баз один — и строка одна, без слов об отличии: сопротивлений герою хватает, и ни «Турнирный
        доспех», ни «Скипетр святыни», какая бы аура на нём ни была, другого ответа не даёт."""
        f = self.lacking().find_of('body')
        self.assertNotIn('own', f)
        self.assertEqual([g for g in f['grey'] if g['kind'] == 'own'], [])
        self.assertFalse(any(', ' in words(n) for g in f['grey'] if g['kind'] == 'other' for n in g['names']))
        self.wear(item_text('Скипетры', 'Обычный', 'Гремящий скипетр', props=['Дух: 100'], ilvl=10))
        d = self.served()
        shrines = [b for b in d.cat['bases'].values() if b['name'] == 'Shrine Sceptre' and basepick.real(b)]
        real_base = d.slot_base('weapon')
        with mock.patch.object(d, 'slot_base', return_value=dict(real_base, base=shrines[0], bases=shrines, named=True)):
            self.assertEqual(d.sought(d.slot_base('weapon')), shrines)
            f = d.find_of('weapon')
        self.assertGreater(len(shrines), 1)
        self.assertNotIn('own', f)

    def test_the_aura_tells_the_sceptres_apart(self):
        """Три «Скипетра святыни» отличает только аура. Герою не хватает одного сопротивления — шапка о том, чья аура его даёт,
        и называет умение словами игры, на каждом языке."""
        for sid, skill in (('res_fire', 'Purity of Fire'), ('res_cold', 'Purity of Ice'), ('res_lightning', 'Purity of Lightning')):
            with self.subTest(sid=sid):
                self.wear(item_text('Скипетры', 'Обычный', 'Гремящий скипетр', props=['Дух: 100'], ilvl=10))
                self.lacking(sid)
                for lang in ['ru'] + ([x for x in self.cat['lang'] if x != 'ru'] if sid == 'res_cold' else []):
                    d = self.served(lang)
                    shrines = [b for b in d.cat['bases'].values() if b['name'] == 'Shrine Sceptre' and basepick.real(b)]
                    with mock.patch.object(d, 'slot_base', return_value=dict(d.slot_base('weapon'), base=shrines[0], bases=shrines, named=True)):
                        own = str(i18n.render(d.find_of('weapon')['own'], lang))
                    label = 'Grants Skill' if lang == 'en' else gamedata.names_pack(d.cat, lang)['names']['Grants Skill']
                    self.assertEqual(own, '%s: %s' % (label, i18n.game_name(gamedata.gem_name(d.cat, lang, skill), skill, lang)))
                    if lang == 'ru':
                        self.assertEqual(own, 'Дарует умение: ' + gamedata.skill_title(d.cat, skill))
                    else:
                        self.assertFalse(re.search('[а-яё]', own, re.I), (lang, own))

    def test_any_base_is_each_of_the_name(self):
        """«Любая база» — когда годится каждая: герою без огня — только «Турнирный доспех» с огнём."""
        d = self.lacking('res_fire')
        key, sb = d.keys['body'], d.slot_base('body')
        fits = lambda bases: d.any_base('body', key, d.worn[key]['item'], d.core, dict(sb, bases=bases))         # noqa: E731
        mails = self.mails(d)
        with mock.patch.object(d.core, 'sure', lambda slot, key, item, *a, **k: (item, [])):      # о самой базе, без верных шагов
            self.assertTrue(fits([mails['res_fire']]))
            self.assertFalse(fits(list(mails.values())))

    def test_the_craft_row_takes_the_same_base(self):
        """Белый предмет «под крафт» — та же база, что в шапке. Чем она отличается, говорит шапка, а когда шапка о другом
        («лучше надетого сейчас не найти») — само название."""
        self.body('IncreasedLife9', 'ColdResist4')          # белый доспех с холодом надетого наверняка не лучше
        d = self.lacking('res_cold')
        f, base = d.find_of('body'), self.mails(d)['res_cold']
        with mock.patch.object(craftdesk.Desk, 'path_gate', return_value={}), mock.patch.object(craftdesk.Desk, 'worn_full', return_value={}):   # условия пути — не об этом
            _key, white, got = d.craft_gate('body')
            self.assertIs(got, base)
            self.assertIs(basepick.of_item(d.cat, white), base)
            self.assertEqual(words(d.craft_pending('body')['base']), self.MAIL)
            with mock.patch.object(d, 'find_of', return_value=dict(f, state='nothing')):
                self.assertEqual(words(d.craft_pending('body')['base']), self.MAIL + ', ' + words(f['own']))

    def test_every_language(self):
        self.lacking('res_cold')
        for lang in self.cat['lang']:
            d = self.served(lang)
            f = d.find_of('body')
            say = lambda x: str(i18n.render(x, lang))                                                             # noqa: E731
            own, base = say(f['own']), say(f['base'])
            other = next(g for g in f['grey'] if g['kind'] == 'other' and base in say(g['names'][0]))
            texts = [own, base, say(other['names'][0]), say(d.seek_row('body', change=False)['text'])]
            self.assertEqual(own, say(d.implicit_words(self.mails(d)['res_cold'])), lang)
            self.assertTrue(texts[2].startswith(base + ', '), (lang, texts[2]))
            self.assertIn(own, texts[3], lang)
            self.assertFalse([t for t in texts if re.search(r'%[sd(]|%%', t)], (lang, texts))
            if lang != 'ru':
                self.assertFalse(re.search('[а-яё]', ' '.join(texts), re.I), (lang, texts))
        # страница пишет это под названием базы
        html = (Path(craftdesk.__file__).resolve().parent / 'static' / 'index.html').read_text(encoding='utf-8')
        self.assertIn("f.base ? short(f.base) : T('любая база'), nest ? T('Гнездо {0}', f.place) : r.name, f.own)", html)
        self.assertIn('(own ? `<small class="own">${h(glue(own))}</small>`', html)


class SameNameGuardTest(NewDeskCase):
    """«Украшенный баклер» — два, с уклонением 124 и 148: собственное свойство одно, отличает их сама защита."""
    log_text = LOG.replace('Generating level 72 area', 'Generating level 66 area').replace('достигает 70 уровня', 'достигает 66 уровня')
    slots = SLOTS + [{'id': 'offhand', 'name': 'Вторая рука', 'classes': ['Buckler'], 'gear': 'Buckler'}]
    stages = [dict(STAGES[0], kind='dex_armour', stats={'order': [], 'sum': ['evasion', 'res_fire', 'res_cold', 'res_lightning', 'life'], 'tie': []})]

    def test_the_stronger_one_says_its_number(self):
        low, high = sorted((b for b in self.cat['bases'].values() if b['name'] == 'Ornate Buckler' and basepick.real(b)), key=lambda b: b['props']['evasion'])
        self.wear(item_text('Баклеры', 'Обычный', 'Украшенный баклер', props=['Шанс блока: 20%', 'Уклонение: %d' % low['props']['evasion']], ilvl=60))
        d = self.served()
        f = d.find_of('offhand')
        said = 'уклонение базы %d' % high['props']['evasion']
        self.assertEqual((words(f['base']), words(f['own'])), ('Украшенный баклер (Ornate Buckler)', said))
        self.assertEqual([g for g in f['grey'] if g['kind'] in ('own', 'fact')], [])
        self.assertEqual(words(d.seek_row('offhand', change=False)['text']), 'Украшенный баклер (Ornate Buckler) · ' + said)


class LiegeDearTest(DeskCase):
    """Задание 33, В: шаг кости с предзнаменованием владыки у найденного предмета — в отборе Desk.dear наравне с костью и
    Сферой возвышения, только точный (certain: строк владыки на стороне не больше, чем вариантов); шанс — «100%»
    (try_words), слово — «попробовать»; шаги с неизвестным шансом и неточные — нет. Ядро подменено: проверяется отбор."""
    slots = RINGS

    def setUp(self):
        super().setUp()
        self.wear(ring_text('Кольцо с сапфиром', '+21(20-30)% к сопротивлению холоду', 'Редкий',
                            [mod_text(self.cat, 'LightningResist2')], 'Проба'), 'ring')

    def dear(self, steps):
        d = self.desk()
        key = d.keys['ring']
        item = d.worn[key]['item']
        core = d.core
        with mock.patch.object(core, 'sells', lambda *a: False), mock.patch.object(core, 'sure', lambda *a: (None, [])), \
                mock.patch.object(core, 'bar', lambda *a: None), mock.patch.object(core, 'base_weak', lambda *a: None), \
                mock.patch.object(core, 'reveal_step', lambda *a, **k: None), \
                mock.patch.object(core, 'steps', lambda *a, **k: [dict(s) for s in steps]), \
                mock.patch.object(core, 'detail', lambda s, *a: s), mock.patch.object(core, 'pick', lambda c, kind: c[0]):
            return d._dear('ring', key, item)

    def test_a_certain_liege_step_is_a_dear_step(self):
        lord = {'act': 'bone', 'lord': True, 'certain': True, 'p': 1.0, 'side': 'prefix'}
        got = self.dear([lord])
        self.assertTrue(got['step']['lord'] and got['step']['certain'])
        self.assertEqual(words(craftdesk.try_words({'p': got['p'], 'dear': got})), '100%')
        self.assertEqual(words(got['why']), 'этими шагами станет лучше')        # 100% — не «может стать»
        self.assertTrue(craftdesk.sure_try({'p': got['p'], 'dear': got}))       # для игрока это «УЛУЧШИТЬ», а не «ПОПРОБОВАТЬ 100%»
        self.assertIsNone(self.dear([dict(lord, certain=False)]))
        self.assertIsNone(self.dear([dict(lord, unknown=True)]))
        # без владыки — как прежде: шанс шага на удачу (не выше 99%)
        plain = self.dear([{'act': 'bone', 'p': 0.4, 'side': 'prefix'}])
        self.assertEqual((words(craftdesk.try_words({'p': plain['p'], 'dear': plain})), words(plain['why'])), ('40%', 'костью может стать лучше'))
        self.assertFalse(craftdesk.sure_try({'p': plain['p'], 'dear': plain}) or craftdesk.sure_try({'p': 1.0}))
        self.assertEqual(words(craftdesk.try_words({'p': 1.0, 'dear': {'step': {'act': 'bone'}}})), '99%')
        self.assertEqual(words(craftdesk.try_words({'p': 0.3})), '30%')


class JewelWordsTest(unittest.TestCase):
    """Кусок 3, фаза Б: слова самоцвета — «оценка» у шанса (веса страницы — допущение), Сфера царей — что наверняка и
    зачем (по шагу за ней), «ни сейчас, ни с эмоцией», причины словами гнезда (Desk.jewel_why — на заглушке Desk: три
    гнезда, versus задаётся)."""

    def test_estimate_word(self):
        self.assertEqual(str(craftdesk.estimated('16%', True)), 'оценка · 16%')
        self.assertEqual(str(craftdesk.estimated('16%', False)), '16%')
        self.assertEqual(str(craftdesk.estimated(craftdesk.tr('наверняка'), True)), 'наверняка')
        self.assertIsNone(craftdesk.estimated(None, True))
        self.assertEqual(str(craftdesk.try_words({'p': 0.3, 'est': True})), 'оценка · 30%')
        self.assertEqual(str(craftdesk.Desk.luck_of({'est': True, 'atleast': True}, 0.25)), 'оценка · 25%')
        self.assertIsNone(craftdesk.Desk.luck_of({'unknown': True}, None))

    def test_regal_says_what_is_sure(self):
        aim = craftdesk.Desk.regal_aim
        self.assertEqual(str(aim({'act': 'bone'})), 'станет жёлтым — под череп')
        self.assertEqual(str(aim({'act': 'exalt'})), 'станет жёлтым — под Сферу возвышения')
        self.assertEqual(str(aim({'act': 'emotion'})), 'станет жёлтым — под эмоцию')
        self.assertEqual(str(aim(None)), 'станет жёлтым')

    @staticmethod
    def sockets(filled, said='почти так же'):
        """Заглушка Desk: слот «Самоцветы» с тремя гнёздами; filled — где самоцвет, said — чем копия от него отличается."""
        import types
        keys = ['jewels/a', 'jewels/b', 'jewels/c']
        d = types.SimpleNamespace(slot_places={'jewels': keys}, counted=False, seated=lambda key, item: item, est_item=lambda item: False,
                                  worn={k: {'item': {'name': k}} for k in keys if k in filled},
                                  place_n=lambda slot, key: keys.index(key) + 1, ripe=lambda *a: None, path_rung=lambda *a: None, awaits=lambda *a: None,
                                  beside_worn=lambda *a: {'verdict': 'worse'}, why_of=lambda key, res, stops=(), told=False: craftdesk.tr(said))
        for name in ('rise', '_rise', 'rise_sure', 'fair', 'least', 'easier'):
            setattr(d, name, getattr(craftdesk.Desk, name).__get__(d) if name not in ('least', 'easier') else getattr(craftdesk.Desk, name))
        return d

    def test_one_stat_one_line(self):
        """Поправка 2 ведущей: стат, что стоит в двух ступенях шага (двойка свойств: энергощит с уроном приспешников решает
        урон, энергощит с уроном чар — сам), — одной строкой на месте верхней, шанс — ядром над строками цели обеих
        ступеней (одной ступенью); вторая часть двойки не называется; у стороны ловли (bySide) строки не сливаются."""
        import types
        es1, es2, md = {'id': 'a', 'fams': ['ESMD']}, {'id': 'b', 'fams': ['ESSP']}, {'id': 'c', 'fams': ['MDAR']}
        top, low = {'cls': 1, 'tier': 0, 'stats': ['es', 'minion_damage']}, {'cls': 1, 'tier': 1, 'stats': ['es']}
        key = lambda r: (tuple(r['fams']), ())        # noqa: E731
        bands = {(1, 0): ([(es1, top), (md, dict(top, stats=['minion_damage']))], [(['ЭЩ'], ['5%'], {key(es1)}),
                                                                                 (['урон'], ['4%'], {key(md)})]),
                 (1, 1): ([(es2, low)], [(['ЭЩ'], ['5%'], {key(es2)})])}
        seen = []

        def detail(s2, *_a):
            seen.append(sorted((r['id'], g['cls'], g['tier']) for r, g in s2['aim']))
            s2['by'] = [(1, [], 0.1 * len(s2['aim']), 0)]
        stub = types.SimpleNamespace(wish_ids=lambda _slot: set(), band_groups=lambda s, cls, tier, side=None: bands[(cls, tier)],
                                     one_name=craftdesk.Desk.one_name, luck_of=craftdesk.Desk.luck_of,
                                     with_lords=lambda s, slot, key, item, core, out: out)
        s = {'act': 'bone', 'aim': [(es1, top), (md, top), (es2, low)], 'p': 0.5,
             'by': [(1, ['es'], 0.3, 0), (1, ['es'], 0.4, 1)]}
        out = craftdesk.Desk.stat_lines(stub, s, 'jewels', 'jewels/a', {}, types.SimpleNamespace(detail=detail))
        self.assertEqual([(str(x['text']), round(x['p'], 3), x['top']) for x in out], [('ЭЩ от 5%', 0.2, True), ('урон от 4%', 0.1, True)])
        self.assertIn([('a', 1, 0), ('b', 1, 0)], seen)         # обе строки энергощита — одной ступенью, верхней

    def test_reasons_in_socket_words(self):
        """Первая половина причины — что самоцвет сейчас: в пустом гнезде — есть ли в нём что-то из списка, в занятом — чем он отличается от
        вставленного; вторая — чем станет лучше, словами самоцвета: эмоция и череп вместо сущности и кости."""
        def why(d, key, kind, tail, p=None, **k):
            return str(craftdesk.Desk.hold_word(d, 'jewels', key, {'name': 'копия', 'rarity': 'rare'}, dict(k, kind=kind, why=tail, p=p, got={}))['why'])
        one, full = self.sockets(['jewels/a']), self.sockets(['jewels/a', 'jewels/b', 'jewels/c'], 'хуже надетого')
        self.assertEqual(why(one, 'jewels/b', 'keep', one.rise_sure('jewels', 'jewels/b')),
                         'сейчас нет ничего из списка · с эмоцией — в пустое гнездо 2')
        self.assertEqual(why(one, 'jewels/b', 'sell', None), 'в нём нет ничего из списка самоцветов')
        self.assertEqual(why(full, 'jewels/c', 'try', full.rise('cheap', 'jewels'), 0.3), 'сейчас хуже надетого · синими сферами может стать лучше')
        self.assertEqual(why(full, 'jewels/c', 'sell', craftdesk.tr('синими сферами лучше не станет')), 'хуже надетого · синими сферами лучше не станет')
        self.assertEqual(why(full, 'jewels/c', 'keep', full.rise_sure('jewels', 'jewels/c')), 'сейчас хуже надетого · с эмоцией — лучше, чем в гнезде 3')
        self.assertEqual(why(full, 'jewels/c', 'try', full.rise((True, False, True), 'jewels'), 0.3),
                         'сейчас хуже надетого · Сферой царей и черепом может стать лучше')
        self.assertEqual(why(self.sockets(['jewels/a']), 'jewels/a', 'sell', None), 'почти так же')

    def test_an_empty_socket_wants_the_same_chance(self):
        """Число автора — 20% — и у пустого гнезда: самоцвет, в котором нет ничего из списка, с шансом синих сфер 6% — «продать», а не
        «попробовать 6%». Сравнивать с белой базой места там не с чем."""
        one = self.sockets(['jewels/a'])
        word = lambda p: craftdesk.Desk.hold_word(one, 'jewels', 'jewels/b', {'name': 'копия', 'rarity': 'magic'},     # noqa: E731
                                                  {'kind': 'try', 'why': one.rise('cheap', 'jewels'), 'p': p, 'got': {}, 'dear': None})
        one.dear = lambda *a: None
        self.assertEqual((word(0.2)['kind'], words(word(0.2)['why'])), ('try', 'сейчас нет ничего из списка · синими сферами может стать лучше'))
        self.assertEqual((word(0.06)['kind'], words(word(0.06)['why'])), ('sell', 'в нём нет ничего из списка самоцветов · шанс синими сферами 6,0%'))


# --- Парные проверки на данных игры 1.0 ----------------------------------------------------------------------------------
# Тот же случай, что у проверки мира 0.5.5.10 (DeskCase, pinned.world), — на текущих данных игры 1.0: ответ по данным 1.0, в docstring —
# почему он другой. Каталог — 1.0.0.2-early от 11.12.2026 22:40 (аффиксы — catalog/dat_mods.py из таблицы Mods игры 1.0.0.2;
# веса «Крафта» — выжимка страниц poe2db с данными 1.0, у новых свойств вес — оценка, поле est: catalog/poe2db_digest.py).
# Настоящих копий предметов 1.0 у проекта ещё нет: вещи собраны по каталогу 1.0 — семейства, ступени, русские строки
# lang-ru.json (mod_text).

class CatchNewTest(CatchCase):
    """Пара к CatchTest на данных игры 1.0."""
    new = True

    def test_white_sceptre_in_1_0(self):
        """Пара к CatchTest.test_white_sceptre. Белый «Гремящий скипетр» 74-го уровня, предметы падают 20-го — та же ловля
        Сферой превращения, но уровень умений приспешников в 1.0 — префикс: ячейка ловли — в префиксах, а не в суффиксах.
        Вес его ступеней в 1.0 — оценка (est «same»: прежний вес 750 + 500 + 250 по тексту строки), а префиксов у скипетра
        меньше, чем суффиксов, — шанс 3,7% против 2,6% в 0.5.5. Дух — тоже префикс: строки «поймать дух от 10%» ниже ловли
        больше нет (одна сфера кладёт одно свойство, место префикса у синего одно), и следующая сфера после удачи — Сфера
        царей, а не Сфера усиления (её свойство легло бы суффиксом — свободная сторона ключу не нужна)."""
        icons = {(self.cat['craft']['icons'].get(n) or {}).get('icon') for n in ('Orb of Transmutation', 'Orb of Augmentation')}
        d = self.served(icons=icons)
        page = craftplan.page_of(self.cat, d.game.base('Rattling Sceptre'))
        key = [(m['id'], m['side'], m.get('est'), m['w']) for m in page['normal'] if d.game.gives(m, 'minion_level')]
        self.assertEqual(key, [('GlobalMinionSpellSkillGemLevelWeaponPrefix%d' % n, 'P', 'same', w)
                               for n, w in ((1, 750), (2, 500), (3, 250), (4, 100))])
        item = self.white(d)
        t = d.table_card(item, [{'slot': 'weapon'}])
        s = t['step']
        self.assertEqual((s['act'], PAIR.sub('', str(s['tool'])), str(s['aim']), str(s['odds']), len(s['icons'])),
                         ('catch', 'Сфера превращения', 'поймать уровень умений приспешников от +1', '3,7%', 1))
        self.assertEqual(s['lower'], [])
        cells = {side: [(c['kind'], str(c.get('text') or ''), str(c.get('odds') or '')) for c in t['cells'][side]] for side in 'PS'}
        self.assertEqual(cells['P'][0], ('now', 'поймать уровень умений приспешников от +1', '3,7%'))
        self.assertEqual({k for k, _x, _o in cells['S']}, {'free'})
        self.assertEqual(PAIR.sub('', str(t['next'][0])), 'Сфера царей')
        a = d.answer('weapon', d.keys['weapon'], item, 'better')
        self.assertEqual((a['kind'], PAIR.sub('', str(a['answer'])), str(a['why'])),
                         ('yes', 'Дальше: Сфера превращения', 'поймать уровень умений приспешников от +1 · 3,7%'))


class CheapPathNewTest(NewDeskCase):
    """Пара к CheapPathTest на данных игры 1.0."""

    def test_a_taken_side_names_the_line_that_cannot_appear_in_1_0(self):
        """Пара к CheapPathTest.test_a_taken_side_names_the_line_that_cannot_appear. В 1.0 уровень умений приспешников на
        скипетре — префикс: синий скипетр с одним префиксом (мана, IncreasedMana1) — «префикс занят — уровень умений
        приспешников здесь не появится». Тот же синий скипетр, что в 0.5.5 закрывал ключу сторону суффиксом (снижение
        требований, ReducedLocalAttributeRequirements1), в 1.0 оставляет свободным префикс — Сфера усиления может положить
        ключ: «Попробовать 1,8%». Доспех (дух — префикс и в 0.5.5) отвечает как прежде."""
        d = self.served()
        for slot, base_en, rid, why in (
                ('body', 'Vile Robe', 'IncreasedLife1', 'хуже надетого · префикс занят — дух здесь не появится'),
                ('weapon', 'Rattling Sceptre', 'IncreasedMana1',
                 'хуже надетого · префикс занят — уровень умений приспешников здесь не появится')):
            it, _page, rec = CheapPathTest.blue(self, d, base_en, rid)
            self.assertEqual(rec['side'], 'P', rid)
            h = d.hold_word(slot, d.keys[slot], it)
            self.assertEqual((h['kind'], str(h['why'])), ('sell', why), rid)
        it, _page, rec = CheapPathTest.blue(self, d, 'Rattling Sceptre', 'ReducedLocalAttributeRequirements1')
        self.assertEqual(rec['side'], 'S')
        h = d.hold_word('weapon', d.keys['weapon'], it)
        self.assertEqual((h['kind'], str(craftdesk.luck_words(h['p']))), ('try', '1,8%'))
        # ступень сферы — та, что выбрало правило ступени (задание 25): здесь Большая
        self.assertEqual([PAIR.sub('', str(t['tool'])) for t in d.hold_step(it, h)['tools']], ['Большая сфера усиления'])
        it, _page, _rec = CheapPathTest.blue(self, d, 'Vile Robe', 'FireResist1')
        h = d.hold_word('body', d.keys['body'], it)
        self.assertEqual((h['kind'], str(craftdesk.luck_words(h['p']))), ('try', '6,2%'))

    def test_no_essence_is_named_where_no_essence_is_put(self):
        """Белое кольцо той же базы, что надетое синее, у героя, которому ни одна сущность не падает: верный шаг один — Сфера
        превращения, а он герою ничего не даёт. Окно — «В ТАЙНИК · почти так же», и о сущности ни слова: ни в причине, ни подписью строк «после
        сущности». Сам Desk, без итога героя, оставляет кольцо за свободные места — и тоже без слова о сущности."""
        ring = lambda rarity, name, base, *ids: item_text('Кольца', rarity, name, base, ilvl=9, mods=[mod_text(self.cat, m) for m in ids],      # noqa: E731
                                                          extra=[['+25(20-30)% к сопротивлению холоду (implicit)']])
        with mock.patch.object(craftcore.Core, 'essence', lambda *_a, **_k: None):
            craftdesk._CHEAP.clear()
            craftdesk._KEEP_FIRST.clear()
            self.addCleanup(craftdesk._CHEAP.clear)
            self.addCleanup(craftdesk._KEEP_FIRST.clear)
            self.wear(ring('Волшебный', 'Кольцо с сапфиром кита', 'Кольцо с сапфиром', 'ItemFoundRarityIncrease1'), 'ring')
            self.assertTrue(self.app.take_copy(ring('Обычный', 'Кольцо с сапфиром', None), ts=300.0))
            cp = self.app.view()['copy']
            d = self.served()
            line = d.answer('ring', d.keys['ring'], self.app.copied, 'same')
        row = next(r for r in cp['rows'] if r['slot'] == 'ring')
        a = row['answer']
        self.assertEqual((cp['answer']['kind'], str(a['why'])), ('sell', 'почти так же · синими сферами лучше не станет'))
        self.assertEqual((a.get('step'), a.get('after')), (None, None))
        self.assertEqual((str(line['answer']), str(line['why'])), ('Улучшить', 'сейчас почти так же · решают свободные места: 2 → 3'))
        self.assertGreater(len(line['rows']), 1)               # места есть чем занять — шаг назван


class BlueBaseNewTest(NewDeskCase):
    """Пара к RoundTwoTest.test_a_blue_item_with_right_properties_is_a_base и KeepOrSellTest на данных игры 1.0."""

    SELL = 'хуже надетого · синими сферами лучше не станет'

    def test_a_blue_item_with_right_properties_in_1_0(self):
        """Пара к RoundTwoTest.test_a_blue_item_with_right_properties_is_a_base. Синий скипетр задания (дух 52% T3) — в 1.0
        тот же предмет, но ключ (уровень умений приспешников) — префикс, а место префикса у синего занято духом: Сфера
        усиления ключ не положит; да и с ключом духа у скипетра меньше, чем у надетого, — «Продать · синими сферами лучше не станет»;
        «Верстак» отвечает тем же словом. Так же — у трёх синих скипетров с одним префиксом (лишний префикс, дух T7, дух T1)."""
        def line(text, ts):
            self.assertTrue(self.app.take_copy(text, ts=ts))
            w = next(r for r in self.app.view()['copy']['rows'] if r['slot'] == 'weapon')
            return w['craftLine'], w['verdict']
        c, verdict = line(BLUE, 300.0)
        self.assertEqual([(m['gen'], m['fam'].split('|')[0], m['tier']) for m in self.app.copied['mods']],
                         [('prefix', 'LocalIncreasedSpiritPercent', 3)])
        self.assertEqual((verdict, c['kind'], c['hold'], str(c['why']), str(c['answer'])), ('worse', 'no', 'sell', self.SELL, 'Не нужно'))
        t = self.served().table_card(self.app.copied, [{'slot': 'weapon'}])
        self.assertEqual((t['verdict'], str(t['answer']['answer']), 'step' in t), ('worse', 'Не нужно', False))
        d = self.desk()
        page = craftplan.page_of(self.cat, d.game.base('Rattling Sceptre'))
        ids = {m['id'] for f in self.cat['mods'].values() for m in f['mods']}
        pfx = next(m['id'] for m in page['normal'] if m['side'] == 'P' and m['lvl'] <= 40 and m['id'] in ids
                   and not d.game.gives(m, 'spirit') and not d.game.gives(m, 'minion_level'))
        sceptre = lambda mod: item_text('Скипетры', 'Волшебный', 'Гремящий скипетр', props=['Дух: 100'], ilvl=70, mods=[mod])  # noqa: E731
        for n, mod in enumerate((mod_text(self.cat, pfx), mod_text(self.cat, 'LocalIncreasedSpiritPercent2', 28),
                                 mod_text(self.cat, 'LocalIncreasedSpiritPercent1'))):
            c, _ = line(sceptre(mod), 301.0 + n)
            self.assertEqual((c['kind'], c['hold'], str(c['why']), str(c['answer'])), ('no', 'sell', self.SELL, 'Не нужно'), n)

    def test_keep_or_sell_in_1_0(self):
        """Пара к KeepOrSellTest.test_keep_or_sell_is_the_window_measure и test_worn_and_better_keep_their_answers. Мерка та
        же (keep_word, hold_word — одна с окном), ответ другой: синему скипетру в 1.0 Сфера усиления ключа не даёт (префикс
        занят духом) — «Продать» с причиной. Под шапкой «ЛУЧШЕ» — что делать дальше: Сфера царей
        (жёлтый предмет — три места префикса), а не Сфера усиления. У надетого — без «Оставить» / «Продать», как было."""
        d = self.served()
        for slot in ('weapon', 'helmet', 'body'):
            key = d.keys[slot]
            self.assertIsNone((d.answer(slot, key, d.worn[key]['item'], 'worn') or {}).get('hold'), slot)
        self.assertTrue(self.app.take_copy(BLUE, ts=300.0))
        d = self.served()
        key = d.keys['weapon']
        d = d.for_found('weapon', key, self.app.copied)
        got = d.keep_word('weapon', key, self.app.copied)
        h = d.hold_word('weapon', key, self.app.copied)
        a = d.answer('weapon', key, self.app.copied, 'worse')
        self.assertEqual((got['keep'], h['kind'], str(h['why'])), (False, 'sell', self.SELL))
        self.assertEqual((a['hold'], str(a['why']), str(a['answer'])), ('sell', self.SELL, 'Не нужно'))
        better = d.answer('weapon', key, self.app.copied, 'better')
        self.assertIsNone(better.get('hold'))
        self.assertEqual(PAIR.sub('', str(better['answer'])), 'Дальше: Сфера царей')
        self.assertTrue(str(better['why']).startswith('жёлтый предмет со случайным свойством · наверняка'), str(better['why']))


class PlaceNewTest(NewDeskCase):
    """Пара к DeskTest.test_what_to_look_for_and_one_place_to_catch_it и PlaceRulesTest.test_the_percent_says_what_it_is на
    данных игры 1.0."""

    def test_one_place_and_its_percent_in_1_0(self):
        """Место — то же правило: одно, там, где герой сейчас (карты T8), тиров выше старшего, где он был, нет; у надетого
        скипетра свой шаг — кость. Другое — процент места у скипетра: «лучше надетого · 8,8%», а не 2,5%, как в 0.5.5:
        ключ «от +3» (уровень умений приспешников) в 1.0 — префикс, а префиксов у скипетра меньше, чем суффиксов (вес 40 100
        против 55 500 на предметах 72-го; вес ключа 1 500 — оценка, est «same»). Доспех — как в 0.5.5: дух и энергощит
        не менялись, «лучше надетого · 3,2%», шаг — кость, руна «Нужд» — после неё (задание 6)."""
        d = self.desk()
        self.assertEqual(d.reach()[1], 8)
        rows = {r['slot']: r for g in d.slots(itemcopy.slot_rows(self.app.view())).values() for r in g}
        body = rows['body']
        self.assertEqual((body['group'], PAIR.sub('', str(body['base'])), str(body['where']['name']), str(body['where']['odds']),
                          [s['act'] for s in body['steps']]), ('keep', 'Нечестивое облачение', 'карты T8', 'лучше надетого · 3,2%',
                                                               ['bone', 'rune']))
        weapon = rows['weapon']
        key = weapon['facts'][0]
        self.assertEqual((weapon['group'], key['kind'], key['min'], key['worn'], str(key['aim'])),
                         ('keep', 'key', 3, 2, 'уровень умений приспешников от +3'))
        w = weapon['where']
        self.assertEqual((w['kind'], str(w['name']), str(w['odds'])), ('maps', 'карты T8', 'лучше надетого · 8,8%'))
        self.assertEqual(str(i18n.render(w['odds'], 'en')), 'better than worn · 8.8%')
        self.assertEqual((weapon['next']['act'], [s['act'] for s in weapon['steps']]), ('bone', ['bone']))
        for r in rows.values():
            name = str((r['where'] or {}).get('name') or '')
            if name.startswith('карты T'):
                self.assertLessEqual(int(name.split('T')[-1]), 8, r['slot'])


class PerStatNewTest(NewDeskCase):
    """Пара к PerStatTest.test_the_author_amulet_goes_one_stat_per_line на данных игры 1.0."""

    def test_the_author_amulet_goes_one_stat_per_line_in_1_0(self):
        """Тот же амулет автора (его копия из клиента 0.5.5 — свойства те же и в 1.0), тот же шаг — Сохранившаяся ключица,
        семь строк по одному стату. Шансы ниже, чем в 0.5.5 (там ключ 3,7%, хаос 3,9%, сопротивления 24%): с каталога
        16.12.2026 «скорость сотворения чар» амулета (CastSpeedJewellery1–6) стоит с весом 1000 на ступень (оценка, est
        «typical») вместо веса-флага 1 — суффиксов стало больше на 6 000. В 1.0 у амулета
        новый суффикс «+# к уровню всех умений ловушек» (до 72-го — GlobalTrapSkillGemLevel1–2, вес 500 + 250 — оценка, est «family»;
        «уровень ловушек — на амулет», mods-1.0.md): суффиксов на предметах 72-го — 85 231 вместо 84 481."""
        d, key, used, s = PerStatTest.amulet_step(self)
        self.assertEqual((s['act'], s['side']), ('bone', 'S'))
        lines = d.stat_lines(s, 'amulet', key, used, d.after_core())
        self.assertEqual([(words(x['text']), words(x['odds'])) for x in d.said_lines(lines)], [
            ('поймать уровень умений приспешников от +1', '3,4%'),
            ('или сопротивление всем стихиям от 6%', '11%'), ('или сопротивление огню от 6%', '22%'),
            ('или сопротивление молнии от 6%', '22%'),
            ('или сопротивление холоду от 6%', '22%'), ('или сопротивление всем стихиям от 3%', '3,7%'),
            ('или сопротивление хаосу от 4%', '3,6%')])
        self.assertEqual([x['top'] for x in lines], [True] + [False] * 6)
        page = craftplan.page_of(self.cat, d.game.base(used['base_en']))
        self.assertEqual([(m['id'], m['w'], m.get('est')) for m in page['normal']
                          if m['id'].startswith('GlobalTrapSkillGemLevel') and m['lvl'] <= 72],
                         [('GlobalTrapSkillGemLevel1', 500, 'family'), ('GlobalTrapSkillGemLevel2', 250, 'family')])

class HelmetNewTest(NewDeskCase):
    """Пары к DearStepTest, OrbFirstTest и KeepOrSellTest на шлеме — данные игры 1.0: Тиара волшебника — база 86
    энергощита (в 0.5.5 — 90), Сумеречная тиара — 84 (была 82); каталог 12.12.2026 02:01, базы — catalog/dat_items.py из
    таблиц игры 1.0.0.2."""

    def test_the_blue_helmet_is_better_already_in_1_0(self):
        """Пара к DearStepTest.test_an_essence_then_a_bone и OrbFirstTest.test_the_steps_go_orb_then_essence_then_bone. Тот
        же синий шлем «+10 к максимуму энергетического щита, +1 к уровню камней приспешников» против надетого синего «+1»:
        96 против 86 — та же разница +10, что 100 против 90 в 0.5.5, но от меньшей базы она весит больше — 0,12 доли
        лучшего аффикса вместо 0,11, а порог разницы herostats.TIE — 0,12. Шлем «лучше» уже как есть: дальше — сущность
        наверняка, редкого шага кости («поймать энергетический щит от 14%», 79%) нет. Сущность — изоляции: у героя 70 уровня огонь −60%, а
        стихиям монстров игра на этом уровне прибавляет 100% (toughness.MIX), и +31–35% огня стоят больше, чем 68–79% щита базы 86. (Против надетой копии 0.5.5
        с энергощитом 90 — такой тиары в 1.0 нет — выходило «от 56%», 27%: так проверки падали 12.12 на смешанном мире.)"""
        d = self.served()
        key = d.keys['helmet']
        worn = d.worn[key]['item']
        it = DearStepTest.blue(self, d, 'Magus Tiara', ['LocalIncreasedEnergyShield1', 'GlobalMinionSpellSkillGemLevel1'])
        es = lambda x: next(p['values'][0] for p in x['plain'] if str(p['text']).startswith('Энергетический щит'))  # noqa: E731
        self.assertEqual((es(it), es(worn)), (96, 86))
        res = d.core.cmp('helmet', key, it, worn)
        self.assertEqual((res['verdict'], res['score']), ('better', 0.12))
        self.assertEqual(d.core.versus('helmet', key, it, worn), 'better')
        a = d.answer('helmet', key, it, 'better')
        self.assertEqual((a['kind'], PAIR.sub('', str(a['answer']))), ('next', 'Дальше: Большая сущность изоляции'))
        self.assertTrue(str(a['why']).startswith('сопротивление огню +31–35% · наверняка'), str(a['why']))

    def test_a_reason_never_argues_the_other_way_in_1_0(self):
        """Пара к KeepOrSellTest.test_a_reason_never_argues_the_other_way. Мерка та же, числа — баз 1.0: голая база (Обруч
        с чётками, 35) против надетой Тиары волшебника — 86, а не 90; против базы, что падает сейчас (Сумеречная тиара), —
        84, а не 82."""
        def copied(text, ts):
            self.assertTrue(self.app.take_copy(text, ts=ts))
            return self.app.copied
        low = copied(item_text('Шлемы', 'Обычный', 'Обруч с чётками', props=['Энергетический щит: 35']), 500.0)
        high = copied(item_text('Шлемы', 'Обычный', 'Сумеречная тиара', props=['Энергетический щит: 84']), 501.0)
        d = self.desk()
        key = d.keys['helmet']
        plain = PAIR.sub('', str(d.base_words('helmet', key, low)))
        self.assertTrue(plain.startswith('энергощит голой базы 35 против 86 на надетом'), plain)
        self.assertIsNone(d.base_words('helmet', key, low, up=True))
        self.assertEqual(PAIR.sub('', str(d.base_words('helmet', key, low, down=True))), plain)
        self.assertEqual(str(d.weak_words('helmet', low, high)), 'энергощит голой базы 35 против 84 у базы, что падает сейчас')
        self.assertEqual(str(d.weak_words('helmet', high, low)), 'слабее базы, что падает сейчас')

class BeltNewTest(NewDeskCase):
    """Пара к PlaceRulesTest.test_a_belt_is_not_sought_where_it_has_fewer_charm_slots на данных игры 1.0."""
    LEVELS = PlaceRulesTest.LEVELS

    def belt(self):
        self.wear(item_text('Пояса', 'Редкий', 'Проба', 'Длинный пояс', ilvl=54, mods=[mod_text(self.cat, 'IncreasedLife5')],
                            extra=[['15(15-20)% увеличение длительности эффекта оберега (implicit)',
                                    'Имеет 2(1-2) ячейки для оберегов (implicit)']]))
        d = PlaceRulesTest.campaign(self, self.served(), 1)
        return d, d.worn[d.keys['belt']]['item']

    def test_a_belt_is_not_sought_where_it_has_fewer_charm_slots_in_1_0(self):
        """Правило то же — новый пояс не ищется там, где ячеек оберегов у него бывает меньше, чем на надетом; другое —
        сколько их бывает: в 1.0 неявное свойство пояса даёт 1–2 ячейки, а не 1–3 (заметки 1.0.0, pathofexile2.com/news/683:
        «Implicit Modifiers on Belts now grant +1-2 Charm Slots»; правила игры каталога 12.12.2026 02:01 — catalog/extra/
        game.json, beltCharmSlots {1: 1, 2: 30}). Ступени «3 ячейки с 60-го» нет: с какого уровня их три — не известно (None);
        две — с 30-го, как было."""
        self.assertEqual(self.cat['rules']['beltCharmSlots'], {'1': 1, '2': 30})
        d, belt = self.belt()
        self.assertEqual(d.charm_slots(belt), 2)
        self.assertEqual([d.charm_from(n) for n in (1, 2, 3, 4)], [1, 30, None, None])
        self.assertEqual(d.place_low(dict(d.slot_base('belt'), fact=None, named=False), belt, None, []), (30, 2))
        # турецкий клиент игры 1.0 своей строки num_charm_slots не пишет (в слое она английская, gameEnglish), а подпись
        # свойства пояса у него своя (ItemDisplayBeltCharmSlots): название — она, не английская строка
        self.assertEqual({lang: craftdesk.Desk(*self.app._desk_args['ru'], lang=lang).charm_name()
                          for lang in ('en', 'de', 'tr')},
                         {'en': 'Charm Slots', 'de': 'Phiolen-Plätze', 'tr': 'Tılsım Boşlukları'})

    def test_the_charm_word_is_plural_in_1_0(self):
        """Сторож дефекта данных 1.0, исправленного 12.12.2026 (отчёт work/after-release/tests-two-worlds.md): серая строка
        «Поиска» у пояса говорила «ячейка для оберегов от 2». Причина была в каталоге: файлы Exiled Exchange 2 под 1.0
        держат строки ячеек оберегов в общей записи {resolve, stats}, сборщик её не читал, и написания шли только из
        описаний игры — единственное число первым (catalog/build.py, ee2_stats). Desk.charm_name берёт из двух вариантов
        более длинный, а при равных — первый: первым в каталоге стоит общее написание — для числа больше одного."""
        d, _belt = self.belt()
        self.assertEqual(self.cat['lang']['ru']['stats']['num_charm_slots'], ['# ячейки для оберегов', '# ячейка для оберегов'])
        self.assertEqual(d.charm_name(), 'ячейки для оберегов')


class ItemLevelGradeNewTest(NewDeskCase):
    """Пара к ItemLevelGradeTest.test_a_worn_blue_keeps_the_bone_side_free на данных игры 1.0."""

    def test_a_worn_blue_keeps_the_bone_side_free_in_1_0(self):
        """Тот же синий скипетр 36-го уровня «+2 к уровню камней приспешников», но в 1.0 это префикс
        (GlobalMinionSpellSkillGemLevelWeaponPrefix2, work/dat/reports/mods-1.0.md): занят префикс, свободен суффикс, а
        Сфере усиления ловить в суффиксе нечего — сферы нет ни у находки, ни у надетого (в 0.5.5 у находки — в префикс).
        Верный шаг — Сфера царей; кость после него — в префикс (у жёлтого три места префикса), как было."""
        d = self.served()
        core = d.core
        it = itemcopy.parse(item_text('Скипетры', 'Волшебный', 'Гремящий скипетр деспота', 'Гремящий скипетр', props=['Дух: 100'],
                                      ilvl=36, mods=[mod_text(self.cat, 'GlobalMinionSpellSkillGemLevelWeaponPrefix2')]))
        itemcopy.identify(self.cat, it)
        self.assertEqual([(m['gen'], m['fam'].split('|')[0]) for m in it['mods']], [('prefix', 'GlobalIncreaseMinionSpellSkillGemLevelWeapon')])
        key = d.keys['weapon']
        sure = core._magic_sure('weapon', key, it, core.essence('weapon', key, it), it, True)
        self.assertEqual([s['act'] for s in sure], ['regal'])
        side = core._dear_side('weapon', key, it, sure, it)
        free = [s['side'] for s in core.steps('weapon', key, it, it, True) if s['act'] == 'augment']
        worn = [s['side'] for s in core.steps('weapon', key, it, it, True, worn=True) if s['act'] == 'augment']
        self.assertEqual((side, free, worn), ('P', [], []))

class WandTest(unittest.TestCase):
    """Жезл: урон от чар и уровень камней чар хаоса — какое это свойство и на какой стороне, на мире 0.5.5.10 и на данных
    игры 1.0. Копия жезла — по строкам каталога (lang-ru.json): настоящих копий жезлов у проекта нет (у автора скипетр)."""

    def wand(self, cat, lines):
        """Редкий «Увядший жезл» 82-го уровня с аффиксами lines [(сторона, строка)] — копией русского клиента."""
        mods = ['{ %s "Проба" (Уровень: 1) }\n%s' % ('Префикс' if gen == 'prefix' else 'Суффикс', text) for gen, text in lines]
        return itemcopy.identify(cat, itemcopy.parse(item_text('Жезлы', 'Редкий', 'Проба', 'Увядший жезл', ilvl=82, mods=mods)))

    def page(self, cat):
        return craftplan.page_of(cat, craftplan.Game(cat).base('Withered Wand'))

    def sides(self, cat, stat):
        """Стороны, на которых свойство с этим статом выпадает на жезле (страница весов каталога)."""
        return sorted({m['side'] for m in self.page(cat)['normal'] if m['w'] > 0 and any(s[0] == stat for s in m['st'])})

    @pinned.world
    def test_spell_damage_and_chaos_level_on_a_wand(self):
        """Мир 0.5.5.10 (каталог по папке, pinned): на жезле «#% увеличение урона от чар» — префикс, «# к уровню всех камней
        умений чар хаоса» — суффикс (GlobalChaosSpellGemsLevelWeapon1–5: +1…+5 на ур. 2, 18, 36, 55, 81); копия жезла с
        обоими читается по сторонам; «больше урона от чар» на жезле нет."""
        cat = pinned.catalog()
        item = self.wand(cat, [('prefix', '30(25-34)% увеличение урона от чар'), ('suffix', '+1 к уровню всех камней умений чар хаоса')])
        self.assertEqual([(m['gen'], m['fam'].split('|')[2]) for m in item['mods']],
                         [('prefix', 'spell_damage_+%'), ('suffix', 'chaos_spell_skill_gem_level_+')])
        self.assertEqual((self.sides(cat, 'spell_damage_+%'), self.sides(cat, 'chaos_spell_skill_gem_level_+'),
                          self.sides(cat, 'wand_mod_all_spell_damage_+%_final')), (['P'], ['S'], []))
        self.assertEqual([(m['id'], m['lvl']) for m in self.page(cat)['normal'] if any(s[0] == 'chaos_spell_skill_gem_level_+' for s in m['st'])],
                         [('GlobalChaosSpellGemsLevelWeapon%d' % n, lv) for n, lv in ((1, 2), (2, 18), (3, 36), (4, 55), (5, 81))])

    @unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
    def test_spell_damage_and_chaos_level_on_a_wand_in_1_0(self):
        """Пара к test_spell_damage_and_chaos_level_on_a_wand на текущих данных игры 1.0 (каталог 1.0.0.2-early от 11.12.2026
        22:40; таблица Mods игры 1.0.0.2, work/dat/reports/mods-1.0.md). Урон от чар на жезле — другое свойство: префикс «На
        #% больше урона от чар» (wand_mod_all_spell_damage_+%_final, WandMoreSpellDamage: 20–23 … 52–57); уровень чар хаоса —
        префикс (GlobalChaosSpellGemsLevelWeaponPrefix1–4: +1…+4 на ур. 2, 24, 48, 75), вес — оценка (est «same»). Жезл с
        обоими — два префикса (у синего так не бывает: место префикса одно); на странице весов уровень чар хаоса — только в
        префиксах. Что на странице жезла осталось «увеличение урона от чар» — дефект каталога, проверка ниже."""
        cat = gamedata.load(server.ROOT / 'catalog' / 'data')
        item = self.wand(cat, [('prefix', 'На 21(20-23)% больше урона от чар'), ('prefix', '+1 к уровню всех камней умений чар хаоса')])
        self.assertEqual([(m['gen'], m['fam'].split('|')[0], m['fam'].split('|')[2]) for m in item['mods']],
                         [('prefix', 'WandMoreSpellDamage', 'wand_mod_all_spell_damage_+%_final'),
                          ('prefix', 'GlobalIncreaseChaosSpellSkillGemLevelWeapon', 'chaos_spell_skill_gem_level_+')])
        self.assertEqual((self.sides(cat, 'wand_mod_all_spell_damage_+%_final'), self.sides(cat, 'chaos_spell_skill_gem_level_+')),
                         (['P'], ['P']))
        self.assertEqual([(m['id'], m['lvl'], m.get('est')) for m in self.page(cat)['normal']
                          if any(s[0] == 'chaos_spell_skill_gem_level_+' for s in m['st'])],
                         [('GlobalChaosSpellGemsLevelWeaponPrefix%d' % n, lv, 'same') for n, lv in ((1, 2), (2, 24), (3, 48), (4, 75))])

    @unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
    def test_spell_pages_of_1_0_have_only_affixes_of_1_0(self):
        """Сторож дефекта данных 1.0, исправленного 12.12.2026 (отчёт work/after-release/tests-two-worlds.md). На страницах
        весов жезла и посоха каталога от 11.12 стояли строки 0.5.5, которых в таблице Mods игры 1.0.0.2 нет («#% увеличение
        урона от чар»: SpellDamageOnWeapon7, SpellDamageOnWeapon8_, гибрид с маной, у посоха — все ступени), и не было
        ступеней 1.0 «больше урона от чар». Причина — выжимка весов (catalog/poe2db_digest.py) брала прежнее свойство без
        выпадения вместо нового с теми же именем, уровнем, стороной и метками; теперь строка страницы берёт то, что
        выпадает. «Крафт» считает шансы по строкам страницы как есть (craftplan.pool) — поэтому на странице должны быть
        только свойства игры и все ступени «больше урона от чар»."""
        cat = gamedata.load(server.ROOT / 'catalog' / 'data')
        ids = {m['id'] for f in cat['mods'].values() for m in f['mods']}
        game = craftplan.Game(cat)
        for base, fams in (('Withered Wand', ('WandMoreSpellDamage', 'WandMoreSpellDamageManaHybrid')),
                           ('Ashen Staff', ('StaffMoreSpellDamage', 'StaffMoreSpellDamageManaHybrid'))):
            page = {m['id'] for m in craftplan.page_of(cat, game.base(base))['normal']}
            self.assertEqual(sorted(page - ids), [], base)
            more = [m['id'] for k, f in cat['mods'].items() if k.split('|')[0] in fams for m in f['mods']]
            self.assertEqual([i for i in more if i not in page], [], base)
